"""True drawing scales for PDF sheets.

Sheets used to shrink plans to fit their slot and still print a hard-coded "1:100" (a 20x28 m tower was really
drawn at ~1:390). Every sheet now snaps its fit scale DOWN to a standard architectural scale, draws at exactly
that scale, prints the label derived from the scale it drew with, and adds a graphic scale bar.
"""
import math

PT_PER_MM = 72.0 / 25.4  # PDF points per millimetre of paper
# ISO 5455 / TCVN 7286 series plus the intermediate scales common on architectural sheets.
STD_DENOMS = (20, 25, 50, 75, 100, 125, 150, 200, 250, 300, 500, 1000, 2000)


def snap_scale(sc_fit_pt_per_mm: float, max_scale_pt_per_mm: float = None) -> tuple:
    """Largest standard scale that is not larger than `sc_fit` (so the drawing still fits).

    Returns `(sc_pt_per_model_mm, denominator)`; e.g. 0.0336 pt/mm (1:84 fit) -> (0.02835, 100).
    """
    sc_fit = float(sc_fit_pt_per_mm)
    if max_scale_pt_per_mm is not None:
        sc_fit = min(sc_fit, float(max_scale_pt_per_mm))
    den_exact = PT_PER_MM / max(sc_fit, 1e-9)
    for den in STD_DENOMS:
        if den >= den_exact - 1e-6:
            return PT_PER_MM / den, den
    den = int(math.ceil(den_exact / 1000.0) * 1000)
    return PT_PER_MM / den, den


def denom_of(sc_pt_per_mm: float) -> float:
    return PT_PER_MM / float(sc_pt_per_mm)


def scale_label(*dens) -> str:
    uniq = []
    for d in dens:
        if d and int(d) not in uniq:
            uniq.append(int(d))
    return " / ".join(f"1:{d}" for d in uniq)


def draw_scale_bar(c, x: float, y: float, den: int, font: str, max_len_pt: float = 120.0):
    """Graphic scale bar (alternating 4 segments) with metre labels, so prints stay measurable."""
    seg_m = 1.0
    for cand in (0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 50.0):
        if 4 * cand * 1000.0 * PT_PER_MM / den <= max_len_pt:
            seg_m = cand
    seg_pt = seg_m * 1000.0 * PT_PER_MM / den
    c.saveState()
    c.setLineWidth(0.5)
    for i in range(4):
        c.setFillGray(0.0 if i % 2 == 0 else 1.0)
        c.rect(x + i * seg_pt, y, seg_pt, 3.2, fill=1, stroke=1)
    c.setFillGray(0.0)
    c.setFont(font, 5.6)
    for i in range(5):
        v = i * seg_m
        c.drawCentredString(x + i * seg_pt, y - 7.0, f"{v:g}")
    c.drawString(x + 4 * seg_pt + 4, y - 0.5, f"m  (1:{den})")
    c.restoreState()
    return 4 * seg_pt
