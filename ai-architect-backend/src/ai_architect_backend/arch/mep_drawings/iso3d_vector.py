"""Pure-Python Vector 3D Isometric Projection Renderer for Building & WC Plumbing (`P101`, `P106`, `P111+`)."""
from __future__ import annotations

import math
from typing import Any

from reportlab.lib import colors

_COS30 = 0.8660254
_SIN30 = 0.5


def _iso_project(x: float, y: float, z: float) -> tuple[float, float, float]:
    """Return `(u, v, depth)` where larger `depth` is closer to the front-top camera."""
    u = (x - y) * _COS30
    v = (x + y) * _SIN30 + z
    depth = -(x + y) + z * 0.5
    return u, v, depth


def _system_style(system_name: str, mode: str) -> tuple[str, float] | None:
    sys_u = str(system_name or "").upper()
    if mode == "drainage":
        if "SOIL" in sys_u or "SP" in sys_u:
            return "#7C3AED", 1.75
        if "VENT" in sys_u or "VP" in sys_u:
            return "#0D9488", 1.25
        if "RAIN" in sys_u or "RWP" in sys_u:
            return "#0284C7", 1.45
        if "GREY" in sys_u or "WP" in sys_u or "DRAIN" in sys_u:
            return "#2563EB", 1.50
        return None
    # mode == "supply"
    if "HW" in sys_u or "HOT" in sys_u:
        return "#DC2626", 1.55
    if "PUMP" in sys_u or "IW" in sys_u:
        return "#EA580C", 1.65
    if "CW" in sys_u or "WATER" in sys_u:
        return "#16A34A", 1.55
    return None


def _shade_hex(fill_hex: str, factor: float) -> colors.Color:
    base = colors.HexColor(fill_hex)
    return colors.Color(
        max(0.0, min(1.0, float(base.red) * factor)),
        max(0.0, min(1.0, float(base.green) * factor)),
        max(0.0, min(1.0, float(base.blue) * factor)),
    )


def _draw_iso_box(c, p0: tuple[float, float, float], size: tuple[float, float, float], proj_fn, stroke_hex: str, fill_hex: str, lw: float = 0.65) -> None:
    x0, y0, z0 = p0
    dx, dy, dz = size
    pts = {
        "b00": proj_fn(x0, y0, z0),
        "b10": proj_fn(x0 + dx, y0, z0),
        "b11": proj_fn(x0 + dx, y0 + dy, z0),
        "b01": proj_fn(x0, y0 + dy, z0),
        "t00": proj_fn(x0, y0, z0 + dz),
        "t10": proj_fn(x0 + dx, y0, z0 + dz),
        "t11": proj_fn(x0 + dx, y0 + dy, z0 + dz),
        "t01": proj_fn(x0, y0 + dy, z0 + dz),
    }

    def _is_front(face: tuple[str, str, str, str]) -> bool:
        a, b, d = pts[face[0]], pts[face[1]], pts[face[2]]
        cross = (b[0] - a[0]) * (d[1] - a[1]) - (b[1] - a[1]) * (d[0] - a[0])
        return cross > 1e-6

    # Outward CCW quads in right-handed (X, Y, Z): draw vertical side faces first, top face last
    faces_with_shade = (
        (("b00", "b10", "t10", "t00"), 0.88),  # -Y front
        (("b01", "t01", "t11", "b11"), 0.84),  # +Y back
        (("b00", "t00", "t01", "b01"), 0.94),  # -X left
        (("b10", "b11", "t11", "t10"), 0.92),  # +X right
        (("b00", "b01", "b11", "b10"), 0.78),  # -Z bottom
        (("t00", "t10", "t11", "t01"), 1.00),  # +Z top
    )
    c.saveState()
    c.setStrokeColor(colors.HexColor(stroke_hex))
    c.setLineWidth(lw)
    for face, shade in faces_with_shade:
        if not _is_front(face):
            continue
        c.setFillColor(_shade_hex(fill_hex, shade))
        p = c.beginPath()
        p.moveTo(pts[face[0]][0], pts[face[0]][1])
        for k in face[1:]:
            p.lineTo(pts[k][0], pts[k][1])
        p.close()
        c.drawPath(p, fill=1, stroke=1)
    c.restoreState()


def draw_building_plumbing_iso3d(
    c,
    spec: dict[str, Any],
    mode: str,
    bx: float,
    by: float,
    bw: float,
    bh: float,
    f_reg: str,
    f_bld: str,
) -> None:
    """Draw a full-building 3D Isometric view (`P101` drainage or `P106` supply) inside `(bx, by, bw, bh)`."""
    site = spec.get("site") or {}
    W = float(site.get("width_mm") or 5200.0)
    D = float(site.get("depth_mm") or 16000.0)
    storeys = sorted(
        [s for s in (spec.get("storeys") or [])],
        key=lambda s: float(s.get("elevation_mm") or 0.0),
    )
    max_z = max([float(s.get("elevation_mm") or 0.0) + float(s.get("height_mm") or 3400.0) for s in storeys] + [12000.0])

    # Collect raw UV bounds across building bounding box + pipe runs
    sample_pts = [
        (0.0, 0.0, -600.0),
        (W, 0.0, -600.0),
        (0.0, D, -600.0),
        (W, D, max_z + 1200.0),
    ]
    for r in spec.get("mep_runs") or []:
        if _system_style(r.get("system", ""), mode):
            sample_pts.append(tuple(float(v) for v in r["start_mm"][:3]))
            sample_pts.append(tuple(float(v) for v in r["end_mm"][:3]))

    uvs = [_iso_project(x, y, z) for x, y, z in sample_pts]
    u_min, u_max = min(p[0] for p in uvs), max(p[0] for p in uvs)
    v_min, v_max = min(p[1] for p in uvs), max(p[1] for p in uvs)
    span_u = max(1000.0, u_max - u_min)
    span_v = max(1000.0, v_max - v_min)
    sc = min((bw - 24.0) / span_u, (bh - 36.0) / span_v)
    cx_box = bx + bw * 0.5
    cy_box = by + bh * 0.5 + 8.0
    cu = 0.5 * (u_min + u_max)
    cv = 0.5 * (v_min + v_max)

    def _proj(x: float, y: float, z: float) -> tuple[float, float]:
        u, v, _ = _iso_project(x, y, z)
        return cx_box + (u - cu) * sc, cy_box + (v - cv) * sc

    c.saveState()
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.setLineWidth(0.6)
    c.rect(bx, by, bw, bh, fill=1, stroke=1)

    # Subtle architectural ghost wireframe: storey slabs, interior/exterior walls & stair outlines
    c.setStrokeColor(colors.HexColor("#E2E8F0"))
    c.setLineWidth(0.42)
    for st in storeys:
        zf = float(st.get("elevation_mm") or 0.0)
        corners = [_proj(0.0, 0.0, zf), _proj(W, 0.0, zf), _proj(W, D, zf), _proj(0.0, D, zf)]
        p = c.beginPath()
        p.moveTo(corners[0][0], corners[0][1])
        for pt in corners[1:]:
            p.lineTo(pt[0], pt[1])
        p.close()
        c.drawPath(p, fill=0, stroke=1)
    # Ghost walls & stairwells for visual architectural context
    z_by_sid = {str(s.get("id")): float(s.get("elevation_mm") or 0.0) for s in storeys}
    h_by_sid = {str(s.get("id")): float(s.get("height_mm") or 3400.0) for s in storeys}
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.setLineWidth(0.32)
    for w_it in spec.get("walls") or []:
        sid_w = str(w_it.get("storey_id") or "")
        if sid_w not in z_by_sid:
            continue
        zw0 = z_by_sid[sid_w]
        zw1 = zw0 + float(w_it.get("height_mm") or h_by_sid.get(sid_w, 3300.0))
        (wx1, wy1), (wx2, wy2) = w_it["start_mm"], w_it["end_mm"]
        p_w = c.beginPath()
        a0, a1, b1, b0 = _proj(wx1, wy1, zw0), _proj(wx1, wy1, zw1), _proj(wx2, wy2, zw1), _proj(wx2, wy2, zw0)
        p_w.moveTo(*a0)
        p_w.lineTo(*a1)
        p_w.lineTo(*b1)
        p_w.lineTo(*b0)
        p_w.close()
        c.drawPath(p_w, fill=0, stroke=1)
    c.setStrokeColor(colors.HexColor("#94A3B8"))
    for st_it in spec.get("stairs") or []:
        sid_s = str(st_it.get("storey_id") or "")
        if sid_s not in z_by_sid or not st_it.get("rect_mm"):
            continue
        sx0, sy0, sw_s, sd_s = [float(v) for v in st_it["rect_mm"][:4]]
        zs0 = z_by_sid[sid_s]
        pts_s = [_proj(sx0, sy0, zs0), _proj(sx0 + sw_s, sy0, zs0), _proj(sx0 + sw_s, sy0 + sd_s, zs0), _proj(sx0, sy0 + sd_s, zs0)]
        p_s = c.beginPath()
        p_s.moveTo(*pts_s[0])
        for pt in pts_s[1:]:
            p_s.lineTo(*pt)
        p_s.close()
        c.drawPath(p_s, fill=0, stroke=1)
    # Corner verticals
    c.setStrokeColor(colors.HexColor("#E2E8F0"))
    c.setLineWidth(0.45)
    for cx_v, cy_v in ((0.0, 0.0), (W, 0.0), (W, D), (0.0, D)):
        p0 = _proj(cx_v, cy_v, 0.0)
        p1 = _proj(cx_v, cy_v, max_z)
        c.line(p0[0], p0[1], p1[0], p1[1])

    # Recognizable multi-part equipment silhouettes (preserving exact pos_mm & size_mm)
    for eq in spec.get("mep_equipment") or []:
        kind = str(eq.get("kind") or "").upper()
        if mode == "drainage" and kind not in ("SEPTIC_TANK", "MANHOLE"):
            continue
        if mode == "supply" and kind not in ("UNDERGROUND_TANK", "ROOF_TANK", "SOLAR_HEATER", "TRANSFER_PUMP", "BOOSTER_PUMP"):
            continue
        ep = [float(v) for v in (eq.get("pos_mm") or [0, 0, 0])]
        es = [float(v) for v in (eq.get("size_mm") or [600, 600, 600])]
        x0e, y0e, z0e = ep[0] - es[0] * 0.5, ep[1] - es[1] * 0.5, ep[2] - es[2] * 0.5
        if kind == "ROOF_TANK":
            _draw_iso_box(c, (x0e + es[0] * 0.08, y0e + es[1] * 0.08, z0e), (es[0] * 0.84, es[1] * 0.84, es[2] * 0.24), _proj, "#475569", "#CBD5E1", 0.55)
            _draw_iso_box(c, (x0e, y0e + es[1] * 0.12, z0e + es[2] * 0.24), (es[0], es[1] * 0.76, es[2] * 0.66), _proj, "#0369A1", "#E2E8F0", 0.68)
            _draw_iso_box(c, (ep[0] - 110.0, ep[1] - 110.0, z0e + es[2] * 0.90), (220.0, 220.0, es[2] * 0.12), _proj, "#334155", "#94A3B8", 0.55)
        elif kind == "SOLAR_HEATER":
            p_c = [_proj(x0e, y0e, z0e + 120.0), _proj(x0e + es[0], y0e, z0e + 120.0), _proj(x0e + es[0], y0e + es[1] * 0.78, z0e + es[2] * 0.72), _proj(x0e, y0e + es[1] * 0.78, z0e + es[2] * 0.72)]
            c.setFillColor(colors.HexColor("#1E3A5F"))
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.setLineWidth(0.6)
            pp = c.beginPath()
            pp.moveTo(*p_c[0])
            for pt in p_c[1:]:
                pp.lineTo(*pt)
            pp.close()
            c.drawPath(pp, fill=1, stroke=1)
            _draw_iso_box(c, (x0e, y0e + es[1] * 0.60, z0e + es[2] * 0.66), (es[0], es[1] * 0.36, es[2] * 0.34), _proj, "#DC2626", "#E2E8F0", 0.65)
        elif kind == "SEPTIC_TANK":
            _draw_iso_box(c, (x0e, y0e, z0e), tuple(es), _proj, "#7C3AED", "#F3E8FF", 0.68)
            for fx_b in (0.33, 0.66):
                pa, pb = _proj(x0e + es[0] * fx_b, y0e, z0e + es[2]), _proj(x0e + es[0] * fx_b, y0e + es[1], z0e + es[2])
                c.setStrokeColor(colors.HexColor("#581C87"))
                c.setLineWidth(0.55)
                c.line(pa[0], pa[1], pb[0], pb[1])
            for fx_m in (0.22, 0.78):
                pm_c = _proj(x0e + es[0] * fx_m, ep[1], z0e + es[2] + 40.0)
                c.setFillColor(colors.HexColor("#CBD5E1"))
                c.circle(pm_c[0], pm_c[1], 2.5, fill=1, stroke=1)
        elif kind in ("TRANSFER_PUMP", "BOOSTER_PUMP"):
            _draw_iso_box(c, (x0e, y0e, z0e), (es[0], es[1], max(60.0, es[2] * 0.22)), _proj, "#334155", "#94A3B8", 0.55)
            _draw_iso_box(c, (x0e + es[0] * 0.1, y0e + es[1] * 0.15, z0e + es[2] * 0.22), (es[0] * 0.55, es[1] * 0.7, es[2] * 0.56), _proj, "#EA580C", "#FED7AA", 0.65)
            _draw_iso_box(c, (x0e + es[0] * 0.62, y0e + es[1] * 0.18, z0e + es[2] * 0.22), (es[0] * 0.28, es[1] * 0.64, es[2] * 0.62), _proj, "#9A3412", "#FDBA74", 0.65)
        else:
            fill_c = "#F3E8FF" if mode == "drainage" else "#DCFCE7"
            stk_c = "#7C3AED" if mode == "drainage" else "#15803D"
            _draw_iso_box(c, (x0e, y0e, z0e), tuple(es), _proj, stk_c, fill_c, 0.65)

    # Depth-sorted pipe segments
    segs = []
    for r in spec.get("mep_runs") or []:
        st_col = _system_style(r.get("system", ""), mode)
        if not st_col:
            continue
        p1, p2 = r["start_mm"], r["end_mm"]
        mx = 0.5 * (p1[0] + p2[0])
        my = 0.5 * (p1[1] + p2[1])
        mz = 0.5 * (p1[2] + p2[2])
        _, _, d = _iso_project(mx, my, mz)
        segs.append((d, st_col[0], st_col[1], _proj(p1[0], p1[1], p1[2]), _proj(p2[0], p2[1], p2[2])))
    segs.sort(key=lambda item: item[0])

    for _, col_hex, lw, q1, q2 in segs:
        c.setStrokeColor(colors.white)
        c.setLineWidth(lw + 0.9)
        c.line(q1[0], q1[1], q2[0], q2[1])
        c.setStrokeColor(colors.HexColor(col_hex))
        c.setLineWidth(lw)
        c.line(q1[0], q1[1], q2[0], q2[1])

    # Fixture dots
    c.setFillColor(colors.HexColor("#E0F2FE"))
    c.setStrokeColor(colors.HexColor("#0369A1"))
    c.setLineWidth(0.45)
    for fx in spec.get("fixtures") or []:
        if not any(k in str(fx.get("sku") or "").upper() for k in ("TOILET", "BASIN", "SHOWER")):
            continue
        px, py, pz = [float(v) for v in (fx.get("pos_mm") or [0, 0, 0])]
        u_p, v_p = _proj(px, py, pz + 250.0)
        c.circle(u_p, v_p, 2.1, fill=1, stroke=1)

    ttl = "3D THOÁT NƯỚC" if mode == "drainage" else "3D CẤP NƯỚC"
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 9.2)
    c.drawCentredString(bx + bw * 0.5, by + 10.0, ttl)
    c.restoreState()


def draw_wc_iso3d(
    c,
    spec: dict[str, Any],
    wc_space: dict[str, Any],
    mode: str,
    bx: float,
    by: float,
    bw: float,
    bh: float,
    f_reg: str,
    f_bld: str,
    wc_title: str,
) -> None:
    """Draw a zoomed 3D Isometric view (`P111–P115`) of one WC's plumbing pipes & fixtures."""
    rx, ry, rw, rd = [float(v) for v in wc_space["rect_mm"][:4]]
    sid = str(wc_space.get("storey_id") or "F1")
    st_obj = next((s for s in (spec.get("storeys") or []) if s.get("id") == sid), None)
    z_fl = float((st_obj or {}).get("elevation_mm") or 0.0)
    h_st = float((st_obj or {}).get("height_mm") or 3300.0)

    margin = 700.0
    x_lo, x_hi = rx - margin, rx + rw + margin
    y_lo, y_hi = ry - margin, ry + rd + margin
    z_lo, z_hi = z_fl - 420.0, z_fl + min(2450.0, h_st - 450.0)

    # Filter pipe segments strictly scoped to this WC storey/slice (prevents upper-floor leak into lower WCs)
    local_runs = []
    for r in spec.get("mep_runs") or []:
        st_col = _system_style(r.get("system", ""), mode)
        if not st_col:
            continue
        p1 = [float(v) for v in r["start_mm"][:3]]
        p2 = [float(v) for v in r["end_mm"][:3]]
        r_sid = str(r.get("storey_id") or "")
        is_riser = abs(p1[2] - p2[2]) >= 1500.0
        if r_sid and r_sid != sid and (not is_riser):
            continue
        r_x0, r_x1 = min(p1[0], p2[0]), max(p1[0], p2[0])
        r_y0, r_y1 = min(p1[1], p2[1]), max(p1[1], p2[1])
        r_z0, r_z1 = min(p1[2], p2[2]), max(p1[2], p2[2])
        if r_x1 < x_lo or r_x0 > x_hi or r_y1 < y_lo or r_y0 > y_hi or r_z1 < z_lo or r_z0 > z_hi:
            continue
        # Clamp segment smoothly to local 3D WC cutaway box so pipes never jut out past the slab
        dx_r, dy_r, dz_r = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
        t0, t1 = 0.0, 1.0
        bx_lo, bx_hi = rx - 140.0, rx + rw + 100.0
        by_lo, by_hi = ry - 100.0, ry + rd + 160.0
        for p0_c, d_c, c_lo, c_hi in ((p1[0], dx_r, bx_lo, bx_hi), (p1[1], dy_r, by_lo, by_hi), (p1[2], dz_r, z_lo, z_hi)):
            if abs(d_c) < 1e-6:
                if p0_c < c_lo or p0_c > c_hi:
                    t0, t1 = 1.0, 0.0
                    break
            else:
                ta = (c_lo - p0_c) / d_c
                tb = (c_hi - p0_c) / d_c
                if ta > tb:
                    ta, tb = tb, ta
                t0 = max(t0, ta)
                t1 = min(t1, tb)
                if t0 > t1:
                    break
        if t0 >= t1:
            continue
        cp1 = [p1[0] + dx_r * t0, p1[1] + dy_r * t0, p1[2] + dz_r * t0]
        cp2 = [p1[0] + dx_r * t1, p1[1] + dy_r * t1, p1[2] + dz_r * t1]
        local_runs.append((r, st_col[0], st_col[1], cp1, cp2))

    # Local fixtures
    local_fx = [
        fx for fx in (spec.get("fixtures") or [])
        if fx.get("storey_id") == sid and (
            fx.get("space_id") == wc_space.get("id")
            or (rx - 150 <= float(fx["pos_mm"][0]) <= rx + rw + 150 and ry - 150 <= float(fx["pos_mm"][1]) <= ry + rd + 150)
        )
    ]

    # Use right-handed camera basis matching Blender's wc_mep_* cutaway (East/South open toward camera)
    from ..dossier.arch_iso3d import _Prism, _camera_basis, _draw_prism, _local_box, _proj_uvd, _sort_prisms_back_to_front

    V, R, U = _camera_basis(az_deg=-42.0, el_deg=30.0)
    thk = 100.0
    h_wall = min(2250.0, h_st - 450.0)

    # Collect UV bounds
    pts_all = [(rx - thk, ry, z_fl - 300.0), (rx + rw, ry + rd + thk, z_fl + h_wall)]
    for _, _, _, cp1, cp2 in local_runs:
        pts_all.append(tuple(cp1))
        pts_all.append(tuple(cp2))
    uvs = [_proj_uvd(p, V, R, U) for p in pts_all]
    u_min, u_max = min(p[0] for p in uvs), max(p[0] for p in uvs)
    v_min, v_max = min(p[1] for p in uvs), max(p[1] for p in uvs)
    sc = min((bw - 56.0) / max(600.0, u_max - u_min), (bh - 52.0) / max(600.0, v_max - v_min))
    cx_b = bx + bw * 0.5
    cy_b = by + bh * 0.5 + 8.0
    cu = 0.5 * (u_min + u_max)
    cv = 0.5 * (v_min + v_max)

    def _proj(x: float, y: float, z: float) -> tuple[float, float]:
        u_p, v_p, _ = _proj_uvd((x, y, z), V, R, U)
        return cx_b + (u_p - cu) * sc, cy_b + (v_p - cv) * sc

    c.saveState()
    clip_p = c.beginPath()
    clip_p.rect(bx + 2.0, by + 22.0, bw - 4.0, bh - 24.0)
    c.clipPath(clip_p, stroke=0, fill=0)

    # Faint cutaway WC back walls (-X West, +Y North) & floor pad for accurate depth cues
    shell_prisms: list[_Prism] = [
        _Prism(rx - thk, ry, z_fl - 50.0, rw + thk, rd + thk, 50.0, "#F8FAFC", "#E2E8F0", "#CBD5E1", 0.35, 0.85, "slab"),
        _Prism(rx - thk, ry, z_fl, thk, rd, h_wall, "#E2E8F0", "#F8FAFC", "#CBD5E1", 0.38, 0.55, "wall"),
        _Prism(rx - thk, ry + rd, z_fl, rw + thk, thk, h_wall, "#E2E8F0", "#F1F5F9", "#CBD5E1", 0.38, 0.55, "wall"),
    ]
    for sp_p in _sort_prisms_back_to_front(shell_prisms, V, R, U, 0.0):
        _draw_prism(c, sp_p, 0.0, V, _proj)

    # Compound 3D sanitary fixtures sorted back-to-front
    fx_prisms: list[_Prism] = []
    for fx in local_fx:
        px, py = float(fx["pos_mm"][0]), float(fx["pos_mm"][1])
        rot_d = float(fx.get("rot_deg") or 0.0)
        sku = str(fx.get("sku") or "").upper()
        if "TOILET" in sku:
            fx_prisms.extend([
                _local_box(px, py, z_fl, 0.0, -90.0, 360.0, 440.0, 400.0, rot_d, "#FFFFFF", "#E2E8F0", "#475569", 0.42, 0.90),
                _local_box(px, py, z_fl + 400.0, 0.0, 195.0, 360.0, 170.0, 340.0, rot_d, "#FFFFFF", "#CBD5E1", "#475569", 0.42, 0.90),
            ])
        elif "BASIN" in sku or "LAVABO" in sku:
            fx_prisms.extend([
                _local_box(px, py, z_fl + 380.0, 0.0, 0.0, 560.0, 420.0, 360.0, rot_d, "#E7D5BE", "#C89664", "#64748B", 0.40, 0.85),
                _local_box(px, py, z_fl + 740.0, 0.0, 20.0, 420.0, 320.0, 120.0, rot_d, "#FFFFFF", "#E2E8F0", "#475569", 0.40, 0.92),
            ])
        elif "SHOWER" in sku:
            from ..enclosure_solver import solve_shower_enclosure

            sol = solve_shower_enclosure(fx, spec, wc_space)
            for grp_name, top_c, side_c, stk_c, lw_p, alpha_p, cat_p in (
                ("curbs", "#E2E8F0", "#CBD5E1", "#64748B", 0.35, 0.85, "curb"),
                ("glass_panels", "#BAE6FD", "#BAE6FD", "#0284C7", 0.35, 0.25, "glazing"),
                ("frame_bars", "#CBD5E1", "#64748B", "#334155", 0.30, 0.90, "hardware"),
                ("plumbing", "#CBD5E1", "#94A3B8", "#334155", 0.34, 0.95, "plumbing"),
            ):
                for part in sol.get(grp_name) or []:
                    if part["kind"] == "box":
                        fx_prisms.append(_Prism(
                            part["x0"], part["y0"], z_fl + part["z0"],
                            max(8.0, part["x1"] - part["x0"]),
                            max(8.0, part["y1"] - part["y0"]),
                            max(8.0, part["z1"] - part["z0"]),
                            top_c, side_c, stk_c, lw_p, alpha_p, cat_p,
                        ))
                    else:
                        r_p = max(12.0, part["r"])
                        fx_prisms.append(_Prism(
                            part["cx"] - r_p, part["cy"] - r_p, z_fl + part["z0"],
                            2.0 * r_p, 2.0 * r_p, max(10.0, part["z1"] - part["z0"]),
                            top_c, side_c, stk_c, lw_p, alpha_p, cat_p,
                        ))

    if mode == "supply":
        for eq in spec.get("mep_equipment") or []:
            if eq.get("storey_id") == sid and eq.get("kind") == "WATER_HEATER_WC":
                ep = eq.get("pos_mm") or [0, 0, z_fl + 2100]
                if rx - 200 <= float(ep[0]) <= rx + rw + 200 and ry - 200 <= float(ep[1]) <= ry + rd + 200:
                    fx_prisms.append(_Prism(float(ep[0]) - 240.0, float(ep[1]) - 150.0, float(ep[2]) - 150.0, 480.0, 300.0, 300.0, "#F8FAFC", "#CBD5E1", "#1E293B", 0.45, 0.92, "heater"))

    for fp_p in _sort_prisms_back_to_front(fx_prisms, V, R, U, 0.0):
        _draw_prism(c, fp_p, 0.0, V, _proj)

    # Sort & draw 3D shaded pipes using exact right-handed depth
    pipe_items = []
    for r, col_hex, lw, cp1, cp2 in local_runs:
        mx, my, mz = 0.5 * (cp1[0] + cp2[0]), 0.5 * (cp1[1] + cp2[1]), 0.5 * (cp1[2] + cp2[2])
        _, _, d = _proj_uvd((mx, my, mz), V, R, U)
        dn = int(round(float(r.get("diameter_mm") or 25)))
        thick = max(1.4, min(3.8, lw * (1.2 + dn / 100.0)))
        pipe_items.append((d, r, col_hex, thick, _proj(*cp1), _proj(*cp2)))
    pipe_items.sort(key=lambda x: x[0])

    for _, r, col_hex, thick, q1, q2 in pipe_items:
        c.setStrokeColor(colors.HexColor("#1E293B"))
        c.setLineWidth(thick + 0.9)
        c.line(q1[0], q1[1], q2[0], q2[1])
        c.setStrokeColor(colors.HexColor(col_hex))
        c.setLineWidth(thick)
        c.line(q1[0], q1[1], q2[0], q2[1])

    # Add up to 4 clean non-overlapping system callouts
    seen_labels: set[str] = set()
    lbl_idx = 0
    for _, r, col_hex, _, q1, q2 in reversed(pipe_items):
        sys_u = str(r.get("system") or "").upper()
        dn = int(round(float(r.get("diameter_mm") or 25)))
        if mode == "drainage":
            prefix = "SP-uPVC" if "SOIL" in sys_u else ("VP-uPVC" if "VENT" in sys_u else "WP-uPVC")
            lbl = f"{prefix}-D{dn}" + ("" if "VENT" in sys_u else "-i=2.0%")
        else:
            prefix = "HW-PPR" if "HW" in sys_u else "CW-PPR"
            lbl = f"{prefix}-D{dn}"
        if lbl in seen_labels or math.hypot(q2[0] - q1[0], q2[1] - q1[1]) < 8.0:
            continue
        seen_labels.add(lbl)
        mx, my = max(bx + 12.0, min(bx + bw - 12.0, 0.5 * (q1[0] + q2[0]))), max(by + 30.0, min(by + bh - 20.0, 0.5 * (q1[1] + q2[1])))
        tx = bx + 12.0 if lbl_idx % 2 == 0 else bx + bw - 88.0
        ty = by + bh - 26.0 - (lbl_idx // 2) * 20.0
        c.setStrokeColor(colors.HexColor("#475569"))
        c.setLineWidth(0.4)
        c.line(mx, my, tx + (60.0 if lbl_idx % 2 == 0 else 0.0), ty + 2.0)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_reg, 5.5)
        c.drawString(tx, ty, lbl)
        lbl_idx += 1
        if lbl_idx >= 4:
            break

    c.restoreState()
    c.saveState()
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 9.0)
    c.drawCentredString(bx + bw * 0.5, by + 8.0, wc_title)
    c.restoreState()
