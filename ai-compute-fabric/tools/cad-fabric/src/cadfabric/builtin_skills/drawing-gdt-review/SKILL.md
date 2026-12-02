---
name: drawing-gdt-review
description: Engineering drawing and GD&T compliance checklist (ASME Y14.5-2018 and ISO 1101 / ISO 8015) covering datum precedence, basic dimensions, Rule #1 envelope, MMC/LMC, and manufacturing process tolerance limits.
license: MIT
metadata:
  audience: director
---

# Engineering Drawing & GD&T Review

Use this skill when generating manufacturing specifications, dimensioning critical interfaces, or reviewing exported technical drawings (SVG/DXF/PDF) for GD&T correctness and inspectability.

## 1. Core GD&T Validity Rules

- **Standard declaration**: Explicitly lock one standard per project — either `ASME Y14.5-2018` (third-angle default, Rule #1 envelope applies) or `ISO 8015 / ISO 1101` (independency principle by default unless `(E)` envelope is stated).
- **Datum precedence (`A | B | C`)**: Datums must match physical assembly order — Primary `A` constrains `3` DoFs (planar mating face), Secondary `B` constrains `2` DoFs (perpendicular pin/edge or bore axis), Tertiary `C` constrains `1` DoF (anti-rotation).
- **Basic dimensions with Position**: Every feature controlled by `Position` or `Profile` to datums MUST locate via boxed **Basic** dimensions (no stacked `+-` tolerances to the same feature).
- **Size vs Form**: Flatness, straightness, or cylindricity tolerances MUST be strictly tighter than the feature's bilateral size tolerance; `MMC` / `LMC` modifiers apply ONLY to features of size (holes, pins, slots), never planar surfaces.
- **Avoid deprecated symbols**: Under `ASME Y14.5-2018`, replace `Concentricity` and `Symmetry` with `Position`, `Profile of a Surface`, or `Runout` (circular/total runout relative to a datum axis).

## 2. Achievable General Tolerances by Process (mm)

Never call out tighter tolerances in `spec.md` than the intended process holds economically:

| Process | General Linear `+-` | Hole Dia `+-` | Flatness / mm | Practical Min Corner R |
|---|---|---|---|---|
| **FDM 3D Print (`0.4 mm`)** | `+-0.20–0.30` | `+-0.20` | `~0.25 / 100 mm` | `0.6` |
| **MSLA / SLA Resin** | `+-0.10–0.15` | `+-0.10` | `~0.10 / 100 mm` | `0.3` |
| **CNC Milling (`ISO 2768-m`)** | `+-0.05–0.15` | `+-0.02–0.05` (reamed `H7`) | `~0.03 / 100 mm` | `1.5–3.2` |
| **Sheet Metal Laser + Bend** | `+-0.20–0.50` (bend) / `+-0.15` (cut) | `+-0.10` | `~0.30 / 100 mm` | `t` (inside bend) |
| **Injection Molding** | `+-0.10–0.20` | `+-0.08` | `~0.15 / 100 mm` | `0.5` |

## 3. Severity Triage for Drawing Audits

Rank findings clearly: **Critical** (contradictory or uninspectable), **Major** (ambiguous datum or oversized tolerance breaks assembly fit), **Minor** (drafting convention), and **Suggestion** (loosen non-mating tolerances to reduce cost).

