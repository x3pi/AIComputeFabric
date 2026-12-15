"""General-Purpose Architectural U-Staircase, Slab Void, Atrium Balustrade & Elderly Glass Home-Lift Engine (`stair_studio.py`).

Eliminates full-hall-width placeholder stair boxes and over-cut upper slab voids across all building widths (`4m..24m`):
  1. Computes ergonomic 2-flight U-turn staircases (`u_turn_x` for wide halls >= 5.2m, `u_turn_y` for narrow townhouses/shophouses)
     with full-width sunlit mid-landings (`Chiếu nghỉ`), central lightwells (`Giếng thang`), Sinh `4n+1` risers, and `2h+b` stride.
  2. Cuts ONLY the exact stairwell opening (and optional glass home-lift shaft) in upper `SLAB-F*` `void_rects_mm`, preserving
     100% solid reinforced-concrete circulation galleries on upper floors (`Sảnh thang T2+`).
  3. Synthesizes panoramic stairwell daylight windows on the East facade, L-shaped tempered-glass F2 stairwell guardrails,
     cascading stairwell chandelier lighting, and (for multi-storey `elderly_friendly` wide villas) a 360° shaftless Panoramic
     Glass Home Elevator (`LIFT-HOME-GLASS-450KG`) so seniors reach upper worship/terrace floors effortlessly.
  4. Provides exact 3D geometry decomposition (sloped RC waist slabs, mid-landing slab, beveled oak treads, risers, under-nosing
     2700K LED strips, sloped glass balustrades & continuous handrails) and multi-void 2D slab splitting for Blender & CAD 2D.
"""
import math


def split_rect_around_voids(base_rect: list[float], void_rects: list[list[float]], min_strip: float = 40.0) -> list[list[float]]:
    """Exact 2D rectangle subtraction: splits `base_rect = [x, y, w, d]` around N `void_rects` into non-overlapping sub-rectangles."""
    pieces = [[float(base_rect[0]), float(base_rect[1]), float(base_rect[2]), float(base_rect[3])]]
    for vr in void_rects or []:
        if not vr or len(vr) < 4:
            continue
        vx0, vy0, vw, vd = float(vr[0]), float(vr[1]), float(vr[2]), float(vr[3])
        vx1, vy1 = vx0 + vw, vy0 + vd
        next_pieces: list[list[float]] = []
        for px, py, pw, pd in pieces:
            px1, py1 = px + pw, py + pd
            # No overlap
            if vx1 <= px + 1.0 or vx0 >= px1 - 1.0 or vy1 <= py + 1.0 or vy0 >= py1 - 1.0:
                next_pieces.append([px, py, pw, pd])
                continue
            ix0, iy0 = max(px, vx0), max(py, vy0)
            ix1, iy1 = min(px1, vx1), min(py1, vy1)
            # Bottom strip (`py .. iy0`)
            if iy0 - py >= min_strip:
                next_pieces.append([px, py, pw, iy0 - py])
            # Top strip (`iy1 .. py1`)
            if py1 - iy1 >= min_strip:
                next_pieces.append([px, iy1, pw, py1 - iy1])
            # Left middle strip (`px .. ix0`, `iy0 .. iy1`)
            if ix0 - px >= min_strip and iy1 - iy0 >= min_strip:
                next_pieces.append([px, iy0, ix0 - px, iy1 - iy0])
            # Right middle strip (`ix1 .. px1`, `iy0 .. iy1`)
            if px1 - ix1 >= min_strip and iy1 - iy0 >= min_strip:
                next_pieces.append([ix1, iy0, px1 - ix1, iy1 - iy0])
        pieces = next_pieces
    return pieces


def _tread_mm(storey_h_mm, h_r: float) -> int:
    """Tread depth from the 2h+b comfort rule; every number is data (`stairs` in engineering_presize_vn.json)."""
    from .lib_store import load_engineering_rules
    R = load_engineering_rules()["stairs"]
    tread = R["tread_tall_mm"] if storey_h_mm >= R["tall_storey_h_mm"] else R["tread_default_mm"]
    if not (R["comfort_min_mm"] <= 2.0 * h_r + tread <= R["comfort_max_mm"]):
        tread = int(round(R["comfort_target_mm"] - 2.0 * h_r))
    return tread


def u_stair_flight1(storey_h_mm: int, riser_bounds: tuple[float, float, float] | None = None) -> dict:
    """Pure: risers / tread / flight-1 treads and run of a 2-flight U stair for one storey height — the SAME
    numbers plan_stair_for_hall and decompose_stair_3d use (Sinh risers, tread 290/280, 2h+b fallback)."""
    from .spec_schema import choose_sinh_risers
    min_r, max_r, tgt_r = riser_bounds or (145.0, 178.0, 160.0)
    n_risers = choose_sinh_risers(int(storey_h_mm), tgt_r, min_r, max_r)
    h_r = float(storey_h_mm) / max(1, n_risers)
    tread_mm = _tread_mm(storey_h_mm, h_r)
    n_f1_treads = max(5, (n_risers + 1) // 2 - 1)
    return {"n_risers": n_risers, "riser_mm": h_r, "tread_mm": tread_mm, "n_f1_treads": n_f1_treads, "run_mm": n_f1_treads * tread_mm}


def required_u_stair_length_mm(storey_h_mm: int, flight_w_mm: float, landing_min_mm: float = 900.0,
                               landing_clear_under_mm: float = 0.0, landing_thickness_mm: float = 180.0,
                               riser_bounds: tuple[float, float, float] | None = None) -> int:
    """Pure: stair-well length a straight-run U stair needs = flight-1 run at the declared tread + a landing
    no shallower than max(landing_min, flight width). With `landing_clear_under_mm` (a door head beside the
    landing): flight 1 gets enough risers that the landing underside clears it (unequal flights)."""
    f1 = u_stair_flight1(storey_h_mm, riser_bounds=riser_bounds)
    n_t1 = f1["n_f1_treads"]
    if landing_clear_under_mm > 0:
        n1 = int(math.ceil((float(landing_clear_under_mm) + float(landing_thickness_mm)) / f1["riser_mm"] - 1e-9))
        n_t1 = max(n_t1, min(f1["n_risers"] - 4, n1) - 1)
    return int(math.ceil(n_t1 * f1["tread_mm"] + max(float(landing_min_mm), float(flight_w_mm))))


def u_stair_geometry(st_item: dict, building_w_mm: float = None) -> dict:
    """Plan geometry of a 2-flight U stair AS BUILT: derived from decompose_stair_3d (the single geometry source
    the 3D model, IFC, 2D plans and the gates all read) -> flight-1 treads, run, effective tread, landing
    rectangle (x0, y0, x1, y1) and the landing top above the storey floor (mm)."""
    sx, sy, sw, sd = (float(v) for v in st_item["rect_mm"][:4])
    n_r = max(8, int(st_item.get("num_risers") or 21))
    hr = float(st_item.get("riser_height_mm") or (float(st_item.get("total_rise_mm") or 3600.0) / n_r))
    W = building_w_mm or st_item.get("_building_w_mm") or 2.0 * (sx + sw)  # unknown width: east-anchored (old default)
    dec = decompose_stair_3d(st_item, 0.0, hr * n_r, W_building_mm=float(W))
    n_t1 = len(dec["f1_steps"])
    lb = dec["landing_box"]
    if dec["layout"] == "u_turn_x":
        run = abs(dec["waist1"][1][0] - dec["waist1"][0][0]) * 1000.0
    else:
        run = abs(dec["waist1"][1][1] - dec["waist1"][0][1]) * 1000.0
    return {"layout": dec["layout"], "n_t1": n_t1, "run_mm": run, "eff_tread_mm": run / n_t1,
            "landing": (lb[0] * 1000.0, lb[1] * 1000.0, lb[3] * 1000.0, lb[4] * 1000.0), "landing_top_mm": lb[5] * 1000.0,
            "flight1_risers": n_t1 + 1}


def stair_plan_parts(st_item: dict, building_w_mm: float = None) -> dict:
    """Plan rectangles (mm, x0, y0, x1, y1) of the stair AS BUILT (decompose_stair_3d): every tread of both
    flights and every landing slab (main + flight-2 extension). 2D plans draw these, so plan = 3D model."""
    sx, sy, sw, sd = (float(v) for v in st_item["rect_mm"][:4])
    n_r = max(8, int(st_item.get("num_risers") or 21))
    hr = float(st_item.get("riser_height_mm") or (float(st_item.get("total_rise_mm") or 3600.0) / n_r))
    W = building_w_mm or st_item.get("_building_w_mm") or 2.0 * (sx + sw)
    dec = decompose_stair_3d(st_item, 0.0, hr * n_r, W_building_mm=float(W))
    mm = lambda t: (t[0] * 1000.0, t[1] * 1000.0, t[2] * 1000.0, t[3] * 1000.0)  # noqa: E731
    lands = [dec["landing_box"]] + ([dec["landing_ext_box"]] if dec.get("landing_ext_box") else [])
    return {"layout": dec["layout"], "treads": [mm(t) for t in dec["f1_steps"]] + [mm(t) for t in dec["f2_steps"]],
            "landings": [(b[0] * 1000.0, b[1] * 1000.0, b[3] * 1000.0, b[4] * 1000.0) for b in lands]}


def declare_built_treads(spec: dict) -> list:
    """Make each stair's declared tread_depth_mm equal what decompose_stair_3d builds (available run / treads,
    floored to mm) when the well is shorter — the gate then judges the real stair (2h+b), never a nominal value."""
    log = []
    for st in spec.get("stairs") or []:
        if not st.get("rect_mm") or not st.get("tread_depth_mm"):
            continue
        eff = int(u_stair_geometry(st)["eff_tread_mm"])
        if eff < int(st["tread_depth_mm"]):
            log.append({"stair": st["id"], "declared_mm": int(st["tread_depth_mm"]), "built_mm": eff})
            st["tread_depth_mm"] = eff
    return log


def _slide_door(spec: dict, op: dict, is_clear, step_mm: int = 50):
    """Nearest offset along the host wall where `is_clear(spec)` holds with the door moved there; stays on the wall,
    off wall junctions (other walls' ends touching it, +- half thickness + 50 mm), off other openings, and joins the
    same rooms on both sides (unassigned circulation floor allowed). Returns the offset or None; spec unchanged."""
    walls = {w["id"]: w for w in (spec.get("walls") or [])}
    w = walls.get(op.get("host_wall_id"))
    if not w:
        return None
    (ax, ay), (bx, by) = w["start_mm"][:2], w["end_mm"][:2]
    L = math.hypot(bx - ax, by - ay)
    if L <= 0:
        return None
    ux, uy = (bx - ax) / L, (by - ay) / L
    width = float(op.get("width_mm") or 900.0)
    blocked = []  # (lo, hi) offsets along the wall the door may not overlap
    for o2 in spec["openings"]:
        if o2 is not op and o2.get("host_wall_id") == op["host_wall_id"]:
            blocked.append((float(o2.get("offset_mm") or 0) - 50.0, float(o2.get("offset_mm") or 0) + float(o2.get("width_mm") or 0) + 50.0))
    for w2 in spec.get("walls") or []:
        if w2 is w or w2.get("storey_id") != w.get("storey_id"):
            continue
        for px, py in (w2["start_mm"][:2], w2["end_mm"][:2]):
            t = (px - ax) * ux + (py - ay) * uy
            d = abs((px - ax) * uy - (py - ay) * ux)
            if -1.0 <= t <= L + 1.0 and d <= float(w.get("thickness_mm") or 100) * 0.5 + 1.0:
                half = float(w2.get("thickness_mm") or 100) * 0.5 + 50.0
                blocked.append((t - half, t + half))
    orig = float(op.get("offset_mm") or 0.0)
    sp_rects = [(sp["id"], sp["rect_mm"]) for sp in (spec.get("spaces") or [])
                if sp.get("storey_id") == op.get("storey_id") and isinstance(sp.get("rect_mm"), list) and len(sp["rect_mm"]) == 4]

    def _sides(off: float) -> tuple:
        # spaces 300/600 mm either side of the door centre: the door must keep joining the same two rooms
        mx, my = ax + ux * (off + width * 0.5), ay + uy * (off + width * 0.5)
        out = []
        for sgn in (-1.0, 1.0):
            ids = set()
            for dist in (300.0, 600.0):
                px, py = mx - uy * dist * sgn, my + ux * dist * sgn
                ids |= {i for i, (x, y, ww, dd) in sp_rects if x <= px <= x + ww and y <= py <= y + dd}
            out.append(frozenset(ids))
        return tuple(out)
    sides0 = _sides(orig)
    for k in range(1, int(L // step_mm) + 1):
        for cand in (orig - k * step_mm, orig + k * step_mm):
            if cand < 100.0 or cand + width > L - 100.0:
                continue
            sides = _sides(cand)
            if any(cand < hi and cand + width > lo for lo, hi in blocked) or any(sd and sd != s0 for sd, s0 in zip(sides, sides0)):
                continue
            op["offset_mm"] = int(cand)
            ok = is_clear(spec)
            op["offset_mm"] = int(orig) if float(int(orig)) == orig else orig
            if ok:
                return int(cand)
    return None


def clear_doors_from_landings(spec: dict, R: dict = None, step_mm: int = 50) -> list:
    """Slide every door that a stair mid-landing hangs over (arch_checks.stair_landing_door_issues), then every door
    whose swing hits a flight or a fixture (gate A2), along its host wall to the nearest clear offset (_slide_door).
    A move never creates a landing or swing clash elsewhere. In place; returns a log. No clear offset: left as is."""
    from .arch_checks import door_swing_issues, load_design_rules, stair_hall_passage_issues, stair_landing_door_issues
    R = R or load_design_rules()
    stairs = spec.get("stairs") or []

    def _blocked_by_landing(op_id: str) -> bool:
        return any(f"chắn cửa {op_id} " in " ".join(stair_landing_door_issues(st, spec, R)) for st in stairs)

    log = []
    for st in stairs:
        for _ in range(4):
            bad = stair_landing_door_issues(st, spec, R)
            if not bad:
                break
            op = next(o for o in spec["openings"] if o.get("kind") == "door" and f"chắn cửa {o['id']} " in bad[0])
            orig = int(op.get("offset_mm") or 0)
            best = _slide_door(spec, op, lambda sp, op=op: not _blocked_by_landing(op["id"]) and not door_swing_issues(sp, op, R), step_mm)
            if best is None:
                log.append({"door": op["id"], "stair": st["id"], "moved": False})
                break
            op["offset_mm"] = best
            log.append({"door": op["id"], "stair": st["id"], "moved": True, "from_offset_mm": orig, "to_offset_mm": best})
    def _unreachable(op_id: str) -> bool:
        return any(op_id in i for i in stair_hall_passage_issues(spec, R))

    # doors the stair-hall passage cannot reach (e.g. top floor: opening onto the arriving stair's well)
    for op in spec.get("openings") or []:
        if op.get("kind") != "door" or not _unreachable(op["id"]):
            continue
        orig = int(op.get("offset_mm") or 0)
        best = _slide_door(spec, op, lambda sp, op=op: not _unreachable(op["id"]) and not _blocked_by_landing(op["id"])
                           and not door_swing_issues(sp, op, R), step_mm)
        if best is not None:
            op["offset_mm"] = best
        log.append({"door": op["id"], "reason": "passage", "moved": best is not None,
                    **({"from_offset_mm": orig, "to_offset_mm": best} if best is not None else {})})
    for op in spec.get("openings") or []:
        if op.get("kind") != "door" or not door_swing_issues(spec, op, R):
            continue
        orig = int(op.get("offset_mm") or 0)
        best = _slide_door(spec, op, lambda sp, op=op: not door_swing_issues(sp, op, R) and not _blocked_by_landing(op["id"])
                           and not _unreachable(op["id"]), step_mm)
        if best is not None:
            op["offset_mm"] = best
            log.append({"door": op["id"], "reason": "swing", "moved": True, "from_offset_mm": orig, "to_offset_mm": best})
            continue
        # no clear spot on the wall: open the leaf to the other side instead (kept only if that side is clear)
        old_dir = op.get("swing_dir", "in_pos")
        op["swing_dir"] = "in_neg" if old_dir == "in_pos" else "in_pos"
        if door_swing_issues(spec, op, R):
            op["swing_dir"] = old_dir
            log.append({"door": op["id"], "reason": "swing", "moved": False})
        else:
            log.append({"door": op["id"], "reason": "swing", "moved": False, "swing_flipped_to": op["swing_dir"]})
    return log


def plan_stair_for_hall(
    W_mm: int,
    hall_x_mm: int,
    hall_w_mm: int,
    y_mid1_mm: int,
    core_d_mm: int,
    storey_h_mm: int,
    elderly_friendly: bool = False,
    riser_bounds: tuple[float, float, float] | None = None,
) -> dict:
    """Compute realistic architectural U-stair `rect_mm`, orientation (`u_turn_x` or `u_turn_y`), landing depth, and upper slab void."""
    from .spec_schema import choose_sinh_risers
    min_r, max_r, tgt_r = riser_bounds or (145.0, 178.0, 160.0)
    n_risers = choose_sinh_risers(int(storey_h_mm), tgt_r, min_r, max_r)
    h_r = float(storey_h_mm) / max(1, n_risers)
    tread_mm = _tread_mm(storey_h_mm, h_r)
    n_f1_risers = (n_risers + 1) // 2  # e.g., 13 risers (12 treads + landing)
    n_f1_treads = max(5, n_f1_risers - 1)
    n_f2_risers = n_risers - n_f1_risers  # e.g., 12 risers (11 treads + upper slab arrival)
    n_f2_treads = max(5, n_f2_risers - 1)

    from .design_rules import load_design_rules
    R = load_design_rules()
    x_fit = None
    if hall_w_mm >= 5400:
        # u_turn_x only when flight 1 fits at the declared tread: corridor 1600 preferred, down to the rule minimum
        fw_x = int((min(core_d_mm - 620, 2 * (1180 if elderly_friendly else 1120) + 220) - 220) // 2)
        need_x = n_f1_treads * tread_mm + max(int(R["stair_landing_min_mm"]), 1220 if elderly_friendly else 1150, fw_x)
        for corr in (1600, int(R["stair_side_corridor_min_mm"])):
            if need_x <= hall_w_mm - corr:
                x_fit = corr
                break
    if x_fit is not None:
        # Wide Villa / Commercial Hall (`u_turn_x`): runs East-West anchored at the sunlit East exterior wall!
        flight_w = 1180 if elderly_friendly else 1120
        well_gap = 220
        st_d = min(core_d_mm - 620, 2 * flight_w + well_gap)
        flight_w = int((st_d - well_gap) // 2)
        landing_d = 1220 if elderly_friendly else 1150
        run_x = n_f1_treads * tread_mm
        st_w = min(hall_w_mm - x_fit, run_x + landing_d)
        st_x = (W_mm - 220) - st_w
        # Hug the South hall partition (`y_mid1 + 120`) so North corridor & rear suite doors (`y_mid2`) stay 100% unobstructed!
        st_y = y_mid1_mm + 120
        # Upper slab void starts 2 treads inside Flight 1 (`> 3.3m` clear headroom!) and aligns with top riser of Flight 2!
        f2_run = n_f2_treads * tread_mm
        void_x0 = (st_x + st_w) - landing_d - f2_run
        slab_void = [int(void_x0), int(st_y), int((st_x + st_w) - void_x0), int(st_d)]
        return {
            "rect_mm": [int(st_x), int(st_y), int(st_w), int(st_d)],
            "layout": "u_turn_x",
            "flight_width_mm": int(flight_w),
            "well_gap_mm": int(well_gap),
            "landing_depth_mm": int(landing_d),
            "tread_depth_mm": int(tread_mm),
            "num_risers": int(n_risers),
            "clear_headroom_mm": 2450,
            "slab_void_mm": slab_void,
        }
    else:
        # Townhouse / Shophouse Hall (`u_turn_y`): runs North-South on East side, leaving solid West hallway corridor!
        st_w = min(2300, max(int(R.get("stair_u_min_width_mm", 1680)), hall_w_mm - int(R.get("stair_side_corridor_min_mm", 1000))))
        well_gap = 160 if st_w >= 1900 else 120
        flight_w = int((st_w - well_gap) // 2)
        st_x = (W_mm - 200) - st_w
        landing_d = int(max(float(R.get("stair_landing_min_mm", 900)), flight_w))
        need = required_u_stair_length_mm(storey_h_mm, flight_w, landing_d, riser_bounds=riser_bounds)
        # floor-level landing (entry + arrival of stacked U stairs) in front of the first tread, hall starts 50 mm
        # after the front core partition; the well runs to 100 mm before the rear partition and never squeezes treads
        floor_land = max(int(R.get("stair_floor_landing_min_mm", 900)), flight_w)
        st_y = y_mid1_mm + 100 + floor_land  # front partition up to 200 thick (roof-floor MID-FRONT wall)
        st_d = max(2400, (y_mid1_mm + core_d_mm - 100) - st_y, need)
        landing_d = int(st_d - u_stair_flight1(storey_h_mm, riser_bounds=riser_bounds)["run_mm"]) if st_d > need else landing_d
        slab_void = [int(st_x), int(st_y + tread_mm), int(st_w), int(st_d - tread_mm)]
        return {
            "rect_mm": [int(st_x), int(st_y), int(st_w), int(st_d)],
            "layout": "u_turn_y",
            "flight_width_mm": int(flight_w),
            "well_gap_mm": int(well_gap),
            "landing_depth_mm": int(landing_d),
            "tread_depth_mm": int(tread_mm),
            "num_risers": int(n_risers),
            "clear_headroom_mm": 2350,
            "slab_void_mm": slab_void,
        }


def decompose_stair_3d(st_it: dict, z_base_mm: float, total_rise_mm: float, W_building_mm: float = 16000.0) -> dict:
    """Decompose any `STAIR-*` item into exact millimeter-accurate 3D architectural components:
    - `flight1_steps`: list of `(x0, y0, x1, y1, z_top)` in meters
    - `flight2_steps`: list of `(x0, y0, x1, y1, z_top)` in meters
    - `landing_box`: `(x0, y0, z0, x1, y1, z1)` in meters
    - `waist1`: `(p_start_xyz, p_end_xyz, width_m, thickness_m, axis)`
    - `waist2`: `(p_start_xyz, p_end_xyz, width_m, thickness_m, axis)`
    - `rails`: list of sloped/horizontal handrail & tempered-glass balustrade segments `((x1,y1,z1), (x2,y2,z2))`
    """
    sx, sy, sw, sd = [float(v) for v in st_it["rect_mm"]]
    layout = str(st_it.get("layout") or ("u_turn_x" if sw > sd * 1.15 else "u_turn_y"))
    n_r = max(8, int(st_it.get("num_risers") or 21))
    hr = float(total_rise_mm) / n_r
    # Risers to reach the mid-landing: equal split, or `flight1_risers` (unequal flights: the planner raises the
    # landing above a door head beside it). Clamped so each flight keeps >= 4 risers.
    # (a split made for another riser count — the stair was re-planned since — is stale and ignored)
    f1_req = st_it.get("flight1_risers") if int(st_it.get("flight1_risers_of") or n_r) == n_r else None
    n_f1 = min(n_r - 4, max(4, int(f1_req or (n_r + 1) // 2)))
    n_t1 = max(3, n_f1 - 1)     # Intermediate treads in Flight 1 (e.g. 12)
    n_f2 = n_r - n_f1           # Risers from mid-landing to upper floor (e.g. 12)
    n_t2 = max(3, n_f2 - 1)     # Intermediate treads in Flight 2 (e.g. 11)
    z_land = z_base_mm + n_f1 * hr

    f1_steps, f2_steps, rails = [], [], []

    if layout == "u_turn_x":
        well = float(st_it.get("well_gap_mm") or 220.0)
        fw = float(st_it.get("flight_width_mm") or ((sd - well) * 0.5))
        land_d = float(st_it.get("landing_depth_mm") or min(1220.0, sw * 0.27))
        # If mirrored lot (`sx < W - (sx + sw)`), mid-landing hugs West wall; otherwise hugs East wall!
        east_anchored = (sx + sw * 0.5) >= (W_building_mm * 0.5)
        run1 = max(1200.0, sw - land_d)
        step_dx1 = run1 / n_t1
        tread_d2 = float(st_it.get("tread_depth_mm") or step_dx1)
        run2 = min(run1, n_t2 * tread_d2)
        step_dx2 = run2 / n_t2

        y1_a, y1_b = sy, sy + fw
        y2_a, y2_b = sy + sd - fw, sy + sd
        y_inner1 = y1_b - 35.0
        y_inner2 = y2_a + 35.0

        # flight 2 at the declared tread, anchored at its arrival edge (the start edge of flight 1); any gap between
        # its top tread and the landing becomes a landing extension on the flight-2 band
        z_top = z_base_mm + total_rise_mm
        if east_anchored:
            x_land0, x_land1 = sx + sw - land_d, sx + sw
            x_f2, d2, arrive = sx + run2, -1.0, sx
            x_land_edge = x_land0
        else:
            x_land0, x_land1 = sx, sx + land_d
            x_f2, d2, arrive = sx + sw - run2, 1.0, sx + sw
            x_land_edge = x_land1
        x1_start, d1 = (sx, 1.0) if east_anchored else (sx + sw, -1.0)
        for i in range(n_t1):
            p0, p1 = x1_start + d1 * i * step_dx1, x1_start + d1 * (i + 1) * step_dx1
            f1_steps.append((min(p0, p1) / 1000.0, y1_a / 1000.0, max(p0, p1) / 1000.0, y1_b / 1000.0, (z_base_mm + (i + 1) * hr) / 1000.0))
        for j in range(n_t2):
            p0, p1 = x_f2 + d2 * j * step_dx2, x_f2 + d2 * (j + 1) * step_dx2
            f2_steps.append((min(p0, p1) / 1000.0, y2_a / 1000.0, max(p0, p1) / 1000.0, y2_b / 1000.0, (z_land + (j + 1) * hr) / 1000.0))
        ym1, ym2 = 0.5 * (y1_a + y1_b) / 1000.0, 0.5 * (y2_a + y2_b) / 1000.0
        w1 = ((x1_start / 1000.0, ym1, z_base_mm / 1000.0), (x_land_edge / 1000.0, ym1, (z_land - hr * 0.4) / 1000.0), fw / 1000.0)
        w2 = ((x_f2 / 1000.0, ym2, z_land / 1000.0), (arrive / 1000.0, ym2, (z_top - hr * 0.4) / 1000.0), fw / 1000.0)
        rails.append(((x1_start / 1000.0, y_inner1 / 1000.0, z_base_mm / 1000.0), (x_land_edge / 1000.0, y_inner1 / 1000.0, z_land / 1000.0)))
        rails.append(((x_land_edge / 1000.0, y_inner1 / 1000.0, z_land / 1000.0), (x_land_edge / 1000.0, y_inner2 / 1000.0, z_land / 1000.0)))
        if abs(x_land_edge - x_f2) > 1.0:
            rails.append(((x_land_edge / 1000.0, y_inner2 / 1000.0, z_land / 1000.0), (x_f2 / 1000.0, y_inner2 / 1000.0, z_land / 1000.0)))
        rails.append(((x_f2 / 1000.0, y_inner2 / 1000.0, z_land / 1000.0), (arrive / 1000.0, y_inner2 / 1000.0, z_top / 1000.0)))
        ext = ((min(x_f2, x_land_edge) / 1000.0, y2_a / 1000.0, (z_land - 180.0) / 1000.0, max(x_f2, x_land_edge) / 1000.0, y2_b / 1000.0, z_land / 1000.0)
               if abs(x_land_edge - x_f2) > 1.0 else None)

        landing_box = (x_land0 / 1000.0, sy / 1000.0, (z_land - 180.0) / 1000.0, x_land1 / 1000.0, (sy + sd) / 1000.0, z_land / 1000.0)
        return {"layout": "u_turn_x", "east_anchored": east_anchored, "hr_m": hr / 1000.0, "f1_steps": f1_steps, "f2_steps": f2_steps, "landing_box": landing_box,
                "landing_ext_box": ext, "n_f1_risers": n_f1, "waist1": w1, "waist2": w2, "rails": rails}

    # `u_turn_y`: Flight 1 rises North (+Y) on West half, Mid-Landing at North end, Flight 2 rises South (-Y) on East half
    well = float(st_it.get("well_gap_mm") or max(120.0, sw * 0.08))
    fw = float(st_it.get("flight_width_mm") or ((sw - well) * 0.5))
    land_d = float(st_it.get("landing_depth_mm") or min(1050.0, sd * 0.30))
    run1 = max(1200.0, sd - land_d)
    step_dy1 = run1 / n_t1
    # flight 2 at the declared tread (it used to be stretched over flight 1's run: 3480/11 = 316 mm declared 290)
    run2 = min(run1, n_t2 * float(st_it.get("tread_depth_mm") or step_dy1))
    step_dy2 = run2 / n_t2
    x1_a, x1_b = sx, sx + fw
    x2_a, x2_b = sx + sw - fw, sx + sw
    y_land0, y_land1 = sy + sd - land_d, sy + sd
    for i in range(n_t1):
        ya = sy + i * step_dy1
        yb = sy + (i + 1) * step_dy1
        f1_steps.append((x1_a / 1000.0, ya / 1000.0, x1_b / 1000.0, yb / 1000.0, (z_base_mm + (i + 1) * hr) / 1000.0))
    y_f2 = sy + run2  # flight 2 starts here so it arrives exactly at the upper-floor edge (sy)
    for j in range(n_t2):
        yb = y_f2 - j * step_dy2
        ya = y_f2 - (j + 1) * step_dy2
        f2_steps.append((x2_a / 1000.0, ya / 1000.0, x2_b / 1000.0, yb / 1000.0, (z_land + (j + 1) * hr) / 1000.0))
    w1 = ((0.5 * (x1_a + x1_b) / 1000.0, sy / 1000.0, z_base_mm / 1000.0), (0.5 * (x1_a + x1_b) / 1000.0, y_land0 / 1000.0, (z_land - hr * 0.4) / 1000.0), fw / 1000.0)
    w2 = ((0.5 * (x2_a + x2_b) / 1000.0, y_f2 / 1000.0, z_land / 1000.0), (0.5 * (x2_a + x2_b) / 1000.0, sy / 1000.0, (z_base_mm + total_rise_mm - hr * 0.4) / 1000.0), fw / 1000.0)
    x_in1, x_in2 = (x1_b - 35.0) / 1000.0, (x2_a + 35.0) / 1000.0
    rails.append(((x_in1, sy / 1000.0, z_base_mm / 1000.0), (x_in1, y_land0 / 1000.0, z_land / 1000.0)))
    rails.append(((x_in1, y_land0 / 1000.0, z_land / 1000.0), (x_in2, y_land0 / 1000.0, z_land / 1000.0)))
    if y_land0 - y_f2 > 1.0:
        rails.append(((x_in2, y_land0 / 1000.0, z_land / 1000.0), (x_in2, y_f2 / 1000.0, z_land / 1000.0)))
    rails.append(((x_in2, y_f2 / 1000.0, z_land / 1000.0), (x_in2, sy / 1000.0, (z_base_mm + total_rise_mm) / 1000.0)))
    landing_box = (sx / 1000.0, y_land0 / 1000.0, (z_land - 180.0) / 1000.0, (sx + sw) / 1000.0, y_land1 / 1000.0, z_land / 1000.0)
    ext = (x2_a / 1000.0, y_f2 / 1000.0, (z_land - 180.0) / 1000.0, x2_b / 1000.0, y_land0 / 1000.0, z_land / 1000.0) if y_land0 - y_f2 > 1.0 else None
    return {"layout": "u_turn_y", "east_anchored": True, "hr_m": hr / 1000.0, "f1_steps": f1_steps, "f2_steps": f2_steps, "landing_box": landing_box,
            "landing_ext_box": ext, "n_f1_risers": n_f1, "waist1": w1, "waist2": w2, "rails": rails}


_EDGE_DEFAULTS = {"stair_guard_min_drop_mm": 762, "stair_wall_contact_tol_mm": 150, "stair_guard_height_mm": 920,
                  "stair_landing_beam_b_mm": 220, "stair_landing_beam_h_mm": 300, "stair_open_side_stringer": True}


def _rule(R: dict, k: str):
    v = (R or {}).get(k)
    return _EDGE_DEFAULTS[k] if v is None else v


def _walls_near_line(spec: dict, storey_id: str, p0: tuple, p1: tuple, tol: float) -> list:
    """Walls of `storey_id` parallel to the segment p0-p1 (mm, plan) whose face lies within `tol` of it and that
    run along it: [(wall, centre-line distance, covered fraction)]."""
    (ax, ay), (bx, by) = p0, p1
    L = math.hypot(bx - ax, by - ay) or 1.0
    ux, uy = (bx - ax) / L, (by - ay) / L
    out = []
    for w in spec.get("walls") or []:
        if w.get("storey_id") != storey_id:
            continue
        (wx0, wy0), (wx1, wy1) = w["start_mm"][:2], w["end_mm"][:2]
        wl = math.hypot(wx1 - wx0, wy1 - wy0)
        if wl <= 0 or abs((wx1 - wx0) / wl * ux + (wy1 - wy0) / wl * uy) < 0.98:
            continue
        d = abs((wx0 - ax) * uy - (wy0 - ay) * ux)
        if d - float(w.get("thickness_mm") or 100) * 0.5 > tol:
            continue
        t0, t1 = sorted(((wx0 - ax) * ux + (wy0 - ay) * uy, (wx1 - ax) * ux + (wy1 - ay) * uy))
        cov = max(0.0, min(L, t1) - max(0.0, t0)) / L
        if cov > 0:
            out.append((w, d, cov))
    return out


def stair_edge_treatment(st_item: dict, spec: dict, z_base_mm: float, total_rise_mm: float, R: dict = None) -> dict:
    """Pure, layout-agnostic (reads the built geometry, decompose_stair_3d): what the OUTER edges of the stair need.

    - `guards`: each run of the stair-rect boundary with no wall within stair_wall_contact_tol_mm, that somewhere drops
      more than stair_guard_min_drop_mm to the floor below (floor-level start and the arrival edge excluded) ->
      polyline [(x, y, z_walk)] mm, 35 mm inside the edge, through tread centres / landing ends. The 3D model puts a
      guard + handrail on it (and a closed stringer when stair_open_side_stringer).
    - `landing_beams`: the landing edge that faces a wall gets a landing beam (dầm chiếu nghỉ) on that wall line,
      spanning between the columns on it (else the wall ends), stair_landing_beam_b_mm x _h_mm under the landing top;
      it also closes the gap between slab and wall. A landing with neither such a wall nor a beam -> `free_landings`.
    All boxes / points in absolute mm."""
    R = R or {}
    dec = decompose_stair_3d(st_item, z_base_mm, total_rise_mm, W_building_mm=float((spec.get("site") or {}).get("width_mm") or 16000.0))
    hr = dec["hr_m"] * 1000.0
    sx, sy, sw, sd = (float(v) for v in st_item["rect_mm"][:4])
    sid = st_item.get("storey_id")
    tol = float(_rule(R, "stair_wall_contact_tol_mm"))
    drop_min = float(_rule(R, "stair_guard_min_drop_mm"))
    z_top = z_base_mm + total_rise_mm
    boxes = [("t", (x0 * 1e3, y0 * 1e3, x1 * 1e3, y1 * 1e3), zt * 1e3) for (x0, y0, x1, y1, zt) in dec["f1_steps"] + dec["f2_steps"]]
    lands = [dec["landing_box"]] + ([dec["landing_ext_box"]] if dec.get("landing_ext_box") else [])
    boxes += [("l", (b[0] * 1e3, b[1] * 1e3, b[3] * 1e3, b[4] * 1e3), b[5] * 1e3) for b in lands]

    def _top(px, py):
        best = None
        for kind, (x0, y0, x1, y1), zt in boxes:
            if x0 - 1 <= px <= x1 + 1 and y0 - 1 <= py <= y1 + 1 and (best is None or zt > best[2]):
                best = (kind, (x0, y0, x1, y1), zt)
        return best

    corners = [(sx, sy), (sx + sw, sy), (sx + sw, sy + sd), (sx, sy + sd)]
    guards, step = [], 25.0
    for i in range(4):
        (ax, ay), (bx, by) = corners[i], corners[(i + 1) % 4]
        L = math.hypot(bx - ax, by - ay)
        ux, uy = (bx - ax) / L, (by - ay) / L
        nx, ny = -uy, ux                       # inward normal (corners run counter-clockwise)
        walls = _walls_near_line(spec, sid, (ax, ay), (bx, by), tol)
        run, runs = [], []
        n = int(L // step)
        for k in range(n + 1):
            t = min(L, k * step)
            px, py = ax + ux * t + nx * 35.0, ay + uy * t + ny * 35.0
            hit = _top(px, py)
            walled = any(_on_wall(w, ax + ux * t, ay + uy * t) for w, _d, _c in walls)
            ok = hit is not None and not walled and hit[2] < z_top - 1.5 * hr
            if ok:
                run.append((t, px, py, hit))
            elif run:
                runs.append(run); run = []
        if run:
            runs.append(run)
        for run in runs:
            if max(h[2] for _t, _x, _y, h in run) - z_base_mm <= drop_min:
                continue
            pts = []
            for j, (t, px, py, (kind, bb, zt)) in enumerate(run):
                prev = run[j - 1][3] if j else None
                nxt = run[j + 1][3] if j + 1 < len(run) else None
                if kind == "l":                 # landing: both ends at its top
                    if prev is None or prev[1] != bb or nxt is None or nxt[1] != bb:
                        pts.append((px, py, zt))
                elif prev is None or prev[1] != bb:   # tread: once, at its centre projected on the edge
                    tc = (0.5 * (bb[0] + bb[2]) - ax) * ux + (0.5 * (bb[1] + bb[3]) - ay) * uy
                    tc = min(max(tc, run[0][0]), run[-1][0])
                    pts.append((ax + ux * tc + nx * 35.0, ay + uy * tc + ny * 35.0, zt))
            if len(pts) >= 2:
                guards.append({"side": i, "points": _simplify(pts), "max_drop_mm": round(max(h[2] for *_x, h in run) - z_base_mm),
                               "outward": (round(-nx, 6), round(-ny, 6))})

    beams, free = [], []
    for b in lands[:1]:                        # the main landing; its flight-2 extension is cast with it
        x0, y0, x1, y1, ztop = b[0] * 1e3, b[1] * 1e3, b[3] * 1e3, b[4] * 1e3, b[5] * 1e3
        best = None                            # the longest landing edge along a wall (a side wall only if none)
        for (p0, p1) in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
            elen = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
            for w, d, cov in _walls_near_line(spec, sid, p0, p1, tol):
                if cov >= 0.9 and (best is None or (elen, -d) > (best[4], -best[1])):
                    best = (w, d, p0, p1, elen)
        if best is None:
            free.append(tuple(round(v) for v in (x0, y0, x1, y1)))
            continue
        w = best[0]
        (wx0, wy0), (wx1, wy1) = w["start_mm"][:2], w["end_mm"][:2]
        horiz = abs(wy1 - wy0) < abs(wx1 - wx0)
        c = 0.5 * (wy0 + wy1) if horiz else 0.5 * (wx0 + wx1)
        lo, hi = (x0, x1) if horiz else (y0, y1)
        wt = float(w.get("thickness_mm") or 100)
        on_axis = [cc for cc in spec.get("columns") or [] if cc.get("storey_id") == sid and cc.get("center_mm")
                   and abs((cc["center_mm"][1] if horiz else cc["center_mm"][0]) - c) <= wt * 0.5 + 1]
        cols = [(cc["center_mm"][0] if horiz else cc["center_mm"][1]) for cc in on_axis]
        left = [v for v in cols if v <= lo + 1]
        right = [v for v in cols if v >= hi - 1]
        wlo, whi = sorted((wx0, wx1) if horiz else (wy0, wy1))
        half = float(_rule(R, "stair_landing_beam_b_mm")) * 0.5
        hb = float(st_item.get("landing_beam_h_mm") or _rule(R, "stair_landing_beam_h_mm"))
        z_bot = ztop - hb
        # doors in this wall: a door outside the landing whose head is above the beam underside rules out the long
        # (column-to-column) beam; the beam then spans the landing edge only, on a stair post where no wall meets it
        z_fl = z_base_mm
        side = float(R.get("stair_door_side_clear_mm", 0) or 0)
        blocked = False
        for op in spec.get("openings") or []:
            if op.get("host_wall_id") != w["id"]:
                continue
            o0 = (wlo if (wx0 <= wx1 if horiz else wy0 <= wy1) else whi)
            sgn = 1.0 if (wx1 >= wx0 if horiz else wy1 >= wy0) else -1.0
            d0 = o0 + sgn * float(op.get("offset_mm") or 0)
            d1 = d0 + sgn * float(op.get("width_mm") or 900)
            d0, d1 = sorted((d0, d1))
            head = z_fl + float(op.get("sill_height_mm") or 0) + float(op.get("height_mm") or 2100)
            if head > z_bot + 0.5 and (d1 + side <= lo or d0 - side >= hi):
                blocked = True
        posts = []
        if left and right and not blocked:
            a0, a1, kind = max(left), min(right), "column_to_column"
        else:
            # short beam over the landing edge: each end on a column / crossing wall within tol, else a stair post
            ends = []
            for e, sgn in ((lo, -1.0), (hi, 1.0)):
                near_col = [v for v in cols if abs(v - e) <= tol + 150]
                # a wall crossing the beam axis at this end (perpendicular walls only: w itself is parallel)
                cross = _walls_near_line(spec, sid, *(((e, c - 1), (e, c + 1)) if horiz else ((c - 1, e), (c + 1, e))), tol)
                if near_col:
                    ends.append(min(near_col, key=lambda v: abs(v - e)))
                elif cross or (e <= wlo + tol or e >= whi - tol) or not cols:
                    ends.append(e)                     # on a crossing wall / the wall end / a load-bearing wall (no frame)
                else:
                    pw = float(_rule(R, "stair_landing_beam_b_mm"))
                    p0, p1 = (e, e + pw) if sgn < 0 else (e - pw, e)
                    posts.append((p0, c - half, z_base_mm, p1, c + half, z_bot) if horiz else (c - half, p0, z_base_mm, c + half, p1, z_bot))
                    ends.append(e)
            a0, a1, kind = ends[0], ends[1], ("landing_edge" if cols else "on_wall")
        box_ = (a0, c - half, z_bot, a1, c + half, ztop) if horiz else (c - half, a0, z_bot, c + half, a1, ztop)
        beams.append({"wall": w["id"], "span_mm": round(a1 - a0), "on_columns": kind == "column_to_column", "kind": kind,
                      "box_mm": tuple(round(v, 1) for v in box_), "posts_mm": [tuple(round(v, 1) for v in p) for p in posts]})
    return {"guards": guards, "landing_beams": beams, "free_landings": free, "riser_mm": hr}


def _on_wall(w: dict, px: float, py: float) -> bool:
    """The boundary point lies alongside wall `w` (its projection falls inside the wall's length)."""
    (ax, ay), (bx, by) = w["start_mm"][:2], w["end_mm"][:2]
    L = math.hypot(bx - ax, by - ay) or 1.0
    t = ((px - ax) * (bx - ax) + (py - ay) * (by - ay)) / L
    return -1.0 <= t <= L + 1.0


def _simplify(pts: list) -> list:
    """Drop vertices collinear (in 3D, 1 mm) with their neighbours."""
    out = [pts[0]]
    for j in range(1, len(pts) - 1):
        a, b, c = out[-1], pts[j], pts[j + 1]
        ab = [b[k] - a[k] for k in range(3)]
        ac = [c[k] - a[k] for k in range(3)]
        lac = math.sqrt(sum(v * v for v in ac)) or 1.0
        cr = [ab[1] * ac[2] - ab[2] * ac[1], ab[2] * ac[0] - ab[0] * ac[2], ab[0] * ac[1] - ab[1] * ac[0]]
        if math.sqrt(sum(v * v for v in cr)) / lac > 1.0:
            out.append(b)
    out.append(pts[-1])
    return [tuple(round(v, 1) for v in p) for p in out]


def stair_solid_boxes_mm(st_item: dict, z_base_mm: float, total_rise_mm: float, building_w_mm: float, waist_mm: float = 150.0) -> dict:
    """The stair as built (decompose_stair_3d — the geometry the 3D model draws), as solid boxes in absolute mm:
    each tread is a block one riser high plus the waist slab under it (ASSUMED 150 mm: a block approximation of the
    sloped waist), each landing slab is its exact slab. Used by the IFC body and the clash gate."""
    dec = decompose_stair_3d(st_item, z_base_mm, total_rise_mm, W_building_mm=building_w_mm)
    hr = dec["hr_m"] * 1000.0
    waist = float(waist_mm)
    treads = []
    for fl, steps in (("f1", dec["f1_steps"]), ("f2", dec["f2_steps"])):
        for (x0, y0, x1, y1, zt) in steps:
            treads.append((fl, (x0 * 1000.0, y0 * 1000.0, max(float(z_base_mm), zt * 1000.0 - hr - waist), x1 * 1000.0, y1 * 1000.0, zt * 1000.0)))
    lands = [dec["landing_box"]] + ([dec["landing_ext_box"]] if dec.get("landing_ext_box") else [])
    return {"treads": treads, "landings": [tuple(v * 1000.0 for v in b) for b in lands]}



def door_clear_volume_mm(op: dict, wall: dict, z_floor_mm: float, R: dict) -> tuple:
    """Clear volume a door needs (absolute mm box x0, y0, z0, x1, y1, z1): the opening widened by
    stair_door_side_clear_mm each side, stair_door_approach_mm deep on BOTH sides of the wall, from the floor up to
    the door head + stair_door_head_margin_mm. Axis-aligned walls (the planner's) — a skewed wall gets its AABB."""
    (ax, ay), (bx, by) = wall["start_mm"][:2], wall["end_mm"][:2]
    L = math.hypot(bx - ax, by - ay) or 1.0
    ux, uy = (bx - ax) / L, (by - ay) / L
    side, appr = float(R.get("stair_door_side_clear_mm", 0)), float(R.get("stair_door_approach_mm", 600))
    o0 = float(op.get("offset_mm") or 0.0) - side
    o1 = float(op.get("offset_mm") or 0.0) + float(op.get("width_mm") or 900.0) + side
    xs = [ax + ux * o - uy * n for o in (o0, o1) for n in (-appr, appr)]
    ys = [ay + uy * o + ux * n for o in (o0, o1) for n in (-appr, appr)]
    head = float(op.get("height_mm") or 2100.0) + float(op.get("sill_height_mm") or 0.0) + float(R.get("stair_door_head_margin_mm", 0))
    return (min(xs), min(ys), float(z_floor_mm), max(xs), max(ys), float(z_floor_mm) + head)


def _box_overlap(a: tuple, b: tuple):
    d = [min(a[i + 3], b[i + 3]) - max(a[i], b[i]) for i in range(3)]
    return d if all(v > 1.0 for v in d) else None


def stair_door_clashes(st_item: dict, spec: dict, R: dict) -> list:
    """Clash the stair AS BUILT (every tread block and landing slab, stair_solid_boxes_mm — the geometry the 3D
    model, IFC and plans use) against the clear volume of every door in the building (3D, any storey).
    Returns [{door, storey, part, overlap_mm: (dx, dy, dz)}]."""
    if not st_item.get("rect_mm"):
        return []
    from .spec_schema import storey_elevations
    elev = {k: float(v) for k, v in storey_elevations(spec).items()}
    height = {s["id"]: float(s.get("height_mm") or 3600) for s in spec.get("storeys") or []}
    sid = st_item.get("storey_id")
    W = float((spec.get("site") or {}).get("width_mm") or 16000.0)
    rise = float(st_item.get("total_rise_mm") or height.get(sid, 3600.0))
    sb = stair_solid_boxes_mm(st_item, elev.get(sid, 0.0), rise, W, float(R.get("stair_waist_mm", 150)))
    parts = [("chiếu nghỉ", b) for b in sb["landings"]] + [("vế " + fl[-1], b) for fl, b in sb["treads"]]
    # the landing beam on the wall behind the landing (stair_edge_treatment) is part of the stair as built: a door in
    # that wall must fit under it (the beam is its lintel)
    for bm in stair_edge_treatment(st_item, spec, elev.get(sid, 0.0), rise, R)["landing_beams"]:
        parts.append(("dầm chiếu nghỉ", tuple(bm["box_mm"])))
        parts += [("cột chiếu nghỉ", tuple(p)) for p in bm.get("posts_mm") or []]
    walls = {w["id"]: w for w in spec.get("walls") or []}
    out = []
    for op in spec.get("openings") or []:
        if op.get("kind") != "door" or op.get("host_wall_id") not in walls:
            continue
        vol = door_clear_volume_mm(op, walls[op["host_wall_id"]], elev.get(op.get("storey_id"), 0.0), R)
        for nm, b in parts:
            d = _box_overlap(vol, b)
            if d:
                out.append({"door": op["id"], "storey": op.get("storey_id"), "part": nm, "underside_mm": b[2] - elev.get(op.get("storey_id"), 0.0),
                            "overlap_mm": tuple(round(v) for v in d)})
                break
    return out


def raise_landings_over_doors(spec: dict, R: dict = None, extend_step_mm: int = 10) -> list:
    """A stair whose built geometry still enters a door clear volume (after clear_doors_from_landings): first raise
    the mid-landing with unequal flights (more risers in flight 1; landing >= max(stair_landing_min_mm, flight width),
    flight 2 at the declared tread); if no split clears it, also lengthen the well at its flight-1 start, at most
    stair_well_extend_max_mm, keeping walls, floor landing and the stair-hall passage gates clear. Upper slab voids
    follow the well. In place; returns a log. Generic (rules from data)."""
    from .arch_checks import load_design_rules, stair_floor_landing_issues, stair_hall_passage_issues, stair_wall_clash_issues
    R = R or load_design_rules()
    log = []
    ext_max = float(R.get("stair_well_extend_max_mm", 0))
    occ = [s["id"] for s in (spec.get("storeys") or []) if not s.get("is_roof")]

    def _split_ok(st, n1):
        n_r = max(8, int(st.get("num_risers") or 21))
        b = float(st.get("tread_depth_mm") or 0.0)
        if b <= 0:
            return False, 0.0
        sd = float(st["rect_mm"][3] if (st.get("layout") or "u_turn_y") == "u_turn_y" else st["rect_mm"][2])
        fw = float(st.get("flight_width_mm") or 0.0)
        run1 = (n1 - 1) * b
        land = sd - run1
        return n1 <= n_r - 4 and land + 0.5 >= max(float(R.get("stair_landing_min_mm", 900)), fw) and (n_r - n1 - 1) * b <= run1 + 0.5, land

    def _try_splits(st):
        n_r = max(8, int(st.get("num_risers") or 21))
        for n1 in range((n_r + 1) // 2, n_r - 3):
            ok, land = _split_ok(st, n1)
            if not ok:
                continue
            old = (st.get("flight1_risers"), st.get("landing_depth_mm"), st.get("flight1_risers_of"))
            st["flight1_risers"], st["landing_depth_mm"], st["flight1_risers_of"] = int(n1), int(round(land)), n_r
            if not stair_door_clashes(st, spec, R):
                return n1
            st["flight1_risers"], st["landing_depth_mm"], st["flight1_risers_of"] = old
            for k, v in (("flight1_risers", old[0]), ("flight1_risers_of", old[2])):
                if v is None:
                    st.pop(k, None)
        return None

    def _set_rect(st, rect):
        """Move the well of `st`; the void it cuts in the slab of the storey above follows (same offset from the well)."""
        old = list(st["rect_mm"])
        st["rect_mm"] = [int(v) for v in rect]
        sid = st.get("storey_id")
        nxt = occ[occ.index(sid) + 1] if sid in occ and occ.index(sid) + 1 < len(occ) else None
        for sl in spec.get("slabs") or []:
            if sl.get("storey_id") != nxt:
                continue
            for vr in sl.get("void_rects_mm") or []:
                if vr[0] == old[0] and vr[2] == old[2] and old[1] <= vr[1] <= old[1] + old[3]:  # same well (y-run)
                    vr[1] = int(vr[1] + rect[1] - old[1])
                    vr[3] = int(vr[3] + rect[3] - old[3])
                elif vr[1] == old[1] and vr[3] == old[3] and old[0] <= vr[0] <= old[0] + old[2]:  # same well (x-run)
                    vr[0] = int(vr[0] + rect[0] - old[0])
                    vr[2] = int(vr[2] + rect[2] - old[2])

    for st in spec.get("stairs") or []:
        if not stair_door_clashes(st, spec, R):
            continue
        before = {k: st.get(k) for k in ("rect_mm", "flight1_risers", "landing_depth_mm")}

        def _attempt(st=st):
            n1 = _try_splits(st)
            ext = 0.0
            if n1 is None and ext_max > 0 and (st.get("layout") or "u_turn_y") == "u_turn_y":
                # lengthen at flight-1 start (low y), the landing end stays against its wall
                rect0 = list(st["rect_mm"])
                base_issues = (set(stair_wall_clash_issues(st, spec)), set(stair_floor_landing_issues(st, spec, R)), set(stair_hall_passage_issues(spec, R)))
                e = float(extend_step_mm)
                while e <= ext_max and n1 is None:
                    _set_rect(st, [rect0[0], rect0[1] - e, rect0[2], rect0[3] + e])
                    worse = (set(stair_wall_clash_issues(st, spec)) - base_issues[0]) or (set(stair_floor_landing_issues(st, spec, R)) - base_issues[1]) \
                        or (set(stair_hall_passage_issues(spec, R)) - base_issues[2])
                    if not worse:
                        n1 = _try_splits(st)
                        if n1 is not None:
                            ext = e
                            break
                    e += float(extend_step_mm)
                if n1 is None:
                    _set_rect(st, rect0)
            return n1, ext

        # the landing beam at its rule depth first; if nothing clears the doors, the same search with the beam at
        # stair_landing_beam_h_min_mm (flagged for the structural engineer), then the beam made as deep as still fits
        h0 = float(R.get("stair_landing_beam_h_mm") or _EDGE_DEFAULTS["stair_landing_beam_h_mm"])
        h_min = float(R.get("stair_landing_beam_h_min_mm") or 0)
        n1, ext, h_used = None, 0.0, h0
        for h in [h0] + ([h_min] if 0 < h_min < h0 else []):
            if h < h0:
                st["landing_beam_h_mm"] = int(h)
            n1, ext = _attempt()
            if n1 is not None:
                h_used = h
                break
            st.pop("landing_beam_h_mm", None)
        if n1 is None:
            log.append({"stair": st["id"], "fixed": False, "clashes": stair_door_clashes(st, spec, R)})
            continue
        if h_used < h0:
            hh = math.floor(h0 / 10.0) * 10.0
            while hh > h_used:
                st["landing_beam_h_mm"] = int(hh)
                if not stair_door_clashes(st, spec, R):
                    break
                hh -= 10.0
            st["landing_beam_h_mm"] = int(max(hh, h_used))
        g = u_stair_geometry(st, float((spec.get("site") or {}).get("width_mm") or 0) or None)
        log.append({"stair": st["id"], "fixed": True, "flight1_risers": n1, "landing_depth_mm": st["landing_depth_mm"], "well_extended_mm": int(ext),
                    "landing_underside_mm": int(g["landing_top_mm"] - float(R.get("stair_landing_thickness_mm", 180))), "before": before,
                    **({"landing_beam_h_mm": st["landing_beam_h_mm"], "beam_reduced_from_mm": int(h0),
                        "note": "dầm chiếu nghỉ hạ chiều cao để làm lanh tô cửa — kỹ sư kết cấu kiểm"} if st.get("landing_beam_h_mm") else {})})
    return log


def hinge_doors_away_from_stairs(spec: dict, R: dict = None) -> list:
    """A swing door within stair_door_side_clear_mm + leaf width of a stair well gets its hinge on the jamb farther
    from the well (the leaf never swings toward the flights / landing edge). In place; returns a log."""
    walls = {w["id"]: w for w in spec.get("walls") or []}
    R = R or {}
    log = []
    for op in spec.get("openings") or []:
        if op.get("kind") != "door" or op.get("host_wall_id") not in walls or "hinge_side" in op:
            continue
        w = walls[op["host_wall_id"]]
        (ax, ay), (bx, by) = w["start_mm"][:2], w["end_mm"][:2]
        L = math.hypot(bx - ax, by - ay) or 1.0
        ux, uy = (bx - ax) / L, (by - ay) / L
        o0 = float(op.get("offset_mm") or 0.0)
        o1 = o0 + float(op.get("width_mm") or 900.0)
        p0, p1 = (ax + ux * o0, ay + uy * o0), (ax + ux * o1, ay + uy * o1)
        reach = float(op.get("width_mm") or 900.0) + float(R.get("stair_door_side_clear_mm", 0)) + float(R.get("stair_door_approach_mm", 600))
        for st in spec.get("stairs") or []:
            if st.get("storey_id") != op.get("storey_id") or not st.get("rect_mm"):
                continue
            sx, sy, sw, sd = (float(v) for v in st["rect_mm"][:4])

            def _dist(p):
                return math.hypot(max(sx - p[0], 0.0, p[0] - sx - sw), max(sy - p[1], 0.0, p[1] - sy - sd))
            d0, d1 = _dist(p0), _dist(p1)
            if min(d0, d1) > reach or abs(d0 - d1) < 1.0:
                continue
            side = "end" if d0 < d1 else "start"  # hinge on the jamb farther from the well
            op["hinge_side"] = side
            log.append({"door": op["id"], "stair": st["id"], "hinge_side": side})
            break
    return log


def _clear_seating_pass(spec: dict) -> dict:
    """Dining sets carry real chairs (catalog seating): keep them in the room, off furniture and out of door approaches.
    Runs for every building: single-storey ones and ones without stairs used to return early and skipped it, so chairs stayed in
    front of doors and gate A2 failed (12-12)."""
    from .design_rules import load_design_rules as _ldr_seat
    from .lib_store import load_catalog as _lc_seat
    from .seating import clear_seating
    seat_moves = clear_seating(spec, _lc_seat()["items"], _ldr_seat())
    if seat_moves:
        spec.setdefault("interior_layout_summary", {})["seating_adjusted"] = seat_moves
    return spec


def upgrade_spec_vertical_circulation(spec: dict) -> dict:
    """Self-healing architectural vertical circulation upgrade:
    - Upgrades legacy full-hall-width stairs (`st_w > 5200mm`) and over-cut `SLAB-F*` voids to ergonomic U-turn staircases,
      restoring solid concrete upper gallery slabs (`Sảnh thang T2+`).
    - Adds stairwell East panoramic daylight windows, F2 stairwell tempered-glass atrium guardrails, cascading stairwell
      chandelier lighting, and (for multi-storey `elderly_friendly` wide villas) a 360° Panoramic Glass Home Lift (`LIFT-HOME-GLASS-450KG`).
    """
    from .spec_schema import deterministic_ifc_guid
    stairs = spec.get("stairs") or []
    if not stairs:
        return _clear_seating_pass(spec)

    pid = str(spec.get("project_id") or "ARCH-001")
    W = int(spec["site"]["width_mm"])
    elderly = bool(spec.get("elderly_friendly"))
    occ_storeys = [s for s in (spec.get("storeys") or []) if not s.get("is_roof")]
    if len(occ_storeys) < 2:
        return _clear_seating_pass(spec)
    storeys_by_id = {s["id"]: s for s in occ_storeys}
    halls_by_sid = {
        sp["storey_id"]: sp
        for sp in (spec.get("spaces") or [])
        if sp.get("kind") == "stair_hall" or "HALL" in str(sp.get("id", ""))
    }
    atrium_voids_by_sid = {
        sp["storey_id"]: sp["rect_mm"]
        for sp in (spec.get("spaces") or [])
        if sp.get("kind") == "void"
    }

    # Strip previous auto stairwell railings / windows / lift / chandelier so re-runs stay idempotent
    spec["railings"] = [r for r in (spec.get("railings") or []) if "-STAIR-" not in str(r.get("id", ""))]
    spec["openings"] = [o for o in (spec.get("openings") or []) if "-STAIR-WIN" not in str(o.get("id", ""))]
    spec["fixtures"] = [
        f for f in (spec.get("fixtures") or [])
        if "HOMELIFT" not in str(f.get("id", "")) and "STAIR-CHANDELIER" not in str(f.get("id", ""))
    ]

    slab_voids_for_next: dict[str, list[list[int]]] = {}
    lift_xy = None

    for idx_s, st_it in enumerate(stairs):
        sid = st_it["storey_id"]
        st_obj = storeys_by_id.get(sid)
        # Match enclosing stair_hall space if multiple core stairs exist on the same floor
        sx_cur, sy_cur, sw_cur, sd_cur = [int(v) for v in st_it["rect_mm"]]
        matching_halls = [
            sp for sp in (spec.get("spaces") or [])
            if sp.get("storey_id") == sid and (sp.get("kind") == "stair_hall" or "HALL" in str(sp.get("id", "")))
        ]
        hall_sp = next(
            (
                sp for sp in matching_halls
                if sp["rect_mm"][0] - 100 <= sx_cur <= sp["rect_mm"][0] + sp["rect_mm"][2]
                and sp["rect_mm"][1] - 100 <= sy_cur <= sp["rect_mm"][1] + sp["rect_mm"][3]
            ),
            halls_by_sid.get(sid),
        )
        if not st_obj or not hall_sp:
            continue
        hx, hy, hw, hd = [int(v) for v in hall_sp["rect_mm"]]
        y_mid1 = hy - 50
        core_d = hd + 100
        sh = int(st_obj.get("height_mm") or 3600)

        if st_it.get("fixed_core_stair"):
            # Enclosed high-rise egress stairs keep their fixed core box and only compute U-turn steps + exact slab void
            from .spec_schema import choose_sinh_risers
            n_r = int(st_it.get("num_risers") or choose_sinh_risers(sh))
            layout_fix = st_it.get("layout") or ("u_turn_x" if sw_cur > sd_cur * 1.15 else "u_turn_y")
            st_it["layout"] = layout_fix
            st_it["num_risers"] = n_r
            st_it.pop("flight1_risers", None)
            st_it.pop("flight1_risers_of", None)
            if layout_fix == "u_turn_x":
                wg = int(st_it.get("well_gap_mm") or 200)
                st_it["well_gap_mm"] = wg
                st_it["flight_width_mm"] = int((sd_cur - wg) // 2)
                st_it["landing_depth_mm"] = int(min(1200, sw_cur * 0.30))
            else:
                wg = int(st_it.get("well_gap_mm") or 160)
                st_it["well_gap_mm"] = wg
                st_it["flight_width_mm"] = int((sw_cur - wg) // 2)
                st_it["landing_depth_mm"] = int(min(1150, sd_cur * 0.28))
            planned = {
                "layout": layout_fix,
                "flight_width_mm": st_it["flight_width_mm"],
                "well_gap_mm": st_it["well_gap_mm"],
                "landing_depth_mm": st_it["landing_depth_mm"],
                "slab_void_mm": [sx_cur, sy_cur, sw_cur, sd_cur],
            }
            s_pos_f = next((i for i, s in enumerate(occ_storeys) if s["id"] == sid), 0)
            if s_pos_f + 1 < len(occ_storeys):
                up_sid_f = occ_storeys[s_pos_f + 1]["id"]
                slab_voids_for_next.setdefault(up_sid_f, []).append(planned["slab_void_mm"])
            continue

        from .spec_schema import _stair_riser_bounds
        planned = plan_stair_for_hall(W, hx, hw, y_mid1, core_d, sh, elderly_friendly=elderly, riser_bounds=_stair_riser_bounds(spec))
        # re-planned from scratch: a split / well extension made for the old geometry no longer applies (the
        # landing passes below decide again on this geometry)
        st_it.pop("flight1_risers", None)
        st_it.pop("flight1_risers_of", None)
        st_it["rect_mm"] = planned["rect_mm"]
        st_it["layout"] = planned["layout"]
        st_it["flight_width_mm"] = planned["flight_width_mm"]
        st_it["well_gap_mm"] = planned["well_gap_mm"]
        st_it["landing_depth_mm"] = planned["landing_depth_mm"]
        st_it["tread_depth_mm"] = planned["tread_depth_mm"]
        st_it["num_risers"] = planned["num_risers"]
        st_it["clear_headroom_mm"] = planned["clear_headroom_mm"]

        # Identify upper storey above `sid`
        s_pos = next((i for i, s in enumerate(occ_storeys) if s["id"] == sid), 0)
        if s_pos + 1 >= len(occ_storeys):
            continue
        up_sid = occ_storeys[s_pos + 1]["id"]
        up_st = storeys_by_id[up_sid]
        sv = planned["slab_void_mm"]
        slab_voids_for_next.setdefault(up_sid, []).append(sv)

        # Ensure `D-F2-TERR-HALL` on wide split-terrace villas doesn't sit inside the East stairwell void `[sv[0] .. sv[0]+sv[2]]`!
        for op in spec.get("openings") or []:
            if op.get("storey_id") == up_sid and "TERR-HALL" in str(op.get("id", "")):
                hw_wall = next((w for w in (spec.get("walls") or []) if w["id"] == op.get("host_wall_id")), None)
                if hw_wall:
                    wx0 = int(min(hw_wall["start_mm"][0], hw_wall["end_mm"][0]))
                    ox_abs = wx0 + int(op.get("offset_mm") or 0)
                    if ox_abs + int(op.get("width_mm") or 900) > sv[0] - 250:
                        # Shift terrace hall door cleanly onto the solid gallery slab just East of `split_x`!
                        terr_sp = next((sp for sp in (spec.get("spaces") or []) if sp.get("storey_id") == up_sid and sp.get("kind") == "terrace"), None)
                        if terr_sp and terr_sp["rect_mm"][0] > W * 0.3:
                            new_abs_x = max(int(terr_sp["rect_mm"][0]) + 350, min(sv[0] - 1300, int(terr_sp["rect_mm"][0]) + 750))
                            op["offset_mm"] = max(200, new_abs_x - wx0)

        # Add F2 Tempered-Glass Atrium Guardrails (`RAIL-F2-STAIR-*`) around open stairwell void edges!
        vx0, vy0, vw, vd = sv
        fw_mm, wg_mm = planned["flight_width_mm"], planned["well_gap_mm"]
        if planned["layout"] == "u_turn_x":
            # North side of stairwell void is open (`Flight 2` arrives at `[vx0, vy0 + fw + wg .. vy0 + vd]`);
            # protect the entire North edge (`vy0 + vd + 25`), South edge (`vy0 - 25`), and West Flight-1 drop (`vy0 - 25 .. vy0 + fw + wg`)!
            rail_defs = [
                (f"RAIL-{up_sid}-STAIR-S", [vx0 - 20, vy0 - 25], [vx0 + vw, vy0 - 25]),
                (f"RAIL-{up_sid}-STAIR-W", [vx0 - 20, vy0 - 25], [vx0 - 20, vy0 + fw_mm + wg_mm]),
                (f"RAIL-{up_sid}-STAIR-N", [vx0 + 50, vy0 + vd + 25], [vx0 + vw, vy0 + vd + 25]),
            ]
        else:
            rail_defs = [
                (f"RAIL-{up_sid}-STAIR-W", [vx0 - 25, vy0], [vx0 - 25, vy0 + vd]),
                (f"RAIL-{up_sid}-STAIR-S", [vx0 - 25, vy0 - 20], [vx0 + fw_mm + wg_mm, vy0 - 20]),
            ]
        for rid, p1, p2 in rail_defs:
            rlen = int(round(math.hypot(p2[0] - p1[0], p2[1] - p1[1])))
            if rlen >= 400:
                spec.setdefault("railings", []).append({
                    "id": rid,
                    "ifc_guid": deterministic_ifc_guid(pid, f"RAIL:{rid}"),
                    "storey_id": up_sid,
                    "start_mm": p1,
                    "end_mm": p2,
                    "length_mm": rlen,
                    "height_mm": 1100,
                    "style": "tempered_glass",
                })

        # Add Panoramic Stairwell Daylight Windows on East Exterior Wall (`W-F1-EAST` & `W-F2-EAST`) when `u_turn_x`!
        if planned["layout"] == "u_turn_x":
            for w_sid in (sid, up_sid):
                ew = next((w for w in (spec.get("walls") or []) if w.get("storey_id") == w_sid and "EAST" in str(w.get("id", ""))), None)
                if not ew:
                    continue
                oid = f"W-{w_sid}-STAIR-WIN"
                if any(o["id"] == oid for o in (spec.get("openings") or [])):
                    continue
                wy_start = float(ew["start_mm"][1])
                wy_end = float(ew["end_mm"][1])
                win_w = min(2100, max(1200, vd - 300))
                center_y = vy0 + vd * 0.5
                off_y = int(round(abs(center_y - wy_start) - win_w * 0.5))
                max_off = int(abs(wy_end - wy_start) - win_w - 300)
                if 300 <= off_y <= max_off:
                    # Ensure no overlap with any existing opening on East wall
                    clash = any(
                        o.get("host_wall_id") == ew["id"] and abs(int(o.get("offset_mm", 0)) - off_y) < (win_w + 350)
                        for o in (spec.get("openings") or [])
                    )
                    if not clash:
                        spec.setdefault("openings", []).append({
                            "id": oid,
                            "ifc_guid": deterministic_ifc_guid(pid, f"OPEN:{oid}"),
                            "opening_void_guid": deterministic_ifc_guid(pid, f"VOID:{oid}"),
                            "storey_id": w_sid,
                            "host_wall_id": ew["id"],
                            "kind": "window",
                            "sku": "WIN-SLIDE-3PANEL-4200x2100",
                            "offset_mm": off_y,
                            "width_mm": win_w,
                            "height_mm": 2100,
                            "sill_height_mm": 650,
                        })

        # Cascading Double-Height Stairwell Chandelier suspended from upper ceiling over the stair lightwell!
        ch_id = f"FX-{up_sid}-STAIR-CHANDELIER"
        z_up_ceil = int(up_st.get("elevation_mm", sh) + up_st.get("height_mm", 3400) - 220)
        ch_x = int(st_it["rect_mm"][0] + st_it["rect_mm"][2] - planned["landing_depth_mm"] - 450) if planned["layout"] == "u_turn_x" else int(st_it["rect_mm"][0] + st_it["rect_mm"][2] * 0.5)
        ch_y = int(st_it["rect_mm"][1] + st_it["rect_mm"][3] * 0.5)
        spec.setdefault("fixtures", []).append({
            "id": ch_id,
            "ifc_guid": deterministic_ifc_guid(pid, f"FIX:{ch_id}"),
            "storey_id": up_sid,
            "space_id": halls_by_sid.get(up_sid, hall_sp)["id"],
            "sku": "LIGHT-ATRIUM-CHANDELIER-DROP",
            "pos_mm": [ch_x, ch_y, z_up_ceil],
            "rot_deg": 0,
        })

        # Multi-storey Elderly-Friendly Wide Villa -> 360° Panoramic Shaftless Glass Home Lift (`LIFT-HOME-GLASS-450KG`)!
        if idx_s == 0 and elderly and hw >= 6800 and planned["layout"] == "u_turn_x":
            lx_c = max(hx + 2400, min(sv[0] - 2600, int(W * 0.43)))
            ly_c = y_mid1 + 980  # Hugs South wall of hall, leaving 1.55m clear wheelchair gallery corridor on North!
            lift_xy = (lx_c, ly_c)
            for l_sid in [s["id"] for s in occ_storeys]:
                l_st = storeys_by_id[l_sid]
                l_sp = halls_by_sid.get(l_sid, hall_sp)
                fid_l = f"FX-{l_sid}-HOMELIFT"
                spec.setdefault("fixtures", []).append({
                    "id": fid_l,
                    "ifc_guid": deterministic_ifc_guid(pid, f"FIX:{fid_l}"),
                    "storey_id": l_sid,
                    "space_id": l_sp["id"],
                    "sku": "LIFT-HOME-GLASS-450KG",
                    "pos_mm": [lx_c, ly_c, int(l_st.get("elevation_mm") or 0)],
                    "rot_deg": 0,  # Door faces +Y (North) into the 1.55m wide wheelchair gallery corridor!
                    "include_boq": (l_sid == "F1"),  # Count complete 2-stop lift package once on F1 in BOQ!
                })
                if l_sid != "F1":
                    slab_voids_for_next.setdefault(l_sid, []).append([lx_c - 800, ly_c - 800, 1600, 1600])

    # Also punch exact slab shaft voids on F2+ for Passenger / Fire / Dumbwaiter lifts placed on core floors
    lift_bbox_defaults = {
        "LIFT-PASSENGER-1000KG": (2200, 2300),
        "LIFT-SERVICE-FIRE-1350KG": (2300, 2500),
        "LIFT-DUMBWAITER-50KG": (650, 650),
    }
    for fx in spec.get("fixtures") or []:
        f_sid = fx.get("storey_id")
        f_sku = str(fx.get("sku") or "")
        if f_sid and f_sid != "F1" and f_sku in lift_bbox_defaults:
            bw, bd = lift_bbox_defaults[f_sku]
            fx_x, fx_y = int(fx["pos_mm"][0]), int(fx["pos_mm"][1])
            slab_voids_for_next.setdefault(f_sid, []).append([fx_x - bw // 2, fx_y - bd // 2, bw, bd])

    # Update `void_rects_mm` on every elevated `SLAB-F*` so upper halls have 100% solid floor except true stairwell + atrium + lift voids!
    for sl in spec.get("slabs") or []:
        sid_sl = sl.get("storey_id")
        if sid_sl in slab_voids_for_next:
            vlist = list(slab_voids_for_next[sid_sl])
            if sid_sl in atrium_voids_by_sid:
                vlist.insert(0, [int(v) for v in atrium_voids_by_sid[sid_sl]])
            sl["void_rects_mm"] = vlist

    spec["vertical_circulation_summary"] = {
        "stair_layout": stairs[0].get("layout", "u_turn_y"),
        "stair_rect_mm": stairs[0].get("rect_mm"),
        "has_panoramic_home_lift": lift_xy is not None,
        "home_lift_pos_mm": list(lift_xy) if lift_xy else None,
    }
    # Final riser counts first (propagate_spec would set them later: geometry must not be built on provisional ones)
    from .spec_schema import finalise_stair_risers
    finalise_stair_risers(spec)
    # Declared treads = what 3D builds; doors slid out from under mid-landings where a clear spot exists.
    tread_fix = declare_built_treads(spec)
    import importlib.util
    if importlib.util.find_spec("shapely") is not None:
        # raise landings over the doors where they are, slide what still clashes / cannot be reached, then raise
        # again for doors the slide had to put beside a landing (unequal flights, then a longer well)
        landing_raises = raise_landings_over_doors(spec)
        door_moves = clear_doors_from_landings(spec)
        landing_raises += raise_landings_over_doors(spec)
        if landing_raises:
            spec["vertical_circulation_summary"]["landings_raised"] = landing_raises
    else:  # host app without the geometry stack: say so; gates A1/A3 (sandbox build) still check the doors
        door_moves = []
        spec["vertical_circulation_summary"]["doors_adjust_skipped"] = "no shapely in this process"
    if tread_fix:
        spec["vertical_circulation_summary"]["treads_declared_as_built"] = tread_fix
    from .design_rules import load_design_rules as _ldr_hinge
    hinge_log = hinge_doors_away_from_stairs(spec, _ldr_hinge())
    if hinge_log:
        spec["vertical_circulation_summary"]["door_hinges_away_from_stair"] = hinge_log
    if door_moves:
        spec["vertical_circulation_summary"]["doors_adjusted"] = door_moves
    return _clear_seating_pass(spec)
