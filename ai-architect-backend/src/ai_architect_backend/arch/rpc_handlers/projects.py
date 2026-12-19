"""RPC handlers for project creation, stage execution, spec mutation, and sync."""
from __future__ import annotations

import json
import os
import time
from typing import Any, Callable

ProgressFn = Callable[[str, int | float, str], None]


def _ping(_args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    return {"ok": True, "pong": True, "pid": os.getpid()}


def _create_project(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import aa_intake

    return aa_intake.create_project_intake(args["projects_root"], args.get("payload") or {})


def _ui_upsert_project(args: dict[str, Any], emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import aa_house_types

    return aa_house_types.upsert_ui_design_project(
        args["projects_root"],
        args.get("payload") or {},
        build_3d=bool(args.get("build3d", True)),
        use_ai=bool(args.get("useAi", False)),
        progress_cb=emit_progress,
    )


def _ui_run_stage(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import aa_house_types

    return aa_house_types.run_ui_workflow_stage(
        args["project_dir"],
        args.get("rev") or "rev1",
        int(args.get("stageId") or 2),
        args.get("payload") or {},
    )


def _spec_mutate(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import chat_edit

    return chat_edit.mutate_spec_for_ai_architect(
        args["project_dir"],
        args.get("rev") or "rev1",
        args.get("operations") or [],
        create_revision=bool(args.get("createRevision", False)),
        ack_warnings=bool(args.get("ackWarnings", True)),
        rebuild_fast_glb=bool(args.get("rebuildFastGlb", True)),
        by=str(args.get("by") or ""),
    )


def _budget_simulate(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import budget_autofit

    return budget_autofit.simulate_and_autofit_budget(
        args["project_dir"],
        args.get("rev") or "rev1",
        tier_id=str(args.get("tierId") or "standard"),
        target_budget_m=float(args.get("targetBudgetM") or 0),
        auto_fit=bool(args.get("autoFit", False)),
        apply=bool(args.get("apply", args.get("autoFit", False))),
    )


def _floorplan_sync(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import floorplan_sync

    return floorplan_sync.sync_floorplan_2d_to_spec(
        args["project_dir"],
        args.get("rev") or "rev1",
        args.get("floorplan") or {},
        freeze_architecture=bool(args.get("freeze", True)),
    )


def _bim_params(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import bim_params

    return bim_params.apply_bim_parametric_sliders(
        args["project_dir"],
        args.get("rev") or "rev1",
        args.get("params") or {},
        rebuild_ifc=bool(args.get("rebuildIfc", False)),
    )


def _run_step(args: dict[str, Any], emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import dashboard as D

    step_id = str(args["stepId"])
    return D.run_flow(
        args["project_dir"],
        args.get("rev") or "rev1",
        only=[step_id],
        log=lambda m: emit_progress(step_id, 50, m),
    )


def _sync_all_stages(args: dict[str, Any], emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import (
        aa_blueprint_drawings,
        aa_glb_standalone,  # noqa: F401
        aa_house_types,
        aa_steps,
        aa_template_3d,
        bim_params,
        chat_edit,
        engine as E,
        interior_pins,
        pipeline_qa_loop,
        struct_presize,
    )
    from ..cost_vn import estimate_project_cost, export_cost_deliverables
    from ..flow_io import _write_json
    from ..ifc_builder import compile_ifc4
    from ..nl_planner import compile_building_program_to_spec
    from ..qto_engine import compute_project_qto

    pd = args["project_dir"]
    rev = str(args.get("rev") or "rev1")
    ui_payload = args.get("uiPayload")

    def _prog(pct: int, msg: str) -> None:
        emit_progress("sync_all_stages", pct, msg)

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
        struct_changed = False
        if isinstance(st_ui, dict):
            ov_st = spec.setdefault("engineering_overrides", {}).setdefault("structure", {})
            if st_ui.get("foundationType") and str(st_ui["foundationType"]) != str(ov_st.get("foundation_type") or ""):
                ov_st["foundation_type"] = str(st_ui["foundationType"])
                struct_changed = True
            if st_ui.get("concreteGrade") and str(st_ui["concreteGrade"]) != str(ov_st.get("concrete_grade") or ""):
                ov_st["concrete_grade"] = str(st_ui["concreteGrade"])
                struct_changed = True
            if st_ui.get("steelGrade") and str(st_ui["steelGrade"]) != str(ov_st.get("steel_grade") or ""):
                ov_st["steel_grade"] = str(st_ui["steelGrade"])
                struct_changed = True

        intr_ui = ui_payload.get("interior")
        if isinstance(intr_ui, dict):
            spec["ui_interior"] = intr_ui
    else:
        struct_changed = False

    stale_raw = args.get("staleStages") if isinstance(args.get("staleStages"), list) else []
    stale_set = {int(s) for s in stale_raw if isinstance(s, (int, float, str)) and str(s).lstrip("-").isdigit()}
    source_stage = int(ui_payload.get("sourceStage") or 0) if isinstance(ui_payload, dict) else 0
    resync_arch = bool(ui_payload.get("resyncArchitecture")) if isinstance(ui_payload, dict) else True

    is_delta_fast = (
        (not recompiled_program)
        and (not struct_changed)
        and (not resync_arch)
        and (7 not in stale_set)
        and (8 not in stale_set)
        and (5 not in stale_set)
        and (source_stage in (3, 6, 9) or bool(stale_set))
    )
    need_structure = not is_delta_fast or (7 in stale_set) or struct_changed or recompiled_program
    need_mep = not is_delta_fast or (8 in stale_set) or struct_changed or recompiled_program
    need_ifc = recompiled_program or struct_changed or bool(args.get("rebuildIfc")) or (5 in stale_set) or (7 in stale_set)
    need_drawings = bool(args.get("rebuildDrawings")) or (not is_delta_fast) or (10 in stale_set and source_stage not in (3, 6, 9))

    spec = E.propagate_spec(spec)
    if recompiled_program and isinstance(spec.get("bim_params"), dict) and spec["bim_params"]:
        with chat_edit.project_lock(pd, "đồng bộ BIM"):
            _write_json(spath, spec)
        bim_params.apply_bim_parametric_sliders(pd, rev, spec["bim_params"], rebuild_ifc=False)
        spec, spath = E.load_spec(pd, rev)
    if need_structure:
        spec = struct_presize.presize_structure(spec)
    spec = aa_template_3d.refresh_spec_blueprint_3d(spec)
    if need_mep:
        spec.pop("mep_coordination", None)
    with chat_edit.project_lock(pd, "đồng bộ thiết kế"):
        _write_json(spath, spec)

    rdir = os.path.dirname(os.path.abspath(spath))
    struct_res: dict[str, Any] = {"ok": True, "summary": "skipped_delta", "skipped": True}
    if need_structure:
        _prog(32, "Kiểm tra & tự cân chỉnh kết cấu cột · dầm · móng TCVN...")
        struct_res = pipeline_qa_loop.run_stage07_structure_qa_loop(pd, rev, max_rounds=3)
        spec, spath = E.load_spec(pd, rev)

    ifc_path = os.path.join(rdir, "build", "design.ifc")
    spec_mtime = os.path.getmtime(spath) if os.path.isfile(spath) else 0.0
    if need_ifc and (recompiled_program or (not os.path.isfile(ifc_path)) or spec_mtime > os.path.getmtime(ifc_path)):
        _prog(48, "Biên dịch lại IFC4 trước khi kiểm định xung đột...")
        compile_ifc4(spec, ifc_path)

    _prog(62, "Cập nhật pin nội thất & vị trí đồ rời...")
    pins_res = interior_pins.update_scene_manifest_pins(pd, rev)

    mep_res: dict[str, Any] = {"hard_count": 0, "soft_count": 0, "resolved_count": 0, "skipped": True}
    if need_mep:
        _prog(74, "Kiểm định & tự xử lý xung đột MEP (Điện · Nước)...")
        mep_res = pipeline_qa_loop.run_stage08_mep_qa_loop(pd, rev, max_rounds=2)

    _prog(86, "Tính toán lại QTO & BOQ chi tiết...")
    pb_path = E.project_pricebook(pd)
    qto = compute_project_qto(spec, pricebook_path=pb_path)
    est = estimate_project_cost(spec, qto, pricebook_path=pb_path)
    export_cost_deliverables(qto, est, os.path.join(rdir, "cost"))
    m2 = est.get("mode_2_detailed_boq_summary") or {}
    boq_res = {"detailed_boq_vnd": m2.get("known_combined_subtotal_vnd"), "status": est.get("estimate_status")}

    _prog(93, "Xuất mô hình 3D standalone..." if not need_drawings else "Xuất mô hình 3D standalone & bản vẽ kỹ thuật PDF / DXF / SVG...")
    aa_steps._step_02_exterior_concept(pd, rev, {}, lambda _m: None)
    if need_drawings:
        try:
            aa_blueprint_drawings.export_blueprint_technical_drawings(pd, rev)
        except Exception:
            pass

    synced_list = ["exterior", "interior", "boq"]
    if need_structure:
        synced_list.append("structure")
    if need_mep:
        synced_list.append("mep")
    if need_drawings:
        synced_list.append("drawings")

    _prog(100, "Đã đồng bộ nhanh các hạng mục liên quan." if is_delta_fast else "Đã đồng bộ toàn bộ các giai đoạn kỹ thuật.")
    return {
        "ok": True,
        "rev": rev,
        "syncMode": "delta_fast" if is_delta_fast else "full",
        "recompiledProgram": recompiled_program,
        "synced": synced_list,
        "structure": {"ok": struct_res.get("ok"), "summary": struct_res.get("summary"), "skipped": bool(struct_res.get("skipped"))},
        "interior": {"pinCount": pins_res.get("pin_count", 0)},
        "mep": {
            "hardCount": mep_res.get("hard_count", 0),
            "softCount": mep_res.get("soft_count", 0),
            "resolvedCount": mep_res.get("resolved_count", 0),
            "skipped": bool(mep_res.get("skipped")),
        },
        "boq": boq_res,
    }


HANDLERS = {
    "ping": _ping,
    "create_project": _create_project,
    "ui_upsert_project": _ui_upsert_project,
    "ui_run_stage": _ui_run_stage,
    "spec_mutate": _spec_mutate,
    "budget_simulate": _budget_simulate,
    "floorplan_sync": _floorplan_sync,
    "bim_params": _bim_params,
    "run_step": _run_step,
    "sync_all_stages": _sync_all_stages,
}
