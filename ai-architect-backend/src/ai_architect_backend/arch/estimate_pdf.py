"""Standalone Vector `estimate.pdf` A3 Dossier Exporter (`DT-00..DT-N`)."""
from __future__ import annotations

import os
from typing import Any

from .dossier.boq_sheets import generate_boq_dossier_pdf


def export_estimate_pdf(
    qto_data: dict[str, Any],
    est_data: dict[str, Any],
    out_pdf_path: str,
    spec: dict[str, Any] | None = None,
) -> str:
    """Export reproducible Vietnamese Cost, Engineering Sanity & Procurement BOM A3 Dossier (`estimate.pdf`)."""
    abs_out = os.path.abspath(out_pdf_path)
    parent = os.path.dirname(abs_out)
    draw_copy = None
    if os.path.basename(parent) == "cost":
        draw_copy = os.path.join(os.path.dirname(parent), "drawings", "Ho_So_Du_Toan_A3.pdf")
    generate_boq_dossier_pdf(
        qto_data,
        est_data,
        abs_out,
        spec=spec,
        copy_to_drawings_path=draw_copy,
    )
    return out_pdf_path
