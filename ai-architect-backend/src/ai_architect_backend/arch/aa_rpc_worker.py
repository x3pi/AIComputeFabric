"""Persistent JSON-over-stdio RPC worker for the unified `ai-architect/server.ts` gateway.

Keeps Python BIM modules (`shapely`, `ifcopenshell`, `OCP`, `openpyxl`, `ai_architect_backend`)
warm in memory so synchronous operations (`spec_mutate`, `budget_simulate`, `floorplan_sync`,
`bim_params`, etc.) respond in < 150–300ms while long-running operations emit progress lines.

Command implementations live in `ai_architect_backend.arch.rpc_handlers`.
"""
from __future__ import annotations

import json
import sys
import time
import traceback
from typing import Any

from .rpc_handlers import RPC_HANDLERS


def _emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _emit_progress(req_id: Any, t0: float | None, step: str, pct: int | float, msg: str) -> None:
    if req_id is None:
        return
    ev: dict[str, Any] = {
        "id": req_id,
        "event": "progress",
        "step": step,
        "percent": pct,
        "message": msg,
    }
    if t0 is not None:
        ev["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
    _emit(ev)


def list_rpc_commands() -> list[str]:
    """Return sorted list of all registered JSON-RPC command names."""
    return sorted(RPC_HANDLERS.keys())


def _handle(req: dict) -> dict:
    cmd = str(req.get("cmd") or "").strip()
    args = req.get("args") or {}
    req_id = req.get("id")
    t0 = req.get("_t0")

    handler = RPC_HANDLERS.get(cmd)
    if handler is None:
        raise ValueError(f"Unknown RPC command: {cmd!r}")

    def emit_progress(step: str, pct: int | float, msg: str) -> None:
        _emit_progress(req_id, t0, step, pct, msg)

    return handler(args, emit_progress)


def main() -> None:
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        req_id = None
        t0 = time.perf_counter()
        try:
            req = json.loads(raw)
            req_id = req.get("id")
            req["_t0"] = t0
            res = _handle(req)
            duration_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            res_out = (
                {**res, "_backend_duration_ms": duration_ms}
                if isinstance(res, dict) and "_backend_duration_ms" not in res
                else res
            )
            _emit({"id": req_id, "ok": True, "duration_ms": duration_ms, "result": res_out})
        except Exception as exc:  # noqa: BLE001
            duration_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            _emit({
                "id": req_id,
                "ok": False,
                "duration_ms": duration_ms,
                "error": str(exc),
                "traceback": traceback.format_exc()[-1200:],
            })


if __name__ == "__main__":
    main()
