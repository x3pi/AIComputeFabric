---
name: sealing-fluid-fittings
description: Design and sizing standards for static and dynamic O-ring grooves, flat gaskets, IP65/IP67 enclosure perimeter seals, fluid manifold ports (BSPP/NPT/SAE O-ring boss), and thin-wall pressure vessel checks.
license: MIT
metadata:
  audience: both
---

# Sealing, Gaskets & Fluid Fittings

Use this skill for waterproof housings (IP65/IP67), pressurized chambers, hydraulic/pneumatic manifolds, pump/valve bodies, and sealed lids.

## 1. O-Ring Gland Sizing (Face & Radial Seals)

Size rectangular O-ring glands from actual cross-section diameter `W` (`1.78, 2.62, 3.53, 5.33 mm` AS568 or metric `1.5, 2.0, 2.5, 3.0 mm`):

- **Compression squeeze**:
  - Static face or radial seal: `20–30%` of `W` (gland depth `d = 0.72–0.80 × W`).
  - Dynamic reciprocating / slow rotary seal: `10–20%` of `W` (`d = 0.82–0.88 × W`).
- **Gland fill**: Groove width `G = 1.25–1.40 × W` so cross-sectional groove fill stays `<= 85%` (leaves volume for thermal expansion and tolerance stack-up).
- **Corner & entry geometry**: Round groove bottom inside corners `R = 0.25–0.40 × W`, outer lip edges `R = 0.1–0.2 mm`, and add a `15–20 deg` radial lead-in chamfer (`>= 0.8 mm`) on piston/bore entries so installation never pinches the elastomer.

## 2. Enclosure Perimeter Seals & Flat Gaskets

- **IP65 / IP67 lid groove**: Use a tongue-and-groove stepped channel with compressive stops (metal-to-metal or rigid lid flange landing flush at `0.00 mm`) so bolts bottom cleanly without over-crushing the rubber cord.
- **Flat gaskets** (silicone, EPDM, compressed fiber): Target `25–35%` compression; place clamping bolts on pitch `<= 5–7 × flange_thickness` around ports and corners to prevent flange bowing and weep paths.

## 3. Manifold Ports & Pressure Checks (`calc.py`)

- **Fluid ports**: Leave wrench-swing clearance (`>= 1.8 × hex_across_flats`) around BSPP (`G1/8–G1/2` with flat elastomer washer spotface `OD + 4 mm`), NPTF, or ISO 6149 O-ring boss ports. Keep minimum wall thickness between adjacent internal cross-drilled passages `>= 2.5–3.0 mm`.
- **Pressure vessel hoop check**: Check cylindrical wall margin in `englib.CalcSuite`: `sigma_h = P_max * r_inner / t_wall` (`SF >= 2.5–3.5` vs material yield, or `>= 4.0` for plastics).
- Declare gasket/seal interfaces in `meta["MATES"]` (`"kind": "press_fit"` or `"rigid_flush"`, `"max_overlap_mm3": 3.0`), set elastomer material density `~1.1–1.3 g/cm^3`, and list O-rings and commercial fittings in `meta["PURCHASED"]`.

