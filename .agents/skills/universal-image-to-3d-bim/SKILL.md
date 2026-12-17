---
name: universal-image-to-3d-bim
description: Universal non-hardcoded compositional Image-to-3D/BIM synthesis using `FacadeGrammarIR`, spatial auto-ROI feature extraction, generic 3D GLB/IFC4 compilation (oriented sloped roofs, emissive interior glow, soffit downlights, blade fins), and closed-loop Render-Compare-Patch fidelity refinement (`bim_extract_facade_grammar`, `bim_compile_facade_grammar`, `bim_refine_3d_to_match_image`).
---

# Universal Image-to-3D & OpenBIM Synthesis (Zero Hardcoding)

Use this **3-Stage Compositional Neuro-Symbolic Loop** for ANY arbitrary user-uploaded building photo, Pinterest reference, render, or UI screenshot — never add single-photo `if/elif` templates or hardcoded coordinates.

## 1. Core Workflow (`Extract → Compile → Closed-Loop Refine`)

| Stage | MCP Tool | Action & Responsibility |
| :--- | :--- | :--- |
| **1. Extract Spatial Grammar** | `bim_extract_facade_grammar` | Auto-crops UI chrome/margins (`_auto_crop_building_roi`), detects roofline slope/soffit/downlights, vertical edge `blade_wall` fins + sconces, per-storey wood louvers, breeze-block screens, glazing + warm interior glow, hanging greenery, and lighting mood (`daylight`/`twilight`). |
| **2. Compile Compositional IR** | `bim_compile_facade_grammar` | Generically compiles ANY `FacadeGrammarIR` (`roof` + `primitives[]` + `atmosphere` + `palette`) into `blueprint_3d` (`sloped_box`, `emissiveFactor` LEDs/glows), binary `.glb`, and Native `IFC4` without overwriting interior floorplans or stairs. |
| **3. Closed-Loop Fidelity Critic** | `bim_refine_3d_to_match_image` | Renders calibrated front elevation projection, scores `silhouette_iou`, `color_zone_similarity`, `material_patch_match`, `edge_fin_match`, `atmosphere_match`, and `roof_soffit_match`, emits `patch_ops[]`, and iterates until `fidelity_score >= 85` while keeping all 3 BIM QA gates green. |

> Or invoke `bim_facade_image_to_project` directly when starting from scratch — it automatically orchestrates Stage 1 → Stage 2 → Stage 3 end-to-end.

## 2. Standard `FacadeGrammarIR` Primitive Vocabulary

Every primitive sits in normalized facade coordinates `(floor, floor_to, u0 ∈ [0..1], u1 ∈ [0..1], v0 ∈ [0..1], v1 ∈ [0..1])`:
- `blade_wall`: Full-height or multi-floor architectural fin (`side`: `left|right`, `thickness_m`, `projection_m`, `material_hex`, `sconce_lights`).
- `glazing_bay`: Mullioned panoramic window bay (`frame_hex`, `glass_hex`, `interior_glow_hex`, `interior_glow_strength`).
- `louver_screen`: Rotated/vertical/horizontal sun-shading slats (`slat_count`, `orientation`: `vertical|horizontal`, `material_hex`).
- `breeze_block_screen`: Perforated concrete/terracotta screen grid (`cell_rows`, `cell_cols`, `material_hex`).
- `balcony_railing`: Cantilevered balcony glass/iron/balustrade railing (`railing_style`, `material_hex`).
- `planter_greenery`: Upper-floor balcony planters & cascading vines (`has_hanging_vines`, `foliage_density`, `material_hex`).
- `cornice_molding`: Horizontal classical/modern fascia bands (`material_hex`).
- `column_colonnade`: Multi-bay structural/decorative columns (`column_style`: `round|square`, `column_count`, `material_hex`).

Supported `roof.kind` values: `flat`, `sloped_cantilever` (with `pitch_deg`, `has_wood_soffit`, `downlight_count`), `gable`, `hip`, `mansard`, `pergola`.

## 3. Mandatory Architectural & Privacy Rules

1. **Zero Image Upload Privacy Guarantee**: `use_vlm` defaults to `False`; remote URLs (`http://`, `https://`, `data:`) are strictly rejected. Never transmit user photos outside localhost.
2. **Never Hardcode Archetype Templates**: Compose facades via `FacadeGrammarIR` primitives or `bim_text_to_3d_brep` (OpenCASCADE), never by adding single-image special-case Python branches.
3. **Mandatory 3-Gate BIM QA Preservation**: After `bim_compile_facade_grammar` or `bim_refine_3d_to_match_image`, confirm `bim_validate_spatial_layout`, `bim_audit_3d_scene`, and `bim_visual_qa_critic` all report `ok` / `passed`.
