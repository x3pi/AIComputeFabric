"""Backend timing telemetry for the admin dashboard.

The web server (ai-architect/server/cadfabricRpc.ts) appends one JSON line per RPC call to
<data>/telemetry/backend_timings.jsonl. This module only reads that file (tail) plus the
per-project Sovereign/Gauntlet metrics files; it never shows anything to end users.
"""
from __future__ import annotations

import json
import os
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any

from . import admin_store

_TAIL_LINES = 5000


def resolve_timing_log() -> str:
    env_p = os.environ.get("AI_ARCHITECT_TIMING_LOG", "").strip()
    if env_p:
        return os.path.abspath(env_p)
    return os.path.join(os.path.dirname(admin_store.resolve_sqlite_db_path()), "telemetry", "backend_timings.jsonl")


def _read_entries(path: str, key: str = "cmd") -> list[dict[str, Any]]:
    if not os.path.isfile(path):
        return []
    out: deque[dict[str, Any]] = deque(maxlen=_TAIL_LINES)
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if isinstance(e, dict) and e.get(key):
                out.append(e)
    return list(out)


def _num(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _project_sovereign(project_id: str, rev: str) -> dict[str, Any] | None:
    pid = str(project_id or "").strip()
    if not pid or "/" in pid or "\\" in pid or ".." in pid or "/" in rev or ".." in rev:
        return None
    rev_dir = os.path.join(admin_store.resolve_projects_root(), pid, "revisions", rev)

    def rj(*parts: str) -> dict[str, Any] | None:
        try:
            with open(os.path.join(rev_dir, *parts), encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else None
        except (OSError, ValueError):
            return None

    sov = rj("sovereign_studio", "sovereign_metrics.json")
    glt = rj("gauntlet", "gauntlet_summary.json")
    if not sov and not glt:
        return None
    sov = sov or {}
    glt = glt or {}
    total_s = sov.get("total_wall_s", glt.get("elapsed_s"))
    return {
        "projectId": pid,
        "rev": rev,
        "mode": sov.get("mode", glt.get("mode")),
        "totalWallS": total_s,
        "finalRenderS": sov.get("final_render_s"),
        "roundsExecuted": sov.get("rounds_executed"),
        "bestRound": sov.get("best_round"),
        "bestScore": sov.get("best_score", glt.get("critic_score_100")),
        "rounds": [
            {
                "round": r.get("round"),
                "label": r.get("label"),
                "renderS": r.get("render_s"),
                "agentS": r.get("agent_s"),
                "criticS": r.get("critic_s"),
                "score": r.get("visual_score_100"),
            }
            for r in (sov.get("rounds") or [])
            if isinstance(r, dict)
        ],
    }


def resolve_llm_error_log() -> str:
    """LLM provider error events (quota / 429), written by arch.llm_guard next to the timing log."""
    env = os.environ.get("AI_ARCHITECT_LLM_ERROR_LOG")
    if env:
        return os.path.abspath(env)
    return os.path.join(os.path.dirname(resolve_timing_log()), "llm_errors.jsonl")


def _iso_ms(value: Any) -> float | None:
    try:
        return datetime.strptime(str(value), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp() * 1000.0
    except (TypeError, ValueError):
        return None


def get_llm_errors(window_h: float = 24.0, now_ms: float | None = None) -> dict[str, Any]:
    """Quota / rate-limit events of the last `window_h` hours, for the Admin warning banner."""
    path = resolve_llm_error_log()
    now = float(now_ms if now_ms is not None else time.time() * 1000.0)
    cutoff = now - float(window_h) * 3600_000.0
    events = []
    for e in _read_entries(path, key="kind"):
        at = _iso_ms(e.get("at"))
        if at is None or at < cutoff:
            continue
        events.append({**e, "atMs": at})
    quota = [e for e in events if e.get("kind") == "quota"]
    exhausted = [e for e in quota if not e.get("willRetry")]
    by_model: dict[str, int] = {}
    for e in quota:
        key = str(e.get("model") or e.get("provider") or "?")
        by_model[key] = by_model.get(key, 0) + 1
    last = events[-1] if events else None
    return {
        "logPath": path,
        "windowH": window_h,
        "events": len(events),
        "quotaEvents": len(quota),
        "quotaExhausted": len(exhausted),
        "byModel": [{"model": k, "count": v} for k, v in sorted(by_model.items(), key=lambda kv: -kv[1])],
        "lastAt": last.get("atMs") if last else None,
        "lastRole": last.get("role") if last else None,
        "lastModel": last.get("model") if last else None,
        "recent": list(reversed(events[-8:])),
    }


def get_telemetry(project_id: str = "", rev: str = "rev1", limit: int = 50, window_h: float = 0) -> dict[str, Any]:
    """Per-command latency stats, recent calls, and (optionally) one project's Sovereign round timings."""
    path = resolve_timing_log()
    entries = _read_entries(path)
    pid = str(project_id or "").strip().lower()
    if pid:
        entries = [e for e in entries if str(e.get("projectId") or "").lower() == pid]
    if window_h and window_h > 0:
        cutoff = (time.time() - window_h * 3600) * 1000
        entries = [e for e in entries if (_num(e.get("completedAt")) or 0) >= cutoff]

    groups: dict[str, list[dict[str, Any]]] = {}
    for e in entries:
        groups.setdefault(str(e["cmd"]), []).append(e)
    by_cmd: list[dict[str, Any]] = []
    for cmd, es in groups.items():
        ms = sorted(v for v in (_num(e.get("totalMs")) for e in es) if v is not None)
        if not ms:
            continue
        last = es[-1]
        ok_n = sum(1 for e in es if e.get("status") == "ok")
        p95 = ms[min(len(ms) - 1, int(0.95 * (len(ms) - 1)))]
        by_cmd.append(
            {
                "cmd": cmd,
                "lane": last.get("lane"),
                "count": len(es),
                "errorCount": len(es) - ok_n,
                "avgMs": round(sum(ms) / len(ms), 1),
                "p95Ms": p95,
                "minMs": ms[0],
                "maxMs": ms[-1],
                "totalMs": round(sum(ms), 1),
                "lastMs": _num(last.get("totalMs")),
                "lastAt": _num(last.get("completedAt")),
                "lastStatus": last.get("status"),
            }
        )
    by_cmd.sort(key=lambda c: c["totalMs"], reverse=True)

    total = len(entries)
    errors = sum(1 for e in entries if e.get("status") != "ok")
    safe_limit = max(1, min(200, int(limit or 50)))

    def _row(e: dict[str, Any]) -> dict[str, Any]:
        return {
            "cmd": e.get("cmd"),
            "lane": e.get("lane"),
            "projectId": e.get("projectId") or "",
            "status": e.get("status"),
            "totalMs": _num(e.get("totalMs")),
            "pythonMs": _num(e.get("pythonMs")),
            "queueWaitMs": _num(e.get("queueWaitMs")),
            "completedAt": _num(e.get("completedAt")),
            "error": e.get("error") or "",
        }

    recent = [_row(e) for e in entries[-safe_limit:][::-1]]
    recent_errors = [_row(e) for e in entries if e.get("status") != "ok"][-10:][::-1]
    return {
        "ok": True,
        "logPath": path,
        "logAvailable": os.path.isfile(path),
        "llm": get_llm_errors(),
        "summary": {
            "calls": total,
            "errors": errors,
            "errorRate": round(errors / total, 4) if total else 0.0,
            "commands": len(by_cmd),
            "firstAt": _num(entries[0].get("completedAt")) if entries else None,
            "lastAt": _num(entries[-1].get("completedAt")) if entries else None,
        },
        "byCommand": by_cmd,
        "recent": recent,
        "recentErrors": recent_errors,
        "project": _project_sovereign(project_id, rev or "rev1") if project_id else None,
    }
