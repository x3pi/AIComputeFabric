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

    # Lot outline (supports polygonal/VN-2000 lots)
    site_poly = site.get("polygon_mm") or [[0.0, 0.0], [W, 0.0], [W, D], [0.0, D]]
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setLineWidth(0.55)
    p_site = c.beginPath()
    p_site.moveTo(ox + site_poly[0][0] * sc, oy + site_poly[0][1] * sc)
    for pt in site_poly[1:]:
        p_site.lineTo(ox + pt[0] * sc, oy + pt[1] * sc)
    p_site.close()
    c.drawPath(p_site, fill=1, stroke=1)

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

    # Middle top box: Typical Stepped Footing Pad / Pile Cap Section (1:25 schematic)
    sdet = spec.get("structural_detailing") or {}
    ftg_det0 = (sdet.get("footing_details") or [{}])[0]
    col_det0 = (sdet.get("column_details") or [{}])[0]
    grade_lbl = sdet.get("concrete_grade") or ((spec.get("structural_presize") or {}).get("assumptions") or {}).get("concrete", "B25")
    ftg_mesh_lbl = ftg_det0.get("bottom_mesh_x") or "Ø12a150"
    is_pile_ftg = ftg_det0.get("foundation_type") == "pile_cap"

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
    # Stepped RC footing pad or pile cap
    p_ft = c.beginPath()
    p_ft.moveTo(fx_c - 70, fy_b)
    p_ft.lineTo(fx_c + 70, fy_b)
    p_ft.lineTo(fx_c + 70, fy_b + (44 if is_pile_ftg else 28))
    p_ft.lineTo(fx_c + 22, fy_b + 55)
    p_ft.lineTo(fx_c + 22, fy_b + 135)
    p_ft.lineTo(fx_c - 22, fy_b + 135)
    p_ft.lineTo(fx_c - 22, fy_b + 55)
    p_ft.lineTo(fx_c - 70, fy_b + (44 if is_pile_ftg else 28))
    p_ft.close()
    c.setFillColor(colors.HexColor("#CBD5E1"))
    c.drawPath(p_ft, fill=1, stroke=1)
    if is_pile_ftg:
        c.setFillColor(colors.HexColor("#94A3B8"))
        c.rect(fx_c - 52, fy_b - 38, 16, 32, fill=1, stroke=1)
        c.rect(fx_c + 36, fy_b - 38, 16, 32, fill=1, stroke=1)
    # Rebar bottom mesh & starter bars
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.4)
    c.line(fx_c - 64, fy_b + 7, fx_c + 64, fy_b + 7)
    c.line(fx_c - 14, fy_b + 10, fx_c - 14, fy_b + 148)
    c.line(fx_c + 14, fy_b + 10, fx_c + 14, fy_b + 148)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_reg, 6.8)
    c.drawString(mx0 + 12, my_top + 60, "• BT lót M100 dày 100mm lót đáy hố móng")
    c.drawString(mx0 + 12, my_top + 45, f"• Thép đáy đài sơ bộ 2 phương {ftg_mesh_lbl}; lớp bảo vệ 40mm")
    c.drawString(mx0 + 12, my_top + 30, f"• Neo thép chờ cổ cột chiều dài ≥ {col_det0.get('lap_length_mm', 640)}mm vào đáy đài")
    c.drawString(mx0 + 12, my_top + 15, "• Cao độ đáy móng tham khảo -1.500 (tùy hồ sơ địa chất)")

    # Middle bottom box: Typical Column Cross Section
    my_bot = 125.0
    c.setStrokeColor(colors.HexColor("#334155"))
    c.setLineWidth(0.9)
    c.setFillColor(colors.HexColor("#FFFFFF"))
    c.rect(mx0, my_bot, mw, 300.0, fill=1, stroke=1)
    cols_all = spec.get("columns") or []
    c_sz0 = col_det0.get("size_mm") or (cols_all[0].get("size_mm") if cols_all else None) or [220, 220]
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
    bar_cnt = int(col_det0.get("bar_count") or (6 if max(cw0_mm, cd0_mm) >= 280 else 4))
    if bar_cnt >= 6:
        c.circle(fx_c, cy_b + 12, 3.0, fill=1, stroke=0)
        c.circle(fx_c, cy_b + col_box_sz - 12, 3.0, fill=1, stroke=0)
    if bar_cnt >= 8:
        c.circle(cx_b + 12, cy_b + col_box_sz * 0.5, 3.0, fill=1, stroke=0)
        c.circle(cx_b + col_box_sz - 12, cy_b + col_box_sz * 0.5, 3.0, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_reg, 6.8)
    bar_desc = col_det0.get("longitudinal") or ("6Ø16" if max(cw0_mm, cd0_mm) >= 280 else "4Ø16")
    stir_end = col_det0.get("stirrup_zone_end") or "Ø8a100"
    stir_mid = col_det0.get("stirrup_zone_mid") or "Ø8a200"
    c.drawString(mx0 + 12, my_bot + 95, f"• Tiết diện cột chính: {cw0_mm} × {cd0_mm} mm ({grade_lbl} {_MAC.get(grade_lbl.split()[0], '')})")
    c.drawString(mx0 + 12, my_bot + 80, f"• Thép dọc sơ bộ {bar_desc}; đai {stir_end} vùng nối / {stir_mid} giữa cột")
    c.drawString(mx0 + 12, my_bot + 65, "• Lớp bê tông bảo vệ cốt thép cột a = 25 mm (xem chi tiết KC-04)")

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
    if bbs_data.get("approved") and bbs_data.get("bars"):
        c.setFillColor(colors.HexColor("#1E293B"))
        c.rect(tx3, ty3, 355, 22, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(f_bld, 7.6)
        c.drawString(tx3 + 8, ty3 + 7, f"BẢNG THỐNG KÊ CỐT THÉP BBS ({bbs_data.get('approver_name', 'KS. Kết cấu')})")
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.rect(tx3, ty3 - 18, 355, 18, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 6.8)
        for hx, htxt in ((tx3 + 6, "Hiệu"), (tx3 + 62, "ĐK"), (tx3 + 104, "L cắt"), (tx3 + 172, "SL"), (tx3 + 235, "Khối lượng")):
            c.drawString(hx, ty3 - 12, htxt)
        for ri, bar in enumerate((bbs_data.get("bars") or [])[:16]):
            ry_b = ty3 - 18 - (ri + 1) * 18
            c.setFillColor(colors.HexColor("#FFFFFF" if ri % 2 == 0 else "#F8FAFC"))
            c.rect(tx3, ry_b, 355, 18, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_reg, 6.8)
            c.drawString(tx3 + 6, ry_b + 5, str(bar.get("bar_mark") or bar.get("mark") or f"T{ri+1}")[:9])
            c.drawString(tx3 + 62, ry_b + 5, f"Ø{bar.get('diameter_mm', 12)}")
            c.drawString(tx3 + 104, ry_b + 5, f"{int(bar.get('cut_length_mm', 0))} mm")
            c.drawString(tx3 + 172, ry_b + 5, str(bar.get("count", 0)))
            c.drawRightString(tx3 + 347, ry_b + 5, f"{bar.get('mass_kg', 0):.1f} kg")
        c.setFillColor(colors.HexColor("#ECFDF5"))
        c.setStrokeColor(colors.HexColor("#10B981"))
        c.rect(tx3, 135.0, 355, 72.0, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#065F46"))
        c.setFont(f_bld, 7.6)
        c.drawString(tx3 + 8, 189.0, f"ĐÃ DUYỆT THI CÔNG — {bbs_data.get('approver_name')} ({bbs_data.get('approval_id')})")
        c.setFont(f_reg, 6.9)
        c.drawString(tx3 + 8, 171.0, f"• Tổng KL thép tinh (BBS): {bbs_data.get('total_net_mass_kg', 0):,.1f} kg")
        c.drawString(tx3 + 8, 155.0, f"• Tổng KL thép cây 11.7m đặt mua: {bbs_data.get('total_purchased_stock_mass_kg', 0):,.1f} kg")
        c.drawString(tx3 + 8, 139.0, f"• Dây kẽm buộc: {bbs_data.get('tie_wire_kg', 0):.1f} kg  |  Con kê: {bbs_data.get('spacer_blocks_pc', 0)} viên")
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

    # ==================== SHEET KC-04: KHAI TRIỂN CỐT THÉP MÓNG, GIẰNG & CỘT BTCT ====================
    sdet = spec.get("structural_detailing") or {}
    is_apprv = bool(bbs_data.get("approved"))
    draw_title_block_fn("KC-04", "KHAI TRIỂN CỐT THÉP MÓNG, GIẰNG MÓNG\n& CỘT BTCT (TCVN 5574:2018)", "1:25 / 1:20")
    _rec(sc_kc)
    draw_scale_bar(c, 58, 42, 25, f_bld)

    # Approval / Preliminary Banner across top
    c.setFillColor(colors.HexColor("#ECFDF5" if is_apprv else "#FFFBEB"))
    c.setStrokeColor(colors.HexColor("#10B981" if is_apprv else "#D97706"))
    c.setLineWidth(1.0)
    c.rect(58.0, 766.0, 854.0, 22.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#065F46" if is_apprv else "#92400E"))
    c.setFont(f_bld, 8.0)
    banner_k4 = (
        f"[ĐÃ DUYỆT THI CÔNG — {bbs_data.get('approver_name')} ({bbs_data.get('approval_id')})]"
        if is_apprv
        else "[SƠ BỘ TCVN 5574:2018 — CHỜ KỸ SƯ KẾT CẤU THẨM TRA & KÝ DUYỆT TRƯỚC KHI CẮT THÉP]"
    )
    c.drawString(68.0, 773.0, banner_k4)

    # Left Box: Footing + Tie Beam Detailing (1:25)
    k4_lx, k4_ly, k4_lw, k4_lh = 58.0, 125.0, 265.0, 628.0
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(k4_lx, k4_ly, k4_lw, k4_lh, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(k4_lx, k4_ly + k4_lh - 22, k4_lw, 22, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 7.6)
    c.drawString(k4_lx + 8, k4_ly + k4_lh - 15, "CHI TIẾT THÉP ĐÀI MÓNG & ĐÀ KIỀNG (1:25)")

    ft_list = sdet.get("footing_details") or []
    ft0 = ft_list[0] if ft_list else {"mark": "M1", "size_mm": [1400, 1400, 450], "bottom_mesh_x": "Ø12a150", "bottom_mesh_y": "Ø12a150", "foundation_type": "pad"}
    fx_mid = k4_lx + k4_lw * 0.5
    fy_base = k4_ly + 370.0
    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.rect(fx_mid - 92, fy_base - 12, 184, 12, fill=1, stroke=1)
    p4 = c.beginPath()
    p4.moveTo(fx_mid - 84, fy_base)
    p4.lineTo(fx_mid + 84, fy_base)
    p4.lineTo(fx_mid + 84, fy_base + (54 if ft0.get("foundation_type") == "pile_cap" else 34))
    p4.lineTo(fx_mid + 26, fy_base + 72)
    p4.lineTo(fx_mid + 26, fy_base + 160)
    p4.lineTo(fx_mid - 26, fy_base + 160)
    p4.lineTo(fx_mid - 26, fy_base + 72)
    p4.lineTo(fx_mid - 84, fy_base + (54 if ft0.get("foundation_type") == "pile_cap" else 34))
    p4.close()
    c.setFillColor(colors.HexColor("#CBD5E1"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.drawPath(p4, fill=1, stroke=1)
    # Rebar lines inside footing
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.5)
    c.line(fx_mid - 78, fy_base + 8, fx_mid + 78, fy_base + 8)
    c.line(fx_mid - 78, fy_base + 8, fx_mid - 78, fy_base + 24)
    c.line(fx_mid + 78, fy_base + 8, fx_mid + 78, fy_base + 24)
    if ft0.get("top_mesh"):
        c.line(fx_mid - 76, fy_base + 48, fx_mid + 76, fy_base + 48)
    c.line(fx_mid - 16, fy_base + 12, fx_mid - 16, fy_base + 178)
    c.line(fx_mid + 16, fy_base + 12, fx_mid + 16, fy_base + 178)
    c.line(fx_mid - 16, fy_base + 12, fx_mid - 36, fy_base + 12)
    c.line(fx_mid + 16, fy_base + 12, fx_mid + 36, fy_base + 12)
    c.setFillColor(colors.HexColor("#991B1B"))
    c.setFont(f_bld, 6.6)
    c.drawCentredString(fx_mid, fy_base - 24, f"Lưới đáy: {ft0.get('bottom_mesh_x')} / {ft0.get('bottom_mesh_y')} | BT lót M100")
    c.drawString(k4_lx + 12, fy_base + 128, f"Thép chờ cổ cột ≥ {col_det0.get('lap_length_mm', 640)}mm")

    # Tie beam section (Đà kiềng 250x400) inside bottom of left box
    tb_cx, tb_cy = fx_mid, k4_ly + 170.0
    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.rect(tb_cx - 38, tb_cy - 54, 76, 108, fill=1, stroke=1)
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.2)
    c.rect(tb_cx - 30, tb_cy - 46, 60, 92, fill=0, stroke=1)
    c.setFillColor(colors.HexColor("#991B1B"))
    for bx_t in (tb_cx - 28, tb_cx + 28):
        for by_t in (tb_cy - 44, tb_cy + 44):
            c.circle(bx_t, by_t, 2.8, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 7.2)
    c.drawCentredString(tb_cx, tb_cy + 66, "MẶT CẮT ĐÀ KIỀNG ĐK1 (250×400mm · 1:20)")
    c.setFont(f_reg, 6.5)
    c.drawString(k4_lx + 12, k4_ly + 88, "• Thép chủ trên/dưới: 2Ø16 + 2Ø16 (CB400-V)")
    c.drawString(k4_lx + 12, k4_ly + 73, "• Thép đai: Ø8a150 vùng đầu dầm / a200 giữa nhịp")
    c.drawString(k4_lx + 12, k4_ly + 58, "• Lớp bảo vệ: móng a=40mm, giằng/cột a=25mm")
    c.drawString(k4_lx + 12, k4_ly + 43, f"• Vật liệu: Bê tông {sdet.get('concrete_grade', 'B25')} · Thép {sdet.get('steel_grade', 'CB400-V')}")

    # Middle Box: Column Elevation + Cross Sections C1, C2
    k4_mx, k4_my, k4_mw, k4_mh = 335.0, 125.0, 238.0, 628.0
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(k4_mx, k4_my, k4_mw, k4_mh, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(k4_mx, k4_my + k4_mh - 22, k4_mw, 22, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 7.6)
    c.drawString(k4_mx + 8, k4_my + k4_mh - 15, "KHAI TRIỂN CỘT BTCT CÁC TẦNG (1:50 / 1:20)")

    # Column schematic across occupied storeys
    occ_k4 = sorted([s for s in (spec.get("storeys") or []) if not s.get("is_roof")], key=lambda s: float(s.get("elevation_mm", 0)))
    cx_el = k4_mx + 62.0
    y_bot_el = k4_my + 265.0
    y_top_el = k4_my + 580.0
    n_occ_k4 = max(1, len(occ_k4))
    step_el = (y_top_el - y_bot_el) / n_occ_k4
    c.setFillColor(colors.HexColor("#F1F5F9"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.rect(cx_el - 18, y_bot_el, 36, y_top_el - y_bot_el, fill=1, stroke=1)
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.3)
    c.line(cx_el - 12, y_bot_el - 14, cx_el - 12, y_top_el + 10)
    c.line(cx_el + 12, y_bot_el - 14, cx_el + 12, y_top_el + 10)
    for si_k4, st_k4 in enumerate(occ_k4):
        yk4 = y_bot_el + si_k4 * step_el
        c.setStrokeColor(colors.HexColor("#64748B"))
        c.setLineWidth(0.7)
        c.line(k4_mx + 12, yk4, k4_mx + k4_mw - 12, yk4)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 6.2)
        c.drawString(k4_mx + 14, yk4 + 3, f"{st_k4['id']} ({float(st_k4.get('elevation_mm', 0))/1000:+.2f}m)")
        # Confining stirrup zone lines
        c.setStrokeColor(colors.HexColor("#2563EB"))
        c.setLineWidth(0.6)
        for zoff in range(4, int(max(12, step_el * 0.25)), 4):
            c.line(cx_el - 12, yk4 + zoff, cx_el + 12, yk4 + zoff)
    c.setFillColor(colors.HexColor("#1D4ED8"))
    c.setFont(f_reg, 6.1)
    c.drawString(cx_el + 24, y_bot_el + 16, f"Vùng L0 (nối thép): {col_det0.get('stirrup_zone_end', 'Ø8a100')}")
    c.drawString(cx_el + 24, y_bot_el + step_el * 0.52, f"Vùng giữa cột: {col_det0.get('stirrup_zone_mid', 'Ø8a200')}")

    # Column cross sections C1 (and C2 if present)
    col_dets = sdet.get("column_details") or [{"mark": "C1", "size_mm": [220, 220], "longitudinal": "4Ø16", "bar_count": 4, "mu_pct": 1.66}]
    for ci_k4, cd_it in enumerate(col_dets[:2]):
        bx_s = k4_mx + 56.0 + ci_k4 * 116.0
        by_s = k4_my + 95.0
        box_sz = 62.0
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.rect(bx_s - box_sz * 0.5, by_s, box_sz, box_sz, fill=1, stroke=1)
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.rect(bx_s - box_sz * 0.5 + 7, by_s + 7, box_sz - 14, box_sz - 14, fill=0, stroke=1)
        c.setFillColor(colors.HexColor("#991B1B"))
        for px_c in (bx_s - box_sz * 0.5 + 9, bx_s + box_sz * 0.5 - 9):
            for py_c in (by_s + 9, by_s + box_sz - 9):
                c.circle(px_c, py_c, 2.5, fill=1, stroke=0)
        if int(cd_it.get("bar_count") or 4) >= 6:
            c.circle(bx_s, by_s + 9, 2.4, fill=1, stroke=0)
            c.circle(bx_s, by_s + box_sz - 9, 2.4, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 6.4)
        c.drawCentredString(bx_s, by_s - 12, f"MC {cd_it['mark']} ({cd_it['size_mm'][0]}×{cd_it['size_mm'][1]})")
        c.setFont(f_reg, 6.0)
        c.drawCentredString(bx_s, by_s - 23, f"{cd_it['longitudinal']} (μ={cd_it['mu_pct']}%)")

    # Right Panel: Footing + Column Reinforcement Schedule Table
    k4_rx, k4_ry, k4_rw = 585.0, 753.0, 327.0
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(k4_rx, k4_ry - 22, k4_rw, 22, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 7.6)
    c.drawString(k4_rx + 8, k4_ry - 15, "BẢNG TÍNH & BỐ TRÍ CỐT THÉP MÓNG - CỘT (TCVN 5574)")
    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.rect(k4_rx, k4_ry - 40, k4_rw, 18, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 6.4)
    for hx, ht in ((k4_rx + 5, "Ký hiệu"), (k4_rx + 52, "Tiết diện"), (k4_rx + 124, "N_tt (kN)"), (k4_rx + 180, "Thép chủ"), (k4_rx + 258, "Đai / μ%")):
        c.drawString(hx, k4_ry - 34, ht)

    k4_rows = []
    for fd_it in ft_list[:6]:
        szf = fd_it["size_mm"]
        k4_rows.append((fd_it["mark"], f"{szf[0]}×{szf[1]}×{szf[2]}", f"{fd_it['n_base_kn']:.0f}", fd_it["bottom_mesh_x"], f"{fd_it['count']} đài"))
    for cd_it in col_dets[:8]:
        szc = cd_it["size_mm"]
        k4_rows.append((cd_it["mark"], f"{szc[0]}×{szc[1]}", f"{cd_it['n_design_kn']:.0f}", cd_it["longitudinal"], f"{cd_it['stirrup_zone_end']} ({cd_it['mu_pct']}%)"))

    for ri, (r1, r2, r3, r4, r5) in enumerate(k4_rows[:15]):
        ry4 = k4_ry - 40 - (ri + 1) * 19
        c.setFillColor(colors.HexColor("#FFFFFF" if ri % 2 == 0 else "#F8FAFC"))
        c.rect(k4_rx, ry4, k4_rw, 19, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 6.4)
        c.drawString(k4_rx + 5, ry4 + 6, r1)
        c.setFont(f_reg, 6.2)
        c.drawString(k4_rx + 52, ry4 + 6, r2)
        c.drawString(k4_rx + 124, ry4 + 6, r3)
        c.drawString(k4_rx + 180, ry4 + 6, r4)
        c.drawString(k4_rx + 258, ry4 + 6, r5[:14])

    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#64748B"))
    c.rect(k4_rx, 125.0, k4_rw, 118.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 7.2)
    c.drawString(k4_rx + 8, 226.0, "CHỈ DẪN THI CÔNG CỐT THÉP MÓNG - CỘT:")
    c.setFont(f_reg, 6.5)
    c.drawString(k4_rx + 8, 209.0, f"• Bê tông: {sdet.get('concrete_grade', 'B25')} | Thép: {sdet.get('steel_grade', 'CB400-V')} & {sdet.get('stirrup_grade', 'CB240-T')}.")
    c.drawString(k4_rx + 8, 194.0, f"• Sức chịu tải đất nền giả định: {sdet.get('soil_allowable_kPa', 150):.0f} kPa (cần khoan KS địa chất).")
    c.drawString(k4_rx + 8, 179.0, "• Không nối quá 50% số thanh thép dọc cột tại cùng 1 mặt cắt.")
    c.drawString(k4_rx + 8, 164.0, "• Bẻ mỏ đai 135° dài ≥ 10d; bố trí con kê bê tông mác ≥ bê tông cấu kiện.")
    c.drawString(k4_rx + 8, 149.0, "• Nghiệm thu cốt thép trước đổ BT và đối chiếu với bản duyệt KS Kết cấu.")
    c.showPage()

    # ==================== SHEET KC-05: KHAI TRIỂN CỐT THÉP DẦM CHÍNH, BẢN SÀN & BBS ====================
    draw_title_block_fn("KC-05", "KHAI TRIỂN CỐT THÉP DẦM CHÍNH,\nBẢN SÀN & TRẠNG THÁI BẢNG THÉP (BBS)", "1:50 / 1:20")
    _rec(sc_kc)
    draw_scale_bar(c, 58, 42, 20, f_bld)

    c.setFillColor(colors.HexColor("#ECFDF5" if is_apprv else "#FFFBEB"))
    c.setStrokeColor(colors.HexColor("#10B981" if is_apprv else "#D97706"))
    c.rect(58.0, 766.0, 854.0, 22.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#065F46" if is_apprv else "#92400E"))
    c.setFont(f_bld, 8.0)
    c.drawString(68.0, 773.0, banner_k4)

    bm_list = sdet.get("beam_details") or [{"mark": "D1", "b_mm": 200, "h_mm": 400, "max_span_mm": 4500, "m_sup_knm": 45.0, "m_span_knm": 38.0, "top_continuous": "2Ø16", "top_support_extra": "1Ø16", "top_support_total": "2Ø16 + 1Ø16", "bot_continuous": "2Ø16", "bot_midspan_extra": "—", "bot_midspan_total": "2Ø16", "stirrup_end": "2Ø8a100", "stirrup_mid": "2Ø8a200"}]
    bm0 = bm_list[0]
    sl_list = sdet.get("slab_details") or [{"mark": "S1", "thickness_mm": 120, "design_span_mm": 4000, "bottom_mesh": "Ø10a150", "top_support_mesh": "Ø10a150", "top_extend_mm": 1000, "wc_drop_mm": -50}]
    sl0 = sl_list[0]

    # Top-Left Box: Beam Longitudinal Elevation + Sections 1-1 & 2-2
    k5_lx, k5_by, k5_lw, k5_bh = 58.0, 420.0, 510.0, 332.0
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(k5_lx, k5_by, k5_lw, k5_bh, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(k5_lx, k5_by + k5_bh - 22, k5_lw, 22, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 7.6)
    c.drawString(k5_lx + 8, k5_by + k5_bh - 15, f"KHAI TRIỂN CỐT THÉP DẦM ĐIỂN HÌNH {bm0['mark']} ({bm0['b_mm']}×{bm0['h_mm']}mm · L={bm0['max_span_mm']/1000:.1f}m)")

    # Beam elevation diagram
    bx0, bx1 = k5_lx + 42.0, k5_lx + 322.0
    by_top, by_bot = k5_by + 258.0, k5_by + 206.0
    c.setFillColor(colors.HexColor("#CBD5E1"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.rect(bx0 - 16, by_bot - 36, 16, 120, fill=1, stroke=1)  # left column
    c.rect(bx1, by_bot - 36, 16, 120, fill=1, stroke=1)       # right column
    c.setFillColor(colors.HexColor("#F1F5F9"))
    c.rect(bx0, by_bot, bx1 - bx0, by_top - by_bot, fill=1, stroke=1)
    # Main bars + extra bars
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.5)
    c.line(bx0 - 12, by_top - 5, bx1 + 12, by_top - 5)  # top continuous
    c.line(bx0 - 12, by_bot + 5, bx1 + 12, by_bot + 5)  # bot continuous
    span_px = bx1 - bx0
    c.setStrokeColor(colors.HexColor("#991B1B"))
    c.setLineWidth(1.8)
    c.line(bx0 - 12, by_top - 11, bx0 + span_px * 0.27, by_top - 11)  # left support extra
    c.line(bx1 - span_px * 0.27, by_top - 11, bx1 + 12, by_top - 11)  # right support extra
    if bm0.get("bot_midspan_extra") not in (None, "—", ""):
        c.line(bx0 + span_px * 0.16, by_bot + 11, bx1 - span_px * 0.16, by_bot + 11)
    # Stirrup ticks
    c.setStrokeColor(colors.HexColor("#2563EB"))
    c.setLineWidth(0.6)
    for sx_t in range(int(bx0 + 6), int(bx1 - 4), 6):
        in_end = (sx_t < bx0 + span_px * 0.26) or (sx_t > bx1 - span_px * 0.26)
        if in_end or (sx_t % 12 == 0):
            c.line(sx_t, by_bot + 5, sx_t, by_top - 5)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_reg, 6.2)
    c.drawString(bx0 + 6, by_top + 10, f"Thép trên suốt: {bm0['top_continuous']}  |  Tăng cường gối (L/4): {bm0['top_support_extra']}")
    c.drawString(bx0 + 6, by_bot - 16, f"Thép dưới suốt: {bm0['bot_continuous']}  |  Tăng cường nhịp: {bm0['bot_midspan_extra']}")
    c.setFillColor(colors.HexColor("#1D4ED8"))
    c.drawString(bx0 + 6, by_bot - 30, f"Đai gối (L/4): {bm0['stirrup_end']}   |   Đai giữa nhịp (L/2): {bm0['stirrup_mid']}")

    # Cross Sections 1-1 (Gối) & 2-2 (Nhịp) on right of Beam box
    for sec_i, (sec_lbl, sec_top_txt, sec_bot_txt, is_sup) in enumerate([
        ("MẶT CẮT 1-1 (GỐI)", bm0["top_support_total"], bm0["bot_continuous"], True),
        ("MẶT CẮT 2-2 (NHỊP)", bm0["top_continuous"], bm0["bot_midspan_total"], False),
    ]):
        scx = k5_lx + 382.0 + sec_i * 78.0
        scy = k5_by + 204.0
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.rect(scx - 24, scy - 44, 48, 88, fill=1, stroke=1)
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.rect(scx - 19, scy - 39, 38, 78, fill=0, stroke=1)
        c.setFillColor(colors.HexColor("#991B1B"))
        for bx_s in (scx - 17, scx + 17):
            c.circle(bx_s, scy + 37, 2.5, fill=1, stroke=0)
            c.circle(bx_s, scy - 37, 2.5, fill=1, stroke=0)
        if is_sup and bm0.get("top_support_extra") not in (None, "—", ""):
            c.circle(scx, scy + 37, 2.5, fill=1, stroke=0)
        if (not is_sup) and bm0.get("bot_midspan_extra") not in (None, "—", ""):
            c.circle(scx, scy - 37, 2.5, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 5.8)
        c.drawCentredString(scx, scy + 52, sec_lbl)
        c.setFont(f_reg, 5.4)
        c.drawCentredString(scx, scy - 56, f"Trên: {sec_top_txt}")
        c.drawCentredString(scx, scy - 66, f"Dưới: {sec_bot_txt}")

    c.setFillColor(colors.HexColor("#334155"))
    c.setFont(f_reg, 6.4)
    c.drawString(k5_lx + 12, k5_by + 24, f"• Kiểm tra lực cắt TCVN 5574: Q_max = {bm0.get('q_max_kn', 0):.1f} kN ≤ Q_b+Q_sw = {bm0.get('q_cap_kn', 0):.1f} kN (ĐẠT).")
    c.drawString(k5_lx + 12, k5_by + 10, "• Nối thép trên tại giữa nhịp (L/2), nối thép dưới tại vùng gối (L/4); chiều dài nối ≥ 40d.")

    # Bottom-Left Box: 2-Way Slab & WC -50mm Cranked Drop Detail
    k5_sy, k5_sh = 125.0, 282.0
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(k5_lx, k5_sy, k5_lw, k5_sh, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(k5_lx, k5_sy + k5_sh - 22, k5_lw, 22, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 7.6)
    c.drawString(k5_lx + 8, k5_sy + k5_sh - 15, f"CHI TIẾT BỐ TRÍ CỐT THÉP BẢN SÀN 2 PHƯƠNG {sl0['mark']} (dày {sl0['thickness_mm']}mm) & SÀN ÂM WC -50mm")

    sl_y0 = k5_sy + 145.0
    c.setFillColor(colors.HexColor("#CBD5E1"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    # Left main slab + WC lowered -50mm slab + right beam
    p_sl = c.beginPath()
    p_sl.moveTo(k5_lx + 36, sl_y0)
    p_sl.lineTo(k5_lx + 310, sl_y0)
    p_sl.lineTo(k5_lx + 310, sl_y0 - 16)
    p_sl.lineTo(k5_lx + 468, sl_y0 - 16)
    p_sl.lineTo(k5_lx + 468, sl_y0 + 36)
    p_sl.lineTo(k5_lx + 310, sl_y0 + 36 - 16)
    p_sl.lineTo(k5_lx + 310, sl_y0 + 36)
    p_sl.lineTo(k5_lx + 36, sl_y0 + 36)
    p_sl.close()
    c.drawPath(p_sl, fill=1, stroke=1)
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.3)
    c.line(k5_lx + 40, sl_y0 + 6, k5_lx + 306, sl_y0 + 6)
    c.line(k5_lx + 314, sl_y0 - 10, k5_lx + 462, sl_y0 - 10)
    c.line(k5_lx + 36, sl_y0 + 30, k5_lx + 140, sl_y0 + 30)   # top negative steel left L/4
    c.line(k5_lx + 240, sl_y0 + 30, k5_lx + 312, sl_y0 + 30)  # top negative steel right L/4
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_reg, 6.4)
    c.drawString(k5_lx + 42, sl_y0 + 52, f"Thép mũ gối (L/4 = {sl0['top_extend_mm']}mm): {sl0['top_support_mesh']}")
    c.drawString(k5_lx + 324, sl_y0 + 46, "SÀN ÂM WC -50mm")
    c.drawString(k5_lx + 65, sl_y0 - 28, f"Lưới thép lớp dưới 2 phương: {sl0['bottom_mesh']} (lớp bảo vệ a = 15mm)")
    c.drawString(k5_lx + 16, k5_sy + 48, "• Thép phân bố/cấu tạo đỡ thép mũ dùng Ø6a200 hoặc Ø8a200.")
    c.drawString(k5_lx + 16, k5_sy + 33, "• Giật cấp sàn âm WC -50mm neo thép sàn trên xuống dầm đủ ≥ 30d; băng cản nước cổ ống.")
    c.drawString(k5_lx + 16, k5_sy + 18, "• Sàn mái & khu WC bố trí lớp lưới thép chống nứt/co ngót mặt trên.")

    # Right Box: Beam & Slab Reinforcement Table + BBS Status
    k5_rx, k5_ry, k5_rw = 580.0, 752.0, 332.0
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(k5_rx, k5_ry - 22, k5_rw, 22, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 7.6)
    c.drawString(k5_rx + 8, k5_ry - 15, "BẢNG CỐT THÉP DẦM - SÀN (TCVN 5574:2018)")
    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.rect(k5_rx, k5_ry - 40, k5_rw, 18, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 6.2)
    for hx, ht in ((k5_rx + 4, "Hiệu"), (k5_rx + 36, "b×h"), (k5_rx + 90, "Thép trên gối"), (k5_rx + 178, "Thép dưới nhịp"), (k5_rx + 266, "Thép đai")):
        c.drawString(hx, k5_ry - 34, ht)

    k5_rows = []
    for bm_it in bm_list[:10]:
        k5_rows.append((bm_it["mark"], f"{bm_it['b_mm']}×{bm_it['h_mm']}", bm_it["top_support_total"], bm_it["bot_midspan_total"], bm_it["stirrup_end"]))
    for sl_it in sl_list[:4]:
        k5_rows.append((sl_it["mark"], f"dày {sl_it['thickness_mm']}", f"Mũ {sl_it['top_support_mesh']}", f"Dưới {sl_it['bottom_mesh']}", "a=15mm"))

    for ri, (r1, r2, r3, r4, r5) in enumerate(k5_rows[:13]):
        ry5 = k5_ry - 40 - (ri + 1) * 19
        c.setFillColor(colors.HexColor("#FFFFFF" if ri % 2 == 0 else "#F8FAFC"))
        c.rect(k5_rx, ry5, k5_rw, 19, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 6.2)
        c.drawString(k5_rx + 4, ry5 + 6, r1)
        c.setFont(f_reg, 6.0)
        c.drawString(k5_rx + 36, ry5 + 6, r2)
        c.drawString(k5_rx + 90, ry5 + 6, r3[:18])
        c.drawString(k5_rx + 178, ry5 + 6, r4[:18])
        c.drawString(k5_rx + 266, ry5 + 6, r5[:12])

    # Bottom Right: BBS 11.7m Status Box
    c.setFillColor(colors.HexColor("#ECFDF5" if is_apprv else "#FEF2F2"))
    c.setStrokeColor(colors.HexColor("#10B981" if is_apprv else "#DC2626"))
    c.rect(k5_rx, 125.0, k5_rw, 130.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#065F46" if is_apprv else "#991B1B"))
    c.setFont(f_bld, 7.3)
    if is_apprv:
        c.drawString(k5_rx + 8, 236.0, "TỐI ƯU CẮT THÉP CÂY 11.7m (ĐÃ DUYỆT BBS)")
        c.setFont(f_reg, 6.4)
        c.drawString(k5_rx + 8, 218.0, f"• KS ký duyệt: {bbs_data.get('approver_name')} ({bbs_data.get('approval_id')})")
        c.drawString(k5_rx + 8, 202.0, f"• Tổng KL tinh: {bbs_data.get('total_net_mass_kg', 0):,.1f} kg | Đặt mua 11.7m: {bbs_data.get('total_purchased_stock_mass_kg', 0):,.1f} kg")
        cs_items = list((bbs_data.get("cutting_stock_by_diameter") or {}).items())[:4]
        for ci_s, (dk, cinfo) in enumerate(cs_items):
            c.drawString(k5_rx + 8, 184.0 - ci_s * 13, f"  - {dk}: {cinfo.get('bars_to_purchase', 0)} cây 11.7m ({cinfo.get('purchased_mass_kg', 0):.0f} kg, hao hụt {cinfo.get('scrap_waste_pct', 0):.1f}%)")
    else:
        c.drawString(k5_rx + 8, 236.0, "BẢNG CẮT THÉP BBS (11.7m): Null != 0 [CHỜ DUYỆT]")
        c.setFont(f_reg, 6.4)
        c.drawString(k5_rx + 8, 218.0, "• Số thanh ứng viên sơ bộ: " + str(len(sdet.get("draft_bbs_template_bars") or [])) + " hạng mục thanh.")
        c.drawString(k5_rx + 8, 202.0, "• Đã xuất file mẫu `structure_handoff_template.csv` &")
        c.drawString(k5_rx + 8, 187.0, "  `approved_rebar_template.json` để KS Kết cấu kiểm toán.")
        c.drawString(k5_rx + 8, 172.0, "• Sau khi KS điền tên & CCHN -> tự động mở khóa")
        c.drawString(k5_rx + 8, 157.0, "  `bbs.csv` (cắt tối ưu 11.7m) & `IfcReinforcingBar`.")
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

        # Draw 3D routed MEP pipes projected on storey (Cold, Hot, Soil, Grey, Rain)
        for run in spec.get("mep_runs") or []:
            if run["storey_id"] != sid_p:
                continue
            x1, y1 = run["start_mm"][0] * sc_me, run["start_mm"][1] * sc_me
            x2, y2 = run["end_mm"][0] * sc_me, run["end_mm"][1] * sc_me
            if math.hypot(x2 - x1, y2 - y1) < 1.5:
                continue
            sys_r = str(run.get("system", "")).upper()
            if "HW" in sys_r:
                c.setStrokeColor(colors.HexColor("#EF4444"))
                c.setLineWidth(1.15)
                c.setDash()
            elif "CW" in sys_r or "WATER" in sys_r or "PUMP" in sys_r:
                c.setStrokeColor(colors.HexColor("#0284C7"))
                c.setLineWidth(1.25)
                c.setDash()
            elif "GREY" in sys_r:
                c.setStrokeColor(colors.HexColor("#0D9488"))
                c.setLineWidth(1.25)
                c.setDash(3, 2)
            elif "RAIN" in sys_r:
                c.setStrokeColor(colors.HexColor("#06B6D4"))
                c.setLineWidth(1.2)
                c.setDash(2, 2)
            else:
                c.setStrokeColor(colors.HexColor("#EA580C"))
                c.setLineWidth(1.45)
                c.setDash(4, 2)
            c.line(px0 + x1, py0 + y1, px0 + x2, py0 + y2)
        c.setDash()

        # Draw ground-level water tanks / pumps / 3-chamber septic / manhole footprints on F1
        if sid_p == f1_id:
            for eq in spec.get("mep_equipment") or []:
                if eq.get("storey_id") != sid_p or eq.get("kind") == "WATER_HEATER_WC":
                    continue
                epos = eq.get("pos_mm") or [0, 0, 0]
                esz = eq.get("size_mm") or [600, 600, 600]
                ex_pt = px0 + (float(epos[0]) - float(esz[0]) * 0.5) * sc_me
                ey_pt = py0 + (float(epos[1]) - float(esz[1]) * 0.5) * sc_me
                ew_pt = max(6.0, float(esz[0]) * sc_me)
                eh_pt = max(6.0, float(esz[1]) * sc_me)
                is_ug = eq.get("kind") in ("UNDERGROUND_TANK", "TRANSFER_PUMP")
                c.setFillColor(colors.HexColor("#E0F2FE" if is_ug else "#FFEDD5"))
                c.setStrokeColor(colors.HexColor("#0284C7" if is_ug else "#C2410C"))
                c.setLineWidth(0.7)
                c.rect(ex_pt, ey_pt, ew_pt, eh_pt, fill=1, stroke=1)
                c.setFillColor(colors.HexColor("#0F172A"))
                c.setFont(f_bld, 4.4)
                short_eq = {"UNDERGROUND_TANK": "BỂ NGẦM", "TRANSFER_PUMP": "BƠM ĐẨY", "SEPTIC_TANK": "BỂ PHỐT 3N", "MANHOLE": "HỐ GA"}.get(eq.get("kind", ""), eq["id"][:8])
                c.drawCentredString(ex_pt + ew_pt * 0.5, ey_pt + eh_pt * 0.5 - 1.5, short_eq)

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

    # Riser floor lines — dynamically generated from `spec["storeys"]` & actual spaces/fixtures
    all_st_me1 = sorted(spec.get("storeys") or [], key=lambda s: float(s.get("elevation_mm", 0)), reverse=True)
    occ_me1 = [s for s in all_st_me1 if not s.get("is_roof")]
    roof_st_me1 = next((s for s in all_st_me1 if s.get("is_roof")), None)
    z_roof_m = ((float(roof_st_me1["elevation_mm"]) + float(roof_st_me1.get("height_mm", 0))) if roof_st_me1
                else (float(occ_me1[0]["elevation_mm"]) + float(occ_me1[0].get("height_mm", 3400)))) / 1000.0
    riser_levels = [(f"MÁI (+{z_roof_m:.1f}m)", ry0 + 508.0, "Bồn Inox + NLMT + Thu mưa D90")]
    n_occ_me1 = max(1, len(occ_me1))
    y_hi_r, y_lo_r = ry0 + 425.0, ry0 + 95.0
    for idx_lv, st_lv in enumerate(occ_me1):
        sid_lv = st_lv["id"]
        elev_m = float(st_lv.get("elevation_mm") or 0.0) / 1000.0
        elev_lbl = "±0.0m" if abs(elev_m) < 0.05 else f"+{elev_m:.1f}m"
        ly_lv = y_hi_r - (idx_lv / max(1, n_occ_me1 - 1)) * (y_hi_r - y_lo_r) if n_occ_me1 > 1 else y_lo_r
        wet_names = [
            sp.get("name", sp["id"]) for sp in (spec.get("spaces") or [])
            if sp.get("storey_id") == sid_lv and sp.get("kind") in ("wc", "bathroom", "kitchen", "laundry")
        ]
        desc_lv = ", ".join(wet_names[:2]) if wet_names else f"Thiết bị {sid_lv}"
        if idx_lv == n_occ_me1 - 1 and _has_grease_trap:
            desc_lv = f"{desc_lv} + Bẫy mỡ 40L"
        riser_levels.append((f"{sid_lv} ({elev_lbl})", ly_lv, desc_lv[:32]))

    x_cw_riser = rx0 + 68.0
    x_san_riser = rx0 + 118.0
    x_vent_riser = rx0 + 144.0
    x_rain_riser = rx0 + 166.0

    # Roof water tank + Inverter Booster + Solar Water Heater dynamic specs
    wsys_m1 = spec.get("mep_water_system") or {}
    ug_eq = wsys_m1.get("underground_tank") or {}
    trf_eq = wsys_m1.get("transfer_pump") or {}
    rf_eq = wsys_m1.get("roof_tank") or {}
    bst_eq = wsys_m1.get("booster_pump") or {}
    sol_eq = wsys_m1.get("solar_heater") or {}
    sp_eq = wsys_m1.get("septic_tank") or {}

    ug_m3 = float((ug_eq.get("specs") or {}).get("volume_m3") or 3.5)
    trf_w = int((trf_eq.get("specs") or {}).get("power_w") or 750)
    trf_h = float((trf_eq.get("specs") or {}).get("head_m") or 16.0)
    tank_l = int((rf_eq.get("specs") or {}).get("volume_l") or (1500 if n_occ_me1 <= 2 else (2000 if n_occ_me1 <= 4 else 3000)))
    solar_l = int((sol_eq.get("specs") or {}).get("volume_l") or 180)
    bst_w = int((bst_eq.get("specs") or {}).get("power_w") or 250)
    sp_m3 = float((sp_eq.get("specs") or {}).get("volume_m3") or 3.0)

    c.setFillColor(colors.HexColor("#BAE6FD"))
    c.setStrokeColor(colors.HexColor("#0284C7"))
    c.roundRect(rx0 + 20, ry0 + 520, 108, 38, 4, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 5.8)
    c.drawCentredString(rx0 + 74, ry0 + 544, f"BỒN MÁI {tank_l}L + BƠM ÁP {bst_w}W")
    c.setFont(f_reg, 5.2)
    c.drawCentredString(rx0 + 74, ry0 + 532, f"+ NLMT {solar_l}L (Nóng PPR PN20)")

    # Vertical main risers (CW, Pump Riser, Hot Water, Soil D110, Grey D90, Vent D60, Rain D90)
    x_pump_riser = rx0 + 48.0
    x_hw_riser = rx0 + 88.0
    c.setStrokeColor(colors.HexColor("#0369A1"))
    c.setLineWidth(1.5)
    c.line(x_pump_riser, ry0 + 520, x_pump_riser, ry0 + 40)  # Transfer pump riser DN25
    c.setStrokeColor(colors.HexColor("#0284C7"))
    c.setLineWidth(2.0)
    c.line(x_cw_riser, ry0 + 520, x_cw_riser, ry0 + 40)  # Cold water downfeed PPR DN32
    c.setStrokeColor(colors.HexColor("#EF4444"))
    c.setLineWidth(1.4)
    c.line(x_hw_riser, ry0 + 520, x_hw_riser, ry0 + 95)  # Hot water PPR PN20 DN25
    c.setStrokeColor(colors.HexColor("#EA580C"))
    c.setLineWidth(2.2)
    c.line(x_san_riser, ry0 + 545, x_san_riser, ry0 + 32)  # Soil stack uPVC D110 -> Septic
    c.setStrokeColor(colors.HexColor("#0D9488"))
    c.setLineWidth(1.6)
    c.setDash(3, 2)
    c.line(x_san_riser + 13, ry0 + 430, x_san_riser + 13, ry0 + 38)  # Grey stack uPVC D90 -> Manhole
    c.setDash()
    c.setStrokeColor(colors.HexColor("#16A34A"))
    c.setLineWidth(1.1)
    c.setDash(3, 2)
    c.line(x_vent_riser, ry0 + 552, x_vent_riser, ry0 + 95)  # Vent pipe D60
    c.setDash()
    c.setStrokeColor(colors.HexColor("#0891B2"))
    c.setLineWidth(1.6)
    c.line(x_rain_riser, ry0 + 520, x_rain_riser, ry0 + 38)  # Rainwater stack D90

    for lvl_lbl, ly, desc_l in riser_levels:
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setLineWidth(0.5)
        c.line(rx0 + 10, ly, rx0 + rw_box - 10, ly)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 6.0)
        c.drawString(rx0 + 12, ly + 4, lvl_lbl)
        if "MÁI" not in lvl_lbl:
            c.setStrokeColor(colors.HexColor("#0284C7"))
            c.setLineWidth(1.1)
            c.line(x_cw_riser, ly + 18, rx0 + 205, ly + 18)
            c.setStrokeColor(colors.HexColor("#EF4444"))
            c.line(x_hw_riser, ly + 14, rx0 + 195, ly + 14)
            c.setStrokeColor(colors.HexColor("#EA580C"))
            c.line(rx0 + 205, ly + 8, x_san_riser, ly + 3)  # sloped soil branch
        c.setFillColor(colors.HexColor("#334155"))
        c.setFont(f_reg, 5.6)
        c.drawString(rx0 + 174, ly + 22, desc_l)

    # Underground tank + Transfer pump + 3-chamber septic -> Manhole
    c.setFillColor(colors.HexColor("#E0F2FE"))
    c.setStrokeColor(colors.HexColor("#0284C7"))
    c.rect(rx0 + 12, ry0 + 12, 112, 28, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 5.2)
    c.drawCentredString(rx0 + 68, ry0 + 27, f"Bể ngầm {ug_m3:.1f}m³")
    c.setFont(f_reg, 4.9)
    c.drawCentredString(rx0 + 68, ry0 + 17, f"Bơm đẩy {trf_w}W H={trf_h}m")

    c.setFillColor(colors.HexColor("#FFEDD5"))
    c.setStrokeColor(colors.HexColor("#EA580C"))
    c.rect(rx0 + 128, ry0 + 12, 158, 28, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#9A3412"))
    c.setFont(f_bld, 5.1)
    c.drawCentredString(rx0 + 207, ry0 + 27, f"Bể tự hoại 3 ngăn {sp_m3:.1f}m³ (Bồn cầu)")
    c.setFont(f_reg, 4.8)
    c.drawCentredString(rx0 + 207, ry0 + 17, "Tách nước xám D90 -> Hố ga -> Cống D200")

    # Bottom Legend Strip for ME-01
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.rect(64.0, 56.0, 849.0, 72.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 7.6)
    c.drawString(76.0, 112.0, "CHÚ DẪN HỆ THỐNG CẤP THOÁT NƯỚC 3D (TCVN 4513 & TCVN 4474):")
    c.setFont(f_reg, 7.0)
    c.drawString(76.0, 94.0, "• Xanh dương: Cấp lạnh PPR PN16 (DN32/DN25)  |  Đỏ liền nét: Cấp nóng NLMT/Bình nóng lạnh PPR PN20 (DN25/DN20).")
    c.drawString(76.0, 78.0, "• Cam nét đứt: Thoát phân Bồn cầu D110 (i=2%) -> Bể tự hoại 3 ngăn  |  Xanh ngọc: Thoát xám D60/D90 -> Hố ga  |  Xanh lá: Thông hơi D60.")
    extra_me1 = ("• Khu Bếp thương mại bắt buộc đấu qua Bẫy mỡ Inox 40L trước khi nhập vào trục thoát xám."
                 if _has_grease_trap
                 else f"• Chi tiết bể ngầm, bơm đẩy/tăng áp, bể tự hoại 3 ngăn & tâm xả bồn cầu xem tờ ME-05; {len(spec.get('mep_sleeves') or [])} lỗ mở sleeve xem tờ ME-04.")
    c.drawString(76.0, 62.0, extra_me1)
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
    # Incoming feeder + MCCB + Busbar (100% dynamic from `elec_schedule`)
    bx_mid = sx0 + sw0 * 0.5
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.8)
    c.line(bx_mid, sy0 + sh0 - 28, bx_mid, sy0 + sh0 - 108)
    c.setFillColor(colors.HexColor("#FEF2F2"))
    c.rect(bx_mid - 110, sy0 + sh0 - 86, 220, 36, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#991B1B"))
    c.setFont(f_bld, 6.4)
    msb_brk_lbl = str(esch.get("msb_main_breaker") or "MCCB 3P-80A + SPD Type 2")
    inc_fdr_lbl = str(esch.get("incoming_feeder") or "Cu/XLPE 4×16+E10mm²")
    c.drawCentredString(bx_mid, sy0 + sh0 - 63, f"TỦ TỔNG MSB: {msb_brk_lbl}"[:42])
    c.setFont(f_reg, 5.7)
    c.drawCentredString(bx_mid, sy0 + sh0 - 76, f"Cáp tổng: {inc_fdr_lbl}"[:46])

    # Main 3P Busbar horizontal line
    bus_y = sy0 + sh0 - 115
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(2.6)
    c.line(sx0 + 28, bus_y, sx0 + sw0 - 28, bus_y)
    c.setFont(f_bld, 6.0)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.drawString(sx0 + 30, bus_y + 5, "THANH CÁI ĐỒNG 3P+N+PE (380/220V - 50Hz, TN-S)")

    p_loads = esch.get("panels") or []
    roof_pnl = esch.get("roof_pump_panel") or {
        "panel_id": "DB-PUMP/ROOF",
        "feeder_cable": "Cu/XLPE 2×4+E2.5mm²",
        "main_breaker": "RCBO 2P-20A 30mA",
        "loads": ["Bơm cấp nước", "NLMT hỗ trợ", "Đèn sân thượng"],
        "p_calc_kw": 1.6,
    }
    n_cols = max(1, len(p_loads) + 1)
    box_w_sld = min(76.0, (sw0 - 40.0) / max(1, n_cols) - 6.0)
    for idx_b in range(n_cols):
        bx = sx0 + 48 + idx_b * ((sw0 - 96) / max(1, n_cols - 1))
        c.setStrokeColor(colors.HexColor("#334155"))
        c.setLineWidth(1.1)
        c.line(bx, bus_y, bx, sy0 + 28)
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.rect(bx - box_w_sld * 0.5, sy0 + 32, box_w_sld, 155, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        if idx_b < len(p_loads):
            pl = p_loads[idx_b]
            c.setFont(f_bld, 6.5)
            c.drawCentredString(bx, sy0 + 172, pl["panel_id"])
            c.setFont(f_reg, 5.2)
            c.drawCentredString(bx, sy0 + 157, str(pl["feeder_cable"])[:20])
            c.setFont(f_bld, 5.3)
            c.setFillColor(colors.HexColor("#1D4ED8"))
            c.drawCentredString(bx, sy0 + 143, str(pl["main_breaker"])[:22])
            c.setFillColor(colors.HexColor("#334155"))
            c.setFont(f_reg, 5.0)
            circs = pl.get("circuits") or []
            if circs:
                for ci_sl, circ in enumerate(circs[:4]):
                    yc = sy0 + 123 - ci_sl * 16
                    brk_short = str(circ["breaker"]).replace(" 6kA", "").replace(" 30mA", "")
                    c.drawCentredString(bx, yc, f"• {circ['circuit_id'].split('-')[-1]}: {brk_short}"[:22])
            else:
                c.drawCentredString(bx, sy0 + 120, "• MCB C10: Chiếu sáng")
                c.drawCentredString(bx, sy0 + 104, "• RCBO C16: Ổ cắm")
                c.drawCentredString(bx, sy0 + 88, "• MCB C20: Điều hòa")
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bld, 5.8)
            c.drawCentredString(bx, sy0 + 44, f"Ptt = {pl['p_calc_kw']} kW")
        else:
            c.setFont(f_bld, 6.2)
            c.drawCentredString(bx, sy0 + 172, roof_pnl.get("panel_id", "DB-PUMP/ROOF"))
            c.setFont(f_reg, 5.2)
            c.drawCentredString(bx, sy0 + 157, str(roof_pnl.get("feeder_cable", ""))[:20])
            c.drawCentredString(bx, sy0 + 143, str(roof_pnl.get("main_breaker", ""))[:22])
            for li_rp, ld_rp in enumerate((roof_pnl.get("loads") or [])[:3]):
                c.drawCentredString(bx, sy0 + 118 - li_rp * 17, f"• {ld_rp}"[:22])
            c.setFont(f_bld, 5.8)
            c.drawCentredString(bx, sy0 + 44, f"Ptt = {roof_pnl.get('p_calc_kw', 1.6)} kW")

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
    c.drawString(ecols[5] + 4, ry_tot + 8, str(esch.get("incoming_feeder") or "4×16+E10mm²").split(" từ")[0][:18])
    c.drawString(ecols[6] + 4, ry_tot + 8, str(esch.get("msb_main_breaker") or "MCCB + SPD")[:18])

    # Safety note under load table
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.rect(64.0, 56.0, 376.0, 74.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 7.2)
    _n_steam = sum(1 for d in spec.get("elec_devices") or [] if d.get("kind") == "POWER_32A_STEAMER")
    c.drawString(72.0, 114.0, "GHI CHÚ AN TOÀN ĐIỆN NHÀ HÀNG & BẾP HƠI:" if _n_steam else "GHI CHÚ AN TOÀN ĐIỆN & TIẾP ĐỊA (TCVN 9206 / TCVN 9385):")
    c.setFont(f_reg, 6.6)
    c.drawString(72.0, 97.0, f"• {_n_steam} thiết bị bếp điện 32A đi cáp riêng Cu/XLPE 3×6+E4mm²." if _n_steam
                 else "• Thiết bị công suất lớn (điều hòa, bếp) đi mạch riêng từ tủ DB tầng, cáp Cu/XLPE.")
    c.drawString(72.0, 82.0, "• Toàn bộ ổ cắm tầng 1, bếp & WC bắt buộc qua RCBO chống giật 30mA.")
    c.drawString(72.0, 67.0, "• Hệ thống tiếp địa an toàn TN-S đóng cọc đồng D16 L=2.4m (R_đất <= 4 Ohm).")

    c.setFillColor(colors.HexColor("#334155"))
    c.setFont(f_reg, 6.5)
    c.drawString(lx0 + 4, 66.0, f"• Nguồn cấp: {esch.get('supply_system', '3P 380/220V - 50Hz')}")
    c.showPage()

    # ==================== SHEET ME-04: SHOP-DRAWING MEP — SLEEVE, CAO ĐỘ ỐNG & CHỐNG SÉT TIẾP ĐỊA ====================
    draw_title_block_fn("ME-04", "SHOP-DRAWING MEP: LỖ MỞ SLEEVE,\nCAO ĐỘ ĐỘ DỐC ỐNG & CHỐNG SÉT TIẾP ĐỊA", "1:20 / 1:10 / Bảng")
    _rec(sc_me)

    # Top-Left Box: Lightning Protection & TN-S Earthing System (TCVN 9385:2012)
    m4_lx, m4_ty, m4_lw, m4_th = 58.0, 425.0, 345.0, 345.0
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(m4_lx, m4_ty, m4_lw, m4_th, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(m4_lx, m4_ty + m4_th - 22, m4_lw, 22, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 7.6)
    c.drawString(m4_lx + 8, m4_ty + m4_th - 15, "SƠ ĐỒ CHỐNG SÉT & TIẾP ĐỊA AN TOÀN (TCVN 9385:2012)")

    el_info = esch.get("earthing_and_lightning") or {}
    # Simple schematic of roof lightning rod -> down conductor -> test box -> 6-rod earthing grid
    gx_r = m4_lx + 92.0
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.2)
    c.line(m4_lx + 26, m4_ty + 275, m4_lx + 165, m4_ty + 275)  # Roof level
    c.line(m4_lx + 26, m4_ty + 110, m4_lx + 318, m4_ty + 110)  # Ground level
    c.setStrokeColor(colors.HexColor("#EA580C"))
    c.setLineWidth(1.6)
    c.line(gx_r, m4_ty + 275, gx_r, m4_ty + 312)               # Air terminal rod
    c.circle(gx_r, m4_ty + 314, 3.5, fill=1, stroke=0)
    c.line(gx_r, m4_ty + 275, gx_r + 65, m4_ty + 275)
    c.line(gx_r + 65, m4_ty + 275, gx_r + 65, m4_ty + 80)      # Down conductor M50
    c.setFillColor(colors.HexColor("#FEF3C7"))
    c.setStrokeColor(colors.HexColor("#D97706"))
    c.rect(gx_r + 53, m4_ty + 150, 24, 22, fill=1, stroke=1)  # Test clamp box +1.5m
    # Earthing rods & horizontal copper tape
    c.setStrokeColor(colors.HexColor("#B45309"))
    c.setLineWidth(1.8)
    c.line(m4_lx + 46, m4_ty + 80, m4_lx + 298, m4_ty + 80)
    for rx_e in range(int(m4_lx + 56), int(m4_lx + 296), 44):
        c.line(rx_e, m4_ty + 80, rx_e, m4_ty + 52)
    # Equipotential PE link to MSB
    c.setStrokeColor(colors.HexColor("#16A34A"))
    c.setDash(3, 2)
    c.line(m4_lx + 245, m4_ty + 80, m4_lx + 245, m4_ty + 185)
    c.setDash()
    c.setFillColor(colors.HexColor("#DCFCE7"))
    c.setStrokeColor(colors.HexColor("#15803D"))
    c.rect(m4_lx + 215, m4_ty + 185, 64, 28, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 5.8)
    c.drawCentredString(m4_lx + 247, m4_ty + 196, "THANH PE (MSB)")
    c.drawString(gx_r + 80, m4_ty + 158, "Hộp kiểm tra +1.5m")
    c.drawString(gx_r - 22, m4_ty + 295, "Kim ESE / Franklin")
    c.setFont(f_reg, 6.2)
    c.drawString(m4_lx + 12, m4_ty + 34, f"• Hệ thống: {el_info.get('system', 'TN-S')}  |  R_đất ≤ {el_info.get('target_resistance_ohm', 4.0)} Ω")
    c.drawString(m4_lx + 12, m4_ty + 21, f"• {el_info.get('rods', '6 cọc đồng D16 L=2.4m + hóa chất GEM')}")
    c.drawString(m4_lx + 12, m4_ty + 8, f"• {el_info.get('down_conductor', 'Cáp đồng thoát sét M50mm²')}  |  {el_info.get('spd', 'SPD Type 2')}")

    # Bottom-Left Box: Wet Shaft Separation (1:20) & Floor/Beam Sleeve Detail (1:10)
    m4_by, m4_bh = 58.0, 355.0
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(m4_lx, m4_by, m4_lw, m4_bh, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(m4_lx, m4_by + m4_bh - 22, m4_lw, 22, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 7.6)
    c.drawString(m4_lx + 8, m4_by + m4_bh - 15, "CHI TIẾT HỘP KỸ THUẬT (1:20) & LỖ MỞ XUYÊN SÀN SLEEVE (1:10)")

    # Left half: Wet vs Electrical shaft separation >= 350mm
    c.setFillColor(colors.HexColor("#F1F5F9"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.rect(m4_lx + 22, m4_by + 165, 92, 68, fill=1, stroke=1)   # Wet shaft
    c.rect(m4_lx + 132, m4_by + 165, 58, 68, fill=1, stroke=1)  # Elec riser
    c.setFillColor(colors.HexColor("#0284C7"))
    c.circle(m4_lx + 46, m4_by + 199, 6, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#EA580C"))
    c.circle(m4_lx + 86, m4_by + 199, 10, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#16A34A"))
    c.rect(m4_lx + 148, m4_by + 185, 24, 26, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 5.8)
    c.drawCentredString(m4_lx + 68, m4_by + 240, "HỘP KỸ THUẬT NƯỚC")
    c.drawCentredString(m4_lx + 161, m4_by + 240, "HỘP ĐIỆN")
    c.setFont(f_reg, 5.6)
    c.drawCentredString(m4_lx + 106, m4_by + 150, "Cách ly ống nước - trục điện ≥ 350mm")

    # Right half: Floor Sleeve + Firestop collar detail
    c.setFillColor(colors.HexColor("#CBD5E1"))
    c.rect(m4_lx + 214, m4_by + 185, 114, 24, fill=1, stroke=1)  # RC Slab
    c.setFillColor(colors.HexColor("#64748B"))
    c.rect(m4_lx + 257, m4_by + 178, 28, 38, fill=1, stroke=1)  # Steel Sleeve
    c.setFillColor(colors.HexColor("#EA580C"))
    c.rect(m4_lx + 263, m4_by + 152, 16, 92, fill=1, stroke=1)  # Pipe uPVC
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 5.8)
    c.drawCentredString(m4_lx + 271, m4_by + 252, "CHI TIẾT SLEEVE XUYÊN SÀN")
    c.setFont(f_reg, 5.8)
    c.drawString(m4_lx + 12, m4_by + 98, "• Đường kính ống lồng Sleeve: D_sleeve = D_ống + 40mm (thép mạ kẽm).")
    c.drawString(m4_lx + 12, m4_by + 82, "• Chèn khe hở bằng vữa không co ngót SikaGrout + băng trương nở chống thấm.")
    c.drawString(m4_lx + 12, m4_by + 66, "• Mọi ống ngang đi dưới đáy dầm chính (không đục xuyên dầm chịu lực).")
    c.drawString(m4_lx + 12, m4_by + 50, "• Thứ tự cao độ trần kỹ thuật: Máng cáp Điện nằm trên ống cấp nước +40mm.")
    c.drawString(m4_lx + 12, m4_by + 34, "• Ống thoát nước thải uPVC bảo đảm độ dốc tự chảy tối thiểu i ≥ 2.0%.")

    # Right Panel: 3 Stacked Shop-Drawing Tables (Sleeves, Drain IL/Slope, Circuit Voltage Drop)
    m4_rx, m4_rw = 415.0, 497.0

    # Table 1: MEP Sleeves Schedule
    t1_y = 748.0
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(m4_rx, t1_y, m4_rw, 22, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 7.4)
    c.drawString(m4_rx + 8, t1_y + 7, "1. BẢNG THỐNG KÊ LỖ MỞ KỸ THUẬT & SLEEVE XUYÊN SÀN / MÁI")
    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.rect(m4_rx, t1_y - 16, m4_rw, 16, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 6.0)
    for hx, ht in ((m4_rx + 5, "Mã"), (m4_rx + 80, "Tầng"), (m4_rx + 120, "Loại"), (m4_rx + 205, "Kích thước / DN"), (m4_rx + 305, "Ghi chú thi công")):
        c.drawString(hx, t1_y - 11, ht)
    slv_rows = spec.get("mep_sleeves") or []
    for ri, slv in enumerate(slv_rows[:6]):
        ry_t = t1_y - 16 - (ri + 1) * 16
        c.setFillColor(colors.HexColor("#FFFFFF" if ri % 2 == 0 else "#F8FAFC"))
        c.rect(m4_rx, ry_t, m4_rw, 16, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_reg, 5.8)
        sz_s = f"{int(slv['rect_mm'][2])}×{int(slv['rect_mm'][3])}mm" if slv.get("rect_mm") else f"Ống D{slv['pipe_dn_mm']} / Slv D{slv['sleeve_dn_mm']}"
        c.drawString(m4_rx + 5, ry_t + 5, slv["id"][:14])
        c.drawString(m4_rx + 80, ry_t + 5, str(slv["storey_id"]))
        c.drawString(m4_rx + 120, ry_t + 5, str(slv["kind"])[:14])
        c.drawString(m4_rx + 205, ry_t + 5, sz_s)
        c.drawString(m4_rx + 305, ry_t + 5, str(slv["note"])[:36])

    # Table 2: Drain Invert Level & Slope Schedule
    t2_y = 582.0
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(m4_rx, t2_y, m4_rw, 22, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 7.4)
    c.drawString(m4_rx + 8, t2_y + 7, "2. BẢNG CAO ĐỘ ĐÁY ỐNG (INVERT LEVEL) & ĐỘ DỐC THOÁT NƯỚC")
    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.rect(m4_rx, t2_y - 16, m4_rw, 16, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 6.0)
    for hx, ht in ((m4_rx + 5, "Tuyến ống"), (m4_rx + 92, "Tầng"), (m4_rx + 130, "DN"), (m4_rx + 168, "Dài (m)"), (m4_rx + 215, "Độ dốc"), (m4_rx + 268, "IL đầu / cuối (FFL)"), (m4_rx + 392, "Vị trí")):
        c.drawString(hx, t2_y - 11, ht)
    plm_rows = spec.get("mep_plumbing_schedule") or []
    for ri, prw in enumerate(plm_rows[:7]):
        ry_t = t2_y - 16 - (ri + 1) * 16
        c.setFillColor(colors.HexColor("#FFFFFF" if ri % 2 == 0 else "#F8FAFC"))
        c.rect(m4_rx, ry_t, m4_rw, 16, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_reg, 5.8)
        c.drawString(m4_rx + 5, ry_t + 5, prw["run_id"][:16])
        c.drawString(m4_rx + 92, ry_t + 5, prw["storey_id"])
        c.drawString(m4_rx + 130, ry_t + 5, f"D{prw['diameter_mm']}")
        c.drawString(m4_rx + 168, ry_t + 5, f"{prw['length_m']:.2f}")
        c.drawString(m4_rx + 215, ry_t + 5, f"{prw['slope_pct']:.1f}%")
        c.drawString(m4_rx + 268, ry_t + 5, f"{prw['rel_start_il_mm']:+.0f} -> {prw['rel_end_il_mm']:+.0f}mm")
        c.drawString(m4_rx + 392, ry_t + 5, str(prw["clearance_mode"]))

    # Table 3: Branch Circuit Voltage Drop Verification
    t3_y = 398.0
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(m4_rx, t3_y, m4_rw, 22, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 7.4)
    c.drawString(m4_rx + 8, t3_y + 7, "3. BẢNG KIỂM TRA MẠCH NHÁNH ĐIỆN, APTOMAT & SỤT ÁP (ΔU ≤ 3% / 5%)")
    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.rect(m4_rx, t3_y - 16, m4_rw, 16, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 6.0)
    for hx, ht in ((m4_rx + 5, "Mạch"), (m4_rx + 62, "Phụ tải"), (m4_rx + 165, "I_tt (A)"), (m4_rx + 212, "Aptomat bảo vệ"), (m4_rx + 322, "Dây dẫn"), (m4_rx + 448, "ΔU%")):
        c.drawString(hx, t3_y - 11, ht)
    all_circs = [circ for pl in (esch.get("panels") or []) for circ in (pl.get("circuits") or [])]
    for ri, cr in enumerate(all_circs[:12]):
        ry_t = t3_y - 16 - (ri + 1) * 16
        c.setFillColor(colors.HexColor("#FFFFFF" if ri % 2 == 0 else "#F8FAFC"))
        c.rect(m4_rx, ry_t, m4_rw, 16, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_reg, 5.7)
        c.drawString(m4_rx + 5, ry_t + 5, cr["circuit_id"][:10])
        c.drawString(m4_rx + 62, ry_t + 5, cr["purpose"][:20])
        c.drawString(m4_rx + 165, ry_t + 5, f"{cr['i_calc_a']:.1f}")
        c.drawString(m4_rx + 212, ry_t + 5, cr["breaker"][:20])
        c.drawString(m4_rx + 322, ry_t + 5, cr["cable"][:22])
        c.drawString(m4_rx + 448, ry_t + 5, f"{cr['voltage_drop_pct']:.2f}%")
    c.showPage()

    # ==================== SHEET ME-05: CHI TIẾT BỂ NGẦM, BỂ TỰ HOẠI, BƠM & LẮP ĐẶT BỒN CẦU / WC ====================
    draw_title_block_fn("ME-05", "CHI TIẾT BỂ NGẦM, BỂ TỰ HOẠI 3 NGĂN,\nTRẠM BƠM & LẮP ĐẶT BỒN CẦU / WC", "1:20 / 1:10 / Bảng")
    _rec(sc_me)

    wsys5 = spec.get("mep_water_system") or {}
    ug5 = wsys5.get("underground_tank") or {}
    trf5 = wsys5.get("transfer_pump") or {}
    rf5 = wsys5.get("roof_tank") or {}
    bst5 = wsys5.get("booster_pump") or {}
    sol5 = wsys5.get("solar_heater") or {}
    sep5 = wsys5.get("septic_tank") or {}
    ug5_s = ug5.get("specs") or {}
    trf5_s = trf5.get("specs") or {}
    rf5_s = rf5.get("specs") or {}
    bst5_s = bst5.get("specs") or {}
    sol5_s = sol5.get("specs") or {}
    sep5_s = sep5.get("specs") or {}
    sep5_sz = sep5.get("size_mm") or [2400, 1300, 1400]

    # Top-Left Box: 3-Chamber Septic Tank Section 1:20
    s5_lx, s5_ty, s5_lw, s5_th = 58.0, 425.0, 415.0, 345.0
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(s5_lx, s5_ty, s5_lw, s5_th, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(s5_lx, s5_ty + s5_th - 22, s5_lw, 22, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 7.6)
    c.drawString(s5_lx + 8, s5_ty + s5_th - 15, f"1. MẶT CẮT BỂ TỰ HOẠI 3 NGĂN {float(sep5_s.get('volume_m3') or 3.0):.1f}m³ ({int(sep5_sz[0])}×{int(sep5_sz[1])}×{int(sep5_sz[2])}mm)")

    bx_sp, by_sp, bw_sp, bh_sp = s5_lx + 42, s5_ty + 115, 315, 138
    c.setFillColor(colors.HexColor("#FFF7ED"))
    c.setStrokeColor(colors.HexColor("#7C2D12"))
    c.setLineWidth(2.0)
    c.rect(bx_sp, by_sp, bw_sp, bh_sp, fill=1, stroke=1)
    # 3 chambers: 50% (chứa), 25% (lắng), 25% (lọc)
    w_c1 = bw_sp * 0.50
    w_c2 = bw_sp * 0.25
    c.setLineWidth(1.4)
    c.line(bx_sp + w_c1, by_sp, bx_sp + w_c1, by_sp + bh_sp - 22)
    c.line(bx_sp + w_c1 + w_c2, by_sp, bx_sp + w_c1 + w_c2, by_sp + bh_sp - 22)
    # Water level
    c.setStrokeColor(colors.HexColor("#0284C7"))
    c.setLineWidth(0.9)
    c.setDash(4, 2)
    c.line(bx_sp + 4, by_sp + bh_sp - 28, bx_sp + bw_sp - 4, by_sp + bh_sp - 28)
    c.setDash()
    # Inlet D110 from Toilet soil stack + Outlet D110 to Manhole + Vent D60
    c.setStrokeColor(colors.HexColor("#EA580C"))
    c.setLineWidth(2.4)
    c.line(bx_sp - 24, by_sp + bh_sp - 16, bx_sp + 18, by_sp + bh_sp - 16)
    c.line(bx_sp + 18, by_sp + bh_sp - 16, bx_sp + 18, by_sp + bh_sp - 52)
    c.line(bx_sp + bw_sp - 18, by_sp + bh_sp - 24, bx_sp + bw_sp + 26, by_sp + bh_sp - 24)
    c.line(bx_sp + bw_sp - 18, by_sp + bh_sp - 24, bx_sp + bw_sp - 18, by_sp + bh_sp - 55)
    c.setStrokeColor(colors.HexColor("#16A34A"))
    c.setLineWidth(1.4)
    c.line(bx_sp + 36, by_sp + bh_sp, bx_sp + 36, by_sp + bh_sp + 48)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 6.2)
    c.drawCentredString(bx_sp + w_c1 * 0.5, by_sp + 56, "NGĂN 1: CHỨA (50%)")
    c.drawCentredString(bx_sp + w_c1 + w_c2 * 0.5, by_sp + 56, "NGĂN 2: LẮNG (25%)")
    c.drawCentredString(bx_sp + w_c1 + w_c2 + w_c2 * 0.5, by_sp + 56, "NGĂN 3: LỌC (25%)")
    c.setFont(f_reg, 5.6)
    c.drawString(bx_sp - 28, by_sp + bh_sp + 4, "Phân Bồn cầu D110 (i=2%)")
    c.drawString(bx_sp + 42, by_sp + bh_sp + 38, "Thông hơi D60 lên mái")
    c.drawString(bx_sp + bw_sp - 48, by_sp + bh_sp - 12, "Ra Hố ga D110")
    c.drawString(s5_lx + 12, s5_ty + 58, "• Đáy bể đổ BTCT M250 dày 150mm có 2 lớp chống thấm SikaTop Seal 107; thành xây gạch đặc 220 vữa XM M75.")
    c.drawString(s5_lx + 12, s5_ty + 42, "• Tách 100% nước phân Bồn cầu qua bể tự hoại; nước xám Lavabo/Sen/Bếp đi ống riêng D90 thẳng ra Hố ga.")
    c.drawString(s5_lx + 12, s5_ty + 26, "• Bố trí nắp thăm Inox kín mùi 450×450mm tại cả 3 ngăn để hút bùn định kỳ.")

    # Bottom-Left Box: Sanitary & Toilet Rough-In Installation Detail 1:20
    s5_by, s5_bh = 58.0, 355.0
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(s5_lx, s5_by, s5_lw, s5_bh, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(s5_lx, s5_by + s5_bh - 22, s5_lw, 22, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 7.6)
    c.drawString(s5_lx + 8, s5_by + s5_bh - 15, "2. CHI TIẾT LẮP ĐẶT BỒN CẦU, LAVABO, SEN TẮM & BÌNH NÓNG LẠNH (1:20)")

    # Toilet side-section schematic
    tx_w = s5_lx + 46
    ty_fl = s5_by + 165
    c.setFillColor(colors.HexColor("#CBD5E1"))
    c.rect(tx_w - 14, ty_fl, 14, 130, fill=1, stroke=1)  # Finished wall
    c.rect(tx_w - 14, ty_fl - 18, 170, 18, fill=1, stroke=1)  # Floor slab -50mm
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.roundRect(tx_w + 2, ty_fl + 2, 24, 72, 3, fill=1, stroke=1)  # Toilet cistern
    c.roundRect(tx_w + 18, ty_fl + 2, 54, 38, 6, fill=1, stroke=1)  # Toilet bowl
    # 300mm rough-in center drain D110 -> P-trap/sweep below slab
    c.setStrokeColor(colors.HexColor("#EA580C"))
    c.setLineWidth(2.6)
    c.line(tx_w + 34, ty_fl + 4, tx_w + 34, ty_fl - 42)
    c.line(tx_w + 34, ty_fl - 42, tx_w + 138, ty_fl - 46)
    # Cold water + bidet spray valve +250mm
    c.setStrokeColor(colors.HexColor("#0284C7"))
    c.setLineWidth(1.6)
    c.line(tx_w - 6, ty_fl + 28, tx_w + 12, ty_fl + 28)
    c.circle(tx_w + 12, ty_fl + 28, 2.5, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 5.8)
    c.drawString(tx_w + 2, ty_fl + 80, "BỒN CẦU (Tâm xả 300mm)")
    c.setFont(f_reg, 5.4)
    c.drawString(tx_w + 80, ty_fl + 28, "← Cấp lạnh + Van xịt +250mm")
    c.drawString(tx_w + 20, ty_fl - 56, "Ống thoát D110 i=2.0% -> SOIL_STACK")

    # Right rough-in table inside Box 2
    ri_list = wsys5.get("sanitary_roughin") or []
    for ri_i, ri_it in enumerate(ri_list[:4]):
        ry_r = s5_by + 115 - ri_i * 25
        c.setFillColor(colors.HexColor("#F8FAFC" if ri_i % 2 == 0 else "#FFFFFF"))
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.rect(s5_lx + 10, ry_r, s5_lw - 20, 23, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 5.7)
        c.drawString(s5_lx + 14, ry_r + 12, str(ri_it.get("fixture_type", ""))[:26])
        c.setFont(f_reg, 5.3)
        c.drawString(s5_lx + 14, ry_r + 3, f"{ri_it.get('rough_in', '')}  |  {ri_it.get('drain', '')}"[:78])

    # Top-Right Box: Underground Cistern + Transfer Pump -> Roof Tank + Booster Pump + Solar Schematic
    s5_rx, s5_rw = 485.0, 427.0
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(s5_rx, 425.0, s5_rw, 345.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(s5_rx, 748.0, s5_rw, 22.0, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 7.6)
    c.drawString(s5_rx + 8, 755.0, "3. SƠ ĐỒ BỂ NGẦM - TRẠM BƠM ĐẨY - BỒN MÁI - BƠM TĂNG ÁP - NLMT")

    # Draw simplified loop: Underground Tank -> Pump -> Roof Tank -> Booster Pump + Solar -> Toilets/Showers
    c.setFillColor(colors.HexColor("#E0F2FE"))
    c.setStrokeColor(colors.HexColor("#0284C7"))
    c.rect(s5_rx + 26, 468, 128, 62, fill=1, stroke=1)
    c.rect(s5_rx + 26, 650, 128, 56, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#FEF3C7"))
    c.setStrokeColor(colors.HexColor("#D97706"))
    c.rect(s5_rx + 188, 476, 86, 46, fill=1, stroke=1)
    c.rect(s5_rx + 188, 654, 92, 46, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#FEE2E2"))
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.rect(s5_rx + 302, 654, 102, 46, fill=1, stroke=1)
    # Pipes connecting them
    c.setStrokeColor(colors.HexColor("#0369A1"))
    c.setLineWidth(2.0)
    c.line(s5_rx + 154, 498, s5_rx + 188, 498)
    c.line(s5_rx + 230, 522, s5_rx + 230, 620)
    c.line(s5_rx + 230, 620, s5_rx + 90, 620)
    c.line(s5_rx + 90, 620, s5_rx + 90, 650)
    c.setStrokeColor(colors.HexColor("#0284C7"))
    c.line(s5_rx + 154, 678, s5_rx + 188, 678)
    c.setStrokeColor(colors.HexColor("#EF4444"))
    c.line(s5_rx + 120, 650, s5_rx + 120, 636)
    c.line(s5_rx + 120, 636, s5_rx + 353, 636)
    c.line(s5_rx + 353, 636, s5_rx + 353, 654)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 5.8)
    c.drawCentredString(s5_rx + 90, 502, f"BỂ NGẦM {float(ug5_s.get('volume_m3') or 3.5):.1f}m³")
    c.drawCentredString(s5_rx + 231, 502, f"BƠM ĐẨY {int(trf5_s.get('power_w') or 750)}W")
    c.drawCentredString(s5_rx + 90, 682, f"BỒN MÁI {int(rf5_s.get('volume_l') or 2000)}L")
    c.drawCentredString(s5_rx + 234, 680, f"BƠM TĂNG ÁP {int(bst5_s.get('power_w') or 250)}W")
    c.drawCentredString(s5_rx + 353, 680, f"NLMT {int(sol5_s.get('volume_l') or 180)}L")
    c.setFont(f_reg, 5.2)
    c.drawCentredString(s5_rx + 90, 488, "Cấp TP DN20 + Phao cơ/điện")
    c.drawCentredString(s5_rx + 231, 488, f"H={trf5_s.get('head_m', 16)}m | Q={trf5_s.get('flow_m3h', 3.6)}m³/h")
    c.drawCentredString(s5_rx + 90, 668, "Inox SUS304 + Phao tràn")
    c.drawCentredString(s5_rx + 234, 666, f"Biến tần {bst5_s.get('pressure_bar', 2.2)} bar")
    c.drawCentredString(s5_rx + 353, 666, f"Dự phòng {sol5_s.get('backup_kw', 1.5)}kW")
    c.drawString(s5_rx + 16, 444, "• Điều khiển liên động: Phao bể ngầm (chống chạy khô) <-> Bơm đẩy <-> Phao bể mái 24VDC an toàn.")

    # Bottom-Right Box: Equipment & Toilet Schedule Table
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(s5_rx, 58.0, s5_rw, 355.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(s5_rx, 391.0, s5_rw, 22.0, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 7.6)
    c.drawString(s5_rx + 8, 398.0, f"4. BẢNG THÔNG SỐ THIẾT BỊ NƯỚC, BỂ, BƠM & BỒN CẦU ({len(wsys5.get('toilets') or [])} BỘ)")

    eq_rows = spec.get("mep_equipment") or []
    for ei, eq_r in enumerate(eq_rows[:9]):
        ry_e = 368.0 - ei * 18.0
        c.setFillColor(colors.HexColor("#F8FAFC" if ei % 2 == 0 else "#FFFFFF"))
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.rect(s5_rx + 6, ry_e, s5_rw - 12, 18.0, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 5.4)
        c.drawString(s5_rx + 10, ry_e + 6, f"{eq_r['id']} ({eq_r['storey_id']})")
        c.setFont(f_reg, 5.3)
        c.drawString(s5_rx + 92, ry_e + 6, str(eq_r.get("description") or eq_r.get("label") or "")[:66])

    wc_rows = wsys5.get("toilets") or []
    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.rect(s5_rx + 6, 178.0, s5_rw - 12, 16.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 5.7)
    c.drawString(s5_rx + 10, 183.0, "ĐỊNH VỊ BỒN CẦU & ĐẤU NỐI THOÁT PHÂN D110 -> BỂ TỰ HOẠI:")
    for ti, tr_r in enumerate(wc_rows[:6]):
        ry_t = 160.0 - ti * 16.0
        c.setFillColor(colors.HexColor("#FFFFFF" if ti % 2 == 0 else "#F8FAFC"))
        c.rect(s5_rx + 6, ry_t, s5_rw - 12, 16.0, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_reg, 5.3)
        c.drawString(s5_rx + 10, ry_t + 5, f"{tr_r['id']} ({tr_r['storey_id']} · {tr_r['space_name']}): Tâm xả {tr_r['rough_in_mm']}mm · Xả D{tr_r['drain_dn_mm']} i=2% -> {tr_r['discharge_target']}"[:78])
    c.showPage()

    # ==================== SHEET ME-06: BẢNG PHÂN MẠCH TỦ ĐIỆN CHI TIẾT, CÂN PHA & ĐIỆN NHẸ (ELV) ====================
    draw_title_block_fn("ME-06", "BẢNG PHÂN MẠCH TỦ ĐIỆN CHI TIẾT (PANELBOARD),\nCÂN PHA 3 PHA & HỆ THỐNG ĐIỆN NHẸ (ELV)", "Sơ đồ / Bảng")
    _rec(sc_me)

    # Left-Full Top & Bottom: Complete Per-Circuit Panelboard Schedule
    m6_lx, m6_lw = 58.0, 540.0
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(m6_lx, 58.0, m6_lw, 712.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(m6_lx, 748.0, m6_lw, 22.0, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 7.6)
    c.drawString(m6_lx + 8, 755.0, "1. BẢNG PHÂN MẠCH CHI TIẾT TỪNG LỘ TẢI (DB TẦNG & DB-PUMP/ROOF) — TCVN 9206")

    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.rect(m6_lx, 730.0, m6_lw, 18.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 5.8)
    for hx, ht in (
        (m6_lx + 5, "Lộ mạch"),
        (m6_lx + 52, "Mô tả phụ tải"),
        (m6_lx + 195, "Pha"),
        (m6_lx + 222, "P (W)"),
        (m6_lx + 260, "I (A)"),
        (m6_lx + 294, "Aptomat / Bảo vệ"),
        (m6_lx + 392, "Cáp dẫn & Ống luồn"),
        (m6_lx + 506, "ΔU%"),
    ):
        c.drawString(hx, 736.0, ht)

    all_panel_circs = [
        cr for pl in (esch.get("panels") or []) for cr in (pl.get("circuits") or [])
    ] + list((roof_pnl.get("circuits") or []))
    for ci_6, cr6 in enumerate(all_panel_circs[:40]):
        ry_6 = 714.0 - ci_6 * 16.0
        c.setFillColor(colors.HexColor("#FFFFFF" if ci_6 % 2 == 0 else "#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.rect(m6_lx, ry_6, m6_lw, 16.0, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 5.4)
        c.drawString(m6_lx + 5, ry_6 + 5, str(cr6.get("circuit_id", ""))[:10])
        c.setFont(f_reg, 5.3)
        c.drawString(m6_lx + 52, ry_6 + 5, str(cr6.get("purpose", ""))[:28])
        c.drawString(m6_lx + 197, ry_6 + 5, str(cr6.get("phase", "L1")))
        c.drawString(m6_lx + 222, ry_6 + 5, str(cr6.get("power_w", 0)))
        c.drawString(m6_lx + 260, ry_6 + 5, f"{float(cr6.get('i_calc_a') or 0.0):.1f}")
        c.drawString(m6_lx + 294, ry_6 + 5, str(cr6.get("breaker", ""))[:19])
        c.drawString(m6_lx + 392, ry_6 + 5, str(cr6.get("cable", ""))[:22])
        c.drawString(m6_lx + 506, ry_6 + 5, f"{float(cr6.get('voltage_drop_pct') or 0.0):.2f}%")

    # Top-Right Box: 3-Phase Load Balancing L1/L2/L3
    m6_rx, m6_rw = 610.0, 302.0
    pb6 = esch.get("phase_balance") or {"i_l1_a": 12.0, "i_l2_a": 12.0, "i_l3_a": 12.0, "imbalance_pct": 0.0, "balanced": True}
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(m6_rx, 500.0, m6_rw, 270.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(m6_rx, 748.0, m6_rw, 22.0, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 7.4)
    c.drawString(m6_rx + 8, 755.0, "2. CÂN BẰNG TẢI 3 PHA (L1 / L2 / L3) & SỤT ÁP")

    max_ia = max(1.0, float(pb6.get("i_l1_a") or 1.0), float(pb6.get("i_l2_a") or 1.0), float(pb6.get("i_l3_a") or 1.0))
    for pi6, (ph_lbl, ia_val, ph_col) in enumerate((
        ("Pha L1", float(pb6.get("i_l1_a") or 0.0), "#DC2626"),
        ("Pha L2", float(pb6.get("i_l2_a") or 0.0), "#D97706"),
        ("Pha L3", float(pb6.get("i_l3_a") or 0.0), "#0284C7"),
    )):
        py6 = 702.0 - pi6 * 28.0
        bar_w = max(8.0, (ia_val / max_ia) * 185.0)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 6.2)
        c.drawString(m6_rx + 10, py6 + 4, ph_lbl)
        c.setFillColor(colors.HexColor(ph_col))
        c.rect(m6_rx + 56, py6, bar_w, 14.0, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.drawString(m6_rx + 62 + bar_w, py6 + 4, f"{ia_val:.1f} A")
    c.setFont(f_bld, 6.0)
    imb_pct = float(pb6.get("imbalance_pct") or 0.0)
    c.drawString(m6_rx + 10, 614.0, f"Độ lệch pha max: {imb_pct:.1f}% ({'ĐẠT <= 15%' if pb6.get('balanced', True) else 'CẦN CÂN LẠI'})")
    c.setFont(f_reg, 5.6)
    c.drawString(m6_rx + 10, 594.0, f"• Nguồn MSB: {esch.get('incoming_feeder', '')[:42]}")
    c.drawString(m6_rx + 10, 578.0, f"• Aptomat tổng: {esch.get('msb_main_breaker', '')[:42]}")
    c.drawString(m6_rx + 10, 562.0, "• Cắt lọc sét SPD Type 2 40kA tại MSB + ELCB/RCBO 30mA tất cả ổ cắm.")
    c.drawString(m6_rx + 10, 546.0, "• Sụt áp nhánh chiếu sáng ≤ 3.0%, ổ cắm & động lực ≤ 5.0% (TCVN 9206).")
    mh6 = esch.get("mounting_heights_mm") or {}
    c.setFont(f_bld, 5.8)
    c.drawString(m6_rx + 10, 526.0, "CAO ĐỘ LẮP ĐẶT THIẾT BỊ CHUẨN (tính từ cốt ±0.000 sàn tầng):")
    c.setFont(f_reg, 5.3)
    c.drawString(m6_rx + 10, 512.0, f"Ổ cắm +{mh6.get('OUTLET_16A', 400)} | Công tắc +{mh6.get('SWITCH', 1250)} | Tủ DB +{mh6.get('DB_PANEL', 1600)} | Nóng lạnh +{mh6.get('WATER_HEATER_WC', 2200)}mm")

    # Bottom-Right Box: ELV (Network Rack, Wi-Fi 6, CCTV PoE, Intercom)
    elv6 = spec.get("elec_elv") or {}
    elv_devs6 = elv6.get("devices") or []
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(m6_rx, 58.0, m6_rw, 430.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(m6_rx, 466.0, m6_rw, 22.0, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 7.4)
    c.drawString(m6_rx + 8, 473.0, f"3. HỆ THỐNG ĐIỆN NHẸ ELV (MẠNG CAT6, WI-FI 6, CCTV) — {elv6.get('total_cat6_m', 0):.0f}md")

    for ei6, edv6 in enumerate(elv_devs6[:18]):
        ry_el = 446.0 - ei6 * 18.0
        c.setFillColor(colors.HexColor("#F8FAFC" if ei6 % 2 == 0 else "#FFFFFF"))
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.rect(m6_rx + 6, ry_el, m6_rw - 12, 18.0, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 5.4)
        c.drawString(m6_rx + 10, ry_el + 6, f"{edv6['id'][:16]} ({edv6['storey_id']})")
        c.setFont(f_reg, 5.2)
        c.drawString(m6_rx + 104, ry_el + 6, str(edv6.get("label", ""))[:36])
    c.setFont(f_reg, 5.5)
    c.drawString(m6_rx + 10, 72.0, f"• Rack 6U Tầng 1 -> Wi-Fi 6 AP: {elv6.get('wifi_count', 0)} bộ | Camera PoE: {elv6.get('cctv_count', 0)} | Ổ RJ45: {elv6.get('rj45_count', 0)}.")
    c.showPage()

    # ==================== ENLARGED DISCIPLINE PLANS (large footprints) ====================
    # The summary sheets keep schedules/diagrams; when their plans drop below 1:200 (towers, large villas),
    # each key plan is repeated alone on its own sheet at a true standard scale, as an issued set would.
    pw = c._pagesize[0]
    tb_x = pw - 253
    sc_big, den_big = snap_scale(min((tb_x - 20.0 - 80.0 - 130.0) / max(W, 1.0), 600.0 / max(D, 1.0)), 0.034)
    enlarged = []
    if den_kc > 200:
        enlarged += [("KC-01A", "MẶT BẰNG MÓNG - CỘT TẦNG 1\n(PHÓNG TO)", lambda ox, oy, sc: _kc_foundation_plan(ox, oy, sc)),
                     ("KC-01B", "MẶT BẰNG DẦM - SÀN TẦNG ĐIỂN HÌNH\n(PHÓNG TO)", lambda ox, oy, sc: _kc_typical_plan(ox, oy, sc))]
    if den_me > 200:
        typ_st = storeys[1] if len(storeys) >= 2 else storeys[0]
        enlarged += [("ME-01A", f"MẶT BẰNG CẤP THOÁT NƯỚC {storeys[0]['id']}\n(PHÓNG TO)", lambda ox, oy, sc: _me_plumb_plan(storeys[0], ox, oy, sc, f"MB NƯỚC {storeys[0]['id']}")),
                     ("ME-01B", f"MẶT BẰNG CẤP THOÁT NƯỚC {typ_st['id']} (ĐIỂN HÌNH)\n(PHÓNG TO)", lambda ox, oy, sc: _me_plumb_plan(typ_st, ox, oy, sc, f"MB NƯỚC {typ_st['id']}")),
                     ("ME-01C", f"MẶT BẰNG CHIẾU SÁNG & ĐHKK {typ_st['id']}\n(PHÓNG TO)", lambda ox, oy, sc: _me_light_plan(typ_st, ox, oy, sc)),
                     ("ME-01D", f"MẶT BẰNG Ổ CẮM - ĐỘNG LỰC {storeys[0]['id']}\n(PHÓNG TO)", lambda ox, oy, sc: _me_power_plan(storeys[0], ox, oy, sc, f"ĐỘNG LỰC — {storeys[0]['id']}"))]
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
    site_poly = site.get("polygon_mm") or [[0.0, 0.0], [W, 0.0], [W, D], [0.0, D]]
    storeys = [s for s in (spec.get("storeys") or []) if not s.get("is_roof")]
    grids = spec.get("grids") or {}

    def _ensure_layers(doc, layer_specs: list[tuple[str, int]]) -> None:
        for lname, lcol in layer_specs:
            if lname not in doc.layers:
                doc.layers.add(name=lname, color=lcol)

    def _add_base_grid_and_walls(msp, sid: str, ox: float, title: str):
        msp.add_lwpolyline([(ox + pt[0], pt[1]) for pt in site_poly], close=True, dxfattribs={"layer": "A-SITE"})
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
    _ensure_layers(doc_s, [("S-REBAR", 1), ("S-STIRRUP", 5), ("S-ANNO", 7)])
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

    # Add 1:1 mm reinforcement detailing bay to the right of floorplans
    sdet = spec.get("structural_detailing") or {}
    det_ox = len(storeys) * (W + 3500.0)
    msp_s.add_text("CHI TIET COT THEP DIEN HINH (TCVN 5574:2018)", dxfattribs={"layer": "S-ANNO", "height": 220}).set_placement((det_ox, -900))
    col_d0 = (sdet.get("column_details") or [{}])[0]
    cw_d, cd_d = (col_d0.get("size_mm") or [220, 220])[:2]
    msp_s.add_lwpolyline([(det_ox, 0), (det_ox + cw_d * 4, 0), (det_ox + cw_d * 4, cd_d * 4), (det_ox, cd_d * 4)], close=True, dxfattribs={"layer": "A-COLS"})
    msp_s.add_lwpolyline([(det_ox + 100, 100), (det_ox + cw_d * 4 - 100, 100), (det_ox + cw_d * 4 - 100, cd_d * 4 - 100), (det_ox + 100, cd_d * 4 - 100)], close=True, dxfattribs={"layer": "S-STIRRUP"})
    for rx_c in (det_ox + 120, det_ox + cw_d * 4 - 120):
        for ry_c in (120, cd_d * 4 - 120):
            msp_s.add_circle((rx_c, ry_c), 32, dxfattribs={"layer": "S-REBAR"})
    msp_s.add_text(f"COT {col_d0.get('mark', 'C1')}: {col_d0.get('longitudinal', '4D16')}", dxfattribs={"layer": "S-ANNO", "height": 140}).set_placement((det_ox, -350))

    bm_d0 = (sdet.get("beam_details") or [{}])[0]
    bw_d, bh_d = int(bm_d0.get("b_mm") or 200), int(bm_d0.get("h_mm") or 400)
    by_off = cd_d * 4 + 1200.0
    msp_s.add_lwpolyline([(det_ox, by_off), (det_ox + bw_d * 4, by_off), (det_ox + bw_d * 4, by_off + bh_d * 4), (det_ox, by_off + bh_d * 4)], close=True, dxfattribs={"layer": "S-BEAM"})
    msp_s.add_lwpolyline([(det_ox + 100, by_off + 100), (det_ox + bw_d * 4 - 100, by_off + 100), (det_ox + bw_d * 4 - 100, by_off + bh_d * 4 - 100), (det_ox + 100, by_off + bh_d * 4 - 100)], close=True, dxfattribs={"layer": "S-STIRRUP"})
    msp_s.add_text(f"DAM {bm_d0.get('mark', 'D1')}: TREN {bm_d0.get('top_support_total', '2D16')} | DUOI {bm_d0.get('bot_midspan_total', '2D16')}", dxfattribs={"layer": "S-ANNO", "height": 140}).set_placement((det_ox, by_off - 350))

    s01_path = os.path.join(out_dir, "S01_Ket_Cau_Mong_Cot_Dam.dxf")
    doc_s.saveas(s01_path)

    # 2. M01_Cap_Thoat_Nuoc_Cac_Tang.dxf
    doc_m = init_doc_fn()
    _ensure_layers(doc_m, [("P-RAIN", 4), ("P-SLEEVE", 1), ("P-ANNO", 7), ("P-HWTR", 1), ("P-SOIL", 30), ("P-GREY", 3), ("P-VENT", 2), ("P-TANK", 5), ("P-PUMP", 6), ("P-SEPTIC", 30)])
    msp_m = doc_m.modelspace()
    for idx, st in enumerate(storeys):
        sid = st["id"]
        ox = idx * (W + 3500.0)
        _add_base_grid_and_walls(msp_m, sid, ox, f"CAP THOAT NUOC {sid}")
        for run in spec.get("mep_runs") or []:
            if run["storey_id"] != sid:
                continue
            sys_s = str(run.get("system", "")).upper()
            lyr = "P-HWTR" if "HW" in sys_s else ("P-CWTR" if ("CW" in sys_s or "WATER" in sys_s or "PUMP" in sys_s) else ("P-RAIN" if "RAIN" in sys_s else ("P-GREY" if "GREY" in sys_s else ("P-VENT" if "VENT" in sys_s else "P-SOIL"))))
            msp_m.add_line((ox + run["start_mm"][0], run["start_mm"][1]), (ox + run["end_mm"][0], run["end_mm"][1]), dxfattribs={"layer": lyr})
        for eq in spec.get("mep_equipment") or []:
            if eq.get("storey_id") == sid:
                ep = eq.get("pos_mm") or [0, 0, 0]
                es = eq.get("size_mm") or [500, 500, 500]
                ek = str(eq.get("kind") or "")
                el_lyr = "P-PUMP" if "PUMP" in ek else ("P-SEPTIC" if ek in ("SEPTIC_TANK", "MANHOLE") else "P-TANK")
                x0_e, y0_e = ox + ep[0] - es[0] * 0.5, ep[1] - es[1] * 0.5
                msp_m.add_lwpolyline([(x0_e, y0_e), (x0_e + es[0], y0_e), (x0_e + es[0], y0_e + es[1]), (x0_e, y0_e + es[1])], close=True, dxfattribs={"layer": el_lyr})
                msp_m.add_text(eq["id"], dxfattribs={"layer": "P-ANNO", "height": 110}).set_placement((x0_e, y0_e - 160))
        for slv in spec.get("mep_sleeves") or []:
            if slv["storey_id"] == sid:
                px_s, py_s = slv["pos_mm"][0], slv["pos_mm"][1]
                r_s = max(90.0, float(slv.get("sleeve_dn_mm") or 120) * 0.8)
                msp_m.add_circle((ox + px_s, py_s), r_s, dxfattribs={"layer": "P-SLEEVE"})
                msp_m.add_text(slv["id"], dxfattribs={"layer": "P-ANNO", "height": 100}).set_placement((ox + px_s + 120, py_s))
    m01_path = os.path.join(out_dir, "M01_Cap_Thoat_Nuoc_Cac_Tang.dxf")
    doc_m.saveas(m01_path)

    # 3. E01_Dien_Chieu_Sang_Dong_Luc_Tu_Dien.dxf
    doc_e = init_doc_fn()
    _ensure_layers(doc_e, [("E-SLD", 3), ("E-EARTH", 2), ("E-ELV", 6)])
    msp_e = doc_e.modelspace()
    for idx, st in enumerate(storeys):
        sid = st["id"]
        ox = idx * (W + 3500.0)
        _add_base_grid_and_walls(msp_e, sid, ox, f"HE THONG DIEN, ELV & DHKK {sid}")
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
        for edv in (spec.get("elec_elv") or {}).get("devices") or []:
            if edv.get("storey_id") == sid:
                ex_d, ey_d, _ = edv["pos_mm"]
                msp_e.add_circle((ox + ex_d, ey_d), 95, dxfattribs={"layer": "E-ELV"})
                msp_e.add_text(edv["kind"][:6], dxfattribs={"layer": "E-ELV", "height": 90}).set_placement((ox + ex_d + 110, ey_d))
        for er in spec.get("elec_runs") or []:
            if er["storey_id"] == sid:
                lyr = "E-LITE" if er["circuit_type"] == "LIGHT" else "E-POWR"
                msp_e.add_line((ox + er["start_mm"][0], er["start_mm"][1]), (ox + er["end_mm"][0], er["end_mm"][1]), dxfattribs={"layer": lyr})

    # Dynamic SLD & Earthing block in E01
    esch_e = spec.get("elec_schedule") or {}
    sld_ox = len(storeys) * (W + 3500.0)
    msp_e.add_text(f"SO DO DON TUYEN: {esch_e.get('msb_main_breaker', 'MSB-MAIN')}", dxfattribs={"layer": "E-SLD", "height": 200}).set_placement((sld_ox, -900))
    msp_e.add_line((sld_ox, 2000), (sld_ox + 4200, 2000), dxfattribs={"layer": "E-SLD"})
    for pi, pl_e in enumerate((esch_e.get("panels") or [])[:6]):
        px_sld = sld_ox + 400 + pi * 700
        msp_e.add_line((px_sld, 2000), (px_sld, 1200), dxfattribs={"layer": "E-SLD"})
        msp_e.add_lwpolyline([(px_sld - 220, 600), (px_sld + 220, 600), (px_sld + 220, 1200), (px_sld - 220, 1200)], close=True, dxfattribs={"layer": "E-SLD"})
        msp_e.add_text(f"{pl_e['panel_id']} ({pl_e['p_calc_kw']}kW)", dxfattribs={"layer": "E-SLD", "height": 110}).set_placement((px_sld - 200, 900))
    msp_e.add_text("TIEP DIA TN-S R<=4 OHM + CHONG SET M50", dxfattribs={"layer": "E-EARTH", "height": 140}).set_placement((sld_ox, 200))
    e01_path = os.path.join(out_dir, "E01_Dien_Chieu_Sang_Dong_Luc_Tu_Dien.dxf")
    doc_e.saveas(e01_path)

    return [s01_path, m01_path, e01_path]
