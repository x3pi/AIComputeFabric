"""Persistent JSON-over-stdio RPC worker for the unified `ai-architect/server.ts` gateway.

Keeps Python BIM modules (`shapely`, `ifcopenshell`, `OCP`, `openpyxl`, `cadfabric`) warm in memory
so synchronous operations (`spec_mutate`, `budget_simulate`, `floorplan_sync`, `bim_params`, etc.)
respond in < 150–300ms while long-running operations emit progress lines on stdout.
"""
import json
import os
import sys
import traceback


def _emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _handle(req: dict) -> dict:
    cmd = str(req.get("cmd") or "").strip()
    args = req.get("args") or {}
    req_id = req.get("id")

    if cmd == "ping":
        return {"ok": True, "pong": True, "pid": os.getpid()}

    if cmd == "create_project":
        from . import aa_intake
        return aa_intake.create_project_intake(args["projects_root"], args.get("payload") or {})

    if cmd == "ui_upsert_project":
        from . import aa_house_types
        def prog(step: str, pct: int, msg: str) -> None:
            if req_id is not None:
                _emit({"id": req_id, "event": "progress", "step": step, "percent": pct, "message": msg})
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
            if req_id is not None:
                _emit({"id": req_id, "event": "progress", "step": step, "percent": pct, "message": msg})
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
            if req_id is not None:
                _emit({"id": req_id, "event": "progress", "step": step, "percent": pct, "message": msg})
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
            if req_id is not None:
                _emit({"id": req_id, "event": "progress", "step": step, "percent": pct, "message": msg})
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
        )

    if cmd == "run_step":
        from . import dashboard as D
        return D.run_flow(
            args["project_dir"],
            args.get("rev") or "rev1",
            only=[str(args["stepId"])],
            log=lambda m: _emit({"id": req_id, "event": "progress", "step": args["stepId"], "percent": 50, "message": m}) if req_id is not None else None,
        )

    if cmd == "sync_all_stages":
        import time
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
            if req_id is not None:
                _emit({"id": req_id, "event": "progress", "step": "sync_all_stages", "percent": pct, "message": msg})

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
        try:
            req = json.loads(raw)
            req_id = req.get("id")
            res = _handle(req)
            _emit({"id": req_id, "ok": True, "result": res})
        except Exception as exc:  # noqa: BLE001
            _emit({
                "id": req_id,
                "ok": False,
                "error": str(exc),
                "traceback": traceback.format_exc()[-1200:],
            })


if __name__ == "__main__":
    main()
