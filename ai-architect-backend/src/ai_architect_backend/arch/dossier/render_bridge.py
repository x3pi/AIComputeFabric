"""3D Render Bridge (`dossier_renders/<sha256>/`) with mandatory crisp Python vector fallback."""
from __future__ import annotations

import hashlib
import json
import os
from typing import Any

from reportlab.lib import colors
from reportlab.pdfbase import pdfmetrics

from .arch_iso3d import (
    _Prism,
    _camera_basis,
    _draw_prism,
    _local_box,
    _proj_uvd,
    _sort_prisms_back_to_front,
    _stair_prisms,
)


def spec_render_hash(spec: dict[str, Any]) -> str:
    """Stable short SHA-256 of architectural/interior/structural geometry for render cache lookup."""
    payload = {
        "site": spec.get("site") or {},
        "storeys": spec.get("storeys") or [],
        "spaces": spec.get("spaces") or [],
        "walls": spec.get("walls") or [],
        "openings": spec.get("openings") or [],
        "fixtures": spec.get("fixtures") or [],
        "stairs": spec.get("stairs") or [],
        "exterior": spec.get("exterior") or {},
        "palette": spec.get("palette") or {},
        "facade_elements": spec.get("facade_elements") or [],
        "railings": spec.get("railings") or [],
        "interior_elements": spec.get("interior_elements") or [],
        "interior_studio": spec.get("interior_studio") or {},
        "interior_cameras": spec.get("interior_cameras") or [],
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:12]


def _sovereign_fallback_candidates(view_name: str, rev_dir: str, spec: dict[str, Any] | None = None) -> list[str]:
    rdir = os.path.join(rev_dir, "sovereign_studio", "renders")
    aa_dir = os.path.join(rev_dir, "ai_architect")
    if view_name.startswith("interior_cam_"):
        idx_s = view_name.replace("interior_cam_", "")
        cands: list[str] = []
        if idx_s.isdigit():
            idx = int(idx_s)
            icams = (spec or {}).get("interior_cameras") or []
            if 0 <= idx < len(icams) and isinstance(icams[idx], dict) and icams[idx].get("id"):
                cands.append(os.path.join(aa_dir, str(icams[idx]["id"])))
            if idx == 0:
                cands.extend([
                    os.path.join(aa_dir, "05_interior_living_room.png"),
                    os.path.join(aa_dir, "05_interior_rerender.png"),
                    os.path.join(rdir, "07_interior_hero.png"),
                ])
            elif idx == 1:
                cands.extend([
                    os.path.join(aa_dir, "06_interior_master_elderly_suite.png"),
                    os.path.join(aa_dir, "06_interior_rerender.png"),
                ])
        return cands
    if view_name in ("persp_45_left", "persp_hero"):
        return [
            os.path.join(rdir, "final_02_angle_34_192spp.png"),
            os.path.join(rdir, "02_angle_34_hero.png"),
            os.path.join(rdir, "01_hero_front.png"),
        ]
    if view_name == "persp_45_right":
        return [
            os.path.join(rdir, "03_aerial_axon.png"),
            os.path.join(rdir, "final_01_hero_front_192spp.png"),
            os.path.join(rdir, "01_hero_front.png"),
        ]
    if view_name.startswith("plan_color_"):
        sid = view_name.replace("plan_color_", "")
        return [
            os.path.join(rdir, f"09_plan_ortho_{sid}.png"),
            os.path.join(rdir, "09_plan_ortho_topdown.png"),
        ]
    if view_name.startswith("iso_3d_"):
        return [os.path.join(rdir, "08_floorplan_cutaway.png")]
    return []


def ensure_project_3d_renders(
    spec: dict[str, Any],
    rev_dir: str | None,
    *,
    allow_blender: bool | None = None,
    force: bool = False,
) -> dict[str, str]:
    """Trigger cached real 3D Blender OPTIX batch rendering unless DOSSIER_FAST_VECTOR_3D=1."""
    if not rev_dir or allow_blender is False:
        return {}
    if os.environ.get("DOSSIER_FAST_VECTOR_3D", "0") == "1":
        return {}
    from .blender_dossier_views import ensure_dossier_3d_renders

    return ensure_dossier_3d_renders(spec, rev_dir, force=force)


def get_or_render_view(
    spec: dict[str, Any],
    view_name: str,
    rev_dir: str | None = None,
    *,
    allow_blender: bool | None = None,
) -> dict[str, Any]:
    """Return cached PNG path if present, else clean vector fallback (`DOSSIER_FAST_VECTOR_3D=1` safe)."""
    h = spec_render_hash(spec)
    fast_vec = os.environ.get("DOSSIER_FAST_VECTOR_3D", "0") == "1"
    if allow_blender is False:
        fast_vec = True

    if rev_dir:
        cached = os.path.join(rev_dir, "dossier_renders", h, f"{view_name}.png")
        if os.path.isfile(cached) and os.path.getsize(cached) > 512:
            return {"mode": "png", "png_path": cached, "view_name": view_name, "cache_hash": h}
        if not fast_vec:
            for cand in _sovereign_fallback_candidates(view_name, rev_dir, spec=spec):
                if os.path.isfile(cand) and os.path.getsize(cand) > 512:
                    return {"mode": "png", "png_path": cand, "view_name": view_name, "cache_hash": h}

    return {"mode": "vector", "png_path": None, "view_name": view_name, "cache_hash": h}


def _clamp_prism_to_room(p: _Prism, x_lo: float, x_hi: float, y_lo: float, y_hi: float) -> _Prism | None:
    nx0 = max(x_lo, p.x0)
    ny0 = max(y_lo, p.y0)
    nx1 = min(x_hi, p.x0 + p.dx)
    ny1 = min(y_hi, p.y0 + p.dy)
    if nx1 - nx0 < 8.0 or ny1 - ny0 < 8.0 or p.dz < 6.0:
        return None
    return _Prism(
        nx0, ny0, p.z0, nx1 - nx0, ny1 - ny0, p.dz,
        p.top_hex, p.side_base_hex, p.stroke_hex, p.lw, p.alpha, p.category, p.face_overrides,
    )


def _draw_wc_cutaway_vector(c, spec: dict[str, Any], wc_space: dict[str, Any] | None, bx: float, by: float, bw: float, bh: float) -> None:
    rect = (wc_space or {}).get("rect_mm") or [0.0, 0.0, 2200.0, 2600.0]
    x0, y0, w, d = [float(v) for v in rect[:4]]
    sid = str((wc_space or {}).get("storey_id") or "F1")
    st_obj = next((s for s in (spec.get("storeys") or []) if str(s.get("id") or "") == sid), None)
    elev_mm = float((st_obj or {}).get("elevation_mm") or 0.0)
    h_wall = 2400.0
    thk = 110.0

    # Right-handed camera from SE-Top (+X, -Y, +Z) matching Blender's wc_3d camera.
    V, R, U = _camera_basis(az_deg=-42.0, el_deg=30.0)

    # Disjoint structural shell prisms: East (+X) and South (-Y) walls open toward camera.
    struct_prisms: list[_Prism] = [
        _Prism(x0 - thk, y0, -90.0, w + thk, d + thk, 90.0, "#CBD5E1", "#94A3B8", "#334155", 0.50, 1.0, "slab"),
        _Prism(x0, y0, 0.0, w, d, 12.0, "#F1F5F9", "#CBD5E1", "#64748B", 0.35, 1.0, "floor"),
        _Prism(x0 - thk, y0, 0.0, thk, d, h_wall, "#475569", "#F8FAFC", "#334155", 0.55, 1.0, "wall"),
        _Prism(x0 - thk, y0 + d, 0.0, w + thk, thk, h_wall, "#475569", "#F1F5F9", "#334155", 0.55, 1.0, "wall"),
    ]

    # Recognizable multi-part compound sanitary fixtures strictly clamped inside room interior.
    fx_prisms: list[_Prism] = []
    rx_lo, rx_hi = x0 + 8.0, x0 + w - 8.0
    ry_lo, ry_hi = y0 + 8.0, y0 + d - 8.0
    for fx in spec.get("fixtures") or []:
        if str(fx.get("storey_id") or "") != sid:
            continue
        pm = fx.get("pos_mm") or [0.0, 0.0]
        px, py = float(pm[0]), float(pm[1])
        if not (x0 - 150.0 <= px <= x0 + w + 150.0 and y0 - 150.0 <= py <= y0 + d + 150.0):
            continue
        raw_z = float(pm[2]) if len(pm) >= 3 else elev_mm
        lz = max(12.0, (raw_z - elev_mm) if raw_z >= elev_mm - 50.0 else 12.0)
        rot_deg = float(fx.get("rot_deg") or 0.0)
        sku = str(fx.get("sku") or "").upper()
        parts: list[_Prism] = []

        if "TOILET" in sku:
            # Match cad_symbols_2d.py: rot=0 -> cistern tank at +Y (back wall), bowl facing -Y
            parts = [
                _local_box(px, py, lz, 0.0, -90.0, 260.0, 360.0, 180.0, rot_deg, "#F8FAFC", "#E2E8F0", "#334155", 0.42),
                _local_box(px, py, lz + 180.0, 0.0, -90.0, 380.0, 480.0, 240.0, rot_deg, "#FFFFFF", "#E2E8F0", "#334155", 0.45),
                _local_box(px, py, lz + 420.0, 0.0, -80.0, 365.0, 430.0, 22.0, rot_deg, "#F8FAFC", "#CBD5E1", "#475569", 0.36),
                _local_box(px, py, lz + 420.0, 0.0, 210.0, 380.0, 180.0, 360.0, rot_deg, "#FFFFFF", "#E2E8F0", "#334155", 0.45),
                _local_box(px, py, lz + 780.0, 0.0, 210.0, 90.0, 40.0, 14.0, rot_deg, "#E2E8F0", "#94A3B8", "#475569", 0.30),
            ]
        elif "BASIN" in sku or "LAVABO" in sku:
            # Snap mirror & faucet cleanly to nearest back wall (West -X or North +Y) so it never floats
            d_west = abs(px - x0)
            d_north = abs((y0 + d) - py)
            if d_west < d_north and d_west < 850.0:
                m_rot = -90.0
                parts = [
                    _local_box(px, py, lz + 380.0, 0.0, 0.0, 440.0, 600.0, 400.0, 0.0, "#D8B998", "#C89664", "#78350F", 0.45),
                    _local_box(px, py, lz + 780.0, 0.0, 0.0, 460.0, 620.0, 28.0, 0.0, "#F8FAFC", "#CBD5E1", "#475569", 0.40),
                    _local_box(px, py, lz + 808.0, 30.0, 0.0, 340.0, 420.0, 120.0, 0.0, "#FFFFFF", "#E2E8F0", "#334155", 0.44),
                    _local_box(px, py, lz + 808.0, -165.0, 0.0, 36.0, 36.0, 150.0, 0.0, "#E2E8F0", "#94A3B8", "#334155", 0.32),
                    _Prism(x0 + 8.0, py - 280.0, lz + 1160.0, 24.0, 560.0, 660.0, "#E0F2FE", "#BAE6FD", "#64748B", 0.45, 0.85, "mirror"),
                ]
            else:
                parts = [
                    _local_box(px, py, lz + 380.0, 0.0, 0.0, 600.0, 440.0, 400.0, rot_deg, "#D8B998", "#C89664", "#78350F", 0.45),
                    _local_box(px, py, lz + 780.0, 0.0, 0.0, 620.0, 460.0, 28.0, rot_deg, "#F8FAFC", "#CBD5E1", "#475569", 0.40),
                    _local_box(px, py, lz + 808.0, 0.0, -30.0, 420.0, 340.0, 120.0, rot_deg, "#FFFFFF", "#E2E8F0", "#334155", 0.44),
                    _local_box(px, py, lz + 808.0, 0.0, 165.0, 36.0, 36.0, 150.0, rot_deg, "#E2E8F0", "#94A3B8", "#334155", 0.32),
                    _local_box(px, py, lz + 1160.0, 0.0, 205.0, 560.0, 24.0, 660.0, rot_deg, "#E0F2FE", "#BAE6FD", "#64748B", 0.45, 0.85, "mirror"),
                ]
        elif "SHOWER" in sku:
            from ..enclosure_solver import solve_shower_enclosure

            sol = solve_shower_enclosure(fx, spec, wc_space)
            parts = []
            for grp_name, top_c, side_c, stk_c, lw_p, alpha_p, cat_p in (
                ("curbs", "#E2E8F0", "#CBD5E1", "#475569", 0.36, 1.0, "curb"),
                ("glass_panels", "#BAE6FD", "#BAE6FD", "#0284C7", 0.42, 0.30, "glazing"),
                ("frame_bars", "#CBD5E1", "#64748B", "#334155", 0.34, 1.0, "hardware"),
                ("hardware", "#CBD5E1", "#64748B", "#334155", 0.30, 1.0, "hardware"),
                ("plumbing", "#E2E8F0", "#94A3B8", "#334155", 0.34, 1.0, "plumbing"),
            ):
                for part in sol.get(grp_name) or []:
                    if part["kind"] == "box":
                        parts.append(_Prism(
                            part["x0"], part["y0"], lz + part["z0"],
                            max(8.0, part["x1"] - part["x0"]),
                            max(8.0, part["y1"] - part["y0"]),
                            max(8.0, part["z1"] - part["z0"]),
                            top_c, side_c, stk_c, lw_p, alpha_p, cat_p,
                        ))
                    else:
                        r_p = max(12.0, part["r"])
                        parts.append(_Prism(
                            part["cx"] - r_p, part["cy"] - r_p, lz + part["z0"],
                            2.0 * r_p, 2.0 * r_p, max(10.0, part["z1"] - part["z0"]),
                            top_c, side_c, stk_c, lw_p, alpha_p, cat_p,
                        ))

        for p_raw in parts:
            pc = _clamp_prism_to_room(p_raw, rx_lo, rx_hi, ry_lo, ry_hi)
            if pc is not None:
                fx_prisms.append(pc)

    all_prisms = struct_prisms + fx_prisms
    us, vs = [], []
    for p in all_prisms:
        for px_c in (p.x0, p.x0 + p.dx):
            for py_c in (p.y0, p.y0 + p.dy):
                for pz_c in (p.z0, p.z0 + p.dz):
                    u_c, v_c, _ = _proj_uvd((px_c, py_c, pz_c), V, R, U)
                    us.append(u_c)
                    vs.append(v_c)
    u0, u1 = min(us), max(us)
    v0, v1 = min(vs), max(vs)
    sc = min((bw - 32.0) / max(800.0, u1 - u0), (bh - 32.0) / max(800.0, v1 - v0))
    cx_b, cy_b = bx + bw * 0.5, by + bh * 0.5
    cu, cv = 0.5 * (u0 + u1), 0.5 * (v0 + v1)

    def _screen(x: float, y: float, z: float) -> tuple[float, float]:
        u_s, v_s, _ = _proj_uvd((x, y, z), V, R, U)
        return cx_b + (u_s - cu) * sc, cy_b + (v_s - cv) * sc

    # 1. Structural shell sorted strictly back-to-front
    for p in _sort_prisms_back_to_front(struct_prisms, V, R, U, 0.0):
        _draw_prism(c, p, 0.0, V, _screen)

    # 2. Subtle 300x600 floor tile grout lines & 300mm horizontal wall tile courses on back inner faces
    c.saveState()
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.setLineWidth(0.30)
    gx = x0 + 300.0
    while gx < x0 + w - 10.0:
        pa, pb = _screen(gx, y0, 12.5), _screen(gx, y0 + d, 12.5)
        c.line(pa[0], pa[1], pb[0], pb[1])
        gx += 300.0
    gy = y0 + 600.0
    while gy < y0 + d - 10.0:
        pa, pb = _screen(x0, gy, 12.5), _screen(x0 + w, gy, 12.5)
        c.line(pa[0], pa[1], pb[0], pb[1])
        gy += 600.0
    gz = 300.0
    while gz < h_wall - 10.0:
        pa, pb = _screen(x0 + 0.5, y0, gz), _screen(x0 + 0.5, y0 + d, gz)
        c.line(pa[0], pa[1], pb[0], pb[1])
        pc_pt, pd_pt = _screen(x0, y0 + d - 0.5, gz), _screen(x0 + w, y0 + d - 0.5, gz)
        c.line(pc_pt[0], pc_pt[1], pd_pt[0], pd_pt[1])
        gz += 300.0
    c.restoreState()

    # 3. Depth-sorted compound fixtures (opaque items & translucent shower glass in true occlusion order)
    for p in _sort_prisms_back_to_front(fx_prisms, V, R, U, 0.0):
        _draw_prism(c, p, 0.0, V, _screen)


def _draw_stair_cutaway_vector(c, stair_it: dict[str, Any] | None, bx: float, by: float, bw: float, bh: float, mirror_x: bool = False) -> None:
    st_src = dict(stair_it or {})
    rect = st_src.get("rect_mm") or [0.0, 0.0, 2400.0, 3800.0]
    x0, y0, w, d = [float(v) for v in rect[:4]]
    st_src["rect_mm"] = [x0, y0, w, d]
    h_tot = float(st_src.get("total_rise_mm") or 3400.0)
    thk = 110.0

    V, R, U = _camera_basis(az_deg=-138.0 if mirror_x else -42.0, el_deg=28.0)

    wall_h_st = h_tot + 200.0
    prisms: list[_Prism] = [
        _Prism(x0 - thk, y0, -90.0, w + 2.0 * thk, d + thk, 90.0, "#CBD5E1", "#94A3B8", "#334155", 0.50, 1.0, "slab"),
        _Prism(x0 - thk, y0 + d, 0.0, w + 2.0 * thk, thk, wall_h_st, "#475569", "#F1F5F9", "#334155", 0.50, 1.0, "wall"),
    ]
    if mirror_x:
        prisms.append(_Prism(x0 + w, y0, 0.0, thk, d, wall_h_st, "#475569", "#F8FAFC", "#334155", 0.50, 1.0, "wall"))
    else:
        prisms.append(_Prism(x0 - thk, y0, 0.0, thk, d, wall_h_st, "#475569", "#F8FAFC", "#334155", 0.50, 1.0, "wall"))

    step_prisms = _stair_prisms(st_src, h_tot)
    prisms.extend(step_prisms)

    # Subtle steel handrail posts along inner stair edge + continuous top rail segments
    rail_tops: list[tuple[float, float, float]] = []
    for p_st in step_prisms[::3]:
        if p_st.dx >= 150.0 and p_st.dy >= 150.0:
            px_r = p_st.x0 + p_st.dx * 0.5
            py_r = p_st.y0 + p_st.dy * 0.5
            pz_r = p_st.z0 + p_st.dz + 760.0
            rail_tops.append((px_r, py_r, pz_r))
            prisms.append(_Prism(px_r - 16.0, py_r - 16.0, p_st.z0 + p_st.dz, 32.0, 32.0, 760.0, "#94A3B8", "#64748B", "#334155", 0.30, 0.92, "railing"))

    us, vs = [], []
    for p in prisms:
        for px_c in (p.x0, p.x0 + p.dx):
            for py_c in (p.y0, p.y0 + p.dy):
                for pz_c in (p.z0, p.z0 + p.dz):
                    u_c, v_c, _ = _proj_uvd((px_c, py_c, pz_c), V, R, U)
                    us.append(u_c)
                    vs.append(v_c)
    u0, u1 = min(us), max(us)
    v0, v1 = min(vs), max(vs)
    sc = min((bw - 28.0) / max(800.0, u1 - u0), (bh - 28.0) / max(800.0, v1 - v0))
    cx_b, cy_b = bx + bw * 0.5, by + bh * 0.5
    cu, cv = 0.5 * (u0 + u1), 0.5 * (v0 + v1)

    def _screen(x: float, y: float, z: float) -> tuple[float, float]:
        u_s, v_s, _ = _proj_uvd((x, y, z), V, R, U)
        return cx_b + (u_s - cu) * sc, cy_b + (v_s - cv) * sc

    for p in _sort_prisms_back_to_front(prisms, V, R, U, 0.0):
        _draw_prism(c, p, 0.0, V, _screen)
    # Connect consecutive handrail post tops within the same flight
    if len(rail_tops) >= 2:
        c.saveState()
        c.setStrokeColor(colors.HexColor("#78350F"))
        c.setLineWidth(1.35)
        c.setLineCap(1)
        for a_pt, b_pt in zip(rail_tops[:-1], rail_tops[1:]):
            if abs(a_pt[2] - b_pt[2]) < 900.0 and (abs(a_pt[0] - b_pt[0]) < 1500.0 and abs(a_pt[1] - b_pt[1]) < 1500.0):
                qa, qb = _screen(*a_pt), _screen(*b_pt)
                c.line(qa[0], qa[1], qb[0], qb[1])
        c.restoreState()


def _fit_image_rect(ix: float, iy: float, iw: float, ih: float, w_px: float, h_px: float) -> tuple[float, float, float, float]:
    """Match ReportLab drawImage(..., preserveAspectRatio=True, anchor='c') exact rectangle."""
    if w_px <= 0 or h_px <= 0 or iw <= 0 or ih <= 0:
        return ix, iy, iw, ih
    sc = min(iw / float(w_px), ih / float(h_px))
    rw = float(w_px) * sc
    rh = float(h_px) * sc
    return ix + 0.5 * (iw - rw), iy + 0.5 * (ih - rh), rw, rh


def draw_3d_meta_overlay(
    c,
    png_path: str,
    ix: float,
    iy: float,
    iw: float,
    ih: float,
    f_reg: str,
    f_bld: str,
    *,
    compact: bool = False,
) -> None:
    """Render exact 0.0px Blender-projected vector dimensions (mm), room badges, & MEP pipe callouts."""
    if not png_path or not png_path.lower().endswith(".png"):
        return
    meta_path = png_path[:-4] + ".meta.json"
    if not os.path.isfile(meta_path):
        return
    try:
        with open(meta_path, "r", encoding="utf-8") as mf:
            meta = json.load(mf)
    except Exception:
        return
    if not isinstance(meta, dict):
        return

    rx0, ry0, rw, rh = _fit_image_rect(
        ix, iy, iw, ih,
        float(meta.get("width_px") or 1000.0),
        float(meta.get("height_px") or 1000.0),
    )

    def _uv(u: float, v: float) -> tuple[float, float]:
        return rx0 + float(u) * rw, ry0 + float(v) * rh

    kind = str(meta.get("kind") or "")
    c.saveState()

    if kind == "exploded_storeys":
        st_items = [s for s in (meta.get("storeys") or []) if isinstance(s, dict)]
        if st_items:
            pill_w = min(168.0, max(124.0, iw * 0.22))
            pill_h = 26.0
            pill_x = ix + iw - pill_w - 8.0
            anchors = []
            for st in st_items:
                ax, ay = _uv(float(st.get("u", 0.65)), float(st.get("v", 0.5)))
                ax = max(ix + 12.0, min(pill_x - 10.0, ax))
                ay = max(iy + 12.0, min(iy + ih - 12.0, ay))
                anchors.append((st, ax, ay))
            anchors.sort(key=lambda t: t[2])
            ys = [max(iy + 10.0, min(iy + ih - pill_h - 10.0, a[2] - 0.5 * pill_h)) for a in anchors]
            for k in range(1, len(ys)):
                if ys[k] < ys[k - 1] + pill_h + 7.0:
                    ys[k] = ys[k - 1] + pill_h + 7.0
            if ys and ys[-1] > iy + ih - pill_h - 10.0:
                shift = ys[-1] - (iy + ih - pill_h - 10.0)
                ys = [y - shift for y in ys]
            for k in range(len(ys) - 2, -1, -1):
                if ys[k] > ys[k + 1] - (pill_h + 7.0):
                    ys[k] = ys[k + 1] - (pill_h + 7.0)
            for (st, ax, ay), py in zip(anchors, ys):
                py = max(iy + 6.0, min(iy + ih - pill_h - 6.0, py))
                py_mid = py + 0.5 * pill_h
                is_r = bool(st.get("is_roof"))
                accent = "#475569" if is_r else "#1E3A8A"
                c.setStrokeColor(colors.HexColor(accent))
                c.setLineWidth(0.75)
                c.line(ax, ay, pill_x - 9.0, py_mid)
                c.line(pill_x - 9.0, py_mid, pill_x, py_mid)
                c.setFillColor(colors.HexColor(accent))
                c.circle(ax, ay, 2.0, fill=1, stroke=0)

                c.setFillColor(colors.Color(0.973, 0.980, 0.988, alpha=0.96))
                c.setStrokeColor(colors.HexColor(accent))
                c.setLineWidth(0.7)
                c.roundRect(pill_x, py, pill_w, pill_h, 2.5, fill=1, stroke=1)
                c.setFillColor(colors.HexColor("#0F172A"))
                c.setFont(f_bld, 5.9)
                lbl1 = f"{st.get('title') or st.get('sid')} ({st.get('sid')})"
                while len(lbl1) > 6 and pdfmetrics.stringWidth(lbl1, f_bld, 5.9) > pill_w - 9.0:
                    lbl1 = lbl1[:-2] + "…"
                c.drawString(pill_x + 4.5, py + 14.8, lbl1)
                c.setFillColor(colors.HexColor("#334155"))
                c.setFont(f_reg, 5.2)
                elev_m = float(st.get("elev_m") or 0.0)
                area_m2 = float(st.get("area_m2") or 0.0)
                lbl2 = f"Cốt {elev_m:+.2f}m" if is_r else f"Cốt {elev_m:+.2f}m · {area_m2:.1f} m²"
                c.drawString(pill_x + 4.5, py + 4.8, lbl2)

    elif kind == "plan_color":
        fp_uv = meta.get("footprint_uv") or [0.1, 0.1, 0.9, 0.9]
        x0, y0 = _uv(fp_uv[0], fp_uv[1])
        x1, y1 = _uv(fp_uv[2], fp_uv[3])
        x_ticks = meta.get("x_ticks") or []
        y_ticks = meta.get("y_ticks") or []

        # Bottom 2-tier X dimension chain (mm)
        yt1 = max(iy + 21.0, y0 - 12.0)
        yt2 = max(iy + 8.0, y0 - 25.0)
        c.setStrokeColor(colors.HexColor("#475569"))
        c.setFillColor(colors.HexColor("#0F172A"))
        if len(x_ticks) >= 2:
            c.setLineWidth(0.45)
            c.line(x0, yt1, x1, yt1)
            for t in x_ticks:
                tx, _ = _uv(t["u"], fp_uv[1])
                c.line(tx, min(y0 - 2.0, yt1 + 6.0), tx, yt1 - 3.0)
                c.line(tx - 2.0, yt1 - 2.0, tx + 2.0, yt1 + 2.0)
            c.setFont(f_reg, 4.7)
            for k in range(len(x_ticks) - 1):
                xa, _ = _uv(x_ticks[k]["u"], fp_uv[1])
                xb, _ = _uv(x_ticks[k + 1]["u"], fp_uv[1])
                dmm = int(round(x_ticks[k + 1]["mm"] - x_ticks[k]["mm"]))
                if xb - xa >= 15.0 and dmm > 0:
                    c.drawCentredString(0.5 * (xa + xb), yt1 + 2.2, str(dmm))
        c.setLineWidth(0.60)
        c.line(x0, yt2, x1, yt2)
        for tx in (x0, x1):
            c.line(tx, yt1 - 2.0, tx, yt2 - 3.0)
            c.line(tx - 2.2, yt2 - 2.2, tx + 2.2, yt2 + 2.2)
        c.setFont(f_bld, 5.4)
        c.drawCentredString(0.5 * (x0 + x1), yt2 + 2.2, f"{int(meta.get('w_mm') or 9000)} mm")

        # Left 2-tier Y dimension chain (mm)
        xt1 = max(ix + 16.0, x0 - 10.0)
        xt2 = max(ix + 6.5, x0 - 21.0)
        if len(y_ticks) >= 2:
            c.setLineWidth(0.45)
            c.line(xt1, y0, xt1, y1)
            for t in y_ticks:
                _, ty = _uv(fp_uv[0], t["v"])
                c.line(min(x0 - 2.0, xt1 + 6.0), ty, xt1 - 3.0, ty)
                c.line(xt1 - 2.0, ty - 2.0, xt1 + 2.0, ty + 2.0)
            c.setFont(f_reg, 4.7)
            for k in range(len(y_ticks) - 1):
                _, ya = _uv(fp_uv[0], y_ticks[k]["v"])
                _, yb = _uv(fp_uv[0], y_ticks[k + 1]["v"])
                dmm = int(round(y_ticks[k + 1]["mm"] - y_ticks[k]["mm"]))
                if yb - ya >= 16.0 and dmm > 0:
                    c.saveState()
                    c.translate(xt1 - 2.5, 0.5 * (ya + yb))
                    c.rotate(90)
                    c.drawCentredString(0.0, 0.0, str(dmm))
                    c.restoreState()
        c.setLineWidth(0.60)
        c.line(xt2, y0, xt2, y1)
        for ty in (y0, y1):
            c.line(xt1 - 2.0, ty, xt2 - 3.0, ty)
            c.line(xt2 - 2.2, ty - 2.2, xt2 + 2.2, ty + 2.2)
        c.saveState()
        c.translate(xt2 - 2.5, 0.5 * (y0 + y1))
        c.rotate(90)
        c.setFont(f_bld, 5.4)
        c.drawCentredString(0.0, 0.0, f"{int(meta.get('d_mm') or 11000)} mm")
        c.restoreState()

        # Subtle axis bubbles on top (A, B...) and right (1, 2...)
        y_ax = min(iy + ih - 7.5, y1 + 11.0)
        for ai, t in enumerate(x_ticks[:6]):
            tx, _ = _uv(t["u"], fp_uv[3])
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#64748B"))
            c.setLineWidth(0.45)
            c.circle(tx, y_ax, 4.3, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bld, 4.3)
            c.drawCentredString(tx, y_ax - 1.5, chr(ord("A") + ai))
        x_ax = min(ix + iw - 7.5, x1 + 10.0)
        for yi, t in enumerate(y_ticks[:6]):
            _, ty = _uv(fp_uv[2], t["v"])
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#64748B"))
            c.setLineWidth(0.45)
            c.circle(x_ax, ty, 4.3, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bld, 4.3)
            c.drawCentredString(x_ax, ty - 1.5, str(yi + 1))

        # Room labels + area (m2) + dims (mm)
        for rm in (meta.get("rooms") or []):
            rname = str(rm.get("name") or "")
            if not rname:
                continue
            rsub = f"{float(rm.get('area_m2') or 0):.1f} m² · {int(rm.get('w_mm') or 0)}×{int(rm.get('d_mm') or 0)}"
            rcx, rcy = _uv(rm["u"], rm["v"])
            pw = max(pdfmetrics.stringWidth(rname, f_bld, 4.8), pdfmetrics.stringWidth(rsub, f_reg, 4.2)) + 8.0
            ph = 14.5
            px0 = max(ix + 4.0, min(ix + iw - pw - 4.0, rcx - pw * 0.5))
            py0 = max(iy + 4.0, min(iy + ih - ph - 4.0, rcy - ph * 0.5))
            c.setFillColor(colors.Color(1, 1, 1, alpha=0.88))
            c.setStrokeColor(colors.HexColor("#94A3B8"))
            c.setLineWidth(0.4)
            c.roundRect(px0, py0, pw, ph, 2.0, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bld, 4.8)
            c.drawCentredString(px0 + pw * 0.5, py0 + 8.3, rname)
            c.setFillColor(colors.HexColor("#334155"))
            c.setFont(f_reg, 4.2)
            c.drawCentredString(px0 + pw * 0.5, py0 + 2.6, rsub)

    elif kind in ("mep_callouts", "wc_mep_callouts"):
        legend = meta.get("legend") or []
        leg_h = 0.0
        if legend and not compact:
            leg_w = min(152.0, iw * 0.44)
            leg_h = 15.0 + len(legend) * 10.5
            lx0, ly0 = ix + 5.0, iy + ih - leg_h - 5.0
            c.setFillColor(colors.Color(1, 1, 1, alpha=0.94))
            c.setStrokeColor(colors.HexColor("#334155"))
            c.setLineWidth(0.55)
            c.rect(lx0, ly0, leg_w, leg_h, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bld, 5.2)
            c.drawString(lx0 + 4.0, ly0 + leg_h - 9.5, "KÝ HIỆU & QUY CÁCH ỐNG (mm)")
            for idx_l, row in enumerate(legend):
                ry = ly0 + leg_h - 19.5 - idx_l * 10.5
                c.setFillColor(colors.HexColor(row[0]))
                c.rect(lx0 + 4.0, ry + 1.0, 11.0, 4.0, fill=1, stroke=0)
                c.setFillColor(colors.HexColor("#0F172A"))
                c.setFont(f_bld, 4.7)
                c.drawString(lx0 + 18.0, ry + 1.2, str(row[1]))
                c.setFillColor(colors.HexColor("#475569"))
                c.setFont(f_reg, 4.5)
                c.drawString(lx0 + 68.0, ry + 1.2, str(row[2]))
        elif meta.get("clear_dims"):
            cd_txt = str(meta["clear_dims"])
            cw_p = min(iw - 10.0, pdfmetrics.stringWidth(cd_txt, f_bld, 5.2) + 10.0)
            leg_h = 16.0
            c.setFillColor(colors.Color(1, 1, 1, alpha=0.92))
            c.setStrokeColor(colors.HexColor("#334155"))
            c.setLineWidth(0.5)
            c.roundRect(ix + 5.0, iy + ih - 17.5, cw_p, 12.5, 2.0, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bld, 5.1)
            c.drawString(ix + 9.0, iy + ih - 13.5, cd_txt)

        # Partition callouts into Left (u < 0.46) and Right (u >= 0.46) with monotonic Y spacing
        left_items, right_items = [], []
        for ca in (meta.get("callouts") or []):
            px, py = _uv(ca.get("u", 0.5), ca.get("v", 0.5))
            if ix + 2.0 <= px <= ix + iw - 2.0 and iy + 2.0 <= py <= iy + ih - 2.0:
                entry = {**ca, "px": px, "py": py}
                if float(ca.get("u", 0.5)) < 0.46:
                    left_items.append(entry)
                else:
                    right_items.append(entry)

        f_sz = 4.9 if compact else 5.4
        min_gap = 11.5 if compact else 13.5

        def _layout_side(items: list[dict], y_top_limit: float, y_bot_limit: float):
            items.sort(key=lambda it: -it["py"])
            ys = [min(y_top_limit, max(y_bot_limit, it["py"])) for it in items]
            for i in range(1, len(ys)):
                if ys[i] > ys[i - 1] - min_gap:
                    ys[i] = ys[i - 1] - min_gap
            if ys and ys[-1] < y_bot_limit:
                shift = y_bot_limit - ys[-1]
                ys = [y + shift for y in ys]
                for i in range(len(ys) - 2, -1, -1):
                    if ys[i] < ys[i + 1] + min_gap:
                        ys[i] = ys[i + 1] + min_gap
            for it, ly in zip(items, ys):
                it["ly"] = max(y_bot_limit, min(y_top_limit, ly))

        _layout_side(left_items, iy + ih - leg_h - 14.0, iy + 10.0)
        _layout_side(right_items, iy + ih - 12.0, iy + 10.0)

        for side, items in (("L", left_items), ("R", right_items)):
            for it in items:
                px, py, ly = it["px"], it["py"], it["ly"]
                col_hex = str(it.get("color") or "#0F172A")
                lbl = str(it.get("label") or "")
                tw = pdfmetrics.stringWidth(lbl, f_bld, f_sz)
                pill_w = min(iw * 0.44, tw + 7.0)
                pill_h = f_sz + 4.8
                if side == "L":
                    lx0 = ix + 4.0
                    elbow_x = min(px - 4.0, lx0 + pill_w + 8.0)
                    shelf_x = lx0 + pill_w
                else:
                    lx0 = ix + iw - pill_w - 4.0
                    elbow_x = max(px + 4.0, lx0 - 8.0)
                    shelf_x = lx0

                # Leader line + anchor dot on exact 3D pipe/fixture pixel
                c.setStrokeColor(colors.HexColor(col_hex))
                c.setLineWidth(0.65)
                lp = c.beginPath()
                lp.moveTo(px, py)
                lp.lineTo(elbow_x, ly)
                lp.lineTo(shelf_x, ly)
                c.drawPath(lp, fill=0, stroke=1)
                c.setFillColor(colors.white)
                c.circle(px, py, 2.4, fill=1, stroke=0)
                c.setFillColor(colors.HexColor(col_hex))
                c.circle(px, py, 1.6, fill=1, stroke=0)

                # Pill label
                c.setFillColor(colors.Color(1, 1, 1, alpha=0.92))
                c.setStrokeColor(colors.HexColor(col_hex))
                c.setLineWidth(0.45)
                c.roundRect(lx0, ly - pill_h * 0.5, pill_w, pill_h, 1.8, fill=1, stroke=1)
                c.setFillColor(colors.HexColor("#0F172A"))
                c.setFont(f_bld, f_sz)
                txt_draw = lbl
                while len(txt_draw) > 4 and pdfmetrics.stringWidth(txt_draw, f_bld, f_sz) > pill_w - 5.0:
                    txt_draw = txt_draw[:-2] + "…"
                c.drawString(lx0 + 3.5, ly - f_sz * 0.36, txt_draw)

        # Compact non-overlapping storey datum key at bottom-left on full MEP views
        datums = meta.get("datums") or []
        if datums and not compact:
            dt_str = "CỐT TẦNG: " + " · ".join(str(d.get("label") or "") for d in datums)
            dw_p = min(iw - 10.0, pdfmetrics.stringWidth(dt_str, f_reg, 4.7) + 8.0)
            c.setFillColor(colors.Color(1, 1, 1, alpha=0.90))
            c.setStrokeColor(colors.HexColor("#CBD5E1"))
            c.setLineWidth(0.4)
            c.roundRect(ix + 5.0, iy + 4.0, dw_p, 10.5, 1.5, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#334155"))
            c.setFont(f_reg, 4.7)
            c.drawString(ix + 9.0, iy + 7.2, dt_str)

    c.restoreState()


def draw_view_in_box(
    c,
    spec: dict[str, Any],
    view_name: str,
    bx: float,
    by: float,
    bw: float,
    bh: float,
    f_reg: str,
    f_bld: str,
    *,
    rev_dir: str | None = None,
    wc_space: dict[str, Any] | None = None,
    stair_it: dict[str, Any] | None = None,
    allow_blender: bool | None = None,
) -> str:
    """Draw cached PNG render if available, else crisp vector 3D fallback clipped inside `(bx, by, bw, bh)`."""
    info = get_or_render_view(spec, view_name, rev_dir=rev_dir, allow_blender=allow_blender)
    c.saveState()
    c.setFillColor(colors.white)
    if info["mode"] == "png" and info["png_path"]:
        c.rect(bx, by, bw, bh, fill=1, stroke=0)
        cp = c.beginPath()
        cp.rect(bx + 1.0, by + 1.0, bw - 2.0, bh - 2.0)
        c.clipPath(cp, stroke=0, fill=0)
        c.drawImage(info["png_path"], bx + 3.0, by + 3.0, width=bw - 6.0, height=bh - 6.0, preserveAspectRatio=True, anchor="c")
        draw_3d_meta_overlay(c, info["png_path"], bx + 3.0, by + 3.0, bw - 6.0, bh - 6.0, f_reg, f_bld)
        if view_name.startswith("stair_3d_"):
            c.setStrokeColor(colors.HexColor("#CBD5E1"))
            c.setLineWidth(0.6)
            c.rect(bx, by, bw, bh, fill=0, stroke=1)
        c.restoreState()
        return "png"

    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(bx, by, bw, bh, fill=1, stroke=1)
    cp = c.beginPath()
    cp.rect(bx + 1.5, by + 1.5, bw - 3.0, bh - 3.0)
    c.clipPath(cp, stroke=0, fill=0)

    # Crisp Python vector fallback by view_name
    if view_name.startswith("wc_3d_"):
        _draw_wc_cutaway_vector(c, spec, wc_space, bx, by, bw, bh)
    elif view_name.startswith("stair_3d_"):
        _draw_stair_cutaway_vector(c, stair_it, bx, by, bw, bh, mirror_x=view_name.endswith("cam2"))
    else:
        from .arch_sheets import _draw_iso_building

        explode = 2800.0 if view_name == "exploded_storeys" else 0.0
        mirror = view_name == "persp_45_right"
        sid = view_name.replace("iso_3d_", "") if view_name.startswith("iso_3d_") else None
        _draw_iso_building(
            c, spec, bx, by, bw, bh,
            explode_gap_z=explode, filter_sid=sid, mirror_x=mirror,
            view_name=view_name, f_reg=f_reg, f_bld=f_bld,
        )

    c.restoreState()
    return "vector"


__all__ = ["draw_3d_meta_overlay", "draw_view_in_box", "ensure_project_3d_renders", "get_or_render_view", "spec_render_hash"]
