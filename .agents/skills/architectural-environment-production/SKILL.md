---
name: architectural-environment-production
description: Google DeepMind-style OpenBIM + CAD Hybrid + Nano Banana 4-Tile Reference + 5-Channel PBR (`UVMap_Metric_1m`) + 4-Subagent Parallel Gauntlet Loop pipeline for photorealistic Blender Cycles 6-camera showcases and World-Space BMesh Section A-A Cutaways.
---

# Architectural Environment Production Pipeline (OpenBIM + CAD Hybrid + 4-Subagent Gauntlet)

Use this workflow to turn any OpenBIM project (`design_spec.json` + `design.ifc`) into a locked-proportion, photorealistic Blender 4.2 Cycles 6-camera architectural showcase without sacrificing CAD/BIM dimensional accuracy.

## Stage 00 & 01 — Single-Source-of-Truth OpenBIM + 4-Panel ANSI31 CAD Blueprint
1. First verify the OpenBIM scene and structural solids via `bim_get_project_summary` and `bim_audit_3d_scene`, ensuring `design.ifc` is up to date (`bim_export_ifc4`).
2. Call `bim_build_cad_blueprint_4panel` to:
   - Assemble structural slabs, walls, and columns in `manifold3d` CSG and verify watertight volume.
   - Export `stage01_blueprint_4panel.dxf` (R2010, passing `ezdxf.audit()` with `0` errors and genuine `ANSI31` section hatches), `.svg`, and `.png` (`2048×1152`) showing Plan, Front Elevation with Z-datums, Section A-A ANSI31 cutaways, and Isometric Massing.
   - Lock storey `z_datums_m` for Blender `bmesh.ops.bisect_plane` horizontal Z-datum imprinting and 1:1 `UVMap_Metric_1m` projection.

## Stage 02 — Nano Banana 4-Tile Reference Contact Sheet & 5-Channel PBR
1. Feed `stage01_blueprint_4panel.png` into `image-generator` (Nano Banana) to produce a single cohesive **`16:9` `2×2` Reference Contact Sheet** (`stage02_nano_banana_4tile_sheet.png`) covering:
   - Tile 1 (Top-Left): Hero Front Elevation (Twilight/Golden Hour glow)
   - Tile 2 (Top-Right): 3/4 Street Perspective
   - Tile 3 (Bottom-Left): Aerial Axonometric Massing
   - Tile 4 (Bottom-Right): Close-Up Material & Balcony Detail
2. Slice the `2×2` sheet cleanly into `ref_tile_1_front.png .. ref_tile_4_detail_material.png`.
3. Generate or supply seamless architectural swatches (`warm_teak_wood`, `architectural_stone`, `stucco_wall`, `dark_anodized_metal`, `paver_concrete`) and compile **5-channel PBR packs** (`albedo`, `ao`, `roughness`, `normal`, `height`) mapped onto `UVMap_Metric_1m`.

## Stage 03–05 — 2-Part Deterministic + 4-Subagent Gauntlet Loop + Adversarial Critic & Provenance
1. **Two-Part Split**: Deterministic Python scripts (`gauntlet_pipeline.py` & `blender_gauntlet_runner.py`) handle repetitive heavy lifting (Manifold3D CSG, ANSI31 DXF, 5-channel PBR generation, Cycles OPTIX/OIDN rendering, BMesh Section A-A slicing) while parallel AI agents focus purely on architectural geometry & material refinement inside isolated zone plugins.
2. **Measured vs Inferred Provenance Tagging**: Every Blender mesh is explicitly tagged with `"MEASURED_BIM"` (verified from `design_spec.json` / `design.ifc`), `"OBSERVED_REFERENCE"` (extracted from Nano Banana / user reference tiles), or `"INFERRED_GAUNTLET"` (extrapolated artistic refinements in `zones/`), preventing silent confusion between surveyed/engineered truth and AI styling.
3. Render **Round 00 Baseline** (`apply_zones=false`) with `bim_run_photoreal_gauntlet_pass` to establish the raw BIM Before state.
4. Spawn **4 Parallel Specialist Subagents** (`Model="inherit"`), each owning strictly **one isolated Python zone plugin** under `revisions/<rev>/gauntlet/zones/` so parallel edits never collide:
   - `zone_01_envelope_roof.py` (Roof soffit, fascia drip trims, slab shadow reveals aligned to `z_datums_m`)
   - `zone_02_facade_openings.py` (Window mullions, balustrade handrails, stone trim, warm architectural graze sconces)
   - `zone_03_materials_lighting.py` (5-channel PBR node wiring on `UVMap_Metric_1m` + AgX lighting refinement)
   - `zone_04_landscape_context.py` (Balcony greenery, cascading vines, front planters, boundary street trees, interior silhouettes)
5. Master Orchestrator calls `bim_run_photoreal_gauntlet_pass` (`apply_zones=true`, `build_matrix=true`) to compile all 4 zones, render the **6-camera Cycles + OIDN showcase** (including **World-Space BMesh Section A-A Cutaway** `06_section_AA_cutaway.png`), produce `before_vs_after_matrix.png`, and execute the **Adversarial Visual Critic** (`critic_report.json` with per-zone tickets + `provenance_summary`).
6. Visually inspect `00_showcase_6cam.png`, `06_section_AA_cutaway.png`, and `before_vs_after_matrix.png` against the 4 Nano Banana reference tiles; iterate any flagged zone ticket before finishing.

## Sovereign Agent-First Studio (`sovereign_studio/` · `bim_run_sovereign_agent_studio`)
When photorealism / architectural-photography quality is the top priority, invoke **`bim_run_sovereign_agent_studio`** (or Stage 05 `Sovereign Agent Studio` button):
1. **Clean-Slate Separation**: BIM (`design_spec.json`, `blueprint_4panel.png`, `ref_tiles`, `user_photo_path`, Poly Haven CC0 HDRI/model/PBR manifest, `mesh_qa.py`) is exposed strictly in `sovereign_studio/brief.json` and `resources_manifest.json` as Requirement & Verification truth — zero crude BIM boxes are placed in the Blender scene.
2. **Unrestricted Agent Authority**: Any configured flagship Orchestrator (`auto` resolving dynamically to the strongest available model such as Gemini 4 Neon / Carbon / Hydrogen, Claude Opus/Sonnet, or Codex — configurable via Admin settings) directly edits `mod_01_structure_envelope.py .. mod_04_landscape_interior.py` and `scene_core.py` with full `bpy`/`bmesh`/Geometry Nodes/Shader Nodes/Compositor freedom, executes Blender `render_scene.py` directly, inspects its own renders (`01_hero_front.png`, `02_angle_34_hero.png`), and iterates up to Admin `gauntletMaxRounds` (`1–25`) until `vlm_multi_angle_critique` reaches target fidelity.
3. **Final Cinema Deliverable**: Automatically restores the peak-scoring snapshot, saves editable `scene.blend`, renders `1920×1080` `192 samples` OPTIX Hero Front + 3/4 stills (polished with `postfx.process`) plus 6-camera Showcase + World-Space BMesh Section A-A Cutaway (`mesh_qa` verified).
