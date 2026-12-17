---
name: archviz-pbr-lighting-director
description: 5-Channel UVMap_Metric_1m PBR Material & Architectural Sightline Lighting Director guide (Zone 03 / Zone 04b). Activate whenever wiring Cycles PBR packs, tuning daylight/blue-hour HDRI moods, placing Window Portals, or clearing camera sightlines.
---

# ArchViz 5-Channel PBR & Lighting Director

## 1. Real 5-Channel PBR Wiring (Zero Flat Plastic)
- Wire real Poly Haven PBR packs from `ctx["pbr_packs"]` (`oak_veneer`, `oak_floor`, `linen_fabric`, `terrazzo_tile`, `marble_counter`, `gravel_yard`, `lawn_grass`, `clay_plaster`) using `SC.wire_5channel_pbr(..., uv_layer_name="UVMap_Metric_1m")`.
- Keep `tint_factor <= 0.28` so grain, terrazzo chips, weave, and mortar lines remain crisp.
- Never leave active architectural meshes on default `(0.8, 0.8, 0.8)` Principled white (`bim_audit_scene_materials_pbr` flags un-textured white materials) and never overwrite CC0 materials on `obj.get("preserve_uv") == True`.

## 2. Daylight Portals & Sightline Clearance (`Zone 04b`)
- Place `SC.add_window_portal(...)` outside major glazed openings so Cycles indoor GI stays noise-free and luminous.
- Layer CC0 trees (`tree_hero`, `fir_tree`) outside glazed window backdrops, and validate with `SC.verify_window_sightlines` / `bim_verify_camera_sightlines` so foreground trees frame the architecture cleanly without blocking `01_hero_front`, `02_angle_34_hero`, `03_aerial_axon`, or `06_section_AA_cutaway`.
