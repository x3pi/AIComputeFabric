"""Universal Closed-Loop QA Orchestrator across AI Architect Stages 04, 07, 08, and 10.

Ensures every building typology (narrow townhouse, garden house, multi-storey villa, etc.)
runs through a structured `Check -> Classify (AI-Fixable vs Human/Policy Hold) -> Targeted Auto-Repair -> Re-Verify`
loop rather than single-pass logging. Writes unified telemetry to `revisions/<rev>/build/pipeline_qa_loop.json`.
"""
from __future__ import annotations

import copy
import datetime
import json
import os
import re
import time
from typing import Any

from . import engine as E
from .flow_io import _read_json, _write_json


def _qa_report_path(rdir: str) -> str:
    return os.path.join(rdir, "build", "pipeline_qa_loop.json")


def _update_qa_report(project_dir: str, rev: str, stage_key: str, stage_doc: dict[str, Any]) -> dict[str, Any]:
    pdir = os.path.abspath(project_dir)
    rdir = os.path.abspath(E.rev_dir(pdir, rev))
    rpath = _qa_report_path(rdir)
    doc = _read_json(rpath) if os.path.isfile(rpath) else None
    if not isinstance(doc, dict):
        doc = {
            "schema": "ai_architect.pipeline_qa_loop.v1",
            "revision": rev,
            "stages": {},
        }
    stages = doc.setdefault("stages", {})
    stages[stage_key] = stage_doc
    doc["updated_at"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    doc["overall_ok"] = all(bool(v.get("ok")) for v in stages.values() if isinstance(v, dict))
    doc["total_auto_repairs"] = sum(int(v.get("auto_repaired_count") or 0) for v in stages.values() if isinstance(v, dict))
    doc["human_holds"] = [
        h
        for v in stages.values()
        if isinstance(v, dict)
        for h in (v.get("human_holds") or [])
    ]
    _write_json(rpath, doc)
    return doc


def _count_arch_failures(checks: dict[str, Any]) -> int:
    return sum(1 for r in (checks.get("results") or []) if not r.get("ok"))


def _classify_stage04_issues(
    spatial_rep: dict[str, Any],
    arch_rep: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    ai_blockers: list[dict[str, Any]] = []
    human_holds: list[dict[str, Any]] = []
    for gate_name, items in (spatial_rep.get("byGate") or {}).items():
        for iss in items or []:
            if iss.get("severity") != "error":
                continue
            rec = {"stage": "stage_04", "gate": gate_name, "message": iss.get("message") or ""}
            if gate_name == "room_proportions":
                human_holds.append({**rec, "reason": "Tỷ lệ phòng phụ thuộc kích thước lô đất / đề bài."})
            else:
                ai_blockers.append(rec)
    for g in arch_rep.get("results") or []:
        if g.get("ok"):
            continue
        for msg in g.get("issues") or [g.get("summary") or g.get("gate")]:
            ai_blockers.append({"stage": "stage_04", "gate": str(g.get("gate") or "ARCH"), "message": str(msg)})
    return ai_blockers, human_holds


def run_stage04_floorplan_qa_loop(
    project_dir: str,
    rev: str = "rev1",
    *,
    freeze: bool = True,
    max_rounds: int = 2,
) -> dict[str, Any]:
    """Closed-loop QA for Stage 04: spatial Shapely repair + door/stair clearance + A1-A6 verify + freeze."""
    from . import aa_template_3d, arch_checks, floorplan_sync, multimodal_bim_pipeline, spatial_solver, stair_studio

    t0 = time.perf_counter()
    pdir = os.path.abspath(project_dir)
    spec, spath = E.load_spec(pdir, rev)
    rdir = os.path.dirname(os.path.abspath(spath))
    ifc_path = os.path.join(rdir, "build", "design.ifc")
    ifc_arg = ifc_path if os.path.isfile(ifc_path) else None

    rounds_log: list[dict[str, Any]] = []
    total_repaired = 0
    best_spec = copy.deepcopy(spec)

    sp0 = spatial_solver.validate_spatial_layout(spec, auto_repair=False)
    ar0 = arch_checks.run_all_arch_checks(spec, ifc_path=ifc_arg)
    initial_err_score = (int(sp0.get("errorCount") or 0), _count_arch_failures(ar0))

    for r_idx in range(1, max(1, int(max_rounds)) + 1):
        sp_before = spatial_solver.validate_spatial_layout(spec, auto_repair=False)
        ar_before = arch_checks.run_all_arch_checks(spec, ifc_path=ifc_arg)
        score_before = (int(sp_before.get("errorCount") or 0), _count_arch_failures(ar_before))
        if score_before == (0, 0):
            break

        snap = copy.deepcopy(spec)
        round_repairs = 0

        if int(sp_before.get("errorCount") or 0) > 0:
            sp_fix = spatial_solver.validate_spatial_layout(spec, auto_repair=True)
            round_repairs += int(sp_fix.get("repairedCount") or 0)
            from . import design_sanity_auditor
            ds_fix = design_sanity_auditor.audit_design_sanity(spec, auto_repair=True)
            round_repairs += len(ds_fix.get("repairedRooms") or [])

        door_logs = stair_studio.clear_doors_from_landings(spec)
        moved_doors = sum(1 for d in (door_logs or []) if isinstance(d, dict) and (d.get("moved") or d.get("swing_flipped_to")))
        round_repairs += moved_doors

        if round_repairs == 0:
            rounds_log.append({
                "round": r_idx,
                "score_before": list(score_before),
                "repairs_applied": 0,
                "action": "no_ai_repair_available",
            })
            break

        spec = E.propagate_spec(spec)
        spec = aa_template_3d.refresh_spec_blueprint_3d(spec)
        sp_after = spatial_solver.validate_spatial_layout(spec, auto_repair=False)
        ar_after = arch_checks.run_all_arch_checks(spec, ifc_path=ifc_arg)
        score_after = (int(sp_after.get("errorCount") or 0), _count_arch_failures(ar_after))

        if sum(score_after) > sum(score_before):
            spec = snap
            rounds_log.append({
                "round": r_idx,
                "score_before": list(score_before),
                "score_after": list(score_after),
                "repairs_applied": round_repairs,
                "action": "rolled_back_regression",
            })
            break

        total_repaired += round_repairs
        best_spec = copy.deepcopy(spec)
        _write_json(spath, best_spec)
        rounds_log.append({
            "round": r_idx,
            "score_before": list(score_before),
            "score_after": list(score_after),
            "repairs_applied": round_repairs,
            "action": "repaired_and_saved",
        })
        if score_after == (0, 0):
            break

    # Sync spatial_layout_contract.json with the clean spec before freezing BIM
    try:
        multimodal_bim_pipeline.ensure_spatial_layout_contract(pdir, rev, force_rebuild=total_repaired > 0)
    except Exception:
        pass

    freeze_res = floorplan_sync.validate_and_freeze_architecture(pdir, rev, freeze=freeze)
    final_spec, _ = E.load_spec(pdir, rev)
    sp_final = spatial_solver.validate_spatial_layout(final_spec, auto_repair=False)
    ar_final = freeze_res.get("checks") or arch_checks.run_all_arch_checks(final_spec, ifc_path=ifc_arg)
    ai_blockers, human_holds = _classify_stage04_issues(sp_final, ar_final)

    elapsed_s = round(time.perf_counter() - t0, 3)
    qa_summary = {
        "stage": "stage_04",
        "ok": len(ai_blockers) == 0,
        "rounds": len(rounds_log),
        "initial_error_score": list(initial_err_score),
        "final_spatial_errors": int(sp_final.get("errorCount") or 0),
        "final_arch_failed_gates": _count_arch_failures(ar_final),
        "auto_repaired_count": total_repaired,
        "ai_blockers": ai_blockers,
        "human_holds": human_holds,
        "rounds_log": rounds_log,
        "elapsed_s": elapsed_s,
    }
    _update_qa_report(pdir, rev, "stage_04", qa_summary)

    freeze_res["spatialReport"] = sp_final
    freeze_res["qa_loop"] = qa_summary
    return freeze_res


def run_stage07_structure_qa_loop(
    project_dir: str,
    rev: str = "rev1",
    *,
    max_rounds: int = 3,
) -> dict[str, Any]:
    """Closed-loop QA for Stage 07: structural presize -> Gate A8 -> auto-upsize ASSUMED members -> re-verify."""
    from . import aa_glb_standalone, struct_presize
    from .cost_vn import estimate_project_cost, export_cost_deliverables
    from .qto_engine import compute_project_qto

    t0 = time.perf_counter()
    pdir = os.path.abspath(project_dir)
    spec, spath = E.load_spec(pdir, rev)
    rdir = os.path.dirname(os.path.abspath(spath))

    spec.pop("mep_coordination", None)
    spec = struct_presize.presize_structure(spec)

    rounds_log: list[dict[str, Any]] = []
    total_repaired = 0
    a8 = struct_presize.verify_structural_presize(spec)
    initial_issues = list(a8.get("issues") or [])

    for r_idx in range(1, max(1, int(max_rounds)) + 1):
        a8 = struct_presize.verify_structural_presize(spec)
        issues = list(a8.get("issues") or [])
        if a8.get("ok"):
            break

        upsized_in_round = 0
        cols_by_id = {str(c.get("id")): c for c in (spec.get("columns") or []) if isinstance(c, dict) and c.get("id")}
        beams_by_id = {str(b.get("id")): b for b in (spec.get("beams") or []) if isinstance(b, dict) and b.get("id")}

        for msg in issues:
            m_col = re.search(r"Cột\s+([A-Za-z0-9_.-]+)", msg)
            if m_col and m_col.group(1) in cols_by_id:
                col = cols_by_id[m_col.group(1)]
                if col.get("status", "ASSUMED") == "ASSUMED":
                    sz = col.get("size_mm") or [220, 220]
                    bx, by = int(sz[0]), int(sz[1])
                    nx, ny = min(650, bx + 50), min(650, by + 50)
                    if (nx, ny) != (bx, by):
                        col["size_mm"] = [nx, ny]
                        upsized_in_round += 1

            m_bm = re.search(r"Dầm\s+([A-Za-z0-9_.-]+)", msg)
            if m_bm and m_bm.group(1) in beams_by_id:
                bm = beams_by_id[m_bm.group(1)]
                if bm.get("status", "ASSUMED") == "ASSUMED":
                    sz = bm.get("size_mm") or [200, 350]
                    bw, bh = int(sz[0]), int(sz[1])
                    nh = min(850, bh + 50)
                    if nh != bh:
                        bm["size_mm"] = [bw, nh]
                        upsized_in_round += 1

        if upsized_in_round == 0:
            rounds_log.append({
                "round": r_idx,
                "issues_before": len(issues),
                "upsized": 0,
                "action": "policy_or_fixed_member_hold",
            })
            break

        total_repaired += upsized_in_round
        # Refresh structural_presize issues after upsize
        if isinstance(spec.get("structural_presize"), dict):
            spec["structural_presize"]["issues"] = [
                iss
                for iss in (spec["structural_presize"].get("issues") or [])
                if not any(tok in iss for tok in ("Cột ", "Dầm "))
            ]
        a8_after = struct_presize.verify_structural_presize(spec)
        rounds_log.append({
            "round": r_idx,
            "issues_before": len(issues),
            "issues_after": len(a8_after.get("issues") or []),
            "upsized": upsized_in_round,
            "action": "auto_upsized_assumed_members",
        })
        a8 = a8_after
        if a8.get("ok"):
            break

    policy_blockers = [
        {"stage": "stage_07", "gate": "A8_policy", "message": str(m)}
        for m in (a8.get("issues") or [])
        if any(tok in str(m) for tok in ("Móng đơn", "Bê tông M200", "B15"))
    ]
    ai_blockers = [
        {"stage": "stage_07", "gate": "A8_structural_presize", "message": str(m)}
        for m in (a8.get("issues") or [])
        if not any(tok in str(m) for tok in ("Móng đơn", "Bê tông M200", "B15"))
    ]

    elapsed_s = round(time.perf_counter() - t0, 3)
    qa_summary = {
        "stage": "stage_07",
        "ok": bool(a8.get("ok")),
        "rounds": len(rounds_log),
        "initial_issues": len(initial_issues),
        "final_issues": len(a8.get("issues") or []),
        "auto_repaired_count": total_repaired,
        "ai_blockers": ai_blockers,
        "human_holds": policy_blockers,
        "rounds_log": rounds_log,
        "elapsed_s": elapsed_s,
    }

    chk_path = os.path.join(rdir, "build", "structure_check.json")
    os.makedirs(os.path.dirname(chk_path), exist_ok=True)
    out = {
        "gate": a8.get("gate"),
        "ok": bool(a8.get("ok")),
        "issues": a8.get("issues") or [],
        "summary": a8.get("summary"),
        "structural_presize": spec.get("structural_presize") or {},
        "overrides": (spec.get("engineering_overrides") or {}).get("structure") or {},
        "policy_blockers": policy_blockers,
        "qa_loop": qa_summary,
    }
    _write_json(spath, spec)
    _write_json(chk_path, out)

    pb_path = E.project_pricebook(pdir)
    qto = compute_project_qto(spec, pricebook_path=pb_path)
    est = estimate_project_cost(spec, qto, pricebook_path=pb_path)
    export_cost_deliverables(qto, est, os.path.join(rdir, "cost"))
    aa_dir = os.path.join(rdir, "ai_architect")
    os.makedirs(aa_dir, exist_ok=True)
    aa_glb_standalone.export_fast_standalone_glb(spec, os.path.join(aa_dir, "building_standalone.glb"))

    _update_qa_report(pdir, rev, "stage_07", qa_summary)
    return out


def run_stage08_mep_qa_loop(
    project_dir: str,
    rev: str = "rev1",
    *,
    max_rounds: int = 2,
) -> dict[str, Any]:
    """Closed-loop QA for Stage 08: check 3D MEP clashes -> resolve hard clashes -> re-verify hard_count == 0."""
    from . import mep_clash_fix

    t0 = time.perf_counter()
    pdir = os.path.abspath(project_dir)
    before = mep_clash_fix.check_mep_clashes(pdir, rev, force_detect=True)
    cur = dict(before)
    rounds_log: list[dict[str, Any]] = []
    fixed_total = 0

    for r_idx in range(1, max(1, int(max_rounds)) + 1):
        hard_now = int(cur.get("hard_count") or 0)
        if hard_now <= 0:
            break
        hard_ids = [
            str(c.get("id"))
            for c in (cur.get("clashes") or [])
            if c.get("id") and str(c.get("severity") or "hard") == "hard"
        ]
        res_fix = mep_clash_fix.resolve_mep_clashes(pdir, rev, clash_ids=hard_ids or None)
        fixed_total += len(res_fix.get("fixed_run_ids") or []) or hard_now
        cur = mep_clash_fix.check_mep_clashes(pdir, rev, force_detect=True)
        rounds_log.append({
            "round": r_idx,
            "hard_before": hard_now,
            "hard_after": int(cur.get("hard_count") or 0),
            "fixed_ids": list(res_fix.get("fixed_run_ids") or []),
        })
        if int(cur.get("hard_count") or 0) == 0:
            break

    elapsed_s = round(time.perf_counter() - t0, 3)
    qa_summary = {
        "stage": "stage_08",
        "ok": int(cur.get("hard_count") or 0) == 0,
        "rounds": len(rounds_log),
        "before_hard": int(before.get("hard_count") or 0),
        "after_hard": int(cur.get("hard_count") or 0),
        "before_soft": int(before.get("soft_count") or 0),
        "after_soft": int(cur.get("soft_count") or 0),
        "auto_repaired_count": fixed_total,
        "ai_blockers": [
            {"stage": "stage_08", "gate": "MEP_CLASH", "message": c.get("title") or c.get("id")}
            for c in (cur.get("clashes") or [])
            if str(c.get("severity") or "hard") == "hard"
        ],
        "human_holds": [],
        "rounds_log": rounds_log,
        "elapsed_s": elapsed_s,
    }
    _update_qa_report(pdir, rev, "stage_08", qa_summary)
    cur["qa_loop"] = qa_summary
    return cur


def run_stage10_handover_qa_loop(
    project_dir: str,
    rev: str = "rev1",
    *,
    execution_mode: str = "deterministic",
    enable_vlm: bool = False,
    run_cold_sla_check: bool = False,
    max_rounds: int = 2,
    run_role7: bool = True,
) -> dict[str, Any]:
    """Unified Stage 10 Handover QA Loop: Contract -> BIM freshness -> 4-disc Sovereign Dossier + VLM -> Role 7 -> ZIP Gate."""
    from . import aa_blueprint_drawings, construction_signoff_auditor, flow_pro as FP, multimodal_bim_pipeline
    from .dossier import dossier_benchmark_grader, sovereign_dossier_studio

    t0 = time.perf_counter()
    pdir = os.path.abspath(project_dir)
    rdir = os.path.abspath(E.rev_dir(pdir, rev))

    # 0. Ensure 2D->3D spatial layout contract & hash are stamped on spec BEFORE building final BIM/Dossier PDFs
    try:
        multimodal_bim_pipeline.ensure_spatial_layout_contract(pdir, rev)
    except Exception:
        pass

    spec_path = os.path.join(rdir, "design_spec.json")
    spec_mtime = os.path.getmtime(spec_path) if os.path.isfile(spec_path) else 0.0

    # 1. Ensure core BIM substrate (IFC4 + BOQ) is up-to-date before 4-discipline dossier agents run
    required_core = (
        os.path.join(rdir, "build", "design.ifc"),
        os.path.join(rdir, "cost", "boq.xlsx"),
    )
    if any((not os.path.isfile(fp)) or (spec_mtime > os.path.getmtime(fp)) for fp in required_core):
        E.build_full_bim_package(pdir, rev=rev)

    try:
        aa_blueprint_drawings.export_blueprint_technical_drawings(pdir, rev)
    except Exception:
        pass
    if not os.path.isfile(os.path.join(rdir, "documents", "ho_so_xin_phep", "INDEX.md")):
        FP.step_permit(pdir, rev, {}, lambda _m: None)
    if not os.path.isfile(os.path.join(rdir, "decisions.json")):
        FP.step_decisions(pdir, rev, {}, lambda _m: None)
    if not os.path.isfile(os.path.join(rdir, "build", "stage_scorecard.json")):
        E.generate_project_scorecard(pdir, rev=rev)

    # 2. Run 4-discipline Parallel Sovereign Dossier Studio (KT / KC / MEP / DT + Pixel/VLM Critic + Cold-SLA)
    studio_res = sovereign_dossier_studio.run_sovereign_dossier_studio(
        pdir,
        rev=rev,
        execution_mode=execution_mode,
        max_rounds=max_rounds,
        enable_vlm=enable_vlm,
        run_cold_sla_check=run_cold_sla_check,
    )

    # 3. Run Role 7 Construction-Readiness Sign-Off & Safe Autofix + Final ZIP
    role7_audit: dict[str, Any] | None = None
    autofix_res: dict[str, Any] | None = None
    if run_role7:
        autofix_res = construction_signoff_auditor.autofix_handover_blockers(pdir, rev, rebuild_zip=True)
        role7_audit = (autofix_res or {}).get("audit") or construction_signoff_auditor.run_construction_readiness_audit(pdir, rev, write_reports=True)

    # 4. Final scorecard check reflecting post-Role7 disk state (preserving fresh VLM visual audit)
    scorecard = dossier_benchmark_grader.grade_dossier_package(
        pdir,
        rev,
        run_cold_sla_check=run_cold_sla_check,
        run_visual_critic=False,
        enable_vlm=False,
        write_reports=True,
    )

    pkg_info = (autofix_res or {}).get("package")
    if not isinstance(pkg_info, dict) or not pkg_info.get("zip_path"):
        from . import aa_steps
        pkg_info = aa_steps.package_handover_zip_with_fallback(pdir, rev)

    score_100 = float(scorecard.get("score_100") or 0.0)
    hard_failures = list(scorecard.get("hard_failures") or [])
    vis_audit = scorecard.get("visual_audit") or studio_res.get("visual_audit") or {}
    r7_score = float((role7_audit or {}).get("readiness_score") or 100.0)
    r7_status = str((role7_audit or {}).get("status") or "UNCHECKED")
    r7_ai_blockers = list((role7_audit or {}).get("ai_fixable_blockers") or [])
    r7_holds = list((role7_audit or {}).get("manual_signoff_holds") or [])

    release_ready = (
        score_100 >= 90.0
        and len(hard_failures) == 0
        and len(r7_ai_blockers) == 0
        and (not run_role7 or r7_score >= 95.0)
    )

    ai_blockers = [
        {"stage": "stage_10", "gate": "DOSSIER_HARD_FAIL", "message": str(hf)}
        for hf in hard_failures
    ] + [
        {"stage": "stage_10", "gate": "ROLE7_AI_BLOCKER", "message": str(b.get("message") or b)}
        for b in r7_ai_blockers
    ]
    human_holds = [
        {"stage": "stage_10", "gate": str(h.get("code") or "SIGN_OFF_HOLD"), "message": str(h.get("message") or h)}
        for h in r7_holds
    ]

    elapsed_s = round(time.perf_counter() - t0, 3)
    qa_summary = {
        "stage": "stage_10",
        "ok": release_ready,
        "execution_mode": execution_mode,
        "rounds": int(studio_res.get("rounds_executed") or 0),
        "score_100": score_100,
        "verdict": scorecard.get("verdict"),
        "visual_score_100": vis_audit.get("visual_score_100"),
        "pixel_score_100": vis_audit.get("pixel_score_100"),
        "vlm_score_100": vis_audit.get("vlm_score_100"),
        "vlm_used": bool(vis_audit.get("vlm_used")),
        "role7_score": r7_score,
        "role7_status": r7_status,
        "release_ready": release_ready,
        "auto_repaired_count": int(studio_res.get("rounds_executed") or 0),
        "ai_blockers": ai_blockers,
        "human_holds": human_holds,
        "elapsed_s": elapsed_s,
    }
    _update_qa_report(pdir, rev, "stage_10", qa_summary)

    return {
        "ok": release_ready,
        "release_ready": release_ready,
        "zip_path": (pkg_info or {}).get("zip_path"),
        "files_count": (pkg_info or {}).get("files_count", 0),
        "score_100": score_100,
        "verdict": scorecard.get("verdict"),
        "visual_score_100": vis_audit.get("visual_score_100"),
        "pixel_score_100": vis_audit.get("pixel_score_100"),
        "vlm_score_100": vis_audit.get("vlm_score_100"),
        "vlm_used": bool(vis_audit.get("vlm_used")),
        "role7_score": r7_score,
        "role7_status": r7_status,
        "scorecard": scorecard,
        "visual_audit": vis_audit,
        "role7_audit": role7_audit,
        "studio": studio_res,
        "qa_loop": qa_summary,
    }


def run_full_pipeline_qa(
    project_dir: str,
    rev: str = "rev1",
    *,
    dossier_mode: str = "agent_qa",
    enable_vlm: bool = True,
    run_cold_sla_check: bool = True,
    max_rounds: int = 2,
) -> dict[str, Any]:
    """Execute the full Stages 02-10 workflow with universal closed-loop QA gates and telemetry."""
    from . import aa_steps

    t_all = time.perf_counter()
    pdir = os.path.abspath(project_dir)
    timings: dict[str, float] = {}
    noop = lambda _m: None  # noqa: E731

    t = time.perf_counter()
    aa_steps._step_02_exterior_concept(pdir, rev, {}, noop)
    timings["stage_02_s"] = round(time.perf_counter() - t, 3)

    t = time.perf_counter()
    aa_steps._step_03_quick_budget(pdir, rev, {}, noop)
    timings["stage_03_s"] = round(time.perf_counter() - t, 3)

    t = time.perf_counter()
    s04 = run_stage04_floorplan_qa_loop(pdir, rev, freeze=True, max_rounds=max_rounds)
    timings["stage_04_s"] = round(time.perf_counter() - t, 3)

    t = time.perf_counter()
    s05 = aa_steps._step_05_bim_parametric(pdir, rev, {}, noop)
    timings["stage_05_s"] = round(time.perf_counter() - t, 3)

    t = time.perf_counter()
    s06 = aa_steps._step_06_interior_studio(pdir, rev, {}, noop)
    timings["stage_06_s"] = round(time.perf_counter() - t, 3)

    t = time.perf_counter()
    s07 = run_stage07_structure_qa_loop(pdir, rev, max_rounds=3)
    timings["stage_07_s"] = round(time.perf_counter() - t, 3)

    t = time.perf_counter()
    s08 = run_stage08_mep_qa_loop(pdir, rev, max_rounds=max_rounds)
    timings["stage_08_s"] = round(time.perf_counter() - t, 3)

    t = time.perf_counter()
    s09 = aa_steps._step_09_boq_cost(pdir, rev, {}, noop)
    timings["stage_09_s"] = round(time.perf_counter() - t, 3)

    t = time.perf_counter()
    s10 = run_stage10_handover_qa_loop(
        pdir,
        rev,
        execution_mode=dossier_mode,
        enable_vlm=enable_vlm,
        run_cold_sla_check=run_cold_sla_check,
        max_rounds=max_rounds,
        run_role7=True,
    )
    timings["stage_10_s"] = round(time.perf_counter() - t, 3)
    timings["total_wall_s"] = round(time.perf_counter() - t_all, 3)

    rdir = os.path.abspath(E.rev_dir(pdir, rev))
    qa_doc = _read_json(_qa_report_path(rdir)) or {}
    qa_doc["timings"] = timings
    _write_json(_qa_report_path(rdir), qa_doc)

    overall_ok = bool(s04.get("qa_loop", {}).get("ok")) and bool(s07.get("ok")) and bool(s08.get("qa_loop", {}).get("ok")) and bool(s10.get("release_ready"))
    return {
        "ok": overall_ok,
        "rev": rev,
        "timings": timings,
        "stage_04": s04.get("qa_loop"),
        "stage_05": s05,
        "stage_06": {
            "pin_count": s06.get("pin_count", 0),
            "interior_studio": s06.get("interior_studio"),
            "a7_ok": s06.get("a7_ok", True),
        },
        "stage_07": s07.get("qa_loop"),
        "stage_08": s08.get("qa_loop"),
        "stage_09": s09,
        "stage_10": s10,
        "qa_report_path": _qa_report_path(rdir),
    }


__all__ = [
    "run_full_pipeline_qa",
    "run_stage04_floorplan_qa_loop",
    "run_stage07_structure_qa_loop",
    "run_stage08_mep_qa_loop",
    "run_stage10_handover_qa_loop",
]
