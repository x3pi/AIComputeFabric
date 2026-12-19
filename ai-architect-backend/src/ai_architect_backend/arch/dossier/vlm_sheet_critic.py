"""Dual-Layer Sheet Visual QA & VLM Critic (`vlm_sheet_critic.py`).

Rasterizes key sheets across the 4 A3 discipline PDFs (`KT`, `KC`, `MEP`, `DT`),
runs deterministic Pixel/NumPy layout QA (ink density, landscape orientation,
outer-margin edge clipping, titleblock ink presence), builds a labeled contact
sheet (`dossier_visual_audit_contact.png`), and optionally invokes a multimodal
VLM critic via `model_registry` + `gauntlet_visual_pilot._run_vlm_cli`.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import subprocess
from typing import Any, Callable

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader

from .dossier_standard import DISCIPLINE_SPECS
from .master_assembler import _extract_sheet_code_and_title

KEY_SHEET_KINDS_BY_DISC: dict[str, tuple[str, ...]] = {
    "KT": ("AXON_VIEW", "PLAN_COLOR", "INTERIOR_PERSP", "ARCH", "ISO", "ELEV", "SECTION"),
    "KC": ("FOUND_PLAN", "BEAM_DETAIL", "COL_PLAN", "BBS_PAGE", "FLOOR_FRAMING", "SUMMARY_DASHBOARD"),
    "MEP": ("E_RISER", "E_ELV_SCHEMATIC", "P_WC_DETAIL", "E_POWER_PLAN", "P_DRAIN_PLAN", "M_PLAN", "E_COVER"),
    "DT": ("DT_SUMMARY_DASHBOARD", "DT_DETAILED_BOQ", "DT_PRINCIPAL_MATERIALS", "DT_COVER_TOC"),
}

PREFERRED_CODES_BY_DISC: dict[str, tuple[str, ...]] = {
    "KT": ("KT-05", "KT-06", "KT-03", "KT-10"),
    "KC": ("KC-04", "KC-01", "KC-10", "KC-00"),
    "MEP": ("ME-01-03", "ME-04-03", "P-06-02", "ME-01-04"),
    "DT": ("DT-01", "DT-02", "DT-03", "DT-00"),
}

VlmCriticFn = Callable[[list[dict[str, Any]], str], dict[str, Any]]


def _load_pil_font(size: int = 16, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    cands = (
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf")
        if bold
        else ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf")
    )
    for fp in cands:
        if os.path.isfile(fp):
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def rasterize_sheet_page(pdf_path: str, page_1based: int, out_png_path: str, dpi: int = 150) -> str:
    """Rasterize a single 1-based page of `pdf_path` to `out_png_path` via `pdftoppm`."""
    if not pdf_path or not os.path.isfile(pdf_path):
        raise FileNotFoundError(f"PDF not found for rasterization: {pdf_path}")
    os.makedirs(os.path.dirname(os.path.abspath(out_png_path)), exist_ok=True)
    stem = os.path.splitext(os.path.abspath(out_png_path))[0]
    subprocess.run(
        [
            "/usr/bin/pdftoppm",
            "-png",
            "-r",
            str(int(dpi)),
            "-f",
            str(int(page_1based)),
            "-l",
            str(int(page_1based)),
            "-singlefile",
            os.path.abspath(pdf_path),
            stem,
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    rendered = f"{stem}.png"
    if not os.path.isfile(rendered):
        raise RuntimeError(f"pdftoppm failed to produce {rendered}")
    if os.path.abspath(rendered) != os.path.abspath(out_png_path):
        os.replace(rendered, out_png_path)
    return out_png_path


def compute_sheet_pixel_qa(png_path: str) -> dict[str, Any]:
    """Run fast Pillow/NumPy layout & legibility telemetry on a rasterized A3 sheet PNG."""
    with Image.open(png_path) as im:
        gray = im.convert("L")
        arr = np.asarray(gray, dtype=np.uint8)
    h_px, w_px = int(arr.shape[0]), int(arr.shape[1])
    ink = arr < 245

    ink_density_pct = round(float(ink.mean() * 100.0), 3)
    landscape_ok = w_px > h_px

    # Outer 8px paper margin outside the A3 drawing border should stay clean (<0.5% ink)
    b = min(8, max(2, min(h_px, w_px) // 60))
    edge_mask = np.zeros_like(ink, dtype=bool)
    edge_mask[:b, :] = True
    edge_mask[-b:, :] = True
    edge_mask[:, :b] = True
    edge_mask[:, -b:] = True
    edge_clipping_pct = round(float(ink[edge_mask].mean() * 100.0), 3) if edge_mask.any() else 0.0

    # Rightmost 22% strip contains the unified A3 landscape titleblock
    tb_x0 = max(1, int(w_px * 0.78))
    titleblock_ink_pct = round(float(ink[:, tb_x0:].mean() * 100.0), 3)

    defects: list[dict[str, Any]] = []
    score = 100.0

    if not landscape_ok:
        score -= 40.0
        defects.append({
            "severity": "critical",
            "category": "wrong_orientation",
            "description": f"Trang không ở khổ A3 ngang ({w_px}x{h_px} px).",
            "suggested_fix": "Đảm bảo canvas sử dụng pagesize=A3_LANDSCAPE.",
        })

    if ink_density_pct < 0.2:
        score -= 65.0
        defects.append({
            "severity": "critical",
            "category": "blank_sheet",
            "description": f"Bản vẽ gần như trắng ({ink_density_pct:.3f}% mực < 0.2%).",
            "suggested_fix": "Kiểm tra lại logic vẽ nội dung trên trang hoặc tham số clip_rect.",
        })
    elif ink_density_pct < 0.4:
        score -= 18.0
        defects.append({
            "severity": "warning",
            "category": "low_ink_density",
            "description": f"Mật độ nét vẽ thấp ({ink_density_pct:.2f}%), bố cục hơi thưa.",
            "suggested_fix": "Bổ sung chi tiết kỹ thuật, kích thước hoặc bảng ghi chú.",
        })
    elif ink_density_pct > 55.0:
        score -= 22.0
        defects.append({
            "severity": "warning",
            "category": "over_dense_ink",
            "description": f"Mật độ mực quá dày ({ink_density_pct:.1f}% > 55%), có thể bị đặc đen.",
            "suggested_fix": "Giảm vùng tô đặc hoặc tăng khoảng thở giữa các khung nhìn.",
        })

    if edge_clipping_pct > 0.5:
        score -= 20.0
        defects.append({
            "severity": "warning",
            "category": "edge_clipping",
            "description": f"Phát hiện nét tràn ra lề ngoài khổ giấy ({edge_clipping_pct:.2f}% mực ở mép 8px).",
            "suggested_fix": "Thu gọn tọa độ vào trong vùng WORK_X0..WORK_X1, WORK_Y0..WORK_Y1.",
        })

    if titleblock_ink_pct < 0.35:
        score -= 25.0
        defects.append({
            "severity": "critical",
            "category": "missing_titleblock",
            "description": f"Vùng khung tên bên phải thiếu nội dung ({titleblock_ink_pct:.2f}% < 0.35%).",
            "suggested_fix": "Gọi draw_unified_title_block() đúng chuẩn A3 cho trang.",
        })

    score = max(0.0, min(100.0, round(score, 2)))
    return {
        "width_px": w_px,
        "height_px": h_px,
        "landscape_ok": landscape_ok,
        "ink_density_pct": ink_density_pct,
        "edge_clipping_pct": edge_clipping_pct,
        "titleblock_ink_pct": titleblock_ink_pct,
        "pixel_score_100": score,
        "pixel_defects": defects,
    }


def compose_contact_sheet(
    sheet_entries: list[dict[str, Any]],
    out_path: str,
    *,
    title: str = "Sovereign Dossier Visual Audit (A3 Landscape 150 DPI)",
) -> str:
    """Arrange audited sheet PNGs into a crisp labeled 2-column contact sheet PNG."""
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    valid = [e for e in sheet_entries if e.get("png_path") and os.path.isfile(str(e["png_path"]))]
    cols = 2
    rows = max(1, (len(valid) + cols - 1) // cols)
    cell_w, cell_h = 760, 560
    hdr_h = 46
    pad = 16
    w_tot = pad + cols * (cell_w + pad)
    h_tot = hdr_h + pad + rows * (cell_h + pad)

    canvas = Image.new("RGB", (w_tot, h_tot), (15, 23, 42))
    draw = ImageDraw.Draw(canvas)
    f_hdr = _load_pil_font(20, bold=True)
    f_lbl = _load_pil_font(14, bold=True)
    draw.text((pad, 12), title, fill=(248, 250, 252), font=f_hdr)

    for idx, entry in enumerate(valid):
        r = idx // cols
        c = idx % cols
        x0 = pad + c * (cell_w + pad)
        y0 = hdr_h + pad + r * (cell_h + pad)
        draw.rectangle((x0, y0, x0 + cell_w, y0 + cell_h), fill=(255, 255, 255), outline=(71, 85, 105), width=2)
        banner_h = 30
        pqa = entry.get("pixel_qa") or {}
        score_s = pqa.get("pixel_score_100", 100.0)
        ink_s = pqa.get("ink_density_pct", 0.0)
        lbl = f"[{entry.get('discipline')}] {entry.get('sheet_code')} (Tr.{entry.get('page_1based')}) · PixelQA {score_s}/100 · Mực {ink_s}%"
        draw.rectangle((x0, y0, x0 + cell_w, y0 + banner_h), fill=(30, 41, 59))
        draw.text((x0 + 10, y0 + 7), lbl, fill=(241, 245, 249), font=f_lbl)

        try:
            with Image.open(entry["png_path"]) as src:
                im = src.convert("RGB")
                im.thumbnail((cell_w - 16, cell_h - banner_h - 14), Image.Resampling.LANCZOS)
                px = x0 + (cell_w - im.width) // 2
                py = y0 + banner_h + (cell_h - banner_h - im.height) // 2
                canvas.paste(im, (px, py))
        except Exception:
            draw.text((x0 + 20, y0 + 60), f"Không thể mở ảnh: {entry['png_path']}", fill=(220, 38, 38), font=f_lbl)

    canvas.save(out_path, format="PNG")
    return out_path


def _pick_representative_pages(
    disc: str,
    pdf_path: str,
    plan_items: list[dict[str, Any]] | None,
    *,
    max_sheets: int = 2,
    explicit_codes: list[str] | None = None,
) -> list[tuple[int, str, str]]:
    """Return list of `(page_1based, sheet_code, title)` tuples for inspection."""
    if not pdf_path or not os.path.isfile(pdf_path):
        return []
    rdr = PdfReader(pdf_path)
    total_pages = len(rdr.pages)
    if total_pages == 0:
        return []

    pages_meta: list[tuple[int, str, str, str, str]] = []
    for idx in range(1, total_pages + 1):
        p_plan = plan_items[idx - 1] if (isinstance(plan_items, list) and idx - 1 < len(plan_items) and isinstance(plan_items[idx - 1], dict)) else {}
        txt = rdr.pages[idx - 1].extract_text() or ""
        ext_code, ext_title = _extract_sheet_code_and_title(txt, disc, idx)
        code = str(p_plan.get("code") or ext_code)
        title = str(p_plan.get("title") or ext_title)
        kind = str(p_plan.get("kind") or "")
        view_name = str(p_plan.get("view_name") or "")
        pages_meta.append((idx, code, title, kind, view_name))

    selected: list[tuple[int, str, str]] = []
    seen_pages: set[int] = set()

    if explicit_codes:
        want = {str(c).strip().upper() for c in explicit_codes if str(c).strip()}
        for idx, code, title, _kind, _vn in pages_meta:
            if code.upper() in want and idx not in seen_pages:
                seen_pages.add(idx)
                selected.append((idx, code, title))
        if selected:
            return selected[: max(1, max_sheets)]

    for pref_kind in KEY_SHEET_KINDS_BY_DISC.get(disc, ()):
        matches = [(idx, code, title, view_name) for idx, code, title, kind, view_name in pages_meta if kind == pref_kind and idx not in seen_pages]
        if pref_kind == "AXON_VIEW":
            matches.sort(key=lambda t: (0 if t[3] == "exploded_storeys" else 1, t[0]))
        for idx, code, title, _vn in matches:
            seen_pages.add(idx)
            selected.append((idx, code, title))
            break
        if len(selected) >= max_sheets:
            return selected

    for pref_code in PREFERRED_CODES_BY_DISC.get(disc, ()):
        for idx, code, title, _kind, _vn in pages_meta:
            if code.upper() == pref_code.upper() and idx not in seen_pages:
                seen_pages.add(idx)
                selected.append((idx, code, title))
                break
        if len(selected) >= max_sheets:
            return selected

    # Fallback: skip page 1 cover if page >= 2 exists
    fallback_order = list(pages_meta[1:]) + list(pages_meta[:1])
    for idx, code, title, _kind, _vn in fallback_order:
        if idx not in seen_pages:
            seen_pages.add(idx)
            selected.append((idx, code, title))
        if len(selected) >= max_sheets:
            break
    return selected


def _can_invoke_live_vlm(provider: str, model: str) -> tuple[bool, str, str, str]:
    """Check model_registry + CLI availability cleanly without failing offline tests."""
    try:
        from ... import advisors, model_registry

        cfg = model_registry.load_model_config()
        v_cfg = ((cfg.get("roles") or {}).get("vision") or {})
        if v_cfg.get("enabled") is False or str(v_cfg.get("provider") or "").lower() == "cv_only":
            return False, "vision_cv_only", "", ""
        prov_in = str(provider or "auto").strip()
        mid_in = str(model or "auto").strip()
        if prov_in.lower() in ("", "auto") or mid_in.lower() in ("", "auto"):
            r_prov, r_mid = model_registry.resolve_sovereign_model(
                mid_in if mid_in and mid_in.lower() != "auto" else "auto",
                role="critic",
            )
            prov_in = prov_in if prov_in.lower() not in ("", "auto") else r_prov
            mid_in = mid_in if mid_in.lower() not in ("", "auto") else r_mid
        if prov_in == "cv_only":
            return False, "vision_cv_only", prov_in, mid_in
        if not advisors.find_exe(prov_in):
            return False, f"cli_missing:{prov_in}", prov_in, mid_in
        return True, "ok", prov_in, mid_in
    except Exception as exc:  # noqa: BLE001
        return False, f"registry_unavailable:{exc}", str(provider or "auto"), str(model or "auto")


def _build_vlm_sheet_audit_prompt(
    audited_sheets: list[dict[str, Any]],
    contact_sheet_path: str,
    *,
    contact_sheet_only: bool = True,
) -> str:
    if contact_sheet_only and contact_sheet_path and os.path.isfile(contact_sheet_path):
        manifest_lines = [
            f"- Ô {idx + 1}: [{sh['discipline']}] {sh['sheet_code']} ({sh.get('title', '')})"
            for idx, sh in enumerate(audited_sheets)
        ]
        imgs_block = (
            f"Ảnh tổng hợp Contact Sheet (gồm {len(audited_sheets)} bản vẽ xếp lưới 2 cột):\n"
            f"- `{contact_sheet_path}`\n\n"
            "Danh mục các ô trên ảnh:\n" + "\n".join(manifest_lines)
        )
    else:
        img_lines = [
            f"- [{sh['discipline']}] {sh['sheet_code']} ({sh.get('title', '')}): `{sh['png_path']}`"
            for sh in audited_sheets
        ]
        imgs_block = "Ảnh từng bản vẽ A3 cần soi:\n" + "\n".join(img_lines)

    return (
        "Bạn là Kiến trúc sư Chủ nhiệm QA (Role 7) thẩm tra trực quan các bản vẽ kỹ thuật A3 TCVN.\n"
        f"{imgs_block}\n\n"
        "Tiêu chí soi ảnh thực tế:\n"
        "1. Bố cục rõ ràng, không đè chữ/dim lên nét tường, thiết bị, bảng biểu hoặc mép khung.\n"
        "2. Tiếng Việt đọc rõ, không ký tự ô vuông lỗi font, không nội dung rỗng hay placeholder.\n"
        "3. Đầy đủ khung tên bên phải, số trang và ký hiệu bản vẽ.\n"
        "4. Chỉ gắn severity='critical' khi thực sự có lỗi chồng chữ, cắt mép, trắng trang, hoặc thiếu dữ liệu; góp ý nhẹ ghi severity='warning'.\n\n"
        "CHỈ TRẢ VỀ ĐÚNG 1 OBJECT JSON hợp lệ theo schema:\n"
        "{\n"
        '  "overall_visual_score": <số thực 0..100>,\n'
        '  "per_discipline": {"KT": <0..100>, "KC": <0..100>, "MEP": <0..100>, "DT": <0..100>},\n'
        '  "defects": [\n'
        '    {"discipline": "KT|KC|MEP|DT", "sheet_code": "...", "severity": "critical|warning", '
        '"category": "overlap|clipping|font|blank|layout|missing_info", "description": "...", "suggested_fix": "..."}\n'
        "  ],\n"
        '  "summary_vi": "Nhận xét ngắn gọn"\n'
        "}\n"
    )


def run_vlm_dossier_visual_audit(
    project_dir: str,
    rev: str = "rev1",
    *,
    enable_vlm: bool = True,
    provider: str = "auto",
    model: str = "auto",
    max_sheets_per_discipline: int = 2,
    target_sheets: list[tuple[str, str]] | None = None,
    target_disciplines: list[str] | tuple[str, ...] | None = None,
    previous_visual_audit: dict[str, Any] | None = None,
    contact_sheet_only_vlm: bool = True,
    plan_by_discipline: dict[str, list[dict[str, Any]]] | None = None,
    vlm_critic_fn: VlmCriticFn | None = None,
    dpi: int = 150,
) -> dict[str, Any]:
    """Rasterize representative A3 sheets, run Pixel QA + optional VLM critic, and save JSON audit."""
    from .. import engine as E, gauntlet_visual_pilot

    pdir = os.path.abspath(project_dir)
    rdir = E.rev_dir(pdir, rev)
    draw_dir = os.path.join(rdir, "drawings")
    png_dir = os.path.join(draw_dir, "visual_audit_pngs")
    os.makedirs(png_dir, exist_ok=True)

    explicit_by_disc: dict[str, list[str]] = {}
    if target_sheets:
        for d, sc in target_sheets:
            du = str(d).upper()
            explicit_by_disc.setdefault(du, []).append(str(sc))
        discs = [d for d in ("KT", "KC", "MEP", "DT") if d in explicit_by_disc]
    elif target_disciplines:
        want_d = {str(d).upper() for d in target_disciplines if str(d).upper() in ("KT", "KC", "MEP", "DT")}
        discs = [d for d in ("KT", "KC", "MEP", "DT") if d in want_d] or ["KT", "KC", "MEP", "DT"]
    else:
        discs = ["KT", "KC", "MEP", "DT"]

    incremental_mode = bool(target_disciplines and not target_sheets and isinstance(previous_visual_audit, dict))

    audited_sheets: list[dict[str, Any]] = []
    all_defects: list[dict[str, Any]] = []
    per_disc_pixel_scores: dict[str, list[float]] = {}

    for disc in discs:
        dspec = DISCIPLINE_SPECS[disc]
        pdf_path = os.path.join(rdir, dspec["pdf_rel_path"])
        if not os.path.isfile(pdf_path):
            all_defects.append({
                "discipline": disc,
                "sheet_code": f"{disc}-00",
                "severity": "critical",
                "category": "missing_pdf",
                "description": f"Thiếu file PDF bộ môn {dspec['pdf_rel_path']}.",
                "suggested_fix": f"Chạy lại agent bộ môn {disc}.",
                "source": "pixel_qa",
            })
            per_disc_pixel_scores[disc] = [0.0]
            continue

        p_items = (plan_by_discipline or {}).get(disc)
        picks = _pick_representative_pages(
            disc,
            pdf_path,
            p_items,
            max_sheets=max_sheets_per_discipline,
            explicit_codes=explicit_by_disc.get(disc),
        )
        for page_1, sc_code, sc_title in picks:
            safe_sc = re.sub(r"[^A-Za-z0-9_-]+", "_", sc_code)
            png_path = os.path.join(png_dir, f"{disc}_{safe_sc}.png")
            rasterize_sheet_page(pdf_path, page_1, png_path, dpi=dpi)
            pqa = compute_sheet_pixel_qa(png_path)
            per_disc_pixel_scores.setdefault(disc, []).append(float(pqa["pixel_score_100"]))
            for pd in pqa["pixel_defects"]:
                all_defects.append({
                    "discipline": disc,
                    "sheet_code": sc_code,
                    **pd,
                    "source": "pixel_qa",
                })
            audited_sheets.append({
                "discipline": disc,
                "sheet_code": sc_code,
                "title": sc_title,
                "page_1based": page_1,
                "pdf_path": pdf_path,
                "png_path": png_path,
                "pixel_qa": pqa,
            })

    contact_png = os.path.join(png_dir, "dossier_visual_audit_contact.png")
    if audited_sheets:
        compose_contact_sheet(audited_sheets, contact_png)
    else:
        contact_png = ""

    pixel_disc_avg = {
        d: round(sum(vals) / max(1, len(vals)), 2) for d, vals in per_disc_pixel_scores.items()
    }
    pixel_overall = round(
        sum(s["pixel_qa"]["pixel_score_100"] for s in audited_sheets) / max(1, len(audited_sheets)),
        2,
    ) if audited_sheets else 0.0

    vlm_used = False
    vlm_raw_score: float | None = None
    vlm_per_disc: dict[str, float] = {}
    vlm_summary = ""
    vlm_skip_reason = ""
    vlm_prov_used = ""
    vlm_model_used = ""

    if enable_vlm and audited_sheets:
        vlm_payload: dict[str, Any] | None = None
        if vlm_critic_fn is not None:
            vlm_payload = vlm_critic_fn(audited_sheets, contact_png)
            vlm_used = isinstance(vlm_payload, dict)
            vlm_prov_used = "injected_vlm_critic"
            vlm_model_used = "custom"
        else:
            can_vlm, reason, r_prov, r_mid = _can_invoke_live_vlm(provider, model)
            if not can_vlm:
                vlm_skip_reason = reason
            else:
                vlm_prov_used = r_prov
                vlm_model_used = r_mid
                prompt = _build_vlm_sheet_audit_prompt(
                    audited_sheets,
                    contact_png,
                    contact_sheet_only=bool(contact_sheet_only_vlm and not incremental_mode and not target_sheets),
                )
                ok_v, out_v, _dt_v = gauntlet_visual_pilot._run_vlm_cli(
                    prompt,
                    provider=r_prov,
                    model=r_mid,
                    add_dirs=[draw_dir, png_dir],
                    timeout_s=180,
                    role="critic",
                )
                if ok_v and out_v:
                    parsed = gauntlet_visual_pilot._extract_first_json_object(out_v)
                    if isinstance(parsed, dict) and ("overall_visual_score" in parsed or "defects" in parsed):
                        vlm_payload = parsed
                        vlm_used = True
                    else:
                        vlm_skip_reason = "vlm_non_json_output"
                else:
                    vlm_skip_reason = "vlm_cli_failed"

        if isinstance(vlm_payload, dict) and vlm_used:
            if vlm_payload.get("overall_visual_score") is not None:
                vlm_raw_score = max(0.0, min(100.0, float(vlm_payload["overall_visual_score"])))
            for dk, dv in (vlm_payload.get("per_discipline") or {}).items():
                du = str(dk).upper()
                if dv is not None:
                    vlm_per_disc[du] = max(0.0, min(100.0, float(dv)))
            for vd in vlm_payload.get("defects") or []:
                if not isinstance(vd, dict):
                    continue
                all_defects.append({
                    "discipline": str(vd.get("discipline") or "KT").upper(),
                    "sheet_code": str(vd.get("sheet_code") or ""),
                    "severity": str(vd.get("severity") or "warning").lower(),
                    "category": str(vd.get("category") or "visual"),
                    "description": str(vd.get("description") or ""),
                    "suggested_fix": str(vd.get("suggested_fix") or ""),
                    "source": "vlm_critic",
                })
            vlm_summary = str(vlm_payload.get("summary_vi") or "")

    # Merge final visual_score_100: when VLM is active blend 65% VLM + 35% Pixel QA and cap on critical pixel defects
    if vlm_used and vlm_raw_score is not None:
        blended = round(0.65 * vlm_raw_score + 0.35 * pixel_overall, 2)
        has_crit_pixel = any(d.get("source") == "pixel_qa" and d.get("severity") == "critical" for d in all_defects)
        visual_score_100 = min(blended, 45.0) if has_crit_pixel else blended
        final_per_disc = {}
        for d in discs:
            px_s = pixel_disc_avg.get(d, 0.0)
            vl_s = vlm_per_disc.get(d, vlm_raw_score)
            final_per_disc[d] = round(0.65 * vl_s + 0.35 * px_s, 2)
        mode_str = "vlm_plus_pixel"
    else:
        visual_score_100 = pixel_overall
        final_per_disc = pixel_disc_avg
        mode_str = "pixel_qa_only"

    # When incrementally re-auditing only edited disciplines, merge untouched disciplines from previous audit
    if incremental_mode and isinstance(previous_visual_audit, dict):
        edited_set = set(discs)
        merged_sheets = [
            s for s in (previous_visual_audit.get("audited_sheets") or [])
            if str(s.get("discipline") or "").upper() not in edited_set
        ] + audited_sheets
        order_idx = {d: i for i, d in enumerate(("KT", "KC", "MEP", "DT"))}
        merged_sheets.sort(key=lambda s: (order_idx.get(str(s.get("discipline") or "").upper(), 9), int(s.get("page_1based") or 0)))
        audited_sheets = merged_sheets
        if contact_png:
            compose_contact_sheet(audited_sheets, contact_png)
        prev_defects = [
            d for d in (previous_visual_audit.get("defects") or [])
            if str(d.get("discipline") or "").upper() not in edited_set
        ]
        all_defects = prev_defects + all_defects
        merged_per_disc = dict(previous_visual_audit.get("per_discipline") or {})
        merged_per_disc.update(final_per_disc)
        final_per_disc = merged_per_disc
        pixel_overall = round(
            sum(float((s.get("pixel_qa") or {}).get("pixel_score_100") or 0.0) for s in audited_sheets) / max(1, len(audited_sheets)),
            2,
        )
        if final_per_disc:
            visual_score_100 = round(sum(float(v) for v in final_per_disc.values()) / len(final_per_disc), 2)
        vlm_used = bool(vlm_used or previous_visual_audit.get("vlm_used"))
        if vlm_used:
            mode_str = "vlm_plus_pixel"

    crit_count = sum(1 for d in all_defects if d.get("severity") == "critical")
    audit = {
        "ok": crit_count == 0 and visual_score_100 >= 75.0,
        "schema": "ai_architect.dossier_visual_audit.v1",
        "audited_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mode": mode_str,
        "vlm_used": vlm_used,
        "vlm_provider": vlm_prov_used,
        "vlm_model": vlm_model_used,
        "vlm_skip_reason": vlm_skip_reason,
        "pixel_score_100": pixel_overall,
        "vlm_score_100": vlm_raw_score,
        "visual_score_100": visual_score_100,
        "per_discipline": final_per_disc,
        "contact_sheet_png": contact_png,
        "audited_sheets": audited_sheets,
        "defects": all_defects,
        "critical_defect_count": crit_count,
        "summary_vi": vlm_summary or (
            f"Đã soi {len(audited_sheets)} bản vẽ trọng yếu ({mode_str}): Pixel QA {pixel_overall}/100"
            + (f", VLM {vlm_raw_score}/100" if vlm_raw_score is not None else "")
        ),
    }
    audit_path = os.path.join(draw_dir, "dossier_visual_audit.json")
    with open(audit_path, "w", encoding="utf-8") as af:
        json.dump(audit, af, ensure_ascii=False, indent=2)
    audit["report_json_path"] = audit_path
    return audit


__all__ = [
    "KEY_SHEET_KINDS_BY_DISC",
    "PREFERRED_CODES_BY_DISC",
    "compose_contact_sheet",
    "compute_sheet_pixel_qa",
    "rasterize_sheet_page",
    "run_vlm_dossier_visual_audit",
]
