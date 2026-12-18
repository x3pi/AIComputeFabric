"""Shared A3 Landscape canvas primitives, underlay plans, smart callout placement & scale helpers."""
from __future__ import annotations

import math
from typing import Any

from reportlab.lib import colors

from ..dossier import sheet_kit as _sk
from ..drawings_2d import stair_plan_parts, wrap_text_lines_pdf
from ..sheet_scale import draw_scale_bar, scale_label, snap_scale

PW = _sk.A3_LANDSCAPE[0]
PH = _sk.A3_LANDSCAPE[1]
TB_X = _sk.TB_X0
WORK_X0 = _sk.WORK_X0
WORK_X1 = _sk.WORK_X1
WORK_Y0 = _sk.WORK_Y0
WORK_Y1 = _sk.WORK_Y1
WORK_W = _sk.WORK_W
WORK_H = _sk.WORK_H


def draw_mep_title_block(
    c,
    spec: dict[str, Any],
    sheet_code: str,
    sheet_title: str,
    scale_str: str,
    f_reg: str,
    f_bld: str,
    discipline_badge: str = "HỒ SƠ KỸ THUẬT MEP (TCVN)",
    std_line: str = "Chuẩn TCVN 9206 · TCVN 4513/4474 · TCVN 5687",
    rev_note: str = "Hồ sơ thi công MEP E/M/P",
    lead_label: str = "Chủ trì MEP",
    sheet_index: int = 1,
    total_sheets: int = 1,
    approval_status: str = "PRELIM",
) -> None:
    """Delegate MEP/Struct title block to unified `sheet_kit.draw_unified_title_block`."""
    _sk.attach_ledger(c)
    ctx = getattr(c, "_mep_page_ctx", None)
    effective_code = sheet_code
    legacy_ref = ""
    if isinstance(ctx, dict):
        if ctx.get("auto_increment", True):
            ctx["sheet_index"] = int(ctx.get("sheet_index") or 0) + 1
        sheet_index = int(ctx.get("sheet_index") or sheet_index)
        total_sheets = int(ctx.get("total_sheets") or total_sheets)
        if ctx.get("code_override"):
            effective_code = str(ctx["code_override"]).strip()
            if sheet_code and sheet_code != effective_code:
                legacy_ref = str(sheet_code)
        if ctx.get("legacy_ref"):
            legacy_ref = str(ctx["legacy_ref"]).strip()

    disc_short = discipline_badge
    if "ĐIỆN" in discipline_badge.upper() and "ĐIỀU HÒA" not in discipline_badge.upper():
        disc_short = "Điện"
    elif "ĐIỀU HÒA" in discipline_badge.upper() or "ĐHKK" in discipline_badge.upper():
        disc_short = "Điều hòa Thông gió"
    elif "NƯỚC" in discipline_badge.upper() or "CTN" in discipline_badge.upper():
        disc_short = "Cấp thoát nước"
    elif "KẾT CẤU" in discipline_badge.upper():
        disc_short = "Kết cấu"

    notes = [
        f"• {discipline_badge}",
        f"• {std_line}",
        "• Đơn vị kích thước: milimét (mm).",
        f"• {lead_label}: OpenBIM Auto-QA",
    ]
    if legacy_ref and legacy_ref != effective_code:
        notes.append(f"• Tham chiếu Revit/CAD: {legacy_ref}")

    meta = _sk.SheetMeta(
        code=effective_code,
        title=sheet_title,
        discipline=disc_short,
        scale_str=scale_str,
        sheet_index=sheet_index,
        total_sheets=total_sheets,
        stage="TK THI CÔNG",
        spec_notes=notes,
        rev_rows=[("01", "Auto-BIM", rev_note)],
        approval_status=approval_status,
    )
    _sk.draw_unified_title_block(c, spec, meta, f_reg, f_bld)


def draw_section_cover_sheet(
    c,
    spec: dict[str, Any],
    code: str,
    section_title: str,
    toc_rows: list[tuple[str, str]],
    f_reg: str,
    f_bld: str,
    show_page: bool = True,
) -> None:
    """Delegate section divider cover sheet to `sheet_kit.draw_section_cover_sheet_unified`."""
    _sk.attach_ledger(c)
    ctx = getattr(c, "_mep_page_ctx", None)
    sheet_index = 1
    total_sheets = max(1, len(toc_rows))
    eff_code = code
    subtitle = ""
    if isinstance(ctx, dict):
        if ctx.get("auto_increment", True):
            ctx["sheet_index"] = int(ctx.get("sheet_index") or 0) + 1
        sheet_index = int(ctx.get("sheet_index") or 1)
        total_sheets = int(ctx.get("total_sheets") or total_sheets)
        if ctx.get("code_override"):
            eff_code = str(ctx["code_override"]).strip()
            if eff_code != code:
                subtitle = f"Tham chiếu Revit/CAD: {code}"
        if ctx.get("toc_override"):
            toc_rows = list(ctx["toc_override"])
        if ctx.get("subtitle_override"):
            subtitle = str(ctx["subtitle_override"])
    _sk.draw_section_cover_sheet_unified(
        c,
        spec,
        eff_code,
        section_title,
        toc_rows,
        f_reg,
        f_bld,
        show_page=show_page,
        sheet_index=sheet_index,
        total_sheets=total_sheets,
        subtitle=subtitle,
    )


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


class TagPlacer(_sk.SmartTagPlacer):
    """Collision-free 2D label placer backed by `sheet_kit.SmartTagPlacer`."""

    def __init__(self, bounds: tuple[float, float, float, float] | None = None) -> None:
        super().__init__(bounds=bounds or (WORK_X0, WORK_Y0 + 18.0, WORK_X1, WORK_Y1))


def draw_riser_bubble(
    c,
    x: float,
    y: float,
    top_txt: str,
    bot_txt: str,
    f_bld: str,
    stroke_hex: str = "#0F172A",
    leader_to: tuple[float, float] | None = None,
    placer: TagPlacer | None = None,
) -> None:
    """Draw a classic Revit circular split shaft riser bubble (`SP / D110`, `CW / D32`) without overlaps."""
    r = 10.5
    bx, by = x, y
    if placer is not None:
        # Search non-overlapping offset if another bubble or tag sits at (x, y)
        cand_offsets = [
            (0.0, 0.0),
            (26.0, 0.0), (-26.0, 0.0), (0.0, 26.0), (0.0, -26.0),
            (26.0, 26.0), (-26.0, 26.0), (26.0, -26.0), (-26.0, -26.0),
            (52.0, 0.0), (-52.0, 0.0), (0.0, 52.0), (0.0, -52.0),
        ]
        for dx, dy in cand_offsets:
            cx_c, cy_c = x + dx, y + dy
            box = (cx_c - r - 1.5, cy_c - r - 1.5, cx_c + r + 1.5, cy_c + r + 1.5)
            if placer.is_free(box, check_obstacles=True):
                bx, by = cx_c, cy_c
                placer.placed.append(box)
                break
        else:
            placer.placed.append((bx - r - 1.5, by - r - 1.5, bx + r + 1.5, by + r + 1.5))

    c.saveState()
    if leader_to:
        c.setStrokeColor(colors.HexColor(stroke_hex))
        c.setLineWidth(0.55)
        c.line(leader_to[0], leader_to[1], bx, by)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor(stroke_hex))
    c.setLineWidth(0.85)
    c.circle(bx, by, r, fill=1, stroke=1)
    c.line(bx - r, by, bx + r, by)
    _sk.draw_centred_text(c, bx, by + 2.8, top_txt, f_bld, 5.2, color_hex=stroke_hex, region="work", clip_rect=(bx - r, by, bx + r, by + r))
    _sk.draw_centred_text(c, bx, by - 7.0, bot_txt, f_bld, 5.0, color_hex=stroke_hex, region="work", clip_rect=(bx - r, by - r, bx + r, by))
    c.restoreState()
