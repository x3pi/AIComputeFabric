"""Architect-Grade 2D Parametric CAD Symbols (`LOD 350` / `TCVN` / `ISO 128`) for ReportLab PDF & Smart SVG.

Replaces solid yellow/white bounding-box placeholders with true architectural plan blocks:
  - Dining tables (4-seat, 8-seat, 10-seat VIP Lazy-Susan round banquet table with 10 radial chairs)
  - Bedrooms (double bed headboard, 2 pillows, folded duvet, twin nightstands)
  - Living lounge (L-sofa + backrest/armrests + coffee table) & Tea lounge (low table + 6 cushions)
  - Commercial kitchen & steamer counters (double sink bowls + dual induction/steamer burners)
  - Sanitary fixtures (WC cistern + oval bowl; vanity counter + oval basin + mixer tap; glass shower)
  - Elevators (`LIFT-HOME-GLASS`, `LIFT-DUMBWAITER`, `LIFT-PASSENGER`, `LIFT-SERVICE-FIRE`) with shaft X & cab
  - Door swing 90° quarter-arcs + tag bubbles (`D1..Dn`), elevation markers (`±0.000`, `-0.050`),
    3-tier TCVN dimension chains with 45° architectural ticks, and collision-free text wrapping.
"""
from __future__ import annotations

import html
import math
from reportlab.lib import colors
from reportlab.pdfbase import pdfmetrics


def find_clear_label_pos_pdf(
    rx: float,
    ry: float,
    rw: float,
    rd: float,
    block_boxes: list[tuple[float, float, float, float]],
    lbl_w: float,
    lbl_h: float,
) -> tuple[float, float, bool]:
    """Find the room-label center inside `(rx, ry, rw, rd)` with minimum intersection against fixture/stair blocks."""
    pad_x = min(rw * 0.42, max(3.0, lbl_w * 0.5 + 2.0))
    pad_y = min(rd * 0.42, max(3.0, lbl_h * 0.5 + 2.0))
    cands = [
        (0.50, 0.50),
        (0.50, 0.80),
        (0.50, 0.20),
        (0.26, 0.50),
        (0.74, 0.50),
        (0.50, 0.88),
        (0.50, 0.12),
    ]
    best_cx, best_cy = rx + rw * 0.5, ry + rd * 0.5
    best_area = float("inf")
    for fx, fy in cands:
        cx = max(rx + pad_x, min(rx + rw - pad_x, rx + rw * fx))
        cy = max(ry + pad_y, min(ry + rd - pad_y, ry + rd * fy))
        bx0, by0, bx1, by1 = cx - lbl_w * 0.5, cy - lbl_h * 0.5, cx + lbl_w * 0.5, cy + lbl_h * 0.5
        area = 0.0
        for ox0, oy0, ox1, oy1 in block_boxes:
            iw = min(bx1, ox1) - max(bx0, ox0)
            ih = min(by1, oy1) - max(by0, oy0)
            if iw > 0.0 and ih > 0.0:
                area += iw * ih
        if area < best_area - 1e-3:
            best_area = area
            best_cx, best_cy = cx, cy
            if area <= 0.0:
                break
    return best_cx, best_cy, (best_area > 0.5)


def wrap_text_lines_pdf(text: str, font_name: str, font_size: float, max_width_pt: float, max_lines: int = 3) -> list[str]:
    """Word-wrap `text` strictly within `max_width_pt` using exact TTF glyph metrics."""
    s = " ".join(str(text or "").split())
    if not s:
        return [""]
    words = s.split(" ")
    lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        cand = cur + " " + w
        if pdfmetrics.stringWidth(cand, font_name, font_size) <= max_width_pt:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    if len(lines) > max_lines:
        kept = lines[:max_lines]
        last = kept[-1]
        while len(last) > 3 and pdfmetrics.stringWidth(last + "…", font_name, font_size) > max_width_pt:
            last = last[:-1].rstrip()
        kept[-1] = last + "…"
        return kept
    return lines


def draw_level_marker_pdf(c, cx: float, cy: float, elev_str: str, f_bld: str, size_pt: float = 4.2):
    """Draw a standard TCVN architectural floor-level quadrant circle symbol + elevation text."""
    c.saveState()
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setFillColor(colors.white)
    c.setLineWidth(0.55)
    c.circle(cx, cy, size_pt, stroke=1, fill=1)
    # Fill 2 opposing quadrants
    c.setFillColor(colors.HexColor("#0F172A"))
    p1 = c.beginPath()
    p1.moveTo(cx, cy)
    p1.lineTo(cx + size_pt, cy)
    p1.arcTo(cx - size_pt, cy - size_pt, cx + size_pt, cy + size_pt, 0, 90)
    p1.close()
    c.drawPath(p1, fill=1, stroke=0)
    p2 = c.beginPath()
    p2.moveTo(cx, cy)
    p2.lineTo(cx - size_pt, cy)
    p2.arcTo(cx - size_pt, cy - size_pt, cx + size_pt, cy + size_pt, 180, 90)
    p2.close()
    c.drawPath(p2, fill=1, stroke=0)
    c.setFont(f_bld, 4.7)
    c.drawString(cx + size_pt + 2.0, cy - 1.8, elev_str)
    c.restoreState()


def door_hinge_frame(op: dict, p1: tuple, p2: tuple, ux: float, uy: float) -> tuple:
    """(hinge point, far jamb, wall direction from the hinge, swing_dir) for drawing a leaf: hinge on the wall-start
    jamb by default, on the far jamb when op["hinge_side"] == "end" (leaf still opens to the same side)."""
    sw = op.get("swing_dir", "in_pos") or "in_pos"
    if op.get("hinge_side") == "end":
        return p2, p1, -ux, -uy, ("in_neg" if sw == "in_pos" else "in_pos")
    return p1, p2, ux, uy, sw


def draw_door_swing_pdf(
    c,
    ox1: float,
    oy1: float,
    ox2: float,
    oy2: float,
    ux: float,
    uy: float,
    ow_pt: float,
    leaf_pt: float,
    swing_dir: str,
    code_tag: str = "",
    f_bld: str = "Helvetica-Bold",
):
    """Draw crisp 2D architectural door cut: white wall break, leaf line, 90° dashed arc, and optional code bubble."""
    c.saveState()
    c.setStrokeColor(colors.white)
    c.setLineWidth(3.8)
    c.line(ox1, oy1, ox2, oy2)

    if leaf_pt > 2.2:
        nx, ny = (-uy, ux) if str(swing_dir or "in_pos") == "in_pos" else (uy, -ux)
        lx, ly = ox1 + nx * leaf_pt, oy1 + ny * leaf_pt
        tx, ty = ox1 + ux * leaf_pt, oy1 + uy * leaf_pt
        c.setStrokeColor(colors.HexColor("#0F766E"))
        c.setLineWidth(0.95)
        c.line(ox1, oy1, lx, ly)
        # Quarter-circle dashed arc from open leaf `(lx, ly)` to closed leaf `(tx, ty)`
        c.setLineWidth(0.50)
        c.setDash(1.6, 1.4)
        ang_closed = math.degrees(math.atan2(ty - oy1, tx - ox1))
        ang_open = math.degrees(math.atan2(ly - oy1, lx - ox1))
        delta = (ang_open - ang_closed) % 360.0
        if delta > 180.0:
            extent = delta - 360.0
        else:
            extent = delta
        c.arc(ox1 - leaf_pt, oy1 - leaf_pt, ox1 + leaf_pt, oy1 + leaf_pt, ang_closed, extent)
        c.setDash()
    else:
        c.setStrokeColor(colors.HexColor("#0F766E"))
        c.setLineWidth(1.25)
        c.line(ox1, oy1, ox2, oy2)

    if code_tag:
        mx, my = 0.5 * (ox1 + ox2), 0.5 * (oy1 + oy2)
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#0F766E"))
        c.setLineWidth(0.45)
        c.circle(mx, my, 4.1, stroke=1, fill=1)
        c.setFillColor(colors.HexColor("#0F766E"))
        c.setFont(f_bld, 3.8)
        c.drawCentredString(mx, my - 1.3, code_tag)
    c.restoreState()


def draw_fixture_symbol_pdf(
    c,
    sku: str,
    citem: dict,
    cx: float,
    cy: float,
    fw_pt: float,
    fd_pt: float,
    rot_deg: float = 0.0,
    f_reg: str = "Helvetica",
    f_bld: str = "Helvetica-Bold",
    draw_chairs: bool = True,
):
    """Draw realistic architectural CAD plan block centered at `(cx, cy)` with local rotation.
    draw_chairs=False: the caller draws the design chairs from catalog seating (real size, see chair_polygons_mm)."""
    sk = str(sku or "").upper()
    cat = str(citem.get("category") or "").lower()

    c.saveState()
    c.translate(cx, cy)
    if abs(float(rot_deg or 0.0)) > 1e-3:
        c.rotate(float(rot_deg))
    if "VIP-ROUND" in sk and not draw_chairs:
        r = min(fw_pt, fd_pt) * 0.5
        c.setFillColor(colors.HexColor("#FFFBEB"))
        c.setStrokeColor(colors.HexColor("#78350F"))
        c.setLineWidth(0.65)
        c.circle(0, 0, r, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#FEF3C7"))
        c.setLineWidth(0.4)
        c.circle(0, 0, r * 0.5, fill=1, stroke=1)
    elif "DINING-TABLE" in sk and not draw_chairs:
        c.setFillColor(colors.HexColor("#FEF3C7"))
        c.setStrokeColor(colors.HexColor("#92400E"))
        c.setLineWidth(0.55)
        c.roundRect(-fw_pt * 0.5, -fd_pt * 0.5, fw_pt, fd_pt, 1.2, fill=1, stroke=1)
    elif "VIP-ROUND" in sk:
        r = min(fw_pt, fd_pt) * 0.48
        # Radial 10 chairs around perimeter
        chair_r = max(2.0, r * 0.22)
        c.setFillColor(colors.HexColor("#FDE68A"))
        c.setStrokeColor(colors.HexColor("#78350F"))
        c.setLineWidth(0.45)
        for ci in range(10):
            ang = math.radians(ci * 36.0)
            chx, chy = (r * 0.86) * math.cos(ang), (r * 0.86) * math.sin(ang)
            c.circle(chx, chy, chair_r, fill=1, stroke=1)
        # Main tabletop + inner lazy Susan ring
        c.setFillColor(colors.HexColor("#FFFBEB"))
        c.setLineWidth(0.65)
        c.circle(0, 0, r * 0.72, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#FEF3C7"))
        c.setLineWidth(0.4)
        c.circle(0, 0, r * 0.34, fill=1, stroke=1)

    elif "DINING-TABLE" in sk:
        # Tabletop
        n_per_side = 4 if "8SEAT" in sk else 2
        c.setFillColor(colors.HexColor("#FEF3C7"))
        c.setStrokeColor(colors.HexColor("#92400E"))
        c.setLineWidth(0.55)
        tw, td = fw_pt * 0.92, fd_pt * 0.72
        c.roundRect(-tw * 0.5, -td * 0.5, tw, td, 1.2, fill=1, stroke=1)
        # Chairs top & bottom along table
        cw, cd = max(2.2, tw / (n_per_side * 1.65)), max(1.8, fd_pt * 0.16)
        c.setFillColor(colors.HexColor("#FDE68A"))
        c.setLineWidth(0.4)
        for i in range(n_per_side):
            ox = -tw * 0.5 + tw * (i + 0.5) / n_per_side - cw * 0.5
            c.roundRect(ox, td * 0.5 + 0.5, cw, cd, 0.7, fill=1, stroke=1)
            c.roundRect(ox, -td * 0.5 - cd - 0.5, cw, cd, 0.7, fill=1, stroke=1)

    elif "TEA-LOWTABLE" in sk:
        c.setFillColor(colors.HexColor("#FEF3C7"))
        c.setStrokeColor(colors.HexColor("#78350F"))
        c.setLineWidth(0.55)
        tw, td = fw_pt * 0.74, fd_pt * 0.72
        c.roundRect(-tw * 0.5, -td * 0.5, tw, td, 1.4, fill=1, stroke=1)
        # Teapot circle in center + 6 zaisu cushions
        c.circle(0, 0, min(tw, td) * 0.14, fill=0, stroke=1)
        c.setFillColor(colors.HexColor("#D1FAE5"))
        for ix in (-0.30, 0.0, 0.30):
            c.roundRect(tw * ix - 2.0, td * 0.5 + 0.6, 4.0, max(1.8, fd_pt * 0.12), 0.7, fill=1, stroke=1)
            c.roundRect(tw * ix - 2.0, -td * 0.5 - max(1.8, fd_pt * 0.12) - 0.6, 4.0, max(1.8, fd_pt * 0.12), 0.7, fill=1, stroke=1)

    elif "BED-" in sk:
        # Match blender_interior.py: local -Y is headboard/back wall, +Y is foot of bed
        c.setFillColor(colors.HexColor("#FFFBEB"))
        c.setStrokeColor(colors.HexColor("#78350F"))
        c.setLineWidth(0.6)
        c.roundRect(-fw_pt * 0.5, -fd_pt * 0.5, fw_pt, fd_pt, 1.5, fill=1, stroke=1)
        # Duvet blanket on lower 2/3 toward +Y foot end
        c.setFillColor(colors.HexColor("#FDE68A"))
        c.rect(-fw_pt * 0.48, -fd_pt * 0.10, fw_pt * 0.96, fd_pt * 0.58, fill=1, stroke=1)
        # Pillow(s) near -Y headboard
        c.setFillColor(colors.white)
        if "SINGLE" in sk:
            c.roundRect(-fw_pt * 0.25, -fd_pt * 0.42, fw_pt * 0.50, fd_pt * 0.17, 1.0, fill=1, stroke=1)
        else:
            pw_p = fw_pt * 0.36
            pd_p = fd_pt * 0.17
            c.roundRect(-fw_pt * 0.41, -fd_pt * 0.42, pw_p, pd_p, 1.0, fill=1, stroke=1)
            c.roundRect(fw_pt * 0.05, -fd_pt * 0.42, pw_p, pd_p, 1.0, fill=1, stroke=1)
        # Headboard bar along -Y back edge
        c.setFillColor(colors.HexColor("#92400E"))
        c.rect(-fw_pt * 0.5, -fd_pt * 0.50, fw_pt, fd_pt * 0.06, fill=1, stroke=0)

    elif "SOFA-LIVING" in sk or "ARMCHAIR" in sk:
        # Match blender_interior.py: local -Y is backrest/wall, +Y is seating front & coffee table
        c.setFillColor(colors.HexColor("#FEF3C7"))
        c.setStrokeColor(colors.HexColor("#78350F"))
        c.setLineWidth(0.55)
        c.roundRect(-fw_pt * 0.5, -fd_pt * 0.50, fw_pt, fd_pt * 0.40, 1.5, fill=1, stroke=1)
        # Sofa back along -Y edge
        c.setFillColor(colors.HexColor("#F59E0B"))
        c.rect(-fw_pt * 0.5, -fd_pt * 0.50, fw_pt, fd_pt * 0.10, fill=1, stroke=1)
        if "SOFA" in sk:
            # Coffee table in front (+Y)
            c.setFillColor(colors.white)
            c.roundRect(-fw_pt * 0.28, fd_pt * 0.08, fw_pt * 0.56, fd_pt * 0.34, 1.5, fill=1, stroke=1)

    elif "OFFICE-MEETING" in sk:
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#334155"))
        c.setLineWidth(0.6)
        tw, td = fw_pt * 0.84, fd_pt * 0.66
        c.roundRect(-tw * 0.5, -td * 0.5, tw, td, 2.0, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#CBD5E1"))
        c.setLineWidth(0.4)
        cw = max(2.2, tw / 5.2)
        cd = max(1.8, td * 0.22)
        for ix in (-0.33, -0.11, 0.11, 0.33):
            c.circle(tw * ix, td * 0.5 + cd * 0.65, cw * 0.45, fill=1, stroke=1)
            c.circle(tw * ix, -td * 0.5 - cd * 0.65, cw * 0.45, fill=1, stroke=1)

    elif "LOBBY-RECEPTION" in sk:
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.setStrokeColor(colors.HexColor("#1E293B"))
        c.setLineWidth(0.75)
        c.roundRect(-fw_pt * 0.5, -fd_pt * 0.42, fw_pt, fd_pt * 0.84, 2.0, fill=1, stroke=1)
        c.setFillColor(colors.white)
        c.rect(-fw_pt * 0.38, -fd_pt * 0.18, fw_pt * 0.76, fd_pt * 0.36, fill=1, stroke=1)

    elif "LOBBY-LOUNGE" in sk:
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.setStrokeColor(colors.HexColor("#475569"))
        c.setLineWidth(0.55)
        c.roundRect(-fw_pt * 0.48, fd_pt * 0.14, fw_pt * 0.96, fd_pt * 0.34, 1.5, fill=1, stroke=1)
        c.roundRect(-fw_pt * 0.48, -fd_pt * 0.48, fw_pt * 0.96, fd_pt * 0.34, 1.5, fill=1, stroke=1)
        c.setFillColor(colors.white)
        c.roundRect(-fw_pt * 0.30, -fd_pt * 0.12, fw_pt * 0.60, fd_pt * 0.24, 1.2, fill=1, stroke=1)

    elif "OFFICE-DESK" in sk:
        c.setFillColor(colors.HexColor("#F1F5F9"))
        c.setStrokeColor(colors.HexColor("#334155"))
        c.setLineWidth(0.55)
        c.rect(-fw_pt * 0.5, -fd_pt * 0.36, fw_pt, fd_pt * 0.72, fill=1, stroke=1)
        # Center acoustic divider + 4 laptop rects + 4 chairs
        c.line(-fw_pt * 0.5, 0, fw_pt * 0.5, 0)
        for ci, x_frac in enumerate((-0.28, 0.28)):
            c.setFillColor(colors.HexColor("#CBD5E1"))
            c.circle(fw_pt * x_frac, fd_pt * 0.44, max(2.2, fd_pt * 0.11), fill=1, stroke=1)
            c.circle(fw_pt * x_frac, -fd_pt * 0.44, max(2.2, fd_pt * 0.11), fill=1, stroke=1)
            c.setFillColor(colors.white)
            c.rect(fw_pt * x_frac - 2.5, 1.0, 5.0, 2.2, fill=1, stroke=1)
            c.rect(fw_pt * x_frac - 2.5, -3.2, 5.0, 2.2, fill=1, stroke=1)

    elif "KIT-" in sk:
        c.setFillColor(colors.HexColor("#F1F5F9"))
        c.setStrokeColor(colors.HexColor("#475569"))
        c.setLineWidth(0.55)
        c.rect(-fw_pt * 0.5, -fd_pt * 0.5, fw_pt, fd_pt, fill=1, stroke=1)
        # Double sink bowls + burner rings
        c.setFillColor(colors.white)
        if fw_pt >= fd_pt:
            c.rect(-fw_pt * 0.42, -fd_pt * 0.34, fw_pt * 0.20, fd_pt * 0.68, fill=1, stroke=1)
            c.rect(-fw_pt * 0.19, -fd_pt * 0.34, fw_pt * 0.20, fd_pt * 0.68, fill=1, stroke=1)
            for bx in (fw_pt * 0.16, fw_pt * 0.34):
                c.circle(bx, fd_pt * 0.18, max(1.6, min(fw_pt, fd_pt) * 0.18), fill=0, stroke=1)
                c.circle(bx, -fd_pt * 0.18, max(1.6, min(fw_pt, fd_pt) * 0.18), fill=0, stroke=1)
        else:
            c.rect(-fw_pt * 0.34, -fd_pt * 0.42, fw_pt * 0.68, fd_pt * 0.22, fill=1, stroke=1)
            c.circle(0, fd_pt * 0.12, max(1.6, min(fw_pt, fd_pt) * 0.22), fill=0, stroke=1)
            c.circle(0, fd_pt * 0.34, max(1.6, min(fw_pt, fd_pt) * 0.22), fill=0, stroke=1)

    elif "TOILET" in sk:
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#0284C7"))
        c.setLineWidth(0.55)
        # Cistern tank + oval bowl
        c.roundRect(-fw_pt * 0.45, fd_pt * 0.18, fw_pt * 0.90, fd_pt * 0.30, 1.0, fill=1, stroke=1)
        c.ellipse(-fw_pt * 0.38, -fd_pt * 0.48, fw_pt * 0.38, fd_pt * 0.18, fill=1, stroke=1)

    elif "BASIN" in sk:
        # Match blender_interior.py: local +Y is wall-mounted LED mirror / faucet back ledge
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#0284C7"))
        c.setLineWidth(0.55)
        c.rect(-fw_pt * 0.5, -fd_pt * 0.5, fw_pt, fd_pt, fill=1, stroke=1)
        c.ellipse(-fw_pt * 0.34, -fd_pt * 0.34, fw_pt * 0.34, fd_pt * 0.26, fill=1, stroke=1)
        c.circle(0, -fd_pt * 0.04, max(0.8, min(fw_pt, fd_pt) * 0.08), fill=1, stroke=0)
        # Wall-side mirror bar & mixer faucet tap dot on +Y edge
        c.setLineWidth(0.95)
        c.line(-fw_pt * 0.44, fd_pt * 0.46, fw_pt * 0.44, fd_pt * 0.46)
        c.setFillColor(colors.HexColor("#0284C7"))
        c.circle(0, fd_pt * 0.36, max(0.9, min(fw_pt, fd_pt) * 0.09), fill=1, stroke=0)

    elif "SHOWER" in sk:
        c.setFillColor(colors.HexColor("#F0F9FF"))
        c.setStrokeColor(colors.HexColor("#0284C7"))
        c.setLineWidth(0.55)
        c.rect(-fw_pt * 0.5, -fd_pt * 0.5, fw_pt, fd_pt, fill=1, stroke=1)
        c.line(-fw_pt * 0.5, -fd_pt * 0.5, fw_pt * 0.5, fd_pt * 0.5)
        c.line(-fw_pt * 0.5, fd_pt * 0.5, fw_pt * 0.5, -fd_pt * 0.5)
        c.circle(0, 0, 1.8, fill=1, stroke=1)

    elif cat == "elevator" or "LIFT-" in sk:
        c.setFillColor(colors.HexColor("#E0F2FE"))
        c.setStrokeColor(colors.HexColor("#0369A1"))
        c.setLineWidth(0.85)
        c.rect(-fw_pt * 0.5, -fd_pt * 0.5, fw_pt, fd_pt, fill=1, stroke=1)
        c.line(-fw_pt * 0.5, -fd_pt * 0.5, fw_pt * 0.5, fd_pt * 0.5)
        c.line(-fw_pt * 0.5, fd_pt * 0.5, fw_pt * 0.5, -fd_pt * 0.5)
        # Inner cab highlight + auto-fitted tag inside cab (avoids colliding with lobby text above)
        c.setFillColor(colors.white)
        c.rect(-fw_pt * 0.36, -fd_pt * 0.36, fw_pt * 0.72, fd_pt * 0.72, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0369A1"))
        lbl = "TỜI ĐỒ ĂN" if "DUMBWAITER" in sk else ("TM PCCC" if "FIRE" in sk else ("TM KÍNH" if "HOME" in sk else "THANG MÁY"))
        lfs = 4.0
        max_lw = max(8.0, fw_pt * 0.66)
        while lfs > 2.4 and pdfmetrics.stringWidth(lbl, f_bld, lfs) > max_lw:
            lfs -= 0.2
        c.setFont(f_bld, lfs)
        c.drawCentredString(0, -lfs * 0.35, lbl)

    elif cat == "millwork_builtin" or "DISPLAY" in sk or "WARDROBE" in sk or "ALTAR" in sk:
        c.setFillColor(colors.HexColor("#D97706") if "ALTAR" in sk else colors.HexColor("#E2E8F0"))
        c.setStrokeColor(colors.HexColor("#475569"))
        c.setLineWidth(0.55)
        c.rect(-fw_pt * 0.5, -fd_pt * 0.5, fw_pt, fd_pt, fill=1, stroke=1)
        # Architectural cabinet cross/diagonals
        c.line(-fw_pt * 0.5, -fd_pt * 0.5, fw_pt * 0.5, fd_pt * 0.5)

    else:
        c.setFillColor(colors.HexColor("#FDE68A"))
        c.setStrokeColor(colors.HexColor("#92400E"))
        c.setLineWidth(0.55)
        c.roundRect(-fw_pt * 0.5, -fd_pt * 0.5, fw_pt, fd_pt, 1.2, fill=1, stroke=1)

    c.restoreState()


def opening_chain_points(front_openings, W: float) -> list:
    """Sorted dimension points along the street wall: 0, every opening edge (clipped to the wall), W."""
    pts = {0.0, float(W)}
    for a, b in front_openings or []:
        a, b = max(0.0, min(float(a), float(b))), min(float(W), max(float(a), float(b)))
        if b - a > 1.0:
            pts.update((a, b))
    return sorted(pts)


def draw_3tier_dimensions_pdf(
    c,
    ox_pt: float,
    oy_pt: float,
    W: float,
    D: float,
    build_d: float,
    rear_sb: float,
    sc: float,
    x_axes: list[dict],
    y_axes: list[dict],
    f_reg: str,
    front_openings: list = None,
):
    """Draw 3 concentric TCVN dimension chains with 45° architectural ticks:
    Bottom: when `front_openings` [(x0_mm, x1_mm), ...] is given -> Tier 1 (wall piers + openings on the street wall),
    Tier 2 (grid bays), Tier 3 (overall W); otherwise Tier 1 grid -> Tier 2 overall.
    Bottom (-X axis): Tier 1 (grid bays) -> Tier 2 (overall W mm)
    Right (+Y axis): Tier 1 (Y-grid intervals) -> Tier 2 (built depth + setback) -> Tier 3 (total site depth).
    Kept compact (`<= 30pt` outside envelope) so side-by-side floorplans never collide or touch sheet borders.
    """
    c.saveState()
    c.setStrokeColor(colors.HexColor("#475569"))
    c.setFillColor(colors.HexColor("#334155"))
    c.setLineWidth(0.45)

    def _tick(px, py):
        c.line(px - 1.8, py - 1.8, px + 1.8, py + 1.8)

    # Bottom Horizontal Tiers (below `oy_pt`)
    op_pts = opening_chain_points(front_openings, W)
    has_op = len(op_pts) > 2
    if has_op:
        y_t0 = oy_pt - 8.0
        c.line(ox_pt, y_t0, ox_pt + W * sc, y_t0)
        for i, xm in enumerate(op_pts):
            px = ox_pt + xm * sc
            c.line(px, oy_pt, px, y_t0 - 1.5)
            _tick(px, y_t0)
            if i + 1 < len(op_pts):
                span = int(round(op_pts[i + 1] - xm))
                if span * sc >= 9.0:  # skip labels that cannot fit between ticks
                    c.setFont(f_reg, 4.6)
                    c.drawCentredString(ox_pt + 0.5 * (xm + op_pts[i + 1]) * sc, y_t0 - 5.2, f"{span}")
    # Tier (1|2): Wall/Grid spans along X
    x_pts = sorted(set([0.0] + [float(g["coord_mm"]) for g in (x_axes or [])] + [float(W)]))
    # Collapse trivial 100mm wall offsets for readable outer grid dim
    major_x = [0.0] + [float(g["coord_mm"]) for g in (x_axes or []) if 250 < float(g["coord_mm"]) < W - 250] + [float(W)]
    y_t1 = oy_pt - (15.0 if has_op else 9.0)
    if len(major_x) >= 2 and (len(major_x) > 2 or not has_op):
        c.line(ox_pt, y_t1, ox_pt + W * sc, y_t1)
        for i in range(len(major_x)):
            px = ox_pt + major_x[i] * sc
            c.line(px, oy_pt, px, y_t1 - 2.0)
            _tick(px, y_t1)
            if i + 1 < len(major_x):
                span = int(round(major_x[i + 1] - major_x[i]))
                px_mid = ox_pt + 0.5 * (major_x[i] + major_x[i + 1]) * sc
                c.setFont(f_reg, 5.2)
                c.drawCentredString(px_mid, y_t1 - 6.0, f"{span}")

    # Tier 2: Overall width
    grid_tier = len(major_x) > 2 or not has_op  # with no inner axes the grid chain only repeats the overall width
    y_t2 = oy_pt - ((23.0 if grid_tier else 16.0) if has_op else 21.0)
    c.line(ox_pt, y_t2, ox_pt + W * sc, y_t2)
    c.line(ox_pt, oy_pt - 2.0, ox_pt, y_t2 - 2.0)
    c.line(ox_pt + W * sc, oy_pt - 2.0, ox_pt + W * sc, y_t2 - 2.0)
    _tick(ox_pt, y_t2)
    _tick(ox_pt + W * sc, y_t2)
    c.setFont(f_reg, 6.2)
    c.drawCentredString(ox_pt + (W * sc) * 0.5, y_t2 - 7.5, f"{int(W)} mm (Mặt phố)")

    # Right Vertical Tiers (right of `ox_pt + W * sc`)
    y_vals = sorted(set([0.0] + [float(g["coord_mm"]) for g in (y_axes or []) if 200 <= float(g["coord_mm"]) <= D - 200] + [float(build_d), float(D)]))
    dx1 = ox_pt + W * sc + 9.0
    c.line(dx1, oy_pt, dx1, oy_pt + D * sc)
    for i, ym in enumerate(y_vals):
        py = oy_pt + ym * sc
        c.line(ox_pt + W * sc, py, dx1 + 2.0, py)
        _tick(dx1, py)
        if i + 1 < len(y_vals):
            span = int(round(y_vals[i + 1] - ym))
            if span >= 600:
                py_mid = oy_pt + 0.5 * (ym + y_vals[i + 1]) * sc
                c.saveState()
                c.translate(dx1 + 5.2, py_mid)
                c.rotate(90)
                c.setFont(f_reg, 5.0)
                c.drawCentredString(0, 0, f"{span}")
                c.restoreState()

    dx2 = ox_pt + W * sc + 20.0
    c.line(dx2, oy_pt, dx2, oy_pt + D * sc)
    _tick(dx2, oy_pt)
    _tick(dx2, oy_pt + D * sc)
    c.saveState()
    c.translate(dx2 + 6.5, oy_pt + (D * sc) * 0.5)
    c.rotate(90)
    c.setFont(f_reg, 5.8)
    lbl_d = f"Tổng {int(D)} (Xây {int(build_d)} + Sân {int(rear_sb)})" if rear_sb > 100 else f"Tổng dài {int(D)} mm"
    c.drawCentredString(0, 0, lbl_d)
    c.restoreState()
    c.restoreState()


def chair_polygons_mm(fx: dict, citem: dict) -> list:
    """Plan outlines (4 corners, mm, world) of the design chairs of a set fixture; [] without catalog seating."""
    from .seating import world_chairs
    out = []
    for ch in world_chairs(fx, citem):
        a = math.radians(ch["yaw_deg"])
        ca, sa = math.cos(a), math.sin(a)
        pts = []
        for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            lx, ly = u * ch["w"] * 0.5, v * ch["d"] * 0.5
            pts.append((ch["x"] + ca * lx - sa * ly, ch["y"] + sa * lx + ca * ly))
        # back edge (local +y) drawn heavier by callers: last two points are the back side
        out.append(pts)
    return out


def svg_fixture_symbol(guid: str, eid: str, sku: str, citem: dict, cx: float, cy: float, fw_px: float, fd_px: float,
                       chair_polys_px: list = None) -> str:
    """Return clean multi-primitive Smart SVG `<g>` symbol for a furniture/sanitary/lift fixture.
    chair_polys_px: design chairs (real size, already in px) -> table drawn at its bbox, chairs as polygons."""
    sk = str(sku or "").upper()
    cat = str(citem.get("category") or "").lower()
    cls_fx = "fixture" if cat in ("sanitary", "elevator") else "furniture"
    parts = [f'<g data-guid="{guid}" data-element-id="{eid}" data-ifc-class="IfcFurniture">']
    if chair_polys_px is not None:
        for poly in chair_polys_px:
            parts.append('<polygon points="' + " ".join(f"{x:.1f},{y:.1f}" for x, y in poly) + f'" class="{cls_fx}"/>')
        if "VIP-ROUND" in sk:
            r = min(fw_px, fd_px) * 0.5
            parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" class="{cls_fx}"/>')
            parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r*0.5:.1f}" class="{cls_fx}"/>')
        else:
            parts.append(f'<rect x="{cx-fw_px*0.5:.1f}" y="{cy-fd_px*0.5:.1f}" width="{fw_px:.1f}" height="{fd_px:.1f}" rx="2" class="{cls_fx}"/>')
        parts.append("</g>")
        return "".join(parts)
    if "VIP-ROUND" in sk:
        r = min(fw_px, fd_px) * 0.45
        parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r*0.72:.1f}" class="{cls_fx}"/>')
        parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r*0.32:.1f}" class="{cls_fx}"/>')
        for ci in range(10):
            ang = math.radians(ci * 36.0)
            parts.append(f'<circle cx="{cx + r*0.86*math.cos(ang):.1f}" cy="{cy + r*0.86*math.sin(ang):.1f}" r="{max(2.0, r*0.18):.1f}" class="{cls_fx}"/>')
    elif cat == "elevator" or "LIFT-" in sk:
        x0, y0 = cx - fw_px * 0.5, cy - fd_px * 0.5
        parts.append(f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{fw_px:.1f}" height="{fd_px:.1f}" class="{cls_fx}"/>')
        parts.append(f'<line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x0+fw_px:.1f}" y2="{y0+fd_px:.1f}" class="{cls_fx}"/>')
        parts.append(f'<line x1="{x0:.1f}" y1="{y0+fd_px:.1f}" x2="{x0+fw_px:.1f}" y2="{y0:.1f}" class="{cls_fx}"/>')
    elif "TOILET" in sk:
        parts.append(f'<rect x="{cx-fw_px*0.45:.1f}" y="{cy-fd_px*0.48:.1f}" width="{fw_px*0.90:.1f}" height="{fd_px*0.30:.1f}" rx="1.5" class="{cls_fx}"/>')
        parts.append(f'<ellipse cx="{cx:.1f}" cy="{cy+fd_px*0.12:.1f}" rx="{fw_px*0.38:.1f}" ry="{fd_px*0.34:.1f}" class="{cls_fx}"/>')
    elif "BASIN" in sk:
        parts.append(f'<rect x="{cx-fw_px*0.5:.1f}" y="{cy-fd_px*0.5:.1f}" width="{fw_px:.1f}" height="{fd_px:.1f}" class="{cls_fx}"/>')
        parts.append(f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{fw_px*0.34:.1f}" ry="{fd_px*0.30:.1f}" class="{cls_fx}"/>')
    else:
        parts.append(f'<rect x="{cx-fw_px*0.5:.1f}" y="{cy-fd_px*0.5:.1f}" width="{fw_px:.1f}" height="{fd_px:.1f}" rx="2" class="{cls_fx}"/>')
        if "BED-" in sk:
            if "SINGLE" in sk:
                parts.append(f'<rect x="{cx-fw_px*0.26:.1f}" y="{cy-fd_px*0.40:.1f}" width="{fw_px*0.52:.1f}" height="{fd_px*0.18:.1f}" rx="1" fill="#ffffff" stroke="#78350F" stroke-width="0.6"/>')
            else:
                parts.append(f'<rect x="{cx-fw_px*0.40:.1f}" y="{cy-fd_px*0.40:.1f}" width="{fw_px*0.35:.1f}" height="{fd_px*0.18:.1f}" rx="1" fill="#ffffff" stroke="#78350F" stroke-width="0.6"/>')
                parts.append(f'<rect x="{cx+fw_px*0.05:.1f}" y="{cy-fd_px*0.40:.1f}" width="{fw_px*0.35:.1f}" height="{fd_px*0.18:.1f}" rx="1" fill="#ffffff" stroke="#78350F" stroke-width="0.6"/>')
    parts.append("</g>")
    return "".join(parts)


def draw_family_svg_block_pdf(
    c,
    sku_or_family: str | dict,
    view: str,
    cx: float,
    cy: float,
    w_pt: float,
    h_pt: float,
    rot_deg: float = 0.0,
) -> bool:
    """Render an SVG vector block (`plan`, `front`, `side`) from Unified BIM Families into ReportLab Canvas."""
    import re
    import xml.etree.ElementTree as ET
    from .bim_families import _read_family_svg, get_family

    fam = sku_or_family if isinstance(sku_or_family, dict) else get_family(str(sku_or_family))
    reps = fam.get("representations") or {}
    rel_key = {"plan": "plan_2d", "front": "front_2d", "side": "side_2d"}.get(view, "plan_2d")
    svg_txt = fam.get("plan_2d_svg") if rel_key == "plan_2d" and fam.get("plan_2d_svg") else _read_family_svg(reps.get(rel_key))
    if not svg_txt:
        return False
    try:
        root = ET.fromstring(svg_txt)
    except Exception:
        return False

    vb_raw = root.attrib.get("viewBox", "0 0 100 100").replace(",", " ").split()
    vb_w = float(vb_raw[2]) if len(vb_raw) >= 4 and float(vb_raw[2]) > 0 else 100.0
    vb_h = float(vb_raw[3]) if len(vb_raw) >= 4 and float(vb_raw[3]) > 0 else 100.0

    c.saveState()
    c.translate(cx, cy)
    if abs(float(rot_deg or 0.0)) > 1e-3 and view == "plan":
        c.rotate(float(rot_deg))
    sx_s = w_pt / vb_w
    sy_s = h_pt / vb_h
    ox, oy = -w_pt * 0.5, h_pt * 0.5  # SVG y-down -> ReportLab y-up

    def _px(vx: float) -> float:
        return ox + vx * sx_s

    def _py(vy: float) -> float:
        return oy - vy * sy_s

    def _parse_pts(pts_str: str) -> list[tuple[float, float]]:
        nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", pts_str or "")]
        return [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]

    def _render_nodes(parent) -> None:
        for el in parent:
            tag = el.tag.split("}")[-1]
            if tag == "g":
                _render_nodes(el)
                continue
            st_hex = el.attrib.get("stroke", "#0F172A")
            fl_hex = el.attrib.get("fill", "none")
            sw = max(0.32, float(el.attrib.get("stroke-width", "1.8")) * 0.28)
            dash_attr = el.attrib.get("stroke-dasharray", "").strip()
            c.setStrokeColor(colors.HexColor(st_hex if st_hex not in ("none", "") else "#0F172A"))
            c.setLineWidth(sw)
            if dash_attr and dash_attr != "none":
                d_nums = [max(1.0, float(x) * 0.5) for x in re.findall(r"\d+(?:\.\d+)?", dash_attr)]
                c.setDash(d_nums, 0)
            else:
                c.setDash()
            has_fill = fl_hex not in ("none", "", "transparent")
            has_stroke = st_hex not in ("none", "")
            if has_fill:
                c.setFillColor(colors.HexColor(fl_hex))

            if tag == "rect":
                rx = float(el.attrib.get("x", 0))
                ry = float(el.attrib.get("y", 0))
                rw = float(el.attrib.get("width", 10))
                rh = float(el.attrib.get("height", 10))
                rad = float(el.attrib.get("rx", el.attrib.get("ry", 0)) or 0.0) * min(sx_s, sy_s)
                if rad > 0.2:
                    c.roundRect(_px(rx), _py(ry + rh), rw * sx_s, rh * sy_s, rad, fill=1 if has_fill else 0, stroke=1 if has_stroke else 0)
                else:
                    c.rect(_px(rx), _py(ry + rh), rw * sx_s, rh * sy_s, fill=1 if has_fill else 0, stroke=1 if has_stroke else 0)
            elif tag == "circle":
                ccx, ccy, cr = float(el.attrib.get("cx", 50)), float(el.attrib.get("cy", 50)), float(el.attrib.get("r", 10))
                c.circle(_px(ccx), _py(ccy), cr * min(sx_s, sy_s), fill=1 if has_fill else 0, stroke=1 if has_stroke else 0)
            elif tag == "ellipse":
                ecx, ecy = float(el.attrib.get("cx", 50)), float(el.attrib.get("cy", 50))
                erx, ery = float(el.attrib.get("rx", 20)), float(el.attrib.get("ry", 20))
                c.ellipse(_px(ecx - erx), _py(ecy + ery), _px(ecx + erx), _py(ecy - ery), fill=1 if has_fill else 0, stroke=1 if has_stroke else 0)
            elif tag == "line":
                x1, y1 = float(el.attrib.get("x1", 0)), float(el.attrib.get("y1", 0))
                x2, y2 = float(el.attrib.get("x2", 100)), float(el.attrib.get("y2", 100))
                c.line(_px(x1), _py(y1), _px(x2), _py(y2))
            elif tag in ("polygon", "polyline"):
                pts = _parse_pts(el.attrib.get("points", ""))
                if len(pts) >= 2:
                    pth = c.beginPath()
                    pth.moveTo(_px(pts[0][0]), _py(pts[0][1]))
                    for px_i, py_i in pts[1:]:
                        pth.lineTo(_px(px_i), _py(py_i))
                    if tag == "polygon":
                        pth.close()
                    c.drawPath(pth, fill=1 if (has_fill and tag == "polygon") else 0, stroke=1 if has_stroke else 0)
            elif tag == "path":
                d_str = el.attrib.get("d", "")
                tokens = re.findall(r"[MLHVZmlhvz]|-?\d+(?:\.\d+)?", d_str)
                if tokens:
                    pth = c.beginPath()
                    cur_x, cur_y = 0.0, 0.0
                    idx_t = 0
                    cmd = "M"
                    started = False
                    while idx_t < len(tokens):
                        tk = tokens[idx_t]
                        if tk.isalpha():
                            cmd = tk
                            idx_t += 1
                            if cmd in ("Z", "z"):
                                pth.close()
                            continue
                        if cmd in ("M", "m") and idx_t + 1 < len(tokens):
                            nx, ny = float(tokens[idx_t]), float(tokens[idx_t + 1])
                            cur_x = (cur_x + nx) if cmd == "m" else nx
                            cur_y = (cur_y + ny) if cmd == "m" else ny
                            pth.moveTo(_px(cur_x), _py(cur_y))
                            started = True
                            cmd = "l" if cmd == "m" else "L"
                            idx_t += 2
                        elif cmd in ("L", "l") and idx_t + 1 < len(tokens):
                            nx, ny = float(tokens[idx_t]), float(tokens[idx_t + 1])
                            cur_x = (cur_x + nx) if cmd == "l" else nx
                            cur_y = (cur_y + ny) if cmd == "l" else ny
                            (pth.lineTo if started else pth.moveTo)(_px(cur_x), _py(cur_y))
                            started = True
                            idx_t += 2
                        elif cmd in ("H", "h"):
                            nx = float(tokens[idx_t])
                            cur_x = (cur_x + nx) if cmd == "h" else nx
                            if started:
                                pth.lineTo(_px(cur_x), _py(cur_y))
                            idx_t += 1
                        elif cmd in ("V", "v"):
                            ny = float(tokens[idx_t])
                            cur_y = (cur_y + ny) if cmd == "v" else ny
                            if started:
                                pth.lineTo(_px(cur_x), _py(cur_y))
                            idx_t += 1
                        else:
                            idx_t += 1
                    if started:
                        c.drawPath(pth, fill=1 if has_fill else 0, stroke=1 if has_stroke else 0)
            c.setDash()

    _render_nodes(root)
    c.restoreState()
    return True


def draw_family_svg_pdf(
    c,
    sku: str,
    view: str,
    cx: float,
    y_bottom: float,
    w_pt: float,
    h_pt: float,
) -> bool:
    """Single-Source ReportLab SVG projection helper anchored at bottom-center `(cx, y_bottom)`."""
    return draw_family_svg_block_pdf(c, sku, view, cx, y_bottom + h_pt * 0.5, w_pt, h_pt)


def insert_family_dxf_block(msp, doc, sku: str, x_mm: float, y_mm: float, rot_deg: float = 0.0, layer: str = "A-FURN") -> str:
    """Ensure a reusable AutoCAD BLOCK exists for `sku` with exact `bbox_mm` and insert an `INSERT` entity at `(x_mm, y_mm)`."""
    from .bim_families import get_family

    fam = get_family(sku)
    w, d = float((fam.get("bbox_mm") or [600, 600])[0]), float((fam.get("bbox_mm") or [600, 600])[1])
    blk_name = "FAM_" + "".join(ch if ch.isalnum() else "_" for ch in str(sku).upper())[:24]
    if blk_name not in doc.blocks:
        blk = doc.blocks.new(name=blk_name)
        blk.add_lwpolyline([(-w * 0.5, -d * 0.5), (w * 0.5, -d * 0.5), (w * 0.5, d * 0.5), (-w * 0.5, d * 0.5)], close=True)
        blk.add_line((-w * 0.5, 0.0), (w * 0.5, 0.0))
    if layer not in doc.layers:
        doc.layers.add(name=layer, color=40)
    msp.add_blockref(blk_name, (float(x_mm), float(y_mm)), dxfattribs={"layer": layer, "rotation": float(rot_deg or 0.0)})
    return blk_name


