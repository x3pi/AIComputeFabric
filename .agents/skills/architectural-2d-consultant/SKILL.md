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

## 2. Hard Topology & Shapely Ergonomic Gates
- Validate every candidate `spatial_contract` against:
  1. `validate_spatial_circulation_graph(...)` (`0` graph errors).
  2. `check_2d_ergonomic_clearances(...)` (`bim_check_2d_ergonomic_clearances`): `0` door-swing intersections with WC/bed/kitchen island (`> 0.045 m²`) and primary circulation aisles `>= 850mm`.
- Render the verified 2D floorplan deterministically via `render_2d_concept_plan_png(...)` with anti-overlap room pills, clear door-swing arcs, and metric dimensions before asking user approval (`approve_2d_plan`).
