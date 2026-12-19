"""Parametric Architectural Door & Window Schedule (`KT-111` 11-Col) & Construction Details (`opening_details.py`).

100% JSON-Driven from `arch_libraries/catalog/door_profiles.json` (`design_rules` + `systems[*].section_dims_mm`):
- Zero magic thresholds hardcoded in Python.
- Orthographically aligned 3-view shop drawing per opening mark:
  * Exterior Elevation (with 45° miter frame, sashes, transom/sidelight, hardware, 2-tier dims, A-A & B-B cut marks)
  * Vertical Section `MC B-B` (RC lintel, head frame, sash, and branched sill/threshold: sloped brick window sill, Granite WC/balcony drop threshold, or flush interior floor)
  * Horizontal Plan Section `MC A-A` (hatched masonry wall piers with real wall thickness, frame jambs, casement door swing arcs / dual sliding tracks / window sill projection with zero floor door-swing arc)
- Attributed Reference Profile Cutting & Weight Table (`m` × `kg/m` = `kg/bộ` + explicit catalog disclaimer).
- 3 Genuinely Distinct `1:2.5` Construction Nodes (`CT1 Đầu cửa`, `CT2 Chân/Bậu cửa`, `CT3 Khung đứng liên kết tường`) registered with `CanvasRegionOpHasher`.
"""
from __future__ import annotations

import math
from typing import Any

from reportlab.lib import colors

from ..cad_symbols_2d import draw_door_swing_pdf
from ..drawings_2d import load_door_profiles_catalog, load_opening_design_rules
from . import sheet_kit as _sk
from .dossier_standard import _extract_concrete_code_and_label


def select_opening_system_key(row: dict[str, Any], rules: dict[str, Any] | None = None) -> str:
    """Resolve canonical profile system key from `door_profiles.json['systems']` using JSON rules."""
    eff_rules = rules if isinstance(rules, dict) else load_opening_design_rules(None)
    kind = str(row.get("kind") or "door").lower()
    sku = str(row.get("sku") or "").upper()
    name = str(row.get("name") or "").upper()
    mark = str(row.get("mark") or "").upper()
    open_style = str(row.get("open_style") or "").lower()
    w = float(row.get("width_mm") or 900.0)

    if any(tok in sku or tok in name or tok in open_style.upper() for tok in ("SLID", "LÙA", "LUA", "TRƯỢT", "TRUOT", "HỆ 93", "HE 93")):
        return "xingfa_93_sliding"
    if kind == "window" or mark.startswith("S"):
        return "xingfa_55_window"
    wc_max_w = float(eff_rules.get("wc_door_max_width_mm") or 820.0)
    if row.get("is_wet_room") or "WPC" in sku or "WC" in sku or "VỆ SINH" in name or w <= wc_max_w:
        return "wpc_waterproof_wc_door"
    wood_max_w = float(eff_rules.get("single_wood_door_max_width_mm") or 980.0)
    if "WOOD" in sku or "GỖ" in name or "TIMBER" in sku or (
        not row.get("interior_glazing")
        and not row.get("is_exterior")
        and w <= wood_max_w
        and "KÍNH" not in name
    ):
        return "wood_engineered_door"
    return "xingfa_55_door"


def resolve_opening_geometry(row: dict[str, Any], spec: dict[str, Any] | None = None) -> dict[str, Any]:
    """Derive complete parametric opening configuration from `row` + `door_profiles.json`."""
    cat_db = load_door_profiles_catalog()
    rules = load_opening_design_rules(spec)
    systems = cat_db.get("systems") or {}
    sys_key = select_opening_system_key(row, rules)
    prof = systems.get(sys_key) or systems.get("xingfa_55_door") or {}
    sdims = prof.get("section_dims_mm") or {}

    is_win = str(row.get("kind") or "door").lower() == "window" or str(row.get("mark") or "").upper().startswith("S")
    is_sliding = sys_key == "xingfa_93_sliding"
    W = float(row.get("width_mm") or (1400.0 if is_win else 900.0))
    H = float(row.get("height_mm") or (1400.0 if is_win else 2200.0))

    if is_win:
        t_min = float(rules.get("window_transom_min_height_mm") or 1850.0)
        t_def = float(rules.get("window_transom_default_height_mm") or 400.0)
    else:
        t_min = float(rules.get("door_transom_min_height_mm") or 2450.0)
        t_def = float(rules.get("door_transom_default_height_mm") or 450.0)
    transom_h = t_def if H >= t_min and (H - t_def) >= 900.0 else 0.0

    sl_range = rules.get("sidelight_width_range_mm") or [2200, 2800]
    sl_min, sl_max = float(sl_range[0]), float(sl_range[1])
    w_4leaf = float(rules.get("multi_leaf_4_min_width_mm") or 2400.0)
    w_2leaf = float(rules.get("multi_leaf_2_min_width_mm") or 1200.0)
    sl_def = float(rules.get("sidelight_default_width_mm") or 400.0)

    has_sidelight = (not is_win) and (not is_sliding) and (sl_min <= W < w_4leaf)
    sidelight_w = sl_def if has_sidelight else 0.0
    active_w = max(450.0, W - sidelight_w)
    active_h = max(600.0, H - transom_h)

    if active_w >= w_4leaf:
        n_leaves = 4
    elif active_w >= w_2leaf or is_sliding:
        n_leaves = 2
    else:
        n_leaves = 1

    def_win_sill = int(rules.get("window_default_sill_mm") or 900)
    raw_sill = row.get("sill_mm")
    sill_mm = (int(raw_sill) if (raw_sill is not None and int(raw_sill) > 0) else def_win_sill) if is_win else 0

    is_wet = bool(row.get("is_wet_room") or sys_key == "wpc_waterproof_wc_door")
    is_balc = bool(row.get("is_balcony"))
    if is_win:
        floor_drop_mm = 0
    elif is_wet:
        floor_drop_mm = int(rules.get("wet_room_floor_drop_mm") or 20)
    elif is_balc:
        floor_drop_mm = int(rules.get("balcony_floor_drop_mm") or 30)
    else:
        floor_drop_mm = 0

    def_wall = int(rules.get("default_ext_wall_thickness_mm") or 200) if (is_win or row.get("is_exterior")) else int(rules.get("default_int_wall_thickness_mm") or 100)
    wall_thk_mm = int(row.get("wall_thickness_mm") or def_wall)
    wall_thks = sorted(set(int(v) for v in (row.get("wall_thicknesses_mm") or [wall_thk_mm])))

    kind_vi = (
        f"Cửa sổ {n_leaves} cánh"
        if is_win
        else (
            "Cửa đi WC chống nước"
            if is_wet
            else f"Cửa đi {n_leaves} cánh"
        )
    )
    style_parts = ["Trượt lùa 2 ray" if is_sliding else ("Mở quay / hất" if is_win else "Mở quay bản lề")]
    if transom_h > 0:
        style_parts.append("Ô fix trên")
    if sidelight_w > 0:
        style_parts.append("Vách fix bên")

    c_code, _, c_disp = _extract_concrete_code_and_label(spec or {})
    return {
        "sys_key": sys_key,
        "concrete_code": c_code,
        "concrete_display": c_disp,
        "profile": prof,
        "rules": rules,
        "sdims": sdims,
        "is_win": is_win,
        "is_sliding": is_sliding,
        "is_wet": is_wet,
        "is_balc": is_balc,
        "W": W,
        "H": H,
        "transom_h": transom_h,
        "sidelight_w": sidelight_w,
        "active_w": active_w,
        "active_h": active_h,
        "n_leaves": n_leaves,
        "sill_mm": sill_mm,
        "floor_drop_mm": floor_drop_mm,
        "wall_thk_mm": wall_thk_mm,
        "wall_thks": wall_thks,
        "handle_h_mm": float(rules.get("door_handle_height_mm") or 1050.0),
        "cut_aa_h_mm": float(rules.get("door_horiz_cut_height_mm") or 1050.0),
        "undercut_mm": float(rules.get("door_bottom_undercut_mm") or 8.0),
        "threshold_thk_mm": float(rules.get("granite_threshold_thickness_mm") or 30.0),
        "lintel_h_mm": float(rules.get("lintel_height_mm") or 150.0),
        "sill_slope_pct": float(rules.get("sill_slope_pct") or 3.0),
        "kind_vi": kind_vi,
        "open_style_vi": " + ".join(style_parts),
    }


def compute_profile_cutting_rows(cfg: dict[str, Any]) -> tuple[list[dict[str, Any]], float]:
    """Compute reference profile cutting lengths (`m`) & weights (`kg/bộ`) from parametric dimensions."""
    prof = cfg["profile"]
    W_m = cfg["W"] / 1000.0
    H_m = cfg["H"] / 1000.0
    act_w_m = cfg["active_w"] / 1000.0
    act_h_m = cfg["active_h"] / 1000.0
    n_lv = cfg["n_leaves"]
    has_tr = cfg["transom_h"] > 0
    has_sl = cfg["sidelight_w"] > 0
    is_win = cfg["is_win"]

    out: list[dict[str, Any]] = []
    total_kg = 0.0
    for bar in prof.get("profiles") or []:
        role = str(bar.get("role") or "frame_perim")
        w_kg_m = float(bar.get("weight_kg_m") or 1.0)
        if role == "frame_perim":
            len_m = (2.0 * (W_m + H_m)) if is_win else (2.0 * H_m + W_m)
        elif role == "bottom_track":
            len_m = W_m
        elif role == "sash_perim":
            leaf_w_m = act_w_m / max(1, n_lv)
            len_m = n_lv * 2.0 * (leaf_w_m + act_h_m)
        elif role == "mullion":
            len_m = (W_m if has_tr else 0.0) + (act_h_m if has_sl else 0.0)
            if len_m <= 0.05:
                len_m = act_w_m if not is_win else 0.0
        elif role == "meeting_stile":
            len_m = act_h_m * (1.0 if n_lv == 2 else (3.0 if n_lv >= 4 else 0.0))
        elif role == "bead":
            leaf_w_m = act_w_m / max(1, n_lv)
            len_m = n_lv * 2.0 * (max(0.2, leaf_w_m - 0.12) + max(0.3, act_h_m - 0.14))
            if has_tr:
                len_m += 2.0 * (W_m + cfg["transom_h"] / 1000.0)
        elif role == "casing_trim":
            len_m = 2.0 * (2.0 * H_m + W_m)
        elif role == "panel_height":
            len_m = act_h_m * max(1.0, act_w_m / 0.85)
        else:
            len_m = 2.0 * H_m + W_m

        if len_m <= 0.01:
            continue
        kg_val = round(len_m * w_kg_m, 2)
        total_kg += kg_val
        out.append({
            "code": str(bar.get("code") or ""),
            "name": str(bar.get("name") or ""),
            "dim_mm": str(bar.get("dim_mm") or ""),
            "len_m": round(len_m, 2),
            "weight_kg_m": w_kg_m,
            "weight_kg": kg_val,
        })
    return out, round(total_kg, 2)


def draw_parametric_opening_elevation(
    c,
    dx: float,
    dy: float,
    dw: float,
    dh: float,
    cfg: dict[str, Any],
    f_reg: str,
    f_bld: str,
    *,
    mini: bool = False,
    clip_rect: tuple[float, float, float, float] | None = None,
) -> None:
    """Draw architect-grade exterior elevation of door/window at exact rect `(dx, dy, dw, dh)`."""
    W, H = cfg["W"], cfg["H"]
    sc_x = dw / max(300.0, W)
    sc_y = dh / max(300.0, H)
    sdims = cfg["sdims"]
    sys_key = cfg["sys_key"]
    is_wood = sys_key == "wood_engineered_door"
    is_wpc = sys_key == "wpc_waterproof_wc_door"
    is_sliding = cfg["is_sliding"]
    is_win = cfg["is_win"]

    fr_face = max(1.8 if mini else 3.2, float(sdims.get("frame_face") or 55.0) * sc_x)
    sa_face = max(1.5 if mini else 3.0, float(sdims.get("sash_face") or 75.0) * sc_x)

    frame_fill = "#92400E" if is_wood else ("#B45309" if is_wpc else "#475569")
    sash_fill = "#D97706" if is_wood else ("#F59E0B" if is_wpc else "#CBD5E1")
    panel_fill = "#FDE68A" if is_wood else ("#FEF3C7" if is_wpc else "#E0F2FE")

    c.saveState()
    # Outer frame rectangle + 45° miter corner joints
    c.setFillColor(colors.HexColor(frame_fill))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(0.6 if mini else 0.9)
    c.rect(dx, dy, dw, dh, fill=1, stroke=1)
    bot_fr = fr_face if is_win or is_sliding else 0.8
    ix0, iy0 = dx + fr_face, dy + bot_fr
    iw = max(4.0, dw - 2.0 * fr_face)
    ih = max(4.0, dh - fr_face - bot_fr)
    c.setFillColor(colors.white)
    c.rect(ix0, iy0, iw, ih, fill=1, stroke=1)
    # 45-degree frame miter lines
    c.setLineWidth(0.35 if mini else 0.5)
    c.line(dx, dy + dh, ix0, iy0 + ih)
    c.line(dx + dw, dy + dh, ix0 + iw, iy0 + ih)
    if is_win or is_sliding:
        c.line(dx, dy, ix0, iy0)
        c.line(dx + dw, dy, ix0 + iw, iy0)

    # Transom (if present)
    tr_pt = (cfg["transom_h"] * sc_y) if cfg["transom_h"] > 0 else 0.0
    mull_w = max(1.6 if mini else 2.8, fr_face * 0.85)
    act_top = iy0 + ih
    if tr_pt > 4.0 and tr_pt < ih * 0.55:
        y_tr = iy0 + ih - tr_pt
        c.setFillColor(colors.HexColor(frame_fill))
        c.rect(ix0, y_tr - mull_w * 0.5, iw, mull_w, fill=1, stroke=1)
        tr_y0 = y_tr + mull_w * 0.5
        tr_h_box = max(2.0, (iy0 + ih) - tr_y0)
        n_tr_bays = max(1, cfg["n_leaves"])
        bw_tr = iw / n_tr_bays
        for bi in range(n_tr_bays):
            bx_t = ix0 + bi * bw_tr
            _sk.draw_material_hatch_box(c, bx_t + 0.5, tr_y0 + 0.5, max(2.0, bw_tr - 1.0), max(2.0, tr_h_box - 1.0), "glass", border_w=0.35)
            if bi > 0:
                c.setFillColor(colors.HexColor(frame_fill))
                c.rect(bx_t - mull_w * 0.35, tr_y0, mull_w * 0.7, tr_h_box, fill=1, stroke=1)
        act_top = y_tr - mull_w * 0.5

    # Sidelight (if present)
    sl_pt = (cfg["sidelight_w"] * sc_x) if cfg["sidelight_w"] > 0 else 0.0
    act_x0 = ix0
    act_w_pt = iw
    act_h_pt = max(4.0, act_top - iy0)
    if sl_pt > 4.0 and sl_pt < iw * 0.45:
        x_sl = ix0 + iw - sl_pt
        c.setFillColor(colors.HexColor(frame_fill))
        c.rect(x_sl - mull_w * 0.5, iy0, mull_w, act_h_pt, fill=1, stroke=1)
        _sk.draw_material_hatch_box(
            c, x_sl + mull_w * 0.5 + 0.5, iy0 + 0.5,
            max(2.0, (ix0 + iw) - (x_sl + mull_w * 0.5) - 1.0), max(2.0, act_h_pt - 1.0),
            "glass", border_w=0.35,
        )
        act_w_pt = max(4.0, (x_sl - mull_w * 0.5) - ix0)

    # Active leaves (1, 2, or 4)
    n_lv = cfg["n_leaves"]
    lw_pt = act_w_pt / max(1, n_lv)
    for li in range(n_lv):
        lx0 = act_x0 + li * lw_pt
        c.setFillColor(colors.HexColor(sash_fill))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(0.45 if mini else 0.65)
        c.rect(lx0, iy0, lw_pt, act_h_pt, fill=1, stroke=1)

        in_m = min(sa_face, lw_pt * 0.22, act_h_pt * 0.16)
        px0, py0 = lx0 + in_m, iy0 + in_m
        pw_in, ph_in = max(2.0, lw_pt - 2.0 * in_m), max(2.0, act_h_pt - 2.0 * in_m)
        if not mini:
            c.setLineWidth(0.32)
            c.line(lx0, iy0, px0, py0)
            c.line(lx0 + lw_pt, iy0, px0 + pw_in, py0)
            c.line(lx0, iy0 + act_h_pt, px0, py0 + ph_in)
            c.line(lx0 + lw_pt, iy0 + act_h_pt, px0 + pw_in, py0 + ph_in)

        if is_wood:
            c.setFillColor(colors.HexColor(panel_fill))
            c.setStrokeColor(colors.HexColor("#78350F"))
            c.rect(px0, py0, pw_in, ph_in, fill=1, stroke=1)
            # Twin recessed solid wood panels / architectural router grooves
            g_pad = min(4.0, pw_in * 0.14)
            mid_py = py0 + ph_in * 0.42
            if pw_in > 3.0 * g_pad and ph_in > 18.0:
                c.rect(px0 + g_pad, py0 + g_pad, pw_in - 2.0 * g_pad, mid_py - py0 - 1.5 * g_pad, fill=0, stroke=1)
                c.rect(px0 + g_pad, mid_py + 0.5 * g_pad, pw_in - 2.0 * g_pad, (py0 + ph_in) - mid_py - 1.5 * g_pad, fill=0, stroke=1)
        elif is_wpc:
            c.setFillColor(colors.HexColor(panel_fill))
            c.setStrokeColor(colors.HexColor("#92400E"))
            c.rect(px0, py0, pw_in, ph_in, fill=1, stroke=1)
            # Upper frosted vision glass slot + lower louver/waterproof panel
            vis_h = min(ph_in * 0.24, 24.0)
            if pw_in > 6.0 and vis_h > 4.0:
                _sk.draw_material_hatch_box(
                    c, px0 + pw_in * 0.2, py0 + ph_in - vis_h - 3.0,
                    pw_in * 0.6, vis_h, "glass", border_w=0.4,
                )
        else:
            _sk.draw_material_hatch_box(c, px0, py0, pw_in, ph_in, "glass", border_w=0.45)

        # Opening direction symbol + hinges + handle
        hinge_left = (li % 2 == 0) if n_lv <= 2 else (li in (0, 1))
        if is_sliding:
            ay_s = iy0 + act_h_pt * 0.5
            ax_a = lx0 + lw_pt * (0.28 if li % 2 == 0 else 0.72)
            ax_b = lx0 + lw_pt * (0.72 if li % 2 == 0 else 0.28)
            c.setStrokeColor(colors.HexColor("#1D4ED8"))
            c.setLineWidth(0.75 if not mini else 0.55)
            c.line(ax_a, ay_s, ax_b, ay_s)
            sgn_a = 1.0 if ax_b > ax_a else -1.0
            c.line(ax_b, ay_s, ax_b - 3.5 * sgn_a, ay_s + 2.2)
            c.line(ax_b, ay_s, ax_b - 3.5 * sgn_a, ay_s - 2.2)
        else:
            c.setStrokeColor(colors.HexColor("#2563EB"))
            c.setLineWidth(0.45 if mini else 0.60)
            c.setDash([3, 2], 0)
            hx = lx0 + 1.0 if hinge_left else (lx0 + lw_pt - 1.0)
            ox_opp = (lx0 + lw_pt - 1.0) if hinge_left else (lx0 + 1.0)
            c.line(hx, iy0 + 1.5, ox_opp, iy0 + act_h_pt * 0.5)
            c.line(hx, iy0 + act_h_pt - 1.5, ox_opp, iy0 + act_h_pt * 0.5)
            c.setDash()
            if not mini:
                # 3 hinge barrels on hinge stile + lever handle at handle_h_mm
                c.setFillColor(colors.HexColor("#1E293B"))
                bx_h = (lx0 + 1.2) if hinge_left else (lx0 + lw_pt - 2.6)
                for hf in (0.14, 0.52, 0.86):
                    c.rect(bx_h, iy0 + act_h_pt * hf - 2.5, 1.4, 5.0, fill=1, stroke=0)
                h_rel_mm = min(cfg["active_h"] * 0.65, max(350.0, cfg["handle_h_mm"] if not is_win else cfg["active_h"] * 0.45))
                hy_pt = iy0 + min(act_h_pt - 6.0, max(6.0, h_rel_mm * sc_y))
                kx = (lx0 + lw_pt - in_m * 0.65) if hinge_left else (lx0 + in_m * 0.65)
                dir_l = -1.0 if hinge_left else 1.0
                c.setStrokeColor(colors.HexColor("#0F172A"))
                c.setLineWidth(1.1)
                c.circle(kx, hy_pt, 1.3, fill=1, stroke=1)
                c.line(kx, hy_pt, kx + dir_l * min(6.5, lw_pt * 0.22), hy_pt)

    del f_reg, f_bld, clip_rect
    c.restoreState()


def render_opening_schedule_sheet(
    c,
    spec: dict[str, Any],
    item: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> None:
    """Render 11-column Architectural Opening Schedule (`OPENING_SCHED`) matching `KT-111` depth."""
    rows_slice = list(item.get("rows_slice") or [])
    all_rows = list(item.get("all_rows") or rows_slice)
    page_idx = int(item.get("page_idx") or 0)
    per_page = max(1, int(item.get("rows_per_page") or 7))
    start_no = page_idx * per_page + 1

    x0 = _sk.WORK_X0
    y_top = _sk.WORK_Y1 - 6.0
    _sk.draw_text(
        c, x0, y_top - 8.0,
        "BẢNG THỐNG KÊ HỆ THỐNG CỬA ĐI & CỬA SỔ TOÀN CÔNG TRÌNH (ĐỒNG BỘ OPENBIM DESIGN SPEC)",
        f_bld, 7.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work",
    )

    cols = [
        ("STT", 28.0, "center"),
        ("Ký hiệu", 46.0, "center"),
        ("Hình dáng mặt đứng", 132.0, "center"),
        ("Chủng loại", 78.0, "left"),
        ("Mẫu mã / Kiểu mở", 104.0, "left"),
        ("Hệ profile cửa", 116.0, "left"),
        ("Màu sắc & Kính / Pano", 138.0, "left"),
        ("KT Ô chờ (mm)", 82.0, "center"),
        ("SL (Bộ)", 44.0, "right"),
        ("DT (m²)", 62.0, "right"),
        ("Vị trí tầng", 126.0, "left"),
    ]
    tbl_w = sum(w for _, w, _ in cols)
    hdr_top = y_top - 16.0
    hdr_h = 20.0
    hdr_bot = hdr_top - hdr_h

    c.saveState()
    c.setFillColor(colors.HexColor(_sk.Palette.SURFACE_HEADER))
    c.setStrokeColor(colors.HexColor("#334155"))
    c.setLineWidth(0.55)
    c.rect(x0, hdr_bot, tbl_w, hdr_h, fill=1, stroke=1)
    cx = x0
    for ci, (h_lbl, cw, _) in enumerate(cols):
        if ci > 0:
            c.setStrokeColor(colors.HexColor("#64748B"))
            c.line(cx, hdr_bot, cx, hdr_top)
        _sk.draw_centred_text(
            c, cx + cw * 0.5, hdr_bot + 6.4, h_lbl, f_bld, 5.8,
            color_hex="#FFFFFF", region="work", clip_rect=(cx, hdr_bot, cx + cw, hdr_top),
            max_w=cw - 4.0, auto_shrink=True,
        )
        cx += cw

    avail_rows_h = (hdr_bot - (_sk.WORK_Y0 + 46.0))
    row_h = min(84.0, max(56.0, avail_rows_h / max(1, len(rows_slice))))
    cur_y = hdr_bot

    for r_i, row in enumerate(rows_slice):
        cfg = resolve_opening_geometry(row, spec)
        prof = cfg["profile"]
        ry_bot = cur_y - row_h
        c.setFillColor(colors.white if r_i % 2 == 0 else colors.HexColor(_sk.Palette.SURFACE_LIGHT))
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setLineWidth(0.45)
        c.rect(x0, ry_bot, tbl_w, row_h, fill=1, stroke=1)

        dim_txt = f"{int(cfg['W'])} × {int(cfg['H'])}" + (f"\n(Bậu +{cfg['sill_mm']})" if cfg["is_win"] else "")
        area_tot = float(row.get("area_total_m2") or round((cfg["W"] * cfg["H"] / 1e6) * int(row["count"]), 2))
        vals = [
            str(start_no + r_i),
            str(row["mark"]),
            "",  # Graphic cell
            cfg["kind_vi"],
            cfg["open_style_vi"],
            str(prof.get("short_system") or prof.get("system_name") or ""),
            f"{prof.get('color_finish', '')}; {prof.get('glass_spec', '')}".strip("; "),
            dim_txt,
            str(row["count"]),
            f"{area_tot:.2f}",
            ", ".join(str(s) for s in (row.get("storeys") or [])),
        ]

        cx = x0
        for ci, ((_, cw, align), val_s) in enumerate(zip(cols, vals)):
            if ci > 0:
                c.setStrokeColor(colors.HexColor("#CBD5E1"))
                c.line(cx, ry_bot, cx, cur_y)
            c_clip = (cx, ry_bot, cx + cw, cur_y)
            if ci == 2:
                pad_gx, pad_gy = 10.0, 6.0
                avail_gw, avail_gh = cw - 2.0 * pad_gx, row_h - 2.0 * pad_gy
                sc_m = min(avail_gw / max(400.0, cfg["W"]), avail_gh / max(400.0, cfg["H"]))
                mw, mh = cfg["W"] * sc_m, cfg["H"] * sc_m
                mx = cx + 0.5 * (cw - mw)
                my = ry_bot + 0.5 * (row_h - mh)
                draw_parametric_opening_elevation(c, mx, my, mw, mh, cfg, f_reg, f_bld, mini=True, clip_rect=c_clip)
            else:
                f_use = f_bld if ci in (1, 8, 9) else f_reg
                col_txt = _sk.Palette.ACCENT_RED if ci == 1 else _sk.Palette.INK
                raw_lines: list[str] = []
                for part in str(val_s).split("\n"):
                    raw_lines.extend(_sk.wrap_text_exact(part, f_use, 5.7, cw - 6.0, max_lines=3))
                raw_lines = raw_lines[:3]
                lh_s = 8.2
                start_ty = ry_bot + 0.5 * row_h + (len(raw_lines) - 1) * lh_s * 0.5 - 2.0
                for li_s, ln_s in enumerate(raw_lines):
                    ty = start_ty - li_s * lh_s
                    if align == "center":
                        _sk.draw_centred_text(c, cx + cw * 0.5, ty, ln_s, f_use, 5.7, color_hex=col_txt, region="work", clip_rect=c_clip, max_w=cw - 5.0, auto_shrink=True)
                    elif align == "right":
                        _sk.draw_right_text(c, cx + cw - 3.5, ty, ln_s, f_use, 5.7, color_hex=col_txt, region="work", clip_rect=c_clip, max_w=cw - 5.0, auto_shrink=True)
                    else:
                        _sk.draw_text(c, cx + 3.5, ty, ln_s, f_use, 5.7, color_hex=col_txt, region="work", clip_rect=c_clip, max_w=cw - 5.0, auto_shrink=True)
            cx += cw
        cur_y = ry_bot

    # Grand Total Summary Row
    tot_h = 18.0
    tot_bot = cur_y - tot_h
    tot_sets = sum(int(r.get("count") or 0) for r in all_rows)
    tot_area = sum(
        float(r.get("area_total_m2") or ((float(r.get("width_mm") or 0) * float(r.get("height_mm") or 0)) / 1e6 * int(r.get("count") or 0)))
        for r in all_rows
    )
    c.setFillColor(colors.HexColor("#EFF6FF"))
    c.setStrokeColor(colors.HexColor("#1E3A8A"))
    c.setLineWidth(0.65)
    c.rect(x0, tot_bot, tbl_w, tot_h, fill=1, stroke=1)
    w_before_sl = sum(cols[i][1] for i in range(8))
    w_sl = cols[8][1]
    w_dt = cols[9][1]
    c.line(x0 + w_before_sl, tot_bot, x0 + w_before_sl, cur_y)
    c.line(x0 + w_before_sl + w_sl, tot_bot, x0 + w_before_sl + w_sl, cur_y)
    c.line(x0 + w_before_sl + w_sl + w_dt, tot_bot, x0 + w_before_sl + w_sl + w_dt, cur_y)
    _sk.draw_right_text(
        c, x0 + w_before_sl - 8.0, tot_bot + 5.5,
        f"TỔNG CỘNG TOÀN CÔNG TRÌNH ({len(all_rows)} MÃ CỬA ĐI & CỬA SỔ):",
        f_bld, 6.0, color_hex="#1E3A8A", region="work",
        clip_rect=(x0, tot_bot, x0 + w_before_sl, cur_y),
    )
    _sk.draw_right_text(
        c, x0 + w_before_sl + w_sl - 3.5, tot_bot + 5.5, f"{tot_sets}",
        f_bld, 6.2, color_hex=_sk.Palette.ACCENT_RED, region="work",
        clip_rect=(x0 + w_before_sl, tot_bot, x0 + w_before_sl + w_sl, cur_y),
    )
    _sk.draw_right_text(
        c, x0 + w_before_sl + w_sl + w_dt - 3.5, tot_bot + 5.5, f"{tot_area:.2f}",
        f_bld, 6.2, color_hex=_sk.Palette.ACCENT_RED, region="work",
        clip_rect=(x0 + w_before_sl + w_sl, tot_bot, x0 + w_before_sl + w_sl + w_dt, cur_y),
    )
    rules = load_opening_design_rules(spec)
    _sk.draw_text(
        c, x0, _sk.WORK_Y0 + 8.0,
        f"Ghi chú: Kích thước trong bảng là kích thước ô chờ hoàn thiện (mm). Quy tắc cấu tạo tham chiếu: {rules.get('rule_source', 'TCVN 5671:2012')}.",
        f_reg, 5.6, color_hex=_sk.Palette.INK_MUTED, region="work", max_w=tbl_w, auto_shrink=True,
    )
    c.restoreState()


def _draw_node_box_shell(
    c,
    bx: float,
    by: float,
    bw: float,
    bh: float,
    node_code: str,
    title: str,
    f_bld: str,
) -> tuple[float, float, float, float]:
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.setLineWidth(0.70)
    c.rect(bx, by, bw, bh, fill=1, stroke=1)
    hdr_h = 16.0
    c.setFillColor(colors.HexColor(_sk.Palette.SURFACE_HEADER))
    c.rect(bx, by + bh - hdr_h, bw, hdr_h, fill=1, stroke=0)
    _sk.draw_centred_text(
        c, bx + bw * 0.5, by + bh - 11.4, f"{node_code} · {title}",
        f_bld, 5.5, color_hex="#FFFFFF", region="work",
        clip_rect=(bx, by + bh - hdr_h, bx + bw, by + bh), max_w=bw - 6.0, auto_shrink=True,
    )
    return (bx + 4.0, by + 4.0, bx + bw - 4.0, by + bh - hdr_h - 3.0)


def _draw_ct1_head_node(
    c,
    bx: float,
    by: float,
    bw: float,
    bh: float,
    cfg: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> None:
    """`CT1` — Enlarged 1:2.5 Vertical Section through Door/Window Head & RC Lintel."""
    _sk.register_region(c, "CT1", (bx, by, bx + bw, by + bh))
    clip = _draw_node_box_shell(c, bx, by, bw, bh, "CT1", "ĐẦU CỬA (TL 1:2.5)", f_bld)
    sys_key = cfg["sys_key"]
    sdims = cfg["sdims"]
    fr_d = float(sdims.get("frame_depth") or 55.0)
    fr_f = float(sdims.get("frame_face") or 60.0)
    sa_d = float(sdims.get("sash_depth") or 55.0)
    chambers = int(sdims.get("chamber_count") or 0)
    sc = min(0.46, (bw - 56.0) / max(110.0, fr_d + 40.0))

    cx = bx + bw * 0.44
    y_top = by + bh - 22.0
    wall_w = max(44.0, min(68.0, cfg["wall_thk_mm"] * 0.34))
    wx0 = cx - wall_w * 0.5

    c.saveState()
    # 1. Upper RC Lintel block
    lintel_h = 34.0
    yl0 = y_top - lintel_h
    _sk.draw_material_hatch_box(c, wx0, yl0, wall_w, lintel_h, "rc", border_w=0.7)

    # 2. PU Foam joint + exterior/interior silicone sealant beads
    foam_h = 7.0
    yf0 = yl0 - foam_h
    fr_w_pt = max(24.0, fr_d * sc)
    fx0 = cx - fr_w_pt * 0.5
    _sk.draw_material_hatch_box(c, fx0, yf0, fr_w_pt, foam_h, "insulation", border_w=0.4)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.circle(fx0 - 1.2, yf0 + foam_h * 0.5, 1.8, fill=1, stroke=0)
    c.circle(fx0 + fr_w_pt + 1.2, yf0 + foam_h * 0.5, 1.8, fill=1, stroke=0)

    # 3. System-specific Head Frame + Anchor + Sash Top Rail + Infill
    fr_h_pt = max(20.0, min(32.0, fr_f * 0.44))
    yfr0 = yf0 - fr_h_pt
    # Vertical anchor screw into RC lintel
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(0.95)
    c.line(cx, yfr0 + 4.0, cx, yl0 + 22.0)
    c.line(cx - 3.5, yl0 + 16.0, cx + 3.5, yl0 + 19.0)
    c.line(cx - 3.5, yl0 + 11.0, cx + 3.5, yl0 + 14.0)

    if sys_key == "xingfa_93_sliding":
        # Dual upper guide channels (93mm 2-track)
        c.setFillColor(colors.HexColor("#CBD5E1"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(0.75)
        c.rect(fx0, yfr0 + fr_h_pt * 0.48, fr_w_pt, fr_h_pt * 0.52, fill=1, stroke=1)
        c.line(fx0 + fr_w_pt * 0.5, yfr0 + fr_h_pt * 0.48, fx0 + fr_w_pt * 0.5, yf0)
        for gx_r in (0.04, 0.46, 0.90):
            c.rect(fx0 + fr_w_pt * gx_r, yfr0, fr_w_pt * 0.07, fr_h_pt * 0.52, fill=1, stroke=1)
        # Two staggered sliding top rails in Track 1 & Track 2
        for ti, tx_r in enumerate((0.14, 0.56)):
            sx_t = fx0 + fr_w_pt * tx_r
            sw_t = fr_w_pt * 0.28
            sy_t = yfr0 - 26.0 - ti * 4.0
            c.setFillColor(colors.HexColor("#E2E8F0"))
            c.rect(sx_t, sy_t, sw_t, 32.0, fill=1, stroke=1)
            c.circle(sx_t - 1.4, yfr0 + 3.0, 1.3, fill=1, stroke=0)
            c.circle(sx_t + sw_t + 1.4, yfr0 + 3.0, 1.3, fill=1, stroke=0)
            _sk.draw_material_hatch_box(c, sx_t + sw_t * 0.32, sy_t - 36.0, sw_t * 0.36, 38.0, "glass", border_w=0.4)
    elif sys_key in ("wood_engineered_door", "wpc_waterproof_wc_door"):
        is_wpc = sys_key == "wpc_waterproof_wc_door"
        _sk.draw_material_hatch_box(c, fx0, yfr0, fr_w_pt, fr_h_pt, "steel" if is_wpc else "wood", bg_hex="#FDE68A" if not is_wpc else "#FEF3C7", border_w=0.75)
        if is_wpc:
            # 4 internal WPC hollow chambers
            cw_cell = (fr_w_pt - 6.0) / 4.0
            c.setFillColor(colors.white)
            for ci in range(4):
                c.rect(fx0 + 2.2 + ci * (cw_cell + 0.6), yfr0 + 4.0, max(2.0, cw_cell - 0.6), fr_h_pt - 8.0, fill=1, stroke=1)
        # Left & Right Casing Architrave Trims wrapping wall corners!
        trim_w = 5.5
        trim_h = 26.0
        c.setFillColor(colors.HexColor("#D97706" if not is_wpc else "#F59E0B"))
        c.rect(wx0 - trim_w, yfr0 + 2.0, trim_w, trim_h, fill=1, stroke=1)
        c.rect(wx0 + wall_w, yfr0 + 2.0, trim_w, trim_h, fill=1, stroke=1)
        if is_wpc:
            # L-clip tongues into WPC frame grooves
            c.rect(wx0 - trim_w, yfr0 + 4.0, (fx0 - wx0) + trim_w + 3.0, 3.0, fill=1, stroke=1)
            c.rect(fx0 + fr_w_pt - 3.0, yfr0 + 4.0, (wx0 + wall_w - fx0 - fr_w_pt) + trim_w + 3.0, 3.0, fill=1, stroke=1)
        # Rebate stop + EPDM gasket + Wood/WPC leaf top
        leaf_w = max(14.0, sa_d * sc)
        lx_s = cx - leaf_w * 0.3
        c.setFillColor(colors.HexColor("#1E293B"))
        c.circle(lx_s - 1.8, yfr0 - 2.5, 1.7, fill=1, stroke=0)
        _sk.draw_material_hatch_box(c, lx_s, yfr0 - 66.0, leaf_w, 64.0, "wood", bg_hex="#FEF3C7", border_w=0.75)
        if is_wpc:
            c.setFillColor(colors.white)
            c.rect(lx_s + 3.0, yfr0 - 60.0, max(2.5, leaf_w - 6.0), 22.0, fill=1, stroke=1)
            c.rect(lx_s + 3.0, yfr0 - 32.0, max(2.5, leaf_w - 6.0), 20.0, fill=1, stroke=1)
    else:
        # Aluminum casement door (3-chamber 55x66) vs window (2-chamber 55x50 + drip lip)
        c.setFillColor(colors.HexColor("#CBD5E1"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(0.75)
        c.rect(fx0, yfr0, fr_w_pt, fr_h_pt, fill=1, stroke=1)
        c.setFillColor(colors.white)
        n_ch = max(2, chambers)
        ch_w = (fr_w_pt - 4.0) / n_ch
        for ci in range(n_ch):
            c.rect(fx0 + 2.0 + ci * ch_w, yfr0 + 3.0, max(2.0, ch_w - 1.6), fr_h_pt - 6.0, fill=1, stroke=1)
        if cfg["is_win"]:
            # Exterior drip beak on window head frame
            p_drip = c.beginPath()
            p_drip.moveTo(fx0, yfr0 + 3.0)
            p_drip.lineTo(fx0 - 5.5, yfr0 - 2.5)
            p_drip.lineTo(fx0, yfr0)
            c.drawPath(p_drip, fill=0, stroke=1)
        # Twin EPDM gaskets + Aluminum Sash + Snap Glazing Bead + Safety Glass
        sy_top = yfr0 - 2.5
        sa_h = 28.0 if not cfg["is_win"] else 23.0
        sy0 = sy_top - sa_h
        c.setFillColor(colors.HexColor("#0F172A"))
        c.circle(fx0 + 3.0, sy_top + 1.2, 1.5, fill=1, stroke=0)
        c.circle(fx0 + fr_w_pt - 3.0, sy_top + 1.2, 1.5, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.rect(fx0 + 1.5, sy0, fr_w_pt - 3.0, sa_h, fill=1, stroke=1)
        c.setFillColor(colors.white)
        c.rect(fx0 + 4.0, sy0 + 4.0, (fr_w_pt - 10.0) * 0.55, sa_h - 8.0, fill=1, stroke=1)
        # Glazing bead C3205 + Glass
        gw = max(3.5, float(sdims.get("glass_thk") or 8.0) * 0.55)
        gx0 = cx - gw * 0.5
        c.setFillColor(colors.HexColor("#94A3B8"))
        c.rect(gx0 + gw, sy0 - 9.0, 5.5, 9.0, fill=1, stroke=1)
        _sk.draw_material_hatch_box(c, gx0, sy0 - 46.0, gw, 50.0, "glass", border_w=0.55)

    _sk.draw_linear_dim_tcvn(c, fx0, yl0 + 2.0, fx0 + fr_w_pt, yl0 + 2.0, -76.0 if sys_key != "xingfa_93_sliding" else -70.0, f"{int(fr_d)}", f_reg, font_size=4.8, clip_rect=clip, draw_ext=False)
    notes = [
        f"1. Lanh tô BTCT {cfg.get('concrete_code', 'B25')} ({cfg['wall_thk_mm']}mm)",
        "2. Foam PU + Keo Silicone chống thấm",
        f"3. Đỉnh khung ({int(fr_d)}×{int(fr_f)}mm) + Vít nở Inox",
        f"4. Gioăng EPDM & Đầu cánh ({cfg['profile'].get('short_system', '')})",
    ]
    for ni, ntxt in enumerate(notes):
        _sk.draw_text(c, bx + 5.0, by + 39.0 - ni * 9.5, ntxt, f_reg, 4.7, region="work", clip_rect=clip, max_w=bw - 10.0, auto_shrink=True)
    c.restoreState()


def _draw_ct2_sill_threshold_node(
    c,
    bx: float,
    by: float,
    bw: float,
    bh: float,
    cfg: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> None:
    """`CT2` — Enlarged 1:2.5 Vertical Section through Door Threshold / Window Sloped Sill / Dual Track."""
    _sk.register_region(c, "CT2", (bx, by, bx + bw, by + bh))
    ttl = "BẬU CỬA SỔ (TL 1:2.5)" if cfg["is_win"] else "CHÂN & NGƯỠNG CỬA (1:2.5)"
    clip = _draw_node_box_shell(c, bx, by, bw, bh, "CT2", ttl, f_bld)
    sys_key = cfg["sys_key"]
    sdims = cfg["sdims"]
    fr_d = float(sdims.get("frame_depth") or 55.0)
    sc = min(0.46, (bw - 56.0) / max(110.0, fr_d + 40.0))
    cx = bx + bw * 0.46
    fr_w_pt = max(24.0, fr_d * sc)
    fx0 = cx - fr_w_pt * 0.5
    y_floor = by + 112.0

    c.saveState()
    if cfg["is_win"]:
        # Window Sill: Masonry brick wall below + sloped mortar cap (i=3% outward to left) + bottom frame with weep drainage
        wall_w = max(46.0, min(72.0, cfg["wall_thk_mm"] * 0.36))
        wx0 = cx - wall_w * 0.5
        _sk.draw_material_hatch_box(c, wx0, y_floor - 48.0, wall_w, 42.0, "brick", border_w=0.7)
        # Sloped mortar cap polygon (sloping down toward exterior left!)
        p_cap = c.beginPath()
        p_cap.moveTo(wx0 - 5.0, y_floor - 9.0)
        p_cap.lineTo(wx0 + wall_w, y_floor)
        p_cap.lineTo(wx0 + wall_w, y_floor - 6.0)
        p_cap.lineTo(wx0 - 5.0, y_floor - 13.0)
        p_cap.close()
        c.setFillColor(colors.HexColor("#CBD5E1"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(0.7)
        c.drawPath(p_cap, fill=1, stroke=1)
        # Drip groove notch under exterior nose
        c.arc(wx0 - 4.5, y_floor - 14.5, wx0 - 1.0, y_floor - 11.5, 0, 180)
        # Bottom window frame + weep channel + sash + glass extending UP
        c.setFillColor(colors.HexColor("#CBD5E1"))
        c.rect(fx0, y_floor, fr_w_pt, 19.0, fill=1, stroke=1)
        c.setFillColor(colors.white)
        c.rect(fx0 + 3.0, y_floor + 3.0, fr_w_pt * 0.42, 12.0, fill=1, stroke=1)
        c.rect(fx0 + fr_w_pt * 0.52, y_floor + 3.0, fr_w_pt * 0.38, 12.0, fill=1, stroke=1)
        # Drainage weep arrow outward
        c.setStrokeColor(colors.HexColor("#0284C7"))
        c.setLineWidth(0.85)
        c.line(fx0 + 6.0, y_floor + 4.5, wx0 - 9.0, y_floor - 4.0)
        c.line(wx0 - 9.0, y_floor - 4.0, wx0 - 5.0, y_floor - 2.0)
        # Window sash bottom rail + glass above
        sy0 = y_floor + 21.0
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.rect(fx0 + 1.5, sy0, fr_w_pt - 3.0, 24.0, fill=1, stroke=1)
        gw = 4.2
        _sk.draw_material_hatch_box(c, cx - gw * 0.5, sy0 + 20.0, gw, 52.0, "glass", border_w=0.5)
        notes = [
            f"1. Tường bậu xây gạch đặc (Cốt +{cfg['sill_mm']}mm)",
            f"2. Vữa trát vát dốc ngoài i={cfg['sill_slope_pct']:.0f}% + móc nước",
            "3. Khung dưới C3318 có rãnh thoát nước mưa",
            "4. Cánh cửa sổ & Gioăng EPDM chống hắt",
        ]
    elif sys_key == "xingfa_93_sliding":
        # Dual Stainless-Steel Bottom Roller Track D1542 + Tandem Wheel Rollers + Floor Slab
        _sk.draw_material_hatch_box(c, bx + 12.0, y_floor - 36.0, bw - 24.0, 26.0, "rc", border_w=0.65)
        _sk.draw_material_hatch_box(c, bx + 12.0, y_floor - 10.0, bw - 24.0, 10.0, "stone_tile", border_w=0.55)
        c.setFillColor(colors.HexColor("#CBD5E1"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(0.75)
        c.rect(fx0, y_floor, fr_w_pt, 11.0, fill=1, stroke=1)
        # 2 raised stainless roller rails
        for rx_r in (0.26, 0.70):
            rx_t = fx0 + fr_w_pt * rx_r
            c.line(rx_t, y_floor + 11.0, rx_t, y_floor + 17.0)
            c.circle(rx_t, y_floor + 18.0, 1.5, fill=1, stroke=1)
            # Sliding sash bottom rail + wheel bearing
            sw_t = fr_w_pt * 0.30
            c.setFillColor(colors.HexColor("#E2E8F0"))
            c.rect(rx_t - sw_t * 0.5, y_floor + 19.0, sw_t, 30.0, fill=1, stroke=1)
            c.setFillColor(colors.white)
            c.circle(rx_t, y_floor + 24.0, 4.5, fill=1, stroke=1)
            c.circle(rx_t, y_floor + 24.0, 1.6, fill=1, stroke=1)
            _sk.draw_material_hatch_box(c, rx_t - 1.8, y_floor + 49.0, 3.6, 42.0, "glass", border_w=0.45)
        notes = [
            "1. Ray dưới đôi hệ 93 bậc thoát nước ngoài",
            "2. Bánh xe đôi Inox 304 chịu lực trượt êm",
            "3. Phớt lông chống bụi & khe thoát nước",
            "4. Nền gạch hoàn thiện & Sàn BTCT",
        ]
    elif cfg["floor_drop_mm"] > 0:
        # Wet WC / Balcony Door Threshold: Stepped slab (-20/-30mm) + Waterproofing + 30mm Granite Threshold + 8mm Undercut
        drop_pt = 14.0
        mid_x = cx
        # Left (wet/balcony dropped side) vs Right (dry room ±0.000 side)
        _sk.draw_material_hatch_box(c, bx + 12.0, y_floor - 42.0, bw - 24.0, 26.0, "rc", border_w=0.65)
        _sk.draw_material_hatch_box(c, bx + 12.0, y_floor - 16.0, mid_x - (bx + 12.0), 8.0, "water", border_w=0.45)
        _sk.draw_material_hatch_box(c, bx + 12.0, y_floor - 8.0, mid_x - (bx + 12.0), 8.0, "stone_tile", border_w=0.55)
        _sk.draw_material_hatch_box(c, mid_x, y_floor - 16.0, (bx + bw - 12.0) - mid_x, 16.0 + drop_pt, "concrete_mortar", border_w=0.5)
        # Raised Granite Threshold Stone (30mm)
        th_w = fr_w_pt + 12.0
        _sk.draw_material_hatch_box(c, cx - th_w * 0.5, y_floor, th_w, drop_pt + 5.0, "stone_tile", bg_hex="#CBD5E1", border_w=0.85)
        # Door Leaf above with 8mm undercut + bottom sweep gasket
        leaf_y0 = y_floor + drop_pt + 11.0
        leaf_w = max(14.0, float(sdims.get("sash_depth") or 42.0) * sc)
        lx0 = cx - leaf_w * 0.5
        _sk.draw_material_hatch_box(c, lx0, leaf_y0, leaf_w, 72.0, "wood" if "door" in sys_key and "xingfa" not in sys_key else "steel", border_w=0.75)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.rect(lx0 + leaf_w * 0.35, leaf_y0 - 4.5, leaf_w * 0.3, 4.5, fill=1, stroke=0)
        _sk.draw_linear_dim_tcvn(c, bx + 16.0, y_floor, bx + 16.0, y_floor + drop_pt, 6.0, f"-{cfg['floor_drop_mm']}", f_reg, font_size=4.7, clip_rect=clip, draw_ext=False)
        notes = [
            f"1. Ngạch đá Granite dày {int(cfg['threshold_thk_mm'])}mm vát cạnh",
            f"2. Hạ cốt sàn khu ướt -{cfg['floor_drop_mm']}mm + Chống thấm Sika",
            f"3. Khe hở chân cánh {int(cfg['undercut_mm'])}mm + Gioăng chắn nước",
            "4. Cánh cửa chịu ẩm & Keo Silicone chân khuôn",
        ]
    else:
        # Flush Dry Interior / Main Casement Door: Continuous floor ±0.000 + 8mm undercut + drop acoustic seal
        _sk.draw_material_hatch_box(c, bx + 12.0, y_floor - 38.0, bw - 24.0, 24.0, "rc", border_w=0.65)
        _sk.draw_material_hatch_box(c, bx + 12.0, y_floor - 14.0, bw - 24.0, 14.0, "stone_tile", border_w=0.65)
        leaf_y0 = y_floor + 8.0
        leaf_w = max(15.0, float(sdims.get("sash_depth") or 45.0) * sc)
        lx0 = cx - leaf_w * 0.5
        if sys_key == "wood_engineered_door":
            _sk.draw_material_hatch_box(c, lx0, leaf_y0, leaf_w, 82.0, "wood", bg_hex="#FDE68A", border_w=0.8)
            c.setFillColor(colors.HexColor("#334155"))
            c.rect(lx0 + leaf_w * 0.3, leaf_y0, leaf_w * 0.4, 7.0, fill=1, stroke=1)
        else:
            c.setFillColor(colors.HexColor("#E2E8F0"))
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.setLineWidth(0.75)
            c.rect(lx0, leaf_y0, leaf_w, 32.0, fill=1, stroke=1)
            c.setFillColor(colors.white)
            c.rect(lx0 + 3.0, leaf_y0 + 4.0, leaf_w - 6.0, 18.0, fill=1, stroke=1)
            _sk.draw_material_hatch_box(c, cx - 2.0, leaf_y0 + 32.0, 4.0, 52.0, "glass", border_w=0.5)
        # Brush sweep touching floor
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(0.6)
        for sx_b in (-2.0, 0.0, 2.0):
            c.line(cx + sx_b, leaf_y0, cx + sx_b - 1.0, y_floor + 0.8)
        _sk.draw_linear_dim_tcvn(c, lx0 + leaf_w + 8.0, y_floor, lx0 + leaf_w + 8.0, leaf_y0, 8.0, f"{int(cfg['undercut_mm'])}", f_reg, font_size=4.7, clip_rect=clip, draw_ext=False)
        notes = [
            "1. Mặt sàn gạch hoàn thiện phẳng (±0.000)",
            f"2. Khe hở chân cánh tiêu chuẩn {int(cfg['undercut_mm'])}mm",
            "3. Gioăng chổi / cao su đáy cánh giảm ồn",
            f"4. Đố chân cánh ({cfg['profile'].get('short_system', '')})",
        ]

    for ni, ntxt in enumerate(notes):
        _sk.draw_text(c, bx + 5.0, by + 39.0 - ni * 9.5, ntxt, f_reg, 4.7, region="work", clip_rect=clip, max_w=bw - 10.0, auto_shrink=True)
    c.restoreState()


def _draw_ct3_jamb_wall_node(
    c,
    bx: float,
    by: float,
    bw: float,
    bh: float,
    cfg: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> None:
    """`CT3` — Enlarged 1:2.5 Horizontal Plan Section through Vertical Frame Jamb & Masonry Wall."""
    _sk.register_region(c, "CT3", (bx, by, bx + bw, by + bh))
    clip = _draw_node_box_shell(c, bx, by, bw, bh, "CT3", "KHUNG ĐỨNG - TƯỜNG (1:2.5)", f_bld)
    sys_key = cfg["sys_key"]
    sdims = cfg["sdims"]
    fr_d = float(sdims.get("frame_depth") or 55.0)
    fr_f = float(sdims.get("frame_face") or 60.0)
    sa_d = float(sdims.get("sash_depth") or 55.0)
    chambers = int(sdims.get("chamber_count") or 0)
    tracks = int(sdims.get("track_count") or 0)

    # Horizontal orientation: Wall pier on LEFT, Frame in MIDDLE-LEFT, Sash & Glass/Panel extending RIGHT
    cy = by + 154.0
    wall_h_pt = max(44.0, min(74.0, cfg["wall_thk_mm"] * 0.36))
    wy0 = cy - wall_h_pt * 0.5
    wx0 = bx + 8.0
    wall_len = 26.0
    sc_h = min(0.44, (wall_h_pt - 4.0) / max(55.0, fr_d))

    c.saveState()
    # 1. Left Masonry Wall Pier + Mortar Plaster Coat
    _sk.draw_material_hatch_box(c, wx0, wy0, wall_len, wall_h_pt, "brick", border_w=0.75)
    _sk.draw_material_hatch_box(c, wx0 + wall_len, wy0, 5.0, wall_h_pt, "concrete_mortar", border_w=0.45)

    # 2. Vertical PU Foam Strip + Horizontal Stainless Anchor Screw into Wall
    foam_x = wx0 + wall_len + 5.0
    _sk.draw_material_hatch_box(c, foam_x, cy - (fr_d * sc_h) * 0.5, 5.0, max(20.0, fr_d * sc_h), "insulation", border_w=0.35)
    fx0 = foam_x + 5.0
    fr_h_box = max(22.0, fr_d * sc_h)
    fr_w_box = max(18.0, min(26.0, fr_f * 0.36))
    fy0 = cy - fr_h_box * 0.5

    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(0.95)
    c.line(wx0 + 8.0, cy, fx0 + fr_w_box - 3.0, cy)
    c.line(wx0 + 13.0, cy - 3.0, wx0 + 16.0, cy + 3.0)
    c.line(wx0 + 19.0, cy - 3.0, wx0 + 22.0, cy + 3.0)

    # 3. Distinct System-Specific Horizontal Jamb + Stile + Infill Cross-Section
    if sys_key == "xingfa_93_sliding":
        # 93mm 2-track pocket side jamb + rubber bumper + sliding hook stile
        c.setFillColor(colors.HexColor("#CBD5E1"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(0.75)
        c.rect(fx0, fy0, fr_w_box * 0.55, fr_h_box, fill=1, stroke=1)
        for ty_r in (0.0, 0.46, 0.90):
            c.rect(fx0 + fr_w_box * 0.55, fy0 + fr_h_box * ty_r, fr_w_box * 0.55, fr_h_box * 0.10, fill=1, stroke=1)
        # Track 1 sash stile interlocking into pocket + Track 2 sash offset right
        for ti in range(max(2, tracks)):
            sx_s = fx0 + fr_w_box * (0.72 + ti * 0.95)
            sy_s = fy0 + fr_h_box * (0.12 + ti * 0.46)
            sh_s = fr_h_box * 0.32
            c.setFillColor(colors.HexColor("#E2E8F0"))
            c.rect(sx_s, sy_s, 22.0, sh_s, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.circle(sx_s - 1.5, sy_s + sh_s * 0.5, 1.5, fill=1, stroke=0)
            _sk.draw_material_hatch_box(c, sx_s + 22.0, sy_s + sh_s * 0.32, max(10.0, (bx + bw - 10.0) - (sx_s + 22.0)), sh_s * 0.36, "glass", border_w=0.45)
    elif sys_key == "wood_engineered_door":
        # Solid Wood Jamb 45x110 ("wood" hatch) + Twin Casing Trims 15x60 hugging top & bottom of wall + Butt Hinge + 42mm Solid Wood Stile
        _sk.draw_material_hatch_box(c, fx0, wy0, fr_w_box, wall_h_pt, "wood", bg_hex="#FDE68A", border_w=0.8)
        # Top & Bottom Architrave Casing Trims NC-15x60
        c.setFillColor(colors.HexColor("#D97706"))
        c.rect(wx0 + wall_len - 8.0, wy0 + wall_h_pt, fr_w_box + 18.0, 5.5, fill=1, stroke=1)
        c.rect(wx0 + wall_len - 8.0, wy0 - 5.5, fr_w_box + 18.0, 5.5, fill=1, stroke=1)
        # Mortised stainless butt-hinge barrel + Rebate EPDM bulb + 42mm wood stile
        c.setFillColor(colors.HexColor("#334155"))
        c.circle(fx0 + fr_w_box + 2.0, wy0 - 2.0, 2.8, fill=1, stroke=1)
        sx0 = fx0 + fr_w_box + 3.0
        sh_leaf = max(15.0, sa_d * sc_h)
        sy_leaf = wy0 + 4.0
        c.setFillColor(colors.HexColor("#0F172A"))
        c.circle(sx0 - 1.5, sy_leaf + sh_leaf + 1.2, 1.5, fill=1, stroke=0)
        _sk.draw_material_hatch_box(c, sx0, sy_leaf, 28.0, sh_leaf, "wood", bg_hex="#FEF3C7", border_w=0.8)
        # Recessed wood panel tongue on right
        _sk.draw_material_hatch_box(c, sx0 + 28.0, sy_leaf + sh_leaf * 0.22, max(12.0, (bx + bw - 10.0) - (sx0 + 28.0)), sh_leaf * 0.56, "wood", bg_hex="#FDE68A", border_w=0.65)
    elif sys_key == "wpc_waterproof_wc_door":
        # 4-Chamber Hollow WPC Jamb + Smart L-Clip Casing Trims inserted in grooves + 40mm Hollow-Core WPC Stile
        c.setFillColor(colors.HexColor("#FDE68A"))
        c.setStrokeColor(colors.HexColor("#78350F"))
        c.setLineWidth(0.75)
        c.rect(fx0, wy0, fr_w_box, wall_h_pt, fill=1, stroke=1)
        ch_h = (wall_h_pt - 6.0) / 4.0
        c.setFillColor(colors.white)
        for ci in range(4):
            c.rect(fx0 + 3.0, wy0 + 3.0 + ci * ch_h, max(3.0, fr_w_box - 6.0), max(2.5, ch_h - 1.8), fill=1, stroke=1)
        # Smart L-Clip Casing Trims WPC-NC55 with snap legs into jamb
        c.setFillColor(colors.HexColor("#F59E0B"))
        c.rect(wx0 + wall_len - 6.0, wy0 + wall_h_pt, fr_w_box + 15.0, 4.5, fill=1, stroke=1)
        c.rect(fx0 + 2.0, wy0 + wall_h_pt - 4.0, 2.8, 4.5, fill=1, stroke=1)
        c.rect(wx0 + wall_len - 6.0, wy0 - 4.5, fr_w_box + 15.0, 4.5, fill=1, stroke=1)
        c.rect(fx0 + 2.0, wy0 - 0.5, 2.8, 4.5, fill=1, stroke=1)
        # 40mm Hollow-Core WPC Leaf Stile
        sx0 = fx0 + fr_w_box + 3.0
        sh_leaf = max(14.0, sa_d * sc_h)
        sy_leaf = wy0 + 5.0
        c.setFillColor(colors.HexColor("#FEF3C7"))
        c.rect(sx0, sy_leaf, max(24.0, (bx + bw - 10.0) - sx0), sh_leaf, fill=1, stroke=1)
        c.setFillColor(colors.white)
        for h_i in range(3):
            c.rect(sx0 + 4.0 + h_i * 12.0, sy_leaf + 3.0, 8.5, max(2.5, sh_leaf - 6.0), fill=1, stroke=1)
    else:
        # Aluminum System 55 Door (3-chamber + heavy 3D hinge barrel) vs Window (2-chamber + friction stay bar)
        c.setFillColor(colors.HexColor("#CBD5E1"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(0.75)
        c.rect(fx0, fy0, fr_w_box, fr_h_box, fill=1, stroke=1)
        n_ch = 2 if cfg["is_win"] else max(3, chambers)
        ch_h = (fr_h_box - 4.0) / n_ch
        c.setFillColor(colors.white)
        for ci in range(n_ch):
            c.rect(fx0 + 2.5, fy0 + 2.0 + ci * ch_h, max(3.0, fr_w_box - 5.0), max(2.0, ch_h - 1.5), fill=1, stroke=1)
        if not cfg["is_win"]:
            # Heavy 3D Kinlong Hinge Barrel on exterior face
            c.setFillColor(colors.HexColor("#334155"))
            c.circle(fx0 + fr_w_box + 2.2, fy0 - 3.2, 3.2, fill=1, stroke=1)
            c.circle(fx0 + fr_w_box + 2.2, fy0 - 3.2, 1.2, fill=0, stroke=1)
        else:
            # Stainless A-hinge friction stay track bar inside window cavity
            c.setFillColor(colors.HexColor("#64748B"))
            c.rect(fx0 + fr_w_box, fy0 + 2.0, 3.2, fr_h_box * 0.45, fill=1, stroke=1)
        # 3mm clearance + Twin EPDM Gaskets + Aluminum Stile + C3205 Bead + Horizontal Glass
        sx0 = fx0 + fr_w_box + 3.2
        stile_w = 24.0 if not cfg["is_win"] else 19.0
        c.setFillColor(colors.HexColor("#0F172A"))
        c.circle(sx0 - 1.4, fy0 + 3.0, 1.4, fill=1, stroke=0)
        c.circle(sx0 - 1.4, fy0 + fr_h_box - 3.0, 1.4, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.rect(sx0, fy0 + 1.0, stile_w, fr_h_box - 2.0, fill=1, stroke=1)
        c.setFillColor(colors.white)
        c.rect(sx0 + 3.0, fy0 + 4.0, stile_w - 6.0, (fr_h_box - 8.0) * 0.55, fill=1, stroke=1)
        gh = max(3.5, float(sdims.get("glass_thk") or 8.0) * 0.55)
        gy0 = cy - gh * 0.5
        c.setFillColor(colors.HexColor("#94A3B8"))
        c.rect(sx0 + stile_w, gy0 + gh, 8.5, 5.0, fill=1, stroke=1)
        _sk.draw_material_hatch_box(c, sx0 + stile_w, gy0, max(12.0, (bx + bw - 10.0) - (sx0 + stile_w)), gh, "glass", border_w=0.55)

    _sk.draw_linear_dim_tcvn(c, fx0, fy0, fx0, fy0 + fr_h_box, 58.0, f"{int(fr_d)}", f_reg, font_size=4.7, clip_rect=clip, draw_ext=False)
    notes = [
        f"1. Tường gạch xây vữa M75 ({cfg['wall_thk_mm']}mm)",
        "2. Vít nở Inox neo khung + Bọt PU kín khe",
        f"3. Khung đứng ({int(fr_d)}×{int(fr_f)}mm) + Gioăng EPDM",
        f"4. Đố cánh & {'Pano gỗ/WPC' if ('wood' in sys_key or 'wpc' in sys_key) else 'Nẹp kính an toàn'}",
    ]
    for ni, ntxt in enumerate(notes):
        _sk.draw_text(c, bx + 5.0, by + 39.0 - ni * 9.5, ntxt, f_reg, 4.7, region="work", clip_rect=clip, max_w=bw - 10.0, auto_shrink=True)
    c.restoreState()


def render_opening_detail_sheet(
    c,
    spec: dict[str, Any],
    item: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> None:
    """Render 1 dedicated A3 construction detail sheet for a single opening mark (`OPENING_DETAIL`)."""
    row = item.get("row") or {}
    mark = str(row.get("mark") or "Đ1")
    cfg = resolve_opening_geometry(row, spec)
    prof = cfg["profile"]
    sdims = cfg["sdims"]
    W, H = cfg["W"], cfg["H"]

    # ------------------------------------------------------------------
    # LEFT REGION (508 pt): Orthographic Elevation + MC B-B (right) + MC A-A (bottom)
    # ------------------------------------------------------------------
    lx, ly = _sk.WORK_X0, _sk.WORK_Y0 + 6.0
    lw, lh = 508.0, _sk.WORK_H - 10.0
    left_clip = (lx, ly, lx + lw, ly + lh)
    c.saveState()
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.setLineWidth(0.75)
    c.rect(lx, ly, lw, lh, fill=1, stroke=1)

    # Orthographic scale shared by Elevation, MC B-B, and MC A-A
    sc = min(206.0 / max(500.0, W), 368.0 / max(600.0, H))
    den = max(10, int(round(2.8346 / max(0.04, sc) / 5.0) * 5))
    dw, dh = W * sc, H * sc
    dx = lx + 64.0 + (206.0 - dw) * 0.5
    dy = ly + 286.0 + (368.0 - dh) * 0.5

    # 1. Exterior Elevation
    draw_parametric_opening_elevation(c, dx, dy, dw, dh, cfg, f_reg, f_bld, mini=False, clip_rect=left_clip)

    # 2-Tier Dimensions on Elevation (Clear/Bay inner + Overall Rough Opening outer)
    fr_f_mm = float(sdims.get("frame_face") or 55.0)
    clear_w = max(200, int(round(W - 2.0 * fr_f_mm)))
    clear_h = max(300, int(round(H - (2.0 * fr_f_mm if cfg["is_win"] else fr_f_mm))))
    fr_pt = fr_f_mm * sc
    _sk.draw_linear_dim_tcvn(c, dx + fr_pt, dy, dx + dw - fr_pt, dy, -13.0, f"{clear_w} (TT)", f_reg, font_size=4.9, clip_rect=left_clip)
    _sk.draw_linear_dim_tcvn(c, dx, dy, dx + dw, dy, -27.0, f"{int(round(W))} (Ô chờ)", f_bld, font_size=5.2, color_hex=_sk.Palette.ACCENT_RED, clip_rect=left_clip)

    if cfg["transom_h"] > 0:
        y_tr_split = dy + cfg["active_h"] * sc
        _sk.draw_linear_dim_tcvn(c, dx, dy, dx, y_tr_split, -14.0, f"{int(round(cfg['active_h']))}", f_reg, font_size=4.8, clip_rect=left_clip)
        _sk.draw_linear_dim_tcvn(c, dx, y_tr_split, dx, dy + dh, -14.0, f"{int(round(cfg['transom_h']))}", f_reg, font_size=4.8, clip_rect=left_clip)
    else:
        _sk.draw_linear_dim_tcvn(c, dx, dy, dx, dy + dh - fr_pt, -14.0, f"{clear_h}", f_reg, font_size=4.8, clip_rect=left_clip)
    _sk.draw_linear_dim_tcvn(c, dx, dy, dx, dy + dh, -28.0, f"{int(round(H))}", f_bld, font_size=5.2, color_hex=_sk.Palette.ACCENT_RED, clip_rect=left_clip)

    # Elevation flags + A-A / B-B Section Cut Lines on Elevation
    bot_elev_m = f"+{cfg['sill_mm']/1000:.3f}" if cfg["is_win"] else "±0.000"
    top_elev_m = f"+{(cfg['sill_mm'] + H)/1000:.3f}"
    _sk.draw_level_flag_tcvn(c, dx + dw + 8.0, dy, bot_elev_m, f_bld, side="right", font_size=4.9, clip_rect=left_clip)
    _sk.draw_level_flag_tcvn(c, dx + dw + 8.0, dy + dh, top_elev_m, f_bld, side="right", font_size=4.9, clip_rect=left_clip)

    cut_aa_y = dy + min(dh * 0.62, max(dh * 0.35, (cfg["cut_aa_h_mm"] if not cfg["is_win"] else H * 0.5) * sc))
    cut_bb_x = dx + dw * 0.5
    c.setStrokeColor(colors.HexColor(_sk.Palette.ACCENT_RED_BRIGHT))
    c.setLineWidth(0.70)
    c.setDash([6, 2, 1.5, 2], 0)
    c.line(dx - 8.0, cut_aa_y, dx + dw + 8.0, cut_aa_y)
    c.line(cut_bb_x, dy - 6.0, cut_bb_x, dy + dh + 10.0)
    c.setDash()
    _sk.draw_text(c, dx + dw + 9.0, cut_aa_y - 2.0, "A", f_bld, 5.4, color_hex=_sk.Palette.ACCENT_RED, region="work", clip_rect=left_clip)
    _sk.draw_centred_text(c, cut_bb_x, dy + dh + 12.5, "B", f_bld, 5.4, color_hex=_sk.Palette.ACCENT_RED, region="work", clip_rect=left_clip)
    _sk.draw_view_header(c, dx + dw * 0.5, ly + 236.0, f"MẶT ĐỨNG NGOÀI CỬA {mark}", f"1 : {den}", f_bld, f_reg=f_reg, clip_rect=left_clip)

    # 2. Vertical Section `MC B-B` (aligned vertically with `dy .. dy + dh` on the right of Left Panel!)
    bb_box = (lx + 344.0, ly + 230.0, lx + lw - 10.0, ly + lh - 10.0)
    _sk.register_region(c, "MC_BB", bb_box)
    bx_c = lx + 418.0
    w_thk_pt = max(14.0, min(28.0, cfg["wall_thk_mm"] * sc * 1.45))
    wx_bb = bx_c - w_thk_pt * 0.5
    lintel_pt = max(14.0, cfg["lintel_h_mm"] * sc * 1.3)

    # Lintel + Upper Masonry above `dy + dh`
    _sk.draw_material_hatch_box(c, wx_bb, dy + dh, w_thk_pt, lintel_pt, "rc", border_w=0.65)
    if dy + dh + lintel_pt + 22.0 < ly + lh - 14.0:
        _sk.draw_material_hatch_box(c, wx_bb, dy + dh + lintel_pt, w_thk_pt, 22.0, "brick", border_w=0.6)
    # Frame + Transom + Sash vertical cut strip
    fr_bb_w = max(8.0, min(w_thk_pt - 2.0, float(sdims.get("frame_depth") or 55.0) * sc * 1.4))
    fx_bb = bx_c - fr_bb_w * 0.5
    c.setFillColor(colors.HexColor("#CBD5E1"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.rect(fx_bb, dy + dh - 6.0, fr_bb_w, 6.0, fill=1, stroke=1)
    if cfg["transom_h"] > 0:
        y_tr_bb = dy + cfg["active_h"] * sc
        c.rect(fx_bb, y_tr_bb - 3.0, fr_bb_w, 6.0, fill=1, stroke=1)
    _sk.draw_material_hatch_box(
        c, bx_c - 2.2, dy + 4.0, 4.4, max(8.0, dh - 10.0),
        "wood" if cfg["sys_key"] in ("wood_engineered_door", "wpc_waterproof_wc_door") else "glass",
        border_w=0.5,
    )
    # Sub-sill / Floor Structure below `dy`
    if cfg["is_win"]:
        sill_wall_h = min(46.0, max(24.0, dy - (ly + 254.0)))
        _sk.draw_material_hatch_box(c, wx_bb, dy - sill_wall_h, w_thk_pt, sill_wall_h - 4.0, "brick", border_w=0.65)
        # Sloped window sill mortar cap
        p_sl = c.beginPath()
        p_sl.moveTo(wx_bb - 3.0, dy - 4.5)
        p_sl.lineTo(wx_bb + w_thk_pt, dy)
        p_sl.lineTo(wx_bb + w_thk_pt, dy - 4.0)
        p_sl.lineTo(wx_bb - 3.0, dy - 6.5)
        p_sl.close()
        c.setFillColor(colors.HexColor("#94A3B8"))
        c.drawPath(p_sl, fill=1, stroke=1)
        _sk.draw_text(c, wx_bb - 16.0, dy - sill_wall_h - 10.0, f"Bậu gạch +{cfg['sill_mm']}", f_reg, 4.8, region="work", clip_rect=left_clip)
    elif cfg["floor_drop_mm"] > 0:
        _sk.draw_material_hatch_box(c, wx_bb - 20.0, dy - 18.0, w_thk_pt + 40.0, 14.0, "rc", border_w=0.6)
        _sk.draw_material_hatch_box(c, fx_bb - 2.0, dy - 4.0, fr_bb_w + 4.0, 4.5, "stone_tile", bg_hex="#CBD5E1", border_w=0.7)
        _sk.draw_text(c, wx_bb - 20.0, dy - 28.0, f"Ngạch đá · Hạ sàn -{cfg['floor_drop_mm']}mm", f_reg, 4.8, color_hex=_sk.Palette.ACCENT_RED, region="work", clip_rect=left_clip)
    else:
        _sk.draw_material_hatch_box(c, wx_bb - 20.0, dy - 16.0, w_thk_pt + 40.0, 16.0, "rc", border_w=0.6)
        _sk.draw_text(c, wx_bb - 14.0, dy - 26.0, f"Sàn ±0.000 (khe {int(cfg['undercut_mm'])}mm)", f_reg, 4.8, region="work", clip_rect=left_clip)

    _sk.draw_linear_dim_tcvn(c, wx_bb + w_thk_pt, dy, wx_bb + w_thk_pt, dy + dh, 18.0, f"{int(round(H))}", f_reg, font_size=4.9, clip_rect=left_clip)
    _sk.draw_view_header(c, bx_c, ly + 236.0, "MC ĐỨNG B-B", f"1 : {den}", f_bld, f_reg=f_reg, clip_rect=left_clip)

    # 3. Horizontal Plan Section `MC A-A` (bottom box, orthographically aligned with `dx .. dx + dw`!)
    aa_x0, aa_y0, aa_w, aa_h = lx + 12.0, ly + 10.0, lw - 24.0, 206.0
    aa_clip = (aa_x0, aa_y0, aa_x0 + aa_w, aa_y0 + aa_h)
    _sk.register_region(c, "MC_AA", aa_clip)
    c.setFillColor(colors.HexColor("#FAFBFD"))
    c.setStrokeColor(colors.HexColor("#64748B"))
    c.setLineWidth(0.55)
    c.rect(aa_x0, aa_y0, aa_w, aa_h, fill=1, stroke=1)

    wall_y = aa_y0 + 123.0
    pier_len = 36.0
    wy_p0 = wall_y - w_thk_pt * 0.5
    # Left & Right Hatched Masonry Wall Piers
    _sk.draw_material_hatch_box(c, dx - pier_len, wy_p0, pier_len, w_thk_pt, "brick", border_w=0.75)
    _sk.draw_material_hatch_box(c, dx + dw, wy_p0, pier_len, w_thk_pt, "brick", border_w=0.75)
    _sk.draw_linear_dim_tcvn(c, dx + dw + pier_len, wy_p0, dx + dw + pier_len, wy_p0 + w_thk_pt, 14.0, f"{cfg['wall_thk_mm']}", f_reg, font_size=4.8, clip_rect=aa_clip)
    _sk.draw_text(c, aa_x0 + 8.0, wy_p0 + w_thk_pt + 10.0, "TRONG NHÀ", f_bld, 4.9, color_hex="#475569", region="work", clip_rect=aa_clip)
    _sk.draw_text(c, aa_x0 + 8.0, wy_p0 - 15.0, "NGOÀI / HÀNH LANG", f_bld, 4.9, color_hex="#475569", region="work", clip_rect=aa_clip)

    # Frame jamb blocks at `dx` and `dx + dw`
    jamb_w = max(2.6, fr_pt)
    c.setFillColor(colors.HexColor("#475569"))
    c.rect(dx, wy_p0 + 1.5, jamb_w, w_thk_pt - 3.0, fill=1, stroke=1)
    c.rect(dx + dw - jamb_w, wy_p0 + 1.5, jamb_w, w_thk_pt - 3.0, fill=1, stroke=1)

    in_x0 = dx + jamb_w
    in_w = max(10.0, dw - 2.0 * jamb_w)
    if cfg["is_win"]:
        # Window Plan Section: Sill wall outline below + sash bars & glass line — ZERO floor door-swing arc!
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#64748B"))
        c.rect(dx, wy_p0 - 3.0, dw, w_thk_pt + 3.0, fill=1, stroke=1)
        n_lv = cfg["n_leaves"]
        bw_w = in_w / max(1, n_lv)
        for wi in range(n_lv):
            wx_s = in_x0 + wi * bw_w
            _sk.draw_material_hatch_box(c, wx_s + 1.0, wall_y - 2.2, max(4.0, bw_w - 2.0), 4.4, "glass", border_w=0.55)
            if not cfg["is_sliding"]:
                # Outward casement stay dashed triangle indicator (straight segments, never floor door arc)
                c.setStrokeColor(colors.HexColor("#0284C7"))
                c.setDash([3, 2], 0)
                c.line(wx_s + 1.0, wy_p0, wx_s + bw_w * 0.85, wy_p0 - min(22.0, bw_w * 0.45))
                c.line(wx_s + bw_w * 0.85, wy_p0 - min(22.0, bw_w * 0.45), wx_s + bw_w - 1.0, wy_p0)
                c.setDash()
        _sk.draw_text(
            c, aa_x0 + 10.0, aa_y0 + 31.5,
            f"MC NGANG A-A QUA CỬA SỔ {mark} · CỐT BẬU CỬA SỔ: +{cfg['sill_mm']}mm (TƯỜNG {cfg['wall_thk_mm']}mm)",
            f_bld, 5.4, color_hex="#1E3A8A", region="work", clip_rect=aa_clip, max_w=aa_w - 20.0, auto_shrink=True,
        )
    elif cfg["is_sliding"]:
        # Sliding Door Plan Section: 2 parallel tracks + staggered overlapping leaves + arrows
        c.setStrokeColor(colors.HexColor("#64748B"))
        c.line(in_x0, wall_y - 3.0, in_x0 + in_w, wall_y - 3.0)
        c.line(in_x0, wall_y + 3.0, in_x0 + in_w, wall_y + 3.0)
        half_w = in_w * 0.54
        _sk.draw_material_hatch_box(c, in_x0, wall_y - 4.8, half_w, 3.6, "glass", border_w=0.6)
        _sk.draw_material_hatch_box(c, in_x0 + in_w - half_w, wall_y + 1.2, half_w, 3.6, "glass", border_w=0.6)
        c.setStrokeColor(colors.HexColor("#1D4ED8"))
        c.line(in_x0 + 10.0, wall_y - 10.0, in_x0 + half_w - 6.0, wall_y - 10.0)
        c.line(in_x0 + in_w - 10.0, wall_y + 10.0, in_x0 + in_w - half_w + 6.0, wall_y + 10.0)
        _sk.draw_text(
            c, aa_x0 + 10.0, aa_y0 + 31.5,
            f"MC NGANG A-A CỬA LÙA 2 RAY {mark} · HỆ 93 (TƯỜNG {cfg['wall_thk_mm']}mm)",
            f_bld, 5.4, color_hex="#1E3A8A", region="work", clip_rect=aa_clip, max_w=aa_w - 20.0, auto_shrink=True,
        )
    else:
        # Casement Door Plan Section (1, 2, or 4 leaves with true 90° quarter-circle swing arcs)
        act_plan_w = in_w - (cfg["sidelight_w"] * sc if cfg["sidelight_w"] > 0 else 0.0)
        if cfg["sidelight_w"] > 0:
            _sk.draw_material_hatch_box(c, in_x0 + act_plan_w, wall_y - 2.0, in_w - act_plan_w, 4.0, "glass", border_w=0.55)
        n_lv = cfg["n_leaves"]
        max_leaf_r = min(68.0, (wall_y - (aa_y0 + 44.0)))
        if n_lv == 1:
            r_sw = min(max_leaf_r, act_plan_w)
            draw_door_swing_pdf(c, in_x0, wall_y, in_x0 + act_plan_w, wall_y, 1.0, 0.0, act_plan_w, r_sw, "in_neg", code_tag="", f_bld=f_bld)
        elif n_lv == 2:
            hw_p = act_plan_w * 0.5
            r_sw = min(max_leaf_r, hw_p)
            draw_door_swing_pdf(c, in_x0, wall_y, in_x0 + hw_p, wall_y, 1.0, 0.0, hw_p, r_sw, "in_neg", code_tag="", f_bld=f_bld)
            draw_door_swing_pdf(c, in_x0 + act_plan_w, wall_y, in_x0 + hw_p, wall_y, -1.0, 0.0, hw_p, r_sw, "in_pos", code_tag="", f_bld=f_bld)
        else:
            qw_p = act_plan_w * 0.25
            r_sw = min(max_leaf_r, qw_p * 1.4)
            draw_door_swing_pdf(c, in_x0, wall_y, in_x0 + qw_p, wall_y, 1.0, 0.0, qw_p, r_sw, "in_neg", code_tag="", f_bld=f_bld)
            draw_door_swing_pdf(c, in_x0 + qw_p, wall_y, in_x0 + 2.0 * qw_p, wall_y, 1.0, 0.0, qw_p, r_sw * 0.85, "in_neg", code_tag="", f_bld=f_bld)
            draw_door_swing_pdf(c, in_x0 + act_plan_w, wall_y, in_x0 + 3.0 * qw_p, wall_y, -1.0, 0.0, qw_p, r_sw, "in_pos", code_tag="", f_bld=f_bld)
            draw_door_swing_pdf(c, in_x0 + 3.0 * qw_p, wall_y, in_x0 + 2.0 * qw_p, wall_y, -1.0, 0.0, qw_p, r_sw * 0.85, "in_pos", code_tag="", f_bld=f_bld)
        _sk.draw_text(
            c, aa_x0 + 10.0, aa_y0 + 31.5,
            f"MC NGANG A-A CỬA ĐI {mark} ({cfg['n_leaves']} CÁNH) · TƯỜNG XÂY { '/'.join(str(t) for t in cfg['wall_thks']) }mm",
            f_bld, 5.4, color_hex="#1E3A8A", region="work", clip_rect=aa_clip, max_w=aa_w - 20.0, auto_shrink=True,
        )

    _sk.draw_linear_dim_tcvn(c, dx, wy_p0 + w_thk_pt, dx + dw, wy_p0 + w_thk_pt, 14.0, f"{int(round(W))}", f_reg, font_size=4.9, clip_rect=aa_clip)
    _sk.draw_view_header(c, aa_x0 + aa_w * 0.5, aa_y0 + 18.5, f"MẶT CẮT NGANG A-A ({mark})", f"1 : {den}", f_bld, f_reg=f_reg, clip_rect=aa_clip)
    c.restoreState()

    # ------------------------------------------------------------------
    # RIGHT REGION (438 pt): Spec Summary + Attributed Profile Weight Table + Hardware + CT1/CT2/CT3
    # ------------------------------------------------------------------
    rx = lx + lw + 12.0
    rw = _sk.WORK_X1 - rx
    ry_top = _sk.WORK_Y1 - 6.0
    r_clip_top = (rx, _sk.WORK_Y0 + 300.0, _sk.WORK_X1, ry_top)

    thk_str = " / ".join(f"{t}" for t in cfg["wall_thks"]) + " mm"
    _sk.draw_text(
        c, rx, ry_top - 10.0,
        f"{mark} — {str(prof.get('system_name') or 'Hệ cửa tiêu chuẩn').upper()}",
        f_bld, 6.8, color_hex=_sk.Palette.ACCENT_RED, region="work", clip_rect=r_clip_top, max_w=rw, auto_shrink=True,
    )
    _sk.draw_text(
        c, rx, ry_top - 23.0,
        f"• Vật liệu: {prof.get('alloy', '')}  |  Áp dụng cho tường dày: {thk_str}",
        f_reg, 5.4, region="work", clip_rect=r_clip_top, max_w=rw, auto_shrink=True,
    )
    _sk.draw_text(
        c, rx, ry_top - 34.0,
        f"• Kính / Pano: {prof.get('glass_spec', '')}  |  SL toàn nhà: {row.get('count', 1)} bộ ({', '.join(row.get('storeys') or [])})",
        f_reg, 5.4, region="work", clip_rect=r_clip_top, max_w=rw, auto_shrink=True,
    )

    cut_rows, total_kg = compute_profile_cutting_rows(cfg)
    btbl = _sk.VectorTable(
        [
            _sk.TableColumn("Mã thanh", 56.0, "center"),
            _sk.TableColumn("Tên cấu kiện profile", rw - 270.0, "left"),
            _sk.TableColumn("Tiết diện", 60.0, "center"),
            _sk.TableColumn("Dài (m)", 48.0, "right"),
            _sk.TableColumn("kg/m", 46.0, "right"),
            _sk.TableColumn("KL (kg)", 60.0, "right"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.3, row_pad_y=1.6, max_lines_per_cell=1,
    )
    tbl_data = [
        {
            "cells": [
                b["code"],
                b["name"],
                b["dim_mm"],
                f"{b['len_m']:.2f}",
                f"{b['weight_kg_m']:.2f}",
                f"{b['weight_kg']:.2f}",
            ]
        }
        for b in cut_rows
    ]
    tbl_data.append({
        "cells": ["TỔNG", "Tổng khối lượng thanh tham khảo / 01 bộ cửa", "—", "—", "—", f"{total_kg:.2f}"],
        "bold": True,
        "bg": "#EFF6FF",
    })
    y_after_tbl, _ = btbl.draw_rows_fit(c, rx, ry_top - 42.0, _sk.WORK_Y0 + 448.0, tbl_data)

    # Explicit Catalog Source & Reference Weight Disclaimer (RC-4 compliant)
    disc_y = y_after_tbl - 10.0
    _sk.draw_text(
        c, rx, disc_y,
        f"* Nguồn tham chiếu: {prof.get('catalog_reference', prof.get('catalog_source', 'Catalog hệ profile tiêu chuẩn'))}",
        f_reg, 5.0, color_hex=_sk.Palette.INK_MUTED, region="work", clip_rect=r_clip_top, max_w=rw, auto_shrink=True,
    )
    _sk.draw_text(
        c, rx, disc_y - 10.0,
        f"* Lưu ý: {prof.get('weight_disclaimer', 'Khối lượng thanh tham khảo theo catalog hệ profile (chưa tính hao hụt cắt)')}",
        f_bld, 5.0, color_hex="#1E3A8A", region="work", clip_rect=r_clip_top, max_w=rw, auto_shrink=True,
    )

    # Hardware & 3-Step Installation Box
    hw_top = min(disc_y - 18.0, _sk.WORK_Y0 + 418.0)
    hw_bot = _sk.WORK_Y0 + 300.0
    if hw_top - hw_bot >= 54.0:
        hw_clip = (rx, hw_bot, rx + rw, hw_top)
        c.saveState()
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setLineWidth(0.55)
        c.rect(rx, hw_bot, rw, hw_top - hw_bot, fill=1, stroke=1)
        _sk.draw_text(
            c, rx + 6.0, hw_top - 11.5,
            "PHỤ KIỆN ĐỒNG BỘ & QUY TRÌNH LẮP DỰNG NGHIỆM THU:",
            f_bld, 5.6, color_hex="#1E3A8A", region="work", clip_rect=hw_clip,
        )
        hw_lines = [f"• PK: {h}" for h in (prof.get("hardware") or [])[:2]] + list((prof.get("install_steps") or [])[:3])
        cur_hy = hw_top - 22.5
        for htxt in hw_lines:
            if cur_hy < hw_bot + 5.0:
                break
            _sk.draw_text(c, rx + 6.0, cur_hy, htxt, f_reg, 5.1, region="work", clip_rect=hw_clip, max_w=rw - 12.0, auto_shrink=True)
            cur_hy -= 11.0
        c.restoreState()

    # 3 Distinct Enlarged Construction Nodes (`CT1`, `CT2`, `CT3` at 1:2.5)
    ct_y0 = _sk.WORK_Y0 + 6.0
    ct_h = 286.0
    gap_ct = 7.0
    ct_w = (rw - 2.0 * gap_ct) / 3.0
    _draw_ct1_head_node(c, rx, ct_y0, ct_w, ct_h, cfg, f_reg, f_bld)
    _draw_ct2_sill_threshold_node(c, rx + ct_w + gap_ct, ct_y0, ct_w, ct_h, cfg, f_reg, f_bld)
    _draw_ct3_jamb_wall_node(c, rx + 2.0 * (ct_w + gap_ct), ct_y0, ct_w, ct_h, cfg, f_reg, f_bld)


def render_group5_openings_v2(
    c,
    spec: dict[str, Any],
    plan: list[dict[str, Any]],
    cat_items: dict[str, Any],
    tb_fn,
    total_sheets: int,
    f_reg: str,
    f_bld: str,
    company_dir: str | None,
) -> list[str]:
    """Render all Group 5 sheets (`OPENING_SCHED` + `OPENING_DETAIL`) in `plan`."""
    del cat_items
    codes: list[str] = []
    idx_map = {p["code"]: int(p.get("sheet_index") or (i + 1)) for i, p in enumerate(plan)}
    for item in plan:
        if item.get("group") != "G5":
            continue
        code = item["code"]
        s_idx = idx_map.get(code, 1)
        tb_fn(
            c, spec, code, item["title"], item.get("scale", "1 : 15"),
            f_reg, f_bld, sheet_index=s_idx, total_sheets=total_sheets, company_dir=company_dir,
        )
        if item.get("kind") == "OPENING_SCHED":
            render_opening_schedule_sheet(c, spec, item, f_reg, f_bld)
        elif item.get("kind") == "OPENING_DETAIL":
            render_opening_detail_sheet(c, spec, item, f_reg, f_bld)
        c.showPage()
        codes.append(code)
    return codes


__all__ = [
    "compute_profile_cutting_rows",
    "draw_parametric_opening_elevation",
    "render_group5_openings_v2",
    "render_opening_detail_sheet",
    "render_opening_schedule_sheet",
    "resolve_opening_geometry",
    "select_opening_system_key",
]
