"""Orthographic 3D Architectural Axonometric & Exploded-Storey Renderer (`arch_iso3d.py`).

Replaces the legacy diagonal-wireframe `_draw_iso_building` fallback with a
right-handed orthographic 3D camera, exact visible-face shading, wall
intersection splitting, opening voids (doors/windows/lintels), stepped 3D
stairs, functional room floor colors, 3D furniture/fixtures, rooftop tank &
skylight, DAG topological occlusion sort, and zero-overlap storey spacing.
"""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass
from typing import Any

from reportlab.lib import colors
from reportlab.pdfbase import pdfmetrics

from ..lib_store import load_catalog


@dataclass
class _Prism:
    x0: float
    y0: float
    z0: float
    dx: float
    dy: float
    dz: float
    top_hex: str
    side_base_hex: str
    stroke_hex: str = "#334155"
    lw: float = 0.45
    alpha: float = 1.0
    category: str = "wall"
    # Optional custom shading per face key ("px", "nx", "py", "ny", "pz", "nz")
    face_overrides: dict[str, str] | None = None


def _norm3(v: tuple[float, float, float]) -> tuple[float, float, float]:
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if n < 1e-12:
        return (0.0, 0.0, 1.0)
    return (v[0] / n, v[1] / n, v[2] / n)


def _shade_color(hex_str: str, factor: float, alpha: float = 1.0) -> colors.Color:
    c = colors.HexColor(hex_str)
    return colors.Color(
        max(0.0, min(1.0, float(c.red) * factor)),
        max(0.0, min(1.0, float(c.green) * factor)),
        max(0.0, min(1.0, float(c.blue) * factor)),
        alpha=alpha,
    )


def _camera_basis(az_deg: float, el_deg: float) -> tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]:
    """Return `(V, R, U)` right-handed orthonormal basis where `V` points toward camera."""
    az = math.radians(az_deg)
    el = math.radians(el_deg)
    vx = math.cos(el) * math.cos(az)
    vy = math.cos(el) * math.sin(az)
    vz = math.sin(el)
    V = (vx, vy, vz)
    r_len = math.hypot(-vy, vx)
    if r_len < 1e-9:
        R = (1.0, 0.0, 0.0)
    else:
        R = (-vy / r_len, vx / r_len, 0.0)
    U = (
        V[1] * R[2] - V[2] * R[1],
        V[2] * R[0] - V[0] * R[2],
        V[0] * R[1] - V[1] * R[0],
    )
    return V, R, U


def _proj_uvd(p: tuple[float, float, float], V: tuple[float, float, float], R: tuple[float, float, float], U: tuple[float, float, float]) -> tuple[float, float, float]:
    u = p[0] * R[0] + p[1] * R[1] + p[2] * R[2]
    v = p[0] * U[0] + p[1] * U[1] + p[2] * U[2]
    d = p[0] * V[0] + p[1] * V[1] + p[2] * V[2]
    return u, v, d


def _room_pastel_hex(sp_kind: str) -> str:
    k = str(sp_kind or "").lower()
    if any(x in k for x in ("wc", "bath", "toilet")):
        return "#DBEAFE"
    if "kitchen" in k:
        return "#DCFCE7"
    if any(x in k for x in ("living", "dining")):
        return "#FEF3C7"
    if "bed" in k or "study" in k:
        return "#EDE9FE"
    if any(x in k for x in ("stair", "hall", "corridor", "lobby")):
        return "#F1F5F9"
    if any(x in k for x in ("balcony", "porch", "terrace", "yard", "court", "garage")):
        return "#FFEDD5"
    return "#FEF9C3"


def _fixture_style(fx: dict[str, Any]) -> tuple[str, str]:
    txt = f"{fx.get('sku', '')} {fx.get('subtype', '')} {fx.get('sanitary_role', '')} {fx.get('label', '')}".lower()
    if any(k in txt for k in ("toilet", "basin", "shower", "lavabo", "san-", "sen", "bồn cầu")):
        return "#F8FAFC", "#E2E8F0"
    if any(k in txt for k in ("bed", "giường")):
        return "#DDD6FE", "#C4B5FD"
    if any(k in txt for k in ("sofa", "chair", "ghế")):
        return "#FDE68A", "#F59E0B"
    if any(k in txt for k in ("kitchen", "cabinet", "bếp", "tủ bếp", "island")):
        return "#D97706", "#B45309"
    if any(k in txt for k in ("wardrobe", "tủ", "table", "bàn", "desk")):
        return "#E7D5BE", "#C7AD8B"
    return "#E2E8F0", "#CBD5E1"


def _buildable_bounds_mm(spec: dict[str, Any], W: float, D: float) -> tuple[float, float, float, float]:
    site = spec.get("site") or {}
    bpoly = site.get("buildable_polygon_mm")
    if isinstance(bpoly, list) and len(bpoly) >= 3:
        xs = [float(p[0]) for p in bpoly]
        ys = [float(p[1]) for p in bpoly]
        return min(xs), max(xs), min(ys), max(ys)
    fsb = float(site.get("front_setback_mm") or 0.0)
    rsb = float(site.get("rear_setback_mm") or 0.0)
    return 0.0, W, fsb, max(fsb + 2000.0, D - rsb)


def _split_wall_with_openings_and_crossings(
    w: dict[str, Any],
    cross_walls: list[dict[str, Any]],
    openings: list[dict[str, Any]],
    *,
    wall_h: float,
    full_height: bool,
    cutaway: bool,
    poche_hex: str,
) -> list[_Prism]:
    """Subdivide an axis-aligned wall at T/L intersections and door/window openings."""
    sx, sy = float(w["start_mm"][0]), float(w["start_mm"][1])
    ex, ey = float(w["end_mm"][0]), float(w["end_mm"][1])
    thk = max(80.0, float(w.get("thickness_mm") or 180.0))
    horiz = abs(ey - sy) <= abs(ex - sx)

    if horiz:
        p0, p1 = min(sx, ex), max(sx, ex)
        c_val = 0.5 * (sy + ey)
    else:
        p0, p1 = min(sy, ey), max(sy, ey)
        c_val = 0.5 * (sx + ex)

    length = p1 - p0
    if length < 30.0 or wall_h < 30.0:
        return []

    # 1. Split positions along wall axis from intersecting perpendicular walls
    cuts = {0.0, length}
    tol = 220.0
    for cw in cross_walls:
        if cw.get("id") == w.get("id"):
            continue
        csx, csy = float(cw["start_mm"][0]), float(cw["start_mm"][1])
        cex, cey = float(cw["end_mm"][0]), float(cw["end_mm"][1])
        cw_horiz = abs(cey - csy) <= abs(cex - csx)
        if cw_horiz == horiz:
            continue
        if horiz:
            cross_pos = 0.5 * (csx + cex)
            c_span0, c_span1 = min(csy, cey), max(csy, cey)
            if c_span0 - tol <= c_val <= c_span1 + tol and p0 + 40.0 < cross_pos < p1 - 40.0:
                cuts.add(round(cross_pos - p0, 1))
        else:
            cross_pos = 0.5 * (csy + cey)
            c_span0, c_span1 = min(csx, cex), max(csx, cex)
            if c_span0 - tol <= c_val <= c_span1 + tol and p0 + 40.0 < cross_pos < p1 - 40.0:
                cuts.add(round(cross_pos - p0, 1))

    # 2. Map openings hosted by this wall
    op_spans: list[tuple[float, float, dict[str, Any]]] = []
    reversed_dir = (ex < sx) if horiz else (ey < sy)
    for op in openings:
        off = float(op.get("offset_mm") or 0.0)
        ow = max(350.0, float(op.get("width_mm") or 900.0))
        a_off = (length - off - ow) if reversed_dir else off
        b_off = a_off + ow
        a_clamped = max(0.0, min(length, a_off))
        b_clamped = max(0.0, min(length, b_off))
        if b_clamped - a_clamped >= 150.0:
            op_spans.append((a_clamped, b_clamped, op))
            cuts.add(round(a_clamped, 1))
            cuts.add(round(b_clamped, 1))

    sorted_cuts = sorted(cuts)
    out: list[_Prism] = []
    w_top = poche_hex if cutaway else "#E2E8F0"
    w_side = "#F8FAFC"

    def _emit_box(a: float, b: float, z0: float, h: float, top_c: str, side_c: str, stroke_c: str = "#334155", lw: float = 0.45, alpha: float = 1.0, cat: str = "wall", slim: float = 0.0) -> None:
        seg_len = b - a
        if seg_len < 15.0 or h < 20.0:
            return
        t_use = max(30.0, thk - slim)
        if horiz:
            out.append(_Prism(p0 + a, c_val - 0.5 * t_use, z0, seg_len, t_use, h, top_c, side_c, stroke_c, lw, alpha, cat))
        else:
            out.append(_Prism(c_val - 0.5 * t_use, p0 + a, z0, t_use, seg_len, h, top_c, side_c, stroke_c, lw, alpha, cat))

    for i in range(len(sorted_cuts) - 1):
        a, b = sorted_cuts[i], sorted_cuts[i + 1]
        if b - a < 15.0:
            continue
        mid = 0.5 * (a + b)
        hit_op = next((op for oa, ob, op in op_spans if oa - 1.0 <= mid <= ob + 1.0), None)
        if hit_op is None:
            _emit_box(a, b, 0.0, wall_h, w_top, w_side, "#334155", 0.45, 1.0, "wall")
            continue

        op_kind = str(hit_op.get("kind") or "door").lower()
        op_sku = str(hit_op.get("sku") or "").upper()
        is_win = "win" in op_kind
        is_glass_door = (not is_win) and (
            any(tok in op_sku for tok in ("SHOP", "3PANEL", "2PANEL", "4PANEL", "SLIDING", "GLASS", "ALUM", "BALC"))
            or (b - a) >= 1350.0
        )
        default_sill = 900.0 if is_win else 0.0
        sill = max(0.0, float(hit_op.get("sill_mm") if hit_op.get("sill_mm") is not None else default_sill))
        op_h = max(600.0, float(hit_op.get("height_mm") or (1400.0 if is_win else 2200.0)))

        # Low sill under windows
        sill_h = min(wall_h, sill)
        if sill_h > 40.0:
            _emit_box(a, b, 0.0, sill_h, w_top if cutaway and wall_h <= sill_h else "#E2E8F0", w_side, "#334155", 0.40, 1.0, "wall")

        # Window glazing / glass door with mullions / wood interior door panel
        open_z0 = sill_h
        open_z1 = min(wall_h, sill + op_h)
        if open_z1 - open_z0 > 80.0:
            if is_win or (full_height and is_glass_door):
                _emit_box(a, b, open_z0, open_z1 - open_z0, "#93C5FD", "#BAE6FD", "#0369A1", 0.42, 0.58 if is_glass_door else 0.72, "glazing", slim=thk * 0.58)
                # Subtle vertical aluminum mullions for multi-panel glass doors & wide windows
                span_op = b - a
                n_pan = max(1, int(round(span_op / 1050.0)))
                for mp in range(1, n_pan):
                    mx = a + mp * (span_op / n_pan)
                    _emit_box(max(a, mx - 25.0), min(b, mx + 25.0), open_z0, open_z1 - open_z0, "#334155", "#475569", "#1E293B", 0.35, 0.95, "mullion", slim=thk * 0.42)
            elif full_height:
                _emit_box(a, b, open_z0, open_z1 - open_z0, "#64748B", "#94A3B8", "#334155", 0.42, 0.85, "door", slim=thk * 0.58)
            else:
                # In cutaway view, show crisp low door sill threshold strip so doorway reads clearly
                _emit_box(a, b, 0.0, 75.0, "#D97706", "#F59E0B", "#78350F", 0.35, 0.90, "threshold", slim=thk * 0.35)

        # Upper lintel wall on full-height exterior views
        if full_height and wall_h > open_z1 + 40.0:
            _emit_box(a, b, open_z1, wall_h - open_z1, "#E2E8F0", w_side, "#334155", 0.42, 1.0, "wall")

    return out


def _stair_prisms(st: dict[str, Any], max_h: float) -> list[_Prism]:
    rm = st.get("rect_mm") or []
    if len(rm) < 4:
        return []
    sx, sy, sw, sd = [float(v) for v in rm[:4]]
    if sw < 400.0 or sd < 400.0:
        return []
    layout = str(st.get("layout") or "").lower()
    along_y = ("_y" in layout) or (sd > sw * 1.15 and "_x" not in layout)
    total_rise = min(max_h + 750.0, float(st.get("total_rise_mm") or 3400.0))
    n_tot = max(8, int(st.get("num_risers") or 20))
    f1_n = max(4, min(n_tot - 2, int(st.get("flight1_risers") or (n_tot * 2 // 3))))
    f2_n = max(2, n_tot - f1_n)
    riser_h = total_rise / n_tot
    tread_top = "#E7D5BE"
    tread_side = "#CBD5E1"
    rail_top = "#94A3B8"
    out: list[_Prism] = []

    if along_y:
        fl_w = min(sw * 0.46, float(st.get("flight_width_mm") or sw * 0.44))
        l_dep = min(sd * 0.36, float(st.get("landing_depth_mm") or sd * 0.24))
        run_len = max(600.0, sd - l_dep)
        td1 = run_len / f1_n
        td2 = run_len / f2_n
        # Flight 1 going +Y (bottom y -> y+run_len) on left side (x=sx)
        for i in range(f1_n):
            z_top = (i + 1) * riser_h
            z_bot = max(0.0, z_top - 220.0)
            if z_top > max_h + 350.0:
                continue
            out.append(_Prism(sx, sy + i * td1, z_bot, fl_w, td1, z_top - z_bot, tread_top, tread_side, "#475569", 0.35, 1.0, "stair"))
        # Landing at rear (y = sy + run_len)
        land_z1 = min(max_h + 350.0, f1_n * riser_h)
        land_z0 = max(0.0, land_z1 - 180.0)
        if land_z1 <= max_h + 380.0:
            out.append(_Prism(sx, sy + run_len, land_z0, sw, l_dep, max(120.0, land_z1 - land_z0), tread_top, tread_side, "#475569", 0.40, 1.0, "stair"))
        # Flight 2 returning -Y on right side (x = sx + sw - fl_w)
        for j in range(f2_n):
            z_top = (f1_n + j + 1) * riser_h
            if z_top > max_h + 350.0:
                continue
            z_bot = max(0.0, z_top - 220.0)
            ty0 = sy + run_len - (j + 1) * td2
            out.append(_Prism(sx + sw - fl_w, ty0, z_bot, fl_w, td2, z_top - z_bot, tread_top, tread_side, "#475569", 0.35, 1.0, "stair"))
        # Central well slim divider curb
        mid_x = sx + fl_w
        gap_w = max(40.0, sw - 2.0 * fl_w)
        out.append(_Prism(mid_x + gap_w * 0.32, sy + 160.0, 0.0, max(28.0, gap_w * 0.36), run_len * 0.86, min(max_h, 520.0), rail_top, "#CBD5E1", "#64748B", 0.3, 0.80, "stair"))
    else:
        fl_w = min(sd * 0.46, float(st.get("flight_width_mm") or sd * 0.44))
        l_dep = min(sw * 0.36, float(st.get("landing_depth_mm") or sw * 0.24))
        run_len = max(600.0, sw - l_dep)
        td1 = run_len / f1_n
        td2 = run_len / f2_n
        for i in range(f1_n):
            z_top = (i + 1) * riser_h
            if z_top > max_h + 350.0:
                continue
            z_bot = max(0.0, z_top - 220.0)
            out.append(_Prism(sx + i * td1, sy, z_bot, td1, fl_w, z_top - z_bot, tread_top, tread_side, "#475569", 0.35, 1.0, "stair"))
        land_z1 = min(max_h + 350.0, f1_n * riser_h)
        if land_z1 <= max_h + 380.0:
            out.append(_Prism(sx + run_len, sy, max(0.0, land_z1 - 180.0), l_dep, sd, 180.0, tread_top, tread_side, "#475569", 0.40, 1.0, "stair"))
        for j in range(f2_n):
            z_top = (f1_n + j + 1) * riser_h
            if z_top > max_h + 350.0:
                continue
            z_bot = max(0.0, z_top - 220.0)
            tx0 = sx + run_len - (j + 1) * td2
            out.append(_Prism(tx0, sy + sd - fl_w, z_bot, td2, fl_w, z_top - z_bot, tread_top, tread_side, "#475569", 0.35, 1.0, "stair"))
    return out


def _local_box(cx: float, cy: float, z0: float, lx: float, ly: float, sx: float, sy: float, dz: float, rot_deg: float, top_hex: str, side_hex: str, stroke_hex: str = "#475569", lw: float = 0.35, alpha: float = 1.0, cat: str = "fixture") -> _Prism:
    rad = math.radians(rot_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    wx = cx + lx * ca - ly * sa
    wy = cy + lx * sa + ly * ca
    rot_i = int(round(rot_deg)) % 360
    dx, dy = (sy, sx) if rot_i in (90, 270) else (sx, sy)
    return _Prism(wx - 0.5 * dx, wy - 0.5 * dy, z0, dx, dy, dz, top_hex, side_hex, stroke_hex, lw, alpha, cat)


def _fixture_prisms(fx: dict[str, Any], cat_items: dict[str, Any], elev_mm: float, max_h: float, spec: dict[str, Any] | None = None) -> list[_Prism]:
    pos = fx.get("pos_mm")
    if not isinstance(pos, (list, tuple)) or len(pos) < 2:
        return []
    cx, cy = float(pos[0]), float(pos[1])
    raw_z = float(pos[2]) if len(pos) >= 3 else elev_mm
    local_z = max(0.0, raw_z - elev_mm) if raw_z >= elev_mm - 50.0 else 0.0
    if local_z >= max_h - 140.0:
        return []

    sku = str(fx.get("sku") or "")
    sku_u = sku.upper()
    rot_deg = float(fx.get("rot_deg") or 0.0)
    txt_fx = f"{sku} {fx.get('subtype', '')} {fx.get('label', '')}".lower()
    if any(tok in txt_fx for tok in ("light", "chandelier", "pendant", "lamp", "đèn")):
        return []

    def _cap(h: float) -> float:
        return max(40.0, min(max_h - local_z - 20.0, h))

    # Compound vector furniture matching `interior_studio` + `blender_interior` SKUs
    if "SOFA-LIVING" in sku_u:
        return [
            _local_box(cx, cy, local_z, 0.0, -150.0, 2680.0, 960.0, _cap(410.0), rot_deg, "#EFE7DA", "#DDD4C6"),
            _local_box(cx, cy, local_z + 410.0, 0.0, -480.0, 2640.0, 240.0, _cap(790.0) - 410.0, rot_deg, "#DDD4C6", "#C8BFA8"),
            _local_box(cx, cy, local_z, 920.0, 540.0, 880.0, 1280.0, _cap(410.0), rot_deg, "#EFE7DA", "#DDD4C6"),
            _local_box(cx, cy, local_z, -160.0, 940.0, 920.0, 560.0, _cap(360.0), rot_deg, "#EAE3D6", "#C89664"),
        ]
    if "BED-DOUBLE" in sku_u:
        return [
            _local_box(cx, cy, local_z, 0.0, 50.0, 1940.0, 2120.0, _cap(280.0), rot_deg, "#C89664", "#8F6139"),
            _local_box(cx, cy, local_z + 280.0, 0.0, 60.0, 1800.0, 2000.0, _cap(500.0) - 280.0, rot_deg, "#FAF8F5", "#E2E8F0"),
            _local_box(cx, cy, local_z + 320.0, 0.0, 680.0, 1820.0, 640.0, _cap(525.0) - 320.0, rot_deg, "#647A5C", "#4E6347"),
            _local_box(cx, cy, local_z, 0.0, -980.0, 2600.0, 100.0, _cap(1180.0), rot_deg, "#8F6139", "#7A5230"),
            _local_box(cx, cy, local_z + 500.0, -450.0, -680.0, 640.0, 340.0, _cap(620.0) - 500.0, rot_deg, "#FFFFFF", "#E2E8F0"),
            _local_box(cx, cy, local_z + 500.0, 450.0, -680.0, 640.0, 340.0, _cap(620.0) - 500.0, rot_deg, "#FFFFFF", "#E2E8F0"),
        ]
    if "TV-WALL-CONSOLE" in sku_u:
        return [
            _local_box(cx, cy, local_z + 180.0, 0.0, 0.0, 2600.0, 420.0, _cap(340.0), rot_deg, "#EAE3D6", "#C89664"),
            _local_box(cx, cy, local_z + 900.0, 0.0, -140.0, 1680.0, 40.0, _cap(1750.0) - 900.0, rot_deg, "#1E293B", "#0F172A"),
        ]
    if "KIT-HOME-CABINET" in sku_u:
        return [
            _local_box(cx, cy, local_z, 0.0, 0.0, 2800.0, 620.0, _cap(860.0), rot_deg, "#EAE3D6", "#C89664"),
            _local_box(cx, cy, local_z + 1480.0, 0.0, -120.0, 2800.0, 380.0, _cap(2250.0) - 1480.0, rot_deg, "#8F6139", "#A67346"),
        ]
    if "KIT-ISLAND" in sku_u:
        return [
            _local_box(cx, cy, local_z, 0.0, 0.0, 2240.0, 920.0, _cap(900.0), rot_deg, "#F8FAFC", "#C89664"),
            _local_box(cx, cy, local_z, -650.0, 640.0, 380.0, 360.0, _cap(660.0), rot_deg, "#DDD4C6", "#8F6139"),
            _local_box(cx, cy, local_z, 0.0, 640.0, 380.0, 360.0, _cap(660.0), rot_deg, "#DDD4C6", "#8F6139"),
            _local_box(cx, cy, local_z, 650.0, 640.0, 380.0, 360.0, _cap(660.0), rot_deg, "#DDD4C6", "#8F6139"),
        ]
    if "DINING-TABLE" in sku_u:
        tw = 2200.0 if "8SEAT" in sku_u else (1650.0 if "6SEAT" in sku_u else 1240.0)
        td = 960.0 if "8SEAT" in sku_u else (860.0 if "6SEAT" in sku_u else 780.0)
        out_d = [_local_box(cx, cy, local_z + 680.0, 0.0, 0.0, tw, td, _cap(750.0) - 680.0, rot_deg, "#C89664", "#8F6139")]
        out_d.append(_local_box(cx, cy, local_z, -tw * 0.36, 0.0, 90.0, td * 0.65, _cap(680.0), rot_deg, "#8F6139", "#7A5230"))
        out_d.append(_local_box(cx, cy, local_z, tw * 0.36, 0.0, 90.0, td * 0.65, _cap(680.0), rot_deg, "#8F6139", "#7A5230"))
        n_side = 4 if "8SEAT" in sku_u else (3 if "6SEAT" in sku_u else 2)
        for ci in range(n_side):
            ox_c = -tw * 0.32 + ci * ((tw * 0.64) / max(1, n_side - 1)) if n_side > 1 else 0.0
            for sy_s in (-(td * 0.5 + 160.0), td * 0.5 + 160.0):
                out_d.append(_local_box(cx, cy, local_z, ox_c, sy_s, 380.0, 380.0, _cap(460.0), rot_deg, "#DDD4C6", "#8F6139"))
        return out_d
    if "SAN-TOILET" in sku_u:
        return [
            _local_box(cx, cy, local_z, 0.0, -100.0, 380.0, 480.0, _cap(420.0), rot_deg, "#FFFFFF", "#E2E8F0"),
            _local_box(cx, cy, local_z, 0.0, 210.0, 380.0, 190.0, _cap(740.0), rot_deg, "#FFFFFF", "#CBD5E1"),
        ]
    if "SAN-BASIN" in sku_u:
        return [
            _local_box(cx, cy, local_z + 320.0, 0.0, 0.0, 680.0, 460.0, _cap(480.0), rot_deg, "#F8FAFC", "#C89664"),
            _local_box(cx, cy, local_z + 800.0, 0.0, 10.0, 440.0, 340.0, _cap(920.0) - 800.0, rot_deg, "#FFFFFF", "#E2E8F0"),
        ]
    if "SHOWER" in sku_u:
        from ..enclosure_solver import solve_shower_enclosure

        sol_sh = solve_shower_enclosure(fx, spec or {})
        out_sh: list[_Prism] = []
        for grp_name, top_c, side_c, stk_c, lw_p, alpha_p, cat_p in (
            ("curbs", "#E2E8F0", "#CBD5E1", "#475569", 0.35, 1.0, "curb"),
            ("glass_panels", "#BAE6FD", "#7DD3FC", "#0284C7", 0.35, 0.45, "glazing"),
            ("frame_bars", "#CBD5E1", "#64748B", "#334155", 0.32, 1.0, "hardware"),
        ):
            for part in sol_sh.get(grp_name) or []:
                if part["kind"] == "box" and part["z0"] < max_h - 40.0:
                    z1_c = min(max_h - 20.0, part["z1"])
                    if z1_c - part["z0"] >= 10.0:
                        out_sh.append(_Prism(
                            part["x0"], part["y0"], local_z + part["z0"],
                            max(12.0, part["x1"] - part["x0"]),
                            max(12.0, part["y1"] - part["y0"]),
                            z1_c - part["z0"],
                            top_c, side_c, stk_c, lw_p, alpha_p, cat_p,
                        ))
        return out_sh

    cat_it = cat_items.get(sku) or {}
    sz = fx.get("size_mm") or cat_it.get("size_mm") or [750.0, 650.0, 780.0]
    sx, sy, sz_h = float(sz[0]), float(sz[1]), float(sz[2]) if len(sz) >= 3 else 750.0
    rot = int(round(rot_deg)) % 360
    if rot in (90, 270):
        sx, sy = sy, sx
    sx = max(250.0, min(3600.0, sx))
    sy = max(250.0, min(3600.0, sy))
    if "bed" in txt_fx or "giường" in txt_fx:
        sz_h = min(sz_h, 480.0)
    elif "sofa" in txt_fx:
        sz_h = min(sz_h, 680.0)
    sz_h = max(180.0, min(max_h - local_z - 20.0, sz_h))
    if sz_h < 120.0:
        return []
    top_hex, side_hex = _fixture_style(fx)
    return [_Prism(cx - 0.5 * sx, cy - 0.5 * sy, local_z, sx, sy, sz_h, top_hex, side_hex, "#475569", 0.38, 1.0, "fixture")]


def _fixture_prism(fx: dict[str, Any], cat_items: dict[str, Any], elev_mm: float, max_h: float) -> _Prism | None:
    res = _fixture_prisms(fx, cat_items, elev_mm, max_h)
    return res[0] if res else None


def _sort_prisms_back_to_front(
    prisms: list[_Prism],
    V: tuple[float, float, float],
    R: tuple[float, float, float],
    U: tuple[float, float, float],
    z_off: float,
) -> list[_Prism]:
    """Exact AABB DAG occlusion sort with `(dot(P, V))` priority tie-breaker."""
    n = len(prisms)
    if n <= 1:
        return prisms

    vx, vy, vz = V
    u_boxes: list[tuple[float, float, float, float, float]] = []
    for p in prisms:
        z0 = p.z0 + z_off
        z1 = z0 + p.dz
        us, vs = [], []
        for x in (p.x0, p.x0 + p.dx):
            for y in (p.y0, p.y0 + p.dy):
                for z in (z0, z1):
                    u, v, _ = _proj_uvd((x, y, z), V, R, U)
                    us.append(u)
                    vs.append(v)
        cd = _proj_uvd((p.x0 + 0.5 * p.dx, p.y0 + 0.5 * p.dy, z0 + 0.5 * p.dz), V, R, U)[2]
        u_boxes.append((min(us), max(us), min(vs), max(vs), cd))

    adj: list[list[int]] = [[] for _ in range(n)]
    indeg = [0] * n
    tol = 25.0

    for i in range(n):
        a = prisms[i]
        au0, au1, av0, av1, _ = u_boxes[i]
        az0, az1 = a.z0 + z_off, a.z0 + a.dz + z_off
        for j in range(i + 1, n):
            bu0, bu1, bv0, bv1, _ = u_boxes[j]
            if au1 <= bu0 - 0.5 or bu1 <= au0 - 0.5 or av1 <= bv0 - 0.5 or bv1 <= av0 - 0.5:
                continue
            b = prisms[j]
            bz0, bz1 = b.z0 + z_off, b.z0 + b.dz + z_off

            a_behind = False
            b_behind = False
            for axis_v, a0, a1, b0, b1 in (
                (vx, a.x0, a.x0 + a.dx, b.x0, b.x0 + b.dx),
                (vy, a.y0, a.y0 + a.dy, b.y0, b.y0 + b.dy),
                (vz, az0, az1, bz0, bz1),
            ):
                if abs(axis_v) < 1e-6:
                    continue
                if axis_v > 0:
                    if a1 <= b0 + tol:
                        a_behind = True
                    if b1 <= a0 + tol:
                        b_behind = True
                else:
                    if a0 >= b1 - tol:
                        a_behind = True
                    if b0 >= a1 - tol:
                        b_behind = True

            if a_behind and not b_behind:
                adj[i].append(j)
                indeg[j] += 1
            elif b_behind and not a_behind:
                adj[j].append(i)
                indeg[i] += 1

    heap: list[tuple[float, int]] = [(u_boxes[i][4], i) for i in range(n) if indeg[i] == 0]
    heapq.heapify(heap)
    order: list[int] = []
    seen = [False] * n
    while len(order) < n:
        if not heap:
            rem = min((i for i in range(n) if not seen[i]), key=lambda k: u_boxes[k][4])
            heapq.heappush(heap, (u_boxes[rem][4], rem))
        _, u = heapq.heappop(heap)
        if seen[u]:
            continue
        seen[u] = True
        order.append(u)
        for nxt in adj[u]:
            indeg[nxt] -= 1
            if indeg[nxt] <= 0 and not seen[nxt]:
                heapq.heappush(heap, (u_boxes[nxt][4], nxt))

    return [prisms[k] for k in order]


def _draw_prism(c, p: _Prism, z_off: float, V: tuple[float, float, float], screen_fn) -> None:
    x0, y0, z0 = p.x0, p.y0, p.z0 + z_off
    x1, y1, z1 = x0 + p.dx, y0 + p.dy, z0 + p.dz
    q = {
        (0, 0, 0): screen_fn(x0, y0, z0),
        (1, 0, 0): screen_fn(x1, y0, z0),
        (1, 1, 0): screen_fn(x1, y1, z0),
        (0, 1, 0): screen_fn(x0, y1, z0),
        (0, 0, 1): screen_fn(x0, y0, z1),
        (1, 0, 1): screen_fn(x1, y0, z1),
        (1, 1, 1): screen_fn(x1, y1, z1),
        (0, 1, 1): screen_fn(x0, y1, z1),
    }

    vx, vy, vz = V
    faces: list[tuple[str, tuple[tuple[int, int, int], ...], float, str]] = []
    # Vertical visible faces first
    if vx > 1e-6:
        faces.append(("px", ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)), 0.90, p.side_base_hex))
    elif vx < -1e-6:
        faces.append(("nx", ((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0)), 0.93, p.side_base_hex))

    if vy > 1e-6:
        faces.append(("py", ((0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0)), 0.85, p.side_base_hex))
    elif vy < -1e-6:
        faces.append(("ny", ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)), 0.97, p.side_base_hex))

    # Horizontal visible top/bottom last
    if vz > 1e-6:
        faces.append(("pz", ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)), 1.00, p.top_hex))
    elif vz < -1e-6:
        faces.append(("nz", ((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0)), 0.78, p.side_base_hex))

    c.saveState()
    c.setStrokeColor(_shade_color(p.stroke_hex, 1.0, p.alpha))
    c.setLineWidth(p.lw)
    c.setLineJoin(1)
    for fkey, verts, factor, fhex in faces:
        use_hex = (p.face_overrides or {}).get(fkey) or fhex
        c.setFillColor(_shade_color(use_hex, 1.0 if fkey == "pz" else factor, p.alpha))
        path = c.beginPath()
        p_first = q[verts[0]]
        path.moveTo(p_first[0], p_first[1])
        for v_key in verts[1:]:
            pt = q[v_key]
            path.lineTo(pt[0], pt[1])
        path.close()
        c.drawPath(path, fill=1, stroke=1)
    c.restoreState()


def _roof_extras(
    spec: dict[str, Any],
    bx0: float,
    bx1: float,
    by0: float,
    by1: float,
    roof_h: float,
    rooftop_walls: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[_Prism]]:
    """Ensure clean roof perimeter parapet, central skylight bay & rooftop water tank."""
    synth_walls = list(rooftop_walls)
    extras: list[_Prism] = []
    # If roof only defines side parapets, add clean front/rear parapet curbs so roof tray reads as a finished terrace
    has_front = any(abs(0.5 * (w["start_mm"][1] + w["end_mm"][1]) - by0) < 400 and abs(w["end_mm"][0] - w["start_mm"][0]) > 1000 for w in synth_walls)
    has_rear = any(abs(0.5 * (w["start_mm"][1] + w["end_mm"][1]) - by1) < 400 and abs(w["end_mm"][0] - w["start_mm"][0]) > 1000 for w in synth_walls)
    if not has_front:
        synth_walls.append({"id": "W-ROOF-AUTO-FRONT", "start_mm": [bx0 + 100.0, by0 + 75.0], "end_mm": [bx1 - 100.0, by0 + 75.0], "thickness_mm": 150.0, "height_mm": min(650.0, roof_h)})
    if not has_rear:
        synth_walls.append({"id": "W-ROOF-AUTO-REAR", "start_mm": [bx0 + 100.0, by1 - 75.0], "end_mm": [bx1 - 100.0, by1 - 75.0], "thickness_mm": 150.0, "height_mm": min(650.0, roof_h)})

    # Skylight over central staircase void (from spec["stairs"]) or center of roof
    stairs = spec.get("stairs") or []
    if stairs and isinstance(stairs[0], dict) and len(stairs[0].get("rect_mm") or []) >= 4:
        sx, sy, sw, sd = [float(v) for v in stairs[0]["rect_mm"][:4]]
        sk_x, sk_y, sk_w, sk_d = sx, sy, max(1200.0, sw), max(1600.0, min(sd, 3600.0))
    else:
        sk_w = max(1400.0, (bx1 - bx0) * 0.36)
        sk_d = max(1800.0, (by1 - by0) * 0.22)
        sk_x = 0.5 * (bx0 + bx1) - 0.5 * sk_w
        sk_y = 0.5 * (by0 + by1) - 0.5 * sk_d

    # Curbing + blue glass skylight roof bay
    extras.append(_Prism(sk_x - 80.0, sk_y - 80.0, 0.0, sk_w + 160.0, sk_d + 160.0, 360.0, "#CBD5E1", "#E2E8F0", "#475569", 0.40, 1.0, "skylight"))
    extras.append(_Prism(sk_x, sk_y, 360.0, sk_w, sk_d, 110.0, "#7DD3FC", "#38BDF8", "#0284C7", 0.45, 0.92, "skylight"))

    # Stainless rooftop water tank (rear terrace corner)
    tx = bx0 + 450.0
    ty = by1 - 1550.0
    if tx + 1150.0 < bx1 - 250.0 and ty > by0 + 400.0:
        extras.append(_Prism(tx + 80.0, ty + 80.0, 0.0, 920.0, 920.0, 260.0, "#94A3B8", "#64748B", "#334155", 0.40, 1.0, "tank"))
        extras.append(_Prism(tx, ty, 260.0, 1080.0, 1080.0, 1050.0, "#F1F5F9", "#CBD5E1", "#1E293B", 0.45, 1.0, "tank"))
    return synth_walls, extras


def draw_architectural_axonometric(
    c,
    spec: dict[str, Any],
    bx: float,
    by: float,
    bw: float,
    bh: float,
    *,
    view_name: str = "persp_45_left",
    filter_sid: str | None = None,
    mirror_x: bool = False,
    f_reg: str | None = None,
    f_bld: str | None = None,
) -> dict[str, Any]:
    """Render an orthographic 3D architectural view inside `(bx, by, bw, bh)` without overlap or clipping."""
    site = spec.get("site") or {}
    W = float(site.get("width_mm") or 5000.0)
    D = float(site.get("depth_mm") or 15500.0)
    bx0, bx1, by0, by1 = _buildable_bounds_mm(spec, W, D)
    W_bldg = max(1000.0, bx1 - bx0)
    D_bldg = max(1000.0, by1 - by0)
    deep_lot = D >= W * 1.15

    vnm = str(view_name or "").lower()
    is_exploded = "exploded" in vnm
    is_single_iso = bool(filter_sid) or vnm.startswith("iso_3d_")
    cutaway = is_exploded or is_single_iso
    full_height = not cutaway

    if is_exploded:
        az, el = (-22.0, 22.0) if deep_lot else (-68.0, 22.0)
    elif is_single_iso:
        az, el = (-24.0, 32.0) if deep_lot else (-66.0, 32.0)
    elif mirror_x or "right" in vnm:
        az, el = (-54.0, 20.0) if deep_lot else (-45.0, 20.0)
    else:
        az, el = (-126.0, 20.0) if deep_lot else (-135.0, 20.0)

    V, R, U = _camera_basis(az, el)

    storeys = sorted(
        [s for s in (spec.get("storeys") or []) if isinstance(s, dict)],
        key=lambda s: float(s.get("elevation_mm") or 0.0),
    )
    if filter_sid:
        storeys = [s for s in storeys if str(s.get("id") or "") == str(filter_sid)]
    if not storeys:
        storeys = [{"id": "F1", "name": "Tầng 1", "elevation_mm": 0.0, "height_mm": 3400.0}]

    cat_items = load_catalog().get("items") or {}
    all_walls = [w for w in (spec.get("walls") or []) if isinstance(w, dict)]
    all_openings = [o for o in (spec.get("openings") or []) if isinstance(o, dict)]
    all_spaces = [sp for sp in (spec.get("spaces") or []) if isinstance(sp, dict)]
    all_slabs = [sl for sl in (spec.get("slabs") or []) if isinstance(sl, dict)]
    all_stairs = [st for st in (spec.get("stairs") or []) if isinstance(st, dict)]
    all_fixtures = [fx for fx in (spec.get("fixtures") or []) if isinstance(fx, dict)]

    # Decide which near perimeter walls get lowered in cutaway mode so interiors remain open
    near_side = "east" if V[0] > 0 else "west"
    near_front = V[1] < 0

    def _is_roof_st(s: dict[str, Any]) -> bool:
        return bool(s.get("is_roof")) or str(s.get("id") or "").upper().startswith("ROOF")

    def _storey_vis_h(s: dict[str, Any]) -> float:
        h_real = float(s.get("height_mm") or (900.0 if _is_roof_st(s) else 3400.0))
        if _is_roof_st(s):
            return min(1150.0, max(500.0, h_real))
        if cutaway:
            return min(1680.0, h_real)
        return h_real

    # Compute exact zero-overlap z_draw offsets for exploded view
    uz = max(0.32, abs(U[2]))
    dv_footprint = abs(U[0]) * W_bldg + abs(U[1]) * D_bldg
    gap_mm = 1100.0 if len(storeys) <= 3 else 750.0
    z_draw_map: dict[str, float] = {}
    if is_exploded:
        z_cur = 0.0
        for idx, s in enumerate(storeys):
            sid = str(s.get("id") or f"S{idx}")
            z_draw_map[sid] = z_cur
            z_cur += (dv_footprint / uz) + _storey_vis_h(s) + gap_mm
    else:
        for s in storeys:
            sid = str(s.get("id") or "")
            z_draw_map[sid] = float(s.get("elevation_mm") or 0.0)

    # Assemble per-storey geometry bundles
    storey_bundles: list[dict[str, Any]] = []
    for idx, st in enumerate(storeys):
        sid = str(st.get("id") or f"S{idx}")
        is_roof = _is_roof_st(st)
        elev_real = float(st.get("elevation_mm") or 0.0)
        z_draw = z_draw_map[sid]
        h_vis = _storey_vis_h(st)

        st_slabs = [sl for sl in all_slabs if str(sl.get("storey_id") or "") == sid]
        if not st_slabs:
            st_slabs = [{"storey_id": sid, "rect_mm": [bx0, by0, W_bldg, D_bldg]}]

        slab_prisms: list[_Prism] = []
        slab_max_z = 0.0
        for sl in st_slabs:
            rx, ry, rw, rd = [float(v) for v in (sl.get("rect_mm") or [bx0, by0, W_bldg, D_bldg])[:4]]
            slab_prisms.append(_Prism(rx, ry, -180.0, rw, rd, 180.0, "#F1F5F9" if not is_roof else "#E2E8F0", "#CBD5E1", "#475569", 0.45, 1.0, "slab"))

        st_spaces = [sp for sp in all_spaces if str(sp.get("storey_id") or "") == sid and len(sp.get("rect_mm") or []) >= 4]
        area_m2 = sum(float(sp.get("area_m2") or (float(sp["rect_mm"][2]) * float(sp["rect_mm"][3]) / 1e6)) for sp in st_spaces)
        if area_m2 < 1.0:
            area_m2 = (W_bldg * D_bldg) / 1e6

        st_walls_raw = [w for w in all_walls if str(w.get("storey_id") or "") == sid and len(w.get("start_mm") or []) >= 2 and len(w.get("end_mm") or []) >= 2]
        roof_extras_prisms: list[_Prism] = []
        if is_roof:
            st_walls_raw, roof_extras_prisms = _roof_extras(spec, bx0, bx1, by0, by1, h_vis, st_walls_raw)

        st_openings = [o for o in all_openings if str(o.get("storey_id") or "") == sid]
        ops_by_wall: dict[str, list[dict[str, Any]]] = {}
        for op in st_openings:
            wid = str(op.get("host_wall_id") or op.get("wall_id") or "")
            if wid:
                ops_by_wall.setdefault(wid, []).append(op)

        wall_prisms: list[_Prism] = []
        for w in st_walls_raw:
            wid = str(w.get("id") or "")
            sx, sy = float(w["start_mm"][0]), float(w["start_mm"][1])
            ex, ey = float(w["end_mm"][0]), float(w["end_mm"][1])
            cx_w, cy_w = 0.5 * (sx + ex), 0.5 * (sy + ey)
            horiz_w = abs(ey - sy) <= abs(ex - sx)
            raw_wh = float(w.get("height_mm") or (float(st.get("height_mm") or 3400.0)))
            wh = min(raw_wh, h_vis) if not is_roof else min(h_vis, raw_wh)

            # In cutaway mode, lower camera-facing outer perimeter wall & yard walls so interior rooms read clearly
            if cutaway and not is_roof:
                if (not horiz_w) and ((near_side == "east" and cx_w >= bx1 - 280.0) or (near_side == "west" and cx_w <= bx0 + 280.0)):
                    wh = min(wh, 880.0)
                elif horiz_w and near_front and abs(cy_w - by0) <= 280.0:
                    wh = min(wh, 980.0)
                if "YARD" in wid.upper() or cy_w > by1 + 100.0 or cy_w < by0 - 100.0:
                    wh = min(wh, 950.0)

            poche_hex = "#CBD5E1" if is_roof else "#A85524"
            wall_prisms.extend(
                _split_wall_with_openings_and_crossings(
                    w,
                    st_walls_raw,
                    ops_by_wall.get(wid, []),
                    wall_h=wh,
                    full_height=(full_height and not is_roof),
                    cutaway=cutaway,
                    poche_hex=poche_hex,
                )
            )

        stair_prisms: list[_Prism] = []
        fx_prisms: list[_Prism] = []
        if not is_roof:
            for st_obj in all_stairs:
                if str(st_obj.get("storey_id") or "") == sid:
                    stair_prisms.extend(_stair_prisms(st_obj, h_vis))
            for ie in (spec.get("interior_elements") or []):
                if not isinstance(ie, dict) or str(ie.get("storey_id") or "") != sid:
                    continue
                if ie.get("kind") == "area_rug" and len(ie.get("bbox_min_mm") or []) >= 2 and len(ie.get("bbox_max_mm") or []) >= 2:
                    rx0, ry0 = float(ie["bbox_min_mm"][0]), float(ie["bbox_min_mm"][1])
                    rx1, ry1 = float(ie["bbox_max_mm"][0]), float(ie["bbox_max_mm"][1])
                    fx_prisms.append(_Prism(rx0, ry0, 4.0, max(200.0, rx1 - rx0), max(200.0, ry1 - ry0), 16.0, "#D6C9B5", "#B8A890", "#94A3B8", 0.25, 0.95, "rug"))
            for fx in all_fixtures:
                if str(fx.get("storey_id") or "") == sid:
                    fx_prisms.extend(_fixture_prisms(fx, cat_items, elev_real, h_vis, spec=spec))

        content_prisms = _sort_prisms_back_to_front(
            wall_prisms + stair_prisms + fx_prisms + roof_extras_prisms,
            V,
            R,
            U,
            z_draw,
        )
        slab_sorted = _sort_prisms_back_to_front(slab_prisms, V, R, U, z_draw)

        storey_bundles.append({
            "sid": sid,
            "title": str(st.get("name_vi") or st.get("name") or sid),
            "elev_real": elev_real,
            "z_draw": z_draw,
            "h_vis": h_vis,
            "is_roof": is_roof,
            "area_m2": area_m2,
            "slabs": slab_sorted,
            "spaces": st_spaces,
            "prisms": content_prisms,
            "slab_max_z": slab_max_z,
        })

    # Compute exact projected bounding box across ALL vertices (never clips at frame border)
    all_u: list[float] = []
    all_v: list[float] = []
    for sb in storey_bundles:
        zd = sb["z_draw"]
        for p in sb["slabs"] + sb["prisms"]:
            for x in (p.x0, p.x0 + p.dx):
                for y in (p.y0, p.y0 + p.dy):
                    for z in (p.z0 + zd, p.z0 + p.dz + zd):
                        u, v, _ = _proj_uvd((x, y, z), V, R, U)
                        all_u.append(u)
                        all_v.append(v)
        for sp in sb["spaces"]:
            rx, ry, rw, rd = [float(x) for x in sp["rect_mm"][:4]]
            for x in (rx, rx + rw):
                for y in (ry, ry + rd):
                    u, v, _ = _proj_uvd((x, y, zd), V, R, U)
                    all_u.append(u)
                    all_v.append(v)

    if not all_u:
        all_u, all_v = [0.0, W], [0.0, D]

    u0, u1 = min(all_u), max(all_u)
    v0, v1 = min(all_v), max(all_v)
    label_band_w = 156.0 if (is_exploded and len(storey_bundles) >= 1) else 0.0
    pad_x = 24.0
    pad_y = 22.0
    avail_w = max(80.0, bw - label_band_w - 2.0 * pad_x)
    avail_h = max(80.0, bh - 2.0 * pad_y)
    sc = min(avail_w / max(500.0, u1 - u0), avail_h / max(500.0, v1 - v0))
    cx_box = bx + pad_x + 0.5 * avail_w
    cy_box = by + 0.5 * bh
    cu, cv = 0.5 * (u0 + u1), 0.5 * (v0 + v1)

    def _screen(x: float, y: float, z: float) -> tuple[float, float]:
        u, v, _ = _proj_uvd((x, y, z), V, R, U)
        return cx_box + (u - cu) * sc, cy_box + (v - cv) * sc

    c.saveState()
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.setLineWidth(0.7)
    c.rect(bx, by, bw, bh, fill=1, stroke=1)
    clip_p = c.beginPath()
    clip_p.rect(bx + 1.5, by + 1.5, bw - 3.0, bh - 3.0)
    c.clipPath(clip_p, stroke=0, fill=0)

    # Render strictly storey-by-storey from bottom to top
    callout_anchors: list[tuple[dict[str, Any], tuple[float, float]]] = []
    for idx, sb in enumerate(storey_bundles):
        zd = sb["z_draw"]
        # 1. Vertical dashed exploded-alignment guides from lower storey corners to current storey
        if is_exploded and idx > 0:
            prev_zd = storey_bundles[idx - 1]["z_draw"] + storey_bundles[idx - 1]["h_vis"] * 0.45
            c.saveState()
            c.setStrokeColor(colors.HexColor("#94A3B8"))
            c.setLineWidth(0.55)
            c.setDash(3, 2)
            for gx, gy in ((bx0, by0), (bx1, by0), (bx1, by1), (bx0, by1)):
                p_lo = _screen(gx, gy, prev_zd)
                p_hi = _screen(gx, gy, zd - 180.0)
                c.line(p_lo[0], p_lo[1], p_hi[0], p_hi[1])
            c.setDash()
            c.restoreState()

        # 2. Slab base
        for sl_p in sb["slabs"]:
            _draw_prism(c, sl_p, zd, V, _screen)

        # 3. Functional room floor pastel fills on top of slab (before walls/furniture)
        if not sb["is_roof"] and sb["spaces"]:
            c.saveState()
            for sp in sb["spaces"]:
                rx, ry, rw, rd = [float(v) for v in sp["rect_mm"][:4]]
                pts2 = [_screen(rx, ry, zd + 4.0), _screen(rx + rw, ry, zd + 4.0), _screen(rx + rw, ry + rd, zd + 4.0), _screen(rx, ry + rd, zd + 4.0)]
                c.setFillColor(colors.HexColor(_room_pastel_hex(str(sp.get("kind") or ""))))
                c.setStrokeColor(colors.HexColor("#CBD5E1"))
                c.setLineWidth(0.30)
                rp = c.beginPath()
                rp.moveTo(*pts2[0])
                for pt in pts2[1:]:
                    rp.lineTo(*pt)
                rp.close()
                c.drawPath(rp, fill=1, stroke=1)
            c.restoreState()

        # 4. Sorted 3D walls, openings, stairs, fixtures & rooftop accents
        for p in sb["prisms"]:
            _draw_prism(c, p, zd, V, _screen)

        # 4B. Sloped pitched roof (4-slope hip) when palette/facade_elements specifies pitched/hip/gable tile roof
        if sb["is_roof"]:
            pal = spec.get("palette") or {}
            r_style = str(pal.get("roof_style") or "flat_parapet").lower()
            has_pf = any(isinstance(fe, dict) and fe.get("kind") == "pitched_roof" for fe in (spec.get("facade_elements") or []))
            if has_pf or r_style in ("pitched_tile", "hip_japanese", "gable_thai"):
                roof_hex = str(pal.get("roof_hex") or "#9A3412")
                ov = 420.0
                rx0, rx1, ry0, ry1 = bx0 - ov, bx1 + ov, by0 - ov, by1 + ov
                z_eave = zd + 80.0
                ridge_h = min(2600.0, max(1250.0, (bx1 - bx0) * (0.28 if "thai" in r_style else 0.22)))
                inset_y = min(1400.0, (ry1 - ry0) * 0.22)
                cx_r = 0.5 * (rx0 + rx1)
                p_fl = _screen(rx0, ry0, z_eave)
                p_fr = _screen(rx1, ry0, z_eave)
                p_br = _screen(rx1, ry1, z_eave)
                p_bl = _screen(rx0, ry1, z_eave)
                p_rf = _screen(cx_r, ry0 + inset_y, z_eave + ridge_h)
                p_rb = _screen(cx_r, ry1 - inset_y, z_eave + ridge_h)
                roof_faces = [
                    ((p_fl, p_fr, p_rf), 1.00),
                    ((p_fr, p_br, p_rb, p_rf), 0.86),
                    ((p_br, p_bl, p_rb), 0.78),
                    ((p_bl, p_fl, p_rf, p_rb), 0.94),
                ]
                c.saveState()
                c.setStrokeColor(colors.HexColor("#451A03"))
                c.setLineWidth(0.55)
                c.setLineJoin(1)
                for pts_f, fac in roof_faces:
                    c.setFillColor(_shade_color(roof_hex, fac, 0.96))
                    rf_path = c.beginPath()
                    rf_path.moveTo(*pts_f[0])
                    for pt_f in pts_f[1:]:
                        rf_path.lineTo(*pt_f)
                    rf_path.close()
                    c.drawPath(rf_path, fill=1, stroke=1)
                c.restoreState()

        # Rightmost corner anchor on this storey slab for callout leader
        corners_right = [_screen(cx, cy, zd + 80.0) for cx in (bx0, bx1) for cy in (by0, by1)]
        anchor = max(corners_right, key=lambda pt: pt[0])
        callout_anchors.append((sb, anchor))

    # Draw non-overlapping right-side Storey Callout Pills on exploded views
    if is_exploded and f_reg and f_bld and callout_anchors:
        pill_x = bx + bw - label_band_w + 6.0
        pill_w = label_band_w - 14.0
        pill_h = 24.0
        ys = [max(by + 16.0, min(by + bh - pill_h - 6.0, anc[1] - 0.5 * pill_h)) for _, anc in callout_anchors]
        for k in range(1, len(ys)):
            if ys[k] < ys[k - 1] + pill_h + 6.0:
                ys[k] = ys[k - 1] + pill_h + 6.0
        if ys and ys[-1] > by + bh - pill_h - 6.0:
            shift = ys[-1] - (by + bh - pill_h - 6.0)
            ys = [y - shift for y in ys]

        for (sb, anc), py in zip(callout_anchors, ys):
            py_mid = py + 0.5 * pill_h
            # Leader line with anchor dot
            c.saveState()
            c.setStrokeColor(colors.HexColor("#1E3A8A" if not sb["is_roof"] else "#475569"))
            c.setLineWidth(0.70)
            c.line(anc[0], anc[1], pill_x - 8.0, py_mid)
            c.line(pill_x - 8.0, py_mid, pill_x, py_mid)
            c.setFillColor(colors.HexColor("#1E3A8A" if not sb["is_roof"] else "#475569"))
            c.circle(anc[0], anc[1], 1.8, fill=1, stroke=0)

            # Pill box
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.setStrokeColor(colors.HexColor("#1E3A8A" if not sb["is_roof"] else "#64748B"))
            c.setLineWidth(0.65)
            c.roundRect(pill_x, py, pill_w, pill_h, 2.5, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bld, 5.8)
            elev_m = float(sb["elev_real"]) / 1000.0
            lbl1 = f"{sb['title']} ({sb['sid']})"
            while len(lbl1) > 6 and pdfmetrics.stringWidth(lbl1, f_bld, 5.8) > pill_w - 8.0:
                lbl1 = lbl1[:-2] + "…"
            c.drawString(pill_x + 4.5, py + 13.5, lbl1)
            c.setFillColor(colors.HexColor("#334155"))
            c.setFont(f_reg, 5.2)
            lbl2 = f"Cốt {elev_m:+.2f}m" if sb["is_roof"] else f"Cốt {elev_m:+.2f}m · {sb['area_m2']:.1f} m²"
            c.drawString(pill_x + 4.5, py + 4.5, lbl2)
            c.restoreState()

    c.restoreState()
    return {
        "ok": True,
        "view_name": view_name,
        "storeys": [sb["sid"] for sb in storey_bundles],
        "z_draws": [sb["z_draw"] for sb in storey_bundles],
        "azimuth_deg": az,
        "elevation_deg": el,
        "prism_count": sum(len(sb["prisms"]) for sb in storey_bundles),
    }


__all__ = ["draw_architectural_axonometric"]
