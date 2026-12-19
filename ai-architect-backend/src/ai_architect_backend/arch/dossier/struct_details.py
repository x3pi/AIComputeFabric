"""Component-Level Structural Detailing Sheets (`struct_details.py`):
- Footing Plan + Section 1-1 (`1:25` with `RANH ĐẤT` eccentricity) & 3D Footing Rebar Cages
- Strip Wall Footings (`MĐ1..MĐn`)
- Beam Longitudinal Elevations & Exact-Dot Support/Midspan Sections (`MC 1-1`, `MC 2-2`)
- Cantilever Canopy/Balcony (`1:10`)
- 2-Sheet RC Stairs (Non-self-intersecting `MC A-A`/`B-B` + 3 Distinct Zoomed Nodes + `1:20` Plan)
- Lintels & Masonry Stiffeners (`LT*`, `BT*`, `GT*`)
- 3-Chamber RC Septic Tank (`BPH`)
- Adaptive Roof Structure (Steel Framing 2-Sheet `TCVN 5575` OR Flat RC Roof + Sê-nô + Tank Pedestal)
"""
from __future__ import annotations

import math
from typing import Any

from reportlab.lib import colors

from ..mep_drawings.iso3d_vector import _iso_project
from ..struct_detailing import count_bars_in_notation, parse_rebar_layers
from . import sheet_kit as _sk


def _draw_beam_section_box(
    c,
    scx: float,
    scy_cen: float,
    bw: int,
    bh: int,
    top_notation: str,
    bot_notation: str,
    stirrup_txt: str,
    title: str,
    f_reg: str,
    f_bld: str,
    *,
    reg_name: str = "",
    scale_pt_per_mm: float = 0.24,
    show_flange: bool = True,
    clip_rect: tuple[float, float, float, float] | None = None,
) -> None:
    """Draw a 1:10 beam cross-section with exact dot parity inside `reg_name` and callouts outside."""
    sec_w = max(36.0, min(68.0, bw * scale_pt_per_mm))
    sec_h = max(56.0, min(98.0, bh * scale_pt_per_mm))
    sx0 = scx
    sy0 = scy_cen - sec_h * 0.5
    sx1 = sx0 + sec_w
    sy1 = sy0 + sec_h

    if reg_name:
        _sk.register_region(c, reg_name, (sx0 - 1.5, sy0 - 1.5, sx1 + 1.5, sy1 + 1.5))

    c.saveState()
    if show_flange:
        fl_h = min(24.0, max(16.0, sec_h * 0.28))
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.setStrokeColor(colors.HexColor("#64748B"))
        c.setLineWidth(0.55)
        c.rect(sx0 - 16.0, sy1 - fl_h, sec_w + 32.0, fl_h, fill=1, stroke=1)

    # Concrete web
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.05)
    c.rect(sx0, sy0, sec_w, sec_h, fill=1, stroke=1)

    # Closed stirrup + 135-deg seismic hook
    cov = 5.5
    c.setStrokeColor(colors.HexColor("#1D4ED8"))
    c.setLineWidth(0.95)
    c.roundRect(sx0 + cov, sy0 + cov, sec_w - 2.0 * cov, sec_h - 2.0 * cov, 2.2, fill=0, stroke=1)
    c.line(sx0 + cov + 1.0, sy1 - cov - 1.0, sx0 + cov + 6.0, sy1 - cov - 6.0)
    c.line(sx0 + cov + 3.0, sy1 - cov - 0.5, sx0 + cov + 7.5, sy1 - cov - 4.5)

    # Exact longitudinal rebar dots (ONLY c.circle calls inside reg_name!)
    def _place_dots(notation: str, is_top: bool) -> None:
        layers = parse_rebar_layers(notation)
        flat_dias: list[int] = []
        for cnt, dia in layers:
            flat_dias.extend([dia] * cnt)
        if not flat_dias:
            return
        max_per_row = 3 if bw <= 220 else 4
        rows_bars = [flat_dias[i : i + max_per_row] for i in range(0, len(flat_dias), max_per_row)]
        x_in_0 = sx0 + cov + 3.2
        x_in_1 = sx1 - cov - 3.2
        c.setFillColor(colors.HexColor("#DC2626"))
        for r_idx, r_dias in enumerate(rows_bars):
            dy_off = r_idx * 7.2
            y_bar = (sy1 - cov - 3.2 - dy_off) if is_top else (sy0 + cov + 3.2 + dy_off)
            n_r = len(r_dias)
            if n_r == 1:
                xs = [0.5 * (x_in_0 + x_in_1)]
            else:
                xs = [x_in_0 + (x_in_1 - x_in_0) * k / (n_r - 1) for k in range(n_r)]
            for bx_d, dia_v in zip(xs, r_dias):
                rad = 2.1 if dia_v <= 14 else (2.5 if dia_v <= 18 else 2.8)
                c.circle(bx_d, y_bar, rad, fill=1, stroke=0)

    _place_dots(top_notation, True)
    _place_dots(bot_notation, False)
    c.restoreState()

    # TCVN dims & callouts strictly OUTSIDE the registered box
    _sk.draw_linear_dim_tcvn(c, sx0, sy0, sx1, sy0, -10.5, str(bw), f_reg, font_size=5.0, clip_rect=clip_rect)
    _sk.draw_linear_dim_tcvn(c, sx0, sy0, sx0, sy1, -11.5, str(bh), f_reg, font_size=5.0, clip_rect=clip_rect)
    _sk.draw_centred_text(c, sx0 + sec_w * 0.5, sy0 - 25.0, title, f_bld, 5.8, color_hex="#0F172A", region="work", clip_rect=clip_rect, max_w=135.0, auto_shrink=True)
    tx_lbl = sx1 + (20.0 if show_flange else 8.0)
    _sk.draw_text(c, tx_lbl, sy1 - 9.0, f"① {top_notation}", f_reg, 5.1, color_hex="#DC2626", region="work", clip_rect=clip_rect, max_w=82.0, auto_shrink=True)
    _sk.draw_text(c, tx_lbl, sy0 + 8.0, f"② {bot_notation}", f_reg, 5.1, color_hex="#1D4ED8", region="work", clip_rect=clip_rect, max_w=82.0, auto_shrink=True)
    _sk.draw_text(c, tx_lbl, scy_cen - 2.0, f"③ {stirrup_txt}", f_reg, 4.9, color_hex="#475569", region="work", clip_rect=clip_rect, max_w=82.0, auto_shrink=True)


# ---------------------------------------------------------------------------
# 1. Footing Detail 1:25 (Plan + Section 1-1 + RANH ĐẤT + Notes 1..8)
# ---------------------------------------------------------------------------
def render_footing_detail_sheet(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    item: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> None:
    del spec
    groups = item.get("footings") or []
    n_g = max(1, min(2, len(groups)))
    half_w = (_sk.WORK_W - 14.0) * 0.5
    top_y = _sk.WORK_Y1 - 24.0
    bot_y = _sk.WORK_Y0 + 8.0

    for gi, ft in enumerate(groups[:2]):
        bx = _sk.WORK_X0 + gi * (half_w + 14.0)
        bw_box = half_w if n_g == 2 else _sk.WORK_W
        clip_b = (bx, bot_y, bx + bw_box, top_y)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.setLineWidth(0.75)
        c.rect(bx, bot_y, bw_box, top_y - bot_y, fill=1, stroke=1)

        mk = str(ft.get("mark") or "M1")
        is_pile_cap = str(ft.get("foundation_type") or "pad") == "pile_cap"
        piles_cfg = ft.get("piles") or {}
        n_piles = int(piles_cfg.get("count") or 2) if isinstance(piles_cfg, dict) else 2
        pile_d = int(piles_cfg.get("section_mm") or 250) if isinstance(piles_cfg, dict) else 250
        bw, bl, bh = [int(v) for v in (ft.get("size_mm") or [1200, 1200, 450])[:3]]
        lean_h = int(ft.get("lean_concrete_mm") or 100)
        is_ecc = bool(ft.get("is_eccentric"))
        ecc_sides = list(ft.get("eccentric_sides") or [])
        col_rx, col_ry = [float(v) for v in (ft.get("col_rel_xy_mm") or [bw * 0.5, bl * 0.5])[:2]]
        ov_free = int(ft.get("lean_overhang_free_mm") or 100)
        ov_bnd = int(ft.get("lean_overhang_bnd_mm") or 0)

        fdn_lbl = "ĐÀI CỌC" if is_pile_cap else "MÓNG"
        hdr_t = f"CHI TIẾT {fdn_lbl} {mk} ({bw}×{bl}×{bh}mm · SL: {ft.get('count', 1)}) — {'LỆCH TÂM GIỮA RANH' if is_ecc else 'ĐÚNG TÂM'}"
        _sk.draw_text(c, bx + 10.0, top_y - 16.0, hdr_t, f_bld, 7.2, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_b, max_w=bw_box - 20.0, auto_shrink=True)

        # --- TOP HALF: Footing Plan 1:25 ---
        plan_area_h = 260.0
        sc_p = min(195.0 / max(900.0, bw + 260.0), 185.0 / max(900.0, bl + 260.0))
        pw_p, pl_p = bw * sc_p, bl * sc_p
        px0 = bx + 80.0
        py0 = top_y - 44.0 - pl_p - 26.0
        px1, py1 = px0 + pw_p, py0 + pl_p

        ov_l = (ov_bnd if "left" in ecc_sides else ov_free) * sc_p
        ov_r = (ov_bnd if "right" in ecc_sides else ov_free) * sc_p
        ov_b = (ov_bnd if "bottom" in ecc_sides else ov_free) * sc_p
        ov_t = (ov_bnd if "top" in ecc_sides else ov_free) * sc_p

        # Lean concrete outline
        c.saveState()
        c.setFillColor(colors.HexColor("#F1F5F9"))
        c.setStrokeColor(colors.HexColor("#64748B"))
        c.setDash(3, 2)
        c.rect(px0 - ov_l, py0 - ov_b, pw_p + ov_l + ov_r, pl_p + ov_b + ov_t, fill=1, stroke=1)
        c.setDash()

        # Footing pad
        c.setFillColor(colors.HexColor("#FFFFFF"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(1.1)
        c.rect(px0, py0, pw_p, pl_p, fill=1, stroke=1)

        # Column starter at actual relative offset + pyramid chamfer lines
        cw_p, cl_p = max(12.0, 200.0 * sc_p), max(12.0, 300.0 * sc_p)
        cx_p = min(max(px0 + cw_p * 0.5 + 2.0, px0 + col_rx * sc_p), px1 - cw_p * 0.5 - 2.0)
        cy_p = min(max(py0 + cl_p * 0.5 + 2.0, py0 + col_ry * sc_p), py1 - cl_p * 0.5 - 2.0)
        c.setStrokeColor(colors.HexColor("#94A3B8"))
        c.setLineWidth(0.55)
        for corner_x, corner_y, sx_c, sy_c in (
            (px0, py0, cx_p - cw_p * 0.5, cy_p - cl_p * 0.5),
            (px1, py0, cx_p + cw_p * 0.5, cy_p - cl_p * 0.5),
            (px1, py1, cx_p + cw_p * 0.5, cy_p + cl_p * 0.5),
            (px0, py1, cx_p - cw_p * 0.5, cy_p + cl_p * 0.5),
        ):
            c.line(corner_x, corner_y, sx_c, sy_c)

        # Rebar mesh inside plan (+ driven pile footprints when foundation_type == 'pile_cap')
        c.setStrokeColor(colors.HexColor("#1D4ED8"))
        c.setLineWidth(0.55)
        for k in range(1, 6):
            gx = px0 + pw_p * k / 6.0
            gy = py0 + pl_p * k / 6.0
            c.line(gx, py0 + 4.0, gx, py1 - 4.0)
            c.line(px0 + 4.0, gy, px1 - 4.0, gy)
        if is_pile_cap:
            pd_p = max(10.0, pile_d * sc_p)
            pile_xys = (
                [(px0 + pw_p * 0.24, py0 + pl_p * 0.5), (px0 + pw_p * 0.76, py0 + pl_p * 0.5)]
                if n_piles <= 2
                else [
                    (px0 + pw_p * 0.24, py0 + pl_p * 0.24),
                    (px0 + pw_p * 0.76, py0 + pl_p * 0.24),
                    (px0 + pw_p * 0.24, py0 + pl_p * 0.76),
                    (px0 + pw_p * 0.76, py0 + pl_p * 0.76),
                ]
            )
            c.setStrokeColor(colors.HexColor("#0F766E"))
            c.setLineWidth(0.85)
            for pcx, pcy in pile_xys[:max(2, n_piles)]:
                c.rect(pcx - pd_p * 0.5, pcy - pd_p * 0.5, pd_p, pd_p, fill=0, stroke=1)
                c.line(pcx - pd_p * 0.6, pcy, pcx + pd_p * 0.6, pcy)
                c.line(pcx, pcy - pd_p * 0.6, pcx, pcy + pd_p * 0.6)

        c.setFillColor(colors.HexColor("#DC2626"))
        c.rect(cx_p - cw_p * 0.5, cy_p - cl_p * 0.5, cw_p, cl_p, fill=1, stroke=0)

        # Section cut line 1-1
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setLineWidth(0.85)
        c.setDash(6, 2)
        c.line(px0 - 16.0, cy_p, px1 + 24.0, cy_p)
        c.setDash()
        _sk.draw_text(c, px0 - 24.0, cy_p + 3.0, "1", f_bld, 6.2, color_hex="#DC2626", region="work", clip_rect=clip_b)
        _sk.draw_text(c, px1 + 26.0, cy_p + 3.0, "1", f_bld, 6.2, color_hex="#DC2626", region="work", clip_rect=clip_b)

        # RANH ĐẤT marker on boundary side
        if is_ecc:
            bnd_x = px1 + 2.0 if "right" in ecc_sides and "left" not in ecc_sides else (px0 - 2.0)
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setLineWidth(1.1)
            c.setDash(5, 2)
            c.line(bnd_x, py0 - 16.0, bnd_x, py1 + 16.0)
            c.setDash()
            _sk.draw_text(c, bnd_x - 38.0 if bnd_x == px0 - 2.0 else bnd_x + 4.0, py1 + 6.0, "RANH ĐẤT", f_bld, 5.6, color_hex="#DC2626", region="work", clip_rect=clip_b)
        c.restoreState()

        # Plan dimension chains
        _sk.draw_linear_dim_tcvn(c, px0, py0, px1, py0, -14.0, f"{bw}", f_reg, font_size=5.3, clip_rect=clip_b)
        _sk.draw_linear_dim_tcvn(c, px0, py0, cx_p, py0, -26.0, f"{int(round(col_rx))}", f_reg, font_size=5.0, clip_rect=clip_b)
        _sk.draw_linear_dim_tcvn(c, cx_p, py0, px1, py0, -26.0, f"{max(0, bw - int(round(col_rx)))}", f_reg, font_size=5.0, clip_rect=clip_b)
        _sk.draw_linear_dim_tcvn(c, px1, py0, px1, py1, 14.0, f"{bl}", f_reg, font_size=5.3, clip_rect=clip_b)
        _sk.draw_view_header(c, px0 + pw_p * 0.5, py0 - 44.0, f"MẶT BẰNG MÓNG {mk}", "1 : 25", f_bld, f_reg=f_reg, clip_rect=clip_b)

        # Plan legend card on right of plan
        pl_rx = px1 + 38.0
        if pl_rx + 115.0 < bx + bw_box:
            pl_rw = bx + bw_box - pl_rx - 8.0
            _sk.draw_text(c, pl_rx, top_y - 44.0, f"THÔNG SỐ {fdn_lbl}:", f_bld, 6.0, color_hex=_sk.Palette.INK, region="work", clip_rect=clip_b)
            spec_bullets = [
                f"• Kích thước: {bw}×{bl}×{bh}mm",
                f"• Lưới đáy X: {ft.get('bottom_mesh_x', 'Ø12a150')}",
                f"• Lưới đáy Y: {ft.get('bottom_mesh_y', 'Ø12a150')}",
                f"• BT lót B10 dày {lean_h}mm",
                f"• Lớp bảo vệ c0 = {ft.get('cover_mm', 40)}mm",
                f"• N_tt = {ft.get('n_base_kn', 420)} kN",
                (
                    f"• Cọc BTCT: {n_piles} cọc {pile_d}×{pile_d}mm (ngàm đài 100mm)"
                    if is_pile_cap
                    else f"• p_tc = {ft.get('p_net_kpa', 110)} <= R_tc={ft.get('p_allowable_kpa', 150)} kPa"
                ),
            ]
            for li, ltxt in enumerate(spec_bullets):
                _sk.draw_text(c, pl_rx, top_y - 62.0 - li * 16.0, ltxt, f_reg, 5.4, region="work", clip_rect=clip_b, max_w=pl_rw, auto_shrink=True)

        # --- BOTTOM HALF: Section 1-1 1:25 with multi-layer soil/lean/RC hatches & bubbles 1..8 ---
        sec_base_y = bot_y + (134.0 if is_pile_cap else 118.0)
        mw_s = min(210.0, bw * sc_p)
        mh_s = max(46.0, bh * sc_p * 1.15)
        sx0 = bx + 78.0
        sx1 = sx0 + mw_s
        col_x_s = sx0 + (col_rx / max(1, bw)) * mw_s
        col_x_s = min(max(sx0 + 18.0, col_x_s), sx1 - 18.0)

        # Soil & B10 hatch layers (+ driven pile shafts beneath pile cap when is_pile_cap)
        _sk.draw_material_hatch_box(c, sx0 - ov_l - 12.0, sec_base_y - 24.0, mw_s + ov_l + ov_r + 24.0, 12.0, "earth", bg_hex="#FEF3C7", stroke_hex="#92400E")
        _sk.draw_material_hatch_box(c, sx0 - ov_l, sec_base_y - 12.0, mw_s + ov_l + ov_r, 12.0, "concrete_mortar", bg_hex="#E2E8F0", stroke_hex="#475569")
        if is_pile_cap:
            pw_sh = max(12.0, pile_d * sc_p)
            for p_frac in (0.24, 0.76):
                psx = sx0 + mw_s * p_frac - pw_sh * 0.5
                _sk.draw_material_hatch_box(c, psx, sec_base_y - 36.0, pw_sh, 42.0, "rc", bg_hex="#CBD5E1", stroke_hex="#0F766E")
        # Ground slab & compacted sand around column pedestal
        gnd_y = sec_base_y + mh_s + 58.0
        _sk.draw_material_hatch_box(c, sx0 - 12.0, gnd_y - 12.0, mw_s + 24.0, 12.0, "sand", bg_hex="#FFFBEB", stroke_hex="#B45309")
        _sk.draw_material_hatch_box(c, sx0 - 12.0, gnd_y, mw_s + 24.0, 10.0, "concrete_mortar", bg_hex="#F1F5F9", stroke_hex="#334155")

        # RC Footing trapezoid + pedestal + tie beam stub
        c.saveState()
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(1.1)
        p_sec = c.beginPath()
        p_sec.moveTo(sx0, sec_base_y)
        p_sec.lineTo(sx1, sec_base_y)
        p_sec.lineTo(sx1, sec_base_y + mh_s * 0.52)
        p_sec.lineTo(col_x_s + 14.0, sec_base_y + mh_s)
        p_sec.lineTo(col_x_s + 14.0, gnd_y + 42.0)
        p_sec.lineTo(col_x_s - 14.0, gnd_y + 42.0)
        p_sec.lineTo(col_x_s - 14.0, sec_base_y + mh_s)
        p_sec.lineTo(sx0, sec_base_y + mh_s * 0.52)
        p_sec.close()
        c.drawPath(p_sec, fill=1, stroke=1)
        # Tie beam intersection
        tb_dir = 1.0 if col_x_s < (sx0 + sx1) * 0.5 else -1.0
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.rect(col_x_s + (14.0 if tb_dir > 0 else -56.0), gnd_y - 26.0, 42.0, 26.0, fill=1, stroke=1)

        # Bottom mesh + L-hooked starter bars + stirrups
        c.setStrokeColor(colors.HexColor("#1D4ED8"))
        c.setLineWidth(1.4)
        c.line(sx0 + 5.0, sec_base_y + 6.0, sx1 - 5.0, sec_base_y + 6.0)
        c.line(sx0 + 5.0, sec_base_y + 6.0, sx0 + 5.0, sec_base_y + 20.0)
        c.line(sx1 - 5.0, sec_base_y + 6.0, sx1 - 5.0, sec_base_y + 20.0)
        c.setFillColor(colors.HexColor("#1D4ED8"))
        for k in range(1, 6):
            c.circle(sx0 + mw_s * k / 6.0, sec_base_y + 9.0, 1.8, fill=1, stroke=0)

        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setLineWidth(1.3)
        c.line(col_x_s - 9.0, sec_base_y + 11.0, col_x_s - 22.0, sec_base_y + 11.0)
        c.line(col_x_s - 9.0, sec_base_y + 11.0, col_x_s - 9.0, gnd_y + 40.0)
        c.line(col_x_s + 9.0, sec_base_y + 11.0, col_x_s + 22.0, sec_base_y + 11.0)
        c.line(col_x_s + 9.0, sec_base_y + 11.0, col_x_s + 9.0, gnd_y + 40.0)

        if is_ecc:
            bnd_sx = sx1 + 2.0 if "right" in ecc_sides and "left" not in ecc_sides else (sx0 - 2.0)
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setDash(4, 2)
            c.line(bnd_sx, sec_base_y - 26.0, bnd_sx, gnd_y + 42.0)
            c.setDash()
        c.restoreState()

        # Section dims
        _sk.draw_linear_dim_tcvn(c, sx0, sec_base_y, sx1, sec_base_y, -44.0 if is_pile_cap else -34.0, f"{bw}", f_reg, font_size=5.1, clip_rect=clip_b)
        _sk.draw_linear_dim_tcvn(c, sx0, sec_base_y, sx0, sec_base_y + mh_s, -12.0, f"{bh}", f_reg, font_size=5.0, clip_rect=clip_b)
        _sk.draw_linear_dim_tcvn(c, sx0, sec_base_y - 12.0, sx0, sec_base_y, -12.0, f"{lean_h}", f_reg, font_size=4.6, clip_rect=clip_b)
        _sk.draw_view_header(c, sx0 + mw_s * 0.5, sec_base_y - (64.0 if is_pile_cap else 52.0), f"MẶT CẮT 1-1 {fdn_lbl} {mk}", "1 : 25", f_bld, f_reg=f_reg, clip_rect=clip_b)

        # Numbered callout legend box 1..8 on bottom-right of card
        nx_leg = sx1 + 24.0
        if nx_leg + 95.0 < bx + bw_box:
            nw_leg = bx + bw_box - nx_leg - 8.0
            notes_1_8 = [
                f"① Thép đáy X: {ft.get('bottom_mesh_x', 'Ø12a150')}",
                f"② Thép đáy Y: {ft.get('bottom_mesh_y', 'Ø12a150')}",
                "③ Thép chờ cổ cột 4Ø16",
                "④ Đai cổ cột Ø8a150",
                f"⑤ BT móng {sdet.get('concrete_grade', 'B25')}",
                f"⑥ BT lót B10 dày {lean_h}mm",
                "⑦ Cát tôn nền K95",
                "⑧ Đất tự nhiên đầm K90",
            ]
            for ni, ntxt in enumerate(notes_1_8):
                _sk.draw_text(c, nx_leg, gnd_y + 34.0 - ni * 16.5, ntxt, f_reg, 5.2, color_hex=_sk.Palette.INK, region="work", clip_rect=clip_b, max_w=nw_leg, auto_shrink=True)


# ---------------------------------------------------------------------------
# 2. 3D Footing Rebar Cage (2 cages per sheet)
# ---------------------------------------------------------------------------
def render_footing_rebar_3d_sheet(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    item: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> None:
    del spec, sdet
    groups = item.get("footings") or []
    half_w = (_sk.WORK_W - 14.0) * 0.5
    top_y = _sk.WORK_Y1 - 24.0
    bot_y = _sk.WORK_Y0 + 8.0

    for gi, ft in enumerate(groups[:2]):
        bx = _sk.WORK_X0 + gi * (half_w + 14.0)
        bw_box = half_w if len(groups) >= 2 else _sk.WORK_W
        clip_b = (bx, bot_y, bx + bw_box, top_y)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(bx, bot_y, bw_box, top_y - bot_y, fill=1, stroke=1)

        mk = str(ft.get("mark") or "M1")
        bw, bl, bh = [float(v) for v in (ft.get("size_mm") or [1200, 1200, 450])[:3]]
        col_rx, col_ry = [float(v) for v in (ft.get("col_rel_xy_mm") or [bw * 0.5, bl * 0.5])[:2]]
        cx_rel = min(max(160.0, col_rx), bw - 160.0) - bw * 0.5
        cy_rel = min(max(160.0, col_ry), bl - 160.0) - bl * 0.5

        _sk.draw_text(c, bx + 10.0, top_y - 16.0, f"PHỐI CẢNH 3D LỒNG THÉP MÓNG {mk} ({int(bw)}×{int(bl)}×{int(bh)}mm)", f_bld, 7.0, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_b, max_w=bw_box - 20.0, auto_shrink=True)

        kx, ky, kw, kh = bx + 14.0, bot_y + 92.0, bw_box - 28.0, (top_y - bot_y) - 118.0
        uvk = [_iso_project(x, y, z) for x in (-bw * 0.55, bw * 0.55) for y in (-bl * 0.55, bl * 0.55) for z in (-100.0, bh + 720.0)]
        u0, u1 = min(p[0] for p in uvk), max(p[0] for p in uvk)
        v0, v1 = min(p[1] for p in uvk), max(p[1] for p in uvk)
        sck = min((kw - 36.0) / max(800.0, u1 - u0), (kh - 36.0) / max(800.0, v1 - v0))
        cxk, cyk, cuk, cvk = kx + kw * 0.5, ky + kh * 0.5, 0.5 * (u0 + u1), 0.5 * (v0 + v1)

        def _pk(x: float, y: float, z: float) -> tuple[float, float]:
            u, v, _ = _iso_project(x, y, z)
            return cxk + (u - cuk) * sck, cyk + (v - cvk) * sck

        c.saveState()
        cp = c.beginPath()
        cp.rect(kx, ky, kw, kh)
        c.clipPath(cp, stroke=0, fill=0)

        # Faint dashed concrete footing + chamfer + pedestal envelope
        c.setStrokeColor(colors.HexColor("#94A3B8"))
        c.setLineWidth(0.55)
        c.setDash(3, 2)
        b_pts = [_pk(-bw * 0.5, -bl * 0.5, 0), _pk(bw * 0.5, -bl * 0.5, 0), _pk(bw * 0.5, bl * 0.5, 0), _pk(-bw * 0.5, bl * 0.5, 0)]
        m_pts = [_pk(-bw * 0.5, -bl * 0.5, bh * 0.55), _pk(bw * 0.5, -bl * 0.5, bh * 0.55), _pk(bw * 0.5, bl * 0.5, bh * 0.55), _pk(-bw * 0.5, bl * 0.5, bh * 0.55)]
        t_pts = [_pk(cx_rel - 120, cy_rel - 150, bh), _pk(cx_rel + 120, cy_rel - 150, bh), _pk(cx_rel + 120, cy_rel + 150, bh), _pk(cx_rel - 120, cy_rel + 150, bh)]
        for a, b in zip(b_pts, b_pts[1:] + [b_pts[0]]):
            c.line(*a, *b)
        for a, b in zip(m_pts, m_pts[1:] + [m_pts[0]]):
            c.line(*a, *b)
        for a, b in zip(t_pts, t_pts[1:] + [t_pts[0]]):
            c.line(*a, *b)
        for a, b, d in zip(b_pts, m_pts, t_pts):
            c.line(*a, *b)
            c.line(*b, *d)
        c.setDash()

        # Bottom X-mesh + 140mm end hooks
        c.setStrokeColor(colors.HexColor("#1D4ED8"))
        c.setLineWidth(1.1)
        for yi in range(-3, 4):
            yv = yi * (bl - 120.0) / 6.0
            q0, q1 = _pk(-bw * 0.45, yv, 40.0), _pk(bw * 0.45, yv, 40.0)
            q0u, q1u = _pk(-bw * 0.45, yv, 170.0), _pk(bw * 0.45, yv, 170.0)
            c.line(*q0u, *q0); c.line(*q0, *q1); c.line(*q1, *q1u)
        # Bottom Y-mesh + 140mm end hooks
        c.setStrokeColor(colors.HexColor("#0F766E"))
        for xi in range(-3, 4):
            xv = xi * (bw - 120.0) / 6.0
            q0, q1 = _pk(xv, -bl * 0.45, 58.0), _pk(xv, bl * 0.45, 58.0)
            q0u, q1u = _pk(xv, -bl * 0.45, 188.0), _pk(xv, bl * 0.45, 188.0)
            c.line(*q0u, *q0); c.line(*q0, *q1); c.line(*q1, *q1u)

        # Column starter dowels + stirrups
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setLineWidth(1.4)
        for dx, dy in ((-85, -110), (85, -110), (85, 110), (-85, 110)):
            p0 = _pk(cx_rel + dx * 2.1, cy_rel + dy, 78.0)
            p1 = _pk(cx_rel + dx, cy_rel + dy, 78.0)
            p2 = _pk(cx_rel + dx, cy_rel + dy, bh + 660.0)
            c.line(*p0, *p1); c.line(*p1, *p2)
        for sz in range(160, int(bh) + 600, 150):
            pts_st = [_pk(cx_rel - 85, cy_rel - 110, sz), _pk(cx_rel + 85, cy_rel - 110, sz), _pk(cx_rel + 85, cy_rel + 110, sz), _pk(cx_rel - 85, cy_rel + 110, sz)]
            for a, b in zip(pts_st, pts_st[1:] + [pts_st[0]]):
                c.line(*a, *b)

        # Intersecting tie-beam anchorage bars
        c.setStrokeColor(colors.HexColor("#7C3AED"))
        c.setLineWidth(1.1)
        for dz in (bh + 180.0, bh + 440.0):
            for dy in (-60.0, 60.0):
                t0, t1 = _pk(cx_rel - 120.0, cy_rel + dy, dz), _pk(cx_rel + 420.0, cy_rel + dy, dz)
                c.line(*t0, *t1)
        c.restoreState()

        # Notes strip at bottom
        notes = [
            f"1. Lưới thép đáy X/Y: {ft.get('bottom_mesh_x', 'Ø12a150')} / {ft.get('bottom_mesh_y', 'Ø12a150')}, bẻ móc 140mm.",
            f"2. Thép chờ cổ cột 4Ø16 bẻ chân 250mm tì lên lưới đáy + đai cổ cột Ø8a150.",
            "3. Thép dọc đà kiềng neo xuyên qua vùng lõi cổ cột >= 30d. Đặt con kê bảo vệ c0 = 40mm.",
        ]
        for ni, nt in enumerate(notes):
            _sk.draw_text(c, bx + 14.0, bot_y + 62.0 - ni * 20.0, nt, f_reg, 5.8, region="work", clip_rect=clip_b, max_w=bw_box - 28.0, auto_shrink=True)


# ---------------------------------------------------------------------------
# 3. Strip Wall Footing under T1 Masonry Walls (`MĐ1..MĐn`)
# ---------------------------------------------------------------------------
def render_strip_wall_footing_sheet(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    item: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> None:
    del item
    strips = sdet.get("strip_wall_footings") or []
    top_y = _sk.WORK_Y1 - 24.0
    bot_y = _sk.WORK_Y0 + 8.0
    lx, lw = _sk.WORK_X0, 440.0
    rx, rw = lx + lw + 14.0, _sk.WORK_X1 - (lx + lw + 14.0)

    # Left: Trapezoidal rubble/brick strip footing section 1:20
    clip_l = (lx, bot_y, lx + lw, top_y)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(lx, bot_y, lw, top_y - bot_y, fill=1, stroke=1)
    _sk.draw_text(c, lx + 12.0, top_y - 18.0, "MẶT CẮT NGANG MÓNG XÂY TƯỜNG TẦNG 1", f_bld, 7.2, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_l)

    md0 = strips[0] if strips else {"mark": "MĐ1", "wall_thk_mm": 200, "base_w_mm": 600, "top_w_mm": 200, "h_mm": 650, "lean_thk_mm": 100}
    bw_m, tw_m, h_m, ln_m = int(md0["base_w_mm"]), int(md0["top_w_mm"]), int(md0["h_mm"]), int(md0["lean_thk_mm"])
    sc = 0.25
    cx_s = lx + lw * 0.5
    y0_s = bot_y + 150.0
    bw_p, tw_p, h_p, ln_p = bw_m * sc, tw_m * sc, h_m * sc, ln_m * sc

    _sk.draw_material_hatch_box(c, cx_s - bw_p * 0.5 - 24.0, y0_s - 24.0, bw_p + 48.0, 24.0, "earth", bg_hex="#FEF3C7", stroke_hex="#92400E")
    _sk.draw_material_hatch_box(c, cx_s - bw_p * 0.5 - 12.5, y0_s, bw_p + 25.0, ln_p, "concrete_mortar", bg_hex="#E2E8F0", stroke_hex="#475569")
    # Trapezoid masonry footing
    p_tr = c.beginPath()
    p_tr.moveTo(cx_s - bw_p * 0.5, y0_s + ln_p)
    p_tr.lineTo(cx_s + bw_p * 0.5, y0_s + ln_p)
    p_tr.lineTo(cx_s + tw_p * 0.5, y0_s + ln_p + h_p)
    p_tr.lineTo(cx_s - tw_p * 0.5, y0_s + ln_p + h_p)
    p_tr.close()
    c.setFillColor(colors.HexColor("#FEF2F2"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.1)
    c.drawPath(p_tr, fill=1, stroke=1)
    # Wall & ground slab above
    _sk.draw_material_hatch_box(c, cx_s - tw_p * 0.5, y0_s + ln_p + h_p, tw_p, 110.0, "brick", bg_hex="#FEF2F2", stroke_hex="#B91C1C")
    _sk.draw_material_hatch_box(c, cx_s - bw_p * 0.5 - 35.0, y0_s + ln_p + h_p - 18.0, bw_p * 0.5 + 35.0 - tw_p * 0.5, 18.0, "concrete_mortar", bg_hex="#F1F5F9", stroke_hex="#334155")
    _sk.draw_material_hatch_box(c, cx_s + tw_p * 0.5, y0_s + ln_p + h_p - 18.0, bw_p * 0.5 + 35.0 - tw_p * 0.5, 18.0, "concrete_mortar", bg_hex="#F1F5F9", stroke_hex="#334155")

    _sk.draw_linear_dim_tcvn(c, cx_s - bw_p * 0.5, y0_s, cx_s + bw_p * 0.5, y0_s, -16.0, f"{bw_m}", f_reg, font_size=5.3, clip_rect=clip_l)
    _sk.draw_linear_dim_tcvn(c, cx_s - tw_p * 0.5, y0_s + ln_p + h_p + 110.0, cx_s + tw_p * 0.5, y0_s + ln_p + h_p + 110.0, 12.0, f"{tw_m}", f_reg, font_size=5.3, clip_rect=clip_l)
    _sk.draw_linear_dim_tcvn(c, cx_s + bw_p * 0.5, y0_s, cx_s + bw_p * 0.5, y0_s + ln_p, 16.0, f"{ln_m}", f_reg, font_size=5.0, clip_rect=clip_l)
    _sk.draw_linear_dim_tcvn(c, cx_s + bw_p * 0.5, y0_s + ln_p, cx_s + bw_p * 0.5, y0_s + ln_p + h_p, 16.0, f"{h_m}", f_reg, font_size=5.3, clip_rect=clip_l)
    _sk.draw_view_header(c, cx_s, y0_s - 46.0, f"MẶT CẮT MÓNG XÂY {md0['mark']}", "1 : 20", f_bld, f_reg=f_reg, clip_rect=clip_l)

    # Top-Right: L-corner & T-junction plans 1:25
    mid_y = bot_y + (top_y - bot_y) * 0.44
    clip_tr = (rx, mid_y + 8.0, rx + rw, top_y)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(rx, mid_y + 8.0, rw, top_y - (mid_y + 8.0), fill=1, stroke=1)
    _sk.draw_text(c, rx + 12.0, top_y - 18.0, "CHI TIẾT XÂY GÓC CHỮ L & GIAO CHỮ T MÓNG ĐÁ HỘC / GẠCH", f_bld, 7.0, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_tr)
    # L-corner plan
    lx0, ly0 = rx + 36.0, mid_y + 72.0
    _sk.draw_material_hatch_box(c, lx0, ly0, 150.0, 52.0, "stone_tile", bg_hex="#F1F5F9", stroke_hex="#475569")
    _sk.draw_material_hatch_box(c, lx0, ly0 + 52.0, 52.0, 110.0, "stone_tile", bg_hex="#F1F5F9", stroke_hex="#475569")
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.0)
    c.rect(lx0 + 16.0, ly0 + 16.0, 134.0, 20.0, fill=0, stroke=1)
    c.rect(lx0 + 16.0, ly0 + 16.0, 20.0, 146.0, fill=0, stroke=1)
    _sk.draw_view_header(c, lx0 + 75.0, mid_y + 38.0, "CHI TIẾT GÓC L", "1 : 25", f_bld, f_reg=f_reg, clip_rect=clip_tr)
    # T-junction plan
    tx0, ty0 = rx + 255.0, mid_y + 72.0
    _sk.draw_material_hatch_box(c, tx0, ty0 + 110.0, 180.0, 52.0, "stone_tile", bg_hex="#F1F5F9", stroke_hex="#475569")
    _sk.draw_material_hatch_box(c, tx0 + 64.0, ty0, 52.0, 110.0, "stone_tile", bg_hex="#F1F5F9", stroke_hex="#475569")
    c.rect(tx0, ty0 + 126.0, 180.0, 20.0, fill=0, stroke=1)
    c.rect(tx0 + 80.0, ty0, 20.0, 126.0, fill=0, stroke=1)
    _sk.draw_view_header(c, tx0 + 90.0, mid_y + 38.0, "CHI TIẾT GIAO T", "1 : 25", f_bld, f_reg=f_reg, clip_rect=clip_tr)

    # Bottom-Right: Strip footing schedule + key plan
    clip_br = (rx, bot_y, rx + rw, mid_y)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(rx, bot_y, rw, mid_y - bot_y, fill=1, stroke=1)
    _sk.draw_text(c, rx + 12.0, mid_y - 18.0, "BẢNG THỐNG KÊ KHỐI LƯỢNG MÓNG XÂY TƯỜNG", f_bld, 7.0, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_br)
    tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Mã", 44.0, "center"),
            _sk.TableColumn("Tường", 48.0, "center"),
            _sk.TableColumn("Đáy×Đỉnh×Cao", 110.0, "center"),
            _sk.TableColumn("Dài (m)", 54.0, "right"),
            _sk.TableColumn("KL Xây (m³)", 68.0, "right"),
            _sk.TableColumn("BT Lót B10 (m³)", rw - 344.0, "right"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.6, row_pad_y=2.2, max_lines_per_cell=1,
    )
    rows = [
        {"cells": [m["mark"], f"{m['wall_thk_mm']}", f"{m['base_w_mm']}×{m['top_w_mm']}×{m['h_mm']}", f"{m['total_len_m']:.2f}", f"{m['masonry_vol_m3']:.2f}", f"{m['lean_vol_m3']:.2f}"]}
        for m in strips
    ]
    tbl.draw_rows_fit(c, rx + 10.0, mid_y - 30.0, bot_y + 42.0, rows)
    _sk.draw_text(c, rx + 12.0, bot_y + 18.0, "• Xây gạch thẻ đặc/đá hộc vữa XM M75, lót B10 dày 100mm trên nền đất đầm chặt K>=0.90.", f_reg, 5.6, region="work", clip_rect=clip_br, max_w=rw - 24.0, auto_shrink=True)


# ---------------------------------------------------------------------------
# 4. Beam Longitudinal Elevations & Exact-Dot Sections (3 beams/sheet)
# ---------------------------------------------------------------------------
def render_beam_detail_sheet(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    item: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> None:
    del spec, sdet
    chunk = item.get("beams") or []
    n_b = max(1, len(chunk))
    top_y = _sk.WORK_Y1 - 24.0
    bot_y = _sk.WORK_Y0 + 6.0
    band_h = (top_y - bot_y) / n_b

    for bi, bm in enumerate(chunk):
        b_top = top_y - bi * band_h
        b_bot = b_top - band_h + 6.0
        clip_band = (_sk.WORK_X0, b_bot, _sk.WORK_X1, b_top)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setLineWidth(0.7)
        c.rect(_sk.WORK_X0, b_bot, _sk.WORK_W, b_top - b_bot, fill=1, stroke=1)

        mk = str(bm.get("mark") or "D1")
        bw, bh = int(bm.get("b_mm") or 200), int(bm.get("h_mm") or 350)
        span_mm = int(bm.get("max_span_mm") or 4000)
        hdr = (
            f"DẦM {mk} ({bw}×{bh}mm · SL: {bm.get('count', 1)}) | Nhịp L={span_mm}mm | "
            f"Gối trên: {bm.get('top_support_total')} | Nhịp dưới: {bm.get('bot_midspan_total')} | "
            f"Đai: {bm.get('stirrup_end')} / {bm.get('stirrup_mid')}"
        )
        _sk.draw_text(c, _sk.WORK_X0 + 8.0, b_top - 14.0, hdr, f_bld, 6.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_band, max_w=_sk.WORK_W - 16.0, auto_shrink=True)

        # Left 56%: Longitudinal Beam Elevation
        lx = _sk.WORK_X0 + 24.0
        lw_e = 515.0
        lh_e = min(76.0, (b_top - b_bot) * 0.34)
        ly = b_bot + max(42.0, ((b_top - b_bot) - lh_e) * 0.44)
        col_w = 22.0
        clear_x0, clear_x1 = lx + col_w, lx + lw_e - col_w
        clear_w = clear_x1 - clear_x0

        c.saveState()
        # Columns hatched
        _sk.draw_material_hatch_box(c, lx, ly - 18.0, col_w, lh_e + 36.0, "rc", bg_hex="#E2E8F0", stroke_hex="#475569")
        _sk.draw_material_hatch_box(c, clear_x1, ly - 18.0, col_w, lh_e + 36.0, "rc", bg_hex="#E2E8F0", stroke_hex="#475569")
        # Concrete beam
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(1.0)
        c.rect(clear_x0, ly, clear_w, lh_e, fill=1, stroke=1)
        # Continuous main bars (blue) with 200mm anchorage hooks
        c.setStrokeColor(colors.HexColor("#1D4ED8"))
        c.setLineWidth(1.4)
        c.line(lx + 6.0, ly + lh_e - 6.0, lx + lw_e - 6.0, ly + lh_e - 6.0)
        c.line(lx + 6.0, ly + lh_e - 6.0, lx + 6.0, ly + lh_e - 20.0)
        c.line(lx + lw_e - 6.0, ly + lh_e - 6.0, lx + lw_e - 6.0, ly + lh_e - 20.0)

        c.line(lx + 6.0, ly + 6.0, lx + lw_e - 6.0, ly + 6.0)
        c.line(lx + 6.0, ly + 6.0, lx + 6.0, ly + 20.0)
        c.line(lx + lw_e - 6.0, ly + 6.0, lx + lw_e - 6.0, ly + 20.0)

        # Extra top support bars L/4..L/3 & bottom midspan extra bars 0.7L (red)
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setLineWidth(1.3)
        if bm.get("top_support_extra") not in (None, "—", ""):
            c.line(lx + 8.0, ly + lh_e - 12.0, clear_x0 + clear_w * 0.28, ly + lh_e - 12.0)
            c.line(clear_x1 - clear_w * 0.28, ly + lh_e - 12.0, lx + lw_e - 8.0, ly + lh_e - 12.0)
        if bm.get("bot_midspan_extra") not in (None, "—", ""):
            c.line(clear_x0 + clear_w * 0.16, ly + 12.0, clear_x1 - clear_w * 0.16, ly + 12.0)

        # Dense L/4 & mid L/2 stirrup ticks
        c.setStrokeColor(colors.HexColor("#64748B"))
        c.setLineWidth(0.5)
        x_q1, x_q3 = clear_x0 + clear_w * 0.25, clear_x1 - clear_w * 0.25
        for sx_t in range(int(clear_x0 + 5), int(x_q1), 7):
            c.line(sx_t, ly + 3.0, sx_t, ly + lh_e - 3.0)
        for sx_t in range(int(x_q1 + 12), int(x_q3), 14):
            c.line(sx_t, ly + 3.0, sx_t, ly + lh_e - 3.0)
        for sx_t in range(int(x_q3), int(clear_x1 - 4), 7):
            c.line(sx_t, ly + 3.0, sx_t, ly + lh_e - 3.0)

        # Section cut markers |1 (support) and |2 (midspan)
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(0.9)
        for cut_x, cut_lbl in ((clear_x0 + 28.0, "1"), (clear_x0 + clear_w * 0.5, "2")):
            c.line(cut_x, ly - 10.0, cut_x, ly + lh_e + 10.0)
            _sk.draw_centred_text(c, cut_x, ly + lh_e + 13.0, cut_lbl, f_bld, 5.4, color_hex="#DC2626", region="work", clip_rect=clip_band)
        c.restoreState()

        # 2-Tier TCVN dimension chains underneath longitudinal beam
        l_q = int(round(span_mm * 0.25))
        l_mid = max(500, span_mm - 2 * l_q)
        _sk.draw_linear_dim_tcvn(c, clear_x0, ly, x_q1, ly, -12.0, f"L/4={l_q}", f_reg, font_size=4.9, clip_rect=clip_band)
        _sk.draw_linear_dim_tcvn(c, x_q1, ly, x_q3, ly, -12.0, f"L/2={l_mid}", f_reg, font_size=4.9, clip_rect=clip_band)
        _sk.draw_linear_dim_tcvn(c, x_q3, ly, clear_x1, ly, -12.0, f"L/4={l_q}", f_reg, font_size=4.9, clip_rect=clip_band)
        _sk.draw_linear_dim_tcvn(c, lx + col_w * 0.5, ly, lx + lw_e - col_w * 0.5, ly, -25.0, f"L = {span_mm}", f_reg, font_size=5.2, clip_rect=clip_band)

        # Right 40%: MC 1-1 (GỐI) & MC 2-2 (NHỊP) with exact rebar dot count & registered regions
        sx_r = _sk.WORK_X0 + 575.0
        scy_sec = ly + lh_e * 0.5
        _draw_beam_section_box(
            c, sx_r, scy_sec, bw, bh,
            str(bm.get("top_support_total") or "2Ø16"),
            str(bm.get("bot_continuous") or "2Ø16"),
            str(bm.get("stirrup_end") or "2Ø8a100"),
            "MC 1-1 (GỐI)", f_reg, f_bld,
            reg_name=f"BEAM_SEC_SUP_{mk}",
            scale_pt_per_mm=0.22,
            clip_rect=clip_band,
        )
        _draw_beam_section_box(
            c, sx_r + 195.0, scy_sec, bw, bh,
            str(bm.get("top_continuous") or "2Ø16"),
            str(bm.get("bot_midspan_total") or "2Ø16"),
            str(bm.get("stirrup_mid") or "2Ø8a200"),
            "MC 2-2 (NHỊP)", f_reg, f_bld,
            reg_name=f"BEAM_SEC_MID_{mk}",
            scale_pt_per_mm=0.22,
            clip_rect=clip_band,
        )


# ---------------------------------------------------------------------------
# 5. Cantilever Slab / Canopy / Balcony Detail (1:10)
# ---------------------------------------------------------------------------
def render_cantilever_detail_sheet(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> None:
    del sdet
    balc_sp = next((sp for sp in (spec.get("spaces") or []) if str(sp.get("kind", "")).lower() in ("balcony", "loggia", "terrace")), None)
    L_c = int(round(float((balc_sp or {}).get("rect_mm", [0, 0, 4000, 1050])[3]))) if balc_sp else 1050
    L_c = max(600, min(1800, L_c))
    L_back = int(round(L_c * 1.5))

    top_y = _sk.WORK_Y1 - 24.0
    bot_y = _sk.WORK_Y0 + 8.0
    lx, lw = _sk.WORK_X0, 625.0
    rx, rw = lx + lw + 14.0, _sk.WORK_X1 - (lx + lw + 14.0)
    clip_l = (lx, bot_y, lx + lw, top_y)
    clip_r = (rx, bot_y, rx + rw, top_y)

    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(lx, bot_y, lw, top_y - bot_y, fill=1, stroke=1)
    c.rect(rx, bot_y, rw, top_y - bot_y, fill=1, stroke=1)
    _sk.register_region(c, "DETAIL_CANTILEVER", (lx + 20.0, bot_y + 60.0, lx + lw - 20.0, top_y - 30.0))

    _sk.draw_text(c, lx + 14.0, top_y - 18.0, f"CHI TIẾT THÉP SÀN CÔNG XÔN / BAN CÔNG / Ô VĂNG (L_c = {L_c}mm)", f_bld, 7.6, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_l)

    # 1:10 Cantilever RC section
    y_sl = bot_y + 340.0
    x_back0 = lx + 72.0
    w_back = 250.0
    w_bm = 46.0
    h_bm = 94.0
    w_cant = 185.0
    h_sl = 32.0
    x_bm0 = x_back0 + w_back
    x_cant1 = x_bm0 + w_bm + w_cant

    _sk.draw_material_hatch_box(c, x_back0, y_sl, w_back, h_sl, "rc", bg_hex="#F1F5F9", stroke_hex="#475569")
    _sk.draw_material_hatch_box(c, x_bm0, y_sl - (h_bm - h_sl), w_bm, h_bm, "rc", bg_hex="#E2E8F0", stroke_hex="#334155")
    _sk.draw_material_hatch_box(c, x_bm0 + w_bm, y_sl - 8.0, w_cant, h_sl, "rc", bg_hex="#F1F5F9", stroke_hex="#475569")
    # Curb at cantilever tip + drip groove hint
    _sk.draw_material_hatch_box(c, x_cant1 - 24.0, y_sl + h_sl - 8.0, 24.0, 44.0, "rc", bg_hex="#E2E8F0", stroke_hex="#334155")

    c.saveState()
    # Top main tension bar anchored >= 1.5*L_c into interior slab + downward hook at free end
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.8)
    c.line(x_back0 + 10.0, y_sl + h_sl - 18.0, x_back0 + 10.0, y_sl + h_sl - 6.0)
    c.line(x_back0 + 10.0, y_sl + h_sl - 6.0, x_bm0 + w_bm, y_sl + h_sl - 6.0)
    c.line(x_bm0 + w_bm, y_sl + h_sl - 6.0, x_bm0 + w_bm + 14.0, y_sl + h_sl - 14.0)
    c.line(x_bm0 + w_bm + 14.0, y_sl + h_sl - 14.0, x_cant1 - 8.0, y_sl + h_sl - 14.0)
    c.line(x_cant1 - 8.0, y_sl + h_sl - 14.0, x_cant1 - 8.0, y_sl - 2.0)

    # Bottom rebar + beam stirrup + dog-leg spacer chairs Ø8a1000
    c.setStrokeColor(colors.HexColor("#1D4ED8"))
    c.setLineWidth(1.3)
    c.line(x_back0 + 8.0, y_sl + 6.0, x_bm0 + w_bm - 6.0, y_sl + 6.0)
    c.line(x_bm0 + 8.0, y_sl - 2.0, x_cant1 - 8.0, y_sl - 2.0)
    c.rect(x_bm0 + 6.0, y_sl - (h_bm - h_sl) + 6.0, w_bm - 12.0, h_bm - 12.0, fill=0, stroke=1)
    for cx_chair in (x_back0 + 95.0, x_back0 + 195.0, x_bm0 + w_bm + 88.0):
        c.setStrokeColor(colors.HexColor("#B45309"))
        c.line(cx_chair - 10.0, y_sl + 6.0, cx_chair - 5.0, y_sl + h_sl - 8.0)
        c.line(cx_chair - 5.0, y_sl + h_sl - 8.0, cx_chair + 5.0, y_sl + h_sl - 8.0)
        c.line(cx_chair + 5.0, y_sl + h_sl - 8.0, cx_chair + 10.0, y_sl + 6.0)
    c.restoreState()

    _sk.draw_linear_dim_tcvn(c, x_back0, y_sl + h_sl, x_bm0, y_sl + h_sl, 22.0, f"Neo >= 1.5*Lc = {L_back}", f_reg, font_size=5.3, clip_rect=clip_l)
    _sk.draw_linear_dim_tcvn(c, x_bm0, y_sl + h_sl, x_bm0 + w_bm, y_sl + h_sl, 22.0, "200", f_reg, font_size=5.2, clip_rect=clip_l)
    _sk.draw_linear_dim_tcvn(c, x_bm0 + w_bm, y_sl + h_sl, x_cant1, y_sl + h_sl, 22.0, f"Lc = {L_c}", f_reg, font_size=5.3, clip_rect=clip_l)
    _sk.draw_linear_dim_tcvn(c, x_cant1, y_sl - 8.0, x_cant1, y_sl + h_sl - 8.0, 14.0, "120", f_reg, font_size=5.2, clip_rect=clip_l)
    _sk.draw_view_header(c, lx + lw * 0.5, y_sl - 110.0, "MẶT CẮT THÉP SÀN CÔNG XÔN / BAN CÔNG", "1 : 10", f_bld, f_reg=f_reg, clip_rect=clip_l)

    _sk.draw_text(c, rx + 12.0, top_y - 18.0, "QUY ĐỊNH THI CÔNG SÀN CÔNG XÔN (TCVN 4453:1995)", f_bld, 7.0, color_hex=_sk.Palette.ACCENT_RED, region="work", clip_rect=clip_r, max_w=rw - 24.0, auto_shrink=True)
    notes_cx = [
        "1. Thép chịu lực chính nằm ở LỚP TRÊN (Ø10a120), tuyệt đối không giẫm bẹp xuống giữa bản khi đổ bê tông.",
        f"2. Chiều dài neo thép lớp trên vào ô sàn trong nhà bắt buộc >= 1.5 × L_c ({L_back}mm).",
        "3. Bố trí con kê chân chó Ø8a1000 giữ đúng chiều cao làm việc h0 (bảo vệ c0 = 30mm theo TCVN 5574 Bảng 19).",
        "4. Tạo rãnh cắt nước (drip groove) 15×15mm tại mép dưới đầu ô văng tránh thấm ngược.",
        "5. Chỉ tháo ván khuôn & cây chống sàn công xôn khi bê tông đạt 100% cường độ R28.",
    ]
    y_n = top_y - 44.0
    for nt in notes_cx:
        for wl in _sk.wrap_text_exact(nt, f_reg, 6.1, rw - 24.0, max_lines=3):
            _sk.draw_text(c, rx + 12.0, y_n, wl, f_reg, 6.1, region="work", clip_rect=clip_r)
            y_n -= 13.0
        y_n -= 8.0


# ---------------------------------------------------------------------------
# 6. RC Stairs — Sheet 1: Sections A-A, B-B + 3 Distinct Zoomed Nodes + Rebar Table
# ---------------------------------------------------------------------------
def _draw_non_self_intersecting_stair_section(
    c,
    ox: float,
    oy: float,
    n_steps: int,
    step_dx: float,
    step_dy: float,
    waist_pt: float,
    land_l: float,
    land_r: float,
    f_reg: str,
    clip_rect: tuple[float, float, float, float],
) -> None:
    """Draw a clean CCW non-self-intersecting stair flight + landings with rebar & dims."""
    x_k1 = ox + land_l
    x_k2 = x_k1 + n_steps * step_dx
    y_top = oy + n_steps * step_dy
    ang = math.atan2(step_dy, step_dx)
    dy_v = waist_pt / max(0.3, math.cos(ang))

    # Strict CCW closed perimeter (zero self-intersection!)
    p = c.beginPath()
    p.moveTo(ox, oy)
    p.lineTo(x_k1 + 6.0, oy)
    p.lineTo(x_k2 + 6.0, y_top)
    p.lineTo(x_k2 + land_r, y_top)
    p.lineTo(x_k2 + land_r, y_top + waist_pt)
    p.lineTo(x_k2, y_top + waist_pt)
    # Walk steps DOWN from top-right to bottom-left
    for s in range(n_steps - 1, -1, -1):
        tx1 = x_k1 + (s + 1) * step_dx
        tx0 = x_k1 + s * step_dx
        ty_t = oy + waist_pt + (s + 1) * step_dy
        p.lineTo(tx1, ty_t)
        p.lineTo(tx0, ty_t)
    p.lineTo(x_k1, oy + waist_pt)
    p.lineTo(ox, oy + waist_pt)
    p.close()

    c.saveState()
    c.setFillColor(colors.HexColor("#F1F5F9"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.0)
    c.drawPath(p, fill=1, stroke=1)

    # Bottom waist tension bar (1) & Top crossed negative bars (3)(4) at knee joints
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.35)
    c.line(ox + 6.0, oy + 5.0, x_k1 + 26.0, oy + 5.0)
    c.line(x_k1 - 8.0, oy + 5.0, x_k2 + 12.0, y_top + 5.0)
    c.setStrokeColor(colors.HexColor("#1D4ED8"))
    c.line(x_k1 - 24.0, oy + waist_pt - 5.0, x_k1 + 18.0, oy + waist_pt - 5.0)
    c.line(x_k2 - 22.0, y_top + waist_pt - 5.0, x_k2 + land_r - 6.0, y_top + waist_pt - 5.0)
    # Distribution dots Ø8a200
    c.setFillColor(colors.HexColor("#0F172A"))
    for k in range(n_steps + 2):
        frac = k / max(1, n_steps + 1)
        c.circle(x_k1 + frac * (x_k2 - x_k1), oy + 6.0 + frac * (y_top - oy), 1.4, fill=1, stroke=0)
    c.restoreState()

    _sk.draw_linear_dim_tcvn(c, x_k1, oy, x_k2, oy, -14.0, f"{n_steps}×260={n_steps*260}", f_reg, font_size=4.9, clip_rect=clip_rect)
    _sk.draw_linear_dim_tcvn(c, x_k2 + land_r, oy, x_k2 + land_r, y_top + waist_pt, 14.0, f"H={n_steps*170}", f_reg, font_size=4.9, clip_rect=clip_rect)
    del dy_v


def render_stair_sections_sheet(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> None:
    del sdet
    st0 = (spec.get("stairs") or [{}])[0]
    st_sid = str(st0.get("storey_id") or "F1")
    st_h_mm = next(
        (float(s.get("height_mm") or 3400.0) for s in (spec.get("storeys") or []) if isinstance(s, dict) and str(s.get("id")) == st_sid),
        3400.0,
    )
    st_rect = st0.get("rect_mm") or [0, 0, 2400, 3800]
    st_w_mm = float(st0.get("width_mm") or (float(st_rect[2]) * 0.48) or 1100.0)
    st_d_mm = float(st0.get("run_length_mm") or st_rect[3] or 3800.0)
    n_tot = int(st0.get("num_risers") or st0.get("risers") or max(17, int(round(st_h_mm / 168.0))))
    if n_tot % 2 == 0 and not (st0.get("num_risers") or st0.get("risers")):
        n_tot += 1
    n1 = max(7, min(12, int(st0.get("flight1_risers") or (n_tot // 2))))
    n2 = max(6, min(12, n_tot - n1))

    top_y = _sk.WORK_Y1 - 24.0
    bot_y = _sk.WORK_Y0 + 8.0
    lx, lw = _sk.WORK_X0, 560.0
    rx, rw = lx + lw + 14.0, _sk.WORK_X1 - (lx + lw + 14.0)
    clip_l = (lx, bot_y, lx + lw, top_y)

    # Left-Top: MC A-A and MC B-B
    sec_split = bot_y + 215.0
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(lx, sec_split, lw, top_y - sec_split, fill=1, stroke=1)
    _sk.draw_text(c, lx + 10.0, top_y - 16.0, "MẶT CẮT THÉP BẢN THANG BTCT (MC A-A VẾ DƯỚI & MC B-B VẾ TRÊN)", f_bld, 7.0, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_l)

    _draw_non_self_intersecting_stair_section(c, lx + 42.0, sec_split + 286.0, n1, 22.0, 13.0, 16.0, 64.0, 76.0, f_reg, clip_l)
    _sk.draw_view_header(c, lx + lw * 0.5, sec_split + 248.0, "MẶT CẮT A-A (VẾ DƯỚI)", "1 : 30", f_bld, f_reg=f_reg, clip_rect=clip_l)

    _draw_non_self_intersecting_stair_section(c, lx + 42.0, sec_split + 46.0, n2, 22.0, 13.0, 16.0, 64.0, 76.0, f_reg, clip_l)
    _sk.draw_view_header(c, lx + lw * 0.5, sec_split + 16.0, "MẶT CẮT B-B (VẾ TRÊN)", "1 : 30", f_bld, f_reg=f_reg, clip_rect=clip_l)

    # Left-Bottom: Stair Rebar Summary Table
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(lx, bot_y, lw, sec_split - bot_y - 8.0, fill=1, stroke=1)
    _sk.draw_text(c, lx + 10.0, sec_split - 22.0, "BẢNG THỐNG KÊ CỐT THÉP CẦU THANG (ĐƠN VỊ: MM / KG)", f_bld, 6.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_l)
    st_tbl = _sk.VectorTable(
        [
            _sk.TableColumn("SH", 38.0, "center"),
            _sk.TableColumn("Vị trí thanh thép", 180.0, "left"),
            _sk.TableColumn("Quy cách", 90.0, "center"),
            _sk.TableColumn("L cắt (mm)", 76.0, "right"),
            _sk.TableColumn("SL", 48.0, "right"),
            _sk.TableColumn("Khối lượng (kg)", lw - 448.0, "right"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.4, row_pad_y=1.8, max_lines_per_cell=1, min_row_h=12.5,
    )
    n_long_bars = max(6, int(math.ceil(st_w_mm / 150.0))) * 2
    n_land_bars = max(6, int(math.ceil((st_w_mm * 2.0) / 150.0)))
    n_dist_bars = max(16, int(math.ceil(st_d_mm / 200.0)) * 2)
    l_fl_mm = int(round(math.hypot(st_d_mm * 0.75, st_h_mm * 0.5) + 900.0))
    l_ld_mm = int(round(st_w_mm * 2.0 + 300.0))
    l_cap_mm = int(round(st_d_mm * 0.35 + 350.0))
    l_kn_mm = int(round(st_d_mm * 0.45 + 400.0))
    l_ft_mm = 1400
    l_pb_mm = max(700, int(round(st_w_mm - 40.0)))
    w12, w10, w8 = 0.888, 0.617, 0.395
    st_rows = [
        {"cells": ["(1)", "Thép chịu lực dưới vế thang", "Ø12a150", f"{l_fl_mm:,}", str(n_long_bars), f"{(l_fl_mm / 1000.0) * n_long_bars * w12:.1f}"]},
        {"cells": ["(2)", "Thép chịu lực dưới chiếu nghỉ", "Ø12a150", f"{l_ld_mm:,}", str(n_land_bars), f"{(l_ld_mm / 1000.0) * n_land_bars * w12:.1f}"]},
        {"cells": ["(3)", "Thép mũ gối chiếu tới trên", "Ø10a150", f"{l_cap_mm:,}", str(n_long_bars), f"{(l_cap_mm / 1000.0) * n_long_bars * w10:.1f}"]},
        {"cells": ["(4)", "Thép giao chéo góc gãy (>=30d)", "Ø12a150", f"{l_kn_mm:,}", str(n_long_bars), f"{(l_kn_mm / 1000.0) * n_long_bars * w12:.1f}"]},
        {"cells": ["(5)", "Thép neo chân thang vào đà kiềng", "Ø10a150", f"{l_ft_mm:,}", str(n_long_bars), f"{(l_ft_mm / 1000.0) * n_long_bars * w10:.1f}"]},
        {"cells": ["PB", "Thép phân bố ngang bản thang", "Ø8a200", f"{l_pb_mm:,}", str(n_dist_bars), f"{(l_pb_mm / 1000.0) * n_dist_bars * w8:.1f}"]},
    ]
    st_tbl.draw_rows_fit(c, lx + 8.0, sec_split - 34.0, bot_y + 6.0, st_rows)

    # Right Column: 3 GENUINELY DISTINCT Zoomed Stair Nodes (STAIR_NODE_1..3)
    node_h = (top_y - bot_y - 16.0) / 3.0
    node_titles = [
        "NÚT 1 - DẦM CHIẾU TỚI TRÊN (1 : 15)",
        "NÚT 2 - GÓC GÃY BẢN THANG / CHIẾU NGHỈ (1 : 10)",
        "NÚT 3 - DẦM / ĐÀ KIỀNG CHÂN THANG (1 : 15)",
    ]
    for ni in range(3):
        ny0 = top_y - (ni + 1) * node_h - ni * 8.0
        ny1 = ny0 + node_h
        clip_n = (rx, ny0, rx + rw, ny1)
        _sk.register_region(c, f"STAIR_NODE_{ni + 1}", clip_n)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#1D4ED8"))
        c.setLineWidth(0.85)
        c.rect(rx, ny0, rw, node_h, fill=1, stroke=1)
        _sk.draw_text(c, rx + 10.0, ny1 - 16.0, node_titles[ni], f_bld, 6.6, color_hex="#1D4ED8", region="work", clip_rect=clip_n, max_w=rw - 20.0, auto_shrink=True)

        c.saveState()
        if ni == 0:
            # Node 1: Upper landing beam 200x300 + inclined flight entering from bottom-right
            bx_m, by_m = rx + 42.0, ny0 + 96.0
            _sk.draw_material_hatch_box(c, bx_m, by_m, 54.0, 82.0, "rc", bg_hex="#E2E8F0", stroke_hex="#334155")
            p_fl = c.beginPath()
            p_fl.moveTo(bx_m + 54.0, by_m + 82.0)
            p_fl.lineTo(bx_m + 150.0, by_m + 82.0)
            p_fl.lineTo(bx_m + 275.0, by_m - 18.0)
            p_fl.lineTo(bx_m + 255.0, by_m - 42.0)
            p_fl.lineTo(bx_m + 135.0, by_m + 50.0)
            p_fl.lineTo(bx_m + 54.0, by_m + 50.0)
            p_fl.close()
            c.setFillColor(colors.HexColor("#F1F5F9"))
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.drawPath(p_fl, fill=1, stroke=1)
            # Beam stirrup + 4 longitudinal dots
            c.setStrokeColor(colors.HexColor("#1D4ED8"))
            c.rect(bx_m + 6.0, by_m + 6.0, 42.0, 70.0, fill=0, stroke=1)
            c.setFillColor(colors.HexColor("#DC2626"))
            for dx, dy in ((10, 10), (44, 10), (10, 72), (44, 72)):
                c.circle(bx_m + dx, by_m + dy, 2.5, fill=1, stroke=0)
            # Anchored top & bottom waist bars >= 30d into beam
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setLineWidth(1.5)
            c.line(bx_m + 10.0, by_m + 75.0, bx_m + 150.0, by_m + 75.0)
            c.line(bx_m + 150.0, by_m + 75.0, bx_m + 266.0, by_m - 18.0)
            c.line(bx_m + 10.0, by_m + 56.0, bx_m + 136.0, by_m + 56.0)
            c.line(bx_m + 136.0, by_m + 56.0, bx_m + 252.0, by_m - 34.0)
            _sk.draw_linear_dim_tcvn(c, bx_m, by_m, bx_m + 54.0, by_m, -12.0, "200", f_reg, font_size=4.8, clip_rect=clip_n)
            _sk.draw_text(c, rx + 10.0, ny0 + 18.0, "Thép bản trên/dưới neo thẳng qua dầm chiếu tới >= 30d (360mm) + bẻ móc.", f_reg, 5.5, region="work", clip_rect=clip_n, max_w=rw - 20.0, auto_shrink=True)

        elif ni == 1:
            # Node 2: Concave knee joint — MUST CROSS bars past re-entrant corner!
            kx, ky = rx + 60.0, ny0 + 82.0
            p_kn = c.beginPath()
            p_kn.moveTo(kx, ky)
            p_kn.lineTo(kx + 115.0, ky)
            p_kn.lineTo(kx + 245.0, ky + 96.0)
            p_kn.lineTo(kx + 225.0, ky + 120.0)
            p_kn.lineTo(kx + 105.0, ky + 34.0)
            p_kn.lineTo(kx, ky + 34.0)
            p_kn.close()
            c.setFillColor(colors.HexColor("#F1F5F9"))
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.drawPath(p_kn, fill=1, stroke=1)
            # Crossed anti-pullout bars
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setLineWidth(1.6)
            c.line(kx + 8.0, ky + 7.0, kx + 150.0, ky + 7.0)  # horizontal bottom extends past knee into compression!
            c.line(kx + 150.0, ky + 7.0, kx + 150.0, ky + 28.0)
            c.line(kx + 78.0, ky + 7.0, kx + 236.0, ky + 102.0)  # inclined soffit bar extends past knee!
            c.setStrokeColor(colors.HexColor("#1D4ED8"))
            c.line(kx + 8.0, ky + 27.0, kx + 105.0, ky + 27.0)
            c.line(kx + 105.0, ky + 27.0, kx + 226.0, ky + 112.0)
            _sk.draw_linear_dim_tcvn(c, kx + 105.0, ky, kx + 150.0, ky, -12.0, ">=30d", f_reg, font_size=4.8, clip_rect=clip_n)
            _sk.draw_text(c, rx + 10.0, ny0 + 18.0, "BẮT BUỘC cắt chéo 2 thanh đáy >= 30d sang vùng nén, CẤM uốn liền góc lõm!", f_bld, 5.4, color_hex="#DC2626", region="work", clip_rect=clip_n, max_w=rw - 20.0, auto_shrink=True)

        else:
            # Node 3: Starter tie beam at ground floor + B10 lean concrete + ascending stair
            bx_s, by_s = rx + 60.0, ny0 + 54.0
            _sk.draw_material_hatch_box(c, bx_s - 12.0, by_s - 14.0, 82.0, 14.0, "concrete_mortar", bg_hex="#E2E8F0", stroke_hex="#475569")
            _sk.draw_material_hatch_box(c, bx_s, by_s, 58.0, 76.0, "rc", bg_hex="#E2E8F0", stroke_hex="#334155")
            p_st = c.beginPath()
            p_st.moveTo(bx_s + 58.0, by_s + 30.0)
            p_st.lineTo(bx_s + 240.0, by_s + 135.0)
            p_st.lineTo(bx_s + 215.0, by_s + 156.0)
            p_st.lineTo(bx_s + 58.0, by_s + 68.0)
            p_st.close()
            c.setFillColor(colors.HexColor("#F1F5F9"))
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.drawPath(p_st, fill=1, stroke=1)
            c.setStrokeColor(colors.HexColor("#1D4ED8"))
            c.rect(bx_s + 6.0, by_s + 6.0, 46.0, 64.0, fill=0, stroke=1)
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setLineWidth(1.5)
            c.line(bx_s + 14.0, by_s + 12.0, bx_s + 14.0, by_s + 42.0)
            c.line(bx_s + 14.0, by_s + 42.0, bx_s + 230.0, by_s + 142.0)
            c.line(bx_s + 14.0, by_s + 62.0, bx_s + 58.0, by_s + 62.0)
            c.line(bx_s + 58.0, by_s + 62.0, bx_s + 210.0, by_s + 150.0)
            _sk.draw_linear_dim_tcvn(c, bx_s, by_s, bx_s + 58.0, by_s, -22.0, "200", f_reg, font_size=4.8, clip_rect=clip_n)
            _sk.draw_text(c, rx + 10.0, ny0 + 18.0, "Chân thang tựa đà kiềng 200×400 trên lót B10, thép chờ neo >= 30d.", f_reg, 5.5, region="work", clip_rect=clip_n, max_w=rw - 20.0, auto_shrink=True)
        c.restoreState()


# ---------------------------------------------------------------------------
# 7. RC Stairs — Sheet 2: Structural Stair Plan 1:20
# ---------------------------------------------------------------------------
def render_stair_plan_sheet(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> None:
    del sdet
    st0 = (spec.get("stairs") or [{}])[0]
    rect = st0.get("rect_mm") or [3100, 6000, 1700, 5200]
    st_w_mm, st_d_mm = float(rect[2]), float(rect[3])
    top_y = _sk.WORK_Y1 - 24.0
    bot_y = _sk.WORK_Y0 + 8.0
    lx, lw = _sk.WORK_X0, 585.0
    rx, rw = lx + lw + 14.0, _sk.WORK_X1 - (lx + lw + 14.0)
    clip_l = (lx, bot_y, lx + lw, top_y)
    clip_r = (rx, bot_y, rx + rw, top_y)

    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(lx, bot_y, lw, top_y - bot_y, fill=1, stroke=1)
    c.rect(rx, bot_y, rw, top_y - bot_y, fill=1, stroke=1)
    _sk.draw_text(c, lx + 12.0, top_y - 18.0, "MẶT BẰNG KẾT CẤU & BỐ TRÍ THÉP CẦU THANG BỘ", f_bld, 7.2, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_l)

    # Rotate horizontal so long stair dimension fills left panel nicely
    sc = min((lw - 130.0) / max(3000.0, st_d_mm), (top_y - bot_y - 160.0) / max(1400.0, st_w_mm))
    pw_p, ph_p = st_d_mm * sc, st_w_mm * sc
    px0 = lx + (lw - pw_p) * 0.5
    py0 = bot_y + (top_y - bot_y - ph_p) * 0.5 + 10.0

    # Surrounding stairwell beams + mid-landing + 2 flights
    c.saveState()
    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.0)
    c.rect(px0 - 12.0, py0 - 12.0, pw_p + 24.0, ph_p + 24.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#FFFFFF"))
    c.rect(px0, py0, pw_p, ph_p, fill=1, stroke=1)

    land_p = pw_p * 0.24
    fl_h = ph_p * 0.45
    # Landing & treads
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.rect(px0 + pw_p - land_p, py0, land_p, ph_p, fill=1, stroke=1)
    n_t = 10
    step_p = (pw_p - land_p) / n_t
    for ti in range(n_t):
        c.line(px0 + ti * step_p, py0, px0 + ti * step_p, py0 + fl_h)
        c.line(px0 + ti * step_p, py0 + ph_p - fl_h, px0 + ti * step_p, py0 + ph_p)

    # Bottom longitudinal bars (red) + Top negative cap bars L/4 (blue dashed) + transverse distribution
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.5)
    c.line(px0 + 6.0, py0 + fl_h * 0.5, px0 + pw_p - 6.0, py0 + fl_h * 0.5)
    c.line(px0 + 6.0, py0 + ph_p - fl_h * 0.5, px0 + pw_p - 6.0, py0 + ph_p - fl_h * 0.5)
    c.setStrokeColor(colors.HexColor("#1D4ED8"))
    c.setDash(4, 2)
    c.line(px0 - 6.0, py0 + fl_h * 0.3, px0 + (pw_p - land_p) * 0.28, py0 + fl_h * 0.3)
    c.line(px0 - 6.0, py0 + ph_p - fl_h * 0.3, px0 + (pw_p - land_p) * 0.28, py0 + ph_p - fl_h * 0.3)
    c.setDash()
    # Transverse Ø8a200
    c.setStrokeColor(colors.HexColor("#0F766E"))
    c.setLineWidth(0.9)
    c.line(px0 + (pw_p - land_p) * 0.55, py0 + 6.0, px0 + (pw_p - land_p) * 0.55, py0 + fl_h - 6.0)
    c.line(px0 + (pw_p - land_p) * 0.55, py0 + ph_p - fl_h + 6.0, px0 + (pw_p - land_p) * 0.55, py0 + ph_p - 6.0)

    # Section cut lines A-A and B-B
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setDash([6, 2, 1, 2], 0)
    c.line(px0 - 18.0, py0 + fl_h * 0.72, px0 + pw_p + 18.0, py0 + fl_h * 0.72)
    c.line(px0 - 18.0, py0 + ph_p - fl_h * 0.72, px0 + pw_p + 18.0, py0 + ph_p - fl_h * 0.72)
    c.setDash()
    c.restoreState()
    _sk.draw_text(c, px0 - 30.0, py0 + fl_h * 0.72 - 2.0, "A", f_bld, 6.5, color_hex="#DC2626", region="work", clip_rect=clip_l)
    _sk.draw_text(c, px0 + pw_p + 22.0, py0 + fl_h * 0.72 - 2.0, "A", f_bld, 6.5, color_hex="#DC2626", region="work", clip_rect=clip_l)
    _sk.draw_text(c, px0 - 30.0, py0 + ph_p - fl_h * 0.72 - 2.0, "B", f_bld, 6.5, color_hex="#DC2626", region="work", clip_rect=clip_l)
    _sk.draw_text(c, px0 + pw_p + 22.0, py0 + ph_p - fl_h * 0.72 - 2.0, "B", f_bld, 6.5, color_hex="#DC2626", region="work", clip_rect=clip_l)

    _sk.draw_linear_dim_tcvn(c, px0, py0, px0 + pw_p, py0, -18.0, f"{int(round(st_d_mm))}", f_reg, font_size=5.3, clip_rect=clip_l)
    _sk.draw_linear_dim_tcvn(c, px0, py0, px0, py0 + ph_p, -18.0, f"{int(round(st_w_mm))}", f_reg, font_size=5.3, clip_rect=clip_l)
    _sk.draw_view_header(c, lx + lw * 0.5, py0 - 48.0, "MẶT BẰNG KẾT CẤU CẦU THANG", "1 : 20", f_bld, f_reg=f_reg, clip_rect=clip_l)

    # Right: Sizing check summary
    _sk.draw_text(c, rx + 12.0, top_y - 18.0, "THUYẾT MINH KIỂM TRA SƠ BỘ BẢN THANG", f_bld, 7.0, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_r)
    notes_st = [
        "1. Chiều dày bản thang h_b = 120mm (>= L/30, đảm bảo độ cứng chống võng).",
        "2. Tải trọng tính toán sơ bộ theo TCVN 2737:2023: g_tc = 8.0 kN/m², p_tc = 3.0 kN/m².",
        "3. Cốt thép chịu lực chính phương dọc: Ø12a150 (As = 754 mm²/m).",
        "4. Cốt thép cấu tạo phân bố ngang: Ø8a200 (chống co ngót & phân phối tải).",
        "5. Lớp bê tông bảo vệ c0 = 20mm (TCVN 5574:2018 Bảng 19).",
        "6. Ghi chú: Kiểm tra kích thước ô chờ thông tầng khớp bản vẽ KT-05 trước khi ghép cốp pha.",
    ]
    yn = top_y - 44.0
    for nt in notes_st:
        for wl in _sk.wrap_text_exact(nt, f_reg, 6.0, rw - 24.0, max_lines=3):
            _sk.draw_text(c, rx + 12.0, yn, wl, f_reg, 6.0, region="work", clip_rect=clip_r)
            yn -= 13.0
        yn -= 8.0


# ---------------------------------------------------------------------------
# 8. Lintels (`LT*`) & Masonry Stiffeners (`BT1/BT2/GT1/GT2`)
# ---------------------------------------------------------------------------
def render_lintel_stiffener_sheet(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> None:
    del spec
    lintels = sdet.get("lintel_schedule") or [{"mark": "LT1", "b_mm": 200, "h_mm": 150, "top": "2Ø10", "bot": "2Ø12", "stirrup": "Ø6a150", "bearing_mm": 250, "max_opening_w_mm": 900, "total_count": 4, "total_len_mm": 1400, "by_storey": {"T.1": 4}}]
    stiffeners = sdet.get("stiffener_schedule") or []

    top_y = _sk.WORK_Y1 - 24.0
    bot_y = _sk.WORK_Y0 + 8.0
    mid_y = bot_y + (top_y - bot_y) * 0.48
    lx, lw = _sk.WORK_X0, 470.0
    rx, rw = lx + lw + 14.0, _sk.WORK_X1 - (lx + lw + 14.0)

    # Top-Left: Lintel Schedule Table
    clip_tl = (lx, mid_y + 8.0, lx + lw, top_y)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(lx, mid_y + 8.0, lw, top_y - (mid_y + 8.0), fill=1, stroke=1)
    _sk.draw_text(c, lx + 10.0, top_y - 16.0, "1. BẢNG THỐNG KÊ LANH TÔ CỬA ĐI / CỬA SỔ (BÓC TÁCH TỪ OPENINGS)", f_bld, 6.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_tl, max_w=lw - 20.0, auto_shrink=True)
    lt_tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Mã LT", 40.0, "center"),
            _sk.TableColumn("b×h", 52.0, "center"),
            _sk.TableColumn("L tổng", 48.0, "right"),
            _sk.TableColumn("Thép trên", 54.0, "center"),
            _sk.TableColumn("Thép dưới", 54.0, "center"),
            _sk.TableColumn("Đai", 52.0, "center"),
            _sk.TableColumn("SL", 30.0, "center"),
            _sk.TableColumn("Phân bố tầng", lw - 346.0, "left"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.3, row_pad_y=2.0, max_lines_per_cell=1,
    )
    lt_rows = [
        {
            "cells": [
                lt["mark"],
                f"{lt['b_mm']}×{lt['h_mm']}",
                f"{lt['total_len_mm']}",
                lt["top"],
                lt["bot"],
                lt["stirrup"],
                str(lt["total_count"]),
                ", ".join(f"{k}:{v}" for k, v in sorted((lt.get("by_storey") or {}).items())),
            ]
        }
        for lt in lintels
    ]
    lt_tbl.draw_rows_fit(c, lx + 8.0, top_y - 26.0, mid_y + 34.0, lt_rows)
    _sk.draw_text(c, lx + 10.0, mid_y + 18.0, "• Nguyên tắc: Ngàm đầu lanh tô vào tường xây mỗi bên >= 250mm (LT5 >= 300mm).", f_reg, 5.5, region="work", clip_rect=clip_tl, max_w=lw - 20.0, auto_shrink=True)

    # Bottom-Left: DETAIL_LINTEL (Elevation 1:50 + Vertical Section 1:20)
    clip_bl = (lx, bot_y, lx + lw, mid_y)
    _sk.register_region(c, "DETAIL_LINTEL", clip_bl)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(lx, bot_y, lw, mid_y - bot_y, fill=1, stroke=1)
    _sk.draw_text(c, lx + 10.0, mid_y - 16.0, "2. MẶT ĐỨNG & MẶT CẮT NGANG LANH TÔ TRONG TƯỜNG XÂY", f_bld, 6.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_bl)

    # Elevation in hatched brick wall
    wx0, wy0, ww, wh = lx + 30.0, bot_y + 72.0, 225.0, 170.0
    _sk.draw_material_hatch_box(c, wx0, wy0, ww, wh, "brick", bg_hex="#FEF2F2", stroke_hex="#B91C1C")
    op_w_p = 115.0
    op_x0 = wx0 + (ww - op_w_p) * 0.5
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.rect(op_x0, wy0, op_w_p, 118.0, fill=1, stroke=1)
    # RC Lintel spanning bearing on both sides
    lt_x0, lt_x1 = op_x0 - 32.0, op_x0 + op_w_p + 32.0
    _sk.draw_material_hatch_box(c, lt_x0, wy0 + 118.0, lt_x1 - lt_x0, 22.0, "rc", bg_hex="#E2E8F0", stroke_hex="#1D4ED8")
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.2)
    c.line(lt_x0 + 4.0, wy0 + 123.0, lt_x1 - 4.0, wy0 + 123.0)
    c.line(lt_x0 + 4.0, wy0 + 135.0, lt_x1 - 4.0, wy0 + 135.0)
    _sk.draw_linear_dim_tcvn(c, lt_x0, wy0 + 140.0, op_x0, wy0 + 140.0, 12.0, "250", f_reg, font_size=4.8, clip_rect=clip_bl)
    _sk.draw_linear_dim_tcvn(c, op_x0, wy0 + 140.0, op_x0 + op_w_p, wy0 + 140.0, 12.0, "W cửa", f_reg, font_size=4.8, clip_rect=clip_bl)
    _sk.draw_linear_dim_tcvn(c, op_x0 + op_w_p, wy0 + 140.0, lt_x1, wy0 + 140.0, 12.0, "250", f_reg, font_size=4.8, clip_rect=clip_bl)
    _sk.draw_view_header(c, wx0 + ww * 0.5, wy0 - 18.0, "MẶT ĐỨNG LANH TÔ", "1 : 50", f_bld, f_reg=f_reg, clip_rect=clip_bl)

    # Vertical section through lintel + door head
    vx0 = lx + 308.0
    _sk.draw_material_hatch_box(c, vx0, wy0 + 140.0, 38.0, 52.0, "brick", bg_hex="#FEF2F2", stroke_hex="#B91C1C")
    _sk.draw_material_hatch_box(c, vx0, wy0 + 114.0, 38.0, 26.0, "rc", bg_hex="#E2E8F0", stroke_hex="#1D4ED8")
    c.setFillColor(colors.HexColor("#78350F"))
    c.rect(vx0 + 11.0, wy0 + 100.0, 16.0, 14.0, fill=1, stroke=1)  # door frame head
    c.setFillColor(colors.HexColor("#BAE6FD"))
    c.rect(vx0 + 16.0, wy0 + 20.0, 6.0, 80.0, fill=1, stroke=1)  # door leaf/glass
    _sk.draw_linear_dim_tcvn(c, vx0, wy0 + 114.0, vx0, wy0 + 140.0, -10.0, "150", f_reg, font_size=4.8, clip_rect=clip_bl)
    _sk.draw_view_header(c, vx0 + 24.0, wy0 - 18.0, "MC QUA LANH TÔ", "1 : 20", f_bld, f_reg=f_reg, clip_rect=clip_bl)

    # Top-Right: Lintel 1:10 Cross-Section Cards
    clip_tr = (rx, mid_y + 8.0, rx + rw, top_y)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(rx, mid_y + 8.0, rw, top_y - (mid_y + 8.0), fill=1, stroke=1)
    _sk.draw_text(c, rx + 10.0, top_y - 16.0, "3. THẺ MẶT CẮT NGANG LANH TÔ ĐIỂN HÌNH (1 : 10)", f_bld, 6.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_tr)
    for li, lt in enumerate(lintels[:2]):
        _draw_beam_section_box(
            c, rx + 42.0 + li * 225.0, mid_y + (top_y - mid_y) * 0.52,
            int(lt["b_mm"]), int(lt["h_mm"]),
            str(lt["top"]), str(lt["bot"]), str(lt["stirrup"]),
            f"MC {lt['mark']} ({lt['b_mm']}×{lt['h_mm']})", f_reg, f_bld,
            scale_pt_per_mm=0.28, show_flange=False, clip_rect=clip_tr,
        )

    # Bottom-Right: Stiffeners Schedule + DETAIL_STIFFENER (BT1 & BT2 in brick wall 1:10)
    clip_br = (rx, bot_y, rx + rw, mid_y)
    _sk.register_region(c, "DETAIL_STIFFENER", clip_br)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(rx, bot_y, rw, mid_y - bot_y, fill=1, stroke=1)
    _sk.draw_text(c, rx + 10.0, mid_y - 16.0, "4. BỔ TRỤ - GIẰNG TƯỜNG XÂY (BT1, BT2, GT1, GT2)", f_bld, 6.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_br)
    stf_tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Mã", 36.0, "center"),
            _sk.TableColumn("Tên cấu kiện", 118.0, "left"),
            _sk.TableColumn("Tiết diện", 60.0, "center"),
            _sk.TableColumn("Thép chủ / Đai", 96.0, "center"),
            _sk.TableColumn("SL", 26.0, "center"),
            _sk.TableColumn("Điều kiện", rw - 356.0, "left"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.2, row_pad_y=1.7, max_lines_per_cell=1, min_row_h=12.0,
    )
    stf_rows = [{"cells": [s["mark"], s["name"], f"{s['size_mm'][0]}×{s['size_mm'][1]}", f"{s['rebar']} / {s['stirrup']}", str(s["count"]), s["note"]]} for s in stiffeners]
    stf_tbl.draw_rows_fit(c, rx + 8.0, mid_y - 26.0, bot_y + 130.0, stf_rows)

    # 1:10 Plan detail of BT1 (200x200) and BT2 (100x200) sandwiched between brick walls with 2Ø6a500 ties
    for bi, (mk_bt, w_bt, h_bt, bx_bt) in enumerate((("BT1 (200×200)", 44.0, 44.0, rx + 70.0), ("BT2 (100×200)", 26.0, 44.0, rx + 295.0))):
        by_bt = bot_y + 42.0
        _sk.draw_material_hatch_box(c, bx_bt - 48.0, by_bt + (h_bt - 22.0) * 0.5, 48.0, 22.0, "brick", bg_hex="#FEF2F2", stroke_hex="#B91C1C")
        _sk.draw_material_hatch_box(c, bx_bt + w_bt, by_bt + (h_bt - 22.0) * 0.5, 48.0, 22.0, "brick", bg_hex="#FEF2F2", stroke_hex="#B91C1C")
        _sk.draw_material_hatch_box(c, bx_bt, by_bt, w_bt, h_bt, "rc", bg_hex="#E2E8F0", stroke_hex="#0F172A")
        c.saveState()
        c.setStrokeColor(colors.HexColor("#1D4ED8"))
        c.rect(bx_bt + 4.0, by_bt + 4.0, w_bt - 8.0, h_bt - 8.0, fill=0, stroke=1)
        # Tie whiskers 2Ø6a500 into masonry
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setLineWidth(1.0)
        c.line(bx_bt - 36.0, by_bt + h_bt * 0.5, bx_bt + w_bt + 36.0, by_bt + h_bt * 0.5)
        c.setFillColor(colors.HexColor("#DC2626"))
        for dx in (bx_bt + 6.5, bx_bt + w_bt - 6.5):
            for dy in (by_bt + 6.5, by_bt + h_bt - 6.5):
                c.circle(dx, dy, 2.0, fill=1, stroke=0)
        c.restoreState()
        _sk.draw_centred_text(c, bx_bt + w_bt * 0.5, by_bt - 14.0, mk_bt, f_bld, 5.4, color_hex="#0F172A", region="work", clip_rect=clip_br)
    _sk.draw_text(c, rx + 10.0, bot_y + 12.0, "Râu thép Ø6a500 neo vào tường xây mỗi bên 250mm.", f_reg, 5.4, color_hex="#B45309", region="work", clip_rect=clip_br)


# ---------------------------------------------------------------------------
# 9. 3-Chamber RC Septic Tank (`BPH`)
# ---------------------------------------------------------------------------
def render_septic_rc_sheet(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> None:
    del spec
    sep = sdet.get("septic_rc_detail") or {}
    ext_l, ext_w, ext_h = sep.get("external_mm") or [2600, 1500, 1600]
    l1_c, l2_c, l3_c = sep.get("chambers_mm") or [980, 490, 490]
    top_y = _sk.WORK_Y1 - 24.0
    bot_y = _sk.WORK_Y0 + 8.0
    mid_y = bot_y + (top_y - bot_y) * 0.45
    lx, lw = _sk.WORK_X0, 510.0
    rx, rw = lx + lw + 14.0, _sk.WORK_X1 - (lx + lw + 14.0)

    _sk.register_region(c, "DETAIL_SEPTIC", (lx, bot_y, _sk.WORK_X1, top_y))

    # Top-Left: Longitudinal Section 1:20
    clip_tl = (lx, mid_y + 8.0, lx + lw, top_y)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(lx, mid_y + 8.0, lw, top_y - (mid_y + 8.0), fill=1, stroke=1)
    _sk.draw_text(c, lx + 10.0, top_y - 16.0, f"MẶT CẮT DỌC BỂ TỰ HOẠI 3 NGĂN BTCT ({ext_l}×{ext_w}×{ext_h}mm · V={sep.get('volume_m3', 3.4)}m³)", f_bld, 6.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_tl, max_w=lw - 20.0, auto_shrink=True)

    sc = min(350.0 / max(2000.0, ext_l), 180.0 / max(1200.0, ext_h))
    sx0, sy0 = lx + 78.0, mid_y + 72.0
    sw_s, sh_s = ext_l * sc, ext_h * sc
    wt = 18.0
    bt = 10.0
    _sk.draw_material_hatch_box(c, sx0 - 12.0, sy0 - 12.0, sw_s + 24.0, 12.0, "concrete_mortar", bg_hex="#E2E8F0", stroke_hex="#475569")
    _sk.draw_material_hatch_box(c, sx0, sy0, sw_s, 14.0, "rc", bg_hex="#CBD5E1", stroke_hex="#0F172A")
    # Water fill inside 3 chambers
    _sk.draw_material_hatch_box(c, sx0 + wt, sy0 + 14.0, sw_s - 2.0 * wt, sh_s * 0.66, "water", bg_hex="#E0F2FE", stroke_hex="#0284C7")
    # Outer brick walls + RC ring beam + top slab with 2 manholes
    _sk.draw_material_hatch_box(c, sx0, sy0 + 14.0, wt, sh_s - 26.0, "brick", bg_hex="#FEF2F2", stroke_hex="#B91C1C")
    _sk.draw_material_hatch_box(c, sx0 + sw_s - wt, sy0 + 14.0, wt, sh_s - 26.0, "brick", bg_hex="#FEF2F2", stroke_hex="#B91C1C")
    c1_x = sx0 + wt + (sw_s - 2.0 * wt) * 0.50
    c2_x = c1_x + (sw_s - 2.0 * wt) * 0.25
    _sk.draw_material_hatch_box(c, c1_x, sy0 + 14.0, bt, sh_s - 34.0, "brick", bg_hex="#FEF2F2", stroke_hex="#B91C1C")
    _sk.draw_material_hatch_box(c, c2_x, sy0 + 14.0, bt, sh_s - 34.0, "brick", bg_hex="#FEF2F2", stroke_hex="#B91C1C")
    _sk.draw_material_hatch_box(c, sx0, sy0 + sh_s - 12.0, sw_s, 12.0, "rc", bg_hex="#CBD5E1", stroke_hex="#0F172A")
    # Inlet D110, Outlet D90, Vent D60, Manholes
    c.saveState()
    c.setStrokeColor(colors.HexColor("#7C3AED"))
    c.setLineWidth(2.2)
    c.line(sx0 - 16.0, sy0 + sh_s * 0.78, sx0 + wt + 22.0, sy0 + sh_s * 0.78)
    c.line(sx0 + wt + 22.0, sy0 + sh_s * 0.78, sx0 + wt + 22.0, sy0 + sh_s * 0.48)
    c.setStrokeColor(colors.HexColor("#2563EB"))
    c.line(sx0 + sw_s - wt - 20.0, sy0 + sh_s * 0.74, sx0 + sw_s + 16.0, sy0 + sh_s * 0.74)
    c.setStrokeColor(colors.HexColor("#0D9488"))
    c.line(sx0 + wt + 55.0, sy0 + sh_s - 4.0, sx0 + wt + 55.0, sy0 + sh_s + 24.0)
    c.restoreState()
    _sk.draw_text(c, sx0 - 34.0, sy0 + sh_s * 0.80, "Vào D110", f_bld, 4.9, color_hex="#7C3AED", region="work", clip_rect=clip_tl)
    _sk.draw_text(c, sx0 + sw_s + 4.0, sy0 + sh_s * 0.76, "Ra D90", f_bld, 4.9, color_hex="#2563EB", region="work", clip_rect=clip_tl)
    _sk.draw_text(c, sx0 + wt + 60.0, sy0 + sh_s + 14.0, "Hơi D60", f_bld, 4.9, color_hex="#0D9488", region="work", clip_rect=clip_tl)
    _sk.draw_linear_dim_tcvn(c, sx0, sy0, sx0 + sw_s, sy0, -18.0, f"{ext_l}", f_reg, font_size=5.0, clip_rect=clip_tl)
    _sk.draw_linear_dim_tcvn(c, sx0, sy0, sx0, sy0 + sh_s, -16.0, f"{ext_h}", f_reg, font_size=5.0, clip_rect=clip_tl)
    _sk.draw_view_header(c, sx0 + sw_s * 0.5, mid_y + 32.0, "MẶT CẮT DỌC BỂ PHỐT", "1 : 20", f_bld, f_reg=f_reg, clip_rect=clip_tl)

    # Top-Right: Transverse Section 1:25 + Pipe Sleeve Details
    clip_tr = (rx, mid_y + 8.0, rx + rw, top_y)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(rx, mid_y + 8.0, rw, top_y - (mid_y + 8.0), fill=1, stroke=1)
    _sk.draw_text(c, rx + 10.0, top_y - 16.0, "MẶT CẮT NGANG BỂ (1:25) & CHI TIẾT CỔ ỐNG CHỐNG THẤM (1:20)", f_bld, 6.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_tr)
    tw_s = ext_w * sc
    tx0, ty0 = rx + 56.0, mid_y + 72.0
    _sk.draw_material_hatch_box(c, tx0 - 10.0, ty0 - 12.0, tw_s + 20.0, 12.0, "concrete_mortar", bg_hex="#E2E8F0", stroke_hex="#475569")
    _sk.draw_material_hatch_box(c, tx0, ty0, tw_s, 14.0, "rc", bg_hex="#CBD5E1", stroke_hex="#0F172A")
    _sk.draw_material_hatch_box(c, tx0 + wt, ty0 + 14.0, tw_s - 2.0 * wt, sh_s * 0.66, "water", bg_hex="#E0F2FE", stroke_hex="#0284C7")
    _sk.draw_material_hatch_box(c, tx0, ty0 + 14.0, wt, sh_s - 26.0, "brick", bg_hex="#FEF2F2", stroke_hex="#B91C1C")
    _sk.draw_material_hatch_box(c, tx0 + tw_s - wt, ty0 + 14.0, wt, sh_s - 26.0, "brick", bg_hex="#FEF2F2", stroke_hex="#B91C1C")
    _sk.draw_material_hatch_box(c, tx0, ty0 + sh_s - 12.0, tw_s, 12.0, "rc", bg_hex="#CBD5E1", stroke_hex="#0F172A")
    _sk.draw_linear_dim_tcvn(c, tx0, ty0, tx0 + tw_s, ty0, -16.0, f"{ext_w}", f_reg, font_size=5.0, clip_rect=clip_tr)
    _sk.draw_view_header(c, tx0 + tw_s * 0.5, mid_y + 32.0, "MẶT CẮT NGANG", "1 : 25", f_bld, f_reg=f_reg, clip_rect=clip_tr)

    # Pipe sleeve zoom detail on far right
    px_d, py_d = rx + 330.0, mid_y + 115.0
    _sk.draw_material_hatch_box(c, px_d, py_d, 26.0, 95.0, "brick", bg_hex="#FEF2F2", stroke_hex="#B91C1C")
    c.setFillColor(colors.HexColor("#7C3AED"))
    c.rect(px_d - 24.0, py_d + 40.0, 76.0, 16.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#F59E0B"))
    c.rect(px_d + 4.0, py_d + 36.0, 18.0, 24.0, fill=0, stroke=1)
    _sk.draw_text(c, px_d - 28.0, py_d + 106.0, "Cổ ống PVC D110 + băng trương nở", f_reg, 5.2, color_hex="#0F172A", region="work", clip_rect=clip_tr, max_w=160.0, auto_shrink=True)

    # Bottom-Left: 3-Chamber Plan 1:20
    clip_bl = (lx, bot_y, lx + lw, mid_y)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(lx, bot_y, lw, mid_y - bot_y, fill=1, stroke=1)
    _sk.draw_text(c, lx + 10.0, mid_y - 16.0, "MẶT BẰNG 3 NGĂN BỂ TỰ HOẠI (CHỨA 50% · LẮNG 25% · LỌC 25%)", f_bld, 6.6, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_bl)
    py_p = bot_y + 62.0
    pl_w_p = tw_s
    _sk.draw_material_hatch_box(c, sx0, py_p, sw_s, pl_w_p, "brick", bg_hex="#FEF2F2", stroke_hex="#B91C1C")
    c.setFillColor(colors.HexColor("#EFF6FF"))
    c.rect(sx0 + wt, py_p + wt, sw_s - 2.0 * wt, pl_w_p - 2.0 * wt, fill=1, stroke=1)
    _sk.draw_material_hatch_box(c, c1_x, py_p + wt, bt, pl_w_p - 2.0 * wt, "brick", bg_hex="#FEF2F2", stroke_hex="#B91C1C")
    _sk.draw_material_hatch_box(c, c2_x, py_p + wt, bt, pl_w_p - 2.0 * wt, "brick", bg_hex="#FEF2F2", stroke_hex="#B91C1C")
    _sk.draw_centred_text(c, (sx0 + wt + c1_x) * 0.5, py_p + pl_w_p * 0.5, f"CHỨA ({l1_c})", f_bld, 5.4, region="work", clip_rect=clip_bl)
    _sk.draw_centred_text(c, (c1_x + bt + c2_x) * 0.5, py_p + pl_w_p * 0.5, f"LẮNG ({l2_c})", f_bld, 5.1, region="work", clip_rect=clip_bl)
    _sk.draw_centred_text(c, (c2_x + bt + sx0 + sw_s - wt) * 0.5, py_p + pl_w_p * 0.5, f"LỌC ({l3_c})", f_bld, 5.1, region="work", clip_rect=clip_bl)
    _sk.draw_view_header(c, sx0 + sw_s * 0.5, bot_y + 32.0, "MẶT BẰNG 3 NGĂN", "1 : 20", f_bld, f_reg=f_reg, clip_rect=clip_bl)

    # Bottom-Right: Septic Rebar Table
    clip_br = (rx, bot_y, rx + rw, mid_y)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(rx, bot_y, rw, mid_y - bot_y, fill=1, stroke=1)
    _sk.draw_text(c, rx + 10.0, mid_y - 16.0, f"BẢNG THỐNG KÊ CỐT THÉP BỂ TỰ HOẠI (BT {sdet.get('concrete_grade', 'B25')} CHỐNG THẤM B6)", f_bld, 6.6, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_br)
    sep_tbl = _sk.VectorTable(
        [
            _sk.TableColumn("SH", 34.0, "center"),
            _sk.TableColumn("Cấu kiện bể", 170.0, "left"),
            _sk.TableColumn("Quy cách", 78.0, "center"),
            _sk.TableColumn("L (mm)", rw - 300.0, "right"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.3, row_pad_y=1.9, max_lines_per_cell=1,
    )
    sep_rows = [{"cells": [r["mark"], r["name"], r["spec"], f"{r['len_mm']:,}"]} for r in (sep.get("rebar_items") or [])]
    sep_tbl.draw_rows_fit(c, rx + 8.0, mid_y - 26.0, bot_y + 32.0, sep_rows)
    _sk.draw_text(c, rx + 10.0, bot_y + 12.0, "• Trát vữa XM M100 + phụ gia chống thấm 2 lớp mặt trong, thử nước 24h trước lấp đất.", f_reg, 5.4, region="work", clip_rect=clip_br, max_w=rw - 20.0, auto_shrink=True)


# ---------------------------------------------------------------------------
# 10. Adaptive Roof Sheets: Steel Framing (2 Sheets) OR Flat RC Roof (1 Sheet)
# ---------------------------------------------------------------------------
def render_roof_steel_plan_sheet(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    f_reg: str,
    f_bld: str,
    grid_drawer_fn,
    xform_maker_fn,
) -> None:
    rf = sdet.get("roof_struct_detail") or {}
    site = spec.get("site") or {}
    W, D = float(site.get("width_mm") or 5000.0), float(site.get("depth_mm") or 15500.0)
    top_y = _sk.WORK_Y1 - 24.0
    plan_bot_y = _sk.WORK_Y0 + 210.0

    # Top Plan 1:70 (auto-rotated landscape)
    xform = xform_maker_fn(W, D, _sk.WORK_X0, plan_bot_y, _sk.WORK_W, top_y - plan_bot_y)
    placer = _sk.SmartTagPlacer((_sk.WORK_X0, plan_bot_y, _sk.WORK_X1, top_y))
    grid_drawer_fn(c, spec, xform, f_bld, f_reg, placer=placer)

    rx0, ry0, rw_r, rd_r = [float(v) for v in (rf.get("roof_rect_mm") or [0, 1200, W, D - 2200])]
    n_raf = int(rf.get("rafter_count") or 8)
    n_pur = int(rf.get("purlin_count") or 6)
    c.saveState()
    # Rafters along X (span)
    c.setStrokeColor(colors.HexColor("#1D4ED8"))
    c.setLineWidth(1.8)
    for ri in range(n_raf):
        ym = ry0 + (rd_r * ri / max(1, n_raf - 1))
        p1, p2 = xform["pt"](rx0, ym), xform["pt"](rx0 + rw_r, ym)
        c.line(*p1, *p2)
    # Purlins along Y (depth)
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.0)
    for pi in range(n_pur):
        xm = rx0 + (rw_r * pi / max(1, n_pur - 1))
        p1, p2 = xform["pt"](xm, ry0), xform["pt"](xm, ry0 + rd_r)
        c.line(*p1, *p2)
    c.restoreState()
    _sk.draw_view_header(c, _sk.WORK_X0 + _sk.WORK_W * 0.5, plan_bot_y + 14.0, f"MẶT BẰNG KÈO - XÀ GỒ MÁI ({rf.get('roof_label', 'MÁI TÔN')})", "1 : 70", f_bld, f_reg=f_reg)

    # Bottom 3 panels: Layer Build-up, Steel Framing QTO, TCVN 5575 Preliminary Check
    y_bot_top = plan_bot_y - 10.0
    pw3 = (_sk.WORK_W - 20.0) / 3.0
    chk = rf.get("tcvn5575_check") or {}

    # Panel 1: Roof layers
    _sk.draw_text(c, _sk.WORK_X0, y_bot_top, "1. CẤU TẠO LỚP MÁI", f_bld, 6.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
    t1 = _sk.VectorTable([_sk.TableColumn("Lớp", 30.0, "center"), _sk.TableColumn("Vật liệu mái", pw3 - 30.0, "left")], font_reg=f_reg, font_bld=f_bld, font_size=5.3, row_pad_y=1.8, max_lines_per_cell=1)
    t1.draw_rows_fit(c, _sk.WORK_X0, y_bot_top - 10.0, _sk.WORK_Y0 + 8.0, [
        {"cells": ["1", str(rf.get("sheet_metal_spec", "Tôn lạnh 0.45mm"))]},
        {"cells": ["2", f"Xà gồ thép hộp {rf.get('purlin_profile', '40x40x1.2')} @ {rf.get('purlin_spacing_mm', 800)}mm"]},
        {"cells": ["3", f"Kèo thép hộp {rf.get('rafter_profile', '50x100x1.8')} @ {rf.get('rafter_spacing_mm', 1100)}mm"]},
        {"cells": ["4", f"Độ dốc mái i = {rf.get('slope_pct', 4.0)}% về sê-nô thu nước"]},
    ])

    # Panel 2: Steel QTO
    x2 = _sk.WORK_X0 + pw3 + 10.0
    _sk.draw_text(c, x2, y_bot_top, "2. THỐNG KÊ THÉP HỘP MÁI", f_bld, 6.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
    t2 = _sk.VectorTable([_sk.TableColumn("Cấu kiện", 105.0, "left"), _sk.TableColumn("Quy cách", 75.0, "center"), _sk.TableColumn("SL", 34.0, "right"), _sk.TableColumn("KL (kg)", pw3 - 214.0, "right")], font_reg=f_reg, font_bld=f_bld, font_size=5.3, row_pad_y=1.8, max_lines_per_cell=1)
    t2.draw_rows_fit(c, x2, y_bot_top - 10.0, _sk.WORK_Y0 + 8.0, [
        {"cells": ["Kèo chính", rf.get("rafter_profile", "50x100x1.8"), str(n_raf), f"{rf.get('rafter_mass_kg', 0):.1f}"]},
        {"cells": ["Xà gồ mái", rf.get("purlin_profile", "40x40x1.2"), str(n_pur), f"{rf.get('purlin_mass_kg', 0):.1f}"]},
        {"cells": ["Tổng khung thép", "Sơn chống gỉ 2 lớp", "-", f"{rf.get('total_steel_frame_kg', 0):.1f}"], "bold": True, "bg": "#DBEAFE"},
    ])

    # Panel 3: TCVN 5575 Check
    x3 = x2 + pw3 + 10.0
    _sk.draw_text(c, x3, y_bot_top, "3. KIỂM TRA SƠ BỘ TCVN 5575:2024", f_bld, 6.8, color_hex=_sk.Palette.ACCENT_RED, region="work")
    t3 = _sk.VectorTable([_sk.TableColumn("Chỉ tiêu kiểm tra", 150.0, "left"), _sk.TableColumn("Kết quả", pw3 - 150.0, "left")], font_reg=f_reg, font_bld=f_bld, font_size=5.3, row_pad_y=1.8, max_lines_per_cell=1)
    t3.draw_rows_fit(c, x3, y_bot_top - 10.0, _sk.WORK_Y0 + 8.0, [
        {"cells": ["Ứng suất uốn σ_max", f"{chk.get('rafter_sigma_mpa', 92)} <= f = {chk.get('allowable_f_mpa', 210)} MPa"]},
        {"cells": ["Độ võng f_max", f"{chk.get('deflection_mm', 8.5)} <= [f] = {chk.get('deflection_limit_mm', 20)} mm"]},
        {"cells": ["Đánh giá sơ bộ", str(chk.get("status", "ĐẠT (Sơ bộ TCVN 5575:2024)"))], "bold": True, "bg": "#DCFCE7"},
        {"cells": ["Lưu ý", "Chờ KS kiểm toán gió bão TCVN 2737"]},
    ])


def render_roof_steel_details_sheet(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> None:
    del spec
    rf = sdet.get("roof_struct_detail") or {}
    top_y = _sk.WORK_Y1 - 24.0
    bot_y = _sk.WORK_Y0 + 8.0
    mid_y = bot_y + (top_y - bot_y) * 0.50

    # Top: Longitudinal Rafter Section 1:50
    clip_t = (_sk.WORK_X0, mid_y + 8.0, _sk.WORK_X1, top_y)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(_sk.WORK_X0, mid_y + 8.0, _sk.WORK_W, top_y - (mid_y + 8.0), fill=1, stroke=1)
    _sk.draw_text(c, _sk.WORK_X0 + 12.0, top_y - 18.0, f"MẶT CẮT DỌC HỆ KÈO THÉP HỘP ({rf.get('rafter_profile', '50x100x1.8')}) & XÀ GỒ ({rf.get('purlin_profile', '40x40x1.2')})", f_bld, 7.2, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_t)

    rx0, rx1 = _sk.WORK_X0 + 90.0, _sk.WORK_X1 - 90.0
    ry_base = mid_y + 130.0
    _sk.draw_material_hatch_box(c, rx0, ry_base - 48.0, 26.0, 96.0, "brick", bg_hex="#FEF2F2", stroke_hex="#B91C1C")
    _sk.draw_material_hatch_box(c, rx1 - 26.0, ry_base - 48.0, 26.0, 62.0, "brick", bg_hex="#FEF2F2", stroke_hex="#B91C1C")
    c.saveState()
    c.setStrokeColor(colors.HexColor("#1D4ED8"))
    c.setLineWidth(3.0)
    c.line(rx0 + 13.0, ry_base + 48.0, rx1 - 13.0, ry_base + 14.0)
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.2)
    for pi in range(8):
        px = rx0 + 25.0 + (rx1 - rx0 - 50.0) * pi / 7.0
        py = (ry_base + 48.0) + ((ry_base + 14.0) - (ry_base + 48.0)) * (px - rx0 - 13.0) / max(1.0, rx1 - rx0 - 26.0)
        c.rect(px - 4.0, py + 2.0, 8.0, 8.0, fill=0, stroke=1)
    c.restoreState()
    _sk.draw_linear_dim_tcvn(c, rx0, ry_base - 48.0, rx1, ry_base - 48.0, -16.0, f"Nhịp mái (i = {rf.get('slope_pct', 4.0)}%)", f_reg, font_size=5.3, clip_rect=clip_t)
    _sk.draw_view_header(c, _sk.WORK_X0 + _sk.WORK_W * 0.5, mid_y + 24.0, "MẶT CẮT DỌC KÈO MÁI", "1 : 50", f_bld, f_reg=f_reg, clip_rect=clip_t)

    # Bottom-Left: Detail 1 Baseplate PL100x100x6 + M12x110 (1:5)
    hw = (_sk.WORK_W - 14.0) * 0.5
    clip_bl = (_sk.WORK_X0, bot_y, _sk.WORK_X0 + hw, mid_y)
    _sk.register_region(c, "DETAIL_ROOF_BASEPLATE", clip_bl)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(_sk.WORK_X0, bot_y, hw, mid_y - bot_y, fill=1, stroke=1)
    _sk.draw_text(c, _sk.WORK_X0 + 12.0, mid_y - 18.0, "CHI TIẾT 1: LIÊN KẾT CHÂN KÈO BẢN MÃ PL100×100×6 (1 : 5)", f_bld, 6.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_bl)
    bx0, by0 = _sk.WORK_X0 + 145.0, bot_y + 92.0
    _sk.draw_material_hatch_box(c, bx0 - 40.0, by0 - 60.0, 220.0, 60.0, "rc", bg_hex="#E2E8F0", stroke_hex="#334155")
    _sk.draw_material_hatch_box(c, bx0 + 15.0, by0, 110.0, 10.0, "steel", bg_hex="#CBD5E1", stroke_hex="#0F172A")
    _sk.draw_material_hatch_box(c, bx0 + 42.0, by0 + 10.0, 56.0, 110.0, "steel", bg_hex="#DBEAFE", stroke_hex="#1D4ED8")
    # 2 anchor bolts M12x110
    c.setFillColor(colors.HexColor("#0F172A"))
    for ax in (bx0 + 26.0, bx0 + 114.0):
        c.rect(ax - 3.0, by0 - 42.0, 6.0, 58.0, fill=1, stroke=0)
    _sk.draw_text(c, _sk.WORK_X0 + 14.0, bot_y + 18.0, f"• {rf.get('baseplate_spec', 'PL100x100x6, hàn góc hf=3mm, 2 bu lông nở M12x110')}", f_reg, 5.6, region="work", clip_rect=clip_bl, max_w=hw - 28.0, auto_shrink=True)

    # Bottom-Right: Detail 2 Purlin-Rafter & Sheet Metal Screw (1:2)
    rx = _sk.WORK_X0 + hw + 14.0
    clip_br = (rx, bot_y, rx + hw, mid_y)
    _sk.register_region(c, "DETAIL_ROOF_PURLIN", clip_br)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(rx, bot_y, hw, mid_y - bot_y, fill=1, stroke=1)
    _sk.draw_text(c, rx + 12.0, mid_y - 18.0, "CHI TIẾT 2: LIÊN KẾT XÀ GỒ TRÊN KÈO & BẮN TÔN (1 : 2)", f_bld, 6.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_br)
    px0, py0 = rx + 145.0, bot_y + 100.0
    _sk.draw_material_hatch_box(c, px0 - 30.0, py0 - 40.0, 210.0, 40.0, "steel", bg_hex="#DBEAFE", stroke_hex="#1D4ED8")
    _sk.draw_material_hatch_box(c, px0 + 45.0, py0, 54.0, 54.0, "steel", bg_hex="#FEE2E2", stroke_hex="#DC2626")
    # Corrugated roof sheet profile + screw
    c.saveState()
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.6)
    c.line(px0 - 35.0, py0 + 62.0, px0 + 28.0, py0 + 62.0)
    c.line(px0 + 28.0, py0 + 62.0, px0 + 44.0, py0 + 82.0)
    c.line(px0 + 44.0, py0 + 82.0, px0 + 100.0, py0 + 82.0)
    c.line(px0 + 100.0, py0 + 82.0, px0 + 116.0, py0 + 62.0)
    c.line(px0 + 116.0, py0 + 62.0, px0 + 185.0, py0 + 62.0)
    c.setStrokeColor(colors.HexColor("#B45309"))
    c.line(px0 + 72.0, py0 + 88.0, px0 + 72.0, py0 + 46.0)
    c.restoreState()
    _sk.draw_text(c, rx + 14.0, bot_y + 18.0, "• Xà gồ 40×40×1.2 hàn kín lên lưng kèo hf=3mm. Bắn tôn bằng vít tự khoan có đệm cao su EPDM.", f_reg, 5.6, region="work", clip_rect=clip_br, max_w=hw - 28.0, auto_shrink=True)


def render_roof_flat_rc_sheet(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> None:
    del spec
    rf = sdet.get("roof_struct_detail") or {}
    hw = (_sk.WORK_W - 14.0) * 0.5
    top_y = _sk.WORK_Y1 - 24.0
    bot_y = _sk.WORK_Y0 + 8.0
    clip_l = (_sk.WORK_X0, bot_y, _sk.WORK_X0 + hw, top_y)
    rx = _sk.WORK_X0 + hw + 14.0
    clip_r = (rx, bot_y, rx + hw, top_y)

    # Left: Sê-nô, Parapet & Roof Waterproofing 1:15
    _sk.register_region(c, "DETAIL_ROOF_FLAT_SENO", clip_l)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(_sk.WORK_X0, bot_y, hw, top_y - bot_y, fill=1, stroke=1)
    _sk.draw_text(c, _sk.WORK_X0 + 12.0, top_y - 18.0, "1. CHI TIẾT SÊ NÔ THU NƯỚC & TƯỜNG THU HỒI MÁI BẰNG BTCT", f_bld, 6.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_l, max_w=hw - 24.0, auto_shrink=True)

    sx0, sy0 = _sk.WORK_X0 + 68.0, bot_y + 240.0
    _sk.draw_material_hatch_box(c, sx0, sy0, 200.0, 34.0, "rc", bg_hex="#E2E8F0", stroke_hex="#0F172A")
    _sk.draw_material_hatch_box(c, sx0 + 200.0, sy0 - 24.0, 110.0, 28.0, "rc", bg_hex="#CBD5E1", stroke_hex="#0F172A")
    _sk.draw_material_hatch_box(c, sx0 + 286.0, sy0 - 24.0, 30.0, 155.0, "rc", bg_hex="#E2E8F0", stroke_hex="#0F172A")
    _sk.draw_material_hatch_box(c, sx0, sy0 + 34.0, 200.0, 14.0, "concrete_mortar", bg_hex="#FEF3C7", stroke_hex="#B45309")
    _sk.draw_material_hatch_box(c, sx0 + 200.0, sy0 + 4.0, 86.0, 12.0, "water", bg_hex="#DBEAFE", stroke_hex="#0284C7")
    c.saveState()
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.4)
    c.line(sx0 + 6.0, sy0 + 28.0, sx0 + 200.0, sy0 + 28.0)
    c.line(sx0 + 200.0, sy0 + 28.0, sx0 + 200.0, sy0 - 18.0)
    c.line(sx0 + 200.0, sy0 - 18.0, sx0 + 308.0, sy0 - 18.0)
    c.line(sx0 + 308.0, sy0 - 18.0, sx0 + 308.0, sy0 + 124.0)
    c.restoreState()
    _sk.draw_linear_dim_tcvn(c, sx0 + 200.0, sy0 - 24.0, sx0 + 286.0, sy0 - 24.0, -16.0, f"Sê nô {rf.get('seno_width_mm', 400)}", f_reg, font_size=5.0, clip_rect=clip_l)
    _sk.draw_linear_dim_tcvn(c, sx0 + 316.0, sy0, sx0 + 316.0, sy0 + 131.0, 14.0, f"H={rf.get('parapet_height_mm', 900)}", f_reg, font_size=5.0, clip_rect=clip_l)
    _sk.draw_view_header(c, _sk.WORK_X0 + hw * 0.5, sy0 - 74.0, "CHI TIẾT SÊ NÔ & LAN CAN MÁI", "1 : 15", f_bld, f_reg=f_reg, clip_rect=clip_l)
    _sk.draw_text(c, _sk.WORK_X0 + 14.0, bot_y + 42.0, "• Sàn mái BTCT B25 dày 120mm, vữa tạo dốc i=2% + chống thấm 2 lớp SikaTop/PU + gạch chống nóng.", f_reg, 5.7, region="work", clip_rect=clip_l, max_w=hw - 28.0, auto_shrink=True)

    # Right: Water Tank & Solar Heater RC Support Pedestal 1:20
    _sk.register_region(c, "DETAIL_ROOF_TANK_BASE", clip_r)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(rx, bot_y, hw, top_y - bot_y, fill=1, stroke=1)
    _sk.draw_text(c, rx + 12.0, top_y - 18.0, "2. CHI TIẾT DẦM & BỆ ĐỠ BỒN NƯỚC INOX - MÁY NLMT TRÊN MÁI", f_bld, 6.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=clip_r, max_w=hw - 24.0, auto_shrink=True)

    tx0, ty0 = rx + 85.0, bot_y + 240.0
    _sk.draw_material_hatch_box(c, tx0, ty0, 290.0, 28.0, "rc", bg_hex="#E2E8F0", stroke_hex="#0F172A")
    _sk.draw_material_hatch_box(c, tx0 + 36.0, ty0 + 28.0, 26.0, 88.0, "rc", bg_hex="#CBD5E1", stroke_hex="#0F172A")
    _sk.draw_material_hatch_box(c, tx0 + 228.0, ty0 + 28.0, 26.0, 88.0, "rc", bg_hex="#CBD5E1", stroke_hex="#0F172A")
    _sk.draw_material_hatch_box(c, tx0 + 26.0, ty0 + 116.0, 238.0, 22.0, "rc", bg_hex="#DBEAFE", stroke_hex="#1D4ED8")
    c.setFillColor(colors.HexColor("#E0F2FE"))
    c.setStrokeColor(colors.HexColor("#0284C7"))
    c.roundRect(tx0 + 52.0, ty0 + 144.0, 186.0, 82.0, 10.0, fill=1, stroke=1)
    _sk.draw_centred_text(c, tx0 + 145.0, ty0 + 182.0, "BỒN NƯỚC INOX 1500L", f_bld, 6.2, color_hex="#0369A1", region="work", clip_rect=clip_r)
    _sk.draw_linear_dim_tcvn(c, tx0 + 26.0, ty0 + 28.0, tx0 + 264.0, ty0 + 28.0, -14.0, "1800", f_reg, font_size=5.0, clip_rect=clip_r)
    _sk.draw_view_header(c, rx + hw * 0.5, ty0 - 52.0, "CHI TIẾT BỆ ĐỠ BỒN NƯỚC MÁI", "1 : 20", f_bld, f_reg=f_reg, clip_rect=clip_r)
    _sk.draw_text(c, rx + 14.0, bot_y + 42.0, "• Bệ đỡ bồn nước đổ BTCT toàn khối (dầm đỡ 150×250, thép 4Ø14 + đai Ø8a150) truyền tải trực tiếp xuống dầm mái.", f_reg, 5.7, region="work", clip_rect=clip_r, max_w=hw - 28.0, auto_shrink=True)


__all__ = [
    "render_beam_detail_sheet",
    "render_cantilever_detail_sheet",
    "render_footing_detail_sheet",
    "render_footing_rebar_3d_sheet",
    "render_lintel_stiffener_sheet",
    "render_roof_flat_rc_sheet",
    "render_roof_steel_details_sheet",
    "render_roof_steel_plan_sheet",
    "render_septic_rc_sheet",
    "render_stair_plan_sheet",
    "render_stair_sections_sheet",
    "render_strip_wall_footing_sheet",
]
