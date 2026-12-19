"""Cross-Discipline Coordinator & Safe Truth-Substrate Arbitrator (`dossier_arbitrator.py`).

Checks inter-discipline engineering parity across KT, KC, MEP, and DT without
allowing any discipline agent to mutate locked legal/structural truth or bypass
`Null != 0` safety holds. AI-fixable substrate staleness (missing caches or
stale QTO/EST after a spec change) can be synchronized deterministically via
`apply_safe_arbitration_sync`, while licensed-engineer holds stay explicitly marked.
"""
from __future__ import annotations

import datetime
import json
import os
from typing import Any

from .dossier_standard import derive_project_dossier_profile, get_required_dossier_checklist


def _read_json(path: str, default: Any = None) -> Any:
    if not path or not os.path.isfile(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def run_cross_discipline_arbitration(
    project_dir: str,
    rev: str = "rev1",
    *,
    agent_results: dict[str, Any] | None = None,
    substrate: Any | None = None,
    write_report: bool = True,
) -> dict[str, Any]:
    """Audit 5 cross-discipline invariants across KT, KC, MEP, and DT."""
    from .. import engine as E

    pdir = os.path.abspath(project_dir)
    rdir = E.rev_dir(pdir, rev)
    sdir = os.path.join(rdir, "sovereign_dossier")
    if write_report:
        os.makedirs(sdir, exist_ok=True)

    if substrate is not None:
        spec = dict(substrate.spec or {})
        qto = dict(substrate.qto or {})
        est = dict(substrate.est or {})
        chk = dict(substrate.chk or {})
    else:
        spec, _ = E.load_spec(pdir, rev)
        qto = _read_json(os.path.join(rdir, "cost", "qto.json"), {}) or {}
        est = _read_json(os.path.join(rdir, "cost", "estimate.json"), {}) or {}
        chk = _read_json(os.path.join(rdir, "build", "check_report.json"), {}) or {}

    checklist = get_required_dossier_checklist(spec)
    prof = derive_project_dossier_profile(spec)
    conflicts: list[dict[str, Any]] = []
    ai_fixable: list[dict[str, Any]] = []
    engineer_holds: list[dict[str, Any]] = []
    impacted_discs: set[str] = set()

    # 1. KT <-> KC storey, stair & roof system sync
    kt_plan = ((agent_results or {}).get("KT") or {}).get("sheet_plan") or []
    kc_plan = ((agent_results or {}).get("KC") or {}).get("sheet_plan") or []
    if kc_plan:
        kc_kinds = {str(p.get("kind") or "") for p in kc_plan if isinstance(p, dict)}
        roof_ok = (
            ("ROOF_STEEL_PLAN" in kc_kinds and "ROOF_STEEL_DETAILS" in kc_kinds)
            if prof["is_steel_roof"]
            else ("ROOF_FLAT_RC" in kc_kinds)
        )
        if not roof_ok:
            c = {
                "id": "kt_kc_roof_sync",
                "disciplines": ["KT", "KC"],
                "severity": "warning",
                "ai_fixable": True,
                "message": "Hệ kết cấu mái trên KC chưa khớp loại mái thực tế của công trình trên KT.",
            }
            conflicts.append(c)
            ai_fixable.append(c)
            impacted_discs.update(["KT", "KC"])
        if kt_plan:
            kt_kinds = {str(p.get("kind") or "") for p in kt_plan if isinstance(p, dict)}
            if ("STAIR_PLAN" in kt_kinds) != ("STAIR_PLAN" in kc_kinds):
                c = {
                    "id": "kt_kc_stair_sync",
                    "disciplines": ["KT", "KC"],
                    "severity": "critical",
                    "ai_fixable": True,
                    "message": "Bộ KT và KC không đồng nhất về sự hiện diện của hạng mục Cầu thang.",
                }
                conflicts.append(c)
                ai_fixable.append(c)
                impacted_discs.update(["KT", "KC"])

    # 2. KC <-> MEP engineering caches & clash sync
    disk_spec = _read_json(os.path.join(rdir, "design_spec.json"), {}) or {}
    cache_src = spec if substrate is not None else (disk_spec if disk_spec else spec)
    req_caches = ["structural_detailing", "prelim_rebar_bbs", "elec_calc_report", "plumbing_hydraulic_report"]
    if prof["has_hvac"]:
        req_caches.append("hvac_system")
    missing_caches: list[str] = [k for k in req_caches if not cache_src.get(k)]
    if missing_caches:
        c = {
            "id": "missing_engineering_caches",
            "disciplines": ["KC", "MEP"],
            "severity": "warning",
            "ai_fixable": True,
            "missing_keys": missing_caches,
            "message": f"Thiếu cache tính toán kỹ thuật trong design_spec.json: {', '.join(missing_caches)}.",
        }
        conflicts.append(c)
        ai_fixable.append(c)
        if any(x in missing_caches for x in ("structural_detailing", "prelim_rebar_bbs")):
            impacted_discs.add("KC")
        if any(x in missing_caches for x in ("hvac_system", "elec_calc_report", "plumbing_hydraulic_report")):
            impacted_discs.add("MEP")

    hard_clashes = [x for x in (chk.get("issues") or []) if isinstance(x, dict) and str(x.get("severity") or "").lower() in ("error", "critical")]
    if hard_clashes:
        c = {
            "id": "bim_check_clashes",
            "disciplines": ["KT", "KC", "MEP"],
            "severity": "warning",
            "ai_fixable": True,
            "message": f"check_report.json ghi nhận {len(hard_clashes)} xung đột/cảnh báo hình học cần rà soát lại trên bản vẽ.",
        }
        conflicts.append(c)
        ai_fixable.append(c)
        impacted_discs.update(["KT", "KC", "MEP"])

    # 3. KT <-> MEP room/WC parity
    mep_plan = ((agent_results or {}).get("MEP") or {}).get("sheet_plan") or []
    if checklist["wc_cluster_count"] > 0 and mep_plan:
        mep_kinds = {str(p.get("kind") or "") for p in mep_plan if isinstance(p, dict)}
        if "P_WC_DETAIL" not in mep_kinds:
            c = {
                "id": "kt_mep_wc_detail_missing",
                "disciplines": ["KT", "MEP"],
                "severity": "critical",
                "ai_fixable": True,
                "message": "Công trình có cụm WC trong KT nhưng MEP thiếu bản vẽ chi tiết P-WC.",
            }
            conflicts.append(c)
            ai_fixable.append(c)
            impacted_discs.add("MEP")

    # 4. Spec <-> QTO/EST freshness & BBS parity
    m2 = est.get("mode_2_detailed_boq_summary") or {}
    boq_lines = est.get("boq_lines") or []
    if not qto or not est or not boq_lines:
        c = {
            "id": "qto_est_missing",
            "disciplines": ["DT"],
            "severity": "critical",
            "ai_fixable": True,
            "message": "Thiếu dữ liệu qto.json hoặc estimate.json để lập dự toán DT.",
        }
        conflicts.append(c)
        ai_fixable.append(c)
        impacted_discs.add("DT")
    else:
        spec_rebar_app = bool((spec.get("approved_rebar_schedule") or {}).get("approved"))
        est_rebar_app = bool(((m2.get("kpi") or {}).get("rebar_approved")))
        if spec_rebar_app != est_rebar_app:
            c = {
                "id": "rebar_approval_qto_est_stale",
                "disciplines": ["KC", "DT"],
                "severity": "critical",
                "ai_fixable": True,
                "message": (
                    f"estimate.json chưa đồng bộ trạng thái duyệt thép với design_spec.json "
                    f"(spec={spec_rebar_app}, est={est_rebar_app})."
                ),
            }
            conflicts.append(c)
            ai_fixable.append(c)
            impacted_discs.update(["KC", "DT"])

    # 5. Engineer Sign-Off Holds (Null != 0 — strictly non-AI-fixable)
    for mi in (m2.get("missing_or_unapproved_items") or []):
        if not isinstance(mi, dict):
            continue
        engineer_holds.append({
            "code": str(mi.get("work_code") or ""),
            "description": str(mi.get("description") or ""),
            "reason": "Chờ Kỹ sư Kết cấu / Địa chất ký duyệt (Null != 0)",
            "ai_fixable": False,
        })

    ordered_imp = [d for d in ("KT", "KC", "MEP", "DT") if d in impacted_discs]
    report = {
        "ok": len(ai_fixable) == 0,
        "schema": "ai_architect.dossier_arbitration.v1",
        "audited_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "conflicts": conflicts,
        "ai_fixable_conflicts": ai_fixable,
        "engineer_signoff_holds": engineer_holds,
        "impacted_disciplines": ordered_imp,
        "summary_vi": (
            f"Trọng tài liên bộ môn: {len(ai_fixable)} xung đột AI tự đồng bộ được, "
            f"{len(engineer_holds)} cổng chờ Kỹ sư ký duyệt (Null != 0)."
        ),
    }
    if write_report:
        out_p = os.path.join(sdir, "dossier_arbitration_report.json")
        with open(out_p, "w", encoding="utf-8") as af:
            json.dump(report, af, ensure_ascii=False, indent=2)
        report["report_path"] = out_p
    return report


def apply_safe_arbitration_sync(
    project_dir: str,
    rev: str = "rev1",
    arbitration_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministically resync AI-fixable caches and QTO/Estimate without bypassing `Null != 0`."""
    from .. import cost_vn, elec_router, engine as E, hvac_router, mep_router, qto_engine, rebar_bbs, struct_detailing
    from .arch_sheets import hydrate_arch_finishes

    pdir = os.path.abspath(project_dir)
    rdir = E.rev_dir(pdir, rev)
    cost_dir = os.path.join(rdir, "cost")
    os.makedirs(cost_dir, exist_ok=True)

    rep = arbitration_report or run_cross_discipline_arbitration(pdir, rev, write_report=False)
    fix_ids = {str(c.get("id") or "") for c in (rep.get("ai_fixable_conflicts") or [])}
    actions: list[str] = []
    impacted: set[str] = set()

    spec, spath = E.load_spec(pdir, rev)
    prof_sync = derive_project_dossier_profile(spec)
    req_sync_caches = ["structural_detailing", "prelim_rebar_bbs", "elec_calc_report", "plumbing_hydraulic_report"]
    if prof_sync["has_hvac"]:
        req_sync_caches.append("hvac_system")
    spec_changed = False

    if "missing_engineering_caches" in fix_ids or any(not spec.get(k) for k in req_sync_caches):
        spec = hydrate_arch_finishes(spec)
        if not spec.get("structural_detailing"):
            struct_detailing.compute_structural_detailing(spec)
            impacted.add("KC")
        if not spec.get("prelim_rebar_bbs"):
            spec["prelim_rebar_bbs"] = rebar_bbs.compute_prelim_rebar_bbs(spec)
            impacted.add("KC")
        if prof_sync["has_hvac"] and not spec.get("hvac_system"):
            spec = hvac_router.route_building_hvac(spec)
            impacted.add("MEP")
        if not spec.get("elec_calc_report"):
            spec["elec_calc_report"] = elec_router.build_elec_calc_report(spec)
            impacted.add("MEP")
        if not spec.get("plumbing_hydraulic_report"):
            spec["plumbing_hydraulic_report"] = mep_router.build_plumbing_hydraulic_report(spec)
            impacted.add("MEP")
        with open(spath, "w", encoding="utf-8") as sf:
            json.dump(spec, sf, ensure_ascii=False, indent=2)
        spec_changed = True
        actions.append("Đã hydrate đầy đủ cache kết cấu sơ bộ & MEP vào design_spec.json.")

    if spec_changed or "qto_est_missing" in fix_ids or "rebar_approval_qto_est_stale" in fix_ids:
        pb_path = E.project_pricebook(pdir)
        qto = qto_engine.compute_project_qto(spec, pricebook_path=pb_path)
        est = cost_vn.estimate_project_cost(spec, qto, pricebook_path=pb_path)
        with open(os.path.join(cost_dir, "qto.json"), "w", encoding="utf-8") as qf:
            json.dump(qto, qf, ensure_ascii=False, indent=2)
        with open(os.path.join(cost_dir, "estimate.json"), "w", encoding="utf-8") as ef:
            json.dump(est, ef, ensure_ascii=False, indent=2)
        impacted.add("DT")
        actions.append("Đã tính lại qto.json và estimate.json theo đúng trạng thái hiện hành của design_spec.json (giữ nguyên Null != 0).")

    updated_rep = run_cross_discipline_arbitration(pdir, rev, write_report=True)
    return {
        "applied": bool(actions),
        "actions": actions,
        "impacted_disciplines": [d for d in ("KT", "KC", "MEP", "DT") if d in impacted or d in updated_rep.get("impacted_disciplines", [])],
        "arbitration": updated_rep,
    }


__all__ = ["apply_safe_arbitration_sync", "run_cross_discipline_arbitration"]
