---
name: dfm-cnc-sheetmetal
description: Design rules for 3-axis CNC machined parts and bent/welded sheet metal — internal pocket corner radii, pocket depth ratios, ISO counterbore/tapped holes, bend radius, K-factor, bend relief slots, and weld joints.
license: MIT
metadata:
  audience: both
---

# DFM for CNC Machining & Sheet Metal

Use this skill for milled aluminum/steel brackets, housings, manifolds, fixture plates, bent sheet-metal chassis, and welded frames.

## 1. CNC Milling Rules (3-Axis Standard Tooling)

- **Internal vertical pocket corners**: Always add fillet `R >= 1.5–3.2 mm` (prefer `R >= 0.55 * tool_D` slightly larger than standard endmill radii so the cutter does not dwell).
- **Pocket depth**: Keep cavity depth `<= 4 × cavity_corner_diameter` (`<= 6 ×` max with relieved necks); keep floor-to-wall fillets `R 1.0–2.0 mm` where non-critical.
- **Minimum thin walls**: `>= 1.0 mm` in aluminum `6061/7075`, `>= 0.8 mm` in steel/stainless to avoid chatter deflection.
- **Machined holes**: Prefer standard drill sizes; keep blind hole depth `<= 4 × D` and leave drill-point clearance below thread depth (`thread_depth + 2.5 × pitch`).

## 2. Standard ISO Metric Fastener Pockets (mm)

| Size | Thru-Hole (Medium) | Counterbore Dia × Depth | Tapped Pilot Drill | Min Edge Dist |
|---|---|---|---|---|
| `M3` | `3.4` | `6.0 × 3.2` | `2.5` | `5.0` |
| `M4` | `4.5` | `8.0 × 4.2` | `3.3` | `6.5` |
| `M5` | `5.5` | `10.0 × 5.2` | `4.2` | `8.0` |
| `M6` | `6.6` | `11.0 × 6.2` | `5.0` | `9.5` |
| `M8` | `9.0` | `15.0 × 8.2` | `6.8` | `12.5` |
| `M10` | `11.0` | `18.0 × 10.2` | `8.5` | `15.5` |

## 3. Sheet Metal Bending & Laser/Turret Rules

- **Standard sheet gauges (`t`)**: Aluminum `1.0, 1.5, 2.0, 3.0, 4.0 mm`; Mild/Stainless steel `1.0, 1.2, 1.5, 2.0, 2.5, 3.0 mm`.
- **Inside bend radius (`R_in`)**: Set `R_in >= 1.0 × t` (`>= 1.5 × t` for `6061-T6` aluminum to prevent outer bend cracking). Default K-factor: `0.33` (`R < t`), `0.40` (`R ≈ t`), `0.44` (`R >= 2t`).
- **Hole/slot setback from bend line**: Maintain edge-to-bend distance `>= 2.5 × t + R_in` (or `>= 4 × t` for long slots parallel to the bend) so holes do not ovalize during brake forming.
- **Bend relief slots**: When a flange stops short along an edge, cut relief slots of width `>= max(t, 1.5 mm)` and depth `>= t + R_in`.
- **Minimum flange length**: Keep return flange height `>= 4 × t + R_in` for reliable V-die engagement.

## 4. Weldments & Assembly Mates

- Keep welded interfaces flush (`0.00 mm` nominal contact) or specify chamfered bevels; declare `{"a": ..., "b": ..., "kind": "weld"}` in `meta["MATES"]` (`max_gap <= 0.10 mm`, contact span `>= 1.5 mm`).
- List off-the-shelf fasteners, dowels, and PEM self-clinching nuts explicitly in `meta["PURCHASED"]`.

