---
name: automotive-surface-production
description: DeepMind / Antigravity Sovereign Agent-First Automotive Class-A Surface Production pipeline combining immutable CAD/STEP substrate (`P2.STEP`), 4-Panel Orthographic CAD Blueprint, Nano Banana 4-Tile Multi-Angle Reference Contact Sheet, 5-Channel Automotive PBR + Non-Destructive Chassis Shaders, 4-Subagent Parallel Zone Gauntlet Loop, Shadow-Catcher OPTIX Cycles 6-Camera Showcase + World-Space BMesh Section A-A Cutaway, and OCCT STEP AP242 Round-Trip verification.
---

# Automotive Class-A Surface Production Pipeline (CAD Substrate + 4-Subagent Gauntlet + Cycles Press-Photo Look-Dev)

Adapted directly from `AGENT_FIRST_PRODUCTION_RULE.md`, `architectural-environment-production/SKILL.md`, and the 4-Subagent Blender production workflow (`1dAcJEIlQM8`), specialized for production motorcycle & vehicle bodywork engineering.

## Stage 00 & 01 — Immutable CAD Chassis Substrate & 4-Panel Orthographic Blueprint
1. **Immutable Substrate (`P2.STEP` / `assets/p2_chassis_meta.json`)**:
   - Extract chassis sub-assemblies 1:1 into upright metric (`MM = 0.001`) STL/reference meshes without modifying a single vertex or hardpoint.
   - Measure and lock exact cross-sections, wheel/axle datums, steering rake axis, `±32°` steering lock sweep, and `150 mm` fork compression envelope.
   - Snapshot Round 00 Baseline (`snapshots/round00_baseline/`) for quantitative & visual progression comparison.
2. **4-Panel CAD Chassis Blueprint (`stage01_chassis_blueprint_4panel.png`)**:
   - Render/compose Plan, Right/Left Elevations, and Front View overlaid with exact mm datums, steering rake vectors, `21.3°` Master Shutline plane, and `MOUNT_*` hardpoint coordinates, plus machine-readable `gauntlet_brief.json`.

## Stage 02 — Nano Banana 4-Tile Reference Contact Sheet & 5-Channel Automotive PBR
1. **Nano Banana 4-Tile Contact Sheet (`image-generator`)**:
   - Generate a cohesive `16:9` `2×2` contact sheet (`stage02_nano_banana_4tile_sheet.png`) anchored to the user's Ground-Truth Concept:
     - **Tile 1 (Top-Left)**: Pure Side Elevation
     - **Tile 2 (Top-Right)**: Front 3/4 Hero
     - **Tile 3 (Bottom-Left)**: Rear 3/4 (Hard Panniers, Rack, Strobe Beacon, Tail, Saddle)
     - **Tile 4 (Bottom-Right)**: Low-Angle Front Face & Macro Nose/Side Surfacing
   - Slice cleanly into `ref_tile_1 .. ref_tile_4` and inspect via `read_file` before writing surfacing coordinates.
2. **5-Channel Automotive PBR & Left/Right Non-Mirrored 4K Decals (`assets/textures/pbr/`)**:
   - Generate separate `*_L.png` and `*_R.png` livery decals so typography reads left-to-right on BOTH sides of the vehicle.
   - Generate 5-channel PBR maps (`albedo`, `ao`, `roughness`, `normal`, `height`) for `nappa_leather_stitched`, `vdi27_asa_matte`, `pearl_metallic_flake`, and `drilled_brake_rotor`.

## Stage 03–05 — 4-Subagent Parallel Zone Gauntlet + BMesh Section A-A + Multi-Gate Convergence
1. **Strict Zone Isolation (`zones/`) + Provenance Tagging**:
   - `zones/zone_01_front_aero.py`: Master-Surface Nose & Side Wing (`21.3°` split), Headlamp optics, Windscreen, Strobe bar, Mirrors, Radiator shrouds.
   - `zones/zone_02_tank_seat_tail.py`: Faux Tank dome & spine, Continuous `Y-Collar` frame bridge, 2-piece Nappa Saddle & Seat Pan, Tail cowls, Undertray, Rear Rack & Patrol Beacon.
   - `zones/zone_03_lower_panniers_hw.py`: Dual-tone `07` Belly Pan & Keel, Two-tone Front Fender & Reflectors, Angular OEM Touring Panniers, 24 Stays/Clamps + 48 Blind B-Side Snap-Clips/Bayonets/Grommets/Bolts.
   - `zones/zone_04_cmf_lookdev.py`: 5-channel PBR shader wiring, Non-destructive `ShaderNodeAmbientOcclusion` & drilled-rotor shaders on untouched `P2.STEP` chassis, Shadow-Catcher automotive studio (`Studio_Floor.is_shadow_catcher = True`) + Linear Overhead Softbox Strips + Compositor subtle `FOG_GLOW`.
   - Every Blender mesh carries `obj["provenance"]` in `{"MEASURED_CAD_CHASSIS", "OBSERVED_CONCEPT_TILE", "INFERRED_CLASS_A_GAUNTLET"}`.
2. **Parallel Specialist Subagents (`invoke_subagent`, `TypeName="self"`, `Model="inherit"`)**:
   - Spawn 4 specialist subagents in parallel, each editing strictly its assigned `zone_0X_*.py` file guided by `gauntlet_brief.json` and the 4 reference tiles.
3. **World-Space BMesh Section A-A Cutaway + 6-Cam OPTIX Press-Photo Showcase + Quantitative Multi-Gate**:
   - Master Orchestrator compiles all 4 zones, runs `audit/mesh_qa.py` (`0` non-manifold, `0` degenerate faces) + `audit/sovereign_audit.py --strict` (`0` static P2 hits, `0` stay hits, `0` `±32°` steer hits, `0` `150 mm` suspension hits, `0` inter-panel hits, `0` floating parts, `< 0.05 mm` Master Shutline step), renders the 6-camera Cycles OPTIX showcase (`00_showcase_6cam.png` including `06_section_AA_cutaway.png` via `bmesh.ops.bisect_plane`), composes `before_vs_after_matrix.png`, visually critiques every angle against the Concept tiles, snapshots peak state in `snapshots/best/`, and iterates until press-photo fidelity is achieved.

## Stage 06 — Single-Source-of-Truth Production Delivery
- Export packed `.blend`, `192-spp 1080p` cinema stills, `nt1100_sovereign_complete.glb`, `nt1100_sovereign_exploded_8s.glb`, `OCCT STEP AP242` (`upright` & `P2_coords` with `0.0 mm` delta), multi-page ISO A3 PDF dossier, interactive LAN Web Showcase, and verified SHA-256 release ZIP.
