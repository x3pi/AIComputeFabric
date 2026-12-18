"""Dedicated A3 Structural Shop-Drawing Package (`KC-00..KC-40`, legacy `S100–S110`) per TCVN 5574:2018 (`Null != 0` safe)."""
from __future__ import annotations

from typing import Any


def generate_struct_shop_drawing_pdf(
    spec: dict[str, Any],
    qto_data: dict[str, Any] | None,
    est_data: dict[str, Any] | None,
    out_dir: str,
    *,
    f_reg: str | None = None,
    f_bld: str | None = None,
) -> dict[str, Any]:
    """Generate dedicated `Ho_So_Ban_Ve_Ket_Cau_A3.pdf` (`KC-00..KC-40` + `S100–S110`) respecting `Null != 0` BBS safety boundary."""
    from ..dossier.struct_sheets import generate_struct_dossier_pdf

    return generate_struct_dossier_pdf(spec, qto_data, est_data, out_dir, f_reg=f_reg, f_bld=f_bld)


__all__ = ["generate_struct_shop_drawing_pdf"]
