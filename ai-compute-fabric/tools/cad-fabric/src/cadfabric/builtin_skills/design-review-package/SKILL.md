---
name: design-review-package
description: Multidisciplinary PDR/CDR design-review package structure integrating CadFabric artifacts (spec.md, requirements.json, calc_report.md, bom.csv, audit.json) into a requirements traceability matrix, lightweight DFMEA, BOM Pareto, and readiness checklist.
license: MIT
metadata:
  audience: director
---

# Design Review Package (PDR / CDR)

Use this skill when preparing a formal design review, gate review, DFMEA, requirements traceability matrix, or BOM/risk audit for a CadFabric project.

## 1. Assemble From Verified Project Outputs

Ground every table in actual generated artifacts (`spec.md`, `requirements.json`, `calc_report.md`, `out/bom.csv`, `out/audit.json`) and flag any missing user-supplied cost or supplier lead-time values as `[ESTIMATED]`.

## 2. Core Review Sections

1. **Decision Summary**: Review gate (`Concept`, `PDR`, `CDR`, or `Production`), overall readiness verdict, and open blockers.
2. **Requirements Traceability Matrix (RTM)**: Columns `R-ID | Measurable Requirement | Verification Method (Calc / B-Rep Audit / Check_Auto / Bench Test) | Artifact Evidence | Status (PASS / UNVERIFIED / OPEN)`. Rewrite ambiguous goals into numeric thresholds before tracking.
3. **Lightweight Design FMEA (DFMEA)**: Identify top 5–10 critical interfaces or failure modes with columns `Item/Mate | Failure Mode | Effect | Cause | Severity (1–10) | Occurrence (1–10) | Detection (1–10) | RPN = S×O×D | Mitigation & Owner`. Any failure mode with `Severity >= 8` or `RPN >= 100` requires a concrete CAD, tolerance, or check control.
4. **BOM & Cost/Lead-Time Roll-Up**: Summarize fabricated (`kind=fabricated`) vs commercial off-the-shelf (`kind=purchased` from `meta["PURCHASED"]`) items using measured volume/mass from `bom.csv`, highlighting long-lead items and 80%-cost drivers.
5. **Gate Readiness Checklist**: Score Geometry (`no_shared_volume`, zero floating parts), Mates & Kinematics (`audit.json`), Calculations (`calc_report.md`), DFM/Tolerances, and Documentation as `Ready | Gap | N/A`.

