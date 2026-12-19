"""100-Point Multi-Discipline Construction Dossier Quality & Completeness Grader.

Evaluates a generated project dossier (`KT`, `KC`, `MEP`, `DT`, and `Ho_So_Tron_Bo_A3.pdf`)
against `VN_DOSSIER_STANDARD_V1` across 5 weighted dimensions (100 points total),
enforces strict hard-fail safety/format gates, and emits JSON + Markdown scorecards.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import tempfile
from typing import Any

from pypdf import PdfReader

from .. import construction_signoff_auditor as _auditor
from . import sheet_kit as _sk
from .dossier_standard import (
    DISCIPLINE_SPECS,
    MASTER_PARITY_MAX_SCORE,
    evaluate_clean_room_white_label,
    get_required_dossier_checklist,
    resolve_expected_sheet_kinds,
    resolve_expected_tcvn_tokens,
    resolve_forbidden_phantom_sheet_kinds,
)


def _load_json_safe(path: str, default: Any = None) -> Any:
    if not path or not os.path.isfile(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def _inspect_pdf_on_disk(pdf_path: str) -> dict[str, Any]:
    if not pdf_path or not os.path.isfile(pdf_path):
        return {
            "exists": False,
            "page_count": 0,
            "all_a3_landscape": False,
            "bad_a3_pages": [],
            "page_texts": [],
            "full_text": "",
            "mtime": 0.0,
            "outlines_top": 0,
            "outlines_child_groups": 0,
        }
    rdr = PdfReader(pdf_path)
    w_exp, h_exp = _sk.A3_LANDSCAPE
    bad: list[tuple[int, float, float]] = []
    page_texts: list[str] = []
    for idx, pg in enumerate(rdr.pages, 1):
        w = float(pg.mediabox.width)
        h = float(pg.mediabox.height)
        if abs(w - w_exp) > 2.5 or abs(h - h_exp) > 2.5:
            bad.append((idx, round(w, 1), round(h, 1)))
        page_texts.append(pg.extract_text() or "")
    outlines = list(rdr.outline or [])
    top_bm = sum(1 for x in outlines if not isinstance(x, list))
    child_bm = sum(1 for x in outlines if isinstance(x, list))
    return {
        "exists": True,
        "page_count": len(rdr.pages),
        "all_a3_landscape": len(rdr.pages) > 0 and len(bad) == 0,
        "bad_a3_pages": bad,
        "page_texts": page_texts,
        "full_text": "\n".join(page_texts),
        "mtime": os.path.getmtime(pdf_path),
        "outlines_top": top_bm,
        "outlines_child_groups": child_bm,
    }


def _can_trust_cached_agent_audit(
    pdf_info: dict[str, Any],
    agent_entry: dict[str, Any] | None,
    report_mtime: float,
    *,
    is_live_agent_results: bool,
) -> bool:
    if not pdf_info.get("exists") or not isinstance(agent_entry, dict):
        return False
    if is_live_agent_results:
        return True
    if report_mtime <= 0.0:
        return False
    return float(pdf_info.get("mtime") or 0.0) <= report_mtime + 2.0


def _score_completeness_from_plan(
    disc: str,
    plan_items: list[dict[str, Any]],
    pdf_info: dict[str, Any],
    checklist: dict[str, Any],
    max_pts: float,
) -> tuple[float, dict[str, Any]]:
    prof = checklist.get("profile") if isinstance(checklist.get("profile"), dict) else checklist
    req_kinds = resolve_expected_sheet_kinds(prof, disc)
    forbidden_kinds = resolve_forbidden_phantom_sheet_kinds(prof, disc)
    present_kinds = {str(p.get("kind") or "") for p in plan_items if isinstance(p, dict)}
    missing_kinds = [k for k in req_kinds if k not in present_kinds]
    phantom_kinds = [k for k in forbidden_kinds if k in present_kinds]

    full_txt = pdf_info.get("full_text") or ""
    req_tokens = resolve_expected_tcvn_tokens(prof, disc)
    missing_tokens = [tk for tk in req_tokens if tk.upper() not in full_txt.upper()]

    # Dynamic scaling check vs spec entities
    entity_gaps: list[str] = []
    if phantom_kinds:
        entity_gaps.append(f"Phát sinh bản vẽ ảo không thuộc công trình: {phantom_kinds}")
    if disc == "KT":
        arch_floors = {p.get("storey_id") for p in plan_items if p.get("kind") == "ARCH"}
        for sid in checklist["occupied_storey_ids"]:
            if sid not in arch_floors:
                entity_gaps.append(f"Thiếu mặt bằng kiến trúc tầng {sid}")
        elev_cnt = sum(1 for p in plan_items if p.get("kind") == "ELEV")
        if elev_cnt < 4:
            entity_gaps.append(f"Mặt đứng chỉ có {elev_cnt}/4 hướng")
        if checklist["opening_mark_count"] > 0:
            od_cnt = sum(1 for p in plan_items if p.get("kind") == "OPENING_DETAIL")
            if od_cnt < checklist["opening_mark_count"]:
                entity_gaps.append(f"Chi tiết cửa {od_cnt}/{checklist['opening_mark_count']} mã")
    elif disc == "KC":
        if checklist["footing_count"] > 0 and not any(p.get("kind") == "FOOTING_DETAIL" for p in plan_items):
            entity_gaps.append("Thiếu tờ chi tiết đài móng")
        if checklist["beam_count"] > 0 and not any(p.get("kind") == "BEAM_DETAIL" for p in plan_items):
            entity_gaps.append("Thiếu tờ khai triển dầm")
    elif disc == "MEP":
        if checklist["wc_cluster_count"] > 0 and not any(p.get("kind") == "P_WC_DETAIL" for p in plan_items):
            entity_gaps.append("Thiếu tờ chi tiết cấp thoát nước WC")
    elif disc == "DT":
        if not pdf_info.get("exists") or pdf_info.get("page_count", 0) < 4:
            entity_gaps.append("Hồ sơ dự toán ít hơn 4 tờ chuẩn (DT-00..DT-03+)")

    total_checks = max(1, len(req_kinds) + len(req_tokens) + 2)
    failed_checks = len(missing_kinds) + len(phantom_kinds) + len(missing_tokens) + len(entity_gaps)
    ratio = max(0.0, min(1.0, (total_checks - failed_checks) / float(total_checks)))
    if not pdf_info.get("exists"):
        ratio = 0.0
    score = round(max_pts * ratio, 2)
    return score, {
        "missing_kinds": missing_kinds,
        "phantom_kinds": phantom_kinds,
        "missing_tokens": missing_tokens,
        "entity_gaps": entity_gaps,
        "planned_sheets": len(plan_items),
        "actual_pages": pdf_info.get("page_count", 0),
    }


def _disk_semantic_fallback(
    disc: str,
    spec: dict[str, Any],
    qto: dict[str, Any],
    est: dict[str, Any],
    pdf_path: str,
    plan_items: list[dict[str, Any]],
) -> dict[str, Any]:
    """Run PDF-on-disk semantic audit when no fresh in-memory `DrawBoxLedger` is available."""
    from .master_assembler import audit_boq_dossier_semantics, audit_mep_dossier_semantics

    info = _inspect_pdf_on_disk(pdf_path)
    sheet_codes = [str(p.get("code") or "") for p in plan_items if isinstance(p, dict)]
    if disc == "MEP":
        return audit_mep_dossier_semantics(spec, {"pdf_path": pdf_path, "sheet_codes": sheet_codes, "sheet_plan": plan_items})
    if disc == "DT":
        return audit_boq_dossier_semantics(spec, qto, est, {"pdf_path": pdf_path, "sheet_codes": sheet_codes})

    # For KT & KC on disk (without live DrawBoxLedger): check sequential codes, page count, stub text, white-label, and Null!=0
    violations: list[str] = []
    full_txt = info["full_text"]
    page_texts = info["page_texts"]
    n_pages = len(page_texts)
    if n_pages == 0:
        violations.append(f"PDF {disc} rỗng hoặc không tồn tại.")
    for idx, ptxt in enumerate(page_texts):
        u_t = ptxt.upper()
        if "CHẾ ĐỘ XEM NHANH" in u_t or "TRÍCH XUẤT NHANH TỪ DESIGN SPEC" in u_t:
            violations.append(f"Trang {idx + 1} chứa nội dung stub 'CHẾ ĐỘ XEM NHANH'.")
        exp_code = f"KT-{idx + 1:02d}" if disc == "KT" else f"KC-{idx:02d}"
        if not re.search(rf"\b{re.escape(exp_code)}\b", ptxt):
            violations.append(f"Trang {idx + 1} thiếu mã tờ tuần tự '{exp_code}'.")
    for bad in evaluate_clean_room_white_label(full_txt):
        violations.append(f"Phát hiện thương hiệu cấm '{bad}' trong {disc}.")
    if disc == "KC":
        bbs_approved = bool((spec.get("approved_rebar_schedule") or {}).get("approved"))
        if not bbs_approved and "NULL != 0" not in full_txt.upper():
            violations.append("KC PRELIM thiếu banner an toàn 'NULL != 0'.")
        if bbs_approved and "ĐÃ CÓ KỸ SƯ KẾT CẤU PHÊ DUYỆT BBS" not in full_txt.upper():
            violations.append("KC APPROVED thiếu banner đã phê duyệt BBS.")
    return {
        "ok": len(violations) == 0,
        "violation_count": len(violations),
        "violations": violations,
        "gates": {"disk_audit": violations},
    }


def _format_scorecard_markdown(sc: dict[str, Any]) -> str:
    lines = [
        f"# BÁO CÁO CHẤM ĐIỂM CHẤT LƯỢNG HỒ SƠ THI CÔNG (VN_DOSSIER_STANDARD_V1)",
        "",
        f"- **Công trình**: {sc.get('project_name') or sc.get('project_id')}",
        f"- **Revision**: `{sc.get('revision')}` · **Thời điểm chấm**: `{sc.get('graded_at')}`",
        f"- **Tổng điểm**: **{sc.get('score_100')} / 100.0** · **Xếp loại**: **{sc.get('verdict_label_vi')}** (`{sc.get('verdict')}`)",
        "",
        "## 1. Bảng Điểm Theo 5 Trụ Cột",
        "",
        "| Trụ cột | Điểm đạt | Điểm tối đa | Tỷ lệ | Trạng thái | Ghi chú |",
        "|---|---:|---:|---:|:---:|---|",
    ]
    for key, dim in (sc.get("dimensions") or {}).items():
        pct = round(100.0 * float(dim["score"]) / max(1.0, float(dim["max_score"])), 1)
        st = "ĐẠT" if dim.get("ok") else "CẦN RÀ SOÁT"
        lines.append(
            f"| {dim['label']} (`{key}`) | {dim['score']:.2f} | {dim['max_score']:.1f} | {pct}% | {st} | {dim.get('summary', '')} |"
        )

    conc = sc.get("parallel_concurrency") or {}
    if conc:
        lines.extend([
            "",
            "## 2. Hiệu Năng Luồng Agent Song Song (4 Bộ Môn)",
            f"- Số luồng song song thực tế: `{conc.get('distinct_threads', 1)}` · Chồng lấp thời gian thực: `{conc.get('parallel_overlap_detected', False)}`",
            f"- Tổng thời gian từng agent: `{conc.get('sum_agent_elapsed_s', 0)}s` · Thời gian thực tế (Wall): `{conc.get('total_wall_s', 0)}s` · Hệ số tăng tốc: `{conc.get('speedup_ratio', 1.0)}x`",
        ])

    hfs = sc.get("hard_failures") or []
    lines.extend(["", f"## 3. Cổng Chặn Nghiêm Trọng (Hard-Fail Gates: {len(hfs)})"])
    if not hfs:
        lines.append("- Không phát hiện lỗi chặn nghiêm trọng nào (0 hard failures).")
    else:
        for hf in hfs:
            lines.append(f"- **[HARD FAIL]** {hf}")

    notes = sc.get("findings") or []
    if notes:
        lines.extend(["", "## 4. Chi Tiết Rà Soát & Khuyến Nghị"])
        for n in notes[:20]:
            lines.append(f"- {n}")

    vis_aud = sc.get("visual_audit")
    if isinstance(vis_aud, dict):
        lines.extend([
            "",
            "## 5. Kiểm tra Thị giác Bản vẽ (Pixel QA & VLM Critic)",
            f"- **Chế độ**: `{vis_aud.get('mode')}` · **Visual Score**: **{vis_aud.get('visual_score_100')}/100** · **Combined Score (80/20)**: **{sc.get('combined_score_100')}/100**",
            f"- **Ảnh Contact Sheet**: `{vis_aud.get('contact_sheet_png', '')}`",
            "",
            "| Bộ môn | Tờ | Điểm Pixel QA | Mật độ mực | Mép khung |",
            "|---|---|---:|---:|---:|",
        ])
        for sh in (vis_aud.get("audited_sheets") or [])[:12]:
            pqa = sh.get("pixel_qa") or {}
            lines.append(
                f"| `{sh.get('discipline')}` | `{sh.get('sheet_code')}` | {pqa.get('pixel_score_100', 0)}/100 | "
                f"{pqa.get('ink_density_pct', 0)}% | {pqa.get('edge_clipping_pct', 0)}% |"
            )
        v_defs = vis_aud.get("defects") or []
        if v_defs:
            lines.append("")
            for vd in v_defs[:12]:
                lines.append(
                    f"- **[{vd.get('severity', 'warning').upper()}] [{vd.get('discipline')}] {vd.get('sheet_code')}**: {vd.get('description')}"
                )

    return "\n".join(lines) + "\n"


def grade_dossier_package(
    project_dir: str,
    rev: str = "rev1",
    *,
    agent_results: dict[str, Any] | None = None,
    run_cold_sla_check: bool = True,
    max_raster_pages: int = 6,
    write_reports: bool = True,
    run_visual_critic: bool = False,
    enable_vlm: bool = True,
    vlm_provider: str = "auto",
    vlm_model: str = "auto",
    max_visual_sheets_per_discipline: int = 2,
    contact_sheet_only_vlm: bool = True,
    visual_target_disciplines: list[str] | tuple[str, ...] | None = None,
    previous_visual_audit: dict[str, Any] | None = None,
    vlm_critic_fn: Any = None,
) -> dict[str, Any]:
    """Grade all 4 discipline PDFs + Master PDF + Cross-Discipline Parity on a 100-point scale."""
    from .arch_sheets import plan_arch_sheets
    from .boq_sheets import plan_boq_sheets
    from .master_assembler import _ensure_spec_qto_est_chk, render_single_sheet
    from .mep_sheets import plan_mep_sheets
    from .struct_sheets import plan_struct_sheets

    pdir = os.path.abspath(project_dir)
    spec, qto, est, _, rdir = _ensure_spec_qto_est_chk(pdir, rev)
    draw_dir = os.path.join(rdir, "drawings")
    cost_dir = os.path.join(rdir, "cost")
    os.makedirs(draw_dir, exist_ok=True)

    # Load parallel report if caller didn't pass live agent_results
    is_live_agents = isinstance(agent_results, dict) and bool(agent_results)
    report_path = os.path.join(draw_dir, "dossier_parallel_agents_report.json")
    report_mtime = os.path.getmtime(report_path) if os.path.isfile(report_path) else 0.0
    cached_rep = _load_json_safe(report_path, {}) or {}
    effective_agents = agent_results if is_live_agents else (cached_rep.get("agents") or {})

    checklist = get_required_dossier_checklist(spec)
    plans_by_disc = {
        "KT": plan_arch_sheets(spec, mode="full"),
        "KC": plan_struct_sheets(spec, mode="full"),
        "MEP": plan_mep_sheets(spec, mode="full"),
        "DT": plan_boq_sheets(spec, qto, est),
    }

    hard_failures: list[str] = []
    findings: list[str] = []
    dimensions: dict[str, dict[str, Any]] = {}
    pdf_infos: dict[str, dict[str, Any]] = {}

    weight_split = {
        "KT": (10.0, 10.0, 5.0),
        "KC": (10.0, 10.0, 5.0),
        "MEP": (8.0, 8.0, 4.0),
        "DT": (6.0, 6.0, 3.0),
    }

    for disc in ("KT", "KC", "MEP", "DT"):
        dspec = DISCIPLINE_SPECS[disc]
        pdf_path = os.path.join(rdir, dspec["pdf_rel_path"])
        pinfo = _inspect_pdf_on_disk(pdf_path)
        pdf_infos[disc] = pinfo
        ag_entry = effective_agents.get(disc) if isinstance(effective_agents, dict) else None
        trust_cached = _can_trust_cached_agent_audit(
            pinfo, ag_entry, report_mtime, is_live_agent_results=is_live_agents
        )

        w_comp, w_sem, w_hyg = weight_split[disc]
        comp_score, comp_det = _score_completeness_from_plan(disc, plans_by_disc[disc], pinfo, checklist, w_comp)

        if not pinfo["exists"]:
            hard_failures.append(f"[{disc}] Thiếu file PDF bộ môn: {dspec['pdf_rel_path']}")
        elif not pinfo["all_a3_landscape"]:
            hard_failures.append(f"[{disc}] Phát hiện trang sai khổ A3 ngang: {pinfo['bad_a3_pages'][:3]}")

        # Clean-room & critical disk content gates (always run directly on current PDF bytes)
        full_txt = pinfo["full_text"]
        brand_hits = evaluate_clean_room_white_label(full_txt)
        if brand_hits:
            hard_failures.append(f"[{disc}] Lộ chuỗi thương hiệu cấm trên PDF: {brand_hits}")
        if "CHẾ ĐỘ XEM NHANH" in full_txt.upper() or "TRÍCH XUẤT NHANH TỪ DESIGN SPEC" in full_txt.upper():
            hard_failures.append(f"[{disc}] Phát hiện trang stub 'CHẾ ĐỘ XEM NHANH'.")

        if disc == "MEP" and pinfo["exists"]:
            if re.search(r"P_đặt\s*=\s*0(?:\.0+)?\s*kW", full_txt) or re.search(r"P_tt\s*=\s*0(?:\.0+)?\s*kW", full_txt) or re.search(r"Dòng tính toán tổng (?:1P|3P):\s*0(?:\.0+)?\s*A", full_txt):
                hard_failures.append("[MEP] Lỗi công suất/dòng điện bằng 0 (placeholder bug).")

        if disc == "DT" and pinfo["exists"]:
            m2 = est.get("mode_2_detailed_boq_summary") or {}
            exp_vnd = int(round(float(m2.get("known_combined_subtotal_vnd") or 0)))
            exp_s = f"{exp_vnd:,} đ"
            dt01_txt = pinfo["page_texts"][1] if len(pinfo["page_texts"]) > 1 else ""
            if exp_vnd > 0 and (exp_s not in dt01_txt and exp_s.replace(",", ".") not in dt01_txt):
                hard_failures.append(f"[DT] Tổng cộng trên DT-01 không khớp estimate.json ({exp_s}).")
            if m2.get("final_closed_total_vnd") is None and "chờ duyệt ks (null != 0)" not in dt01_txt.lower():
                hard_failures.append("[DT] Vi phạm cổng an toàn Null != 0 trên DT-01.")

        # Semantic & Ledger Audits
        if trust_cached and isinstance(ag_entry, dict) and isinstance(ag_entry.get("semantic_audit"), dict):
            sem_aud = ag_entry["semantic_audit"]
            led_aud = ag_entry.get("ledger_audit") or {}
        else:
            sem_aud = _disk_semantic_fallback(disc, spec, qto, est, pdf_path, plans_by_disc[disc])
            led_aud = {}

        if isinstance(led_aud, dict) and led_aud.get("pages_audited", 0) > 0:
            if int(led_aud.get("overlap_count") or 0) > 0 or int(led_aud.get("overflow_count") or 0) > 0:
                hard_failures.append(
                    f"[{disc}] Lỗi DrawBoxLedger: overlap={led_aud.get('overlap_count')}, overflow={led_aud.get('overflow_count')}"
                )

        sem_viols = list(sem_aud.get("violations") or [])
        sem_ratio = 1.0 if (pinfo["exists"] and sem_aud.get("ok")) else max(0.0, 1.0 - 0.15 * len(sem_viols))
        if not pinfo["exists"]:
            sem_ratio = 0.0
        sem_score = round(w_sem * sem_ratio, 2)

        hyg_ok = bool(
            pinfo["exists"]
            and pinfo["all_a3_landscape"]
            and not brand_hits
            and (not led_aud or (led_aud.get("overlap_count", 0) == 0 and led_aud.get("overflow_count", 0) == 0))
        )
        hyg_score = w_hyg if hyg_ok else round(w_hyg * (0.4 if pinfo["exists"] else 0.0), 2)

        dim_total = round(comp_score + sem_score + hyg_score, 2)
        dim_max = float(dspec["max_score"])
        for v_msg in sem_viols[:5]:
            findings.append(f"[{disc}] {v_msg}")
        for g_msg in comp_det.get("entity_gaps") or []:
            findings.append(f"[{disc}] {g_msg}")

        dimensions[disc] = {
            "label": dspec["name_vi"],
            "score": dim_total,
            "max_score": dim_max,
            "ok": dim_total >= 0.85 * dim_max and not sem_viols,
            "summary": f"{pinfo['page_count']} tờ A3 · Semantic {'OK' if sem_aud.get('ok') else f'{len(sem_viols)} lỗi'}",
            "breakdown": {
                "completeness": {"score": comp_score, "max": w_comp, "detail": comp_det},
                "semantics": {"score": sem_score, "max": w_sem, "violation_count": len(sem_viols), "violations": sem_viols[:8]},
                "hygiene": {"score": hyg_score, "max": w_hyg, "a3_ok": pinfo["all_a3_landscape"], "ledger_ok": led_aud.get("ok", True)},
            },
        }

    # --- Dimension 5: Master Dossier, Cross-Discipline Parity & Cold-Start SLA (15.0 pts) ---
    master_pdf_path = os.path.join(draw_dir, "Ho_So_Tron_Bo_A3.pdf")
    m_info = _inspect_pdf_on_disk(master_pdf_path)
    master_pts = 0.0
    if not m_info["exists"]:
        hard_failures.append("[MASTER] Thiếu file hợp nhất Ho_So_Tron_Bo_A3.pdf")
    else:
        if not m_info["all_a3_landscape"]:
            hard_failures.append(f"[MASTER] Trang sai khổ A3 ngang: {m_info['bad_a3_pages'][:3]}")
        m_brands = evaluate_clean_room_white_label(m_info["full_text"])
        if m_brands:
            hard_failures.append(f"[MASTER] Lộ chuỗi thương hiệu cấm: {m_brands}")
        p1_txt = m_info["page_texts"][0] if m_info["page_texts"] else ""
        p_last_txt = m_info["page_texts"][-1] if m_info["page_texts"] else ""
        tot_p = m_info["page_count"]
        cov_ok = ("KT-00" in p1_txt.upper()) and (f"1/{tot_p}" in p1_txt) and (f"{tot_p}/{tot_p}" in p_last_txt)
        bm_ok = m_info["outlines_top"] >= 5 and m_info["outlines_child_groups"] >= 5
        vis = _auditor.audit_pdf_drawings_visual(master_pdf_path, max_raster_pages=max_raster_pages)
        vis_ok = bool(vis.get("ok"))
        if not vis_ok:
            findings.extend([f"[MASTER_VIS] {x}" for x in (vis.get("issues") or [])[:4]])
        master_pts = round(
            (1.5 if m_info["all_a3_landscape"] else 0.0)
            + (1.2 if cov_ok else 0.0)
            + (1.3 if bm_ok else 0.0)
            + (1.0 if vis_ok else 0.5),
            2,
        )

    # Cross-discipline parity checks (7.0 pts)
    parity_checks: list[tuple[str, bool]] = []
    site = spec.get("site") or {}
    W_mm = str(int(round(float(site.get("width_mm") or 5000))))
    D_mm = str(int(round(float(site.get("depth_mm") or 15000))))
    dim_str = f"{W_mm}×{D_mm}"
    parity_checks.append((
        "Kích thước khu đất đồng nhất trên KT/KC/MEP/DT",
        all(dim_str in (pdf_infos[d]["full_text"] or "") or W_mm in (pdf_infos[d]["full_text"] or "") for d in ("KT", "KC", "MEP", "DT") if pdf_infos[d]["exists"])
        and all(pdf_infos[d]["exists"] for d in ("KT", "KC", "MEP", "DT")),
    ))
    op_marks = checklist["opening_marks"]
    if op_marks and pdf_infos["KT"]["exists"] and pdf_infos["DT"]["exists"]:
        kt_has_ops = all(mk in pdf_infos["KT"]["full_text"] for mk in op_marks)
        kc_has_lintel = (not pdf_infos["KC"]["exists"]) or ("LANH TÔ" in pdf_infos["KC"]["full_text"].upper())
        dt_has_doors = ("CỬA" in pdf_infos["DT"]["full_text"].upper())
        parity_checks.append(("Đồng bộ Cửa (KT) ↔ Lanh tô (KC) ↔ BOQ Cửa (DT)", kt_has_ops and kc_has_lintel and dt_has_doors))
    else:
        parity_checks.append(("Đồng bộ Cửa ↔ Lanh tô ↔ BOQ", True))

    if checklist["wc_cluster_count"] > 0 and pdf_infos["KT"]["exists"] and pdf_infos["MEP"]["exists"] and pdf_infos["DT"]["exists"]:
        wc_sync = (
            "WC" in pdf_infos["KT"]["full_text"].upper()
            and "WSFU" in pdf_infos["MEP"]["full_text"].upper()
            and ("BỒN CẦU" in pdf_infos["DT"]["full_text"].upper() or "SAN-" in pdf_infos["DT"]["full_text"].upper() or "VỆ SINH" in pdf_infos["DT"]["full_text"].upper())
        )
        parity_checks.append(("Đồng bộ WC (KT) ↔ Thủy lực (MEP) ↔ Vật tư vệ sinh (DT)", wc_sync))
    else:
        parity_checks.append(("Đồng bộ WC ↔ Thủy lực ↔ Vật tư vệ sinh", True))

    bbs_app = checklist["bbs_approved"]
    if pdf_infos["KC"]["exists"] and pdf_infos["DT"]["exists"]:
        if bbs_app:
            app_sync = ("ĐÃ CÓ KỸ SƯ KẾT CẤU PHÊ DUYỆT BBS" in pdf_infos["KC"]["full_text"].upper()) and ("Đã duyệt KS" in pdf_infos["DT"]["full_text"])
        else:
            app_sync = ("NULL != 0" in pdf_infos["KC"]["full_text"].upper()) and ("Null != 0" in pdf_infos["DT"]["full_text"])
        parity_checks.append(("Đồng bộ trạng thái phê duyệt cốt thép KC ↔ DT (Null != 0)", app_sync))
    else:
        parity_checks.append(("Đồng bộ trạng thái phê duyệt cốt thép KC ↔ DT", False))

    all_clean_wl = all(not evaluate_clean_room_white_label(pdf_infos[d]["full_text"]) for d in ("KT", "KC", "MEP", "DT") if pdf_infos[d]["exists"])
    parity_checks.append(("Sạch thương hiệu mẫu (White-Label Clean-Room 100%)", all_clean_wl))

    passed_parity = sum(1 for _, ok in parity_checks if ok)
    for nm, ok in parity_checks:
        if not ok:
            findings.append(f"[PARITY] Chưa đạt: {nm}")
    parity_pts = round(7.0 * (passed_parity / max(1, len(parity_checks))), 2)

    # Cold-start < 2.0s single-sheet SLA check across 4 disciplines (3.0 pts), picked dynamically from plans
    cold_details: list[dict[str, Any]] = []
    if run_cold_sla_check:
        sla_codes: list[str] = []
        pref_kinds = {
            "KT": ("PLAN_COLOR", "LEGEND_SYMBOLS", "SITE_PLAN", "ARCH"),
            "KC": ("FOUND_PLAN", "COL_PLAN", "FLOOR_FRAMING", "SUMMARY_DASHBOARD"),
            "MEP": ("E_RISER", "E_ELV_SCHEMATIC", "P_WC_DETAIL", "E_POWER_PLAN"),
            "DT": ("DT_SUMMARY_DASHBOARD", "DT_DETAILED_BOQ", "DT_COVER_TOC"),
        }
        for d_k in ("KT", "KC", "MEP", "DT"):
            items = plans_by_disc.get(d_k) or []
            picked = ""
            for pk in pref_kinds[d_k]:
                hit = next((str(x.get("code") or "") for x in items if isinstance(x, dict) and x.get("kind") == pk and x.get("code")), "")
                if hit:
                    picked = hit
                    break
            if not picked and len(items) > 1 and isinstance(items[1], dict) and items[1].get("code"):
                picked = str(items[1]["code"])
            elif not picked and items and isinstance(items[0], dict) and items[0].get("code"):
                picked = str(items[0]["code"])
            if picked:
                sla_codes.append(picked)
        with tempfile.TemporaryDirectory(prefix="dossier_cold_sla_") as cold_tmp:
            for sc_code in sla_codes:
                out_p = os.path.join(cold_tmp, f"{sc_code}.pdf")
                sr = render_single_sheet(pdir, rev, sc_code, out_pdf=out_p, render_png=False)
                p_chk = _inspect_pdf_on_disk(out_p)
                is_stub = "CHẾ ĐỘ XEM NHANH" in p_chk["full_text"].upper()
                if is_stub:
                    hard_failures.append(f"[COLD_SLA] Bản vẽ {sc_code} rơi vào stub 'CHẾ ĐỘ XEM NHANH'.")
                ok_one = bool(sr.get("ok") and sr.get("elapsed_s", 99.0) < 2.0 and p_chk["all_a3_landscape"] and not is_stub)
                cold_details.append({"sheet_code": sc_code, "elapsed_s": sr.get("elapsed_s"), "ok": ok_one, "source": sr.get("source")})
        sla_pts = round(3.0 * (sum(1 for x in cold_details if x["ok"]) / 4.0), 2)
    else:
        sla_pts = 3.0

    p_and_m_total = round(master_pts + parity_pts + sla_pts, 2)
    dimensions["PARITY_AND_MASTER"] = {
        "label": "Đồng bộ Đa bộ môn, Hồ sơ Trọn bộ & Cold-SLA",
        "score": p_and_m_total,
        "max_score": MASTER_PARITY_MAX_SCORE,
        "ok": p_and_m_total >= 0.85 * MASTER_PARITY_MAX_SCORE and passed_parity == len(parity_checks),
        "summary": f"Master {m_info['page_count']}p · Parity {passed_parity}/{len(parity_checks)} · Cold SLA {'OK' if sla_pts == 3.0 else 'Check'}",
        "breakdown": {
            "master_pdf": {"score": master_pts, "max": 5.0, "pages": m_info["page_count"], "bookmarks_top": m_info["outlines_top"]},
            "cross_parity": {"score": parity_pts, "max": 7.0, "checks": [{"name": n, "ok": o} for n, o in parity_checks]},
            "cold_sla": {"score": sla_pts, "max": 3.0, "skipped": not run_cold_sla_check, "samples": cold_details},
        },
    }

    score_100 = round(sum(float(d["score"]) for d in dimensions.values()), 2)
    all_discs_85 = all(dimensions[d]["score"] >= 0.85 * dimensions[d]["max_score"] for d in ("KT", "KC", "MEP", "DT"))
    all_discs_75 = all(dimensions[d]["score"] >= 0.75 * dimensions[d]["max_score"] for d in ("KT", "KC", "MEP", "DT"))

    if hard_failures or score_100 < 60.0:
        verdict = "FAIL"
        verdict_vi = "KHÔNG ĐẠT (CÓ LỖI CHẶN)"
    elif score_100 >= 90.0 and all_discs_85:
        verdict = "PASS_EXCELLENT"
        verdict_vi = "ĐẠT XUẤT SẮC (CHUẨN HỒ SƠ THI CÔNG)"
    elif score_100 >= 80.0 and all_discs_75:
        verdict = "PASS_STANDARD"
        verdict_vi = "ĐẠT CHUẨN"
    else:
        verdict = "NEEDS_IMPROVEMENT"
        verdict_vi = "CẦN BỔ SUNG THÔNG TIN"

    scorecard = {
        "ok": verdict in ("PASS_EXCELLENT", "PASS_STANDARD"),
        "schema": "ai_architect.dossier_quality_scorecard.v1",
        "graded_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "project_id": spec.get("project_id") or os.path.basename(pdir),
        "project_name": spec.get("name") or "",
        "revision": rev,
        "score_100": score_100,
        "verdict": verdict,
        "verdict_label_vi": verdict_vi,
        "hard_failures": hard_failures,
        "findings": findings,
        "dimensions": dimensions,
        "parallel_concurrency": cached_rep.get("concurrency") or {},
    }

    if run_visual_critic:
        from .vlm_sheet_critic import run_vlm_dossier_visual_audit

        vis_audit = run_vlm_dossier_visual_audit(
            pdir,
            rev=rev,
            enable_vlm=enable_vlm,
            provider=vlm_provider,
            model=vlm_model,
            max_sheets_per_discipline=max_visual_sheets_per_discipline,
            target_disciplines=visual_target_disciplines,
            previous_visual_audit=previous_visual_audit,
            contact_sheet_only_vlm=contact_sheet_only_vlm,
            plan_by_discipline=plans_by_disc,
            vlm_critic_fn=vlm_critic_fn,
        )
        vis_score = float(vis_audit.get("visual_score_100") or 0.0)
        for vd in vis_audit.get("defects") or []:
            d_disc = str(vd.get("discipline") or "KT").upper()
            sc_c = str(vd.get("sheet_code") or "")
            cat = str(vd.get("category") or "")
            desc = str(vd.get("description") or "")
            if vd.get("source") == "pixel_qa" and cat == "blank_sheet":
                hard_failures.append(f"[{d_disc}] Trang trắng ({sc_c}): {desc}")
            else:
                findings.append(f"[VIS:{d_disc}:{sc_c}] {desc}")
        if hard_failures:
            scorecard["verdict"] = "FAIL"
            scorecard["verdict_label_vi"] = "KHÔNG ĐẠT (CÓ LỖI CHẶN)"
            scorecard["ok"] = False
        scorecard["visual_audit"] = vis_audit
        scorecard["visual_score_100"] = vis_score
        scorecard["combined_score_100"] = round(0.80 * score_100 + 0.20 * vis_score, 2)
    else:
        # Preserve fresh on-disk visual audit (e.g., when Role 7 / handover re-runs grader without re-invoking VLM)
        vis_json_p = os.path.join(draw_dir, "dossier_visual_audit.json")
        cached_vis = _load_json_safe(vis_json_p)
        if isinstance(cached_vis, dict) and cached_vis.get("visual_score_100") is not None:
            latest_pdf_mtime = max(
                [float(pdf_infos[d].get("mtime") or 0.0) for d in ("KT", "KC", "MEP", "DT") if pdf_infos[d].get("exists")] + [0.0]
            )
            if os.path.getmtime(vis_json_p) >= latest_pdf_mtime - 2.0:
                vis_score = float(cached_vis.get("visual_score_100") or 0.0)
                scorecard["visual_audit"] = cached_vis
                scorecard["visual_score_100"] = vis_score
                scorecard["combined_score_100"] = round(0.80 * score_100 + 0.20 * vis_score, 2)

    if write_reports:
        json_path = os.path.join(draw_dir, "dossier_quality_scorecard.json")
        md_path = os.path.join(draw_dir, "dossier_quality_scorecard.md")
        with open(json_path, "w", encoding="utf-8") as jf:
            json.dump(scorecard, jf, ensure_ascii=False, indent=2)
        with open(md_path, "w", encoding="utf-8") as mf:
            mf.write(_format_scorecard_markdown(scorecard))
        scorecard["report_json_path"] = json_path
        scorecard["report_md_path"] = md_path

    return scorecard


__all__ = ["grade_dossier_package"]
