"""Structural & M&E (Plumbing, Lighting, Power & Single-Line Diagram) Technical Drawings (`v0.22.0`).

Generates:
1. 4 Engineering A3 Landscape PDF Sheets appended to `Ho_So_Ban_Ve_Kien_Truc_A3.pdf`:
   - `KC-01`: Foundation/Footing Positioning Plan + Typical Floor Beam & Slab Framing Plan + Section Schedule
   - `ME-01`: Water Supply (PPR) & Gravity Drainage (`i=2%` uPVC) Plans + Vertical Plumbing Riser Diagram
   - `ME-02`: Lighting, Wall Switch, Exhaust Fan & Commercial Inverter AC Plans (`F1..F4`) + Legend
   - `ME-03`: Power Socket & Show-Kitchen Steamer Plans + Single-Line Switchboard Diagram (`MSB / DB`) & Load Table
2. 3 Dedicated 1:1 Millimeter AutoCAD `R2010` `.dxf` Drawings:
   - `S01_Ket_Cau_Mong_Cot_Dam.dxf`
   - `M01_Cap_Thoat_Nuoc_Cac_Tang.dxf`
   - `E01_Dien_Chieu_Sang_Dong_Luc_Tu_Dien.dxf`
"""
import math
import os
import ezdxf
from reportlab.lib import colors

from . import rebar_bbs
from .sheet_scale import draw_scale_bar, scale_label, snap_scale

_MAC = {"B15": "Mác 200#", "B20": "Mác 250#", "B22.5": "Mác 300#", "B25": "Mác 350#", "B30": "Mác 400#", "B35": "Mác 450#"}


def _rng(vals, fmt):
    vals = sorted(set(vals))
    if not vals:
        return "—"
    return fmt(vals[0]) if len(vals) == 1 else f"{fmt(vals[0])} … {fmt(vals[-1])}"


def kc_schedule_rows(spec: dict) -> list:
    """Structural schedule rows derived from the (presized) model — never hard-coded member sizes."""
    pres = spec.get("structural_presize") or {}
    grade = (pres.get("assumptions") or {}).get("concrete", "B25")
    occ = sorted([s for s in spec.get("storeys") or [] if not s.get("is_roof")], key=lambda s: float(s.get("elevation_mm", 0)))
    rows = []
    ftgs = spec.get("footings") or []
    piles = [f.get("piles") for f in ftgs if f.get("piles")]
    if piles:
        rows.append(("Móng cọc + đài (sơ bộ)", f"{piles[0].get('label', 'Cọc').replace('Cọc ', '')}: {_rng([p['count'] for p in piles], lambda v: f'{v}')} cọc/đài", "[GIẢ ĐỊNH]"))
    elif ftgs:
        rows.append(("Móng đơn (sơ bộ)", _rng([f['rect_mm'][2] for f in ftgs], lambda v: f"{v}×{v}"), f"BTCT {grade} [GIẢ ĐỊNH]"))
    bands = [occ[i:i + 3] for i in range(0, len(occ), 3)]
    for band in bands[:4]:
        ids = {s["id"] for s in band}
        sizes = [tuple(c["size_mm"][:2]) for c in spec.get("columns") or [] if c["storey_id"] in ids]
        if sizes:
            lab = f"Cột {band[0]['id']}" + (f"–{band[-1]['id']}" if len(band) > 1 else "")
            rows.append((lab, _rng([a * b for a, b in sizes], lambda v: next(f"{a}×{b}" for a, b in sizes if a * b == v)), f"{grade} · A=k·N/Rb"))
    bms = [tuple(b["size_mm"][:2]) for b in spec.get("beams") or []]
    if bms:
        deep = max(bms, key=lambda z: z[1])
        rows.append(("Dầm (nhỏ nhất … lớn nhất)", f"{min(bms, key=lambda z: z[1])[0]}×{min(bms, key=lambda z: z[1])[1]} … {deep[0]}×{deep[1]}", "h >= L/12"))
    th = [int(s.get("thickness_mm") or 120) for s in spec.get("slabs") or [] if s.get("elevated") is not False]
    if th:
        rows.append(("Bản sàn tầng", _rng(th, lambda v: f"dày {v} mm"), "t >= L/35"))
    st = spec.get("stairs") or []
    if st:
        n_st = len({x.get("storey_id") for x in st}) or 1
        rows.append(("Cầu thang bộ", f"{st[0].get('num_risers', '?')} bậc · h={float(st[0].get('riser_height_mm', 0)):.0f}", f"{len(st)} thang / {n_st} tầng"))
    rows.append(("Cốt thép (BBS) & cọc", "Null != 0", "Chờ bản tính KS kết cấu"))
    return rows[:8] + [rows[-1]] if len(rows) > 9 else rows


def _draw_arch_underlay_pdf(c, spec: dict, sid: str, ox: float, oy: float, sc: float, f_bld: str, f_reg: str, title: str):
    """Draw a clean, light-gray architectural floorplan underlay so structural/M&E lines stand out sharply."""
    site = spec["site"]
    W, D = float(site["width_mm"]), float(site["depth_mm"])
    c.setFont(f_bld, 8.2)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.drawCentredString(ox + (W * sc) * 0.5, oy - 22, title)

    # Lot outline
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setLineWidth(0.5)
    c.rect(ox, oy, W * sc, D * sc, fill=1, stroke=1)

    # Grids
    grids = spec.get("grids") or {}
    c.setStrokeColor(colors.HexColor("#E2E8F0"))
    c.setLineWidth(0.35)
    c.setDash(4, 3)
    for gx in grids.get("x_axes") or []:
        xp = ox + gx["coord_mm"] * sc
        c.line(xp, oy - 8, xp, oy + D * sc + 10)
        c.setDash()
        c.circle(xp, oy + D * sc + 17, 5.5, stroke=1, fill=0)
        c.setFont(f_bld, 6.2)
        c.setFillColor(colors.HexColor("#64748B"))
        c.drawCentredString(xp, oy + D * sc + 15, gx["label"])
        c.setDash(4, 3)
    for gy in grids.get("y_axes") or []:
        yp = oy + gy["coord_mm"] * sc
        c.line(ox - 10, yp, ox + W * sc + 8, yp)
        c.setDash()
        c.circle(ox - 17, yp, 5.5, stroke=1, fill=0)
        c.setFont(f_bld, 6.2)
        c.setFillColor(colors.HexColor("#64748B"))
        c.drawCentredString(ox - 17, yp - 2, gy["label"])
        c.setDash(4, 3)
    c.setDash()

    # Subtle room outlines & light walls
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.setLineWidth(0.45)
    for sp in spec.get("spaces") or []:
        if sp["storey_id"] != sid:
            continue
        rx, ry, rw, rd = [v * sc for v in sp["rect_mm"]]
        if sp.get("kind") == "void":
            c.line(ox + rx, oy + ry, ox + rx + rw, oy + ry + rd)
            c.line(ox + rx + rw, oy + ry, ox + rx, oy + ry + rd)
        else:
            c.setFillColor(colors.HexColor("#94A3B8"))
            c.setFont(f_reg, 5.0)
            c.drawCentredString(ox + rx + rw * 0.5, oy + ry + rd * 0.5 - 2, sp.get("name", sp["id"])[:18])

    c.setStrokeColor(colors.HexColor("#94A3B8"))
    c.setLineWidth(0.75)
    for w in spec.get("walls") or []:
        if w["storey_id"] != sid:
            continue
        c.line(
            ox + w["start_mm"][0] * sc, oy + w["start_mm"][1] * sc,
            ox + w["end_mm"][0] * sc, oy + w["end_mm"][1] * sc,
        )

    # MEP Wet Shaft
    for sh in spec.get("mep_shafts") or []:
        sx0, sy0, sw, sd = [v * sc for v in sh["rect_mm"]]
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.setStrokeColor(colors.HexColor("#475569"))
        c.setLineWidth(0.6)
        c.rect(ox + sx0, oy + sy0, sw, sd, fill=1, stroke=1)


def append_mep_and_struct_pdf_sheets(c, spec: dict, draw_title_block_fn, f_reg: str, f_bld: str):
    """Append sheets `KC-01`, `ME-01`, `ME-02`, and `ME-03` onto ReportLab canvas `c`."""
    storeys = [s for s in (spec.get("storeys") or []) if not s.get("is_roof")]
    if not storeys:
        return
    site = spec["site"]
    W, D = float(site["width_mm"]), float(site["depth_mm"])
    f1_id = storeys[0]["id"]
    typ_id = storeys[1]["id"] if len(storeys) >= 2 else f1_id
    _has_grease_trap = any("GREASE" in str(d.get("id", "")).upper() for d in spec.get("subsystem_devices") or []) and \
        any(d.get("kind") == "POWER_32A_STEAMER" or "KITCHEN" in str(d.get("kind", "")) for d in spec.get("elec_devices") or [])

    # Plan slots were sized for a 5x18m tube house (fixed scales); wide/deep buildings (a 20x28m tower)
    # overflowed the sheet into the title block. Fit each plan into its slot, never enlarging the base scale,
    # and print the matching scale.
    # Snap to a true standard scale and print the scale actually drawn (the old label formula printed 1:105 for
    # a plan really drawn at 1:87).
    sc_kc, den_kc = snap_scale(min(162.5 / max(W, 1.0), 585.0 / max(D, 1.0)), 0.0325)  # slot 162.5pt x 585pt
    sc_me, den_me = snap_scale(min(150.0 / max(W, 1.0), 540.0 / max(D, 1.0)), 0.030)  # slot 150pt x 540pt
    kc_lbl = scale_label(den_kc)
    me_lbl = scale_label(den_me)
    _rec = getattr(draw_title_block_fn, "record_scale", None) or (lambda _sc: None)

    def _kc_foundation_plan(ox1, oy1, sc_kc):
        _draw_arch_underlay_pdf(c, spec, f1_id, ox1, oy1, sc_kc, f_bld, f_reg, "MB ĐỊNH VỊ MÓNG & ĐÀ KIỀNG (F1)")

        # Pad footings + tie beams + columns on F1
        c.setFillColor(colors.HexColor("#FEF3C7"))
        c.setStrokeColor(colors.HexColor("#D97706"))
        c.setLineWidth(0.9)
        c.setDash(3, 2)
        for ftg in spec.get("footings") or []:
            fx, fy, fw, fd = [v * sc_kc for v in ftg["rect_mm"]]
            c.rect(ox1 + fx, oy1 + fy, fw, fd, fill=1, stroke=1)
        c.setDash()

        c.setStrokeColor(colors.HexColor("#0284C7"))
        c.setLineWidth(1.2)
        for bm in spec.get("beams") or []:
            if bm["storey_id"] != f1_id:
                continue
            c.line(
                ox1 + bm["start_mm"][0] * sc_kc, oy1 + bm["start_mm"][1] * sc_kc,
                ox1 + bm["end_mm"][0] * sc_kc, oy1 + bm["end_mm"][1] * sc_kc,
            )
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        for col in spec.get("columns") or []:
            if col["storey_id"] != f1_id:
                continue
            cx, cy = col["center_mm"][0] * sc_kc, col["center_mm"][1] * sc_kc
            cw, cd = max(4.5, col["size_mm"][0] * sc_kc), max(6.5, col["size_mm"][1] * sc_kc)
            c.rect(ox1 + cx - cw * 0.5, oy1 + cy - cd * 0.5, cw, cd, fill=1, stroke=0)


    def _kc_typical_plan(ox2, oy2, sc_kc):
        _draw_arch_underlay_pdf(c, spec, typ_id, ox2, oy2, sc_kc, f_bld, f_reg, f"MB KẾT CẤU DẦM - SÀN ĐIỂN HÌNH ({typ_id}-{storeys[-1]['id']})" if storeys[-1]["id"] != typ_id else f"MB KẾT CẤU DẦM - SÀN {typ_id}")
        for sl in spec.get("slabs") or []:
            if sl["storey_id"] != typ_id:
                continue
            if "rect_mm" in sl:
                sx, sy, sw, sd = [v * sc_kc for v in sl["rect_mm"]]
                c.setFillColor(colors.HexColor("#EFF6FF"))
                c.setStrokeColor(colors.HexColor("#1D4ED8"))
                c.setLineWidth(0.7)
                c.rect(ox2 + sx, oy2 + sy, sw, sd, fill=1, stroke=1)
            for vr in sl.get("void_rects_mm") or []:
                vx, vy, vw, vd = [v * sc_kc for v in vr]
                c.setFillColor(colors.white)
                c.setStrokeColor(colors.HexColor("#64748B"))
                c.rect(ox2 + vx, oy2 + vy, vw, vd, fill=1, stroke=1)
                c.line(ox2 + vx, oy2 + vy, ox2 + vx + vw, oy2 + vy + vd)
                c.line(ox2 + vx + vw, oy2 + vy, ox2 + vx, oy2 + vy + vd)

        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setLineWidth(1.35)
        for bm in spec.get("beams") or []:
            if bm["storey_id"] != typ_id:
                continue
            x1, y1 = bm["start_mm"][0] * sc_kc, bm["start_mm"][1] * sc_kc
            x2, y2 = bm["end_mm"][0] * sc_kc, bm["end_mm"][1] * sc_kc
            c.line(ox2 + x1, oy2 + y1, ox2 + x2, oy2 + y2)
            c.setFont(f_bld, 4.8)
            c.setFillColor(colors.HexColor("#991B1B"))
            lbl_b = f"D{bm['size_mm'][0]}x{bm['size_mm'][1]}"
            if abs(x2 - x1) > abs(y2 - y1) and abs(x2 - x1) > 45:
                c.drawCentredString(ox2 + (x1 + x2) * 0.5, oy2 + (y1 + y2) * 0.5 + 3, lbl_b)

        c.setFillColor(colors.HexColor("#0F172A"))
        for col in spec.get("columns") or []:
            if col["storey_id"] != typ_id:
                continue
            cx, cy = col["center_mm"][0] * sc_kc, col["center_mm"][1] * sc_kc
            cw, cd = max(4.5, col["size_mm"][0] * sc_kc), max(6.5, col["size_mm"][1] * sc_kc)
            c.rect(ox2 + cx - cw * 0.5, oy2 + cy - cd * 0.5, cw, cd, fill=1, stroke=0)


    # ==================== SHEET KC-01: KẾT CẤU MÓNG - CỘT & DẦM - SÀN ====================
    draw_title_block_fn("KC-01", "MẶT BẰNG ĐỊNH VỊ MÓNG - CỘT\n& KẾT CẤU DẦM - SÀN ĐIỂN HÌNH", kc_lbl)
    _rec(sc_kc)
    _kc_foundation_plan(78.0, 125.0, sc_kc)

    # Plan 2: Typical Floor Beam & Slab Framing (F2-F4)
    _kc_typical_plan(325.0, 125.0, sc_kc)

    # Structural Schedule & Anti-Fabrication Gate Box on right (x=555..912)
    tx, ty = 555.0, 755.0
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(tx, ty, 355, 22, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 8.2)
    c.drawString(tx + 8, ty + 7, "BẢNG TỔNG HỢP TIẾT DIỆN KẾT CẤU SƠ BỘ (TCVN 5574:2018)")

    st_rows = kc_schedule_rows(spec)
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    for ri, (c1, c2, c3) in enumerate(st_rows):
        ry = ty - (ri + 1) * 21
        c.setFillColor(colors.HexColor("#F8FAFC" if ri % 2 == 0 else "#FFFFFF"))
        c.rect(tx, ry, 355, 21, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 7.0)
        c.drawString(tx + 6, ry + 7, c1)
        c.setFont(f_reg, 7.0)
        c.drawString(tx + 175, ry + 7, c2)
        c.drawRightString(tx + 349, ry + 7, c3)

    # Mandatory Engineering Warning Box (Null != 0)
    wy = 410.0
    c.setFillColor(colors.HexColor("#FEF2F2"))
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.0)
    c.rect(tx, wy, 355, 145, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#991B1B"))
    c.setFont(f_bld, 8.0)
    c.drawString(tx + 8, wy + 126, "CẢNH BÁO KỸ THUẬT BẮT BUỘC (CHỐNG BỊA ĐẶT SỐ LIỆU):")
    c.setFont(f_reg, 7.0)
    notes_kc = [
        "1. Mặt bằng KC-01 thể hiện lưới cột, dầm, sàn & đài móng sơ bộ từ",
        "   mô hình BIM 3D để phối hợp lỗ mở MEP (không đục xuyên dầm).",
        "2. Khối lượng bê tông & ván khuôn trong BOQ đã trừ giao cắt chính xác.",
        "3. Khối lượng CỐT THÉP CHỊU LỰC (BBS) & CỌC MÓNG SÂU đang giữ",
        "   trạng thái [Null != 0] trong dự toán cho tới khi có Hồ sơ khảo sát",
        "   địa chất công trình và bản tính kết cấu do Kỹ sư chịu trách nhiệm",
        "   ký đóng dấu thẩm tra trước khi thi công ngoài hiện trường.",
    ]
    for ni, nline in enumerate(notes_kc):
        c.drawString(tx + 8, wy + 108 - ni * 14, nline)

    # Legend KC-01
    ly0 = 135.0
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#64748B"))
    c.rect(tx, ly0, 355, 95, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 7.6)
    c.drawString(tx + 8, ly0 + 76, "GHI CHÚ VẬT LIỆU & KÝ HIỆU KẾT CẤU:")
    c.setFont(f_reg, 7.0)
    _grade = ((spec.get("structural_presize") or {}).get("assumptions") or {}).get("concrete", "B25")
    c.drawString(tx + 8, ly0 + 58, f"• Bê tông kết cấu chính: Cấp độ bền {_grade} ({_MAC.get(_grade, '')}) — giả định sơ bộ, KS kết cấu xác nhận.")
    c.drawString(tx + 8, ly0 + 42, "• Nét cam đứt: Chu vi đài móng sơ bộ  |  Ô đen đặc: Tiết diện cột BTCT.")
    c.drawString(tx + 8, ly0 + 26, "• Nét xanh dương: Đà kiềng tầng 1     |  Nét đỏ đậm: Dầm sàn tầng lầu.")
    c.drawString(tx + 8, ly0 + 10, "• Tất cả ống thoát nước uPVC đi dưới đáy dầm hoặc trong hộp kỹ thuật.")
    c.showPage()

    # ==================== SHEET KC-02: CHI TIẾT ĐÀI MÓNG, GIẰNG MÓNG & CỘT BTCT ====================
    draw_title_block_fn("KC-02", "CHI TIẾT ĐÀI MÓNG, GIẰNG MÓNG\n& MẶT CẮT CỘT BTCT (TCVN 5574:2018)", f"{kc_lbl} / 1:25")
    _rec(sc_kc)
    draw_scale_bar(c, 58, 42, den_kc, f_bld)
    _kc_foundation_plan(78.0, 125.0, sc_kc)
    # Footing ID tags on plan (placed cleanly above footing border)
    c.setFont(f_bld, 5.0)
    c.setFillColor(colors.HexColor("#92400E"))
    for ftg in (spec.get("footings") or [])[:18]:
        fx, fy, fw, fd = [v * sc_kc for v in ftg["rect_mm"]]
        c.drawCentredString(78.0 + fx + fw * 0.5, 125.0 + fy + fd + 2.5, str(ftg.get("id") or "M")[:6])

    # Middle top box: Typical Stepped Footing Pad Section (1:25 schematic)
    mx0, my_top = 292.0, 445.0
    mw = 250.0
    c.setStrokeColor(colors.HexColor("#334155"))
    c.setLineWidth(0.9)
    c.setFillColor(colors.HexColor("#FFFFFF"))
    c.rect(mx0, my_top, mw, 325.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 8.2)
    c.drawString(mx0 + 10, my_top + 305, "CHI TIẾT ĐIỂN HÌNH ĐÀI MÓNG & CỔ CỘT (1:25)")
    fx_c = mx0 + mw * 0.5
    fy_b = my_top + 95.0
    # Lean concrete M100 (100mm)
    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.rect(fx_c - 78, fy_b - 12, 156, 12, fill=1, stroke=1)
    # Stepped RC footing pad
    p_ft = c.beginPath()
    p_ft.moveTo(fx_c - 70, fy_b)
    p_ft.lineTo(fx_c + 70, fy_b)
    p_ft.lineTo(fx_c + 70, fy_b + 28)
    p_ft.lineTo(fx_c + 22, fy_b + 55)
    p_ft.lineTo(fx_c + 22, fy_b + 135)
    p_ft.lineTo(fx_c - 22, fy_b + 135)
    p_ft.lineTo(fx_c - 22, fy_b + 55)
    p_ft.lineTo(fx_c - 70, fy_b + 28)
    p_ft.close()
    c.setFillColor(colors.HexColor("#CBD5E1"))
    c.drawPath(p_ft, fill=1, stroke=1)
    # Rebar bottom mesh & starter bars
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.4)
    c.line(fx_c - 64, fy_b + 7, fx_c + 64, fy_b + 7)
    c.line(fx_c - 14, fy_b + 10, fx_c - 14, fy_b + 148)
    c.line(fx_c + 14, fy_b + 10, fx_c + 14, fy_b + 148)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_reg, 6.8)
    c.drawString(mx0 + 12, my_top + 60, "• BT lót M100 dày 100mm lót đáy hố móng")
    c.drawString(mx0 + 12, my_top + 45, "• Thép đáy đài dự kiến 2 phương Ø12a150; lớp bảo vệ 40mm")
    c.drawString(mx0 + 12, my_top + 30, "• Neo thép chờ cổ cột chiều dài ≥ 40d vào đáy đài")
    c.drawString(mx0 + 12, my_top + 15, "• Cao độ đáy móng tham khảo -1.500 (tùy hồ sơ địa chất)")

    # Middle bottom box: Typical Column Cross Section
    my_bot = 125.0
    c.setStrokeColor(colors.HexColor("#334155"))
    c.setLineWidth(0.9)
    c.setFillColor(colors.HexColor("#FFFFFF"))
    c.rect(mx0, my_bot, mw, 300.0, fill=1, stroke=1)
    cols_all = spec.get("columns") or []
    c_sz0 = (cols_all[0].get("size_mm") if cols_all else None) or [220, 220]
    cw0_mm, cd0_mm = int(c_sz0[0]), int(c_sz0[1])
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 8.2)
    c.drawString(mx0 + 10, my_bot + 280, f"MẶT CẮT CỘT ĐIỂN HÌNH C1 ({cw0_mm}×{cd0_mm} mm · 1:20)")
    col_box_sz = 96.0
    cx_b, cy_b = fx_c - col_box_sz * 0.5, my_bot + 130.0
    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.rect(cx_b, cy_b, col_box_sz, col_box_sz, fill=1, stroke=1)
    # Stirrup & longitudinal bars
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.3)
    c.rect(cx_b + 10, cy_b + 10, col_box_sz - 20, col_box_sz - 20, fill=0, stroke=1)
    c.setFillColor(colors.HexColor("#991B1B"))
    for bx_c in (cx_b + 12, cx_b + col_box_sz - 12):
        for by_c in (cy_b + 12, cy_b + col_box_sz - 12):
            c.circle(bx_c, by_c, 3.2, fill=1, stroke=0)
    if max(cw0_mm, cd0_mm) >= 280:
        c.circle(fx_c, cy_b + 12, 3.0, fill=1, stroke=0)
        c.circle(fx_c, cy_b + col_box_sz - 12, 3.0, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_reg, 6.8)
    bar_desc = "6Ø16" if max(cw0_mm, cd0_mm) >= 280 else "4Ø16"
    c.drawString(mx0 + 12, my_bot + 95, f"• Tiết diện cột chính: {cw0_mm} × {cd0_mm} mm (B25 / M350#)")
    c.drawString(mx0 + 12, my_bot + 80, f"• Thép dọc sơ bộ {bar_desc}; thép đai Ø6a100 vùng nối / a200 giữa cột")
    c.drawString(mx0 + 12, my_bot + 65, "• Lớp bê tông bảo vệ cốt thép cột a = 25 mm")

    # Right: Footing & Column Inventory Table extracted from spec
    rx_k2, ry_k2 = 555.0, 745.0
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(rx_k2, ry_k2, 355, 22, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 8.0)
    c.drawString(rx_k2 + 8, ry_k2 + 7, "THỐNG KÊ ĐÀI MÓNG & CỘT BTCT (TỪ MÔ HÌNH BIM)")
    ftg_groups: dict[tuple[int, int], int] = {}
    for ftg in spec.get("footings") or []:
        r_f = ftg.get("rect_mm") or [0, 0, 1200, 1200]
        k_f = (int(round(float(r_f[2]))), int(round(float(r_f[3]))))
        ftg_groups[k_f] = ftg_groups.get(k_f, 0) + 1
    col_groups: dict[tuple[int, int], int] = {}
    for col in cols_all:
        sz_c = col.get("size_mm") or [220, 220]
        k_c = (int(round(float(sz_c[0]))), int(round(float(sz_c[1]))))
        col_groups[k_c] = col_groups.get(k_c, 0) + 1

    inv_rows: list[tuple[str, str, str]] = []
    for idx_fg, ((fw_mm, fd_mm), cnt_fg) in enumerate(sorted(ftg_groups.items()), 1):
        vol_fg = round((fw_mm / 1000.0) * (fd_mm / 1000.0) * 0.45 * cnt_fg, 2)
        inv_rows.append((f"Móng đơn M{idx_fg}", f"{fw_mm}×{fd_mm}×450 mm", f"{cnt_fg} đài ({vol_fg} m³)"))
    for idx_cg, ((cw_mm, cd_mm), cnt_cg) in enumerate(sorted(col_groups.items()), 1):
        inv_rows.append((f"Cột BTCT C{idx_cg}", f"{cw_mm}×{cd_mm} mm", f"{cnt_cg} đoạn cột"))
    inv_rows.append(("Tổng cột toàn nhà", "—", f"{len(cols_all)} cấu kiện"))

    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    for ri, (c1, c2, c3) in enumerate(inv_rows[:12]):
        ry_row = ry_k2 - (ri + 1) * 20
        c.setFillColor(colors.HexColor("#F8FAFC" if ri % 2 == 0 else "#FFFFFF"))
        c.rect(rx_k2, ry_row, 355, 20, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 7.0)
        c.drawString(rx_k2 + 8, ry_row + 6, c1)
        c.setFont(f_reg, 7.0)
        c.drawString(rx_k2 + 145, ry_row + 6, c2)
        c.drawRightString(rx_k2 + 347, ry_row + 6, c3)

    geo_ok = bool(spec.get("approved_geotech_foundation"))
    c.setFillColor(colors.HexColor("#ECFDF5" if geo_ok else "#FEF2F2"))
    c.setStrokeColor(colors.HexColor("#10B981" if geo_ok else "#DC2626"))
    c.rect(rx_k2, 135.0, 355, 110, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#065F46" if geo_ok else "#991B1B"))
    c.setFont(f_bld, 7.8)
    c.drawString(rx_k2 + 8, 226.0, "TRẠNG THÁI ĐỊA CHẤT & MÓNG:" + (" ĐÃ XÁC NHẬN" if geo_ok else " CHỜ KHẢO SÁT ĐỊA CHẤT"))
    c.setFont(f_reg, 6.9)
    c.drawString(rx_k2 + 8, 208.0, "• Kích thước đài móng lấy trực tiếp từ thiết kế BIM sơ bộ.")
    c.drawString(rx_k2 + 8, 192.0, "• Cần khoan khảo sát địa chất thực địa để chốt độ sâu chôn móng / cọc ép.")
    c.drawString(rx_k2 + 8, 176.0, "• Liên kết giằng móng BTCT 250×400mm chạy khép kín theo lưới trục.")
    c.showPage()

    # ==================== SHEET KC-03: MẶT BẰNG DẦM SÀN CÁC TẦNG & THỐNG KÊ CỐT THÉP BBS ====================
    draw_title_block_fn("KC-03", "MẶT BẰNG KẾT CẤU DẦM - SÀN CÁC TẦNG\n& BẢNG THỐNG KÊ CỐT THÉP (BBS)", kc_lbl)
    _rec(sc_kc)
    draw_scale_bar(c, 58, 42, den_kc, f_bld)

    def _draw_framing_for_storey(sid_f: str, ox_f: float, oy_f: float, title_f: str):
        _draw_arch_underlay_pdf(c, spec, sid_f, ox_f, oy_f, sc_kc, f_bld, f_reg, title_f)
        for sl in spec.get("slabs") or []:
            if sl.get("storey_id") != sid_f:
                continue
            if "rect_mm" in sl:
                sx, sy, sw, sd = [v * sc_kc for v in sl["rect_mm"]]
                c.setFillColor(colors.HexColor("#EFF6FF"))
                c.setStrokeColor(colors.HexColor("#1D4ED8"))
                c.setLineWidth(0.7)
                c.rect(ox_f + sx, oy_f + sy, sw, sd, fill=1, stroke=1)
            for vr in sl.get("void_rects_mm") or []:
                vx, vy, vw, vd = [v * sc_kc for v in vr]
                c.setFillColor(colors.white)
                c.setStrokeColor(colors.HexColor("#64748B"))
                c.rect(ox_f + vx, oy_f + vy, vw, vd, fill=1, stroke=1)
                c.line(ox_f + vx, oy_f + vy, ox_f + vx + vw, oy_f + vy + vd)
                c.line(ox_f + vx + vw, oy_f + vy, ox_f + vx, oy_f + vy + vd)
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setLineWidth(1.25)
        for bm in spec.get("beams") or []:
            if bm.get("storey_id") != sid_f:
                continue
            x1, y1 = bm["start_mm"][0] * sc_kc, bm["start_mm"][1] * sc_kc
            x2, y2 = bm["end_mm"][0] * sc_kc, bm["end_mm"][1] * sc_kc
            c.line(ox_f + x1, oy_f + y1, ox_f + x2, oy_f + y2)
        c.setFillColor(colors.HexColor("#0F172A"))
        for col in cols_all:
            if col.get("storey_id") != sid_f:
                continue
            cx_c, cy_c = col["center_mm"][0] * sc_kc, col["center_mm"][1] * sc_kc
            cw_c, cd_c = max(4.5, col["size_mm"][0] * sc_kc), max(6.5, col["size_mm"][1] * sc_kc)
            c.rect(ox_f + cx_c - cw_c * 0.5, oy_f + cy_c - cd_c * 0.5, cw_c, cd_c, fill=1, stroke=0)

    kc3_first = storeys[1]["id"] if len(storeys) >= 2 else f1_id
    all_storeys_ord = sorted(spec.get("storeys") or [], key=lambda s: float(s.get("elevation_mm", 0)))
    kc3_second = all_storeys_ord[-1]["id"]
    if kc3_second == kc3_first and len(storeys) >= 3:
        kc3_second = storeys[2]["id"]
    _draw_framing_for_storey(kc3_first, 78.0, 125.0, f"MB DẦM SÀN TẦNG {kc3_first}")
    _draw_framing_for_storey(kc3_second, 325.0, 125.0, f"MB DẦM SÀN TẦNG {kc3_second}")

    tx3, ty3 = 555.0, 745.0
    bbs_data = rebar_bbs.compute_approved_bbs(spec)
    if bbs_data.get("status") == "VERIFIED" and bbs_data.get("bars"):
        c.setFillColor(colors.HexColor("#1E293B"))
        c.rect(tx3, ty3, 355, 22, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(f_bld, 7.8)
        c.drawString(tx3 + 8, ty3 + 7, f"BẢNG THỐNG KÊ CỐT THÉP BBS ({bbs_data.get('approver_name', 'KS. Kết cấu')})")
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.rect(tx3, ty3 - 18, 355, 18, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 6.8)
        for hx, htxt in ((tx3 + 6, "Hiệu"), (tx3 + 56, "ĐK"), (tx3 + 98, "L cắt"), (tx3 + 165, "SL"), (tx3 + 225, "Khối lượng")):
            c.drawString(hx, ty3 - 12, htxt)
        for ri, bar in enumerate((bbs_data.get("bars") or [])[:16]):
            ry_b = ty3 - 18 - (ri + 1) * 18
            c.setFillColor(colors.HexColor("#FFFFFF" if ri % 2 == 0 else "#F8FAFC"))
            c.rect(tx3, ry_b, 355, 18, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_reg, 6.8)
            c.drawString(tx3 + 6, ry_b + 5, str(bar.get("mark") or f"T{ri+1}")[:8])
            c.drawString(tx3 + 56, ry_b + 5, f"Ø{bar.get('diameter_mm', 12)}")
            c.drawString(tx3 + 98, ry_b + 5, f"{int(bar.get('cut_length_mm', 0))} mm")
            c.drawString(tx3 + 165, ry_b + 5, str(bar.get("count", 0)))
            c.drawRightString(tx3 + 347, ry_b + 5, f"{bar.get('mass_kg', 0):.1f} kg")
    else:
        c.setFillColor(colors.HexColor("#1E293B"))
        c.rect(tx3, ty3, 355, 22, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(f_bld, 7.8)
        c.drawString(tx3 + 8, ty3 + 7, "KHỐI LƯỢNG KHUNG BTCT THEO TẦNG (CHƯA BỊA BBS)")
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.rect(tx3, ty3 - 18, 355, 18, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 6.8)
        for hx, htxt in ((tx3 + 8, "Tầng"), (tx3 + 78, "Cột"), (tx3 + 135, "Dầm"), (tx3 + 198, "Diện tích sàn")):
            c.drawString(hx, ty3 - 12, htxt)
        for ri, st_b in enumerate(all_storeys_ord[:8]):
            sid_b = st_b["id"]
            n_col_s = sum(1 for col in cols_all if col.get("storey_id") == sid_b)
            n_bm_s = sum(1 for bm in (spec.get("beams") or []) if bm.get("storey_id") == sid_b)
            sl_a = sum(
                max(0.0, float(sl["rect_mm"][2]) * float(sl["rect_mm"][3]) / 1e6)
                for sl in (spec.get("slabs") or [])
                if sl.get("storey_id") == sid_b and isinstance(sl.get("rect_mm"), list)
            )
            ry_b = ty3 - 18 - (ri + 1) * 20
            c.setFillColor(colors.HexColor("#FFFFFF" if ri % 2 == 0 else "#F8FAFC"))
            c.rect(tx3, ry_b, 355, 20, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bld, 7.0)
            c.drawString(tx3 + 8, ry_b + 6, sid_b)
            c.setFont(f_reg, 7.0)
            c.drawString(tx3 + 78, ry_b + 6, f"{n_col_s} cột")
            c.drawString(tx3 + 135, ry_b + 6, f"{n_bm_s} dầm")
            c.drawRightString(tx3 + 347, ry_b + 6, f"{sl_a:.1f} m²")

        c.setFillColor(colors.HexColor("#FEF2F2"))
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.rect(tx3, 135.0, 355, 115, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#991B1B"))
        c.setFont(f_bld, 7.8)
        c.drawString(tx3 + 8, 232.0, "[BBS CỐT THÉP: CHỜ KỸ SƯ KẾT CẤU DUYỆT · Null != 0]")
        c.setFont(f_reg, 6.9)
        c.drawString(tx3 + 8, 212.0, "• Hệ thống giữ rỗng bảng cắt thép chi tiết khi chưa có")
        c.drawString(tx3 + 8, 196.0, "  hồ sơ thẩm tra kết cấu được kỹ sư ký duyệt.")
        c.drawString(tx3 + 8, 180.0, "• Khi nạp `approved_rebar_schedule`, KC-03 tự động xuất")
        c.drawString(tx3 + 8, 164.0, "  bảng cắt tối ưu thép cây 11.7m (`bbs.csv` + `IfcReinforcingBar`).")
    c.showPage()

    # ==================== SHEET ME-01: CẤP THOÁT NƯỚC & SƠ ĐỒ TRỤC ĐỨNG ====================
    draw_title_block_fn("ME-01", "MẶT BẰNG CẤP THOÁT NƯỚC CÁC TẦNG\n& SƠ ĐỒ NGUYÊN LÝ TRỤC ĐỨNG", f"{me_lbl} / Sơ đồ")
    _rec(sc_me)
    plan_storeys_me1 = storeys[:3]
    def _me_plumb_plan(st_p, px0, py0, sc_me, lbl_p):
        sid_p = st_p["id"]
        _draw_arch_underlay_pdf(c, spec, sid_p, px0, py0, sc_me, f_bld, f_reg, lbl_p)

        # Draw fixtures in wet/kitchen zones
        for fx in spec.get("fixtures") or []:
            if fx["storey_id"] != sid_p:
                continue
            if any(k in fx["sku"] for k in ("TOILET", "BASIN", "SHOWER", "STEAMER", "PANTRY", "CABINET")):
                fpx, fpy = fx["pos_mm"][0] * sc_me, fx["pos_mm"][1] * sc_me
                c.setFillColor(colors.HexColor("#E0F2FE"))
                c.setStrokeColor(colors.HexColor("#0369A1"))
                c.setLineWidth(0.6)
                c.circle(px0 + fpx, py0 + fpy, 4.2, fill=1, stroke=1)

        # Draw 3D routed MEP pipes projected on storey
        for run in spec.get("mep_runs") or []:
            if run["storey_id"] != sid_p:
                continue
            x1, y1 = run["start_mm"][0] * sc_me, run["start_mm"][1] * sc_me
            x2, y2 = run["end_mm"][0] * sc_me, run["end_mm"][1] * sc_me
            if math.hypot(x2 - x1, y2 - y1) < 1.5:
                continue
            is_cw = "CW" in str(run.get("system", "")) or "WATER" in str(run.get("system", ""))
            if is_cw:
                c.setStrokeColor(colors.HexColor("#0284C7"))
                c.setLineWidth(1.25)
                c.setDash()
            else:
                c.setStrokeColor(colors.HexColor("#EA580C"))
                c.setLineWidth(1.45)
                c.setDash(4, 2)
            c.line(px0 + x1, py0 + y1, px0 + x2, py0 + y2)
        c.setDash()

        if sid_p == f1_id and _has_grease_trap:
            # Annotate commercial kitchen 40L grease trap on F1 (only when the model has one)
            c.setFillColor(colors.HexColor("#FFEDD5"))
            c.setStrokeColor(colors.HexColor("#C2410C"))
            c.rect(px0 + 48, py0 + 365, 62, 16, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#9A3412"))
            c.setFont(f_bld, 5.2)
            c.drawCentredString(px0 + 79, py0 + 371, "Bẫy mỡ Inox 40L")

    for idx_p, st_p in enumerate(plan_storeys_me1):
        _me_plumb_plan(st_p, 64.0 + idx_p * 184.0, 175.0, sc_me,
                       f"MB NƯỚC {st_p['id']}" if idx_p < 2 else f"MB NƯỚC {st_p['id']}–{storeys[-1]['id']}")

    # Right Panel: Vertical Plumbing Riser Schematic (x=615..915, y=175..780)
    rx0, ry0 = 615.0, 175.0
    rw_box, rh_box = 298.0, 605.0
    c.setFillColor(colors.HexColor("#FFFFFF"))
    c.setStrokeColor(colors.HexColor("#334155"))
    c.setLineWidth(0.9)
    c.rect(rx0, ry0, rw_box, rh_box, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(rx0, ry0 + rh_box - 22, rw_box, 22, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 7.8)
    c.drawString(rx0 + 8, ry0 + rh_box - 15, "SƠ ĐỒ NGUYÊN LÝ CẤP THOÁT NƯỚC TRỤC ĐỨNG")

    # Riser floor lines
    riser_levels = [
        ("MÁI (+14.1m)", ry0 + 510, "Bồn Inox 2000L + Thái Dương Năng 180L"),
        ("TẦNG 4 (+10.7m)", ry0 + 405, "WC Tầng 4 + Quầy Trà VIP"),
        ("TẦNG 3 (+7.3m)", ry0 + 305, "2 Khu WC VIP + Lavabo"),
        ("TẦNG 2 (+3.9m)", ry0 + 205, "WC Khách + Quầy Pantry Phục Vụ"),
        ("TẦNG 1 (±0.0m)", ry0 + 95, "Bếp Hơi Bánh Cuốn + Bẫy Mỡ 40L + WC"),
    ]
    x_cw_riser = rx0 + 72.0
    x_san_riser = rx0 + 132.0
    x_vent_riser = rx0 + 162.0

    # Roof water tank box
    c.setFillColor(colors.HexColor("#BAE6FD"))
    c.setStrokeColor(colors.HexColor("#0284C7"))
    c.roundRect(rx0 + 28, ry0 + 522, 95, 34, 4, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 6.0)
    c.drawCentredString(rx0 + 75, ry0 + 540, "BỒN NƯỚC MÁI 2000L")
    c.setFont(f_reg, 5.5)
    c.drawCentredString(rx0 + 75, ry0 + 530, "+ NLMT 180L")

    # Vertical main risers
    c.setStrokeColor(colors.HexColor("#0284C7"))
    c.setLineWidth(2.0)
    c.line(x_cw_riser, ry0 + 522, x_cw_riser, ry0 + 40)  # Cold water downfeed PPR DN32
    c.setStrokeColor(colors.HexColor("#EA580C"))
    c.setLineWidth(2.2)
    c.line(x_san_riser, ry0 + 545, x_san_riser, ry0 + 32)  # Soil/waste stack uPVC D110
    c.setStrokeColor(colors.HexColor("#16A34A"))
    c.setLineWidth(1.1)
    c.setDash(3, 2)
    c.line(x_vent_riser, ry0 + 552, x_vent_riser, ry0 + 95)  # Vent pipe D90
    c.setDash()

    for lvl_lbl, ly, desc_l in riser_levels:
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setLineWidth(0.5)
        c.line(rx0 + 10, ly, rx0 + rw_box - 10, ly)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 6.2)
        c.drawString(rx0 + 12, ly + 4, lvl_lbl)
        if "MÁI" not in lvl_lbl:
            c.setStrokeColor(colors.HexColor("#0284C7"))
            c.setLineWidth(1.1)
            c.line(x_cw_riser, ly + 18, rx0 + 195, ly + 18)
            c.setStrokeColor(colors.HexColor("#EA580C"))
            c.line(rx0 + 195, ly + 8, x_san_riser, ly + 3)  # sloped drain branch
        c.setFillColor(colors.HexColor("#334155"))
        c.setFont(f_reg, 5.8)
        c.drawString(rx0 + 168, ly + 24, desc_l[:32])

    # Underground tank + street sewer connection
    c.setFillColor(colors.HexColor("#E0F2FE"))
    c.setStrokeColor(colors.HexColor("#0284C7"))
    c.rect(rx0 + 16, ry0 + 14, 100, 26, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 5.6)
    c.drawCentredString(rx0 + 66, ry0 + 24, "Bể ngầm 3.5m³ + Bơm 1.1kW")

    c.setFillColor(colors.HexColor("#FFEDD5"))
    c.setStrokeColor(colors.HexColor("#EA580C"))
    c.rect(rx0 + 126, ry0 + 14, 158, 26, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#9A3412"))
    c.drawCentredString(rx0 + 205, ry0 + 24, "Bể tự hoại 3 ngăn -> Hố ga Đô thị D200")

    # Bottom Legend Strip for ME-01
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.rect(64.0, 56.0, 849.0, 72.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 7.6)
    c.drawString(76.0, 112.0, "CHÚ DẪN HỆ THỐNG CẤP THOÁT NƯỚC 3D (TCVN 4513 & TCVN 4474):")
    c.setFont(f_reg, 7.0)
    c.drawString(76.0, 94.0, "• Tuyến xanh dương liền nét: Ống cấp nước sạch PPR PN16 (Trục đứng DN32, nhánh tầng DN25/DN20) đi trên trần giả.")
    c.drawString(76.0, 78.0, "• Tuyến cam nét đứt: Ống thoát nước thải uPVC Class 2 (Trục đứng D110, nhánh thoát sàn D60/D90, độ dốc tự chảy i = 2.0%).")
    c.drawString(76.0, 62.0, "• Khu Bếp Bánh Cuốn Tầng 1 bắt buộc đấu qua Bẫy mỡ Inox 40L dưới chậu rửa trước khi nhập vào trục thoát chung.")
    c.showPage()

    # ==================== SHEET ME-02: ĐIỆN CHIẾU SÁNG, CÔNG TẮC & ĐIỀU HÒA ====================
    draw_title_block_fn("ME-02", "MẶT BẰNG ĐIỆN CHIẾU SÁNG,\nCÔNG TẮC & ĐIỀU HÒA CÁC TẦNG", me_lbl)
    _rec(sc_me)
    def _me_light_plan(st_e, ex0, ey0, sc_me):
        sid_e = st_e["id"]
        _draw_arch_underlay_pdf(c, spec, sid_e, ex0, ey0, sc_me, f_bld, f_reg, f"CHIẾU SÁNG & ĐHKK — {sid_e}")

        # Lighting conduits (green)
        c.setStrokeColor(colors.HexColor("#16A34A"))
        c.setLineWidth(0.95)
        for er in spec.get("elec_runs") or []:
            if er["storey_id"] != sid_e or er["circuit_type"] != "LIGHT":
                continue
            x1, y1 = er["start_mm"][0] * sc_me, er["start_mm"][1] * sc_me
            x2, y2 = er["end_mm"][0] * sc_me, er["end_mm"][1] * sc_me
            if math.hypot(x2 - x1, y2 - y1) >= 1.5:
                c.line(ex0 + x1, ey0 + y1, ex0 + x2, ey0 + y2)

        # Storey DB panel
        for pnl in spec.get("elec_panels") or []:
            if pnl["storey_id"] != sid_e:
                continue
            px, py = pnl["pos_mm"][0] * sc_me, pnl["pos_mm"][1] * sc_me
            c.setFillColor(colors.HexColor("#1E293B"))
            c.rect(ex0 + px - 4, ey0 + py - 3, 8, 6, fill=1, stroke=0)

        # Devices: LED downlights, switches, exhaust fans, Inverter ACs
        for dv in spec.get("elec_devices") or []:
            if dv["storey_id"] != sid_e:
                continue
            dx, dy = dv["pos_mm"][0] * sc_me, dv["pos_mm"][1] * sc_me
            k = dv["kind"]
            if k == "LED_DOWNLIGHT" and dv.get("symbol") == "panel":
                c.setFillColor(colors.HexColor("#FEF9C3"))
                c.setStrokeColor(colors.HexColor("#CA8A04"))
                c.setLineWidth(0.6)
                c.rect(ex0 + dx - 2.6, ey0 + dy - 2.6, 5.2, 5.2, fill=1, stroke=1)
            elif k == "LED_DOWNLIGHT":
                c.setFillColor(colors.HexColor("#FEF08A"))
                c.setStrokeColor(colors.HexColor("#CA8A04"))
                c.setLineWidth(0.75)
                c.circle(ex0 + dx, ey0 + dy, 3.6, fill=1, stroke=1)
                c.line(ex0 + dx - 2.5, ey0 + dy - 2.5, ex0 + dx + 2.5, ey0 + dy + 2.5)
                c.line(ex0 + dx - 2.5, ey0 + dy + 2.5, ex0 + dx + 2.5, ey0 + dy - 2.5)
            elif k == "SWITCH":
                c.setFillColor(colors.HexColor("#DCFCE7"))
                c.setStrokeColor(colors.HexColor("#15803D"))
                c.circle(ex0 + dx, ey0 + dy, 3.0, fill=1, stroke=1)
                c.setFillColor(colors.HexColor("#14532D"))
                c.setFont(f_bld, 4.6)
                c.drawCentredString(ex0 + dx, ey0 + dy - 1.5, "S")
            elif k == "AC_INVERTER" and dv.get("unit_type") == "cassette":
                c.setFillColor(colors.HexColor("#BAE6FD"))
                c.setStrokeColor(colors.HexColor("#0284C7"))
                c.rect(ex0 + dx - 6.0, ey0 + dy - 6.0, 12.0, 12.0, fill=1, stroke=1)
                c.line(ex0 + dx - 6.0, ey0 + dy - 6.0, ex0 + dx + 6.0, ey0 + dy + 6.0)
                c.line(ex0 + dx - 6.0, ey0 + dy + 6.0, ex0 + dx + 6.0, ey0 + dy - 6.0)
            elif k == "AC_INVERTER":
                c.setFillColor(colors.HexColor("#BAE6FD"))
                c.setStrokeColor(colors.HexColor("#0284C7"))
                c.rect(ex0 + dx - 4.0, ey0 + dy - 11.0, 7.5, 22.0, fill=1, stroke=1)
                c.setFillColor(colors.HexColor("#0C4A6E"))
                c.setFont(f_bld, 4.5)
                c.drawRightString(ex0 + dx - 5.5, ey0 + dy - 1.5, "AC")
            elif k == "EXHAUST_FAN":
                c.setFillColor(colors.HexColor("#E0E7FF"))
                c.setStrokeColor(colors.HexColor("#4338CA"))
                c.rect(ex0 + dx - 3.5, ey0 + dy - 3.5, 7.0, 7.0, fill=1, stroke=1)

    for idx_s, st_e in enumerate(storeys[:4]):
        _me_light_plan(st_e, 66.0 + idx_s * 212.0, 175.0, sc_me)

    # Bottom Legend Strip for ME-02
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.rect(64.0, 56.0, 849.0, 74.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 7.6)
    c.drawString(76.0, 114.0, "CHÚ DẪN KÝ HIỆU ĐIỆN CHIẾU SÁNG & ĐIỀU HÒA KHÔNG KHÍ (TCVN 9206 / QCVN 12:2014/BXD):")
    c.setFont(f_reg, 7.0)
    _lum = sorted({d["label"] for d in spec.get("elec_devices") or [] if d.get("kind") == "LED_DOWNLIGHT"})
    _acs = sorted({d["label"].replace("ĐH ", "").replace(" Inverter", "") for d in spec.get("elec_devices") or [] if d.get("kind") == "AC_INVERTER"})
    if len(_acs) > 4:
        _acs = _acs[:4] + [f"+{len(_acs) - 4} loại"]
    c.drawString(76.0, 96.0, ("• (X)/[□] Vàng: " + ", ".join(_lum) if _lum else "• Không có đèn") + "   |   (S) Xanh lá: Công tắc +1.25m.")
    c.drawString(76.0, 80.0, ("• [AC] Xanh lam: " + "; ".join(_acs) if _acs else "• Không có điều hòa") + "   |   [QF] Tím: Quạt hút WC.")
    c.drawString(76.0, 64.0, "• Tuyến xanh lá liền nét: Ống luồn dây chống cháy PVC D20 + cáp đồng Cu/PVC 2×1.5mm² đi cao hơn ống cấp nước +40mm.")
    c.showPage()

    # ==================== SHEET ME-03: ĐIỆN ĐỘNG LỰC & SƠ ĐỒ ĐƠN TUYẾN TỦ ĐIỆN ====================
    draw_title_block_fn("ME-03", "MẶT BẰNG Ổ CẮM - ĐỘNG LỰC BẾP\n& SƠ ĐỒ ĐƠN TUYẾN TỦ ĐIỆN MSB/DB", f"{me_lbl} / Sơ đồ")
    _rec(sc_me)
    power_plan_storeys = [storeys[0], storeys[1] if len(storeys) >= 2 else storeys[0]]
    def _me_power_plan(st_pw, px0, py0, sc_me, ttl_pw):
        sid_pw = st_pw["id"]
        _draw_arch_underlay_pdf(c, spec, sid_pw, px0, py0, sc_me, f_bld, f_reg, ttl_pw)

        # Power & Steamer circuits (red / dark-magenta)
        for er in spec.get("elec_runs") or []:
            if er["storey_id"] != sid_pw or er["circuit_type"] == "LIGHT":
                continue
            x1, y1 = er["start_mm"][0] * sc_me, er["start_mm"][1] * sc_me
            x2, y2 = er["end_mm"][0] * sc_me, er["end_mm"][1] * sc_me
            if math.hypot(x2 - x1, y2 - y1) < 1.5:
                continue
            if er["circuit_type"] == "KITCHEN_3P":
                c.setStrokeColor(colors.HexColor("#9333EA"))
                c.setLineWidth(1.5)
            else:
                c.setStrokeColor(colors.HexColor("#DC2626"))
                c.setLineWidth(1.0)
            c.line(px0 + x1, py0 + y1, px0 + x2, py0 + y2)

        for pnl in spec.get("elec_panels") or []:
            if pnl["storey_id"] != sid_pw:
                continue
            px, py = pnl["pos_mm"][0] * sc_me, pnl["pos_mm"][1] * sc_me
            c.setFillColor(colors.HexColor("#0F172A" if "MSB" in pnl["id"] else "#334155"))
            c.rect(px0 + px - 5, py0 + py - 4, 10, 8, fill=1, stroke=0)
            c.setFillColor(colors.HexColor("#991B1B"))
            c.setFont(f_bld, 5.0)
            c.drawString(px0 + px + 6, py0 + py - 2, pnl["id"])

        for dv in spec.get("elec_devices") or []:
            if dv["storey_id"] != sid_pw:
                continue
            dx, dy = dv["pos_mm"][0] * sc_me, dv["pos_mm"][1] * sc_me
            k = dv["kind"]
            if k in ("OUTLET_16A", "OUTLET_IP44", "OUTLET_COUNTER_20A"):
                c.setFillColor(colors.HexColor("#FEE2E2"))
                c.setStrokeColor(colors.HexColor("#DC2626"))
                c.setLineWidth(0.75)
                c.rect(px0 + dx - 3.2, py0 + dy - 3.2, 6.4, 6.4, fill=1, stroke=1)
            elif k == "POWER_32A_STEAMER":
                c.setFillColor(colors.HexColor("#F3E8FF"))
                c.setStrokeColor(colors.HexColor("#7E22CE"))
                c.setLineWidth(1.1)
                c.rect(px0 + dx - 5.0, py0 + dy - 5.0, 10.0, 10.0, fill=1, stroke=1)
                c.setFillColor(colors.HexColor("#581C87"))
                c.setFont(f_bld, 5.0)
                c.drawString(px0 + dx + 6.5, py0 + dy - 2, "32A Bếp hơi")

    for idx_p, st_pw in enumerate(power_plan_storeys):
        _me_power_plan(st_pw, 64.0 + idx_p * 195.0, 175.0, sc_me,
                       f"ĐỘNG LỰC & BẾP — {st_pw['id']}" if idx_p == 0 else f"Ổ CẮM ĐIỂN HÌNH — {st_pw['id']}..{storeys[-1]['id']}")

    # Top-Right Panel: Single-Line Diagram (`MSB-MAIN` -> `DB-F1..DB-F4`) at x=455..915, y=420..780
    sx0, sy0, sw0, sh0 = 455.0, 420.0, 460.0, 360.0
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.setLineWidth(0.9)
    c.rect(sx0, sy0, sw0, sh0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(sx0, sy0 + sh0 - 22, sw0, 22, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 8.0)
    c.drawString(sx0 + 8, sy0 + sh0 - 15, "SƠ ĐỒ NGUYÊN LÝ ĐƠN TUYẾN TỦ ĐIỆN TỔNG MSB & CÁC TỦ TẦNG DB")

    esch = spec.get("elec_schedule") or {}
    # Incoming feeder + MCCB + Busbar
    bx_mid = sx0 + sw0 * 0.5
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.8)
    c.line(bx_mid, sy0 + sh0 - 28, bx_mid, sy0 + sh0 - 108)
    c.setFillColor(colors.HexColor("#FEF2F2"))
    c.rect(bx_mid - 78, sy0 + sh0 - 86, 156, 36, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#991B1B"))
    c.setFont(f_bld, 6.8)
    c.drawCentredString(bx_mid, sy0 + sh0 - 63, "TỦ TỔNG MSB: MCCB 3P-80A, 25kA")
    c.setFont(f_reg, 6.0)
    c.drawCentredString(bx_mid, sy0 + sh0 - 76, "Cáp tổng: Cu/XLPE/PVC 4×25 + PE 16mm² + SPD 40kA")

    # Main 3P Busbar horizontal line
    bus_y = sy0 + sh0 - 115
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(2.6)
    c.line(sx0 + 28, bus_y, sx0 + sw0 - 28, bus_y)
    c.setFont(f_bld, 6.0)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.drawString(sx0 + 30, bus_y + 5, "THANH CÁI ĐỒNG 3P+N+PE (380/220V - 50Hz, TN-S)")

    p_loads = esch.get("panels") or []
    n_cols = max(1, len(p_loads) + 1)
    for idx_b in range(n_cols):
        bx = sx0 + 48 + idx_b * ((sw0 - 96) / max(1, n_cols - 1))
        c.setStrokeColor(colors.HexColor("#334155"))
        c.setLineWidth(1.1)
        c.line(bx, bus_y, bx, sy0 + 28)
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.rect(bx - 38, sy0 + 32, 76, 155, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        if idx_b < len(p_loads):
            pl = p_loads[idx_b]
            c.setFont(f_bld, 6.8)
            c.drawCentredString(bx, sy0 + 172, pl["panel_id"])
            c.setFont(f_reg, 5.6)
            c.drawCentredString(bx, sy0 + 156, pl["feeder_cable"][:20])
            c.setFont(f_bld, 5.6)
            c.setFillColor(colors.HexColor("#1D4ED8"))
            c.drawCentredString(bx, sy0 + 140, pl["main_breaker"][:22])
            c.setFillColor(colors.HexColor("#334155"))
            c.setFont(f_reg, 5.4)
            c.drawCentredString(bx, sy0 + 120, "• MCB C10: Chiếu sáng")
            c.drawCentredString(bx, sy0 + 104, "• RCBO C16 30mA: Ổ cắm")
            c.drawCentredString(bx, sy0 + 88, "• MCB C20: Điều hòa")
            if pl["kitchen_kw"] >= 5.0:
                c.setFillColor(colors.HexColor("#7E22CE"))
                c.setFont(f_bld, 5.4)
                c.drawCentredString(bx, sy0 + 70, "• RCBO C32: Bếp hơi 6kW")
            elif pl["kitchen_kw"] > 0:
                c.setFillColor(colors.HexColor("#0F766E"))
                c.setFont(f_bld, 5.4)
                c.drawCentredString(bx, sy0 + 70, "• RCBO C20: Quầy Trà/Bar")
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bld, 6.0)
            c.drawCentredString(bx, sy0 + 44, f"Ptt = {pl['p_calc_kw']} kW")
        else:
            c.setFont(f_bld, 6.5)
            c.drawCentredString(bx, sy0 + 172, "DB-PUMP/ROOF")
            c.setFont(f_reg, 5.5)
            c.drawCentredString(bx, sy0 + 156, "Cu/XLPE 2×4+E2.5")
            c.drawCentredString(bx, sy0 + 140, "RCBO 2P-20A 30mA")
            c.drawCentredString(bx, sy0 + 116, "• Bơm nước 1.1kW")
            c.drawCentredString(bx, sy0 + 98, "• Điện trở NLMT")
            c.drawCentredString(bx, sy0 + 80, "• Đèn sân thượng")
            c.setFont(f_bld, 6.0)
            c.drawCentredString(bx, sy0 + 44, "Ptt = 1.6 kW")

    # Bottom-Right Panel: Electrical Load Calculation Table (`P_đặt, K_đt, P_tt, I_tt`) at x=455..915, y=56..398
    lx0, ly_top = 455.0, 380.0
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(lx0, ly_top, 460.0, 22.0, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 7.8)
    c.drawString(lx0 + 8, ly_top + 7, "BẢNG TÍNH TOÁN PHỤ TẢI ĐIỆN & CHỌN CÁP / APTOMAT BẢO VỆ")

    ecols = [lx0, lx0 + 62, lx0 + 132, lx0 + 196, lx0 + 246, lx0 + 305, lx0 + 362, lx0 + 460]
    ehdrs = ["Tủ điện", "P_đặt (kW)", "Hệ số Kđt", "P_tt (kW)", "I_tt (A)", "Cáp nguồn", "Bảo vệ chống giật"]
    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.rect(lx0, ly_top - 18, 460.0, 18.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 6.3)
    for ci, h_t in enumerate(ehdrs):
        c.drawString(ecols[ci] + 4, ly_top - 12, h_t)

    for ri, pl in enumerate(p_loads):
        ry = ly_top - 18 - (ri + 1) * 22
        c.setFillColor(colors.HexColor("#FFFFFF" if ri % 2 == 0 else "#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.rect(lx0, ry, 460.0, 22.0, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 6.5)
        c.drawString(ecols[0] + 5, ry + 7, pl["panel_id"])
        c.setFont(f_reg, 6.5)
        c.drawRightString(ecols[2] - 8, ry + 7, f"{pl['p_installed_kw']:.2f}")
        c.drawCentredString((ecols[2] + ecols[3]) * 0.5, ry + 7, f"{pl['demand_factor_kd']:.2f}")
        c.setFont(f_bld, 6.5)
        c.drawRightString(ecols[4] - 8, ry + 7, f"{pl['p_calc_kw']:.2f}")
        c.drawRightString(ecols[5] - 8, ry + 7, f"{pl['i_calc_1p_a']:.1f}")
        c.setFont(f_reg, 6.0)
        c.drawString(ecols[5] + 4, ry + 7, pl["feeder_cable"][:14])
        c.drawString(ecols[6] + 4, ry + 7, "RCBO 30mA")

    # Total MSB Summary Row
    ry_tot = ly_top - 18 - (len(p_loads) + 1) * 22
    c.setFillColor(colors.HexColor("#FEF3C7"))
    c.rect(lx0, ry_tot, 460.0, 24.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#92400E"))
    c.setFont(f_bld, 6.8)
    c.drawString(ecols[0] + 5, ry_tot + 8, "MSB-MAIN")
    c.drawRightString(ecols[2] - 8, ry_tot + 8, f"{esch.get('total_installed_kw', 0):.2f}")
    c.drawCentredString((ecols[2] + ecols[3]) * 0.5, ry_tot + 8, f"{esch.get('simultaneity_ks', 0.72):.2f}")
    c.drawRightString(ecols[4] - 8, ry_tot + 8, f"{esch.get('total_calc_kw', 0):.2f}")
    c.drawRightString(ecols[5] - 8, ry_tot + 8, f"{esch.get('design_current_3p_a', 0):.1f} (3P)")
    c.drawString(ecols[5] + 4, ry_tot + 8, "4×25+PE16mm²")
    c.drawString(ecols[6] + 4, ry_tot + 8, "MCCB 80A + SPD")

    # Safety note under load table
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.rect(64.0, 56.0, 376.0, 74.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 7.2)
    c.drawString(72.0, 114.0, "GHI CHÚ AN TOÀN ĐIỆN NHÀ HÀNG & BẾP HƠI:")
    c.setFont(f_reg, 6.6)
    _n_steam = sum(1 for d in spec.get("elec_devices") or [] if d.get("kind") == "POWER_32A_STEAMER")
    c.drawString(72.0, 97.0, f"• {_n_steam} thiết bị bếp điện 32A đi cáp riêng Cu/XLPE 3×6+E4mm²." if _n_steam
                 else "• Thiết bị công suất lớn (từ 3 kW) đi mạch riêng từ tủ DB tầng, cáp Cu/XLPE.")
    c.drawString(72.0, 82.0, "• Toàn bộ ổ cắm tầng 1, bếp & WC bắt buộc qua RCBO chống giật 30mA.")
    c.drawString(72.0, 67.0, "• Hệ thống tiếp địa an toàn TN-S đóng cọc đồng D16 L=2.4m (R_đất <= 4 Ohm).")

    c.setFillColor(colors.HexColor("#334155"))
    c.setFont(f_reg, 6.5)
    c.drawString(lx0 + 4, 66.0, f"• Nguồn cấp: {esch.get('supply_system', '3P 380/220V - 50Hz')}")
    c.showPage()

    # ==================== ENLARGED DISCIPLINE PLANS (large footprints) ====================
    # The summary sheets keep schedules/diagrams; when their plans drop below 1:200 (towers, large villas),
    # each key plan is repeated alone on its own sheet at a true standard scale, as an issued set would.
    pw = c._pagesize[0]
    tb_x = pw - 253
    sc_big, den_big = snap_scale(min((tb_x - 20.0 - 80.0 - 130.0) / max(W, 1.0), 600.0 / max(D, 1.0)), 0.034)
    enlarged = []
    if den_kc > 200:
        enlarged += [("KC-02", "MẶT BẰNG MÓNG - CỘT TẦNG 1\n(PHÓNG TO)", lambda ox, oy, sc: _kc_foundation_plan(ox, oy, sc)),
                     ("KC-03", "MẶT BẰNG DẦM - SÀN TẦNG ĐIỂN HÌNH\n(PHÓNG TO)", lambda ox, oy, sc: _kc_typical_plan(ox, oy, sc))]
    if den_me > 200:
        typ_st = storeys[1] if len(storeys) >= 2 else storeys[0]
        enlarged += [("ME-04", f"MẶT BẰNG CẤP THOÁT NƯỚC {storeys[0]['id']}\n(PHÓNG TO)", lambda ox, oy, sc: _me_plumb_plan(storeys[0], ox, oy, sc, f"MB NƯỚC {storeys[0]['id']}")),
                     ("ME-05", f"MẶT BẰNG CẤP THOÁT NƯỚC {typ_st['id']} (ĐIỂN HÌNH)\n(PHÓNG TO)", lambda ox, oy, sc: _me_plumb_plan(typ_st, ox, oy, sc, f"MB NƯỚC {typ_st['id']}")),
                     ("ME-06", f"MẶT BẰNG CHIẾU SÁNG & ĐHKK {typ_st['id']}\n(PHÓNG TO)", lambda ox, oy, sc: _me_light_plan(typ_st, ox, oy, sc)),
                     ("ME-07", f"MẶT BẰNG Ổ CẮM - ĐỘNG LỰC {storeys[0]['id']}\n(PHÓNG TO)", lambda ox, oy, sc: _me_power_plan(storeys[0], ox, oy, sc, f"ĐỘNG LỰC — {storeys[0]['id']}"))]
    for code_e, title_e, draw_e in enlarged:
        draw_title_block_fn(code_e, title_e, scale_label(den_big))
        _rec(sc_big)
        ox_e = 80.0 + max(0.0, ((tb_x - 20.0 - 80.0) - (W * sc_big + 130.0)) / 2.0)
        draw_e(ox_e, 150.0, sc_big)
        draw_scale_bar(c, ox_e, 92.0, den_big, f_reg, max_len_pt=120.0)
        c.showPage()


def generate_mep_and_struct_dxfs(spec: dict, out_dir: str, init_doc_fn) -> list:
    """Export 3 engineering 1:1 millimeter AutoCAD `R2010` `.dxf` files (`S01`, `M01`, `E01`)."""
    site = spec["site"]
    W, D = float(site["width_mm"]), float(site["depth_mm"])
    storeys = [s for s in (spec.get("storeys") or []) if not s.get("is_roof")]
    grids = spec.get("grids") or {}

    def _add_base_grid_and_walls(msp, sid: str, ox: float, title: str):
        msp.add_lwpolyline([(ox, 0), (ox + W, 0), (ox + W, D), (ox, D), (ox, 0)], dxfattribs={"layer": "A-SITE"})
        msp.add_text(title, dxfattribs={"layer": "A-TITL", "height": 240}).set_placement((ox + 150, -900))
        for gx in grids.get("x_axes") or []:
            x = ox + gx["coord_mm"]
            msp.add_line((x, -400), (x, D + 400), dxfattribs={"layer": "A-GRID"})
        for gy in grids.get("y_axes") or []:
            y = gy["coord_mm"]
            msp.add_line((ox - 400, y), (ox + W + 400, y), dxfattribs={"layer": "A-GRID"})
        for w in spec.get("walls") or []:
            if w["storey_id"] == sid:
                msp.add_line((ox + w["start_mm"][0], w["start_mm"][1]), (ox + w["end_mm"][0], w["end_mm"][1]), dxfattribs={"layer": "A-WALL-CUT"})

    # 1. S01_Ket_Cau_Mong_Cot_Dam.dxf
    doc_s = init_doc_fn()
    msp_s = doc_s.modelspace()
    for idx, st in enumerate(storeys):
        sid = st["id"]
        ox = idx * (W + 3500.0)
        _add_base_grid_and_walls(msp_s, sid, ox, f"KET CAU TANG {sid}")
        if idx == 0:
            for ftg in spec.get("footings") or []:
                fx, fy, fw, fd = ftg["rect_mm"]
                msp_s.add_lwpolyline([(ox + fx, fy), (ox + fx + fw, fy), (ox + fx + fw, fy + fd), (ox + fx, fy + fd)], close=True, dxfattribs={"layer": "S-FOOT"})
        for col in spec.get("columns") or []:
            if col["storey_id"] == sid:
                cx, cy = col["center_mm"]
                cw, cd = col["size_mm"]
                msp_s.add_lwpolyline([(ox + cx - cw / 2, cy - cd / 2), (ox + cx + cw / 2, cy - cd / 2), (ox + cx + cw / 2, cy + cd / 2), (ox + cx - cw / 2, cy + cd / 2)], close=True, dxfattribs={"layer": "A-COLS"})
        for bm in spec.get("beams") or []:
            if bm["storey_id"] == sid:
                msp_s.add_line((ox + bm["start_mm"][0], bm["start_mm"][1]), (ox + bm["end_mm"][0], bm["end_mm"][1]), dxfattribs={"layer": "S-BEAM"})
    s01_path = os.path.join(out_dir, "S01_Ket_Cau_Mong_Cot_Dam.dxf")
    doc_s.saveas(s01_path)

    # 2. M01_Cap_Thoat_Nuoc_Cac_Tang.dxf
    doc_m = init_doc_fn()
    msp_m = doc_m.modelspace()
    for idx, st in enumerate(storeys):
        sid = st["id"]
        ox = idx * (W + 3500.0)
        _add_base_grid_and_walls(msp_m, sid, ox, f"CAP THOAT NUOC {sid}")
        for run in spec.get("mep_runs") or []:
            if run["storey_id"] != sid:
                continue
            lyr = "P-CWTR" if ("CW" in str(run.get("system", "")) or "WATER" in str(run.get("system", ""))) else "P-SANR"
            msp_m.add_line((ox + run["start_mm"][0], run["start_mm"][1]), (ox + run["end_mm"][0], run["end_mm"][1]), dxfattribs={"layer": lyr})
    m01_path = os.path.join(out_dir, "M01_Cap_Thoat_Nuoc_Cac_Tang.dxf")
    doc_m.saveas(m01_path)

    # 3. E01_Dien_Chieu_Sang_Dong_Luc_Tu_Dien.dxf
    doc_e = init_doc_fn()
    msp_e = doc_e.modelspace()
    for idx, st in enumerate(storeys):
        sid = st["id"]
        ox = idx * (W + 3500.0)
        _add_base_grid_and_walls(msp_e, sid, ox, f"HE THONG DIEN & DHKK {sid}")
        for pnl in spec.get("elec_panels") or []:
            if pnl["storey_id"] == sid:
                px, py, _ = pnl["pos_mm"]
                msp_e.add_lwpolyline([(ox + px - 200, py - 120), (ox + px + 200, py - 120), (ox + px + 200, py + 120), (ox + px - 200, py + 120)], close=True, dxfattribs={"layer": "E-PNLS"})
                msp_e.add_text(pnl["id"], dxfattribs={"layer": "E-PNLS", "height": 140}).set_placement((ox + px + 220, py))
        for dv in spec.get("elec_devices") or []:
            if dv["storey_id"] == sid:
                dx, dy, _ = dv["pos_mm"]
                lyr = "E-LITE" if dv["kind"] in ("LED_DOWNLIGHT", "SWITCH", "EXHAUST_FAN") else "E-POWR"
                msp_e.add_circle((ox + dx, dy), 110, dxfattribs={"layer": lyr})
        for er in spec.get("elec_runs") or []:
            if er["storey_id"] == sid:
                lyr = "E-LITE" if er["circuit_type"] == "LIGHT" else "E-POWR"
                msp_e.add_line((ox + er["start_mm"][0], er["start_mm"][1]), (ox + er["end_mm"][0], er["end_mm"][1]), dxfattribs={"layer": lyr})
    e01_path = os.path.join(out_dir, "E01_Dien_Chieu_Sang_Dong_Luc_Tu_Dien.dxf")
    doc_e.saveas(e01_path)

    return [s01_path, m01_path, e01_path]
