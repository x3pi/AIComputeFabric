"""CadFabric Architectural & OpenBIM Pipeline (`cadfabric arch`).

Engineering-first parametric building design:
  DesignSpec JSON + 4 Verified Libraries -> CellComplex 2D + CP-SAT Layout
  -> IFC4 (IfcOpenShell) + Fabrication STEP (build123d) -> 6 Independent Gates + IDS
  -> 4-Layer QTO & Decimal VND Estimate (Null != 0) -> Smart SVG / DXF / PDF / GLB / Cycles AgX.
"""

__all__ = ["ARCH_MODES", "EPISTEMIC_STATUSES"]

ARCH_MODES = ("concept", "design", "estimate", "detailed")
EPISTEMIC_STATUSES = ("VERIFIED", "USER_CONFIRMED", "ASSUMED", "MISSING", "STALE")

