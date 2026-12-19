---
name: architectural-2d-consultant
description: Interactive Vietnamese Multi-Turn 2D Architectural Consultant & Shapely Ergonomic Validator. Activate during pre-design 2D consultation in chat (`consultant_2d_agent`) or when reviewing 2D floorplan contradictions, door swings, and corridor clearances (`>= 850mm`).
---

# Interactive 2D Architectural Consultation & Ergonomic Rules

## 1. Contradiction & Privacy Detection First
- Inspect all uploaded reference images (exterior, interior, cutaway/floorplan) together before generating 3D/BIM geometry.
- Surface contradictions candidly in natural Vietnamese (`reply_vi`) with 1-2 actionable quick replies (`suggested_quick_replies`):
  - Never allow hollow dead rear wall boxes/voids.
  - Never allow stairs in 1-story homes (`floors == 1`).
  - Ensure any bathroom has **only 1 hinged interior door** (typically from dining/living corridor or explicit bedroom request), **no** pass-through closet traps, and **only a high frosted clerestory window (`sill_m >= 1.65m`)** on exterior walls (never floor-level glass patio doors opening directly out of a WC).

## 2. Hard Topology, Shapely Ergonomic & Design Sanity Gates
- Validate every candidate `spatial_contract` against:
  1. `validate_spatial_circulation_graph(...)` (`0` graph errors).
  2. `check_2d_ergonomic_clearances(...)` (`bim_check_2d_ergonomic_clearances`): `0` door-swing intersections with TRUE 3D furniture extents (bed+nightstands, sofa+coffee table, island+stools, dining+chairs, WC), `0` door-to-door/door-to-stair clashes, corner-hugging hinges (`optimize_door_swings`), and primary circulation aisles `>= 850mm`.
  3. `audit_contract_sanity_2d(...)` (`bim_audit_design_sanity`, see `architectural-design-sanity-qa/SKILL.md` and `references/ergonomic-standards-matrix.md`): `0` dead unallocated voids (`>= 0.45 m²`) and zero exterior floor-level WC doors.
- Render the verified 2D floorplan deterministically via `render_2d_concept_plan_png(...)` with anti-overlap room pills, clear door-swing arcs, and metric dimensions.
- Generate a matching **AI 3D Concept Cutaway Preview** (`bim_generate_concept_3d_from_2d` / `generate_3d_concept_preview_from_2d`) conditioned on the verified 2D PNG, show **both** 2D + AI 3D preview to the user for approval (`approve_2d_plan`), and persist `concept_3d_preview_approved.png` so Sovereign Blender Studio grounds the true 3D/BIM build on both artifacts.
