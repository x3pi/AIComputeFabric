"""Shared A3 Landscape canvas primitives, underlay plans, smart callout placement & scale helpers."""
from __future__ import annotations

import math
from typing import Any

from reportlab.lib import colors

from ..drawings_2d import stair_plan_parts, wrap_text_lines_pdf
from ..sheet_scale import draw_scale_bar, scale_label, snap_scale

PW = 1190.55
PH = 841.89
TB_X = PW - 253.0
WORK_X0 = 42.0
WORK_X1 = TB_X - 18.0
WORK_Y0 = 48.0
WORK_Y1 = PH - 46.0
WORK_W = WORK_X1 - WORK_X0
WORK_H = WORK_Y1 - WORK_Y0


def draw_mep_title_block(
    c,
    spec: dict[str, Any],
    sheet_code: str,
    sheet_title: str,
    scale_str: str,
    f_reg: str,
    f_bld: str,
    discipline_badge: str = "HỒ SƠ KỸ THUẬT MEP (TCVN)",
) -> None:
    """Draw a crisp engineering A3 Landscape frame and right-hand Vietnamese BIM title block."""
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.5)
    c.rect(24, 24, PW - 48, PH - 48)
    c.setLineWidth(0.7)
    c.rect(28, 28, PW - 56, PH - 56)

    c.setLineWidth(1.1)
    c.line(TB_X, 28, TB_X, PH - 28)

    # Top brand header
    c.setFillColor(colors.HexColor("#EFF6FF"))
    c.rect(TB_X + 3, PH - 110, 222, 79, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#1D4ED8"))
    c.setFont(f_bld, 10.5)
    c.drawString(TB_X + 12, PH - 50, "AI ARCHITECT · OPENBIM")
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 7.6)
    c.drawString(TB_X + 12, PH - 66, discipline_badge)
    c.setFont(f_reg, 6.8)
    c.drawString(TB_X + 12, PH - 80, "Chuẩn TCVN 9206 · TCVN 4513/4474 · TCVN 5687")
    c.drawString(TB_X + 12, PH - 94, "Đơn vị kích thước bản vẽ: milimét (mm)")

    # Revision grid lines
    y_divs = [PH - 112, PH - 178, PH - 268, PH - 365, 250, 145, 76]
    c.setStrokeColor(colors.HexColor("#334155"))
    c.setLineWidth(0.75)
    for yl in y_divs:
        c.line(TB_X, yl, PW - 28, yl)

    # Revision header block
    c.setFont(f_bld, 6.8)
    c.drawString(TB_X + 10, PH - 126, "STT")
    c.drawString(TB_X + 42, PH - 126, "NỘI DUNG PHÁT HÀNH")
    c.drawString(TB_X + 168, PH - 126, "NGÀY")
    c.line(TB_X, PH - 132, PW - 28, PH - 132)
    c.setFont(f_reg, 6.6)
    c.drawString(TB_X + 12, PH - 146, "01")
    c.drawString(TB_X + 42, PH - 146, "Hồ sơ thi công MEP E/M/P")
    c.drawString(TB_X + 164, PH - 146, "Auto-BIM")

    # Project Name
    c.setFont(f_bld, 7.5)
    c.setFillColor(colors.HexColor("#475569"))
    c.drawString(TB_X + 10, PH - 194, "CÔNG TRÌNH / PROJECT:")
    c.setFillColor(colors.HexColor("#0F172A"))
    proj_lines = wrap_text_lines_pdf(str(spec.get("name") or "CÔNG TRÌNH KIẾN TRÚC").upper(), f_bld, 8.6, 206.0, max_lines=3)
    c.setFont(f_bld, 8.6)
    for li, line in enumerate(proj_lines):
        c.drawString(TB_X + 10, PH - 210 - li * 13, line)
    c.setFont(f_reg, 7.0)
    c.drawString(TB_X + 10, PH - 256, f"Mã hồ sơ: {spec.get('project_id', 'ARCH-001')}")

    # Site / Owner metadata
    site = spec.get("site") or {}
    c.setFont(f_bld, 7.5)
    c.setFillColor(colors.HexColor("#475569"))
    c.drawString(TB_X + 10, PH - 284, "THÔNG SỐ KHU ĐẤT & QUY MÔ:")
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_reg, 7.2)
    occ_cnt = len([s for s in (spec.get("storeys") or []) if not s.get("is_roof")])
    c.drawString(TB_X + 10, PH - 300, f"• Kích thước: {int(site.get('width_mm', 5000))} × {int(site.get('depth_mm', 15000))} mm")
    c.drawString(TB_X + 10, PH - 314, f"• Số tầng nổi: {occ_cnt} tầng")
    c.drawString(TB_X + 10, PH - 328, "• Chủ trì MEP: AI Architect Engine")
    c.drawString(TB_X + 10, PH - 342, "• Thiết kế / Kiểm tra: OpenBIM Auto-QA")

    # Sheet Title
    c.setFont(f_bld, 7.5)
    c.setFillColor(colors.HexColor("#475569"))
    c.drawString(TB_X + 10, 232, "TÊN BẢN VẼ / SHEET NAME:")
    c.setFillColor(colors.HexColor("#0F172A"))
    t_lines = []
    for raw_part in str(sheet_title or "").split("\n"):
        t_lines.extend(wrap_text_lines_pdf(raw_part.strip(), f_bld, 9.2, 206.0, max_lines=2))
    c.setFont(f_bld, 9.2)
    for ti, tl in enumerate(t_lines[:4]):
        c.drawString(TB_X + 10, 212 - ti * 14, tl)

    # Bottom Approval + Sheet Code + Scale cells
    c.setFont(f_reg, 7.2)
    c.drawString(TB_X + 10, 130, "Chủ trì MEP: AI Architect")
    c.drawString(TB_X + 10, 114, "Thể hiện: Auto Shop-Drawing")
    c.drawString(TB_X + 10, 98, "Trạng thái: Đồng bộ IFC4 & BOQ")

    c.line(TB_X + 115, 28, TB_X + 115, 76)
    c.setFont(f_bld, 6.8)
    c.setFillColor(colors.HexColor("#475569"))
    c.drawString(TB_X + 10, 62, "KÝ HIỆU:")
    c.drawString(TB_X + 123, 62, "TỶ LỆ:")
    c.setFillColor(colors.HexColor("#1D4ED8"))
    c.setFont(f_bld, 15.0)
    c.drawCentredString(TB_X + 58, 38, sheet_code)
    c.setFillColor(colors.HexColor("#0F172A"))
    sc_fs = 10.5 if len(scale_str) <= 10 else 8.4
    c.setFont(f_bld, sc_fs)
    c.drawCentredString(TB_X + 170, 40, scale_str)


def draw_section_cover_sheet(
    c,
    spec: dict[str, Any],
    code: str,
    section_title: str,
    toc_rows: list[tuple[str, str]],
    f_reg: str,
    f_bld: str,
) -> None:
    """Draw a section divider sheet (`PHẦN ĐIỆN`, `PHẦN ĐIỀU HÒA THÔNG GIÓ`, `PHẦN CẤP THOÁT NƯỚC`) with TOC."""
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.4)
    c.rect(24, 24, PW - 48, PH - 48)
    c.setLineWidth(0.6)
    c.rect(28, 28, PW - 56, PH - 56)

    # Full-width horizontal black banner
    band_y = 335.0
    c.setFillColor(colors.HexColor("#0F172A"))
    c.rect(28, band_y, PW - 56, 22.0, fill=1, stroke=0)

    tw = c.stringWidth(section_title, f_bld, 24.0) + 32.0
    box_x = PW - 80.0 - tw
    c.setFillColor(colors.white)
    c.rect(box_x, band_y - 6.0, tw, 36.0, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 24.0)
    c.drawString(box_x + 16.0, band_y + 2.0, section_title)

    # Multi-column Table of Contents below banner
    n_cols = 2 if len(toc_rows) <= 16 else 3
    per_col = math.ceil(len(toc_rows) / n_cols)
    col_w = 340.0 if n_cols == 2 else 280.0
    gap = 26.0
    total_w = n_cols * col_w + (n_cols - 1) * gap
    start_x = (PW - total_w) * 0.5
    top_y = band_y - 36.0
    row_h = 18.0

    for ci in range(n_cols):
        chunk = toc_rows[ci * per_col : (ci + 1) * per_col]
        if not chunk:
            continue
        cx = start_x + ci * (col_w + gap)
        # Table header
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.setStrokeColor(colors.HexColor("#334155"))
        c.setLineWidth(0.75)
        c.rect(cx, top_y, col_w, 22.0, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 8.2)
        c.drawCentredString(cx + col_w * 0.5, top_y + 7.0, f"DANH MỤC BẢN VẼ {section_title}")

        hdr_y = top_y - 18.0
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.rect(cx, hdr_y, col_w, 18.0, fill=1, stroke=1)
        c.line(cx + 68.0, hdr_y, cx + 68.0, hdr_y + 18.0)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 7.2)
        c.drawCentredString(cx + 34.0, hdr_y + 5.5, "SỐ HIỆU")
        c.drawString(cx + 76.0, hdr_y + 5.5, "TÊN BẢN VẼ")

        for ri, (scode, stitle) in enumerate(chunk):
            ry = hdr_y - (ri + 1) * row_h
            c.setFillColor(colors.white if ri % 2 == 0 else colors.HexColor("#F8FAFC"))
            c.rect(cx, ry, col_w, row_h, fill=1, stroke=1)
            c.line(cx + 68.0, ry, cx + 68.0, ry + row_h)
            c.setFillColor(colors.HexColor("#1D4ED8"))
            c.setFont(f_bld, 7.2)
            c.drawCentredString(cx + 34.0, ry + 5.5, scode)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_reg, 7.1)
            c.drawString(cx + 76.0, ry + 5.5, stitle[:42])

    c.setFont(f_reg, 7.8)
    c.setFillColor(colors.HexColor("#475569"))
    c.drawString(48.0, 44.0, f"Dự án: {spec.get('name', 'AI Architect')} · Tập bản vẽ: {code} ({section_title})")
    c.showPage()


def _storey_layout_signature(spec: dict[str, Any], sid: str) -> tuple[Any, ...]:
    sps = sorted(
        (
            (
                str(sp.get("kind") or ""),
                round(float((sp.get("rect_mm") or [0, 0, 0, 0])[0]), -1),
                round(float((sp.get("rect_mm") or [0, 0, 0, 0])[1]), -1),
                round(float((sp.get("rect_mm") or [0, 0, 0, 0])[2]), -1),
                round(float((sp.get("rect_mm") or [0, 0, 0, 0])[3]), -1),
            )
            for sp in (spec.get("spaces") or [])
            if sp.get("storey_id") == sid
        )
    )
    wcs = len([1 for sp in (spec.get("spaces") or []) if sp.get("storey_id") == sid and sp.get("kind") == "wc"])
    return (tuple(sps), wcs)


def group_typical_storeys(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Group identical upper floors into combined labels (`TẦNG 2, 3, 4`) just like Revit MEP sheets."""
    non_roof = sorted(
        [s for s in (spec.get("storeys") or []) if not s.get("is_roof") and str(s.get("id", "")).upper() != "ROOF"],
        key=lambda s: float(s.get("elevation_mm") or 0.0),
    )
    if not non_roof:
        return []

    groups: list[dict[str, Any]] = [
        {"rep_id": non_roof[0]["id"], "storey_ids": [non_roof[0]["id"]], "label": "TẦNG 1", "is_roof": False}
    ]
    sig_index: dict[tuple[Any, ...], int] = {}
    for idx, st in enumerate(non_roof[1:], start=2):
        sid = str(st["id"])
        sig = _storey_layout_signature(spec, sid)
        if sig in sig_index:
            g = groups[sig_index[sig]]
            g["storey_ids"].append(sid)
            nums = [str(k.lstrip("Ff")) for k in g["storey_ids"]]
            g["label"] = f"TẦNG {', '.join(nums)}"
        else:
            sig_index[sig] = len(groups)
            groups.append({
                "rep_id": sid,
                "storey_ids": [sid],
                "label": f"TẦNG {sid.lstrip('Ff')}",
                "is_roof": False,
            })

    roofs = [s for s in (spec.get("storeys") or []) if s.get("is_roof") or str(s.get("id", "")).upper() == "ROOF"]
    if roofs:
        groups.append({
            "rep_id": str(roofs[-1]["id"]),
            "storey_ids": [str(roofs[-1]["id"])],
            "label": "TẦNG ÁP MÁI",
            "is_roof": True,
        })
    return groups


def fit_plan_scale(spec: dict[str, Any], max_w: float = WORK_W, max_h: float = WORK_H, prefer_denom: int = 50) -> tuple[float, int, float, float]:
    """Fit plan scale prioritizing 1:50 (or nearest larger denominator) inside the A3 work area."""
    site = spec.get("site") or {}
    W = max(2000.0, float(site.get("width_mm") or 5200.0))
    D = max(3000.0, float(site.get("depth_mm") or 16000.0))
    avail_w = max(200.0, max_w - 92.0)
    avail_h = max(200.0, max_h - 92.0)
    sc_fit = min(avail_w / W, avail_h / D)
    from ..sheet_scale import PT_PER_MM
    max_sc = PT_PER_MM / float(prefer_denom)
    sc, den = snap_scale(sc_fit, max_sc)
    draw_w = W * sc
    draw_h = D * sc
    ox = WORK_X0 + 48.0 + max(0.0, (WORK_W - 92.0 - draw_w) * 0.5)
    oy = WORK_Y0 + 52.0 + max(0.0, (WORK_H - 96.0 - draw_h) * 0.5)
    return sc, den, ox, oy


def draw_dim_chain(
    c,
    coords_mm: list[float],
    axis: str,
    offset_pt: float,
    ox: float,
    oy: float,
    sc: float,
    f_reg: str,
    tick_color: str = "#64748B",
) -> None:
    """Draw clean architectural dimension chain in mm along horizontal (`x`) or vertical (`y`) axis."""
    pts = sorted(set(round(float(v), 1) for v in coords_mm))
    if len(pts) < 2:
        return
    c.saveState()
    c.setStrokeColor(colors.HexColor(tick_color))
    c.setFillColor(colors.HexColor("#334155"))
    c.setLineWidth(0.45)
    c.setFont(f_reg, 5.8)

    if axis == "x":
        y_line = offset_pt
        x_a = ox + pts[0] * sc
        x_b = ox + pts[-1] * sc
        c.line(x_a - 6, y_line, x_b + 6, y_line)
        for p in pts:
            xp = ox + p * sc
            c.line(xp, y_line - 4.5, xp, y_line + 4.5)
            c.line(xp - 2.5, y_line - 2.5, xp + 2.5, y_line + 2.5)
        for i in range(len(pts) - 1):
            d_mm = int(round(pts[i + 1] - pts[i]))
            if d_mm < 55:
                continue
            xm = ox + 0.5 * (pts[i] + pts[i + 1]) * sc
            c.drawCentredString(xm, y_line + 3.2, str(d_mm))
    else:
        x_line = offset_pt
        y_a = oy + pts[0] * sc
        y_b = oy + pts[-1] * sc
        c.line(x_line, y_a - 6, x_line, y_b + 6)
        for p in pts:
            yp = oy + p * sc
            c.line(x_line - 4.5, yp, x_line + 4.5, yp)
            c.line(x_line - 2.5, yp - 2.5, x_line + 2.5, yp + 2.5)
        for i in range(len(pts) - 1):
            d_mm = int(round(pts[i + 1] - pts[i]))
            if d_mm < 55:
                continue
            ym = oy + 0.5 * (pts[i] + pts[i + 1]) * sc
            c.saveState()
            c.translate(x_line - 3.5, ym)
            c.rotate(90)
            c.drawCentredString(0, 0, str(d_mm))
            c.restoreState()
    c.restoreState()


def draw_plan_underlay(
    c,
    spec: dict[str, Any],
    sid: str,
    ox: float,
    oy: float,
    sc: float,
    f_reg: str,
    f_bld: str,
    plan_title: str,
    den: int,
) -> None:
    """Draw a Revit-style clean architectural floorplan underlay with grid bubbles & dimensions."""
    site = spec.get("site") or {}
    W = float(site.get("width_mm") or 5200.0)
    D = float(site.get("depth_mm") or 16000.0)
    grids = spec.get("grids") or {}

    c.saveState()
    # Lot boundary
    c.setStrokeColor(colors.HexColor("#94A3B8"))
    c.setFillColor(colors.HexColor("#FFFFFF"))
    c.setLineWidth(0.75)
    site_poly = site.get("polygon_mm") or [[0.0, 0.0], [W, 0.0], [W, D], [0.0, D]]
    p_site = c.beginPath()
    p_site.moveTo(ox + site_poly[0][0] * sc, oy + site_poly[0][1] * sc)
    for pt in site_poly[1:]:
        p_site.lineTo(ox + pt[0] * sc, oy + pt[1] * sc)
    p_site.close()
    c.drawPath(p_site, fill=1, stroke=1)

    # Grids with top & bottom bubbles (X), left & right bubbles (Y)
    x_axes = grids.get("x_axes") or [{"label": "A", "coord_mm": 0.0}, {"label": "B", "coord_mm": W}]
    y_axes = grids.get("y_axes") or [{"label": "1", "coord_mm": 0.0}, {"label": "2", "coord_mm": D}]

    for gx in x_axes:
        xp = ox + float(gx["coord_mm"]) * sc
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setLineWidth(0.4)
        c.setDash(4, 3)
        c.line(xp, oy - 24.0, xp, oy + D * sc + 24.0)
        c.setDash()
        for by_bub in (oy - 32.0, oy + D * sc + 32.0):
            c.setStrokeColor(colors.HexColor("#15803D"))
            c.setFillColor(colors.white)
            c.setLineWidth(0.7)
            c.circle(xp, by_bub, 8.0, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#15803D"))
            c.setFont(f_bld, 7.2)
            c.drawCentredString(xp, by_bub - 2.6, str(gx["label"]))

    for gy in y_axes:
        yp = oy + float(gy["coord_mm"]) * sc
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setLineWidth(0.4)
        c.setDash(4, 3)
        c.line(ox - 24.0, yp, ox + W * sc + 24.0, yp)
        c.setDash()
        for bx_bub in (ox - 32.0, ox + W * sc + 32.0):
            c.setStrokeColor(colors.HexColor("#15803D"))
            c.setFillColor(colors.white)
            c.setLineWidth(0.7)
            c.circle(bx_bub, yp, 8.0, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#15803D"))
            c.setFont(f_bld, 7.2)
            c.drawCentredString(bx_bub, yp - 2.6, str(gy["label"]))

    draw_dim_chain(c, [float(a["coord_mm"]) for a in x_axes], "x", oy + D * sc + 14.0, ox, oy, sc, f_reg)
    draw_dim_chain(c, [float(a["coord_mm"]) for a in x_axes], "x", oy - 14.0, ox, oy, sc, f_reg)
    draw_dim_chain(c, [float(a["coord_mm"]) for a in y_axes], "y", ox - 14.0, ox, oy, sc, f_reg)
    draw_dim_chain(c, [float(a["coord_mm"]) for a in y_axes], "y", ox + W * sc + 14.0, ox, oy, sc, f_reg)

    # Spaces shading (very light tint for wet zones & voids)
    for sp in spec.get("spaces") or []:
        if sp.get("storey_id") != sid or not sp.get("rect_mm"):
            continue
        rx, ry, rw, rd = [float(v) for v in sp["rect_mm"][:4]]
        if sp.get("kind") == "void":
            c.setStrokeColor(colors.HexColor("#CBD5E1"))
            c.setLineWidth(0.45)
            c.line(ox + rx * sc, oy + ry * sc, ox + (rx + rw) * sc, oy + (ry + rd) * sc)
            c.line(ox + (rx + rw) * sc, oy + ry * sc, ox + rx * sc, oy + (ry + rd) * sc)
        elif sp.get("kind") == "wc":
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.rect(ox + rx * sc, oy + ry * sc, rw * sc, rd * sc, fill=1, stroke=0)

    # Walls (light crisp gray)
    walls_for_st = [w for w in (spec.get("walls") or []) if w.get("storey_id") == sid]
    if not walls_for_st and str(sid).upper() == "ROOF":
        # Draw top floor perimeter lightly on roof sheets
        non_roof_sids = [s["id"] for s in (spec.get("storeys") or []) if not s.get("is_roof")]
        if non_roof_sids:
            top_sid = non_roof_sids[-1]
            walls_for_st = [w for w in (spec.get("walls") or []) if w.get("storey_id") == top_sid]

    for w in walls_for_st:
        x1, y1 = w["start_mm"]
        x2, y2 = w["end_mm"]
        thk = max(1.2, float(w.get("thickness_mm") or 110.0) * sc)
        c.setStrokeColor(colors.HexColor("#94A3B8"))
        c.setLineWidth(thk)
        c.line(ox + x1 * sc, oy + y1 * sc, ox + x2 * sc, oy + y2 * sc)

    # Subtle stairs
    for st_it in spec.get("stairs") or []:
        if st_it.get("storey_id") != sid:
            continue
        pp = stair_plan_parts(st_it, W)
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.setLineWidth(0.4)
        for x0, y0, x1, y1 in pp.get("landings") or []:
            c.rect(ox + x0 * sc, oy + y0 * sc, (x1 - x0) * sc, (y1 - y0) * sc, fill=1, stroke=1)
        for x0, y0, x1, y1 in pp.get("treads") or []:
            c.rect(ox + x0 * sc, oy + y0 * sc, (x1 - x0) * sc, (y1 - y0) * sc, fill=0, stroke=1)

    # Faint sanitary fixture outlines so pipe routing context reads cleanly
    c.setStrokeColor(colors.HexColor("#94A3B8"))
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setLineWidth(0.45)
    for fx in spec.get("fixtures") or []:
        if fx.get("storey_id") != sid:
            continue
        px, py = float(fx["pos_mm"][0]), float(fx["pos_mm"][1])
        sku = str(fx.get("sku") or "").upper()
        if "TOILET" in sku:
            c.roundRect(ox + px * sc - 4.0, oy + py * sc - 6.0, 8.0, 12.0, 2.0, fill=1, stroke=1)
        elif "BASIN" in sku:
            c.rect(ox + px * sc - 4.5, oy + py * sc - 3.5, 9.0, 7.0, fill=1, stroke=1)
        elif "SHOWER" in sku:
            c.rect(ox + px * sc - 5.5, oy + py * sc - 5.5, 11.0, 11.0, fill=1, stroke=1)
        elif "PANTRY" in sku or "CABINET" in sku:
            c.rect(ox + px * sc - 7.0, oy + py * sc - 4.0, 14.0, 8.0, fill=1, stroke=1)

    # Plan title below + scale bar
    cx_title = ox + (W * sc) * 0.5
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 10.0)
    c.drawCentredString(cx_title, oy - 54.0, plan_title)
    tw_t = c.stringWidth(plan_title, f_bld, 10.0)
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(0.8)
    c.line(cx_title - tw_t * 0.5, oy - 56.5, cx_title + tw_t * 0.5, oy - 56.5)
    c.setFont(f_reg, 7.2)
    c.drawCentredString(cx_title, oy - 66.5, f"TL: 1 : {den}")
    draw_scale_bar(c, ox + W * sc + 16.0, oy - 56.0, den, f_reg, max_len_pt=96.0)
    c.restoreState()


class TagPlacer:
    """Collision-free 2D label placer for pipes, devices, and elevation tags."""

    def __init__(self, bounds: tuple[float, float, float, float] | None = None) -> None:
        self.placed: list[tuple[float, float, float, float]] = []
        self.bounds = bounds

    def _overlaps(self, box: tuple[float, float, float, float]) -> bool:
        x0, y0, x1, y1 = box
        if self.bounds:
            bx0, by0, bx1, by1 = self.bounds
            if x0 < bx0 or x1 > bx1 or y0 < by0 or y1 > by1:
                return True
        for px0, py0, px1, py1 in self.placed:
            if not (x1 < px0 or x0 > px1 or y1 < py0 or y0 > py1):
                return True
        return False

    def place_tag(
        self,
        c,
        ax: float,
        ay: float,
        text: str,
        f_font: str,
        font_size: float = 5.4,
        color_hex: str = "#0F172A",
        leader_hex: str = "#64748B",
        prefer_offsets: tuple[tuple[float, float], ...] | None = None,
    ) -> tuple[float, float]:
        w = max(14.0, c.stringWidth(text, f_font, font_size) + 4.0)
        h = font_size + 4.0
        offsets = prefer_offsets or (
            (10.0, 6.0),
            (10.0, -10.0),
            (-w - 10.0, 6.0),
            (-w - 10.0, -10.0),
            (18.0, 14.0),
            (18.0, -18.0),
            (-w - 18.0, 14.0),
            (-w - 18.0, -18.0),
            (28.0, 22.0),
            (-w - 28.0, 22.0),
            (28.0, -26.0),
            (-w - 28.0, -26.0),
        )
        chosen = None
        for dx, dy in offsets:
            bx0 = ax + dx
            by0 = ay + dy
            cand = (bx0 - 1.5, by0 - 1.5, bx0 + w + 1.5, by0 + h + 1.5)
            if not self._overlaps(cand):
                chosen = (bx0, by0, cand)
                break
        if chosen is None:
            dx, dy = offsets[len(self.placed) % len(offsets)]
            bx0 = ax + dx
            by0 = ay + dy
            chosen = (bx0, by0, (bx0 - 1.5, by0 - 1.5, bx0 + w + 1.5, by0 + h + 1.5))

        lx, ly, rect_box = chosen
        self.placed.append(rect_box)
        c.saveState()
        c.setStrokeColor(colors.HexColor(leader_hex))
        c.setLineWidth(0.4)
        anchor_x = lx if lx >= ax else lx + w - 2.0
        c.line(ax, ay, anchor_x, ly + 2.5)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#E2E8F0"))
        c.setLineWidth(0.25)
        c.rect(lx - 1.5, ly - 1.0, w, h - 1.0, fill=1, stroke=1)
        c.setFillColor(colors.HexColor(color_hex))
        c.setFont(f_font, font_size)
        c.drawString(lx + 0.5, ly + 1.0, text)
        c.restoreState()
        return lx, ly


def draw_riser_bubble(
    c,
    x: float,
    y: float,
    top_txt: str,
    bot_txt: str,
    f_bld: str,
    stroke_hex: str = "#0F172A",
    leader_to: tuple[float, float] | None = None,
) -> None:
    """Draw a classic Revit circular/oval split shaft riser bubble (`SP / D110`, `CW / D32`)."""
    c.saveState()
    if leader_to:
        c.setStrokeColor(colors.HexColor(stroke_hex))
        c.setLineWidth(0.55)
        c.line(leader_to[0], leader_to[1], x, y)
    r = 10.5
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor(stroke_hex))
    c.setLineWidth(0.85)
    c.circle(x, y, r, fill=1, stroke=1)
    c.line(x - r, y, x + r, y)
    c.setFillColor(colors.HexColor(stroke_hex))
    c.setFont(f_bld, 5.4)
    c.drawCentredString(x, y + 2.8, top_txt)
    c.drawCentredString(x, y - 7.0, bot_txt)
    c.restoreState()
