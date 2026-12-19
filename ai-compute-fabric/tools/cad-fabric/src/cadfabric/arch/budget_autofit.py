"""Stage 03 Quick m² Budget Simulation & Target-Budget Auto-Fit (`cost_vn.py` Mode 1 + `material_tiers.py`).

Strictly respects Guardrail #4 (`Null != 0` & `Scope Ledger`):
- Mode 1 (`quick_m2_estimate`) is NEVER added to Mode 2 (`detailed_boq`).
- Structural concrete/rebar WBS (`01_FOUNDATION_AND_REBAR_GATE`, `02_STRUCTURE`) are NEVER scaled or weakened.
"""
import copy
import json
import os

from . import aa_glb_standalone, aa_template_3d, arch_checks, chat_edit, engine as E
from .cost_vn import estimate_project_cost, export_cost_deliverables
from .flow_io import _write_json
from .material_tiers import MATERIAL_TIER_PROFILES, apply_material_tier
from .qto_engine import compute_project_qto


_UI_TIER_MAP = {
    "saving": "economy",
    "economy": "economy",
    "standard": "standard",
    "premium": "premium",
}
_BACKEND_TO_UI_TIER = {
    "economy": "saving",
    "standard": "standard",
    "premium": "premium",
}


def simulate_and_autofit_budget(
    project_dir: str,
    rev: str,
    tier_id: str = "standard",
    target_budget_m: float = 0.0,
    auto_fit: bool = False,
    apply: bool = False,
) -> dict:
    """Compute Mode 1 quick m² estimate and tier comparison; optionally auto-fit tier/setback to match targetBudgetM."""
    spec, spath = E.load_spec(project_dir, rev)
    rdir = os.path.dirname(os.path.abspath(spath))
    norm_tier = _UI_TIER_MAP.get(str(tier_id or "standard").lower(), "standard")

    working_spec = copy.deepcopy(spec)
    working_spec["material_tier"] = norm_tier
    if target_budget_m and float(target_budget_m) > 0:
        working_spec["target_budget_m"] = float(target_budget_m)
    if apply and not (auto_fit and target_budget_m and float(target_budget_m) > 0):
        working_spec = apply_material_tier(working_spec, norm_tier)

    pb_path = E.project_pricebook(project_dir)
    qto = compute_project_qto(working_spec, pricebook_path=pb_path)
    est = estimate_project_cost(working_spec, qto, pricebook_path=pb_path)
    m1 = est["mode_1_quick_contract_m2_reference"]
    m2 = est["mode_2_detailed_boq_summary"]
    tiers_cmp = est.get("material_tiers_comparison") or []

    tier_prof = MATERIAL_TIER_PROFILES[norm_tier]
    # Mode 1 tier-adjusted quick estimate (strictly Mode 1 only; structural shell ~45% kept unscaled!)
    base_m1_vnd = int(m1["quick_reference_total_vnd"])
    finish_share = 0.55
    shell_share = 0.45
    tier_m1_factor = shell_share + finish_share * float(tier_prof["finish_rate_multiplier"])
    tier_m1_vnd = int(round(base_m1_vnd * tier_m1_factor))
    quick_m = round(tier_m1_vnd / 1e6, 2)
    boq_m = round(int(m2["known_combined_subtotal_vnd"]) / 1e6, 2)

    suggestion = None
    if auto_fit and target_budget_m and float(target_budget_m) > 0:
        tgt_vnd = float(target_budget_m) * 1e6
        candidates = []
        cur_rear = int((spec.get("site") or {}).get("rear_setback_mm") or 1500)
        depth_mm = int((spec.get("site") or {}).get("depth_mm") or 18000)
        max_rear = max(cur_rear, min(4000, depth_mm - 10500))
        rear_options = sorted({cur_rear, min(max_rear, cur_rear + 1000), max(1000, cur_rear - 500)})

        for t_key in ("economy", "standard", "premium"):
            t_prof = MATERIAL_TIER_PROFILES[t_key]
            for rear_sb in rear_options:
                cand_spec = copy.deepcopy(spec)
                cand_spec["material_tier"] = t_key
                cand_spec.setdefault("site", {})["rear_setback_mm"] = int(rear_sb)
                # Scale building envelope & room Y-coordinates proportionally if rear setback changed
                if rear_sb != cur_rear and depth_mm > 9000:
                    old_build_d = max(6000, depth_mm - cur_rear)
                    new_build_d = max(6000, depth_mm - rear_sb)
                    scale_y = new_build_d / old_build_d
                    front_y = float((cand_spec.get("site") or {}).get("front_setback_mm") or 0.0)
                    def _scale_y(yv: float) -> int:
                        return int(round(front_y + (float(yv) - front_y) * scale_y)) if float(yv) > front_y else int(round(yv))
                    for sl in cand_spec.get("slabs") or []:
                        if sl.get("rect_mm") and len(sl["rect_mm"]) >= 4:
                            sl["rect_mm"][1] = _scale_y(sl["rect_mm"][1])
                            sl["rect_mm"][3] = int(round(sl["rect_mm"][3] * scale_y))
                    for sp in cand_spec.get("spaces") or []:
                        if sp.get("rect_mm") and len(sp["rect_mm"]) >= 4:
                            sp["rect_mm"][1] = _scale_y(sp["rect_mm"][1])
                            sp["rect_mm"][3] = int(round(sp["rect_mm"][3] * scale_y))
                    for w in cand_spec.get("walls") or []:
                        if len(w.get("start_mm") or []) >= 2:
                            w["start_mm"][1] = _scale_y(w["start_mm"][1])
                        if len(w.get("end_mm") or []) >= 2:
                            w["end_mm"][1] = _scale_y(w["end_mm"][1])
                    for col in cand_spec.get("columns") or []:
                        if len(col.get("xy_mm") or []) >= 2:
                            col["xy_mm"][1] = _scale_y(col["xy_mm"][1])
                    for bm in cand_spec.get("beams") or []:
                        if len(bm.get("start_mm") or []) >= 2:
                            bm["start_mm"][1] = _scale_y(bm["start_mm"][1])
                        if len(bm.get("end_mm") or []) >= 2:
                            bm["end_mm"][1] = _scale_y(bm["end_mm"][1])
                    for st in cand_spec.get("stairs") or []:
                        if st.get("rect_mm") and len(st["rect_mm"]) >= 4:
                            st["rect_mm"][1] = _scale_y(st["rect_mm"][1])
                            st["rect_mm"][3] = int(round(st["rect_mm"][3] * scale_y))
                    for sh in cand_spec.get("mep_shafts") or []:
                        if sh.get("rect_mm") and len(sh["rect_mm"]) >= 4:
                            sh["rect_mm"][1] = _scale_y(sh["rect_mm"][1])
                    cand_spec = E.propagate_spec(cand_spec)
                c_qto = compute_project_qto(cand_spec, pricebook_path=pb_path)
                c_est = estimate_project_cost(cand_spec, c_qto, pricebook_path=pb_path)
                c_m1_base = int(c_est["mode_1_quick_contract_m2_reference"]["quick_reference_total_vnd"])
                c_m1_adj = int(round(c_m1_base * (shell_share + finish_share * float(t_prof["finish_rate_multiplier"]))))
                c_m2 = int(c_est["mode_2_detailed_boq_summary"]["known_combined_subtotal_vnd"])
                err = abs(c_m1_adj - tgt_vnd)
                candidates.append((err, t_key, rear_sb, c_m1_adj, c_m2, cand_spec, c_qto, c_est))

        candidates.sort(key=lambda x: x[0])
        _, best_tier, best_rear, best_m1_vnd, best_m2_vnd, best_spec, best_qto, best_est = candidates[0]
        suggestion = {
            "tierId": _BACKEND_TO_UI_TIER[best_tier],
            "backendTier": best_tier,
            "rearSetbackMm": best_rear,
            "quickReferenceM": round(best_m1_vnd / 1e6, 2),
            "detailedBoqM": round(best_m2_vnd / 1e6, 2),
            "note": (
                f"Đề xuất gói {MATERIAL_TIER_PROFILES[best_tier]['label']} "
                + (f"và khoảng lùi sau {best_rear / 1000:.1f}m " if best_rear != cur_rear else "")
                + f"đưa khái toán về {round(best_m1_vnd / 1e6)} triệu đ (gần mục tiêu {round(float(target_budget_m))} triệu đ)."
            ),
        }
        if apply:
            best_spec = apply_material_tier(best_spec, best_tier)
            best_spec["target_budget_m"] = float(target_budget_m)
            best_spec.setdefault("exterior_config", {})["roof_type"] = best_spec.get("exterior_config", {}).get("roof_type") or "Mái bằng hiện đại"
            best_spec = E.propagate_spec(best_spec)
            best_spec = aa_template_3d.refresh_spec_blueprint_3d(best_spec)
            with chat_edit.project_lock(project_dir, "tối ưu ngân sách"):
                _write_json(spath, best_spec)
            working_spec = best_spec
            qto = compute_project_qto(best_spec, pricebook_path=pb_path)
            est = estimate_project_cost(best_spec, qto, pricebook_path=pb_path)
            norm_tier = best_tier
            tier_m1_vnd = best_m1_vnd
            quick_m = suggestion["quickReferenceM"]
            boq_m = round(int(est["mode_2_detailed_boq_summary"]["known_combined_subtotal_vnd"]) / 1e6, 2)
            tiers_cmp = est.get("material_tiers_comparison") or tiers_cmp
            aa_glb_standalone.export_fast_standalone_glb(
                best_spec, os.path.join(rdir, "ai_architect", "building_standalone.glb")
            )
            build_dir = os.path.join(rdir, "build")
            os.makedirs(build_dir, exist_ok=True)
            chk = arch_checks.run_all_arch_checks(best_spec)
            _write_json(os.path.join(build_dir, "check_report.json"), chk)
            _write_json(os.path.join(build_dir, "codecheck.json"), chk)
            try:
                from . import aa_blueprint_drawings
                aa_blueprint_drawings.export_blueprint_technical_drawings(project_dir, rev)
            except Exception:
                pass
    elif apply:
        with chat_edit.project_lock(project_dir, "cập nhật gói vật tư"):
            _write_json(spath, working_spec)

    cost_dir = os.path.join(rdir, "cost")
    os.makedirs(cost_dir, exist_ok=True)
    quick_doc = {
        **(est.get("mode_1_quick_contract_m2_reference") or {}),
        "tier_id": _BACKEND_TO_UI_TIER[norm_tier],
        "tier_adjusted_total_vnd": tier_m1_vnd,
        "quick_reference_m": quick_m,
        "detailed_boq_m": boq_m,
    }
    _write_json(os.path.join(cost_dir, "quick_estimate.json"), quick_doc)
    if apply:
        export_cost_deliverables(qto, est, cost_dir)

    return {
        "ok": True,
        "rev": rev,
        "tierId": _BACKEND_TO_UI_TIER[norm_tier],
        "backendTier": norm_tier,
        "contract_equivalent_m2": m1["contract_equivalent_m2"],
        "rate_vnd_per_m2": m1["rate_vnd_per_m2"],
        "quick_reference_vnd": tier_m1_vnd,
        "quick_reference_m": quick_m,
        "detailed_boq_vnd": int(m2["known_combined_subtotal_vnd"]),
        "detailed_boq_m": boq_m,
        "tiersComparison": tiers_cmp,
        "autoFitSuggestion": suggestion,
    }
