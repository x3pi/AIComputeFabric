"""Backend timing telemetry for the admin dashboard.

The web server (ai-architect/server/cadfabricRpc.ts) appends one JSON line per RPC call to
<data>/telemetry/backend_timings.jsonl. This module only reads that file (tail) plus the
per-project Sovereign/Gauntlet metrics files; it never shows anything to end users.
"""
from __future__ import annotations

import csv
import io
import json
import os
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any

from . import admin_store

_TAIL_LINES = 5000

_PHASE_COMMANDS: dict[str, frozenset[str]] = {
    "openbim3d": frozenset({"ui_upsert_project", "create_project"}),
    "chatKit": frozenset(
        {
            "chat_edit",
            "tx_preview",
            "tx_apply",
            "tx_cancel",
            "history_rollback",
            "history_undo",
            "history_redo",
            "add_louver_system",
            "build_vn_smart_roof",
            "build_vn_gate_fence",
            "build_vn_kitchen_cabinet",
            "spec_mutate",
        }
    ),
    "syncTech": frozenset(
        {
            "sync_all_stages",
            "clash_check",
            "clash_resolve",
            "structure_sync",
            "export_structural_handoff",
            "apply_engineer_rebar_approval",
            "ui_run_stage",
            "boq_optimize",
            "apply_project_pricebook",
        }
    ),
    "sovereign": frozenset(
        {
            "gauntlet_run_full_pipeline",
            "sovereign_targeted_refine",
            "gauntlet_run_photoreal_pass",
            "gauntlet_build_blueprint_4panel",
        }
    ),
    "qaHandover": frozenset(
        {
            "autofix_handover_blockers",
            "audit_construction_readiness",
            "package_zip",
            "audit_references",
            "consult_2d_concept",
        }
    ),
}


def classify_command_phase(cmd: str) -> str:
    c = str(cmd or "").strip()
    for phase, cmds in _PHASE_COMMANDS.items():
        if c in cmds:
            return phase
    return "other"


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
    raw_rounds = [r for r in (sov.get("rounds") or []) if isinstance(r, dict)]
    rounds_out: list[dict[str, Any]] = []
    agent_total_s = 0.0
    round_render_total_s = 0.0
    critic_total_s = 0.0
    prev_score: float | None = None
    for r in raw_rounds:
        rs = _num(r.get("render_s"))
        ags = _num(r.get("agent_s"))
        cs = _num(r.get("critic_s"))
        sc = _num(r.get("visual_score_100"))
        if rs is not None:
            round_render_total_s += rs
        if ags is not None:
            agent_total_s += ags
        if cs is not None:
            critic_total_s += cs
        delta = round(sc - prev_score, 1) if (sc is not None and prev_score is not None) else None
        if sc is not None:
            prev_score = sc
        rounds_out.append(
            {
                "round": r.get("round"),
                "label": r.get("label"),
                "renderS": rs,
                "agentS": ags,
                "criticS": cs,
                "score": sc,
                "deltaScore": delta,
            }
        )
    mesh_qa = sov.get("mesh_qa") if isinstance(sov.get("mesh_qa"), dict) else {}
    mesh_err = mesh_qa.get("errors")
    mesh_errors_n = len(mesh_err) if isinstance(mesh_err, list) else (_num(mesh_err) if mesh_err is not None else None)
    parity = sov.get("parity_2d_3d") if isinstance(sov.get("parity_2d_3d"), dict) else {}
    return {
        "projectId": pid,
        "rev": rev,
        "mode": sov.get("mode", glt.get("mode")),
        "totalWallS": _num(total_s),
        "finalRenderS": _num(sov.get("final_render_s")),
        "agentTotalS": round(agent_total_s, 2) if rounds_out else None,
        "roundRenderTotalS": round(round_render_total_s, 2) if rounds_out else None,
        "criticTotalS": round(critic_total_s, 2) if rounds_out else None,
        "roundsExecuted": sov.get("rounds_executed") if sov.get("rounds_executed") is not None else len(rounds_out),
        "maxRoundsSetting": sov.get("max_rounds_setting"),
        "bestRound": sov.get("best_round"),
        "bestScore": _num(sov.get("best_score", glt.get("critic_score_100"))),
        "orchestratorModel": sov.get("orchestrator_model") or "",
        "criticModel": sov.get("critic_model") or "",
        "meshErrors": int(mesh_errors_n) if mesh_errors_n is not None else None,
        "parityScore": _num(parity.get("score_100") or parity.get("score")),
        "updatedAt": sov.get("updated_at") or "",
        "rounds": rounds_out,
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


def _safe_json_file(path: str) -> dict[str, Any] | None:
    try:
        if not os.path.isfile(path):
            return None
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _read_project_disk_metrics(cf_project_id: str, rev: str = "rev1") -> dict[str, Any]:
    pid = str(cf_project_id or "").strip()
    clean_rev = str(rev or "rev1").strip() or "rev1"
    empty: dict[str, Any] = {
        "hasCadFolder": False,
        "sovereign": None,
        "openbim3dWallS": None,
        "qa": {},
        "boq": {},
        "specSummary": {},
        "artifacts": {
            "hasGlb": False,
            "hasIfc": False,
            "hasMepPdf": False,
            "hasMepDxf": False,
            "hasStructPdf": False,
            "hasZip": False,
            "rendersCount": 0,
        },
    }
    if not pid or "/" in pid or "\\" in pid or ".." in pid or "/" in clean_rev or ".." in clean_rev:
        return empty
    projects_root = os.path.abspath(admin_store.resolve_projects_root())
    proj_dir = os.path.abspath(os.path.join(projects_root, pid))
    if not proj_dir.startswith(projects_root + os.sep) or not os.path.isdir(proj_dir):
        return empty
    rev_dir = os.path.join(proj_dir, "revisions", clean_rev)
    if not os.path.isdir(rev_dir):
        return {**empty, "hasCadFolder": True}

    sov = _project_sovereign(pid, clean_rev)
    synth = _safe_json_file(os.path.join(rev_dir, "ai_synthesis.json")) or {}
    openbim_wall_s = _num(synth.get("elapsed_s"))
    audit = _safe_json_file(os.path.join(rev_dir, "build", "construction_readiness_audit.json")) or {}
    est = _safe_json_file(os.path.join(rev_dir, "cost", "estimate.json")) or {}
    spec = _safe_json_file(os.path.join(rev_dir, "design_spec.json")) or {}

    boq_sum = est.get("mode_2_detailed_boq_summary") if isinstance(est.get("mode_2_detailed_boq_summary"), dict) else {}
    site = spec.get("site") if isinstance(spec.get("site"), dict) else {}
    storeys = [s for s in (spec.get("storeys") or []) if isinstance(s, dict) and not s.get("is_roof")]
    spaces = spec.get("spaces") or []
    rebar_ap = spec.get("approved_rebar_schedule") if isinstance(spec.get("approved_rebar_schedule"), dict) else None

    kits: list[str] = []
    if spec.get("parametric_louvers") or spec.get("louvers"):
        kits.append("Auto Lam")
    roof_data = spec.get("vn_smart_roof") or {}
    if isinstance(roof_data, dict) and roof_data.get("metrics"):
        kits.append(str((roof_data["metrics"] or {}).get("label_vi") or "Mái Việt"))
    gate_data = spec.get("vn_gate_fence") or {}
    if isinstance(gate_data, dict) and gate_data.get("metrics"):
        kits.append("Cổng & Rào")
    kit_data = spec.get("vn_kitchen_cabinet") or {}
    if isinstance(kit_data, dict) and kit_data.get("metrics"):
        kits.append("Tủ bếp" + (" + Đảo" if (kit_data["metrics"] or {}).get("has_island") else ""))

    renders_dir = os.path.join(rev_dir, "sovereign_studio", "renders")
    renders_count = 0
    if os.path.isdir(renders_dir):
        try:
            renders_count = sum(1 for fn in os.listdir(renders_dir) if fn.lower().endswith((".png", ".jpg", ".webp")))
        except OSError:
            renders_count = 0

    has_glb = os.path.isfile(os.path.join(rev_dir, "sovereign_studio", "sovereign_scene.glb")) or os.path.isfile(
        os.path.join(rev_dir, "build", "building.glb")
    )
    has_ifc = os.path.isfile(os.path.join(rev_dir, "build", "design.ifc"))
    has_mep_pdf = os.path.isfile(os.path.join(rev_dir, "drawings", "Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf"))
    has_mep_dxf = os.path.isfile(os.path.join(rev_dir, "drawings", "Ban_Ve_MEP_AutoCAD.dxf"))
    has_struct_pdf = os.path.isfile(os.path.join(rev_dir, "drawings", "Ho_So_Ban_Ve_Ket_Cau_A3.pdf"))
    has_zip = os.path.isfile(os.path.join(proj_dir, f"Ho_So_Ban_Giao_{clean_rev}_Full.zip"))

    pdf_a = audit.get("pdf_audit") if isinstance(audit.get("pdf_audit"), dict) else {}
    mep_a = audit.get("mep_pdf_audit") if isinstance(audit.get("mep_pdf_audit"), dict) else {}
    str_a = audit.get("struct_pdf_audit") if isinstance(audit.get("struct_pdf_audit"), dict) else {}

    qa_out = {
        "verdict": audit.get("verdict") or "",
        "verdictLabelVi": audit.get("verdict_label_vi") or "",
        "readinessScore": _num(audit.get("readiness_score_100")),
        "blendSizeMb": _num(audit.get("blend_size_mb")),
        "meshErrors": audit.get("mesh_errors"),
        "archPdfPages": pdf_a.get("page_count"),
        "mepPdfPages": mep_a.get("page_count"),
        "structPdfPages": str_a.get("page_count"),
        "auditedAt": audit.get("audited_at") or "",
    }
    boq_out = {
        "knownVnd": _num(boq_sum.get("known_combined_subtotal_vnd")),
        "finalVnd": _num(boq_sum.get("final_closed_total_vnd")),
        "constructionMepVnd": _num(boq_sum.get("known_construction_and_mep_subtotal_vnd")),
        "looseFurnitureVnd": _num(boq_sum.get("known_loose_furniture_subtotal_vnd")),
    }
    w_mm = _num(site.get("width_mm"))
    d_mm = _num(site.get("depth_mm"))
    spec_out = {
        "widthM": round(w_mm / 1000.0, 2) if w_mm else None,
        "depthM": round(d_mm / 1000.0, 2) if d_mm else None,
        "floorsCount": len(storeys) if storeys else None,
        "roomsCount": len(spaces) if isinstance(spaces, list) else None,
        "bbsApproved": bool(rebar_ap and rebar_ap.get("approver_name")),
        "bbsApprover": str((rebar_ap or {}).get("approver_name") or ""),
        "bbsApprovalId": str((rebar_ap or {}).get("approval_id") or ""),
        "parametricKits": kits,
    }
    return {
        "hasCadFolder": True,
        "sovereign": sov,
        "openbim3dWallS": openbim_wall_s,
        "qa": qa_out,
        "boq": boq_out,
        "specSummary": spec_out,
        "artifacts": {
            "hasGlb": has_glb,
            "hasIfc": has_ifc,
            "hasMepPdf": has_mep_pdf,
            "hasMepDxf": has_mep_dxf,
            "hasStructPdf": has_struct_pdf,
            "hasZip": has_zip,
            "rendersCount": renders_count,
        },
    }


def _aggregate_project_rpc(entries: list[dict[str, Any]]) -> tuple[dict[str, float], int, int, float, list[dict[str, Any]]]:
    phase_ms: dict[str, float] = {
        "openbim3dMs": 0.0,
        "chatKitMs": 0.0,
        "syncTechMs": 0.0,
        "sovereignMs": 0.0,
        "qaHandoverMs": 0.0,
        "otherMs": 0.0,
    }
    phase_key_map = {
        "openbim3d": "openbim3dMs",
        "chatKit": "chatKitMs",
        "syncTech": "syncTechMs",
        "sovereign": "sovereignMs",
        "qaHandover": "qaHandoverMs",
        "other": "otherMs",
    }
    errors = 0
    queue_wait_total_ms = 0.0
    groups: dict[str, list[dict[str, Any]]] = {}
    for e in entries:
        cmd = str(e.get("cmd") or "")
        ms = _num(e.get("totalMs")) or 0.0
        qw = _num(e.get("queueWaitMs")) or 0.0
        queue_wait_total_ms += qw
        if e.get("status") != "ok":
            errors += 1
        pk = phase_key_map.get(classify_command_phase(cmd), "otherMs")
        phase_ms[pk] += ms
        groups.setdefault(cmd, []).append(e)

    by_cmd: list[dict[str, Any]] = []
    for cmd, es in groups.items():
        vals = sorted(v for v in (_num(x.get("totalMs")) for x in es) if v is not None)
        if not vals:
            continue
        last = es[-1]
        ok_n = sum(1 for x in es if x.get("status") == "ok")
        p95 = vals[min(len(vals) - 1, int(0.95 * (len(vals) - 1)))]
        by_cmd.append(
            {
                "cmd": cmd,
                "phase": classify_command_phase(cmd),
                "lane": last.get("lane"),
                "count": len(es),
                "errorCount": len(es) - ok_n,
                "avgMs": round(sum(vals) / len(vals), 1),
                "p95Ms": p95,
                "minMs": vals[0],
                "maxMs": vals[-1],
                "totalMs": round(sum(vals), 1),
                "lastMs": _num(last.get("totalMs")),
                "lastAt": _num(last.get("completedAt")),
                "lastStatus": last.get("status"),
            }
        )
    by_cmd.sort(key=lambda c: c["totalMs"], reverse=True)
    phase_ms = {k: round(v, 1) for k, v in phase_ms.items()}
    return phase_ms, len(entries), errors, round(queue_wait_total_ms, 1), by_cmd


def _compute_bottleneck_breakdown(phase_ms: dict[str, float], sov: dict[str, Any] | None) -> tuple[dict[str, float], dict[str, Any]]:
    sov_ms = phase_ms.get("sovereignMs") or 0.0
    if sov_ms <= 0 and sov and sov.get("totalWallS") is not None:
        sov_ms = round(float(sov["totalWallS"]) * 1000.0, 1)

    agent_ms = 0.0
    critic_ms = 0.0
    render_ms = 0.0
    if sov and (sov.get("agentTotalS") is not None or sov.get("roundRenderTotalS") is not None or sov.get("finalRenderS") is not None):
        agent_ms = round(float(sov.get("agentTotalS") or 0.0) * 1000.0, 1)
        critic_ms = round(float(sov.get("criticTotalS") or 0.0) * 1000.0, 1)
        render_ms = round((float(sov.get("roundRenderTotalS") or 0.0) + float(sov.get("finalRenderS") or 0.0)) * 1000.0, 1)
        measured_sub = agent_ms + critic_ms + render_ms
        other_sov_ms = max(0.0, round(sov_ms - measured_sub, 1))
    else:
        other_sov_ms = sov_ms

    parts = {
        "Sovereign AI Agent": agent_ms,
        "Sovereign Render Cycles": render_ms,
        "Sovereign Critic (VLM)": critic_ms,
        "Sovereign Điều phối / Khác": other_sov_ms,
        "Dựng 3D OpenBIM": phase_ms.get("openbim3dMs") or 0.0,
        "Chat & Parametric Kit": phase_ms.get("chatKitMs") or 0.0,
        "Sync Kỹ thuật & BOQ": phase_ms.get("syncTechMs") or 0.0,
        "Role 7 QA & ZIP": phase_ms.get("qaHandoverMs") or 0.0,
    }
    total = sum(parts.values()) + (phase_ms.get("otherMs") or 0.0)
    if total <= 0:
        return parts, {"label": "Chưa có dữ liệu đo", "sharePct": 0.0, "ms": 0.0}
    top_label, top_ms = max(parts.items(), key=lambda kv: kv[1])
    if top_ms <= 0:
        return parts, {"label": "Chưa có dữ liệu đo", "sharePct": 0.0, "ms": 0.0}
    return parts, {"label": top_label, "sharePct": round((top_ms / total) * 100.0, 1), "ms": round(top_ms, 1)}


def _build_project_record(
    proj_meta: dict[str, Any],
    rpc_entries: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    cf_id = str(proj_meta.get("cadfabricProjectId") or "")
    rev = str(proj_meta.get("activeRev") or "rev1")
    phase_ms, rpc_calls, rpc_errors, queue_wait_ms, by_cmd = _aggregate_project_rpc(rpc_entries)
    disk = _read_project_disk_metrics(cf_id, rev)
    sov = disk.get("sovereign")
    if phase_ms["openbim3dMs"] <= 0 and disk.get("openbim3dWallS") is not None:
        phase_ms["openbim3dMs"] = round(float(disk["openbim3dWallS"]) * 1000.0, 1)
    if phase_ms["sovereignMs"] <= 0 and sov and sov.get("totalWallS") is not None:
        phase_ms["sovereignMs"] = round(float(sov["totalWallS"]) * 1000.0, 1)

    total_ms = round(
        phase_ms["openbim3dMs"]
        + phase_ms["chatKitMs"]
        + phase_ms["syncTechMs"]
        + phase_ms["sovereignMs"]
        + phase_ms["qaHandoverMs"]
        + phase_ms["otherMs"],
        1,
    )
    parts, top_bottleneck = _compute_bottleneck_breakdown(phase_ms, sov)
    spec_s = disk["specSummary"]
    qa_s = disk["qa"]
    boq_s = disk["boq"]
    art_s = disk["artifacts"]

    lot_str = f"{spec_s['widthM']:g}×{spec_s['depthM']:g}m" if spec_s.get("widthM") and spec_s.get("depthM") else "—"
    item = {
        **proj_meta,
        "hasCadFolder": disk["hasCadFolder"],
        "lotSize": lot_str,
        "floorsCount": spec_s.get("floorsCount"),
        "roomsCount": spec_s.get("roomsCount"),
        "parametricKits": spec_s.get("parametricKits") or [],
        "bbsApproved": bool(spec_s.get("bbsApproved")),
        "bbsApprover": spec_s.get("bbsApprover") or "",
        "timings": {
            **phase_ms,
            "totalMs": total_ms,
            "queueWaitMs": queue_wait_ms,
            "sovereignWallMs": round(float(sov["totalWallS"]) * 1000.0, 1) if (sov and sov.get("totalWallS") is not None) else None,
            "sovereignAgentMs": round(float(sov["agentTotalS"]) * 1000.0, 1) if (sov and sov.get("agentTotalS") is not None) else None,
            "sovereignRenderMs": round((float(sov.get("roundRenderTotalS") or 0.0) + float(sov.get("finalRenderS") or 0.0)) * 1000.0, 1) if sov else None,
            "sovereignFinalRenderMs": round(float(sov["finalRenderS"]) * 1000.0, 1) if (sov and sov.get("finalRenderS") is not None) else None,
            "sovereignCriticMs": round(float(sov["criticTotalS"]) * 1000.0, 1) if (sov and sov.get("criticTotalS") is not None) else None,
        },
        "sovereignSummary": {
            "roundsExecuted": sov.get("roundsExecuted") if sov else None,
            "maxRoundsSetting": sov.get("maxRoundsSetting") if sov else None,
            "bestRound": sov.get("bestRound") if sov else None,
            "bestScore": sov.get("bestScore") if sov else None,
            "orchestratorModel": sov.get("orchestratorModel") if sov else "",
            "criticModel": sov.get("criticModel") if sov else "",
            "meshErrors": sov.get("meshErrors") if sov else None,
        }
        if sov
        else None,
        "qa": qa_s,
        "boq": boq_s,
        "artifacts": art_s,
        "rpcCalls": rpc_calls,
        "rpcErrors": rpc_errors,
        "topBottleneck": top_bottleneck,
        "bottleneckPartsMs": parts,
    }
    return item, disk, by_cmd


def _generate_project_hints(item: dict[str, Any], sov: dict[str, Any] | None) -> list[str]:
    hints: list[str] = []
    tim = item.get("timings") or {}
    tot_ms = tim.get("totalMs") or 0.0
    if tot_ms > 0 and (tim.get("sovereignMs") or 0.0) / tot_ms > 0.75:
        pct = round((tim["sovereignMs"] / tot_ms) * 100.0, 1)
        hints.append(f"Sovereign 3D chiếm {pct}% tổng thời gian xử lý — có thể giảm số vòng tối đa (gauntletMaxRounds) nếu muốn trả kết quả nhanh hơn.")
    if sov and isinstance(sov.get("roundsExecuted"), (int, float)) and isinstance(sov.get("bestRound"), (int, float)):
        re_n = int(sov["roundsExecuted"])
        br_n = int(sov["bestRound"])
        if re_n > br_n and br_n > 0:
            wasted_s = sum(
                (r.get("agentS") or 0.0) + (r.get("renderS") or 0.0) + (r.get("criticS") or 0.0)
                for r in (sov.get("rounds") or [])
                if (r.get("round") or 0) > br_n
            )
            if wasted_s > 10:
                hints.append(
                    f"Điểm VLM cao nhất đạt ngay ở Vòng R{br_n}/{re_n} ({sov.get('bestScore')}/100); "
                    f"các vòng sau đó tốn thêm ~{round(wasted_s / 60.0, 1)} phút nhưng không cải thiện điểm (nên bật early-stop khi giảm/đi ngang)."
                )
    if (tim.get("sovereignAgentMs") or 0.0) > 2 * max(1.0, (tim.get("sovereignRenderMs") or 0.0)):
        hints.append("Thời gian AI Agent suy nghĩ/sửa code lớn hơn gấp đôi thời gian GPU Cycles render; ưu tiên tối ưu prompt/model nhẹ hơn cho Zone ít chi tiết.")
    if (item.get("rpcErrors") or 0) > 0:
        hints.append(f"Phát hiện {item['rpcErrors']} lượt gọi RPC lỗi — mở bảng Lệnh RPC bên dưới để xem chi tiết lệnh lỗi.")
    if item.get("hasCadFolder") and not item.get("bbsApproved") and (item.get("currentStage") or 1) >= 7:
        hints.append("Hồ sơ Kết cấu S100–S110 đang giữ ranh giới an toàn Null != 0 (chờ Kỹ sư Kết cấu ký duyệt BBS).")
    return hints


def _read_all_chat_counts() -> dict[str, int]:
    db_path = admin_store.resolve_sqlite_db_path()
    if not os.path.isfile(db_path):
        return {}
    out: dict[str, int] = {}
    try:
        with admin_store._connect(db_path) as conn:
            for r in conn.execute("SELECT project_code, snapshot_json FROM projects").fetchall():
                try:
                    snap = json.loads(r["snapshot_json"] or "{}")
                    msgs = snap.get("messages") if isinstance(snap, dict) else []
                    out[str(r["project_code"])] = len(msgs) if isinstance(msgs, list) else 0
                except (ValueError, TypeError):
                    out[str(r["project_code"])] = 0
    except Exception:
        return {}
    return out


def _read_project_chat_and_bim_history(
    project_code: str,
    cf_project_id: str,
    rev: str = "rev1",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    chat_messages: list[dict[str, Any]] = []
    db_path = admin_store.resolve_sqlite_db_path()
    code_s = str(project_code or "").strip()
    if code_s and os.path.isfile(db_path):
        try:
            with admin_store._connect(db_path) as conn:
                row = conn.execute("SELECT snapshot_json FROM projects WHERE project_code = ?", (code_s,)).fetchone()
            if row and row["snapshot_json"]:
                snap = json.loads(row["snapshot_json"])
                raw_msgs = snap.get("messages") if isinstance(snap, dict) else []
                if isinstance(raw_msgs, list):
                    for m in raw_msgs[-100:]:
                        if not isinstance(m, dict):
                            continue
                        chat_messages.append(
                            {
                                "id": str(m.get("id") or ""),
                                "role": str(m.get("role") or "assistant"),
                                "text": str(m.get("text") or ""),
                                "timeLabel": str(m.get("timeLabel") or ""),
                                "createdAt": str(m.get("createdAt") or ""),
                                "badge": str(m.get("badge") or ""),
                                "attachmentsCount": len(m.get("attachments") or []) if isinstance(m.get("attachments"), list) else 0,
                                "mediaCardsCount": len(m.get("mediaCards") or []) if isinstance(m.get("mediaCards"), list) else 0,
                            }
                        )
        except Exception:
            pass

    bim_transactions: list[dict[str, Any]] = []
    pid = str(cf_project_id or "").strip()
    if pid and "/" not in pid and "\\" not in pid and ".." not in pid:
        projects_root = os.path.abspath(admin_store.resolve_projects_root())
        proj_dir = os.path.abspath(os.path.join(projects_root, pid))
        if proj_dir.startswith(projects_root + os.sep) and os.path.isfile(os.path.join(proj_dir, "project_history.sqlite")):
            try:
                from .arch import bim_history

                hres = bim_history.list_transactions(proj_dir, str(rev or "rev1"), limit=50)
                for tx in (hres or {}).get("transactions") or []:
                    if not isinstance(tx, dict):
                        continue
                    tools = [
                        str(tc.get("tool") or "")
                        for tc in (tx.get("toolCalls") or [])
                        if isinstance(tc, dict) and tc.get("tool")
                    ]
                    met = tx.get("metrics") if isinstance(tx.get("metrics"), dict) else {}
                    bim_transactions.append(
                        {
                            "txUid": str(tx.get("txUid") or ""),
                            "actor": str(tx.get("actor") or ""),
                            "source": str(tx.get("source") or ""),
                            "status": str(tx.get("status") or ""),
                            "prompt": str(tx.get("prompt") or ""),
                            "summaryVi": [str(s) for s in (tx.get("summaryVi") or [])],
                            "tools": tools,
                            "deltaCostVnd": _num(met.get("deltaCostVnd")),
                            "deltaCostPct": _num(met.get("deltaCostPct")),
                            "createdAt": str(tx.get("createdAt") or ""),
                            "appliedAt": str(tx.get("appliedAt") or ""),
                            "error": str(tx.get("error") or ""),
                        }
                    )
            except Exception:
                pass
    return chat_messages, bim_transactions


def get_projects_analytics(search: str = "", window_h: float = 0) -> dict[str, Any]:
    """Return enriched per-project processing durations, Sovereign 3D stats, bottlenecks, and fleet insights."""
    users_ov = admin_store.get_users_overview(search="")
    raw_projects = users_ov.get("projects") or []
    log_path = resolve_timing_log()
    entries = _read_entries(log_path)
    if window_h and window_h > 0:
        cutoff = (time.time() - window_h * 3600) * 1000
        entries = [e for e in entries if (_num(e.get("completedAt")) or 0) >= cutoff]

    entries_by_pid: dict[str, list[dict[str, Any]]] = {}
    for e in entries:
        pid_key = str(e.get("projectId") or "").strip().lower()
        if pid_key:
            entries_by_pid.setdefault(pid_key, []).append(e)

    chat_counts = _read_all_chat_counts()
    q = str(search or "").strip().lower()
    items_all: list[dict[str, Any]] = []
    for p in raw_projects:
        cf_key = str(p.get("cadfabricProjectId") or "").strip().lower()
        p_entries = entries_by_pid.get(cf_key, []) if cf_key else []
        item, _disk, _by_cmd = _build_project_record(p, p_entries)
        item["chatCount"] = chat_counts.get(str(p.get("projectCode") or ""), 0)
        items_all.append(item)

    if q:
        items = [
            it
            for it in items_all
            if q in str(it.get("projectCode") or "").lower()
            or q in str(it.get("cadfabricProjectId") or "").lower()
            or q in str(it.get("projectTitle") or "").lower()
            or q in str(it.get("ownerEmail") or "").lower()
            or q in str(it.get("houseTypeId") or "").lower()
        ]
    else:
        items = list(items_all)

    items.sort(key=lambda x: ((x.get("timings") or {}).get("totalMs") or 0.0, str(x.get("updatedAt") or "")), reverse=True)

    def _avg(vals: list[float]) -> float | None:
        return round(sum(vals) / len(vals), 1) if vals else None

    openbim_vals = [x["timings"]["openbim3dMs"] for x in items_all if (x["timings"].get("openbim3dMs") or 0) > 0]
    sov_vals = [x["timings"]["sovereignMs"] for x in items_all if (x["timings"].get("sovereignMs") or 0) > 0]
    final_render_vals = [x["timings"]["sovereignFinalRenderMs"] for x in items_all if (x["timings"].get("sovereignFinalRenderMs") or 0) > 0]
    tot_vals = [x["timings"]["totalMs"] for x in items_all if (x["timings"].get("totalMs") or 0) > 0]
    rounds_vals = [float(x["sovereignSummary"]["roundsExecuted"]) for x in items_all if x.get("sovereignSummary") and x["sovereignSummary"].get("roundsExecuted")]
    score_vals = [float(x["sovereignSummary"]["bestScore"]) for x in items_all if x.get("sovereignSummary") and x["sovereignSummary"].get("bestScore") is not None]
    qa_vals = [float(x["qa"]["readinessScore"]) for x in items_all if x.get("qa") and x["qa"].get("readinessScore") is not None]

    fleet_bottleneck: dict[str, float] = {}
    for x in items_all:
        for k, v in (x.get("bottleneckPartsMs") or {}).items():
            fleet_bottleneck[k] = fleet_bottleneck.get(k, 0.0) + float(v or 0.0)
    fleet_total_b = sum(fleet_bottleneck.values())

    insights: list[str] = []
    if tot_vals and sov_vals:
        avg_tot = sum(tot_vals) / len(tot_vals)
        avg_sov = sum(sov_vals) / len(sov_vals)
        if avg_tot > 0:
            sov_share = round((sum(sov_vals) / sum(tot_vals)) * 100.0, 1)
            insights.append(
                f"Thời gian xử lý TB là {round(avg_tot / 60000.0, 1)} phút/dự án, trong đó Sovereign 3D chiếm {sov_share}% (TB {round(avg_sov / 60000.0, 1)} phút)."
            )
    if fleet_total_b > 0:
        ag_ms = fleet_bottleneck.get("Sovereign AI Agent", 0.0)
        rn_ms = fleet_bottleneck.get("Sovereign Render Cycles", 0.0)
        cr_ms = fleet_bottleneck.get("Sovereign Critic (VLM)", 0.0)
        if ag_ms + rn_ms > 0:
            insights.append(
                f"Trong cụm Sovereign 3D: AI Agent chiếm {round(ag_ms / fleet_total_b * 100.0, 1)}%, "
                f"GPU Cycles Render chiếm {round(rn_ms / fleet_total_b * 100.0, 1)}%, "
                f"VLM Critic chấm điểm chiếm {round(cr_ms / fleet_total_b * 100.0, 1)}% tổng thời gian toàn hệ thống."
            )
    wasted_projects = [
        x
        for x in items_all
        if x.get("sovereignSummary")
        and (x["sovereignSummary"].get("roundsExecuted") or 0) > (x["sovereignSummary"].get("bestRound") or 0) > 0
    ]
    if wasted_projects:
        insights.append(
            f"{len(wasted_projects)}/{len(sov_vals) or len(items_all)} dự án Sovereign đạt điểm VLM tốt nhất trước vòng cuối cùng — "
            "bật ngưỡng dừng sớm (early-stop) sẽ tiết kiệm đáng kể thời gian GPU & LLM."
        )
    err_cmds: dict[str, int] = {}
    for e in entries:
        if e.get("status") != "ok":
            c = str(e.get("cmd") or "?")
            err_cmds[c] = err_cmds.get(c, 0) + 1
    if err_cmds:
        top_err_cmd, top_err_n = max(err_cmds.items(), key=lambda kv: kv[1])
        insights.append(f"Tổng {sum(err_cmds.values())} lượt gọi RPC lỗi (nhiều nhất: `{top_err_cmd}` với {top_err_n} lỗi).")

    return {
        "ok": True,
        "logPath": log_path,
        "summary": {
            "totalProjects": len(items_all),
            "filteredProjects": len(items),
            "with3dCount": sum(1 for x in items_all if (x["artifacts"] or {}).get("hasGlb")),
            "withSovereignCount": len(sov_vals),
            "avgOpenbim3dMs": _avg(openbim_vals),
            "avgSovereignMs": _avg(sov_vals),
            "avgFinalRenderMs": _avg(final_render_vals),
            "avgTotalMs": _avg(tot_vals),
            "avgRounds": _avg(rounds_vals),
            "avgBestScore": _avg(score_vals),
            "avgReadinessScore": _avg(qa_vals),
            "totalRpcCalls": sum(x.get("rpcCalls") or 0 for x in items_all),
            "totalRpcErrors": sum(x.get("rpcErrors") or 0 for x in items_all),
            "bottleneckBreakdownMs": {k: round(v, 1) for k, v in fleet_bottleneck.items()},
        },
        "insights": insights,
        "projects": items,
    }


def get_project_detail_analytics(project_code: str = "", project_id: str = "", rev: str = "") -> dict[str, Any]:
    """Return full timing dossier, Sovereign round table, artifacts, and bottleneck hints for one project."""
    code_q = str(project_code or "").strip().upper()
    pid_q = str(project_id or "").strip().lower()
    users_ov = admin_store.get_users_overview(search="")
    matched = None
    for p in users_ov.get("projects") or []:
        if code_q and str(p.get("projectCode") or "").strip().upper() == code_q:
            matched = dict(p)
            break
        if pid_q and str(p.get("cadfabricProjectId") or "").strip().lower() == pid_q:
            matched = dict(p)
            break

    if matched is None and pid_q:
        matched = {
            "projectCode": project_code or pid_q,
            "ownerEmail": "—",
            "projectTitle": project_id,
            "houseTypeId": "",
            "currentStage": 1,
            "cadfabricProjectId": project_id,
            "activeRev": rev or "rev1",
            "createdAt": "",
            "updatedAt": "",
        }
    if matched is None:
        return {"ok": False, "error": "Không tìm thấy dự án để phân tích."}

    if rev:
        matched["activeRev"] = rev
    cf_id = str(matched.get("cadfabricProjectId") or "").strip()
    entries = [
        e for e in _read_entries(resolve_timing_log())
        if cf_id and str(e.get("projectId") or "").strip().lower() == cf_id.lower()
    ]
    item, disk, by_cmd = _build_project_record(matched, entries)
    chat_messages, bim_transactions = _read_project_chat_and_bim_history(
        str(matched.get("projectCode") or ""),
        cf_id,
        str(matched.get("activeRev") or rev or "rev1"),
    )
    item["chatCount"] = len(chat_messages)
    sov = disk.get("sovereign")
    recent_calls = [
        {
            "cmd": e.get("cmd"),
            "phase": classify_command_phase(str(e.get("cmd") or "")),
            "lane": e.get("lane"),
            "rev": e.get("rev") or "",
            "status": e.get("status"),
            "totalMs": _num(e.get("totalMs")),
            "pythonMs": _num(e.get("pythonMs")),
            "queueWaitMs": _num(e.get("queueWaitMs")),
            "completedAt": _num(e.get("completedAt")),
            "error": e.get("error") or "",
        }
        for e in entries[-60:][::-1]
    ]
    return {
        "ok": True,
        "project": item,
        "sovereign": sov,
        "specSummary": disk.get("specSummary"),
        "qa": disk.get("qa"),
        "boq": disk.get("boq"),
        "artifacts": disk.get("artifacts"),
        "byCommand": by_cmd,
        "recentCalls": recent_calls,
        "chatMessages": chat_messages,
        "bimTransactions": bim_transactions,
        "optimizationHints": _generate_project_hints(item, sov),
    }


def render_projects_analytics_csv(analytics: dict[str, Any]) -> str:
    """Serialize per-project analytics list into UTF-8 BOM CSV for spreadsheet analysis."""
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)
    writer.writerow(
        [
            "projectCode",
            "cadfabricProjectId",
            "projectTitle",
            "ownerEmail",
            "houseTypeId",
            "lotSize",
            "floors",
            "currentStage",
            "openbim3dSec",
            "chatKitSec",
            "syncTechSec",
            "sovereignSec",
            "sovereignAgentSec",
            "sovereignRenderSec",
            "sovereignFinalRenderSec",
            "qaHandoverSec",
            "totalProcessingSec",
            "sovereignRounds",
            "bestRound",
            "bestScore",
            "qaVerdict",
            "readinessScore",
            "mepPages",
            "structPages",
            "bbsApproved",
            "boqKnownVnd",
            "rpcCalls",
            "rpcErrors",
            "topBottleneck",
            "updatedAt",
        ]
    )

    def _sec(v: Any) -> str:
        n = _num(v)
        return f"{n / 1000.0:.2f}" if n is not None else ""

    for p in analytics.get("projects") or []:
        t = p.get("timings") or {}
        ss = p.get("sovereignSummary") or {}
        qa = p.get("qa") or {}
        boq = p.get("boq") or {}
        tb = p.get("topBottleneck") or {}
        tb_str = f"{tb.get('label', '')} ({tb.get('sharePct', 0)}%)" if tb.get("ms") else ""
        writer.writerow(
            [
                p.get("projectCode") or "",
                p.get("cadfabricProjectId") or "",
                p.get("projectTitle") or "",
                p.get("ownerEmail") or "",
                p.get("houseTypeId") or "",
                p.get("lotSize") or "",
                p.get("floorsCount") if p.get("floorsCount") is not None else "",
                p.get("currentStage") or "",
                _sec(t.get("openbim3dMs")),
                _sec(t.get("chatKitMs")),
                _sec(t.get("syncTechMs")),
                _sec(t.get("sovereignMs")),
                _sec(t.get("sovereignAgentMs")),
                _sec(t.get("sovereignRenderMs")),
                _sec(t.get("sovereignFinalRenderMs")),
                _sec(t.get("qaHandoverMs")),
                _sec(t.get("totalMs")),
                ss.get("roundsExecuted") if ss.get("roundsExecuted") is not None else "",
                ss.get("bestRound") if ss.get("bestRound") is not None else "",
                ss.get("bestScore") if ss.get("bestScore") is not None else "",
                qa.get("verdict") or "",
                qa.get("readinessScore") if qa.get("readinessScore") is not None else "",
                qa.get("mepPdfPages") if qa.get("mepPdfPages") is not None else "",
                qa.get("structPdfPages") if qa.get("structPdfPages") is not None else "",
                "YES" if p.get("bbsApproved") else "NO",
                int(boq["knownVnd"]) if boq.get("knownVnd") is not None else "",
                p.get("rpcCalls") or 0,
                p.get("rpcErrors") or 0,
                tb_str,
                p.get("updatedAt") or "",
            ]
        )
    return buf.getvalue()
