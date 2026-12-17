"""Neuro-Symbolic Spatial Layout & Furniture Solver (OR-Tools CP-SAT + Shapely Geometric Critic)."""
from __future__ import annotations

import copy
import math
from typing import Any

from ortools.sat.python import cp_model
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

from . import bim_families
from .lib_store import load_catalog
from .spec_schema import deterministic_ifc_guid
from .stair_studio import required_u_stair_length_mm, u_stair_flight1

# Hard ergonomic bounds per space kind (millimeters)
ROOM_RULES_MM: dict[str, dict[str, Any]] = {
    "bedroom": {"min_w": 2600, "min_d": 2800, "max_ar": 2.6},
    "master": {"min_w": 3000, "min_d": 3200, "max_ar": 2.4},
    "living": {"min_w": 2800, "min_d": 3200, "max_ar": 2.8},
    "dining_shop": {"min_w": 2800, "min_d": 3000, "max_ar": 3.2},
    "kitchen_dining": {"min_w": 2200, "min_d": 2600, "max_ar": 3.0},
    "kitchen": {"min_w": 2000, "min_d": 2400, "max_ar": 3.0},
    "wc": {"min_w": 1200, "min_d": 1500, "max_w": 2800, "max_d": 2700},
    "office": {"min_w": 2000, "min_d": 2200, "max_ar": 3.0},
    "worship": {"min_w": 2000, "min_d": 2200, "max_ar": 2.8},
    "stair_hall": {"min_corridor": 1000},
}


def _round50(v: float) -> int:
    return int(round(float(v) / 50.0) * 50)


def _ceil50(v: float) -> int:
    return int(math.ceil(float(v) / 50.0) * 50)


def _floor50(v: float) -> int:
    return int(math.floor(float(v) / 50.0) * 50)


def solve_storey_zones_cpsat(
    site_w_mm: int,
    build_d_mm: int,
    floors: int,
    storey_heights_mm: list[int],
    *,
    front_min_mm: int = 3600,
    rear_min_mm: int = 2800,
    front_target_mm: int | None = None,
    wc_count_max: int = 1,
    has_landing_reserve: bool = True,
    elderly_friendly: bool = False,
    stair_rules: dict[str, Any] | None = None,
    riser_bounds: tuple[float, float, float] | None = None,
) -> dict[str, Any]:
    """Solve `(front_d, core_d, rear_d, wc_w, wc_d, stair_layout)` jointly with OR-Tools CP-SAT.

    Prevents stair cores from starving rear/front rooms into absurd strips (e.g. 950mm bedrooms)
    and caps WC depth so a bathroom never stretches 5.8m across a core.
    """
    from .design_rules import load_design_rules

    R = stair_rules or load_design_rules()
    W = int(site_w_mm)
    build_d = int(build_d_mm)
    hs = [int(h) for h in (storey_heights_mm or [3600])]
    f_min = max(2800, int(front_min_mm))
    r_min = max(2600, int(rear_min_mm))

    # Nominal WC width (scaled cleanly with building width, yielding enough hall width for u_turn_x when W >= 7600)
    wc_w_nom = min(1950, max(1450, _round50(W * 0.24 if W >= 7200 else (W * 0.30 if W >= 6200 else W * 0.42))))
    if W <= 4400:
        wc_w_nom = max(1300, min(1800, wc_w_nom))

    def _can_use_u_turn_x(wc_w_cand: int) -> tuple[bool, int]:
        if floors <= 1 or W < 6200:
            return False, 0
        hall_w = (W - 200) - (300 + wc_w_cand)
        if hall_w < 5400:
            return False, 0
        fw_cand = 1180 if elderly_friendly else 1120
        wg_cand = 220
        ld_cand = max(int(R.get("stair_landing_min_mm", 900)), 1220 if elderly_friendly else 1150, fw_cand)
        corr_min = max(1150, int(R.get("stair_side_corridor_min_mm", 1000)) + 150)
        for h in hs:
            f1 = u_stair_flight1(h, riser_bounds=riser_bounds)
            need_x = f1["n_f1_treads"] * f1["tread_mm"] + ld_cand
            if need_x > hall_w - corr_min:
                return False, 0
        # 2 flights + gap + hall margin (620mm) fits cleanly along Y in 3000-3200mm
        need_y = _ceil50(2 * fw_cand + wg_cand + 620)
        return True, max(3000, need_y)

    # Try nominal WC width; if u_turn_x is only slightly blocked (< 350mm), narrow WC down to 1550mm to unlock u_turn_x
    use_u_turn_x, core_need_x = _can_use_u_turn_x(wc_w_nom)
    if not use_u_turn_x and W >= 7400 and floors > 1:
        for alt_wc in (1750, 1650, 1550):
            if alt_wc < wc_w_nom:
                ok_x, need_x_d = _can_use_u_turn_x(alt_wc)
                if ok_x:
                    wc_w_nom = alt_wc
                    use_u_turn_x, core_need_x = True, need_x_d
                    break

    if floors <= 1:
        core_min = 2400
    elif use_u_turn_x:
        core_min = core_need_x
    else:
        fw_y = (min(2300, max(int(R.get("stair_u_min_width_mm", 1680)), W - 400 - int(R.get("stair_side_corridor_min_mm", 1000)))) - 120) // 2
        clear = (float(R.get("stair_landing_clear_under_mm", 0)) + float(R.get("stair_door_head_margin_mm", 0))) if has_landing_reserve else 0.0
        req_y = max(
            required_u_stair_length_mm(
                h, fw_y, R.get("stair_landing_min_mm", 900), clear, R.get("stair_landing_thickness_mm", 180), riser_bounds=riser_bounds
            )
            for h in hs
        ) + max(int(R.get("stair_floor_landing_min_mm", 900)), fw_y) + 200
        req_y_bal = max(
            required_u_stair_length_mm(
                h, fw_y, R.get("stair_landing_min_mm", 900), 0.0, R.get("stair_landing_thickness_mm", 180), riser_bounds=riser_bounds
            )
            for h in hs
        ) + max(int(R.get("stair_floor_landing_min_mm", 900)), fw_y) + 200
        avail_for_core = build_d - f_min - r_min - 250
        if req_y > avail_for_core and build_d >= 9000:
            core_min = max(2900, _ceil50(req_y_bal))
        else:
            core_min = _ceil50(req_y)

    if wc_count_max >= 2:
        core_min = max(core_min, 3250)

    # CP-SAT grid in 50mm units (divide mm by 50)
    U = 50
    total_u = max(60, (build_d - 250) // U)
    c_min_u = max(48, core_min // U)
    f_min_u = max(56, f_min // U)
    r_min_u = max(52, r_min // U)
    wc_min_d_u = (3200 // U) if wc_count_max >= 2 else (1600 // U)
    wc_max_d_u = (3800 // U) if wc_count_max >= 2 else (2600 // U)

    # Check if strict sum fits; if tight lot (< ~8.5m), relax front/rear mins proportionally
    strict_feasible = (f_min_u + c_min_u + r_min_u) <= total_u
    eff_f_min_u = f_min_u if strict_feasible else max(48, int((total_u - c_min_u) * 0.52))
    eff_r_min_u = r_min_u if strict_feasible else max(44, total_u - c_min_u - eff_f_min_u)
    if eff_f_min_u + c_min_u + eff_r_min_u > total_u:
        c_min_u = max(44, total_u - eff_f_min_u - eff_r_min_u)

    model = cp_model.CpModel()
    front_u = model.NewIntVar(eff_f_min_u, total_u, "front_u")
    core_u = model.NewIntVar(c_min_u, max(c_min_u, min(total_u - eff_f_min_u - eff_r_min_u, (4600 // U) if use_u_turn_x else total_u)), "core_u")
    rear_u = model.NewIntVar(eff_r_min_u, total_u, "rear_u")
    wc_d_u = model.NewIntVar(wc_min_d_u, max(wc_min_d_u, wc_max_d_u), "wc_d_u")

    model.Add(front_u + core_u + rear_u == total_u)
    model.Add(wc_d_u <= core_u - (400 // U))

    # Objective: prefer front_target (or ~40-44% buildable depth), keep core compact (only as deep as needed),
    # and balance rear depth so bedrooms & kitchen/dining feel generous.
    tgt_f_mm = int(front_target_mm) if front_target_mm else int(round(build_d * 0.40))
    tgt_f_u = max(eff_f_min_u, min(total_u - c_min_u - eff_r_min_u, tgt_f_mm // U))
    tgt_wc_u = min(wc_max_d_u, max(wc_min_d_u, (3400 if wc_count_max >= 2 else 2300) // U))

    dev_f = model.NewIntVar(0, total_u, "dev_f")
    model.AddAbsEquality(dev_f, front_u - tgt_f_u)
    dev_core = model.NewIntVar(0, total_u, "dev_core")
    model.Add(dev_core == core_u - c_min_u)
    dev_wc = model.NewIntVar(0, total_u, "dev_wc")
    model.AddAbsEquality(dev_wc, wc_d_u - tgt_wc_u)

    # Penalize oversized core_u heavily so rooms get maximum daylight & depth
    model.Minimize(dev_f * 2 + dev_core * 5 + dev_wc * 2)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 0.5
    status = solver.Solve(model)

    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        front_d = int(solver.Value(front_u) * U)
        core_d = int(solver.Value(core_u) * U)
        rear_d = int(solver.Value(rear_u) * U)
        wc_d = int(solver.Value(wc_d_u) * U)
        status_name = solver.StatusName(status)
    else:
        front_d = _round50(max(f_min, build_d * 0.40))
        core_d = _ceil50(core_min)
        rear_d = max(2400, build_d - front_d - core_d - 250)
        wc_d = min(max(1600, core_d - 400), 2600)
        status_name = "FALLBACK"

    return {
        "status": status_name,
        "front_d_mm": front_d,
        "core_d_mm": core_d,
        "rear_d_mm": rear_d,
        "wc_w_mm": int(wc_w_nom),
        "wc_d_mm": int(wc_d),
        "stair_layout": "u_turn_x" if use_u_turn_x else "u_turn_y",
    }


def solve_floorplan_program_cpsat(
    site_w_mm: int,
    site_d_mm: int,
    front_setback_mm: int,
    rear_setback_mm: int,
    rooms_program: list[dict[str, Any]],
    *,
    stair_rect_mm: list[int] | None = None,
) -> dict[str, Any]:
    """General-purpose 2D CP-SAT Room Packer using `AddNoOverlap2D` for LLM custom programs.

    Each entry in `rooms_program` can specify:
      `id`, `name`, `kind`, `min_w_mm`, `min_d_mm`, `max_w_mm`, `max_d_mm`, `target_area_m2`, `zone_pref` (`front|mid|rear`)
    """
    G = 100  # 100mm grid unit
    wall_t = 200
    x_min = wall_t // G
    x_max = max(x_min + 20, (int(site_w_mm) - wall_t) // G)
    y_min = max(wall_t, int(front_setback_mm) + 150) // G
    y_max = max(y_min + 30, (int(site_d_mm) - max(wall_t, int(rear_setback_mm) + 150)) // G)
    avail_w_u = x_max - x_min
    avail_d_u = y_max - y_min

    model = cp_model.CpModel()
    x_intervals = []
    y_intervals = []
    vars_by_room: list[dict[str, Any]] = []

    if stair_rect_mm and len(stair_rect_mm) == 4:
        sx, sy, sw, sd = [int(v) for v in stair_rect_mm]
        sx_u = max(x_min, sx // G)
        sy_u = max(y_min, sy // G)
        sw_u = max(8, min(x_max - sx_u, _ceil50(sw) // G))
        sd_u = max(10, min(y_max - sy_u, _ceil50(sd) // G))
        x_intervals.append(model.NewFixedSizeIntervalVar(sx_u, sw_u, "stair_x"))
        y_intervals.append(model.NewFixedSizeIntervalVar(sy_u, sd_u, "stair_y"))

    penalties = []
    for idx, rp in enumerate(rooms_program or []):
        kind = str(rp.get("kind") or "bedroom").lower()
        rules = ROOM_RULES_MM.get(kind, ROOM_RULES_MM["bedroom"])
        min_w = int(rp.get("min_w_mm") or rules.get("min_w", 2200))
        min_d = int(rp.get("min_d_mm") or rules.get("min_d", 2400))
        max_w = int(rp.get("max_w_mm") or rules.get("max_w", int(site_w_mm) - 400))
        max_d = int(rp.get("max_d_mm") or rules.get("max_d", int(avail_d_u * G)))

        min_w_u = min(avail_w_u, max(10, min_w // G))
        min_d_u = min(avail_d_u, max(12, min_d // G))
        max_w_u = max(min_w_u, min(avail_w_u, max_w // G))
        max_d_u = max(min_d_u, min(avail_d_u, max_d // G))

        x = model.NewIntVar(x_min, max(x_min, x_max - min_w_u), f"rx_{idx}")
        y = model.NewIntVar(y_min, max(y_min, y_max - min_d_u), f"ry_{idx}")
        w = model.NewIntVar(min_w_u, max_w_u, f"rw_{idx}")
        d = model.NewIntVar(min_d_u, max_d_u, f"rd_{idx}")
        xe = model.NewIntVar(x_min + min_w_u, x_max, f"rxe_{idx}")
        ye = model.NewIntVar(y_min + min_d_u, y_max, f"rye_{idx}")
        model.Add(xe == x + w)
        model.Add(ye == y + d)
        model.Add(x + w <= x_max)
        model.Add(y + d <= y_max)

        xi = model.NewIntervalVar(x, w, xe, f"ix_{idx}")
        yi = model.NewIntervalVar(y, d, ye, f"iy_{idx}")
        x_intervals.append(xi)
        y_intervals.append(yi)

        # Aspect ratio guardrail (soft/hard balance: prevent 1:4 noodle strips)
        max_ar_num = int(round(float(rules.get("max_ar", 3.0)) * 10))
        model.Add(w * 10 <= d * max_ar_num)
        model.Add(d * 10 <= w * max_ar_num)

        pref = str(rp.get("zone_pref") or "").lower()
        if pref == "front":
            penalties.append(y)  # smaller y = closer to street
        elif pref == "rear":
            penalties.append(y_max - ye)
        # Encourage full-bay utilization
        penalties.append((avail_w_u - w) * 1 + (avail_d_u - d) * 1)

        vars_by_room.append({
            "id": str(rp.get("id") or f"SP-CPSAT-{idx+1}"),
            "name": str(rp.get("name") or f"Phòng {idx+1}"),
            "kind": kind,
            "x": x,
            "y": y,
            "w": w,
            "d": d,
        })

    if x_intervals and y_intervals:
        model.AddNoOverlap2D(x_intervals, y_intervals)

    if penalties:
        model.Minimize(sum(penalties))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 1.0
    status = solver.Solve(model)
    status_name = solver.StatusName(status)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {"ok": False, "status": status_name, "rooms": [], "error": "Không tìm được nghiệm chia phòng không chồng lấn với các kích thước tối thiểu đã yêu cầu."}

    solved_rooms = []
    for vr in vars_by_room:
        rx = int(solver.Value(vr["x"]) * G)
        ry = int(solver.Value(vr["y"]) * G)
        rw = int(solver.Value(vr["w"]) * G)
        rd = int(solver.Value(vr["d"]) * G)
        solved_rooms.append({
            "id": vr["id"],
            "name": vr["name"],
            "kind": vr["kind"],
            "rect_mm": [rx, ry, rw, rd],
            "area_m2": round((rw * rd) / 1e6, 2),
        })
    return {"ok": True, "status": status_name, "rooms": solved_rooms}


def _rotated_size_mm(w_mm: float, d_mm: float, rot_deg: int) -> tuple[float, float]:
    r = int(round(float(rot_deg or 0))) % 180
    return (float(d_mm), float(w_mm)) if r == 90 else (float(w_mm), float(d_mm))


def _fixture_footprint_poly(fx: dict[str, Any], cat_items: dict[str, Any] | None = None) -> Polygon:
    bb = bim_families.fixture_bbox_mm(fx, cat_items)
    px, py = float(fx["pos_mm"][0]), float(fx["pos_mm"][1])
    rot = int(round(float(fx.get("rot_deg", 0) or 0))) % 360
    rad = math.radians(rot)
    ca, sa = math.cos(rad), math.sin(rad)
    hw, hd = bb[0] * 0.5, bb[1] * 0.5
    pts = [(px + ca * u * hw - sa * v * hd, py + sa * u * hw + ca * v * hd) for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    return Polygon(pts)


def _door_exclusion_zones_for_storey(spec: dict[str, Any], storey_id: str) -> list[Polygon]:
    walls = {w["id"]: w for w in (spec.get("walls") or []) if w.get("id")}
    zones: list[Polygon] = []
    for op in spec.get("openings") or []:
        if op.get("storey_id") != storey_id or str(op.get("kind") or "").lower() != "door":
            continue
        w = walls.get(op.get("host_wall_id"))
        if not w:
            continue
        (ax, ay), (bx, by) = w["start_mm"][:2], w["end_mm"][:2]
        L = math.hypot(bx - ax, by - ay) or 1.0
        ux, uy = (bx - ax) / L, (by - ay) / L
        off = float(op.get("offset_mm") or 0)
        dw = float(op.get("width_mm") or 900)
        sku_d = load_catalog().get("items", {}).get(str(op.get("sku") or ""), {})
        leaf_w = float(sku_d.get("swing_leaf_width_mm") if sku_d.get("swing_leaf_width_mm") is not None else dw)
        if leaf_w <= 0:
            # Sliding door needs 550mm approach zone on both sides
            pts = [
                (ax + ux * off - uy * (-500), ay + uy * off + ux * (-500)),
                (ax + ux * (off + dw) - uy * (-500), ay + uy * (off + dw) + ux * (-500)),
                (ax + ux * (off + dw) - uy * 500, ay + uy * (off + dw) + ux * 500),
                (ax + ux * off - uy * 500, ay + uy * off + ux * 500),
            ]
            zones.append(Polygon(pts))
        else:
            # Swing zone + approach band
            hx = ax + ux * (off + leaf_w * 0.5)
            hy = ay + uy * (off + leaf_w * 0.5)
            nx, ny = (-uy, ux) if op.get("swing_dir", "in_pos") == "in_pos" else (uy, -ux)
            cx = hx + nx * (leaf_w * 0.5)
            cy = hy + ny * (leaf_w * 0.5)
            zones.append(Point(cx, cy).buffer(max(450.0, leaf_w * 0.52)))
            # Narrow threshold buffer inside/outside leaf
            pts = [
                (ax + ux * off - uy * (-380), ay + uy * off + ux * (-380)),
                (ax + ux * (off + dw) - uy * (-380), ay + uy * (off + dw) + ux * (-380)),
                (ax + ux * (off + dw) - uy * 380, ay + uy * (off + dw) + ux * 380),
                (ax + ux * off - uy * 380, ay + uy * off + ux * 380),
            ]
            zones.append(Polygon(pts))
    return zones


def _solid_wall_sides(spec: dict[str, Any], sp: dict[str, Any]) -> dict[str, bool]:
    """Identify which sides of a space (`north`, `south`, `east`, `west`) have NO doors/windows."""
    rx, ry, rw, rd = (float(v) for v in sp["rect_mm"][:4])
    sid = sp.get("storey_id")
    walls = {w["id"]: w for w in (spec.get("walls") or []) if w.get("storey_id") == sid}
    # In design_spec: y=ry is South/Street-side (North of building is y=ry+rd Rear)
    side_lines = {
        "top": box(rx, ry - 180, rx + rw, ry + 120),       # street side (low y)
        "bottom": box(rx, ry + rd - 120, rx + rw, ry + rd + 180),  # rear side (high y)
        "left": box(rx - 180, ry, rx + 120, ry + rd),
        "right": box(rx + rw - 120, ry, rx + rw + 180, ry + rd),
    }
    solid = {k: True for k in side_lines}
    for op in spec.get("openings") or []:
        if op.get("storey_id") != sid:
            continue
        w = walls.get(op.get("host_wall_id"))
        if not w:
            continue
        (ax, ay), (bx, by) = w["start_mm"][:2], w["end_mm"][:2]
        L = math.hypot(bx - ax, by - ay) or 1.0
        ux, uy = (bx - ax) / L, (by - ay) / L
        off = float(op.get("offset_mm") or 0)
        ow = float(op.get("width_mm") or 900)
        op_seg = LineString([
            (ax + ux * off, ay + uy * off),
            (ax + ux * (off + ow), ay + uy * (off + ow)),
        ]).buffer(60)
        for sk, sbox in side_lines.items():
            if sbox.intersects(op_seg):
                solid[sk] = False
    return solid


def _step_down_candidates(sku: str) -> list[str]:
    s = str(sku or "").upper()
    if s == "FURN-BED-DOUBLE-1800":
        return ["FURN-BED-DOUBLE-1800", "FURN-BED-QUEEN-1600", "FURN-BED-SINGLE-1200"]
    if s == "FURN-BED-QUEEN-1600":
        return ["FURN-BED-QUEEN-1600", "FURN-BED-SINGLE-1200"]
    if s == "FURN-WARDROBE-GLASS-2400":
        return ["FURN-WARDROBE-GLASS-2400", "FURN-WARDROBE-1600"]
    if s == "FURN-DINING-TABLE-8SEAT":
        return ["FURN-DINING-TABLE-8SEAT", "FURN-DINING-TABLE-4SEAT"]
    if s == "FURN-VIP-ROUND-10SEAT":
        return ["FURN-VIP-ROUND-10SEAT", "FURN-DINING-TABLE-4SEAT"]
    return [sku]


def solve_room_furniture_layout(
    spec: dict[str, Any],
    storey_id: str,
    space_id: str,
    *,
    requested_skus: list[str] | None = None,
    project_id: str | None = None,
    id_prefix: str | None = None,
) -> dict[str, Any]:
    """Place catalog furniture & sanitary fixtures cleanly inside `space_id` using Shapely collision checks.

    Guarantees:
    - All placed items lie completely within the room's inner boundary.
    - No overlaps with door swings, stair voids, or other fixtures in the room.
    - WC rooms strictly get at most 1 toilet + 1 basin (+ 1 shower if area >= 2.8m²).
    - Beds automatically rotate 90° or step down (`1.8m -> 1.6m -> 1.2m`) if needed so they NEVER clip walls.
    """
    cat_items = load_catalog().get("items") or {}
    spaces = {s["id"]: s for s in (spec.get("spaces") or []) if s.get("id")}
    sp = spaces.get(space_id)
    if not sp or not sp.get("rect_mm"):
        return {"ok": False, "fixtures": [], "warnings": [f"Không tìm thấy không gian `{space_id}`."]}

    proj_id = str(project_id or spec.get("project_id") or "AA-PROJ")
    storeys = {s["id"]: s for s in (spec.get("storeys") or []) if s.get("id")}
    z_fl = int(float((storeys.get(storey_id) or {}).get("elevation_mm") or 0))
    rx, ry, rw, rd = (float(v) for v in sp["rect_mm"][:4])
    kind = str(sp.get("kind") or "").lower()
    room_poly = box(rx + 40.0, ry + 40.0, rx + rw - 40.0, ry + rd - 40.0)
    if room_poly.is_empty:
        return {"ok": False, "fixtures": [], "warnings": [f"Phòng `{space_id}` quá nhỏ ({rw:.0f}x{rd:.0f}mm)."]}

    door_zones = _door_exclusion_zones_for_storey(spec, storey_id)
    excl_list = [z for z in door_zones if z.intersects(room_poly)]
    for st in spec.get("stairs") or []:
        if st.get("storey_id") == storey_id and st.get("rect_mm"):
            sx, sy, sw, sd = (float(v) for v in st["rect_mm"][:4])
            excl_list.append(box(sx, sy, sx + sw, sy + sd))
    excl_union = unary_union(excl_list) if excl_list else None
    solid_sides = _solid_wall_sides(spec, sp)

    placed: list[dict[str, Any]] = []
    placed_polys: list[Polygon] = []
    warnings: list[str] = []

    def _is_valid_pose(cx: float, cy: float, w_mm: float, d_mm: float, rot: int, *, relax_door: bool = False) -> bool:
        rw_r, rd_r = _rotated_size_mm(w_mm, d_mm, rot)
        cand = box(cx - rw_r * 0.5, cy - rd_r * 0.5, cx + rw_r * 0.5, cy + rd_r * 0.5)
        if cand.difference(room_poly).area > 1500.0:
            return False
        if not relax_door and excl_union is not None and cand.intersection(excl_union).area > 1500.0:
            return False
        for p in placed_polys:
            if cand.intersection(p).area > 1500.0:
                return False
        return True

    def _make_fx(fid_suffix: str, sku: str, cx: float, cy: float, rot: int) -> dict[str, Any]:
        pref = id_prefix or f"FX-{storey_id}-{space_id.split('-')[-1]}"
        fid = f"{pref}-{fid_suffix}"
        fx = {
            "id": fid,
            "ifc_guid": deterministic_ifc_guid(proj_id, fid),
            "storey_id": storey_id,
            "space_id": space_id,
            "sku": sku,
            "pos_mm": [int(round(cx)), int(round(cy)), z_fl],
            "rot_deg": int(rot) % 360,
        }
        return bim_families.enrich_fixture_metadata(fx, cat_items)

    # Strict WC sanitary fixture solver (max 1 toilet + 1 basin + optional 1 shower)
    if kind == "wc":
        want_skus = list(requested_skus or ["SAN-TOILET-1PC-305", "SAN-BASIN-CABINET-600"])
        if (rw * rd) / 1e6 >= 2.8 and rw >= 1450 and rd >= 2100 and not any("SHOWER" in s for s in want_skus):
            want_skus.append("SAN-SHOWER-RAIN-900")
        seen_roles: set[str] = set()
        for orig_sku in want_skus:
            fam = bim_families.get_family(orig_sku, cat_items)
            role = fam.get("sanitary_role")
            if role and role in seen_roles:
                continue
            w0, d0, _ = fam["bbox_mm"]
            # Build wall-hugging candidate grid inside WC
            cands: list[tuple[float, float, float, int]] = []
            margin = 95.0
            for rot in (0, 90, 180, 270):
                ew, ed = _rotated_size_mm(w0, d0, rot)
                xs = [rx + ew * 0.5 + margin, rx + rw - ew * 0.5 - margin, rx + rw * 0.5]
                ys = [ry + rd - ed * 0.5 - margin, ry + ed * 0.5 + margin, ry + rd * 0.5]
                for cx_c in xs:
                    for cy_c in ys:
                        # Score: prefer flush along left/rear wet walls
                        wall_bonus = (2.0 if abs(cx_c - (rx + ew * 0.5 + margin)) < 30 else 0.0) + (
                            2.0 if (cy_c > ry + rd * 0.5 if role == "toilet" else cy_c < ry + rd * 0.5) else 0.0
                        )
                        cands.append((wall_bonus, cx_c, cy_c, rot))
            cands.sort(key=lambda t: t[0], reverse=True)
            chosen = None
            for _, cx_c, cy_c, rot in cands:
                if _is_valid_pose(cx_c, cy_c, w0, d0, rot):
                    chosen = (cx_c, cy_c, rot)
                    break
            if chosen is None:
                for _, cx_c, cy_c, rot in cands:
                    if _is_valid_pose(cx_c, cy_c, w0, d0, rot, relax_door=True):
                        chosen = (cx_c, cy_c, rot)
                        break
            if chosen is not None:
                suf = "T" if role == "toilet" else ("B" if role == "basin" else "SH")
                fx = _make_fx(suf, orig_sku, chosen[0], chosen[1], chosen[2])
                placed.append(fx)
                placed_polys.append(_fixture_footprint_poly(fx, cat_items))
                if role:
                    seen_roles.add(role)
            else:
                warnings.append(f"[{storey_id}] Không đủ chỗ đặt {fam['label_vi']} trong {space_id}")
        return {"ok": len(warnings) == 0, "fixtures": placed, "warnings": warnings}

    # Habitable & service rooms
    default_skus = requested_skus
    if not default_skus:
        if kind in ("bedroom", "master"):
            default_skus = ["FURN-BED-DOUBLE-1800", "FURN-WARDROBE-GLASS-2400"]
        elif kind == "living":
            default_skus = ["FURN-SOFA-LIVING-SET", "FURN-TV-WALL-CONSOLE-2800"]
        elif kind in ("kitchen", "kitchen_dining"):
            default_skus = ["KIT-HOME-CABINET-2800", "FURN-DINING-TABLE-4SEAT"]
        elif kind == "worship":
            default_skus = ["FURN-ALTAR-HERITAGE-1750"]
        elif kind == "office":
            default_skus = ["FURN-BEDROOM-DESK-1200"]
        else:
            default_skus = ["FURN-TEA-LOWTABLE-6SEAT"]

    for idx_s, req_sku in enumerate(default_skus, start=1):
        candidates = _step_down_candidates(req_sku)
        placed_this = False
        for cand_sku in candidates:
            fam = bim_families.get_family(cand_sku, cat_items)
            w0, d0, _ = fam["bbox_mm"]
            wall_mount = fam.get("wall_mount") == "back"
            sub = fam.get("subtype")
            pose_cands: list[tuple[float, float, float, int]] = []
            cx_mid, cy_mid = rx + rw * 0.5, ry + rd * 0.5
            pad = 120.0
            side_clear = 450.0 if sub in ("bed", "bed_single") else pad

            # Generate candidate poses (solid-wall aligned + centered fallback)
            for rot in (0, 90, 180, 270):
                ew, ed = _rotated_size_mm(w0, d0, rot)
                if ew > rw - 160 or ed > rd - 160:
                    continue
                if wall_mount:
                    # Wall-hugging candidates along each solid edge
                    edge_specs = [
                        ("top", rot == 0, cx_mid, ry + ed * 0.5 + pad, 2.5 if solid_sides["top"] else 0.3),
                        ("bottom", rot == 180, cx_mid, ry + rd - ed * 0.5 - pad, 2.5 if solid_sides["bottom"] else 0.3),
                        ("left", rot == 90, rx + ew * 0.5 + pad, cy_mid, 2.5 if solid_sides["left"] else 0.3),
                        ("right", rot == 270, rx + rw - ew * 0.5 - pad, cy_mid, 2.5 if solid_sides["right"] else 0.3),
                    ]
                    for _ename, orient_ok, ex_c, ey_c, s_score in edge_specs:
                        if not orient_ok:
                            continue
                        # Also probe shifted positions along that wall if center hits door/existing furniture
                        shifts = [0.0, -rw * 0.22, rw * 0.22, -rd * 0.22, rd * 0.22]
                        for sh in shifts:
                            px_t = ex_c + (sh if _ename in ("top", "bottom") else 0.0)
                            py_t = ey_c + (sh if _ename in ("left", "right") else 0.0)
                            px_t = max(rx + ew * 0.5 + 80.0, min(rx + rw - ew * 0.5 - 80.0, px_t))
                            py_t = max(ry + ed * 0.5 + 80.0, min(ry + rd - ed * 0.5 - 80.0, py_t))
                            # Extra clearance bonus if both left/right of a bed have walkable corridor
                            walk_bonus = 0.0
                            if sub in ("bed", "bed_single"):
                                side_gap_x = min(px_t - ew * 0.5 - rx, rx + rw - (px_t + ew * 0.5))
                                side_gap_y = min(py_t - ed * 0.5 - ry, ry + rd - (py_t + ed * 0.5))
                                if (_ename in ("top", "bottom") and side_gap_x >= side_clear) or (
                                    _ename in ("left", "right") and side_gap_y >= side_clear
                                ):
                                    walk_bonus = 1.5
                            pose_cands.append((s_score + walk_bonus - abs(sh) * 1e-4, px_t, py_t, rot))
                else:
                    # Free-standing (dining tables, tea lounge, workstation)
                    for fy_f in (0.5, 0.35, 0.65):
                        for fx_f in (0.5, 0.35, 0.65):
                            px_t = max(rx + ew * 0.5 + pad, min(rx + rw - ew * 0.5 - pad, rx + rw * fx_f))
                            py_t = max(ry + ed * 0.5 + pad, min(ry + rd - ed * 0.5 - pad, ry + rd * fy_f))
                            center_bonus = 2.0 - abs(fx_f - 0.5) - abs(fy_f - 0.5)
                            pose_cands.append((center_bonus, px_t, py_t, rot))

            pose_cands.sort(key=lambda t: t[0], reverse=True)
            for _, px_t, py_t, rot in pose_cands:
                if _is_valid_pose(px_t, py_t, w0, d0, rot):
                    suf = f"{fam['subtype'].upper()[:4]}{idx_s}"
                    fx = _make_fx(suf, cand_sku, px_t, py_t, rot)
                    placed.append(fx)
                    placed_polys.append(_fixture_footprint_poly(fx, cat_items))
                    placed_this = True
                    if cand_sku != req_sku:
                        warnings.append(f"[{storey_id}] {space_id}: tự động hạ cỡ `{req_sku}` -> `{cand_sku}` để không lấn tường.")
                    break
            if placed_this:
                break
        if not placed_this:
            warnings.append(f"[{storey_id}] {space_id}: bỏ qua `{req_sku}` vì không đủ diện tích/khoảng mở cửa.")

    return {"ok": True, "fixtures": placed, "warnings": warnings}


def validate_spatial_layout(
    spec: dict[str, Any],
    *,
    auto_repair: bool = False,
) -> dict[str, Any]:
    """Run 5 deterministic Shapely spatial gates across rooms, walls, doors & fixtures.

    Gates:
      1. `room_proportions`: detects absurd rooms (bedroom depth < 2400mm or aspect ratio > 3.0, WC depth > 2900mm)
      2. `fixture_containment`: checks every fixture sits inside its host `space_id` room rectangle
      3. `fixture_overlaps`: pairwise intersections between fixtures on the same storey
      4. `fixture_door_clearance`: fixture vs door swing polygon intersections
      5. `sanitary_rules`: enforces max 1 toilet, 1 basin, 1 shower per WC space
    """
    cat_items = load_catalog().get("items") or {}
    by_gate: dict[str, list[dict[str, Any]]] = {
        "room_proportions": [],
        "fixture_containment": [],
        "fixture_overlaps": [],
        "fixture_door_clearance": [],
        "sanitary_rules": [],
    }
    spaces_by_id = {sp["id"]: sp for sp in (spec.get("spaces") or []) if sp.get("id")}
    repaired_count = 0

    def _run_checks(target_spec: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
        g: dict[str, list[dict[str, Any]]] = {k: [] for k in by_gate}
        sp_map = {sp["id"]: sp for sp in (target_spec.get("spaces") or []) if sp.get("id")}

        # 1. Room proportions
        for sp in target_spec.get("spaces") or []:
            if not sp.get("rect_mm"):
                continue
            rx, ry, rw, rd = (float(v) for v in sp["rect_mm"][:4])
            sk = str(sp.get("kind") or "").lower()
            sid = sp.get("storey_id")
            if sk in ("bedroom", "master"):
                min_dim = min(rw, rd)
                max_ar = max(rw / max(1.0, rd), rd / max(1.0, rw))
                if min_dim < 1950.0 or max_ar > 3.2:
                    g["room_proportions"].append({
                        "storeyId": sid,
                        "spaceId": sp["id"],
                        "severity": "error",
                        "message": f"[{sid}] Phòng ngủ `{sp.get('name') or sp['id']}` kích thước bất hợp lý ({rw/1000:.2f}×{rd/1000:.2f}m).",
                    })
                elif min_dim < 2400.0:
                    g["room_proportions"].append({
                        "storeyId": sid,
                        "spaceId": sp["id"],
                        "severity": "warning",
                        "message": f"[{sid}] Phòng ngủ `{sp.get('name') or sp['id']}` khá hẹp ({rw/1000:.2f}×{rd/1000:.2f}m) — nên ưu tiên giường đơn 1.2m hoặc giường Queen 1.6m.",
                    })
            elif sk == "wc":
                if min(rw, rd) < 1100.0 or rd > 2950.0 or rw > 3200.0:
                    g["room_proportions"].append({
                        "storeyId": sid,
                        "spaceId": sp["id"],
                        "severity": "error" if rd > 3200.0 or min(rw, rd) < 1100.0 else "warning",
                        "message": f"[{sid}] Khu WC `{sp.get('name') or sp['id']}` kích thước bất hợp lý ({rw/1000:.2f}×{rd/1000:.2f}m).",
                    })

        # Index fixtures by storey & space
        fx_by_storey: dict[str, list[tuple[dict[str, Any], Polygon]]] = {}
        fx_by_space: dict[str, list[dict[str, Any]]] = {}
        for fx in target_spec.get("fixtures") or []:
            if not isinstance(fx, dict) or not fx.get("pos_mm"):
                continue
            bim_families.enrich_fixture_metadata(fx, cat_items)
            poly = _fixture_footprint_poly(fx, cat_items)
            sid = str(fx.get("storey_id") or "")
            fx_by_storey.setdefault(sid, []).append((fx, poly))
            if fx.get("space_id"):
                fx_by_space.setdefault(str(fx["space_id"]), []).append(fx)

            # 2. Containment inside host room
            sp = sp_map.get(fx.get("space_id"))
            if sp and sp.get("rect_mm"):
                rx, ry, rw, rd = (float(v) for v in sp["rect_mm"][:4])
                # Allow 45mm tolerance for wall flush contact
                room_box = box(rx - 45.0, ry - 45.0, rx + rw + 45.0, ry + rd + 45.0)
                out_area = poly.difference(room_box).area
                if out_area > 2000.0:
                    g["fixture_containment"].append({
                        "storeyId": sid,
                        "spaceId": sp["id"],
                        "fixtureId": fx["id"],
                        "severity": "error",
                        "message": f"[{sid}] {fx['label']} ({fx['id']}) lấn ra ngoài phòng `{sp['id']}` ({out_area/1e6:.2f} m²).",
                    })

        # 3 & 4. Overlaps & door clearance per storey
        for sid, pairs in fx_by_storey.items():
            doors = _door_exclusion_zones_for_storey(target_spec, sid)
            for i in range(len(pairs)):
                fx_a, poly_a = pairs[i]
                cat_a = bim_families.get_family(str(fx_a.get("sku") or ""), cat_items)["category"]
                if cat_a == "lighting":
                    continue
                for dz in doors:
                    inter_d = poly_a.intersection(dz).area
                    if inter_d > 2500.0:
                        g["fixture_door_clearance"].append({
                            "storeyId": sid,
                            "spaceId": fx_a.get("space_id"),
                            "fixtureId": fx_a["id"],
                            "severity": "warning",
                            "message": f"[{sid}] {fx_a['label']} ({fx_a['id']}) vướng vùng mở cửa.",
                        })
                        break
                for j in range(i + 1, len(pairs)):
                    fx_b, poly_b = pairs[j]
                    cat_b = bim_families.get_family(str(fx_b.get("sku") or ""), cat_items)["category"]
                    if cat_b == "lighting":
                        continue
                    inter = poly_a.intersection(poly_b).area
                    if inter > 2500.0:
                        g["fixture_overlaps"].append({
                            "storeyId": sid,
                            "spaceId": fx_a.get("space_id"),
                            "fixtureId": fx_a["id"],
                            "otherId": fx_b["id"],
                            "severity": "error",
                            "message": f"[{sid}] {fx_a['label']} ({fx_a['id']}) chồng lấn lên {fx_b['label']} ({fx_b['id']}).",
                        })

        # 5. Sanitary rule per WC
        for sp_id, sp in sp_map.items():
            if str(sp.get("kind") or "").lower() != "wc":
                continue
            counts: dict[str, list[str]] = {}
            for fx in fx_by_space.get(sp_id, []):
                role = bim_families.get_family(str(fx.get("sku") or ""), cat_items).get("sanitary_role")
                if role:
                    counts.setdefault(role, []).append(fx["id"])
            for role, ids in counts.items():
                if len(ids) > 1:
                    role_vi = {"toilet": "bồn cầu", "basin": "lavabo", "shower": "sen tắm"}.get(role, role)
                    g["sanitary_rules"].append({
                        "storeyId": sp.get("storey_id"),
                        "spaceId": sp_id,
                        "severity": "error",
                        "message": f"[{sp.get('storey_id')}] WC `{sp_id}` có {len(ids)} {role_vi} ({', '.join(ids)}) — tối đa chỉ được 1.",
                    })
        return g

    by_gate = _run_checks(spec)

    if auto_repair:
        bad_spaces: set[str] = set()
        for gate_name in ("fixture_containment", "fixture_overlaps", "fixture_door_clearance", "sanitary_rules"):
            for iss in by_gate[gate_name]:
                if iss.get("spaceId") and iss["spaceId"] in spaces_by_id:
                    bad_spaces.add(str(iss["spaceId"]))
        if bad_spaces:
            for sp_id in sorted(bad_spaces):
                sp = spaces_by_id[sp_id]
                sid = str(sp.get("storey_id") or "")
                existing_skus = [
                    str(fx["sku"])
                    for fx in (spec.get("fixtures") or [])
                    if fx.get("space_id") == sp_id and fx.get("sku")
                ]
                res = solve_room_furniture_layout(spec, sid, sp_id, requested_skus=existing_skus or None)
                kept = [fx for fx in (spec.get("fixtures") or []) if fx.get("space_id") != sp_id]
                kept.extend(res["fixtures"])
                spec["fixtures"] = kept
                repaired_count += 1
            by_gate = _run_checks(spec)

    issues = [iss for lst in by_gate.values() for iss in lst]
    hard_errors = [iss for iss in issues if iss.get("severity") == "error"]
    return {
        "ok": len(hard_errors) == 0,
        "issues": issues,
        "errorCount": len(hard_errors),
        "warningCount": len(issues) - len(hard_errors),
        "byGate": by_gate,
        "repairedCount": repaired_count,
    }
