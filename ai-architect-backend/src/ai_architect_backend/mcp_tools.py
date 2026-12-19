"""Unified 28-Tool OpenBIM Registry (MCP + CLI) bound to Preview -> Apply safety & SQLite history."""
from __future__ import annotations

import copy
import json
import os
from typing import Any, Callable


def _schema_props(props: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": props,
        "required": list(required or []),
        "additionalProperties": False,
    }


def _proj_props(extra: dict[str, Any] | None = None) -> dict[str, Any]:
    base = {
        "project_dir": {"type": "string", "description": "Absolute path to AI Architect project directory"},
        "rev": {"type": "string", "description": "Revision ID (default: rev1)", "default": "rev1"},
    }
    if extra:
        base.update(extra)
    return base


# ---------------- Handlers ----------------

def _h_get_project_summary(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import bim_history, engine as E

    pd = str(args["project_dir"])
    rev = str(args.get("rev") or "rev1")
    spec, spath = E.load_spec(pd, rev)
    non_roof = [s for s in (spec.get("storeys") or []) if not s.get("is_roof") and str(s.get("id", "")).upper() != "ROOF"]
    hist = bim_history.list_transactions(pd, rev=rev, limit=10)
    return {
        "ok": True,
        "projectId": spec.get("project_id"),
        "name": spec.get("project_name"),
        "rev": rev,
        "specPath": spath,
        "schemaStage": spec.get("schema_stage"),
        "floors": len(non_roof),
        "counts": {
            "spaces": len(spec.get("spaces") or []),
            "walls": len(spec.get("walls") or []),
            "openings": len(spec.get("openings") or []),
            "columns": len(spec.get("columns") or []),
            "beams": len(spec.get("beams") or []),
            "bimCadFeatures": len(spec.get("bim_cad_features") or []),
        },
        "history": {"currentTxUid": hist["currentTxUid"], "canUndo": hist["canUndo"], "canRedo": hist["canRedo"], "count": hist["count"]},
    }


def _h_list_storeys_and_spaces(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import engine as E

    spec, _ = E.load_spec(str(args["project_dir"]), str(args.get("rev") or "rev1"))
    return {
        "ok": True,
        "storeys": [
            {"id": s.get("id"), "name": s.get("name"), "elevation_mm": s.get("elevation_mm"), "height_mm": s.get("height_mm"), "is_roof": bool(s.get("is_roof"))}
            for s in (spec.get("storeys") or [])
        ],
        "spaces": [
            {"id": sp.get("id"), "name": sp.get("name"), "kind": sp.get("kind"), "storey_id": sp.get("storey_id"), "rect_mm": sp.get("rect_mm"), "ifc_guid": sp.get("ifc_guid")}
            for sp in (spec.get("spaces") or [])
        ],
    }


def _h_get_element_by_guid(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import engine as E

    guid = str(args["guid"]).strip()
    spec, _ = E.load_spec(str(args["project_dir"]), str(args.get("rev") or "rev1"))
    collections = (
        "walls", "slabs", "openings", "spaces", "stairs", "railings",
        "columns", "beams", "footings", "mep_runs", "fixtures", "bim_cad_features",
    )
    for col in collections:
        for item in spec.get(col) or []:
            if isinstance(item, dict) and (item.get("ifc_guid") == guid or item.get("id") == guid):
                return {"ok": True, "collection": col, "element": item}
    return {"ok": False, "error": f"Không tìm thấy cấu kiện với GlobalId/ID `{guid}`."}


def _h_get_qto_and_boq(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import engine as E
    from .arch.cost_vn import estimate_project_cost
    from .arch.qto_engine import compute_project_qto

    pd = str(args["project_dir"])
    rev = str(args.get("rev") or "rev1")
    spec, _ = E.load_spec(pd, rev)
    pb = E.project_pricebook(pd)
    qto = compute_project_qto(spec, pricebook_path=pb)
    est = estimate_project_cost(spec, qto, pricebook_path=pb)
    return {
        "ok": True,
        "areas": qto.get("areas") or {},
        "recordsCount": len(qto.get("qto_records") or []),
        "mode1QuickEstimate": est.get("mode_1_quick_contract_m2_reference") or {},
        "mode2DetailedBoqSummary": est.get("mode_2_detailed_boq_summary") or {},
    }


def _h_run_qa_gates(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import arch_checks, engine as E

    pd = str(args["project_dir"])
    rev = str(args.get("rev") or "rev1")
    spec, spath = E.load_spec(pd, rev)
    ifc_path = os.path.join(os.path.dirname(spath), "build", "design.ifc")
    chk = arch_checks.run_all_arch_checks(spec, ifc_path=ifc_path if os.path.isfile(ifc_path) else None)
    return {"ok": True, **chk}


def _h_list_locks(args: dict[str, Any]) -> dict[str, Any]:
    from .arch.flow_locks import load_locks
    return {"ok": True, **load_locks(str(args["project_dir"]))}


def _h_list_cad_tools(_args: dict[str, Any]) -> dict[str, Any]:
    from .arch import bim_cad_tools
    tools = bim_cad_tools.list_bim_cad_tools()
    return {"ok": True, "count": len(tools), "tools": tools}


def _h_preview_chat_edit(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import bim_tx_gate

    return bim_tx_gate.preview_chat_transaction(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        str(args["prompt"]),
        stage_id=int(args.get("stage_id") or 5),
        use_ai=False if args.get("use_ai") is False else None,
        target_guid=args.get("target_guid"),
        actor=str(args.get("actor") or "mcp"),
        source=str(args.get("source") or "mcp"),
    )


def _h_update_bim_params(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import bim_history, bim_params, engine as E

    pd = str(args["project_dir"])
    rev = str(args.get("rev") or "rev1")
    before_spec, _ = E.load_spec(pd, rev)
    res = bim_params.apply_bim_parametric_sliders(
        pd,
        rev,
        dict(args.get("params") or {}),
        rebuild_ifc=bool(args.get("rebuild_ifc", True)),
    )
    after_spec, _ = E.load_spec(pd, rev)
    tx = bim_history.commit_transaction(
        pd,
        rev,
        actor="mcp",
        source="bim_params",
        severity="major",
        prompt=f"Cập nhật tham số BIM: {', '.join((args.get('params') or {}).keys())}",
        summary_vi=[f"Cập nhật tham số BIM ({', '.join((args.get('params') or {}).keys())})"],
        tool_calls=[{"tool": "bim_update_bim_params", "params": dict(args.get("params") or {})}],
        before_spec=before_spec,
        after_spec=after_spec,
    )
    return {**res, "txUid": tx["txUid"], "history": bim_history.list_transactions(pd, rev=rev, limit=20)}


def _h_update_site_polygon(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import bim_history, engine as E, site_polygon
    from .arch.chat_edit import project_lock
    from .arch.flow_io import _write_json

    pd = str(args["project_dir"])
    rev = str(args.get("rev") or "rev1")
    spec, spath = E.load_spec(pd, rev)
    before_spec = copy.deepcopy(spec)
    updated = copy.deepcopy(spec)
    site = updated.setdefault("site", {})
    if args.get("vn2000_coords_m"):
        poly_mm, meta = site_polygon.vn2000_to_local_polygon_mm(args["vn2000_coords_m"])
        site["polygon_mm"] = poly_mm
        site["vn2000_meta"] = meta
    elif args.get("polygon_mm"):
        site["polygon_mm"] = list(args["polygon_mm"])
    if args.get("road_width_m") is not None:
        site["road_width_m"] = float(args["road_width_m"])
    updated = site_polygon.normalize_site_polygon(updated)
    updated = E.propagate_spec(updated)
    with project_lock(pd, "cập nhật ranh đất đa giác qua MCP"):
        _write_json(spath, updated)
    bim_history.restore_spec_and_rebuild(pd, rev, updated, rebuild_ifc=bool(args.get("rebuild_ifc", True)))
    tx = bim_history.commit_transaction(
        pd,
        rev,
        actor="mcp",
        source="site_polygon",
        severity="major",
        prompt="Cập nhật đa giác lô đất VN-2000",
        summary_vi=["Cập nhật hình dạng lô đất đa giác & kiểm tra mật độ QCVN 01"],
        tool_calls=[{"tool": "bim_update_site_polygon", "params": {"vertices": len(site.get("polygon_mm") or [])}}],
        before_spec=before_spec,
        after_spec=updated,
    )
    return {"ok": True, "rev": rev, "txUid": tx["txUid"], "site": updated.get("site")}


def _h_cad_preview(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import bim_cad_tools
    return bim_cad_tools.preview_bim_cad_command(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        prompt=args.get("prompt"),
        tool_calls=args.get("tool_calls"),
        target_guid=args.get("target_guid"),
    )


def _h_cad_apply(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import bim_cad_tools
    return bim_cad_tools.apply_bim_cad_preview(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        preview_id=args.get("preview_id"),
        prompt=args.get("prompt"),
        tool_calls=args.get("tool_calls"),
        target_guid=args.get("target_guid"),
        rebuild_ifc=bool(args.get("rebuild_ifc", True)),
    )


def _h_set_part_material(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import bim_history, chat_edit, engine as E

    pd = str(args["project_dir"])
    rev = str(args.get("rev") or "rev1")
    part_id = str(args["part_id"])
    color_hex = str(args["color_hex"])
    before_spec, _ = E.load_spec(pd, rev)
    op = {"op": "set_part_material", "part_id": part_id, "hex": color_hex}
    if args.get("material_id"):
        op["material_id"] = str(args["material_id"])
    res = chat_edit.mutate_spec_for_ai_architect(pd, rev, [op], rebuild_fast_glb=True)
    after_spec, _ = E.load_spec(pd, rev)
    tx = bim_history.commit_transaction(
        pd,
        rev,
        actor="mcp",
        source="material",
        severity="minor",
        prompt=f"Đổi màu {part_id} -> {color_hex}",
        summary_vi=res.get("diffSummary") or [f"Đổi màu {part_id} → {color_hex}"],
        tool_calls=[{"tool": "bim_set_part_material", "params": op}],
        before_spec=before_spec,
        after_spec=after_spec,
    )
    return {**res, "txUid": tx["txUid"], "history": bim_history.list_transactions(pd, rev=rev, limit=20)}


def _h_update_structure_spec(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import aa_steps, bim_history, engine as E
    from .arch.flow_io import _write_json

    pd = str(args["project_dir"])
    rev = str(args.get("rev") or "rev1")
    spec, spath = E.load_spec(pd, rev)
    before_spec = copy.deepcopy(spec)
    ov = spec.setdefault("engineering_overrides", {}).setdefault("structure", {})
    if args.get("foundation_type"):
        ov["foundation_type"] = str(args["foundation_type"])
    if args.get("concrete_grade"):
        ov["concrete_grade"] = str(args["concrete_grade"])
    if args.get("steel_grade"):
        ov["steel_grade"] = str(args["steel_grade"])
    _write_json(spath, spec)
    res = aa_steps.STEP_FUNCS["aa_07_structure_sync"](pd, rev, {}, lambda _m: None)
    after_spec, _ = E.load_spec(pd, rev)
    tx = bim_history.commit_transaction(
        pd,
        rev,
        actor="mcp",
        source="structure",
        severity="major",
        prompt="Đồng bộ cấu hình kết cấu & TCVN 5574",
        summary_vi=[f"Kết cấu: móng={ov.get('foundation_type', 'auto')}, BT={ov.get('concrete_grade', 'auto')}"],
        tool_calls=[{"tool": "bim_update_structure_spec", "params": dict(ov)}],
        before_spec=before_spec,
        after_spec=after_spec,
    )
    return {**(res if isinstance(res, dict) else {"result": res}), "txUid": tx["txUid"]}


def _h_check_mep_clashes(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import mep_clash_fix
    return mep_clash_fix.check_mep_clashes(str(args["project_dir"]), str(args.get("rev") or "rev1"), force_detect=bool(args.get("force_detect", True)))


def _h_fix_mep_clashes(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import bim_history, engine as E, mep_clash_fix

    pd = str(args["project_dir"])
    rev = str(args.get("rev") or "rev1")
    before_spec, _ = E.load_spec(pd, rev)
    res = mep_clash_fix.resolve_mep_clashes(pd, rev, clash_ids=args.get("clash_ids"))
    after_spec, _ = E.load_spec(pd, rev)
    tx = bim_history.commit_transaction(
        pd,
        rev,
        actor="mcp",
        source="mep_fix",
        severity="major",
        prompt="Tự động né dầm & xử lý xung đột MEP",
        summary_vi=["Xử lý xung đột MEP – Kết cấu & cập nhật IFC4"],
        tool_calls=[{"tool": "bim_fix_mep_clashes", "params": {"clash_ids": args.get("clash_ids")}}],
        before_spec=before_spec,
        after_spec=after_spec,
    )
    return {**(res if isinstance(res, dict) else {"result": res}), "txUid": tx["txUid"]}


def _h_import_engineer_bbs(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import bim_history, engine as E, rebar_bbs
    from .arch.chat_edit import project_lock
    from .arch.flow_io import _write_json

    pd = str(args["project_dir"])
    rev = str(args.get("rev") or "rev1")
    spec, spath = E.load_spec(pd, rev)
    before_spec = copy.deepcopy(spec)
    updated = copy.deepcopy(spec)
    updated["approved_rebar_bbs"] = dict(args["bbs_payload"])
    updated["approved_geotech_foundation"] = bool(args.get("approved_geotech", True))
    with project_lock(pd, "nạp BBS cốt thép kỹ sư kết cấu duyệt"):
        _write_json(spath, updated)
    bbs = rebar_bbs.compute_approved_bbs(updated)
    rebuild = bim_history.restore_spec_and_rebuild(pd, rev, updated, rebuild_ifc=bool(args.get("rebuild_ifc", True)))
    tx = bim_history.commit_transaction(
        pd,
        rev,
        actor="mcp",
        source="rebar_bbs",
        severity="major",
        prompt=f"Nạp BBS cốt thép kỹ sư duyệt ({len(bbs.get('bars') or [])} thanh)",
        summary_vi=[f"Mở khóa bảng cắt uốn thép BBS ({len(bbs.get('bars') or [])} thanh)"],
        tool_calls=[{"tool": "bim_import_engineer_bbs", "params": {"bars": len(bbs.get("bars") or [])}}],
        before_spec=before_spec,
        after_spec=updated,
    )
    return {"ok": True, "txUid": tx["txUid"], "bbs": bbs, "rebuild": rebuild}


def _h_tx_apply(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import bim_tx_gate
    return bim_tx_gate.apply_staged_transaction(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        str(args["tx_uid"]),
        rebuild_ifc=bool(args.get("rebuild_ifc", True)),
        rebuild_drawings=bool(args.get("rebuild_drawings", True)),
    )


def _h_tx_cancel(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import bim_history
    return bim_history.cancel_preview(str(args["project_dir"]), str(args["tx_uid"]))


def _h_history_list(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import bim_history
    return bim_history.list_transactions(
        str(args["project_dir"]),
        rev=str(args.get("rev") or "rev1"),
        limit=int(args.get("limit") or 50),
        include_previews=bool(args.get("include_previews", False)),
    )


def _h_history_undo(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import bim_history
    return bim_history.undo_transaction(
        str(args["project_dir"]),
        rev=str(args.get("rev") or "rev1"),
        rebuild_ifc=bool(args.get("rebuild_ifc", True)),
    )


def _h_history_redo(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import bim_history
    return bim_history.redo_transaction(
        str(args["project_dir"]),
        rev=str(args.get("rev") or "rev1"),
        rebuild_ifc=bool(args.get("rebuild_ifc", True)),
    )


def _h_history_rollback(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import bim_history
    return bim_history.rollback_to_transaction(
        str(args["project_dir"]),
        rev=str(args.get("rev") or "rev1"),
        target_tx_uid=str(args["target_tx_uid"]),
        rebuild_ifc=bool(args.get("rebuild_ifc", True)),
    )


def _h_history_diff(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import bim_history
    return bim_history.diff_transactions(str(args["project_dir"]), str(args["tx_a"]), str(args["tx_b"]))


def _h_lock_element(args: dict[str, Any]) -> dict[str, Any]:
    from .arch.flow_locks import set_lock
    return {
        "ok": True,
        "locks": set_lock(
            str(args["project_dir"]),
            str(args["element_id"]),
            by=str(args.get("by") or "MCP User"),
            note=str(args.get("note") or ""),
            unlock=not bool(args.get("locked", True)),
        ),
    }


def _h_export_ifc4(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import engine as E, ifc_builder
    spec, spath = E.load_spec(str(args["project_dir"]), str(args.get("rev") or "rev1"))
    out_path = str(args.get("out_path") or os.path.join(os.path.dirname(spath), "build", "design.ifc"))
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    res = ifc_builder.compile_ifc4(spec, out_path)
    return {"ok": True, "ifcPath": out_path, **res}


def _h_export_glb(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import aa_glb_standalone, engine as E
    spec, spath = E.load_spec(str(args["project_dir"]), str(args.get("rev") or "rev1"))
    out_path = str(args.get("out_path") or os.path.join(os.path.dirname(spath), "ai_architect", "building_standalone.glb"))
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    res = aa_glb_standalone.export_fast_standalone_glb(spec, out_path)
    return {"ok": True, "glbPath": out_path, **(res if isinstance(res, dict) else {"result": res})}


def _h_export_drawings_and_handover(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import aa_blueprint_drawings, engine as E, flow_handover
    pd = str(args["project_dir"])
    rev = str(args.get("rev") or "rev1")
    dwg = aa_blueprint_drawings.export_blueprint_technical_drawings(pd, rev)
    pkg = flow_handover.clean_package(pd, rev)
    return {"ok": True, "drawings": dwg, "handover": pkg}


def _h_list_families(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import bim_families

    fams = bim_families.list_families(
        category=args.get("category"),
        subtype=args.get("subtype"),
        max_w_mm=args.get("max_w_mm"),
        max_d_mm=args.get("max_d_mm"),
    )
    return {"ok": True, "count": len(fams), "families": fams}


def _h_validate_spatial_layout(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import engine as E, spatial_solver

    spec, _ = E.load_spec(str(args["project_dir"]), str(args.get("rev") or "rev1"))
    rep = spatial_solver.validate_spatial_layout(spec, auto_repair=False)
    return {"ok": True, **rep}


def _commit_spatial_spec_update(
    project_dir: str,
    rev: str,
    before_spec: dict[str, Any],
    after_spec: dict[str, Any],
    *,
    prompt: str,
    summary_vi: list[str],
    tool_calls: list[dict[str, Any]],
    rebuild_ifc: bool = True,
) -> dict[str, Any]:
    from .arch import aa_glb_standalone, bim_history, chat_edit, engine as E, ifc_builder
    from .arch.flow_io import _write_json

    _, spath = E.load_spec(project_dir, rev)
    rdir = os.path.dirname(os.path.abspath(spath))
    with chat_edit.project_lock(project_dir, summary_vi[0] if summary_vi else "cập nhật không gian BIM"):
        _write_json(spath, after_spec)

    glb_path = os.path.join(rdir, "ai_architect", "building_standalone.glb")
    os.makedirs(os.path.dirname(glb_path), exist_ok=True)
    aa_glb_standalone.export_fast_standalone_glb(after_spec, glb_path)
    if rebuild_ifc:
        ifc_path = os.path.join(rdir, "build", "design.ifc")
        os.makedirs(os.path.dirname(ifc_path), exist_ok=True)
        ifc_builder.compile_ifc4(after_spec, ifc_path)

    tx = bim_history.commit_transaction(
        project_dir,
        rev,
        actor="mcp",
        source="mcp_spatial",
        severity="major",
        prompt=prompt,
        summary_vi=summary_vi,
        tool_calls=tool_calls,
        before_spec=before_spec,
        after_spec=after_spec,
    )
    return tx


def _h_place_room_furniture(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import aa_template_3d, engine as E, spatial_solver

    pd = str(args["project_dir"])
    rev = str(args.get("rev") or "rev1")
    storey_id = str(args["storey_id"])
    space_id = str(args["space_id"])
    skus = [str(s) for s in (args.get("skus") or []) if s] or None
    apply_flag = bool(args.get("apply", True))

    spec, _ = E.load_spec(pd, rev)
    sim = copy.deepcopy(spec)
    res = spatial_solver.solve_room_furniture_layout(sim, storey_id, space_id, requested_skus=skus)
    if not res.get("ok") and not res.get("fixtures"):
        return {"ok": False, "warnings": res.get("warnings") or ["Không xếp được đồ nội thất hợp lệ."]}

    kept = [fx for fx in (sim.get("fixtures") or []) if fx.get("space_id") != space_id]
    kept.extend(res["fixtures"])
    sim["fixtures"] = kept
    sim = E.propagate_spec(sim)
    sim = aa_template_3d.refresh_spec_blueprint_3d(sim)
    rep = spatial_solver.validate_spatial_layout(sim, auto_repair=False)

    tx = None
    if apply_flag:
        tx = _commit_spatial_spec_update(
            pd,
            rev,
            spec,
            sim,
            prompt=f"place_room_furniture {space_id}",
            summary_vi=[f"Xếp lại {len(res['fixtures'])} thiết bị/nội thất chuẩn BIM trong {space_id}"],
            tool_calls=[{"tool": "bim_place_room_furniture", "params": {"storey_id": storey_id, "space_id": space_id, "skus": skus}}],
            rebuild_ifc=bool(args.get("rebuild_ifc", True)),
        )
    return {"ok": True, "fixtures": res["fixtures"], "warnings": res.get("warnings") or [], "spatial": rep, **({"txUid": tx["txUid"]} if tx else {})}


def _h_solve_floorplan_layout(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import aa_template_3d, engine as E, spatial_solver
    from .arch.spec_schema import deterministic_ifc_guid

    pd = str(args["project_dir"])
    rev = str(args.get("rev") or "rev1")
    storey_id = str(args.get("storey_id") or "F2")
    rooms_program = list(args.get("rooms_program") or [])
    apply_flag = bool(args.get("apply", False))

    spec, _ = E.load_spec(pd, rev)
    site = spec.get("site") or {}
    st_stair = next((st for st in (spec.get("stairs") or []) if st.get("storey_id") == storey_id), None)
    stair_rect = st_stair.get("rect_mm") if st_stair else None

    solved = spatial_solver.solve_floorplan_program_cpsat(
        int(site.get("width_mm") or 5000),
        int(site.get("depth_mm") or 18000),
        int(site.get("front_setback_mm") or 0),
        int(site.get("rear_setback_mm") or 0),
        rooms_program,
        stair_rect_mm=stair_rect,
    )
    if not solved.get("ok"):
        return solved

    tx = None
    if apply_flag:
        sim = copy.deepcopy(spec)
        proj_id = str(sim.get("project_id") or "AA-PROJ")
        preserved = [sp for sp in (sim.get("spaces") or []) if sp.get("storey_id") != storey_id]
        for rm in solved["rooms"]:
            preserved.append({
                "id": rm["id"],
                "ifc_guid": deterministic_ifc_guid(proj_id, f"SPACE:{rm['id']}"),
                "storey_id": storey_id,
                "name": rm["name"],
                "kind": rm["kind"],
                "rect_mm": rm["rect_mm"],
                "status": "USER_CONFIRMED",
            })
        sim["spaces"] = preserved
        for rm in solved["rooms"]:
            res_f = spatial_solver.solve_room_furniture_layout(sim, storey_id, rm["id"])
            sim["fixtures"] = [fx for fx in (sim.get("fixtures") or []) if fx.get("space_id") != rm["id"]] + res_f["fixtures"]
        sim = E.propagate_spec(sim)
        sim = aa_template_3d.refresh_spec_blueprint_3d(sim)
        tx = _commit_spatial_spec_update(
            pd,
            rev,
            spec,
            sim,
            prompt=f"solve_floorplan_layout {storey_id}",
            summary_vi=[f"Giải mặt bằng {storey_id} bằng OR-Tools CP-SAT ({len(solved['rooms'])} phòng)"],
            tool_calls=[{"tool": "bim_solve_floorplan_layout", "params": {"storey_id": storey_id, "rooms_program": rooms_program}}],
            rebuild_ifc=bool(args.get("rebuild_ifc", True)),
        )
    return {**solved, **({"txUid": tx["txUid"]} if tx else {})}


def _h_auto_repair_spatial_layout(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import aa_template_3d, engine as E, spatial_solver

    pd = str(args["project_dir"])
    rev = str(args.get("rev") or "rev1")
    spec, _ = E.load_spec(pd, rev)
    sim = copy.deepcopy(spec)
    rep = spatial_solver.validate_spatial_layout(sim, auto_repair=True)
    sim = E.propagate_spec(sim)
    sim = aa_template_3d.refresh_spec_blueprint_3d(sim)

    tx = None
    if rep.get("repairedCount", 0) > 0:
        tx = _commit_spatial_spec_update(
            pd,
            rev,
            spec,
            sim,
            prompt="auto_repair_spatial_layout",
            summary_vi=[f"Tự sửa hình học & nội thất cho {rep['repairedCount']} không gian (2D↔3D↔IFC4)"],
            tool_calls=[{"tool": "bim_auto_repair_spatial_layout", "params": {}}],
            rebuild_ifc=bool(args.get("rebuild_ifc", True)),
        )
    return {"ok": True, **rep, **({"txUid": tx["txUid"]} if tx else {})}


def _h_audit_3d_scene(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import aa_glb_standalone, chat_edit, engine as E, scene_3d_auditor
    from .arch.flow_io import _write_json

    pd = str(args["project_dir"])
    rev = str(args.get("rev") or "rev1")
    auto_san = bool(args.get("auto_sanitize", False))
    spec, spath = E.load_spec(pd, rev)
    sim = copy.deepcopy(spec)
    rep = scene_3d_auditor.audit_3d_scene(sim, auto_sanitize=auto_san)
    if auto_san and rep.get("sanitizedCount", 0) > 0:
        with chat_edit.project_lock(pd, "tự sửa lỗi hình học 3D"):
            _write_json(spath, sim)
        glb_path = os.path.join(os.path.dirname(os.path.abspath(spath)), "ai_architect", "building_standalone.glb")
        os.makedirs(os.path.dirname(glb_path), exist_ok=True)
        aa_glb_standalone.export_fast_standalone_glb(sim, glb_path)
        rep = scene_3d_auditor.audit_3d_scene(sim, auto_sanitize=False)
    return {"ok": True, **rep}


def _h_visual_qa_critic(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import visual_qa_critic

    return visual_qa_critic.run_visual_qa_critic(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        use_vlm=bool(args.get("use_vlm", False)),
    )


def _h_text_to_project(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import multimodal_bim_pipeline

    return multimodal_bim_pipeline.text_to_bim_project(
        args.get("projects_root"),
        str(args["prompt"]),
        width_m=float(args["width_m"]) if args.get("width_m") is not None else None,
        length_m=float(args["length_m"]) if args.get("length_m") is not None else None,
        floors=int(args["floors"]) if args.get("floors") is not None else None,
        bedrooms=int(args["bedrooms"]) if args.get("bedrooms") is not None else None,
        style_id=args.get("style_id"),
        building_type=args.get("building_type"),
        project_code=args.get("project_code"),
        auto_cad_features=bool(args.get("auto_cad_features", True)),
        build_ifc=bool(args.get("build_ifc", True)),
        build_glb=bool(args.get("build_glb", True)),
    )


def _h_dxf_floorplan_to_bim(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import dxf_floorplan_parser

    return dxf_floorplan_parser.dxf_floorplan_to_bim(
        args.get("projects_root"),
        str(args["cad_path"]),
        floors=int(args.get("floors") or 1),
        storey_id=str(args.get("storey_id") or "F1"),
        project_code=args.get("project_code"),
        build_ifc=bool(args.get("build_ifc", True)),
        build_glb=bool(args.get("build_glb", True)),
    )


def _h_decoupled_scene_manifest(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import engine as E
    from .arch.archviz import scene_manifest

    spec, spath = E.load_spec(args["project_dir"], args.get("rev", "rev1"))
    return {
        "ok": True,
        **scene_manifest.build_decoupled_scene_manifest(
            spec,
            os.path.dirname(os.path.abspath(spath)),
            proxy_url_prefix=str(args.get("proxy_url_prefix") or "/api/cadfabric/assets/proxy"),
        ),
    }


def _h_facade_image_to_project(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import multimodal_bim_pipeline

    return multimodal_bim_pipeline.facade_image_to_bim_project(
        args.get("projects_root"),
        str(args["image_path"]),
        prompt=str(args.get("prompt") or ""),
        width_m=float(args["width_m"]) if args.get("width_m") is not None else None,
        length_m=float(args["length_m"]) if args.get("length_m") is not None else None,
        floors=int(args["floors"]) if args.get("floors") is not None else None,
        bedrooms=int(args["bedrooms"]) if args.get("bedrooms") is not None else None,
        project_code=args.get("project_code"),
        use_vlm=bool(args.get("use_vlm", False)),
        build_ifc=bool(args.get("build_ifc", True)),
        build_glb=bool(args.get("build_glb", True)),
    )


def _h_dxf_floorplan_to_bim(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import dxf_floorplan_parser

    return dxf_floorplan_parser.dxf_floorplan_to_bim(
        args.get("projects_root"),
        str(args["cad_path"]),
        floors=int(args.get("floors") or 1),
        storey_id=str(args.get("storey_id") or "F1"),
        project_code=args.get("project_code"),
        build_ifc=bool(args.get("build_ifc", True)),
        build_glb=bool(args.get("build_glb", True)),
    )


def _h_decoupled_scene_manifest(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import engine as E
    from .arch.archviz import scene_manifest

    spec, spath = E.load_spec(args["project_dir"], args.get("rev", "rev1"))
    return {
        "ok": True,
        **scene_manifest.build_decoupled_scene_manifest(
            spec,
            os.path.dirname(os.path.abspath(spath)),
            proxy_url_prefix=str(args.get("proxy_url_prefix") or "/api/cadfabric/assets/proxy"),
        ),
    }


def _h_floorplan_image_to_bim(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import multimodal_bim_pipeline

    return multimodal_bim_pipeline.floorplan_image_to_bim(
        args.get("projects_root"),
        str(args["image_path"]),
        site_width_m=float(args.get("site_width_m") or 5.0),
        site_length_m=float(args.get("site_length_m") or 18.0),
        floors=int(args.get("floors") or 1),
        bedrooms=int(args["bedrooms"]) if args.get("bedrooms") is not None else None,
        storey_id=str(args.get("storey_id") or "F1"),
        room_hints=args.get("room_hints"),
        project_code=args.get("project_code"),
        use_vlm=bool(args.get("use_vlm", False)),
        build_ifc=bool(args.get("build_ifc", True)),
        build_glb=bool(args.get("build_glb", True)),
    )


def _h_dxf_floorplan_to_bim(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import dxf_floorplan_parser

    return dxf_floorplan_parser.dxf_floorplan_to_bim(
        args.get("projects_root"),
        str(args["cad_path"]),
        floors=int(args.get("floors") or 1),
        storey_id=str(args.get("storey_id") or "F1"),
        project_code=args.get("project_code"),
        build_ifc=bool(args.get("build_ifc", True)),
        build_glb=bool(args.get("build_glb", True)),
    )


def _h_decoupled_scene_manifest(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import engine as E
    from .arch.archviz import scene_manifest

    spec, spath = E.load_spec(args["project_dir"], args.get("rev", "rev1"))
    return {
        "ok": True,
        **scene_manifest.build_decoupled_scene_manifest(
            spec,
            os.path.dirname(os.path.abspath(spath)),
            proxy_url_prefix=str(args.get("proxy_url_prefix") or "/api/cadfabric/assets/proxy"),
        ),
    }


def _default_3d_out_path(ext: str, project_dir: str | None = None, prefix: str = "asset") -> str:
    import uuid as _uuid
    from .arch import multimodal_bim_pipeline

    base_dir = os.path.join(os.path.abspath(project_dir), "assets_3d") if project_dir else os.path.join(multimodal_bim_pipeline.resolve_default_projects_root(), "_assets_3d")
    os.makedirs(base_dir, exist_ok=True)
    return os.path.join(base_dir, f"{prefix}_{_uuid.uuid4().hex[:8]}.{ext}")


def _h_text_to_3d_brep(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import multimodal_bim_pipeline

    pdir = args.get("project_dir")
    out_glb = str(args.get("out_glb_path") or "").strip() or _default_3d_out_path("glb", pdir, "brep")
    return multimodal_bim_pipeline.text_to_3d_parametric_brep(
        str(args["prompt"]),
        out_glb,
        out_step_path=args.get("out_step_path"),
        tool_calls=args.get("tool_calls"),
        storey_id=str(args.get("storey_id") or "F1"),
        project_dir=pdir,
        rev=str(args.get("rev") or "rev1"),
        apply_to_project=bool(args.get("apply_to_project", False)),
    )


def _h_image_to_3d_asset(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import multimodal_bim_pipeline

    pdir = args.get("project_dir")
    out_glb = str(args.get("out_glb_path") or "").strip() or _default_3d_out_path("glb", pdir, "img3d")
    return multimodal_bim_pipeline.image_to_3d_asset_bridge(
        str(args["image_path"]),
        out_glb,
        prompt=str(args.get("prompt") or ""),
        name=args.get("name"),
        sku=args.get("sku"),
        category=str(args.get("category") or "furniture_loose"),
        subtype=str(args.get("subtype") or "cabinet"),
        target_bbox_mm=args.get("target_bbox_mm"),
        provider=str(args.get("provider") or "local_procedural"),
        endpoint_url=args.get("endpoint_url"),
        register_family=bool(args.get("register_family", False)),
        project_dir=pdir,
    )


def _h_extract_facade_grammar(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import facade_grammar

    gram = facade_grammar.extract_facade_grammar_from_image(
        str(args["image_path"]),
        floors=int(args["floors"]) if args.get("floors") is not None else None,
        width_m=float(args["width_m"]) if args.get("width_m") is not None else None,
        length_m=float(args["length_m"]) if args.get("length_m") is not None else None,
        prompt=str(args.get("prompt") or ""),
        use_vlm=bool(args.get("use_vlm", False)),
    )
    return {"ok": True, "facade_grammar": gram}


def _h_compile_facade_grammar(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import facade_grammar

    return facade_grammar.refine_3d_to_match_image(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        image_path=args.get("image_path"),
        grammar=dict(args["facade_grammar"]),
        max_iters=int(args.get("max_iters") or 1),
        use_vlm=False,
        rebuild_ifc=bool(args.get("rebuild_ifc", True)),
    )


def _h_refine_3d_to_match_image(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import facade_grammar

    return facade_grammar.refine_3d_to_match_image(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        image_path=str(args["image_path"]),
        max_iters=int(args.get("max_iters") or 3),
        target_score=int(args.get("target_score") or 85),
        use_vlm=bool(args.get("use_vlm", False)),
        rebuild_ifc=bool(args.get("rebuild_ifc", True)),
    )


def _h_design_mep_plumbing_network(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import bim_history, engine as E, mep_port_graph, mep_router
    from .arch.chat_edit import project_lock
    from .arch.flow_io import _write_json

    pd = str(args["project_dir"])
    rev = str(args.get("rev") or "rev1")
    spec, spath = E.load_spec(pd, rev)
    before_spec = copy.deepcopy(spec)
    updated = copy.deepcopy(spec)
    updated["auto_mep"] = True
    updated = mep_router.route_building_mep(updated)
    audit = mep_port_graph.verify_mep_network_continuity(updated, tol_mm=float(args.get("tol_mm") or 30.0))
    with project_lock(pd, "thiết kế hệ thống cấp thoát nước MEP liền mạch"):
        _write_json(spath, updated)
    rebuild = bim_history.restore_spec_and_rebuild(
        pd,
        rev,
        updated,
        rebuild_ifc=bool(args.get("rebuild_ifc", True)),
    )
    tx = bim_history.commit_transaction(
        pd,
        rev,
        actor="mcp",
        source="mep_plumbing",
        severity="major",
        prompt="Thiết kế mạng cấp thoát nước MEP liền mạch chuẩn OpenBIM IFC4 & Hunter WSFU/DFU",
        summary_vi=[
            f"Tối ưu cấp thoát nước liền mạch ({audit['checked_ports']} cổng · hở {audit['max_gap_mm']}mm · {audit['hydraulics']['total_wsfu']} WSFU)"
        ],
        tool_calls=[{"tool": "bim_design_mep_plumbing_network", "params": {"rev": rev}}],
        before_spec=before_spec,
        after_spec=updated,
    )
    return {
        "ok": True,
        "txUid": tx["txUid"],
        "continuity": audit,
        "equipment_count": len(updated.get("mep_equipment") or []),
        "pipe_runs_count": len(updated.get("mep_runs") or []),
        "rebuild": rebuild,
    }


def _h_verify_mep_continuity_and_hydraulics(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import engine as E, mep_port_graph
    from .arch.flow_io import _read_json

    pd = str(args["project_dir"])
    rev = str(args.get("rev") or "rev1")
    spath = os.path.join(os.path.abspath(E.rev_dir(pd, rev)), "design_spec.json")
    raw = _read_json(spath, None)
    if isinstance(raw, dict) and raw.get("mep_runs"):
        spec = raw
    else:
        spec, _ = E.load_spec(pd, rev)
    audit = mep_port_graph.verify_mep_network_continuity(spec, tol_mm=float(args.get("tol_mm") or 30.0))
    return {"ok": bool(audit.get("continuous")), **audit}


def _h_design_mep_electrical_elv(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import bim_history, elec_router, engine as E
    from .arch.chat_edit import project_lock
    from .arch.flow_io import _write_json

    pd = str(args["project_dir"])
    rev = str(args.get("rev") or "rev1")
    spec, spath = E.load_spec(pd, rev)
    before_spec = copy.deepcopy(spec)
    updated = copy.deepcopy(spec)
    updated = elec_router.route_building_electrical(updated)
    with project_lock(pd, "thiết kế hệ thống điện động lực & điện nhẹ ELV"):
        _write_json(spath, updated)
    rebuild = bim_history.restore_spec_and_rebuild(
        pd,
        rev,
        updated,
        rebuild_ifc=bool(args.get("rebuild_ifc", True)),
    )
    esch = updated.get("elec_schedule") or {}
    elv = updated.get("elec_elv") or {}
    tx = bim_history.commit_transaction(
        pd,
        rev,
        actor="mcp",
        source="mep_electrical",
        severity="major",
        prompt="Thiết kế tủ điện MSB/DB, cân pha 3P & điện nhẹ ELV chuẩn TCVN 9206",
        summary_vi=[
            f"Cập nhật điện động lực ({esch.get('total_calc_kw', 0)} kW · lệch pha {(esch.get('phase_balance') or {}).get('imbalance_pct', 0)}%) & ELV"
        ],
        tool_calls=[{"tool": "bim_design_mep_electrical_elv", "params": {"rev": rev}}],
        before_spec=before_spec,
        after_spec=updated,
    )
    return {
        "ok": True,
        "txUid": tx["txUid"],
        "elec_schedule": esch,
        "elec_elv": elv,
        "panels_count": len(updated.get("elec_panels") or []),
        "devices_count": len(updated.get("elec_devices") or []),
        "rebuild": rebuild,
    }


def _h_build_cad_blueprint_4panel(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import gauntlet_pipeline

    return gauntlet_pipeline.build_4panel_cad_blueprint(
        str(args["project_dir"]),
        rev=str(args.get("rev") or "rev1"),
    )


def _h_run_photoreal_gauntlet_pass(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import gauntlet_pipeline

    pd = str(args["project_dir"])
    rev = str(args.get("rev") or "rev1")
    pass_name = str(args.get("pass_name") or "round_01_refined")
    render_res = gauntlet_pipeline.render_6camera_gauntlet_pass(
        pd,
        rev,
        pass_name=pass_name,
        apply_zones=bool(args.get("apply_zones", True)),
        samples=int(args.get("samples") or 24),
        res_scale=float(args.get("res_scale") or 1.0),
        cut_x_ratio=float(args.get("cut_x_ratio") or 0.0),
        custom_albedos=dict(args["custom_albedos"]) if isinstance(args.get("custom_albedos"), dict) else None,
    )
    matrix_res = None
    critic_res = None
    before_pass = str(args.get("before_pass") or "round_00_base")
    if bool(args.get("build_matrix", False)):
        matrix_res = gauntlet_pipeline.build_before_vs_after_matrix(
            pd,
            rev,
            before_pass=before_pass,
            after_pass=pass_name,
            ref_tiles_dir=args.get("ref_tiles_dir"),
        )
    if bool(args.get("run_critic", bool(args.get("build_matrix", False)))):
        critic_res = gauntlet_pipeline.run_adversarial_critic(
            pd,
            rev,
            pass_name=pass_name,
            ref_tiles_dir=args.get("ref_tiles_dir"),
            before_pass=before_pass,
        )
    return {
        **render_res,
        "matrix": matrix_res,
        "critic": critic_res,
    }


def _h_run_full_gauntlet_backend(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import gauntlet_backend

    return gauntlet_backend.run_full_gauntlet_backend(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        mode=str(args.get("mode") or "fast"),
        image_provider=str(args.get("image_provider") or "agy_cli"),
        agy_model=str(args.get("agy_model") or "auto"),
        samples=int(args.get("samples") or 28),
        res_scale=float(args.get("res_scale") or 1.0),
        force_regen_refs=bool(args.get("force_regen_refs", False)),
    )


def _h_run_sovereign_agent_studio(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import sovereign_agent_studio

    return sovereign_agent_studio.run_sovereign_studio(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        max_rounds=(int(args["max_rounds"]) if args.get("max_rounds") is not None else None),
        orchestrator_model=str(args.get("orchestrator_model") or "auto"),
        critic_model=str(args.get("critic_model") or "auto"),
        draft_samples=int(args.get("draft_samples") or 28),
        final_samples=int(args.get("final_samples") or 192),
        target_score=int(args.get("target_score") or 88),
    )


def _h_sync_contract_to_openbim(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import multimodal_bim_pipeline

    return multimodal_bim_pipeline.sync_contract_to_openbim_spec(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        contract_path=(str(args["contract_path"]) if args.get("contract_path") else None),
        rebuild_bim=bool(args.get("rebuild_bim", True)),
    )


def _h_audit_construction_readiness(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import construction_signoff_auditor

    return construction_signoff_auditor.run_construction_readiness_audit(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        write_reports=bool(args.get("write_reports", True)),
    )


def _h_autofix_handover_blockers(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import construction_signoff_auditor

    return construction_signoff_auditor.autofix_handover_blockers(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        rebuild_zip=bool(args.get("rebuild_zip", True)),
    )


def _h_inspect_interior_collisions_3d(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import sovereign_3d_inspector

    rep = sovereign_3d_inspector.inspect_sovereign_blend(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        checks=("collisions",),
        blend_path=(str(args["blend_path"]) if args.get("blend_path") else None),
    )
    return {"ok": bool((rep.get("collisions") or {}).get("ok", True)), "blend_path": rep.get("blend_path"), **(rep.get("collisions") or {})}


def _h_audit_3d_element_parity(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import sovereign_3d_inspector

    rep = sovereign_3d_inspector.inspect_sovereign_blend(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        checks=("parity", "element_parity"),
        blend_path=(str(args["blend_path"]) if args.get("blend_path") else None),
    )
    ep = rep.get("element_parity") or {}
    return {"ok": bool(ep.get("ok", False)) and bool((rep.get("parity_2d_3d") or {}).get("ok", True)), "blend_path": rep.get("blend_path"), "parity_2d_3d": rep.get("parity_2d_3d"), **ep}


def _h_verify_camera_sightlines(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import sovereign_3d_inspector

    rep = sovereign_3d_inspector.inspect_sovereign_blend(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        checks=("sightlines",),
        blend_path=(str(args["blend_path"]) if args.get("blend_path") else None),
    )
    return {"ok": bool((rep.get("sightlines") or {}).get("ok", True)), "blend_path": rep.get("blend_path"), **(rep.get("sightlines") or {})}


def _h_audit_scene_materials_pbr(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import sovereign_3d_inspector

    rep = sovereign_3d_inspector.inspect_sovereign_blend(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        checks=("materials",),
        blend_path=(str(args["blend_path"]) if args.get("blend_path") else None),
    )
    return {"ok": bool((rep.get("materials") or {}).get("ok", True)), "blend_path": rep.get("blend_path"), **(rep.get("materials") or {})}


def _h_check_2d_ergonomic_clearances(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import consultant_2d_agent

    contract = args.get("spatial_contract")
    if not isinstance(contract, dict) and args.get("contract_path") and os.path.isfile(str(args["contract_path"])):
        with open(str(args["contract_path"]), encoding="utf-8") as cf:
            contract = json.load(cf)
    if not isinstance(contract, dict):
        raise ValueError("Missing `spatial_contract` or valid `contract_path`.")
    return consultant_2d_agent.check_2d_ergonomic_clearances(
        contract,
        float(args.get("site_width_m") or 8.0),
        float(args.get("site_length_m") or 8.0),
    )


def _h_audit_design_sanity(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import design_sanity_auditor, engine as E

    contract = args.get("spatial_contract")
    if isinstance(contract, dict):
        return design_sanity_auditor.audit_contract_sanity_2d(
            contract,
            float(args.get("site_width_m") or 8.0),
            float(args.get("site_length_m") or 8.0),
        )
    pdir = str(args.get("project_dir") or "").strip()
    if not pdir:
        raise ValueError("Provide `project_dir` or `spatial_contract`.")
    rev = str(args.get("rev") or "rev1")
    spec, spath = E.load_spec(pdir, rev)
    auto_rep = bool(args.get("auto_repair", False))
    res = design_sanity_auditor.audit_design_sanity(spec, auto_repair=auto_rep)
    if auto_rep and res.get("repairedRooms"):
        with open(spath, "w", encoding="utf-8") as sf:
            json.dump(spec, sf, ensure_ascii=False, indent=2)
    return res


def _h_generate_concept_3d_from_2d(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import consultant_2d_agent

    contract = args.get("spatial_contract")
    if not isinstance(contract, dict) and args.get("contract_path") and os.path.isfile(str(args["contract_path"])):
        with open(str(args["contract_path"]), encoding="utf-8") as cf:
            contract = json.load(cf)
    if not isinstance(contract, dict):
        raise ValueError("Missing `spatial_contract` or valid `contract_path`.")
    out_p = str(args.get("out_path") or "").strip()
    if not out_p and args.get("project_dir"):
        out_p = os.path.join(os.path.abspath(str(args["project_dir"])), "inputs", "concept_3d_preview_v1.png")
    if not out_p:
        raise ValueError("Provide `out_path` or `project_dir`.")
    return consultant_2d_agent.generate_3d_concept_preview_from_2d(
        contract,
        str(args.get("plan2d_png_path") or "") or None,
        out_p,
        land_width_m=float(args.get("site_width_m") or 8.0),
        land_length_m=float(args.get("site_length_m") or 8.0),
        floors=max(1, int(args.get("floors") or 1)),
        user_prompt=str(args.get("user_prompt") or ""),
        style_hint=str(args.get("style_hint") or ""),
        timeout_s=int(args.get("timeout_s") or 120),
    )


def _h_export_showcase_video(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import video_showcase

    return video_showcase.export_architectural_showcase_video(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        fps=int(args.get("fps") or 30),
        seconds_per_slide=float(args.get("seconds_per_slide") or 3.0),
        width=int(args.get("width") or 1280),
        height=int(args.get("height") or 720),
    )


def _h_export_3d_turntable_video(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import video_showcase

    return video_showcase.export_architectural_3d_turntable_video(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        mode=str(args.get("mode") or "hero_arc"),
        frames=int(args.get("frames") or 30),
        fps=int(args.get("fps") or 24),
        samples=int(args.get("samples") or 12),
        width=int(args.get("width") or 960),
        height=int(args.get("height") or 540),
        lighting=str(args.get("lighting") or "auto"),
    )


def _h_apply_project_pricebook(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import pricebook_manager

    return pricebook_manager.apply_project_pricebook(
        str(args["project_dir"]),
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


def _h_export_structural_handoff(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import engine as E, rebar_bbs, struct_detailing
    from .arch.chat_edit import project_lock
    from .arch.flow_io import _write_json

    pd = str(args["project_dir"])
    rev = str(args.get("rev") or "rev1")
    spec, spath = E.load_spec(pd, rev)
    if not spec.get("structural_detailing"):
        struct_detailing.compute_structural_detailing(spec)
        with project_lock(pd, "tổng hợp sơ bộ TCVN 5574 trước xuất phiếu thẩm tra"):
            _write_json(spath, spec)
    rdir = os.path.dirname(os.path.abspath(spath))
    handoff = struct_detailing.export_structural_handoff_package(spec, os.path.join(rdir, "build", "structure_handoff"))
    bbs_info = rebar_bbs.compute_approved_bbs(spec)
    return {
        "ok": True,
        "rev": rev,
        "csv_path": handoff["csv_path"],
        "json_path": handoff["json_path"],
        "draft_bars_count": int(handoff.get("bar_rows") or handoff.get("draft_bars_count") or 0),
        "bbs_approved": bool(bbs_info.get("approved")),
        "approver_name": bbs_info.get("approver_name"),
        "approval_id": bbs_info.get("approval_id"),
    }


def _h_apply_engineer_rebar_approval(args: dict[str, Any]) -> dict[str, Any]:
    import json as _json
    from .arch import bim_history, drawings_2d, engine as E, ifc_builder, rebar_bbs, struct_detailing
    from .arch.chat_edit import project_lock
    from .arch.cost_vn import estimate_project_cost, export_cost_deliverables
    from .arch.flow_io import _write_json
    from .arch.qto_engine import compute_project_qto

    pd = str(args["project_dir"])
    rev = str(args.get("rev") or "rev1")
    approver_name = str(args.get("approver_name") or "").strip()
    approval_id = str(args.get("approval_id") or "").strip()
    approved_date = str(args.get("approved_date") or "").strip()

    bars = args.get("bars")
    if bars is None and args.get("bars_json"):
        parsed = _json.loads(str(args["bars_json"]))
        if isinstance(parsed, dict):
            bars = parsed.get("bars")
            if not approver_name and parsed.get("approver_name"):
                approver_name = str(parsed["approver_name"])
            if not approval_id and parsed.get("approval_id"):
                approval_id = str(parsed["approval_id"])
            if not approved_date and parsed.get("approved_date"):
                approved_date = str(parsed["approved_date"])
        elif isinstance(parsed, list):
            bars = parsed

    if bars is None and not bool(args.get("confirm_draft_bars")):
        raise ValueError("Cần nạp danh sách thép `bars`/`bars_json` hoặc đánh dấu `confirm_draft_bars=True` sau khi Kỹ sư kiểm toán.")

    spec, spath = E.load_spec(pd, rev)
    before_spec = copy.deepcopy(spec)
    updated = copy.deepcopy(spec)
    bbs = struct_detailing.apply_engineer_rebar_approval(
        updated,
        approver_name=approver_name,
        approval_id=approval_id,
        bars=bars,
        approved_date=approved_date,
    )
    updated["approved_geotech_foundation"] = True
    with project_lock(pd, "kỹ sư kết cấu ký duyệt BBS cốt thép"):
        _write_json(spath, updated)

    rdir = os.path.dirname(os.path.abspath(spath))
    pb_path = E.project_pricebook(pd)
    qto = compute_project_qto(updated, pricebook_path=pb_path)
    est = estimate_project_cost(updated, qto, pricebook_path=pb_path)
    export_cost_deliverables(qto, est, os.path.join(rdir, "cost"))
    bbs_csv_path = rebar_bbs.export_bbs_csv(bbs, os.path.join(rdir, "cost", "bbs.csv"))
    ifc_res = ifc_builder.compile_ifc4(updated, os.path.join(rdir, "build", "design.ifc"))
    from .arch.struct_drawings import generate_struct_shop_drawing_pdf

    struct_pdf_res = generate_struct_shop_drawing_pdf(updated, qto, est, os.path.join(rdir, "drawings"))
    tx = bim_history.commit_transaction(
        pd,
        rev,
        actor="user",
        source="engineer_bbs_approval",
        severity="major",
        prompt=f"Kỹ sư {approver_name} ({approval_id}) phê duyệt bảng thép BBS",
        summary_vi=[
            f"Đã mở khóa bảng thống kê thép BBS bởi {approver_name} ({approval_id}): {bbs.get('total_net_mass_kg', 0):.1f} kg",
            f"Đồng bộ IFC4 ({ifc_res['counts'].get('reinforcing_bars', 0)} thanh thép) & Hồ sơ Kết cấu A3",
        ],
        tool_calls=[{"tool": "bim_apply_engineer_rebar_approval", "args": {"approver_name": approver_name, "approval_id": approval_id}}],
        before_spec=before_spec,
        after_spec=updated,
        metrics={
            "total_net_mass_kg": bbs.get("total_net_mass_kg"),
            "ifc_rebar_count": ifc_res["counts"].get("reinforcing_bars", 0),
        },
    )
    return {
        "ok": True,
        "rev": rev,
        "txUid": tx.get("txUid"),
        "bbs": bbs,
        "ifc_rebar_count": ifc_res["counts"].get("reinforcing_bars", 0),
        "bbs_csv_path": bbs_csv_path,
        "struct_pdf_path": struct_pdf_res.get("pdf_path"),
    }


def _h_add_louver_system(args: dict[str, Any]) -> dict[str, Any]:
    from .arch.kit import louver_system

    return louver_system.apply_louver_system_to_project(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        facade=str(args.get("facade") or "auto"),
        storey_id=str(args.get("storey_id") or "F2"),
        orientation=str(args.get("orientation") or "vertical"),
        pattern=str(args.get("pattern") or "uniform"),
        material=str(args.get("material") or "wood_plastic"),
        slat_width_mm=float(args.get("slat_width_mm") or 60.0),
        slat_depth_mm=float(args.get("slat_depth_mm") or 120.0),
        spacing_mm=float(args.get("spacing_mm") or 120.0),
        blade_angle_deg=(float(args["blade_angle_deg"]) if args.get("blade_angle_deg") is not None else None),
        coverage_ratio=float(args.get("coverage_ratio") or 0.45),
        cutout_openings=bool(args.get("cutout_openings", True)),
        rebuild_ifc=bool(args.get("rebuild_ifc", False)),
    )


def _h_build_vn_smart_roof(args: dict[str, Any]) -> dict[str, Any]:
    from .arch.kit import vn_smart_roof

    return vn_smart_roof.apply_vn_smart_roof_to_project(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        roof_style=str(args.get("roof_style") or "mai_nhat"),
        pitch_deg=(float(args["pitch_deg"]) if args.get("pitch_deg") is not None else None),
        overhang_mm=(float(args["overhang_mm"]) if args.get("overhang_mm") is not None else None),
        truss_spacing_mm=float(args.get("truss_spacing_mm") or 1200.0),
        batten_spacing_mm=float(args.get("batten_spacing_mm") or 330.0),
        tiles_per_m2=float(args.get("tiles_per_m2") or 10.5),
        waste_pct=float(args.get("waste_pct") or 5.0),
        tile_color_hex=str(args.get("tile_color_hex") or "#334155"),
        rebuild_ifc=bool(args.get("rebuild_ifc", False)),
    )


def _h_build_vn_gate_fence(args: dict[str, Any]) -> dict[str, Any]:
    from .arch.kit import vn_gate_fence

    return vn_gate_fence.apply_vn_gate_fence_to_project(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        gate_style=str(args.get("gate_style") or "cnc_steel"),
        leaves=int(args.get("leaves") or 4),
        gate_width_mm=(float(args["gate_width_mm"]) if args.get("gate_width_mm") is not None else None),
        gate_height_mm=float(args.get("gate_height_mm") or 2400.0),
        fence_style=str(args.get("fence_style") or "brick_wood_slat"),
        fence_height_mm=float(args.get("fence_height_mm") or 2200.0),
        has_canopy=bool(args.get("has_canopy", False)),
        has_side_gate=bool(args.get("has_side_gate", True)),
        color_hex=(str(args["color_hex"]) if args.get("color_hex") else None),
        rebuild_ifc=bool(args.get("rebuild_ifc", False)),
    )


def _h_build_vn_kitchen_cabinet(args: dict[str, Any]) -> dict[str, Any]:
    from .arch.kit import vn_kitchen_cabinet

    return vn_kitchen_cabinet.apply_vn_kitchen_cabinet_to_project(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        layout=str(args.get("layout") or "l_shape"),
        storey_id=str(args.get("storey_id") or "F1"),
        has_island=bool(args.get("has_island", False)),
        island_length_mm=float(args.get("island_length_mm") or 1800.0),
        material=str(args.get("material") or "mdf_acrylic"),
        stone_type=str(args.get("stone_type") or "white_quartz"),
        color_hex=(str(args["color_hex"]) if args.get("color_hex") else None),
        rebuild_ifc=bool(args.get("rebuild_ifc", False)),
    )


# ---------------- Tool Registry (64 standardized OpenBIM, Multimodal, MEP, Parametric Kit, Role 7 & Sovereign Studio tools) ----------------

def _h_dossier_plan_sheets(args: dict[str, Any]) -> dict[str, Any]:
    from .arch.dossier import master_assembler

    return master_assembler.plan_full_dossier(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        mode=str(args.get("mode") or "full"),
    )


def _h_dossier_render_sheet(args: dict[str, Any]) -> dict[str, Any]:
    from .arch.dossier import master_assembler

    return master_assembler.render_single_sheet(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        sheet_code=str(args.get("sheet_code") or "KT-01"),
        out_pdf=args.get("out_pdf"),
        render_png=bool(args.get("render_png", True)),
    )


def _h_dossier_build_all(args: dict[str, Any]) -> dict[str, Any]:
    from .arch.dossier import master_assembler

    return master_assembler.assemble_master_dossier(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        mode=str(args.get("mode") or "full"),
        company_dir=args.get("company_dir"),
        rebuild_disciplines=bool(args.get("rebuild_disciplines", True)),
        parallel=bool(args.get("parallel", True)),
        run_grader=bool(args.get("run_grader", True)),
    )


def _h_dossier_inspect_sheet_qa(args: dict[str, Any]) -> dict[str, Any]:
    from .arch.dossier import master_assembler

    return master_assembler.inspect_dossier_sheets_qa(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
        max_raster_pages=int(args.get("max_raster_pages") or 8),
    )


def _h_dossier_run_parallel_agents(args: dict[str, Any]) -> dict[str, Any]:
    from .arch.rpc_handlers.gauntlet_handover import _dossier_run_parallel_agents

    return _dossier_run_parallel_agents(args, lambda *_a: None)


def _h_dossier_grade_quality(args: dict[str, Any]) -> dict[str, Any]:
    from .arch.rpc_handlers.gauntlet_handover import _dossier_grade_quality

    return _dossier_grade_quality(args, lambda *_a: None)


def _h_dossier_run_sovereign_studio(args: dict[str, Any]) -> dict[str, Any]:
    from .arch.rpc_handlers.gauntlet_handover import _dossier_run_sovereign_studio

    return _dossier_run_sovereign_studio(args, lambda *_a: None)


def _h_dossier_sovereign_status(args: dict[str, Any]) -> dict[str, Any]:
    from .arch.rpc_handlers.gauntlet_handover import _dossier_sovereign_status

    return _dossier_sovereign_status(args, lambda *_a: None)


def _h_dossier_targeted_refine(args: dict[str, Any]) -> dict[str, Any]:
    from .arch.rpc_handlers.gauntlet_handover import _dossier_targeted_refine

    return _dossier_targeted_refine(args, lambda *_a: None)


def _h_dossier_visual_audit(args: dict[str, Any]) -> dict[str, Any]:
    from .arch.rpc_handlers.gauntlet_handover import _dossier_visual_audit

    return _dossier_visual_audit(args, lambda *_a: None)


def _h_family_register_custom(args: dict[str, Any]) -> dict[str, Any]:
    from .arch import bim_families

    payload = {k: v for k, v in args.items() if k != "project_dir"}
    fid = str(payload.get("family_id") or payload.get("id") or "")
    cat = str(payload.get("category") or "furniture")
    return {"ok": True, "family": bim_families.register_custom_family(fid, cat, payload)}


MCP_TOOL_SPECS: list[dict[str, Any]] = [
    {"name": "bim_get_project_summary", "description": "Read project BIM overview, element counts, schema stage, and SQLite history cursor.", "readOnly": True, "inputSchema": _schema_props(_proj_props(), ["project_dir"]), "handler": _h_get_project_summary},
    {"name": "bim_list_storeys_and_spaces", "description": "List all building storeys (elevation/height in mm) and functional spaces.", "readOnly": True, "inputSchema": _schema_props(_proj_props(), ["project_dir"]), "handler": _h_list_storeys_and_spaces},
    {"name": "bim_get_element_by_guid", "description": "Inspect full JSON BIM element metadata by IFC GlobalId or element ID.", "readOnly": True, "inputSchema": _schema_props(_proj_props({"guid": {"type": "string", "description": "IFC GlobalId or element id"}}), ["project_dir", "guid"]), "handler": _h_get_element_by_guid},
    {"name": "bim_get_qto_and_boq", "description": "Compute Mode 1 quick m² estimate and Mode 2 itemized QTO/BOQ.", "readOnly": True, "inputSchema": _schema_props(_proj_props(), ["project_dir"]), "handler": _h_get_qto_and_boq},
    {"name": "bim_run_qa_gates", "description": "Run deterministic TCVN / OpenBIM QA & IDS checks (`A1..A6`, `D1..D4`, `X3`).", "readOnly": True, "inputSchema": _schema_props(_proj_props(), ["project_dir"]), "handler": _h_run_qa_gates},
    {"name": "bim_list_locks", "description": "List locked BIM elements/parts protected from AI modification.", "readOnly": True, "inputSchema": _schema_props({"project_dir": {"type": "string"}}, ["project_dir"]), "handler": _h_list_locks},
    {"name": "bim_list_cad_tools", "description": "List the 12 parametric OpenCASCADE B-Rep architectural CAD tools and default parameters.", "readOnly": True, "inputSchema": _schema_props({}), "handler": _h_list_cad_tools},
    {"name": "bim_preview_chat_edit", "description": "Safe Preview: simulate any Vietnamese natural-language BIM/CAD/2D edit without writing to design_spec.json; returns txUid + ΔCost + ΔGFA + QA.", "readOnly": True, "inputSchema": _schema_props(_proj_props({"prompt": {"type": "string"}, "stage_id": {"type": "integer", "default": 5}, "target_guid": {"type": "string"}}), ["project_dir", "prompt"]), "handler": _h_preview_chat_edit},
    {"name": "bim_update_bim_params", "description": "Update parametric architectural dimensions (storey heights, wall thickness, openings, roof pitch, stair width) with SQLite history.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"params": {"type": "object"}, "rebuild_ifc": {"type": "boolean", "default": True}}), ["project_dir", "params"]), "handler": _h_update_bim_params},
    {"name": "bim_update_site_polygon", "description": "Set polygonal site boundary from local mm vertices or VN-2000 coordinates and check QCVN 01 density/setbacks.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"vn2000_coords_m": {"type": "array"}, "polygon_mm": {"type": "array"}, "road_width_m": {"type": "number"}, "rebuild_ifc": {"type": "boolean", "default": True}}), ["project_dir"]), "handler": _h_update_site_polygon},
    {"name": "bim_cad_preview", "description": "Simulate OpenCASCADE B-Rep complex geometry tools (curved wall, arch window, louvers, skylight, spiral stair) and stage Preview in SQLite.", "readOnly": True, "inputSchema": _schema_props(_proj_props({"prompt": {"type": "string"}, "tool_calls": {"type": "array"}, "target_guid": {"type": "string"}}), ["project_dir"]), "handler": _h_cad_preview},
    {"name": "bim_cad_apply", "description": "Commit a staged B-Rep previewId (or direct tool_calls) into design_spec.json, IFC4 (`IfcTriangulatedFaceSet`), GLB, QTO, and SQLite.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"preview_id": {"type": "string"}, "prompt": {"type": "string"}, "tool_calls": {"type": "array"}, "target_guid": {"type": "string"}, "rebuild_ifc": {"type": "boolean", "default": True}}), ["project_dir"]), "handler": _h_cad_apply},
    {"name": "bim_set_part_material", "description": "Change material color hex or material ID of an architectural part (walls, facade, roof, windows, gateFence) and log Undo.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"part_id": {"type": "string"}, "color_hex": {"type": "string"}, "material_id": {"type": "string"}}), ["project_dir", "part_id", "color_hex"]), "handler": _h_set_part_material},
    {"name": "bim_update_structure_spec", "description": "Update foundation type, concrete grade, or steel grade and run TCVN 5574 preliminary structural sizing.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"foundation_type": {"type": "string"}, "concrete_grade": {"type": "string"}, "steel_grade": {"type": "string"}}), ["project_dir"]), "handler": _h_update_structure_spec},
    {"name": "bim_check_mep_clashes", "description": "Scan MEP conduits vs structural beams/columns for clashes.", "readOnly": True, "inputSchema": _schema_props(_proj_props({"force_detect": {"type": "boolean", "default": True}}), ["project_dir"]), "handler": _h_check_mep_clashes},
    {"name": "bim_fix_mep_clashes", "description": "Auto-reroute colliding MEP pipes/ducts below beams, register sleeves, and rebuild IFC4.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"clash_ids": {"type": "array"}}), ["project_dir"]), "handler": _h_fix_mep_clashes},
    {"name": "bim_import_engineer_bbs", "description": "Import engineer-approved Bar Bending Schedule (BBS) and geotechnical approval to unlock structural rebar quantities.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"bbs_payload": {"type": "object"}, "approved_geotech": {"type": "boolean", "default": True}, "rebuild_ifc": {"type": "boolean", "default": True}}), ["project_dir", "bbs_payload"]), "handler": _h_import_engineer_bbs},
    {"name": "bim_tx_apply", "description": "Atomically Apply a staged `preview` transaction (`tx_uid`) with automatic Rollback protection on error.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"tx_uid": {"type": "string"}, "rebuild_ifc": {"type": "boolean", "default": True}, "rebuild_drawings": {"type": "boolean", "default": True}}), ["project_dir", "tx_uid"]), "handler": _h_tx_apply},
    {"name": "bim_tx_cancel", "description": "Cancel a staged `preview` transaction without modifying the BIM model.", "readOnly": False, "inputSchema": _schema_props({"project_dir": {"type": "string"}, "tx_uid": {"type": "string"}}, ["project_dir", "tx_uid"]), "handler": _h_tx_cancel},
    {"name": "bim_history_list", "description": "List transaction timeline and `canUndo`/`canRedo` flags from `project_history.sqlite`.", "readOnly": True, "inputSchema": _schema_props(_proj_props({"limit": {"type": "integer", "default": 50}, "include_previews": {"type": "boolean", "default": False}}), ["project_dir"]), "handler": _h_history_list},
    {"name": "bim_history_undo", "description": "Undo the latest applied BIM transaction and synchronize spec, IFC4, GLB, and QTO.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"rebuild_ifc": {"type": "boolean", "default": True}}), ["project_dir"]), "handler": _h_history_undo},
    {"name": "bim_history_redo", "description": "Redo the most recently undone BIM transaction and synchronize spec, IFC4, GLB, and QTO.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"rebuild_ifc": {"type": "boolean", "default": True}}), ["project_dir"]), "handler": _h_history_redo},
    {"name": "bim_history_rollback", "description": "Time-travel project state back to a specific `target_tx_uid` snapshot in SQLite history.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"target_tx_uid": {"type": "string"}, "rebuild_ifc": {"type": "boolean", "default": True}}), ["project_dir", "target_tx_uid"]), "handler": _h_history_rollback},
    {"name": "bim_history_diff", "description": "Diff structural/architectural counts, roof, materials, and B-Rep features between two `tx_uid` records.", "readOnly": True, "inputSchema": _schema_props({"project_dir": {"type": "string"}, "tx_a": {"type": "string"}, "tx_b": {"type": "string"}}, ["project_dir", "tx_a", "tx_b"]), "handler": _h_history_diff},
    {"name": "bim_lock_element", "description": "Lock or unlock an element GlobalId or architectural part against AI modifications.", "readOnly": False, "inputSchema": _schema_props({"project_dir": {"type": "string"}, "element_id": {"type": "string"}, "locked": {"type": "boolean", "default": True}, "by": {"type": "string"}, "note": {"type": "string"}}, ["project_dir", "element_id"]), "handler": _h_lock_element},
    {"name": "bim_export_ifc4", "description": "Compile Native IFC4 file (`design.ifc`) from current `design_spec.json`.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"out_path": {"type": "string"}}), ["project_dir"]), "handler": _h_export_ifc4},
    {"name": "bim_export_glb", "description": "Export fast standalone 3D GLB binary mesh (`building_standalone.glb`).", "readOnly": False, "inputSchema": _schema_props(_proj_props({"out_path": {"type": "string"}}), ["project_dir"]), "handler": _h_export_glb},
    {"name": "bim_export_drawings_and_handover", "description": "Generate A3 CAD/PDF drawing sheets, DXF files, COBie XLSX, and BCF handover package.", "readOnly": False, "inputSchema": _schema_props(_proj_props(), ["project_dir"]), "handler": _h_export_drawings_and_handover},
    {"name": "bim_list_families", "description": "List Unified BIM Family definitions (furniture/sanitary SKUs, exact bbox_mm, clearance_mm, subtypes) shared across 2D, 3D & IFC4.", "readOnly": True, "inputSchema": _schema_props({"category": {"type": "string"}, "subtype": {"type": "string"}, "max_w_mm": {"type": "number"}, "max_d_mm": {"type": "number"}}), "handler": _h_list_families},
    {"name": "bim_solve_floorplan_layout", "description": "Solve conflict-free 2D room rectangles using OR-Tools CP-SAT from an LLM room program (no overlap, valid proportions/aspect ratios).", "readOnly": False, "inputSchema": _schema_props(_proj_props({"storey_id": {"type": "string", "default": "F2"}, "rooms_program": {"type": "array"}, "apply": {"type": "boolean", "default": False}, "rebuild_ifc": {"type": "boolean", "default": True}}), ["project_dir", "rooms_program"]), "handler": _h_solve_floorplan_layout},
    {"name": "bim_place_room_furniture", "description": "Place catalog furniture/sanitary SKUs inside a target room using Shapely containment, door-swing clearance, and automatic bed size step-down.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"storey_id": {"type": "string"}, "space_id": {"type": "string"}, "skus": {"type": "array"}, "apply": {"type": "boolean", "default": True}, "rebuild_ifc": {"type": "boolean", "default": True}}), ["project_dir", "storey_id", "space_id"]), "handler": _h_place_room_furniture},
    {"name": "bim_validate_spatial_layout", "description": "Run 5 Shapely geometric critic gates (room proportions, fixture containment, overlaps, door clearance, WC sanitary rules).", "readOnly": True, "inputSchema": _schema_props(_proj_props(), ["project_dir"]), "handler": _h_validate_spatial_layout},
    {"name": "bim_auto_repair_spatial_layout", "description": "Automatically repair room fixture containment, overlap, door clashes, and duplicate WC toilets, syncing GLB, IFC4 & SQLite history.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"rebuild_ifc": {"type": "boolean", "default": True}}), ["project_dir"]), "handler": _h_auto_repair_spatial_layout},
    {"name": "bim_audit_3d_scene", "description": "Audit 3D blueprint_3d geometry for slab-piercing doors/windows, floating orphan frames, stair-door clashes, tree-in-house errors, and 2D<->3D parity.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"auto_sanitize": {"type": "boolean", "default": False}}), ["project_dir"]), "handler": _h_audit_3d_scene},
    {"name": "bim_visual_qa_critic", "description": "Render 4-panel orthographic/section/plan/isometric diagnostic PNG sheet and compute 3-Gate Visual & Geometric QA scorecard.", "readOnly": True, "inputSchema": _schema_props(_proj_props({"use_vlm": {"type": "boolean", "default": False}}), ["project_dir"]), "handler": _h_visual_qa_critic},
    {"name": "bim_text_to_project", "description": "Text-to-BIM: compile a Vietnamese/English natural-language brief into a complete OpenBIM project (2D, 3D, B-Rep features, IFC4, GLB) and run 3-Gate QA.", "readOnly": False, "inputSchema": _schema_props({"projects_root": {"type": "string"}, "prompt": {"type": "string"}, "width_m": {"type": "number"}, "length_m": {"type": "number"}, "floors": {"type": "integer"}, "bedrooms": {"type": "integer"}, "style_id": {"type": "string"}, "building_type": {"type": "string"}, "project_code": {"type": "string"}, "auto_cad_features": {"type": "boolean", "default": True}, "build_ifc": {"type": "boolean", "default": True}, "build_glb": {"type": "boolean", "default": True}}, ["prompt"]), "handler": _h_text_to_project},
    {"name": "bim_facade_image_to_project", "description": "Facade Image-to-BIM: analyze a local exterior photo/sketch via Pillow CV (+ optional local VLM) and synthesize a matching 3D OpenBIM building + IFC4.", "readOnly": False, "inputSchema": _schema_props({"projects_root": {"type": "string"}, "image_path": {"type": "string"}, "prompt": {"type": "string"}, "width_m": {"type": "number"}, "length_m": {"type": "number"}, "floors": {"type": "integer"}, "bedrooms": {"type": "integer"}, "project_code": {"type": "string"}, "use_vlm": {"type": "boolean", "default": False}, "build_ifc": {"type": "boolean", "default": True}, "build_glb": {"type": "boolean", "default": True}}, ["image_path"]), "handler": _h_facade_image_to_project},
    {"name": "bim_floorplan_image_to_bim", "description": "2D Floorplan Image-to-BIM: vectorize a local raster floorplan/sketch into wall grids & rooms, solve CP-SAT + Shapely furniture layout, and compile IFC4 + GLB.", "readOnly": False, "inputSchema": _schema_props({"projects_root": {"type": "string"}, "image_path": {"type": "string"}, "site_width_m": {"type": "number", "default": 5.0}, "site_length_m": {"type": "number", "default": 18.0}, "floors": {"type": "integer", "default": 1}, "bedrooms": {"type": "integer"}, "storey_id": {"type": "string", "default": "F1"}, "room_hints": {"type": "array"}, "project_code": {"type": "string"}, "use_vlm": {"type": "boolean", "default": False}, "build_ifc": {"type": "boolean", "default": True}, "build_glb": {"type": "boolean", "default": True}}, ["image_path"]), "handler": _h_floorplan_image_to_bim},
    {"name": "bim_dxf_floorplan_to_bim", "description": "2D CAD (.dxf/.dwg) Wall-Pair Centerline Parser: extract wall centerlines, thicknesses, doors, windows, and closed rooms into OpenBIM + IFC4 + GLB.", "readOnly": False, "inputSchema": _schema_props({"projects_root": {"type": "string"}, "cad_path": {"type": "string"}, "floors": {"type": "integer", "default": 1}, "storey_id": {"type": "string", "default": "F1"}, "project_code": {"type": "string"}, "build_ifc": {"type": "boolean", "default": True}, "build_glb": {"type": "boolean", "default": True}}, ["cad_path"]), "handler": _h_dxf_floorplan_to_bim},
    {"name": "bim_decoupled_scene_manifest", "description": "Export Decoupled Proxy/High-Poly Scene Manifest JSON separating architectural shell from Asset_ID furniture instances for 60 FPS WebGL InstancedMesh.", "readOnly": True, "inputSchema": _schema_props(_proj_props({"proxy_url_prefix": {"type": "string", "default": "/api/cadfabric/assets/proxy"}}), ["project_dir"]), "handler": _h_decoupled_scene_manifest},
    {"name": "bim_text_to_3d_brep", "description": "Text-to-3D Parametric B-Rep: generate exact OpenCASCADE TopoDS_Shape 3D architectural geometry exported to binary .glb and optional CAD .step file.", "readOnly": False, "inputSchema": _schema_props({"prompt": {"type": "string"}, "out_glb_path": {"type": "string"}, "out_step_path": {"type": "string"}, "tool_calls": {"type": "array"}, "storey_id": {"type": "string", "default": "F1"}, "project_dir": {"type": "string"}, "rev": {"type": "string", "default": "rev1"}, "apply_to_project": {"type": "boolean", "default": False}}, ["prompt"]), "handler": _h_text_to_3d_brep},
    {"name": "bim_image_to_3d_asset", "description": "Image-to-3D Asset Bridge: convert a local object image/silhouette (offline procedural or localhost TRELLIS.2/Hunyuan3D endpoint) into a normalized .glb + optional Unified BIM Family.", "readOnly": False, "inputSchema": _schema_props({"image_path": {"type": "string"}, "out_glb_path": {"type": "string"}, "prompt": {"type": "string"}, "name": {"type": "string"}, "sku": {"type": "string"}, "category": {"type": "string", "default": "furniture_loose"}, "subtype": {"type": "string", "default": "cabinet"}, "target_bbox_mm": {"type": "array"}, "provider": {"type": "string", "default": "local_procedural"}, "endpoint_url": {"type": "string"}, "register_family": {"type": "boolean", "default": False}, "project_dir": {"type": "string"}}, ["image_path"]), "handler": _h_image_to_3d_asset},
    {"name": "bim_extract_facade_grammar", "description": "Universal Image-to-Grammar: extract style-agnostic FacadeGrammarIR (envelope, sloped/flat/pitched roof, blade walls, glazing glow, louvers, breeze-blocks, greenery, atmosphere) from any local photo.", "readOnly": True, "inputSchema": _schema_props({"image_path": {"type": "string"}, "floors": {"type": "integer"}, "width_m": {"type": "number"}, "length_m": {"type": "number"}, "prompt": {"type": "string"}, "use_vlm": {"type": "boolean", "default": False}}, ["image_path"]), "handler": _h_extract_facade_grammar},
    {"name": "bim_compile_facade_grammar", "description": "Generic FacadeGrammarIR Compiler: compile any compositional FacadeGrammarIR JSON into blueprint_3d (with sloped geometry & emissive glow), GLB, IFC4, SQLite history & 3-Gate QA.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"facade_grammar": {"type": "object"}, "image_path": {"type": "string"}, "max_iters": {"type": "integer", "default": 1}, "rebuild_ifc": {"type": "boolean", "default": True}}), ["project_dir", "facade_grammar"]), "handler": _h_compile_facade_grammar},
    {"name": "bim_refine_3d_to_match_image", "description": "Closed-Loop Visual Fidelity Critic: iteratively render front elevation, compare against any reference photo (silhouette, spatial colors, fins, wood/greenery patches, lighting), patch FacadeGrammarIR & sync GLB/IFC4/QA.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"image_path": {"type": "string"}, "max_iters": {"type": "integer", "default": 3}, "target_score": {"type": "integer", "default": 85}, "use_vlm": {"type": "boolean", "default": False}, "rebuild_ifc": {"type": "boolean", "default": True}}), ["project_dir", "image_path"]), "handler": _h_refine_3d_to_match_image},
    {"name": "bim_design_mep_plumbing_network", "description": "OpenBIM IFC4 Plumbing Engineer: auto-complete wet-room sanitary trios (Toilet + Lavabo + Rain Shower), size supply/drain stacks via Hunter WSFU/DFU (TCVN 4513/4474 & BS EN 806/12056), route 0mm-gap pipes & tanks/pumps/solar/septic/manhole, and sync IFC4/GLB/QTO.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"tol_mm": {"type": "number", "default": 30.0}, "rebuild_ifc": {"type": "boolean", "default": True}}), ["project_dir"]), "handler": _h_design_mep_plumbing_network},
    {"name": "bim_verify_mep_continuity_and_hydraulics", "description": "3D Graph-BFS MEP Continuity & Hydraulic Auditor: verifies 0mm-gap port-to-port connectivity across all tanks, pumps, heaters, septic, manhole, toilets, basins & showers, catches sky-pipes, and checks Hunter WSFU/DFU velocities & 2% gravity slopes.", "readOnly": True, "inputSchema": _schema_props(_proj_props({"tol_mm": {"type": "number", "default": 30.0}}), ["project_dir"]), "handler": _h_verify_mep_continuity_and_hydraulics},
    {"name": "bim_design_mep_electrical_elv", "description": "OpenBIM Electrical & ELV Engineer: generates granular MSB/DB/DB-PUMP-ROOF circuits with RCBO 30mA protection, 3-phase balancing (<=15%), TN-S earthing/SPD, and ELV (Rack 6U, Wi-Fi 6, RJ45, CCTV PoE, Intercom), syncing IFC4 & QTO.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"rebuild_ifc": {"type": "boolean", "default": True}}), ["project_dir"]), "handler": _h_design_mep_electrical_elv},
    {"name": "bim_build_cad_blueprint_4panel", "description": "Stage 00 & 01 OpenBIM + CAD Hybrid Compiler: builds watertight Manifold3D structural CSG solids, syncs IFC4, and exports 4-panel ANSI31 section-hatched CAD blueprints (.dxf/.svg/.png) with storey Z-datums.", "readOnly": False, "inputSchema": _schema_props(_proj_props(), ["project_dir"]), "handler": _h_build_cad_blueprint_4panel},
    {"name": "bim_run_photoreal_gauntlet_pass", "description": "Stage 03-05 Blender 4.2 Cycles 6-Camera Gauntlet Runner: executes Z-datum BMesh imprinting, UVMap_Metric_1m 5-channel PBR shaders, 4 specialist zone plugins, 6-camera Cycles + OIDN showcase (including World-Space BMesh Section A-A Cutaway), and Before-vs-After progression matrix.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"pass_name": {"type": "string", "default": "round_01_refined"}, "apply_zones": {"type": "boolean", "default": True}, "samples": {"type": "integer", "default": 24}, "res_scale": {"type": "number", "default": 1.0}, "cut_x_ratio": {"type": "number", "default": 0.0}, "build_matrix": {"type": "boolean", "default": False}, "before_pass": {"type": "string", "default": "round_00_base"}, "ref_tiles_dir": {"type": "string"}, "custom_albedos": {"type": "object"}}), ["project_dir"]), "handler": _h_run_photoreal_gauntlet_pass},
    {"name": "bim_run_full_gauntlet_backend", "description": "Autonomous GPU-Queued Photorealistic Gauntlet Backend: compiles 4-panel ANSI31 blueprint, generates/caches Nano Banana 4-tile + PBR via AGY CLI (`agy -p`) or Gemini API, AST-validates 4 zone plugins, renders 6-camera Cycles OPTIX showcase + Section A-A Cutaway, Before-vs-After Matrix & Adversarial Critic.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"mode": {"type": "string", "default": "fast"}, "image_provider": {"type": "string", "default": "agy_cli"}, "agy_model": {"type": "string", "default": "auto"}, "samples": {"type": "integer", "default": 28}, "res_scale": {"type": "number", "default": 1.0}, "force_regen_refs": {"type": "boolean", "default": False}}), ["project_dir"]), "handler": _h_run_full_gauntlet_backend},
    {"name": "bim_run_sovereign_agent_studio", "description": "Sovereign Agent-First Clean-Slate Blender Production Studio: equips any configured flagship Orchestrator (`auto`, Gemini 4 Neon/Carbon/Hydrogen, Claude Opus/Sonnet, or Codex) with BIM brief, Nano Banana 4-tile & user photo refs, Poly Haven CC0 cache, and full unrestricted Blender 4.2 OPTIX `bpy`/`bmesh`/Geometry Nodes authority to iteratively build, render, and refine until cinema-grade photorealism (192 spp 1080p + 6-cam + Section A-A + `scene.blend`).", "readOnly": False, "inputSchema": _schema_props(_proj_props({"max_rounds": {"type": "integer", "default": 4}, "orchestrator_model": {"type": "string", "default": "auto"}, "critic_model": {"type": "string", "default": "auto"}, "draft_samples": {"type": "integer", "default": 28}, "final_samples": {"type": "integer", "default": 192}, "target_score": {"type": "integer", "default": 88}}), ["project_dir"]), "handler": _h_run_sovereign_agent_studio},
    {"name": "bim_sync_contract_to_openbim", "description": "Single Source of Truth: sync approved `spatial_layout_contract.json` (`rooms`, `wall_openings`, `interior_doors`) into `design_spec.json`, IFC4, DXF, PDF A3, Stage 04 2D & BOQ.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"contract_path": {"type": "string"}, "rebuild_bim": {"type": "boolean", "default": True}}), ["project_dir"]), "handler": _h_sync_contract_to_openbim},
    {"name": "bim_audit_construction_readiness", "description": "Role 7 Construction-Readiness Sign-Off QA: audits cross-discipline parity, A3 PDF sheets, BOQ/AI blockers vs licensed-engineer holds (`Null != 0`), and ZIP hygiene, writing `00_Bien_Ban_Tham_Tra_Ky_Ket.{md,pdf}`.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"write_reports": {"type": "boolean", "default": True}}), ["project_dir"]), "handler": _h_audit_construction_readiness},
    {"name": "bim_autofix_handover_blockers", "description": "Role 7 Auto-Fix: syncs spatial contract -> OpenBIM/IFC4/CAD/BOQ, optimizes bloated `.blend` meshes, emits Role 7 Sign-Off report, and repackages compact deduplicated Handover ZIP.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"rebuild_zip": {"type": "boolean", "default": True}}), ["project_dir"]), "handler": _h_autofix_handover_blockers},
    {"name": "bim_inspect_interior_collisions_3d", "description": "Fast headless Blender BMesh BVHTree audit detecting 3D furniture-vs-wall and furniture-vs-furniture collisions in `scene.blend`.", "readOnly": True, "inputSchema": _schema_props(_proj_props({"blend_path": {"type": "string"}}), ["project_dir"]), "handler": _h_inspect_interior_collisions_3d},
    {"name": "bim_audit_3d_element_parity", "description": "Deterministic 2D<->3D element parity gate verifying Single-Owner Zone contracts (no duplicate doors/walls/stairs), door swing direction vs `swing_dir`/`hinge_side`, 90-deg arc clashes, sanitary fixture drift, and MEP wall-chase alignment.", "readOnly": True, "inputSchema": _schema_props(_proj_props({"blend_path": {"type": "string"}}), ["project_dir"]), "handler": _h_audit_3d_element_parity},
    {"name": "bim_verify_camera_sightlines", "description": "Fast headless Blender camera-cone raycast audit detecting tall exterior trees/foliage obstructing hero or aerial cameras.", "readOnly": True, "inputSchema": _schema_props(_proj_props({"blend_path": {"type": "string"}}), ["project_dir"]), "handler": _h_verify_camera_sightlines},
    {"name": "bim_audit_scene_materials_pbr", "description": "Fast headless Blender Principled BSDF audit checking PBR texture wiring, UV layers, and accidental flat default white materials.", "readOnly": True, "inputSchema": _schema_props(_proj_props({"blend_path": {"type": "string"}}), ["project_dir"]), "handler": _h_audit_scene_materials_pbr},
    {"name": "bim_check_2d_ergonomic_clearances", "description": "Shapely 2D architectural clearance auditor checking interior/exterior door-swing arcs against fixtures and >= 850mm corridor widths.", "readOnly": True, "inputSchema": _schema_props({"spatial_contract": {"type": "object"}, "contract_path": {"type": "string"}, "site_width_m": {"type": "number", "default": 8.0}, "site_length_m": {"type": "number", "default": 8.0}}), "handler": _h_check_2d_ergonomic_clearances},
    {"name": "bim_audit_design_sanity", "description": "Agent-First Architectural Design Sanity Auditor (S1..S7): detects floating wall fixtures/mirrors, blocked front approaches (e.g. toilet behind vanity), unreachable fixtures, door-swing collisions, dead unused voids, WC uniqueness/privacy issues, and overlaps. Supports auto_repair=True.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"spatial_contract": {"type": "object"}, "site_width_m": {"type": "number", "default": 8.0}, "site_length_m": {"type": "number", "default": 8.0}, "auto_repair": {"type": "boolean", "default": False}})), "handler": _h_audit_design_sanity},
    {"name": "bim_generate_concept_3d_from_2d", "description": "Generate a matching AI 3D architectural isometric cutaway concept preview PNG conditioned strictly on a verified 2D floorplan PNG and spatial_layout_contract.", "readOnly": False, "inputSchema": _schema_props({"project_dir": {"type": "string"}, "spatial_contract": {"type": "object"}, "contract_path": {"type": "string"}, "plan2d_png_path": {"type": "string"}, "out_path": {"type": "string"}, "site_width_m": {"type": "number", "default": 8.0}, "site_length_m": {"type": "number", "default": 8.0}, "floors": {"type": "integer", "default": 1}, "user_prompt": {"type": "string"}, "style_hint": {"type": "string"}, "timeout_s": {"type": "integer", "default": 120}}), "handler": _h_generate_concept_3d_from_2d},
    {"name": "bim_export_showcase_video", "description": "Export 1280x720 H.264 MP4 architectural showcase video (`05_Video_Trinh_Dien_Kien_Truc.mp4`) from final Cycles renders via ffmpeg.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"fps": {"type": "integer", "default": 30}, "seconds_per_slide": {"type": "number", "default": 3.0}, "width": {"type": "integer", "default": 1280}, "height": {"type": "integer", "default": 720}}), ["project_dir"]), "handler": _h_export_showcase_video},
    {"name": "bim_export_3d_turntable_video", "description": "Render a real Blender 4.2 Cycles OPTIX 3D architectural camera fly-by/turntable MP4 (`05_Video_3D_Turntable_Kien_Truc.mp4`, `hero_arc` or `orbit_360`) directly from `scene.blend`.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"mode": {"type": "string", "default": "hero_arc"}, "frames": {"type": "integer", "default": 30}, "fps": {"type": "integer", "default": 24}, "samples": {"type": "integer", "default": 12}, "width": {"type": "integer", "default": 960}, "height": {"type": "integer", "default": 540}, "lighting": {"type": "string", "default": "auto"}}), ["project_dir"]), "handler": _h_export_3d_turntable_video},
    {"name": "bim_apply_project_pricebook", "description": "Apply Vietnam regional pricebook preset or custom contractor CSV/JSON unit rates to `<project>/pricebook.json` and recompute BOQ (`boq.xlsx`, `estimate.pdf`) with `Null != 0` preserved.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"preset_id": {"type": "string"}, "source_id": {"type": "string"}, "effective_from": {"type": "string"}, "effective_to": {"type": "string"}, "vat_included": {"type": "boolean", "default": False}, "regional_multiplier": {"type": "number"}, "csv_text": {"type": "string"}, "custom_rates": {"type": "object"}}), ["project_dir"]), "handler": _h_apply_project_pricebook},
    {"name": "bim_add_louver_system", "description": "Agent-First Auto Lam: analyze site solar orientation, place parametric sun-shading louvers with opening cutouts, compute exact linear meters (`md`) for BOQ, and record undoable SQLite tx.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"facade": {"type": "string", "default": "auto"}, "storey_id": {"type": "string", "default": "F2"}, "orientation": {"type": "string", "default": "vertical"}, "pattern": {"type": "string", "default": "uniform"}, "material": {"type": "string", "default": "wood_plastic"}, "slat_width_mm": {"type": "number", "default": 60}, "slat_depth_mm": {"type": "number", "default": 120}, "spacing_mm": {"type": "number", "default": 120}, "blade_angle_deg": {"type": "number"}, "coverage_ratio": {"type": "number", "default": 0.45}, "cutout_openings": {"type": "boolean", "default": True}, "rebuild_ifc": {"type": "boolean", "default": False}}), ["project_dir"]), "handler": _h_add_louver_system},
    {"name": "bim_build_vn_smart_roof", "description": "Agent-First VN Smart Roof (`mai_nhat`, `mai_thai`, `mansard`): compile sloped roof 3D + steel C75/TS40 trusses, compute exact tile count (`viên`), ridge length (`md`), and truss steel (`kg`) into BOQ without double-counting, and record SQLite tx.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"roof_style": {"type": "string", "default": "mai_nhat"}, "pitch_deg": {"type": "number"}, "overhang_mm": {"type": "number"}, "truss_spacing_mm": {"type": "number", "default": 1200}, "batten_spacing_mm": {"type": "number", "default": 330}, "tiles_per_m2": {"type": "number", "default": 10.5}, "waste_pct": {"type": "number", "default": 5.0}, "tile_color_hex": {"type": "string", "default": "#334155"}, "rebuild_ifc": {"type": "boolean", "default": False}}), ["project_dir"]), "handler": _h_build_vn_smart_roof},
    {"name": "bim_export_structural_handoff", "description": "Export TCVN 5574 preliminary member detailing (`structure_handoff_template.csv` + `approved_rebar_template.json`) for licensed structural engineer review (ETABS/SAP2000).", "readOnly": False, "inputSchema": _schema_props(_proj_props(), ["project_dir"]), "handler": _h_export_structural_handoff},
    {"name": "bim_apply_engineer_rebar_approval", "description": "Apply human structural engineer sign-off (`approver_name`, `approval_id`, `bars`/`bars_json` or `confirm_draft_bars`) to unlock `IfcReinforcingBar`, `bbs.csv`, QTO rebar & approved `S100–S110` PDF (`Null != 0` protected).", "readOnly": False, "inputSchema": _schema_props(_proj_props({"approver_name": {"type": "string"}, "approval_id": {"type": "string"}, "approved_date": {"type": "string"}, "bars": {"type": "array"}, "bars_json": {"type": "string"}, "confirm_draft_bars": {"type": "boolean", "default": False}}), ["project_dir", "approver_name", "approval_id"]), "handler": _h_apply_engineer_rebar_approval},
    {"name": "bim_build_vn_gate_fence", "description": "Agent-First VN Gate & Fence (`cnc_steel`, `alu_cast`, `wood_slat`): compiles 2/4-leaf gate, pillars, side gate, optional canopy, and perimeter fence into 3D, exact m²/md BOQ, and undoable SQLite tx.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"gate_style": {"type": "string", "default": "cnc_steel"}, "leaves": {"type": "integer", "default": 4}, "gate_width_mm": {"type": "number"}, "gate_height_mm": {"type": "number", "default": 2400}, "fence_style": {"type": "string", "default": "brick_wood_slat"}, "fence_height_mm": {"type": "number", "default": 2200}, "has_canopy": {"type": "boolean", "default": False}, "has_side_gate": {"type": "boolean", "default": True}, "color_hex": {"type": "string"}, "rebuild_ifc": {"type": "boolean", "default": False}}), ["project_dir"]), "handler": _h_build_vn_gate_fence},
    {"name": "bim_build_vn_kitchen_cabinet", "description": "Agent-First VN Kitchen Cabinet & Island (`i_shape`, `l_shape`, `u_shape`): aligns with kitchen space & sink, checks >=900mm aisle clearance, computes upper/lower/stone/island linear meters (`md`) for BOQ, and logs SQLite tx.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"layout": {"type": "string", "default": "l_shape"}, "storey_id": {"type": "string", "default": "F1"}, "has_island": {"type": "boolean", "default": False}, "island_length_mm": {"type": "number", "default": 1800}, "material": {"type": "string", "default": "mdf_acrylic"}, "stone_type": {"type": "string", "default": "white_quartz"}, "color_hex": {"type": "string"}, "rebuild_ifc": {"type": "boolean", "default": False}}), ["project_dir"]), "handler": _h_build_vn_kitchen_cabinet},
    {"name": "dossier_plan_sheets", "description": "Plan complete multi-discipline A3 construction dossier sheets (`KT-00`, `KT`, `KC`, `MEP`, `DT`) dynamically from OpenBIM design_spec entities.", "readOnly": True, "inputSchema": _schema_props(_proj_props({"mode": {"type": "string", "default": "full"}}), ["project_dir"]), "handler": _h_dossier_plan_sheets},
    {"name": "dossier_render_sheet", "description": "Render or extract a single A3 Landscape construction sheet (`< 2.0s` SLA, zero Blender invocation) with optional PNG preview.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"sheet_code": {"type": "string", "default": "KT-01"}, "out_pdf": {"type": "string"}, "render_png": {"type": "boolean", "default": True}}), ["project_dir", "sheet_code"]), "handler": _h_dossier_render_sheet},
    {"name": "dossier_build_all", "description": "Assemble all 4 discipline A3 PDFs (`KT`, `KC`, `MEP`, `DT`) + `KT-00` Master Cover into `Ho_So_Tron_Bo_A3.pdf` with global X/N page numbers & 2-level PDF bookmarks.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"mode": {"type": "string", "default": "full"}, "company_dir": {"type": "string"}, "rebuild_disciplines": {"type": "boolean", "default": True}}), ["project_dir"]), "handler": _h_dossier_build_all},
    {"name": "dossier_inspect_sheet_qa", "description": "Run multi-discipline A3 Landscape paper size, bookmark hierarchy, global X/N numbering & BOQ 0-VND parity QA across generated dossier PDFs.", "readOnly": True, "inputSchema": _schema_props(_proj_props({"max_raster_pages": {"type": "integer", "default": 8}}), ["project_dir"]), "handler": _h_dossier_inspect_sheet_qa},
    {"name": "dossier_run_parallel_agents", "description": "Run 4 independent discipline agents (KT, KC, MEP, DT) concurrently in parallel, assemble Master PDF, and grade on the 100-point VN_DOSSIER_STANDARD_V1 rubric.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"mode": {"type": "string", "default": "full"}, "disciplines": {"type": "array"}, "parallel": {"type": "boolean", "default": True}, "assemble_master": {"type": "boolean", "default": True}, "run_grader": {"type": "boolean", "default": True}}), ["project_dir"]), "handler": _h_dossier_run_parallel_agents},
    {"name": "dossier_grade_quality", "description": "Grade generated 4-part + Master construction dossier on the 100-point VN_DOSSIER_STANDARD_V1 completeness, semantic, parity & cold-SLA rubric.", "readOnly": True, "inputSchema": _schema_props(_proj_props({"run_cold_sla_check": {"type": "boolean", "default": True}, "max_raster_pages": {"type": "integer", "default": 6}, "write_reports": {"type": "boolean", "default": True}, "run_visual_critic": {"type": "boolean", "default": False}, "enable_vlm": {"type": "boolean", "default": True}}), ["project_dir"]), "handler": _h_dossier_grade_quality},
    {"name": "dossier_run_sovereign_studio", "description": "Run the 2-Layer Sovereign Agent-First Closed-Loop Dossier Studio (`deterministic` | `agent_qa` | `sovereign_full`) with VLM visual critic, cross-discipline arbitration, py_compile & best-snapshot rollback.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"execution_mode": {"type": "string", "default": "agent_qa"}, "max_rounds": {"type": "integer", "default": 2}, "disciplines": {"type": "array"}, "custom_instruction": {"type": "string"}, "enable_vlm": {"type": "boolean", "default": True}, "provider": {"type": "string", "default": "auto"}, "model": {"type": "string", "default": "auto"}, "resume": {"type": "boolean", "default": False}}), ["project_dir"]), "handler": _h_dossier_run_sovereign_studio},
    {"name": "dossier_sovereign_status", "description": "Read Sovereign Dossier live status, resume checkpoint, arbitration report, visual audit, and 100-point scorecard.", "readOnly": True, "inputSchema": _schema_props(_proj_props(), ["project_dir"]), "handler": _h_dossier_sovereign_status},
    {"name": "dossier_targeted_refine", "description": "Refine one specific A3 drawing sheet (`KT-02`, `KC-04`, `ME-01-03`, `DT-01`, etc.) using its discipline Sovereign Agent, render Before/After PNGs, verify Hard Gates, and re-grade.", "readOnly": False, "inputSchema": _schema_props(_proj_props({"sheet_code": {"type": "string"}, "instruction": {"type": "string"}, "discipline": {"type": "string"}, "enable_vlm": {"type": "boolean", "default": True}}), ["project_dir", "instruction"]), "handler": _h_dossier_targeted_refine},
    {"name": "dossier_visual_audit", "description": "Rasterize representative A3 dossier sheets (`KT`, `KC`, `MEP`, `DT`), run Pixel QA + optional VLM critic, and emit `dossier_visual_audit_contact.png` + `dossier_visual_audit.json`.", "readOnly": True, "inputSchema": _schema_props(_proj_props({"enable_vlm": {"type": "boolean", "default": True}, "max_sheets_per_discipline": {"type": "integer", "default": 2}}), ["project_dir"]), "handler": _h_dossier_visual_audit},
    {"name": "family_register_custom", "description": "Register a unified 2D+3D parametric BIM family (`ports_local_mm`, `pivot`, `representations`, `auto_project_2d`) into the runtime BIM family catalog.", "readOnly": False, "inputSchema": _schema_props({"family_id": {"type": "string"}, "category": {"type": "string", "default": "furniture"}, "name_vi": {"type": "string"}, "bbox_mm": {"type": "array"}, "ports_local_mm": {"type": "object"}, "pivot": {"type": "string", "default": "center_bottom"}, "representations": {"type": "object"}, "auto_project_2d": {"type": "boolean", "default": False}}, ["family_id"]), "handler": _h_family_register_custom},
]

_TOOL_BY_NAME: dict[str, dict[str, Any]] = {t["name"]: t for t in MCP_TOOL_SPECS}


def list_tools() -> list[dict[str, Any]]:
    """Return MCP `tools/list` schema descriptors."""
    return [
        {
            "name": t["name"],
            "description": t["description"],
            "inputSchema": t["inputSchema"],
            "annotations": {"readOnlyHint": bool(t.get("readOnly"))},
        }
        for t in MCP_TOOL_SPECS
    ]


def call_tool(name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
    """Execute a registered BIM/CAD tool with structured error handling."""
    spec = _TOOL_BY_NAME.get(str(name))
    if spec is None:
        raise ValueError(f"Unknown MCP tool `{name}`")
    handler: Callable[[dict[str, Any]], dict[str, Any]] = spec["handler"]
    return handler(dict(arguments or {}))
