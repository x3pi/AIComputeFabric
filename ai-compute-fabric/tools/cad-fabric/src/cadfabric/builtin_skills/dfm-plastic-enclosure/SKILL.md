---
name: dfm-plastic-enclosure
description: Design rules for 3D-printed and injection-molded plastic enclosures, covers, bezels, and housings — uniform wall thickness, stiffening ribs, screw bosses, heat-set inserts, cantilever snap-fits, draft angles, and mating clearances.
license: MIT
metadata:
  audience: both
---

# DFM for Plastic Enclosures (3D Print & Injection Molding)

Use this skill whenever designing plastic housings, hinged lids, handheld covers, consumer cases, or multi-part enclosures.

## 1. Wall Thickness & Stiffening Ribs

- **Uniform walls**: Keep main enclosure walls constant at `1.8–2.5 mm` (FDM `0.4 mm` nozzle) or `1.5–3.0 mm` (injection molding ABS/PC/PA) to avoid sink marks and warp.
- **Rib geometry**: Set rib base thickness to `0.50–0.60 × wall` (`0.9–1.4 mm`), rib height `<= 3.0 × wall`, root fillet `0.25–0.50 × wall`, and draft `0.5–1.0 deg` for molded parts.
- **Draft angles** (molded parts): `1.0–2.0 deg` on outer/inner vertical walls; `>= 3.0 deg` on textured faces.

## 2. Screw Bosses & Heat-Set Inserts

Keep boss outer diameter `OD >= 2.0 × insert_OD` (or `>= 2.2 × screw_d` for self-tapping) and attach isolated bosses to side walls with radial gussets:

| Thread | Clearance Hole (mm) | Self-Tap Pilot (mm) | Heat-Set Insert Hole (mm) | Insert Depth (mm) | Min Boss OD (mm) |
|---|---|---|---|---|---|
| `M2` | `2.4` | `1.6` | `3.2` | `4.0` | `5.5` |
| `M2.5` | `2.9` | `2.0` | `3.6` | `5.0` | `6.5` |
| `M3` | `3.4` | `2.5` | `4.0` | `5.7–6.5` | `8.0` |
| `M4` | `4.5` | `3.3` | `5.6` | `8.2` | `10.5` |

## 3. Cantilever Snap-Fits (`kind: "snap_fit"`)

- Taper cantilever beam thickness linearly from `h_root` at the base to `0.5 * h_root` at the hook tip so bending strain distributes evenly.
- Typical beam proportions: length `L = 10–18 mm`, root thickness `h = 1.2–1.8 mm`, width `b = 4–8 mm`, hook undercut `y = 0.8–1.4 mm`, retention face `45 deg` (removable) or `85–90 deg` (permanent), lead-in nose `25–35 deg`.
- Check maximum bending strain: `eps = 1.5 * h * y / (L * L)` (`K`-factor tapered `~1.09`; keep `eps <= 0.02` for ABS/PETG or `<= 0.04` for Nylon/PP).
- Add a `0.20–0.35 mm` radial/lateral clearance around snap hooks in the mating pocket and declare `{"a": ..., "b": ..., "kind": "snap_fit", "max_gap": 0.35}` in `meta["MATES"]`.

## 4. Lid Step Lip & Port Cutouts

- **Step/tongue-and-groove seam**: Step depth `1.5–2.5 mm` with `0.20 mm` radial slip fit (FDM) or `0.10–0.15 mm` (molded/SLA) per side so halves index flush (`0.0 mm` axial face touch).
- **Port & button windows**: Oversize connector bezel openings by `+0.3–0.5 mm` all around (`USB-C ~ 9.6 × 3.8 mm` nominal cutout) and chamfer outer lip edges `0.4–0.8 mm` for clean assembly feel.

