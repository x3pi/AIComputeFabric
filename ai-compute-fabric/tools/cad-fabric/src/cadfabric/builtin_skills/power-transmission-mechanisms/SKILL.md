---
name: power-transmission-mechanisms
description: Engineering sizing and CAD interface standards for gears, timing belts, leadscrews/threads, helical springs, parallel keys, and linkages — exact center distances, pitch geometry, clearances, and mate declarations.
license: MIT
metadata:
  audience: director
---

# Power Transmission & Mechanisms

Use this skill for gearboxes, belt/pulley drives, linear leadscrew actuators, spring-return mechanisms, keyed shafts, and cam/4-bar linkages.

## 1. Spur Gears & Belt/Chain Drives (`kind: "belt_gear"`)

- **Standard involute spur gears** (`20 deg` pressure angle):
  - Pitch diameter: `d = m * z`, Addendum `ha = m`, Dedendum `hf = 1.25 * m`.
  - Exact center distance: `a = m * (z1 + z2) / 2.0`. Add nominal radial backlash clearance (`0.05–0.12 mm`) on tooth thickness or center distance in functional assemblies; never interpenetrate solid gear teeth.
  - Minimum tooth count without undercut (`20 deg`): `z_min >= 17` (or `>= 14` with profile shift).
- **GT2 / HTD timing belts & pulleys**:
  - `GT2` (`pitch = 2.0 mm`): pulley pitch diameter `dp = 2.0 * N / pi`; flange rim outside diameter `d_flange ≈ dp + 2.5 mm`.
  - `HTD-3M` / `HTD-5M`: provide adjustable slotted motor mount (`+-4–8 mm` tensioning travel along belt line).
- Declare gear/pulley pairs in `meta["MATES"]` with `{"a": ..., "b": ..., "kind": "belt_gear"}`.

## 2. Leadscrews, Ballscrews & Threaded Fasteners (`kind: "threaded"`)

- Keep internal/external modeled threads slightly relieved or mate nominal cylinders cleanly with `{"a": ..., "b": ..., "kind": "threaded", "max_gap": 0.40}` and list commercial screws/nuts in `meta["PURCHASED"]`.
- **Axial engagement**: Minimum metallic thread engagement length `>= 1.5 × D` in steel, `>= 2.0 × D` in aluminum, `>= 2.5 × D` in plastics.
- Include thrust bearings or axial retention shoulders at one end of every driven leadscrew (`SF >= 1.5` against column buckling).

## 3. Springs & Keys (`kind: "spring"`)

- **Compression springs**: Verify working compressed height `L_work >= L_solid + 0.15 * total_deflection` (`L_solid ≈ (N_total + 1) * d_wire`) so coils never bind solid; model spring seat pockets (`0.3–0.5 mm` radial guide clearance) around end coils.
- **Parallel keys (DIN 6885-A)**: Match shaft diameter range cleanly (e.g., `Ø12–17 -> 5×5 mm`, `Ø17–22 -> 6×6 mm`, `Ø22–30 -> 8×7 mm`, `Ø30–38 -> 10×8 mm`) with keyway fillet `0.2–0.4 mm`.

## 4. Linkages & Collision Verification

- Verify kinematic motion extrema in `calc.py` before CAD modeling (Grashof condition `S + L <= P + Q` for crank-rocker continuous rotation) and declare `stroke` or multi-pose `check_auto.py` collision clearance checks so moving arms/cams never sweep through housing walls.

