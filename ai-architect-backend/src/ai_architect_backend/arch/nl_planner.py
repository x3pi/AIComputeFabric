"""General-Purpose Compositional `BuildingProgram` -> `DesignSpec` Compiler & `SpecPatch` Translator (`v0.25.0`).

Compiles ANY multi-storey architectural program (townhouse, villa, shophouse, restaurant, cafe, office, hotel;
1 to 7 storeys; arbitrary lot width & depth; flat parapet, asymmetric parapet, or pitched tile roof; per-storey
flush / recessed-balcony / split-terrace facades, arched or rectangular windows, glass or iron railings, louvers,
pergolas, signboards, planters, and interior furniture layouts) into a clash-free, 6-gate-verified OpenBIM `DesignSpec`.
"""
import inspect
import math
import json
import os
import re
from .estate_landscape import is_elderly_friendly_request, parse_lot_area_m2_from_text, synthesize_estate_landscape
from .layout_strategies import compute_x_grid_axes, synthesize_typology_storey_plans
from .glazing import bays_from_width, pick_sku
from .lib_store import load_catalog
from .prompts import ARCH_PATCH_SYSTEM, ARCH_PROGRAM_SYSTEM
from .spec_schema import deterministic_ifc_guid, propagate_spec
from .typology_registry import resolve_typology

SPEC_PATCH_RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "arch_spec_patch",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "summary": {"type": "string"},
                "clarify": {"type": "string"},
                "operations": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "op": {"type": "string", "enum": ["mirror_lot", "set_storey_height", "apply_open_kitchen", "merge_render_overrides", "swap_sku", "update_element", "add_element", "remove_element", "enable_subsystem", "disable_subsystem", "set_typology_profile", "enable_interior_studio", "disable_interior_studio", "add_fixture", "move_element", "provide_lift", "provide_reception", "set_palette"]},
                            "style_id": {"type": "string"},
                            "storey_id": {"type": "string"},
                            "height_mm": {"type": "integer"},
                            "target_id": {"type": "string"},
                            "new_sku": {"type": "string"},
                            "collection": {"type": "string"},
                            "id": {"type": "string"},
                            "subsystem_id": {"type": "string"},
                            "typology_id": {"type": "string"},
                            "sku": {"type": "string"},
                            "pos_mm": {"type": "array", "items": {"type": "number"}},
                            "dx_mm": {"type": "number"},
                            "dy_mm": {"type": "number"},
                            "offset_mm": {"type": "number"},
                            "rot_deg": {"type": "number"},
                            "key": {"type": "string"},
                            "hex": {"type": "string"},
                        },
                        "required": ["op"],
                        "additionalProperties": True,
                    },
                },
            },
            "required": ["operations"],
            "additionalProperties": True,
        },
    },
}

ARCH_PROGRAM_RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "arch_building_program",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "building_type": {"type": "string"},
                "width_mm": {"type": "integer"},
                "depth_mm": {"type": "integer"},
                "lot_area_m2": {"type": "number"},
                "estate_aspect_wh": {"type": "number"},
                "estate_polygon_norm": {
                    "type": "array",
                    "items": {"type": "array", "items": {"type": "number"}},
                },
                "elderly_friendly": {"type": "boolean"},
                "mixed_use": {"type": "boolean"},
                "front_setback_mm": {"type": "integer"},
                "rear_setback_mm": {"type": "integer"},
                "floors": {"type": "integer"},
                "ground_height_mm": {"type": "integer"},
                "upper_height_mm": {"type": "integer"},
                "north_angle_deg": {"type": "number"},
                "dimensions_confirmed_by_user": {"type": "boolean"},
                "palette": {
                    "type": "object",
                    "properties": {
                        "wall_hex": {"type": "string"},
                        "trim_hex": {"type": "string"},
                        "frame_hex": {"type": "string"},
                        "wood_hex": {"type": "string"},
                        "roof_style": {"type": "string"},
                        "roof_hex": {"type": "string"},
                        "crown_side": {"type": "string"},
                    },
                    "additionalProperties": True,
                },
                "storey_plans": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "height_mm": {"type": "integer"},
                            "facade_zone": {"type": "string"},
                            "terrace_side": {"type": "string"},
                            "recess_mm": {"type": "integer"},
                            "opening_style": {"type": "string"},
                            "opening_bays": {"type": "integer"},
                            "sheer_curtain": {"type": "boolean"},
                            "side_louvers": {"type": "integer"},
                            "railing_style": {"type": "string"},
                            "wood_soffit": {"type": "boolean"},
                            "pendant_lamps": {"type": "integer"},
                            "signboard_text": {"type": "string"},
                            "signboard_dentils": {"type": "boolean"},
                            "planter_hedge": {"type": "boolean"},
                            "louver_screen": {"type": "string"},
                            "pergola_canopy": {"type": "string"},
                            "front_room_name": {"type": "string"},
                            "front_room_kind": {"type": "string"},
                            "front_furniture": {"type": "string"},
                            "rear_room_name": {"type": "string"},
                            "rear_room_kind": {"type": "string"},
                            "rear_furniture": {"type": "string"},
                            "wc_count": {"type": "integer"},
                        },
                        "additionalProperties": True,
                    },
                },
            },
            "required": ["width_mm", "depth_mm"],
            "additionalProperties": True,
        },
    },
}

_VALID_SPACE_KINDS = {
    "dining_shop", "living", "bedroom", "kitchen_dining", "wc",
    "stair_hall", "void", "balcony", "terrace", "courtyard", "laundry",
}




def _front_window_height(h_st: int, sill: int, default_h: int = 2100) -> int:
    """Street-front window runs up to the soffit of the edge beam: storey height − sill − head gap rule, capped by
    the max window height rule (data in design_rules_vn.json). Never lower than the catalog default height."""
    from .design_rules import load_design_rules
    r = load_design_rules()

    def _v(k, d):
        x = r.get(k)
        return int((x.get("value") if isinstance(x, dict) else x) or d)
    legacy = min(default_h, h_st - 950)  # previous fixed rule: never go below it
    return int(max(legacy, min(_v("front_window_max_height_mm", 2800), h_st - sill - _v("front_window_head_gap_mm", 450))))


def _loggia_door_height(h_st: int) -> int:
    """Loggia/balcony door runs up to the soffit (no white lintel band): storey height minus the head gap rule,
    capped by the max sliding-door height rule (both data in design_rules_vn.json, office-overridable)."""
    from .design_rules import load_design_rules
    r = load_design_rules()

    def _v(k, d):
        x = r.get(k)
        return int((x.get("value") if isinstance(x, dict) else x) or d)
    return int(max(2100, min(_v("loggia_door_max_height_mm", 3400), h_st - _v("loggia_door_head_gap_mm", 360))))


def _trim_railings_clear_of_columns(spec: dict, clearance_mm: float = 35.0) -> None:
    """Trim or split railing runs so no IfcRailing touches/intersects an IfcColumn."""
    rails = spec.get("railings") or []
    cols = spec.get("columns") or []
    if not rails or not cols:
        return
    cols_by_sid: dict[str, list[tuple[float, float, float, float]]] = {}
    for c in cols:
        sid = c.get("storey_id")
        cx, cy = [float(v) for v in c["center_mm"][:2]]
        sw, sd = [float(v) for v in c["size_mm"][:2]]
        pad = 15.0 + float(clearance_mm)
        cols_by_sid.setdefault(sid, []).append((cx - sw * 0.5 - pad, cy - sd * 0.5 - pad, cx + sw * 0.5 + pad, cy + sd * 0.5 + pad))

    pid = str(spec.get("project_id") or "ARCH-PROJ")
    new_rails = []
    for rl in rails:
        sid = rl.get("storey_id")
        boxes = cols_by_sid.get(sid) or []
        p1, p2 = [float(v) for v in rl["start_mm"][:2]], [float(v) for v in rl["end_mm"][:2]]
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        L = math.hypot(dx, dy)
        if L < 300.0 or not boxes:
            new_rails.append(rl)
            continue
        ux, uy = dx / L, dy / L
        blocked = []
        for x0, y0, x1, y1 in boxes:
            tmin, tmax = 0.0, L
            hit = True
            for origin, d_val, lo_b, hi_b in ((p1[0], ux, x0, x1), (p1[1], uy, y0, y1)):
                if abs(d_val) <= 1e-9:
                    if origin < lo_b or origin > hi_b:
                        hit = False
                        break
                else:
                    t_a = (lo_b - origin) / d_val
                    t_b = (hi_b - origin) / d_val
                    if t_a > t_b:
                        t_a, t_b = t_b, t_a
                    tmin = max(tmin, t_a)
                    tmax = min(tmax, t_b)
                    if tmin > tmax:
                        hit = False
                        break
            if hit and tmax > tmin + 1.0:
                blocked.append((tmin, tmax))
        if not blocked:
            new_rails.append(rl)
            continue
        blocked.sort()
        merged = []
        for a, b in blocked:
            if not merged or a > merged[-1][1]:
                merged.append([a, b])
            else:
                merged[-1][1] = max(merged[-1][1], b)
        free = []
        cur = 0.0
        for a, b in merged:
            if a - cur >= 300.0:
                free.append((cur, a))
            cur = max(cur, b)
        if L - cur >= 300.0:
            free.append((cur, L))
        if len(free) == 1:
            ta, tb = free[0]
            rl["start_mm"] = [round(p1[0] + ux * ta, 1), round(p1[1] + uy * ta, 1)]
            rl["end_mm"] = [round(p1[0] + ux * tb, 1), round(p1[1] + uy * tb, 1)]
            rl["length_mm"] = int(round(tb - ta))
            new_rails.append(rl)
        else:
            for idx_seg, (ta, tb) in enumerate(free, start=1):
                seg = dict(rl)
                seg_id = f"{rl['id']}-S{idx_seg}"
                seg["id"] = seg_id
                seg["ifc_guid"] = deterministic_ifc_guid(pid, f"RAIL:{seg_id}")
                seg["start_mm"] = [round(p1[0] + ux * ta, 1), round(p1[1] + uy * ta, 1)]
                seg["end_mm"] = [round(p1[0] + ux * tb, 1), round(p1[1] + uy * tb, 1)]
                seg["length_mm"] = int(round(tb - ta))
                new_rails.append(seg)
    spec["railings"] = new_rails


def _nudge_fixtures_clear_of_columns(spec: dict, cat_items: dict, clearance_mm: float = 35.0) -> None:
    """Shift any placed fixture that overlaps a structural column cleanly clear within its room."""
    cols = spec.get("columns") or []
    if not cols or not (spec.get("fixtures") or []):
        return
    spaces = {sp["id"]: sp for sp in (spec.get("spaces") or []) if sp.get("rect_mm")}
    storeys = {s["id"]: s for s in (spec.get("storeys") or [])}
    cols_by_sid: dict[str, list[tuple[float, float, float, float]]] = {}
    for c in cols:
        cx, cy = [float(v) for v in c["center_mm"][:2]]
        sw, sd = [float(v) for v in c["size_mm"][:2]]
        cols_by_sid.setdefault(c.get("storey_id"), []).append((cx - sw * 0.5, cy - sd * 0.5, cx + sw * 0.5, cy + sd * 0.5))

    def _fbox(fx: dict) -> tuple[float, float, float, float] | None:
        bb = (cat_items.get(fx.get("sku")) or {}).get("bbox_mm")
        if not bb or not fx.get("pos_mm"):
            return None
        w0, d0 = float(bb[0]), float(bb[1])
        if int(round(float(fx.get("rot_deg") or 0))) % 180 != 0:
            w0, d0 = d0, w0
        px, py = float(fx["pos_mm"][0]), float(fx["pos_mm"][1])
        return (px - w0 * 0.5, py - d0 * 0.5, px + w0 * 0.5, py + d0 * 0.5)

    for fx in spec.get("fixtures") or []:
        sid = fx.get("storey_id")
        cboxes = cols_by_sid.get(sid) or []
        fb = _fbox(fx)
        if not cboxes or not fb:
            continue
        hits = [cb for cb in cboxes if fb[0] < cb[2] + clearance_mm and fb[2] > cb[0] - clearance_mm and fb[1] < cb[3] + clearance_mm and fb[3] > cb[1] - clearance_mm]
        if not hits:
            continue
        px, py = float(fx["pos_mm"][0]), float(fx["pos_mm"][1])
        hw, hd = (fb[2] - fb[0]) * 0.5, (fb[3] - fb[1]) * 0.5
        sp = spaces.get(fx.get("space_id"))
        rx, ry, rw, rd = [float(v) for v in sp["rect_mm"]] if sp else (0.0, 0.0, float(spec["site"]["width_mm"]), float(spec["site"]["depth_mm"]))
        cx_c, cy_c, cw_x0, cy_y0, cw_x1, cy_y1 = (hits[0][0] + hits[0][2]) * 0.5, (hits[0][1] + hits[0][3]) * 0.5, hits[0][0], hits[0][1], hits[0][2], hits[0][3]
        cands = [
            (cw_x0 - hw - clearance_mm, py),
            (cw_x1 + hw + clearance_mm, py),
            (px, cy_y0 - hd - clearance_mm),
            (px, cy_y1 + hd + clearance_mm),
        ]
        other_boxes = [_fbox(o) for o in (spec.get("fixtures") or []) if o is not fx and o.get("storey_id") == sid]
        st_z = float((storeys.get(sid) or {}).get("elevation_mm") or 0.0)
        z_fx = float(fx["pos_mm"][2]) if len(fx["pos_mm"]) > 2 else st_z
        if z_fx - st_z > 1800:  # wall/ceiling fixture
            continue
        best = None
        for nx, ny in cands:
            nb = (nx - hw, ny - hd, nx + hw, ny + hd)
            if nb[0] < rx + 20 or nb[2] > rx + rw - 20 or nb[1] < ry + 20 or nb[3] > ry + rd - 20:
                continue
            if any(nb[0] < cb[2] + clearance_mm and nb[2] > cb[0] - clearance_mm and nb[1] < cb[3] + clearance_mm and nb[3] > cb[1] - clearance_mm for cb in cboxes):
                continue
            if any(ob and nb[0] < ob[2] + 40 and nb[2] > ob[0] - 40 and nb[1] < ob[3] + 40 and nb[3] > ob[1] - 40 for ob in other_boxes):
                continue
            dist = math.hypot(nx - px, ny - py)
            if best is None or dist < best[0]:
                best = (dist, nx, ny)
        if best is not None:
            fx["pos_mm"][0] = round(best[1], 1)
            fx["pos_mm"][1] = round(best[2], 1)


def _clamp_openings_below_beams(storey_openings: list, storey_walls: dict, storey_beams: list, h_st: int):
    """Ensure every opening on a storey clears any intersecting structural beam soffit by >= 20 mm."""
    if not storey_openings or not storey_beams:
        return
    beam_boxes = []
    for bm in storey_beams:
        bx1, by1 = float(bm["start_mm"][0]), float(bm["start_mm"][1])
        bx2, by2 = float(bm["end_mm"][0]), float(bm["end_mm"][1])
        bw = float((bm.get("size_mm") or [200, 350])[0]) * 0.5 + 25.0
        bh = int((bm.get("size_mm") or [200, 350])[1])
        beam_boxes.append((min(bx1, bx2) - bw, min(by1, by2) - bw, max(bx1, bx2) + bw, max(by1, by2) + bw, bh))
    for op in storey_openings:
        w = storey_walls.get(op.get("host_wall_id"))
        if not w:
            continue
        x1, y1 = float(w["start_mm"][0]), float(w["start_mm"][1])
        x2, y2 = float(w["end_mm"][0]), float(w["end_mm"][1])
        L = math.hypot(x2 - x1, y2 - y1)
        if L < 1.0:
            continue
        ux, uy = (x2 - x1) / L, (y2 - y1) / L
        off = float(op.get("offset_mm") or 0.0)
        ow = float(op.get("width_mm") or 900.0)
        wt = float(w.get("thickness_mm") or 200.0) * 0.6 + 20.0
        ox0, oy0 = x1 + ux * off, y1 + uy * off
        ox1, oy1 = x1 + ux * (off + ow), y1 + uy * (off + ow)
        ax0, ay0, ax1, ay1 = min(ox0, ox1) - wt, min(oy0, oy1) - wt, max(ox0, ox1) + wt, max(oy0, oy1) + wt
        max_bh = 0
        for bx0, by0, bx1, by1, bh in beam_boxes:
            if ax0 < bx1 and ax1 > bx0 and ay0 < by1 and ay1 > by0:
                if bh > max_bh:
                    max_bh = bh
        if max_bh <= 0:
            continue
        sill = int(op.get("sill_height_mm") or (0 if op.get("kind") == "door" else 900))
        max_top = int(h_st) - max_bh - 25
        if sill + int(op["height_mm"]) > max_top:
            min_h = 2050 if op.get("kind") == "door" else 1200
            op["height_mm"] = int(max(min_h, max_top - sill))


def _norm_space_kind(k: str, fallback: str = "living") -> str:
    s = str(k or "").strip().lower()
    if s in _VALID_SPACE_KINDS:
        return s
    if s in ("shop", "restaurant", "cafe", "office", "clinic", "lobby", "showroom"):
        return "dining_shop"
    if s in ("kitchen", "dining", "pantry"):
        return "kitchen_dining"
    if s in ("storage", "utility", "service"):
        return "laundry"
    return fallback


def _norm_hex(v: str, fallback: str) -> str:
    s = str(v or "").strip()
    return s if re.match(r"^#[0-9A-Fa-f]{6}$", s) else fallback


def _call_ask(fn, system: str, user: str, response_format=None):
    try:
        sig = inspect.signature(fn)
        if "response_format" in sig.parameters or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
            return fn(system, user, response_format=response_format)
    except (TypeError, ValueError):
        pass
    return fn(system, user)


def _extract_json(text: str) -> dict:
    s = str(text or "").strip()
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", s, re.S)
    if m:
        s = m.group(1)
    start = s.find("{")
    end = s.rfind("}")
    if start >= 0 and end > start:
        return json.loads(s[start : end + 1])
    raise ValueError("Model response did not contain a valid JSON object.")


def _detect_mixed_use_text(text: str) -> bool:
    s = str(text or "").lower()
    if not s:
        return False
    has_res = bool(re.search(r"(ở gia đình|kết hợp ở|sinh hoạt gia đình|phòng khách gia đình|phòng ngủ|tang \d.*o|tầng trên.*ở)", s))
    has_biz = bool(re.search(r"(nhà hàng|quán ăn|bánh cuốn|phở|bún|cafe|cà phê|kinh doanh|shophouse|buôn bán|tầng 1.*bếp|bếp công nghiệp)", s))
    return bool(has_res and (has_biz or "kết hợp" in s))


def _detect_skylight_text(text: str) -> bool:
    return bool(re.search(r"(giếng trời|thông tầng|skylight|lấy sáng mái)", str(text or "").lower()))


def _detect_counter_text(text: str) -> bool:
    return bool(re.search(r"(quầy pha chế|quầy tráng bánh|quầy bar|quầy thu ngân|quầy phục vụ)", str(text or "").lower()))


def _is_mixed_use_program(params: dict, storey_plans: list[dict] | None = None) -> bool:
    if params.get("mixed_use") is True:
        return True
    if _detect_mixed_use_text(str(params.get("name") or "")):
        return True
    for sp in (storey_plans or [])[1:]:
        if str(sp.get("front_room_kind") or "").lower() in ("bedroom", "living") or str(sp.get("rear_room_kind") or "").lower() in ("bedroom", "living"):
            return True
        if str(sp.get("front_furniture") or "").lower() in ("bedroom_suite", "living_lounge") or str(sp.get("rear_furniture") or "").lower() in ("bedroom_suite", "living_lounge"):
            return True
    return False


def _default_storey_plans(params: dict) -> list[dict]:
    """Synthesize clean default per-storey descriptors when only high-level scalar params are supplied."""
    typ = resolve_typology(params.get("typology_id") or params.get("building_type") or params.get("building_use") or "", params.get("name") or "")
    custom_plans = None if _is_mixed_use_program(params) else synthesize_typology_storey_plans(params, typ)
    if custom_plans is not None:
        return custom_plans

    btype = str(params.get("building_type") or params.get("building_use") or typ.get("id") or "townhouse").strip().lower()
    floors = max(1, min(30, int(params.get("floors") or (12 if typ.get("id") == "high_rise_tower" else 3))))
    h_gnd = max(3200, min(6000, int(params.get("ground_height_mm") or 3900)))
    h_up = max(3000, min(4800, int(params.get("upper_height_mm") or 3400)))
    sign_top = str(params.get("signboard_text") or "").strip()
    is_fnb = btype in ("restaurant", "cafe", "restaurant_shophouse", "fnb_shophouse") or bool(sign_top)
    is_mixed = _is_mixed_use_program(params)
    is_office = btype == "office"
    is_villa = btype == "villa"

    plans = []
    for fi in range(1, floors + 1):
        if fi == 1:
            plans.append({
                "name": "Tầng 1 (Sảnh Chính & Khu Chức Năng)" if is_fnb else ("Tầng 1 (Sảnh Lễ Tân & Văn Phòng)" if is_office else "Tầng 1 (Phòng Khách & Bếp Ăn)"),
                "height_mm": h_gnd,
                "facade_zone": "flush",
                "opening_style": "shopfront" if (is_fnb or btype == "shophouse" or params.get("has_ground_shop")) else ("arched_window" if is_villa else "french_door"),
                "opening_bays": 4 if not is_villa else 3,
                "wood_soffit": is_fnb or is_villa,
                "pendant_lamps": 4 if is_fnb else 0,
                "signboard_text": sign_top,
                "signboard_dentils": bool(sign_top),
                "planter_hedge": bool(params.get("has_planter_box_f2", is_fnb and floors >= 2)),
                "front_room_name": "Sảnh phục vụ & Quầy pha chế T1" if (is_fnb and is_mixed) else ("Không gian phục vụ chính T1" if is_fnb else ("Không gian làm việc T1" if is_office else "Phòng khách chính")),
                "front_room_kind": "dining_shop" if (is_fnb or is_office) else "living",
                "front_furniture": "dining_hall" if is_fnb else ("office_desks" if is_office else "living_lounge"),
                "rear_room_name": "Khu bếp chế biến T1" if is_fnb else ("Phòng họp T1" if is_office else "Bếp & Phòng ăn gia đình"),
                "rear_room_kind": "kitchen_dining",
                "rear_furniture": "commercial_kitchen" if is_fnb else ("office_desks" if is_office else "family_kitchen"),
                "wc_count": 1,
            })
        elif fi == floors and floors >= 4 and (is_fnb or params.get("has_split_pergola_louvers_f4")):
            plans.append({
                "name": f"Tầng {fi} (Sân Thượng & Phòng Chức Năng)",
                "height_mm": h_up,
                "facade_zone": "split_terrace_room",
                "terrace_side": "left",
                "opening_style": "sliding_window",
                "opening_bays": 2,
                "railing_style": "tempered_glass",
                "wood_soffit": True,
                "louver_screen": "right",
                "pergola_canopy": "left",
                "front_room_name": f"Phòng trà / Thờ T{fi}",
                "front_room_kind": "living" if is_mixed else ("dining_shop" if is_fnb else "living"),
                "front_furniture": "tea_lounge",
                "rear_room_name": f"Khu phụ trợ / Giặt phơi T{fi}",
                "rear_room_kind": "laundry",
                "rear_furniture": "service_pantry",
                "wc_count": 0,
            })
        elif is_fnb and is_mixed and fi == 2:
            plans.append({
                "name": "Tầng 2 (Ăn Mở & Phòng Khách Gia Đình)",
                "height_mm": h_up,
                "facade_zone": "flush",
                "opening_style": "sliding_window",
                "opening_bays": 3,
                "sheer_curtain": True,
                "side_louvers": 6,
                "front_room_name": "Phòng ăn mở tầng 2",
                "front_room_kind": "dining_shop",
                "front_furniture": "dining_hall",
                "rear_room_name": "Phòng khách gia đình T2",
                "rear_room_kind": "living",
                "rear_furniture": "living_lounge",
                "wc_count": 1,
            })
        elif fi == 3 and floors >= 3 and (is_fnb or is_villa or params.get("has_recessed_balcony_f3")):
            plans.append({
                "name": f"Tầng {fi} ({'Phòng Ngủ Gia Đình & Loggia' if (is_fnb and is_mixed) else ('Phòng VIP & Ban Công' if is_fnb else 'Phòng Ngủ Master & Loggia')})",
                "height_mm": h_up,
                "facade_zone": "recessed_balcony",
                "recess_mm": 1450,
                "opening_style": "sliding_window",
                "opening_bays": 3,
                "railing_style": "iron_baluster" if is_villa else "tempered_glass",
                "wood_soffit": True,
                "pendant_lamps": 0 if (is_fnb and is_mixed) else (4 if is_fnb else 0),
                "front_room_name": f"Phòng ngủ Master T{fi}" if (is_fnb and is_mixed) else (f"Phòng VIP trước T{fi}" if is_fnb else f"Phòng ngủ trước T{fi}"),
                "front_room_kind": "bedroom" if (is_fnb and is_mixed) else ("dining_shop" if is_fnb else "bedroom"),
                "front_furniture": "bedroom_suite" if (is_fnb and is_mixed) else ("vip_round" if is_fnb else "bedroom_suite"),
                "rear_room_name": f"Phòng ngủ 2 T{fi}" if (is_fnb and is_mixed) else (f"Phòng VIP sau T{fi}" if is_fnb else f"Phòng ngủ sau T{fi}"),
                "rear_room_kind": "bedroom" if (is_fnb and is_mixed) else ("dining_shop" if is_fnb else "bedroom"),
                "rear_furniture": "bedroom_suite" if (is_fnb and is_mixed) else ("vip_round" if is_fnb else "bedroom_suite"),
                "wc_count": 1 if (is_fnb and is_mixed) else (2 if is_fnb else 1),
            })
        else:
            plans.append({
                "name": f"Tầng {fi}",
                "height_mm": h_up,
                "facade_zone": "flush",
                "opening_style": "curtain_wall" if is_office else ("arched_window" if is_villa else "sliding_window"),
                "opening_bays": 3,
                "sheer_curtain": is_fnb and fi == 2,
                "side_louvers": 6 if (is_fnb and fi == 2) else 0,
                "front_room_name": f"Phòng ngủ trước T{fi}" if (is_fnb and is_mixed) else (f"Không gian trước T{fi}" if (is_fnb or is_office) else f"Phòng ngủ trước T{fi}"),
                "front_room_kind": "bedroom" if (is_fnb and is_mixed) else ("dining_shop" if (is_fnb or is_office) else "bedroom"),
                "front_furniture": "bedroom_suite" if (is_fnb and is_mixed) else ("dining_hall" if is_fnb else ("office_desks" if is_office else "bedroom_suite")),
                "rear_room_name": f"Phòng ngủ sau T{fi}" if (is_fnb and is_mixed) else (f"Không gian sau T{fi}" if (is_fnb or is_office) else f"Phòng ngủ sau T{fi}"),
                "rear_room_kind": "bedroom" if (is_fnb and is_mixed) else ("kitchen_dining" if is_fnb else ("dining_shop" if is_office else "bedroom")),
                "rear_furniture": "bedroom_suite" if (is_fnb and is_mixed) else ("vip_round" if is_fnb else ("office_desks" if is_office else "bedroom_suite")),
                "wc_count": 1,
            })
    return plans


def _bbox(sku: str) -> list:
    return [float(v) for v in (load_catalog()["items"].get(sku) or {}).get("bbox_mm") or [600, 600, 750]]


def _set_env(sku: str) -> list:
    """Plan footprint of a dining set INCLUDING its real chairs (catalog seating)."""
    from .seating import envelope_mm
    return [float(v) for v in envelope_mm(dict(load_catalog()["items"][sku], id=sku))]


def _seat_gaps() -> tuple:
    from .design_rules import load_design_rules
    R = load_design_rules()
    return float(R["dining_set_gap_mm"]), float(R["dining_set_wall_gap_mm"])


def _seating_grid(x0: float, x1: float, y0: float, y1: float, env: list, gap: float) -> list:
    """Centres of as many set envelopes `env` [w, d] as fit in [x0..x1] x [y0..y1] with `gap` between them,
    spread evenly to the band edges (row-major, front row first)."""
    aw, ad = x1 - x0, y1 - y0
    nc = int((aw + gap) // (env[0] + gap)) if aw >= env[0] else 0
    nr = int((ad + gap) // (env[1] + gap)) if ad >= env[1] else 0
    xs = [x0 + env[0] / 2.0 + i * ((aw - env[0]) / (nc - 1) if nc > 1 else 0) for i in range(nc)] if nc != 1 else [(x0 + x1) / 2.0]
    ys = [y0 + env[1] / 2.0 + j * ((ad - env[1]) / (nr - 1) if nr > 1 else 0) for j in range(nr)] if nr != 1 else [(y0 + y1) / 2.0]
    return [(x, y) for y in ys for x in xs] if nc and nr else []


def furniture_min_depth_mm(preset: str) -> float:
    """Room depth the furniture preset needs, from the real set envelopes (2 rows of 4-seat sets / the VIP set)."""
    p = str(preset or "").strip().lower()
    gap, wg = _seat_gaps()
    if p in ("dining_hall", "cafe_tables"):
        return 2 * _set_env("FURN-DINING-TABLE-4SEAT")[1] + gap + 2 * wg
    if p == "vip_round":
        return _set_env("FURN-VIP-ROUND-10SEAT")[1] + 2 * wg
    return 0.0


def _place_room_furniture(fixtures: list, sid: str, space_id: str, rect_mm: list, z_fl: int, preset: str, is_ground_front: bool = False, include_service_counter: bool = False, use_steamer_counter: bool = False):
    """Place verified `AL1` catalog furniture inside any solved room bounding box `[rx, ry, rw, rd]`."""
    rx, ry, rw, rd = rect_mm
    cx = rx + rw // 2
    cy = ry + rd // 2
    p = str(preset or "").strip().lower()
    if rw < 1600 or rd < 1800 or p == "none":
        return

    if p in ("dining_hall", "cafe_tables"):
        gap, wg = _seat_gaps()
        y_hi = ry + rd - wg
        if is_ground_front and rw >= 3600 and rd >= 5200:
            disp_y = ry + rd - 350
            fixtures.append({
                "id": f"FX-{sid}-DISPLAY",
                "storey_id": sid,
                "space_id": space_id,
                "sku": "FURN-DISPLAY-HERITAGE-3200",
                "pos_mm": [cx, disp_y, z_fl],
                "rot_deg": 0,
            })
            y_hi = disp_y - _bbox("FURN-DISPLAY-HERITAGE-3200")[1] / 2.0 - gap
        env_dt = _set_env("FURN-DINING-TABLE-4SEAT")
        x_lo = rx + wg
        if include_service_counter and rw >= 4000 and rd >= 5200:
            c_sku = "KIT-STEAMER-COUNTER-2200" if use_steamer_counter else "KIT-PANTRY-SERVICE-1800"
            c_len, c_dep = _bbox(c_sku)[:2]  # rot_deg=90 places length along Y and depth along X
            cand_x_lo = rx + 80.0 + c_dep + gap
            if (rx + rw - wg - cand_x_lo) >= env_dt[0] and (y_hi - (ry + wg)) >= env_dt[1]:
                cy_ctr = int(max(ry + 900.0 + c_len * 0.5, min(y_hi - c_len * 0.5 - 200.0, ry + rd * 0.45)))
                fixtures.append({
                    "id": f"FX-{sid}-COUNTER",
                    "name": "Quầy pha chế / tráng bánh" if use_steamer_counter else "Quầy pha chế / phục vụ",
                    "storey_id": sid,
                    "space_id": space_id,
                    "sku": c_sku,
                    "pos_mm": [int(rx + 80.0 + c_dep * 0.5), cy_ctr, z_fl],
                    "rot_deg": 90,
                })
                x_lo = cand_x_lo
        for idx, (c_x, r_y) in enumerate(_seating_grid(x_lo, rx + rw - wg, ry + wg, y_hi, env_dt, gap), start=1):
            fixtures.append({
                "id": f"FX-{sid}-{space_id.split('-')[-1]}-T{idx}",
                "storey_id": sid,
                "space_id": space_id,
                "sku": "FURN-DINING-TABLE-4SEAT",
                "pos_mm": [int(c_x), int(r_y), z_fl],
                "rot_deg": 0,
            })

    elif p == "vip_round":
        # The VIP set incl. its 10 real chairs (catalog seating) must fit beside the service bar; else drop the bar,
        # else fall back to 4-seat sets. Gaps are rules (dining_set_gap_mm / dining_set_wall_gap_mm).
        gap, wg = _seat_gaps()
        env_v = _set_env("FURN-VIP-ROUND-10SEAT")
        bar_d = _bbox("KIT-PANTRY-SERVICE-1800")[1]
        with_bar = rw >= 3600 and rd >= 4600
        x_lo = (rx + 750 + bar_d / 2.0 + gap) if with_bar else rx + wg
        if with_bar and (rx + rw - wg - x_lo < env_v[0]):
            with_bar, x_lo = False, rx + wg
        y_lo, y_hi, x_hi = ry + wg, ry + rd - wg, rx + rw - wg
        if x_hi - x_lo >= env_v[0] and y_hi - y_lo >= env_v[1]:
            fixtures.append({
                "id": f"FX-{sid}-{space_id.split('-')[-1]}-VIP",
                "storey_id": sid,
                "space_id": space_id,
                "sku": "FURN-VIP-ROUND-10SEAT",
                "pos_mm": [int((x_lo + x_hi) / 2), int((y_lo + y_hi) / 2), z_fl],
                "rot_deg": 0,
            })
        else:
            with_bar = False
            for idx, (c_x, r_y) in enumerate(_seating_grid(rx + wg, rx + rw - wg, ry + wg, ry + rd - wg, _set_env("FURN-DINING-TABLE-4SEAT"), gap), start=1):
                fixtures.append({
                    "id": f"FX-{sid}-{space_id.split('-')[-1]}-VIP" + ("" if idx == 1 else str(idx)),
                    "storey_id": sid,
                    "space_id": space_id,
                    "sku": "FURN-DINING-TABLE-4SEAT",
                    "pos_mm": [int(c_x), int(r_y), z_fl],
                    "rot_deg": 0,
                })
        if with_bar:
            fixtures.append({
                "id": f"FX-{sid}-{space_id.split('-')[-1]}-BAR",
                "storey_id": sid,
                "space_id": space_id,
                "sku": "KIT-PANTRY-SERVICE-1800",
                "pos_mm": [rx + 750, cy, z_fl],
                "rot_deg": 90,
            })

    elif p == "living_lounge":
        fixtures.append({
            "id": f"FX-{sid}-{space_id.split('-')[-1]}-SOFA",
            "storey_id": sid,
            "space_id": space_id,
            "sku": "FURN-SOFA-LIVING-SET",
            "pos_mm": [cx, cy, z_fl],
            "rot_deg": 0,
        })

    elif p == "bedroom_suite":
        bed_w, bed_d = 1800, 2000
        rot = 0
        if rd < bed_d + 350 and rw >= bed_d + 350 and rd >= bed_w + 250:
            rot = 90
        eff_w = bed_d if rot == 90 else bed_w
        eff_d = bed_w if rot == 90 else bed_d
        if rw >= eff_w + 160 and rd >= eff_d + 160:
            half_w = eff_w // 2
            half_d = eff_d // 2
            bx_c = max(rx + half_w + 100, min(rx + rw - half_w - 100, cx))
            by_c = max(ry + half_d + 100, min(ry + rd - half_d - 100, cy))
            fixtures.append({
                "id": f"FX-{sid}-{space_id.split('-')[-1]}-BED",
                "storey_id": sid,
                "space_id": space_id,
                "sku": "FURN-BED-DOUBLE-1800",
                "pos_mm": [int(bx_c), int(by_c), z_fl],
                "rot_deg": rot,
            })

    elif p == "office_desks":
        rows = [ry + int(rd * 0.34), ry + int(rd * 0.68)] if rd >= 4400 else [cy]
        for idx, r_y in enumerate(rows, start=1):
            fixtures.append({
                "id": f"FX-{sid}-{space_id.split('-')[-1]}-DSK{idx}",
                "storey_id": sid,
                "space_id": space_id,
                "sku": "FURN-OFFICE-DESK-WORKSTATION",
                "pos_mm": [cx, int(r_y), z_fl],
                "rot_deg": 0,
            })

    elif p == "tea_lounge":
        fixtures.append({
            "id": f"FX-{sid}-{space_id.split('-')[-1]}-TEA",
            "storey_id": sid,
            "space_id": space_id,
            "sku": "FURN-TEA-LOWTABLE-6SEAT",
            "pos_mm": [cx, cy, z_fl],
            "rot_deg": 90 if rw < rd else 0,
        })

    elif p == "commercial_kitchen":
        fixtures.append({
            "id": f"FX-{sid}-KIT-STM1",
            "storey_id": sid,
            "space_id": space_id,
            "sku": "KIT-STEAMER-COUNTER-2200",
            "pos_mm": [rx + 950, cy - 300, z_fl],
            "rot_deg": 90,
        })
        if rw >= 3600:
            fixtures.append({
                "id": f"FX-{sid}-KIT-STM2",
                "storey_id": sid,
                "space_id": space_id,
                "sku": "KIT-STEAMER-COUNTER-2200",
                "pos_mm": [rx + rw - 950, cy + 300, z_fl],
                "rot_deg": 90,
            })

    elif p == "family_kitchen":
        fixtures.append({
            "id": f"FX-{sid}-KIT-HOME",
            "storey_id": sid,
            "space_id": space_id,
            "sku": "KIT-HOME-CABINET-2800",
            "pos_mm": [rx + 900, cy, z_fl],
            "rot_deg": 90,
        })
        gap, wg = _seat_gaps()
        cells = _seating_grid(rx + 900 + _bbox("KIT-HOME-CABINET-2800")[1] / 2.0 + gap, rx + rw - wg, ry + wg, ry + rd - wg,
                              _set_env("FURN-DINING-TABLE-4SEAT"), gap)
        if cells:
            c_x, r_y = cells[len(cells) // 2]
            fixtures.append({
                "id": f"FX-{sid}-KIT-TBL",
                "storey_id": sid,
                "space_id": space_id,
                "sku": "FURN-DINING-TABLE-4SEAT",
                "pos_mm": [int(c_x), int(r_y), z_fl],
                "rot_deg": 0,
            })

    elif p == "service_pantry":
        fixtures.append({
            "id": f"FX-{sid}-PANTRY",
            "storey_id": sid,
            "space_id": space_id,
            "sku": "KIT-PANTRY-SERVICE-1800",
            "pos_mm": [rx + 850, cy, z_fl],
            "rot_deg": 90,
        })
        gap, wg = _seat_gaps()
        for ti, (c_x, r_y) in enumerate(_seating_grid(rx + 850 + _bbox("KIT-PANTRY-SERVICE-1800")[1] / 2.0 + gap, rx + rw - wg,
                                                       ry + wg, ry + rd - wg, _set_env("FURN-DINING-TABLE-4SEAT"), gap), start=1):
            fixtures.append({
                "id": f"FX-{sid}-{space_id.split('-')[-1]}-PT{ti}",
                "storey_id": sid,
                "space_id": space_id,
                "sku": "FURN-DINING-TABLE-4SEAT",
                "pos_mm": [int(c_x), int(r_y), z_fl],
                "rot_deg": 0,
            })


def _free_segments(wall_len: float, occupied: list, end_clear: float, op_clear: float) -> list:
    """Free [a, b] intervals along a wall (offsets in mm) after removing existing openings (+clearance) and wall ends."""
    segs = [[end_clear, wall_len - end_clear]]
    for a, b in sorted(occupied):
        a, b = a - op_clear, b + op_clear
        nxt = []
        for s0, s1 in segs:
            if b <= s0 or a >= s1:
                nxt.append([s0, s1])
                continue
            if a > s0:
                nxt.append([s0, a])
            if b < s1:
                nxt.append([b, s1])
        segs = nxt
    return [s for s in segs if s[1] > s[0]]


def apply_open_kitchen(typ: dict, walls: list, openings: list, fixtures: list, spaces: list, stairs: list = None) -> dict:
    """Typology-driven open kitchen (data: typology `open_kitchen`): swap closed display units for open ones and put an
    interior view window on the wall that fronts the kitchen, in the largest free stretch. Returns a report (no-op if off)."""
    cfg = (typ or {}).get("open_kitchen") or {}
    if not cfg.get("enabled"):
        return {"applied": False, "reason": "disabled"}
    sid = cfg.get("storey_id") or "F1"
    rep = {"applied": True, "swapped": [], "view_window": None}
    swap = cfg.get("replace_display_skus") or {}
    for fx in fixtures:
        if fx.get("storey_id") == sid and fx.get("sku") in swap:
            rep["swapped"].append({"id": fx["id"], "from": fx["sku"], "to": swap[fx["sku"]]})
            fx["sku"] = swap[fx["sku"]]
    vw = cfg.get("view_window") or {}
    kinds = set(cfg.get("kitchen_space_kinds") or [])
    kit = next((sp for sp in spaces if sp.get("storey_id") == sid and sp.get("kind") in kinds), None)
    if not (vw.get("sku") and kit):
        rep["reason"] = "no kitchen space" if not kit else "no view_window sku"
        return rep
    kx, ky, kw, kd = [float(v) for v in kit["rect_mm"]]
    # the horizontal wall running along the kitchen's front edge (street side), within 150 mm
    host = None
    for w in walls:
        if w.get("storey_id") != sid:
            continue
        (x1, y1), (x2, y2) = w["start_mm"], w["end_mm"]
        if abs(y1 - y2) < 1 and abs(y1 - ky) <= 150 and min(x1, x2) <= kx + 1 and max(x1, x2) >= kx + kw - 1:
            host = w
            break
    if not host:
        rep["reason"] = "no wall on kitchen front edge"
        return rep
    if any(o.get("host_wall_id") == host["id"] and o.get("sku") == vw["sku"] for o in openings):
        rep["reason"] = "already present"
        return rep
    wlen = abs(float(host["end_mm"][0]) - float(host["start_mm"][0]))
    occ = [(float(o.get("offset_mm") or 0), float(o.get("offset_mm") or 0) + float(o.get("width_mm") or 0))
           for o in openings if o.get("host_wall_id") == host["id"]]
    # a stair (or other blocker) standing right in front of the wall hides any glass behind it: treat as occupied
    x_w0 = min(float(host["start_mm"][0]), float(host["end_mm"][0]))
    depth = float(vw.get("blocked_depth_mm", 1500))
    blk_kinds = set(vw.get("blocked_by_space_kinds") or [])
    blockers = [st for st in stairs or [] if st.get("storey_id") == sid] + \
               [sp for sp in spaces if sp.get("storey_id") == sid and sp.get("kind") in blk_kinds]
    for b in blockers:
        if not b.get("rect_mm"):
            continue
        sx, sy, sw, sd = [float(v) for v in b["rect_mm"]]
        if sy + sd >= ky - depth and sy < ky:
            occ.append((sx - x_w0, sx + sw - x_w0))
            rep.setdefault("blocked_by", []).append(b.get("id"))
    segs = _free_segments(wlen, occ, float(vw.get("clear_from_wall_ends_mm", 250)), float(vw.get("clear_from_openings_mm", 300)))
    segs = [s for s in segs if s[1] - s[0] >= float(vw.get("min_width_mm", 800))]
    if not segs:
        # no visible stretch left: glaze the kitchen door instead (the corridor through it is the sightline)
        dsw = cfg.get("fallback_door_swap") or {}
        for o in openings:
            if o.get("host_wall_id") == host["id"] and o.get("kind") == "door" and o.get("sku") in dsw:
                rep.setdefault("door_swapped", []).append({"id": o["id"], "from": o["sku"], "to": dsw[o["sku"]]})
                o["sku"] = dsw[o["sku"]]
        rep["reason"] = "no unobstructed wall stretch" + ("; kitchen door glazed instead" if rep.get("door_swapped") else "")
        return rep
    pick = max(segs, key=(lambda s: s[1]) if vw.get("prefer") == "max_x" else (lambda s: s[1] - s[0]))
    width = int(min(float(vw.get("width_mm", 1300)), pick[1] - pick[0]))
    off = int(pick[1] - width) if vw.get("prefer") == "max_x" else int((pick[0] + pick[1] - width) / 2)
    op = {"id": f"W-{sid}-KITCHEN-VIEW", "storey_id": sid, "host_wall_id": host["id"], "kind": "window", "sku": vw["sku"],
          "offset_mm": off, "width_mm": width, "height_mm": int(vw.get("height_mm", 1400)),
          "sill_height_mm": int(vw.get("sill_height_mm", 900)), "bays": 1, "interior_glazing": True}
    openings.append(op)
    rep["view_window"] = {k: op[k] for k in ("id", "host_wall_id", "offset_mm", "width_mm", "height_mm", "sill_height_mm")}
    return rep


def _storey_height_mm(sp_plan: dict, idx_f: int) -> int:
    return max(3000, min(6000, int(sp_plan.get("height_mm") or (3900 if idx_f == 1 else 3400))))


def _fit_core_widths(W: int, atrium: bool, wc_x_end: int, R: dict = None) -> tuple:
    """Shophouse core band (x = 200..W-200): [WC | (atrium void 950 + 2x50) | hall: corridor + U stair].
    Returns ({wc_x_end_mm, atrium, decisions}, wc_behind_stair). Hall x0 = wc_x_end + 50; the WC clear width is
    wc_x_end - 250 (WC rect starts at x=200, 50 mm off the wall line)."""
    from .design_rules import load_design_rules
    R = R or load_design_rules()
    corr, wc_min = int(R["stair_side_corridor_min_mm"]), int(R["wc_min_clear_width_mm"])
    st_min = int(R["stair_u_min_width_mm"])
    decisions = []

    def max_wc_end(atr):
        return (W - 200) - st_min - corr - 50 - (1050 if atr else 0)

    if atrium and max_wc_end(True) - 250 < wc_min:
        atrium = False
        decisions.append("atrium_dropped_for_corridor")
    lim = int(max_wc_end(atrium) // 50 * 50)
    if lim - 250 >= wc_min:
        if lim < wc_x_end:
            decisions.append(f"wc_narrowed_{wc_x_end - 250}_to_{lim - 250}mm")
            wc_x_end = lim
        return {"wc_x_end_mm": wc_x_end, "atrium": atrium, "decisions": decisions}, False
    decisions.append("wc_moved_behind_stair")
    return {"wc_x_end_mm": 150, "atrium": atrium, "decisions": decisions}, True


def _place_wet_shaft(spec: dict, step_mm: int = 50) -> None:
    """A deeper core (stair sized for its landing) lengthens the WC: slide SHAFT-WET-01 along its own wall line
    (same x, size) to the y that minimises the farthest sanitary fixture (gate A6 rule wet_fixture_to_shaft_max_mm),
    never onto a fixture or a stair well. Only moves when the planned spot breaks the rule. In place."""
    from .design_rules import load_design_rules
    from .lib_store import load_catalog
    sh = next((s for s in spec.get("mep_shafts") or [] if s.get("id") == "SHAFT-WET-01"), None)
    if not sh:
        return
    cat = load_catalog()["items"]
    far = float(load_design_rules()["wet_fixture_to_shaft_max_mm"])
    wet = [fx for fx in spec.get("fixtures") or [] if (cat.get(fx.get("sku")) or {}).get("category") == "sanitary"]
    if not wet:
        return
    x, y, w, d = (float(v) for v in sh["rect_mm"][:4])

    def worst(yy):
        cx, cy = x + w / 2.0, yy + d / 2.0
        return max(math.hypot(fx["pos_mm"][0] - cx, fx["pos_mm"][1] - cy) for fx in wet)
    if worst(y) <= far:
        return
    blocks = []
    for fx in spec.get("fixtures") or []:
        bb = (cat.get(fx.get("sku")) or {}).get("bbox_mm") or [600, 600, 750]
        sx_, sy_ = (bb[1], bb[0]) if int(fx.get("rot_deg", 0)) % 180 == 90 else (bb[0], bb[1])
        blocks.append((fx["pos_mm"][0] - sx_ / 2.0, fx["pos_mm"][1] - sy_ / 2.0, fx["pos_mm"][0] + sx_ / 2.0, fx["pos_mm"][1] + sy_ / 2.0))
    for st in spec.get("stairs") or []:
        r = st.get("rect_mm") or [0, 0, 0, 0]
        blocks.append((r[0], r[1], r[0] + r[2], r[1] + r[3]))
    ys = [fx["pos_mm"][1] for fx in wet]
    best = None
    yy = min(ys) - d
    while yy <= max(ys):
        if not any(x < b[2] and x + w > b[0] and yy < b[3] and yy + d > b[1] for b in blocks):
            if best is None or worst(yy) < worst(best):
                best = yy
        yy += step_mm
    if best is not None and worst(best) < worst(y):
        sh["rect_mm"] = [int(x), int(best), int(w), int(d)]
        spec.setdefault("vertical_circulation_summary", {})["wet_shaft_moved"] = {"from_y_mm": int(y), "to_y_mm": int(best),
                                                                                  "farthest_fixture_mm": int(worst(best))}


def _drop_atrium_if_it_blocks_the_hall(spec, params, project_id, adaptive_brief, _copy):
    """The core-width fit assumes the stair is as narrow as the rule minimum, but the stair studio may lengthen it. When the finished plan leaves
    the stair hall's doors unreachable from each other (gate A1 helper) and an atrium void takes width, recompile without the atrium and keep that
    plan only if it has fewer such problems. The decision is recorded in the spec."""
    try:
        from .arch_checks import stair_hall_passage_issues
    except ImportError:                       # shapely not installed here: cannot judge, keep the plan as compiled
        return spec
    n0 = len(stair_hall_passage_issues(spec, {}))
    if n0 == 0 or params.get("no_atrium") or not any(sp.get("kind") == "void" for sp in spec.get("spaces") or []):
        return spec
    p2 = _copy.deepcopy(params)
    p2["no_atrium"] = True
    alt = _compile_building_program_to_spec(p2, project_id, adaptive_brief, landing_reserve=False)
    if len(stair_hall_passage_issues(alt, {})) < n0:
        alt.setdefault("vertical_circulation_summary", {}).setdefault("core_fit_decisions", []).append("atrium_dropped_for_hall_passage")
        return alt
    return spec


def compile_building_program_to_spec(params: dict, project_id: str = "ARCH-AUTO-01", adaptive_brief: dict = None) -> dict:
    """Compile ANY compositional `BuildingProgram` dict into a complete, verified OpenBIM `DesignSpec`.
    If a stair mid-landing still blocks a door the stair pass could not fix (no unequal split / well extension
    fits), compile again with the stair core sized for a landing above the door head (rule
    stair_landing_clear_under_mm) and keep that plan when it leaves fewer such doors. Core depth is spent only
    where needed (a wide u_turn_x hall never pays it)."""
    import copy as _copy

    def _unfixed(sp):
        return sum(1 for x in ((sp.get("vertical_circulation_summary") or {}).get("landings_raised") or []) if not x.get("fixed"))
    spec = _compile_building_program_to_spec(_copy.deepcopy(params), project_id, adaptive_brief, landing_reserve=False)
    spec = _drop_atrium_if_it_blocks_the_hall(spec, params, project_id, adaptive_brief, _copy)
    n0 = _unfixed(spec)
    if n0 == 0:
        return spec
    spec2 = _compile_building_program_to_spec(_copy.deepcopy(params), project_id, adaptive_brief, landing_reserve=True)
    n1 = _unfixed(spec2)
    if n1 < n0:
        spec2.setdefault("vertical_circulation_summary", {}).setdefault("core_fit_decisions", []).append("stair_core_lengthened_for_landing_over_door")
        return spec2
    return spec


def _compile_building_program_to_spec(params: dict, project_id: str = "ARCH-AUTO-01", adaptive_brief: dict = None,
                                      landing_reserve: bool = False) -> dict:
    typ = resolve_typology(
        (adaptive_brief or {}).get("typology_id") or params.get("typology_id") or params.get("building_type") or params.get("building_use") or "",
        str(params.get("name") or ""),
    )
    # >= 8 storeys is a tower (same threshold as the keyword rules and `resolve_workflow_profile`). The LLM
    # planner often returns only `building_type: "office"`, which compiled a 12-storey tower as a low-rise
    # office: no lightning/booster gates and no high-rise rules. An explicit `typology_id` is respected.
    n_storeys_req = int(params.get("floors") or len(params.get("storey_plans") or []) or 0)
    explicit_typ = (adaptive_brief or {}).get("typology_id") or params.get("typology_id")
    if n_storeys_req >= 8 and not explicit_typ and typ.get("id") != "high_rise_tower":
        tower_typ = resolve_typology("high_rise_tower", "")
        if tower_typ.get("id") == "high_rise_tower":
            typ = tower_typ
    eff_params = dict(params)
    if not eff_params.get("lot_area_m2") and (adaptive_brief or {}).get("lot_area_m2"):
        eff_params["lot_area_m2"] = adaptive_brief["lot_area_m2"]
    elderly_mode = bool(
        eff_params.get("elderly_friendly")
        or (adaptive_brief or {}).get("elderly_friendly")
        or is_elderly_friendly_request(str(eff_params.get("name") or ""))
    )
    # Guard against LLM accidentally passing 40m x 50m estate land dimensions as the building slab dimensions!
    raw_w = int(eff_params.get("width_mm") or (20000 if typ["id"] == "high_rise_tower" else (15600 if (typ["id"] == "villa" and float(eff_params.get("lot_area_m2") or 0) >= 400) else 5000)))
    raw_d = int(eff_params.get("depth_mm") or (28000 if typ["id"] == "high_rise_tower" else (17200 if (typ["id"] == "villa" and float(eff_params.get("lot_area_m2") or 0) >= 400) else 18000)))
    if typ["id"] == "villa" and float(eff_params.get("lot_area_m2") or 0) >= 500:
        if raw_w > 20000:
            raw_w = 16200
        if raw_d > 22000:
            raw_d = 17600
    W = max(3600, min(40000, raw_w))
    D = max(5000, min(45000, raw_d))
    # When surrounded by a large garden estate (`estate_site`), or compact <=9.5m footprint, avoid forcing artificial setback
    has_large_estate = float(eff_params.get("lot_area_m2") or 0) >= max(350.0, (W * D / 1e6) * 1.8) or bool(eff_params.get("estate_polygon_norm"))
    is_compact_footprint = D <= 9500
    is_highrise_auto = (typ["id"] == "high_rise_tower") or (int(eff_params.get("floors") or len(params.get("storey_plans") or []) or 1) >= 8)
    front_sb = 0 if (has_large_estate or is_highrise_auto or is_compact_footprint) else max(0, min(6000, int(eff_params.get("front_setback_mm") or 0)))
    rear_sb = 0 if (has_large_estate or is_highrise_auto or is_compact_footprint) else max(1000, min(6000, int(eff_params.get("rear_setback_mm") or 1500)))
    if not (has_large_estate or is_highrise_auto or is_compact_footprint) and D - front_sb - rear_sb < 8500:
        front_sb = 0
        rear_sb = max(1000, min(rear_sb, D - 8500))

    y_b0 = front_sb
    y_b1 = D - rear_sb
    build_d = y_b1 - y_b0
    confirmed = bool(params.get("dimensions_confirmed_by_user", True))
    st_flag = "USER_CONFIRMED" if confirmed else "ASSUMED"

    raw_plans = params.get("storey_plans")
    if not isinstance(raw_plans, list) or len(raw_plans) == 0:
        storey_plans = _default_storey_plans(params)
    else:
        storey_plans = list(raw_plans[:30])
    floors = len(storey_plans)

    core_strategy = str(params.get("core_strategy") or typ.get("layout_strategy") or "split_core").strip().lower()
    if floors >= 8 or typ["id"] == "high_rise_tower":
        if core_strategy not in ("central_highrise_core", "rear_core", "side_core") or W >= 14000:
            core_strategy = "central_highrise_core"
    if core_strategy not in ("split_core", "side_core", "rear_core", "central_highrise_core"):
        core_strategy = "split_core"
    is_central_highrise = (core_strategy == "central_highrise_core" and W >= 12000 and build_d >= 16000)

    pal_in = params.get("palette") if isinstance(params.get("palette"), dict) else {}
    btype = str(params.get("building_type") or params.get("building_use") or "townhouse").strip().lower()
    is_mixed_use = _is_mixed_use_program(params, storey_plans)
    roof_style = str(pal_in.get("roof_style") or ("pitched_tile" if btype == "villa" else "flat_parapet")).strip().lower()
    if roof_style not in ("flat_parapet", "asymmetric_parapet", "pitched_tile"):
        roof_style = "flat_parapet"

    # Detect asymmetric parapet automatically if top storey is split_terrace_room
    top_zone = str(storey_plans[-1].get("facade_zone") or "flush").strip().lower()
    top_terr_side = str(storey_plans[-1].get("terrace_side") or "left").strip().lower()
    crown_side = str(pal_in.get("crown_side") or "").strip().lower()
    if not crown_side or crown_side == "none":
        if top_zone == "split_terrace_room" and roof_style != "pitched_tile":
            roof_style = "asymmetric_parapet"
            crown_side = "right" if top_terr_side == "left" else "left"
        else:
            crown_side = "full"

    palette = {
        "wall_hex": _norm_hex(pal_in.get("wall_hex"), "#FBF4E6"),
        "trim_hex": _norm_hex(pal_in.get("trim_hex"), "#FCFBF8"),
        "frame_hex": _norm_hex(pal_in.get("frame_hex"), "#23262B"),
        "wood_hex": _norm_hex(pal_in.get("wood_hex"), "#DBA36A"),
        "roof_style": roof_style,
        "roof_hex": _norm_hex(pal_in.get("roof_hex"), "#9A3412"),
        "crown_side": crown_side,
    }

    # Core geometry along Y & X (driven by Pareto `core_strategy`)
    if is_central_highrise:
        # +1000mm floor landing between the stair-enclosure door and the first tread (door must not swing over steps)
        core_d = 6200 if build_d >= 22000 else 5400
        y_mid1 = y_b0 + int(round((build_d - core_d) * 0.50 / 50.0) * 50)
    elif core_strategy == "rear_core":
        core_d = 2400 if floors == 1 else 3200
        y_mid1 = y_b0 + int(round((build_d - core_d) * 0.62 / 50.0) * 50)
    elif core_strategy == "side_core":
        core_d = 2400 if floors == 1 else 3300
        y_mid1 = y_b0 + int(round((build_d - core_d) * 0.58 / 50.0) * 50)
    else:
        core_d = 2400 if floors == 1 else 3400
        y_mid1 = y_b0 + int(round((build_d - core_d) * 0.515 / 50.0) * 50)
    core_fit, wc_behind_stair = None, False
    _rh_ov = (typ.get("rule_overrides") or {}).get("stair_riser_mm")
    _stair_rbounds = (float(_rh_ov["min"]), float(_rh_ov["max"]), (float(_rh_ov["min"]) + float(_rh_ov["max"])) * 0.5) if isinstance(_rh_ov, dict) and _rh_ov.get("min") and _rh_ov.get("max") else None
    if is_central_highrise and floors > 1:
        # Fixed core stairs are [.., core_d - 1500] deep, 2550 wide (well 120): size the core so they fit too.
        from .design_rules import load_design_rules
        from .stair_studio import required_u_stair_length_mm
        _R = load_design_rules()
        _hs = [_storey_height_mm(sp, i) for i, sp in enumerate(storey_plans[:-1], start=1)] or [3400]
        core_d = max(core_d, max(required_u_stair_length_mm(h, (2550 - 120) // 2, _R["stair_landing_min_mm"], riser_bounds=_stair_rbounds) for h in _hs) + 1500)
        core_d = int(math.ceil(core_d / 50.0) * 50)
    from .design_rules import load_design_rules as _ldr_rm
    _Rrm = _ldr_rm()
    _rear_need = max(2800, int(_Rrm["rear_room_min_depth_mm"]))
    _by_furn = _Rrm.get("room_min_depth_by_furniture_mm") or {}
    for _i, _sp in enumerate(storey_plans, start=1):
        _rf = str(_sp.get("rear_furniture") or "").strip().lower()
        _rear_need = max(_rear_need, int(_by_furn.get(_rf, 0)), int(math.ceil(furniture_min_depth_mm(_rf))))

    _use_u_turn_x = False
    _cpsat_zones = None
    if not is_central_highrise:
        from .design_rules import load_design_rules
        from .spatial_solver import solve_storey_zones_cpsat

        _R = load_design_rules()
        _hs = [_storey_height_mm(sp, i) for i, sp in enumerate(storey_plans[:-1], start=1)] or [3400]
        _wc_max = max([int(sp.get("wc_count") if sp.get("wc_count") is not None else 1) for sp in storey_plans] or [1])
        _front_min = 3800 if (floors >= 2 and build_d >= 10000) else 3600
        _cpsat_zones = solve_storey_zones_cpsat(
            W,
            build_d,
            floors,
            _hs,
            front_min_mm=_front_min,
            rear_min_mm=_rear_need,
            front_target_mm=max(_front_min, y_mid1 - y_b0),
            wc_count_max=_wc_max,
            has_landing_reserve=bool(landing_reserve),
            elderly_friendly=bool(elderly_mode),
            stair_rules=_R,
            riser_bounds=_stair_rbounds,
        )
        core_d = int(_cpsat_zones["core_d_mm"])
        _use_u_turn_x = (_cpsat_zones["stair_layout"] == "u_turn_x")
        y_mid1 = y_b0 + int(_cpsat_zones["front_d_mm"])
    else:
        y_mid1 = max(y_b0 + 3600, min(y_b1 - core_d - (_rear_need + 250), y_mid1))
    y_mid2 = y_mid1 + core_d

    has_stair_skylight = False
    if is_central_highrise:
        hr_stair_w = 2800
        hr_wc_w = min(2800, max(2100, int(round(W * 0.14 / 50.0) * 50)))
        hr_wc_x0 = 200 + hr_stair_w + 50
        wc_x_end = hr_wc_x0 + hr_wc_w
        hr_hall_x0 = wc_x_end + 50
        hr_hall_x1 = W - 200 - hr_stair_w - 50
        hr_hall_w = max(2400, hr_hall_x1 - hr_hall_x0)
        has_atrium = False
        void_x = wc_x_end + 50
        void_w = 0
        hall_x_upper = hr_hall_x0
        hall_w_upper = hr_hall_w
    else:
        wc_x_end = (250 + int(_cpsat_zones["wc_w_mm"])) if _cpsat_zones else min(2200, max(1450, int(round(W * 0.42 / 50.0) * 50)))
        has_atrium = (floors >= 3 and build_d >= 13000 and W >= 4500 and not params.get("no_atrium"))
        # A continuous corridor beside the stair (front divider -> rear divider) must stay walkable: the WC, the
        # atrium void (upper floors) and the stair share the width. Shrink the WC, then drop the atrium, then move
        # the WC behind the stair -- all thresholds are rules (stair_side_corridor_min_mm, wc_min_clear_width_mm).
        core_fit, wc_behind_stair = _fit_core_widths(W, has_atrium, wc_x_end)
        has_atrium, wc_x_end = core_fit["atrium"], core_fit["wc_x_end_mm"]
        has_stair_skylight = (
            not has_atrium
            and floors >= 2
            and not params.get("no_atrium")
            and (
                bool(params.get("want_skylight"))
                or (floors >= 3 and W <= 8000 and build_d >= 12000 and btype not in ("light_industrial", "warehouse", "factory"))
            )
        )
        void_x = wc_x_end + 50
        void_w = 950 if has_atrium else 0
        hall_x_upper = (void_x + void_w + 50) if has_atrium else (wc_x_end + 50)
        hall_w_upper = (W - 200) - hall_x_upper

    storeys, slabs, spaces, columns, beams, walls, openings, stairs, railings, facade_elements, fixtures = (
        [], [], [], [], [], [], [], [], [], [], []
    )

    z_cursor = 0
    any_signboard = ""
    has_wc_vestibule = False
    x_axes = compute_x_grid_axes(W, typ["id"])
    y_grid_vals = [y_b0 + 100, y_mid1, y_mid2, y_b1 - 100]
    if is_central_highrise and str(params.get("structural_grid") or "long_span").strip().lower() == "short_span":
        for a_y, b_y in ((y_b0 + 100, y_mid1), (y_mid2, y_b1 - 100)):
            if b_y - a_y >= 8000:  # same midpoints as the y_axes below
                y_grid_vals.append(int(round((a_y + b_y) / 2.0 / 50.0) * 50))
        y_grid_vals.sort()

    for idx_f, sp_plan in enumerate(storey_plans, start=1):
        sid = f"F{idx_f}"
        h_st = _storey_height_mm(sp_plan, idx_f)
        st_name = str(sp_plan.get("name") or f"Tầng {idx_f}").strip()
        storeys.append({"id": sid, "name": st_name, "height_mm": h_st})
        z_fl = z_cursor
        z_top = z_cursor + h_st

        # Slabs
        if idx_f == 1:
            slabs.append({"id": "SLAB-F1-GND", "storey_id": "F1", "rect_mm": [0, y_b0, W, build_d], "thickness_mm": 120, "elevated": False, "status": st_flag})
            if front_sb >= 800:
                spaces.append({"id": "SP-F1-FRONTYARD", "storey_id": "F1", "name": "Sân trước", "kind": "courtyard", "rect_mm": [0, 0, W, front_sb], "status": st_flag})
            if rear_sb >= 800:
                spaces.append({"id": "SP-F1-YARD", "storey_id": "F1", "name": f"Sân sau {rear_sb/1000:.1f}m", "kind": "courtyard", "rect_mm": [0, y_b1, W, rear_sb], "status": st_flag})
                walls.append({"id": "W-F1-YARD-REAR", "storey_id": "F1", "start_mm": [0, D - 100], "end_mm": [W, D - 100], "thickness_mm": 200, "height_mm": 2400, "assembly_id": "WALL_EXT_200", "is_exterior": True, "allow_courtyard_boundary": True})
        else:
            void_list = (
                [[280, y_mid1 + 1250, 2550, core_d - 1500], [W - 2830, y_mid1 + 1250, 2550, core_d - 1500]]
                if is_central_highrise else
                ([[void_x, y_mid1 + 150, (W - 200) - void_x, core_d - 200]] if floors >= 2 else [])
            )
            slabs.append({"id": f"SLAB-{sid}", "storey_id": sid, "rect_mm": [0, y_b0, W, build_d], "thickness_mm": 120, "void_rects_mm": void_list, "status": st_flag})

        # Structural columns & beams on multi-bay X & Y grid
        for gi, yc in enumerate(y_grid_vals, start=1):
            for xa in x_axes:
                xc_g = int(xa["coord_mm"])
                columns.append({"id": f"COL-AUTO-{sid}-{xa['label']}{gi}", "storey_id": sid, "center_mm": [xc_g, yc], "size_mm": [200, 300], "status": "ASSUMED"})
            for xi in range(len(x_axes) - 1):
                xa, xb = x_axes[xi], x_axes[xi + 1]
                xspan = abs(int(xb["coord_mm"]) - int(xa["coord_mm"]))
                bh_x = max(350, min(550, int(round(max(400.0, xspan / 12.0) / 50.0) * 50)))
                beams.append({"id": f"BMX-AUTO-{sid}-{gi}-{xa['label']}{xb['label']}", "storey_id": sid, "start_mm": [int(xa["coord_mm"]), yc], "end_mm": [int(xb["coord_mm"]), yc], "size_mm": [200, bh_x], "status": "ASSUMED"})
        for yi in range(len(y_grid_vals) - 1):
            ya, yb = y_grid_vals[yi], y_grid_vals[yi + 1]
            bh = 450 if (yb - ya) > 4500 else 300
            for xa in x_axes:
                xc_g = int(xa["coord_mm"])
                beams.append({"id": f"BMY-AUTO-{sid}-{xa['label']}-{yi+1}{yi+2}", "storey_id": sid, "start_mm": [xc_g, ya], "end_mm": [xc_g, yb], "size_mm": [200, bh], "status": "ASSUMED"})

        # Side & Rear exterior walls
        walls.extend([
            {"id": f"W-{sid}-REAR", "storey_id": sid, "start_mm": [0, y_b1 - 100], "end_mm": [W, y_b1 - 100], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True},
            {"id": f"W-{sid}-WEST", "storey_id": sid, "start_mm": [100, y_b0], "end_mm": [100, y_b1], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True},
            {"id": f"W-{sid}-EAST", "storey_id": sid, "start_mm": [W - 100, y_b0], "end_mm": [W - 100, y_b1], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True},
        ])

        # Core spaces (High-Rise Central Shear Core OR Urban Hall + Atrium Void + WCs)
        wc_cnt = max(0, min(2, int(sp_plan.get("wc_count") if sp_plan.get("wc_count") is not None else 1)))
        rear_wc = bool(wc_behind_stair and wc_cnt >= 1 and not is_central_highrise)
        if rear_wc:
            wc_cnt = 0  # the core keeps a full-width hall; one WC goes in the rear zone, behind the stair
        if is_central_highrise:
            cur_hall_x = hr_hall_x0
            cur_hall_w = hr_hall_w
            spaces.append({"id": f"SP-{sid}-CORE-STAIR-W", "storey_id": sid, "name": f"Thang thoát hiểm Tây T{idx_f}", "kind": "stair_hall", "rect_mm": [200, y_mid1 + 50, hr_stair_w, core_d - 100], "status": st_flag})
            spaces.append({"id": f"SP-{sid}-HALL", "storey_id": sid, "name": f"Sảnh Thang Máy Trung Tâm T{idx_f}", "kind": "stair_hall", "rect_mm": [hr_hall_x0, y_mid1 + 50, hr_hall_w, core_d - 100], "status": st_flag})
            spaces.append({"id": f"SP-{sid}-CORE-STAIR-E", "storey_id": sid, "name": f"Thang thoát hiểm Đông T{idx_f}", "kind": "stair_hall", "rect_mm": [W - 200 - hr_stair_w, y_mid1 + 50, hr_stair_w, core_d - 100], "status": st_flag})
            walls.append({"id": f"W-{sid}-CORE-SW", "storey_id": sid, "start_mm": [200 + hr_stair_w + 25, y_mid1], "end_mm": [200 + hr_stair_w + 25, y_mid2], "thickness_mm": 150, "assembly_id": "WALL_EXT_200"})
            walls.append({"id": f"W-{sid}-CORE-SE", "storey_id": sid, "start_mm": [W - 200 - hr_stair_w - 25, y_mid1], "end_mm": [W - 200 - hr_stair_w - 25, y_mid2], "thickness_mm": 150, "assembly_id": "WALL_EXT_200"})
            # Enclosed fire-rated doors connecting East & West egress stairs to Front/Rear wings or Central Lift Lobby
            walls.append({"id": f"W-{sid}-CORE-SW-EXT", "storey_id": sid, "start_mm": [hr_wc_x0, y_mid2], "end_mm": [wc_x_end, y_mid2], "thickness_mm": 100, "assembly_id": "WALL_WC_100"})
            if idx_f < floors:
                stairs.extend([
                    {"id": f"STAIR-{sid}-A", "storey_id": sid, "rect_mm": [280, y_mid1 + 1250, 2550, core_d - 1500], "tread_depth_mm": 280, "clear_headroom_mm": 2350, "fixed_core_stair": True, "layout": "u_turn_y"},
                    {"id": f"STAIR-{sid}-B", "storey_id": sid, "rect_mm": [W - 2830, y_mid1 + 1250, 2550, core_d - 1500], "tread_depth_mm": 280, "clear_headroom_mm": 2350, "fixed_core_stair": True, "layout": "u_turn_y"},
                ])
            # Passenger Lift Bank + Fire/Service Lift in Central Lobby (count BOQ once on F1)
            lx_p1 = int(hr_hall_x0 + hr_hall_w * 0.42)
            ly_p1 = int(y_mid1 + 1750)
            fixtures.append({"id": f"FX-{sid}-LIFT-PASS1", "storey_id": sid, "space_id": f"SP-{sid}-HALL", "sku": "LIFT-PASSENGER-1000KG", "pos_mm": [lx_p1, ly_p1, z_fl], "rot_deg": 0, "include_boq": (idx_f == 1)})
            if hr_hall_w >= 8200:
                lx_p2 = int(hr_hall_x0 + hr_hall_w * 0.72)
                fixtures.append({"id": f"FX-{sid}-LIFT-PASS2", "storey_id": sid, "space_id": f"SP-{sid}-HALL", "sku": "LIFT-PASSENGER-1000KG", "pos_mm": [lx_p2, ly_p1, z_fl], "rot_deg": 0, "include_boq": (idx_f == 1)})
            lx_srv = int(hr_hall_x0 + hr_hall_w * 0.72)
            ly_srv = int(y_mid2 - 1650)
            fixtures.append({"id": f"FX-{sid}-LIFT-FIRE", "storey_id": sid, "space_id": f"SP-{sid}-HALL", "sku": "LIFT-SERVICE-FIRE-1350KG", "pos_mm": [lx_srv, ly_srv, z_fl], "rot_deg": 0, "include_boq": (idx_f == 1)})
        else:
            if idx_f > 1 and has_atrium:
                spaces.append({"id": f"SP-{sid}-VOID", "storey_id": sid, "name": "Giếng trời", "kind": "void", "rect_mm": [void_x, y_mid1 + 550, void_w, 2100], "status": "VERIFIED"})
                cur_hall_x = hall_x_upper
                cur_hall_w = hall_w_upper
            else:
                cur_hall_x = (wc_x_end + 50) if wc_cnt >= 1 else 200
                cur_hall_w = (W - 200) - cur_hall_x

            spaces.append({"id": f"SP-{sid}-HALL", "storey_id": sid, "name": f"Sảnh thang T{idx_f}", "kind": "stair_hall", "rect_mm": [cur_hall_x, y_mid1 + 50, cur_hall_w, core_d - 100], "status": st_flag})

            if idx_f < floors:
                st_x = (void_x + 300) if (idx_f == 1 and has_atrium) else cur_hall_x
                st_w = max(1100, (W - 250) - st_x)
                stairs.append({
                    "id": f"STAIR-{sid}-F{idx_f+1}",
                    "storey_id": sid,
                    "rect_mm": [st_x, y_mid1 + 200, st_w, core_d - 400],
                    "tread_depth_mm": 290 if h_st >= 3800 else 280,
                    "clear_headroom_mm": 2350,
                    **({"layout": "u_turn_x"} if _use_u_turn_x else {}),
                })

        # Front zone composition (`flush`, `recessed_balcony`, or `split_terrace_room`)
        fzone = str(sp_plan.get("facade_zone") or "flush").strip().lower()
        op_style = str(sp_plan.get("opening_style") or ("shopfront" if idx_f == 1 else "sliding_window")).strip().lower()
        # pane count: the programme may state it; otherwise the data rule glazing_max_pane_width_mm decides (glazing.py)
        op_bays_req = sp_plan.get("opening_bays")
        is_arched = (op_style == "arched_window")
        has_curtain = bool(sp_plan.get("sheer_curtain", False))
        n_side_lv = max(0, min(8, int(sp_plan.get("side_louvers") or 0)))
        rail_style = str(sp_plan.get("railing_style") or "none").strip().lower()
        is_fnb_type = btype in ("restaurant", "cafe")
        is_office_type = (btype == "office")
        def_fr_kind = "dining_shop" if (idx_f == 1 or is_fnb_type or is_office_type) else "bedroom"
        def_fr_furn = (
            "dining_hall"
            if is_fnb_type
            else (
                "office_desks"
                if is_office_type
                else (
                    "tea_lounge"
                    if (idx_f == 1 and btype == "shophouse")
                    else ("living_lounge" if idx_f == 1 else "bedroom_suite")
                )
            )
        )
        fr_name = str(sp_plan.get("front_room_name") or (f"Không gian ẩm thực trước T{idx_f}" if is_fnb_type else f"Phòng trước T{idx_f}")).strip()
        fr_kind = _norm_space_kind(sp_plan.get("front_room_kind"), def_fr_kind)
        fr_furn = str(sp_plan.get("front_furniture") or def_fr_furn).strip().lower()
        if is_fnb_type and (not is_mixed_use or idx_f == 1):
            if fr_kind in ("bedroom", "laundry", "living"):
                fr_kind = "dining_shop"
            if idx_f == 1 and fr_furn in ("bedroom_suite", "living_lounge", "tea_lounge", "office_desks"):
                fr_furn = "dining_hall"
            elif fr_furn in ("bedroom_suite", "office_desks"):
                fr_furn = "dining_hall"
        elif is_office_type and fr_furn == "bedroom_suite":
            fr_furn = "office_desks"
        max_front_w = int(W * 0.88) if is_central_highrise else (8800 if (typ["id"] == "villa" and W >= 10000) else 4200)
        op_bays = max(1, min(6, int(op_bays_req or bays_from_width(min(max_front_w, W - 800)))))
        fw_open = min(max_front_w, W - 800)
        fw_off = (W - fw_open) // 2

        if fzone == "split_terrace_room":
            terr_left = str(sp_plan.get("terrace_side") or "left").strip().lower() != "right"
            split_x = int(round(W * (0.48 if terr_left else 0.52) / 50.0) * 50)
            if terr_left:
                spaces.append({"id": f"SP-{sid}-TERRACE", "storey_id": sid, "name": f"Sân thượng T{idx_f}", "kind": "terrace", "rect_mm": [200, y_b0 + 100, split_x - 250, (y_mid1 - 50) - (y_b0 + 100)], "status": st_flag})
                spaces.append({"id": f"SP-{sid}-FRONT", "storey_id": sid, "name": fr_name, "kind": fr_kind, "rect_mm": [split_x + 50, y_b0 + 200, (W - 200) - (split_x + 50), (y_mid1 - 50) - (y_b0 + 200)], "status": st_flag})
                walls.append({"id": f"W-{sid}-ROOM-FRONT", "storey_id": sid, "start_mm": [split_x, y_b0 + 350], "end_mm": [W, y_b0 + 350], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True})
                rm_win_w = min(2100, max(1200, (W - split_x) - 500))
                openings.append({"id": f"W-{sid}-FRONT-RM", "storey_id": sid, "host_wall_id": f"W-{sid}-ROOM-FRONT", "kind": "window", "sku": "WIN-LOUVER-BACK-2100x2200", "offset_mm": 200, "width_mm": rm_win_w, "height_mm": min(2200, h_st - 900), "sill_height_mm": 450, "arch_top": is_arched, "bays": 2})
                rl_x0, rl_x1 = 350, split_x - 20
                rm_rect = [split_x + 50, y_b0 + 200, (W - 200) - (split_x + 50), (y_mid1 - 50) - (y_b0 + 200)]
                tr_rect = [200, y_b0 + 100, split_x - 250, (y_mid1 - 50) - (y_b0 + 100)]
            else:
                spaces.append({"id": f"SP-{sid}-FRONT", "storey_id": sid, "name": fr_name, "kind": fr_kind, "rect_mm": [200, y_b0 + 200, split_x - 250, (y_mid1 - 50) - (y_b0 + 200)], "status": st_flag})
                spaces.append({"id": f"SP-{sid}-TERRACE", "storey_id": sid, "name": f"Sân thượng T{idx_f}", "kind": "terrace", "rect_mm": [split_x + 50, y_b0 + 100, (W - 200) - (split_x + 50), (y_mid1 - 50) - (y_b0 + 100)], "status": st_flag})
                walls.append({"id": f"W-{sid}-ROOM-FRONT", "storey_id": sid, "start_mm": [0, y_b0 + 350], "end_mm": [split_x, y_b0 + 350], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True})
                rm_win_w = min(2100, max(1200, split_x - 500))
                openings.append({"id": f"W-{sid}-FRONT-RM", "storey_id": sid, "host_wall_id": f"W-{sid}-ROOM-FRONT", "kind": "window", "sku": "WIN-LOUVER-BACK-2100x2200", "offset_mm": 250, "width_mm": rm_win_w, "height_mm": min(2200, h_st - 900), "sill_height_mm": 450, "arch_top": is_arched, "bays": 2})
                rl_x0, rl_x1 = split_x + 20, W - 350
                rm_rect = [200, y_b0 + 200, split_x - 250, (y_mid1 - 50) - (y_b0 + 200)]
                tr_rect = [split_x + 50, y_b0 + 100, (W - 200) - (split_x + 50), (y_mid1 - 50) - (y_b0 + 100)]

            walls.append({"id": f"W-{sid}-TERR-DIV", "storey_id": sid, "start_mm": [split_x, y_b0 + 350], "end_mm": [split_x, y_mid1], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True})
            openings.append({"id": f"D-{sid}-TERR-SIDE", "storey_id": sid, "host_wall_id": f"W-{sid}-TERR-DIV", "kind": "door", "sku": "DOOR-SLIDE-TERRACE-2000x2400", "offset_mm": min(1800, max(300, (y_mid1 - (y_b0 + 350) - 2000) // 2)), "width_mm": 2000, "height_mm": 2400})
            walls.append({"id": f"W-{sid}-MID-FRONT", "storey_id": sid, "start_mm": [200, y_mid1], "end_mm": [W - 200, y_mid1], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True})
            openings.append({"id": f"D-{sid}-TERR-HALL", "storey_id": sid, "host_wall_id": f"W-{sid}-MID-FRONT", "kind": "door", "sku": "DOOR-REAR-ALU-900x2200", "offset_mm": 700 if terr_left else (W - 400 - 1600), "width_mm": 900, "height_mm": 2200})
            openings.append({"id": f"D-{sid}-FRONT-RM", "storey_id": sid, "host_wall_id": f"W-{sid}-MID-FRONT", "kind": "door", "sku": "DOOR-WOOD-1PANEL-900x2200", "offset_mm": max(cur_hall_x - 150, split_x + 150) if terr_left else 700, "width_mm": 900, "height_mm": 2200, "swing_dir": "in_neg"})
            eff_rail = rail_style if rail_style != "none" else "tempered_glass"
            railings.append({"id": f"RAIL-{sid}-TERR", "storey_id": sid, "start_mm": [rl_x0, y_b0 + 80], "end_mm": [rl_x1, y_b0 + 80], "length_mm": rl_x1 - rl_x0, "height_mm": 1100, "style": eff_rail})
            _place_room_furniture(fixtures, sid, f"SP-{sid}-FRONT", rm_rect, z_fl, fr_furn)
            terr_furn = "cafe_tables" if is_fnb_type else "tea_lounge"
            _place_room_furniture(fixtures, sid, f"SP-{sid}-TERRACE", tr_rect, z_fl, terr_furn)

        elif fzone in ("recessed_balcony", "recessed_loggia"):
            rec = max(1200, min(2200, int(sp_plan.get("recess_mm") or 1450)))
            spaces.append({"id": f"SP-{sid}-BALCONY", "storey_id": sid, "name": f"Loggia / Ban công T{idx_f}", "kind": "balcony", "rect_mm": [200, y_b0 + 100, W - 400, rec - 150], "status": st_flag})
            fr_rect = [200, y_b0 + rec, W - 400, (y_mid1 - 50) - (y_b0 + rec)]
            spaces.append({"id": f"SP-{sid}-FRONT", "storey_id": sid, "name": fr_name, "kind": fr_kind, "rect_mm": fr_rect, "status": st_flag})
            walls.append({"id": f"W-{sid}-LOGGIA", "storey_id": sid, "start_mm": [0, y_b0 + rec - 50], "end_mm": [W, y_b0 + rec - 50], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True})
            _sku, _bays = pick_sku("DOOR-SLIDE-LOGGIA-4200x2500", op_bays, width_mm=fw_open)
            openings.append({"id": f"D-{sid}-BALC", "storey_id": sid, "host_wall_id": f"W-{sid}-LOGGIA", "kind": "door", "sku": _sku, "offset_mm": fw_off, "width_mm": fw_open, "height_mm": _loggia_door_height(h_st), "arch_top": is_arched, **({"bays": _bays} if _bays else {}), "sheer_curtain": has_curtain})
            eff_rail = rail_style if rail_style != "none" else "tempered_glass"
            railings.append({"id": f"RAIL-{sid}-LOGGIA", "storey_id": sid, "start_mm": [350, y_b0 + 80], "end_mm": [W - 350, y_b0 + 80], "length_mm": W - 700, "height_mm": 1100, "style": eff_rail})
            _place_room_furniture(fixtures, sid, f"SP-{sid}-FRONT", fr_rect, z_fl, fr_furn)
        else:
            wy_front = y_b0 + (100 if idx_f == 1 else 150)
            fr_rect = [200, y_b0 + 200, W - 400, (y_mid1 - 50) - (y_b0 + 200)]
            spaces.append({"id": f"SP-{sid}-FRONT", "storey_id": sid, "name": fr_name, "kind": fr_kind, "rect_mm": fr_rect, "status": st_flag})
            walls.append({"id": f"W-{sid}-FRONT", "storey_id": sid, "start_mm": [0, wy_front], "end_mm": [W, wy_front], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True})
            if idx_f == 1:
                _sku, _bays = pick_sku("DOOR-SHOP-4PANEL-4200x3000", op_bays, width_mm=fw_open)
                openings.append({"id": f"D-{sid}-FRONT", "storey_id": sid, "host_wall_id": f"W-{sid}-FRONT", "kind": "door", "sku": _sku, "offset_mm": fw_off, "width_mm": fw_open, "height_mm": min(3000, h_st - 750), "arch_top": is_arched, **({"bays": _bays} if _bays else {})})
            else:
                win_sku = "WIN-ARCHED-FRENCH-2400x2400" if is_arched else ("WIN-CURTAINWALL-BAY-4400x2800" if (op_style == "curtain_wall" or is_central_highrise) else "WIN-SLIDE-3PANEL-4200x2100")
                win_w = min(2600 if is_arched else max_front_w, W - 800)
                win_h = min(2850, h_st - 550) if is_central_highrise else (min(2400, h_st - 950) if (is_arched or op_style == "curtain_wall") else _front_window_height(h_st, 550))
                win_sill = 250 if is_central_highrise else 550
                win_sku, _bays = pick_sku(win_sku, op_bays, width_mm=win_w)
                openings.append({"id": f"W-{sid}-FRONT", "storey_id": sid, "host_wall_id": f"W-{sid}-FRONT", "kind": "window", "sku": win_sku, "offset_mm": (W - win_w) // 2, "width_mm": win_w, "height_mm": win_h, "sill_height_mm": win_sill, "arch_top": is_arched, **({"bays": _bays} if _bays else {}), "sheer_curtain": has_curtain, "side_louvers": n_side_lv})
            _place_room_furniture(
                fixtures, sid, f"SP-{sid}-FRONT", fr_rect, z_fl, fr_furn,
                is_ground_front=(idx_f == 1),
                include_service_counter=(idx_f == 1 and (is_fnb_type or btype == "fnb_shophouse" or bool(params.get("has_service_counter")))),
                use_steamer_counter=bool(re.search(r"(bánh cuốn|banh cuon|hấp|tráng bánh|phở|pho|bún)", (str(params.get("name") or "") + " " + str(any_signboard or "")).lower())),
            )

        # Detached garden villas & perimeter Curtain-Wall towers get East & West side windows for daylight & ventilation
        if (typ["id"] == "villa" and W >= 9000) or is_central_highrise:
            win_sku_side = "WIN-CURTAINWALL-BAY-4400x2800" if is_central_highrise else "WIN-SLIDE-3PANEL-4200x2100"
            front_side_w = max(1200, (y_mid1 - y_b0) - 1100) if is_central_highrise else min(2400, max(1200, (y_mid1 - y_b0) - 1200))
            rear_side_w = max(1200, (y_b1 - y_mid2) - 1100) if is_central_highrise else min(2400, max(1200, (y_b1 - y_mid2) - 1200))
            side_h = min(2850, h_st - 550) if is_central_highrise else 2000
            side_sill = 250 if is_central_highrise else 500
            if front_side_w >= 1200:
                fr_side_off = max(550, ((y_mid1 - y_b0) - front_side_w) // 2)
                openings.append({"id": f"W-{sid}-EAST-FR", "storey_id": sid, "host_wall_id": f"W-{sid}-EAST", "kind": "window", "sku": win_sku_side, "offset_mm": fr_side_off, "width_mm": front_side_w, "height_mm": side_h, "sill_height_mm": side_sill})
                if is_central_highrise:
                    openings.append({"id": f"W-{sid}-WEST-FR", "storey_id": sid, "host_wall_id": f"W-{sid}-WEST", "kind": "window", "sku": win_sku_side, "offset_mm": fr_side_off, "width_mm": front_side_w, "height_mm": side_h, "sill_height_mm": side_sill})
            if rear_side_w >= 1200:
                rr_side_off = (y_mid2 - y_b0) + max(450, ((y_b1 - y_mid2) - rear_side_w) // 2)
                openings.append({"id": f"W-{sid}-EAST-RR", "storey_id": sid, "host_wall_id": f"W-{sid}-EAST", "kind": "window", "sku": win_sku_side, "offset_mm": rr_side_off, "width_mm": rear_side_w, "height_mm": side_h if is_central_highrise else 1900, "sill_height_mm": side_sill if is_central_highrise else 600})
                openings.append({"id": f"W-{sid}-WEST-RR", "storey_id": sid, "host_wall_id": f"W-{sid}-WEST", "kind": "window", "sku": win_sku_side if is_central_highrise else "WIN-REAR-2PANEL-1800x1400", "offset_mm": rr_side_off, "width_mm": rear_side_w if is_central_highrise else min(1800, rear_side_w), "height_mm": side_h if is_central_highrise else 1500, "sill_height_mm": side_sill if is_central_highrise else 800})

        # Core partition walls + WC layout + Rear room
        def_rr_kind = ("kitchen_dining" if idx_f == 1 else "dining_shop") if is_fnb_type else ("dining_shop" if (is_office_type or is_central_highrise) else ("kitchen_dining" if idx_f == 1 else "bedroom"))
        def_rr_furn = ("commercial_kitchen" if idx_f == 1 else "vip_round") if is_fnb_type else ("office_desks" if (is_office_type or is_central_highrise) else ("family_kitchen" if idx_f == 1 else "bedroom_suite"))
        rr_name = str(sp_plan.get("rear_room_name") or (f"Không gian ẩm thực VIP T{idx_f}" if (is_fnb_type and idx_f > 1) else ("Khu bếp chế biến trung tâm" if is_fnb_type else f"Phòng sau T{idx_f}"))).strip()
        rr_kind = _norm_space_kind(sp_plan.get("rear_room_kind"), def_rr_kind)
        rr_furn = str(sp_plan.get("rear_furniture") or def_rr_furn).strip().lower()
        if is_fnb_type and (not is_mixed_use or idx_f == 1):
            if rr_kind in ("bedroom", "laundry"):
                rr_kind = "dining_shop"
            if idx_f == 1 and rr_furn in ("family_kitchen", "bedroom_suite", "living_lounge", "office_desks"):
                rr_furn = "commercial_kitchen"
            elif idx_f > 1 and rr_furn in ("bedroom_suite", "family_kitchen", "office_desks"):
                rr_furn = "vip_round"
        elif (is_office_type or is_central_highrise) and rr_furn in ("bedroom_suite", "family_kitchen"):
            rr_furn = "office_desks"

        # Wide Multi-Bay Villa Split: Pair Ground-Floor Kitchen-Dining with a Step-Free Senior Master Bedroom Suite (and 2 Rear Suites upstairs)!
        if is_central_highrise:
            rr_rect = [200, y_mid2 + 50, W - 400, (y_b1 - 200) - (y_mid2 + 50)]
            spaces.append({"id": f"SP-{sid}-REAR", "storey_id": sid, "name": rr_name, "kind": rr_kind, "rect_mm": rr_rect, "status": st_flag})
            _place_room_furniture(fixtures, sid, f"SP-{sid}-REAR", rr_rect, z_fl, rr_furn)
            walls.append({"id": f"W-{sid}-REAR-DIV", "storey_id": sid, "start_mm": [200, y_mid2], "end_mm": [W - 200, y_mid2], "thickness_mm": 100, "assembly_id": "WALL_INT_100"})
            openings.append({"id": f"D-{sid}-REAR-RM", "storey_id": sid, "host_wall_id": f"W-{sid}-REAR-DIV", "kind": "door", "sku": "DOOR-WOOD-1PANEL-900x2200", "offset_mm": (hr_hall_x0 - 200) + 250, "width_mm": 900, "height_mm": 2200})

            walls.append({"id": f"W-{sid}-FRONT-DIV", "storey_id": sid, "start_mm": [200, y_mid1], "end_mm": [W - 200, y_mid1], "thickness_mm": 100, "assembly_id": "WALL_INT_100"})
            openings.append({"id": f"D-{sid}-FRONT-DOOR", "storey_id": sid, "host_wall_id": f"W-{sid}-FRONT-DIV", "kind": "door", "sku": "DOOR-WOOD-1PANEL-900x2200", "offset_mm": (hr_hall_x0 - 200) + 250, "width_mm": 900, "height_mm": 2200, "swing_dir": "in_neg"})
            openings.append({"id": f"D-{sid}-STAIR-W", "storey_id": sid, "host_wall_id": f"W-{sid}-FRONT-DIV", "kind": "door", "sku": "DOOR-WOOD-1PANEL-900x2200", "offset_mm": 450, "width_mm": 900, "height_mm": 2200, "swing_dir": "in_pos"})
            openings.append({"id": f"D-{sid}-STAIR-E", "storey_id": sid, "host_wall_id": f"W-{sid}-CORE-SE", "kind": "door", "sku": "DOOR-WOOD-1PANEL-900x2200", "offset_mm": 250, "width_mm": 900, "height_mm": 2200, "swing_dir": "in_neg"})

            # Dedicated International Restroom Vestibule + Sanitary Core
            has_wc_vestibule = True
            spaces.append({"id": f"SP-{sid}-WC-VEST", "storey_id": sid, "name": f"Buồng đệm WC T{idx_f}", "kind": "corridor", "rect_mm": [hr_wc_x0, y_mid1 + 50, hr_wc_w - 50, 1450], "status": st_flag})
            spaces.append({"id": f"SP-{sid}-WC1", "storey_id": sid, "name": f"Khu WC T{idx_f}", "kind": "wc", "rect_mm": [hr_wc_x0, y_mid1 + 1570, hr_wc_w - 50, core_d - 1620], "status": st_flag})
            walls.append({"id": f"W-{sid}-WC-VEST-N", "storey_id": sid, "start_mm": [hr_wc_x0, y_mid1 + 1520], "end_mm": [wc_x_end, y_mid1 + 1520], "thickness_mm": 100, "assembly_id": "WALL_WC_100"})
            walls.append({"id": f"W-{sid}-WC-SIDE", "storey_id": sid, "start_mm": [wc_x_end, y_mid1 + 1520], "end_mm": [wc_x_end, y_mid2], "thickness_mm": 100, "assembly_id": "WALL_WC_100"})
            openings.append({"id": f"D-{sid}-WC1", "storey_id": sid, "host_wall_id": f"W-{sid}-WC-VEST-N", "kind": "door", "sku": "DOOR-WC-ALU-750x2100", "offset_mm": 350, "width_mm": 750, "height_mm": 2100, "swing_dir": "in_pos"})
            _wc_tmp_spec = {"project_id": params.get("project_id") or "AA-PROJ", "storeys": storeys, "spaces": spaces, "walls": walls, "openings": openings}
            from . import spatial_solver as _ss_wc
            _wc_res = _ss_wc.solve_wc_sanitary_layout(_wc_tmp_spec, sid, f"SP-{sid}-WC1", id_prefix=f"FX-{sid}-WC", shower_id=f"FX-SP-{sid}-WC1-SHOWER")
            if _wc_res.get("fixtures"):
                for _wf in _wc_res["fixtures"]:
                    _wf["pos_mm"][2] = z_fl
                fixtures.extend(_wc_res["fixtures"])
            else:
                fixtures.extend([
                    {"id": f"FX-{sid}-WC-T", "storey_id": sid, "space_id": f"SP-{sid}-WC1", "sku": "SAN-TOILET-1PC-305", "pos_mm": [hr_wc_x0 + 520, y_mid2 - 360, z_fl], "rot_deg": 0},
                    {"id": f"FX-{sid}-WC-B", "storey_id": sid, "space_id": f"SP-{sid}-WC1", "sku": "SAN-BASIN-CABINET-600", "pos_mm": [wc_x_end - 520, y_mid2 - 245, z_fl], "rot_deg": 0},
                ])
        elif typ["id"] == "villa" and W >= 10400 and len(x_axes) >= 3:
            mid_axis_x = int(x_axes[len(x_axes) // 2]["coord_mm"])
            split_rx = max(cur_hall_x + 1400, min(W - 3800, mid_axis_x))
            rr_h = (y_b1 - 200) - (y_mid2 + 50)
            left_rect = [200, y_mid2 + 50, split_rx - 250, rr_h]
            right_rect = [split_rx + 50, y_mid2 + 50, (W - 200) - (split_rx + 50), rr_h]
            spaces.append({"id": f"SP-{sid}-REAR", "storey_id": sid, "name": rr_name, "kind": rr_kind, "rect_mm": left_rect, "status": st_flag})
            _place_room_furniture(fixtures, sid, f"SP-{sid}-REAR", left_rect, z_fl, rr_furn)

            suite_name = (
                str(sp_plan.get("side_suite_name") or ("Phòng ngủ Ông Bà Master T1 (Tiếp cận Sân vườn)" if elderly_mode else "Phòng ngủ Master Tầng 1")).strip()
                if idx_f == 1 else
                str(sp_plan.get("side_suite_name") or f"Phòng ngủ Nghỉ dưỡng Cảnh vườn T{idx_f}").strip()
            )
            spaces.append({"id": f"SP-{sid}-SUITE", "storey_id": sid, "name": suite_name, "kind": "bedroom", "rect_mm": right_rect, "status": st_flag})
            _place_room_furniture(fixtures, sid, f"SP-{sid}-SUITE", right_rect, z_fl, "bedroom_suite")

            walls.append({"id": f"W-{sid}-REAR-SPLIT", "storey_id": sid, "start_mm": [split_rx, y_mid2], "end_mm": [split_rx, y_b1 - 100], "thickness_mm": 100, "assembly_id": "WALL_INT_100"})
            walls.append({"id": f"W-{sid}-REAR-DIV", "storey_id": sid, "start_mm": [200, y_mid2], "end_mm": [W - 200, y_mid2], "thickness_mm": 100, "assembly_id": "WALL_INT_100"})
            left_door_off = max(wc_x_end + 150, min(split_rx - 1250, cur_hall_x + 150))
            right_door_off = min(W - 1400, split_rx + 250)
            openings.append({"id": f"D-{sid}-REAR-RM", "storey_id": sid, "host_wall_id": f"W-{sid}-REAR-DIV", "kind": "door", "sku": "DOOR-WOOD-1PANEL-900x2200", "offset_mm": left_door_off, "width_mm": 900, "height_mm": 2200})
            openings.append({"id": f"D-{sid}-SUITE-RM", "storey_id": sid, "host_wall_id": f"W-{sid}-REAR-DIV", "kind": "door", "sku": "DOOR-WOOD-1PANEL-900x2200", "offset_mm": right_door_off, "width_mm": 900, "height_mm": 2200})
            suite_win_w = min(3200, max(1600, (W - split_rx) - 1100))
            openings.append({"id": f"W-{sid}-SUITE-BACK", "storey_id": sid, "host_wall_id": f"W-{sid}-REAR", "kind": "window", "sku": "WIN-SLIDE-3PANEL-4200x2100", "offset_mm": split_rx + max(300, ((W - split_rx) - suite_win_w) // 2), "width_mm": suite_win_w, "height_mm": 1800, "sill_height_mm": 650})
        else:
            rr_d = (y_b1 - 200) - (y_mid2 + 50)
            rr_rect = [200, y_mid2 + 50, W - 400, rr_d]
            if rear_wc:
                # WC strip on the stair side (east), full rear-zone depth; the room keeps the corridor side so its
                # door stays clear of the mid-landing. WC door opens from the room (ASSUMED, flagged in summary).
                from .design_rules import load_design_rules as _ldr
                wc_w = int(_ldr()["wc_min_clear_width_mm"]) + 100
                wc_x0 = (W - 200) - wc_w
                rr_rect = [200, y_mid2 + 50, wc_x0 - 300, rr_d]
                spaces.append({"id": f"SP-{sid}-WC1", "storey_id": sid, "name": f"Khu WC T{idx_f}", "kind": "wc", "rect_mm": [wc_x0, y_mid2 + 50, wc_w, rr_d], "status": st_flag})
                walls.append({"id": f"W-{sid}-WC-SIDE", "storey_id": sid, "start_mm": [wc_x0 - 50, y_mid2], "end_mm": [wc_x0 - 50, y_b1 - 100], "thickness_mm": 100, "assembly_id": "WALL_WC_100"})
                openings.append({"id": f"D-{sid}-WC1", "storey_id": sid, "host_wall_id": f"W-{sid}-WC-SIDE", "kind": "door", "sku": "DOOR-WC-ALU-750x2100", "offset_mm": max(200, rr_d - 1000), "width_mm": 750, "height_mm": 2100, "swing_dir": "in_pos"})
                _wc_tmp_spec = {"project_id": params.get("project_id") or "AA-PROJ", "storeys": storeys, "spaces": spaces, "walls": walls, "openings": openings}
                from . import spatial_solver as _ss_wc
                _wc_res = _ss_wc.solve_wc_sanitary_layout(_wc_tmp_spec, sid, f"SP-{sid}-WC1", id_prefix=f"FX-{sid}-WC", shower_id=f"FX-SP-{sid}-WC1-SHOWER")
                if _wc_res.get("fixtures"):
                    fixtures.extend(_wc_res["fixtures"])
                else:
                    fixtures.extend([
                        {"id": f"FX-{sid}-WC-T", "storey_id": sid, "space_id": f"SP-{sid}-WC1", "sku": "SAN-TOILET-1PC-305", "pos_mm": [wc_x0 + wc_w // 2, y_mid2 + 410, z_fl], "rot_deg": 180},
                        {"id": f"FX-{sid}-WC-B", "storey_id": sid, "space_id": f"SP-{sid}-WC1", "sku": "SAN-BASIN-CABINET-600", "pos_mm": [wc_x0 + wc_w - 245, y_mid2 + 50 + rr_d // 2, z_fl], "rot_deg": 270},
                    ])
            spaces.append({"id": f"SP-{sid}-REAR", "storey_id": sid, "name": rr_name, "kind": rr_kind, "rect_mm": rr_rect, "status": st_flag})
            _place_room_furniture(fixtures, sid, f"SP-{sid}-REAR", rr_rect, z_fl, rr_furn)

            walls.append({"id": f"W-{sid}-REAR-DIV", "storey_id": sid, "start_mm": [200, y_mid2], "end_mm": [W - 200, y_mid2], "thickness_mm": 100, "assembly_id": "WALL_INT_100"})
            openings.append({"id": f"D-{sid}-REAR-RM", "storey_id": sid, "host_wall_id": f"W-{sid}-REAR-DIV", "kind": "door", "sku": "DOOR-WOOD-1PANEL-900x2200", "offset_mm": max((wc_x_end - 200) + 120, cur_hall_x - 200 + 60), "width_mm": 900, "height_mm": 2200})

        if is_fnb_type and floors >= 2 and not is_central_highrise:
            # F&B BOH vertical dumbwaiter food lift separating hot food trays from customer staircase
            fixtures.append({
                "id": f"FX-{sid}-DUMBWAITER",
                "storey_id": sid,
                "space_id": f"SP-{sid}-REAR",
                "sku": "LIFT-DUMBWAITER-50KG",
                "pos_mm": [560, y_mid2 + 520, z_fl],
                "rot_deg": 0,
                "include_boq": (idx_f == 1),
            })

        if is_central_highrise:
            pass
        elif wc_cnt == 2 and core_d >= 3200:
            spaces.append({"id": f"SP-{sid}-WC1", "storey_id": sid, "name": f"WC 1 T{idx_f}", "kind": "wc", "rect_mm": [200, y_mid1 + 50, wc_x_end - 250, 1550], "status": st_flag})
            spaces.append({"id": f"SP-{sid}-WC2", "storey_id": sid, "name": f"WC 2 T{idx_f}", "kind": "wc", "rect_mm": [200, y_mid1 + 1700, wc_x_end - 250, core_d - 1750], "status": st_flag})
            if fzone != "split_terrace_room":
                walls.append({"id": f"W-{sid}-FRONT-DIV", "storey_id": sid, "start_mm": [200, y_mid1], "end_mm": [W - 200, y_mid1], "thickness_mm": 100, "assembly_id": "WALL_INT_100"})
                openings.append({"id": f"D-{sid}-FRONT-DOOR", "storey_id": sid, "host_wall_id": f"W-{sid}-FRONT-DIV", "kind": "door", "sku": "DOOR-WOOD-1PANEL-900x2200", "offset_mm": max((wc_x_end - 200) + 120, cur_hall_x - 200 + 60), "width_mm": 900, "height_mm": 2200, "swing_dir": "in_neg"})
                openings.append({"id": f"D-{sid}-WC1", "storey_id": sid, "host_wall_id": f"W-{sid}-FRONT-DIV", "kind": "door", "sku": "DOOR-WC-ALU-750x2100", "offset_mm": min(1100, wc_x_end - 900), "width_mm": 750, "height_mm": 2100, "swing_dir": "in_pos"})
            walls.append({"id": f"W-{sid}-WC-MID", "storey_id": sid, "start_mm": [200, y_mid1 + 1650], "end_mm": [wc_x_end, y_mid1 + 1650], "thickness_mm": 100, "assembly_id": "WALL_WC_100"})
            walls.append({"id": f"W-{sid}-WC-SIDE", "storey_id": sid, "start_mm": [wc_x_end, y_mid1], "end_mm": [wc_x_end, y_mid2], "thickness_mm": 100, "assembly_id": "WALL_WC_100"})
            openings.append({"id": f"D-{sid}-WC2", "storey_id": sid, "host_wall_id": f"W-{sid}-REAR-DIV", "kind": "door", "sku": "DOOR-WC-ALU-750x2100", "offset_mm": min(1100, wc_x_end - 900), "width_mm": 750, "height_mm": 2100, "swing_dir": "in_neg"})
            _wc_tmp_spec = {"project_id": params.get("project_id") or "AA-PROJ", "storeys": storeys, "spaces": spaces, "walls": walls, "openings": openings}
            from . import spatial_solver as _ss_wc
            for _wc_suf in ("WC1", "WC2"):
                _wr = _ss_wc.solve_wc_sanitary_layout(_wc_tmp_spec, sid, f"SP-{sid}-{_wc_suf}", id_prefix=f"FX-{sid}-{_wc_suf}", shower_id=f"FX-SP-{sid}-{_wc_suf}-SHOWER")
                if _wr.get("fixtures"):
                    for _wf in _wr["fixtures"]:
                        _wf["pos_mm"][2] = z_fl
                    fixtures.extend(_wr["fixtures"])
                else:
                    _wy_b = (y_mid1 + 1220) if _wc_suf == "WC1" else (y_mid2 - 420)
                    fixtures.extend([
                        {"id": f"FX-{sid}-{_wc_suf}-T", "storey_id": sid, "space_id": f"SP-{sid}-{_wc_suf}", "sku": "SAN-TOILET-1PC-305", "pos_mm": [600, _wy_b, z_fl], "rot_deg": 0},
                        {"id": f"FX-{sid}-{_wc_suf}-B", "storey_id": sid, "space_id": f"SP-{sid}-{_wc_suf}", "sku": "SAN-BASIN-CABINET-600", "pos_mm": [min(wc_x_end - 420, 1750), _wy_b + 100, z_fl], "rot_deg": 0},
                    ])
        elif wc_cnt == 1:
            wc_w = wc_x_end - 250
            usable_core_d = max(1600, core_d - 100)
            wc_d_req = int((_cpsat_zones or {}).get("wc_d_mm") or usable_core_d)
            rem_aux_d = usable_core_d - wc_d_req
            # Zero-dead-void rule: either snap WC flush to core rear divider (`W-*-REAR-DIV`),
            # or carve a full functional Utility/Closet (`SP-{sid}-AUX`) occupying the exact remainder!
            if rem_aux_d < 1100:
                wc_d = usable_core_d
                aux_d = 0
            else:
                wc_d = max(1600, min(usable_core_d - 1100, wc_d_req))
                aux_d = usable_core_d - wc_d - 100
            spaces.append({"id": f"SP-{sid}-WC1", "storey_id": sid, "name": f"Khu WC T{idx_f}", "kind": "wc", "rect_mm": [200, y_mid1 + 50, wc_w, wc_d], "status": st_flag})
            if fzone != "split_terrace_room":
                if idx_f <= 2 and fr_kind == "dining_shop":
                    screen_ext = 900 if (is_fnb_type and W >= 4500) else 0
                    walls.append({"id": f"W-{sid}-WC-FRONT", "storey_id": sid, "start_mm": [200, y_mid1], "end_mm": [wc_x_end + screen_ext, y_mid1], "thickness_mm": 100, "assembly_id": "WALL_WC_100"})
                    if screen_ext > 0:
                        has_wc_vestibule = True
                        walls.append({"id": f"W-{sid}-WC-SCREEN", "storey_id": sid, "start_mm": [wc_x_end + screen_ext, y_mid1], "end_mm": [wc_x_end + screen_ext, y_mid1 + 450], "thickness_mm": 100, "assembly_id": "WALL_INT_100"})
                else:
                    walls.append({"id": f"W-{sid}-FRONT-DIV", "storey_id": sid, "start_mm": [200, y_mid1], "end_mm": [W - 200, y_mid1], "thickness_mm": 100, "assembly_id": "WALL_INT_100"})
                    openings.append({"id": f"D-{sid}-FRONT-DOOR", "storey_id": sid, "host_wall_id": f"W-{sid}-FRONT-DIV", "kind": "door", "sku": "DOOR-WOOD-1PANEL-900x2200", "offset_mm": max((wc_x_end - 200) + 120, cur_hall_x - 200 + 60), "width_mm": 900, "height_mm": 2200, "swing_dir": "in_neg"})
                    has_wc_vestibule = True
            walls.append({"id": f"W-{sid}-WC-SIDE", "storey_id": sid, "start_mm": [wc_x_end, y_mid1], "end_mm": [wc_x_end, y_mid2], "thickness_mm": 100, "assembly_id": "WALL_WC_100"})
            openings.append({"id": f"D-{sid}-WC1", "storey_id": sid, "host_wall_id": f"W-{sid}-WC-SIDE", "kind": "door", "sku": "DOOR-WC-ALU-750x2100", "offset_mm": 200, "width_mm": 750, "height_mm": 2100, "swing_dir": "in_pos"})
            if aux_d >= 1000:
                y_aux_wall = y_mid1 + 50 + wc_d + 50
                walls.append({"id": f"W-{sid}-WC-BACK", "storey_id": sid, "start_mm": [200, y_aux_wall], "end_mm": [wc_x_end, y_aux_wall], "thickness_mm": 100, "assembly_id": "WALL_WC_100"})
                aux_kind = "utility" if idx_f == 1 else "closet"
                aux_name = f"Kho / Giặt phơi T{idx_f}" if idx_f == 1 else f"Phòng thay đồ / Kho T{idx_f}"
                spaces.append({"id": f"SP-{sid}-AUX", "storey_id": sid, "name": aux_name, "kind": aux_kind, "rect_mm": [200, y_aux_wall + 50, wc_w, (y_mid2 - 50) - (y_aux_wall + 50)], "status": st_flag})
                aux_door_off = min(max(200, (y_aux_wall + 180) - y_mid1), max(200, (y_mid2 - y_mid1) - 900))
                openings.append({"id": f"D-{sid}-AUX", "storey_id": sid, "host_wall_id": f"W-{sid}-WC-SIDE", "kind": "door", "sku": "DOOR-WOOD-1PANEL-800x2100", "offset_mm": aux_door_off, "width_mm": 750, "height_mm": 2100, "swing_dir": "in_pos"})
            _wc_tmp_spec = {"project_id": params.get("project_id") or "AA-PROJ", "storeys": storeys, "spaces": spaces, "walls": walls, "openings": openings}
            from . import spatial_solver as _ss_wc
            _wc_res = _ss_wc.solve_wc_sanitary_layout(_wc_tmp_spec, sid, f"SP-{sid}-WC1", id_prefix=f"FX-{sid}-WC", shower_id=f"FX-SP-{sid}-WC1-SHOWER")
            if _wc_res.get("fixtures"):
                for _wf in _wc_res["fixtures"]:
                    _wf["pos_mm"][2] = z_fl
                fixtures.extend(_wc_res["fixtures"])
            else:
                wc_fx_x = max(480, min(680, 200 + wc_w // 3))
                fixtures.extend([
                    {"id": f"FX-{sid}-WC-T", "storey_id": sid, "space_id": f"SP-{sid}-WC1", "sku": "SAN-TOILET-1PC-305", "pos_mm": [wc_fx_x, y_mid1 + 50 + wc_d - 360, z_fl], "rot_deg": 0},
                    {"id": f"FX-{sid}-WC-B", "storey_id": sid, "space_id": f"SP-{sid}-WC1", "sku": "SAN-BASIN-CABINET-600", "pos_mm": [wc_fx_x + 560, y_mid1 + 50 + wc_d - 245, z_fl], "rot_deg": 0},
                ])
        else:
            if fzone != "split_terrace_room":
                walls.append({"id": f"W-{sid}-FRONT-DIV", "storey_id": sid, "start_mm": [200, y_mid1], "end_mm": [W - 200, y_mid1], "thickness_mm": 100, "assembly_id": "WALL_INT_100"})
                openings.append({"id": f"D-{sid}-FRONT-DOOR", "storey_id": sid, "host_wall_id": f"W-{sid}-FRONT-DIV", "kind": "door", "sku": "DOOR-WOOD-1PANEL-900x2200", "offset_mm": cur_hall_x + 150, "width_mm": 900, "height_mm": 2200, "swing_dir": "in_neg"})

        # Rear wall windows & ground back door
        back_win_sku = "WIN-CURTAINWALL-BAY-4400x2800" if is_central_highrise else "WIN-REAR-2PANEL-1800x1400"
        back_win_w = min(int(W * 0.86), W - 1000) if is_central_highrise else min(1800, max(1100, (int(x_axes[len(x_axes) // 2]["coord_mm"]) - 1400) if (typ["id"] == "villa" and W >= 10400 and len(x_axes) >= 3) else (W - 2000)))
        openings.append({
            "id": f"W-{sid}-BACK",
            "storey_id": sid,
            "host_wall_id": f"W-{sid}-REAR",
            "kind": "window",
            "sku": back_win_sku,
            "offset_mm": (W - back_win_w) // 2 if is_central_highrise else 900,
            "width_mm": back_win_w,
            "height_mm": min(2850, h_st - 550) if is_central_highrise else 1400,
            "sill_height_mm": 250 if is_central_highrise else 900,
        })
        if idx_f == 1 and W >= 3800:
            back_door_off = (int(x_axes[len(x_axes) // 2]["coord_mm"]) - 1250) if (typ["id"] == "villa" and W >= 10400 and len(x_axes) >= 3) else (W - 1400)
            back_off = max(2900, back_door_off)
            if rear_wc:  # keep the back door inside the room, not the WC strip
                back_off = min(back_off, rr_rect[0] + rr_rect[2] - 1000)
            openings.append({"id": "D-F1-BACK", "storey_id": "F1", "host_wall_id": "W-F1-REAR", "kind": "door", "sku": "DOOR-REAR-ALU-900x2200", "offset_mm": back_off, "width_mm": 900, "height_mm": 2200})

        # Compositional Facade Elements on this storey
        # Note: On F1 a signboard sits above the ground shopfront (`z_top`); on upper floors F2+ a spandrel signboard sits at floor level (`z_fl`) below the window sill!
        if is_central_highrise:
            z_cursor = z_top
            continue
        sb_txt = str(sp_plan.get("signboard_text") or (params.get("signboard_text") if idx_f == 1 and not any_signboard and not any(str(x.get("signboard_text") or "").strip() for x in storey_plans) else "") or "").strip()
        has_pl = bool(sp_plan.get("planter_hedge", False))
        if sb_txt:
            any_signboard = sb_txt
            z_sb_ref = z_top if idx_f == 1 else z_fl
            # Also check if next storey (`F2`) marked `planter_hedge: true` right atop this F1 signboard!
            next_pl = bool(idx_f < floors and storey_plans[idx_f].get("planter_hedge", False))
            comb_pl = has_pl or next_pl
            facade_elements.append({
                "id": f"FAC-{sid}-SIGNAGE",
                "storey_id": sid,
                "kind": "signage_planter" if comb_pl else "signage_box",
                "text": sb_txt,
                "dentils": bool(sp_plan.get("signboard_dentils", True)),
                "has_planter": comb_pl,
                "name": f"Hộp biển hiệu mặt tiền '{sb_txt}'" + (" kết hợp bồn cây chống thấm" if comb_pl else ""),
                "work_code": "SIGNAGE_PLANTER_BOX_SET",
                "qty": 1,
                "unit": "hệ",
                "bbox_min_mm": [-40, y_b0 - 480, z_sb_ref - 820],
                "bbox_max_mm": [W + 40, y_b0 + 40, z_sb_ref + 280],
                "status": "VERIFIED",
            })
        elif has_pl:
            # Check if previous storey's signage_planter already covers this spandrel band!
            prev_covered = any(fe.get("has_planter") and abs(fe["bbox_max_mm"][2] - (z_fl + 280)) < 500 for fe in facade_elements)
            if not prev_covered:
                facade_elements.append({
                    "id": f"FAC-{sid}-PLANTER",
                    "storey_id": sid,
                    "kind": "planter_hedge",
                    "has_planter": True,
                    "dentils": False,
                    "name": f"Bồn cây xanh composite chống thấm mặt tiền Tầng {idx_f}",
                    "work_code": "WATERPROOF_WC_ROOF_M2",
                    "qty": round(((W - 400) / 1000.0) * 0.55, 2),
                    "unit": "m2",
                    "bbox_min_mm": [200, y_b0 - 320, z_fl - 120],
                    "bbox_max_mm": [W - 200, y_b0 + 80, z_fl + 340],
                    "status": "VERIFIED",
                })

        if sp_plan.get("wood_soffit"):
            sx0, sx1 = (240, int(W * 0.48)) if (fzone == "split_terrace_room" and str(sp_plan.get("terrace_side") or "left").lower() != "right") else (
                (int(W * 0.52), W - 240) if fzone == "split_terrace_room" else (360, W - 360)
            )
            sy1 = y_b0 + (2600 if fzone == "split_terrace_room" else 1500)
            sz_sof = (z_top - 920) if (idx_f == 1 and sb_txt) else (z_top - 360)
            facade_elements.append({
                "id": f"FAC-{sid}-SOFFIT",
                "storey_id": sid,
                "kind": "wood_soffit",
                "name": f"Trần ốp thanh gỗ nhựa chống ẩm Tầng {idx_f}",
                "work_code": "WOOD_CEILING_SOFFIT_M2",
                "qty": round(((sx1 - sx0) / 1000.0) * ((sy1 - y_b0) / 1000.0), 2),
                "unit": "m2",
                "bbox_min_mm": [sx0, y_b0 - 40, sz_sof],
                "bbox_max_mm": [sx1, sy1, sz_sof + 60],
                "status": "VERIFIED",
            })

        n_lamps = max(0, min(6, int(sp_plan.get("pendant_lamps") or 0)))
        if n_lamps > 0:
            sp_target = f"SP-{sid}-BALCONY" if fzone in ("recessed_balcony", "recessed_loggia") else f"SP-{sid}-FRONT"
            st_beams_now = [b for b in beams if b.get("storey_id") == sid]
            max_st_bh = max([int((b.get("size_mm") or [200, 350])[1]) for b in st_beams_now] + [350])
            z_lamp = min((z_top - 940) if (idx_f == 1 and sb_txt) else (z_top - 380), z_top - max_st_bh - 390)
            y_lamp = y_b0 + (580 if fzone in ("recessed_balcony", "recessed_loggia") else 420)
            x_lamp = W // 2
            if any(abs(x_lamp - int(xa["coord_mm"])) < 380 for xa in x_axes) and len(x_axes) >= 2:
                x_lamp = (int(x_axes[0]["coord_mm"]) + int(x_axes[1]["coord_mm"])) // 2
            fixtures.append({
                "id": f"FX-{sid}-PENDANTS",
                "storey_id": sid,
                "space_id": sp_target,
                "sku": "LIGHT-RATTAN-PENDANT-420",
                "qty": n_lamps,
                "pos_mm": [x_lamp, y_lamp, z_lamp],
                "rot_deg": 0,
            })

        lv_zone = str(sp_plan.get("louver_screen") or "none").strip().lower()
        if lv_zone in ("full", "left", "right"):
            lx0 = 380 if lv_zone in ("full", "left") else (int(W * 0.48) + 40)
            lx1 = (W - 380) if lv_zone in ("full", "right") else (int(W * 0.52) - 40)
            facade_elements.append({
                "id": f"FAC-{sid}-LOUVERS",
                "storey_id": sid,
                "kind": "louver_screen",
                "blades": max(8, round((lx1 - lx0) / 130.0)),
                "name": f"Hệ lam đứng chắn nắng mặt tiền Tầng {idx_f}",
                "work_code": "F4_TIMBER_LOUVER_M2",
                "qty": round(((lx1 - lx0) / 1000.0) * ((h_st + 120) / 1000.0), 2),
                "unit": "m2",
                "bbox_min_mm": [lx0, y_b0 + 20, z_fl + 120],
                "bbox_max_mm": [lx1, y_b0 + 160, z_top + 180],
                "status": "VERIFIED",
            })

        pg_zone = str(sp_plan.get("pergola_canopy") or "none").strip().lower()
        if pg_zone in ("full", "left", "right"):
            px0 = 60 if pg_zone in ("full", "left") else int(W * 0.50)
            px1 = (W - 60) if pg_zone in ("full", "right") else int(W * 0.49)
            facade_elements.append({
                "id": f"FAC-{sid}-PERGOLA",
                "storey_id": sid,
                "kind": "pergola",
                "rafters": max(10, round((px1 - px0) / 95.0)),
                "name": f"Hệ giàn Pergola chắn nắng sân thượng Tầng {idx_f}",
                "work_code": "F4_PERGOLA_CANOPY_M2",
                "qty": round(((px1 - px0) / 1000.0) * 2.20, 2),
                "unit": "m2",
                "bbox_min_mm": [px0, y_b0 - 400, z_top + 80],
                "bbox_max_mm": [px1, y_b0 + 2150, z_top + 280],
                "status": "VERIFIED",
            })

        z_cursor = z_top

    # Roof Storey, Roof Slab, Skylight / Pitched Roof & Solar MEP
    z_rf = z_cursor
    storeys.append({"id": "ROOF", "name": f"Tầng Mái (+{z_rf/1000:.2f}m)", "height_mm": 900, "is_roof": True})
    rf_y0 = (y_b0 + 250) if (roof_style == "pitched_tile") else ((y_b0 + 250) if top_zone == "split_terrace_room" else y_b0)
    rf_voids = [[void_x, y_mid1 + 450, 1200, 2200]] if has_atrium else []
    slabs.append({"id": "SLAB-ROOF", "storey_id": "ROOF", "rect_mm": [0, rf_y0, W, y_b1 - rf_y0], "thickness_mm": 120, "void_rects_mm": rf_voids, "status": st_flag})
    walls.extend([
        {"id": "W-ROOF-PARAPET-E", "storey_id": "ROOF", "start_mm": [W - 100, y_b0], "end_mm": [W - 100, y_b1], "thickness_mm": 150, "height_mm": 900, "assembly_id": "WALL_PARAPET_150", "is_exterior": True},
        {"id": "W-ROOF-PARAPET-W", "storey_id": "ROOF", "start_mm": [100, rf_y0], "end_mm": [100, y_b1], "thickness_mm": 150, "height_mm": 600, "assembly_id": "WALL_PARAPET_150", "is_exterior": True},
    ])

    if roof_style == "pitched_tile":
        ridge_h = max(1400, min(2600, int(W * 0.34)))
        facade_elements.append({
            "id": "ROOF-PITCHED-TILE",
            "storey_id": "ROOF",
            "kind": "pitched_roof",
            "name": "Hệ mái dốc vì kèo thép nhẹ lợp ngói chống nóng",
            "work_code": "PITCHED_ROOF_TILE_M2",
            "qty": round(((W + 600) / 1000.0) * ((y_b1 - rf_y0 + 600) / 1000.0) * 1.18, 2),
            "unit": "m2",
            "bbox_min_mm": [-300, rf_y0 - 350, z_rf + 120],
            "bbox_max_mm": [W + 300, y_b1 + 300, z_rf + 120 + ridge_h],
            "status": "VERIFIED",
        })
    elif has_atrium:
        facade_elements.append({
            "id": "ROOF-SKYLIGHT-GLASS",
            "storey_id": "ROOF",
            "kind": "skylight",
            "name": "Mái kính cường lực 10mm lấy sáng & thông gió đối lưu Giếng trời",
            "work_code": "SKYLIGHT_TEMPERED_GLASS_M2",
            "qty": 4.2,
            "unit": "m2",
            "bbox_min_mm": [void_x - 200, y_mid1 + 250, z_rf + 20],
            "bbox_max_mm": [void_x + 1400, y_mid1 + 2850, z_rf + 160],
            "status": "VERIFIED",
        })
    elif is_central_highrise:
        h_f1 = int(storeys[0]["height_mm"]) if storeys else 4800
        facade_elements.extend([
            {
                "id": "FAC-F1-CANOPY",
                "storey_id": "F1",
                "kind": "entry_canopy",
                "name": "Mái sảnh đón thép hộp sơn tĩnh điện & kính cường lực mặt tiền T1",
                "work_code": "F4_PERGOLA_CANOPY_M2",
                "qty": round(((W * 0.64) / 1000.0) * 3.32, 2),
                "unit": "m2",
                "bbox_min_mm": [int(W * 0.18), y_b0 - 3200, h_f1 - 480],
                "bbox_max_mm": [int(W * 0.82), y_b0 + 120, h_f1 - 120],
                "status": "VERIFIED",
            },
            {
                "id": "FAC-ROOF-CROWN",
                "storey_id": "ROOF",
                "kind": "tower_crown",
                "name": "Hệ vương miện lam nhôm kiến trúc & màn che kỹ thuật tầng mái",
                "work_code": "F4_TIMBER_LOUVER_M2",
                "qty": round((2.0 * ((W + build_d) / 1000.0)) * 2.6, 2),
                "unit": "m2",
                "bbox_min_mm": [0, y_b0, z_rf + 120],
                "bbox_max_mm": [W, y_b1, z_rf + 2720],
                "status": "VERIFIED",
            },
        ])

    fixtures.append({"id": "FX-ROOF-MEP", "storey_id": "ROOF", "sku": "MEP-ROOF-WATER-SOLAR", "pos_mm": [min(1600, W // 2), y_mid2 + 1800, z_rf], "rot_deg": 0})

    proj_name = str(params.get("name") or "").strip() or f"Công trình {floors} tầng ({W/1000:.1f}x{D/1000:.1f}m)"
    y_axes = [{"label": "1", "coord_mm": y_b0 + 100}, {"label": "2", "coord_mm": y_mid1}, {"label": "3", "coord_mm": y_mid2}, {"label": "4", "coord_mm": y_b1 - 100}]
    if rear_sb >= 800:
        y_axes.append({"label": "5", "coord_mm": D})
    # Structural grid option (KTS + KS kết cấu): "short_span" adds an intermediate axis in the deep front/rear office
    # zones of a central-core tower (≈5.4 m spans, shallower beams, columns inside the floor plate) instead of the
    # column-free ≈10.8 m long span.
    structural_grid = str(params.get("structural_grid") or "long_span").strip().lower()
    if is_central_highrise and structural_grid == "short_span":
        extra = []
        for a, b in ((y_b0 + 100, y_mid1), (y_mid2, y_b1 - 100)):
            if b - a >= 8000:
                extra.append({"label": "?", "coord_mm": int(round((a + b) / 2.0 / 50.0) * 50)})
        y_axes = sorted(y_axes + extra, key=lambda g: g["coord_mm"])
        for i, g in enumerate(y_axes):
            g["label"] = str(i + 1)

    estate_site, landscape_elements = synthesize_estate_landscape(
        eff_params, W, D, project_id=project_id, elderly_friendly=elderly_mode
    )
    site_label = (
        f"Khu đất sân vườn {estate_site['lot_area_m2']:,.0f}m² (Khối nhà {W/1000:.1f}x{D/1000:.1f}m)"
        if estate_site else f"Khu đất {W/1000:.1f}x{D/1000:.1f}m"
    )
    mep_shafts = [
        {
            "id": "SHAFT-WET-01",
            "rect_mm": [hr_wc_x0 + 100, y_mid2 - 550, 600, 450] if is_central_highrise else [200, y_mid2 - 350, 550, 300],
            "status": "VERIFIED",
        }
    ]
    if is_central_highrise:
        mep_shafts.append({"id": "SHAFT-HVAC-01", "rect_mm": [hr_hall_x1 - 750, y_mid2 - 650, 600, 550], "status": "VERIFIED"})
    elif (btype in ("restaurant", "cafe") or typ["id"] == "fnb_shophouse") and floors >= 2:
        mep_shafts.append({"id": "SHAFT-EXHAUST-01", "rect_mm": [200, y_b1 - 650, 450, 450], "status": "VERIFIED"})

    open_kitchen_report = apply_open_kitchen(typ, walls, openings, fixtures, spaces, stairs)

    spec = {
        "project_id": project_id,
        "name": proj_name,
        "building_type": btype,
        "typology_id": typ["id"],
        "mixed_use": bool(is_mixed_use),
        "layout_strategy": typ.get("layout_strategy", "tube_3zone"),
        "core_strategy": core_strategy,
        "facade_profile": str(params.get("facade_profile") or ("unitized_curtain_wall" if is_central_highrise else "standard_punched")),
        "structural_grid": str(params.get("structural_grid") or "long_span").strip().lower() if is_central_highrise else None,
        "workflow_profile": str(params.get("workflow_profile") or ("international_highrise" if (is_central_highrise or floors >= 8) else "studio_pro")),
        "has_wc_vestibule": has_wc_vestibule,
        "elderly_friendly": elderly_mode,
        "signboard_text": any_signboard,
        "palette": palette,
        "currency": "VND",
        "source_id": "DEMO-VN-2026Q4-NOT-OFFICIAL-QUOTE",
        "site": {
            "name": site_label,
            "width_mm": W,
            "depth_mm": D,
            "front_setback_mm": front_sb,
            "rear_setback_mm": rear_sb,
            "north_angle_deg": float(params.get("north_angle_deg") or 0.0),
            "status": st_flag,
        },
        "grids": {
            "x_axes": x_axes,
            "y_axes": y_axes,
        },
        "storeys": storeys,
        "mep_shafts": mep_shafts,
        "slabs": slabs,
        "spaces": spaces,
        "columns": columns,
        "beams": beams,
        "walls": walls,
        "openings": openings,
        "stairs": stairs,
        "railings": railings,
        "facade_elements": facade_elements,
        "fixtures": fixtures,
        "open_kitchen": open_kitchen_report,
        "estate_site": estate_site,
        "landscape_elements": landscape_elements,
        "epistemic_registry": [
            {"item": "site_dimensions_and_program", "status": st_flag, "note": f"Khu đất {W/1000:.1f}x{D/1000:.1f}m, quy mô {floors} tầng."},
            {"item": "facade_composition_and_palette", "status": "ASSUMED", "note": "Tổng hợp hình học mặt tiền & công năng trực tiếp từ mô tả / ảnh tham chiếu."},
            {"item": "structural_column_beam_sizes", "status": "ASSUMED", "note": "Tiết diện cột/dầm/sàn/móng được sơ bộ theo tải (struct_presize: A=k·N/Rb, h≥L/12, t≥L/35) — vẫn là giả định khái niệm; kỹ sư kết cấu phải lập mô hình, tính toán & thẩm tra."},
            {"item": "rebar_schedule_and_deep_foundation", "status": "MISSING", "note": "Chưa có khảo sát địa chất và bảng thống kê cốt thép (BBS); giữ trạng thái Null != 0 trong dự toán."},
        ],
    }
    if isinstance(params.get("subsystems"), list):
        spec["subsystems"] = params["subsystems"]
    else:
        mand_src = (adaptive_brief.get("mandatory_subsystems") if adaptive_brief is not None else None) or (typ.get("mandatory_subsystems") or [])
        auto_subs = [
            {"id": sid_sub, "enabled": True}
            for sid_sub in mand_src
            if sid_sub not in ("power_lighting_core", "plumbing_drain_core")
        ]
        if auto_subs:
            spec["subsystems"] = auto_subs
        if adaptive_brief is not None:
            spec["adaptive_brief_summary"] = {
                "typology_id": adaptive_brief.get("typology_id", typ["id"]),
                "typology_name_vi": adaptive_brief.get("typology_name_vi", typ.get("name_vi", "")),
                "applicable_codes_vn": adaptive_brief.get("applicable_codes_vn") or [],
                "case_specific_adaptations": adaptive_brief.get("case_specific_adaptations") or [],
            }
    if elderly_mode:
        subs_list = list(spec.get("subsystems") or [])
        if not any((s == "universal_elderly_access" if isinstance(s, str) else s.get("id") == "universal_elderly_access") for s in subs_list):
            subs_list.append({"id": "universal_elderly_access", "enabled": True})
        spec["subsystems"] = subs_list
    spec = propagate_spec(spec)
    from .stair_studio import upgrade_spec_vertical_circulation
    spec = upgrade_spec_vertical_circulation(spec)
    if (not is_central_highrise) and has_stair_skylight and (spec.get("stairs") or []):
        # Compact stairwell skylight (`Giếng trời thông tầng`) on narrow shophouses: placed strictly inside
        # the stairwell opening, and shape upper-storey hall polygons cleanly around it (0 overlap, 0 corridor loss).
        st0_r = [float(v) for v in spec["stairs"][0]["rect_mm"][:4]]
        vx = int(st0_r[0] + 150)
        vy = int(st0_r[1] + 200)
        vw = max(550, int(st0_r[2] - 300))
        vd = max(900, int(st0_r[3] - 400))
        for st in (spec.get("storeys") or [])[1:]:
            if st.get("is_roof"):
                continue
            sid_v = st["id"]
            hall_sp = next((sp for sp in spec.get("spaces") or [] if sp.get("storey_id") == sid_v and sp.get("kind") == "stair_hall"), None)
            if hall_sp and hall_sp.get("rect_mm"):
                hx, hy, hw, hd = [int(v) for v in hall_sp["rect_mm"][:4]]
                if vx > hx + 550 and vy >= hy + 40 and vx < hx + hw - 200:
                    vw_fit = min(vw, (hx + hw) - vx)
                    vd_fit = min(vd, (hy + hd) - vy - 20)
                    if vy + vd_fit + 40 < hy + hd:
                        hall_sp["polygon_mm"] = [
                            [hx, hy],
                            [hx + hw, hy],
                            [hx + hw, vy - 20],
                            [vx - 20, vy - 20],
                            [vx - 20, vy + vd_fit + 20],
                            [hx + hw, vy + vd_fit + 20],
                            [hx + hw, hy + hd],
                            [hx, hy + hd],
                        ]
                    else:
                        hall_sp["polygon_mm"] = [
                            [hx, hy],
                            [hx + hw, hy],
                            [hx + hw, vy - 20],
                            [vx - 20, vy - 20],
                            [vx - 20, hy + hd],
                            [hx, hy + hd],
                        ]
                else:
                    vw_fit, vd_fit = vw, vd
            else:
                vw_fit, vd_fit = vw, vd
            if not any(sp.get("storey_id") == sid_v and sp.get("kind") == "void" for sp in spec.get("spaces") or []):
                spec["spaces"].append({
                    "id": f"SP-{sid_v}-VOID",
                    "storey_id": sid_v,
                    "name": "Giếng trời thông tầng",
                    "kind": "void",
                    "rect_mm": [vx, vy, vw_fit, vd_fit],
                    "status": "VERIFIED",
                })
        if roof_style != "pitched_tile":
            rf_slab = next((s for s in spec.get("slabs") or [] if s.get("id") == "SLAB-ROOF"), None)
            if rf_slab is not None:
                rf_slab.setdefault("void_rects_mm", []).append([vx, vy, vw, vd])
            if not any(fe.get("kind") == "skylight" for fe in spec.get("facade_elements") or []):
                spec["facade_elements"].append({
                    "id": "ROOF-SKYLIGHT-GLASS",
                    "storey_id": "ROOF",
                    "kind": "skylight",
                    "name": "Mái kính cường lực 10mm lấy sáng & thông gió đối lưu Giếng trời",
                    "work_code": "SKYLIGHT_TEMPERED_GLASS_M2",
                    "qty": round((vw * vd) / 1e6, 2),
                    "unit": "m2",
                    "bbox_min_mm": [vx - 150, vy - 150, z_rf + 20],
                    "bbox_max_mm": [vx + vw + 150, vy + vd + 150, z_rf + 160],
                    "status": "VERIFIED",
                })
    if not is_central_highrise:
        _place_wet_shaft(spec)
    if core_fit and core_fit["decisions"]:
        spec.setdefault("vertical_circulation_summary", {})["core_fit_decisions"] = list(core_fit["decisions"])
    if params.get("interior_studio") or params.get("interior_style"):
        from .interior_studio import synthesize_interior_studio
        st_hint = str(params.get("interior_style") or (params["interior_studio"].get("style_id") if isinstance(params.get("interior_studio"), dict) else "") or "")
        spec = synthesize_interior_studio(spec, style_id=st_hint, request_text=proj_name)
    _want_lift = params.get("has_lift") if params.get("has_lift") is not None else (adaptive_brief or {}).get("has_lift")
    _want_recep = params.get("has_reception") if params.get("has_reception") is not None else (adaptive_brief or {}).get("has_reception")
    if _want_lift or _want_recep:
        from .lift_reception import provide_lift, provide_reception
        if _want_recep:
            provide_reception(spec)
        if _want_lift:
            provide_lift(spec)
    # Furnish bedrooms with wardrobe + desk (placed safely using wall-flush clash-free candidates)
    from . import furnish as _fn
    try:
        from . import arch_checks as _ac
    except ImportError:
        _ac = None
    from .design_rules import load_design_rules as _ldr_bed
    _cat_items = load_catalog()["items"]
    _r_bed = _ldr_bed()
    for sp in spec.get("spaces") or []:
        if sp.get("kind") != "bedroom":
            continue
        sp_fx = [fx for fx in (spec.get("fixtures") or []) if fx.get("space_id") == sp["id"]]
        if not any("BED" in str(fx.get("sku") or "") for fx in sp_fx):
            continue
        rx_b, ry_b, rw_b, rd_b = [float(v) for v in sp["rect_mm"]]
        if rw_b < 3600 or rd_b < 3400:
            continue
        st_b = next((s for s in (spec.get("storeys") or []) if s["id"] == sp["storey_id"]), None)
        z_b = float((st_b or {}).get("elevation_mm") or 0.0)
        for tag, cand_sku in (("WARDROBE", "FURN-WARDROBE-GLASS-2400" if rw_b >= 4500 else "FURN-WARDROBE-1600"),
                              ("DESK", "FURN-BEDROOM-DESK-1200")):
            if any(tag in str(fx.get("id") or "") or tag in str(fx.get("sku") or "") for fx in sp_fx):
                continue
            for cx_c, cy_c, rot_c in _fn.candidates(spec, sp["id"], cand_sku):
                fx_new = {"id": f"FX-{sp['id']}-{tag}", "storey_id": sp["storey_id"], "space_id": sp["id"],
                          "sku": cand_sku, "pos_mm": [cx_c, cy_c, z_b], "rot_deg": rot_c}
                spec["fixtures"].append(fx_new)
                if _ac is not None and (_ac.seating_issues(spec, _r_bed, cat_items=_cat_items) or any(
                    _ac.door_swing_issues(spec, op, _r_bed, cat_items=_cat_items)
                    for op in (spec.get("openings") or []) if op.get("storey_id") == sp["storey_id"] and op.get("kind") == "door"
                )):
                    spec["fixtures"].pop()
                    continue
                sp_fx.append(fx_new)
                break
    spec = propagate_spec(spec)
    # Load-based member sizes from the first compile (the planner used to hand out 200x300 columns everywhere)
    from .struct_builder import ensure_structural_framing
    from .struct_presize import presize_structure
    spec = presize_structure(ensure_structural_framing(spec))
    for st in spec.get("storeys") or []:
        if st.get("is_roof"):
            continue
        sid_c = st["id"]
        st_beams = [b for b in (spec.get("beams") or []) if b.get("storey_id") == sid_c]
        _clamp_openings_below_beams(
            [o for o in (spec.get("openings") or []) if o.get("storey_id") == sid_c],
            {w["id"]: w for w in (spec.get("walls") or []) if w.get("storey_id") == sid_c},
            st_beams,
            int(st.get("height_mm") or 3300),
        )
        max_bh_c = max([int((b.get("size_mm") or [200, 350])[1]) for b in st_beams] + [350])
        z_top_c = int(st.get("elevation_mm") or 0) + int(st.get("height_mm") or 3300)
        for fx in spec.get("fixtures") or []:
            if fx.get("storey_id") == sid_c and str(fx.get("id") or "").endswith("-PENDANTS"):
                fx["pos_mm"][2] = min(float(fx["pos_mm"][2]), z_top_c - max_bh_c - 390.0)
    _trim_railings_clear_of_columns(spec)
    _nudge_fixtures_clear_of_columns(spec, _cat_items)
    from .life_safety import apply_life_safety_provisions
    spec = apply_life_safety_provisions(spec)
    if spec.get("subsystems") and spec.get("auto_subsystems") is not False:
        from .subsystems import synthesize_all_subsystems
        spec = synthesize_all_subsystems(spec)
    spec = propagate_spec(spec)
    from . import bim_families, spatial_solver
    spatial_solver.validate_spatial_layout(spec, auto_repair=True)
    for _fx in spec.get("fixtures") or []:
        bim_families.enrich_fixture_metadata(_fx, _cat_items)
    optimize_door_swings(spec)
    return spec


def optimize_door_swings(spec: dict) -> dict:
    """Resolve explicit inward `swing_dir` and corner-hugging clash-free `hinge_side` for every hinged door."""
    from shapely.geometry import Point as _Pt, Polygon as _Poly, box as _box
    from .design_sanity_auditor import _door_sector_poly, _resolve_inward_swing_dir

    cat_items = load_catalog().get("items") or {}
    out_kinds = {"courtyard", "balcony", "terrace", "frontyard", "yard", "porch"}

    def _sector_for(op_d: dict, w: dict, indoor_rects: list, hinge_side: str) -> _Poly | None:
        (ax, ay), (bx, by) = [float(v) for v in w["start_mm"][:2]], [float(v) for v in w["end_mm"][:2]]
        wl = math.hypot(bx - ax, by - ay) or 1.0
        ux, uy = (bx - ax) / wl, (by - ay) / wl
        off = float(op_d.get("offset_mm") or 0.0)
        dw = float(op_d.get("width_mm") or 800.0)
        sku = str(op_d.get("sku") or "")
        sku_d = cat_items.get(sku) or {}
        leaf_w = float(sku_d.get("swing_leaf_width_mm") if sku_d.get("swing_leaf_width_mm") is not None else dw)
        if leaf_w <= 120.0 or "SLIDE" in sku.upper() or dw > 1600.0:
            return None
        p1 = (ax + ux * off, ay + uy * off)
        p2 = (ax + ux * (off + dw), ay + uy * (off + dw))
        sw_base = _resolve_inward_swing_dir(p1, p2, ux, uy, op_d, indoor_rects)
        if hinge_side == "end":
            hx, hy, dux, duy = p2[0], p2[1], -ux, -uy
            sw = "in_neg" if sw_base == "in_pos" else "in_pos"
        else:
            hx, hy, dux, duy = p1[0], p1[1], ux, uy
            sw = sw_base
        nx, ny = (-duy, dux) if sw == "in_pos" else (duy, -dux)
        return _door_sector_poly(hx, hy, dux, duy, nx, ny, leaf_w)

    for st in spec.get("storeys") or []:
        sid = str(st.get("id") or "")
        if st.get("is_roof") or sid.upper() == "ROOF":
            continue
        walls = {str(w["id"]): w for w in (spec.get("walls") or []) if isinstance(w, dict) and w.get("id") and w.get("storey_id") == sid}
        indoor_spaces = [
            s for s in (spec.get("spaces") or [])
            if isinstance(s, dict) and s.get("storey_id") == sid and s.get("rect_mm") and str(s.get("kind") or "").lower() not in out_kinds
        ]
        indoor_rects = [
            _box(float(s["rect_mm"][0]) - 20.0, float(s["rect_mm"][1]) - 20.0, float(s["rect_mm"][0]) + float(s["rect_mm"][2]) + 20.0, float(s["rect_mm"][1]) + float(s["rect_mm"][3]) + 20.0)
            for s in indoor_spaces
        ]
        stair_boxes = [
            _box(float(sr["rect_mm"][0]), float(sr["rect_mm"][1]), float(sr["rect_mm"][0]) + float(sr["rect_mm"][2]), float(sr["rect_mm"][1]) + float(sr["rect_mm"][3]))
            for sr in (spec.get("stairs") or [])
            if sr.get("storey_id") == sid and sr.get("rect_mm")
        ]
        doors = [op for op in (spec.get("openings") or []) if isinstance(op, dict) and op.get("storey_id") == sid and str(op.get("kind") or "").lower() == "door" and op.get("host_wall_id") in walls]
        # 1. Explicit inward `swing_dir` for all doors missing one
        for op in doors:
            w = walls[op["host_wall_id"]]
            (ax, ay), (bx, by) = [float(v) for v in w["start_mm"][:2]], [float(v) for v in w["end_mm"][:2]]
            wl = math.hypot(bx - ax, by - ay) or 1.0
            ux, uy = (bx - ax) / wl, (by - ay) / wl
            off = float(op.get("offset_mm") or 0.0)
            dw = float(op.get("width_mm") or 800.0)
            p1 = (ax + ux * off, ay + uy * off)
            p2 = (ax + ux * (off + dw), ay + uy * (off + dw))
            if str(op.get("swing_dir") or "").lower() not in ("in_pos", "in_neg"):
                op["swing_dir"] = _resolve_inward_swing_dir(p1, p2, ux, uy, op, indoor_rects)

        # 2. Pick corner-hugging & clash-free `hinge_side` (`start`|`end`) for each single hinged door
        locked_sectors: list[_Poly] = []
        for op in doors:
            w = walls[op["host_wall_id"]]
            sku = str(op.get("sku") or "")
            sku_d = cat_items.get(sku) or {}
            dw = float(op.get("width_mm") or 800.0)
            leaf_w = float(sku_d.get("swing_leaf_width_mm") if sku_d.get("swing_leaf_width_mm") is not None else dw)
            if leaf_w <= 120.0 or "SLIDE" in sku.upper() or dw > 1600.0:
                continue
            (ax, ay), (bx, by) = [float(v) for v in w["start_mm"][:2]], [float(v) for v in w["end_mm"][:2]]
            wl = math.hypot(bx - ax, by - ay) or 1.0
            ux, uy = (bx - ax) / wl, (by - ay) / wl
            off = float(op.get("offset_mm") or 0.0)
            p1 = (ax + ux * off, ay + uy * off)
            p2 = (ax + ux * (off + dw), ay + uy * (off + dw))
            sw_base = str(op.get("swing_dir") or "in_pos")
            nx_in, ny_in = (-uy, ux) if sw_base == "in_pos" else (uy, -ux)
            probe_pt = _Pt(0.5 * (p1[0] + p2[0]) + nx_in * 450.0, 0.5 * (p1[1] + p2[1]) + ny_in * 450.0)
            host_sp = next((s for s, rb in zip(indoor_spaces, indoor_rects) if rb.contains(probe_pt)), None)

            def _score_hinge(hs: str) -> tuple[float, float, float]:
                sec = _sector_for(op, w, indoor_rects, hs)
                if sec is None:
                    return (0.0, 0.0, 0.0)
                st_hit = sum(sec.intersection(sb).area for sb in stair_boxes)
                dr_hit = sum(sec.intersection(ls).area for ls in locked_sectors)
                # Prefer hinging closer to the nearest perpendicular wall of the host room (corner-hugging!)
                hx, hy = p2 if hs == "end" else p1
                wall_dist = 9999.0
                if host_sp is not None:
                    rx, ry, rw, rd = [float(v) for v in host_sp["rect_mm"][:4]]
                    if abs(ux) >= abs(uy):
                        wall_dist = min(abs(hx - rx), abs(hx - (rx + rw)))
                    else:
                        wall_dist = min(abs(hy - ry), abs(hy - (ry + rd)))
                return (-st_hit, -dr_hit, -wall_dist)

            best_hs = max(("start", "end"), key=_score_hinge)
            op["hinge_side"] = best_hs
            best_sec = _sector_for(op, w, indoor_rects, best_hs)
            if best_sec is not None:
                locked_sectors.append(best_sec)
    return spec


# Keep alias `synthesize_shophouse_spec` for full API compatibility across tests & callers
synthesize_shophouse_spec = compile_building_program_to_spec


def recompile_program_with_strategy(program: dict, strategy: str, adaptive_brief: dict = None, project_id: str = "ARCH-AUTO-01") -> dict:
    """Recompile the saved `building_program.json` with a different `core_strategy` — no LLM call, deterministic.
    Used when the user picks a non-winning optioneering candidate; the result lands in a new revision."""
    from .optioneering import evaluate_design_option
    params = dict(program or {})
    params["core_strategy"] = str(strategy or "").strip().lower()
    if params["core_strategy"] not in ("split_core", "side_core", "rear_core", "central_highrise_core"):
        raise ValueError("core_strategy không hợp lệ: " + str(params["core_strategy"]))
    spec = compile_building_program_to_spec(params, project_id=project_id, adaptive_brief=adaptive_brief)
    spec["core_strategy"] = params["core_strategy"]
    spec["chosen_by"] = "user"
    try:
        ev = evaluate_design_option(spec, "Option_chosen", params["core_strategy"])
        spec["optioneering_summary"] = {
            "profile": spec.get("workflow_profile") or "studio_pro",
            "winner_option_id": "Option_chosen",
            "winner_strategy": params["core_strategy"],
            "winner_score_100": (ev.get("scores") or {}).get("pareto_total_100"),
            "candidates_tested": 1,
            "chosen_by_user": True,
        }
    except Exception:
        pass
    return spec


def _compile_program_in_process(params: dict, adaptive_brief: dict, prof: dict) -> tuple[dict, dict | None]:
    from .optioneering import run_computational_optioneering
    if prof["optioneering_candidates"] > 1:
        opt_res = run_computational_optioneering(params, compile_building_program_to_spec, adaptive_brief=adaptive_brief, profile=prof)
        return opt_res["winner_spec"], {k: opt_res[k] for k in ("winner_option_id", "winner_strategy", "candidates")}
    spec = compile_building_program_to_spec(params, adaptive_brief=adaptive_brief)
    spec["workflow_profile"] = prof["id"]
    return spec, None


def _compile_program_for_profile(params: dict, adaptive_brief: dict, prof: dict) -> tuple[dict, dict | None]:
    """Compile (and optioneer) in-process when the BIM stack is importable, else in the arch sandbox.

    The CLI host venv has no ifcopenshell/shapely; optioneering runs `run_all_arch_checks`, so calling it
    in-process crashed `cadfabric arch plan` after the (slow, paid) LLM step.
    """
    import importlib.util
    if all(importlib.util.find_spec(m) is not None for m in ("ifcopenshell", "shapely")):
        return _compile_program_in_process(params, adaptive_brief, prof)
    from .engine import _run_in_sandbox
    out = _run_in_sandbox(
        "from ai_architect_backend.arch.nl_planner import _compile_program_in_process\n"
        "spec, opt = _compile_program_in_process(JOB['params'], JOB['brief'], JOB['prof'])\n"
        "OUT = {'spec': spec, 'opt': opt}\n",
        {"params": params, "brief": adaptive_brief, "prof": prof},
    )
    return out["spec"], out.get("opt")


def plan_from_nl(request_text: str, project_dir: str, ask_fn, has_reference_image: bool = False, adaptive_brief: dict = None, profile: str = "") -> dict:
    """Use Vision/Text Planner `ask_fn(system, user)` to extract compositional `BuildingProgram` -> run Computational Optioneering & compile `DesignSpec`."""
    prompt_body = request_text
    if adaptive_brief:
        adapt_lines = "\n".join(f"- {x}" for x in (adaptive_brief.get("case_specific_adaptations") or [])[:5])
        prompt_body += (
            f"\n\n[HỒ SƠ NGHIÊN CỨU THÍCH NGHI (Phase 0.5)]:\n"
            f"- Loại hình xác định: `{adaptive_brief.get('typology_id')}` ({adaptive_brief.get('typology_name_vi')})\n"
            f"- Định hướng thiết kế: {adaptive_brief.get('planning_guidance', '')}\n"
            + (f"- Lưu ý riêng cho trường hợp này:\n{adapt_lines}\n" if adapt_lines else "")
        )
    if has_reference_image:
        prompt_body += (
            "\n\n[ẢNH ĐÍNH KÈM]: Quan sát kỹ xem đây là (A) Ảnh mặt tiền công trình mẫu hay (B) Ảnh vệ tinh / sơ đồ ranh đất khoanh đỏ:\n"
            "- Nếu là (B) Ảnh vệ tinh khoanh đỏ thửa đất: Hãy trích xuất đa giác ranh đất khoanh đỏ vào `estate_polygon_norm` (`[[u,v], ...]`), tỷ lệ `estate_aspect_wh`, diện tích `lot_area_m2`, và thiết kế khối công trình mới hiện đại (`width_mm`, `depth_mm` là kích thước khối nhà, KHÔNG copy mái nhà cũ trong ảnh vệ tinh).\n"
            "- Nếu là (A) Ảnh mặt tiền công trình mẫu: Hãy quan sát từng tầng từ tầng 1 lên tầng trên cùng để xuất `storey_plans` khớp 1:1 với bức ảnh."
        )
    inferred_m2 = parse_lot_area_m2_from_text(request_text)
    inferred_eld = is_elderly_friendly_request(request_text)
    reply, usage = _call_ask(ask_fn, ARCH_PROGRAM_SYSTEM, prompt_body, response_format=ARCH_PROGRAM_RESPONSE_FORMAT)
    try:
        params = _extract_json(reply)
    except ValueError:
        # Retry once requesting compact JSON without commentary if long thinking truncated output
        reply2, usage2 = _call_ask(
            ask_fn,
            ARCH_PROGRAM_SYSTEM,
            prompt_body + "\n\nIMPORTANT: Output ONLY compact minified JSON (no markdown fences, no commentary).",
            response_format=ARCH_PROGRAM_RESPONSE_FORMAT,
        )
        params = _extract_json(reply2)
        usage = usage2 or usage
    if inferred_m2 > 0 and not params.get("lot_area_m2"):
        params["lot_area_m2"] = inferred_m2
    if inferred_eld and not params.get("elderly_friendly"):
        params["elderly_friendly"] = True
    if _detect_mixed_use_text(request_text) and "mixed_use" not in params:
        params["mixed_use"] = True
    if _detect_skylight_text(request_text) and "want_skylight" not in params:
        params["want_skylight"] = True
    if _detect_counter_text(request_text) and "has_service_counter" not in params:
        params["has_service_counter"] = True
    from .interior_studio import is_interior_studio_requested
    if is_interior_studio_requested(request_text) and not params.get("interior_studio"):
        params["interior_studio"] = True

    from .optioneering import resolve_workflow_profile
    typ_plan = resolve_typology(
        (adaptive_brief or {}).get("typology_id") or params.get("typology_id") or params.get("building_type") or params.get("building_use") or "",
        str(params.get("name") or request_text),
    )
    prof = resolve_workflow_profile(params, typ_plan, requested_profile=profile)
    rev1_dir = os.path.join(project_dir, "revisions", "rev1")
    os.makedirs(rev1_dir, exist_ok=True)
    options_path = None
    spec, opt_res = _compile_program_for_profile(params, adaptive_brief, prof)
    if opt_res is not None:
        options_path = os.path.join(rev1_dir, "options_comparison.json")
        with open(options_path, "w", encoding="utf-8") as fo:
            json.dump(
                {
                    "profile": prof,
                    "winner_option_id": opt_res["winner_option_id"],
                    "winner_strategy": opt_res["winner_strategy"],
                    "candidates": opt_res["candidates"],
                },
                fo,
                ensure_ascii=False,
                indent=2,
            )

    # keep the program the planner compiled: a later replan (new rules / planner) recompiles THIS, no LLM, no guessing
    with open(os.path.join(rev1_dir, "building_program.json"), "w", encoding="utf-8") as f:
        json.dump(params, f, ensure_ascii=False, indent=2)
    spath = os.path.join(rev1_dir, "design_spec.json")
    with open(spath, "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)
    return {
        "spec_path": spath,
        "options_path": options_path,
        "workflow_profile": prof["id"],
        "winner_strategy": opt_res["winner_strategy"] if opt_res else spec.get("core_strategy"),
        "spec": spec,
        "params": params,
        "usage": usage,
    }


def patch_from_nl(request_text: str, spec: dict, ask_worker_fn) -> tuple[dict, dict]:
    """Use Local Qwen Worker `ask_worker_fn(system, user)` to translate a Vietnamese edit into a validated `SpecPatch`."""
    cat = load_catalog()["items"]
    sp_of = {sp["id"]: sp for sp in spec.get("spaces") or []}
    compact_ctx = {
        "storeys": [{"id": s["id"], "name": s.get("name"), "height_mm": s["height_mm"]} for s in spec.get("storeys") or []],
        "spaces": [{"id": sp["id"], "storey": sp["storey_id"], "name": sp.get("name"), "kind": sp.get("kind"), "rect_mm": sp["rect_mm"]} for sp in (spec.get("spaces") or [])[:80]],
        "openings": [{"id": o["id"], "storey": o["storey_id"], "sku": o["sku"], "wall": o.get("host_wall_id"), "offset_mm": o.get("offset_mm"), "width_mm": o.get("width_mm")} for o in (spec.get("openings") or [])[:60]],
        "fixtures": [{"id": fx["id"], "storey": fx["storey_id"], "space": fx.get("space_id"), "sku": fx["sku"], "ten": str((cat.get(fx["sku"]) or {}).get("name") or "")[:46], "pos_mm": fx["pos_mm"][:2], "rot_deg": fx.get("rot_deg", 0)} for fx in (spec.get("fixtures") or [])[:120]],
        "available_catalog_skus": sorted(cat.keys()),
    }
    user_prompt = f"EXISTING DESIGNSPEC SUMMARY:\n{json.dumps(compact_ctx, ensure_ascii=False)}\n\nUSER EDIT REQUEST:\n{request_text}"
    reply, usage = _call_ask(ask_worker_fn, ARCH_PATCH_SYSTEM, user_prompt, response_format=SPEC_PATCH_RESPONSE_FORMAT)
    patch = _extract_json(reply)
    if not isinstance(patch.get("operations"), list):
        raise ValueError("SpecPatch missing `operations` list.")
    return patch, usage
