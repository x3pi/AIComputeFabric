---
name: text-image-to-bim-3d
description: Multimodal Text-to-BIM, Facade/Floorplan Image-to-BIM, Parametric OpenCASCADE B-Rep Text-to-3D (.glb/.step/IFC4), and local Image-to-3D Asset Bridge (TRELLIS.2/Hunyuan3D localhost adapter + Unified BIM Family registration). Activate whenever generating new 3D buildings, floorplans, B-Rep features, or 3D furniture assets from natural-language prompts or local images.
---

# Text & Image to BIM / 3D Synthesis Architecture

Use a **Dual-Track Local-First Pipeline** so architectural geometry stays dimensionally exact, editable, and Native IFC4-compliant while custom furniture/sculptural forms retain rich 3D visual fidelity.

## 1. Dual-Track Tool Selection Matrix

| User Input & Goal | Track | MCP Tool | Primary Outputs |
| :--- | :--- | :--- | :--- |
| Text brief ("Nhà phố 5×18m 3 tầng hiện đại...") | Track 1 (Parametric OpenBIM) | `bim_text_to_project` | Full `design_spec.json`, 2D floorplans, 3D GLB, OpenCASCADE B-Rep facade features, Native IFC4 (`design.ifc`), 3-Gate QA |
| Exterior facade photo / sketch (`facade.png`) | Track 1 (CV + OpenBIM) | `bim_facade_image_to_project` | Pillow CV style/roof/louver/palette synthesis + matching 3D BIM + IFC4 + GLB + 3-Gate QA |
| 2D floorplan sketch / raster image (`plan.png`) | Track 1 (Pixels-to-Topology + CP-SAT) | `bim_floorplan_image_to_bim` | Vectorized wall grids & room rects -> OR-Tools CP-SAT + Shapely furniture placement -> IFC4 + GLB + 3-Gate QA |
| Text for sculptural CAD/architectural detail | Track 1 (OpenCASCADE B-Rep) | `bim_text_to_3d_brep` | Exact `TopoDS_Shape` B-Rep exported to standalone binary `.glb`, optional `.step` (`ISO-10303-21`), and optional project `IfcTriangulatedFaceSet` |
| Object photo / silhouette (furniture, decor, custom fixture) | Track 2 (Image-to-3D Bridge) | `bim_image_to_3d_asset` | Normalized meter-scale `.glb` (`local_procedural` offline OR localhost `TRELLIS.2` / `Hunyuan3D`) + optional `bim_families.py` (`bim_list_families`) registration (`bbox_mm`, 2D CAD footprint, `IfcFurniture`) |

> **Never replace architectural walls, slabs, stairs, or openings with raw neural triangle soup.** Keep building shells in **Track 1 (Parametric B-Rep + Native IFC4)** and map **Track 2 (Neural/Procedural 3D meshes)** strictly into Unified BIM Family containers (`bim_families.register_custom_family`).

## 2. Mandatory Non-Negotiable Privacy & Security Rules

1. **Zero Image Upload Privacy Guarantee**:
   - Never transmit user photos, sketches, or floorplan images to external cloud servers.
   - Keep `use_vlm=False` unless running strictly on an authorized local model configuration.
   - Never pass `http://`, `https://`, or remote `data:` URLs as `image_path` — always validate a readable local filesystem path.
2. **Loopback-Only Neural 3D Endpoints**:
   - When invoking `bim_image_to_3d_asset` with `provider="local_neural_endpoint"` (for local self-hosted **TRELLIS.2** or **Hunyuan3D 2.0**), `endpoint_url` / `AI_ARCHITECT_LOCAL_3D_ENDPOINT` MUST resolve to a loopback host (`127.0.0.1`, `localhost`, or `::1`). External endpoints are blocked automatically.
3. **BIM Structural & Rebar Safety**:
   - Generated or edited IFC/BIM projects MUST preserve `Null != 0` rebar locks when geotechnical data & engineer BBS are absent.

## 3. Standard Execution Workflows

### Workflow A — Text-to-BIM (`bim_text_to_project`)
1. Call `bim_text_to_project(prompt=..., width_m=?, length_m=?, floors=?, bedrooms=?, auto_cad_features=True)`.
2. Inspect returned `qa`: verify `spatial_ok`, `audit_3d_ok`, and `visual_qa_passed`.
3. Optionally inspect or adjust rooms/B-Rep features via `bim_preview_chat_edit` → `bim_tx_apply` (`Preview -> Apply` in SQLite).

### Workflow B — 2D Floorplan Image-to-BIM (`bim_floorplan_image_to_bim`)
1. Always pass accurate plot dimensions (`site_width_m`, `site_length_m`) so raster bounding boxes map to exact millimeter coordinates.
2. Provide `room_hints=[{"name":"...","kind":"living|kitchen_dining|bedroom|wc|office|worship"}]` if labels in the raster image are ambiguous.
3. Verify extracted topology (`extracted_topology.detected_rooms_count`, `solved_rooms_count`) and inspect `qa.sheet_path` (`visual_qa_sheet.png`).

### Workflow C — Parametric Text-to-3D B-Rep (`bim_text_to_3d_brep`)
- Use for curved walls (`create_curved_wall`), arched doors/windows (`create_arch_opening`), rotated louver arrays (`create_facade_louver_array`), stepped cornices (`create_cornice_molding`), tapered canopies (`create_cantilever_canopy`), dome skylights (`create_atrium_skylight_dome`), or spiral stairs (`create_spiral_or_feature_stair`).
- Specify `out_step_path` whenever downstream manufacturing/Rhino/SolidWorks/AutoCAD interchange is needed.
- Set `apply_to_project=True` with `project_dir` to commit directly into `design.ifc` (`IfcTriangulatedFaceSet`) + SQLite history.

### Workflow D — Image-to-3D Asset Bridge (`bim_image_to_3d_asset`)
- Pass `subtype` (`sofa`, `armchair`, `bed`, `dining`, `cabinet`, `toilet`, `basin`) and exact `target_bbox_mm=[W, D, H]`.
- Set `register_family=True` and pass `sku` + `project_dir` so the asset's 2D CAD footprint and 3D `.glb` stay synchronized across 2D SVG, 3D Iso, Main 3D, and IFC4 (`bim_list_families`).

## 4. Mandatory 3-Gate Verification Before Presenting

Before returning any generated BIM building or floorplan to the user, verify:
1. **Gate 1 (Shapely / CP-SAT Spatial)**: `bim_validate_spatial_layout` passes with `0` errors (rooms proportional, fixtures inside host walls, max 1 toilet + 1 basin per WC, zero door-swing blocking).
2. **Gate 2 (Hard 3D Auditor)**: `bim_audit_3d_scene` passes with `0` slab-piercing openings, `0` floating orphan frames, and 100% 2D↔3D parity.
3. **Gate 3 (Visual & OpenBIM QA)**: `bim_visual_qa_critic` (`overallScore` & `visual_qa_sheet.png`) + `bim_run_qa_gates` pass.
