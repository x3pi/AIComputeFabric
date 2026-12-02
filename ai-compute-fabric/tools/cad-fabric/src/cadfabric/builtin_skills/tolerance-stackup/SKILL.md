---
name: tolerance-stackup
description: Self-contained 1-D linear tolerance stack-up analysis (worst-case, RSS, asymmetric mean shift, contributor ranking) and ISO 286 shaft/hole fit selection for calc.py and spec.md.
license: MIT
metadata:
  audience: director
---

# Tolerance Stack-Up & Fits (`ISO 286`)

Use this skill whenever an assembly gap, axial end-play, interference fit, or multi-part alignment depends on cumulative part and fastener tolerances.

## 1. Loop Convention & Dimension Table

1. Define the target functional gap/clearance (`[LSL, USL]` in mm).
2. Walk the closed dimension chain around the loop in one consistent direction from side A of the gap to side B: dimensions pointing in the positive gap-opening direction get sign `s_i = +1`, opposing dimensions get `s_i = -1` (use partial derivative `d_gap / dx_i` for levered 2-D/3-D chains).
3. Convert asymmetric tolerances `(+plus_i / -minus_i)` into centered mean and half-band:
   - `mean_i = nom_i + 0.5 * (plus_i - minus_i)`
   - `half_tol_i = 0.5 * (plus_i + minus_i)`
4. Convert GD&T callouts before entering the chain: positional diameter `ØT` -> `+-T/2` radial contribution; flatness or parallelism `F` -> `+-F/2` surface variation row.

## 2. Analytical Stack-Up Equations (`calc.py`)

Compute directly inside `englib.CalcSuite`:

- **Nominal & mean gap**: `gap_mean = sum(s_i * mean_i)`
- **Worst-Case band**: `tol_wc = sum(abs(s_i) * half_tol_i)` -> `[gap_mean - tol_wc, gap_mean + tol_wc]`
- **Root Sum of Squares (RSS, 3-sigma normal assumption)**: `tol_rss = sqrt(sum((s_i * half_tol_i) ** 2))` -> `[gap_mean - tol_rss, gap_mean + tol_rss]`
- **Variance contribution ranking**: `pct_rss_i = 100.0 * (s_i * half_tol_i) ** 2 / (tol_rss ** 2)`. Tighten ONLY the top 1–2 highest-percentage contributors if RSS exceeds limits; loosen contributors under `5%` to cut machining cost.

## 3. Recommended Practical Fits (mm)

- **Nominal 10–30 mm shafts/bores (ISO 286)**:
  - Free sliding / bearing outer housing fit (`H7/g6`): `+0.007` to `+0.041` mm diametral clearance.
  - Snug location / dowel pin slip (`H7/h6`): `0.000` to `+0.034` mm clearance.
  - Transition / light keyed hub (`H7/k6`): `-0.015` to `+0.019` mm.
  - Press / interference pin (`H7/p6`): `-0.035` to `-0.001` mm interference.
- If worst-case fails while RSS passes comfortably (`<= 2700 ppm` outside `[LSL, USL]`), add a shim, wave washer, or slotted adjustment feature in `spec.md`.

