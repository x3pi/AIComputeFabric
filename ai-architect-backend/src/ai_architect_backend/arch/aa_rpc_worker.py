"""Persistent JSON-over-stdio RPC worker for the unified `ai-architect/server.ts` gateway.

Keeps Python BIM modules (`shapely`, `ifcopenshell`, `OCP`, `openpyxl`, `cadfabric`) warm in memory
so synchronous operations (`spec_mutate`, `budget_simulate`, `floorplan_sync`, `bim_params`, etc.)
respond in < 150–300ms while long-running operations emit progress lines on stdout.
"""
import json
import os
import sys
import time
import traceback
from typing import Any


def _emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _emit_progress(req_id: Any, t0: float | None, step: str, pct: int | float, msg: str) -> None:
    if req_id is None:
        return
    ev = {
        "id": req_id,
        "event": "progress",
        "step": step,
        "percent": pct,
        "message": msg,
    }
    if t0 is not None:
        ev["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
    _emit(ev)


def _handle(req: dict) -> dict:
    cmd = str(req.get("cmd") or "").strip()
    args = req.get("args") or {}
    req_id = req.get("id")
    t0 = req.get("_t0")

    if cmd == "ping":
        return {"ok": True, "pong": True, "pid": os.getpid()}

    if cmd == "create_project":
        from . import aa_intake
        return aa_intake.create_project_intake(args["projects_root"], args.get("payload") or {})

    if cmd == "ui_upsert_project":
        from . import aa_house_types
        def prog(step: str, pct: int, msg: str) -> None:
            _emit_progress(req_id, t0, step, pct, msg)
        return aa_house_types.upsert_ui_design_project(
            args["projects_root"],
            args.get("payload") or {},
            build_3d=bool(args.get("build3d", True)),
            use_ai=bool(args.get("useAi", False)),
            progress_cb=prog,
        )

    if cmd == "ui_run_stage":
        from . import aa_house_types
        return aa_house_types.run_ui_workflow_stage(
            args["project_dir"],
            args.get("rev") or "rev1",
            int(args.get("stageId") or 2),
            args.get("payload") or {},
        )

    if cmd == "spec_mutate":
        from . import chat_edit
        return chat_edit.mutate_spec_for_ai_architect(
            args["project_dir"],
            args.get("rev") or "rev1",
            args.get("operations") or [],
            create_revision=bool(args.get("createRevision", False)),
            ack_warnings=bool(args.get("ackWarnings", True)),
            rebuild_fast_glb=bool(args.get("rebuildFastGlb", True)),
            by=str(args.get("by") or ""),
        )

    if cmd == "budget_simulate":
        from . import budget_autofit
        return budget_autofit.simulate_and_autofit_budget(
            args["project_dir"],
            args.get("rev") or "rev1",
            tier_id=str(args.get("tierId") or "standard"),
            target_budget_m=float(args.get("targetBudgetM") or 0),
            auto_fit=bool(args.get("autoFit", False)),
            apply=bool(args.get("apply", args.get("autoFit", False))),
        )

    if cmd == "floorplan_sync":
        from . import floorplan_sync
        return floorplan_sync.sync_floorplan_2d_to_spec(
            args["project_dir"],
            args.get("rev") or "rev1",
            args.get("floorplan") or {},
            freeze_architecture=bool(args.get("freeze", True)),
        )

    if cmd == "bim_params":
        from . import bim_params
        return bim_params.apply_bim_parametric_sliders(
            args["project_dir"],
            args.get("rev") or "rev1",
            args.get("params") or {},
            rebuild_ifc=bool(args.get("rebuildIfc", False)),
        )

    if cmd == "interior_pins":
        from . import interior_pins
        return interior_pins.update_scene_manifest_pins(
            args["project_dir"],
            args.get("rev") or "rev1",
        )

    if cmd == "interior_action":
        from . import interior_pins
        return interior_pins.apply_interior_fixture_action(
            args["project_dir"],
            args.get("rev") or "rev1",
            fixture_id=str(args["fixtureId"]),
            action=str(args.get("action") or "move"),
            view_id=str(args.get("viewId") or "cf-int-f1"),
            dx_mm=float(args.get("dxMm") or 0),
            dy_mm=float(args.get("dyMm") or 0),
            rot_delta=int(args.get("rotDelta") or 15),
            new_sku=args.get("newSku"),
            finish_hex=args.get("finishHex"),
            pos_norm=tuple(args["posNorm"]) if args.get("posNorm") else None,
        )

    if cmd == "interior_rerender_shot":
        from . import interior_pins
        def prog(step, pct, msg):
            _emit_progress(req_id, t0, step, pct, msg)
        return interior_pins.run_single_interior_shot(
            args["project_dir"],
            args.get("rev") or "rev1",
            shot_prefix=str(args.get("shotPrefix") or "05_"),
            samples=int(args.get("samples") or 48),
            progress_cb=prog,
        )

    if cmd == "render_blueprint_archviz":
        from . import aa_blender_viz
        def prog_viz(step, pct, msg):
            _emit_progress(req_id, t0, step, pct, msg)
        shots_arg = args.get("shots")
        shots_tuple = tuple(shots_arg) if isinstance(shots_arg, (list, tuple)) and shots_arg else ("00_", "01_", "02_", "10_", "05_", "06_")
        return aa_blender_viz.render_blueprint_archviz(
            args["project_dir"],
            args.get("rev") or "rev1",
            samples=int(args.get("samples") or 18),
            shots=shots_tuple,
            progress_cb=prog_viz,
        )

    if cmd == "structure_sync":
        from . import aa_steps, engine as E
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

    if cmd == "clash_check":
        from . import mep_clash_fix
        return mep_clash_fix.check_mep_clashes(
            args["project_dir"],
            args.get("rev") or "rev1",
            force_detect=bool(args.get("force", True)),
        )

    if cmd == "clash_resolve":
        from . import mep_clash_fix
        def prog(step, pct, msg):
            _emit_progress(req_id, t0, step, pct, msg)
        return mep_clash_fix.resolve_mep_clashes(
            args["project_dir"],
            args.get("rev") or "rev1",
            clash_ids=args.get("clashIds"),
            progress_cb=prog,
        )

    if cmd == "boq_optimize":
        from . import chat_edit, engine as E
        from .cost_vn import estimate_project_cost, export_cost_deliverables
        from .flow_io import _write_json
        from .material_tiers import apply_material_tier
        from .qto_engine import compute_project_qto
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

    if cmd == "record_approval":
        from . import engine as E, flow_pro as FP
        pd, rev = args["project_dir"], args.get("rev") or "rev1"
        role = str(args.get("role") or "architect")
        approver = str(args.get("approverName") or "").strip()
        lic = str(args.get("licenseId") or "").strip()
        note = str(args.get("note") or "").strip()
        ap = E.record_role_approval(pd, rev, role, approver, license_id=lic, note=note)
        FP.step_decisions(pd, rev, {}, lambda _m: None)
        return {"ok": True, "rev": rev, "approvals": ap}

    if cmd == "package_zip":
        from . import aa_steps, engine as E
        pd, rev = args["project_dir"], args.get("rev") or "rev1"
        res = aa_steps.STEP_FUNCS["aa_10_handover"](pd, rev, {}, lambda _m: None)
        return {"ok": True, "rev": rev, **res}

    if cmd == "list_revisions":
        from . import dashboard as D, engine as E
        pd = args["project_dir"]
        revs = E.latest_and_next_rev(pd)
        from ..pipelines import registry as PR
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

    if cmd == "create_revision":
        from . import aa_house_types
        return aa_house_types.create_project_revision_snapshot(
            args["project_dir"],
            source_rev=str(args.get("sourceRev") or args.get("rev") or "rev1"),
            label=str(args.get("label") or ""),
            by=str(args.get("by") or ""),
        )

    if cmd == "compare_revisions":
        from . import dashboard as D, engine as E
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

    if cmd == "get_locks":
        from . import flow_locks
        return {"ok": True, "locks": flow_locks.load_locks(args["project_dir"])}

    if cmd == "set_lock":
        from . import flow_locks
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

    if cmd == "chat_edit":
        from . import aa_chat_nlp
        return aa_chat_nlp.apply_vietnamese_chat_command(
            args["project_dir"],
            args.get("rev") or "rev1",
            str(args.get("message") or ""),
            stage_id=int(args.get("stageId") or 2),
            create_revision=bool(args.get("createRevision", False)),
            target_guid=args.get("targetGuid"),
            execution_mode=str(args.get("executionMode") or "apply"),
        )

    if cmd == "history_list":
        from . import bim_history
        return bim_history.list_transactions(
            args["project_dir"],
            args.get("rev") or "rev1",
            limit=int(args.get("limit") or 50),
            include_previews=bool(args.get("includePreviews", False)),
        )

    if cmd == "history_undo":
        from . import bim_history
        return bim_history.undo_transaction(
            args["project_dir"],
            args.get("rev") or "rev1",
            rebuild_ifc=bool(args.get("rebuildIfc", True)),
        )

    if cmd == "history_redo":
        from . import bim_history
        return bim_history.redo_transaction(
            args["project_dir"],
            args.get("rev") or "rev1",
            rebuild_ifc=bool(args.get("rebuildIfc", True)),
        )

    if cmd == "history_rollback":
        from . import bim_history
        return bim_history.rollback_to_transaction(
            args["project_dir"],
            args.get("rev") or "rev1",
            target_tx_uid=str(args.get("txUid") or args.get("targetTxUid") or ""),
            rebuild_ifc=bool(args.get("rebuildIfc", True)),
        )

    if cmd == "history_diff":
        from . import bim_history
        return bim_history.diff_transactions(
            args["project_dir"],
            str(args.get("txA") or ""),
            str(args.get("txB") or ""),
        )

    if cmd == "tx_preview":
        from . import bim_tx_gate
        return bim_tx_gate.preview_chat_transaction(
            args["project_dir"],
            args.get("rev") or "rev1",
            str(args.get("prompt") or args.get("message") or ""),
            stage_id=int(args.get("stageId") or 2),
            target_guid=args.get("targetGuid"),
            actor=str(args.get("actor") or "ai_chat"),
            source=str(args.get("source") or "chat"),
        )

    if cmd == "tx_apply":
        from . import bim_tx_gate
        return bim_tx_gate.apply_staged_transaction(
            args["project_dir"],
            args.get("rev") or "rev1",
            str(args.get("txUid") or args.get("previewId") or ""),
            rebuild_ifc=bool(args.get("rebuildIfc", True)),
            rebuild_drawings=bool(args.get("rebuildDrawings", True)),
        )

    if cmd == "tx_cancel":
        from . import bim_history
        return bim_history.cancel_preview(
            args["project_dir"],
            str(args.get("txUid") or args.get("previewId") or ""),
        )

    if cmd == "bim_cad_tools_list":
        from . import bim_cad_tools
        return {"ok": True, "tools": bim_cad_tools.list_bim_cad_tools()}

    if cmd == "bim_cad_preview":
        from . import bim_cad_tools
        return bim_cad_tools.preview_bim_cad_command(
            args["project_dir"],
            args.get("rev") or "rev1",
            prompt=args.get("prompt"),
            tool_calls=args.get("toolCalls"),
            target_guid=args.get("targetGuid"),
        )

    if cmd == "bim_cad_apply":
        from . import bim_cad_tools
        return bim_cad_tools.apply_bim_cad_preview(
            args["project_dir"],
            args.get("rev") or "rev1",
            preview_id=args.get("previewId"),
            prompt=args.get("prompt"),
            tool_calls=args.get("toolCalls"),
            target_guid=args.get("targetGuid"),
            rebuild_ifc=bool(args.get("rebuildIfc", True)),
        )

    if cmd == "run_step":
        from . import dashboard as D
        return D.run_flow(
            args["project_dir"],
            args.get("rev") or "rev1",
            only=[str(args["stepId"])],
            log=lambda m: _emit_progress(req_id, t0, str(args["stepId"]), 50, m),
        )

    if cmd == "sync_all_stages":
        from . import (
            aa_blueprint_drawings,
            aa_glb_standalone,
            aa_house_types,
            aa_steps,
            aa_template_3d,
            bim_params,
            chat_edit,
            engine as E,
            interior_pins,
            mep_clash_fix,
            struct_presize,
        )
        from .cost_vn import estimate_project_cost, export_cost_deliverables
        from .flow_io import _write_json
        from .ifc_builder import compile_ifc4
        from .nl_planner import compile_building_program_to_spec
        from .qto_engine import compute_project_qto

        pd = args["project_dir"]
        rev = str(args.get("rev") or "rev1")
        ui_payload = args.get("uiPayload")

        def _prog(pct: int, msg: str) -> None:
            _emit_progress(req_id, t0, "sync_all_stages", pct, msg)

        _prog(10, "Đồng bộ design_spec.json & OpenBIM blueprint_3d...")
        spec, spath = E.load_spec(pd, rev)
        recompiled_program = False

        if isinstance(ui_payload, dict) and ui_payload:
            flat_ui = aa_house_types._flatten_payload(ui_payload)
            hid = aa_house_types.resolve_house_type_id(flat_ui)
            req_ui = ui_payload.get("requirements") if isinstance(ui_payload.get("requirements"), dict) else {}
            tpl_ui = ui_payload.get("selectedDesignTemplate") if isinstance(ui_payload.get("selectedDesignTemplate"), dict) else {}
            ext_ui = ui_payload.get("exterior") if isinstance(ui_payload.get("exterior"), dict) else {}
            project_title = str(ui_payload.get("projectTitle") or "").strip()

            inputs_dir = os.path.join(pd, "inputs")
            os.makedirs(inputs_dir, exist_ok=True)
            ui_ctx_path = os.path.join(inputs_dir, "ui_design_context.json")
            prev_ctx = {}
            if os.path.isfile(ui_ctx_path):
                try:
                    with open(ui_ctx_path, "r", encoding="utf-8") as cf:
                        prev_ctx = json.load(cf) or {}
                except Exception:
                    prev_ctx = {}
            next_ctx = {
                **prev_ctx,
                "houseTypeId": hid,
                "houseTypeLabel": (aa_house_types.HOUSE_TYPE_PROFILES.get(hid) or {}).get("label_vi") or prev_ctx.get("houseTypeLabel") or "Nhà phố",
                "uiProjectCode": str(ui_payload.get("projectCode") or prev_ctx.get("uiProjectCode") or ""),
                "projectTitle": project_title or prev_ctx.get("projectTitle") or spec.get("name") or "",
                "templateId": str(tpl_ui.get("templateId") or tpl_ui.get("id") or ext_ui.get("previewTemplateId") or prev_ctx.get("templateId") or ""),
                "previewImageUrl": str(ext_ui.get("previewImageUrl") or tpl_ui.get("imageUrl") or prev_ctx.get("previewImageUrl") or ""),
                "updatedAt": int(time.time()),
            }
            with open(ui_ctx_path, "w", encoding="utf-8") as cf:
                json.dump(next_ctx, cf, ensure_ascii=False, indent=2)

            cur_w_m = round(float((spec.get("site") or {}).get("width_mm") or 5000) / 1000.0, 2)
            cur_d_m = round(float((spec.get("site") or {}).get("depth_mm") or 18000) / 1000.0, 2)
            cur_floors = len([s for s in (spec.get("storeys") or []) if not s.get("is_roof") and str(s.get("id", "")).upper() != "ROOF"])
            new_w_m = float(req_ui.get("landWidth") or cur_w_m)
            new_d_m = float(req_ui.get("landLength") or cur_d_m)
            new_floors = int(req_ui.get("floors") or cur_floors or 3)
            cur_hid = str(spec.get("house_type_id") or prev_ctx.get("houseTypeId") or hid)

            dims_or_floors_changed = (
                abs(new_w_m - cur_w_m) > 0.05
                or abs(new_d_m - cur_d_m) > 0.05
                or new_floors != cur_floors
                or hid != cur_hid
                or bool(ui_payload.get("recompileProgram"))
            )
            if dims_or_floors_changed:
                recompiled_program = True
                prev_overrides = spec.get("engineering_overrides")
                prev_bim = spec.get("bim_params")
                prev_interior = spec.get("ui_interior")
                prev_stage = spec.get("schema_stage") or "EXTERIOR_3D"
                prev_pid = spec.get("project_id") or "AA-PROJ"
                hid, program = aa_house_types.build_program_params_for_house_type(ui_payload, hid)
                new_spec = compile_building_program_to_spec(program, project_id=prev_pid)
                new_spec["schema_stage"] = prev_stage
                new_spec["standalone_showcase"] = True
                new_spec["context"] = {"mode": "standalone"}
                new_spec["target_budget_m"] = program["target_budget_m"]
                if isinstance(prev_overrides, dict):
                    new_spec["engineering_overrides"] = prev_overrides
                if isinstance(prev_bim, dict):
                    new_spec["bim_params"] = prev_bim
                if isinstance(prev_interior, dict):
                    new_spec["ui_interior"] = prev_interior
                spec = aa_house_types.apply_template_architecture_to_spec(new_spec, flat_ui, hid)
            else:
                if project_title:
                    spec["name"] = project_title
                if req_ui.get("targetBudgetM"):
                    spec["target_budget_m"] = float(req_ui["targetBudgetM"])
                if ui_payload.get("resyncArchitecture"):
                    spec = aa_house_types.apply_template_architecture_to_spec(spec, flat_ui, hid)

            st_ui = ui_payload.get("structure")
            if isinstance(st_ui, dict):
                ov_st = spec.setdefault("engineering_overrides", {}).setdefault("structure", {})
                if st_ui.get("foundationType"):
                    ov_st["foundation_type"] = str(st_ui["foundationType"])
                if st_ui.get("concreteGrade"):
                    ov_st["concrete_grade"] = str(st_ui["concreteGrade"])
                if st_ui.get("steelGrade"):
                    ov_st["steel_grade"] = str(st_ui["steelGrade"])

            intr_ui = ui_payload.get("interior")
            if isinstance(intr_ui, dict):
                spec["ui_interior"] = intr_ui

        spec = E.propagate_spec(spec)
        if recompiled_program and isinstance(spec.get("bim_params"), dict) and spec["bim_params"]:
            # Preserve parametric heights/wall thicknesses across program recompile without overwriting overrides
            with chat_edit.project_lock(pd, "đồng bộ BIM"):
                _write_json(spath, spec)
            bim_params.apply_bim_parametric_sliders(pd, rev, spec["bim_params"], rebuild_ifc=False)
            spec, spath = E.load_spec(pd, rev)
        spec = struct_presize.presize_structure(spec)
        spec = aa_template_3d.refresh_spec_blueprint_3d(spec)
        spec.pop("mep_coordination", None)
        with chat_edit.project_lock(pd, "đồng bộ thiết kế"):
            _write_json(spath, spec)

        _prog(32, "Kiểm tra & cân chỉnh kết cấu cột · dầm · móng TCVN...")
        a8 = struct_presize.verify_structural_presize(spec)
        rdir = os.path.dirname(os.path.abspath(spath))
        chk_path = os.path.join(rdir, "build", "structure_check.json")
        os.makedirs(os.path.dirname(chk_path), exist_ok=True)
        struct_res = {
            "gate": a8.get("gate"),
            "ok": a8.get("ok"),
            "issues": a8.get("issues") or [],
            "summary": a8.get("summary"),
            "structural_presize": spec.get("structural_presize") or {},
            "overrides": (spec.get("engineering_overrides") or {}).get("structure") or {},
        }
        with open(chk_path, "w", encoding="utf-8") as f:
            json.dump(struct_res, f, ensure_ascii=False, indent=2)

        ifc_path = os.path.join(rdir, "build", "design.ifc")
        spec_mtime = os.path.getmtime(spath) if os.path.isfile(spath) else 0.0
        if recompiled_program or (not os.path.isfile(ifc_path)) or spec_mtime > os.path.getmtime(ifc_path):
            _prog(48, "Biên dịch lại IFC4 trước khi kiểm định xung đột...")
            compile_ifc4(spec, ifc_path)

        _prog(62, "Cập nhật pin nội thất & vị trí đồ rời...")
        pins_res = interior_pins.update_scene_manifest_pins(pd, rev)

        _prog(74, "Kiểm định xung đột MEP (Điện · Nước)...")
        mep_res = mep_clash_fix.check_mep_clashes(pd, rev, force_detect=True)

        _prog(86, "Tính toán lại QTO & BOQ chi tiết...")
        pb_path = E.project_pricebook(pd)
        qto = compute_project_qto(spec, pricebook_path=pb_path)
        est = estimate_project_cost(spec, qto, pricebook_path=pb_path)
        export_cost_deliverables(qto, est, os.path.join(rdir, "cost"))
        m2 = est.get("mode_2_detailed_boq_summary") or {}
        boq_res = {"detailed_boq_vnd": m2.get("known_combined_subtotal_vnd"), "status": est.get("estimate_status")}

        _prog(93, "Xuất mô hình 3D standalone & bản vẽ kỹ thuật PDF / DXF / SVG...")
        aa_steps._step_02_exterior_concept(pd, rev, {}, lambda _m: None)
        try:
            aa_blueprint_drawings.export_blueprint_technical_drawings(pd, rev)
        except Exception:
            pass

        _prog(100, "Đã đồng bộ toàn bộ các giai đoạn kỹ thuật.")
        return {
            "ok": True,
            "rev": rev,
            "recompiledProgram": recompiled_program,
            "synced": ["exterior", "structure", "interior", "mep", "boq", "drawings"],
            "structure": {"ok": struct_res.get("ok"), "summary": struct_res.get("summary")},
            "interior": {"pinCount": pins_res.get("pin_count", 0)},
            "mep": {
                "hardCount": mep_res.get("hard_count", 0),
                "softCount": mep_res.get("soft_count", 0),
                "resolvedCount": mep_res.get("resolved_count", 0),
            },
            "boq": boq_res,
        }

    if cmd == "list_bim_families":
        from . import bim_families
        return {
            "ok": True,
            "families": bim_families.list_families(
                category=args.get("category"),
                subtype=args.get("subtype"),
                max_w_mm=args.get("max_w_mm"),
                max_d_mm=args.get("max_d_mm"),
            ),
        }

    if cmd == "spatial_validate":
        from . import engine as E, spatial_solver
        spec, _ = E.load_spec(args["project_dir"], args.get("rev") or "rev1")
        return {"ok": True, **spatial_solver.validate_spatial_layout(spec, auto_repair=False)}

    if cmd == "spatial_repair":
        from .. import mcp_tools
        return mcp_tools.call_tool("bim_auto_repair_spatial_layout", {
            "project_dir": args["project_dir"],
            "rev": args.get("rev") or "rev1",
            "rebuild_ifc": bool(args.get("rebuildIfc", True)),
        })

    if cmd == "place_room_furniture":
        from .. import mcp_tools
        return mcp_tools.call_tool("bim_place_room_furniture", {
            "project_dir": args["project_dir"],
            "rev": args.get("rev") or "rev1",
            "storey_id": str(args.get("storeyId") or "F2"),
            "space_id": str(args.get("spaceId") or ""),
            "skus": args.get("skus"),
            "apply": bool(args.get("apply", True)),
            "rebuild_ifc": bool(args.get("rebuildIfc", True)),
        })

    if cmd == "audit_3d_scene":
        from .. import mcp_tools
        return mcp_tools.call_tool("bim_audit_3d_scene", {
            "project_dir": args["project_dir"],
            "rev": args.get("rev") or "rev1",
            "auto_sanitize": bool(args.get("autoSanitize", False)),
        })

    if cmd == "visual_qa_critic":
        from .. import mcp_tools
        return mcp_tools.call_tool("bim_visual_qa_critic", {
            "project_dir": args["project_dir"],
            "rev": args.get("rev") or "rev1",
            "use_vlm": bool(args.get("useVlm", False)),
        })

    if cmd == "multimodal_text_to_bim":
        from .. import mcp_tools
        return mcp_tools.call_tool("bim_text_to_project", {
            "projects_root": args.get("projects_root"),
            "prompt": str(args.get("prompt") or ""),
            "width_m": args.get("width_m"),
            "length_m": args.get("length_m"),
            "floors": args.get("floors"),
            "bedrooms": args.get("bedrooms"),
            "style_id": args.get("style_id"),
            "building_type": args.get("building_type"),
            "project_code": args.get("project_code"),
            "auto_cad_features": bool(args.get("auto_cad_features", True)),
            "build_ifc": bool(args.get("build_ifc", True)),
            "build_glb": bool(args.get("build_glb", True)),
        })

    if cmd == "multimodal_facade_image_to_bim":
        from .. import mcp_tools
        return mcp_tools.call_tool("bim_facade_image_to_project", {
            "projects_root": args.get("projects_root"),
            "image_path": str(args.get("image_path") or ""),
            "prompt": str(args.get("prompt") or ""),
            "width_m": args.get("width_m"),
            "length_m": args.get("length_m"),
            "floors": args.get("floors"),
            "bedrooms": args.get("bedrooms"),
            "project_code": args.get("project_code"),
            "use_vlm": bool(args.get("useVlm", args.get("use_vlm", False))),
            "build_ifc": bool(args.get("build_ifc", True)),
            "build_glb": bool(args.get("build_glb", True)),
        })

    if cmd == "multimodal_floorplan_image_to_bim":
        from .. import mcp_tools
        return mcp_tools.call_tool("bim_floorplan_image_to_bim", {
            "projects_root": args.get("projects_root"),
            "image_path": str(args.get("image_path") or ""),
            "site_width_m": float(args.get("site_width_m") or 5.0),
            "site_length_m": float(args.get("site_length_m") or 18.0),
            "floors": int(args.get("floors") or 1),
            "bedrooms": args.get("bedrooms"),
            "storey_id": str(args.get("storey_id") or "F1"),
            "room_hints": args.get("room_hints"),
            "project_code": args.get("project_code"),
            "use_vlm": bool(args.get("useVlm", args.get("use_vlm", False))),
            "build_ifc": bool(args.get("build_ifc", True)),
            "build_glb": bool(args.get("build_glb", True)),
        })

    if cmd == "multimodal_text_to_3d_brep":
        from .. import mcp_tools
        return mcp_tools.call_tool("bim_text_to_3d_brep", {
            "prompt": str(args.get("prompt") or ""),
            "out_glb_path": args.get("out_glb_path"),
            "out_step_path": args.get("out_step_path"),
            "tool_calls": args.get("tool_calls"),
            "storey_id": str(args.get("storey_id") or "F1"),
            "project_dir": args.get("project_dir"),
            "rev": str(args.get("rev") or "rev1"),
            "apply_to_project": bool(args.get("apply_to_project", False)),
        })

    if cmd == "multimodal_image_to_3d_asset":
        from .. import mcp_tools
        return mcp_tools.call_tool("bim_image_to_3d_asset", {
            "image_path": str(args.get("image_path") or ""),
            "out_glb_path": args.get("out_glb_path"),
            "prompt": str(args.get("prompt") or ""),
            "name": args.get("name"),
            "sku": args.get("sku"),
            "category": str(args.get("category") or "furniture_loose"),
            "subtype": str(args.get("subtype") or "cabinet"),
            "target_bbox_mm": args.get("target_bbox_mm"),
            "provider": str(args.get("provider") or "local_procedural"),
            "endpoint_url": args.get("endpoint_url"),
            "register_family": bool(args.get("register_family", False)),
            "project_dir": args.get("project_dir"),
        })

    if cmd == "multimodal_extract_facade_grammar":
        from .. import mcp_tools
        return mcp_tools.call_tool("bim_extract_facade_grammar", {
            "image_path": str(args.get("image_path") or ""),
            "floors": args.get("floors"),
            "width_m": args.get("width_m"),
            "length_m": args.get("length_m"),
            "prompt": str(args.get("prompt") or ""),
            "use_vlm": bool(args.get("useVlm", args.get("use_vlm", False))),
        })

    if cmd == "multimodal_compile_facade_grammar":
        from .. import mcp_tools
        return mcp_tools.call_tool("bim_compile_facade_grammar", {
            "project_dir": args["project_dir"],
            "rev": str(args.get("rev") or "rev1"),
            "facade_grammar": args.get("facade_grammar") or {},
            "image_path": args.get("image_path"),
            "max_iters": int(args.get("max_iters") or 1),
            "rebuild_ifc": bool(args.get("rebuild_ifc", True)),
        })

    if cmd == "multimodal_refine_3d_to_image":
        from .. import mcp_tools
        return mcp_tools.call_tool("bim_refine_3d_to_match_image", {
            "project_dir": args["project_dir"],
            "rev": str(args.get("rev") or "rev1"),
            "image_path": str(args.get("image_path") or ""),
            "max_iters": int(args.get("max_iters") or 3),
            "target_score": int(args.get("target_score") or 85),
            "use_vlm": bool(args.get("useVlm", args.get("use_vlm", False))),
            "rebuild_ifc": bool(args.get("rebuild_ifc", True)),
        })

    if cmd == "mep_design_plumbing":
        from .. import mcp_tools
        return mcp_tools.call_tool("bim_design_mep_plumbing_network", {
            "project_dir": args["project_dir"],
            "rev": str(args.get("rev") or "rev1"),
            "tol_mm": float(args.get("tol_mm") or 30.0),
            "rebuild_ifc": bool(args.get("rebuild_ifc", True)),
        })

    if cmd == "mep_verify_continuity":
        from .. import mcp_tools
        return mcp_tools.call_tool("bim_verify_mep_continuity_and_hydraulics", {
            "project_dir": args["project_dir"],
            "rev": str(args.get("rev") or "rev1"),
            "tol_mm": float(args.get("tol_mm") or 30.0),
        })

    if cmd == "mep_design_electrical_elv":
        from .. import mcp_tools
        return mcp_tools.call_tool("bim_design_mep_electrical_elv", {
            "project_dir": args["project_dir"],
            "rev": str(args.get("rev") or "rev1"),
            "rebuild_ifc": bool(args.get("rebuild_ifc", True)),
        })

    if cmd == "gauntlet_build_blueprint_4panel":
        from .. import mcp_tools
        return mcp_tools.call_tool("bim_build_cad_blueprint_4panel", {
            "project_dir": args["project_dir"],
            "rev": str(args.get("rev") or "rev1"),
        })

    if cmd == "gauntlet_run_photoreal_pass":
        from .. import mcp_tools
        return mcp_tools.call_tool("bim_run_photoreal_gauntlet_pass", {
            "project_dir": args["project_dir"],
            "rev": str(args.get("rev") or "rev1"),
            "pass_name": str(args.get("pass_name") or "round_01_refined"),
            "apply_zones": bool(args.get("apply_zones", True)),
            "samples": int(args.get("samples") or 24),
            "res_scale": float(args.get("res_scale") or 1.0),
            "cut_x_ratio": float(args.get("cut_x_ratio") or 0.0),
            "build_matrix": bool(args.get("build_matrix", False)),
            "before_pass": str(args.get("before_pass") or "round_00_base"),
            "ref_tiles_dir": args.get("ref_tiles_dir"),
        })

    if cmd == "gauntlet_run_full_pipeline":
        from . import gauntlet_backend

        def prog_gauntlet(step, pct, msg):
            _emit_progress(req_id, t0, step, pct, msg)

        return gauntlet_backend.run_full_gauntlet_backend(
            args["project_dir"],
            str(args.get("rev") or "rev1"),
            mode=str(args.get("mode") or "fast"),
            image_provider=str(args.get("image_provider") or "agy_cli"),
            agy_model=str(args.get("agy_model") or "gemini-4-hydrogen-medium"),
            samples=int(args.get("samples") or 28),
            res_scale=float(args.get("res_scale") or 1.0),
            max_rounds=(int(args["max_rounds"]) if args.get("max_rounds") is not None else None),
            force_regen_refs=bool(args.get("force_regen_refs", False)),
            progress_cb=prog_gauntlet,
            resume=bool(args.get("resume", False)),
        )

    if cmd == "sovereign_resume_info":
        from . import sovereign_agent_studio

        return sovereign_agent_studio.sovereign_resume_info(
            str(args["project_dir"]), str(args.get("rev") or "rev1")
        )

    if cmd == "sovereign_targeted_refine":
        from . import sovereign_agent_studio

        def prog_refine(ev):
            if isinstance(ev, dict):
                _emit_progress(
                    req_id,
                    t0,
                    str(ev.get("stage") or "sovereign_targeted_refine"),
                    int(ev.get("pct") or 50),
                    str(ev.get("message") or "Đang sửa mô hình 3D theo góp ý người dùng..."),
                )

        return sovereign_agent_studio.run_sovereign_targeted_refine(
            args["project_dir"],
            str(args.get("rev") or "rev1"),
            user_instruction=str(args.get("instruction") or args.get("user_instruction") or ""),
            orchestrator_model=str(args.get("agy_model") or "auto"),
            progress_cb=prog_refine,
        )

    if cmd == "audit_references":
        import base64
        import tempfile
        from . import dashboard as D, multimodal_bim_pipeline as mbp

        pdir = str(args.get("project_dir") or "").strip()
        w_m = float(args.get("landWidth") or args.get("site_width_m") or 8.0)
        l_m = float(args.get("landLength") or args.get("site_depth_m") or 8.0)
        floors_n = max(1, int(args.get("floors") or 1))
        if pdir and os.path.isdir(pdir):
            rep_path = os.path.join(pdir, "inputs", "reference_feasibility_report.json")
            sug_path = None
            for rev_cand in (str(args.get("rev") or "rev1"), "rev1"):
                cand = os.path.join(pdir, "revisions", rev_cand, "sovereign_studio", "renders", "suggested_harmonized_alternative.png")
                if os.path.isfile(cand):
                    sug_path = cand
                    break
            existing = D._read_json(rep_path, None)
            if isinstance(existing, dict) and existing.get("contradictions") is not None:
                return {
                    "ok": True,
                    "feasibilityReport": existing,
                    "suggestedAlternativePath": sug_path,
                }
            # Audit existing project inputs/*
            inputs_dir = os.path.join(pdir, "inputs")
            refs = []
            if os.path.isdir(inputs_dir):
                for fn in sorted(os.listdir(inputs_dir)):
                    if fn.lower().startswith("user_ref_") and fn.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                        role = "floorplan_cutaway" if "floorplan" in fn or "cutaway" in fn else ("interior" if "interior" in fn else "exterior")
                        refs.append({"role": role, "path": os.path.join(inputs_dir, fn)})
            if not refs:
                return {"ok": True, "feasibilityReport": {"has_conflicts": False, "contradictions": []}}
            contract = D._read_json(os.path.join(inputs_dir, "spatial_layout_contract.json"), None)
            rep = mbp.audit_reference_feasibility_and_contradictions(
                refs, w_m, l_m, floors=floors_n, contract=contract, out_path=rep_path
            )
            return {"ok": True, "feasibilityReport": rep or {"has_conflicts": False, "contradictions": []}, "suggestedAlternativePath": sug_path}

        raw_refs = args.get("reference_images") or []
        if not raw_refs:
            return {"ok": True, "feasibilityReport": {"has_conflicts": False, "contradictions": []}}
        with tempfile.TemporaryDirectory(prefix="aa_feas_audit_") as tmpd:
            decoded_refs = []
            for idx, item in enumerate(raw_refs):
                if not isinstance(item, dict):
                    continue
                role = str(item.get("role") or ("exterior" if idx == 0 else ("interior" if idx == 1 else "floorplan_cutaway"))).strip().lower()
                durl = str(item.get("dataUrl") or "").strip()
                fpath = str(item.get("path") or "").strip()
                if fpath and os.path.isfile(fpath):
                    decoded_refs.append({"role": role, "path": fpath})
                elif durl.startswith("data:image/") and "," in durl:
                    hdr, b64 = durl.split(",", 1)
                    ext = ".png" if "png" in hdr.lower() else ".jpg"
                    out_p = os.path.join(tmpd, f"ref_{idx:02d}_{role}{ext}")
                    with open(out_p, "wb") as rf:
                        rf.write(base64.b64decode(b64))
                    decoded_refs.append({"role": role, "path": out_p})
            if not decoded_refs:
                return {"ok": True, "feasibilityReport": {"has_conflicts": False, "contradictions": []}}
            rep = mbp.audit_reference_feasibility_and_contradictions(
                decoded_refs, w_m, l_m, floors=floors_n
            )
            return {"ok": True, "feasibilityReport": rep or {"has_conflicts": False, "contradictions": []}}

    if cmd == "consult_2d_concept":
        from . import consultant_2d_agent

        pdir = str(args.get("project_dir") or "").strip() or None
        if pdir and not os.path.isdir(pdir):
            pdir = None
        return consultant_2d_agent.consult_2d_concept(
            reference_images=args.get("reference_images") or args.get("referenceImages") or [],
            land_width_m=float(args.get("landWidth") or args.get("site_width_m") or 8.0),
            land_length_m=float(args.get("landLength") or args.get("site_depth_m") or 8.0),
            floors=max(1, int(args.get("floors") or 1)),
            user_prompt=str(args.get("prompt") or ""),
            chat_history=args.get("chat_history") or args.get("chatHistory") or [],
            current_contract=args.get("current_contract") or args.get("currentContract"),
            user_message=str(args.get("user_message") or args.get("userMessage") or ""),
            project_dir=pdir,
            round_idx=max(1, int(args.get("round_idx") or args.get("roundIdx") or 1)),
            generate_visual_2d=bool(args.get("generate_visual_2d")),
            timeout_s=int(args.get("timeout_s") or 150),
        )

    if cmd == "save_feasibility_decision":
        import base64
        import datetime
        pdir = os.path.abspath(str(args.get("project_dir") or ""))
        if not pdir or not os.path.isdir(pdir):
            raise ValueError("Invalid project_dir for save_feasibility_decision")
        mode = str(args.get("mode") or "approve_harmonized").strip()
        if mode not in ("approve_harmonized", "keep_original", "custom_revision"):
            mode = "approve_harmonized"
        notes = str(args.get("user_notes") or args.get("userNotes") or "").strip()[:2000]
        decision = {
            "approved": True,
            "mode": mode,
            "userNotes": notes,
            "decidedAt": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        in_dir = os.path.join(pdir, "inputs")
        os.makedirs(in_dir, exist_ok=True)
        dpath = os.path.join(in_dir, "feasibility_decision.json")
        with open(dpath, "w", encoding="utf-8") as df:
            json.dump(decision, df, ensure_ascii=False, indent=2)

        approved_sc = args.get("approved_spatial_contract") or args.get("approvedSpatialContract")
        if isinstance(approved_sc, dict) and approved_sc.get("rooms"):
            sc_out = dict(approved_sc)
            sc_out["reconciled"] = True
            with open(os.path.join(in_dir, "spatial_layout_contract.json"), "w", encoding="utf-8") as scf:
                json.dump(sc_out, scf, ensure_ascii=False, indent=2)

        plan2d_url = str(args.get("plan2d_data_url") or args.get("plan2dDataUrl") or "").strip()
        if plan2d_url.startswith("data:image/") and "," in plan2d_url:
            try:
                _, b64 = plan2d_url.split(",", 1)
                with open(os.path.join(in_dir, "concept_2d_plan_approved.png"), "wb") as pf:
                    pf.write(base64.b64decode(b64))
            except Exception:
                pass

        rev_name = str(args.get("rev") or "rev1").strip()
        spec_existing = os.path.join(pdir, "revisions", rev_name, "design_spec.json")
        if isinstance(approved_sc, dict) and approved_sc.get("rooms") and os.path.isfile(spec_existing):
            try:
                from . import multimodal_bim_pipeline as mbp
                mbp.sync_contract_to_openbim_spec(pdir, rev_name, rebuild_bim=False)
            except Exception:
                pass
        bpath = os.path.join(pdir, "revisions", rev_name, "sovereign_studio", "brief.json")
        if os.path.isfile(bpath):
            try:
                with open(bpath, encoding="utf-8") as bf:
                    brief_doc = json.load(bf)
                if isinstance(brief_doc, dict):
                    brief_doc["feasibility_decision"] = decision
                    if isinstance(approved_sc, dict) and approved_sc.get("rooms"):
                        brief_doc["spatial_layout_contract"] = approved_sc
                    with open(bpath, "w", encoding="utf-8") as bf:
                        json.dump(brief_doc, bf, ensure_ascii=False, indent=2)
            except Exception:
                pass
        return {"ok": True, "decision": decision, "path": dpath}

    if cmd == "audit_construction_readiness":
        from . import construction_signoff_auditor
        pdir = os.path.abspath(str(args.get("project_dir") or ""))
        if not pdir or not os.path.isdir(pdir):
            raise ValueError("Invalid project_dir for audit_construction_readiness")
        return construction_signoff_auditor.run_construction_readiness_audit(
            pdir,
            str(args.get("rev") or "rev1"),
            write_reports=bool(args.get("write_reports", True)),
        )

    if cmd == "autofix_handover_blockers":
        from . import construction_signoff_auditor
        pdir = os.path.abspath(str(args.get("project_dir") or ""))
        if not pdir or not os.path.isdir(pdir):
            raise ValueError("Invalid project_dir for autofix_handover_blockers")
        return construction_signoff_auditor.autofix_handover_blockers(
            pdir,
            str(args.get("rev") or "rev1"),
            rebuild_zip=bool(args.get("rebuild_zip", True)),
        )

    if cmd == "export_showcase_video":
        from . import video_showcase
        pdir = os.path.abspath(str(args.get("project_dir") or ""))
        if not pdir or not os.path.isdir(pdir):
            raise ValueError("Invalid project_dir for export_showcase_video")
        return video_showcase.export_architectural_showcase_video(
            pdir,
            str(args.get("rev") or "rev1"),
            fps=int(args.get("fps") or 30),
            seconds_per_slide=float(args.get("seconds_per_slide") or 3.0),
            width=int(args.get("width") or 1280),
            height=int(args.get("height") or 720),
        )

    if cmd == "export_3d_turntable_video":
        from . import video_showcase
        pdir = os.path.abspath(str(args.get("project_dir") or ""))
        if not pdir or not os.path.isdir(pdir):
            raise ValueError("Invalid project_dir for export_3d_turntable_video")
        return video_showcase.export_architectural_3d_turntable_video(
            pdir,
            str(args.get("rev") or "rev1"),
            mode=str(args.get("mode") or "hero_arc"),
            frames=int(args.get("frames") or 30),
            fps=int(args.get("fps") or 24),
            samples=int(args.get("samples") or 12),
            width=int(args.get("width") or 960),
            height=int(args.get("height") or 540),
            lighting=str(args.get("lighting") or "auto"),
        )

    if cmd == "apply_project_pricebook":
        from . import pricebook_manager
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

    if cmd == "get_pricebook_template":
        from . import pricebook_manager
        pdir = os.path.abspath(str(args.get("project_dir") or ""))
        if not pdir or not os.path.isdir(pdir):
            raise ValueError("Invalid project_dir for get_pricebook_template")
        rev_name = str(args.get("rev") or "rev1")
        return {
            "ok": True,
            "presets": pricebook_manager.list_pricebook_presets(),
            "csv_text": pricebook_manager.export_pricebook_csv_template(pdir, rev_name),
        }

    if cmd == "admin_get_overview":
        from .. import model_registry
        return model_registry.get_admin_overview()

    if cmd == "admin_save_config":
        from .. import model_registry
        patch = args.get("patch") if isinstance(args.get("patch"), dict) else args
        updated = model_registry.save_model_config(patch)
        return {"ok": True, "config": updated, "catalog": model_registry.discover_runtime_catalog()}

    if cmd == "admin_test_model":
        from .. import model_registry
        return model_registry.test_model_connection(
            provider=str(args.get("provider") or "auto"),
            model=str(args.get("model") or ""),
            effort=str(args.get("effort") or ""),
        )

    raise ValueError(f"Unknown RPC command: {cmd!r}")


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
