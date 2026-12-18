"""Dedicated A3 Shop-Drawing Package (`ME-00..07` / `P-00..06`, legacy `E100–E114`, `M100–M104`, `P100–P117`)."""
from __future__ import annotations

from typing import Any

from .mep_dxf import generate_mep_cad_dxf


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
    from ..dossier.mep_sheets import generate_mep_dossier_pdf

    return generate_mep_dossier_pdf(spec, qto_data, est_data, out_dir, f_reg=f_reg, f_bld=f_bld)


__all__ = ["generate_mep_cad_dxf", "generate_mep_shop_drawing_pdf"]
