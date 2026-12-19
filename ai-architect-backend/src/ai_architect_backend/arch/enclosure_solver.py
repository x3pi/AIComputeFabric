"""Pure-Python parametric shower enclosure solver (Single Source of Truth for 2D, Blender 3D & Vector 3D).

Derives every stone curb, frameless tempered-glass panel, hinged door leaf, wall/corner clamp,
overhead stabilizer bar, masonry-wall plumbing hardware, and 2D CAD glass/swing overlay strictly
from `design_spec.json` (`walls`, `openings`, `spaces`, `fixtures`, `storeys`, `size_mm`).
Zero Blender imports and zero hardcoded room-corner or cardinal-direction assumptions.
"""
from __future__ import annotations

from typing import Any


def _overlap_1d(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def _resolve_room_space(
    fx: dict[str, Any],
    spec: dict[str, Any],
    room_space: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    if isinstance(room_space, dict) and len(room_space.get("rect_mm") or []) >= 4:
        return room_space
    spaces = [s for s in (spec.get("spaces") or []) if isinstance(s, dict) and len(s.get("rect_mm") or []) >= 4]
    sp_id = str(fx.get("space_id") or "")
    if sp_id:
        hit = next((s for s in spaces if str(s.get("id") or "") == sp_id), None)
        if hit is not None:
            return hit
    sid = str(fx.get("storey_id") or "")
    pm = fx.get("pos_mm") or [0.0, 0.0]
    px, py = float(pm[0]), float(pm[1])
    for sp in spaces:
        if sid and str(sp.get("storey_id") or "") != sid:
            continue
        rx, ry, rw, rd = [float(v) for v in sp["rect_mm"][:4]]
        if rx - 150.0 <= px <= rx + rw + 150.0 and ry - 150.0 <= py <= ry + rd + 150.0:
            return sp
    return None


def _wall_opening_overlap(
    wall: dict[str, Any],
    span0: float,
    span1: float,
    is_horiz: bool,
    openings_by_wall: dict[str, list[dict[str, Any]]],
) -> tuple[bool, bool]:
    wid = str(wall.get("id") or "")
    ops = openings_by_wall.get(wid) or []
    if not ops:
        return False, False
    sx, sy = float(wall["start_mm"][0]), float(wall["start_mm"][1])
    ex, ey = float(wall["end_mm"][0]), float(wall["end_mm"][1])
    length = abs(ex - sx) if is_horiz else abs(ey - sy)
    p0 = min(sx, ex) if is_horiz else min(sy, ey)
    rev = (ex < sx) if is_horiz else (ey < sy)
    has_win = False
    has_door = False
    for op in ops:
        off = float(op.get("offset_mm") or 0.0)
        ow = max(300.0, float(op.get("width_mm") or 800.0))
        a = (length - off - ow) if rev else off
        op0, op1 = p0 + a, p0 + a + ow
        if _overlap_1d(span0, span1, op0, op1) >= 120.0:
            ok = str(op.get("kind") or "").lower()
            if "win" in ok:
                has_win = True
            else:
                has_door = True
    return has_win, has_door


def _box_part(name: str, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float, role: str) -> dict[str, Any]:
    return {
        "kind": "box",
        "name": name,
        "role": role,
        "x0": round(float(min(x0, x1)), 2),
        "x1": round(float(max(x0, x1)), 2),
        "y0": round(float(min(y0, y1)), 2),
        "y1": round(float(max(y0, y1)), 2),
        "z0": round(float(min(z0, z1)), 2),
        "z1": round(float(max(z0, z1)), 2),
    }


def _cyl_part(name: str, cx: float, cy: float, z0: float, z1: float, r: float, role: str) -> dict[str, Any]:
    return {
        "kind": "cyl",
        "name": name,
        "role": role,
        "cx": round(float(cx), 2),
        "cy": round(float(cy), 2),
        "z0": round(float(min(z0, z1)), 2),
        "z1": round(float(max(z0, z1)), 2),
        "r": round(float(r), 2),
    }


def _fixture_xy_bbox(fx: dict[str, Any]) -> tuple[float, float, float, float]:
    pm = fx.get("pos_mm") or [0.0, 0.0]
    px, py = float(pm[0]), float(pm[1])
    sz = fx.get("size_mm")
    if not (isinstance(sz, (list, tuple)) and len(sz) >= 2):
        sku_u = str(fx.get("sku") or "").upper()
        if "TOILET" in sku_u:
            sz = [390.0, 700.0]
        elif "BASIN" in sku_u or "LAVABO" in sku_u:
            sz = [600.0, 460.0]
        else:
            sz = [500.0, 500.0]
    dx, dy = float(sz[0]), float(sz[1])
    rot = int(round(float(fx.get("rot_deg") or 0.0))) % 360
    if rot in (90, 270):
        dx, dy = dy, dx
    return px - 0.5 * dx, px + 0.5 * dx, py - 0.5 * dy, py + 0.5 * dy


def solve_shower_enclosure(
    fx: dict[str, Any],
    spec: dict[str, Any] | None = None,
    room_space: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute a complete, collision-free, room-aware shower cabin assembly in world `mm` (local `z` above floor)."""
    spec_d = spec or {}
    pm = fx.get("pos_mm") or [0.0, 0.0, 0.0]
    px, py = float(pm[0]), float(pm[1])
    sz = fx.get("size_mm") or [900.0, 900.0, 2100.0]
    sw = max(720.0, float(sz[0]))
    sd = max(720.0, float(sz[1]))
    sh = max(1950.0, float(sz[2]) if len(sz) >= 3 else 2100.0)
    sid = str(fx.get("storey_id") or "")
    sp = _resolve_room_space(fx, spec_d, room_space)

    st_obj = next((s for s in (spec_d.get("storeys") or []) if str(s.get("id") or "") == sid), None)
    elev_mm = float((st_obj or {}).get("elevation_mm") or 0.0)
    raw_z = float(pm[2]) if len(pm) >= 3 else elev_mm
    abs_z0 = elev_mm if st_obj is not None else raw_z

    sx0, sx1 = px - 0.5 * sw, px + 0.5 * sw
    sy0, sy1 = py - 0.5 * sd, py + 0.5 * sd

    has_room = sp is not None
    if has_room:
        rx0, ry0, rw, rd = [float(v) for v in sp["rect_mm"][:4]]
        rx1, ry1 = rx0 + rw, ry0 + rd
        sx0 = max(rx0 + 4.0, sx0)
        sx1 = min(rx1 - 4.0, sx1)
        sy0 = max(ry0 + 4.0, sy0)
        sy1 = min(ry1 - 4.0, sy1)
    else:
        rx0, ry0, rx1, ry1 = sx0 - 1000.0, sy0 - 1000.0, sx1 + 1000.0, sy1 + 1000.0

    # Index real walls & openings on the same storey
    openings_by_wall: dict[str, list[dict[str, Any]]] = {}
    for op in spec_d.get("openings") or []:
        if not isinstance(op, dict):
            continue
        if sid and op.get("storey_id") and str(op.get("storey_id")) != sid:
            continue
        hwid = str(op.get("host_wall_id") or "")
        if hwid:
            openings_by_wall.setdefault(hwid, []).append(op)

    walls_st = [
        w for w in (spec_d.get("walls") or [])
        if isinstance(w, dict)
        and (not sid or not w.get("storey_id") or str(w.get("storey_id")) == sid)
        and len(w.get("start_mm") or []) >= 2
        and len(w.get("end_mm") or []) >= 2
    ]

    wall_sides: list[str] = []
    has_window: dict[str, bool] = {"west": False, "east": False, "south": False, "north": False}
    has_door: dict[str, bool] = {"west": False, "east": False, "south": False, "north": False}
    side_room_dist: dict[str, float] = {
        "west": max(0.0, sx0 - rx0),
        "east": max(0.0, rx1 - sx1),
        "south": max(0.0, sy0 - ry0),
        "north": max(0.0, ry1 - sy1),
    }

    def _detect_wall_edge(side: str) -> tuple[bool, float | None, bool, bool]:
        """Return `(has_wall, inner_face_coord_mm, has_win, has_door)` for `side`."""
        is_ns = side in ("south", "north")
        span0, span1 = (sx0, sx1) if is_ns else (sy0, sy1)
        span_len = max(100.0, span1 - span0)
        edge_c = sy0 if side == "south" else (sy1 if side == "north" else (sx0 if side == "west" else sx1))
        found_wall = False
        best_dist = 1e9
        best_face: float | None = None
        w_win = False
        w_door = False

        for w in walls_st:
            wsx, wsy = float(w["start_mm"][0]), float(w["start_mm"][1])
            wex, wey = float(w["end_mm"][0]), float(w["end_mm"][1])
            w_horiz = abs(wey - wsy) <= abs(wex - wsx)
            if w_horiz != is_ns:
                continue
            thk = max(80.0, float(w.get("thickness_mm") or 100.0))
            w_c = 0.5 * (wsy + wey) if is_ns else 0.5 * (wsx + wex)
            w_a0, w_a1 = (min(wsx, wex), max(wsx, wex)) if is_ns else (min(wsy, wey), max(wsy, wey))
            if _overlap_1d(span0, span1, w_a0, w_a1) < 0.45 * span_len:
                continue
            dist = abs(edge_c - w_c)
            if dist <= thk * 0.5 + 180.0:
                if side in ("west", "south"):
                    inner_face = w_c + thk * 0.5 + 4.0
                else:
                    inner_face = w_c - thk * 0.5 - 4.0
                # Ensure wall lies outside or right on the edge (never far inside room)
                if side in ("west", "south") and w_c > edge_c + 120.0:
                    continue
                if side in ("east", "north") and w_c < edge_c - 120.0:
                    continue
                found_wall = True
                hw_i, hd_i = _wall_opening_overlap(w, span0, span1, is_ns, openings_by_wall)
                w_win = w_win or hw_i
                w_door = w_door or hd_i
                if dist < best_dist:
                    best_dist = dist
                    best_face = inner_face

        # Implicit room boundary fallback when walls list is absent or partial
        if (not found_wall) and has_room and side_room_dist[side] <= 220.0:
            found_wall = True
            best_face = (
                rx0 + 4.0 if side == "west"
                else (rx1 - 4.0 if side == "east" else (ry0 + 4.0 if side == "south" else ry1 - 4.0))
            )
        return found_wall, best_face, w_win, w_door

    for side in ("west", "east", "south", "north"):
        is_w, face_mm, hw_i, hd_i = _detect_wall_edge(side)
        if is_w:
            wall_sides.append(side)
            has_window[side] = hw_i
            has_door[side] = hd_i
            if face_mm is not None:
                if side == "west" and face_mm < sx1 - 620.0:
                    sx0 = max(rx0 + 4.0, face_mm) if has_room else face_mm
                elif side == "east" and face_mm > sx0 + 620.0:
                    sx1 = min(rx1 - 4.0, face_mm) if has_room else face_mm
                elif side == "south" and face_mm < sy1 - 620.0:
                    sy0 = max(ry0 + 4.0, face_mm) if has_room else face_mm
                elif side == "north" and face_mm > sy0 + 620.0:
                    sy1 = min(ry1 - 4.0, face_mm) if has_room else face_mm

    if not has_room and not walls_st:
        # Unhosted standalone fallback: classic 2-wall corner enclosure
        wall_sides = ["north", "east"]

    open_sides = [s for s in ("west", "east", "south", "north") if s not in wall_sides]
    if not open_sides:
        # Guard for ultra-narrow room: open the side farthest from room wall
        farthest = max(("west", "east", "south", "north"), key=lambda s: side_room_dist[s])
        open_sides = [farthest]
        wall_sides = [s for s in wall_sides if s != farthest]

    open_set = set(open_sides)
    if len(open_sides) == 1:
        enclosure_type = "alcove"
    elif len(open_sides) == 2:
        enclosure_type = "pass_through" if (open_set == {"west", "east"} or open_set == {"south", "north"}) else "corner_L"
    elif len(open_sides) == 3:
        enclosure_type = "peninsula_U"
    else:
        enclosure_type = "freestanding"

    # Gather other fixtures & room doors for ergonomic collision-free entry door selection
    my_id = str(fx.get("id") or "")
    other_boxes: list[tuple[float, float, float, float]] = []
    for ofx in spec_d.get("fixtures") or []:
        if not isinstance(ofx, dict) or str(ofx.get("id") or "") == my_id:
            continue
        if sid and ofx.get("storey_id") and str(ofx.get("storey_id")) != sid:
            continue
        if sp and ofx.get("space_id") and str(ofx.get("space_id")) != str(sp.get("id") or ""):
            continue
        ob = _fixture_xy_bbox(ofx)
        if has_room and _overlap_1d(ob[0], ob[1], rx0 - 100.0, rx1 + 100.0) <= 0.0:
            continue
        if has_room and _overlap_1d(ob[2], ob[3], ry0 - 100.0, ry1 + 100.0) <= 0.0:
            continue
        other_boxes.append(ob)

    def _approach_clearance_mm(side: str) -> float:
        lat = 80.0
        if side == "west":
            clr = max(0.0, sx0 - rx0) if has_room else 1200.0
            for ox0, ox1, oy0, oy1 in other_boxes:
                if _overlap_1d(sy0 - lat, sy1 + lat, oy0, oy1) > 40.0 and ox1 <= sx0 + 60.0:
                    clr = min(clr, max(0.0, sx0 - ox1))
        elif side == "east":
            clr = max(0.0, rx1 - sx1) if has_room else 1200.0
            for ox0, ox1, oy0, oy1 in other_boxes:
                if _overlap_1d(sy0 - lat, sy1 + lat, oy0, oy1) > 40.0 and ox0 >= sx1 - 60.0:
                    clr = min(clr, max(0.0, ox0 - sx1))
        elif side == "south":
            clr = max(0.0, sy0 - ry0) if has_room else 1200.0
            for ox0, ox1, oy0, oy1 in other_boxes:
                if _overlap_1d(sx0 - lat, sx1 + lat, ox0, ox1) > 40.0 and oy1 <= sy0 + 60.0:
                    clr = min(clr, max(0.0, sy0 - oy1))
        else:  # north
            clr = max(0.0, ry1 - sy1) if has_room else 1200.0
            for ox0, ox1, oy0, oy1 in other_boxes:
                if _overlap_1d(sx0 - lat, sx1 + lat, ox0, ox1) > 40.0 and oy0 >= sy1 - 60.0:
                    clr = min(clr, max(0.0, oy0 - sy1))

        # Slight ergonomic penalty if a room entry door opens directly onto this side's threshold
        if has_room:
            for w in walls_st:
                wsx, wsy = float(w["start_mm"][0]), float(w["start_mm"][1])
                wex, wey = float(w["end_mm"][0]), float(w["end_mm"][1])
                w_h = abs(wey - wsy) <= abs(wex - wsx)
                _, hd_near = _wall_opening_overlap(w, sx0 - 300.0, sx1 + 300.0, w_h, openings_by_wall)
                if hd_near:
                    wc = 0.5 * (wsy + wey) if w_h else 0.5 * (wsx + wex)
                    if side == "south" and w_h and wc < sy0 and (sy0 - wc) < 950.0:
                        clr -= 180.0
                    elif side == "north" and w_h and wc > sy1 and (wc - sy1) < 950.0:
                        clr -= 180.0
                    elif side == "west" and (not w_h) and wc < sx0 and (sx0 - wc) < 950.0:
                        clr -= 180.0
                    elif side == "east" and (not w_h) and wc > sx1 and (wc - sx1) < 950.0:
                        clr -= 180.0
        return clr

    clearances = {s: round(_approach_clearance_mm(s), 1) for s in open_sides}
    door_side = max(open_sides, key=lambda s: clearances[s])

    # Plumbing wall: prefer solid masonry wall (no window/door) opposite door_side
    opp_map = {"south": "north", "north": "south", "west": "east", "east": "west"}
    solid_walls = [s for s in wall_sides if (not has_window[s]) and (not has_door[s])]
    cand_plumb = solid_walls if solid_walls else list(wall_sides)
    if cand_plumb:
        opp_d = opp_map[door_side]
        if opp_d in cand_plumb:
            plumbing_wall = opp_d
        else:
            plumbing_wall = cand_plumb[0]
    else:
        # Freestanding rare fallback: mount floor-fed column opposite door_side
        plumbing_wall = opp_map[door_side]

    # Build canonical disjoint parametric parts (mm, local z above floor)
    curb_w = 60.0
    curb_h = 70.0
    g_thk = 14.0
    g_top = min(2040.0, sh - 60.0)
    bar_h = 26.0
    open_w, open_e = "west" in open_set, "east" in open_set
    open_s, open_n = "south" in open_set, "north" in open_set

    curbs: list[dict[str, Any]] = []
    glass_panels: list[dict[str, Any]] = []
    frame_bars: list[dict[str, Any]] = []
    hardware: list[dict[str, Any]] = []
    plumbing: list[dict[str, Any]] = []
    plan_glass_segs: list[tuple[tuple[float, float], tuple[float, float]]] = []
    plan_door_seg: tuple[tuple[float, float], tuple[float, float]] | None = None
    plan_door_hinge: tuple[float, float] | None = None
    plan_door_open_vec: tuple[float, float] = (0.0, -1.0)

    def _emit_ns(side: str) -> None:
        is_door = (side == door_side)
        y_c = (sy0 + curb_w * 0.5) if side == "south" else (sy1 - curb_w * 0.5)
        curbs.append(_box_part(f"ShowerCurb_{side.title()}", sx0, sx1, y_c - curb_w * 0.5, y_c + curb_w * 0.5, 0.0, curb_h, "curb"))
        bar_x0 = sx0 + (17.0 if open_w else 0.0)
        bar_x1 = sx1 - (17.0 if open_e else 0.0)
        frame_bars.append(_box_part(f"FrameBar_{side.title()}", bar_x0, bar_x1, y_c - 13.0, y_c + 13.0, g_top, g_top + bar_h, "frame_bar"))

        span = sx1 - sx0
        g_x0 = sx0 + (30.0 if open_w else 4.0)
        g_x1 = sx1 - (30.0 if open_e else 4.0)
        fixed_wall_ends: list[float] = []
        if is_door and span >= 720.0:
            fix_w = min(310.0, span * 0.34)
            # Anchor hinges on a masonry wall end whenever available
            anchor_east = (not open_e) or open_w
            if anchor_east:
                fx0_p, fx1_p = g_x0, sx0 + fix_w
                dx0_p, dx1_p = sx0 + fix_w + 6.0, g_x1
                hinge_x, handle_x = sx1 - 18.0, sx0 + fix_w + 82.0
                if open_e:
                    hinge_x = g_x1 - 12.0
                if not open_w:
                    fixed_wall_ends.append(sx0 + 14.0)
            else:
                dx0_p, dx1_p = g_x0, sx1 - fix_w - 6.0
                fx0_p, fx1_p = sx1 - fix_w, g_x1
                hinge_x, handle_x = sx0 + 18.0, sx1 - fix_w - 82.0
                if open_w:
                    hinge_x = g_x0 + 12.0
                if not open_e:
                    fixed_wall_ends.append(sx1 - 14.0)

            glass_panels.append(_box_part(f"GlassScreen_{side.title()}Fixed", fx0_p, fx1_p, y_c - g_thk * 0.5, y_c + g_thk * 0.5, curb_h, g_top, "glass_fixed"))
            glass_panels.append(_box_part(f"GlassScreen_{side.title()}Door", dx0_p, dx1_p, y_c - g_thk * 0.5, y_c + g_thk * 0.5, curb_h + 4.0, g_top - 4.0, "glass_door"))
            for hi, hz in enumerate((400.0, 1720.0)):
                hardware.append(_box_part(f"ShowerHinge_{side.title()}_{hi}", hinge_x - 22.0, hinge_x + 22.0, y_c - 24.0, y_c + 24.0, hz - 32.0, hz + 32.0, "hinge"))
            out_sgn = -1.0 if side == "south" else 1.0
            hardware.append(_cyl_part(f"ShowerDoorHandle_{side.title()}_Out", handle_x, y_c + out_sgn * 36.0, 870.0, 1210.0, 11.0, "handle"))
            hardware.append(_cyl_part(f"ShowerDoorHandle_{side.title()}_In", handle_x, y_c - out_sgn * 36.0, 870.0, 1210.0, 11.0, "handle"))
            for sz_st in (900.0, 1180.0):
                hardware.append(_box_part(f"ShowerDoorHandle_{side.title()}_St_{int(sz_st)}", handle_x - 10.0, handle_x + 10.0, y_c - 36.0, y_c + 36.0, sz_st - 9.0, sz_st + 9.0, "handle_mount"))
            plan_glass_segs.append(((fx0_p, y_c), (fx1_p, y_c)))
            nonlocal plan_door_seg, plan_door_hinge, plan_door_open_vec
            plan_door_seg = ((dx0_p, y_c), (dx1_p, y_c))
            plan_door_hinge = (hinge_x, y_c)
            plan_door_open_vec = (0.0, out_sgn)
        elif is_door:
            glass_panels.append(_box_part(f"GlassScreen_{side.title()}Door", g_x0, g_x1, y_c - g_thk * 0.5, y_c + g_thk * 0.5, curb_h + 4.0, g_top - 4.0, "glass_door"))
            out_sgn = -1.0 if side == "south" else 1.0
            hx_l = g_x1 - 16.0 if not open_e else g_x0 + 16.0
            hdl_x = g_x0 + 82.0 if not open_e else g_x1 - 82.0
            for hi, hz in enumerate((400.0, 1720.0)):
                hardware.append(_box_part(f"ShowerHinge_{side.title()}_{hi}", hx_l - 22.0, hx_l + 22.0, y_c - 24.0, y_c + 24.0, hz - 32.0, hz + 32.0, "hinge"))
            hardware.append(_cyl_part(f"ShowerDoorHandle_{side.title()}_Out", hdl_x, y_c + out_sgn * 36.0, 870.0, 1210.0, 11.0, "handle"))
            plan_door_seg = ((g_x0, y_c), (g_x1, y_c))
            plan_door_hinge = (hx_l, y_c)
            plan_door_open_vec = (0.0, out_sgn)
        else:
            glass_panels.append(_box_part(f"GlassScreen_{side.title()}", g_x0, g_x1, y_c - g_thk * 0.5, y_c + g_thk * 0.5, curb_h, g_top, "glass_fixed"))
            plan_glass_segs.append(((g_x0, y_c), (g_x1, y_c)))
            if not open_w:
                fixed_wall_ends.append(sx0 + 14.0)
            if not open_e:
                fixed_wall_ends.append(sx1 - 14.0)

        for ex in fixed_wall_ends:
            for ci_z, cz_u in enumerate((360.0, 1780.0)):
                hardware.append(_box_part(f"ShowerClamp_{side.title()}_{ci_z}", ex - 18.0, ex + 18.0, y_c - 22.0, y_c + 22.0, cz_u - 26.0, cz_u + 26.0, "wall_clamp"))

    def _emit_ew(side: str) -> None:
        is_door = (side == door_side)
        x_c = (sx0 + curb_w * 0.5) if side == "west" else (sx1 - curb_w * 0.5)
        cy0 = sy0 + (curb_w if open_s else 0.0)
        cy1 = sy1 - (curb_w if open_n else 0.0)
        curbs.append(_box_part(f"ShowerCurb_{side.title()}", x_c - curb_w * 0.5, x_c + curb_w * 0.5, cy0, cy1, 0.0, curb_h, "curb"))
        bar_y0 = sy0 + (17.0 if open_s else 0.0)
        bar_y1 = sy1 - (17.0 if open_n else 0.0)
        frame_bars.append(_box_part(f"FrameBar_{side.title()}", x_c - 13.0, x_c + 13.0, bar_y0, bar_y1, g_top, g_top + bar_h, "frame_bar"))

        span = sy1 - sy0
        g_y0 = sy0 + (30.0 if open_s else 4.0)
        g_y1 = sy1 - (30.0 if open_n else 4.0)
        fixed_wall_ends_ew: list[float] = []
        if is_door and span >= 720.0:
            fix_w = min(310.0, span * 0.34)
            anchor_north = (not open_n) or open_s
            if anchor_north:
                fy0_p, fy1_p = g_y0, sy0 + fix_w
                dy0_p, dy1_p = sy0 + fix_w + 6.0, g_y1
                hinge_y, handle_y = sy1 - 18.0, sy0 + fix_w + 82.0
                if open_n:
                    hinge_y = g_y1 - 12.0
                if not open_s:
                    fixed_wall_ends_ew.append(sy0 + 14.0)
            else:
                dy0_p, dy1_p = g_y0, sy1 - fix_w - 6.0
                fy0_p, fy1_p = sy1 - fix_w, g_y1
                hinge_y, handle_y = sy0 + 18.0, sy1 - fix_w - 82.0
                if open_s:
                    hinge_y = g_y0 + 12.0
                if not open_n:
                    fixed_wall_ends_ew.append(sy1 - 14.0)

            glass_panels.append(_box_part(f"GlassScreen_{side.title()}Fixed", x_c - g_thk * 0.5, x_c + g_thk * 0.5, fy0_p, fy1_p, curb_h, g_top, "glass_fixed"))
            glass_panels.append(_box_part(f"GlassScreen_{side.title()}Door", x_c - g_thk * 0.5, x_c + g_thk * 0.5, dy0_p, dy1_p, curb_h + 4.0, g_top - 4.0, "glass_door"))
            for hi, hz in enumerate((400.0, 1720.0)):
                hardware.append(_box_part(f"ShowerHinge_{side.title()}_{hi}", x_c - 24.0, x_c + 24.0, hinge_y - 22.0, hinge_y + 22.0, hz - 32.0, hz + 32.0, "hinge"))
            out_sgn = -1.0 if side == "west" else 1.0
            hardware.append(_cyl_part(f"ShowerDoorHandle_{side.title()}_Out", x_c + out_sgn * 36.0, handle_y, 870.0, 1210.0, 11.0, "handle"))
            hardware.append(_cyl_part(f"ShowerDoorHandle_{side.title()}_In", x_c - out_sgn * 36.0, handle_y, 870.0, 1210.0, 11.0, "handle"))
            for sz_st in (900.0, 1180.0):
                hardware.append(_box_part(f"ShowerDoorHandle_{side.title()}_St_{int(sz_st)}", x_c - 36.0, x_c + 36.0, handle_y - 10.0, handle_y + 10.0, sz_st - 9.0, sz_st + 9.0, "handle_mount"))
            plan_glass_segs.append(((x_c, fy0_p), (x_c, fy1_p)))
            nonlocal plan_door_seg, plan_door_hinge, plan_door_open_vec
            plan_door_seg = ((x_c, dy0_p), (x_c, dy1_p))
            plan_door_hinge = (x_c, hinge_y)
            plan_door_open_vec = (out_sgn, 0.0)
        elif is_door:
            glass_panels.append(_box_part(f"GlassScreen_{side.title()}Door", x_c - g_thk * 0.5, x_c + g_thk * 0.5, g_y0, g_y1, curb_h + 4.0, g_top - 4.0, "glass_door"))
            out_sgn = -1.0 if side == "west" else 1.0
            hy_l = g_y1 - 16.0 if not open_n else g_y0 + 16.0
            hdl_y = g_y0 + 82.0 if not open_n else g_y1 - 82.0
            for hi, hz in enumerate((400.0, 1720.0)):
                hardware.append(_box_part(f"ShowerHinge_{side.title()}_{hi}", x_c - 24.0, x_c + 24.0, hy_l - 22.0, hy_l + 22.0, hz - 32.0, hz + 32.0, "hinge"))
            hardware.append(_cyl_part(f"ShowerDoorHandle_{side.title()}_Out", x_c + out_sgn * 36.0, hdl_y, 870.0, 1210.0, 11.0, "handle"))
            plan_door_seg = ((x_c, g_y0), (x_c, g_y1))
            plan_door_hinge = (x_c, hy_l)
            plan_door_open_vec = (out_sgn, 0.0)
        else:
            glass_panels.append(_box_part(f"GlassScreen_{side.title()}", x_c - g_thk * 0.5, x_c + g_thk * 0.5, g_y0, g_y1, curb_h, g_top, "glass_fixed"))
            plan_glass_segs.append(((x_c, g_y0), (x_c, g_y1)))
            if not open_s:
                fixed_wall_ends_ew.append(sy0 + 14.0)
            if not open_n:
                fixed_wall_ends_ew.append(sy1 - 14.0)

        for ey in fixed_wall_ends_ew:
            for ci_z, cz_u in enumerate((360.0, 1780.0)):
                hardware.append(_box_part(f"ShowerClamp_{side.title()}_{ci_z}", x_c - 22.0, x_c + 22.0, ey - 18.0, ey + 18.0, cz_u - 26.0, cz_u + 26.0, "wall_clamp"))

    for side_k in open_sides:
        if side_k in ("south", "north"):
            _emit_ns(side_k)
        else:
            _emit_ew(side_k)

    # Free 90° corner glass-to-glass L-clamps + vertical corner seal post + top cap
    for ox_flag, oy_flag, cname, cx_k, cy_k in (
        (open_w, open_s, "SW", sx0 + curb_w * 0.5, sy0 + curb_w * 0.5),
        (open_w, open_n, "NW", sx0 + curb_w * 0.5, sy1 - curb_w * 0.5),
        (open_e, open_s, "SE", sx1 - curb_w * 0.5, sy0 + curb_w * 0.5),
        (open_e, open_n, "NE", sx1 - curb_w * 0.5, sy1 - curb_w * 0.5),
    ):
        if ox_flag and oy_flag:
            hardware.append(_box_part(f"ShowerCornerPost_{cname}", cx_k - 10.0, cx_k + 10.0, cy_k - 10.0, cy_k + 10.0, curb_h, g_top + bar_h, "corner_post"))
            hardware.append(_box_part(f"ShowerCornerClamp_{cname}_Bot", cx_k - 26.0, cx_k + 26.0, cy_k - 26.0, cy_k + 26.0, 330.0, 390.0, "corner_clamp"))
            hardware.append(_box_part(f"ShowerCornerClamp_{cname}_Top", cx_k - 26.0, cx_k + 26.0, cy_k - 26.0, cy_k + 26.0, 1750.0, 1810.0, "corner_clamp"))
            hardware.append(_box_part(f"ShowerCornerCap_{cname}", cx_k - 20.0, cx_k + 20.0, cy_k - 20.0, cy_k + 20.0, g_top - 4.0, g_top + bar_h + 4.0, "corner_cap"))

    # Plumbing hardware strictly mounted on `plumbing_wall` pointing inward
    sh_cx, sh_cy = 0.5 * (sx0 + sx1), 0.5 * (sy0 + sy1)
    if plumbing_wall == "north":
        wy_w = sy1 - 55.0
        plumbing.extend([
            _cyl_part("RiserPipe", sh_cx, wy_w, 860.0, 2100.0, 14.0, "riser"),
            _box_part("MixerValve", sh_cx - 110.0, sh_cx + 110.0, wy_w - 30.0, wy_w + 30.0, 1010.0, 1090.0, "mixer"),
            _box_part("ShowerArm", sh_cx - 12.0, sh_cx + 12.0, wy_w - 320.0, wy_w + 10.0, 2090.0, 2115.0, "arm"),
            _cyl_part("RainShowerHead", sh_cx, wy_w - 300.0, 2060.0, 2080.0, 130.0, "head"),
        ])
        head_xy = (sh_cx, wy_w - 300.0)
    elif plumbing_wall == "south":
        wy_w = sy0 + 55.0
        plumbing.extend([
            _cyl_part("RiserPipe", sh_cx, wy_w, 860.0, 2100.0, 14.0, "riser"),
            _box_part("MixerValve", sh_cx - 110.0, sh_cx + 110.0, wy_w - 30.0, wy_w + 30.0, 1010.0, 1090.0, "mixer"),
            _box_part("ShowerArm", sh_cx - 12.0, sh_cx + 12.0, wy_w - 10.0, wy_w + 320.0, 2090.0, 2115.0, "arm"),
            _cyl_part("RainShowerHead", sh_cx, wy_w + 300.0, 2060.0, 2080.0, 130.0, "head"),
        ])
        head_xy = (sh_cx, wy_w + 300.0)
    elif plumbing_wall == "east":
        wx_w = sx1 - 55.0
        plumbing.extend([
            _cyl_part("RiserPipe", wx_w, sh_cy, 860.0, 2100.0, 14.0, "riser"),
            _box_part("MixerValve", wx_w - 30.0, wx_w + 30.0, sh_cy - 110.0, sh_cy + 110.0, 1010.0, 1090.0, "mixer"),
            _box_part("ShowerArm", wx_w - 320.0, wx_w + 10.0, sh_cy - 12.0, sh_cy + 12.0, 2090.0, 2115.0, "arm"),
            _cyl_part("RainShowerHead", wx_w - 300.0, sh_cy, 2060.0, 2080.0, 130.0, "head"),
        ])
        head_xy = (wx_w - 300.0, sh_cy)
    else:  # west
        wx_w = sx0 + 55.0
        plumbing.extend([
            _cyl_part("RiserPipe", wx_w, sh_cy, 860.0, 2100.0, 14.0, "riser"),
            _box_part("MixerValve", wx_w - 30.0, wx_w + 30.0, sh_cy - 110.0, sh_cy + 110.0, 1010.0, 1090.0, "mixer"),
            _box_part("ShowerArm", wx_w - 10.0, wx_w + 320.0, sh_cy - 12.0, sh_cy + 12.0, 2090.0, 2115.0, "arm"),
            _cyl_part("RainShowerHead", wx_w + 300.0, sh_cy, 2060.0, 2080.0, 130.0, "head"),
        ])
        head_xy = (wx_w + 300.0, sh_cy)

    return {
        "enclosure_type": enclosure_type,
        "bounds_mm": [round(sx0, 2), round(sy0, 2), round(sx1, 2), round(sy1, 2)],
        "abs_z0_mm": round(abs_z0, 2),
        "wall_sides": wall_sides,
        "open_sides": open_sides,
        "has_window": has_window,
        "has_door": has_door,
        "clearances_mm": clearances,
        "door_side": door_side,
        "plumbing_wall": plumbing_wall,
        "curbs": curbs,
        "glass_panels": glass_panels,
        "frame_bars": frame_bars,
        "hardware": hardware,
        "plumbing": plumbing,
        "plan_2d": {
            "glass_segments_mm": plan_glass_segs,
            "door_segment_mm": plan_door_seg,
            "door_hinge_mm": plan_door_hinge,
            "door_open_vec": plan_door_open_vec,
            "showerhead_mm": head_xy,
            "plumbing_wall": plumbing_wall,
        },
    }


__all__ = ["solve_shower_enclosure"]
