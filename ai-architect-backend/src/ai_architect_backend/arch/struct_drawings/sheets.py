"""Renderer for Dedicated Structural Shop-Drawing Package (`S100–S110`) per TCVN 5574:2018."""
from __future__ import annotations

import math
from typing import Any

from reportlab.lib import colors

from ..drawings_2d import wrap_text_lines_pdf
from ..mep_drawings.canvas_kit import (
    WORK_H,
    WORK_W,
    WORK_X0,
    WORK_X1,
    WORK_Y0,
    WORK_Y1,
    TagPlacer,
    draw_dim_chain,
    draw_mep_title_block,
    draw_plan_underlay,
    draw_section_cover_sheet,
    fit_plan_scale,
    group_typical_storeys,
)
from ..rebar_bbs import compute_approved_bbs


def _draw_struct_tb(c, spec: dict[str, Any], code: str, title: str, scale_str: str, f_reg: str, f_bld: str) -> None:
    draw_mep_title_block(
        c,
        spec,
        code,
        title,
        scale_str,
        f_reg,
        f_bld,
        discipline_badge="HỒ SƠ KẾT CẤU BTCT (TCVN 5574)",
        std_line="Chuẩn TCVN 5574:2018 · TCVN 9386",
        rev_note="Hồ sơ Kết cấu TCVN 5574",
        lead_label="Chủ trì Kết cấu",
    )


def _draw_prelim_stamp(c, bbs_approved: bool, f_reg: str, f_bld: str, x: float = WORK_X0, y: float = WORK_Y1 - 18.0) -> None:
    """Visibly distinguish engineer-approved BBS vs preliminary TCVN 5574 calculation (`Null != 0`)."""
    if bbs_approved:
        c.setFillColor(colors.HexColor("#DCFCE7"))
        c.setStrokeColor(colors.HexColor("#15803D"))
        txt_col = "#14532D"
        msg = "TRẠNG THÁI: ĐÃ CÓ KỸ SƯ KẾT CẤU PHÊ DUYỆT BBS & THÉP THI CÔNG"
    else:
        c.setFillColor(colors.HexColor("#FEF2F2"))
        c.setStrokeColor(colors.HexColor("#DC2626"))
        txt_col = "#991B1B"
        msg = "LƯU Ý (NULL != 0): BẢN VẼ SƠ BỘ TCVN 5574 — CHỜ KỸ SƯ KẾT CẤU THẨM TRA & KÝ DUYỆT TRƯỚC THI CÔNG"
    c.setLineWidth(0.9)
    c.roundRect(x, y, min(580.0, WORK_W), 16.0, 3.0, fill=1, stroke=1)
    c.setFillColor(colors.HexColor(txt_col))
    c.setFont(f_bld, 7.0)
    c.drawString(x + 8.0, y + 5.0, msg)


def _render_s100_notes_plus_toc(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    bbs_info: dict[str, Any],
    toc_rows: list[tuple[str, str]],
    f_reg: str,
    f_bld: str,
) -> None:
    """Render S100 Cover Sheet (TOC + Structural General Notes on single cover page)."""
    draw_section_cover_sheet(c, spec, "S100", "PHẦN KẾT CẤU (TCVN 5574:2018)", toc_rows, f_reg, f_bld, show_page=False)
    # Place TCVN 5574 Technical Notes card cleanly in upper open half (y = 435..760 above band_y=335)
    y_box = 445.0
    box_h = 152.0
    box_w = 1094.0
    bx = (1190.55 - box_w) * 0.5
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#334155"))
    c.setLineWidth(0.9)
    c.rect(bx, y_box, box_w, box_h, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(bx, y_box + box_h - 22.0, box_w, 22.0, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 8.6)
    c.drawString(bx + 12.0, y_box + box_h - 15.0, "GHI CHÚ KỸ THUẬT CHUNG PHẦN KẾT CẤU (TCVN 5574:2018 & TCVN 9386)")

    conc = str(sdet.get("concrete_grade") or "B25 (M300)")
    stl = str(sdet.get("steel_grade") or "CB400-V")
    st_gr = str(sdet.get("stirrup_grade") or "CB240-T")
    soil = float(sdet.get("soil_allowable_kPa") or 150.0)
    notes = [
        f"1. VẬT LIỆU: Bê tông kết cấu chính {conc}; Lót móng B10 (d=100mm); Thép d>=10 dùng {stl}; Thép đai d<10 dùng {st_gr}.",
        f"2. NỀN MÓNG: R_dat = {soil:.0f} kPa (sơ bộ — cần khảo sát địa chất thực tế trước khi thi công móng/ép cọc).",
        "3. LỚP BẢO VỆ: Móng 40mm; Cột & Dầm 25mm; Bản sàn & Cầu thang 15mm. Móc đai uốn 135 độ, đoạn thẳng >= 6d.",
        "4. NEO & NỐI THÉP: Neo nút >= 35d; Nối chồng vùng kéo >= 40d, cắt so le >= 1.3*L_noi, không nối tại vùng momen max.",
        f"5. QUYỀN PHÊ DUYỆT: {'ĐÃ KÝ DUYỆT (' + str(bbs_info.get('approver_name')) + ')' if bbs_info.get('approved') else 'SƠ BỘ THAM KHẢO — CHỜ KỸ SƯ KẾT CẤU KÝ DUYỆT BBS (NULL != 0)'}.",
    ]
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_reg, 7.8)
    for idx_n, line in enumerate(notes):
        c.drawString(bx + 12.0, y_box + box_h - 42.0 - idx_n * 21.0, line)
    c.showPage()


def _render_s101_foundation_plan(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    bbs_info: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> None:
    site = spec["site"]
    W, D = float(site["width_mm"]), float(site["depth_mm"])
    occ = [s for s in (spec.get("storeys") or []) if not s.get("is_roof")]
    st0 = occ[0] if occ else {"id": "F1", "elevation_mm": 0}
    sid = str(st0["id"])
    sc, den, ox, oy = fit_plan_scale(spec, max_w=WORK_W - 255.0, max_h=WORK_H - 36.0)
    ox = WORK_X0 + 48.0

    _draw_struct_tb(c, spec, "S101", "MẶT BẰNG ĐỊNH VỊ MÓNG,\nCỔ CỘT & GIẰNG MÓNG", f"1 : {den}", f_reg, f_bld)
    _draw_prelim_stamp(c, bool(bbs_info.get("approved")), f_reg, f_bld)

    # Underlay grids + dim chains
    draw_plan_underlay(c, spec, sid, ox, oy, sc, f_reg, f_bld, "MẶT BẰNG ĐỊNH VỊ MÓNG & CỔ CỘT", den)

    placer = TagPlacer()
    # Draw footings
    ftg_details = {str((d["size_mm"][0], d["size_mm"][1])): d["mark"] for d in (sdet.get("footing_details") or [])}
    ftg_centers: list[tuple[float, float]] = []
    for fi, ftg in enumerate(spec.get("footings") or [], start=1):
        rect = ftg.get("rect_mm") or [0, 0, 1200, 1200]
        fx, fy, fw, fd = [float(v) for v in rect]
        ftg_centers.append((fx + fw * 0.5, fy + fd * 0.5))
        c.setFillColor(colors.HexColor("#EFF6FF"))
        c.setStrokeColor(colors.HexColor("#1D4ED8"))
        c.setLineWidth(1.3)
        c.rect(ox + fx * sc, oy + fy * sc, fw * sc, fd * sc, fill=1, stroke=1)
        # Diagonal pyramid chamfer hints
        c.setLineWidth(0.55)
        c.setStrokeColor(colors.HexColor("#60A5FA"))
        cx, cy = ox + (fx + fw * 0.5) * sc, oy + (fy + fd * 0.5) * sc
        for px, py in ((ox + fx * sc, oy + fy * sc), (ox + (fx + fw) * sc, oy + fy * sc),
                       (ox + (fx + fw) * sc, oy + (fy + fd) * sc), (ox + fx * sc, oy + (fy + fd) * sc)):
            c.line(px, py, cx, cy)
        mark = ftg_details.get(str((int(round(fw)), int(round(fd)))), f"M{fi}")
        placer.place_tag(c, cx, cy + 8.0, f"{mark} ({int(fw)}x{int(fd)})", f_bld, 6.0, "#1E3A8A", "#1D4ED8")

    # Foundation tie beams (`Giằng móng`) along X and Y aligned footing centers
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(2.2)
    by_x: dict[int, list[tuple[float, float]]] = {}
    by_y: dict[int, list[tuple[float, float]]] = {}
    for cx_m, cy_m in ftg_centers:
        by_x.setdefault(int(round(cx_m, -2)), []).append((cx_m, cy_m))
        by_y.setdefault(int(round(cy_m, -2)), []).append((cx_m, cy_m))
    for pts in by_x.values():
        pts_s = sorted(pts, key=lambda p: p[1])
        for a, b in zip(pts_s, pts_s[1:]):
            c.line(ox + a[0] * sc, oy + a[1] * sc, ox + b[0] * sc, oy + b[1] * sc)
    for pts in by_y.values():
        pts_s = sorted(pts, key=lambda p: p[0])
        for a, b in zip(pts_s, pts_s[1:]):
            c.line(ox + a[0] * sc, oy + a[1] * sc, ox + b[0] * sc, oy + b[1] * sc)

    # Column stubs on foundation plan
    for col in spec.get("columns") or []:
        if col.get("storey_id") != sid:
            continue
        cx_c, cy_c = [float(v) for v in col["center_mm"]]
        cw, cd = [float(v) for v in (col.get("size_mm") or [220, 220])]
        c.setFillColor(colors.HexColor("#0F172A"))
        c.rect(ox + (cx_c - cw * 0.5) * sc, oy + (cy_c - cd * 0.5) * sc, max(3.0, cw * sc), max(3.0, cd * sc), fill=1, stroke=0)

    # Right-side Footing Schedule table
    tx = max(ox + W * sc + 38.0, WORK_X1 - 245.0)
    tw = WORK_X1 - tx
    ty = WORK_Y1 - 28.0
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(tx, ty - 20.0, tw, 20.0, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 7.6)
    c.drawString(tx + 6.0, ty - 14.0, "BẢNG THỐNG KÊ MÓNG & CỔ CỘT")

    f_list = sdet.get("footing_details") or []
    y_cur = ty - 38.0
    for idx_f, fd_it in enumerate(f_list[:8]):
        sz = fd_it.get("size_mm") or [1200, 1200, 450]
        c.setFillColor(colors.HexColor("#F8FAFC" if idx_f % 2 == 0 else "#FFFFFF"))
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.rect(tx, y_cur - 26.0, tw, 40.0, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 7.0)
        c.drawString(tx + 6.0, y_cur + 2.0, f"{fd_it['mark']} ({fd_it['count']} cái) — {sz[0]}x{sz[1]}x{sz[2]}mm")
        c.setFont(f_reg, 6.4)
        c.drawString(tx + 6.0, y_cur - 10.0, f"Thép đáy X: {fd_it['bottom_mesh_x']} | Y: {fd_it['bottom_mesh_y']}")
        c.drawString(tx + 6.0, y_cur - 21.0, f"Bê tông lót B10 d={fd_it.get('lean_concrete_mm', 100)}mm | Neo cọc/cổ: {fd_it.get('starter_anchorage_mm', 640)}mm")
        y_cur -= 44.0

    c.showPage()


def _render_s102_footing_details(c, spec: dict[str, Any], sdet: dict[str, Any], bbs_info: dict[str, Any], f_reg: str, f_bld: str) -> None:
    _draw_struct_tb(c, spec, "S102", "CHI TIẾT MẶT CẮT MÓNG\n& CỔ CỘT ĐIỂN HÌNH", "1 : 25", f_reg, f_bld)
    _draw_prelim_stamp(c, bool(bbs_info.get("approved")), f_reg, f_bld)

    f_list = sdet.get("footing_details") or [{"mark": "M1", "size_mm": [1200, 1200, 450], "bottom_mesh_x": "Ø12a150", "bottom_mesh_y": "Ø12a150", "lean_concrete_mm": 100, "cover_mm": 40}]
    cols_n = min(2, max(1, len(f_list[:2])))
    box_w = (WORK_W - (cols_n - 1) * 18.0) / cols_n
    box_h = WORK_H - 36.0
    sc25 = 72.0 / (25.4 * 25.0)  # 1:25 exact scale (~0.1134 pt/mm)

    for idx_f, fd_it in enumerate(f_list[:2]):
        bx = WORK_X0 + idx_f * (box_w + 18.0)
        by = WORK_Y0
        c.setStrokeColor(colors.HexColor("#94A3B8"))
        c.setLineWidth(0.8)
        c.rect(bx, by, box_w, box_h)

        bw, bl, bh = [float(v) for v in (fd_it.get("size_mm") or [1200, 1200, 450])]
        lean_h = float(fd_it.get("lean_concrete_mm") or 100.0)
        # Keep drawing comfortably inside box (cap visual scale if huge mat/strip)
        sc = min(sc25, (box_w - 140.0) / max(bw + 200.0, 1000.0), 210.0 / max(bh + lean_h + 600.0, 900.0))

        # Section Elevation (top half of quadrant)
        cx_s = bx + box_w * 0.5
        y_base = by + box_h * 0.60
        w_pt, h_pt, l_pt = bw * sc, bh * sc, lean_h * sc
        col_w_pt = 220.0 * sc

        # Lean concrete
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.setStrokeColor(colors.HexColor("#475569"))
        c.rect(cx_s - w_pt * 0.5 - 10.0, y_base - l_pt, w_pt + 20.0, l_pt, fill=1, stroke=1)
        # Stepped footing trapezoid + column stub
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(1.2)
        p = c.beginPath()
        p.moveTo(cx_s - w_pt * 0.5, y_base)
        p.lineTo(cx_s + w_pt * 0.5, y_base)
        p.lineTo(cx_s + w_pt * 0.5, y_base + h_pt * 0.55)
        p.lineTo(cx_s + col_w_pt * 0.5 + 8.0, y_base + h_pt)
        p.lineTo(cx_s + col_w_pt * 0.5, y_base + h_pt + 95.0)
        p.lineTo(cx_s - col_w_pt * 0.5, y_base + h_pt + 95.0)
        p.lineTo(cx_s - col_w_pt * 0.5 - 8.0, y_base + h_pt)
        p.lineTo(cx_s - w_pt * 0.5, y_base + h_pt * 0.55)
        p.close()
        c.drawPath(p, fill=1, stroke=1)

        # Bottom rebar mesh (red) + starter hooks into column
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setLineWidth(1.6)
        cov_pt = 6.0
        c.line(cx_s - w_pt * 0.5 + cov_pt, y_base + cov_pt, cx_s + w_pt * 0.5 - cov_pt, y_base + cov_pt)
        c.line(cx_s - w_pt * 0.5 + cov_pt, y_base + cov_pt, cx_s - w_pt * 0.5 + cov_pt, y_base + h_pt * 0.45)
        c.line(cx_s + w_pt * 0.5 - cov_pt, y_base + cov_pt, cx_s + w_pt * 0.5 - cov_pt, y_base + h_pt * 0.45)
        # Starter L-bars
        for sign_s in (-1.0, 1.0):
            sx = cx_s + sign_s * max(4.0, col_w_pt * 0.35)
            c.line(sx, y_base + cov_pt + 2.0, sx + sign_s * 18.0, y_base + cov_pt + 2.0)
            c.line(sx, y_base + cov_pt + 2.0, sx, y_base + h_pt + 90.0)

        # Bottom Plan view inside lower half
        py_cen = by + box_h * 0.25
        d_pt = bl * sc
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(1.1)
        c.rect(cx_s - w_pt * 0.5, py_cen - d_pt * 0.5, w_pt, d_pt, fill=0, stroke=1)
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setLineWidth(0.6)
        for ni in range(1, 6):
            gx_r = cx_s - w_pt * 0.5 + (w_pt * ni / 6.0)
            gy_r = py_cen - d_pt * 0.5 + (d_pt * ni / 6.0)
            c.line(gx_r, py_cen - d_pt * 0.5 + 4.0, gx_r, py_cen + d_pt * 0.5 - 4.0)
            c.line(cx_s - w_pt * 0.5 + 4.0, gy_r, cx_s + w_pt * 0.5 - 4.0, gy_r)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.rect(cx_s - col_w_pt * 0.5, py_cen - col_w_pt * 0.5, col_w_pt, col_w_pt, fill=1, stroke=0)

        # Dimension & Annotations
        draw_dim_chain(
            c,
            [0.0, bw],
            "x",
            y_base - l_pt - 16.0,
            cx_s - w_pt * 0.5,
            y_base,
            sc,
            f_reg,
        )
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 8.8)
        c.drawCentredString(cx_s, by + box_h - 20.0, f"CHI TIẾT MÓNG {fd_it['mark']} ({int(bw)}×{int(bl)}×{int(bh)}mm) — TL 1:25")
        c.setFont(f_reg, 7.2)
        c.drawString(bx + 14.0, by + 32.0, f"• Thép đáy phương X: {fd_it['bottom_mesh_x']} | Phương Y: {fd_it['bottom_mesh_y']} (Bảo vệ c = {fd_it.get('cover_mm', 40)}mm)")
        c.drawString(bx + 14.0, by + 18.0, f"• Bê tông lót B10 dày {int(lean_h)}mm | Chiều dài neo thép cổ cột: {fd_it.get('starter_anchorage_mm', 640)}mm")

    c.showPage()


def _render_s103_plus_beam_slab_plans(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    bbs_info: dict[str, Any],
    f_reg: str,
    f_bld: str,
) -> list[str]:
    groups = [g for g in group_typical_storeys(spec) if not g.get("is_roof")][:3]
    bm_marks = {(int(d["b_mm"]), int(d["h_mm"])): d["mark"] for d in (sdet.get("beam_details") or [])}
    sl_def = (sdet.get("slab_details") or [{}])[0]
    codes: list[str] = []

    for idx_g, grp in enumerate(groups):
        code = f"S{103 + idx_g}"
        codes.append(code)
        sid = str(grp["rep_id"])
        lbl = str(grp["label"]).upper()
        sc, den, ox, oy = fit_plan_scale(spec, max_h=WORK_H - 36.0)
        _draw_struct_tb(c, spec, code, f"MẶT BẰNG KẾT CẤU DẦM SÀN\n{lbl}", f"1 : {den}", f_reg, f_bld)
        _draw_prelim_stamp(c, bool(bbs_info.get("approved")), f_reg, f_bld)

        draw_plan_underlay(c, spec, sid, ox, oy, sc, f_reg, f_bld, f"MẶT BẰNG DẦM SÀN — {lbl}", den)
        placer = TagPlacer()

        # Slabs + WC cranked drop (-50mm) markers + Shaft void cross
        for sl in spec.get("slabs") or []:
            if sl.get("storey_id") != sid or not sl.get("rect_mm"):
                continue
            sx, sy, sw, sd = [float(v) for v in sl["rect_mm"]]
            th = int(sl.get("thickness_mm") or 120)
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.setStrokeColor(colors.HexColor("#64748B"))
            c.setLineWidth(0.5)
            c.rect(ox + sx * sc, oy + sy * sc, sw * sc, sd * sc, fill=1, stroke=1)
            placer.place_tag(c, ox + (sx + sw * 0.5) * sc, oy + (sy + sd * 0.5) * sc, f"S1 (h={th})", f_bld, 6.2, "#334155")

        for sp in spec.get("spaces") or []:
            if sp.get("storey_id") != sid or not sp.get("rect_mm"):
                continue
            rx, ry, rw, rd = [float(v) for v in sp["rect_mm"]]
            if sp.get("kind") == "wc":
                c.setFillColor(colors.HexColor("#E0F2FE"))
                c.setStrokeColor(colors.HexColor("#0284C7"))
                c.setDash(3, 2)
                c.rect(ox + rx * sc, oy + ry * sc, rw * sc, rd * sc, fill=1, stroke=1)
                c.setDash()
                placer.place_tag(c, ox + (rx + rw * 0.5) * sc, oy + (ry + rd * 0.5) * sc, "SÀN ÂM -50", f_bld, 5.4, "#0369A1")
            elif sp.get("kind") == "void":
                c.setStrokeColor(colors.HexColor("#DC2626"))
                c.line(ox + rx * sc, oy + ry * sc, ox + (rx + rw) * sc, oy + (ry + rd) * sc)
                c.line(ox + rx * sc, oy + (ry + rd) * sc, ox + (rx + rw) * sc, oy + ry * sc)

        # Beams drawn with 2 boundary lines (width bw)
        c.setStrokeColor(colors.HexColor("#1E40AF"))
        for bm in spec.get("beams") or []:
            if bm.get("storey_id") != sid:
                continue
            x1, y1 = float(bm["start_mm"][0]), float(bm["start_mm"][1])
            x2, y2 = float(bm["end_mm"][0]), float(bm["end_mm"][1])
            sz = bm.get("size_mm") or [200, 350]
            bw, bh = int(round(float(sz[0]))), int(round(float(sz[1])))
            yaw = math.atan2(y2 - y1, x2 - x1)
            nx, ny = -math.sin(yaw) * (bw * 0.5) * sc, math.cos(yaw) * (bw * 0.5) * sc
            ax, ay, bx_p, by_p = ox + x1 * sc, oy + y1 * sc, ox + x2 * sc, oy + y2 * sc
            c.setLineWidth(1.0)
            c.line(ax + nx, ay + ny, bx_p + nx, by_p + ny)
            c.line(ax - nx, ay - ny, bx_p - nx, by_p - ny)
            mark_b = bm_marks.get((bw, bh), "D1")
            placer.place_tag(c, 0.5 * (ax + bx_p), 0.5 * (ay + by_p), f"{mark_b} ({bw}x{bh})", f_bld, 5.4, "#1E40AF")

        # Solid Columns on top
        for col in spec.get("columns") or []:
            if col.get("storey_id") != sid:
                continue
            cx_c, cy_c = [float(v) for v in col["center_mm"]]
            cw, cd = [float(v) for v in (col.get("size_mm") or [220, 220])]
            c.setFillColor(colors.HexColor("#0F172A"))
            c.rect(ox + (cx_c - cw * 0.5) * sc, oy + (cy_c - cd * 0.5) * sc, max(3.0, cw * sc), max(3.0, cd * sc), fill=1, stroke=0)

        # Quick slab/beam note at bottom-right
        if sl_def:
            c.setFillColor(colors.HexColor("#334155"))
            c.setFont(f_reg, 7.0)
            c.drawRightString(
                WORK_X1 - 6.0,
                WORK_Y0 + 6.0,
                f"Sàn S1 (h={sl_def.get('thickness_mm', 120)}mm): Thép lớp dưới {sl_def.get('bottom_mesh', 'Ø10a150')} | Mũ gối {sl_def.get('top_support_mesh', 'Ø10a150')} | WC hạ cốt {sl_def.get('wc_drop_mm', -50)}mm",
            )
        c.showPage()
    return codes


def _render_s106_columns_and_s107_beams(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    bbs_info: dict[str, Any],
    sheet_codes: list[str],
    f_reg: str,
    f_bld: str,
) -> None:
    # S106: Column Reinforcement Details
    code_c = "S106"
    sheet_codes.append(code_c)
    _draw_struct_tb(c, spec, code_c, "CHI TIẾT BỐ TRÍ THÉP CỘT\n(MẶT CẮT NGANG & NỐI CỘT)", "1 : 20", f_reg, f_bld)
    _draw_prelim_stamp(c, bool(bbs_info.get("approved")), f_reg, f_bld)

    cols_d = sdet.get("column_details") or [{"mark": "C1", "size_mm": [220, 220], "count": 8, "longitudinal": "4Ø16", "bar_count": 4, "stirrup_zone_end": "Ø8a100", "stirrup_zone_mid": "Ø8a200", "lap_length_mm": 640}]
    n_c = min(3, max(1, len(cols_d)))
    card_w = (WORK_W - (n_c - 1) * 16.0) / n_c
    card_h = WORK_H - 34.0
    for idx_c, cd_it in enumerate(cols_d[:3]):
        bx = WORK_X0 + idx_c * (card_w + 16.0)
        by = WORK_Y0
        c.setStrokeColor(colors.HexColor("#94A3B8"))
        c.rect(bx, by, card_w, card_h)

        cx_mid = bx + card_w * 0.5
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 9.0)
        bx_mm, hy_mm = [int(v) for v in (cd_it.get("size_mm") or [220, 220])[:2]]
        c.drawCentredString(cx_mid, by + card_h - 20.0, f"CỘT {cd_it['mark']} ({bx_mm}×{hy_mm}mm) — SL: {cd_it.get('count', 1)}")

        # Cross section at top half
        sec_s = min(130.0 / max(bx_mm, hy_mm, 150), 0.55)
        rw_pt, rh_pt = bx_mm * sec_s, hy_mm * sec_s
        sy_top = by + card_h * 0.68
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(1.2)
        c.rect(cx_mid - rw_pt * 0.5, sy_top - rh_pt * 0.5, rw_pt, rh_pt, fill=1, stroke=1)
        # Stirrup loop + 135 hook
        off = 8.0
        c.setStrokeColor(colors.HexColor("#2563EB"))
        c.setLineWidth(1.1)
        c.roundRect(cx_mid - rw_pt * 0.5 + off, sy_top - rh_pt * 0.5 + off, max(12.0, rw_pt - 2 * off), max(12.0, rh_pt - 2 * off), 3.0, fill=0, stroke=1)
        # Corner & side longitudinal bars
        nb = int(cd_it.get("bar_count") or 4)
        pts_bars = [
            (cx_mid - rw_pt * 0.5 + off + 3, sy_top - rh_pt * 0.5 + off + 3),
            (cx_mid + rw_pt * 0.5 - off - 3, sy_top - rh_pt * 0.5 + off + 3),
            (cx_mid + rw_pt * 0.5 - off - 3, sy_top + rh_pt * 0.5 - off - 3),
            (cx_mid - rw_pt * 0.5 + off + 3, sy_top + rh_pt * 0.5 - off - 3),
        ]
        if nb >= 6:
            pts_bars.extend([(cx_mid, sy_top - rh_pt * 0.5 + off + 3), (cx_mid, sy_top + rh_pt * 0.5 - off - 3)])
        if nb >= 8:
            pts_bars.extend([(cx_mid - rw_pt * 0.5 + off + 3, sy_top), (cx_mid + rw_pt * 0.5 - off - 3, sy_top)])
        c.setFillColor(colors.HexColor("#DC2626"))
        for rx_b, ry_b in pts_bars[:nb]:
            c.circle(rx_b, ry_b, 3.2, fill=1, stroke=0)

        # Vertical splice elevation diagram at bottom half
        ey0, ey1 = by + 76.0, by + card_h * 0.48
        c.setStrokeColor(colors.HexColor("#334155"))
        c.setLineWidth(1.0)
        c.rect(cx_mid - 28.0, ey0, 56.0, ey1 - ey0)
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setLineWidth(1.6)
        c.line(cx_mid - 20.0, ey0 + 4.0, cx_mid - 20.0, ey1 - 4.0)
        c.line(cx_mid + 20.0, ey0 + 4.0, cx_mid + 20.0, ey1 - 4.0)
        # Stirrup zones
        c.setStrokeColor(colors.HexColor("#2563EB"))
        c.setLineWidth(0.75)
        n_st = 14
        for si in range(n_st):
            ys = ey0 + 10.0 + ((ey1 - ey0 - 20.0) * si / max(1, n_st - 1))
            c.line(cx_mid - 22.0, ys, cx_mid + 22.0, ys)

        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_reg, 7.0)
        c.drawString(bx + 12.0, by + 48.0, f"• Thép chủ dọc: {cd_it['longitudinal']} ({sdet.get('steel_grade', 'CB400-V')})")
        c.drawString(bx + 12.0, by + 34.0, f"• Thép đai: Vùng nối {cd_it['stirrup_zone_end']} | Vùng giữa {cd_it['stirrup_zone_mid']}")
        c.drawString(bx + 12.0, by + 20.0, f"• Chiều dài nối chồng cột L_lap >= {cd_it.get('lap_length_mm', 640)}mm")
    c.showPage()

    # S107: Beam Longitudinal Elevation + Support & Midspan Cross-Sections
    code_b = "S107"
    sheet_codes.append(code_b)
    _draw_struct_tb(c, spec, code_b, "CHI TIẾT DẦM CHÍNH / PHỤ\n(MẶT CẮT DỌC & MẶT CẮT 1-1, 2-2)", "1 : 25 / 1 : 20", f_reg, f_bld)
    _draw_prelim_stamp(c, bool(bbs_info.get("approved")), f_reg, f_bld)

    beams_d = sdet.get("beam_details") or [{"mark": "D1", "b_mm": 200, "h_mm": 350, "max_span_mm": 4000, "count": 4, "top_support_total": "2Ø16 + 1Ø16", "bot_midspan_total": "2Ø16", "stirrup_end": "2Ø8a100", "stirrup_mid": "2Ø8a200"}]
    rows_b = min(2, max(1, len(beams_d)))
    slot_h = (WORK_H - 36.0) / rows_b
    for idx_b, bd_it in enumerate(beams_d[:2]):
        by = WORK_Y1 - 24.0 - (idx_b + 1) * slot_h
        c.setStrokeColor(colors.HexColor("#94A3B8"))
        c.rect(WORK_X0, by, WORK_W, slot_h - 8.0)

        bw_m, bh_m = int(bd_it.get("b_mm") or 200), int(bd_it.get("h_mm") or 350)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 8.8)
        c.drawString(WORK_X0 + 12.0, by + slot_h - 26.0, f"DẦM {bd_it['mark']} ({bw_m}×{bh_m}mm) — Nhịp max {bd_it.get('max_span_mm', 4000)}mm | SL: {bd_it.get('count', 1)}")

        # Left 58%: Longitudinal beam elevation across column supports
        lx0, lx1 = WORK_X0 + 28.0, WORK_X0 + WORK_W * 0.56
        ly_bot, ly_top = by + 76.0, by + 132.0
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#0F172A"))
        c.setLineWidth(1.2)
        c.rect(lx0, ly_bot, lx1 - lx0, ly_top - ly_bot, fill=1, stroke=1)
        # Support columns hatched at ends and mid
        c.setFillColor(colors.HexColor("#CBD5E1"))
        for col_x in (lx0 - 10.0, (lx0 + lx1) * 0.5 - 10.0, lx1 - 10.0):
            c.rect(col_x, ly_bot - 22.0, 20.0, ly_top - ly_bot + 44.0, fill=1, stroke=1)

        # Continuous top & bottom main bars (red) + support top extra L/4 (amber)
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.setLineWidth(1.8)
        c.line(lx0 - 4.0, ly_top - 6.0, lx1 + 4.0, ly_top - 6.0)
        c.line(lx0 - 4.0, ly_bot + 6.0, lx1 + 4.0, ly_bot + 6.0)
        span_len_pt = (lx1 - lx0) * 0.5
        c.setStrokeColor(colors.HexColor("#D97706"))
        c.setLineWidth(1.5)
        # Support negative bars extending L/4
        c.line(lx0, ly_top - 11.0, lx0 + span_len_pt * 0.28, ly_top - 11.0)
        c.line(lx0 + span_len_pt - span_len_pt * 0.28, ly_top - 11.0, lx0 + span_len_pt + span_len_pt * 0.28, ly_top - 11.0)
        c.line(lx1 - span_len_pt * 0.28, ly_top - 11.0, lx1, ly_top - 11.0)

        # Right 38%: Two cross-sections 1-1 (Support) and 2-2 (Midspan)
        for s_i, (sec_lbl, top_lbl) in enumerate((("MẶT CẮT 1-1 (GỐI)", bd_it["top_support_total"]), ("MẶT CẮT 2-2 (NHỊP)", bd_it["top_continuous"]))):
            sx_c = WORK_X0 + WORK_W * (0.68 + s_i * 0.16)
            sy_c = by + 76.0
            sw_s, sh_s = 54.0, min(92.0, max(62.0, 54.0 * (bh_m / max(150, bw_m))))
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.setStrokeColor(colors.HexColor("#0F172A"))
            c.setLineWidth(1.1)
            c.rect(sx_c, sy_c, sw_s, sh_s, fill=1, stroke=1)
            c.setStrokeColor(colors.HexColor("#2563EB"))
            c.rect(sx_c + 6.0, sy_c + 6.0, sw_s - 12.0, sh_s - 12.0, fill=0, stroke=1)
            c.setFillColor(colors.HexColor("#DC2626"))
            for bx_p in (sx_c + 9.0, sx_c + sw_s - 9.0):
                c.circle(bx_p, sy_c + sh_s - 9.0, 3.0, fill=1, stroke=0)
                c.circle(bx_p, sy_c + 9.0, 3.0, fill=1, stroke=0)
            if s_i == 0:
                c.circle(sx_c + sw_s * 0.5, sy_c + sh_s - 9.0, 3.0, fill=1, stroke=0)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bld, 6.8)
            c.drawCentredString(sx_c + sw_s * 0.5, sy_c - 14.0, sec_lbl)
            c.setFont(f_reg, 6.2)
            c.drawCentredString(sx_c + sw_s * 0.5, sy_c - 25.0, f"Trên: {top_lbl}")

        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_reg, 7.2)
        c.drawString(WORK_X0 + 14.0, by + 36.0, f"• Thép trên gối: {bd_it['top_support_total']} | Thép dưới nhịp: {bd_it['bot_midspan_total']} | Đai gối/nhịp: {bd_it['stirrup_end']} / {bd_it['stirrup_mid']}")
        c.drawString(WORK_X0 + 14.0, by + 20.0, f"• Nội lực kiểm tra sơ bộ (TCVN 5574): M_goi = {bd_it.get('m_sup_knm', 0)} kNm | M_nhip = {bd_it.get('m_span_knm', 0)} kNm | Q_cap = {bd_it.get('q_cap_kn', 0)} kN")
    c.showPage()


def _render_s108_slab_and_s109_stair(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    bbs_info: dict[str, Any],
    sheet_codes: list[str],
    f_reg: str,
    f_bld: str,
) -> None:
    # S108: Slab 2-Way Mesh + Cranked WC -50mm Detail
    code_s = "S108"
    sheet_codes.append(code_s)
    _draw_struct_tb(c, spec, code_s, "CHI TIẾT BỐ TRÍ THÉP SÀN 2 LỚP\n& SÀN ÂM WC HẠ CỐT -50MM", "1 : 20", f_reg, f_bld)
    _draw_prelim_stamp(c, bool(bbs_info.get("approved")), f_reg, f_bld)

    sl_d = (sdet.get("slab_details") or [{"thickness_mm": 120, "design_span_mm": 3500, "bottom_mesh": "Ø10a150", "top_support_mesh": "Ø10a150", "top_extend_mm": 875, "wc_drop_mm": -50, "cover_mm": 15}])[0]
    y_s = WORK_Y0 + WORK_H * 0.42
    sx0, sx1 = WORK_X0 + 60.0, WORK_X1 - 60.0
    # Left normal slab + Right WC dropped -50mm step across beam
    bx_mid = WORK_X0 + WORK_W * 0.62
    c.setFillColor(colors.HexColor("#F1F5F9"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.2)
    c.rect(sx0, y_s, bx_mid - sx0, 56.0, fill=1, stroke=1)
    c.rect(bx_mid, y_s - 76.0, 52.0, 132.0, fill=1, stroke=1)  # Beam at WC border
    c.rect(bx_mid + 52.0, y_s - 22.0, sx1 - bx_mid - 52.0, 52.0, fill=1, stroke=1)  # WC dropped slab (-50mm)

    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.6)
    c.line(sx0 + 10.0, y_s + 10.0, bx_mid + 44.0, y_s + 10.0)  # Bottom mesh continuous
    c.line(bx_mid + 8.0, y_s - 12.0, sx1 - 10.0, y_s - 12.0)  # Dropped slab bottom mesh
    c.setStrokeColor(colors.HexColor("#2563EB"))
    c.line(sx0 + 10.0, y_s + 46.0, sx0 + (bx_mid - sx0) * 0.35, y_s + 46.0)  # Top support hat L/4
    c.line(bx_mid - (bx_mid - sx0) * 0.30, y_s + 46.0, bx_mid + 44.0, y_s + 46.0)

    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 8.8)
    c.drawString(sx0, y_s + 86.0, f"CHI TIẾT MẶT CẮT THÉP SÀN ĐIỂN HÌNH S1 (h={sl_d.get('thickness_mm', 120)}mm) & SÀN ÂM KHU VỆ SINH (-50mm)")
    c.setFont(f_reg, 7.6)
    c.drawString(sx0, y_s - 115.0, f"• Thép lớp dưới chạy suốt 2 phương: {sl_d.get('bottom_mesh', 'Ø10a150')} | Chiều dày lớp bê tông bảo vệ sàn: {sl_d.get('cover_mm', 15)}mm.")
    c.drawString(sx0, y_s - 134.0, f"• Thép mũ gối lớp trên: {sl_d.get('top_support_mesh', 'Ø10a150')}, vươn khỏi mép dầm đoạn L/4 >= {sl_d.get('top_extend_mm', 875)}mm (kê con kê H15/H20).")
    c.drawString(sx0, y_s - 153.0, f"• Sàn âm WC hạ cốt {sl_d.get('wc_drop_mm', -50)}mm: Thép lớp trên/dưới neo thẳng vào dầm biên d >= 35d, chống thấm cổ ống PVC trước khi đổ bù.")
    c.showPage()

    # S109: Staircase Reinforcement Detail
    code_st = "S109"
    sheet_codes.append(code_st)
    _draw_struct_tb(c, spec, code_st, "CHI TIẾT BỐ TRÍ THÉP\nCẦU THANG BỘ BTCT", "1 : 25", f_reg, f_bld)
    _draw_prelim_stamp(c, bool(bbs_info.get("approved")), f_reg, f_bld)

    ox_st, oy_st = WORK_X0 + 80.0, WORK_Y0 + 110.0
    c.setFillColor(colors.HexColor("#F1F5F9"))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.2)
    # Waist slab + steps + top landing
    p_st = c.beginPath()
    p_st.moveTo(ox_st, oy_st)
    p_st.lineTo(ox_st + 80.0, oy_st)
    n_steps = 9
    dx_s, dy_s = 38.0, 26.0
    for si in range(n_steps):
        x_cur = ox_st + 80.0 + si * dx_s
        y_cur = oy_st + 36.0 + si * dy_s
        p_st.lineTo(x_cur, y_cur)
        p_st.lineTo(x_cur + dx_s, y_cur)
    top_x = ox_st + 80.0 + n_steps * dx_s
    top_y = oy_st + 36.0 + n_steps * dy_s
    p_st.lineTo(top_x + 170.0, top_y)
    p_st.lineTo(top_x + 170.0, top_y - 42.0)
    p_st.lineTo(top_x - 8.0, top_y - 42.0)
    p_st.lineTo(ox_st + 66.0, oy_st - 18.0)
    p_st.lineTo(ox_st, oy_st - 18.0)
    p_st.close()
    c.drawPath(p_st, fill=1, stroke=1)

    # Anti-pullout crossed corner detail at landing throat (keeps bars strictly inside concrete soffit/top)
    c.setStrokeColor(colors.HexColor("#DC2626"))
    c.setLineWidth(1.6)
    c.line(ox_st + 12.0, oy_st - 10.0, ox_st + 66.0, oy_st - 10.0)
    c.line(ox_st + 66.0, oy_st - 10.0, top_x + 48.0, top_y - 10.0)
    c.line(top_x - 36.0, top_y - 34.0, top_x + 160.0, top_y - 34.0)
    c.line(top_x - 36.0, top_y - 34.0, top_x - 110.0, top_y - 34.0 - 74.0 * (dy_s / dx_s))
    c.setStrokeColor(colors.HexColor("#2563EB"))
    c.line(ox_st + 12.0, oy_st - 10.0, ox_st + 66.0, oy_st + 24.0)
    c.line(ox_st + 66.0, oy_st + 24.0, ox_st + 210.0, oy_st + 24.0 + 144.0 * (dy_s / dx_s))

    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 9.0)
    c.drawString(ox_st, oy_st + 315.0, "CHI TIẾT MẶT CẮT DỌC & BỐ TRÍ THÉP BẢN THANG BTCT (CẮT TẠI GÓC LÕM CHIẾU NGHỈ)")
    c.setFont(f_reg, 7.6)
    c.drawString(ox_st, oy_st - 46.0, "• Bề dày bản thang h = 120..140mm | Thép chịu lực chính phương dọc: Ø12a150 | Thép phân bố ngang: Ø8a200.")
    c.drawString(ox_st, oy_st - 64.0, "• BẮT BUỘC đặt chéo thép bụng bản thang lên lớp trên dầm chiếu nghỉ (>= 35d) để chống lực bung góc lõm chiếu nghỉ.")
    c.showPage()


def _render_s110_schedule_and_bbs(
    c,
    spec: dict[str, Any],
    sdet: dict[str, Any],
    qto_data: dict[str, Any] | None,
    bbs_info: dict[str, Any],
    sheet_codes: list[str],
    f_reg: str,
    f_bld: str,
) -> None:
    code_sch = "S110"
    sheet_codes.append(code_sch)
    _draw_struct_tb(c, spec, code_sch, "BẢNG THỐNG KÊ CỐT THÉP (BBS)\n& BÊ TÔNG KẾT CẤU TCVN 5574", "Bảng", f_reg, f_bld)
    is_app = bool(bbs_info.get("approved"))
    _draw_prelim_stamp(c, is_app, f_reg, f_bld)

    # Top table: Concrete & Formwork quantities from QTO + Member Section Summary
    ty = WORK_Y1 - 44.0
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(WORK_X0, ty, WORK_W, 20.0, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 7.8)
    c.drawString(WORK_X0 + 8.0, ty + 6.0, "1. TỔNG HỢP CẤU KIỆN KẾT CẤU SƠ BỘ & KHỐI LƯỢNG BÊ TÔNG (ĐỒNG BỘ QTO/BOQ)")

    rows_top: list[tuple[str, str, str, str]] = []
    for d in (sdet.get("footing_details") or [])[:3]:
        sz = d.get("size_mm") or [1200, 1200, 450]
        rows_top.append((d["mark"], f"Móng BTCT {sz[0]}x{sz[1]}x{sz[2]}mm ({d['count']} cái)", f"Đáy X:{d['bottom_mesh_x']} Y:{d['bottom_mesh_y']}", str(d["count"])))
    for d in (sdet.get("column_details") or [])[:3]:
        sz = d.get("size_mm") or [220, 220]
        rows_top.append((d["mark"], f"Cột BTCT {sz[0]}x{sz[1]}mm ({d['count']} vị trí)", f"Dọc {d['longitudinal']} | Đai {d['stirrup_zone_end']}", str(d["count"])))
    for d in (sdet.get("beam_details") or [])[:3]:
        rows_top.append((d["mark"], f"Dầm BTCT {d['b_mm']}x{d['h_mm']}mm ({d['count']} đoạn)", f"Trên {d['top_support_total']} | Dưới {d['bot_midspan_total']}", str(d["count"])))

    y_cur = ty - 17.0
    for idx_r, (mk, desc, rbar, qty) in enumerate(rows_top):
        c.setFillColor(colors.HexColor("#FFFFFF" if idx_r % 2 == 0 else "#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.rect(WORK_X0, y_cur, WORK_W, 17.0, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 6.8)
        c.drawString(WORK_X0 + 8.0, y_cur + 5.0, mk)
        c.setFont(f_reg, 6.8)
        c.drawString(WORK_X0 + 62.0, y_cur + 5.0, desc)
        c.drawString(WORK_X0 + 420.0, y_cur + 5.0, rbar)
        c.drawRightString(WORK_X1 - 10.0, y_cur + 5.0, qty)
        y_cur -= 17.0

    # Bottom panel: Strict `Null != 0` Approved BBS Table OR Preliminary Notice
    y_bbs = y_cur - 22.0
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(WORK_X0, y_bbs, WORK_W, 20.0, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 7.8)
    c.drawString(WORK_X0 + 8.0, y_bbs + 6.0, "2. BẢNG THỐNG KÊ CỐT THÉP (BBS) — TỐI ƯU CẮT THÉP CÂY 11,700MM")

    if is_app:
        hdr_y = y_bbs - 17.0
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.setStrokeColor(colors.HexColor("#334155"))
        c.rect(WORK_X0, hdr_y, WORK_W, 17.0, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 6.6)
        for hx, htxt in (
            (WORK_X0 + 8, "Số hiệu"),
            (WORK_X0 + 82, "Cấu kiện"),
            (WORK_X0 + 185, "Mác thép"),
            (WORK_X0 + 275, "Đường kính"),
            (WORK_X0 + 360, "Chiều dài cắt (mm)"),
            (WORK_X0 + 490, "Số thanh"),
            (WORK_X0 + 575, "Tổng dài (m)"),
            (WORK_X0 + 685, "Khối lượng (kg)"),
        ):
            c.drawString(hx, hdr_y + 5.0, htxt)

        ry = hdr_y - 16.0
        for idx_b, bar in enumerate((bbs_info.get("bars") or [])[:16]):
            if ry < WORK_Y0 + 36.0:
                break
            c.setFillColor(colors.HexColor("#FFFFFF" if idx_b % 2 == 0 else "#F8FAFC"))
            c.setStrokeColor(colors.HexColor("#CBD5E1"))
            c.rect(WORK_X0, ry, WORK_W, 16.0, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_reg, 6.6)
            c.drawString(WORK_X0 + 8, ry + 5.0, str(bar.get("bar_mark", "")))
            c.drawString(WORK_X0 + 82, ry + 5.0, str(bar.get("member_id", "")))
            c.drawString(WORK_X0 + 185, ry + 5.0, str(bar.get("grade", "")))
            c.drawString(WORK_X0 + 275, ry + 5.0, f"Ø{bar.get('diameter_mm', '')}")
            c.drawString(WORK_X0 + 360, ry + 5.0, f"{bar.get('cut_length_mm', 0):.0f}")
            c.drawString(WORK_X0 + 490, ry + 5.0, str(bar.get("count", 0)))
            c.drawString(WORK_X0 + 575, ry + 5.0, f"{bar.get('total_length_m', 0):.2f}")
            c.drawString(WORK_X0 + 685, ry + 5.0, f"{bar.get('mass_kg', 0):.2f}")
            ry -= 16.0

        c.setFillColor(colors.HexColor("#14532D"))
        c.setFont(f_bld, 7.6)
        c.drawString(
            WORK_X0 + 8.0,
            WORK_Y0 + 14.0,
            f"Kỹ sư phê duyệt: {bbs_info.get('approver_name')} ({bbs_info.get('approval_id')}) | Tổng thép ròng: {bbs_info.get('total_net_mass_kg', 0):.1f} kg | Thép mua 11.7m: {bbs_info.get('total_purchased_stock_mass_kg', 0):.1f} kg",
        )
    else:
        msg_y = y_bbs - 96.0
        c.setFillColor(colors.HexColor("#FEF2F2"))
        c.setStrokeColor(colors.HexColor("#DC2626"))
        c.rect(WORK_X0, msg_y, WORK_W, 88.0, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#991B1B"))
        c.setFont(f_bld, 8.6)
        c.drawString(WORK_X0 + 14.0, msg_y + 62.0, "CHƯA CÓ BẢNG THỐNG KÊ CỐT THÉP PHÊ DUYỆT (UNSPECIFIED_NEED_ENGINEER_BBS — NULL != 0)")
        c.setFont(f_reg, 7.6)
        c.drawString(WORK_X0 + 14.0, msg_y + 42.0, "• Hệ thống tuyệt đối không tự bịa khối lượng thép thi công khi chưa có chữ ký của Kỹ sư Kết cấu hành nghề.")
        c.drawString(WORK_X0 + 14.0, msg_y + 24.0, "• Xuất file `structure_handoff_template.csv` để Kỹ sư kiểm toán trên ETABS/SAP2000 và nhập lại `approved_rebar_schedule`.")

    c.showPage()


def render_structural_discipline(
    c,
    spec: dict[str, Any],
    qto_data: dict[str, Any] | None,
    est_data: dict[str, Any] | None,
    f_reg: str,
    f_bld: str,
) -> list[str]:
    """Render all Structural Shop-Drawing sheets (`S100–S110`) and return sheet code list."""
    del est_data
    sdet = spec.get("structural_detailing") or {}
    bbs_info = compute_approved_bbs(spec)
    groups = [g for g in group_typical_storeys(spec) if not g.get("is_roof")][:3]

    beam_slab_codes = [(f"S{103 + i}", f"Mặt bằng dầm sàn — {g['label']}") for i, g in enumerate(groups)]
    toc_rows = [
        ("S100", "Bìa, Danh mục & Ghi chú TCVN 5574"),
        ("S101", "Mặt bằng móng, cổ cột & giằng"),
        ("S102", "Chi tiết mặt cắt móng (1:25)"),
        *beam_slab_codes,
        ("S106", "Chi tiết bố trí thép cột"),
        ("S107", "Chi tiết dầm chính/phụ 1-1, 2-2"),
        ("S108", "Chi tiết thép sàn & sàn âm WC"),
        ("S109", "Chi tiết thép cầu thang BTCT"),
        ("S110", "Bảng thống kê cốt thép BBS & BTCT"),
    ]

    _render_s100_notes_plus_toc(c, spec, sdet, bbs_info, toc_rows, f_reg, f_bld)
    _render_s101_foundation_plan(c, spec, sdet, bbs_info, f_reg, f_bld)
    _render_s102_footing_details(c, spec, sdet, bbs_info, f_reg, f_bld)
    plan_codes = _render_s103_plus_beam_slab_plans(c, spec, sdet, bbs_info, f_reg, f_bld)
    _render_s106_columns_and_s107_beams(c, spec, sdet, bbs_info, plan_codes, f_reg, f_bld)
    _render_s108_slab_and_s109_stair(c, spec, sdet, bbs_info, plan_codes, f_reg, f_bld)
    _render_s110_schedule_and_bbs(c, spec, sdet, qto_data, bbs_info, plan_codes, f_reg, f_bld)

    return ["S100", "S101", "S102"] + plan_codes


__all__ = ["render_structural_discipline"]
