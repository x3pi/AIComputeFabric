"""Run history of the flow: event logs, output fingerprints, liveness of a run, rerun requests, pruning. Split out of dashboard.py."""
import datetime
import glob
import json
import os
import re
import shutil
import time

from . import engine as E
from .. import trace as T
from .flow_io import _now, _age_s, _read_json, _write_json

# ================================================================ run history (ADK-style events, artifacts, rewind)
_RUN_ID = re.compile(r"^\d{8}T\d{6}Z(?:-\d+)?$")


def _runs_dir(rdir: str) -> str:
    return os.path.join(rdir, "flow", "runs")


def _new_run_id(rdir: str) -> str:
    base = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    rid, n = base, 1
    while os.path.exists(os.path.join(_runs_dir(rdir), rid)):
        n += 1
        rid = f"{base}-{n}"
    os.makedirs(os.path.join(_runs_dir(rdir), rid), exist_ok=True)
    return rid


def _step_fingerprint(pd: str, rdir: str, rev: str, step: dict) -> list:
    out = []
    for rel in step.get("outputs") or []:
        if rel == "@studio_round":
            rounds = sorted(glob.glob(os.path.join(pd, "studio", rev, "round_*")))
            p = rounds[-1] if rounds else ""
        elif rel == "@package_zip":
            p = os.path.join(pd, f"Ho_So_Ban_Giao_{rev}_Full.zip")
        else:
            p = os.path.join(rdir, rel)
        if step["id"] == "interior":
            p = os.path.join(rdir, "design_spec.json")
        for x in T.fingerprint(p) if p else []:
            x["path"] = os.path.relpath(x["path"], pd)
            out.append(x)
    return out


def _read_events(rdir: str, run_id: str) -> list:
    if not _RUN_ID.match(str(run_id or "")):
        raise ValueError("mã lần chạy không hợp lệ")
    evs = []
    try:
        with open(os.path.join(_runs_dir(rdir), run_id, "events.jsonl"), encoding="utf-8") as f:
            for line in f:
                try:
                    evs.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        pass
    return evs


def _prev_fingerprint(rdir: str, step_id: str, run_id: str) -> list:
    """Outputs of the newest earlier run where this step ended ok."""
    for rid in sorted((d for d in os.listdir(_runs_dir(rdir)) if _RUN_ID.match(d) and d < run_id), reverse=True):
        for ev in reversed(_read_events(rdir, rid)):
            if ev.get("type") == "step_end" and ev.get("step") == step_id and ev.get("status") == "ok":
                return ev.get("outputs") or []
    return []


def _pid_alive(pid) -> bool:
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return True                                   # old run without a pid: cannot tell, fall back to the age rule
    if pid == os.getpid():
        return True
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except (PermissionError, OSError):
        return True


def _run_pid(rdir: str, run_id, state: dict):
    """pid of the process that ran `run_id` (from its run_start event), else of the run recorded in state.json."""
    if run_id and _RUN_ID.match(str(run_id)):
        try:
            with open(os.path.join(_runs_dir(rdir), run_id, "events.jsonl"), encoding="utf-8") as f:
                first = json.loads(f.readline() or "{}")
            if first.get("type") == "run_start":
                return first.get("pid")
        except (OSError, ValueError):
            pass
    run = (state or {}).get("run") or {}
    return run.get("pid") if (not run_id or run.get("id") == run_id) else None


def _summarize(evs: list) -> dict:
    start = next((e for e in evs if e.get("type") == "run_start"), {})
    end = next((e for e in reversed(evs) if e.get("type") == "run_end"), {})
    steps = []
    for e in evs:
        if e.get("type") == "step_end":
            d = e.get("outputs_diff") or {}
            steps.append({"step": e.get("step"), "status": e.get("status"), "seconds": e.get("seconds"), "usage": e.get("usage"),
                          "changed": len(d.get("changed") or []) + len(d.get("added") or []) + len(d.get("removed") or []),
                          "error": (e.get("error") or "")[:300], "budget_stop": e.get("budget_stop")})
    calls = [e for e in evs if e.get("type") == "model_call"]
    t0, t1 = start.get("ts"), (end or (evs[-1] if evs else {})).get("ts")
    return {"run_id": start.get("run_id"), "started": start.get("t"), "by": start.get("by"), "rerun_of": start.get("rerun_of"),
            "request": {k: start.get(k) for k in ("start", "stop_after", "only", "params")}, "budget": start.get("budget") or {},
            "outcome": end.get("outcome") or "running", "paused_before": end.get("paused_before"),
            "seconds": round(t1 - t0, 1) if t0 and t1 else None, "steps": steps,
            "model_calls": len(calls), "tokens_in": sum(int(c.get("input") or 0) for c in calls),
            "tokens_out": sum(int(c.get("output") or 0) for c in calls), "usd": round(sum(float(c.get("usd") or 0) for c in calls), 4),
            "usage_unknown_calls": sum(1 for c in calls if not c.get("usage_known")),
            "call_errors": sum(1 for c in calls if c.get("error")), "budget_stops": sum(1 for e in evs if e.get("type") == "budget_stop")}


def list_runs(project_dir: str, rev: str = "", limit: int = 50) -> dict:
    if not rev:
        rev, _ = E.latest_and_next_rev(project_dir)
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    rd = _runs_dir(rdir)
    ids = sorted((d for d in os.listdir(rd) if _RUN_ID.match(d)), reverse=True)[:max(1, min(int(limit), 500))] if os.path.isdir(rd) else []
    runs = []
    for rid in ids:
        s = _read_json(os.path.join(rd, rid, "summary.json"))
        if not isinstance(s, dict):
            s = _summarize(_read_events(rdir, rid))          # still running, or the process died before run_end
            st = next((e for e in _read_events(rdir, rid) if e.get("type") == "run_start"), {})
            if s["outcome"] == "running" and (not _pid_alive(st.get("pid")) or _age_s(s.get("started")) > 6 * 3600):
                s["outcome"] = "interrupted"
        runs.append(s)
    return {"rev": rev, "runs": runs}


def run_detail(project_dir: str, rev: str, run_id: str) -> dict:
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    evs = _read_events(rdir, run_id)
    if not evs:
        raise ValueError("không có lần chạy này")
    return {"rev": rev, "run_id": run_id, "summary": _summarize(evs), "events": evs}


def rerun_request(project_dir: str, rev: str, run_id: str) -> dict:
    """Rewind: the exact request (start, stop_after, only, params) of an earlier run, to run it again with today's flow."""
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    st = next((e for e in _read_events(rdir, run_id) if e.get("type") == "run_start"), None)
    if not st:
        raise ValueError("không có lần chạy này")
    return {"start": st.get("start"), "stop_after": st.get("stop_after"), "only": st.get("only"), "params": st.get("params") or None}


def _prune_runs(rdir: str, keep: int):
    rd = _runs_dir(rdir)
    ids = sorted(d for d in os.listdir(rd) if _RUN_ID.match(d)) if os.path.isdir(rd) else []
    for rid in ids[:-max(1, keep)]:
        shutil.rmtree(os.path.join(rd, rid), ignore_errors=True)
