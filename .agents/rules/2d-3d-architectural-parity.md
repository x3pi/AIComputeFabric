---
description: Sovereign Agent-First 2D↔3D Architectural Parity Rule. Always active across the entire workspace to ensure every 3D architectural model matches its verified 2D floorplans and multi-storey spatial layout contract.
---

# 2D ↔ 3D ARCHITECTURAL PARITY INVARIANTS

1. **2D-First Single Source of Truth (SSOT)**:
   - Never start 3D architectural generation (`sovereign_studio` / Blender) before a verified, multi-storey 2D spatial layout contract (`inputs/spatial_layout_contract.json` covering ALL storeys `F1..Fn` and `ROOF`, not only `F1`, for **both** image-input and text-only briefs), OpenBIM `design_spec.json`, and 2D floorplan renders (`plan_F*.png/svg`) are finalized and approved.

2. **Sovereign Agent-First Two-Layer Separation** (extending `AGENTS.md` §2):
   - **Layer 1 — Immutable 2D Truth Substrate & Deterministic Verifier**: Exact site and buildable footprint `(W, D)`, per-storey room bounding polygons `(x, y, w, d)`, exterior/interior wall topology, door/window schedule, stairwells, and wet/MEP shaft `(x, y)` coordinates MUST be serialized in full into `sovereign_studio/brief.json` (never omitted or `null`) and enforced by programmatic geometric gates.
   - **Layer 2 — Unrestricted Creative 3D Agents & Spatial Parity Critic**: Specialist Zone Agents (`Z01..Z04b`) retain full creative freedom in Blender (`bpy`/`bmesh`/Geometry Nodes/Cycles PBR/lighting), but MUST NEVER shrink or shift the 2D building footprint (`±0.15m` max tolerance), leave exterior wall or roof bays unclosed, misalign vertical stair/MEP shafts across storeys, or place interior furniture/fixtures outside the storey's closed 2D envelope (`0` outside-envelope objects).

3. **Macro-Before-Micro 3D Sequencing**:
   - Lock closed exterior walls, slabs, stairs, and load-aligned room partitions (`Z01`) plus 2D-matched openings (`Z02`) across all storeys BEFORE executing interior furnishing, millwork, and lighting passes (`Z04a`, `Z03`).

4. **Dual-Layer Verification (Deterministic Geometry + VLM Ortho Comparison)**:
   - Every Sovereign 3D build MUST render per-storey orthographic top-down cutaway plans (`09_plan_ortho_topdown.png` / `09_plan_ortho_F1.png`, `09_plan_ortho_F2.png`, ...) sliced at `z_floor + 1.2m` and verify them both deterministically (footprint delta, closed exterior loop, `0` outside-envelope interior objects, multi-storey stair alignment) and visually via the VLM Spatial Parity Critic side-by-side against the approved 2D floorplans.
   - **TRUE 3D Fixture Footprint & Collision Parity**: Always audit `S1..S7` using `bim_families.fixture_local_mesh_bounds_mm` (including attached nightstands, dining chairs, bar stools, coffee tables, armrests, and overhangs) — NEVER bare catalog boxes. Confirm `0` door-vs-furniture (`<= 0.004 m²`), `0` door-vs-door, `0` door-vs-stair, `0` fixture-overlap (`<= 0.001 m²`), `0` wall-clipping (`<= 0.002 m²`), and `0` cramped-aisle (`FURNITURE_CRAMPED_AISLE`) violations before visual inspection and Role 7 sign-off.

5. **Role 7 Sign-Off QA Hard Blocker**:
   - Never issue `READY_FOR_ENGINEER_SIGN_OFF` (`100/100`) solely from `mesh_qa.errors == 0` and GLB existence when `spatial_layout_contract.json` is missing/unsynced or 2D↔3D geometric parity fails.

6. **Model-Agnostic Invariant**:
   - Always resolve Sovereign Orchestrator and Critic models dynamically (`auto` -> active Admin provider such as `agy`) via `model_registry.py`; never hardcode transient model IDs in business logic, prompts, or UI.
