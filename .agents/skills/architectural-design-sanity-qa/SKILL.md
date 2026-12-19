---
name: architectural-design-sanity-qa
description: Audit, prevent, and repair absurd architectural, interior, WC, door-swing, aisle, multi-storey stacking, and accessibility errors (`S1..S8`) across 2D contracts, OpenBIM `design_spec.json`, and Blender 3D cutaways. Activate whenever generating, editing, debugging, or reviewing floorplans, room furniture, bathrooms, doors, dead floorplan voids, `bim_audit_design_sanity`, `bim_generate_concept_3d_from_2d`, or Role 7 sign-off.
---

# Architectural Design Sanity QA (`S1..S8`)

Enforce **one canonical orientation + TRUE 3D footprint contract** (`bim_families`), **zero door/furniture/stair collisions**, **zero dead voids**, **multi-storey wet-stack hygiene**, and **real rendered cutaway inspection** — aligned with **NKBA**, **Neufert**, **Solibri (`SOL/176`, `SOL/208`)**, **ISO 21542 / ADA**, and **QCVN 04:2021 / QCVN 10:2014/BXD**.

## 1. Progressive Disclosure Resources
- Before tuning clearances, step-down hierarchies, or tight-lot compromises, read [references/ergonomic-standards-matrix.md](references/ergonomic-standards-matrix.md).
- Before repairing layout defects or reviewing cutaway renders, read [references/anti-absurdity-checklist.md](references/anti-absurdity-checklist.md).
- To run a deterministic `S1..S8` audit from shell (including exact `max_door_fx_overlap_mm2`), execute:
  ```bash
  ai-architect-backend/.venv/bin/python .agents/skills/architectural-design-sanity-qa/scripts/audit_project_sanity.py --spec <path/to/design_spec.json> [--fix] [--json]
  ```

## 2. Eight Deterministic Sanity Gates (`S1..S8`)
Run `bim_audit_design_sanity` (or the CLI script above) and confirm **`0` errors**:
1. **`S1_wall_anchor`**: Back-mounted items (`SAN-TOILET*`, `SAN-BASIN*`, `FURN-WARDROBE*`, `FURN-BED*`, `KIT-HOME*`, `FURN-TV-WALL*`, `FURN-ALTAR*`) flush to solid walls using `fixture_world_back_center_mm` (zero floating mirrors, zero backing over doors/low windows).
2. **`S2_front_approach_clearance`**: Clear standing/legroom zone along `front_unit_xy` (toilet `>= 520×420mm`, basin `>= 500×460mm`, wardrobe `>= 500mm`, kitchen `>= 720mm`, shower door `>= 520mm`).
3. **`S3_door_to_fixture_reachability`**: Connected free-floor component from every room door reaches every functional fixture.
4. **`S4_door_swing_clear`** (`SOL/176`, `SOL/208`, `ISO 21542`):
   - Hinged door vs TRUE 3D furniture `<= 0.004 m²` (`0.0` target with `35mm` breathing buffer).
   - `DOOR_TO_DOOR_SWING_COLLISION` (`<= 0.012 m²`) and `DOOR_SWING_STAIR_COLLISION` (`<= 0.010 m²`).
   - Sliding door `550mm` band; wide multi-panel shop doors (`> 1600mm`) twin sectors + `650mm` band.
   - `DOOR_LATCH_PINCH` against tall fixtures (`h >= 1600mm`: `220mm` warn standard / `450mm` error in `elderly_friendly` mode).
5. **`S5_no_dead_voids`**: Zero sealed unallocated gaps (`>= 0.35 m²`, `min(dx, dy) >= 240mm`) inside building envelopes.
6. **`S6_sanitary_and_privacy`**: Max 1 toilet, 1 basin, 1 shower per WC; width `>= 1100mm`; zero exterior floor-level WC doors.
7. **`S7_fixture_overlap_containment`**: TRUE 3D pairwise overlaps `<= 0.001 m²` (including cross-room), containment `<= 0.002 m²`, and `FURNITURE_CRAMPED_AISLE` (`>= 750mm` cabinet↔island/dining, `>= 650mm` island↔dining, `>= 550mm` bed↔wardrobe, `>= 450mm` loose lounge pairs).
8. **`S8_habitability_and_stacking`** (`QCVN 04/10`, `Neufert`, `ISO 21542`):
   - Bedrooms: `>= 7.0 m²` hard floor (`>= 9.0 m²` QCVN 04 warning) + exterior daylight window check.
   - Multi-storey hygiene: `WC_STACKED_OVER_KITCHEN_OR_ALTAR` ban (`> 0.20 m²`).
   - Living room: TV↔sofa distance `>= 1500mm` warning + `BLOCKED_TV_SIGHTLINE` hard error.
   - When `elderly_friendly=True`: `F1` living/bedroom `Ø1500mm` wheelchair turning circle (`MISSING_WHEELCHAIR_TURN_1500`) and `F1` WC door `>= 800mm` (`WC_DOOR_TOO_NARROW_QCVN10`).

## 3. Canonical Solvers & Pre-Design Workflow
- Always assign orientations via `bim_families.rot_deg_for_back_wall`, TRUE 3D footprints via `bim_families.fixture_world_footprint_pts_mm`, corner-hugging door hinges via `nl_planner.optimize_door_swings`, WC layouts via `solve_wc_sanitary_layout` (≤2 adjacent wet walls, dry→wet order), and habitable rooms via `spatial_solver.find_clash_free_pose_in_room` (automatic step-down & island drop).
- During initial 2D consultation (`consultant_2d_agent`), pass `audit_contract_sanity_2d`, render 2D plan PNGs, generate matching AI 3D preview (`bim_generate_concept_3d_from_2d`), sync all storeys (`F1..Fn`) on approval, and visually inspect **all** rendered `iso_3d_F*.png` + `wc_3d_*.png` via `read_file`.
