"""RPC handlers for approvals, packaging, revisions, element locks, chat edit, history, and tx gate."""
from __future__ import annotations

import os
from typing import Any, Callable

ProgressFn = Callable[[str, int | float, str], None]


def _record_approval(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import engine as E, flow_pro as FP

    pd, rev = args["project_dir"], args.get("rev") or "rev1"
    role = str(args.get("role") or "architect")
    approver = str(args.get("approverName") or "").strip()
    lic = str(args.get("licenseId") or "").strip()
    note = str(args.get("note") or "").strip()
    ap = E.record_role_approval(pd, rev, role, approver, license_id=lic, note=note)
    FP.step_decisions(pd, rev, {}, lambda _m: None)
    return {"ok": True, "rev": rev, "approvals": ap}


def _package_zip(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import aa_steps

    pd, rev = args["project_dir"], args.get("rev") or "rev1"
    res = aa_steps.STEP_FUNCS["aa_10_handover"](pd, rev, {}, lambda _m: None)
    return {"ok": True, "rev": rev, **res}


def _list_revisions(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ...pipelines import registry as PR
    from .. import dashboard as D, engine as E

    pd = args["project_dir"]
    revs = E.latest_and_next_rev(pd)
    prof = PR.for_project(pd)
    vers = prof.versions(pd)
    items = []
    for rv in reversed(vers):
        rdir = E.rev_dir(pd, rv)
        areas = D._read_json(os.path.join(rdir, "cost", "areas.json"), {}) or {}
        est = D._read_json(os.path.join(rdir, "cost", "estimate.json"), {}) or {}
        m2 = (est.get("mode_2_detailed_boq_summary") or {}).get("known_combined_subtotal_vnd")
        spec_raw = D._read_json(os.path.join(rdir, "design_spec.json"), {}) or {}
        rev_meta = D._read_json(os.path.join(rdir, "revision_meta.json"), {}) or {}
        items.append({
            "rev": rv,
            "name": rev_meta.get("label") or spec_raw.get("revision_label") or spec_raw.get("name") or rv,
            "schemaStage": spec_raw.get("schema_stage") or "FULL_BIM",
            "gfaM2": areas.get("gross_floor_area_m2"),
            "detailedBoqVnd": m2,
            "mtime": os.path.getmtime(os.path.join(rdir, "design_spec.json")) if os.path.isfile(os.path.join(rdir, "design_spec.json")) else 0,
        })
    return {"ok": True, "latest": revs[0], "revisions": items}


def _create_revision(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import aa_house_types

    return aa_house_types.create_project_revision_snapshot(
        args["project_dir"],
        source_rev=str(args.get("sourceRev") or args.get("rev") or "rev1"),
        label=str(args.get("label") or ""),
        by=str(args.get("by") or ""),
    )


def _compare_revisions(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import dashboard as D, engine as E

    pd = args["project_dir"]
    ra, rb = str(args.get("revA") or "rev1"), str(args.get("revB") or "rev2")
    sa = D._read_json(os.path.join(E.rev_dir(pd, ra), "design_spec.json"), {}) or {}
    sb = D._read_json(os.path.join(E.rev_dir(pd, rb), "design_spec.json"), {}) or {}
    aa = D._read_json(os.path.join(E.rev_dir(pd, ra), "cost", "areas.json"), {}) or {}
    ab = D._read_json(os.path.join(E.rev_dir(pd, rb), "cost", "areas.json"), {}) or {}
    ea = D._read_json(os.path.join(E.rev_dir(pd, ra), "cost", "estimate.json"), {}) or {}
    eb = D._read_json(os.path.join(E.rev_dir(pd, rb), "cost", "estimate.json"), {}) or {}
    ba = (ea.get("mode_2_detailed_boq_summary") or {}).get("known_combined_subtotal_vnd") or 0
    bb = (eb.get("mode_2_detailed_boq_summary") or {}).get("known_combined_subtotal_vnd") or 0
    counts = {}
    for coll in ("storeys", "spaces", "walls", "openings", "fixtures", "columns", "beams", "mep_runs"):
        ca, cb = len(sa.get(coll) or []), len(sb.get(coll) or [])
        if ca != cb:
            counts[coll] = {"before": ca, "after": cb, "delta": cb - ca}
    bpa = sa.get("blueprint_3d") or {}
    bpb = sb.get("blueprint_3d") or {}
    has_pool_a = any(e.get("partId") == "water" for e in (bpa.get("elements") or []))
    has_pool_b = any(e.get("partId") == "water" for e in (bpb.get("elements") or []))
    return {
        "ok": True,
        "revA": ra,
        "revB": rb,
        "gfaDeltaM2": round(float(ab.get("gross_floor_area_m2") or 0) - float(aa.get("gross_floor_area_m2") or 0), 2),
        "boqDeltaVnd": int(bb - ba),
        "elementCountDiff": counts,
        "blueprintDiff": {
            "roofBefore": bpa.get("roofKind") or (sa.get("exterior_config") or {}).get("roof_type") or "—",
            "roofAfter": bpb.get("roofKind") or (sb.get("exterior_config") or {}).get("roof_type") or "—",
            "floorsBefore": int(bpa.get("floors") or len([s for s in (sa.get("storeys") or []) if not s.get("is_roof")]) or 1),
            "floorsAfter": int(bpb.get("floors") or len([s for s in (sb.get("storeys") or []) if not s.get("is_roof")]) or 1),
            "elementsBefore": len(bpa.get("elements") or []),
            "elementsAfter": len(bpb.get("elements") or []),
            "hasPoolBefore": has_pool_a,
            "hasPoolAfter": has_pool_b,
            "tierBefore": str(sa.get("material_tier") or "standard"),
            "tierAfter": str(sb.get("material_tier") or "standard"),
        },
    }


def _get_locks(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import flow_locks

    return {"ok": True, "locks": flow_locks.load_locks(args["project_dir"])}


def _set_lock(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import flow_locks

    return {
        "ok": True,
        "locks": flow_locks.set_lock(
            args["project_dir"],
            str(args["elementId"]),
            by=str(args.get("by") or "KTS Chủ trì"),
            note=str(args.get("reason") or args.get("note") or ""),
            unlock=not bool(args.get("locked", True)),
        ),
    }


def _chat_edit(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import aa_chat_nlp

    return aa_chat_nlp.apply_vietnamese_chat_command(
        args["project_dir"],
        args.get("rev") or "rev1",
        str(args.get("message") or ""),
        stage_id=int(args.get("stageId") or 2),
        create_revision=bool(args.get("createRevision", False)),
        target_guid=args.get("targetGuid"),
        execution_mode=str(args.get("executionMode") or "apply"),
    )


def _history_list(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import bim_history

    return bim_history.list_transactions(
        args["project_dir"],
        args.get("rev") or "rev1",
        limit=int(args.get("limit") or 50),
        include_previews=bool(args.get("includePreviews", False)),
    )


def _history_undo(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import bim_history

    return bim_history.undo_transaction(
        args["project_dir"],
        args.get("rev") or "rev1",
        rebuild_ifc=bool(args.get("rebuildIfc", True)),
    )


def _history_redo(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import bim_history

    return bim_history.redo_transaction(
        args["project_dir"],
        args.get("rev") or "rev1",
        rebuild_ifc=bool(args.get("rebuildIfc", True)),
    )


def _history_rollback(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import bim_history

    return bim_history.rollback_to_transaction(
        args["project_dir"],
        args.get("rev") or "rev1",
        target_tx_uid=str(args.get("txUid") or args.get("targetTxUid") or ""),
        rebuild_ifc=bool(args.get("rebuildIfc", True)),
    )


def _history_diff(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import bim_history

    return bim_history.diff_transactions(
        args["project_dir"],
        str(args.get("txA") or ""),
        str(args.get("txB") or ""),
    )


def _tx_preview(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import bim_tx_gate

    return bim_tx_gate.preview_chat_transaction(
        args["project_dir"],
        args.get("rev") or "rev1",
        str(args.get("prompt") or args.get("message") or ""),
        stage_id=int(args.get("stageId") or 2),
        target_guid=args.get("targetGuid"),
        actor=str(args.get("actor") or "ai_chat"),
        source=str(args.get("source") or "chat"),
    )


def _tx_apply(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import bim_tx_gate

    return bim_tx_gate.apply_staged_transaction(
        args["project_dir"],
        args.get("rev") or "rev1",
        str(args.get("txUid") or args.get("previewId") or ""),
        rebuild_ifc=bool(args.get("rebuildIfc", True)),
        rebuild_drawings=bool(args.get("rebuildDrawings", True)),
    )


def _tx_cancel(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import bim_history

    return bim_history.cancel_preview(
        args["project_dir"],
        str(args.get("txUid") or args.get("previewId") or ""),
    )


HANDLERS = {
    "record_approval": _record_approval,
    "package_zip": _package_zip,
    "list_revisions": _list_revisions,
    "create_revision": _create_revision,
    "compare_revisions": _compare_revisions,
    "get_locks": _get_locks,
    "set_lock": _set_lock,
    "chat_edit": _chat_edit,
    "history_list": _history_list,
    "history_undo": _history_undo,
    "history_redo": _history_redo,
    "history_rollback": _history_rollback,
    "history_diff": _history_diff,
    "tx_preview": _tx_preview,
    "tx_apply": _tx_apply,
    "tx_cancel": _tx_cancel,
}
