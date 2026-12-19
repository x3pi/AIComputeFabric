---
name: architectural-2d-3d-parity
description: Sovereign Agent-First 2D-to-3D Architectural Parity runbook combining pre-design 2D analysis (all storeys), full metric brief injection, macro-before-micro Sovereign 3D execution, dual-layer (deterministic geometry + VLM ortho cutaway) parity verification, and Role 7 cross-discipline QA gating. Activate whenever designing, auditing, or fixing 2D floorplan ↔ 3D Blender/BIM mismatches.
---

# Architectural 2D ↔ 3D Parity Workflow (Sovereign Agent-First)

Use this skill whenever designing, debugging, or verifying architectural projects so the 3D Blender model (`sovereign_studio`), OpenBIM specification (`design_spec.json` / `design.ifc`), and 2D technical drawings share **one mathematically and visually verified truth** across every storey.

## Architecture Principle: Two-Layer Hybrid (SSOT + Agentic Critic)
- **Do NOT strip creative authority from the 5 Specialist Zone Agents** (`Z01`–`Z04b`). Converting 2D plans into static boxed extrusions produces rigid, non-photorealistic geometry.
- **DO separate deterministic truth from agentic craft**:
  1. **Deterministic 2D Substrate & Geometric Guardrails**: Hard code solves and enforces footprint dimensions, storey elevations, closed exterior wall boundaries, door/window schedule counts, stair shaft stacks, and containment bounds.
  2. **Creative 3D Agents + VLM Spatial Parity Critic**: Specialist agents write full `bpy`/`bmesh` architectural scripts constrained to the 2D substrate, while a dedicated VLM Spatial Parity Critic compares rendered 3D orthographic cutaway views directly against the approved 2D floorplans and issues surgical `edit_file` tickets to owning zones.

---

## Stage 1 — Pre-Design 2D Analysis & Multi-Storey Spatial Contract
1. **Analyze Inputs First (`consultant_2d_agent`)**:
   - Inspect text prompts AND all uploaded reference photos (exterior, interior, floorplan/cutaway) before writing any 3D code — whether or not the user uploaded floorplan images.
   - Detect architectural contradictions upfront (e.g., stairs in 1-story buildings, hollow dead rear voids, multi-door WC traps, missing vertical stair/wet-shaft continuity in multi-story homes).
2. **Solve & Validate ALL Storeys (`F1..Fn, ROOF`)**:
   - Run CP-SAT layout packing + Shapely ergonomic clearance checks (`>= 850mm` circulation aisles, `0` door-swing collisions) for **every habitable storey**, not just `F1`.
   - Lock vertical continuity across storeys: stair `x, y, w, d` and stacked wet/MEP shafts must align vertically between `F1`, `F2`, and `ROOF`.
3. **Render & Lock 2D SSOT Before 3D**:
   - Render deterministic 2D floorplan PNG/SVG views (`plan_F1`, `plan_F2`, ...) with room dimensions, wall thicknesses, stair arrows, and door-swing arcs.
   - Freeze `inputs/spatial_layout_contract.json`, `design_spec.json` (with `spatial_layout_contract_synced = true`), and `design.ifc` **before** launching 3D generation.

## Stage 2 — Full Metric Injection into Sovereign 3D Brief
1. When preparing `sovereign_studio/brief.json` (`_distill_bim_brief`), never pass `area_m2: null` or room names without geometry.
2. Serialize verbatim into `brief.json`:
   - Buildable site footprint `(W, D)` and setbacks.
   - Per-storey room polygons/rects `(x_mm, y_mm, w_mm, d_mm)` and wall segment endpoints for EVERY storey (`F1..Fn`).
   - Exact opening list (Exterior/Interior Doors + Windows with host wall, sill/head height, width) and vertical stair/MEP shaft bounding boxes.
   - Slab Z-datums (`z_datums_m`) and paths to rendered 2D plan PNGs (`plan_F1`, `plan_F2`, ...) in `resources_manifest.json`.

## Stage 3 — Macro-Before-Micro Sovereign 3D Execution
### Single-Owner Zone Contract (Zero Duplicate Cross-Zone Geometry)
| Zone / Module | Sole Ownership Scope | Strictly Forbidden |
|---|---|---|
| `zone_01` (`mod_01_structure_envelope.py`) | Exterior structural shell, floor slabs with stairwell openings, RC columns/beams, roof structure | **NEVER** generate `Env_IntWc*` interior partition walls or finished `Env_Stair_*` boxes when `zone_04a` builds them |
| `zone_02` (`mod_02_facade_joinery.py`) | Exterior doors/windows (`is_exterior == True`), facade mullions, trim, balconies, gate/fence | **NEVER** generate `Fac_IntDoor*` interior door frames or leaves |
| `zone_04a` (`mod_04a_interior.py`) | Interior partition walls (`IntPart_*`), interior doors (`IntDoorLeaf_*` strictly honoring 2D `swing_dir` & `hinge_side`), finished stairs (`Int_Stair_*`), WC fixtures, synced furniture | **NEVER** invent conflicting stair offsets or ignore `swing_dir`/`hinge_side` (which causes reversed WC/bedroom V-clashes) |

1. **Macro Structural Shell First (`zone_01` / `mod_01_structure_envelope.py`, `zone_02` / `mod_02_facade_joinery.py`)**:
   - Anchor exterior walls, slabs, cantilevered volumes, and roof footprint directly to the approved 2D polygon (`±0.15m` max tolerance).
   - Form a **watertight closed exterior loop** on every storey — zero unclosed rear or side wings, zero orphan floating balconies or stairs outside the 2D building polygon.
   - Carve exact stairwell slab openings matching the 2D stair bbox and align internal partition walls + openings to `spatial_layout_contract.json`.
2. **Micro Interior, PBR & Landscape (`zone_04a`, `zone_03`, `zone_04b`)**:
   - Place all interior rooms, bespoke furniture (`mod_04a_interior.py`), fixtures, and interior lighting (`mod_03_materials_lighting.py`) strictly inside the storey's closed 2D envelope polygon (`0` outside-envelope objects).
   - Resolve orchestrator and critic models dynamically via `model_registry.resolve_sovereign_model("auto")` (`agy` when configured in Admin).

## Stage 4 — Hybrid Parity Verification Loop (Deterministic + VLM Critic)
1. **Per-Storey Orthographic Plan Cutaway Rendering**:
   - In addition to hero/3/4 renders and `08_floorplan_cutaway.png`, render top-down orthographic slices for every habitable floor (`z_floor + 1.2m` cutting plane) so `F1`, `F2`, ... are each cleanly inspectable against their corresponding 2D floorplan.
2. **Deterministic 2D↔3D Geometric Gate**:
   - Check in Python/Blender before scoring:
     - Footprint deviation `|ΔW|, |ΔD| <= 0.15m` against `design_spec.json` / `spatial_layout_contract.json`.
     - `0` unclosed exterior wall bays / exposed openings in the envelope perimeter.
     - `0` interior furniture/fixture/lighting objects whose bounding box center lies outside the closed exterior footprint polygon.
     - Vertical stair & wet-shaft IoU/overlap across consecutive storeys `F1..Fn`.
     - `mesh_qa.errors == 0` (after `sanitize_mesh_normals`) and `building_parity_ok == True` in GLB export.
     - Run `bim_audit_3d_element_parity` (`element_parity`) AND `bim_audit_design_sanity` (`S1..S7` TRUE 3D extents): `0` duplicate cross-zone doors/walls/stairs, `0` reversed door swings (`swing_dir`/`hinge_side`), `0` door-vs-furniture / door-vs-door / door-vs-stair swept-arc clashes (`<= 0.004 m²`), `0` fixture overlaps/wall-clipping (`<= 0.001 m²` / `<= 0.002 m²`), `0` cramped aisles (`FURNITURE_CRAMPED_AISLE`), fixture parity `<= 0.35m`, and zero midair MEP risers.
3. **VLM Spatial Parity Critic (`gauntlet_visual_pilot.py`)**:
   - Compare `[2D Plan Fk]` side-by-side with `[3D Ortho Cutaway Fk]` + `[08_floorplan_cutaway.png]` plus the deterministic geometric delta report.
   - Route failed checks as targeted `edit_file` tickets strictly to the owning zone (`zone_01` for footprint/walls/stair opening, `zone_02` for doors/windows, `zone_04a` for misplaced or escaping interior items).

## Stage 5 — Role 7 Cross-Discipline Sign-Off Gate
- `construction_signoff_auditor.py` MUST verify:
  1. `inputs/spatial_layout_contract.json` exists, covers all storeys, and has `spatial_layout_contract_synced == True`.
  2. Multi-storey 2D↔3D geometric & element parity checks (`parity_2d_3d` + `element_parity` from `bim_audit_3d_element_parity`) pass (`0` outside-envelope objects, closed exterior envelope, footprint match, `0` duplicate doors/walls, `0` reversed swings).
  3. OpenBIM Spec ↔ IFC4 ↔ `opening_schedule.csv` ↔ Sovereign Blender/GLB parity + `mesh_qa.errors == 0`.
- Block `READY_FOR_ENGINEER_SIGN_OFF` until all gates pass.
