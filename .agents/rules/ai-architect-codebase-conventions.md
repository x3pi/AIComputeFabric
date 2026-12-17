---
description: Module placement, extension conventions, and verification gates for ai-architect (Web/BFF) and ai-architect-backend (Python).
---

# AI Architect Codebase Conventions

1. **Express BFF Routes (`ai-architect/`)**:
   - Keep `ai-architect/server.ts` as a thin entrypoint only. Add new endpoints to the matching domain file under `ai-architect/server/routes/` (`systemRoutes.ts`, `authRoutes.ts`, `billingRoutes.ts`, `aiArchitectRoutes.ts`, `cadfabricLegacyRoutes.ts`, `projectsRoutes.ts`, `cadfabricV2Routes.ts`).
   - Always use explicit `.ts` extensions on relative imports inside `ai-architect/server/` (`tsconfig.server.json` uses `allowImportingTsExtensions: true`).
   - Preserve COOP/COEP headers and per-project ownership middleware ordering.

2. **Frontend CSS (`ai-architect/src/styles/`)**:
   - Keep `src/styles/main.css` strictly as an ordered `@import` manifest.
   - Add or edit CSS rules in the appropriate ordered partial under `src/styles/sections/01..08.css`.

3. **Python Backend RPC & Worker Pool (`ai-architect-backend/`)**:
   - Never add inline `if cmd == "..."` branches to `arch/aa_rpc_worker.py`. Register new commands in the matching domain module under `arch/rpc_handlers/` (`projects.py`, `interior_archviz.py`, `structure_mep_boq.py`, `revisions_history_tx.py`, `bim_cad_spatial.py`, `multimodal_dxf.py`, `gauntlet_handover.py`, `admin.py`).
   - Keep worker pool classes in `worker_pool.py` (with re-exports preserved in `http_server.py`).

4. **Sovereign Blender Templates (`ai-architect-backend/`)**:
   - Edit the standalone syntax-checked `.py` files under `arch/sovereign_templates/` instead of embedding multi-hundred-line string literals inside `arch/sovereign_agent_studio.py`.

5. **Mandatory Verification After Edits**:
   - Web/BFF changes: run `cd ai-architect && npm run check`.
   - Python backend changes: run `cd ai-architect-backend` with `PYTHONUNBUFFERED=1 .venv/bin/python -m unittest ... -v` (running heavy `OCP`/`ifcopenshell` test suites in isolated per-file invocations).
