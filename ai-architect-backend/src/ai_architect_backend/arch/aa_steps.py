"""10-stage step functions for the `ai_architect` pipeline profile (Phương án B)."""
import json
import os

from . import engine as E
from . import flow_pro as FP
from .flow_io import _read_json, _write_json


def _step_01_intake(pd: str, rev: str, p: dict, log) -> dict:
    rdir = os.path.abspath(E.rev_dir(pd, rev or "rev1"))
    spath = os.path.join(rdir, "design_spec.json")
    if not os.path.isfile(spath):
        from . import aa_intake
        res = aa_intake.seed_revision_from_params(pd, rev or "rev1", p or {})
        log(f"📐 Đã khởi tạo {rev or 'rev1'}/design_spec.json (CONCEPT_SEED)")
        return res
    from . import req_matrix
    doc = req_matrix.build(pd, rev or "rev1")
    return {"rev": rev or "rev1", "spec_path": spath, "requirements_rows": len(doc.get("rows") or [])}


def _step_02_exterior_concept(pd: str, rev: str, p: dict, log) -> dict:
    from . import aa_glb_standalone
    spec, spath = E.load_spec(pd, rev)
    rdir = os.path.dirname(os.path.abspath(spath))
    out_dir = os.path.join(rdir, "ai_architect")
    os.makedirs(out_dir, exist_ok=True)
    glb_path = os.path.join(out_dir, "building_standalone.glb")
    info = aa_glb_standalone.export_fast_standalone_glb(spec, glb_path)
    man_path = os.path.join(out_dir, "exterior_manifest.json")
    _write_json(man_path, {
        "schema": "ai_architect.exterior.v1",
        "standalone_mode": True,
        "glb": "ai_architect/building_standalone.glb",
        "nodes": info.get("nodes", 0),
        "parts": info.get("parts", []),
        "palette": spec.get("palette") or {},
        "exterior_config": spec.get("exterior_config") or {},
    })
    log(f"🏠 Đã xuất mô hình standalone phân lớp ({info.get('nodes', 0)} node)")
    return {"glb": glb_path, "nodes": info.get("nodes", 0)}


def _step_03_quick_budget(pd: str, rev: str, p: dict, log) -> dict:
    from . import budget_autofit
    tier_id = str((p or {}).get("tier_id") or "standard")
    auto_fit = bool((p or {}).get("auto_fit", False))
    res = budget_autofit.simulate_and_autofit_budget(pd, rev, tier_id=tier_id, auto_fit=auto_fit, apply=auto_fit)
    log(f"💰 Khái toán m² ({tier_id}): {res.get('quick_reference_m', 0)} triệu đ")
    return res


def _step_04_floorplan_freeze(pd: str, rev: str, p: dict, log) -> dict:
    from . import pipeline_qa_loop
    res = pipeline_qa_loop.run_stage04_floorplan_qa_loop(pd, rev, freeze=True)
    qa = res.get("qa_loop") or {}
    log(f"📏 Kiểm tra mặt bằng 2D A1–A6 & Shapely (tự sửa {qa.get('auto_repaired_count', 0)}): {'ĐẠT' if res.get('all_ok') else 'CẦN RÀ SOÁT'}")
    return res


def _step_05_bim_parametric(pd: str, rev: str, p: dict, log) -> dict:
    res = E.build_full_bim_package(pd, rev=rev)
    _step_02_exterior_concept(pd, rev, p, log)
    chk = res.get("checks") or {}
    log(f"🧱 Đã dựng IFC4 & cập nhật GLB phân tầng (checks={chk.get('all_ok')})")
    return {"all_ok": chk.get("all_ok"), "estimate_summary": res.get("estimate_summary")}


def _step_06_interior_studio(pd: str, rev: str, p: dict, log) -> dict:
    from . import aa_glb_standalone
    from . import interior_pins
    from . import interior_studio

    params = p or {}
    force = bool(params.get("force", False))
    style_id = str(params.get("style_id") or "")
    spec, spath = E.load_spec(pd, rev)
    rdir = os.path.dirname(os.path.abspath(spath))

    ist_cfg = spec.get("interior_studio") if isinstance(spec.get("interior_studio"), dict) else {}
    if force or not ist_cfg.get("enabled"):
        spec = interior_studio.synthesize_interior_studio(spec, style_id=style_id)

    # Ensure A7 interior ergonomics stays clean via generic trimming of optional loose seating if needed
    a7 = interior_studio.verify_interior_ergonomics_gate(spec)
    if isinstance(a7, dict) and not a7.get("ok"):
        trimmed = 0
        opt_skus = ("FURN-ARMCHAIR-LOUNGE", "FURN-TEA-LOWTABLE")
        issues_txt = " ".join(str(x) for x in (a7.get("issues") or []))
        new_fxs = []
        for fx in list(spec.get("fixtures") or []):
            sku_u = str(fx.get("sku") or "").upper()
            sp_id = str(fx.get("space_id") or "")
            if (
                any(tok in sku_u for tok in opt_skus)
                and (not sp_id or sp_id in issues_txt or "mật độ" in issues_txt.lower())
            ):
                trimmed += 1
                continue
            new_fxs.append(fx)
        if trimmed:
            spec["fixtures"] = new_fxs
            a7 = interior_studio.verify_interior_ergonomics_gate(spec)

    if spec.get("blueprint_3d") or spec.get("template_3d_context"):
        from . import aa_template_3d

        spec = aa_template_3d.refresh_spec_blueprint_3d(spec)

    _write_json(spath, spec)
    aa_dir = os.path.join(rdir, "ai_architect")
    os.makedirs(aa_dir, exist_ok=True)
    aa_glb_standalone.export_fast_standalone_glb(spec, os.path.join(aa_dir, "building_standalone.glb"))

    res = interior_pins.update_scene_manifest_pins(pd, rev)
    ist_out = spec.get("interior_studio") if isinstance(spec.get("interior_studio"), dict) else {}
    ist_summary = {
        "enabled": bool(ist_out.get("enabled")),
        "style_id": ist_out.get("style_id"),
        "style_name_vi": ist_out.get("style_name_vi"),
        "rooms_styled_count": ist_out.get("rooms_styled_count", 0),
        "millwork_and_decor_count": ist_out.get("millwork_and_decor_count", 0),
        "studio_cameras_count": ist_out.get("studio_cameras_count", 0),
    }
    a7_ok = True if a7 is None else bool(a7.get("ok"))
    log(
        f"🪑 Đã đồng bộ Interior Studio ({ist_summary['style_id']}, {ist_summary['rooms_styled_count']} phòng, "
        f"{ist_summary['millwork_and_decor_count']} hạng mục, A7={'ĐẠT' if a7_ok else 'CẦN RÀ SOÁT'}) "
        f"& {res.get('pin_count', 0)} pin nội thất"
    )
    return {
        **res,
        "interior_studio": ist_summary,
        "a7_ok": a7_ok,
    }


def _step_07_structure_sync(pd: str, rev: str, p: dict, log) -> dict:
    from . import pipeline_qa_loop
    out = pipeline_qa_loop.run_stage07_structure_qa_loop(pd, rev, max_rounds=3)
    log(f"🏗 Kết cấu TCVN A8 (QA tự nâng {((out.get('qa_loop') or {}).get('auto_repaired_count') or 0)}): {out.get('summary')}")
    return out


def _step_08_mep_coord(pd: str, rev: str, p: dict, log) -> dict:
    from . import pipeline_qa_loop
    res = pipeline_qa_loop.run_stage08_mep_qa_loop(pd, rev, max_rounds=2)
    qa = res.get("qa_loop") or {}
    log(f"⚡ MEP Clash QA Loop (đã xử lý {qa.get('auto_repaired_count', 0)}): {res.get('hard_count', 0)} hard, {res.get('soft_count', 0)} soft")
    return res


def _step_09_boq_cost(pd: str, rev: str, p: dict, log) -> dict:
    res = E.run_qto_and_estimate(pd, rev=rev)
    est = res.get("estimate") or {}
    m2 = est.get("mode_2_detailed_boq_summary") or {}
    log(f"📊 Dự toán BOQ Mode 2: {round((m2.get('known_combined_subtotal_vnd') or 0) / 1e6)} triệu đ")
    return {"detailed_boq_vnd": m2.get("known_combined_subtotal_vnd"), "status": est.get("estimate_status")}


def _step_10_handover(pd: str, rev: str, p: dict, log) -> dict:
    from . import pipeline_qa_loop
    params = p or {}
    exec_mode = str(params.get("execution_mode") or "deterministic")
    enable_vlm = bool(params.get("enable_vlm", False))
    cold_sla = bool(params.get("run_cold_sla_check", False))
    res = pipeline_qa_loop.run_stage10_handover_qa_loop(
        pd,
        rev,
        execution_mode=exec_mode,
        enable_vlm=enable_vlm,
        run_cold_sla_check=cold_sla,
        max_rounds=2,
        run_role7=True,
    )
    log(
        f"📦 Đã hoàn tất GĐ 10 (Score={res.get('score_100')}/100, Role7={res.get('role7_score')}/100, "
        f"ZIP={os.path.basename(str(res.get('zip_path') or ''))})"
    )
    return {
        "zip_path": res.get("zip_path"),
        "files_count": res.get("files_count", 0),
        "score_100": res.get("score_100"),
        "verdict": res.get("verdict"),
        "role7_score": res.get("role7_score"),
        "role7_status": res.get("role7_status"),
        "release_ready": res.get("release_ready"),
        "qa_loop": res.get("qa_loop"),
    }


def package_handover_zip_with_fallback(pd: str, rev: str = "rev1", log=None) -> dict:
    """Package `Ho_So_Ban_Giao_<rev>_Full.zip`, gracefully including dossier deliverables even if Blender scene.blend is absent."""
    import zipfile

    _log = log if callable(log) else (lambda _m: None)
    rdir = os.path.abspath(E.rev_dir(pd, rev))
    try:
        pkg = E.package_handover_zip(pd, rev=rev)
        _log(f"📦 Đã đóng gói hồ sơ bàn giao: {os.path.basename((pkg or {}).get('zip_path') or '')}")
        return {"zip_path": (pkg or {}).get("zip_path"), "files_count": (pkg or {}).get("files_count", 0)}
    except (FileNotFoundError, RuntimeError):
        # Package clean construction/design deliverables only (no internal JSON/Python/pipeline markdown files)
        zip_path = os.path.join(os.path.abspath(pd), f"Ho_So_Ban_Giao_{rev}_Full.zip")
        candidates = [
            (os.path.join(rdir, "build", "00_Bien_Ban_Tham_Tra_Ky_Ket.pdf"), "00_Bien_Ban_Tham_Tra_Ky_Ket.pdf"),
            (os.path.join(rdir, "drawings", "Ho_So_Tron_Bo_A3.pdf"), "01_Ban_Ve_PDF_A3/Ho_So_Tron_Bo_A3.pdf"),
            (os.path.join(rdir, "drawings", "Ho_So_Ban_Ve_Kien_Truc_A3.pdf"), "01_Ban_Ve_PDF_A3/Ho_So_Ban_Ve_Kien_Truc_A3.pdf"),
            (os.path.join(rdir, "drawings", "Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf"), "01_Ban_Ve_PDF_A3/Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf"),
            (os.path.join(rdir, "drawings", "Ho_So_Ban_Ve_Ket_Cau_A3.pdf"), "01_Ban_Ve_PDF_A3/Ho_So_Ban_Ve_Ket_Cau_A3.pdf"),
            (os.path.join(rdir, "drawings", "Ban_Ve_MEP_AutoCAD.dxf"), "02_Ban_Ve_AutoCAD_DXF/Ban_Ve_MEP_AutoCAD.dxf"),
            (os.path.join(rdir, "cost", "Thuyet_Minh_Ky_Thuat_va_Submittal.pdf"), "01_Ban_Ve_PDF_A3/Thuyet_Minh_Ky_Thuat_va_Submittal.pdf"),
            (os.path.join(rdir, "drawings", "opening_schedule.csv"), "01_Ban_Ve_PDF_A3/Bang_Thong_Ke_Cua.csv"),
            (os.path.join(rdir, "build", "design.ifc"), "03_Mo_Hinh_3D_BIM/design.ifc"),
            (os.path.join(rdir, "sovereign_studio", "sovereign_scene.glb"), "03_Mo_Hinh_3D_BIM/sovereign_scene.glb"),
            (os.path.join(rdir, "sovereign_studio", "scene.blend"), "03_Mo_Hinh_3D_BIM/scene.blend"),
            (os.path.join(rdir, "archviz", "design_3d_scene.blend"), "03_Mo_Hinh_3D_BIM/design_3d_scene.blend"),
            (os.path.join(rdir, "archviz", "building_visual_full.glb"), "03_Mo_Hinh_3D_BIM/building_visual_full.glb"),
            (os.path.join(rdir, "build", "building_visual_full.glb"), "03_Mo_Hinh_3D_BIM/building_visual_full.glb"),
            (os.path.join(rdir, "build", "building.glb"), "03_Mo_Hinh_3D_BIM/building.glb"),
            (os.path.join(rdir, "ai_architect", "building_standalone.glb"), "03_Mo_Hinh_3D_BIM/building_standalone.glb"),
            (os.path.join(rdir, "build", "QA_Issues.bcfzip"), "03_Mo_Hinh_3D_BIM/QA_Issues.bcfzip"),
            (os.path.join(rdir, "cost", "boq.xlsx"), "04_Du_Toan_BOQ_Excel/boq.xlsx"),
            (os.path.join(rdir, "cost", "bom_procurement.csv"), "04_Du_Toan_BOQ_Excel/bom_procurement.csv"),
            (os.path.join(rdir, "cost", "Ho_So_Du_Toan_A3.pdf"), "04_Du_Toan_BOQ_Excel/Ho_So_Du_Toan_A3.pdf"),
            (os.path.join(rdir, "cost", "estimate.pdf"), "04_Du_Toan_BOQ_Excel/estimate.pdf"),
            (os.path.join(rdir, "cost", "resource_summary.csv"), "04_Du_Toan_BOQ_Excel/resource_summary.csv"),
            (os.path.join(rdir, "cost", "bbs.csv"), "04_Du_Toan_BOQ_Excel/bbs.csv"),
            (os.path.join(rdir, "cost", "COBie_Handover.xlsx"), "04_Du_Toan_BOQ_Excel/COBie_Handover.xlsx"),
        ]
        drw_dir = os.path.join(rdir, "drawings")
        if os.path.isdir(drw_dir):
            for fn in sorted(os.listdir(drw_dir)):
                if fn.lower().endswith(".dxf"):
                    candidates.append((os.path.join(drw_dir, fn), f"02_Ban_Ve_AutoCAD_DXF/{fn}"))
        aa_dir = os.path.join(rdir, "ai_architect")
        if os.path.isdir(aa_dir):
            for fn in sorted(os.listdir(aa_dir)):
                if fn.lower().endswith(".png"):
                    candidates.append((os.path.join(aa_dir, fn), f"05_Anh_Phoi_Canh_Render/{fn}"))
        candidates.extend(E.collect_sovereign_handover_entries(pd, rev))
        cnt = 0
        seen_arc = set()
        seen_realpaths = set()
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for src, arc in candidates:
                if not os.path.isfile(src) or arc in seen_arc:
                    continue
                rp = os.path.realpath(src)
                if rp in seen_realpaths and os.path.basename(src) in ("scene.blend", "sovereign_scene.glb"):
                    continue
                zf.write(src, arc)
                seen_arc.add(arc)
                seen_realpaths.add(rp)
                cnt += 1
        _log(f"📦 Đã đóng gói hồ sơ AI Architect ({cnt} tệp): {os.path.basename(zip_path)}")
        return {"zip_path": zip_path, "files_count": cnt}


STEP_FUNCS = {
    "aa_01_intake": _step_01_intake,
    "aa_02_exterior_concept": _step_02_exterior_concept,
    "aa_03_quick_budget": _step_03_quick_budget,
    "aa_04_floorplan_freeze": _step_04_floorplan_freeze,
    "aa_05_bim_parametric": _step_05_bim_parametric,
    "aa_06_interior_studio": _step_06_interior_studio,
    "aa_07_structure_sync": _step_07_structure_sync,
    "aa_08_mep_coord": _step_08_mep_coord,
    "aa_09_boq_cost": _step_09_boq_cost,
    "aa_10_handover": _step_10_handover,
}
