"""RPC handlers for TCVN structure, MEP routing/clashes, BOQ optimization, and pricebooks."""
from __future__ import annotations

import json
import os
from typing import Any, Callable

ProgressFn = Callable[[str, int | float, str], None]


def _structure_sync(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import aa_steps, engine as E

    pd, rev = args["project_dir"], args.get("rev") or "rev1"
    spec, spath = E.load_spec(pd, rev)
    ov = spec.setdefault("engineering_overrides", {}).setdefault("structure", {})
    if args.get("foundationType"):
        ov["foundation_type"] = str(args["foundationType"])
    if args.get("concreteGrade"):
        ov["concrete_grade"] = str(args["concreteGrade"])
    if args.get("steelGrade"):
        ov["steel_grade"] = str(args["steelGrade"])
    with open(spath, "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)
    return aa_steps.STEP_FUNCS["aa_07_structure_sync"](pd, rev, {}, lambda _m: None)


def _clash_check(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import mep_clash_fix

    return mep_clash_fix.check_mep_clashes(
        args["project_dir"],
        args.get("rev") or "rev1",
        force_detect=bool(args.get("force", True)),
    )


def _clash_resolve(args: dict[str, Any], emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import mep_clash_fix

    return mep_clash_fix.resolve_mep_clashes(
        args["project_dir"],
        args.get("rev") or "rev1",
        clash_ids=args.get("clashIds"),
        progress_cb=emit_progress,
    )


def _boq_optimize(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import chat_edit, engine as E
    from ..cost_vn import estimate_project_cost, export_cost_deliverables
    from ..flow_io import _write_json
    from ..material_tiers import apply_material_tier
    from ..qto_engine import compute_project_qto

    pd, rev = args["project_dir"], args.get("rev") or "rev1"
    spec, spath = E.load_spec(pd, rev)
    ui_tier = str(args.get("tierId") or "saving").lower()
    be_tier = {"saving": "economy", "economy": "economy", "standard": "standard", "premium": "premium"}.get(ui_tier, "economy")
    updated = apply_material_tier(spec, be_tier)
    with chat_edit.project_lock(pd, "tối ưu BOQ"):
        _write_json(spath, updated)
    pb_path = E.project_pricebook(pd)
    qto = compute_project_qto(updated, pricebook_path=pb_path)
    est = estimate_project_cost(updated, qto, pricebook_path=pb_path)
    rdir = os.path.dirname(os.path.abspath(spath))
    export_cost_deliverables(qto, est, os.path.join(rdir, "cost"))
    return {
        "ok": True,
        "rev": rev,
        "tierId": ui_tier,
        "backendTier": be_tier,
        "tiersComparison": est.get("material_tiers_comparison") or [],
        "summary": est.get("mode_2_detailed_boq_summary") or {},
    }


def _mep_design_plumbing(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

    return mcp_tools.call_tool("bim_design_mep_plumbing_network", {
        "project_dir": args["project_dir"],
        "rev": str(args.get("rev") or "rev1"),
        "tol_mm": float(args.get("tol_mm") or 30.0),
        "rebuild_ifc": bool(args.get("rebuild_ifc", True)),
    })


def _mep_verify_continuity(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

    return mcp_tools.call_tool("bim_verify_mep_continuity_and_hydraulics", {
        "project_dir": args["project_dir"],
        "rev": str(args.get("rev") or "rev1"),
        "tol_mm": float(args.get("tol_mm") or 30.0),
    })


def _mep_design_electrical_elv(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

    return mcp_tools.call_tool("bim_design_mep_electrical_elv", {
        "project_dir": args["project_dir"],
        "rev": str(args.get("rev") or "rev1"),
        "rebuild_ifc": bool(args.get("rebuild_ifc", True)),
    })


def _apply_project_pricebook(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import pricebook_manager

    pdir = os.path.abspath(str(args.get("project_dir") or ""))
    if not pdir or not os.path.isdir(pdir):
        raise ValueError("Invalid project_dir for apply_project_pricebook")
    return pricebook_manager.apply_project_pricebook(
        pdir,
        str(args.get("rev") or "rev1"),
        preset_id=args.get("preset_id"),
        source_id=args.get("source_id"),
        effective_from=args.get("effective_from"),
        effective_to=args.get("effective_to"),
        vat_included=bool(args.get("vat_included", False)),
        status=args.get("status"),
        regional_multiplier=(float(args["regional_multiplier"]) if args.get("regional_multiplier") is not None else None),
        csv_text=args.get("csv_text"),
        custom_rates=args.get("custom_rates"),
    )


def _get_pricebook_template(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import pricebook_manager

    pdir = os.path.abspath(str(args.get("project_dir") or ""))
    if not pdir or not os.path.isdir(pdir):
        raise ValueError("Invalid project_dir for get_pricebook_template")
    rev_name = str(args.get("rev") or "rev1")
    return {
        "ok": True,
        "presets": pricebook_manager.list_pricebook_presets(),
        "csv_text": pricebook_manager.export_pricebook_csv_template(pdir, rev_name),
    }


def _export_structural_handoff(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

    return mcp_tools.call_tool("bim_export_structural_handoff", {
        "project_dir": args["project_dir"],
        "rev": str(args.get("rev") or "rev1"),
    })


def _apply_engineer_rebar_approval(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

    return mcp_tools.call_tool("bim_apply_engineer_rebar_approval", {
        "project_dir": args["project_dir"],
        "rev": str(args.get("rev") or "rev1"),
        "approver_name": str(args.get("approverName") or args.get("approver_name") or ""),
        "approval_id": str(args.get("approvalId") or args.get("approval_id") or ""),
        "approved_date": str(args.get("approvedDate") or args.get("approved_date") or ""),
        "bars": args.get("bars"),
        "bars_json": args.get("barsJson") or args.get("bars_json"),
        "confirm_draft_bars": bool(args.get("confirmDraftBars", args.get("confirm_draft_bars", False))),
    })


HANDLERS = {
    "structure_sync": _structure_sync,
    "export_structural_handoff": _export_structural_handoff,
    "apply_engineer_rebar_approval": _apply_engineer_rebar_approval,
    "clash_check": _clash_check,
    "clash_resolve": _clash_resolve,
    "boq_optimize": _boq_optimize,
    "mep_design_plumbing": _mep_design_plumbing,
    "mep_verify_continuity": _mep_verify_continuity,
    "mep_design_electrical_elv": _mep_design_electrical_elv,
    "apply_project_pricebook": _apply_project_pricebook,
    "get_pricebook_template": _get_pricebook_template,
}
