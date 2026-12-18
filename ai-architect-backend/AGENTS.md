# AI Architect Backend (`ai_architect_backend`)

Standalone Python OpenBIM (`IfcOpenShell`), GLB 2.0, OCCT B-Rep (`build123d`), QTO/BOQ, MEP routing, 2D CAD/PDF/DXF drawing, and Blender 4.2 Cycles OPTIX photorealistic rendering backend.

- Cross-Stack Overview: [AI_ARCHITECT_ARCHITECTURE.md](../docs/AI_ARCHITECT_ARCHITECTURE.md)
- Frontend & Express BFF: [../ai-architect/AGENTS.md](../ai-architect/AGENTS.md)

---

## 1. Entrypoints & Runtime Architecture

| Entrypoint | CLI / Module | Purpose |
|---|---|---|
| HTTP Service | `ai-architect-http` (`ai_architect_backend.http_server`) | Multi-worker HTTP + NDJSON streaming server (`:8100`) backed by `SubprocessWorkerPool` (`fast` + `heavy` lanes) and `/admin` dashboard |
| Stdio JSON-RPC | `ai-architect-rpc` (`ai_architect_backend.arch.aa_rpc_worker`) | Persistent line-delimited JSON-RPC worker keeping `shapely`/`ifcopenshell`/`OCP` warm in memory |
| MCP Server | `ai-architect-mcp` (`ai_architect_backend.mcp_server`) | Zero-dependency Model Context Protocol stdio server exposing 62 BIM/CAD/Sovereign tools (`mcp_tools.py`) |
| CLI | `ai-architect-cli` (`ai_architect_backend.cli`) | Direct command-line runner sharing the MCP tool schema |
| Warm Blender | `ai_architect_backend.arch.blender_warm_daemon` | Persistent Blender 4.2 OPTIX render daemon managed via `warm_blender_client.py` |

### Top-Level Package (`src/ai_architect_backend/`)
| File | Responsibility |
|---|---|
| `http_server.py` | HTTP endpoints (`/health`, `/rpc`, `/rpc/stream`, `/admin/*`, `/metrics`), bearer auth, re-exports `worker_pool` symbols |
| `worker_pool.py` | `SubprocessWorkerPool`, `_LanePool`, `_WorkerProcess`, `HEAVY_CMDS`, `QueueFullError`, `RpcTimeoutError` |
| `mcp_server.py` / `mcp_tools.py` | MCP JSON-RPC server and 64-tool OpenBIM/CAD/Sovereign/Parametric Kit registry |
| `model_registry.py` | Single source of truth for LLM/VLM providers, capability tiers, admin config, and connection testing |
| `llm.py` / `advisors.py` / `planners.py` | OpenAI-compatible client, external text-only advisors, volume planners |
| `admin_store.py` / `admin_telemetry.py` / `admin_ui.py` | Admin SQLite/disk store, request timing telemetry, standalone HTML `/admin` UI |
| `visual_judge.py` | Set-of-Mark (SoM) + false-color 4-view visual judge |
| `warm_kernel.py` / `local_sandbox.py` / `workspace.py` | Copy-on-write (`os.fork()`) warm kernel daemon, sandbox runner, workspace access |
| `config.py` / `tunables.py` / `trace.py` / `activity.py` / `proc.py` / `process_env.py` / `viewers.py` | Settings, operational tunables, run traces, live activity, subprocess helpers |
| `pipelines/` | Pipeline profile registry (`arch`, `ai_architect`) and `data/ai_architect/{contract,steps}.json` |
| `arch_libraries/` | JSON norms, typologies, catalog, interior styles, templates, tunables, studio flow contracts |

---

## 2. Subpackages Inside `arch/`

| Package | Purpose |
|---|---|
| `arch/rpc_handlers/` | 8 domain RPC handler modules (`projects`, `interior_archviz`, `structure_mep_boq`, `revisions_history_tx`, `bim_cad_spatial`, `multimodal_dxf`, `gauntlet_handover`, `admin`) + collision-checked `RPC_HANDLERS` (82 commands) |
| `arch/sovereign_templates/` | Standalone Blender 4.2 template scripts (`scene_core.py`, `mod_01_structure.py`, `mod_02_facade.py`, `mod_03_materials.py`, `mod_04_landscape_legacy.py`, `mod_04a_interior.py`, `mod_04b_landscape.py`, `render_scene.py`) loaded by `sovereign_agent_studio.py` |
| `arch/archviz/` | Photoreal ArchViz engine (`blender_archviz.py`, `director.py`, `pipeline.py`, `photoreal.py`, `qa.py`, `scene_manifest.py`, `asset_search.py`, `asset_normalizer.py`, `registry.py`, `vault.py`, `viewer_glb.py`, `look_target.py`, `health.py`, `postfx.py`) |
| `arch/kit/` | Parametric mesh & Agent-First kit (`meshplan.py`, `wall_opening.py`, `profiles.py`, `mesh_qa.py`, `blender_io.py`, `rules.py`, `ab_wall_demo.py`, `louver_system.py` Auto Lam, `vn_smart_roof.py` Mái Nhật/Thái/Mansard, `vn_gate_fence.py` Cổng & Hàng rào, `vn_kitchen_cabinet.py` Tủ bếp & Đảo bếp, `chat_router.py` flexible NL router) |
| `arch/mep_drawings/` | Dedicated A3 MEP shop-drawing suite (`Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf`: `E100–E114`, `M100–M104`, `P100–P117`, `iso3d_vector.py`) & unified layered 1:1mm CAD DXF (`Ban_Ve_MEP_AutoCAD.dxf` via `mep_dxf.py`) |
| `arch/struct_drawings/` | Dedicated A3 Structural shop-drawing suite (`Ho_So_Ban_Ve_Ket_Cau_A3.pdf`: `S100–S110` per TCVN 5574:2018 with `Null != 0` BBS safety gate) |
| `arch/studio/` | Multi-role coordination runner (`runner.py`, `tools.py`) |
| `arch/subsystems/` | Composable MEP/safety subsystems (`registry.py`, `backup_ats_ups.py`, `elv_network_cctv.py`, `fire_alarm_exit.py`, `grease_trap_booster.py`, `hvac_exhaust.py`, `lightning_earthing.py`, `universal_elderly_access.py`) |

---

## 3. Complete 12-Domain Module Map (`arch/*.py`)

1. **RPC, Pipeline Flow & Workspace State**
   - `aa_rpc_worker.py` (stdio dispatcher + `list_rpc_commands`), `aa_steps.py` (10-stage functions), `aa_intake.py` (Stage 01 intake), `engine.py` (orchestrator), `dashboard.py`, `flow_contract.py`, `flow_files.py`, `flow_graph.py`, `flow_handover.py`, `flow_io.py`, `flow_locks.py`, `flow_pro.py`, `flow_record.py`, `flow_runs.py`, `optioneering.py`, `design_process.py`, `data_needs.py`, `inputs_intake.py`, `sandbox.py`, `env_check.py`.
2. **Design Spec, Schema, Revisions & Safe Transactions**
   - `spec_schema.py` (validation, UUIDv5 GlobalIds, propagation), `bim_history.py` (SQLite WAL undo/redo/rollback), `bim_tx_gate.py` (Preview -> Apply gate), `change_set.py` (revision compare), `bim_params.py` (Stage 05 sliders), `edit_schema.py`, `edit_stage.py`, `llm_guard.py`, `practice_learning.py`, `req_matrix.py`, `stage_scorecard.py`.
3. **House Typologies, NL Planning & Chat Editing**
   - `aa_house_types.py` (10-typology classifier), `aa_style_planner.py`, `aa_template_3d.py` (multi-volume blueprint compiler), `nl_planner.py`, `prompts.py`, `aa_chat_nlp.py` (Vietnamese chat NLP), `chat_edit.py`, `consultant_2d_agent.py`.
4. **2D Floorplan, Spatial Solver, DXF & Image Vectorization**
   - `cpsat_layout.py` (OR-Tools CP-SAT), `spatial_solver.py` (CP-SAT + Shapely), `spatial_skill.py`, `cell_topology.py`, `layout_strategies.py`, `floorplan_sync.py`, `dxf_floorplan_parser.py` (DXF wall-pair parser), `floorplan_raster_vectorizer.py` (Adaptive Threshold + EDT + Tesseract OCR), `site_polygon.py`, `estate_landscape.py`, `party_walls.py`.
5. **IFC4, OpenBIM Families, B-Rep & Standalone GLB**
   - `ifc_builder.py` (IfcOpenShell IFC4 compiler), `ifc_schedule.py`, `bim_families.py` (unified 2D/3D/IFC family registry), `bim_cad_tools.py` (OCCT B-Rep + IFC4), `detail_brep.py` (`build123d` -> `.step`), `aa_glb_standalone.py` (fast layered GLB 2.0), `viewer_bridge.py`, `walk_tags.py`, `thumbs.py`, `lib_store.py`.
6. **Architectural Sub-Elements & Interior**
   - `stair_studio.py`, `glazing.py`, `brick_courses.py`, `seating.py`, `furnish.py`, `interior_studio.py`, `interior_pins.py`, `lift_reception.py`.
7. **Structural Engineering (TCVN 5574)**
   - `struct_presize.py`, `struct_builder.py`, `struct_detailing.py`, `struct_import.py`, `rebar_bbs.py`, `coordination.py`.
8. **MEP Engineering & 3D Clash Resolution**
   - `mep_port_graph.py`, `mep_router.py`, `mep_loads.py`, `elec_router.py` (with `switch_group` bindings), `hvac_router.py` (ID/OD/copper/condensate/exhaust), `mep_clash_fix.py`, `clash3d.py`, `clash_triage.py`, `mep_skill.py`.
9. **2D Technical Drawings & Handover QA**
   - `drawings_2d.py`, `drawings_mep_struct.py`, `mep_drawings/` (`E100–E114`, `M100–M104`, `P100–P117`, `mep_dxf.py`), `struct_drawings/` (`S100–S110`), `aa_blueprint_drawings.py`, `elevations_2d.py`, `egress_2d.py`, `cad_symbols_2d.py`, `sheet_scale.py`, `construction_signoff_auditor.py` (Role 7), `openbim_handover.py` (COBie + BCF), `permit_pack.py`.
10. **QTO, Cost Estimation & Pricebooks**
    - `qto_engine.py`, `cost_vn.py` (`Decimal` VND, `null != 0`), `budget_autofit.py`, `material_tiers.py`, `pricebook_io.py`, `pricebook_manager.py`, `estimate_pdf.py`.
11. **Checks, Compliance & Consistency**
    - `arch_checks.py` (`A1..A6`), `design_rules.py`, `life_safety.py`, `tropical_climate.py`, `sun_study.py`, `model_consistency.py`, `check_actions.py`.
12. **Multimodal Generation, Blender Rendering & Sovereign Studio**
    - `multimodal_bim_pipeline.py`, `multimodal_skill.py`, `facade_grammar.py`, `sovereign_agent_studio.py`, `sovereign_3d_inspector.py`, `gauntlet_backend.py`, `gauntlet_pipeline.py`, `gauntlet_visual_pilot.py`, `blender_gauntlet_runner.py`, `blender_arch.py`, `blender_blueprint_viz.py`, `blender_interior.py`, `aa_blender_viz.py`, `blender_warm_daemon.py`, `warm_blender_client.py`, `polyhaven_photoreal_cache.py`, `scene_3d_auditor.py`, `visual_qa_critic.py`, `render_views.py`, `video_showcase.py`, `blender_arch_video.py`.

---

## 4. Canonical Project Folder Layout (`<project_dir>/`)

- `inputs/` — User reference images (`user_ref_*`), `reference_manifest.json`, `reference_feasibility_report.json`, `spatial_layout_contract.json`, `feasibility_decision.json`, `ui_design_context.json`
- `history.sqlite` — Per-project SQLite WAL transaction log (`bim_history.py`)
- `revisions/<rev>/design_spec.json` — Immutable truth substrate for the revision
- `revisions/<rev>/build/design.ifc` & `structure_check.json` — Compiled OpenBIM IFC4 & structural check
- `revisions/<rev>/cost/` — `areas.json`, `qto.json`, `estimate.json`, `estimate.xlsx`, `estimate.pdf`
- `revisions/<rev>/drawings/` — 2D CAD SVG/DXF/PDF sheets & `blueprint_drawings/`
- `revisions/<rev>/sovereign_studio/` — `brief.json`, `scene_core.py`, `mod_*.py`, `render_scene.py`, `renders/`, `sovereign_scene.glb`

---

## 5. Testing Guide & Known Pitfalls

1. **Always set `PYTHONUNBUFFERED=1`** when running `unittest` so progress is visible.
2. **Run heavy `OCP`/`ifcopenshell`/subprocess suites in separate processes** (one test file per `python -m unittest` invocation): mixing C++ `OCP` and `ifcopenshell` subprocess tests in a single long-lived process can trigger a C++ teardown segfault (`exit 139`).

```bash
cd ai-architect-backend

# Fast core & structure invariants (~15s total)
PYTHONUNBUFFERED=1 .venv/bin/python -m unittest \
  tests/test_ai_architect_structure_invariants.py \
  tests/test_ai_architect_profile.py \
  tests/test_ai_architect_model_registry.py \
  tests/test_ai_architect_http_and_pool.py \
  tests/test_coohom_hybrid_upgrades.py -v

# Run heavier IFC / OCP / Sovereign / History suites per-file
PYTHONUNBUFFERED=1 .venv/bin/python -m unittest tests/test_ai_architect_history_tx_mcp.py -v
PYTHONUNBUFFERED=1 .venv/bin/python -m unittest tests/test_ai_architect_sovereign_studio.py -v
```

---

## 6. Critical Invariants

- **Model-Agnostic Invariant**: All LLM/VLM selection goes through `model_registry.py`; never hardcode transient model IDs in business logic.
- **Cost Arithmetic**: Always use `Decimal` VND and preserve `null != 0` semantics in `cost_vn.py` / `qto_engine.py`.
- **No Duplicate RPC Commands**: `arch/rpc_handlers/__init__.py` raises `RuntimeError` if two handler modules register the same command name. Add new RPC commands inside the matching module under `arch/rpc_handlers/`, never as `if cmd ==` blocks in `aa_rpc_worker.py`.
- **Edit Sovereign Blender Templates Directly**: Edit `arch/sovereign_templates/*.py` (real syntax-checked Python files) rather than embedding string literals in `sovereign_agent_studio.py`.
