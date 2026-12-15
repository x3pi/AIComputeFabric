# AI Architect Backend (`ai_architect_backend`)

Standalone Python backend for **AI Architect** (BIM / IFC4, GLB 3D export, QTO/BOQ, MEP clash detection, DXF/SVG/PDF 2D drawings, and Blender Cycles photorealistic rendering). Completely decoupled from mechanical/CadQuery flows.

## Setup

```bash
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -e .
# Optional full solver/checker extras:
# uv pip install --python .venv/bin/python -e ".[full]"
```

## Run JSON-RPC Worker (stdio)

```bash
.venv/bin/python -m ai_architect_backend.arch.aa_rpc_worker
```

## Run Standalone Multi-Worker HTTP Service

```bash
.venv/bin/ai-architect-http --host 127.0.0.1 --port 8100 --fast-workers 2 --heavy-workers 2
# or: .venv/bin/python -m ai_architect_backend.http_server --port 8100
```

## Run Tests

```bash
.venv/bin/python -m unittest discover -s tests -p "test_ai_architect_*.py" -v
```
