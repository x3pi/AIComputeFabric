# AI Architect Backend (`ai_architect_backend`)

Standalone Python backend for **AI Architect** — OpenBIM (`IFC4`), `GLB 2.0`, OCCT B-Rep (`build123d`), QTO/BOQ (`Decimal` VND), MEP routing & 3D clash detection, DXF/SVG/PDF 2D drawings, and Blender 4.2 Cycles OPTIX photorealistic rendering.

- Full 12-Domain Module Map, RPC/MCP Index & Testing Pitfalls: [AGENTS.md](./AGENTS.md)
- Cross-Stack System Architecture: [../docs/AI_ARCHITECT_ARCHITECTURE.md](../docs/AI_ARCHITECT_ARCHITECTURE.md)
- Frontend & Express BFF: [../ai-architect/README.md](../ai-architect/README.md)

## Setup

```bash
cd ai-architect-backend
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -e .
# Optional full solver/checker extras (ortools, build123d, ifctester):
# uv pip install --python .venv/bin/python -e ".[full]"
```

## Entrypoints

```bash
# 1. Multi-worker HTTP + NDJSON streaming service + /admin dashboard (:8100)
.venv/bin/ai-architect-http --host 127.0.0.1 --port 8100 --fast-workers 2 --heavy-workers 2
# or: .venv/bin/python -m ai_architect_backend.http_server --port 8100

# 2. Persistent JSON-over-stdio RPC worker (used by local BFF pool)
.venv/bin/python -m ai_architect_backend.arch.aa_rpc_worker

# 3. Model Context Protocol (MCP) stdio server (62 BIM/CAD/Sovereign tools)
.venv/bin/ai-architect-mcp

# 4. Direct CLI tool runner
.venv/bin/ai-architect-cli --help
```

## Architecture Highlights

- `worker_pool.py` + `http_server.py`: Dual-lane (`fast` / `heavy`) isolated subprocess pool with bounded FIFO queue and NDJSON progress streaming.
- `arch/aa_rpc_worker.py` + `arch/rpc_handlers/`: 76 unique JSON-RPC commands organized across 8 domain modules (`projects`, `interior_archviz`, `structure_mep_boq`, `revisions_history_tx`, `bim_cad_spatial`, `multimodal_dxf`, `gauntlet_handover`, `admin`).
- `arch/sovereign_agent_studio.py` + `arch/sovereign_templates/`: Sovereign Blender 4.2 OPTIX production loop with clean-slate editable Python scene/module templates.
- `model_registry.py`: Central provider/model configuration and `/admin` dashboard integration.

## Run Tests

```bash
# Fast core & structural invariants
PYTHONUNBUFFERED=1 .venv/bin/python -m unittest \
  tests/test_ai_architect_structure_invariants.py \
  tests/test_ai_architect_profile.py \
  tests/test_ai_architect_model_registry.py \
  tests/test_ai_architect_http_and_pool.py \
  tests/test_coohom_hybrid_upgrades.py -v

# Run heavier IFC / OCP / Sovereign suites per-file to avoid C++ state collisions
PYTHONUNBUFFERED=1 .venv/bin/python -m unittest tests/test_ai_architect_history_tx_mcp.py -v
```
