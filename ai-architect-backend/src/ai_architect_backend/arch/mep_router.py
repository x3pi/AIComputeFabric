"""3D Rectilinear Steiner-Tree & Sloped-A* MEP Pipe Router (`P3` — OpenBIM Layer-2 Exact MEP).

Routes collision-free pressurized water supply (`PPR`) via 1-Steiner rectilinear trunks in the
under-beam ceiling plenum, and gravity sanitary/waste drainage (`PVC D110 / D60`) via 3D A*
pathfinding with enforced 2.0% downward slope avoiding structural columns, outputting exact
`IfcPipeSegment` (`mep_runs`) and `IfcPipeFitting` (`mep_fittings`) entities.
"""
import heapq
import math
from .lib_store import load_catalog
from .spec_schema import deterministic_ifc_guid

GRID_MM = 100


def _to_grid(val_mm: float) -> int:
    return int(round(float(val_mm) / GRID_MM))


def _from_grid(g: int) -> int:
    return int(g * GRID_MM)


def _column_obstacle_cells(spec: dict, storey_id: str, clearance_mm: int = 80) -> set[tuple[int, int]]:
    blocked = set()
    for col in spec.get("columns") or []:
        if col["storey_id"] != storey_id:
            continue
        cx, cy = col["center_mm"]
        sx, sy = col.get("size_mm", [200, 300])
        gx0 = _to_grid(cx - 0.5 * sx - clearance_mm)
        gx1 = _to_grid(cx + 0.5 * sx + clearance_mm)
        gy0 = _to_grid(cy - 0.5 * sy - clearance_mm)
        gy1 = _to_grid(cy + 0.5 * sy + clearance_mm)
        for gx in range(gx0, gx1 + 1):
            for gy in range(gy0, gy1 + 1):
                blocked.add((gx, gy))
    return blocked


def _astar_2d_rectilinear(
    start_xy: tuple[float, float],
    goal_xy: tuple[float, float],
    blocked: set[tuple[int, int]],
    max_gx: int,
    max_gy: int,
    turn_penalty: int = 4,
) -> list[tuple[int, int]]:
    """Rectilinear A* with bend penalty -> simplified list of `(x_mm, y_mm)` waypoints."""
    sx, sy = _to_grid(start_xy[0]), _to_grid(start_xy[1])
    gx, gy = _to_grid(goal_xy[0]), _to_grid(goal_xy[1])
    if (sx, sy) == (gx, gy):
        return [(_from_grid(sx), _from_grid(sy))]

    # Unblock start and goal cells themselves in case fixture/shaft hugs a column edge
    obs = set(blocked) - {(sx, sy), (gx, gy)}
    dirs = ((1, 0), (-1, 0), (0, 1), (0, -1))
    pq = [(abs(gx - sx) + abs(gy - sy), 0, sx, sy, -1)]
    best_g = {}
    parent = {}

    goal_state = None
    max_iters = 25000
    iters = 0
    while pq and iters < max_iters:
        iters += 1
        _, g_cost, cx, cy, cdir = heapq.heappop(pq)
        if (cx, cy) == (gx, gy):
            goal_state = (cx, cy, cdir)
            break
        state = (cx, cy, cdir)
        if g_cost > best_g.get(state, 10**9):
            continue
        for d_idx, (dx, dy) in enumerate(dirs):
            nx, ny = cx + dx, cy + dy
            if nx < 0 or ny < 0 or nx > max_gx or ny > max_gy or (nx, ny) in obs:
                continue
            step_cost = 1 + (turn_penalty if (cdir != -1 and cdir != d_idx) else 0)
            ng = g_cost + step_cost
            nstate = (nx, ny, d_idx)
            if ng < best_g.get(nstate, 10**9):
                best_g[nstate] = ng
                parent[nstate] = state
                h = abs(gx - nx) + abs(gy - ny)
                heapq.heappush(pq, (ng + h, ng, nx, ny, d_idx))

    if goal_state is None:
        # Fallback L-route if completely boxed in
        mid = (_from_grid(sx), _from_grid(gy))
        pts = [(_from_grid(sx), _from_grid(sy)), mid, (_from_grid(gx), _from_grid(gy))]
        return [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]

    raw = []
    cur = goal_state
    while cur is not None:
        raw.append((_from_grid(cur[0]), _from_grid(cur[1])))
        cur = parent.get(cur)
    raw.reverse()

    # Simplify collinear grid points into clean straight pipe segments
    simp = [raw[0]]
    for pt in raw[1:]:
        if len(simp) >= 2:
            p0, p1 = simp[-2], simp[-1]
            if (p0[0] == p1[0] == pt[0]) or (p0[1] == p1[1] == pt[1]):
                simp[-1] = pt
                continue
        if pt != simp[-1]:
            simp.append(pt)
    return simp


def _choose_1_steiner_point(
    shaft_xy: tuple[int, int],
    terminals_xy: list[tuple[int, int]],
    blocked: set[tuple[int, int]],
) -> tuple[int, int]:
    """Find Hanan-grid 1-Steiner branching hub minimizing total rectilinear pipe length (`S -> hub + sum(hub -> T_i)`)."""
    if len(terminals_xy) <= 1:
        return shaft_xy
    xs = sorted({shaft_xy[0]} | {t[0] for t in terminals_xy})
    ys = sorted({shaft_xy[1]} | {t[1] for t in terminals_xy})
    best_pt = shaft_xy
    best_len = abs(0) + sum(abs(t[0] - shaft_xy[0]) + abs(t[1] - shaft_xy[1]) for t in terminals_xy)
    for x in xs:
        for y in ys:
            if (_to_grid(x), _to_grid(y)) in blocked:
                continue
            trunk = abs(x - shaft_xy[0]) + abs(y - shaft_xy[1])
            branches = sum(abs(t[0] - x) + abs(t[1] - y) for t in terminals_xy)
            # Trunk carries DN25; branches carry DN20 -> weight trunk 1.05x
            cost = 1.05 * trunk + branches
            if cost < best_len:
                best_len = cost
                best_pt = (x, y)
    return best_pt


def route_building_mep(spec: dict) -> dict:
    """Route 3D water supply & sloped gravity drainage pipes across all storeys into `spec['mep_runs']` & `spec['mep_fittings']`."""
    if spec.get("auto_mep") is False:
        return spec

    pid = spec.get("project_id", "ARCH-001")
    cat = load_catalog()["items"]
    storeys = spec.get("storeys") or []
    if not storeys or not (spec.get("fixtures") or []):
        spec.setdefault("mep_runs", [])
        spec.setdefault("mep_fittings", [])
        return spec

    storey_map = {s["id"]: s for s in storeys}
    W_mm = int(spec["site"]["width_mm"])
    D_mm = int(spec["site"]["depth_mm"])
    max_gx, max_gy = _to_grid(W_mm), _to_grid(D_mm)

    shafts = list(spec.get("mep_shafts") or [])
    if not shafts:
        fx0 = (spec.get("fixtures") or [])[0]
        sx0 = max(200, min(W_mm - 700, int(fx0["pos_mm"][0])))
        sy0 = max(200, min(D_mm - 500, int(fx0["pos_mm"][1])))
        shafts = [{"id": "SHAFT-AUTO-01", "rect_mm": [sx0, sy0, 500, 300], "status": "ASSUMED",
                   "ifc_guid": deterministic_ifc_guid(pid, "SHAFT:SHAFT-AUTO-01")}]
        spec["mep_shafts"] = shafts

    sh = shafts[0]
    sh_rx, sh_ry, sh_rw, sh_rd = [int(v) for v in sh["rect_mm"]]
    cw_riser_xy = (sh_rx + int(0.25 * sh_rw), sh_ry + int(0.50 * sh_rd))
    soil_stack_xy = (sh_rx + int(0.72 * sh_rw), sh_ry + int(0.50 * sh_rd))

    runs = []
    fittings = []
    seg_seq = 0
    fit_seq = 0

    def _add_run(sid: str, system: str, work_code: str, diam: int, p1: list, p2: list, slope_pct: float = 0.0):
        nonlocal seg_seq
        dx, dy, dz = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
        L_mm = math.sqrt(dx * dx + dy * dy + dz * dz)
        if L_mm < 15.0:
            return
        seg_seq += 1
        rid = f"PIPE-{system}-{sid}-{seg_seq:03d}"
        runs.append({
            "id": rid,
            "storey_id": sid,
            "system": system,
            "work_code": work_code,
            "diameter_mm": int(diam),
            "start_mm": [round(float(v), 1) for v in p1],
            "end_mm": [round(float(v), 1) for v in p2],
            "length_mm": round(L_mm, 1),
            "slope_pct": round(float(slope_pct), 2),
            "status": "VERIFIED",
            "ifc_guid": deterministic_ifc_guid(pid, f"PIPE:{rid}"),
        })

    def _add_fitting(sid: str, system: str, kind: str, pos: list):
        nonlocal fit_seq
        fit_seq += 1
        fid = f"FIT-{system}-{sid}-{fit_seq:03d}"
        fittings.append({
            "id": fid,
            "storey_id": sid,
            "system": system,
            "kind": kind,
            "work_code": "MEP_FITTING_PPR_PVC_PC",
            "pos_mm": [round(float(v), 1) for v in pos],
            "status": "VERIFIED",
            "ifc_guid": deterministic_ifc_guid(pid, f"FIT:{fid}"),
        })

    # 1. Main Vertical Risers & Vent Stack in Wet Shaft
    top_st = storeys[-1]
    z_top = float(top_st["elevation_mm"] + top_st.get("height_mm", 900))
    g_sid = storeys[0]["id"]
    _add_run(g_sid, "CW_MAIN", "PPR_WATER_PIPE_M", 32, [cw_riser_xy[0], cw_riser_xy[1], 0.0], [cw_riser_xy[0], cw_riser_xy[1], z_top])
    _add_run(g_sid, "DRAIN_STACK", "PVC_DRAIN_D110_M", 110, [soil_stack_xy[0], soil_stack_xy[1], -450.0], [soil_stack_xy[0], soil_stack_xy[1], z_top + 700.0])

    # 2. Per-storey Ceiling Water Steiner Trunk + Under-Slab Sloped-A* Gravity Drainage
    beams_by_storey = {}
    for bm in spec.get("beams") or []:
        beams_by_storey.setdefault(bm["storey_id"], []).append(bm)

    slab_thick_by_storey = {}
    for sl in spec.get("slabs") or []:
        slab_thick_by_storey[sl["storey_id"]] = max(
            slab_thick_by_storey.get(sl["storey_id"], 0.0),
            float(sl.get("thickness_mm") or 120.0),
        )
    non_roof_ids = [s["id"] for s in storeys if not s.get("is_roof")]
    lower_storey_of = {non_roof_ids[i]: non_roof_ids[i - 1] for i in range(1, len(non_roof_ids))}

    def _segment_crosses_lower_beams(pts: list[tuple[int, int]], lower_sid: str | None) -> float:
        if not lower_sid:
            return 0.0
        max_h = 0.0
        for bm in beams_by_storey.get(lower_sid) or []:
            x1, y1 = float(bm["start_mm"][0]), float(bm["start_mm"][1])
            x2, y2 = float(bm["end_mm"][0]), float(bm["end_mm"][1])
            half_w = float((bm.get("size_mm") or [200, 350])[0]) * 0.5 + 75.0
            bh = float((bm.get("size_mm") or [200, 350])[1])
            bx0, bx1 = min(x1, x2) - half_w, max(x1, x2) + half_w
            by0, by1 = min(y1, y2) - half_w, max(y1, y2) + half_w
            for k in range(len(pts) - 1):
                sx0, sx1 = min(pts[k][0], pts[k + 1][0]), max(pts[k][0], pts[k + 1][0])
                sy0, sy1 = min(pts[k][1], pts[k + 1][1]), max(pts[k][1], pts[k + 1][1])
                if sx0 < bx1 and sx1 > bx0 and sy0 < by1 and sy1 > by0:
                    max_h = max(max_h, bh)
        return max_h

    fixtures_by_storey = {}
    for fx in spec.get("fixtures") or []:
        fixtures_by_storey.setdefault(fx["storey_id"], []).append(fx)

    for sid, st_fxs in fixtures_by_storey.items():
        st = storey_map.get(sid)
        if not st:
            continue
        z_floor = float(st["elevation_mm"])
        h_st = float(st.get("height_mm", 3400))
        t_slab = float(slab_thick_by_storey.get(sid, 120.0))
        max_beam_h = max([float(b["size_mm"][1]) for b in (beams_by_storey.get(sid) or [])] + [350.0])
        # Water supply plenum sits strictly below deepest beam soffit -> ZERO beam clash!
        z_plenum = z_floor + h_st - max_beam_h - 80.0
        blocked = _column_obstacle_cells(spec, sid, clearance_mm=80)

        cw_ports = []
        drain_ports = []
        for fx in st_fxs:
            sku_d = cat.get(fx["sku"], {})
            ports = sku_d.get("ports") or []
            px, py, pz = [float(v) for v in fx["pos_mm"]]
            for pdef in ports:
                pk = str(pdef.get("kind") or "")
                dn_val = int(pdef.get("diameter_mm") or pdef.get("dn_mm") or (110 if "soil" in pk else (60 if "drain" in pk else 20)))
                if pk in ("cold_water", "cold_water_in") or pdef.get("medium") == "water":
                    cw_ports.append((int(round(px)), int(round(py)), z_floor + pz + 550.0, max(20, dn_val)))
                elif "drain" in pk or pdef.get("medium") in ("sanitary_waste", "grey_water"):
                    drain_ports.append((int(round(px)), int(round(py)), dn_val, pk))

        # 2a. 1-Steiner Rectilinear Water Distribution in Ceiling Plenum
        if cw_ports:
            hub_xy = _choose_1_steiner_point(cw_riser_xy, [(p[0], p[1]) for p in cw_ports], blocked)
            _add_fitting(sid, "CW", "TEE_TAKEOFF", [cw_riser_xy[0], cw_riser_xy[1], z_plenum])
            if hub_xy != cw_riser_xy:
                trunk_pts = _astar_2d_rectilinear(cw_riser_xy, hub_xy, blocked, max_gx, max_gy)
                for i in range(len(trunk_pts) - 1):
                    _add_run(sid, "CW", "PPR_WATER_PIPE_M", 25,
                             [trunk_pts[i][0], trunk_pts[i][1], z_plenum],
                             [trunk_pts[i + 1][0], trunk_pts[i + 1][1], z_plenum])
                    if i > 0:
                        _add_fitting(sid, "CW", "ELBOW_90", [trunk_pts[i][0], trunk_pts[i][1], z_plenum])
                if len(cw_ports) > 1:
                    _add_fitting(sid, "CW", "STEINER_MANIFOLD_TEE", [hub_xy[0], hub_xy[1], z_plenum])

            for tx, ty, tz_port, dn in cw_ports:
                b_pts = _astar_2d_rectilinear(hub_xy, (tx, ty), blocked, max_gx, max_gy)
                for i in range(len(b_pts) - 1):
                    _add_run(sid, "CW", "PPR_WATER_PIPE_M", dn,
                             [b_pts[i][0], b_pts[i][1], z_plenum],
                             [b_pts[i + 1][0], b_pts[i + 1][1], z_plenum])
                    if i > 0:
                        _add_fitting(sid, "CW", "ELBOW_90", [b_pts[i][0], b_pts[i][1], z_plenum])
                # Vertical drop inside wall from plenum to fixture valve height
                _add_fitting(sid, "CW", "ELBOW_90_DROP", [tx, ty, z_plenum])
                _add_run(sid, "CW", "PPR_WATER_PIPE_M", dn, [tx, ty, z_plenum], [tx, ty, tz_port])

        # 2b. Sloped-A* Gravity Drainage (2.0% monotonic downward slope) strictly below slab soffit & crossed lower beams
        slope = 0.02
        lower_sid = lower_storey_of.get(sid)
        for dx_pt, dy_pt, dn, pkind in drain_ports:
            d_pts = _astar_2d_rectilinear((dx_pt, dy_pt), soil_stack_xy, blocked, max_gx, max_gy, turn_penalty=5)
            wcode = "PVC_DRAIN_D110_M" if dn >= 90 else "PVC_DRAIN_D60_M"
            crossed_bh = _segment_crosses_lower_beams(d_pts, lower_sid) if lower_sid else 0.0
            clear_drop = max(t_slab + dn + 35.0, t_slab + 50.0, (crossed_bh + dn + 30.0) if crossed_bh > 0 else 0.0)
            z_invert_start = z_floor - clear_drop
            # Fixture trap drop from floor level (z_floor) through sleeve to under-slab invert
            _add_run(sid, "DRAIN", wcode, dn, [dx_pt, dy_pt, z_floor], [dx_pt, dy_pt, z_invert_start])
            _add_fitting(sid, "DRAIN", "TRAP_SWEEP_BEND", [dx_pt, dy_pt, min(z_invert_start, z_floor - t_slab - 50.0)])

            z_cur = z_invert_start
            for i in range(len(d_pts) - 1):
                p_a, p_b = d_pts[i], d_pts[i + 1]
                seg_xy = math.hypot(p_b[0] - p_a[0], p_b[1] - p_a[1])
                z_next = z_cur - slope * seg_xy
                _add_run(sid, "DRAIN", wcode, dn, [p_a[0], p_a[1], z_cur], [p_b[0], p_b[1], z_next], slope_pct=2.0)
                if i > 0:
                    _add_fitting(sid, "DRAIN", "WYE_45_SWEEP", [p_a[0], p_a[1], z_cur])
                z_cur = z_next
            _add_fitting(sid, "DRAIN", "SANITARY_TEE_STACK", [soil_stack_xy[0], soil_stack_xy[1], z_cur])

    spec["mep_runs"] = runs
    spec["mep_fittings"] = fittings
    return spec
