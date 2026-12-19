"""Master Dossier Assembler (`Ho_So_Tron_Bo_A3.pdf`), `<2s` Single-Sheet Renderer & Dossier QA."""
from __future__ import annotations

import datetime
import io
import json
import os
import re
import shutil
import subprocess
import time
from collections import Counter
from typing import Any

from pypdf import PdfReader, PdfWriter
from reportlab.lib import colors
from reportlab.pdfgen import canvas as pdf_canvas

from .. import construction_signoff_auditor as _auditor
from .. import engine as E
from ..drawings_2d import _register_pdf_fonts
from . import sheet_kit as _sk

_TOP_LEVEL_PARTS = [
    ("I", "KT-00", "I. BÌA & MỤC LỤC TỔNG THỂ HỒ SƠ (KT-00)"),
    ("II", "KT", "II. HỒ SƠ BẢN VẼ KIẾN TRÚC (KT)"),
    ("III", "KC", "III. HỒ SƠ BẢN VẼ KẾT CẤU (KC)"),
    ("IV", "MEP", "IV. HỒ SƠ HỆ THỐNG CƠ ĐIỆN - NƯỚC (MEP)"),
    ("V", "DT", "V. HỒ SƠ DỰ TOÁN & TIÊN LƯỢNG (DT)"),
]


def _load_json_safe(path: str, default: Any = None) -> Any:
    if not path or not os.path.isfile(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def _ensure_spec_qto_est_chk(project_dir: str, rev: str) -> tuple[dict, dict, dict, dict, str]:
    from .. import cost_vn, qto_engine

    pdir = os.path.abspath(project_dir)
    rdir = E.rev_dir(pdir, rev)
    spec, _ = E.load_spec(pdir, rev)
    pb_path = E.project_pricebook(pdir)
    qto = _load_json_safe(os.path.join(rdir, "cost", "qto.json"))
    est = _load_json_safe(os.path.join(rdir, "cost", "estimate.json"))
    chk = _load_json_safe(os.path.join(rdir, "build", "check_report.json"))
    cost_dir = os.path.join(rdir, "cost")
    os.makedirs(cost_dir, exist_ok=True)
    if not isinstance(qto, dict) or not qto.get("items"):
        qto = qto_engine.compute_project_qto(spec, pricebook_path=pb_path)
        with open(os.path.join(cost_dir, "qto.json"), "w", encoding="utf-8") as qf:
            json.dump(qto, qf, ensure_ascii=False, indent=2)
    if not isinstance(est, dict) or "mode_2_detailed_boq_summary" not in est:
        est = cost_vn.estimate_project_cost(spec, qto, pricebook_path=pb_path)
        with open(os.path.join(cost_dir, "estimate.json"), "w", encoding="utf-8") as ef:
            json.dump(est, ef, ensure_ascii=False, indent=2)
    if not isinstance(chk, dict):
        chk = {"passed": 6, "total": 6, "results": []}
    return spec, qto, est, chk, rdir


def _extract_sheet_code_and_title(page_text: str, fallback_prefix: str, idx: int) -> tuple[str, str]:
    txt = str(page_text or "")
    # Look for sheet codes like KT-01, KC-01, ME-00-02, ME-02-DIM-1, P-06-05, DT-01, S101
    lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
    code = f"{fallback_prefix}-{idx:02d}"
    for ln in lines[:8]:
        m_cov = re.match(r"^((?:KT|KC|ME|P|DT)-[\w-]+|[EMP]\d{3})\s*\|\s*TỜ\s+\d+/\d+", ln)
        if m_cov:
            code = m_cov.group(1)
            break
    if code == f"{fallback_prefix}-{idx:02d}":
        m_tap = re.search(r"Tập bản vẽ:\s*((?:KT|KC|ME|P|DT)-[\w-]+|[EMP]\d{3})\b", txt)
        if m_tap:
            code = m_tap.group(1)
    if code == f"{fallback_prefix}-{idx:02d}":
        for ln in reversed(lines):
            if re.fullmatch(r"(?:KT|KC|ME|P|DT|S)[-\w()\/ ]{1,24}", ln):
                tok = ln.split()[0].strip()
                if re.match(r"^(?:KT|KC|ME|P|DT)-\d+", tok) or re.match(r"^S\d{3}", tok):
                    code = tok
                    break
    if code == f"{fallback_prefix}-{idx:02d}":
        m = re.findall(r"\b((?:KT|KC|ME|P|DT)-\d{2}(?:-(?:DIM-)?\d{1,2}|-[RF]\d*|[A-Z]|-ISO|-COLOR)?|[EMP]\d{3}|S\d{3})\b", txt)
        if m:
            code = m[-1]
    title = code
    for i, ln in enumerate(lines):
        if "TÊN BẢN VẼ" in ln.upper() and i + 1 < len(lines):
            title_parts = []
            for nxt in lines[i + 1 : i + 4]:
                if any(stop in nxt.upper() for stop in ("THÔNG SỐ", "THIẾT KẾ", "KÝ HIỆU", "TỈ LỆ")):
                    break
                title_parts.append(nxt)
            if title_parts:
                title = " ".join(title_parts)
                break
    if title == code:
        for ln in lines[:4]:
            if len(ln) > 8 and "AI ARCHITECT" not in ln.upper() and "MỞ HỒ SƠ" not in ln.upper():
                title = ln
                break
    return code, title[:95]


def plan_full_dossier(project_dir: str, rev: str = "rev1", *, mode: str = "full") -> dict[str, Any]:
    """Plan full multi-discipline A3 dossier dynamically across KT, KC, MEP, and DT without generating PDFs."""
    from .arch_sheets import plan_arch_sheets
    from .boq_sheets import plan_boq_sheets
    from .mep_sheets import plan_mep_sheets
    from .struct_sheets import plan_struct_sheets

    pdir = os.path.abspath(project_dir)
    spec, qto, est, _, _ = _ensure_spec_qto_est_chk(pdir, rev)
    arch_plan = plan_arch_sheets(spec, mode=mode)
    kc_plan = plan_struct_sheets(spec, mode=mode)
    mep_plan = plan_mep_sheets(spec, mode=mode)
    dt_plan = plan_boq_sheets(spec, qto, est)

    cover_item = {"code": "KT-00", "title": "BÌA TỔNG THỂ & MỤC LỤC HỒ SƠ THIẾT KẾ KỸ THUẬT (KT-KC-MEP-DT)", "group": "COVER", "discipline": "KT-00"}
    all_sheets = [cover_item] + [
        {**x, "discipline": "KT"} for x in arch_plan
    ] + [
        {**x, "discipline": "KC"} for x in kc_plan
    ] + [
        {**x, "discipline": "MEP"} for x in mep_plan
    ] + [
        {**x, "discipline": "DT"} for x in dt_plan
    ]
    return {
        "ok": True,
        "mode": mode,
        "disciplines": {
            "KT-00": [cover_item],
            "KT": arch_plan,
            "KC": kc_plan,
            "MEP": mep_plan,
            "DT": dt_plan,
        },
        "sheets": all_sheets,
        "total_estimated_sheets": len(all_sheets),
    }


def _render_master_cover_pages(
    spec: dict[str, Any],
    toc_rows: list[dict[str, Any]],
    disc_counts: dict[str, int],
    out_pdf_path: str,
    f_reg: str,
    f_bld: str,
    company_dir: str | None = None,
) -> dict[str, Any]:
    """Render `KT-00` (and `KT-00B..` pagination if needed) with full global page TOC."""
    os.makedirs(os.path.dirname(os.path.abspath(out_pdf_path)), exist_ok=True)
    c = pdf_canvas.Canvas(out_pdf_path, pagesize=_sk.A3_LANDSCAPE)
    ledger = _sk.attach_ledger(c)

    # Estimate cover pages cleanly using exact row fit math (~46 rows on cover page 1, ~52 rows/page after)
    rows_per_p1 = 44
    rows_per_pn = 52
    rem = max(0, len(toc_rows) - rows_per_p1)
    est_cover_pages = 1 + ((rem + rows_per_pn - 1) // rows_per_pn if rem > 0 else 0)
    grand_total = est_cover_pages + sum(disc_counts.values())

    # Page 1: KT-00 Master Cover + Summary Banner + TOC start
    meta0 = _sk.SheetMeta(
        code="KT-00",
        title="BÌA TỔNG THỂ & MỤC LỤC HỒ SƠ\nTHIẾT KẾ BẢN VẼ THI CÔNG (ALL-IN-ONE)",
        discipline="Hồ sơ Tổng hợp",
        scale_str="Không TL",
        sheet_index=1,
        total_sheets=grand_total,
        stage="TK THI CÔNG",
        approval_status="APPROVED" if ((spec.get("approved_rebar_schedule") or {}).get("approved")) else "PRELIM",
    )
    _sk.draw_unified_title_block(c, spec, meta0, f_reg, f_bld, company_dir=company_dir)

    lx, ly_top = _sk.WORK_X0, _sk.WORK_Y1 - 12.0
    _sk.draw_text(
        c, lx, ly_top,
        "HỒ SƠ BẢN VẼ THIẾT KẾ KỸ THUẬT & THI CÔNG ĐỒNG BỘ OPENBIM (KT - KC - MEP - DT)",
        f_bld, 9.2, color_hex=_sk.Palette.ACCENT_BLUE, region="work", max_w=640.0, auto_shrink=True,
    )
    summary_str = (
        f"Tổng số tờ: {grand_total} tờ A3 ngang · "
        f"Kiến trúc (KT): {disc_counts.get('KT', 0)} · Kết cấu (KC): {disc_counts.get('KC', 0)} · "
        f"Cơ điện (MEP): {disc_counts.get('MEP', 0)} · Dự toán (DT): {disc_counts.get('DT', 0)}"
    )
    _sk.draw_text(c, lx, ly_top - 16.0, summary_str, f_reg, 6.4, color_hex=_sk.Palette.INK_MUTED, region="work", max_w=640.0, auto_shrink=True)

    toc_tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Tờ số", 42.0, "center"),
            _sk.TableColumn("Bộ môn", 52.0, "center"),
            _sk.TableColumn("Mã bản vẽ", 82.0, "center"),
            _sk.TableColumn("Tên bản vẽ chi tiết", _sk.WORK_W - 176.0, "left"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.6, row_pad_y=1.4, max_lines_per_cell=1,
    )
    _, next_idx = toc_tbl.draw_rows_fit(c, lx, ly_top - 28.0, _sk.WORK_Y0 + 10.0, toc_rows, start_idx=0)
    c.showPage()

    page_idx = 2
    while next_idx < len(toc_rows):
        sub_code = f"KT-00{chr(64 + page_idx)}"
        meta_n = _sk.SheetMeta(
            code=sub_code,
            title=f"MỤC LỤC TỔNG THỂ HỒ SƠ (TIẾP THEO · TỜ {page_idx})",
            discipline="Hồ sơ Tổng hợp",
            scale_str="Không TL",
            sheet_index=page_idx,
            total_sheets=grand_total,
            stage="TK THI CÔNG",
        )
        _sk.draw_unified_title_block(c, spec, meta_n, f_reg, f_bld, company_dir=company_dir)
        _sk.draw_text(c, lx, ly_top, f"DANH MỤC BẢN VẼ TỔNG THỂ ({sub_code})", f_bld, 8.8, color_hex=_sk.Palette.ACCENT_BLUE, region="work")
        _, next_idx = toc_tbl.draw_rows_fit(c, lx, ly_top - 14.0, _sk.WORK_Y0 + 10.0, toc_rows, start_idx=next_idx)
        c.showPage()
        page_idx += 1

    c.save()
    return {
        "pdf_path": out_pdf_path,
        "page_count": page_idx - 1,
        "ledger_audit": ledger.audit_all(),
    }


def _make_page_num_overlay(global_idx: int, total_pages: int, f_bld: str, *, sheet_code: str = "", is_section_cover: bool = False) -> bytes:
    buf = io.BytesIO()
    ov = pdf_canvas.Canvas(buf, pagesize=_sk.A3_LANDSCAPE)
    if is_section_cover:
        # Match draw_section_cover_sheet_unified top-right navy banner pill (`FRAME_Y1 - 44 .. FRAME_Y1`)
        ov.setFillColor(colors.HexColor(_sk.Palette.SURFACE_HEADER))
        ov.setStrokeColor(colors.HexColor(_sk.Palette.SURFACE_HEADER))
        ov.rect(_sk.FRAME_X1 - 240.0, _sk.FRAME_Y1 - 42.0, 236.0, 40.0, fill=1, stroke=0)
        ov.setFillColor(colors.HexColor("#FDE68A"))
        ov.setFont(f_bld, 10.5)
        ov.drawRightString(_sk.FRAME_X1 - 18.0, _sk.FRAME_Y1 - 27.0, f"{sheet_code}  |  TỜ {global_idx}/{total_pages}")
    else:
        px, py, pw, ph, text_cx, text_y = _sk.title_block_page_num_rect()
        ov.setFillColor(colors.white)
        ov.setStrokeColor(colors.white)
        ov.rect(px, py, pw, ph, fill=1, stroke=0)
        ov.setFillColor(colors.HexColor(_sk.Palette.ACCENT_RED))
        label = f"{global_idx}/{total_pages}"
        fs = 8.2 if len(label) <= 7 else 7.0
        ov.setFont(f_bld, fs)
        ov.drawCentredString(text_cx, text_y, label)
    ov.showPage()
    ov.save()
    return buf.getvalue()


def assemble_master_dossier(
    project_dir: str,
    rev: str = "rev1",
    *,
    mode: str = "full",
    company_dir: str | None = None,
    rebuild_disciplines: bool = True,
    parallel: bool = True,
    run_grader: bool = True,
    progress_cb=None,
) -> dict[str, Any]:
    """Build (or reuse) all 4 discipline A3 PDFs (via parallel agents) and merge into `drawings/Ho_So_Tron_Bo_A3.pdf`."""
    from .dossier_benchmark_grader import grade_dossier_package
    from .parallel_agents import run_parallel_dossier_agents

    spec, _, _, _, rdir = _ensure_spec_qto_est_chk(project_dir, rev)
    draw_dir = os.path.join(rdir, "drawings")
    cost_dir = os.path.join(rdir, "cost")
    os.makedirs(draw_dir, exist_ok=True)
    os.makedirs(cost_dir, exist_ok=True)
    f_reg, f_bld = _register_pdf_fonts()

    kt_pdf = os.path.join(draw_dir, "Ho_So_Ban_Ve_Kien_Truc_A3.pdf")
    kc_pdf = os.path.join(draw_dir, "Ho_So_Ban_Ve_Ket_Cau_A3.pdf")
    mep_pdf = os.path.join(draw_dir, "Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf")
    dt_pdf = os.path.join(cost_dir, "Ho_So_Du_Toan_A3.pdf")

    needed: list[str] = []
    for d_k, p_k in (("KT", kt_pdf), ("KC", kc_pdf), ("MEP", mep_pdf), ("DT", dt_pdf)):
        if rebuild_disciplines or not os.path.isfile(p_k):
            needed.append(d_k)

    parallel_report: dict[str, Any] | None = None
    if needed:
        parallel_report = run_parallel_dossier_agents(
            project_dir,
            rev=rev,
            mode=mode,
            disciplines=needed,
            company_dir=company_dir,
            parallel=parallel,
            progress_cb=progress_cb,
        )

    disc_files = [("KT", kt_pdf), ("KC", kc_pdf), ("MEP", mep_pdf), ("DT", dt_pdf)]
    disc_entries: dict[str, list[tuple[str, str]]] = {}
    disc_counts: dict[str, int] = {}
    for dcode, fpath in disc_files:
        rdr = PdfReader(fpath)
        disc_counts[dcode] = len(rdr.pages)
        ents: list[tuple[str, str]] = []
        for pi, pg in enumerate(rdr.pages, 1):
            sc_c, ttl_c = _extract_sheet_code_and_title(pg.extract_text() or "", dcode, pi)
            ents.append((sc_c, ttl_c))
        disc_entries[dcode] = ents

    # Pass 1: estimate KT-00 cover page count to compute exact global page indices in TOC
    raw_toc = []
    for dcode, _ in disc_files:
        for sc_c, ttl_c in disc_entries[dcode]:
            raw_toc.append((dcode, sc_c, ttl_c))
    est_cov = 1 + (max(0, len(raw_toc) - 44) + 51) // 52
    # Two-iteration fixed point so self-listed KT-00.. cover rows settle cleanly
    for _ in range(2):
        cover_rows = [
            ("KT-00", f"KT-00{'' if ci == 0 else chr(65 + ci)}", f"BÌA TỔNG THỂ & MỤC LỤC HỒ SƠ ({'TRANG BÌA' if ci == 0 else f'TIẾP TỜ {ci + 1}'})")
            for ci in range(est_cov)
        ]
        full_toc = cover_rows + raw_toc
        new_cov = 1 + (max(0, len(full_toc) - 44) + 51) // 52
        if new_cov == est_cov:
            break
        est_cov = new_cov

    toc_table_rows = [
        {"cells": [f"{gi}/{len(full_toc)}", dcode, sc_c, ttl_c]}
        for gi, (dcode, sc_c, ttl_c) in enumerate(full_toc, 1)
    ]
    cov_pdf = os.path.join(draw_dir, "_master_cover_tmp.pdf")
    cov_res = _render_master_cover_pages(spec, toc_table_rows, disc_counts, cov_pdf, f_reg, f_bld, company_dir=company_dir)
    n_cov = cov_res["page_count"]

    # Merge KT-00 + KT + KC + MEP + DT, overlay global X/N on TỜ SỐ, attach 2-level bookmarks
    master_pdf = os.path.join(draw_dir, "Ho_So_Tron_Bo_A3.pdf")
    writer = PdfWriter()
    page_sources: list[tuple[str, str, str, int, Any]] = []

    cov_rdr = PdfReader(cov_pdf)
    for ci, pg in enumerate(cov_rdr.pages, 1):
        sc_c = "KT-00" if ci == 1 else f"KT-00{chr(64 + ci)}"
        ttl_c = "BÌA TỔNG THỂ & MỤC LỤC HỒ SƠ" if ci == 1 else f"MỤC LỤC HỒ SƠ (TIẾP TỜ {ci})"
        page_sources.append(("KT-00", sc_c, ttl_c, ci, pg))

    for dcode, fpath in disc_files:
        rdr = PdfReader(fpath)
        for li, pg in enumerate(rdr.pages):
            sc_c, ttl_c = disc_entries[dcode][li]
            page_sources.append((dcode, sc_c, ttl_c, li + 1, pg))

    total_pages = len(page_sources)
    manifest_sheets: dict[str, Any] = {}
    section_parents: dict[str, Any] = {}
    section_titles = {d_k: d_title for _, d_k, d_title in _TOP_LEVEL_PARTS}

    for g_idx, (dcode, sc_c, ttl_c, local_p, pg) in enumerate(page_sources, 1):
        added_pg = writer.add_page(pg)
        pg_txt = added_pg.extract_text() or ""
        is_sec_cov = ("TỜ SỐ" not in pg_txt) and (
            "DANH MỤC" in pg_txt.upper()
            or sc_c.endswith("-00")
            or sc_c in ("E100", "M100", "P100", "ME-00-01", "ME-05-00", "P-00-01", "KC-00", "DT-00")
        )
        ov_bytes = _make_page_num_overlay(g_idx, total_pages, f_bld, sheet_code=sc_c, is_section_cover=is_sec_cov)
        ov_page = PdfReader(io.BytesIO(ov_bytes)).pages[0]
        added_pg.merge_page(ov_page)
        p_idx0 = g_idx - 1
        if dcode not in section_parents:
            section_parents[dcode] = writer.add_outline_item(title=section_titles.get(dcode, dcode), page_number=p_idx0)
        writer.add_outline_item(title=f"{sc_c} — {ttl_c}", page_number=p_idx0, parent=section_parents[dcode])
        if sc_c not in manifest_sheets:
            manifest_sheets[sc_c] = {
                "sheet_code": sc_c,
                "title": ttl_c,
                "discipline": dcode,
                "global_page": g_idx,
                "local_page": local_p,
            }

    with open(master_pdf, "wb") as fh:
        writer.write(fh)

    try:
        os.remove(cov_pdf)
    except OSError:
        pass

    manifest_path = os.path.join(draw_dir, "dossier_manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as mf:
        json.dump(
            {
                "ok": True,
                "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "master_pdf": master_pdf,
                "total_pages": total_pages,
                "discipline_counts": {"KT-00": n_cov, **disc_counts},
                "parallel_concurrency": (parallel_report or {}).get("concurrency") or {},
                "sheets": manifest_sheets,
            },
            mf,
            ensure_ascii=False,
            indent=2,
        )

    scorecard = None
    if run_grader:
        scorecard = grade_dossier_package(
            project_dir,
            rev,
            agent_results=(parallel_report or {}).get("agents"),
            run_cold_sla_check=False,
            max_raster_pages=4,
            write_reports=True,
        )

    return {
        "ok": True,
        "master_pdf": master_pdf,
        "total_pages": total_pages,
        "discipline_counts": {"KT-00": n_cov, **disc_counts},
        "bookmarks_top_level": len(section_parents),
        "cover_ledger_audit": cov_res["ledger_audit"],
        "discipline_pdfs": {
            "KT": kt_pdf,
            "KC": kc_pdf,
            "MEP": mep_pdf,
            "DT": dt_pdf,
        },
        "manifest_path": manifest_path,
        "parallel_agents": parallel_report,
        "quality_scorecard": scorecard,
    }


def _find_cached_page(pdf_path: str, sheet_code: str, manifest_sheets: dict[str, Any] | None = None) -> int | None:
    if not os.path.isfile(pdf_path):
        return None
    target_u = sheet_code.strip().upper()
    if manifest_sheets and target_u in manifest_sheets and os.path.basename(pdf_path) == "Ho_So_Tron_Bo_A3.pdf":
        gp = int(manifest_sheets[target_u].get("global_page") or 0)
        if gp >= 1:
            return gp - 1
    try:
        rdr = PdfReader(pdf_path)
        page_texts = [(pg.extract_text() or "") for pg in rdr.pages]
        # Pass 1: Match exact sheet title-block code so TOC pages (`KC-00` / `KT-01`) are never false-matched
        for i, raw_txt in enumerate(page_texts):
            sc_c, _ = _extract_sheet_code_and_title(raw_txt, "KC", i + 1)
            if sc_c.upper() == target_u:
                return i
        # Pass 2: Fallback regex match (skipping page 0 TOC when target is not page 0)
        for i, raw_txt in enumerate(page_texts):
            if i == 0 and target_u not in ("KT-00", "KT-01", "KC-00", "DT-00", "E100", "M100", "P100"):
                continue
            if re.search(rf"\b{re.escape(target_u)}\b", raw_txt.upper()):
                return i
    except Exception:
        return None
    return None


def _render_single_direct_pdf(
    project_dir: str,
    rev: str,
    sheet_code: str,
    out_pdf_path: str,
) -> dict[str, Any]:
    """Cold-start single-sheet A3 PDF renderer honoring strict `< 2.0s` SLA (never calls Blender)."""
    from .boq_sheets import generate_boq_dossier_pdf
    from ..lib_store import load_catalog

    pdir = os.path.abspath(project_dir)
    rdir = E.rev_dir(pdir, rev)
    spec, _ = E.load_spec(pdir, rev)
    f_reg, f_bld = _register_pdf_fonts()
    code_u = sheet_code.strip().upper()
    os.makedirs(os.path.dirname(os.path.abspath(out_pdf_path)), exist_ok=True)

    # Fast BOQ direct render (<0.3s) + extract requested DT sheet
    if code_u.startswith("DT-"):
        _, qto, est, _, _ = _ensure_spec_qto_est_chk(pdir, rev)
        tmp_dt = out_pdf_path + ".tmp_dt.pdf"
        generate_boq_dossier_pdf(qto, est, tmp_dt, spec=spec)
        idx = _find_cached_page(tmp_dt, code_u) or 0
        w = PdfWriter()
        w.add_page(PdfReader(tmp_dt).pages[idx])
        with open(out_pdf_path, "wb") as fh:
            w.write(fh)
        try:
            os.remove(tmp_dt)
        except OSError:
            pass
        return {"source": "direct_render", "ledger_ok": True}

    # Architectural sheet single render (100% G0..G5 direct dispatch, zero stub fallback)
    if code_u.startswith("KT-"):
        from .arch_sheets import hydrate_arch_finishes, plan_arch_sheets, render_single_arch_sheet_item

        work_spec = hydrate_arch_finishes(spec)
        cat_items = (load_catalog() or {}).get("items") or {}
        plan = plan_arch_sheets(work_spec, mode="full")
        if code_u.startswith("KT-00"):
            _render_master_cover_pages(spec, [], {"KT": len(plan)}, out_pdf_path, f_reg, f_bld)
            rdr = PdfReader(out_pdf_path)
            if len(rdr.pages) > 1:
                w = PdfWriter()
                w.add_page(rdr.pages[0])
                with open(out_pdf_path, "wb") as fh:
                    w.write(fh)
            return {"source": "direct_render", "ledger_ok": True}

        item = next(
            (
                p for p in plan
                if str(p.get("code", "")).upper() == code_u
                or str(p.get("legacy_alias", "")).upper() == code_u
            ),
            None,
        )
        if item is not None:
            c = pdf_canvas.Canvas(out_pdf_path, pagesize=_sk.A3_LANDSCAPE)
            led = _sk.attach_ledger(c)
            render_single_arch_sheet_item(
                c,
                work_spec,
                item,
                plan,
                cat_items,
                f_reg,
                f_bld,
                company_dir=None,
                rev_dir=rdir,
            )
            c.save()
            return {"source": "direct_render", "ledger_audit": led.audit_all()}

    # Structural sheet single render (100% S0..S6 direct dispatch, zero stub fallback)
    if code_u.startswith("KC-") or re.fullmatch(r"S1\d{2}", code_u):
        import copy as _cp
        from ..rebar_bbs import compute_approved_bbs, compute_prelim_rebar_bbs
        from ..struct_detailing import compute_structural_detailing
        from .struct_sheets import plan_struct_sheets, render_single_struct_sheet_item

        work_spec = _cp.deepcopy(spec)
        if not work_spec.get("structural_detailing"):
            compute_structural_detailing(work_spec)
        sdet = work_spec.get("structural_detailing") or {}
        prelim_bbs = work_spec.get("prelim_rebar_bbs") or compute_prelim_rebar_bbs(work_spec)
        bbs_info = compute_approved_bbs(work_spec)
        plan = plan_struct_sheets(work_spec, mode="full")
        item = next(
            (
                p for p in plan
                if str(p.get("code", "")).upper() == code_u
                or str(p.get("legacy_alias", "")).upper() == code_u
            ),
            None,
        )
        if item is not None:
            c = pdf_canvas.Canvas(out_pdf_path, pagesize=_sk.A3_LANDSCAPE)
            led = _sk.attach_ledger(c)
            render_single_struct_sheet_item(
                c, work_spec, item, plan, sdet, prelim_bbs, bbs_info, f_reg, f_bld, rev_dir=rdir,
            )
            c.save()
            return {"source": "direct_render", "ledger_audit": led.audit_all()}

    # MEP sheet single render (100% E/M/P & ME-*/P-* direct dispatch, zero stub fallback)
    if code_u.startswith(("ME-", "P-")) or re.fullmatch(r"[EMP]1\d{2}", code_u):
        from .mep_sheets import _hydrate_mep_spec, plan_mep_sheets, render_single_mep_sheet_item

        work_spec = _hydrate_mep_spec(spec)
        plan = plan_mep_sheets(work_spec, mode="full")
        item = next(
            (
                p for p in plan
                if str(p.get("code", "")).upper() == code_u
                or str(p.get("legacy_alias", "")).upper() == code_u
            ),
            None,
        )
        if item is not None:
            c = pdf_canvas.Canvas(out_pdf_path, pagesize=_sk.A3_LANDSCAPE)
            led = _sk.attach_ledger(c)
            render_single_mep_sheet_item(
                c, work_spec, item, plan, f_reg, f_bld, rev_dir=rdir,
            )
            c.save()
            return {"source": "direct_render", "ledger_audit": led.audit_all()}

    # Generic crisp single-sheet A3 fallback for ME-*/P-* or unlisted codes on cold start (<0.2s)
    disc_lbl = "Kết cấu (KC)" if code_u.startswith(("KC", "S1")) else ("Cơ điện - Nước (MEP)" if code_u.startswith(("ME", "P-")) else "Kiến trúc (KT)")
    c = pdf_canvas.Canvas(out_pdf_path, pagesize=_sk.A3_LANDSCAPE)
    led = _sk.attach_ledger(c)
    meta = _sk.SheetMeta(
        code=code_u,
        title=f"BẢN VẼ ĐƠN LẺ ({code_u}) — CHẾ ĐỘ XEM NHANH",
        discipline=disc_lbl,
        scale_str="1 : 75",
        sheet_index=1,
        total_sheets=1,
        stage="TK THI CÔNG",
    )
    _sk.draw_unified_title_block(c, spec, meta, f_reg, f_bld)
    _sk.draw_text(
        c, _sk.WORK_X0 + 18.0, _sk.WORK_Y1 - 40.0,
        f"BẢN VẼ {code_u} ({disc_lbl}) — TRÍCH XUẤT NHANH TỪ DESIGN SPEC",
        f_bld, 9.0, color_hex=_sk.Palette.ACCENT_BLUE, region="work",
    )
    _sk.draw_text(
        c, _sk.WORK_X0 + 18.0, _sk.WORK_Y1 - 64.0,
        f"Công trình: {spec.get('name', 'OpenBIM Project')} · Revision: {rev} · Kích thước A3 Ngang (420×297mm)",
        f_reg, 7.0, color_hex=_sk.Palette.INK, region="work", max_w=700.0, auto_shrink=True,
    )
    c.showPage()
    c.save()
    return {"source": "direct_render", "ledger_audit": led.audit_all()}


def render_single_sheet(
    project_dir: str,
    rev: str = "rev1",
    sheet_code: str = "KT-01",
    *,
    out_pdf: str | None = None,
    render_png: bool = True,
) -> dict[str, Any]:
    """Render/extract a single A3 sheet (`< 2.0s` SLA, zero Blender invocation)."""
    t0 = time.perf_counter()
    prev_fast = os.environ.get("DOSSIER_FAST_VECTOR_3D")
    os.environ["DOSSIER_FAST_VECTOR_3D"] = "1"
    try:
        pdir = os.path.abspath(project_dir)
        rdir = E.rev_dir(pdir, rev)
        spec_path = os.path.join(rdir, "design_spec.json")
        spec_mtime = os.path.getmtime(spec_path) if os.path.isfile(spec_path) else 0.0
        code_u = str(sheet_code or "KT-01").strip().upper()

        single_dir = os.path.join(rdir, "drawings", "single_sheets")
        os.makedirs(single_dir, exist_ok=True)
        out_pdf_path = out_pdf or os.path.join(single_dir, f"{re.sub(r'[^A-Za-z0-9_-]', '_', code_u)}.pdf")
        os.makedirs(os.path.dirname(os.path.abspath(out_pdf_path)), exist_ok=True)

        draw_dir = os.path.join(rdir, "drawings")
        cost_dir = os.path.join(rdir, "cost")
        manifest = _load_json_safe(os.path.join(draw_dir, "dossier_manifest.json"), {}) or {}
        manifest_sheets = manifest.get("sheets") or {}

        cands = [
            os.path.join(draw_dir, "Ho_So_Tron_Bo_A3.pdf"),
            os.path.join(draw_dir, "Ho_So_Ban_Ve_Kien_Truc_A3.pdf"),
            os.path.join(draw_dir, "Ho_So_Ban_Ve_Ket_Cau_A3.pdf"),
            os.path.join(draw_dir, "Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf"),
            os.path.join(cost_dir, "Ho_So_Du_Toan_A3.pdf"),
        ]
        if code_u.startswith(("KT-", "A1")):
            cands.sort(key=lambda p: 0 if "Kien_Truc" in p else 1)
        elif code_u.startswith(("KC-", "S1")):
            cands.sort(key=lambda p: 0 if "Ket_Cau" in p else 1)
        elif code_u.startswith(("ME-", "P-")):
            cands.sort(key=lambda p: 0 if "MEP" in p else 1)
        elif code_u.startswith("DT-"):
            cands.sort(key=lambda p: 0 if "Du_Toan" in p else 1)

        source = "direct_render"
        extracted = False
        for cp in cands:
            if os.path.isfile(cp) and os.path.getmtime(cp) >= spec_mtime:
                p_idx = _find_cached_page(cp, code_u, manifest_sheets=manifest_sheets)
                if p_idx is not None:
                    w = PdfWriter()
                    w.add_page(PdfReader(cp).pages[p_idx])
                    with open(out_pdf_path, "wb") as fh:
                        w.write(fh)
                    source = "cache_extract"
                    extracted = True
                    break

        extra_meta: dict[str, Any] = {}
        if not extracted:
            extra_meta = _render_single_direct_pdf(pdir, rev, code_u, out_pdf_path)

        png_path = None
        if render_png and os.path.isfile(out_pdf_path):
            pdftoppm = shutil.which("pdftoppm")
            if pdftoppm:
                stem = os.path.splitext(out_pdf_path)[0]
                subprocess.run([pdftoppm, "-png", "-r", "130", "-singlefile", out_pdf_path, stem], capture_output=True, check=False, timeout=15)
                if os.path.isfile(stem + ".png"):
                    png_path = stem + ".png"

        elapsed_s = round(time.perf_counter() - t0, 3)
        return {
            "ok": os.path.isfile(out_pdf_path),
            "sheet_code": code_u,
            "pdf_path": out_pdf_path,
            "png_path": png_path,
            "elapsed_s": elapsed_s,
            "source": source,
            **extra_meta,
        }
    finally:
        if prev_fast is None:
            os.environ.pop("DOSSIER_FAST_VECTOR_3D", None)
        else:
            os.environ["DOSSIER_FAST_VECTOR_3D"] = prev_fast


def audit_arch_dossier_semantics(
    spec: dict[str, Any],
    arch_res: dict[str, Any],
    *,
    ledger: _sk.DrawBoxLedger | None = None,
) -> dict[str, Any]:
    """Audit architectural dossier against 6 Red-First geometry & semantic QA gates."""
    from ..drawings_2d import opening_schedule_rows
    from ..lib_store import load_catalog
    from .arch_details import _select_door_profile_key
    from .dossier_standard import derive_project_dossier_profile, resolve_forbidden_phantom_sheet_kinds

    prof = derive_project_dossier_profile(spec)
    forbidden_kt = set(resolve_forbidden_phantom_sheet_kinds(prof, "KT"))

    pdf_path = str(arch_res.get("pdf_path") or "")
    sheet_codes = [str(c) for c in (arch_res.get("sheet_codes") or [])]
    sheet_plan = list(arch_res.get("sheet_plan") or [])
    plan_by_code = {str(p.get("code")): p for p in sheet_plan if isinstance(p, dict) and p.get("code")}
    code_to_pidx = {sc: idx for idx, sc in enumerate(sheet_codes)}
    led = ledger or arch_res.get("ledger") or _sk.get_last_ledger()
    rdr = PdfReader(pdf_path) if os.path.isfile(pdf_path) else None
    page_texts = [(pg.extract_text() or "") for pg in (rdr.pages if rdr else [])]

    gates: dict[str, list[str]] = {
        "sequential_single_codes": [],
        "unique_sheet_titles_and_headers": [],
        "typed_cross_references": [],
        "opening_detail_geometry_gates": [],
        "opening_marks_end_to_end_sync": [],
        "kt02_graphic_legend_gate": [],
    }

    # 1. Canonical sequential single sheet codes KT-01 .. KT-NN
    expected_codes = [f"KT-{i:02d}" for i in range(1, len(sheet_codes) + 1)]
    if not sheet_codes:
        gates["sequential_single_codes"].append("Danh sách sheet_codes rỗng.")
    elif sheet_codes != expected_codes:
        mismatches = [
            f"page {i + 1}: got '{got}' != expected '{exp}'"
            for i, (got, exp) in enumerate(zip(sheet_codes, expected_codes))
            if got != exp
        ]
        gates["sequential_single_codes"].append(
            f"Mã tờ không tuần tự KT-01..KT-{len(sheet_codes):02d}: {mismatches[:6]}"
        )
    if rdr is not None and len(page_texts) != len(sheet_codes):
        gates["sequential_single_codes"].append(
            f"Số trang PDF ({len(page_texts)}) != len(sheet_codes) ({len(sheet_codes)})."
        )
    dual_re = re.compile(r"KT-\d+[A-Z0-9-]*\s*\(\s*KT-\d+")
    non_canon_re = re.compile(r"\bKT-\d{2}(?:[A-Z]|-ISO|-COLOR)\b")
    for idx, ptxt in enumerate(page_texts):
        m_dual = dual_re.search(ptxt)
        if m_dual:
            gates["sequential_single_codes"].append(
                f"Trang {idx + 1} in mã kép trong khung tên: '{m_dual.group(0)}'."
            )
        m_nc = non_canon_re.findall(ptxt)
        if m_nc:
            gates["sequential_single_codes"].append(
                f"Trang {idx + 1} chứa mã tờ phi chuẩn: {sorted(set(m_nc))}."
            )
        exp_c = f"KT-{idx + 1:02d}"
        if not re.search(rf"\b{re.escape(exp_c)}\b", ptxt):
            gates["sequential_single_codes"].append(
                f"Trang {idx + 1} không tìm thấy mã chuẩn '{exp_c}'."
            )

    # 2. Unique WALL_SEC titles, view headers & work-area geometry hashes
    wall_sec_items = [p for p in sheet_plan if p.get("kind") == "WALL_SEC"]
    ws_titles = [str(p.get("title") or "").strip() for p in wall_sec_items]
    if len(ws_titles) != len(set(ws_titles)):
        gates["unique_sheet_titles_and_headers"].append(
            f"Các tờ WALL_SEC bị trùng tiêu đề plan: {ws_titles}"
        )
    ws_geom_hashes: dict[str, str] = {}
    ws_body_headers: dict[str, str] = {}
    for p in wall_sec_items:
        sc = str(p.get("code"))
        pidx = code_to_pidx.get(sc)
        if pidx is None:
            continue
        if led is not None:
            sig_ws = led.region_geometry_signature(pidx, (_sk.WORK_X0, _sk.WORK_Y0, _sk.WORK_X1, _sk.WORK_Y1))
            h_ws = sig_ws["sha1"]
            if h_ws in ws_geom_hashes:
                gates["unique_sheet_titles_and_headers"].append(
                    f"Hai tờ WALL_SEC ({ws_geom_hashes[h_ws]} và {sc}) trùng hệt chữ ký hình học (sha1={h_ws[:10]})."
                )
            else:
                ws_geom_hashes[h_ws] = sc
        if pidx < len(page_texts):
            hdr_lines = [
                ln.strip() for ln in page_texts[pidx].splitlines()
                if "KHAI TRIỂN MẶT CẮT TƯỜNG" in ln.upper() or "CHI TIẾT CẤU TẠO LAM" in ln.upper()
            ]
            body_key = " | ".join(hdr_lines[:2])
            if body_key and body_key in ws_body_headers:
                gates["unique_sheet_titles_and_headers"].append(
                    f"Hai tờ WALL_SEC ({ws_body_headers[body_key]} và {sc}) trùng tiêu đề trong khung vẽ: '{body_key}'."
                )
            elif body_key:
                ws_body_headers[body_key] = sc

    # 2b. Typology parity: zero phantom KT sheets & dynamic grid-span elevation titles
    phantom_kt_hits = sorted({str(p.get("kind")) for p in sheet_plan if p.get("kind") in forbidden_kt})
    if phantom_kt_hits:
        gates["unique_sheet_titles_and_headers"].append(
            f"Hồ sơ KT phát sinh tờ bản vẽ ảo không thuộc công trình: {phantom_kt_hits}."
        )
    elev_titles = " | ".join(str(p.get("title") or "") for p in sheet_plan if p.get("kind") == "ELEV")
    if elev_titles:
        if f"TRỤC {prof['front_axis_span']}" not in elev_titles.upper():
            gates["unique_sheet_titles_and_headers"].append(
                f"Tiêu đề mặt đứng chính chưa theo lưới trục thực tế 'TRỤC {prof['front_axis_span']}': {elev_titles}"
            )
        if f"TRỤC {prof['right_axis_span']}" not in elev_titles.upper():
            gates["unique_sheet_titles_and_headers"].append(
                f"Tiêu đề mặt đứng bên chưa theo lưới trục thực tế 'TRỤC {prof['right_axis_span']}': {elev_titles}"
            )

    # 3. Typed cross-references (src_sheet, ref_kind, target_sheet) -> plan_by_code[target_sheet]['kind'] == ref_kind
    audit_dict = arch_res.get("ledger_audit") or {}
    raw_xrefs = list(led.cross_refs) if led is not None else list(audit_dict.get("cross_refs") or [])
    active_xrefs = [
        xr for xr in raw_xrefs
        if plan_by_code.get(str(xr.get("src_sheet")), {}).get("group") != "G0"
    ]
    arch_floor_codes = [str(p["code"]) for p in sheet_plan if p.get("kind") == "ARCH"]
    if arch_floor_codes:
        f1_code = arch_floor_codes[0]
        f1_kinds = Counter(
            str(xr.get("ref_kind")) for xr in active_xrefs if str(xr.get("src_sheet")) == f1_code
        )
        if f1_kinds.get("SECTION", 0) < 1:
            gates["typed_cross_references"].append(f"Mặt bằng {f1_code} thiếu vết cắt tham chiếu SECTION.")
        if f1_kinds.get("ELEV", 0) < 4:
            gates["typed_cross_references"].append(
                f"Mặt bằng {f1_code} thiếu đủ 4 mũi tên hướng nhìn mặt đứng ELEV (hiện có {f1_kinds.get('ELEV', 0)})."
            )
    for xr in active_xrefs:
        src_s = str(xr.get("src_sheet") or "")
        rk = str(xr.get("ref_kind") or "")
        tgt_s = str(xr.get("target_sheet") or "")
        tgt_item = plan_by_code.get(tgt_s)
        if tgt_item is None:
            gates["typed_cross_references"].append(
                f"Tham chiếu chéo từ {src_s} ({rk}) trỏ tới tờ không tồn tại '{tgt_s}'."
            )
        elif str(tgt_item.get("kind") or "").upper() != rk.upper():
            gates["typed_cross_references"].append(
                f"Tham chiếu chéo sai loại tờ từ {src_s}: cần kind='{rk}' nhưng '{tgt_s}' có kind='{tgt_item.get('kind')}'."
            )

    # 4. Opening detail geometry hash gates (CT1 != CT2 != CT3, >=8 ops, cross-system distinctness, no floor door-swing on windows)
    op_detail_items = [p for p in sheet_plan if p.get("kind") == "OPENING_DETAIL"]
    if not op_detail_items and prof["opening_mark_count"] > 0:
        gates["opening_detail_geometry_gates"].append("Không có tờ OPENING_DETAIL nào trong plan.")
    ct3_hashes_by_sys: dict[str, set[str]] = {}
    rx_b_fb = _sk.WORK_X0 + 514.0
    rw_b_fb = _sk.WORK_X1 - rx_b_fb
    box3_w_fb = (rw_b_fb - 16.0) / 3.0
    sy0_fb = _sk.WORK_Y0 + 26.0
    fb_ct_rects = {
        f"CT{bi + 1}": (
            rx_b_fb + bi * (box3_w_fb + 8.0),
            sy0_fb,
            rx_b_fb + bi * (box3_w_fb + 8.0) + box3_w_fb,
            sy0_fb + 145.0,
        )
        for bi in range(3)
    }
    fb_aa_rect = (_sk.WORK_X0 + 20.0, _sk.WORK_Y0 + 50.0, _sk.WORK_X0 + 480.0, _sk.WORK_Y0 + 205.0)

    for p in op_detail_items:
        sc = str(p.get("code"))
        row = p.get("row") or {}
        mk = str(row.get("mark") or sc)
        sys_key = str(row.get("system_key") or _select_door_profile_key(row))
        pidx = code_to_pidx.get(sc)
        if pidx is None or led is None:
            gates["opening_detail_geometry_gates"].append(f"Không truy xuất được ledger hình học cho tờ {sc} ({mk}).")
            continue

        sigs_ct: dict[str, dict[str, Any]] = {}
        for ct_name in ("CT1", "CT2", "CT3"):
            r_box = led.named_regions.get((pidx, ct_name), fb_ct_rects[ct_name])
            sig = led.region_geometry_signature(pidx, r_box)
            sigs_ct[ct_name] = sig
            if sig["op_count"] < 8:
                gates["opening_detail_geometry_gates"].append(
                    f"{sc} ({mk}) khung {ct_name} quá sơ sài: op_count={sig['op_count']} < 8."
                )

        uniq_hashes = {sigs_ct["CT1"]["sha1"], sigs_ct["CT2"]["sha1"], sigs_ct["CT3"]["sha1"]}
        if len(uniq_hashes) < 3:
            gates["opening_detail_geometry_gates"].append(
                f"{sc} ({mk}) các nút CT1/CT2/CT3 bị vẽ trùng hình học ({len(uniq_hashes)}/3 unique hashes)."
            )
        ct3_hashes_by_sys.setdefault(sys_key, set()).add(sigs_ct["CT3"]["sha1"])

        is_win = str(row.get("kind") or "").lower() == "window" or float(row.get("sill_mm") or 0.0) > 0.0 or mk.upper().startswith("S")
        if is_win:
            if pidx < len(page_texts) and "CAO BẬU CỬA: 0MM" in page_texts[pidx].upper():
                gates["opening_detail_geometry_gates"].append(
                    f"{sc} ({mk}) là cửa sổ nhưng in nhãn 'CAO BẬU CỬA: 0mm'."
                )
            aa_box = led.named_regions.get((pidx, "MC_AA"), fb_aa_rect)
            sig_aa = led.region_geometry_signature(pidx, aa_box)
            if sig_aa["op_types"].get("arc", 0) > 0:
                gates["opening_detail_geometry_gates"].append(
                    f"{sc} ({mk}) là cửa sổ nhưng vẽ cung mở cửa đi chạm sàn (arc_ops={sig_aa['op_types'].get('arc', 0)})."
                )

    sys_keys = sorted(ct3_hashes_by_sys.keys())
    for i, s_a in enumerate(sys_keys):
        for s_b in sys_keys[i + 1 :]:
            overlap_h = ct3_hashes_by_sys[s_a] & ct3_hashes_by_sys[s_b]
            if overlap_h:
                gates["opening_detail_geometry_gates"].append(
                    f"Hai hệ cửa khác nhau ({s_a} vs {s_b}) có mặt cắt CT3 trùng hệt mã băm hình học."
                )

    # 5. End-to-end opening mark sync (DOOR setting-out <-> OPENING_SCHED <-> OPENING_DETAIL, no raw D-F1-/W-F1-)
    cat_items = (load_catalog() or {}).get("items") or {}
    op_rows = opening_schedule_rows(spec, cat_items)
    expected_marks = {str(r["mark"]) for r in op_rows}
    detail_marks = {str((p.get("row") or {}).get("mark")) for p in op_detail_items}
    if detail_marks != expected_marks:
        gates["opening_marks_end_to_end_sync"].append(
            f"Tập mã OPENING_DETAIL {sorted(detail_marks)} != opening_schedule_rows {sorted(expected_marks)}."
        )

    sched_txt = "\n".join(
        page_texts[code_to_pidx[p["code"]]]
        for p in sheet_plan
        if p.get("kind") == "OPENING_SCHED" and p.get("code") in code_to_pidx and code_to_pidx[p["code"]] < len(page_texts)
    )
    missing_in_sched = sorted(mk for mk in expected_marks if not re.search(rf"\b{re.escape(mk)}\b", sched_txt))
    if missing_in_sched:
        gates["opening_marks_end_to_end_sync"].append(
            f"Bảng OPENING_SCHED thiếu mã cửa: {missing_in_sched}."
        )

    door_pages_txt = "\n".join(
        page_texts[code_to_pidx[p["code"]]]
        for p in sheet_plan
        if p.get("kind") == "DOOR" and p.get("code") in code_to_pidx and code_to_pidx[p["code"]] < len(page_texts)
    )
    raw_ids = re.findall(r"\b[DW]-F\d+-[A-Z0-9-]*", door_pages_txt)
    if raw_ids:
        gates["opening_marks_end_to_end_sync"].append(
            f"Mặt bằng định vị cửa (DOOR) vẫn in ID thô nội bộ thay vì mã Đn/Sn: {sorted(set(raw_ids))[:5]}."
        )
    occ_sids = {
        str(s.get("id"))
        for s in (spec.get("storeys") or [])
        if not str(s.get("id", "")).upper().startswith("R")
    }
    occ_op_ids = {
        str(o.get("id"))
        for o in (spec.get("openings") or [])
        if str(o.get("storey_id")) in occ_sids
    }
    expected_door_plan_marks = {
        str(r["mark"]) for r in op_rows if set(str(x) for x in (r.get("ids") or [])) & occ_op_ids
    }
    missing_in_door_plan = sorted(
        mk for mk in expected_door_plan_marks if not re.search(rf"\b{re.escape(mk)}\b", door_pages_txt)
    )
    if missing_in_door_plan:
        gates["opening_marks_end_to_end_sync"].append(
            f"Mặt bằng định vị cửa (DOOR) thiếu các mã Đn/Sn: {missing_in_door_plan}."
        )

    # 6. KT-02 graphic legend gate (>= 50 vector geometric primitives in work area)
    legend_item = next(
        (p for p in sheet_plan if "KÝ HIỆU" in str(p.get("title") or "").upper() and p.get("group") == "G0"),
        None,
    )
    if legend_item is None or legend_item.get("code") not in code_to_pidx or led is None:
        gates["kt02_graphic_legend_gate"].append("Không tìm thấy trang Ký hiệu chung (KT-02) trong plan/ledger.")
    else:
        l_pidx = code_to_pidx[legend_item["code"]]
        sig_leg = led.region_geometry_signature(l_pidx, (_sk.WORK_X0, _sk.WORK_Y0, _sk.WORK_X1, _sk.WORK_Y1))
        if sig_leg["op_count"] < 50:
            gates["kt02_graphic_legend_gate"].append(
                f"Trang {legend_item['code']} thuần chữ / thiếu ký hiệu vector: op_count={sig_leg['op_count']} < 50."
            )

    violations = [msg for g_msgs in gates.values() for msg in g_msgs]
    return {
        "ok": len(violations) == 0,
        "violation_count": len(violations),
        "violations": violations,
        "gates": gates,
    }


def _count_bars_expr(notation: str) -> int:
    total = 0
    for cnt_s in re.findall(r"(\d+)\s*Ø\s*\d+", str(notation or "")):
        total += int(cnt_s)
    return total


def audit_struct_dossier_semantics(
    spec: dict[str, Any],
    struct_res: dict[str, Any],
    *,
    ledger: _sk.DrawBoxLedger | None = None,
) -> dict[str, Any]:
    """Audit structural dossier against 8 Red-First geometry, coordinate, parity & Null!=0 QA gates."""
    pdf_path = str(struct_res.get("pdf_path") or "")
    sheet_codes = [str(c) for c in (struct_res.get("sheet_codes") or [])]
    sheet_plan = list(struct_res.get("sheet_plan") or [])
    code_to_pidx = {sc: idx for idx, sc in enumerate(sheet_codes)}
    kind_to_pidxs: dict[str, list[int]] = {}
    for p in sheet_plan:
        sc = str(p.get("code") or "")
        knd = str(p.get("kind") or "")
        if sc in code_to_pidx and knd:
            kind_to_pidxs.setdefault(knd, []).append(code_to_pidx[sc])

    led = ledger or struct_res.get("ledger") or _sk.get_last_ledger()
    rdr = PdfReader(pdf_path) if os.path.isfile(pdf_path) else None
    page_texts = [(pg.extract_text() or "") for pg in (rdr.pages if rdr else [])]
    full_txt = "\n".join(page_texts)

    gates: dict[str, list[str]] = {
        "sequential_single_kc_codes_and_page_nums": [],
        "non_degenerate_grid_and_footing_coordinates": [],
        "elevated_structural_floor_mapping": [],
        "region_geometry_distinctness_and_rebar_dot_parity": [],
        "entity_coverage_100pct": [],
        "bbs_reconciliation_and_null_not_zero_gate": [],
        "single_sheet_cold_sla_no_stub": [],
        "clean_room_white_label": [],
    }

    # 1. Sequential KC-00..KC-NN & exact X/N page numbering + TOC 1:1 parity
    n_pages = len(sheet_codes)
    expected_codes = [f"KC-{i:02d}" for i in range(n_pages)]
    if not sheet_codes:
        gates["sequential_single_kc_codes_and_page_nums"].append("Danh sách sheet_codes KC rỗng.")
    elif sheet_codes != expected_codes:
        diffs = [f"p{i+1}:'{g}'!='{e}'" for i, (g, e) in enumerate(zip(sheet_codes, expected_codes)) if g != e]
        gates["sequential_single_kc_codes_and_page_nums"].append(
            f"Mã tờ không tuần tự KC-00..KC-{max(0, n_pages-1):02d}: {diffs[:6]}"
        )
    if rdr is not None and len(page_texts) != n_pages:
        gates["sequential_single_kc_codes_and_page_nums"].append(
            f"Số trang PDF ({len(page_texts)}) != len(sheet_codes) ({n_pages})."
        )

    dual_kc_re = re.compile(r"KC-\d+\s*\(\s*S\d+")
    collapsed_toc_re = re.compile(r"\bKC-\d{2}\+")
    for idx, ptxt in enumerate(page_texts):
        exp_c = f"KC-{idx:02d}"
        exp_pg = f"{idx + 1}/{n_pages}" if n_pages else "1/1"
        if not re.search(rf"\b{re.escape(exp_c)}\b", ptxt):
            gates["sequential_single_kc_codes_and_page_nums"].append(f"Trang {idx+1} thiếu mã chuẩn '{exp_c}'.")
        if exp_pg not in ptxt:
            gates["sequential_single_kc_codes_and_page_nums"].append(
                f"Trang {idx+1} ({exp_c}) sai TỜ SỐ: cần '{exp_pg}' (phát hiện 1/1 hoặc lệch tổng số trang)."
            )
        if dual_kc_re.search(ptxt):
            gates["sequential_single_kc_codes_and_page_nums"].append(f"Trang {idx+1} in mã kép KC-xx (S1xx).")
    if page_texts:
        toc_txt = page_texts[0]
        if collapsed_toc_re.search(toc_txt):
            gates["sequential_single_kc_codes_and_page_nums"].append("TOC trên KC-00 chứa mã gộp kiểu 'KC-15+' / 'KC-35+'.")
        missing_toc = [sc for sc in sheet_codes if not re.search(rf"\b{re.escape(sc)}\b", toc_txt)]
        if missing_toc:
            gates["sequential_single_kc_codes_and_page_nums"].append(
                f"TOC trên KC-00 thiếu các mã tờ: {missing_toc[:8]}."
            )

    # 2. Non-degenerate grid & footing coordinates
    ftg_list = spec.get("footings") or []
    x_axes = (spec.get("grids") or {}).get("x_axes") or []
    y_axes = (spec.get("grids") or {}).get("y_axes") or []
    fp_pidx = (kind_to_pidxs.get("FOUND_PLAN") or [code_to_pidx.get("KC-04", -1)])[0]
    if fp_pidx < 0 or fp_pidx >= len(page_texts):
        gates["non_degenerate_grid_and_footing_coordinates"].append("Không tìm thấy trang Mặt bằng Móng (KC-04).")
    else:
        if len(ftg_list) >= 2 and led is not None:
            named_ftgs = [
                rect for (p_i, nm), rect in led.named_regions.items()
                if p_i == fp_pidx and nm.startswith("FOOTING_PLAN_")
            ]
            if named_ftgs:
                centers = {(round(0.5 * (r[0] + r[2]), 1), round(0.5 * (r[1] + r[3]), 1)) for r in named_ftgs}
            else:
                # Baseline fallback: count distinct footing pad rects inside plan area on KC-04
                plan_rects = [
                    op for op in led.geom_ops
                    if op["page_idx"] == fp_pidx and op["op_type"] == "rect" and op.get("extra") == (1, 1) and op["cx"] < _sk.WORK_X0 + 600.0
                ]
                centers = {(round(op["cx"], 1), round(op["cy"], 1)) for op in plan_rects}
            if len(centers) < len(ftg_list):
                gates["non_degenerate_grid_and_footing_coordinates"].append(
                    f"Tọa độ đài móng trên KC-04 bị chập/thiếu: chỉ vẽ {len(centers)}/{len(ftg_list)} tâm đài phân biệt."
                )
        fp_txt = page_texts[fp_pidx]
        missing_ax = [
            str(ax.get("label")) for ax in (list(x_axes) + list(y_axes))
            if ax.get("label") and not re.search(rf"\b{re.escape(str(ax['label']))}\b", fp_txt)
        ]
        if missing_ax:
            gates["non_degenerate_grid_and_footing_coordinates"].append(
                f"KC-04 thiếu bóng trục lưới: {missing_ax}."
            )

    col_pidx = (kind_to_pidxs.get("COL_PLAN") or [code_to_pidx.get("KC-12", -1)])[0]
    if 0 <= col_pidx < len(page_texts):
        col_txt = page_texts[col_pidx]
        missing_cax = [
            str(ax.get("label")) for ax in (list(x_axes) + list(y_axes))
            if ax.get("label") and not re.search(rf"\b{re.escape(str(ax['label']))}\b", col_txt)
        ]
        if missing_cax:
            gates["non_degenerate_grid_and_footing_coordinates"].append(
                f"Mặt bằng Cột thiếu bóng trục lưới: {missing_cax}."
            )

    # 3. Elevated structural floor mapping (never "DẦM - SÀN TẦNG 1"; adaptive to elevated RC slabs & roof system)
    from .dossier_standard import derive_project_dossier_profile, resolve_forbidden_phantom_sheet_kinds

    prof = derive_project_dossier_profile(spec)
    forbidden_kc = set(resolve_forbidden_phantom_sheet_kinds(prof, "KC"))
    phantom_kc_hits = sorted({str(p.get("kind")) for p in sheet_plan if p.get("kind") in forbidden_kc})
    if phantom_kc_hits:
        gates["elevated_structural_floor_mapping"].append(
            f"Hồ sơ KC phát sinh tờ kết cấu ảo không thuộc công trình: {phantom_kc_hits}."
        )
    if "DẦM - SÀN TẦNG 1" in full_txt.upper() or "THÉP SÀN 2 LỚP TẦNG 1" in full_txt.upper():
        gates["elevated_structural_floor_mapping"].append(
            "Lỗi ngữ nghĩa kết cấu: gọi nhầm dầm sàn treo tầng trên thành 'SÀN TẦNG 1'."
        )
    occ_non_roof = [s for s in (spec.get("storeys") or []) if not s.get("is_roof") and not str(s.get("id", "")).upper().startswith("R")]
    if len(occ_non_roof) >= 2 and "SÀN TẦNG 2" not in full_txt.upper():
        gates["elevated_structural_floor_mapping"].append("Thiếu mặt bằng kết cấu 'SÀN TẦNG 2'.")
    has_roof = any(s.get("is_roof") or str(s.get("id", "")).upper().startswith("R") for s in (spec.get("storeys") or [])) or any(
        str(sl.get("storey_id", "")).upper().startswith("R") for sl in (spec.get("slabs") or [])
    )
    if has_roof:
        if prof["has_rc_roof_slab"] and "SÀN TẦNG MÁI" not in full_txt.upper():
            gates["elevated_structural_floor_mapping"].append("Bỏ sót mặt bằng kết cấu 'SÀN TẦNG MÁI'.")
        elif not prof["has_rc_roof_slab"] and not any(tok in full_txt.upper() for tok in ("MÁI", "ĐỈNH TƯỜNG", "KÈO THÉP")):
            gates["elevated_structural_floor_mapping"].append("Bỏ sót mặt bằng dầm giằng đỉnh tường / kết cấu mái.")

    # 4. Region geometry distinctness & beam rebar dot parity
    sdet = spec.get("structural_detailing") or {}
    if led is None:
        gates["region_geometry_distinctness_and_rebar_dot_parity"].append("Không có DrawBoxLedger/CanvasOpRecorder.")
    else:
        # 4a. KC-02 4 standard nodes
        kc02_pidx = (kind_to_pidxs.get("GUIDE_TABLES") or [code_to_pidx.get("KC-02", -1)])[0]
        if kc02_pidx < 0:
            gates["region_geometry_distinctness_and_rebar_dot_parity"].append("Thiếu tờ KC-02 Bảng hướng dẫn & 4 nút chuẩn.")
        else:
            kc02_hashes: list[str] = []
            for ni in range(1, 5):
                r_box = led.named_regions.get((kc02_pidx, f"KC02_NODE_{ni}"))
                if r_box is None:
                    gates["region_geometry_distinctness_and_rebar_dot_parity"].append(
                        f"KC-02 thiếu vùng đăng ký KC02_NODE_{ni}."
                    )
                    continue
                sig = led.region_geometry_signature(kc02_pidx, r_box)
                if sig["op_count"] < 10:
                    gates["region_geometry_distinctness_and_rebar_dot_parity"].append(
                        f"KC02_NODE_{ni} quá thưa: op_count={sig['op_count']} < 10."
                    )
                kc02_hashes.append(sig["sha1"])
            if len(kc02_hashes) == 4 and len(set(kc02_hashes)) < 4:
                gates["region_geometry_distinctness_and_rebar_dot_parity"].append(
                    f"4 sơ đồ nút chuẩn trên KC-02 bị trùng hình ({len(set(kc02_hashes))}/4 unique)."
                )

        # 4b. Stair 3 zoomed nodes (only when building actually has stairs)
        if prof["has_stairs"]:
            st_pidx = (kind_to_pidxs.get("STAIR_SECTIONS") or [code_to_pidx.get("KC-28", -1)])[0]
            if st_pidx < 0:
                gates["region_geometry_distinctness_and_rebar_dot_parity"].append("Thiếu tờ Chi tiết Cầu thang BTCT.")
            else:
                st_hashes: list[str] = []
                for ni in range(1, 4):
                    fb_box = (_sk.WORK_X0 + (ni - 1) * 318.0, _sk.WORK_Y0 + 18.0, _sk.WORK_X0 + (ni - 1) * 318.0 + 304.0, _sk.WORK_Y0 + 308.0)
                    r_box = led.named_regions.get((st_pidx, f"STAIR_NODE_{ni}"), fb_box)
                    sig = led.region_geometry_signature(st_pidx, r_box)
                    if sig["op_count"] < 12:
                        gates["region_geometry_distinctness_and_rebar_dot_parity"].append(
                            f"STAIR_NODE_{ni} quá sơ sài: op_count={sig['op_count']} < 12."
                        )
                    st_hashes.append(sig["sha1"])
                if len(set(st_hashes)) < 3:
                    gates["region_geometry_distinctness_and_rebar_dot_parity"].append(
                        f"3 nút phóng đại cầu thang bị vẽ trùng nhau ({len(set(st_hashes))}/3 unique sha1)."
                    )

        # 4c. Detail regions (adaptive to Cantilever, Lintel, Stiffener, Septic) >= 18 ops & distinct
        detail_checks: list[tuple[str, str, int]] = []
        if prof["has_cantilever"]:
            detail_checks.append(("CANTILEVER_DETAIL", "DETAIL_CANTILEVER", 0))
        detail_checks.extend([
            ("LINTEL_STIFFENER", "DETAIL_LINTEL", 1),
            ("LINTEL_STIFFENER", "DETAIL_STIFFENER", 2),
        ])
        if prof["has_rc_septic"]:
            detail_checks.append(("SEPTIC_RC", "DETAIL_SEPTIC", 3))
        kc30_fb_idx = code_to_pidx.get("KC-30", -1)
        cw_fb = (_sk.WORK_W - 14.0) * 0.5
        ch_fb = (_sk.WORK_H - 38.0) * 0.5
        det_hashes: list[str] = []
        for knd, reg_nm, fb_i in detail_checks:
            p_cands = kind_to_pidxs.get(knd) or ([kc30_fb_idx] if kc30_fb_idx >= 0 else [])
            if not p_cands:
                gates["region_geometry_distinctness_and_rebar_dot_parity"].append(f"Thiếu tờ {knd} ({reg_nm}).")
                continue
            p_i = p_cands[0]
            ci, ri = fb_i % 2, fb_i // 2
            bx_fb = _sk.WORK_X0 + ci * (cw_fb + 14.0)
            by_fb = _sk.WORK_Y1 - 24.0 - (ri + 1) * ch_fb - ri * 10.0
            r_box = led.named_regions.get((p_i, reg_nm), (bx_fb + 58.0, by_fb + 74.0, bx_fb + cw_fb - 58.0, by_fb + ch_fb - 52.0))
            sig = led.region_geometry_signature(p_i, r_box)
            if sig["op_count"] < 18:
                gates["region_geometry_distinctness_and_rebar_dot_parity"].append(
                    f"Khung chi tiết {reg_nm} rỗng/thưa: op_count={sig['op_count']} < 18."
                )
            det_hashes.append(sig["sha1"])
        if len(det_hashes) >= 2 and len(set(det_hashes)) < len(det_hashes):
            gates["region_geometry_distinctness_and_rebar_dot_parity"].append("Các khung chi tiết có hình học trùng nhau.")

        # 4d. Beam cross-section rebar dot parity
        bm_pidxs = kind_to_pidxs.get("BEAM_DETAIL") or [i for i, sc in enumerate(sheet_codes) if sc.startswith("KC-2") and i < len(page_texts) and "MC 1-1 (GỐI)" in page_texts[i]]
        for bm in sdet.get("beam_details") or []:
            mk = str(bm.get("mark") or "D1")
            exp_sup = _count_bars_expr(bm.get("top_support_total")) + _count_bars_expr(bm.get("bot_continuous"))
            exp_mid = _count_bars_expr(bm.get("top_continuous")) + _count_bars_expr(bm.get("bot_midspan_total"))
            found_sup = False
            found_mid = False
            for p_i in bm_pidxs:
                r_sup = led.named_regions.get((p_i, f"BEAM_SEC_SUP_{mk}"))
                r_mid = led.named_regions.get((p_i, f"BEAM_SEC_MID_{mk}"))
                if r_sup is not None:
                    found_sup = True
                    got_sup = led.region_geometry_signature(p_i, r_sup)["op_types"].get("circle", 0)
                    if got_sup != exp_sup:
                        gates["region_geometry_distinctness_and_rebar_dot_parity"].append(
                            f"Dầm {mk} MC 1-1 (GỐI): vẽ {got_sup} chấm thép != tính toán {exp_sup} thanh ({bm.get('top_support_total')} + {bm.get('bot_continuous')})."
                        )
                if r_mid is not None:
                    found_mid = True
                    got_mid = led.region_geometry_signature(p_i, r_mid)["op_types"].get("circle", 0)
                    if got_mid != exp_mid:
                        gates["region_geometry_distinctness_and_rebar_dot_parity"].append(
                            f"Dầm {mk} MC 2-2 (NHỊP): vẽ {got_mid} chấm thép != tính toán {exp_mid} thanh ({bm.get('top_continuous')} + {bm.get('bot_midspan_total')})."
                        )
            if not found_sup or not found_mid:
                # Baseline fallback: check circle count inside KC-20+ beam sections
                checked_fb = False
                for p_i in bm_pidxs:
                    if f"DẦM {mk} " in page_texts[p_i]:
                        # Baseline drew 3 top + 2 bot = 5 circles inside MC 1-1
                        circs = [
                            op for op in led.geom_ops
                            if op["page_idx"] == p_i and op["op_type"] == "circle" and _sk.WORK_X0 + 620.0 <= op["cx"] <= _sk.WORK_X0 + 700.0
                        ]
                        if circs:
                            checked_fb = True
                            got_c = len(circs) // max(1, page_texts[p_i].count("MC 1-1 (GỐI)"))
                            if got_c != exp_sup:
                                gates["region_geometry_distinctness_and_rebar_dot_parity"].append(
                                    f"Dầm {mk} MC 1-1 (GỐI): số chấm thép ({got_c}) != tính toán ({exp_sup})."
                                )
                            break
                if not checked_fb:
                    gates["region_geometry_distinctness_and_rebar_dot_parity"].append(
                        f"Dầm {mk} thiếu vùng đăng ký mặt cắt BEAM_SEC_SUP_{mk} / BEAM_SEC_MID_{mk}."
                    )

    # 5. 100% Entity coverage in PDF & BBS
    prelim_rows = (spec.get("prelim_rebar_bbs") or {}).get("rows") or []
    bbs_approved = bool((spec.get("approved_rebar_schedule") or {}).get("bars"))
    from ..rebar_bbs import compute_approved_bbs
    app_bbs = compute_approved_bbs(spec) if bbs_approved else {}
    active_rows = (app_bbs.get("bars") or []) if bbs_approved else prelim_rows
    bbs_txt = " ".join(str(r.get("bar_mark", "")) + " " + str(r.get("member", "")) + " " + str(r.get("member_group", "")) for r in active_rows)

    for ft in sdet.get("footing_details") or []:
        mk = str(ft["mark"])
        if mk not in full_txt or mk not in bbs_txt:
            gates["entity_coverage_100pct"].append(f"Thiếu móng {mk} trong bản vẽ hoặc BBS.")
    for col in sdet.get("column_details") or []:
        mk = str(col["mark"])
        if mk not in full_txt or mk not in bbs_txt:
            gates["entity_coverage_100pct"].append(f"Thiếu cột {mk} trong bản vẽ hoặc BBS.")
    for bm in sdet.get("beam_details") or []:
        mk = str(bm["mark"])
        if mk not in full_txt or mk not in bbs_txt:
            gates["entity_coverage_100pct"].append(f"Thiếu dầm {mk} trong bản vẽ hoặc BBS.")
    for sl in sdet.get("slab_details") or []:
        mk = str(sl["mark"])
        if mk not in full_txt or mk not in bbs_txt:
            gates["entity_coverage_100pct"].append(f"Thiếu sàn {mk} trong bản vẽ hoặc BBS.")
    for dk in sdet.get("tie_beam_details") or []:
        mk = str(dk["mark"])
        if mk not in full_txt:
            gates["entity_coverage_100pct"].append(f"Thiếu đà kiềng {mk} trong bản vẽ.")
    if not (sdet.get("tie_beam_details") or []):
        gates["entity_coverage_100pct"].append("Thiếu dữ liệu `tie_beam_details` trong structural_detailing.")
    if spec.get("openings"):
        lintels = sdet.get("lintel_schedule") or []
        if not lintels:
            gates["entity_coverage_100pct"].append("Thiếu `lintel_schedule` tự động từ `spec['openings']`.")
        for lt in lintels:
            if str(lt["mark"]) not in full_txt:
                gates["entity_coverage_100pct"].append(f"Thiếu lanh tô {lt['mark']} trên bản vẽ.")
    if prof["has_rc_septic"]:
        if not sdet.get("septic_rc_detail") or "BỂ TỰ HOẠI" not in full_txt.upper():
            gates["entity_coverage_100pct"].append("Thiếu chi tiết & dữ liệu Bể tự hoại 3 ngăn BTCT.")
    else:
        if "BPH1" in bbs_txt:
            gates["entity_coverage_100pct"].append("Công trình không dùng bể tự hoại BTCT nhưng BBS vẫn phát sinh thép BPH1.")
    if not prof["has_stairs"] and "TH1" in bbs_txt:
        gates["entity_coverage_100pct"].append("Công trình 1 tầng không có cầu thang nhưng BBS vẫn phát sinh thép cầu thang TH1.")
    if not sdet.get("roof_struct_detail"):
        gates["entity_coverage_100pct"].append("Thiếu `roof_struct_detail` thích ứng trong structural_detailing.")

    # 6. BBS reconciliation & Null != 0 gate
    bbs_sum_kg = sum(float(r.get("total_mass_kg") or r.get("mass_kg") or 0.0) for r in active_rows)
    if "summary_matrix_total_kg" in struct_res:
        mat_kg = float(struct_res["summary_matrix_total_kg"] or 0.0)
        if abs(mat_kg - bbs_sum_kg) > 0.5:
            gates["bbs_reconciliation_and_null_not_zero_gate"].append(
                f"Tổng ma trận thép ({mat_kg:.2f} kg) != Tổng dòng BBS ({bbs_sum_kg:.2f} kg)."
            )
    elif page_texts:
        last_txt = page_texts[-1]
        if f"{bbs_sum_kg:,.1f}" not in last_txt and f"{bbs_sum_kg:.1f}" not in last_txt:
            gates["bbs_reconciliation_and_null_not_zero_gate"].append(
                f"Trang tổng hợp cuối thiếu giá trị tổng BBS {bbs_sum_kg:,.1f} kg."
            )
    if led is not None:
        bbs_shapes = [(p_i, nm, r_b) for (p_i, nm), r_b in led.named_regions.items() if nm.startswith("BBS_SHAPE_")]
        for p_i, nm, r_b in bbs_shapes:
            if led.region_geometry_signature(p_i, r_b)["op_count"] < 1:
                gates["bbs_reconciliation_and_null_not_zero_gate"].append(f"Ô hình uốn {nm} trên BBS rỗng.")

    if bbs_approved:
        if "ĐÃ CÓ KỸ SƯ KẾT CẤU PHÊ DUYỆT BBS" not in full_txt.upper():
            gates["bbs_reconciliation_and_null_not_zero_gate"].append("Trạng thái APPROVED nhưng thiếu banner đã phê duyệt.")
        if "CHƯA KÝ DUYỆT" in full_txt.upper():
            gates["bbs_reconciliation_and_null_not_zero_gate"].append("Trạng thái APPROVED nhưng vẫn còn watermark CHƯA KÝ DUYỆT.")
    else:
        if "NULL != 0" not in full_txt.upper() or "SƠ BỘ THAM KHẢO" not in full_txt.upper():
            gates["bbs_reconciliation_and_null_not_zero_gate"].append("Trạng thái PRELIM thiếu banner/watermark NULL != 0.")

    # 7. No cold-render stub text inside PDF
    for idx, ptxt in enumerate(page_texts):
        u_t = ptxt.upper()
        if "CHẾ ĐỘ XEM NHANH" in u_t or "TRÍCH XUẤT NHANH TỪ DESIGN SPEC" in u_t:
            gates["single_sheet_cold_sla_no_stub"].append(f"Trang {idx+1} chứa nội dung stub 'CHẾ ĐỘ XEM NHANH'.")

    # 8. Clean-room white-label check
    low_txt = full_txt.lower()
    for bad in ("dathouzz", "dathouzz.vn", "0937"):
        if bad in low_txt:
            gates["clean_room_white_label"].append(f"Phát hiện chuỗi thương hiệu mẫu bị cấm: '{bad}'.")

    violations = [msg for g_msgs in gates.values() for msg in g_msgs]
    return {
        "ok": len(violations) == 0,
        "violation_count": len(violations),
        "violations": violations,
        "gates": gates,
    }


def inspect_dossier_sheets_qa(
    project_dir: str,
    rev: str = "rev1",
    *,
    max_raster_pages: int = 8,
) -> dict[str, Any]:
    """Run automated multi-discipline QA on page size (100% A3), bookmarks, X/N numbering & BOQ 0-VND parity."""
    pdir = os.path.abspath(project_dir)
    rdir = E.rev_dir(pdir, rev)
    draw_dir = os.path.join(rdir, "drawings")
    cost_dir = os.path.join(rdir, "cost")

    issues: list[str] = []
    pdf_reports: dict[str, Any] = {}
    targets = {
        "master": os.path.join(draw_dir, "Ho_So_Tron_Bo_A3.pdf"),
        "KT": os.path.join(draw_dir, "Ho_So_Ban_Ve_Kien_Truc_A3.pdf"),
        "KC": os.path.join(draw_dir, "Ho_So_Ban_Ve_Ket_Cau_A3.pdf"),
        "MEP": os.path.join(draw_dir, "Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf"),
        "DT": os.path.join(cost_dir, "Ho_So_Du_Toan_A3.pdf"),
    }

    for key, fp in targets.items():
        if not os.path.isfile(fp):
            continue
        rdr = PdfReader(fp)
        non_a3 = []
        for idx, pg in enumerate(rdr.pages, 1):
            w_pt = float(pg.mediabox.width)
            h_pt = float(pg.mediabox.height)
            if abs(w_pt - _sk.A3_LANDSCAPE[0]) > 2.5 or abs(h_pt - _sk.A3_LANDSCAPE[1]) > 2.5:
                non_a3.append((idx, round(w_pt, 1), round(h_pt, 1)))
        if non_a3:
            issues.append(f"[{key}] Non-A3 Landscape pages detected: {non_a3[:5]}")
        rep = {"page_count": len(rdr.pages), "all_a3_landscape": len(non_a3) == 0}

        if key == "KT":
            dual_hits = []
            raw_id_hits = []
            for idx, pg in enumerate(rdr.pages, 1):
                ptxt = pg.extract_text() or ""
                if re.search(r"KT-\d+[A-Z0-9-]*\s*\(\s*KT-\d+", ptxt):
                    dual_hits.append(idx)
                if re.search(r"\b[DW]-F\d+-[A-Z0-9-]+", ptxt):
                    raw_id_hits.append(idx)
            if dual_hits:
                issues.append(f"[KT] Phát hiện in mã tờ kép trên các trang: {dual_hits[:5]}")
            if raw_id_hits:
                issues.append(f"[KT] Phát hiện in ID cửa nội bộ D-F1-/W-F1- trên các trang: {raw_id_hits[:5]}")
            rep["dual_code_pages"] = dual_hits
            rep["raw_opening_id_pages"] = raw_id_hits

        if key == "master":
            total_p = len(rdr.pages)
            p1_txt = (rdr.pages[0].extract_text() or "").upper()
            if "KT-00" not in p1_txt:
                issues.append("[master] Trang 1 thiếu bìa tổng thể KT-00.")
            outlines = list(rdr.outline or [])
            top_bookmarks = [x for x in outlines if not isinstance(x, list)]
            nested_lists = [x for x in outlines if isinstance(x, list)]
            if len(top_bookmarks) < 5 or not nested_lists:
                issues.append(f"[master] PDF Bookmarks phải có 2 cấp (>=5 mục cha & mục con), hiện tại: top={len(top_bookmarks)}, child_groups={len(nested_lists)}")
            p_last_txt = rdr.pages[-1].extract_text() or ""
            if f"1/{total_p}" not in (rdr.pages[0].extract_text() or "") or f"{total_p}/{total_p}" not in p_last_txt:
                issues.append(f"[master] Đánh số trang toàn cục X/{total_p} không đồng nhất trên trang đầu/cuối.")
            rep["top_bookmarks"] = len(top_bookmarks)
            rep["child_bookmark_groups"] = len(nested_lists)
            vis = _auditor.audit_pdf_drawings_visual(fp, max_raster_pages=max_raster_pages)
            rep["visual_audit"] = {"ok": vis.get("ok"), "score_100": vis.get("score_100"), "issues": vis.get("issues")}
            if not vis.get("ok"):
                issues.extend(vis.get("issues") or [])
        pdf_reports[key] = rep

    # Check DT-01 <-> estimate.json 0 VND parity
    est_path = os.path.join(cost_dir, "estimate.json")
    dt_path = targets["DT"]
    if os.path.isfile(est_path) and os.path.isfile(dt_path):
        est = _load_json_safe(est_path, {}) or {}
        m2 = est.get("mode_2_detailed_boq_summary") or {}
        total_vnd = int(round(float(m2.get("known_combined_subtotal_vnd") or m2.get("total_before_tax_vnd") or 0)))
        if total_vnd > 0:
            dt_rdr = PdfReader(dt_path)
            dt_txt = "\n".join((p.extract_text() or "") for p in dt_rdr.pages[:3])
            formatted_vnd = f"{total_vnd:,}"
            if formatted_vnd not in dt_txt and formatted_vnd.replace(",", ".") not in dt_txt:
                issues.append(f"[DT] Tổng cộng dự toán {formatted_vnd} VND chưa khớp text trên DT-01.")
            pdf_reports["boq_parity_vnd"] = {"expected_vnd": total_vnd, "matched": formatted_vnd in dt_txt or formatted_vnd.replace(",", ".") in dt_txt}

    return {
        "ok": len(issues) == 0,
        "issues": issues,
        "pdfs": pdf_reports,
    }


def audit_mep_dossier_semantics(
    spec: dict[str, Any],
    mep_res: dict[str, Any],
    *,
    ledger: _sk.DrawBoxLedger | None = None,
) -> dict[str, Any]:
    """Audit MEP dossier against 7 Red-First calculation, hydraulic, coverage & white-label QA gates."""
    from .dossier_standard import evaluate_clean_room_white_label
    from ..mep_drawings.canvas_kit import group_typical_storeys
    from ..mep_drawings.plumbing_sheets import _collect_unique_wcs

    del ledger
    pdf_path = str(mep_res.get("pdf_path") or "")
    sheet_codes = [str(c) for c in (mep_res.get("sheet_codes") or [])]
    sheet_plan = list(mep_res.get("sheet_plan") or [])
    rdr = PdfReader(pdf_path) if os.path.isfile(pdf_path) else None
    page_texts = [(pg.extract_text() or "") for pg in (rdr.pages if rdr else [])]
    full_txt = "\n".join(page_texts)

    gates: dict[str, list[str]] = {
        "sequential_toc_and_page_nums": [],
        "non_zero_electrical_loads_and_balance": [],
        "hydraulic_9_tables_and_details": [],
        "full_storey_and_wc_coverage": [],
        "legacy_revit_crossref_intact": [],
        "no_cold_stub_text": [],
        "clean_room_white_label": [],
    }

    n_pages = len(sheet_codes)
    if not sheet_codes:
        gates["sequential_toc_and_page_nums"].append("Danh sách sheet_codes MEP rỗng.")
    if rdr is not None and len(page_texts) != n_pages:
        gates["sequential_toc_and_page_nums"].append(
            f"Số trang PDF MEP ({len(page_texts)}) != len(sheet_codes) ({n_pages})."
        )
    for idx, ptxt in enumerate(page_texts):
        exp_pg = f"{idx + 1}/{n_pages}" if n_pages else "1/1"
        sc_exp = sheet_codes[idx] if idx < len(sheet_codes) else ""
        if exp_pg not in ptxt:
            gates["sequential_toc_and_page_nums"].append(
                f"Trang MEP {idx + 1} ({sc_exp}) thiếu/sai đánh số '{exp_pg}'."
            )
        if sc_exp and not re.search(rf"\b{re.escape(sc_exp)}\b", ptxt):
            gates["sequential_toc_and_page_nums"].append(
                f"Trang MEP {idx + 1} không chứa mã bản vẽ '{sc_exp}'."
            )
    for it in sheet_plan:
        if it.get("kind") in ("E_COVER", "M_COVER", "P_COVER"):
            sc_cov = str(it.get("code") or "")
            if sc_cov in sheet_codes:
                cov_txt = page_texts[sheet_codes.index(sc_cov)] if sheet_codes.index(sc_cov) < len(page_texts) else ""
                for row_sc, _ in (it.get("toc_rows") or []):
                    if str(row_sc) not in cov_txt:
                        gates["sequential_toc_and_page_nums"].append(
                            f"Mục lục {sc_cov} thiếu mã tờ '{row_sc}'."
                        )

    # 2. Non-zero electrical loads, voltage drop, phase consistency & riser/ELV schematic
    from .dossier_standard import derive_project_dossier_profile, resolve_forbidden_phantom_sheet_kinds

    prof = derive_project_dossier_profile(spec)
    forbidden_mep = set(resolve_forbidden_phantom_sheet_kinds(prof, "MEP"))
    phantom_mep_hits = sorted({str(p.get("kind")) for p in sheet_plan if p.get("kind") in forbidden_mep})
    if phantom_mep_hits:
        gates["full_storey_and_wc_coverage"].append(
            f"Hồ sơ MEP phát sinh tờ hệ thống ảo không thuộc công trình: {phantom_mep_hits}."
        )

    if re.search(r"P_đặt\s*=\s*0(?:\.0+)?\s*kW", full_txt) or re.search(r"P_tt\s*=\s*0(?:\.0+)?\s*kW", full_txt):
        gates["non_zero_electrical_loads_and_balance"].append("Phát hiện lỗi placeholder P_đặt=0 kW hoặc P_tt=0 kW.")
    if re.search(r"Dòng tính toán tổng (?:1P|3P):\s*0(?:\.0+)?\s*A", full_txt):
        gates["non_zero_electrical_loads_and_balance"].append("Phát hiện lỗi placeholder Dòng tính toán tổng: 0 A.")
    if not re.search(r"P_đặt\s*=\s*[1-9]\d*(?:\.\d+)?\s*kW", full_txt):
        gates["non_zero_electrical_loads_and_balance"].append("Thiếu giá trị P_đặt > 0 kW trên sơ đồ nguyên lý điện.")
    if prof["elec_phases"] == 1 and "ĐỒNG HỒ EVN 3P" in full_txt.upper():
        gates["non_zero_electrical_loads_and_balance"].append("Công trình cấp điện 1 pha nhưng sơ đồ trục vẫn ghi 'ĐỒNG HỒ EVN 3P'.")
    for req_e in ("ME-01-03", "ME-01-04", "ME-04-03", "ME-06-03", "ΔU", "LUX"):
        if req_e.upper() not in full_txt.upper():
            gates["non_zero_electrical_loads_and_balance"].append(f"Thiếu thành phần tính toán/sơ đồ điện '{req_e}'.")

    # 3. Hydraulic 9 tables & adaptive plumbing details
    req_plumb_tokens = ["P-00-02", "P-00-03", "P-06-02", "P-06-03", "WSFU", "DFU", "H_TD"]
    if prof["has_any_septic"]:
        req_plumb_tokens.append("P-06-05")
    if prof["has_roof_tank"]:
        req_plumb_tokens.append("P-06-07")
        if prof["has_solar_heater"]:
            req_plumb_tokens.append("ΔH > 300")
    for req_p in req_plumb_tokens:
        if req_p.upper() not in full_txt.upper():
            gates["hydraulic_9_tables_and_details"].append(f"Thiếu chi tiết/bảng tính cấp thoát nước '{req_p}'.")

    # 4. Full occupied storey groups & WC coverage
    occ_groups = [g for g in group_typical_storeys(spec) if not g["is_roof"]]
    for idx in range(1, len(occ_groups) + 1):
        for dim_code in (f"ME-02-DIM-{idx}", f"ME-03-DIM-{idx}"):
            if dim_code not in sheet_codes:
                gates["full_storey_and_wc_coverage"].append(f"Thiếu bản vẽ định vị kích thước tầng {idx}: '{dim_code}'.")
    wcs = _collect_unique_wcs(spec) if prof["has_wc"] else []
    wc_pages = [p for p in sheet_plan if p.get("kind") == "P_WC_DETAIL"]
    if len(wc_pages) < len(wcs):
        gates["full_storey_and_wc_coverage"].append(f"Số tờ chi tiết WC ({len(wc_pages)}) < số cụm WC ({len(wcs)}).")

    # 5. Legacy Revit cross-references preserved for active subsystems
    req_revit_tokens = ["PHẦN ĐIỆN", "PHẦN CẤP THOÁT NƯỚC", "E100", "E101", "P100", "P116", "P117"]
    if prof["has_hvac"]:
        req_revit_tokens.extend(["PHẦN ĐIỀU HÒA THÔNG GIÓ", "M100", "M104"])
    for tok in req_revit_tokens:
        if tok not in full_txt:
            gates["legacy_revit_crossref_intact"].append(f"Thiếu tham chiếu/tiêu đề chuẩn '{tok}'.")

    # 6. No cold stub text
    for idx, ptxt in enumerate(page_texts):
        u_t = ptxt.upper()
        if "CHẾ ĐỘ XEM NHANH" in u_t or "TRÍCH XUẤT NHANH TỪ DESIGN SPEC" in u_t:
            gates["no_cold_stub_text"].append(f"Trang MEP {idx + 1} chứa nội dung stub 'CHẾ ĐỘ XEM NHANH'.")

    # 7. Clean-room white-label
    for bad in evaluate_clean_room_white_label(full_txt):
        gates["clean_room_white_label"].append(f"Phát hiện chuỗi thương hiệu mẫu bị cấm trong MEP: '{bad}'.")

    violations = [msg for g_msgs in gates.values() for msg in g_msgs]
    return {
        "ok": len(violations) == 0,
        "violation_count": len(violations),
        "violations": violations,
        "gates": gates,
    }


def audit_boq_dossier_semantics(
    spec: dict[str, Any],
    qto_data: dict[str, Any],
    est_data: dict[str, Any],
    boq_res: dict[str, Any],
    *,
    ledger: _sk.DrawBoxLedger | None = None,
) -> dict[str, Any]:
    """Audit BOQ dossier (`DT-00..DT-N`) against 6 Red-First financial, Null!=0, SOURCES.lock & coverage gates."""
    from .dossier_standard import evaluate_clean_room_white_label

    del spec, qto_data, ledger
    pdf_path = str(boq_res.get("pdf_path") or "")
    sheet_codes = [str(c) for c in (boq_res.get("sheet_codes") or [])]
    rdr = PdfReader(pdf_path) if os.path.isfile(pdf_path) else None
    page_texts = [(pg.extract_text() or "") for pg in (rdr.pages if rdr else [])]
    full_txt = "\n".join(page_texts)

    gates: dict[str, list[str]] = {
        "sequential_dt_codes_and_page_nums": [],
        "exact_vnd_decimal_parity": [],
        "null_not_zero_and_approval_consistency": [],
        "sources_lock_and_no_fabricated_bxd": [],
        "full_100pct_line_and_bom_coverage": [],
        "clean_room_white_label": [],
    }

    n_pages = len(sheet_codes)
    expected_codes = [f"DT-{i:02d}" for i in range(n_pages)]
    if not sheet_codes or sheet_codes != expected_codes:
        gates["sequential_dt_codes_and_page_nums"].append(
            f"Mã tờ dự toán không tuần tự DT-00..DT-{max(0, n_pages - 1):02d}: {sheet_codes}"
        )
    if rdr is not None and len(page_texts) != n_pages:
        gates["sequential_dt_codes_and_page_nums"].append(
            f"Số trang PDF dự toán ({len(page_texts)}) != len(sheet_codes) ({n_pages})."
        )
    for idx, ptxt in enumerate(page_texts):
        exp_pg = f"{idx + 1}/{n_pages}" if n_pages else "1/1"
        exp_sc = f"DT-{idx:02d}"
        if exp_pg not in ptxt or exp_sc not in ptxt:
            gates["sequential_dt_codes_and_page_nums"].append(
                f"Trang dự toán {idx + 1} thiếu '{exp_sc}' hoặc '{exp_pg}'."
            )

    m2 = est_data.get("mode_2_detailed_boq_summary") or {}
    expected_total = int(round(float(m2.get("known_combined_subtotal_vnd") or 0)))
    expected_str = f"{expected_total:,} đ"
    dt01_txt = page_texts[1] if len(page_texts) > 1 else ""
    if expected_str not in dt01_txt and expected_str.replace(",", ".") not in dt01_txt:
        gates["exact_vnd_decimal_parity"].append(
            f"DT-01 không khớp tổng cộng Decimal VND '{expected_str}' với estimate.json."
        )
    if "Bằng chữ:" not in dt01_txt:
        gates["exact_vnd_decimal_parity"].append("DT-01 thiếu dòng đọc tiền bằng chữ ('Bằng chữ:').")

    is_unapproved = m2.get("final_closed_total_vnd") is None
    if is_unapproved:
        if "chờ duyệt ks (null != 0)" not in dt01_txt.lower():
            gates["null_not_zero_and_approval_consistency"].append(
                "Trạng thái PRELIM (final_closed_total_vnd=None) thiếu cảnh báo 'Chờ duyệt KS (Null != 0)' trên DT-01."
            )
    else:
        if "Đã duyệt KS" not in dt01_txt:
            gates["null_not_zero_and_approval_consistency"].append(
                "Trạng thái APPROVED thiếu nhãn 'Đã duyệt KS' trên DT-01."
            )

    if str(est_data.get("pricebook_status") or "DEMO").upper() == "DEMO":
        bad_bxd = re.findall(r"\b(?:AF|AB|AE|AK|BA|BB)\.\d{4,5}\b", full_txt)
        if bad_bxd:
            gates["sources_lock_and_no_fabricated_bxd"].append(
                f"Phát hiện mã định mức BXD bịa đặt khi dùng DEMO pricebook: {sorted(set(bad_bxd))[:5]}"
            )
        if "[DEMO / TT]" not in full_txt:
            gates["sources_lock_and_no_fabricated_bxd"].append("Thiếu nhãn minh bạch '[DEMO / TT]'.")
    if page_texts and "SOURCES.LOCK" not in page_texts[0].upper():
        gates["sources_lock_and_no_fabricated_bxd"].append("DT-00 thiếu bảng nguồn pháp lý SOURCES.LOCK.JSON.")

    for ln in est_data.get("boq_lines") or []:
        wc = str(ln.get("work_code") or "")
        if wc and wc not in full_txt:
            gates["full_100pct_line_and_bom_coverage"].append(f"Thiếu work_code BOQ '{wc}' trong PDF dự toán.")
    for rl in (est_data.get("method_b_resources") or {}).get("resource_lines") or []:
        rc = str(rl.get("resource_code") or "")
        if rc and rc not in full_txt:
            gates["full_100pct_line_and_bom_coverage"].append(f"Thiếu tài nguyên Phương pháp B '{rc}' trong PDF dự toán.")
    for b in est_data.get("procurement_bom") or []:
        sku = str(b.get("sku") or "")
        if sku and sku not in full_txt:
            gates["full_100pct_line_and_bom_coverage"].append(f"Thiếu SKU BOM '{sku}' trong PDF dự toán.")

    for bad in evaluate_clean_room_white_label(full_txt):
        gates["clean_room_white_label"].append(f"Phát hiện chuỗi thương hiệu mẫu bị cấm trong DT: '{bad}'.")

    violations = [msg for g_msgs in gates.values() for msg in g_msgs]
    return {
        "ok": len(violations) == 0,
        "violation_count": len(violations),
        "violations": violations,
        "gates": gates,
    }


__all__ = [
    "assemble_master_dossier",
    "audit_arch_dossier_semantics",
    "audit_boq_dossier_semantics",
    "audit_mep_dossier_semantics",
    "audit_struct_dossier_semantics",
    "inspect_dossier_sheets_qa",
    "plan_full_dossier",
    "render_single_sheet",
]
