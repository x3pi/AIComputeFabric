# AI Architect — Cross-Stack System Architecture

**AI Architect** combines a browser-based 10-stage architectural CAD/OpenBIM studio (`ai-architect/`) with a standalone Python OpenBIM, OCCT B-Rep, QTO/BOQ, and Blender 4.2 Cycles OPTIX backend (`ai-architect-backend/`).

---

## 1. End-to-End Topology

```mermaid
flowchart LR
  UI["Browser SPA<br/>Three.js + web-ifc + 2D CAD"] <-->|HTTPS / SSE| BFF["Express BFF (:3000)<br/>ai-architect/server.ts"]
  BFF -->|SQLite WAL| DB[("ai-architect/.data/<br/>billing, auth, projects")]
  BFF -->|HTTP + NDJSON (:8100)<br/>or local stdio RPC| POOL["Python Worker Pool<br/>worker_pool.py (fast/heavy)"]
  POOL --> RPC["aa_rpc_worker<br/>76 commands (rpc_handlers/*)"]
  RPC --> CORE["OpenBIM / OCCT / QTO / MEP<br/>arch/*.py"]
  RPC --> WARM["Warm Blender 4.2 OPTIX<br/>blender_warm_daemon.py"]
  RPC --> SOV["Sovereign Studio<br/>sovereign_agent_studio.py"]
  MCP["MCP Server<br/>mcp_server.py (62 tools)"] --> CORE
  CORE <--> FS[("Project Truth Substrate<br/>design_spec.json, design.ifc, GLB")]
```

---

## 2. Repository Layout

- `ai-architect/` — Express BFF (`server.ts`, `server/*`, `server/routes/*`) + Vite Vanilla JS frontend (`src/*`, `src/styles/sections/*`). See [ai-architect/AGENTS.md](../ai-architect/AGENTS.md).
- `ai-architect-backend/` — Python OpenBIM, B-Rep, QTO/BOQ, MEP, 2D drawings, and Blender Cycles OPTIX engine (`src/ai_architect_backend/`). See [ai-architect-backend/AGENTS.md](../ai-architect-backend/AGENTS.md).
- `.agents/` — Workspace rules (`.agents/rules/`) and domain skills (`.agents/skills/`).
- `AGENTS.md` — Root Sovereign Agent-First rule + navigation index.

---

## 3. 10-Stage AI Architect Workflow Contract

Defined in `ai-architect-backend/src/ai_architect_backend/pipelines/data/ai_architect/{contract,steps}.json` and mirrored by `ai-architect/src/data/workflowStages.js`:

1. **Stage 01 — Concept Intake & Reference Consultation**: NL prompt, template gallery, reference feasibility audit, interactive 2D consultant (`consultant_2d_agent.py`), `design_spec.json` (`CONCEPT_SEED`).
2. **Stage 02 — Exterior 3D & Sovereign Showcase**: `aa_house_types.py` + `aa_template_3d.py` fast GLB + optional `sovereign_agent_studio.py` Cycles OPTIX loop (`server.ts` `/api/ai/architect/exterior-3d`).
3. **Stage 03 — Budget Simulation & Auto-Fit**: `budget_autofit.py` + `cost_vn.py` (`Decimal` VND) + `Stage3BudgetHudController`.
4. **Stage 04 — Two-Way 2D/3D Floorplan Studio**: `PlanarGraphEngine` (client) <-> `floorplan_sync.py` / `spatial_solver.py` / `dxf_floorplan_parser.py` / `floorplan_raster_vectorizer.py`.
5. **Stage 05 — Parametric BIM & IFC4 Compilation**: `bim_params.py` + `ifc_builder.py` (`design.ifc` viewable in-browser via `web-ifc`).
6. **Stage 06 — Interior Architecture & Pins**: `interior_studio.py`, `interior_pins.py`, `decoupledAssetInstancer.js`.
7. **Stage 07 — Structural Sizing (TCVN 5574)**: `struct_presize.py`, `struct_builder.py`, `struct_detailing.py`, `rebar_bbs.py`.
8. **Stage 08 — MEP Routing & 3D Clash Resolution**: `mep_port_graph.py`, `mep_router.py`, `elec_router.py`, `mep_clash_fix.py`.
9. **Stage 09 — QTO / Detailed BOQ & Pricebooks**: `qto_engine.py`, `cost_vn.py`, `pricebook_manager.py`, `material_tiers.py`.
10. **Stage 10 — Construction Drawings & Role 7 Handover QA**: `drawings_2d.py`, `drawings_mep_struct.py`, `aa_blueprint_drawings.py`, `construction_signoff_auditor.py`, `openbim_handover.py`, `package.zip`.

---

## 4. Key Runtime Data Flows

- **Fast Preview & Decoupled WebGL Instancing**:
  - Client fetches `/api/cadfabric/projects/:projectId/decoupled-manifest` -> `scene_manifest.py` returns lightweight proxy manifest -> `DecoupledAssetInstancer` batches `InstancedMesh` at 60fps while high-poly `.blend`/PBR assets stay server-side.
  - Client triggers `/api/cadfabric/projects/:projectId/fast-render` -> `aa_blender_viz.py` sends camera/delta ops over socket to `blender_warm_daemon.py` for sub-second OPTIX renders.
- **Safe AI Editing (Preview -> Apply -> Undo/Redo)**:
  - Chat/B-Rep edits stage into `history.sqlite` (`tx_preview` / `bim_cad_preview`), leaving `design_spec.json` and `design.ifc` untouched until explicit `tx_apply` / `bim_cad_apply`, supporting atomic `history_undo`, `history_redo`, and `history_rollback`.
- **Billing & Auth Isolation**:
  - Express BFF owns OTP auth (`/api/auth/otp/*`), 4-tier credit hold/commit/release (`/api/billing/tasks/*`), VietQR/SePay webhooks, and per-owner project isolation (`SqliteStore` + `ProjectRepository`).
