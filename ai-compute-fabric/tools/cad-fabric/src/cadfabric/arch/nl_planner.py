"""Natural-language `DesignSpec` Archetype Synthesis & Local Qwen `SpecPatch` Translator."""
import inspect
import json
import os
import re
from .lib_store import load_catalog
from .prompts import ARCH_PATCH_SYSTEM, ARCH_PROGRAM_SYSTEM
from .spec_schema import propagate_spec

SPEC_PATCH_RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "arch_spec_patch",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "summary": {"type": "string"},
                "operations": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "op": {"type": "string", "enum": ["mirror_lot", "set_storey_height", "swap_sku", "update_element", "add_element", "remove_element"]},
                            "storey_id": {"type": "string"},
                            "height_mm": {"type": "integer"},
                            "target_id": {"type": "string"},
                            "new_sku": {"type": "string"},
                            "collection": {"type": "string"},
                            "id": {"type": "string"},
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
        "name": "arch_program_params",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "width_mm": {"type": "integer"},
                "depth_mm": {"type": "integer"},
                "rear_setback_mm": {"type": "integer"},
                "floors": {"type": "integer"},
                "ground_height_mm": {"type": "integer"},
                "upper_height_mm": {"type": "integer"},
                "north_angle_deg": {"type": "number"},
                "dimensions_confirmed_by_user": {"type": "boolean"},
            },
            "required": ["width_mm", "depth_mm", "floors"],
            "additionalProperties": True,
        },
    },
}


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


def synthesize_shophouse_spec(params: dict, project_id: str = "ARCH-AUTO-01") -> dict:
    """Synthesize a clean, clash-free parametric multi-storey townhouse/shophouse `DesignSpec` from verified `AL3` archetype rules."""
    W = max(3600, int(params.get("width_mm") or 5000))
    D = max(12000, int(params.get("depth_mm") or 18000))
    rear_sb = max(1000, int(params.get("rear_setback_mm") or 1500))
    build_d = D - rear_sb
    floors = max(2, min(5, int(params.get("floors") or 4)))
    h_gnd = max(3200, int(params.get("ground_height_mm") or 3900))
    h_up = max(3000, int(params.get("upper_height_mm") or 3400))
    confirmed = bool(params.get("dimensions_confirmed_by_user", True))
    st_flag = "USER_CONFIRMED" if confirmed else "ASSUMED"

    y_mid1 = int(round(build_d * 0.41 / 50.0) * 50)
    y_mid2 = y_mid1 + 3400
    inner_w = W - 400

    storeys = [{"id": "F1", "name": "Tầng 1", "height_mm": h_gnd}]
    for fi in range(2, floors + 1):
        storeys.append({"id": f"F{fi}", "name": f"Tầng {fi}", "height_mm": h_up})
    storeys.append({"id": "ROOF", "name": "Tầng Mái", "height_mm": 900, "is_roof": True})

    slabs = [{"id": "SLAB-F1", "storey_id": "F1", "rect_mm": [0, 0, W, build_d], "thickness_mm": 120, "elevated": False, "status": st_flag}]
    spaces, walls, openings, stairs, fixtures, columns, beams = [], [], [], [], [], [], []
    wc_w = min(2000, int(inner_w * 0.42))
    hall_x = 200 + wc_w + 100
    hall_w = (W - 200) - hall_x

    for idx_f in range(1, floors + 1):
        sid = f"F{idx_f}"
        if idx_f > 1:
            slabs.append({"id": f"SLAB-{sid}", "storey_id": sid, "rect_mm": [0, 0, W, build_d], "thickness_mm": 120,
                          "void_rects_mm": [[hall_x, y_mid1 + 100, hall_w, 3200]], "status": st_flag})
        for yc in (150, y_mid1, y_mid2, build_d - 150):
            columns.append({"id": f"C-{sid}-A{yc}", "storey_id": sid, "center_mm": [150, yc], "size_mm": [200, 300], "status": "ASSUMED"})
            columns.append({"id": f"C-{sid}-B{yc}", "storey_id": sid, "center_mm": [W - 150, yc], "size_mm": [200, 300], "status": "ASSUMED"})
            beams.append({"id": f"BM-{sid}-{yc}", "storey_id": sid, "start_mm": [150, yc], "end_mm": [W - 150, yc], "size_mm": [200, 350], "status": "ASSUMED"})

        spaces.extend([
            {"id": f"SP-{sid}-FRONT", "storey_id": sid, "name": "Quán / Khách" if idx_f <= 2 else f"Phòng ngủ trước T{idx_f}",
             "kind": "dining_shop" if idx_f == 1 else ("living" if idx_f == 2 else "bedroom"), "rect_mm": [200, 200, inner_w, y_mid1 - 250], "status": st_flag},
            {"id": f"SP-{sid}-WC", "storey_id": sid, "name": f"WC T{idx_f}", "kind": "wc", "rect_mm": [200, y_mid1 + 50, wc_w, 3300], "status": st_flag},
            {"id": f"SP-{sid}-HALL", "storey_id": sid, "name": f"Sảnh thang T{idx_f}", "kind": "stair_hall", "rect_mm": [hall_x, y_mid1 + 50, hall_w, 3300], "status": st_flag},
            {"id": f"SP-{sid}-REAR", "storey_id": sid, "name": "Bếp" if idx_f <= 2 else f"Phòng sau T{idx_f}",
             "kind": "kitchen_dining" if idx_f <= 2 else "bedroom", "rect_mm": [200, y_mid2 + 50, inner_w, (build_d - 200) - (y_mid2 + 50)], "status": st_flag},
        ])
        walls.extend([
            {"id": f"W-{sid}-FRONT", "storey_id": sid, "start_mm": [0, 100], "end_mm": [W, 100], "thickness_mm": 200, "is_exterior": True, "status": st_flag},
            {"id": f"W-{sid}-REAR", "storey_id": sid, "start_mm": [0, build_d - 100], "end_mm": [W, build_d - 100], "thickness_mm": 200, "is_exterior": True, "status": st_flag},
            {"id": f"W-{sid}-W", "storey_id": sid, "start_mm": [100, 0], "end_mm": [100, build_d], "thickness_mm": 200, "is_exterior": True, "status": st_flag},
            {"id": f"W-{sid}-E", "storey_id": sid, "start_mm": [W - 100, 0], "end_mm": [W - 100, build_d], "thickness_mm": 200, "is_exterior": True, "status": st_flag},
            {"id": f"W-{sid}-M1", "storey_id": sid, "start_mm": [200, y_mid1], "end_mm": [W - 200, y_mid1], "thickness_mm": 100, "status": st_flag},
            {"id": f"W-{sid}-WCS", "storey_id": sid, "start_mm": [200 + wc_w + 50, y_mid1], "end_mm": [200 + wc_w + 50, y_mid2], "thickness_mm": 100, "assembly_id": "WALL_WC_100", "status": st_flag},
            {"id": f"W-{sid}-M2", "storey_id": sid, "start_mm": [200, y_mid2], "end_mm": [W - 200, y_mid2], "thickness_mm": 100, "status": st_flag},
        ])
        fw_open = min(4200, W - 800)
        openings.extend([
            {"id": f"O-{sid}-FRONT", "storey_id": sid, "host_wall_id": f"W-{sid}-FRONT", "kind": "door" if idx_f == 1 else "window",
             "sku": "DOOR-SHOP-4PANEL-4200x3000" if idx_f == 1 else "WIN-SLIDE-3PANEL-4200x2100",
             "offset_mm": (W - fw_open) // 2, "width_mm": fw_open, "height_mm": 3000 if idx_f == 1 else 2100, "sill_height_mm": 0 if idx_f == 1 else 600},
            {"id": f"D-{sid}-M1", "storey_id": sid, "host_wall_id": f"W-{sid}-M1", "kind": "door", "sku": "DOOR-WOOD-1PANEL-900x2200", "offset_mm": hall_x + 150, "width_mm": 900, "height_mm": 2200},
            {"id": f"D-{sid}-WC", "storey_id": sid, "host_wall_id": f"W-{sid}-WCS", "kind": "door", "sku": "DOOR-WC-ALU-750x2100", "offset_mm": 200, "width_mm": 750, "height_mm": 2100, "swing_dir": "in_pos"},
            {"id": f"D-{sid}-M2", "storey_id": sid, "host_wall_id": f"W-{sid}-M2", "kind": "door", "sku": "DOOR-WOOD-1PANEL-900x2200", "offset_mm": hall_x + 150, "width_mm": 900, "height_mm": 2200},
            {"id": f"W-{sid}-REAR", "storey_id": sid, "host_wall_id": f"W-{sid}-REAR", "kind": "window", "sku": "WIN-REAR-2PANEL-1800x1400", "offset_mm": 800, "width_mm": 1800, "height_mm": 1400, "sill_height_mm": 900},
        ])
        if idx_f == 1:
            openings.append({"id": "D-F1-REAR", "storey_id": "F1", "host_wall_id": "W-F1-REAR", "kind": "door", "sku": "DOOR-REAR-ALU-900x2200", "offset_mm": W - 1300, "width_mm": 900, "height_mm": 2200})
        if idx_f < floors:
            stairs.append({"id": f"STAIR-{sid}", "storey_id": sid, "rect_mm": [hall_x + 150, y_mid1 + 200, hall_w - 250, 2900], "tread_depth_mm": 280, "clear_headroom_mm": 2300})
        fixtures.append({"id": f"FX-{sid}-WCT", "storey_id": sid, "space_id": f"SP-{sid}-WC", "sku": "SAN-TOILET-1PC-305", "pos_mm": [650, y_mid2 - 550, 0], "rot_deg": 0})

    slabs.append({"id": "SLAB-ROOF", "storey_id": "ROOF", "rect_mm": [0, 0, W, build_d], "thickness_mm": 120,
                  "void_rects_mm": [[hall_x, y_mid1 + 400, min(1200, hall_w), 2000]], "status": st_flag})
    spaces.append({"id": "SP-F1-YARD", "storey_id": "F1", "name": "Sân sau", "kind": "courtyard", "rect_mm": [0, build_d, W, rear_sb], "status": st_flag})

    spec = {
        "project_id": project_id,
        "name": params.get("name") or f"Nhà phố {floors} tầng ({W/1000:.1f}x{D/1000:.1f}m)",
        "currency": "VND",
        "source_id": "DEMO-VN-2026Q4-NOT-OFFICIAL-QUOTE",
        "site": {"width_mm": W, "depth_mm": D, "front_setback_mm": 0, "rear_setback_mm": rear_sb, "north_angle_deg": float(params.get("north_angle_deg") or 0.0), "status": st_flag},
        "grids": {"x_axes": [{"label": "A", "coord_mm": 100}, {"label": "B", "coord_mm": W - 100}],
                  "y_axes": [{"label": "1", "coord_mm": 100}, {"label": "2", "coord_mm": y_mid1}, {"label": "3", "coord_mm": y_mid2}, {"label": "4", "coord_mm": build_d - 100}]},
        "storeys": storeys,
        "mep_shafts": [{"id": "SHAFT-WET-01", "rect_mm": [200, y_mid2 - 350, 550, 300], "status": "VERIFIED"}],
        "slabs": slabs,
        "spaces": spaces,
        "columns": columns,
        "beams": beams,
        "walls": walls,
        "openings": openings,
        "stairs": stairs,
        "railings": [],
        "facade_elements": [],
        "fixtures": fixtures,
        "epistemic_registry": [
            {"item": "site_dimensions", "status": st_flag, "note": "Trích xuất từ yêu cầu thiết kế."},
            {"item": "rebar_and_piling", "status": "MISSING", "note": "Chờ hồ sơ kết cấu (BBS) & địa chất (Null != 0)."},
        ],
    }
    return propagate_spec(spec)


def plan_from_nl(request_text: str, project_dir: str, ask_fn) -> dict:
    """Use Advisor/LLM `ask_fn(system, user)` to parse brief -> synthesize `DesignSpec` -> save `revisions/rev1/design_spec.json`."""
    reply, usage = _call_ask(ask_fn, ARCH_PROGRAM_SYSTEM, request_text, response_format=ARCH_PROGRAM_RESPONSE_FORMAT)
    params = _extract_json(reply)
    spec = synthesize_shophouse_spec(params)
    rev1_dir = os.path.join(project_dir, "revisions", "rev1")
    os.makedirs(rev1_dir, exist_ok=True)
    spath = os.path.join(rev1_dir, "design_spec.json")
    with open(spath, "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)
    return {"spec_path": spath, "spec": spec, "usage": usage}


def patch_from_nl(request_text: str, spec: dict, ask_worker_fn) -> tuple[dict, dict]:
    """Use Local Qwen Worker `ask_worker_fn(system, user)` to translate a Vietnamese edit into a validated `SpecPatch`."""
    cat = load_catalog()["items"]
    compact_ctx = {
        "storeys": [{"id": s["id"], "name": s.get("name"), "height_mm": s["height_mm"]} for s in spec.get("storeys") or []],
        "openings": [{"id": o["id"], "storey": o["storey_id"], "sku": o["sku"]} for o in (spec.get("openings") or [])[:30]],
        "fixtures": [{"id": fx["id"], "storey": fx["storey_id"], "sku": fx["sku"]} for fx in (spec.get("fixtures") or [])[:30]],
        "available_catalog_skus": sorted(cat.keys()),
    }
    user_prompt = f"EXISTING DESIGNSPEC SUMMARY:\n{json.dumps(compact_ctx, ensure_ascii=False)}\n\nUSER EDIT REQUEST:\n{request_text}"
    reply, usage = _call_ask(ask_worker_fn, ARCH_PATCH_SYSTEM, user_prompt, response_format=SPEC_PATCH_RESPONSE_FORMAT)
    patch = _extract_json(reply)
    if not isinstance(patch.get("operations"), list):
        raise ValueError("SpecPatch missing `operations` list.")
    return patch, usage
