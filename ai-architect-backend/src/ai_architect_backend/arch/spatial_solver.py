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
    "wc": {"min_w": 1200, "min_d": 1500, "max_w": 2800, "max_d": 3000},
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
    wc_max_d_u = (3800 // U) if wc_count_max >= 2 else (3000 // U)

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
    # Allow WC to fill the entire core depth (sharing the rear divider wall — 0mm dead void!)
    model.Add(wc_d_u <= core_u - (100 // U))

    # Objective: prefer front_target (or ~40-44% buildable depth), keep core compact (only as deep as needed),
    # and balance rear depth so bedrooms & kitchen/dining feel generous.
    tgt_f_mm = int(front_target_mm) if front_target_mm else int(round(build_d * 0.40))
    tgt_f_u = max(eff_f_min_u, min(total_u - c_min_u - eff_r_min_u, tgt_f_mm // U))
    tgt_wc_u = min(wc_max_d_u, max(wc_min_d_u, (3400 if wc_count_max >= 2 else 2400) // U))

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
        wc_d = min(max(1600, core_d - 100), 3000)
        status_name = "FALLBACK"

    # Zero-dead-void partition rule behind single WC:
    # either snap WC flush to core rear divider OR carve a usable Utility/Closet (`>= 1100mm`)
    core_rear_aux_d = 0
    if wc_count_max <= 1:
        usable_core_d = max(1600, core_d - 100)
        rem_d = usable_core_d - wc_d
        if rem_d <= 750 or (usable_core_d <= 3050 and rem_d < 1200):
            wc_d = usable_core_d
            core_rear_aux_d = 0
        elif rem_d < 1200:
            # Deep core (e.g. narrow lot u-stair): carve a proper >=1200mm utility/closet room
            wc_d = max(1800, usable_core_d - 1300)
            core_rear_aux_d = usable_core_d - wc_d - 100
        else:
            core_rear_aux_d = rem_d - 100

    return {
        "status": status_name,
        "front_d_mm": front_d,
        "core_d_mm": core_d,
        "rear_d_mm": rear_d,
        "wc_w_mm": int(wc_w_nom),
        "wc_d_mm": int(wc_d),
        "core_rear_aux_d_mm": int(core_rear_aux_d),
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
    """TRUE 3D mesh footprint polygon matching `blender_interior.py`."""
    return Polygon(bim_families.fixture_world_footprint_pts_mm(fx, cat_items))


def _door_exclusion_zones_for_storey(spec: dict[str, Any], storey_id: str) -> list[Polygon]:
    """Exact inward door swing + threshold clearance zones matching `design_sanity_auditor._openings_on_storey`."""
    from . import design_sanity_auditor as _dsa
    cat_items = load_catalog().get("items") or {}
    return [
        op["sector"]
        for op in _dsa._openings_on_storey(spec, storey_id, cat_items)
        if op["is_door"] and op["sector"] is not None and not op["sector"].is_empty
    ]


def find_clash_free_pose_in_room(
    spec: dict[str, Any],
    storey_id: str,
    space_id: str,
    sku_candidates: list[str],
    *,
    placed_polys: list[tuple[Polygon, float]] | None = None,
    wall_prefs: list[str] | None = None,
    allow_free: bool = False,
    free_rots: list[int] | None = None,
    min_aisle_mm: float = 500.0,
    wall_margin_mm: float = 20.0,
    prefer_xy: tuple[float, float] | None = None,
    block_low_windows: bool = False,
    grid_step_mm: float = 200.0,
) -> dict[str, Any]:
    """General Shapely solver placing the largest SKU that fits strictly inside a room with zero door/furniture clashes.

    Uses TRUE 3D local mesh bounds from `bim_families.fixture_local_mesh_bounds_mm` and CCW `rot_deg_for_back_wall`.
    """
    cat_items = load_catalog().get("items") or {}
    sp = next((s for s in (spec.get("spaces") or []) if isinstance(s, dict) and s.get("id") == space_id), None)
    if not sp or not sp.get("rect_mm"):
        return {"ok": False}
    storeys = {s["id"]: s for s in (spec.get("storeys") or []) if isinstance(s, dict) and s.get("id")}
    z_fl = int(float((storeys.get(storey_id) or {}).get("elevation_mm") or 0))
    rx, ry, rw, rd = (float(v) for v in sp["rect_mm"][:4])
    rx1, ry1 = rx + rw, ry + rd
    room_box = box(rx - 10.0, ry - 10.0, rx1 + 10.0, ry1 + 10.0)
    wall_ops = _cardinal_wall_openings_for_room(spec, sp)
    door_zones = [z for z in _door_exclusion_zones_for_storey(spec, storey_id) if z.intersects(room_box)]
    door_union = unary_union(door_zones).buffer(35.0) if door_zones else None
    placed = list(placed_polys or [])
    walls_order = list(wall_prefs or ("west", "east", "north", "south"))
    rots_free = list(free_rots if free_rots is not None else (0, 90, 180, 270))

    def _pose_poly(sku_c: str, px: float, py: float, rot: int) -> Polygon:
        return Polygon(bim_families.fixture_world_footprint_pts_mm({"sku": sku_c, "pos_mm": [px, py, z_fl], "rot_deg": rot}, cat_items))

    def _check_pose(poly: Polygon, back_seg: LineString | None, side: str | None) -> tuple[bool, float]:
        if poly.difference(room_box).area > 1000.0:
            return False, -1e9
        if door_union is not None and poly.intersection(door_union).area > 100.0:
            return False, -1e9
        min_d_existing = 3000.0
        for p_ex, req_gap in placed:
            if poly.intersection(p_ex).area > 500.0:
                return False, -1e9
            eff_gap = max(float(min_aisle_mm), float(req_gap)) if req_gap >= 0 else 0.0
            if eff_gap > 0.0:
                d_ex = poly.distance(p_ex)
                if d_ex < eff_gap:
                    return False, -1e9
                min_d_existing = min(min_d_existing, d_ex)
        if back_seg is not None and side is not None:
            for op in wall_ops.get(side) or []:
                if op["seg"].buffer(140.0).intersects(back_seg):
                    if op["kind"] == "door":
                        return False, -1e9
                    if block_low_windows and op["sill_mm"] < 1100.0:
                        return False, -1e9
        return True, min_d_existing

    def _score_pose(px: float, py: float, side_rank: int, door_dist: float, min_d_ex: float) -> float:
        pref_pen = math.hypot(px - prefer_xy[0], py - prefer_xy[1]) * 0.55 if prefer_xy else 0.0
        return -side_rank * 900.0 + min(door_dist, 1800.0) * 0.12 + min(min_d_ex, 1600.0) * 0.05 - pref_pen

    for sku in sku_candidates:
        lx0, ly0, lx1, ly1 = bim_families.fixture_local_mesh_bounds_mm({"sku": sku}, cat_items)
        _bx0, by0 = bim_families.fixture_back_local_vec(sku)
        # Depth from pos to back edge and front edge
        d_back = (ly1 if by0 > 0 else -ly0)
        d_front = (-ly0 if by0 > 0 else ly1)
        span_x = lx1 - lx0
        span_y = ly1 - ly0
        best: tuple[float, dict[str, Any]] | None = None

        # Wall-anchored candidates
        if wall_prefs is not None or not allow_free:
            for s_idx, side in enumerate(walls_order):
                rot = bim_families.rot_deg_for_back_wall(sku, side)
                rad = math.radians(rot)
                ca, sa = math.cos(rad), math.sin(rad)
                # Compute world-extent offsets relative to local origin (0, 0)
                wpts0 = [(ca * u - sa * v, sa * u + ca * v) for u, v in ((lx0, ly0), (lx1, ly0), (lx1, ly1), (lx0, ly1))]
                wx0_r, wx1_r = min(p[0] for p in wpts0), max(p[0] for p in wpts0)
                wy0_r, wy1_r = min(p[1] for p in wpts0), max(p[1] for p in wpts0)
                if side in ("west", "east"):
                    px = (rx + wall_margin_mm - wx0_r) if side == "west" else (rx1 - wall_margin_mm - wx1_r)
                    lo_y = ry + 35.0 - wy0_r
                    hi_y = ry1 - 35.0 - wy1_r
                    if hi_y < lo_y - 1.0:
                        continue
                    ys = [0.5 * (lo_y + hi_y)] if hi_y <= lo_y else [lo_y + i * grid_step_mm for i in range(int((hi_y - lo_y) // grid_step_mm) + 1)] + [hi_y, 0.5 * (lo_y + hi_y)]
                    if prefer_xy and lo_y <= prefer_xy[1] <= hi_y:
                        ys.append(prefer_xy[1])
                    bx_w = (rx + 10.0) if side == "west" else (rx1 - 10.0)
                    for py in ys:
                        poly = _pose_poly(sku, px, py, rot)
                        bseg = LineString([(bx_w, py + wy0_r + 60.0), (bx_w, py + wy1_r - 60.0)])
                        ok, min_d_ex = _check_pose(poly, bseg, side)
                        if ok:
                            dd = door_union.distance(poly) if door_union is not None else 2000.0
                            sc = _score_pose(px, py, s_idx, dd, min_d_ex)
                            if best is None or sc > best[0]:
                                best = (sc, {"ok": True, "sku": sku, "pos_mm": [round(px), round(py), z_fl], "rot_deg": rot, "wall_side": side, "poly": poly})
                else:
                    py = (ry + wall_margin_mm - wy0_r) if side == "south" else (ry1 - wall_margin_mm - wy1_r)
                    lo_x = rx + 35.0 - wx0_r
                    hi_x = rx1 - 35.0 - wx1_r
                    if hi_x < lo_x - 1.0:
                        continue
                    xs = [0.5 * (lo_x + hi_x)] if hi_x <= lo_x else [lo_x + i * grid_step_mm for i in range(int((hi_x - lo_x) // grid_step_mm) + 1)] + [hi_x, 0.5 * (lo_x + hi_x)]
                    if prefer_xy and lo_x <= prefer_xy[0] <= hi_x:
                        xs.append(prefer_xy[0])
                    by_w = (ry + 10.0) if side == "south" else (ry1 - 10.0)
                    for px in xs:
                        poly = _pose_poly(sku, px, py, rot)
                        bseg = LineString([(px + wx0_r + 60.0, by_w), (px + wx1_r - 60.0, by_w)])
                        ok, min_d_ex = _check_pose(poly, bseg, side)
                        if ok:
                            dd = door_union.distance(poly) if door_union is not None else 2000.0
                            sc = _score_pose(px, py, s_idx, dd, min_d_ex)
                            if best is None or sc > best[0]:
                                best = (sc, {"ok": True, "sku": sku, "pos_mm": [round(px), round(py), z_fl], "rot_deg": rot, "wall_side": side, "poly": poly})

        # Freestanding interior grid candidates
        if allow_free and best is None:
            for r_idx, rot in enumerate(rots_free):
                rad = math.radians(rot)
                ca, sa = math.cos(rad), math.sin(rad)
                wpts0 = [(ca * u - sa * v, sa * u + ca * v) for u, v in ((lx0, ly0), (lx1, ly0), (lx1, ly1), (lx0, ly1))]
                wx0_r, wx1_r = min(p[0] for p in wpts0), max(p[0] for p in wpts0)
                wy0_r, wy1_r = min(p[1] for p in wpts0), max(p[1] for p in wpts0)
                lo_x, hi_x = rx + wall_margin_mm - wx0_r, rx1 - wall_margin_mm - wx1_r
                lo_y, hi_y = ry + wall_margin_mm - wy0_r, ry1 - wall_margin_mm - wy1_r
                if hi_x < lo_x - 1.0 or hi_y < lo_y - 1.0:
                    continue
                xs = [0.5 * (lo_x + hi_x)] if hi_x <= lo_x else [lo_x + i * grid_step_mm for i in range(int((hi_x - lo_x) // grid_step_mm) + 1)] + [hi_x, 0.5 * (lo_x + hi_x)]
                ys = [0.5 * (lo_y + hi_y)] if hi_y <= lo_y else [lo_y + i * grid_step_mm for i in range(int((hi_y - lo_y) // grid_step_mm) + 1)] + [hi_y, 0.5 * (lo_y + hi_y)]
                if prefer_xy:
                    if lo_x <= prefer_xy[0] <= hi_x:
                        xs.append(prefer_xy[0])
                    if lo_y <= prefer_xy[1] <= hi_y:
                        ys.append(prefer_xy[1])
                for px in xs:
                    for py in ys:
                        poly = _pose_poly(sku, px, py, rot)
                        ok, min_d_ex = _check_pose(poly, None, None)
                        if ok:
                            dd = door_union.distance(poly) if door_union is not None else 2000.0
                            sc = _score_pose(px, py, r_idx, dd, min_d_ex)
                            if best is None or sc > best[0]:
                                best = (sc, {"ok": True, "sku": sku, "pos_mm": [round(px), round(py), z_fl], "rot_deg": rot, "wall_side": None, "poly": poly})
        if best is not None:
            return best[1]
    return {"ok": False}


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
    if s == "FURN-SOFA-LIVING-SET":
        return ["FURN-SOFA-LIVING-SET", "FURN-LOBBY-LOUNGE-SET", "FURN-TEA-LOWTABLE-6SEAT"]
    if s == "FURN-LOBBY-LOUNGE-SET":
        return ["FURN-LOBBY-LOUNGE-SET", "FURN-TEA-LOWTABLE-6SEAT"]
    if s == "FURN-DINING-TABLE-8SEAT":
        return ["FURN-DINING-TABLE-8SEAT", "FURN-DINING-TABLE-4SEAT"]
    if s == "FURN-VIP-ROUND-10SEAT":
        return ["FURN-VIP-ROUND-10SEAT", "FURN-DINING-TABLE-4SEAT"]
    return [sku]


def _cardinal_wall_openings_for_room(spec: dict[str, Any], sp: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Return opening segments grouped by cardinal wall side (`south`, `north`, `west`, `east`) of `sp`."""
    rx, ry, rw, rd = (float(v) for v in sp["rect_mm"][:4])
    sid = sp.get("storey_id")
    walls = {w["id"]: w for w in (spec.get("walls") or []) if isinstance(w, dict) and w.get("id") and w.get("storey_id") == sid}
    edge_boxes = {
        "south": box(rx - 60, ry - 200, rx + rw + 60, ry + 140),
        "north": box(rx - 60, ry + rd - 140, rx + rw + 60, ry + rd + 200),
        "west": box(rx - 200, ry - 60, rx + 140, ry + rd + 60),
        "east": box(rx + rw - 140, ry - 60, rx + rw + 200, ry + rd + 60),
    }
    res: dict[str, list[dict[str, Any]]] = {k: [] for k in edge_boxes}
    for op in spec.get("openings") or []:
        if not isinstance(op, dict) or op.get("storey_id") != sid:
            continue
        w = walls.get(op.get("host_wall_id"))
        if not w:
            continue
        (ax, ay), (bx, by) = [float(v) for v in w["start_mm"][:2]], [float(v) for v in w["end_mm"][:2]]
        L = math.hypot(bx - ax, by - ay) or 1.0
        ux, uy = (bx - ax) / L, (by - ay) / L
        off = float(op.get("offset_mm") or 0.0)
        ow = float(op.get("width_mm") or 800.0)
        p1 = (ax + ux * off, ay + uy * off)
        p2 = (ax + ux * (off + ow), ay + uy * (off + ow))
        seg = LineString([p1, p2]).buffer(60.0)
        sill = float(op.get("sill_height_mm") if op.get("sill_height_mm") is not None else (op.get("sill_mm") if op.get("sill_mm") is not None else (0.0 if op.get("kind") == "door" else 900.0)))
        info = {"id": str(op.get("id") or ""), "kind": str(op.get("kind") or "").lower(), "sill_mm": sill, "seg": seg, "mid": (0.5 * (p1[0] + p2[0]), 0.5 * (p1[1] + p2[1])), "p1": p1, "p2": p2}
        for side_k, sbox in edge_boxes.items():
            if sbox.intersects(seg):
                res[side_k].append(info)
    return res


def _oriented_access_poly(cx: float, cy: float, fx_u: float, fy_u: float, depth_mm: float, width_mm: float) -> Polygon:
    nx, ny = -fy_u, fx_u
    hw = width_mm * 0.5
    return Polygon([
        (cx - nx * hw, cy - ny * hw),
        (cx + nx * hw, cy + ny * hw),
        (cx + fx_u * depth_mm + nx * hw, cy + fy_u * depth_mm + ny * hw),
        (cx + fx_u * depth_mm - nx * hw, cy + fy_u * depth_mm - ny * hw),
    ])


def solve_wc_sanitary_layout(
    spec: dict[str, Any],
    storey_id: str,
    space_id: str,
    *,
    requested_skus: list[str] | None = None,
    project_id: str | None = None,
    id_prefix: str | None = None,
    shower_id: str | None = None,
) -> dict[str, Any]:
    """Constraint-driven wall-aware WC solver (dry→wet sequencing, flush wall-mounted mirrors/cisterns, clear approach & reachability)."""
    from .enclosure_solver import solve_shower_enclosure

    cat_items = load_catalog().get("items") or {}
    spaces = {s["id"]: s for s in (spec.get("spaces") or []) if isinstance(s, dict) and s.get("id")}
    sp = spaces.get(space_id)
    if not sp or not sp.get("rect_mm"):
        return {"ok": False, "fixtures": [], "warnings": [f"Không tìm thấy không gian WC `{space_id}`."]}

    proj_id = str(project_id or spec.get("project_id") or "AA-PROJ")
    storeys = {s["id"]: s for s in (spec.get("storeys") or []) if isinstance(s, dict) and s.get("id")}
    z_fl = int(float((storeys.get(storey_id) or {}).get("elevation_mm") or 0))
    rx, ry, rw, rd = (float(v) for v in sp["rect_mm"][:4])
    rx1, ry1 = rx + rw, ry + rd
    room_poly = box(rx + 4.0, ry + 4.0, rx1 - 4.0, ry1 - 4.0)
    room_inner = box(rx + 2.0, ry + 2.0, rx1 - 2.0, ry1 - 2.0)

    wall_ops = _cardinal_wall_openings_for_room(spec, sp)
    door_infos = [op for ops in wall_ops.values() for op in ops if op["kind"] == "door"]
    door_mid = door_infos[0]["mid"] if door_infos else (rx + rw, ry + rd * 0.25)
    door_zones = [z for z in _door_exclusion_zones_for_storey(spec, storey_id) if z.intersects(room_poly)]
    door_union = unary_union(door_zones) if door_zones else None

    want_skus = list(requested_skus or ["SAN-TOILET-1PC-305", "SAN-BASIN-CABINET-600"])
    has_shower_req = any("SHOWER" in str(s).upper() for s in want_skus)
    want_shower = has_shower_req or ((rw * rd) / 1e6 >= 2.8 and rw >= 1650.0 and rd >= 1850.0)
    toilet_sku = next((s for s in want_skus if "TOILET" in str(s).upper()), "SAN-TOILET-1PC-305")
    basin_sku = next((s for s in want_skus if "BASIN" in str(s).upper() or "LAVABO" in str(s).upper()), "SAN-BASIN-CABINET-600")
    shower_sku = next((s for s in want_skus if "SHOWER" in str(s).upper()), "SAN-SHOWER-RAIN-900")

    pref = id_prefix or f"FX-{storey_id}-WC"
    sh_id = shower_id or f"FX-{space_id}-SHOWER"

    def _make_fx_rec(fid: str, sku: str, cx: float, cy: float, rot: int, sz_override: list[int] | None = None) -> dict[str, Any]:
        fx = {
            "id": fid,
            "ifc_guid": deterministic_ifc_guid(proj_id, fid),
            "storey_id": storey_id,
            "space_id": space_id,
            "sku": sku,
            "pos_mm": [int(round(cx)), int(round(cy)), z_fl],
            "rot_deg": int(rot) % 360,
        }
        if sz_override:
            fx["size_mm"] = sz_override
        return bim_families.enrich_fixture_metadata(fx, cat_items)

    def _wall_candidates_for(sku: str, fw: float, fd: float, *, allow_high_win: bool = True) -> list[tuple[str, float, float, int, tuple[float, float], Polygon, Polygon]]:
        """Generate flush wall-anchored poses along all 4 walls avoiding doors, low windows, and elbow-pinched corners."""
        cands: list[tuple[str, float, float, int, tuple[float, float], Polygon, Polygon]] = []
        back_gap = 14.0
        side_pad = 185.0 if "TOILET" in sku.upper() else 60.0
        for side in ("west", "north", "east", "south"):
            rot = bim_families.rot_deg_for_back_wall(sku, side)
            (_bx, _by), (fx_u, fy_u) = bim_families.fixture_world_back_front_vecs(sku, rot)
            obs_side = wall_ops[side]
            is_ns = side in ("south", "north")
            if is_ns:
                span_lo, span_hi = rx + fw * 0.5 + side_pad, rx1 - fw * 0.5 - side_pad
                if span_hi < span_lo:
                    span_lo, span_hi = rx + fw * 0.5 + 45.0, rx1 - fw * 0.5 - 45.0
                if span_hi < span_lo:
                    continue
                cy_c = (ry + fd * 0.5 + back_gap) if side == "south" else (ry1 - fd * 0.5 - back_gap)
                steps = max(1, int((span_hi - span_lo) // 60) + 1)
                coords = [span_lo + (span_hi - span_lo) * (i / max(1, steps - 1)) for i in range(steps)] if steps > 1 else [0.5 * (span_lo + span_hi)]
                # Ensure corner-offset and mid-wall positions are always probed
                coords.extend([span_lo, 0.5 * (span_lo + span_hi), span_hi])
                seen_c: set[int] = set()
                for cx_c in coords:
                    ck = int(round(cx_c))
                    if ck in seen_c:
                        continue
                    seen_c.add(ck)
                    fp = box(cx_c - fw * 0.5, cy_c - fd * 0.5, cx_c + fw * 0.5, cy_c + fd * 0.5)
                    back_y = (ry + 5.0) if side == "south" else (ry1 - 5.0)
                    back_seg = LineString([(cx_c - fw * 0.45, back_y), (cx_c + fw * 0.45, back_y)]).buffer(140.0)
                    blocked_op = any(
                        op["seg"].intersects(back_seg) and (op["kind"] == "door" or (not allow_high_win and op["sill_mm"] < 1400.0) or op["sill_mm"] < 1100.0)
                        for op in obs_side
                    )
                    if blocked_op:
                        continue
                    front_cy = (cy_c + fd * 0.5) if side == "south" else (cy_c - fd * 0.5)
                    acc_d = 540.0 if "TOILET" in sku.upper() else 520.0
                    acc_w = min(fw + 40.0, 480.0)
                    acc = _oriented_access_poly(cx_c, front_cy, fx_u, fy_u, acc_d, acc_w)
                    if acc.difference(box(rx - 20, ry - 20, rx1 + 20, ry1 + 20)).area > 25_000.0:
                        continue
                    cands.append((side, cx_c, cy_c, rot, (fx_u, fy_u), fp, acc))
            else:
                span_lo, span_hi = ry + fw * 0.5 + side_pad, ry1 - fw * 0.5 - side_pad
                if span_hi < span_lo:
                    span_lo, span_hi = ry + fw * 0.5 + 45.0, ry1 - fw * 0.5 - 45.0
                if span_hi < span_lo:
                    continue
                cx_c = (rx + fd * 0.5 + back_gap) if side == "west" else (rx1 - fd * 0.5 - back_gap)
                steps = max(1, int((span_hi - span_lo) // 60) + 1)
                coords = [span_lo + (span_hi - span_lo) * (i / max(1, steps - 1)) for i in range(steps)] if steps > 1 else [0.5 * (span_lo + span_hi)]
                coords.extend([span_lo, 0.5 * (span_lo + span_hi), span_hi])
                seen_c = set()
                for cy_c in coords:
                    ck = int(round(cy_c))
                    if ck in seen_c:
                        continue
                    seen_c.add(ck)
                    fp = box(cx_c - fd * 0.5, cy_c - fw * 0.5, cx_c + fd * 0.5, cy_c + fw * 0.5)
                    back_x = (rx + 5.0) if side == "west" else (rx1 - 5.0)
                    back_seg = LineString([(back_x, cy_c - fw * 0.45), (back_x, cy_c + fw * 0.45)]).buffer(140.0)
                    blocked_op = any(
                        op["seg"].intersects(back_seg) and (op["kind"] == "door" or (not allow_high_win and op["sill_mm"] < 1400.0) or op["sill_mm"] < 1100.0)
                        for op in obs_side
                    )
                    if blocked_op:
                        continue
                    front_cx = (cx_c + fd * 0.5) if side == "west" else (cx_c - fd * 0.5)
                    acc_d = 540.0 if "TOILET" in sku.upper() else 520.0
                    acc_w = min(fw + 40.0, 480.0)
                    acc = _oriented_access_poly(front_cx, cy_c, fx_u, fy_u, acc_d, acc_w)
                    if acc.difference(box(rx - 20, ry - 20, rx1 + 20, ry1 + 20)).area > 25_000.0:
                        continue
                    cands.append((side, cx_c, cy_c, rot, (fx_u, fy_u), fp, acc))
        return cands

    # Try with shower first (sized 900x900 or 850x850), then without shower if tight
    shower_configs: list[tuple[dict[str, Any], Polygon, Polygon, tuple[float, float]] | None] = []
    if want_shower:
        sh_sizes = (900, 850) if min(rw, rd) >= 1750 else (850, 800)
        corners = [
            ("NW", rx, ry1, 1, -1, ("north", "west")),
            ("NE", rx1, ry1, -1, -1, ("north", "east")),
            ("SW", rx, ry, 1, 1, ("south", "west")),
            ("SE", rx1, ry, -1, 1, ("south", "east")),
        ]
        # Prefer corner farthest from WC entry door with zero door openings on its walls
        scored_corners = []
        for cname, cx_k, cy_k, sx_dir, sy_dir, cwalls in corners:
            has_d = any(op["kind"] == "door" and op["seg"].intersects(box(cx_k - 960, cy_k - 960, cx_k + 960, cy_k + 960)) for cw in cwalls for op in wall_ops[cw])
            if has_d:
                continue
            dist_d = math.hypot((cx_k + sx_dir * 450.0) - door_mid[0], (cy_k + sy_dir * 450.0) - door_mid[1])
            scored_corners.append((dist_d, cname, cx_k, cy_k, sx_dir, sy_dir))
        scored_corners.sort(key=lambda t: t[0], reverse=True)
        for sz_s in sh_sizes:
            for _dist_d, _cname, cx_k, cy_k, sx_dir, sy_dir in scored_corners:
                sh_cx = cx_k + sx_dir * (sz_s * 0.5 + 8.0)
                sh_cy = cy_k + sy_dir * (sz_s * 0.5 + 8.0)
                sh_fx = _make_fx_rec(sh_id, shower_sku, sh_cx, sh_cy, 0, [sz_s, sz_s, 2100])
                sol = solve_shower_enclosure(sh_fx, spec, sp)
                bx0, by0, bx1, by1 = [float(v) for v in sol["bounds_mm"]]
                sh_fp = box(bx0, by0, bx1, by1)
                if sh_fp.difference(box(rx - 5, ry - 5, rx1 + 5, ry1 + 5)).area > 10_000.0:
                    continue
                if door_union is not None and sh_fp.intersection(door_union).area > 30_000.0:
                    continue
                dside = str(sol.get("door_side") or "south")
                if dside == "south":
                    sh_acc = box(bx0 + 40, by0 - 520, bx1 - 40, by0 - 5)
                    sh_pt = (0.5 * (bx0 + bx1), by0 - 260)
                elif dside == "north":
                    sh_acc = box(bx0 + 40, by1 + 5, bx1 - 40, by1 + 520)
                    sh_pt = (0.5 * (bx0 + bx1), by1 + 260)
                elif dside == "west":
                    sh_acc = box(bx0 - 520, by0 + 40, bx0 - 5, by1 - 40)
                    sh_pt = (bx0 - 260, 0.5 * (by0 + by1))
                else:
                    sh_acc = box(bx1 + 5, by0 + 40, bx1 + 520, by1 - 40)
                    sh_pt = (bx1 + 260, 0.5 * (by0 + by1))
                if sh_acc.difference(box(rx - 20, ry - 20, rx1 + 20, ry1 + 20)).area > 60_000.0:
                    continue
                shower_configs.append((sh_fx, sh_fp, sh_acc, sh_pt))
                break
            if shower_configs:
                break
    shower_configs.append(None)

    fam_t = bim_families.get_family(toilet_sku, cat_items)
    fam_b = bim_families.get_family(basin_sku, cat_items)
    tw, td = float(fam_t["bbox_mm"][0]), float(fam_t["bbox_mm"][1])
    bw, bd = float(fam_b["bbox_mm"][0]), float(fam_b["bbox_mm"][1])
    t_cands = _wall_candidates_for(toilet_sku, tw, td, allow_high_win=True)
    b_cands = _wall_candidates_for(basin_sku, bw, bd, allow_high_win=True)

    best_score = -1e9
    best_pack: tuple[dict[str, Any], dict[str, Any], dict[str, Any] | None] | None = None

    for sh_cfg in shower_configs:
        sh_fx, sh_fp, sh_acc, sh_pt = sh_cfg if sh_cfg is not None else (None, None, None, None)
        t_valid = []
        for tc in t_cands:
            side_t, cx_t, cy_t, rot_t, fvt, fpt, acct = tc
            if door_union is not None and fpt.intersection(door_union).area > 20_000.0:
                continue
            if sh_fp is not None and fpt.intersection(sh_fp.buffer(80.0)).area > 500.0:
                continue
            if sh_fp is not None and acct.intersection(sh_fp).area > 10_000.0:
                continue
            if sh_acc is not None and fpt.intersection(sh_acc).area > 15_000.0:
                continue
            t_valid.append(tc)

        b_valid = []
        for bc in b_cands:
            side_b, cx_b, cy_b, rot_b, fvb, fpb, accb = bc
            if door_union is not None and fpb.intersection(door_union).area > 20_000.0:
                continue
            if sh_fp is not None and fpb.intersection(sh_fp.buffer(40.0)).area > 500.0:
                continue
            if sh_acc is not None and fpb.intersection(sh_acc).area > 15_000.0:
                continue
            b_valid.append(bc)

        if not t_valid or not b_valid:
            continue

        # Sub-sample cleanly if very large grid
        if len(t_valid) > 40:
            t_valid = t_valid[:: max(1, len(t_valid) // 36)]
        if len(b_valid) > 40:
            b_valid = b_valid[:: max(1, len(b_valid) // 36)]

        found_for_sh = False
        for side_t, cx_t, cy_t, rot_t, fvt, fpt, acct in t_valid:
            t_acc_pt = Point(cx_t + fvt[0] * (td * 0.5 + 260.0), cy_t + fvt[1] * (td * 0.5 + 260.0))
            for side_b, cx_b, cy_b, rot_b, fvb, fpb, accb in b_valid:
                # Strict non-overlap between footprints & front approach zones
                if fpt.intersection(fpb.buffer(120.0)).area > 500.0:
                    continue
                if acct.intersection(fpb).area > 15_000.0:
                    continue
                if accb.intersection(fpt).area > 15_000.0:
                    continue
                b_acc_pt = Point(cx_b + fvb[0] * (bd * 0.5 + 260.0), cy_b + fvb[1] * (bd * 0.5 + 260.0))
                # Quick connectivity check (same free-floor component from door)
                obstacles = [fpt, fpb] + ([sh_fp] if sh_fp is not None else [])
                free_floor = room_inner.difference(unary_union(obstacles)).buffer(-140.0)
                if free_floor.is_empty:
                    continue
                # Score: dry-to-wet layout (basin closer to door than toilet), same-wall plumbing efficiency,
                # toilet tucked beside (not directly centered across) entry door line-of-sight, generous spacing,
                # and bonus for including a full glass shower cabin.
                d_basin = math.hypot(cx_b - door_mid[0], cy_b - door_mid[1])
                d_toilet = math.hypot(cx_t - door_mid[0], cy_t - door_mid[1])
                same_wall_bonus = 240.0 if side_t == side_b else 0.0
                opposite_wall_penalty = -320.0 if {side_t, side_b} in ({"north", "south"}, {"east", "west"}) else 0.0
                dry_wet_bonus = 200.0 if d_basin <= d_toilet + 60.0 else -80.0
                not_facing_door_bonus = 180.0 if (
                    abs(cy_t - door_mid[1]) >= 280.0 if abs(door_mid[0] - rx1) < 250.0 or abs(door_mid[0] - rx) < 250.0
                    else abs(cx_t - door_mid[0]) >= 280.0
                ) else -60.0
                sep_mm = math.hypot(cx_t - cx_b, cy_t - cy_b)
                shower_bonus = 450.0 if sh_fx is not None else 0.0
                parts = list(free_floor.geoms) if hasattr(free_floor, "geoms") else [free_floor]
                dp = Point(max(rx + 60, min(rx1 - 60, door_mid[0] + (-180 if door_mid[0] > rx + rw * 0.5 else 180))), max(ry + 60, min(ry1 - 60, door_mid[1])))
                reach_ok = False
                for pt_comp in parts:
                    if pt_comp.buffer(220.0).contains(dp) and pt_comp.buffer(220.0).contains(t_acc_pt) and pt_comp.buffer(220.0).contains(b_acc_pt):
                        if sh_pt is None or pt_comp.buffer(240.0).contains(Point(sh_pt)):
                            reach_ok = True
                            break
                if not reach_ok:
                    continue
                score = shower_bonus + same_wall_bonus + opposite_wall_penalty + dry_wet_bonus + not_facing_door_bonus + min(sep_mm, 1400.0) * 0.25 - d_basin * 0.08
                if score > best_score:
                    best_score = score
                    best_pack = (
                        _make_fx_rec(f"{pref}-T", toilet_sku, cx_t, cy_t, rot_t),
                        _make_fx_rec(f"{pref}-B", basin_sku, cx_b, cy_b, rot_b),
                        sh_fx,
                    )
                    found_for_sh = True
        if found_for_sh and sh_fx is not None:
            break

    if best_pack is not None:
        t_fx, b_fx, sh_fx = best_pack
        out_fxs = [t_fx, b_fx] + ([sh_fx] if sh_fx is not None else [])
        warns = [] if (sh_fx is not None or not want_shower) else [f"[{storey_id}] WC `{space_id}` bỏ qua buồng tắm kính để đảm bảo thông thủy bồn cầu & lavabo."]
        return {"ok": True, "fixtures": out_fxs, "warnings": warns}

    return {"ok": False, "fixtures": [], "warnings": [f"[{storey_id}] Không tìm được phương án bố trí thiết bị WC hợp lệ trong `{space_id}` ({rw:.0f}×{rd:.0f}mm)."]}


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
    placed_aisle_polys: list[Polygon] = []
    warnings: list[str] = []

    def _is_valid_pose(cx: float, cy: float, w_mm: float, d_mm: float, rot: int, *, relax_door: bool = False, chair_polys_fn=None) -> bool:
        rw_r, rd_r = _rotated_size_mm(w_mm, d_mm, rot)
        cand = box(cx - rw_r * 0.5, cy - rd_r * 0.5, cx + rw_r * 0.5, cy + rd_r * 0.5)
        if cand.difference(room_poly).area > 1500.0:
            return False
        if not relax_door and excl_union is not None and cand.intersection(excl_union).area > 1500.0:
            return False
        for p in placed_polys:
            if cand.intersection(p).area > 1500.0:
                return False
        for ap in placed_aisle_polys:
            if cand.intersection(ap).area > 15_000.0:
                return False
        if chair_polys_fn is not None:
            for cp in chair_polys_fn(cx, cy, rot):
                if cp.difference(room_poly).area > 2000.0:
                    return False
                if not relax_door and excl_union is not None and cp.intersection(excl_union).area > 2000.0:
                    return False
                for p in placed_polys:
                    if cp.intersection(p).area > 2000.0:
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

    # Strict wall-aware WC sanitary fixture solver (max 1 toilet + 1 basin + optional 1 shower)
    if kind == "wc":
        return solve_wc_sanitary_layout(
            spec,
            storey_id,
            space_id,
            requested_skus=requested_skus,
            project_id=project_id,
            id_prefix=id_prefix,
        )

    # Habitable & service rooms — unified TRUE 3D solver via `find_clash_free_pose_in_room`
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

    # Map `_solid_wall_sides` ('top'=south, 'bottom'=north, 'left'=west, 'right'=east) -> cardinal prefs
    _side_map = (("west", "left"), ("east", "right"), ("north", "bottom"), ("south", "top"))
    solid_wall_prefs = [c for c, k in _side_map if solid_sides.get(k)] + [c for c, k in _side_map if not solid_sides.get(k)]

    placed_3d: list[tuple[Polygon, float]] = []
    for st_obj in spec.get("stairs") or []:
        if st_obj.get("storey_id") == storey_id and st_obj.get("rect_mm"):
            sx, sy, sw, sd = (float(v) for v in st_obj["rect_mm"][:4])
            placed_3d.append((box(sx, sy, sx + sw, sy + sd), 0.0))

    # Place back-mounted items first (beds, cabinets, wardrobes, TV consoles, altars) before freestanding tables/chairs
    ordered_skus = sorted(
        list(enumerate(default_skus, start=1)),
        key=lambda t: (0 if bim_families.get_family(t[1], cat_items).get("wall_mount") == "back" and "ISLAND" not in str(t[1]).upper() and "SOFA" not in str(t[1]).upper() else 1, t[0]),
    )
    for idx_s, req_sku in ordered_skus:
        candidates = _step_down_candidates(req_sku)
        fam_r = bim_families.get_family(req_sku, cat_items)
        sub_r = str(fam_r.get("subtype") or "")
        su_r = str(req_sku or "").upper()
        wall_mount = fam_r.get("wall_mount") == "back" and "ISLAND" not in su_r and "ARMCHAIR" not in su_r
        if sub_r == "kitchen" and "ISLAND" not in su_r:
            aisle_req = 800.0
        elif "ISLAND" in su_r:
            aisle_req = 780.0
        elif sub_r == "wardrobe":
            aisle_req = 620.0
        elif sub_r in ("bed", "bed_single"):
            aisle_req = 600.0
        elif sub_r == "tv_console":
            aisle_req = 0.0
        else:
            aisle_req = 500.0
        # For TV/sofa viewing pairs, relax spacing from TV console only
        res_p = find_clash_free_pose_in_room(
            spec,
            storey_id,
            space_id,
            candidates,
            placed_polys=placed_3d,
            wall_prefs=solid_wall_prefs if wall_mount else [],
            allow_free=not wall_mount,
            min_aisle_mm=aisle_req,
            wall_margin_mm=20.0 if wall_mount else 120.0,
            block_low_windows=(sub_r == "wardrobe"),
            grid_step_mm=180.0,
        )
        if res_p.get("ok"):
            cand_sku = str(res_p["sku"])
            fam_c = bim_families.get_family(cand_sku, cat_items)
            suf = f"{fam_c['subtype'].upper()[:4]}{idx_s}"
            fx = _make_fx(suf, cand_sku, float(res_p["pos_mm"][0]), float(res_p["pos_mm"][1]), int(res_p["rot_deg"]))
            placed.append(fx)
            # Reserve working aisle gap required by S7 (`FURNITURE_CRAMPED_AISLE`) and S2 (`front_approach`)
            reserved_gap = 780.0 if (sub_r == "kitchen" and "ISLAND" not in su_r) else (680.0 if "ISLAND" in su_r else (580.0 if sub_r == "wardrobe" else (0.0 if sub_r == "tv_console" else 480.0)))
            placed_3d.append((res_p["poly"], reserved_gap))
            if cand_sku != req_sku:
                warnings.append(f"[{storey_id}] {space_id}: tự động hạ cỡ `{req_sku}` -> `{cand_sku}` để không lấn tường.")
        else:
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

    # Merge deterministic Design Sanity gates (`S1_wall_anchor`, `S2_front_approach_clearance`, `S3_door_to_fixture_reachability`, `S5_no_dead_voids`)
    from . import design_sanity_auditor

    def _merge_sanity(target_spec: dict[str, Any], gate_dict: dict[str, list[dict[str, Any]]]) -> None:
        ds = design_sanity_auditor.audit_design_sanity(target_spec, auto_repair=False)
        for gname in (
            "S1_wall_anchor",
            "S2_front_approach_clearance",
            "S3_door_to_fixture_reachability",
            "S4_door_swing_clear",
            "S5_no_dead_voids",
            "S7_fixture_overlap_containment",
        ):
            lst = gate_dict.setdefault(gname, [])
            for iss in (ds.get("byGate") or {}).get(gname) or []:
                lst.append({**iss, "message": iss.get("message_vi", "")})

    _merge_sanity(spec, by_gate)

    if auto_repair:
        bad_spaces: set[str] = set()
        for gate_name in (
            "fixture_containment",
            "fixture_overlaps",
            "fixture_door_clearance",
            "sanitary_rules",
            "S1_wall_anchor",
            "S2_front_approach_clearance",
            "S3_door_to_fixture_reachability",
        ):
            for iss in by_gate.get(gate_name) or []:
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
                res = solve_room_furniture_layout(
                    spec,
                    sid,
                    sp_id,
                    requested_skus=existing_skus or None,
                    id_prefix=f"FX-{sid}-WC" if str(sp.get("kind") or "").lower() == "wc" else None,
                )
                if res.get("fixtures"):
                    kept = [fx for fx in (spec.get("fixtures") or []) if fx.get("space_id") != sp_id]
                    kept.extend(res["fixtures"])
                    spec["fixtures"] = kept
                    repaired_count += 1
            by_gate = _run_checks(spec)
            _merge_sanity(spec, by_gate)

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
