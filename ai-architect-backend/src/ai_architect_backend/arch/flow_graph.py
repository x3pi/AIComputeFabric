"""The flow as a graph: steps (nodes) in order, the sub-steps of a step (e.g. ArchViz: assets, scene, render, post-fx,
gates...), each with a status and the seconds it took, and the export of that graph as Mermaid or JSON.

Three small parts, kept apart so each can be tested alone:
  - `mark(phase)`       called by long steps at stage boundaries; writes `phase_start` / `phase_end` events into the
                        active run trace (no-op outside a traced run, never raises).
  - `build_graph(...)`  pure: steps + sub-step definitions + trace events + evidence lookup -> {nodes, edges}.
  - `to_mermaid(...)`   pure: graph -> Mermaid `flowchart LR` text.
`graph_for(project_dir, rev)` wires them to a project on disk (used by the /studio page and `/api/arch/flow/graph`).
Sub-step definitions are data: arch_libraries/studio/flow_substeps.json.
"""
import json
import os
import time

_DEFS_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "arch_libraries", "studio", "flow_substeps.json")

# Sub-step statuses (Vietnamese labels are what the page shows; ids are stable)
DONE, RUNNING, ERROR, HAS_OUTPUT, UNKNOWN = "XONG", "ĐANG_CHẠY", "LỖI", "CÓ_ĐẦU_RA", "CHƯA_CÓ_DỮ_LIỆU"


def load_substeps(path: str = None) -> dict:
    try:
        with open(path or _DEFS_PATH, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    return {k: [d for d in v if isinstance(d, dict) and d.get("id")] for k, v in (doc.get("substeps") or {}).items()}


# ---------------------------------------------------------------- 1. recording phases
def mark(phase: str = None, **info) -> None:
    """End the phase that is running (if any) and start `phase` (None = just end). Safe to call anywhere."""
    try:
        from .. import trace as T
        tr = T.current()
        if tr is None:
            return
        cur = getattr(tr, "_phase", None)
        now = time.time()
        if cur:
            tr.emit("phase_end", phase=cur[0], seconds=round(now - cur[1], 2), status="ok")
            tr._phase = None
        if phase:
            tr._phase = (phase, now)
            tr.emit("phase_start", phase=phase, **info)
    except Exception:  # noqa: BLE001 - recording must never stop a step
        pass


# ---------------------------------------------------------------- 2. the graph (pure)
def phase_states(events: list, step_id: str, step_failed: bool = False) -> dict:
    """{phase: {status, seconds}} for one step from a run's events (phase_start / phase_end)."""
    out, open_ = {}, {}
    for e in events or []:
        if e.get("step") not in (step_id, None) and e.get("step") != step_id:
            continue
        t, p = e.get("type"), e.get("phase")
        if t == "phase_start" and p:
            open_[p] = e
            out[p] = {"status": RUNNING, "seconds": None}
        elif t == "phase_end" and p:
            out[p] = {"status": DONE, "seconds": e.get("seconds")}
            open_.pop(p, None)
    if step_failed:                      # the phase that never ended is the one that failed
        for p in open_:
            out[p] = {"status": ERROR, "seconds": None}
    return out


def build_graph(steps: list, substep_defs: dict, events: list = None, evidence=None) -> dict:
    """steps: dashboard.flow_status()['steps']. evidence(step_id, rel_path) -> mtime or None."""
    nodes, edges, prev = [], [], None
    for i, s in enumerate(steps):
        sid = s["id"]
        lr = s.get("last_run") or {}
        nodes.append({"id": sid, "kind": "step", "label": s.get("short_vi") or s.get("name_vi") or sid, "title": s.get("name_vi") or sid,
                      "status": s.get("status"), "seconds": lr.get("seconds"), "order": i + 1, "enabled": s.get("enabled", True),
                      "pause_before": bool(s.get("pause_before")), "role": s.get("role") or "", "parent": None})
        if prev:
            edges.append({"from": prev, "to": sid, "kind": "flow"})
        prev = sid
        subs = substep_defs.get(sid) or []
        if not subs:
            continue
        states = phase_states(events, sid, step_failed=(s.get("status") == ERROR))
        last = sid
        for j, d in enumerate(subs):
            pid = f"{sid}.{d['id']}"
            st = states.get(d["id"])
            if st is None:
                ev = evidence(sid, d["evidence"]) if (evidence and d.get("evidence")) else None
                st = {"status": HAS_OUTPUT if ev else UNKNOWN, "seconds": None, "mtime": ev}
            nodes.append({"id": pid, "kind": "substep", "label": d.get("name_vi") or d["id"], "title": d.get("name_vi") or d["id"],
                          "status": st["status"], "seconds": st.get("seconds"), "order": j + 1, "parent": sid, "enabled": True})
            edges.append({"from": last, "to": pid, "kind": "sub"})
            last = pid
    return {"nodes": nodes, "edges": edges}


_MM_CLASS = {DONE: "done", "XONG": "done", "CŨ": "stale", "LỖI": "err", RUNNING: "run", "CHƯA_CHẠY": "todo", "TẮT": "off",
             HAS_OUTPUT: "have", UNKNOWN: "todo", "ĐANG_CHẠY": "run"}


def fmt_seconds(sec) -> str:
    if sec in (None, ""):
        return ""
    sec = float(sec)
    return "%.0f s" % sec if sec < 90 else "%.1f phút" % (sec / 60.0) if sec < 5400 else "%.1f giờ" % (sec / 3600.0)


def _mm_id(i: str) -> str:
    return "n_" + "".join(c if c.isalnum() else "_" for c in i)


def _mm_text(s: str) -> str:
    return str(s).replace('"', "'").replace("\n", " ")


def to_mermaid(graph: dict, direction: str = "LR") -> str:
    lines = ["flowchart " + direction]
    by_parent = {}
    for n in graph["nodes"]:
        by_parent.setdefault(n.get("parent"), []).append(n)
    for n in by_parent.get(None, []):
        t = fmt_seconds(n.get("seconds"))
        lbl = "%s. %s<br/>%s%s" % (n.get("order"), _mm_text(n["label"]), n.get("status") or "", (" · " + t) if t else "")
        lines.append('    %s["%s"]' % (_mm_id(n["id"]), lbl))
        subs = by_parent.get(n["id"]) or []
        if subs:
            lines.append('    subgraph sg_%s["%s"]' % (_mm_id(n["id"]), _mm_text(n["title"])))
            lines.append("        direction TB")
            for m in subs:
                t = fmt_seconds(m.get("seconds"))
                lines.append('        %s["%s<br/>%s%s"]' % (_mm_id(m["id"]), _mm_text(m["label"]), m.get("status") or "", (" · " + t) if t else ""))
            lines.append("    end")
    for e in graph["edges"]:
        lines.append("    %s %s %s" % (_mm_id(e["from"]), "-->" if e["kind"] == "flow" else "-.->", _mm_id(e["to"])))
    for n in graph["nodes"]:
        lines.append("    class %s %s" % (_mm_id(n["id"]), _MM_CLASS.get(n.get("status"), "todo")))
    lines += ["    classDef done fill:#14532d,stroke:#22c55e,color:#fff",
              "    classDef stale fill:#713f12,stroke:#eab308,color:#fff",
              "    classDef err fill:#7f1d1d,stroke:#ef4444,color:#fff",
              "    classDef run fill:#1e3a8a,stroke:#3b82f6,color:#fff",
              "    classDef have fill:#1f2937,stroke:#22c55e,color:#e5e7eb",
              "    classDef todo fill:#1f2937,stroke:#64748b,color:#e5e7eb",
              "    classDef off fill:#111827,stroke:#374151,color:#6b7280"]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- 3. wiring to a project on disk
def _latest_events(project_dir: str, rev: str) -> list:
    """Events of the newest run that recorded phases (so a later one-step run does not hide them)."""
    from . import dashboard as D, engine as E
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    try:
        runs = D.list_runs(project_dir, rev, limit=8).get("runs") or []
    except (OSError, ValueError):
        return []
    for r in runs:
        rid = r.get("run_id")
        if not rid:
            continue
        evs = D._read_events(rdir, rid)
        if any(e.get("type") == "phase_start" for e in evs):
            return evs
    return []


def graph_for(project_dir: str, rev: str = "") -> dict:
    from . import dashboard as D, engine as E
    st = D.flow_status(project_dir, rev, D.ARCH())
    rev = st["rev"]
    adir = os.path.join(os.path.abspath(E.rev_dir(project_dir, rev)), "archviz")

    def evidence(_sid, rel):
        p = os.path.join(adir, rel)
        if os.path.isdir(p):
            fs = [os.path.getmtime(os.path.join(p, f)) for f in os.listdir(p)] if os.listdir(p) else []
            return max(fs) if fs else None
        return os.path.getmtime(p) if os.path.isfile(p) else None

    g = build_graph(st["steps"], load_substeps(), _latest_events(project_dir, rev), evidence)
    g.update({"rev": rev, "flow": (st.get("flow") or {}).get("name") or "", "project": os.path.basename(os.path.abspath(project_dir))})
    return g


def export_json(graph: dict) -> str:
    return json.dumps({"schema": "cadfabric.flow_graph.v1", **graph}, ensure_ascii=False, indent=2)
