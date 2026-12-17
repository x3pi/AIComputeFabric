"""Dedicated A3 Shop-Drawing Package (`E100–E114`, `M100–M104`, `P100–P117`) for AI Architect MEP."""
from __future__ import annotations

import copy
import os
from typing import Any

from reportlab.lib.pagesizes import A3, landscape
from reportlab.pdfgen import canvas as pdf_canvas

from ..hvac_router import route_building_hvac
from .electrical_sheets import render_electrical_discipline
from .hvac_sheets import render_hvac_discipline
from .plumbing_sheets import render_plumbing_discipline


def generate_mep_shop_drawing_pdf(
    spec: dict[str, Any],
    qto_data: dict[str, Any] | None,
    est_data: dict[str, Any] | None,
    out_dir: str,
    *,
    f_reg: str | None = None,
    f_bld: str | None = None,
) -> dict[str, Any]:
    """Generate dedicated `Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf` covering Electrical, HVAC & Plumbing."""
    from ..drawings_2d import _register_pdf_fonts

    os.makedirs(out_dir, exist_ok=True)
    if not f_reg or not f_bld:
        f_reg, f_bld = _register_pdf_fonts()

    # Ensure HVAC & switch-group fields are hydrated even for older specs
    work_spec = copy.deepcopy(spec)
    if not work_spec.get("hvac_system"):
        work_spec = route_building_hvac(work_spec)

    pdf_path = os.path.join(out_dir, "Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf")
    pw, ph = landscape(A3)
    c = pdf_canvas.Canvas(pdf_path, pagesize=(pw, ph))

    e_codes = render_electrical_discipline(c, work_spec, f_reg, f_bld)
    m_codes = render_hvac_discipline(c, work_spec, f_reg, f_bld)
    p_codes, wc_codes = render_plumbing_discipline(c, work_spec, f_reg, f_bld)
    c.save()

    all_codes = e_codes + m_codes + p_codes
    return {
        "pdf_path": pdf_path,
        "sheet_count": len(all_codes),
        "sheet_codes": all_codes,
        "wc_detail_codes": wc_codes,
    }


__all__ = ["generate_mep_shop_drawing_pdf"]
