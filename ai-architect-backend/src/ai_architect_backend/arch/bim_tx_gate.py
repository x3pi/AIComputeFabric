"""Unified Preview -> Apply Safe AI Editing & Atomic Rollback Transaction Gate."""
from __future__ import annotations

import copy
import os
from typing import Any

import ifcopenshell

from . import bim_history


def _collect_lock_candidates(ops: list[dict], extra: dict[str, Any], bim_cad_parsed: dict[str, Any]) -> list[dict[str, Any]]:
    from . import bim_cad_tools

    lock_candidates = list(ops or [])
    if "bim_params" in extra:
        lock_candidates.append({"op": "bim_params", "target_id": "walls", "storey_id": "F1"})
    if extra.get("plan_updates"):
        lock_candidates.append({"op": "set_part_material", "part_id": "facade", "target_id": "facade"})
    for sop in extra.get("space_ops") or []:
        tid = sop.get("space_id") or "spaces"
        lock_candidates.append({"op": "update_element", "target_id": tid})
    for kc in extra.get("parametric_kit_calls") or []:
        kt = str(kc.get("tool") or "")
        pid = "roof" if "roof" in kt else "facade"
        lock_candidates.append({"op": "set_part_material", "part_id": pid, "target_id": pid})
    for tc in bim_cad_parsed.get("tool_calls") or []:
        tname = str(tc.get("tool") or "")
        p = tc.get("params") or {}
        if p.get("target_guid"):
            lock_candidates.append({"op": "update_element", "target_id": str(p["target_guid"])})
        else:
            meta = bim_cad_tools._TOOL_META.get(tname) or {}
            pid = meta.get("part_id") or "facade"
            lock_candidates.append({"op": "set_part_material", "part_id": pid, "target_id": pid})
    return lock_candidates


_MINOR_SAFE_OPS = frozenset({
    "set_part_material",
    "set_finish",
    "set_roof_type",
    "set_gate_style",
    "update_opening_group",
    "set_balcony_railing",
    "upsert_tree",
})


def classify_edit_severity(
    ops: list[dict],
    extra: dict[str, Any],
    bim_cad_parsed: dict[str, Any],
    *,
    delta_cost_pct: float = 0.0,
) -> tuple[str, list[str]]:
    """Classify edit impact into `minor` (auto-apply + undoable) vs `major` (mandatory Preview -> Apply)."""
    reasons: list[str] = []
    if bim_cad_parsed.get("matched"):
        reasons.append("Thay đổi hình khối 3D B-Rep (OCP → IFC4)")
    if extra.get("target_floors") is not None:
        reasons.append("Thay đổi số tầng công trình")
    if extra.get("space_ops"):
        reasons.append("Chỉnh sửa công năng / mặt bằng 2D")
    if "bim_params" in extra:
        reasons.append("Thay đổi kích thước tham số BIM")
    if extra.get("has_pool") is True:
        reasons.append("Thêm hạng mục hồ bơi ngoại thất")
    if "tier_id" in extra and abs(float(delta_cost_pct or 0.0)) > 5.0:
        reasons.append("Đổi gói vật tư làm thay đổi dự toán > 5%")
    if any(str(kc.get("tool") or "") in ("bim_build_vn_smart_roof", "bim_build_vn_gate_fence", "bim_build_vn_kitchen_cabinet") for kc in (extra.get("parametric_kit_calls") or [])):
        reasons.append("Dựng cụm kiến trúc tham số chuẩn Việt (Mái / Cổng rào / Tủ bếp)")

    for op in ops or []:
        op_name = str(op.get("op") or "")
        if op_name not in _MINOR_SAFE_OPS:
            reasons.append(f"Thao tác cấu kiện `{op_name}`")
            break

    if abs(float(delta_cost_pct or 0.0)) > 5.0:
        reasons.append(f"Biến động dự toán > 5% ({delta_cost_pct:+.1f}%)")

    if reasons:
        return "major", reasons
    return "minor", ["Chỉnh sửa vật liệu / chi tiết hoàn thiện (Auto-Apply, có Hoàn tác 1 chạm)"]


def _simulate_chat_edits_in_memory(
    spec: dict[str, Any],
    ops: list[dict],
    extra: dict[str, Any],
    bim_cad_parsed: dict[str, Any],
) -> tuple[dict[str, Any], list[str], dict[str, Any]]:
    """Apply parsed chat/BIM operations on a deep copy without writing to disk."""
    from . import (
        aa_chat_nlp,
        aa_template_3d,
        bim_cad_tools,
        bim_params,
        budget_autofit,
        chat_edit,
        engine as E,
    )
    from .material_tiers import MATERIAL_TIER_PROFILES, apply_material_tier
    from .spec_schema import apply_spec_patch

    sim = copy.deepcopy(spec)
    notes: list[str] = []
    extra_metrics: dict[str, Any] = {}

    if extra.get("plan_updates"):
        pu_notes = aa_chat_nlp._apply_plan_updates(sim, extra["plan_updates"])
        notes.extend(pu_notes)

    if ops:
        patch = {"operations": list(ops)}
        errs = chat_edit.validate_patch(sim, patch)
        if errs:
            raise ValueError("; ".join(f"#{e['index'] + 1} {e['op']}: {e['error']}" for e in errs))
        notes.extend(chat_edit.describe_patch(sim, patch))
        sim = apply_spec_patch(sim, patch)

    if "bim_params" in extra:
        bp = extra["bim_params"]
        sim = bim_params.mutate_spec_with_bim_params(sim, bp)
        for k, v in bp.items():
            lbl = "Chiều cao tầng 1" if k == "groundFloorHeight" else ("Chiều cao các tầng trên" if k == "floorHeight" else k)
            notes.append(f"{lbl} → {v}m" if "Height" in k else f"{lbl} → {v}mm")

    if "has_pool" in extra:
        tctx = sim.setdefault("template_3d_context", {})
        ai_syn = tctx.setdefault("ai_synthesis", {})
        ai_syn["has_pool"] = bool(extra["has_pool"])
        tctx["has_pool"] = bool(extra["has_pool"])
        ext_cfg = sim.setdefault("exterior_config", {})
        extras = [x for x in (ext_cfg.get("extras") or []) if str(x).lower() not in ("pool", "hồ bơi")]
        if extra["has_pool"]:
            extras.append("pool")
        ext_cfg["extras"] = extras
        sim.setdefault("exterior", {})["extras"] = list(extras)
        sim["exterior"]["hasPool"] = bool(extra["has_pool"])
        notes.append("Thêm hồ bơi sân vườn 3D" if extra["has_pool"] else "Bỏ hồ bơi sân vườn")

    if "has_pergola" in extra:
        ext_cfg = sim.setdefault("exterior_config", {})
        ext_top = sim.setdefault("exterior", {})
        if extra["has_pergola"]:
            extras = list(ext_cfg.get("extras") or [])
            if "Giàn pergola gỗ" not in extras and "pergola" not in [str(x).lower() for x in extras]:
                extras.append("Giàn pergola gỗ")
            ext_cfg["extras"] = extras
            top_extras = list(ext_top.get("extras") or [])
            if "pergola" not in top_extras:
                top_extras.append("pergola")
            ext_top["extras"] = top_extras
            notes.append("Bổ sung giàn pergola ngoại thất")
        else:
            ext_cfg["extras"] = [x for x in (ext_cfg.get("extras") or []) if "pergola" not in str(x).lower()]
            ext_top["extras"] = [x for x in (ext_top.get("extras") or []) if "pergola" not in str(x).lower()]
            if not extra.get("plan_updates"):
                notes.append("Bỏ giàn pergola ngoại thất")

    if "target_floors" in extra:
        tf = int(extra["target_floors"])
        aa_chat_nlp._apply_storeys_count(sim, tf)
        notes.append(f"Cập nhật quy mô → {tf} tầng")

    if extra.get("space_ops"):
        notes.extend(aa_chat_nlp._apply_space_ops(sim, extra["space_ops"]))

    kit_calls = list(extra.get("parametric_kit_calls") or [])
    if kit_calls:
        from .kit import chat_router

        sim, kit_notes, kit_metrics = chat_router.apply_parametric_kit_calls_in_memory(sim, kit_calls)
        notes.extend(kit_notes)
        extra_metrics.update(kit_metrics)

    if "tier_id" in extra:
        norm_tier = budget_autofit._UI_TIER_MAP.get(str(extra["tier_id"]).lower(), "standard")
        sim = apply_material_tier(sim, norm_tier)
        prof = MATERIAL_TIER_PROFILES.get(norm_tier) or {}
        notes.append(f"Chuyển gói vật tư {prof.get('label_vi') or extra['tier_id']}")

    if bim_cad_parsed.get("matched"):
        sim, bdiff = bim_cad_tools._apply_calls_to_spec_copy(sim, bim_cad_parsed["tool_calls"])
        notes.extend(bim_cad_parsed.get("summary_vi") or [])
        extra_metrics["deltaVolumeM3"] = bdiff["delta_volume_m3"]
        extra_metrics["deltaSurfaceAreaM2"] = bdiff["delta_surface_area_m2"]
        if bdiff.get("delta_surface_area_m2"):
            notes.append(f"OCP B-Rep ΔS={bdiff['delta_surface_area_m2']:+.2f} m², ΔV={bdiff['delta_volume_m3']:+.3f} m³")

    sim = E.propagate_spec(sim)
    if extra.get("space_ops") or extra.get("target_floors") is not None or extra.get("spatial_repair") or extra.get("fixture_ops"):
        from . import spatial_solver

        sp_rep_fix = spatial_solver.validate_spatial_layout(sim, auto_repair=True)
        if extra.get("spatial_repair"):
            notes.append(f"Tự sửa hình học mặt bằng & nội thất ({sp_rep_fix.get('repairedCount', 0)} không gian)")
    sim = aa_template_3d.refresh_spec_blueprint_3d(sim)

    dedup_notes: list[str] = []
    for item in notes:
        if item and item not in dedup_notes:
            dedup_notes.append(item)
    return sim, dedup_notes, extra_metrics


def preview_chat_transaction(
    project_dir: str,
    rev: str,
    message: str,
    *,
    stage_id: int = 2,
    use_ai: bool | None = None,
    target_guid: str | None = None,
    actor: str = "ai_chat",
    source: str = "chat",
) -> dict[str, Any]:
    """Parse & simulate any Vietnamese chat/BIM command in memory and stage it in `project_history.sqlite`."""
    from . import aa_chat_nlp, arch_checks, bim_cad_tools, engine as E
    from .cost_vn import estimate_project_cost
    from .flow_locks import locked_ops, set_lock
    from .kit import chat_router
    from .qto_engine import compute_project_qto

    spec, _ = E.load_spec(project_dir, rev)
    rule_ops, rule_extra = aa_chat_nlp._parse_ops_from_vietnamese(message, spec)
    ai_res: dict[str, Any] | None = None
    if not aa_chat_nlp._should_use_fast_deterministic(message, rule_ops, rule_extra, use_ai):
        ai_res = aa_chat_nlp._parse_with_chat_fast_ai(project_dir, spec, rev, message, stage_id)

    ops, extra = aa_chat_nlp._merge_rule_and_ai(rule_ops, rule_extra, ai_res)
    kit_calls = list(extra.get("parametric_kit_calls") or [])
    bim_cad_parsed = chat_router.filter_conflicting_bim_cad_parsed(
        bim_cad_tools.parse_text_to_bim_cad_tools(message, spec, target_guid=target_guid),
        kit_calls,
    )

    has_any_edit = bool(
        ops
        or extra.get("plan_updates")
        or extra.get("space_ops")
        or kit_calls
        or bim_cad_parsed.get("matched")
        or any(k in extra for k in ("bim_params", "target_floors", "has_pool", "has_pergola", "tier_id", "lock_cmd", "spatial_repair"))
    )
    if not has_any_edit:
        ai_reply = aa_chat_nlp._clean_reply_branding(extra.get("ai_reply_vi") or "")
        return {
            "ok": True,
            "isQuestion": True,
            "rev": rev,
            "diffSummary": [],
            "appliedOps": [],
            "replyVi": ai_reply or "Đã kiểm tra dữ liệu hồ sơ OpenBIM hiện tại.",
        }

    if "lock_cmd" in extra and not ops and not extra.get("plan_updates") and not extra.get("space_ops") and not kit_calls and not bim_cad_parsed.get("matched"):
        lc = extra["lock_cmd"]
        set_lock(project_dir, str(lc["elementId"]), by="Chat AI Architect", note=message[:80], unlock=not bool(lc["locked"]))
        act_lbl = "Đã khóa phần tử" if lc["locked"] else "Đã mở khóa phần tử"
        return {
            "ok": True,
            "rev": rev,
            "diffSummary": [f"{act_lbl} {lc['elementId']}"],
            "appliedOps": [],
            "replyVi": f"{act_lbl} `{lc['elementId']}` trong sổ khóa BIM.",
        }

    lock_candidates = _collect_lock_candidates(ops, extra, bim_cad_parsed)
    conflicts = locked_ops(project_dir, {"operations": lock_candidates}) if lock_candidates else []
    if conflicts:
        locked_names = ", ".join(c.get("ids", [""])[0] for c in conflicts)
        return {
            "ok": False,
            "rev": rev,
            "lockedConflicts": conflicts,
            "appliedOps": [],
            "replyVi": f"Không thể thực hiện vì đối tượng đang bị khóa ({locked_names}). Hãy mở khóa trước khi chỉnh sửa.",
        }

    sim_spec, diff_notes, extra_metrics = _simulate_chat_edits_in_memory(spec, ops, extra, bim_cad_parsed)
    if not diff_notes:
        return {
            "ok": True,
            "isQuestion": False,
            "rev": rev,
            "diffSummary": [],
            "appliedOps": [],
            "replyVi": aa_chat_nlp._clean_reply_branding(extra.get("ai_reply_vi") or "")
            or "Không có thay đổi hình học/thông số nào phát sinh từ yêu cầu này.",
        }

    pb_path = E.project_pricebook(project_dir)
    qto_before = compute_project_qto(spec, pricebook_path=pb_path)
    est_before = estimate_project_cost(spec, qto_before, pricebook_path=pb_path)
    qto_after = compute_project_qto(sim_spec, pricebook_path=pb_path)
    est_after = estimate_project_cost(sim_spec, qto_after, pricebook_path=pb_path)

    boq_before = int((est_before.get("mode_2_detailed_boq_summary") or {}).get("known_combined_subtotal_vnd") or 0)
    boq_after = int((est_after.get("mode_2_detailed_boq_summary") or {}).get("known_combined_subtotal_vnd") or 0)
    delta_cost_vnd = boq_after - boq_before
    delta_cost_pct = round((delta_cost_vnd / boq_before) * 100.0, 2) if boq_before > 0 else 0.0

    gfa_before = float((qto_before.get("areas") or {}).get("gross_floor_area_m2") or 0.0)
    gfa_after = float((qto_after.get("areas") or {}).get("gross_floor_area_m2") or 0.0)
    delta_gfa_m2 = round(gfa_after - gfa_before, 2)

    from . import scene_3d_auditor, spatial_solver

    chk = arch_checks.run_all_arch_checks(sim_spec, ifc_path=None)
    sp_rep = spatial_solver.validate_spatial_layout(sim_spec, auto_repair=False)
    audit_3d = scene_3d_auditor.audit_3d_scene(sim_spec, auto_sanitize=False)
    failed_gates = [r["gate"] for r in (chk.get("results") or []) if not r.get("ok")]
    qa_summary = {
        "allOk": len(failed_gates) == 0 and sp_rep.get("ok", True) and audit_3d.get("ok", True),
        "failedGates": failed_gates,
        "spatial": sp_rep,
        "audit3d": audit_3d,
    }

    severity, severity_reasons = classify_edit_severity(ops, extra, bim_cad_parsed, delta_cost_pct=delta_cost_pct)
    metrics_payload = {
        "deltaCostVnd": delta_cost_vnd,
        "deltaCostPct": delta_cost_pct,
        "deltaGfaM2": delta_gfa_m2,
        **extra_metrics,
    }
    tool_calls = list(kit_calls) + list(bim_cad_parsed.get("tool_calls") or [])
    for op in ops:
        tool_calls.append({"tool": f"spec:{op.get('op')}", "params": op})

    staged = bim_history.stage_preview(
        project_dir,
        rev,
        actor=actor,
        source=source,
        severity=severity,
        prompt=str(message or ""),
        summary_vi=diff_notes,
        tool_calls=tool_calls,
        before_spec=spec,
        after_spec=sim_spec,
        metrics=metrics_payload,
        qa=qa_summary,
    )

    cost_m_txt = f"{delta_cost_vnd / 1e6:+.1f} triệu đ" if delta_cost_vnd else "0 đ"
    preview_reply = (
        f"**[Preview · {severity.upper()}]** Đề xuất cập nhật: {'; '.join(diff_notes)}. "
        f"Ước tính ΔGFA: {delta_gfa_m2:+.2f} m² · ΔBOQ: {cost_m_txt}."
    )
    if failed_gates:
        preview_reply += f" Lưu ý kiểm định: {', '.join(failed_gates)}."

    preview_part_mats = ((sim_spec.get("exterior_config") or {}).get("part_materials") or {})
    return {
        "ok": True,
        "mode": "preview",
        "requiresConfirm": True,
        "txUid": staged["txUid"],
        "previewId": staged["txUid"],
        "rev": rev,
        "severity": severity,
        "severityReasons": severity_reasons,
        "diffSummary": diff_notes,
        "appliedOps": ops,
        "parametricKitApplied": kit_calls,
        "metrics": metrics_payload,
        "qa": qa_summary,
        "previewBlueprint3d": sim_spec.get("blueprint_3d"),
        "previewPartMaterials": preview_part_mats,
        "replyVi": preview_reply,
    }


def apply_staged_transaction(
    project_dir: str,
    rev: str,
    tx_uid: str,
    *,
    rebuild_ifc: bool = True,
    rebuild_drawings: bool = True,
) -> dict[str, Any]:
    """Commit a staged `preview` transaction atomically into `design_spec.json`, IFC4, GLB, QTO, and SQLite."""
    from . import aa_glb_standalone, aa_steps, chat_edit, engine as E, ifc_builder
    from .cost_vn import estimate_project_cost, export_cost_deliverables
    from .flow_io import _write_json
    from .flow_locks import locked_ops
    from .qto_engine import compute_project_qto

    tx = bim_history.get_transaction(project_dir, tx_uid, include_specs=True)
    if tx is None:
        return {"ok": False, "error": f"Không tìm thấy transaction `{tx_uid}`."}
    if tx["status"] != "preview":
        return {"ok": False, "error": f"Transaction `{tx_uid}` đang ở trạng thái `{tx['status']}`, không thể Apply."}

    after_spec = tx.get("afterSpec")
    before_spec = tx.get("beforeSpec")
    if after_spec is None or before_spec is None:
        return {"ok": False, "error": f"Transaction `{tx_uid}` thiếu snapshot spec để áp dụng."}

    # Re-check locks on stored tool calls before mutating disk
    stored_ops = [
        tc["params"] for tc in (tx.get("toolCalls") or [])
        if isinstance(tc, dict) and str(tc.get("tool") or "").startswith("spec:") and isinstance(tc.get("params"), dict)
    ]
    if stored_ops:
        conflicts = locked_ops(project_dir, {"operations": stored_ops})
        if conflicts:
            return {"ok": False, "txUid": tx_uid, "lockedConflicts": conflicts, "error": "Đối tượng đã bị khóa trước khi Apply."}

    target_rev = str(rev or tx.get("rev") or "rev1")
    _, spath = E.load_spec(project_dir, target_rev)
    rdir = os.path.dirname(os.path.abspath(spath))
    ifc_path = os.path.join(rdir, "build", "design.ifc")

    try:
        with chat_edit.project_lock(project_dir, f"áp dụng transaction {tx_uid}"):
            _write_json(spath, after_spec)

        pb_path = E.project_pricebook(project_dir)
        qto = compute_project_qto(after_spec, pricebook_path=pb_path)
        est = estimate_project_cost(after_spec, qto, pricebook_path=pb_path)
        export_cost_deliverables(qto, est, os.path.join(rdir, "cost"))

        aa_steps._step_02_exterior_concept(project_dir, target_rev, {}, lambda _m: None)

        if rebuild_ifc:
            os.makedirs(os.path.dirname(ifc_path), exist_ok=True)
            ifc_builder.compile_ifc4(after_spec, ifc_path)
            ifcopenshell.open(ifc_path)

        if rebuild_drawings:
            try:
                from . import aa_blueprint_drawings
                aa_blueprint_drawings.export_blueprint_technical_drawings(project_dir, target_rev)
            except Exception:
                pass
    except Exception as exc:
        with chat_edit.project_lock(project_dir, f"rollback tự động transaction {tx_uid}"):
            _write_json(spath, before_spec)
        bim_history.mark_rolled_back(project_dir, tx_uid, str(exc))
        return {
            "ok": False,
            "rolledBack": True,
            "txUid": tx_uid,
            "rev": target_rev,
            "error": str(exc),
            "replyVi": f"Đã tự động hoàn tác (Rollback) thay đổi `{tx_uid}` để bảo vệ mô hình do lỗi: {exc}",
        }

    committed = bim_history.commit_transaction(
        project_dir,
        target_rev,
        tx_uid=tx_uid,
        actor=tx["actor"],
        source=tx["source"],
        severity=tx["severity"],
        prompt=tx["prompt"],
        summary_vi=tx["summaryVi"],
        tool_calls=tx["toolCalls"],
        before_spec=before_spec,
        after_spec=after_spec,
        metrics=tx["metrics"],
        qa=tx["qa"],
    )
    hist = bim_history.list_transactions(project_dir, rev=target_rev, limit=30)
    summary_txt = "; ".join(committed.get("summaryVi") or []) or tx_uid
    return {
        "ok": True,
        "applied": True,
        "txUid": committed["txUid"],
        "rev": target_rev,
        "diffSummary": committed.get("summaryVi") or [],
        "metrics": committed.get("metrics") or {},
        "qa": committed.get("qa") or {},
        "history": hist,
        "replyVi": f"Đã xác nhận áp dụng (Apply → IFC4 & 3D) thay đổi: {summary_txt}.",
    }


def execute_safe_chat_command(
    project_dir: str,
    rev: str,
    message: str,
    *,
    stage_id: int = 2,
    use_ai: bool | None = None,
    target_guid: str | None = None,
    execution_mode: str = "auto",
    actor: str = "ai_chat",
    source: str = "chat",
) -> dict[str, Any]:
    """Run tiered `Preview -> Apply`: minor edits auto-apply + log Undo; major edits stage Preview."""
    prev = preview_chat_transaction(
        project_dir,
        rev,
        message,
        stage_id=stage_id,
        use_ai=use_ai,
        target_guid=target_guid,
        actor=actor,
        source=source,
    )
    if not prev.get("ok") or prev.get("isQuestion") or not prev.get("txUid"):
        return prev
    if execution_mode == "preview" or prev.get("severity") == "major":
        return prev

    # Minor change in `auto` mode -> commit immediately with Undo available
    applied = apply_staged_transaction(project_dir, rev, prev["txUid"], rebuild_ifc=False, rebuild_drawings=False)
    if not applied.get("ok"):
        return applied
    applied["autoApplied"] = True
    applied["requiresConfirm"] = False
    applied["severity"] = prev.get("severity") or "minor"
    applied["parametricKitApplied"] = prev.get("parametricKitApplied") or []
    return applied
