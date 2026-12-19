"""PHẦN ĐIỆN (`E100–E114`) — Revits-grade Electrical Lighting, Power, Earthing, Lightning, ELV & Shop Details."""
from __future__ import annotations

import math
from typing import Any

from reportlab.lib import colors

from ..dossier import sheet_kit as _sk
from .canvas_kit import (
    WORK_H,
    WORK_W,
    WORK_X0,
    WORK_X1,
    WORK_Y0,
    WORK_Y1,
    TagPlacer,
    draw_mep_title_block,
    draw_plan_underlay,
    draw_section_cover_sheet,
    fit_plan_scale,
    group_typical_storeys,
)


def _draw_arrowhead(c, x1: float, y1: float, x2: float, y2: float, col_hex: str, size: float = 4.0) -> None:
    ang = math.atan2(y2 - y1, x2 - x1)
    c.saveState()
    c.setFillColor(colors.HexColor(col_hex))
    p = c.beginPath()
    p.moveTo(x2, y2)
    p.lineTo(x2 - size * math.cos(ang - 0.42), y2 - size * math.sin(ang - 0.42))
    p.lineTo(x2 - size * math.cos(ang + 0.42), y2 - size * math.sin(ang + 0.42))
    p.close()
    c.drawPath(p, fill=1, stroke=0)
    c.restoreState()


def _draw_curved_switch_spline(c, p1: tuple[float, float], p2: tuple[float, float], col_hex: str = "#D946EF") -> tuple[float, float]:
    """Draw a smooth bowed spline arc (Revit lighting switch-to-fixture wire) and return arc midpoint."""
    x1, y1 = p1
    x2, y2 = p2
    dx, dy = x2 - x1, y2 - y1
    dist = math.hypot(dx, dy)
    if dist < 4.0:
        return x1, y1
    nx, ny = -dy / dist, dx / dist
    bow = min(22.0, max(6.0, dist * 0.20))
    cx_p = 0.5 * (x1 + x2) + nx * bow
    cy_p = 0.5 * (y1 + y2) + ny * bow

    c.saveState()
    c.setStrokeColor(colors.HexColor(col_hex))
    c.setLineWidth(1.0)
    p = c.beginPath()
    p.moveTo(x1, y1)
    p.curveTo(
        x1 + (cx_p - x1) * 0.65,
        y1 + (cy_p - y1) * 0.65,
        x2 + (cx_p - x2) * 0.65,
        y2 + (cy_p - y2) * 0.65,
        x2,
        y2,
    )
    c.drawPath(p, fill=0, stroke=1)
    c.restoreState()
    _draw_arrowhead(c, cx_p, cy_p, x2, y2, col_hex, size=4.2)
    return 0.25 * x1 + 0.5 * cx_p + 0.25 * x2, 0.25 * y1 + 0.5 * cy_p + 0.25 * y2


def _render_e101_single_line(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> None:
    from ..dossier.dossier_standard import derive_project_dossier_profile

    prof = derive_project_dossier_profile(spec)
    is_1p = prof["elec_phases"] == 1
    esch = spec.get("elec_schedule") or {}
    panels = esch.get("panels") or []
    roof_p = esch.get("roof_panel") or {}
    draw_mep_title_block(
        c, spec, "E101",
        "SƠ ĐỒ NGUYÊN LÝ CẤP ĐIỆN\n& PHỤ TẢI TỔNG (1 PHA 220V)" if is_1p else "SƠ ĐỒ NGUYÊN LÝ CẤP ĐIỆN\n& CÂN BẰNG PHA TỦ ĐIỆN TỔNG",
        "Sơ đồ", f_reg, f_bld, "PHẦN ĐIỆN (TCVN 9206)"
    )

    # Top: Single-line block diagram (MSB -> DB-F1..Fn + DB-ROOF)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.setFillColor(colors.white)
    c.rect(WORK_X0, 440.0, WORK_W, WORK_Y1 - 440.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E3A8A"))
    c.rect(WORK_X0, WORK_Y1 - 22.0, WORK_W, 22.0, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 8.2)
    c.drawString(WORK_X0 + 10.0, WORK_Y1 - 15.0, "1. SƠ ĐỒ ĐƠN TUYẾN TỦ ĐIỆN TỔNG MSB -> CÁC TỦ PHÂN PHỐI TẦNG (DB)")

    msb_cx = WORK_X0 + WORK_W * 0.5
    msb_y = WORK_Y1 - 80.0
    msb_w = min(380.0, WORK_W - 40.0)
    msb_x0 = msb_cx - msb_w * 0.5
    c.setFillColor(colors.HexColor("#FEF2F2"))
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.2)
    c.rect(msb_x0, msb_y - 22.0, msb_w, 44.0, fill=1, stroke=1)
    msb_clip = (msb_x0 + 4.0, msb_y - 22.0, msb_x0 + msb_w - 4.0, msb_y + 22.0)
    msb_hdr = "TỦ ĐIỆN TỔNG MSB-MAIN (1P 220V - 50Hz)" if is_1p else "TỦ ĐIỆN TỔNG MSB-MAIN (3P 380/220V)"
    def_brk = "MCB 2P-63A" if is_1p else "MCCB 3P-80A"
    def_fdr = "Cu/XLPE 2x16+E16 mm²" if is_1p else "Cu/XLPE/PVC 4x25+E16"
    _sk.draw_centred_text(
        c, msb_cx, msb_y + 7.0, msb_hdr, f_bld, 8.2,
        color_hex="#991B1B", region="work", clip_rect=msb_clip, max_w=msb_w - 16.0, auto_shrink=True,
    )
    _sk.draw_centred_text(
        c, msb_cx, msb_y - 5.0, f"{esch.get('msb_main_breaker', def_brk)} · SPD Type 2 40kA", f_reg, 6.8,
        color_hex="#0F172A", region="work", clip_rect=msb_clip, max_w=msb_w - 16.0, auto_shrink=True,
    )
    _sk.draw_centred_text(
        c, msb_cx, msb_y - 16.0, f"Nguồn cấp: {esch.get('incoming_feeder', def_fdr)} · R_tiếp địa <= 4 Ohm", f_reg, 6.8,
        color_hex="#0F172A", region="work", clip_rect=msb_clip, max_w=msb_w - 16.0, auto_shrink=True,
    )

    bus_y = msb_y - 46.0
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.8)
    c.line(msb_cx, msb_y - 22.0, msb_cx, bus_y)

    all_dbs = list(panels) + ([roof_p] if roof_p.get("panel_id") else [])
    n_db = max(1, len(all_dbs))
    col_step = min(155.0, (WORK_W - 60.0) / n_db)
    start_db_x = msb_cx - 0.5 * (n_db - 1) * col_step
    if n_db > 1:
        c.line(start_db_x, bus_y, start_db_x + (n_db - 1) * col_step, bus_y)

    for di, db in enumerate(all_dbs):
        dx = start_db_x + di * col_step
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setLineWidth(1.1)
        c.line(dx, bus_y, dx, bus_y - 26.0)
        box_w = min(136.0, col_step - 12.0)
        box_y = bus_y - 146.0
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#1E293B"))
        c.rect(dx - box_w * 0.5, box_y, box_w, 120.0, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#1E293B"))
        c.rect(dx - box_w * 0.5, box_y + 100.0, box_w, 20.0, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(f_bld, 7.6)
        c.drawCentredString(dx, box_y + 106.0, str(db.get("panel_id", f"DB-{di+1}")))
        db_clip = (dx - box_w * 0.5 + 2.0, box_y + 2.0, dx + box_w * 0.5 - 2.0, box_y + 98.0)
        p_inst_v = db.get("p_installed_kw", db.get("installed_kw", 0))
        p_calc_v = db.get("p_calc_kw", db.get("calc_kw", 0))
        feeder_v = db.get("feeder_cable") or db.get("feeder") or "Cu/XLPE 2x6+E4"
        _sk.draw_centred_text(
            c, dx, box_y + 87.0, f"P_đặt={p_inst_v} kW | P_tt={p_calc_v} kW", f_reg, 6.1,
            color_hex="#0F172A", region="work", clip_rect=db_clip, max_w=box_w - 8.0, auto_shrink=True,
        )
        _sk.draw_centred_text(
            c, dx, box_y + 75.0, str(db.get("main_breaker", "MCB 40A + RCBO")), f_reg, 6.1,
            color_hex="#0F172A", region="work", clip_rect=db_clip, max_w=box_w - 8.0, auto_shrink=True,
        )
        _sk.draw_centred_text(
            c, dx, box_y + 63.0, str(feeder_v), f_reg, 6.1,
            color_hex="#0F172A", region="work", clip_rect=db_clip, max_w=box_w - 8.0, auto_shrink=True,
        )
        for ci, cr in enumerate((db.get("circuits") or [])[:4]):
            _sk.draw_text(
                c, dx - box_w * 0.5 + 5.0, box_y + 46.0 - ci * 12.0,
                f"• {cr['circuit_id']}: {cr['power_w']}W ({'1P' if is_1p else cr.get('phase', 'L1')})", f_reg, 5.9,
                color_hex="#0F172A", region="work", clip_rect=db_clip, max_w=box_w - 10.0, auto_shrink=True,
            )

    # Bottom-Left: Phase Load Bars + Technical Summary
    bl_w = 430.0
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(WORK_X0, WORK_Y0, bl_w, 376.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E3A8A"))
    c.rect(WORK_X0, WORK_Y0 + 354.0, bl_w, 22.0, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 8.0)
    c.drawString(
        WORK_X0 + 10.0, WORK_Y0 + 361.0,
        "2. DÒNG TẢI CẤP ĐIỆN 1 PHA (220V - 50Hz) & THÔNG SỐ TỔNG" if is_1p else "2. CÂN BẰNG TẢI 3 PHA (L1 / L2 / L3) & THÔNG SỐ TỔNG",
    )

    pb = esch.get("phase_balance") or {"i_l1_a": 10.0, "i_l2_a": 10.0, "i_l3_a": 10.0, "imbalance_pct": 0.0, "balanced": True}
    i_design_val = esch.get("design_current_a", esch.get("design_current_3p_a", esch.get("i_calc_3p_a", 0)))
    k_dt_val = esch.get("simultaneity_ks", esch.get("k_dt_global", 0.72))
    if is_1p:
        i1_bar = max(1.0, float(i_design_val or pb.get("i_l1_a") or 1.0))
        py = WORK_Y0 + 306.0
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 7.2)
        c.drawString(WORK_X0 + 14.0, py + 5.0, "Pha L (220V)")
        c.setFillColor(colors.HexColor("#DC2626"))
        c.rect(WORK_X0 + 82.0, py, 240.0, 18.0, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.drawString(WORK_X0 + 330.0, py + 5.0, f"{i1_bar:.1f} A")
        c.setFont(f_reg, 6.6)
        c.drawString(WORK_X0 + 14.0, py - 24.0, "Hệ thống 1 Pha 2 Dây + PE độc lập (TN-S) — không phát sinh lệch pha L1/L2/L3.")
        notes = [
            f"• Tổng công suất lắp đặt: {esch.get('total_installed_kw', 0)} kW | Công suất tính toán: {esch.get('total_calc_kw', 0)} kW",
            f"• Dòng tính toán tổng 1P: {i_design_val} A (U = 220V, cosφ = {esch.get('cos_phi', 0.88)}, K_đt = {k_dt_val})",
            f"• Nguồn cấp: {esch.get('supply_system', '1 Pha 2 Dây 220V - 50Hz, nối đất TN-S')}",
            "• Tất cả các lộ ổ cắm, bình nóng lạnh WC & khu ẩm ướt dùng RCBO chống giật 30mA.",
            "• Cáp trục & nhánh đi trong ống PVC chống cháy âm tường/trần (cách ống nước >= 300mm).",
            "• Sụt áp nhánh chiếu sáng <= 3,0%; động lực/ổ cắm <= 5,0% theo TCVN 9206:2012.",
            "• Tiếp địa an toàn hệ TN-S riêng với tiếp địa chống sét (hoặc đẳng thế R <= 4 Ohm).",
        ]
    else:
        max_ia = max(1.0, float(pb.get("i_l1_a") or 1.0), float(pb.get("i_l2_a") or 1.0), float(pb.get("i_l3_a") or 1.0))
        for pi, (plbl, ival, pcol) in enumerate((
            ("Pha L1", float(pb.get("i_l1_a") or 0.0), "#DC2626"),
            ("Pha L2", float(pb.get("i_l2_a") or 0.0), "#D97706"),
            ("Pha L3", float(pb.get("i_l3_a") or 0.0), "#0284C7"),
        )):
            py = WORK_Y0 + 314.0 - pi * 34.0
            bw = max(10.0, (ival / max_ia) * 260.0)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bld, 7.2)
            c.drawString(WORK_X0 + 14.0, py + 5.0, plbl)
            c.setFillColor(colors.HexColor(pcol))
            c.rect(WORK_X0 + 68.0, py, bw, 16.0, fill=1, stroke=0)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.drawString(WORK_X0 + 76.0 + bw, py + 5.0, f"{ival:.1f} A")

        notes = [
            f"• Tổng công suất lắp đặt: {esch.get('total_installed_kw', 0)} kW | Công suất tính toán: {esch.get('total_calc_kw', 0)} kW",
            f"• Dòng tính toán tổng 3P: {i_design_val} A (cosφ = {esch.get('cos_phi', 0.88)}, K_đt = {k_dt_val})",
            f"• Độ lệch pha lớn nhất: {pb.get('imbalance_pct', 0)}% ({'ĐẠT CHUẨN <= 15%' if pb.get('balanced', True) else 'CẦN CÂN PHA LẠI'})",
            "• Tất cả các lộ ổ cắm, bình nóng lạnh WC & khu ẩm ướt dùng RCBO chống giật 30mA.",
            "• Cáp trục & nhánh đi trong ống PVC chống cháy âm tường/trần (cách ống nước >= 300mm).",
            "• Sụt áp nhánh chiếu sáng <= 3,0%; động lực/ổ cắm <= 5,0% theo TCVN 9206:2012.",
            "• Tiếp địa an toàn hệ TN-S riêng với tiếp địa chống sét (hoặc đẳng thế R <= 4 Ohm).",
        ]
    bl_clip = (WORK_X0 + 4.0, WORK_Y0 + 4.0, WORK_X0 + bl_w - 4.0, WORK_Y0 + 215.0)
    for ni, nt in enumerate(notes):
        _sk.draw_text(
            c, WORK_X0 + 14.0, WORK_Y0 + 195.0 - ni * 22.0, nt, f_reg, 6.8,
            color_hex="#0F172A", region="work", clip_rect=bl_clip, max_w=bl_w - 24.0, auto_shrink=True,
        )

    # Bottom-Right: Electrical Legend & Mounting Heights
    rx = WORK_X0 + bl_w + 16.0
    rw = WORK_X1 - rx
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(rx, WORK_Y0, rw, 376.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E3A8A"))
    c.rect(rx, WORK_Y0 + 354.0, rw, 22.0, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 8.0)
    c.drawString(rx + 10.0, WORK_Y0 + 361.0, "3. QUY CÁCH LẮP ĐẶT & CAO ĐỘ THIẾT BỊ (COS ±0.000 SÀN)")

    mh = esch.get("mounting_heights_mm") or {}
    std_rows = [
        ("Đèn LED Downlight âm trần", "Ốp trần / thả trần thạch cao", "Cấp dây 2x1.5 + PVC D20"),
        ("Công tắc chiếu sáng đơn/đôi", f"H = +{mh.get('SWITCH', 1250)} mm cách mép cửa 200mm", "Âm tường / Nhóm rõ số"),
        ("Ổ cắm đôi 16A thông thường", f"H = +{mh.get('OUTLET_16A', 400)} mm (hoặc +300/+500)", "Có tiếp địa 3x2.5 + PVC D25"),
        ("Ổ cắm chống nước IP44 (WC)", f"H = +{mh.get('OUTLET_IP44', 1150)} mm (WP / Có nắp che)", "Bảo vệ RCBO 30mA"),
        ("Nguồn bình nóng lạnh WC", f"H = +{mh.get('WATER_HEATER_WC', 2200)} mm (công tắc 20A)", "Dây riêng 2.5mm² + E"),
        ("Ổ cắm bếp từ / thiết bị bếp", "H = +650 / +1200 mm dưới/trên bàn bếp", "Lộ riêng 20A..32A RCBO"),
        ("Cấp nguồn Điều hòa (ID / OD)", "Trong hộp trần +2800 / Ban công +500", "MCB riêng từng dàn"),
        ("Tủ điện tầng (DB) & Tủ tổng", f"Tâm tủ H = +{mh.get('DB_PANEL', 1600)} mm", "Âm tường hộp kỹ thuật"),
    ]
    c.setFont(f_reg, 6.7)
    for si, (d_name, d_ht, d_spec) in enumerate(std_rows):
        ry = WORK_Y0 + 318.0 - si * 38.0
        c.setFillColor(colors.HexColor("#F8FAFC" if si % 2 == 0 else "#FFFFFF"))
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.rect(rx + 8.0, ry, rw - 16.0, 34.0, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 6.8)
        c.drawString(rx + 14.0, ry + 20.0, d_name)
        c.setFont(f_reg, 6.5)
        c.drawString(rx + 14.0, ry + 7.0, f"{d_ht}  ·  {d_spec}")
    c.showPage()


def _render_e102_panel_schedule(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> None:
    esch = spec.get("elec_schedule") or {}
    roof_p = esch.get("roof_panel") or {}
    all_circs = [cr for pl in (esch.get("panels") or []) for cr in (pl.get("circuits") or [])] + list(roof_p.get("circuits") or [])

    draw_mep_title_block(
        c, spec, "E102",
        "BẢNG PHÂN MẠCH TỦ ĐIỆN CHI TIẾT\n(PANELBOARD SCHEDULE) — TCVN 9206",
        "Bảng", f_reg, f_bld, "PHẦN ĐIỆN (TCVN 9206)"
    )
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(WORK_X0, WORK_Y0, WORK_W, WORK_H, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E3A8A"))
    c.rect(WORK_X0, WORK_Y1 - 24.0, WORK_W, 24.0, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 8.6)
    c.drawString(WORK_X0 + 10.0, WORK_Y1 - 16.0, "BẢNG TỔNG HỢP LỘ MẠCH, APTOMAT BẢO VỆ, TIẾT DIỆN CÁP & SỤT ÁP TẤT CẢ CÁC TỦ ĐIỆN")

    hdr_y = WORK_Y1 - 44.0
    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.rect(WORK_X0, hdr_y, WORK_W, 20.0, fill=1, stroke=1)
    cols = (
        (WORK_X0 + 8, "Lộ mạch"),
        (WORK_X0 + 88, "Mô tả phụ tải & Vị trí"),
        (WORK_X0 + 340, "Pha"),
        (WORK_X0 + 380, "P (W)"),
        (WORK_X0 + 440, "I_tt (A)"),
        (WORK_X0 + 505, "Aptomat / Bảo vệ RCBO"),
        (WORK_X0 + 660, "Cáp dẫn & Ống luồn"),
        (WORK_X0 + 815, "ΔU (%)"),
    )
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 6.8)
    for hx, ht in cols:
        c.drawString(hx, hdr_y + 6.5, ht)

    row_h = 16.2
    for idx, cr in enumerate(all_circs[:40]):
        ry = hdr_y - (idx + 1) * row_h
        if ry < WORK_Y0 + 8.0:
            break
        c.setFillColor(colors.white if idx % 2 == 0 else colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.rect(WORK_X0, ry, WORK_W, row_h, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#1D4ED8"))
        c.setFont(f_bld, 6.4)
        c.drawString(WORK_X0 + 8, ry + 5.0, str(cr.get("circuit_id", "")))
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_reg, 6.4)
        c.drawString(WORK_X0 + 88, ry + 5.0, str(cr.get("purpose", ""))[:44])
        c.drawString(WORK_X0 + 344, ry + 5.0, str(cr.get("phase", "L1")))
        c.drawString(WORK_X0 + 380, ry + 5.0, str(cr.get("power_w", 0)))
        c.drawString(WORK_X0 + 442, ry + 5.0, f"{float(cr.get('i_calc_a') or 0.0):.1f}")
        c.drawString(WORK_X0 + 505, ry + 5.0, str(cr.get("breaker", ""))[:26])
        c.drawString(WORK_X0 + 660, ry + 5.0, str(cr.get("cable", ""))[:26])
        vd = float(cr.get("voltage_drop_pct") or 0.0)
        c.drawString(WORK_X0 + 818, ry + 5.0, f"{vd:.2f}%")
    c.showPage()


def _render_lighting_plan_sheet(
    c,
    spec: dict[str, Any],
    code: str,
    title_label: str,
    sid: str,
    f_reg: str,
    f_bld: str,
) -> None:
    sc, den, ox, oy = fit_plan_scale(spec, prefer_denom=50)
    draw_mep_title_block(
        c, spec, code,
        f"MẶT BẰNG CHIẾU SÁNG\n{title_label}",
        f"1 : {den}", f_reg, f_bld, "PHẦN ĐIỆN CHIẾU SÁNG"
    )
    draw_plan_underlay(c, spec, sid, ox, oy, sc, f_reg, f_bld, f"MẶT BẰNG CHIẾU SÁNG {title_label}", den)
    placer = TagPlacer((WORK_X0 + 2.0, WORK_Y0 + 18.0, WORK_X1 - 2.0, WORK_Y1 - 2.0))

    # Storey DB panels
    for pnl in spec.get("elec_panels") or []:
        if pnl.get("storey_id") != sid:
            continue
        px = ox + float(pnl["pos_mm"][0]) * sc
        py = oy + float(pnl["pos_mm"][1]) * sc
        c.setFillColor(colors.HexColor("#1E293B"))
        c.rect(px - 6.0, py - 4.0, 12.0, 8.0, fill=1, stroke=0)
        placer.place_tag(c, px, py, str(pnl["id"]), f_bld, 5.4, "#0F172A", "#1E293B")

    # Group luminaires & switches by switch_group for curved spline wires
    devs = [d for d in (spec.get("elec_devices") or []) if d.get("storey_id") == sid]
    lights_by_grp: dict[int, list[dict[str, Any]]] = {}
    switches: list[dict[str, Any]] = []

    for dv in devs:
        dx = ox + float(dv["pos_mm"][0]) * sc
        dy = oy + float(dv["pos_mm"][1]) * sc
        k = dv.get("kind")
        if k == "LED_DOWNLIGHT":
            grp = int(dv.get("switch_group") or 1)
            lights_by_grp.setdefault(grp, []).append(dv)
            if dv.get("symbol") == "panel":
                c.setFillColor(colors.HexColor("#FEF9C3"))
                c.setStrokeColor(colors.HexColor("#CA8A04"))
                c.setLineWidth(0.75)
                c.rect(dx - 4.0, dy - 4.0, 8.0, 8.0, fill=1, stroke=1)
            else:
                c.setFillColor(colors.HexColor("#FEF08A"))
                c.setStrokeColor(colors.HexColor("#B45309"))
                c.setLineWidth(0.8)
                c.circle(dx, dy, 4.4, fill=1, stroke=1)
                c.line(dx - 3.0, dy - 3.0, dx + 3.0, dy + 3.0)
                c.line(dx - 3.0, dy + 3.0, dx + 3.0, dy - 3.0)
            c.setFillColor(colors.HexColor("#7C2D12"))
            c.setFont(f_bld, 5.0)
            c.drawString(dx + 5.2, dy + 3.5, str(grp))
        elif k == "SWITCH":
            switches.append(dv)
            c.setFillColor(colors.HexColor("#DCFCE7"))
            c.setStrokeColor(colors.HexColor("#15803D"))
            c.setLineWidth(0.85)
            c.circle(dx, dy, 3.8, fill=1, stroke=1)
            c.line(dx + 2.5, dy + 2.5, dx + 7.5, dy + 7.5)
            cgs = dv.get("controls_groups") or ([int(dv["switch_group"])] if dv.get("switch_group") else [])
            if cgs:
                lbl_s = ",".join(str(g) for g in cgs)
                c.setFillColor(colors.HexColor("#14532D"))
                c.setFont(f_bld, 5.2)
                c.drawString(dx + 8.0, dy + 4.0, lbl_s)

    # Draw curved magenta spline daisy chains from each Switch -> its Luminaires
    for sw in switches:
        sx = ox + float(sw["pos_mm"][0]) * sc
        sy = oy + float(sw["pos_mm"][1]) * sc
        for gid in sw.get("controls_groups") or []:
            grp_lights = lights_by_grp.get(int(gid), [])
            if not grp_lights:
                continue
            pts_chain = [(sx, sy)] + [
                (ox + float(ld["pos_mm"][0]) * sc, oy + float(ld["pos_mm"][1]) * sc)
                for ld in sorted(grp_lights, key=lambda x: math.hypot(float(x["pos_mm"][0]) - float(sw["pos_mm"][0]), float(x["pos_mm"][1]) - float(sw["pos_mm"][1])))
            ]
            for pi in range(len(pts_chain) - 1):
                _draw_curved_switch_spline(c, pts_chain[pi], pts_chain[pi + 1], col_hex="#D946EF")

    # Legend note at bottom-left
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_reg, 6.6)
    c.drawString(WORK_X0, WORK_Y0 - 6.0, "Ghi chú: Số trên đèn (1, 2, 3...) tương ứng lộ công tắc cùng số; dây cong màu tím: tuyến điều khiển công tắc -> đèn (Cu/PVC 2x1.5mm² + PVC D20).")
    c.showPage()


def _render_power_plan_sheet(
    c,
    spec: dict[str, Any],
    code: str,
    title_label: str,
    sid: str,
    f_reg: str,
    f_bld: str,
) -> None:
    sc, den, ox, oy = fit_plan_scale(spec, prefer_denom=50)
    draw_mep_title_block(
        c, spec, code,
        f"MẶT BẰNG CẤP ĐIỆN\n{title_label}",
        f"1 : {den}", f_reg, f_bld, "PHẦN ĐIỆN ĐỘNG LỰC"
    )
    draw_plan_underlay(c, spec, sid, ox, oy, sc, f_reg, f_bld, f"MẶT BẰNG CẤP ĐIỆN {title_label}", den)
    placer = TagPlacer((WORK_X0 + 2.0, WORK_Y0 + 18.0, WORK_X1 - 2.0, WORK_Y1 - 2.0))

    # Red power & feeder conduits
    for er in spec.get("elec_runs") or []:
        if er.get("storey_id") != sid or er.get("circuit_type") == "LIGHT":
            continue
        x1 = ox + float(er["start_mm"][0]) * sc
        y1 = oy + float(er["start_mm"][1]) * sc
        x2 = ox + float(er["end_mm"][0]) * sc
        y2 = oy + float(er["end_mm"][1]) * sc
        if math.hypot(x2 - x1, y2 - y1) < 1.5:
            continue
        is_heavy = er.get("circuit_type") in ("KITCHEN_3P", "FEEDER_3P", "FEEDER_DB")
        c.setStrokeColor(colors.HexColor("#7E22CE" if is_heavy else "#DC2626"))
        c.setLineWidth(1.45 if is_heavy else 1.0)
        c.line(x1, y1, x2, y2)

    for pnl in spec.get("elec_panels") or []:
        if pnl.get("storey_id") != sid:
            continue
        px = ox + float(pnl["pos_mm"][0]) * sc
        py = oy + float(pnl["pos_mm"][1]) * sc
        c.setFillColor(colors.HexColor("#0F172A"))
        c.rect(px - 6.5, py - 4.5, 13.0, 9.0, fill=1, stroke=0)
        placer.place_tag(c, px, py, str(pnl["id"]), f_bld, 5.4, "#991B1B", "#991B1B")

    # Roof pump power feeds on roof plan
    if str(sid).upper() == "ROOF":
        for eq in spec.get("mep_equipment") or []:
            if eq.get("storey_id") in (sid, "ROOF") or eq.get("kind") in ("BOOSTER_PUMP", "ROOF_TANK"):
                ep = eq.get("pos_mm") or [0, 0, 0]
                px, py = ox + float(ep[0]) * sc, oy + float(ep[1]) * sc
                c.setFillColor(colors.HexColor("#FEE2E2"))
                c.setStrokeColor(colors.HexColor("#DC2626"))
                c.circle(px, py, 5.0, fill=1, stroke=1)
                placer.place_tag(c, px, py, f"{eq.get('kind', 'PUMP')[:8]} H=+500 WP", f_reg, 5.0, "#991B1B", "#DC2626")

    for dv in spec.get("elec_devices") or []:
        if dv.get("storey_id") != sid:
            continue
        k = dv.get("kind")
        if k in ("LED_DOWNLIGHT", "SWITCH"):
            continue
        dx = ox + float(dv["pos_mm"][0]) * sc
        dy = oy + float(dv["pos_mm"][1]) * sc
        mh = int(dv.get("mounting_height_mm") or 400)
        if k == "OUTLET_16A":
            c.setFillColor(colors.HexColor("#FEE2E2"))
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setLineWidth(0.8)
            c.rect(dx - 3.6, dy - 3.6, 7.2, 7.2, fill=1, stroke=1)
            placer.place_tag(c, dx, dy, f"H=+{mh}", f_reg, 5.0, "#991B1B", "#DC2626")
        elif k in ("OUTLET_IP44", "OUTLET_COUNTER_20A", "POWER_32A_STEAMER", "WATER_HEATER_WC"):
            c.setFillColor(colors.HexColor("#FCE7F3" if "STEAMER" in k else "#FEE2E2"))
            c.setStrokeColor(colors.HexColor("#7E22CE" if "STEAMER" in k else "#DC2626"))
            c.setLineWidth(0.9)
            c.rect(dx - 4.2, dy - 4.2, 8.4, 8.4, fill=1, stroke=1)
            suffix = " WP" if k == "OUTLET_IP44" else (" NL" if k == "WATER_HEATER_WC" else " 32A")
            placer.place_tag(c, dx, dy, f"H=+{mh}{suffix}", f_bld, 5.0, "#7E22CE" if "STEAMER" in k else "#991B1B", "#DC2626")
        elif k == "AC_INVERTER":
            c.setFillColor(colors.HexColor("#DBEAFE"))
            c.setStrokeColor(colors.HexColor("#0284C7"))
            c.rect(dx - 5.0, dy - 5.0, 10.0, 10.0, fill=1, stroke=1)
            placer.place_tag(c, dx, dy, f"Cấp nguồn ĐH H=+{mh}", f_reg, 5.0, "#0369A1", "#0284C7")

    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_reg, 6.6)
    c.drawString(WORK_X0, WORK_Y0 - 6.0, "Ghi chú: Toàn bộ ổ cắm cấp qua RCBO 30mA; H=+xxx là cao độ tâm đế ổ cắm so với cốt sàn hoàn thiện; WP: ổ cắm có nắp chống ẩm.")
    c.showPage()


def _render_e109_earthing_plan(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> None:
    site = spec.get("site") or {}
    W = float(site.get("width_mm") or 5200.0)
    D = float(site.get("depth_mm") or 16000.0)
    front_sb = float(site.get("front_setback_mm") or 0.0)
    rear_sb = float(site.get("rear_setback_mm") or 0.0)

    sc, den, ox, oy = fit_plan_scale(spec, prefer_denom=50)
    draw_mep_title_block(c, spec, "E109", "MẶT BẰNG TIẾP ĐẤT TẦNG 1\n(R_TIẾP ĐỊA <= 4 OHM)", f"1 : {den}", f_reg, f_bld, "TIẾP ĐỊA AN TOÀN")
    draw_plan_underlay(c, spec, "F1", ox, oy, sc, f_reg, f_bld, "MẶT BẰNG TIẾP ĐẤT TẦNG 1", den)
    placer = TagPlacer((WORK_X0 + 2.0, WORK_Y0 + 18.0, WORK_X1 - 2.0, WORK_Y1 - 2.0))

    y_earth = min(D - max(400.0, rear_sb), max(front_sb + 800.0, D * 0.45))
    x_rods = [W * 0.22, W * 0.50, W * 0.78]
    c.setStrokeColor(colors.HexColor("#7C2D12"))
    c.setLineWidth(2.2)
    c.line(ox + x_rods[0] * sc, oy + y_earth * sc, ox + x_rods[-1] * sc, oy + y_earth * sc)
    box_x, box_y = max(250.0, x_rods[0] - 300.0), D - max(300.0, rear_sb + 250.0)
    c.line(ox + x_rods[0] * sc, oy + y_earth * sc, ox + box_x * sc, oy + y_earth * sc)
    c.line(ox + box_x * sc, oy + y_earth * sc, ox + box_x * sc, oy + box_y * sc)

    for rx_r in x_rods:
        xp, yp = ox + rx_r * sc, oy + y_earth * sc
        c.setFillColor(colors.HexColor("#DC2626"))
        c.setStrokeColor(colors.HexColor("#7F1D1D"))
        c.circle(xp, yp, 4.2, fill=1, stroke=1)
        placer.place_tag(c, xp, yp, "CỌC TIẾP ĐỊA Ø16 L=2.4m", f_bld, 5.2, "#7F1D1D", "#DC2626")

    placer.place_tag(c, ox + 0.5 * (x_rods[0] + x_rods[1]) * sc, oy + y_earth * sc, "THÉP D10 MẠ KẼM / ĐỒNG TRẦN", f_reg, 5.2, "#0F172A", "#475569")
    bx_p, by_p = ox + box_x * sc, oy + box_y * sc
    c.setFillColor(colors.HexColor("#FEF3C7"))
    c.setStrokeColor(colors.HexColor("#B45309"))
    c.rect(bx_p - 5.0, by_p - 4.0, 10.0, 8.0, fill=1, stroke=1)
    placer.place_tag(c, bx_p, by_p, "HỘP KIỂM TRA SÉT (+1.2m)", f_bld, 5.4, "#92400E", "#B45309")
    c.showPage()


def _render_e110_lightning_plan(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> None:
    site = spec.get("site") or {}
    W = float(site.get("width_mm") or 5200.0)
    D = float(site.get("depth_mm") or 16000.0)
    front_sb = float(site.get("front_setback_mm") or 0.0)
    rear_sb = float(site.get("rear_setback_mm") or 0.0)
    box_x = max(250.0, W * 0.22 - 300.0)
    sc, den, ox, oy = fit_plan_scale(spec, prefer_denom=50)

    roof_st = next((s for s in (spec.get("storeys") or []) if s.get("is_roof") or str(s.get("id", "")).upper() == "ROOF"), None)
    r_sid = roof_st["id"] if roof_st else "ROOF"
    draw_mep_title_block(c, spec, "E110", "MẶT BẰNG THOÁT SÉT TẦNG TUM / MÁI\n(TCVN 9385:2012)", f"1 : {den}", f_reg, f_bld, "CHỐNG SÉT MÁI")
    draw_plan_underlay(c, spec, r_sid, ox, oy, sc, f_reg, f_bld, "MẶT BẰNG THOÁT SÉT MÁI", den)
    placer_r = TagPlacer((WORK_X0 + 2.0, WORK_Y0 + 18.0, WORK_X1 - 2.0, WORK_Y1 - 2.0))

    x_m0, x_m1 = max(250.0, W * 0.12), min(W - 250.0, W * 0.88)
    y_m0, y_m1 = max(front_sb + 300.0, 350.0), min(D - rear_sb - 300.0, D - 350.0)
    c.setStrokeColor(colors.HexColor("#B91C1C"))
    c.setLineWidth(1.8)
    c.rect(ox + x_m0 * sc, oy + y_m0 * sc, (x_m1 - x_m0) * sc, (y_m1 - y_m0) * sc, fill=0, stroke=1)
    c.line(ox + x_m0 * sc, oy + 0.5 * (y_m0 + y_m1) * sc, ox + x_m1 * sc, oy + 0.5 * (y_m0 + y_m1) * sc)

    for ax, ay in ((x_m0, y_m0), (x_m1, y_m0), (x_m0, y_m1), (x_m1, y_m1)):
        px, py = ox + ax * sc, oy + ay * sc
        c.setFillColor(colors.HexColor("#DC2626"))
        c.circle(px, py, 4.0, fill=1, stroke=1)
        c.line(px - 5, py - 5, px + 5, py + 5)
        placer_r.place_tag(c, px, py, "KIM THU SÉT L=1.0m", f_bld, 5.2, "#991B1B", "#DC2626")

    placer_r.place_tag(c, ox + 0.5 * (x_m0 + x_m1) * sc, oy + y_m1 * sc, "THÉP D10 THU SÉT MÁI", f_reg, 5.2, "#0F172A", "#475569")
    placer_r.place_tag(c, ox + box_x * sc, oy + y_m1 * sc, "DÂY DẪN XUỐNG HỘP KIỂM TRA SÉT", f_bld, 5.2, "#92400E", "#B45309")
    c.showPage()


def _render_earthing_and_lightning_plans(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> None:
    _render_e109_earthing_plan(c, spec, f_reg, f_bld)
    _render_e110_lightning_plan(c, spec, f_reg, f_bld)


def _render_elv_plan_sheet(
    c,
    spec: dict[str, Any],
    code: str,
    title_label: str,
    sid: str,
    f_reg: str,
    f_bld: str,
) -> None:
    sc, den, ox, oy = fit_plan_scale(spec, prefer_denom=50)
    draw_mep_title_block(c, spec, code, f"MẶT BẰNG ĐIỆN NHẸ (ELV)\n{title_label}", f"1 : {den}", f_reg, f_bld, "HỆ THỐNG ĐIỆN NHẸ")
    draw_plan_underlay(c, spec, sid, ox, oy, sc, f_reg, f_bld, f"MẶT BẰNG ĐIỆN NHẸ {title_label}", den)
    placer = TagPlacer((WORK_X0 + 2.0, WORK_Y0 + 18.0, WORK_X1 - 2.0, WORK_Y1 - 2.0))

    elv = spec.get("elec_elv") or {}
    # Subsystems network rack & runs (stored on `subsystem_devices` / `subsystem_runs`) or fallback `elec_elv`
    sub_devs = spec.get("subsystem_devices") or []
    sub_runs = spec.get("subsystem_runs") or []
    elv_sub = [d for d in sub_devs if d.get("storey_id") == sid and d.get("subsystem_id") == "elv_network_cctv"]
    elv_runs = [r for r in sub_runs if r.get("storey_id") == sid and r.get("subsystem_id") == "elv_network_cctv"]

    c.setStrokeColor(colors.HexColor("#16A34A"))
    c.setLineWidth(1.35)
    for er in elv_runs:
        x1, y1 = ox + float(er["start_mm"][0]) * sc, oy + float(er["start_mm"][1]) * sc
        x2, y2 = ox + float(er["end_mm"][0]) * sc, oy + float(er["end_mm"][1]) * sc
        if math.hypot(x2 - x1, y2 - y1) >= 1.5:
            c.line(x1, y1, x2, y2)
            placer.place_tag(c, 0.5 * (x1 + x2), 0.5 * (y1 + y2), "UTP CAT6", f_reg, 5.0, "#15803D", "#16A34A")

    drawn_devs = elv_sub if elv_sub else [d for d in (elv.get("devices") or []) if d.get("storey_id") == sid]
    for idx_d, dv in enumerate(drawn_devs):
        pos = dv.get("pos_mm") or [1800.0 + idx_d * 900.0, 2800.0, 2700.0]
        dx = ox + float(pos[0]) * sc
        dy = oy + float(pos[1]) * sc
        k = str(dv.get("kind") or dv.get("id") or "")
        if "RACK" in k:
            c.setFillColor(colors.HexColor("#0F172A"))
            c.rect(dx - 6.0, dy - 4.0, 12.0, 8.0, fill=1, stroke=0)
            placer.place_tag(c, dx, dy, "TỦ RACK 6U / SWITCH", f_bld, 5.4, "#0F172A", "#1E293B")
        elif "WIFI" in k:
            c.setFillColor(colors.HexColor("#DCFCE7"))
            c.setStrokeColor(colors.HexColor("#15803D"))
            c.circle(dx, dy, 4.8, fill=1, stroke=1)
            c.circle(dx, dy, 7.6, fill=0, stroke=1)
            placer.place_tag(c, dx, dy, "Wi-Fi 6 H=+2700", f_bld, 5.2, "#15803D", "#16A34A")
        elif "CCTV" in k:
            c.setFillColor(colors.HexColor("#E0F2FE"))
            c.setStrokeColor(colors.HexColor("#0369A1"))
            c.rect(dx - 4.0, dy - 3.0, 8.0, 6.0, fill=1, stroke=1)
            placer.place_tag(c, dx, dy, "CCTV PoE H=+2700", f_reg, 5.0, "#0369A1", "#0284C7")
        else:
            c.setFillColor(colors.HexColor("#F1F5F9"))
            c.setStrokeColor(colors.HexColor("#334155"))
            c.rect(dx - 3.5, dy - 3.5, 7.0, 7.0, fill=1, stroke=1)
            placer.place_tag(c, dx, dy, "RJ45 / SWITCH", f_reg, 5.0, "#334155", "#475569")
    c.showPage()


def _render_e113_elec_schedule(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> None:
    draw_mep_title_block(c, spec, "E113", "THỐNG KÊ VẬT TƯ PHẦN ĐIỆN\n& ĐIỆN NHẸ (ELV)", "Bảng", f_reg, f_bld, "THỐNG KÊ PHẦN ĐIỆN")
    esch = spec.get("elec_schedule") or {}
    elv = spec.get("elec_elv") or {}
    devs = spec.get("elec_devices") or []
    eruns = spec.get("elec_runs") or []

    def _cnt(kind_set):
        return sum(1 for d in devs if d.get("kind") in kind_set)

    light_m = round(sum(float(r.get("length_mm") or 0.0) for r in eruns if r.get("circuit_type") == "LIGHT") / 1000.0, 1)
    power_m = round(sum(float(r.get("length_mm") or 0.0) for r in eruns if r.get("circuit_type") in ("POWER", "KITCHEN_3P")) / 1000.0, 1)
    feeder_m = round(sum(float(r.get("length_mm") or 0.0) for r in eruns if "FEEDER" in str(r.get("circuit_type") or "")) / 1000.0, 1)

    rows = [
        ("1", "Tủ điện tổng MSB 3P-80A + SPD Type 2", "tủ", str(len([p for p in (spec.get("elec_panels") or []) if "MSB" in p.get("id", "")]))),
        ("2", "Tủ điện phân phối tầng (DB-F1..Fn) + RCBO 30mA", "tủ", str(len([p for p in (spec.get("elec_panels") or []) if "MSB" not in p.get("id", "")]))),
        ("3", "Đèn LED Downlight âm trần / LED Panel", "bộ", str(_cnt({"LED_DOWNLIGHT"}))),
        ("4", "Công tắc đơn / đôi mặt tường +1.25m", "cái", str(_cnt({"SWITCH"}))),
        ("5", "Ổ cắm đôi 16A có tiếp địa", "cái", str(_cnt({"OUTLET_16A"}))),
        ("6", "Ổ cắm chống nước IP44 & Bình nóng lạnh WC", "bộ", str(_cnt({"OUTLET_IP44", "WATER_HEATER_WC"}))),
        ("7", "Ổ cắm công suất bếp từ / thiết bị 20A-32A", "bộ", str(_cnt({"OUTLET_COUNTER_20A", "POWER_32A_STEAMER"}))),
        ("8", "Ống luồn PVC D20 + Cáp Cu/PVC 2x1.5mm² (chiếu sáng)", "m", f"{light_m:.1f}"),
        ("9", "Ống luồn PVC D25 + Cáp Cu/PVC 3x2.5mm² (ổ cắm)", "m", f"{power_m:.1f}"),
        ("10", "Cáp trục tổng Cu/XLPE/PVC 4x10+E6 / 4x25+E16mm²", "m", f"{feeder_m:.1f}"),
        ("11", "Bộ phát Wi-Fi 6 PoE ốp trần + Camera IP PoE", "bộ", str(int(elv.get("wifi_count") or 0) + int(elv.get("cctv_count") or 0))),
        ("12", "Cáp mạng UTP CAT6 chống nhiễu + Ống PVC D20", "m", f"{float(elv.get('total_cat6_m') or 0.0):.1f}"),
        ("13", "Hệ cọc tiếp địa R <= 4 Ohm + Thép D10 + Hộp kiểm tra sét", "hệ", "2"),
    ]

    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(WORK_X0, WORK_Y0, WORK_W, WORK_H, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E3A8A"))
    c.rect(WORK_X0, WORK_Y1 - 26.0, WORK_W, 26.0, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 9.0)
    c.drawString(WORK_X0 + 12.0, WORK_Y1 - 17.0, "BẢNG THỐNG KÊ KHỐI LƯỢNG THIẾT BỊ & VẬT TƯ PHẦN ĐIỆN (ĐỒNG BỘ BOQ OPENBIM)")

    hdr_y = WORK_Y1 - 48.0
    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.rect(WORK_X0, hdr_y, WORK_W, 22.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 7.6)
    c.drawString(WORK_X0 + 12, hdr_y + 7, "STT")
    c.drawString(WORK_X0 + 70, hdr_y + 7, "TÊN VẬT TƯ / THIẾT BỊ & QUY CÁCH KỸ THUẬT")
    c.drawString(WORK_X0 + 620, hdr_y + 7, "ĐƠN VỊ")
    c.drawRightString(WORK_X0 + 830, hdr_y + 7, "KHỐI LƯỢNG")

    for ri, (stt, name_t, unit_t, qty_t) in enumerate(rows):
        ry = hdr_y - (ri + 1) * 28.0
        c.setFillColor(colors.white if ri % 2 == 0 else colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.rect(WORK_X0, ry, WORK_W, 28.0, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_reg, 7.5)
        c.drawString(WORK_X0 + 16, ry + 10, stt)
        c.drawString(WORK_X0 + 70, ry + 10, name_t)
        c.drawString(WORK_X0 + 625, ry + 10, unit_t)
        c.setFont(f_bld, 7.8)
        c.drawRightString(WORK_X0 + 830, ry + 10, qty_t)
    c.showPage()


def _render_e114_elec_install_details(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> None:
    draw_mep_title_block(c, spec, "E114", "CHI TIẾT LẮP ĐẶT PHẦN ĐIỆN\n& TIẾP ĐỊA - CHỐNG SÉT", "1 : 10", f_reg, f_bld, "CHI TIẾT LẮP ĐẶT ĐIỆN")

    boxes = [
        (WORK_X0, 428.0, 420.0, WORK_Y1 - 428.0, "1. CHI TIẾT ĐÓNG CỌC TIẾP ĐỊA & HỘP KIỂM TRA SÉT"),
        (WORK_X0 + 436.0, 428.0, WORK_X1 - (WORK_X0 + 436.0), WORK_Y1 - 428.0, "2. CHI TIẾT LẮP ĐẶT TỦ ĐIỆN ÂM TƯỜNG & ỐNG CHỜ"),
        (WORK_X0, WORK_Y0, 420.0, 368.0, "3. CHI TIẾT LẮP KIM THU SÉT MÁI & CHỐNG THẤM CHÂN CỘT"),
        (WORK_X0 + 436.0, WORK_Y0, WORK_X1 - (WORK_X0 + 436.0), 368.0, "4. CHI TIẾT ĐIỆN ĐI TRÊN NƯỚC (KHOẢNG CÁCH >= 300MM)"),
    ]
    for idx, (bx, by, bw, bh, title) in enumerate(boxes):
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.setLineWidth(0.9)
        c.rect(bx, by, bw, bh, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#1E3A8A"))
        c.rect(bx, by + bh - 22.0, bw, 22.0, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(f_bld, 7.6)
        c.drawString(bx + 10.0, by + bh - 15.0, title)

        cx_b = bx + bw * 0.5
        cy_b = by + bh * 0.45
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_reg, 6.8)
        if idx == 0:
            # Grounding pit + 3 copper rods + buried D10 bar
            c.setStrokeColor(colors.HexColor("#64748B"))
            c.setLineWidth(1.2)
            c.line(bx + 36, cy_b + 52, bx + bw - 36, cy_b + 52)
            c.setStrokeColor(colors.HexColor("#B45309"))
            c.setLineWidth(2.4)
            c.line(bx + 70, cy_b + 18, bx + bw - 70, cy_b + 18)
            for xr in (bx + 90, cx_b, bx + bw - 90):
                c.line(xr, cy_b + 18, xr, cy_b - 95)
                c.setFillColor(colors.HexColor("#DC2626"))
                c.circle(xr, cy_b + 18, 3.8, fill=1, stroke=0)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.drawCentredString(cx_b, by + 26.0, "Cọc đồng Ø16 L=2400mm đóng cách sàn -0.8m · Thép D10 hàn hóa nhiệt · R <= 4 Ohm")
        elif idx == 1:
            # Wall + recessed DB panel + PVC conduit riser
            c.setFillColor(colors.HexColor("#E2E8F0"))
            c.rect(bx + 135, cy_b - 90, 26, 175, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#1E293B"))
            c.rect(bx + 130, cy_b - 25, 36, 70, fill=1, stroke=1)
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setLineWidth(1.8)
            c.line(bx + 148, cy_b + 45, bx + 148, cy_b + 96)
            c.line(bx + 148, cy_b - 25, bx + 148, cy_b - 82)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.drawString(bx + 190, cy_b + 20, "Tủ điện DB âm tường: Tâm H = +1600mm")
            c.drawString(bx + 190, cy_b + 2, "Cáp trục đi trong ống PVC D32 âm tường")
            c.drawString(bx + 190, cy_b - 16, "Thanh đồng PE nối đất riêng cho từng lộ")
        elif idx == 2:
            # Concrete roof slab + flashing + vertical mast + D10 clamp
            c.setFillColor(colors.HexColor("#CBD5E1"))
            c.rect(bx + 45, cy_b - 70, bw - 90, 24, fill=1, stroke=1)
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setLineWidth(2.2)
            c.line(cx_b, cy_b - 46, cx_b, cy_b + 86)
            c.setFillColor(colors.HexColor("#92400E"))
            c.rect(cx_b - 16, cy_b - 46, 32, 16, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.drawCentredString(cx_b, by + 26.0, "Đế kẹp thép Inox + Vữa không co ngót Sika + Bo chống thấm cổ chân kim thu sét")
        else:
            # Conduit above water pipe clearance
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setLineWidth(2.2)
            c.line(bx + 60, cy_b + 38, bx + bw - 60, cy_b + 38)
            c.setStrokeColor(colors.HexColor("#0284C7"))
            c.setLineWidth(2.8)
            c.line(bx + 60, cy_b - 28, bx + bw - 60, cy_b - 28)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.drawCentredString(cx_b, cy_b + 48, "Máng cáp / Ống điện đi PHÍA TRÊN (Z_elec = FFL + 2950)")
            c.drawCentredString(cx_b, cy_b - 44, "Ống cấp nước PPR / Thoát nước đi PHÍA DƯỚI (Cách nhau >= 300mm)")
            c.drawCentredString(cx_b, by + 22.0, "Nguyên tắc bất biến: ĐIỆN Ở TRÊN — NƯỚC Ở DƯỚI (an toàn tuyệt đối khi bảo trì)")
    c.showPage()


def render_electrical_discipline(c, spec: dict[str, Any], f_reg: str, f_bld: str) -> list[str]:
    """Render Section E (`E100–E114`) onto canvas `c` and return generated sheet codes."""
    groups = group_typical_storeys(spec)
    occ_groups = [g for g in groups if not g["is_roof"]]
    roof_group = next((g for g in groups if g["is_roof"]), None)

    toc: list[tuple[str, str]] = [
        ("E100", "PHẦN ĐIỆN — DANH MỤC BẢN VẼ"),
        ("E101", "SƠ ĐỒ NGUYÊN LÝ CẤP ĐIỆN & CÂN PHA"),
        ("E102", "BẢNG PHÂN MẠCH TỦ ĐIỆN (PANELBOARD)"),
    ]
    light_plans: list[tuple[str, str, str]] = []
    power_plans: list[tuple[str, str, str]] = []
    for idx, g in enumerate(occ_groups, start=1):
        lc = f"E{102 + idx}"
        pc = f"E{105 + idx}"
        light_plans.append((lc, g["label"], g["rep_id"]))
        power_plans.append((pc, g["label"], g["rep_id"]))
        toc.append((lc, f"MẶT BẰNG CHIẾU SÁNG {g['label']}"))
    if roof_group:
        light_plans.append(("E105", "TẦNG ÁP MÁI", roof_group["rep_id"]))
        toc.append(("E105", "MẶT BẰNG CHIẾU SÁNG TẦNG ÁP MÁI"))

    for pc, glbl, _ in power_plans:
        toc.append((pc, f"MẶT BẰNG CẤP ĐIỆN {glbl}"))
    if roof_group:
        power_plans.append(("E108", "TẦNG ÁP MÁI", roof_group["rep_id"]))
        toc.append(("E108", "MẶT BẰNG CẤP ĐIỆN TẦNG ÁP MÁI"))

    toc.extend([
        ("E109", "MẶT BẰNG TIẾP ĐẤT TẦNG 1"),
        ("E110", "MẶT BẰNG THOÁT SÉT TẦNG TUM / MÁI"),
    ])
    elv_plans: list[tuple[str, str, str]] = []
    for idx, g in enumerate(occ_groups[:2], start=1):
        ec = f"E{110 + idx}"
        elv_plans.append((ec, g["label"], g["rep_id"]))
        toc.append((ec, f"MẶT BẰNG ĐIỆN NHẸ (ELV) {g['label']}"))
    toc.extend([
        ("E113", "THỐNG KÊ PHẦN ĐIỆN"),
        ("E114", "CHI TIẾT LẮP ĐẶT PHẦN ĐIỆN"),
    ])

    draw_section_cover_sheet(c, spec, "E100", "PHẦN ĐIỆN", toc, f_reg, f_bld)
    _render_e101_single_line(c, spec, f_reg, f_bld)
    _render_e102_panel_schedule(c, spec, f_reg, f_bld)
    for lc, glbl, rep_sid in light_plans:
        _render_lighting_plan_sheet(c, spec, lc, glbl, rep_sid, f_reg, f_bld)
    for pc, glbl, rep_sid in power_plans:
        _render_power_plan_sheet(c, spec, pc, glbl, rep_sid, f_reg, f_bld)
    _render_earthing_and_lightning_plans(c, spec, f_reg, f_bld)
    for ec, glbl, rep_sid in elv_plans:
        _render_elv_plan_sheet(c, spec, ec, glbl, rep_sid, f_reg, f_bld)
    _render_e113_elec_schedule(c, spec, f_reg, f_bld)
    _render_e114_elec_install_details(c, spec, f_reg, f_bld)
    return [row[0] for row in toc]
