---
name: build123d-assembly-mates
description: Practical build123d 0.13 & OpenCASCADE B-Rep assembly handbook — zero-ghost-gap Port alignment, saddle_trim curved mating, OCCT boolean hygiene, MATES/MATE_RULES schema, and PURCHASED BOM declarations.
license: MIT
metadata:
  audience: both
---

# build123d 0.13 Assembly, Mates & OCCT Hygiene

Use this skill as a practical reference when writing `plan.py` and `assemble(P)` to guarantee watertight OCCT solids and `6/6` B-Rep assembly audit compliance across any domain.

## 1. Zero-Ghost-Gap Positioning (`cadlib.Port`)

- Never leave artificial air gaps (`0.5–3.0 mm`) between fixed parts; flush face contact has `0.00 mm` gap and `0.0 mm^3` overlap, which passes Gate 1 (`no_shared_volume`) cleanly.
- Align mating faces cleanly using ports or shared coordinates:
  ```python
  p_base = cadlib.Port((0, 0, 10.0), normal=(0, 0, 1))
  p_lid = cadlib.Port((0, 0, 0), normal=(0, 0, -1))
  lid_world = cadlib.connect_ports(lid_local, p_lid, p_base, offset=0.0)
  ```
- For curved intersections (pipe on cylinder, spout on body, brace on tube): extend the branch `2–3 mm` into the outer skin and trim cleanly via `cadlib.saddle_trim(branch, target_outer_solid)`.

## 2. OCCT Boolean & Fillet Hygiene

- Avoid exactly coplanar cutting faces when subtracting pockets/bores — extend cutter bodies `0.5–2.0 mm` past exterior faces so `cadlib.cut(...)` produces zero coplanar sliver artifacts.
- Wrap complex compound/boolean results in `cadlib.clean_solid(shape)` and apply cosmetic fillets last via `cadlib.safe_fillet(solid, edges, r)`.
- Use `cadlib.bbox_info(shape)` (`.xmin/.xmax/.dx/.center`) — never call `.translate()`, `.rotate(tuple)`, or `bb.xmax` on raw `build123d` objects.

## 3. Complete `assemble(P)` Metadata Contract (`META`)

Always return rich, domain-accurate `meta` from `assemble(P)`:

- **`GROUND`**: Root fixed part(s), e.g. `["BASE_HOUSING"]` or `["FRAME_MAIN"]`.
- **`MATES`**: List of physical connections using built-in kinds (`rigid_flush`, `rigid_bolted`, `press_fit`, `weld`, `adhesive`, `wood_joint`, `snap_fit`, `threaded`, `spring`, `belt_gear`, `cylindrical_slide`, `revolute_bearing`, `captive_rod`) or any custom `kind` paired with `MATE_RULES`:
  ```python
  meta = {
      "GROUND": ["CASE_BOTTOM"],
      "MATE_RULES": {"dovetail_slot": {"max_gap": 0.2, "min_contact_span_mm": 2.0, "max_overlap_mm3": 1.0}},
      "MATES": [
          {"a": "CASE_BOTTOM", "b": "PCB_MAIN", "kind": "rigid_bolted", "bolts": ["SCREW_M3_*"]},
          {"a": "CASE_BOTTOM", "b": "CASE_TOP", "kind": "snap_fit"},
      ],
      "PURCHASED": ["PCB_MAIN", "SCREW_M3_*"],
      "MATERIALS": {"CASE_*": {"name": "abs", "density": 1.05}},
  }
  ```
- Declare `LOAD_ENDPOINTS` **only** when the product actually transmits structural/contact forces to specific terminal parts (e.g. clamp jaws, hook lugs, feet).

