---
name: machine-element-sizing
description: Self-contained engineering sizing formulas for bolted joints, fatigue-loaded shafts, rolling bearings (L10 life), helical springs, fillet welds, and spur gears using SI units inside calc.py (englib.CalcSuite).
license: MIT
metadata:
  audience: director
---

# Machine Element Sizing

Use this skill during research and `calc.py` verification whenever sizing or verifying bolts, rotating shafts, rolling bearings, springs, fillet welds, or spur gears in SI units (`N`, `mm`, `MPa`, `N*mm`, `rpm`).

## 1. Bolted Joints (`ISO 898-1`)

- Grades `(Sy, Su)` MPa: `4.6: (240, 400)`, `8.8: (640, 800)`, `10.9: (900, 1000)`, `12.9: (1080, 1200)`.
- Tensile stress area `As` (`mm^2`): `M4=8.78`, `M5=14.2`, `M6=20.1`, `M8=36.6`, `M10=58.0`, `M12=84.3`, `M16=157.0`.
- Recommended preload: `Fi = 0.75 * 0.9 * Sy * As`, tightening torque `T ≈ 0.2 * Fi * d` (`N*mm`). Shear capacity per shear plane (factor `gamma_M2 = 1.25`): `Fv_Rd = 0.6 * Su * As / 1.25` (or `0.5` for grades `>= 10.9`).

## 2. Shafts Under Combined Bending & Torsion

- Nominal alternating bending stress `sigma_a = Kf * 32 * Ma / (pi * d^3)`; steady torsional shear `tau_m = Kfs * 16 * Tm / (pi * d^3)`.
- Von Mises equivalent stresses: `sigma_ea = sigma_a`, `sigma_em = sqrt(3) * tau_m`.
- Modified Goodman fatigue safety factor (endurance limit `Se ≈ 0.5 * Su * ka * kb`, default first-pass derating `~0.4 * Su`):
  `1 / n_f = sigma_ea / Se + sigma_em / Su` (target `n_f >= 1.5–2.0`, static yield `Sy / (sigma_ea + sigma_em) >= 1.5`).

## 3. Rolling Bearings & Helical Compression Springs

- **Rolling bearing life**: `L10_rev = (C / P) ** p * 1e6` (`p = 3` ball, `10/3` roller); hours `L10h = L10_rev / (60 * rpm)` (adjust by `a1` for reliability `> 90%`, e.g., `0.62` for 95%, `0.21` for 99%). Target `L10h >= design_hours`.
- **Helical compression spring** (wire `d`, mean coil `D`, index `C = D / d` keep `4 <= C <= 12`, active coils `Na`):
  - Spring rate: `k = G * d^4 / (8 * D^3 * Na)` (`G ≈ 79300 MPa` spring steel).
  - Wahl factor: `Kw = (4*C - 1) / (4*C - 4) + 0.615 / C`.
  - Max shear stress: `tau = Kw * 8 * F_max * D / (pi * d^3)` (keep `tau <= 0.45 * Su` static, or `<= 0.35 * Su` cyclic).

## 4. Fillet Welds & Lewis Spur Gear Screening

- **Fillet weld** (leg `h`, throat `a = 0.707 * h`, total length `L`): average throat stress `tau_w = F / (a * L)` against allowable electrode shear (`~0.30 * Su_electrode`, e.g. E70 `482 MPa -> 145 MPa`).
- **Spur gear screening** (module `m`, teeth `N`, face width `b`, Lewis form factor `Y ≈ 0.154 - 0.912 / N` for 20 deg full-depth, `y_lewis = pi * Y`): tangential force `Wt = 2 * T / (m * N)`, bending stress `sigma_b = Wt / (b * m * y_lewis)` multiplied by dynamic velocity factor `Kv = (3 + V_ms) / 3` (`AGMA` or `ISO 6336` needed for final contact pitting checks).

