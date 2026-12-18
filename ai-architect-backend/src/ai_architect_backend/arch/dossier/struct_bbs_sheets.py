"""2-Column TCVN 5572:2012 Rebar Bending Schedule (`BBS`) & 4-Zone Concrete-Rebar Dashboard (`struct_bbs_sheets.py`)."""
from __future__ import annotations

import math
from typing import Any

from reportlab.lib import colors

from ..rebar_bbs import build_rebar_matrix_by_member_and_dia
from ..struct_detailing import load_structural_design_rules
from . import sheet_kit as _sk

_GROUP_ORDER = [
    "Móng & Cổ cột",
    "Đà kiềng",
    "Cột BTCT",
    "Dầm BTCT",
    "Sàn & Công xôn",
    "Cầu thang BTCT",
    "Lanh tô - Bổ trụ",
    "Bể tự hoại BTCT",
    "Kết cấu Mái",
]


def _draw_bending_shape_vector(
    c,
    bx: float,
    by: float,
    bw: float,
    bh: float,
    shape_code: str,
    dims_mm: list[int],
    f_reg: str,
    *,
    reg_name: str = "",
) -> None:
    """Draw TCVN 5572 vector bending diagram + segment dimensions inside `(bx, by, bw, bh)`."""
    if reg_name:
        _sk.register_region(c, reg_name, (bx, by, bx + bw, by + bh))
    sc = str(shape_code or "00")
    dims = [int(x) for x in (dims_mm or [1000])]
    cx, cy = bx + bw * 0.5, by + bh * 0.44
    clip_r = (bx, by, bx + bw, by + bh)
    c.saveState()
    c.setStrokeColor(colors.HexColor("#1D4ED8"))
    c.setLineWidth(1.25)

    if sc == "51" and len(dims) >= 4:  # Closed stirrup with 135-deg seismic hooks
        rw, rh = min(bw * 0.24, 18.0), min(bh * 0.58, 13.0)
        rx0, ry0 = bx + 12.0, cy - rh * 0.5
        c.rect(rx0, ry0, rw, rh, fill=0, stroke=1)
        c.line(rx0, ry0 + rh, rx0 + 4.2, ry0 + rh - 4.2)
        c.line(rx0 + 2.2, ry0 + rh, rx0 + 6.4, ry0 + rh - 3.8)
        lbl = f"{dims[0]}×{dims[1]}"
        _sk.draw_text(
            c, rx0 + rw + 6.0, cy - 2.0, lbl, f_reg, 4.9,
            color_hex="#0F172A", region="work", clip_rect=clip_r,
            max_w=max(18.0, bw - rw - 22.0), auto_shrink=True,
        )
        c.restoreState()
        return

    p = c.beginPath()
    if sc in ("11", "21"):  # U-bar / L-bar / Top cap bar
        x0, x1 = bx + 10.0, bx + bw - 10.0
        leg = min(8.0, bh * 0.34)
        if len(dims) >= 3:
            yb = cy - leg * 0.42
            p.moveTo(x0, yb + leg)
            p.lineTo(x0, yb)
            p.lineTo(x1, yb)
            p.lineTo(x1, yb + leg)
            lbl = f"{dims[0]} | {dims[1]} | {dims[-1]}"
        else:
            yb = cy - leg * 0.42
            p.moveTo(x0, yb + leg)
            p.lineTo(x0, yb)
            p.lineTo(x1, yb)
            lbl = f"{dims[0]} | {dims[-1]}"
        c.drawPath(p, fill=0, stroke=1)
    elif sc == "26":  # Cranked stair bar
        x0, x1 = bx + 8.0, bx + bw - 8.0
        p.moveTo(x0, cy - 4.2)
        p.lineTo(x0 + bw * 0.18, cy - 4.2)
        p.lineTo(x1 - bw * 0.18, cy + 4.2)
        p.lineTo(x1, cy + 4.2)
        c.drawPath(p, fill=0, stroke=1)
        lbl = f"{dims[0]}-{dims[1] if len(dims) > 1 else ''}"
    else:  # "00" Straight bar
        p.moveTo(bx + 8.0, cy - 2.0)
        p.lineTo(bx + bw - 8.0, cy - 2.0)
        c.drawPath(p, fill=0, stroke=1)
        lbl = f"L={dims[0]}"

    _sk.draw_centred_text(
        c, cx, by + bh - 6.6, lbl, f_reg, 4.7,
        color_hex="#0F172A", region="work", clip_rect=clip_r,
        max_w=bw - 4.0, auto_shrink=True,
    )
    c.restoreState()


def _infer_group(row: dict[str, Any]) -> str:
    if row.get("member_group"):
        return str(row["member_group"])
    mk = str(row.get("bar_mark") or "").upper()
    if mk.startswith("M") and not mk.startswith("MAI"):
        return "Móng & Cổ cột"
    if mk.startswith("DK"):
        return "Đà kiềng"
    if mk.startswith("C") and not mk.startswith("CX"):
        return "Cột BTCT"
    if mk.startswith("D"):
        return "Dầm BTCT"
    if mk.startswith(("S", "CX")):
        return "Sàn & Công xôn"
    if mk.startswith("TH"):
        return "Cầu thang BTCT"
    if mk.startswith(("LT", "BT", "GT")):
        return "Lanh tô - Bổ trụ"
    if mk.startswith("BPH"):
        return "Bể tự hoại BTCT"
    if mk.startswith("MAI"):
        return "Kết cấu Mái"
    return "Cấu kiện khác"


def paginate_bbs_into_2col_pages(
    spec: dict[str, Any],
    bbs_info: dict[str, Any],
    prelim_bbs: dict[str, Any],
) -> list[dict[str, Any]]:
    """Group BBS rows by structural element and pack into 2-column A3 pages."""
    rules = load_structural_design_rules(spec)
    rows_per_col = max(18, min(30, int((rules.get("layout_rules") or {}).get("bbs_rows_per_column") or 26)))
    approved = bool(bbs_info.get("approved"))
    rows_src = list(bbs_info.get("bars") or []) if approved else list(prelim_bbs.get("rows") or [])

    grouped: dict[str, list[dict[str, Any]]] = {}
    for r in rows_src:
        grp = _infer_group(r)
        grouped.setdefault(grp, []).append(r)

    ordered_groups = [g for g in _GROUP_ORDER if g in grouped] + [g for g in grouped if g not in _GROUP_ORDER]
    stream: list[dict[str, Any]] = []
    for grp in ordered_groups:
        g_rows = grouped[grp]
        g_mass = sum(float(r.get("mass_kg") if approved else r.get("total_mass_kg") or 0.0) for r in g_rows)
        stream.append({"is_group": True, "group_name": grp, "group_mass_kg": round(g_mass, 1), "count_lines": len(g_rows)})
        for r in g_rows:
            stream.append({"is_group": False, "row": r})

    # Pack into columns (`rows_per_col` slots per column; group header counts as 0.7 -> 1 slot)
    cols: list[list[dict[str, Any]]] = []
    cur_col: list[dict[str, Any]] = []
    for it in stream:
        if len(cur_col) >= rows_per_col:
            cols.append(cur_col)
            cur_col = []
        # Avoid orphan group header as the very last line of a column
        if it["is_group"] and len(cur_col) == rows_per_col - 1:
            cols.append(cur_col)
            cur_col = []
        cur_col.append(it)
    if cur_col:
        cols.append(cur_col)
    if not cols:
        cols = [[]]

    pages: list[dict[str, Any]] = []
    for i in range(0, len(cols), 2):
        pages.append({
            "left_items": cols[i],
            "right_items": cols[i + 1] if (i + 1) < len(cols) else [],
        })
    return pages


def _draw_bbs_column_table(
    c,
    x0: float,
    y_top: float,
    col_w: float,
    items: list[dict[str, Any]],
    approved: bool,
    f_reg: str,
    f_bld: str,
    page_tag: str,
    col_tag: str,
) -> float:
    """Draw one 472pt BBS half-page table (`8 columns`, grouped headers + vector bending shapes)."""
    widths = [44.0, 80.0, 24.0, 140.0, 46.0, 32.0, 48.0, col_w - 414.0]
    headers = ["SH", "Cấu kiện", "Ø", "Hình uốn 5572", "L cắt", "SL", "Tổng m", "KL kg"]
    aligns = ["center", "left", "center", "center", "right", "right", "right", "right"]

    hdr_h = 18.0
    cur_y = y_top - hdr_h
    c.saveState()
    c.setFillColor(colors.HexColor(_sk.Palette.SURFACE_HEADER))
    c.setStrokeColor(colors.HexColor("#334155"))
    c.setLineWidth(_sk.PenWeights.TABLE_BORDER)
    c.rect(x0, cur_y, col_w, hdr_h, fill=1, stroke=1)
    cx = x0
    for hi, (hw, htxt) in enumerate(zip(widths, headers)):
        if hi > 0:
            c.setStrokeColor(colors.HexColor("#64748B"))
            c.line(cx, cur_y, cx, y_top)
        _sk.draw_centred_text(
            c, cx + hw * 0.5, cur_y + 5.5, htxt, f_bld, 5.8,
            color_hex="#FFFFFF", region="work",
            clip_rect=(cx, cur_y, cx + hw, y_top), max_w=hw - 4.0, auto_shrink=True,
        )
        cx += hw

    row_h_data = 23.0
    row_h_grp = 15.5
    for ri, it in enumerate(items):
        if it.get("is_group"):
            y_bot = cur_y - row_h_grp
            c.setFillColor(colors.HexColor("#DBEAFE"))
            c.setStrokeColor(colors.HexColor("#93C5FD"))
            c.rect(x0, y_bot, col_w, row_h_grp, fill=1, stroke=1)
            lbl_g = f"NHÓM: {str(it['group_name']).upper()} ({it['count_lines']} mục · {it['group_mass_kg']:,.1f} kg)"
            _sk.draw_text(
                c, x0 + 5.0, y_bot + 4.5, lbl_g, f_bld, 5.8,
                color_hex="#1E3A8A", region="work",
                clip_rect=(x0, y_bot, x0 + col_w, cur_y), max_w=col_w - 10.0, auto_shrink=True,
            )
            cur_y = y_bot
            continue

        r = it["row"]
        y_bot = cur_y - row_h_data
        bg = "#FFFFFF" if ri % 2 == 0 else _sk.Palette.SURFACE_LIGHT
        c.setFillColor(colors.HexColor(bg))
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.rect(x0, y_bot, col_w, row_h_data, fill=1, stroke=1)

        dia = int(r.get("diameter_mm") or 12)
        mass = float(r.get("mass_kg") if approved else r.get("total_mass_kg") or 0.0)
        cut_mm = int(round(float(r.get("cut_length_mm") or 0.0)))
        cnt = int(r.get("count") or 0)
        tot_m = float(r.get("total_length_m") or 0.0)
        sc_code = str(r.get("shape_code") or "00")
        dims_mm = r.get("dims_mm") or [cut_mm]

        vals = [
            str(r.get("bar_mark", "")),
            str(r.get("member") or r.get("member_id") or ""),
            f"Ø{dia}",
            "",
            f"{cut_mm:,}",
            str(cnt),
            f"{tot_m:.1f}",
            f"{mass:.1f}",
        ]
        cx = x0
        for ci, (cw, val, al) in enumerate(zip(widths, vals, aligns)):
            if ci > 0:
                c.setStrokeColor(colors.HexColor("#CBD5E1"))
                c.line(cx, y_bot, cx, cur_y)
            clip_cell = (cx, y_bot, cx + cw, cur_y)
            if ci == 3:
                _draw_bending_shape_vector(
                    c, cx + 1.5, y_bot + 1.2, cw - 3.0, row_h_data - 2.4,
                    sc_code, dims_mm, f_reg,
                    reg_name=f"BBS_SHAPE_{page_tag}_{col_tag}_{ri}",
                )
            else:
                ty = y_bot + row_h_data * 0.36
                if al == "right":
                    _sk.draw_right_text(c, cx + cw - 3.0, ty, val, f_reg, 5.2, color_hex=_sk.Palette.INK, region="work", clip_rect=clip_cell, max_w=cw - 5.0, auto_shrink=True)
                elif al == "center":
                    _sk.draw_centred_text(c, cx + cw * 0.5, ty, val, f_bld if ci == 0 else f_reg, 5.2, color_hex=_sk.Palette.ACCENT_BLUE if ci == 0 else _sk.Palette.INK, region="work", clip_rect=clip_cell, max_w=cw - 4.0, auto_shrink=True)
                else:
                    _sk.draw_text(c, cx + 3.0, ty, val, f_reg, 5.1, color_hex=_sk.Palette.INK, region="work", clip_rect=clip_cell, max_w=cw - 5.0, auto_shrink=True)
            cx += cw
        cur_y = y_bot

    c.restoreState()
    return cur_y


def render_bbs_page_sheet(
    c,
    spec: dict[str, Any],
    item: dict[str, Any],
    bbs_info: dict[str, Any],
    prelim_bbs: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> None:
    """Render one 2-column TCVN 5572 Rebar BBS page."""
    approved = bool(bbs_info.get("approved"))
    col_w = (_sk.WORK_W - 14.0) * 0.5
    y_top = _sk.WORK_Y1 - 26.0
    left_items = item.get("left_items") or []
    right_items = item.get("right_items") or []

    _draw_bbs_column_table(
        c, _sk.WORK_X0, y_top, col_w, left_items, approved, f_reg, f_bld,
        str(item.get("code", "BBS")), "L",
    )
    if right_items:
        _draw_bbs_column_table(
            c, _sk.WORK_X0 + col_w + 14.0, y_top, col_w, right_items, approved, f_reg, f_bld,
            str(item.get("code", "BBS")), "R",
        )

    # Page subtotal & global status strip
    pg_rows = [it["row"] for it in (left_items + right_items) if not it.get("is_group")]
    pg_mass = sum(float(r.get("mass_kg") if approved else r.get("total_mass_kg") or 0.0) for r in pg_rows)
    if approved:
        msg = (
            f"Trang này: {len(pg_rows)} dòng ({pg_mass:,.1f} kg) | "
            f"KS phê duyệt: {bbs_info.get('approver_name')} ({bbs_info.get('approval_id')}) | "
            f"Tổng thép ròng: {bbs_info.get('total_net_mass_kg', 0):,.1f} kg | Thép cây 11.7m: {bbs_info.get('total_purchased_stock_mass_kg', 0):,.1f} kg"
        )
        _sk.draw_text(c, _sk.WORK_X0, _sk.WORK_Y0 + 8.0, msg, f_bld, 6.6, color_hex="#14532D", region="work", max_w=_sk.WORK_W - 8.0, auto_shrink=True)
    else:
        _sk.draw_watermark(c, "SƠ BỘ THAM KHẢO — CHƯA KÝ DUYỆT (NULL != 0)", f_bld)
        msg = (
            f"Trang này: {len(pg_rows)} dòng ({pg_mass:,.1f} kg) | "
            f"TỔNG THÉP SƠ BỘ TCVN 5574: {prelim_bbs.get('total_mass_kg_prelim', 0):,.1f} kg (~{prelim_bbs.get('steel_ratio_kg_m3_prelim', 0)} kg/m³ BT) — "
            f"CHỜ KỸ SƯ KÝ DUYỆT (HỢP ĐỒNG GIỮ NULL != 0)"
        )
        _sk.draw_text(c, _sk.WORK_X0, _sk.WORK_Y0 + 8.0, msg, f_bld, 6.4, color_hex="#991B1B", region="work", max_w=_sk.WORK_W - 8.0, auto_shrink=True)


def render_summary_dashboard_sheet(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    bbs_info: dict[str, Any],
    prelim_bbs: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> float:
    """Render 4-zone Concrete & Rebar Summary Dashboard (`KC-NN`) and return exact `grand_total_kg`."""
    rules = load_structural_design_rules(spec)
    sanity = rules.get("market_sanity_reference") or {}
    approved = bool(bbs_info.get("approved"))
    rows_src = list(bbs_info.get("bars") or []) if approved else list(prelim_bbs.get("rows") or [])
    matrix = build_rebar_matrix_by_member_and_dia(rows_src, approved=approved)
    grand_kg = float(matrix.get("grand_total_kg") or 0.0)

    y_top = _sk.WORK_Y1 - 26.0
    gap = 12.0
    left_w = 398.0
    right_w = _sk.WORK_W - left_w - gap
    rx = _sk.WORK_X0 + left_w + gap
    mid_y = _sk.WORK_Y0 + (_sk.WORK_H - 36.0) * 0.46

    # --- ZONE 1 (Top-Left): Concrete Volume Breakdown ---
    _sk.draw_text(c, _sk.WORK_X0, y_top, "1. THỐNG KÊ BÊ TÔNG KẾT CẤU THEO CẤU KIỆN", f_bld, 7.2, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
    conc_rows_src = sdet.get("concrete_volume_breakdown") or []
    rc_tot = sum(float(x.get("volume_m3") or 0.0) for x in conc_rows_src if "B10" not in str(x.get("grade", "")) and "Vữa" not in str(x.get("grade", "")))
    lean_tot = sum(float(x.get("volume_m3") or 0.0) for x in conc_rows_src if "B10" in str(x.get("grade", "")))
    conc_tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Cấu kiện BT / Xây", 150.0, "left"),
            _sk.TableColumn("Mác", 74.0, "center"),
            _sk.TableColumn("KL (m³)", 58.0, "right"),
            _sk.TableColumn("Ghi chú", left_w - 282.0, "left"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.6, row_pad_y=1.9, max_lines_per_cell=1, min_row_h=12.5,
    )
    c_rows = [{"cells": [x["category"], x["grade"], f"{float(x['volume_m3']):,.2f}", x["note"]]} for x in conc_rows_src]
    c_rows.append({"cells": ["TỔNG BT KẾT CẤU (CHÍNH)", sdet.get("concrete_grade", "B25"), f"{rc_tot:,.2f}", "Chưa gồm lót B10"], "bold": True, "bg": "#DBEAFE"})
    conc_tbl.draw_rows_fit(c, _sk.WORK_X0, y_top - 10.0, mid_y + 12.0, c_rows)

    # --- ZONE 2 (Top-Right): Steel Mass Matrix [Member Group x Diameter Ø6..Ø25] ---
    _sk.draw_text(c, rx, y_top, "2. MA TRẬN KHỐI LƯỢNG CỐT THÉP: CẤU KIỆN × ĐƯỜNG KÍNH (kg)", f_bld, 7.2, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
    dias = matrix["diameters"]
    d_col_w = 34.0
    grp_col_w = 104.0
    tot_col_w = right_w - grp_col_w - len(dias) * d_col_w
    mat_cols = [_sk.TableColumn("Cấu kiện", grp_col_w, "left")] + [
        _sk.TableColumn(f"Ø{d}", d_col_w, "right") for d in dias
    ] + [_sk.TableColumn("Tổng kg", tot_col_w, "right")]
    mat_tbl = _sk.VectorTable(mat_cols, font_reg=f_reg, font_bld=f_bld, font_size=5.2, row_pad_y=2.1, max_lines_per_cell=1, min_row_h=13.0)
    m_rows = []
    for g in matrix["groups"]:
        cells = [g["group"]] + [f"{g['by_dia'][d]:.1f}" if g["by_dia"][d] > 0 else "-" for d in dias] + [f"{g['total_kg']:,.1f}"]
        m_rows.append({"cells": cells})
    tot_cells = ["TỔNG CỘNG BBS"] + [f"{matrix['total_by_dia'][d]:.1f}" if matrix["total_by_dia"][d] > 0 else "-" for d in dias] + [f"{grand_kg:,.1f}"]
    m_rows.append({"cells": tot_cells, "bold": True, "bg": "#FEF3C7" if not approved else "#DCFCE7"})
    mat_tbl.draw_rows_fit(c, rx, y_top - 10.0, mid_y + 12.0, m_rows)

    # --- ZONE 3 (Bottom-Left): Techno-Economic Indicators & Null != 0 Contract Gate ---
    y_bot_hdr = mid_y - 4.0
    _sk.draw_text(c, _sk.WORK_X0, y_bot_hdr, "3. CHỈ TIÊU KINH TẾ - KỸ THUẬT & TRẠNG THÁI HỢP ĐỒNG (NULL != 0)", f_bld, 7.0, color_hex=_sk.Palette.ACCENT_RED, region="work")
    site = spec.get("site") or {}
    occ_cnt = max(1, len([s for s in (spec.get("storeys") or []) if not s.get("is_roof") and not str(s.get("id", "")).upper().startswith("R")]))
    gfa_m2 = max(20.0, (float(site.get("width_mm") or 5000.0) / 1000.0) * (float(site.get("depth_mm") or 15500.0) / 1000.0) * 0.85 * occ_cnt)
    steel_ratio = round(grand_kg / max(1.0, rc_tot), 1)
    conc_ratio = round(rc_tot / gfa_m2, 2)
    rng_s = sanity.get("steel_kg_per_m3_rc_range") or [80, 130]
    rng_c = sanity.get("concrete_m3_per_m2_gfa_range") or [0.22, 0.42]

    ind_w = 455.0
    ind_tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Chỉ tiêu tổng hợp", 195.0, "left"),
            _sk.TableColumn("Giá trị", 90.0, "right"),
            _sk.TableColumn("Ghi chú / Tham khảo", ind_w - 285.0, "left"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.6, row_pad_y=2.2, max_lines_per_cell=1, min_row_h=13.5,
    )
    band_le10 = sum(matrix["total_by_dia"][d] for d in (6, 8, 10))
    band_mid = sum(matrix["total_by_dia"][d] for d in (12, 14, 16, 18))
    band_big = sum(matrix["total_by_dia"][d] for d in (20, 22, 25))
    ind_rows = [
        {"cells": ["Tổng bê tông kết cấu chính", f"{rc_tot:,.2f} m³", f"BT lót B10: {lean_tot:,.2f} m³"]},
        {"cells": ["Tổng thép khớp bảng BBS", f"{grand_kg:,.1f} kg", "Đã duyệt KS" if approved else "Sơ bộ tham khảo (Null != 0)"], "bold": True},
        {"cells": ["Phân nhóm Ø<=10 / 12..18 / >18", f"{band_le10:,.0f} / {band_mid:,.0f} / {band_big:,.0f}", "Đơn vị: kg theo nhóm đường kính"]},
        {"cells": ["Hàm lượng thép / m³ BT", f"{steel_ratio:.1f} kg/m³", f"Thông lệ: {rng_s[0]}–{rng_s[1]} kg/m³"]},
        {"cells": ["Chỉ tiêu BT / m² sàn xây dựng", f"{conc_ratio:.2f} m³/m²", f"Thông lệ: {rng_c[0]}–{rng_c[1]} m³/m²"]},
        {
            "cells": [
                "Trạng thái Hợp đồng BOQ",
                "ĐÃ MỞ KHÓA" if approved else "NULL != 0",
                f"KS: {bbs_info.get('approver_name')} ({bbs_info.get('approval_id')})" if approved else "Thép HĐ giữ None (0 VND drift)",
            ],
            "bold": True,
            "bg": "#DCFCE7" if approved else "#FEF2F2",
        },
    ]
    y_after_ind, _ = ind_tbl.draw_rows_fit(c, _sk.WORK_X0, y_bot_hdr - 10.0, _sk.WORK_Y0 + 30.0, ind_rows)
    disc_txt = str(sanity.get("disclaimer_vi") or "Ngưỡng tham khảo kỹ thuật — hợp đồng giữ Null != 0 khi chưa duyệt BBS.")
    _sk.draw_text(c, _sk.WORK_X0, max(_sk.WORK_Y0 + 10.0, y_after_ind - 14.0), f"Lưu ý: {disc_txt}", f_reg, 5.5, color_hex=_sk.Palette.INK_MUTED, region="work", max_w=ind_w, auto_shrink=True)

    # --- ZONE 4 (Bottom-Right): Horizontal Bar Chart of Rebar Mass by Member Group ---
    cx_chart = _sk.WORK_X0 + ind_w + 14.0
    cw_chart = _sk.WORK_X1 - cx_chart
    ch_chart = (y_bot_hdr - 6.0) - (_sk.WORK_Y0 + 12.0)
    pal_cycle = ["#1D4ED8", "#0F766E", "#DC2626", "#D97706", "#7C3AED", "#0284C7", "#475569", "#15803D", "#B91C1C"]
    bars = []
    for gi, g in enumerate(sorted(matrix["groups"], key=lambda x: x["total_kg"], reverse=True)):
        pct = (g["total_kg"] / max(1e-6, grand_kg)) * 100.0
        bars.append((f"{g['group']} ({g['total_kg']:,.0f}kg)", round(pct, 1), pal_cycle[gi % len(pal_cycle)]))
    chart = _sk.HorizontalBarChart(f_reg, f_bld)
    chart.draw(c, cx_chart, y_bot_hdr - 6.0, cw_chart, ch_chart, "4. TỶ TRỌNG KHỐI LƯỢNG CỐT THÉP THEO CẤU KIỆN (%)", bars, value_suffix="%")

    if not approved:
        _sk.draw_watermark(c, "SƠ BỘ THAM KHẢO — CHƯA KÝ DUYỆT (NULL != 0)", f_bld)
    return grand_kg


__all__ = [
    "paginate_bbs_into_2col_pages",
    "render_bbs_page_sheet",
    "render_summary_dashboard_sheet",
]
