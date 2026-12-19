"""RPC handlers for Sovereign Gauntlet, reference audit, 2D consultant, handover QA, and video export."""
from __future__ import annotations

import base64
import datetime
import json
import os
import tempfile
from typing import Any, Callable

ProgressFn = Callable[[str, int | float, str], None]


def _gauntlet_build_blueprint_4panel(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

    return mcp_tools.call_tool("bim_build_cad_blueprint_4panel", {
        "project_dir": args["project_dir"],
        "rev": str(args.get("rev") or "rev1"),
    })


def _gauntlet_run_photoreal_pass(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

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


def _gauntlet_run_full_pipeline(args: dict[str, Any], emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import gauntlet_backend

    return gauntlet_backend.run_full_gauntlet_backend(
        args["project_dir"],
        str(args.get("rev") or "rev1"),
        mode=str(args.get("mode") or "fast"),
        image_provider=str(args.get("image_provider") or "agy_cli"),
        agy_model=str(args.get("agy_model") or "auto"),
        samples=int(args.get("samples") or 28),
        res_scale=float(args.get("res_scale") or 1.0),
        max_rounds=(int(args["max_rounds"]) if args.get("max_rounds") is not None else None),
        force_regen_refs=bool(args.get("force_regen_refs", False)),
        progress_cb=emit_progress,
        resume=bool(args.get("resume", False)),
    )


def _sovereign_resume_info(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import sovereign_agent_studio

    return sovereign_agent_studio.sovereign_resume_info(
        str(args["project_dir"]),
        str(args.get("rev") or "rev1"),
    )


def _sovereign_targeted_refine(args: dict[str, Any], emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import sovereign_agent_studio

    def prog_refine(ev: Any) -> None:
        if isinstance(ev, dict):
            emit_progress(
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


def _audit_references(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import dashboard as D, multimodal_bim_pipeline as mbp

    pdir = str(args.get("project_dir") or "").strip()
    w_m = float(args.get("landWidth") or args.get("site_width_m") or 8.0)
    l_m = float(args.get("landLength") or args.get("site_depth_m") or 8.0)
    floors_n = max(1, int(args.get("floors") or 1))
    if pdir and os.path.isdir(pdir):
        rep_path = os.path.join(pdir, "inputs", "reference_feasibility_report.json")
        sug_path = None
        for rev_cand in (str(args.get("rev") or "rev1"), "rev1"):
            cand = os.path.join(
                pdir, "revisions", rev_cand, "sovereign_studio", "renders", "suggested_harmonized_alternative.png"
            )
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
        inputs_dir = os.path.join(pdir, "inputs")
        refs = []
        if os.path.isdir(inputs_dir):
            for fn in sorted(os.listdir(inputs_dir)):
                if fn.lower().startswith("user_ref_") and fn.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                    role = (
                        "floorplan_cutaway"
                        if "floorplan" in fn or "cutaway" in fn
                        else ("interior" if "interior" in fn else "exterior")
                    )
                    refs.append({"role": role, "path": os.path.join(inputs_dir, fn)})
        if not refs:
            return {"ok": True, "feasibilityReport": {"has_conflicts": False, "contradictions": []}}
        contract = D._read_json(os.path.join(inputs_dir, "spatial_layout_contract.json"), None)
        rep = mbp.audit_reference_feasibility_and_contradictions(
            refs, w_m, l_m, floors=floors_n, contract=contract, out_path=rep_path
        )
        return {
            "ok": True,
            "feasibilityReport": rep or {"has_conflicts": False, "contradictions": []},
            "suggestedAlternativePath": sug_path,
        }

    raw_refs = args.get("reference_images") or []
    if not raw_refs:
        return {"ok": True, "feasibilityReport": {"has_conflicts": False, "contradictions": []}}
    with tempfile.TemporaryDirectory(prefix="aa_feas_audit_") as tmpd:
        decoded_refs = []
        for idx, item in enumerate(raw_refs):
            if not isinstance(item, dict):
                continue
            role = str(
                item.get("role") or ("exterior" if idx == 0 else ("interior" if idx == 1 else "floorplan_cutaway"))
            ).strip().lower()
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


def _concept_consult(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import concept_consultant_agent

    pdir = str(args.get("project_dir") or "").strip() or None
    if pdir and not os.path.isdir(pdir):
        pdir = None
    return concept_consultant_agent.consult_concept_with_llm(
        user_message=str(args.get("user_message") or args.get("userMessage") or args.get("message") or ""),
        phase=str(args.get("phase") or "auto"),
        current_phase=str(args.get("current_phase") or args.get("currentPhase") or "exterior"),
        room_id=str(args.get("room_id") or args.get("roomId") or "living"),
        requirements=args.get("requirements") if isinstance(args.get("requirements"), dict) else {},
        exterior=args.get("exterior") if isinstance(args.get("exterior"), dict) else {},
        interior=args.get("interior") if isinstance(args.get("interior"), dict) else {},
        reference_images=args.get("reference_images") or args.get("referenceImages") or [],
        base_image_data_url=args.get("base_image_data_url") or args.get("baseImageDataUrl") or None,
        chat_history=args.get("chat_history") or args.get("chatHistory") or [],
        project_dir=pdir,
        generate_visual=bool(args.get("generate_visual", args.get("generateVisual", True))),
        timeout_s=int(args.get("timeout_s") or 45),
    )


def _consult_2d_concept(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import consultant_2d_agent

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
        generate_3d_preview=bool(args.get("generate_3d_preview", True)),
        timeout_s=int(args.get("timeout_s") or 150),
    )


def _save_feasibility_decision(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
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

    c3d_path_saved = None
    concept3d_url = str(args.get("concept3d_data_url") or args.get("concept3dDataUrl") or "").strip()
    if concept3d_url.startswith("data:image/") and "," in concept3d_url:
        try:
            _, b64_3d = concept3d_url.split(",", 1)
            c3d_out = os.path.join(in_dir, "concept_3d_preview_approved.png")
            with open(c3d_out, "wb") as cf3:
                cf3.write(base64.b64decode(b64_3d))
            c3d_path_saved = c3d_out
            decision["approved_concept_3d_path"] = c3d_out
            with open(dpath, "w", encoding="utf-8") as df:
                json.dump(decision, df, ensure_ascii=False, indent=2)
        except Exception:
            pass

    rev_name = str(args.get("rev") or "rev1").strip()
    spec_existing = os.path.join(pdir, "revisions", rev_name, "design_spec.json")
    if isinstance(approved_sc, dict) and approved_sc.get("rooms") and os.path.isfile(spec_existing):
        try:
            from .. import multimodal_bim_pipeline as mbp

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
                if c3d_path_saved:
                    brief_doc["approved_concept_3d_png"] = c3d_path_saved
                if isinstance(approved_sc, dict) and approved_sc.get("rooms"):
                    brief_doc["spatial_layout_contract"] = approved_sc
                with open(bpath, "w", encoding="utf-8") as bf:
                    json.dump(brief_doc, bf, ensure_ascii=False, indent=2)
        except Exception:
            pass
    return {"ok": True, "decision": decision, "path": dpath}


def _audit_construction_readiness(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import construction_signoff_auditor

    pdir = os.path.abspath(str(args.get("project_dir") or ""))
    if not pdir or not os.path.isdir(pdir):
        raise ValueError("Invalid project_dir for audit_construction_readiness")
    return construction_signoff_auditor.run_construction_readiness_audit(
        pdir,
        str(args.get("rev") or "rev1"),
        write_reports=bool(args.get("write_reports", True)),
    )


def _autofix_handover_blockers(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import construction_signoff_auditor

    pdir = os.path.abspath(str(args.get("project_dir") or ""))
    if not pdir or not os.path.isdir(pdir):
        raise ValueError("Invalid project_dir for autofix_handover_blockers")
    return construction_signoff_auditor.autofix_handover_blockers(
        pdir,
        str(args.get("rev") or "rev1"),
        rebuild_zip=bool(args.get("rebuild_zip", True)),
    )


def _export_showcase_video(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import video_showcase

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


def _export_3d_turntable_video(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import video_showcase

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


def _dossier_plan_sheets(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ..dossier import master_assembler

    pdir = os.path.abspath(str(args.get("project_dir") or ""))
    if not pdir or not os.path.isdir(pdir):
        raise ValueError("Invalid project_dir for dossier_plan_sheets")
    return master_assembler.plan_full_dossier(
        pdir,
        str(args.get("rev") or "rev1"),
        mode=str(args.get("mode") or "full"),
    )


def _dossier_render_sheet(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ..dossier import master_assembler

    pdir = os.path.abspath(str(args.get("project_dir") or ""))
    if not pdir or not os.path.isdir(pdir):
        raise ValueError("Invalid project_dir for dossier_render_sheet")
    return master_assembler.render_single_sheet(
        pdir,
        str(args.get("rev") or "rev1"),
        sheet_code=str(args.get("sheet_code") or "KT-01"),
        out_pdf=args.get("out_pdf"),
        render_png=bool(args.get("render_png", True)),
    )


def _dossier_build_all(args: dict[str, Any], emit_progress: ProgressFn) -> dict[str, Any]:
    from ..dossier import master_assembler

    pdir = os.path.abspath(str(args.get("project_dir") or ""))
    if not pdir or not os.path.isdir(pdir):
        raise ValueError("Invalid project_dir for dossier_build_all")
    return master_assembler.assemble_master_dossier(
        pdir,
        str(args.get("rev") or "rev1"),
        mode=str(args.get("mode") or "full"),
        company_dir=args.get("company_dir"),
        rebuild_disciplines=bool(args.get("rebuild_disciplines", True)),
        parallel=bool(args.get("parallel", True)),
        run_grader=bool(args.get("run_grader", True)),
        progress_cb=emit_progress,
    )


def _dossier_inspect_sheet_qa(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ..dossier import master_assembler

    pdir = os.path.abspath(str(args.get("project_dir") or ""))
    if not pdir or not os.path.isdir(pdir):
        raise ValueError("Invalid project_dir for dossier_inspect_sheet_qa")
    return master_assembler.inspect_dossier_sheets_qa(
        pdir,
        str(args.get("rev") or "rev1"),
        max_raster_pages=int(args.get("max_raster_pages") or 8),
    )


def _dossier_run_parallel_agents(args: dict[str, Any], emit_progress: ProgressFn) -> dict[str, Any]:
    from ..dossier import dossier_benchmark_grader, master_assembler, parallel_agents

    pdir = os.path.abspath(str(args.get("project_dir") or ""))
    if not pdir or not os.path.isdir(pdir):
        raise ValueError("Invalid project_dir for dossier_run_parallel_agents")
    rev = str(args.get("rev") or "rev1")
    mode = str(args.get("mode") or "full")
    discs = args.get("disciplines") or ("KT", "KC", "MEP", "DT")
    rep = parallel_agents.run_parallel_dossier_agents(
        pdir,
        rev=rev,
        mode=mode,
        disciplines=discs,
        company_dir=args.get("company_dir"),
        parallel=bool(args.get("parallel", True)),
        progress_cb=emit_progress,
    )
    master_res = None
    if bool(args.get("assemble_master", True)):
        master_res = master_assembler.assemble_master_dossier(
            pdir,
            rev=rev,
            mode=mode,
            company_dir=args.get("company_dir"),
            rebuild_disciplines=False,
            parallel=bool(args.get("parallel", True)),
            run_grader=False,
        )
    scorecard = None
    if bool(args.get("run_grader", True)):
        scorecard = dossier_benchmark_grader.grade_dossier_package(
            pdir,
            rev=rev,
            agent_results=rep.get("agents"),
            run_cold_sla_check=bool(args.get("run_cold_sla_check", True)),
            max_raster_pages=int(args.get("max_raster_pages") or 6),
            write_reports=bool(args.get("write_reports", True)),
        )
    return {
        "ok": bool(rep.get("ok")) and (True if scorecard is None else bool(scorecard.get("ok"))),
        "parallel_agents": rep,
        "master": master_res,
        "scorecard": scorecard,
    }


def _dossier_grade_quality(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ..dossier import dossier_benchmark_grader

    pdir = os.path.abspath(str(args.get("project_dir") or ""))
    if not pdir or not os.path.isdir(pdir):
        raise ValueError("Invalid project_dir for dossier_grade_quality")
    return dossier_benchmark_grader.grade_dossier_package(
        pdir,
        str(args.get("rev") or "rev1"),
        run_cold_sla_check=bool(args.get("run_cold_sla_check", True)),
        max_raster_pages=int(args.get("max_raster_pages") or 6),
        write_reports=bool(args.get("write_reports", True)),
        run_visual_critic=bool(args.get("run_visual_critic", False)),
        enable_vlm=bool(args.get("enable_vlm", True)),
        vlm_provider=str(args.get("vlm_provider") or "auto"),
        vlm_model=str(args.get("vlm_model") or "auto"),
    )


def _dossier_run_sovereign_studio(args: dict[str, Any], emit_progress: ProgressFn) -> dict[str, Any]:
    from ..dossier import sovereign_dossier_studio

    pdir = os.path.abspath(str(args.get("project_dir") or ""))
    if not pdir or not os.path.isdir(pdir):
        raise ValueError("Invalid project_dir for dossier_run_sovereign_studio")
    return sovereign_dossier_studio.run_sovereign_dossier_studio(
        pdir,
        str(args.get("rev") or "rev1"),
        execution_mode=str(args.get("execution_mode") or "agent_qa"),
        max_rounds=int(args.get("max_rounds") if args.get("max_rounds") is not None else 2),
        disciplines=args.get("disciplines") or ("KT", "KC", "MEP", "DT"),
        custom_instruction=str(args.get("custom_instruction") or ""),
        company_dir=args.get("company_dir"),
        enable_vlm=bool(args.get("enable_vlm", True)),
        provider=str(args.get("provider") or "auto"),
        model=str(args.get("model") or "auto"),
        resume=bool(args.get("resume", False)),
        run_cold_sla_check=bool(args.get("run_cold_sla_check", True)),
        progress_cb=emit_progress,
    )


def _dossier_sovereign_status(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ..dossier import sovereign_dossier_studio

    pdir = os.path.abspath(str(args.get("project_dir") or ""))
    if not pdir or not os.path.isdir(pdir):
        raise ValueError("Invalid project_dir for dossier_sovereign_status")
    return sovereign_dossier_studio.get_sovereign_dossier_status(
        pdir,
        str(args.get("rev") or "rev1"),
    )


def _dossier_targeted_refine(args: dict[str, Any], emit_progress: ProgressFn) -> dict[str, Any]:
    from ..dossier import sovereign_dossier_studio

    pdir = os.path.abspath(str(args.get("project_dir") or ""))
    if not pdir or not os.path.isdir(pdir):
        raise ValueError("Invalid project_dir for dossier_targeted_refine")
    sheet_code = str(args.get("sheet_code") or "")
    emit_progress("dossier_targeted_refine", 18, f"Đang phân tích & tinh chỉnh bản vẽ {sheet_code or 'hồ sơ'}...")
    res = sovereign_dossier_studio.run_sovereign_dossier_targeted_refine(
        pdir,
        str(args.get("rev") or "rev1"),
        sheet_code=sheet_code,
        instruction=str(args.get("instruction") or ""),
        discipline=args.get("discipline"),
        enable_vlm=bool(args.get("enable_vlm", True)),
        provider=str(args.get("provider") or "auto"),
        model=str(args.get("model") or "auto"),
    )
    emit_progress("dossier_targeted_refine", 95, f"Đã hoàn tất tinh chỉnh bản vẽ {sheet_code or 'hồ sơ'}.")
    return res


def _dossier_visual_audit(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ..dossier import vlm_sheet_critic

    pdir = os.path.abspath(str(args.get("project_dir") or ""))
    if not pdir or not os.path.isdir(pdir):
        raise ValueError("Invalid project_dir for dossier_visual_audit")
    return vlm_sheet_critic.run_vlm_dossier_visual_audit(
        pdir,
        str(args.get("rev") or "rev1"),
        enable_vlm=bool(args.get("enable_vlm", True)),
        provider=str(args.get("provider") or "auto"),
        model=str(args.get("model") or "auto"),
        max_sheets_per_discipline=int(args.get("max_sheets_per_discipline") or 2),
    )


def _family_register_custom(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import bim_families

    payload = {k: v for k, v in args.items() if k != "project_dir"}
    fid = str(payload.get("family_id") or payload.get("id") or "")
    cat = str(payload.get("category") or "furniture")
    rec = bim_families.register_custom_family(fid, cat, payload)
    return {"ok": True, "family": rec}


def _run_pipeline_qa_loop(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import pipeline_qa_loop

    pdir = os.path.abspath(str(args.get("project_dir") or ""))
    if not pdir or not os.path.isdir(pdir):
        raise ValueError("Invalid project_dir for run_pipeline_qa_loop")
    return pipeline_qa_loop.run_full_pipeline_qa(
        pdir,
        str(args.get("rev") or "rev1"),
        dossier_mode=str(args.get("dossier_mode") or "agent_qa"),
        enable_vlm=bool(args.get("enable_vlm", True)),
        run_cold_sla_check=bool(args.get("run_cold_sla_check", True)),
        max_rounds=int(args.get("max_rounds") if args.get("max_rounds") is not None else 2),
    )


HANDLERS = {
    "gauntlet_build_blueprint_4panel": _gauntlet_build_blueprint_4panel,
    "gauntlet_run_photoreal_pass": _gauntlet_run_photoreal_pass,
    "gauntlet_run_full_pipeline": _gauntlet_run_full_pipeline,
    "sovereign_resume_info": _sovereign_resume_info,
    "sovereign_targeted_refine": _sovereign_targeted_refine,
    "audit_references": _audit_references,
    "concept_consult": _concept_consult,
    "consult_2d_concept": _consult_2d_concept,
    "save_feasibility_decision": _save_feasibility_decision,
    "audit_construction_readiness": _audit_construction_readiness,
    "autofix_handover_blockers": _autofix_handover_blockers,
    "export_showcase_video": _export_showcase_video,
    "export_3d_turntable_video": _export_3d_turntable_video,
    "dossier_plan_sheets": _dossier_plan_sheets,
    "dossier_render_sheet": _dossier_render_sheet,
    "dossier_build_all": _dossier_build_all,
    "dossier_inspect_sheet_qa": _dossier_inspect_sheet_qa,
    "dossier_run_parallel_agents": _dossier_run_parallel_agents,
    "dossier_grade_quality": _dossier_grade_quality,
    "dossier_run_sovereign_studio": _dossier_run_sovereign_studio,
    "dossier_sovereign_status": _dossier_sovereign_status,
    "dossier_targeted_refine": _dossier_targeted_refine,
    "dossier_visual_audit": _dossier_visual_audit,
    "family_register_custom": _family_register_custom,
    "run_pipeline_qa_loop": _run_pipeline_qa_loop,
}
