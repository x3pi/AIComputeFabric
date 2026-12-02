---
name: woodworking-joinery
description: Design and joinery standards for wood furniture, cabinetry, frames, and boxes — standard sheet/lumber thicknesses, mortise & tenon, dovetail/finger joints, dado/rabbet grooves, dowels, and adhesive mates.
license: MIT
metadata:
  audience: both
---

# Woodworking & Timber Joinery

Use this skill for wooden furniture, desks, cabinets, shelving, acoustic boxes, CNC routered plywood assemblies, and timber frames.

## 1. Standard Stock Dimensions (mm)

- **Sheet goods (Plywood / MDF / Melamine)**: Standard thicknesses `6, 9, 12, 15, 18, 25 mm`. Design slots/dados around actual measured thickness (`t_slot = t_panel + 0.1–0.2 mm` for glue slip fit).
- **CNC routered plywood inside corners**: Include dogbone or T-bone corner reliefs (`R >= cutter_radius`, typically `Ø3.175` / `Ø6.0 mm` bit) so square tenons seat bottom-out without hand-chiseling.

## 2. Traditional & CNC Joinery Rules (`kind: "wood_joint"`)

- **Mortise & tenon**:
  - Set tenon thickness `≈ stock_thickness / 3.0` (`6–14 mm`).
  - Keep mortise cheek walls `>= stock_thickness / 3.0` so cheeks do not split.
  - Through/blind tenon engagement length `>= 1.5 × tenon_width` (or `<= 0.75 × mating_post_width` for blind mortises).
- **Dado & rabbet grooves** (shelving & carcase): Groove depth `0.33–0.50 × panel_thickness` (`6–8 mm` in `18 mm` board); maintain edge margin `>= 12 mm` from board ends on dados.
- **Box / finger & dovetail joints**: Set finger width `~1.0–1.5 × board_thickness`, dovetail slope `1:6` (softwood) to `1:8` (hardwood).
- **Dowel / biscuit / cam-lock knock-down**: Use `Ø8 × 35–40 mm` fluted dowels (at least 2 dowels per rail end, spaced `>= 25 mm` apart) or `Ø15 mm` cam-lock + `Ø5/8 mm` connecting bolt for flat-pack assembly.

## 3. Expansion, Edge Clearance & Audit Metadata

- **Glue-line & assembly contact**: Model nominal zero-gap flush shoulders (`0.0 mm` gap, `<= 0.5 mm^3` solid overlap) or slight `0.1 mm` mortise slip fit.
- Declare `meta["MATES"]` using `"kind": "wood_joint"` (`max_gap: 0.15`, `min_contact_span_mm: 2.0`) or `"kind": "adhesive"` (`max_gap: 0.15`), and set `meta["MATERIALS"]` to `"wood"` / `"plywood"` (`~0.55–0.70 g/cm^3`) and `meta["PURCHASED"]` for hinges, slides, screws, and cam-locks.

