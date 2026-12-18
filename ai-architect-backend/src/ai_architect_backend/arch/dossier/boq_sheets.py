"""BOQ & Preliminary Estimate A3 Landscape Dossier (`DT-00..DT-N`) for AI Architect OpenBIM.

Enforces:
- 100% A3 Landscape (`1190.55 x 841.89 pt`) via `sheet_kit`
- Exact `Decimal` VND parity with `estimate.json["mode_2_detailed_boq_summary"]["known_combined_subtotal_vnd"]`
- Strict `Null != 0` safety (unapproved rebar/piling never coerced to `0 đ`)
- Strict `SOURCES.lock.json` compliance (`[DEMO / TT]` labels, zero fabricated official BXD codes)
- 100% coverage of `boq_lines`, `method_b_resources`, and `procurement_bom` with `DrawBoxLedger` verification
"""
from __future__ import annotations

import datetime
import math
import os
import shutil
from decimal import Decimal
from typing import Any

from reportlab.lib import colors
from reportlab.pdfgen import canvas as pdf_canvas

from ..lib_store import load_norm_display_map, load_sources_lock
from . import sheet_kit as _sk


def _fmt_vnd(val: int | float | Decimal | None) -> str:
    if val is None:
        return "Chờ duyệt KS"
    return f"{int(round(float(val))):,} đ"


def _fmt_qty(val: float | int | None) -> str:
    if val is None:
        return "NULL"
    f = float(val)
    if abs(f - round(f)) < 1e-6:
        return f"{int(round(f)):,}"
    return f"{f:,.2f}"


def _vnd_to_words_vi(amount: int | None) -> str:
    if amount is None or amount < 0:
        return "Chưa chốt (còn hạng mục chờ kỹ sư ký duyệt)"
    if amount == 0:
        return "Không đồng"
    digits = ("không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín")
    units = ("", "nghìn", "triệu", "tỷ", "nghìn tỷ")

    def _read_triple(n: int, full: bool) -> str:
        tr = n // 100
        ch = (n % 100) // 10
        dv = n % 10
        parts: list[str] = []
        if tr > 0 or full:
            parts.append(f"{digits[tr]} trăm")
        if ch > 1:
            parts.append(f"{digits[ch]} mươi")
        elif ch == 1:
            parts.append("mười")
        elif (tr > 0 or full) and dv > 0:
            parts.append("lẻ")
        if dv == 1 and ch > 1:
            parts.append("mốt")
        elif dv == 5 and ch > 0:
            parts.append("lăm")
        elif dv > 0:
            parts.append(digits[dv])
        return " ".join(parts)

    groups: list[int] = []
    cur = int(amount)
    while cur > 0:
        groups.append(cur % 1000)
        cur //= 1000
    out_parts: list[str] = []
    for idx in range(len(groups) - 1, -1, -1):
        val = groups[idx]
        if val == 0:
            continue
        full = idx < len(groups) - 1
        out_parts.append(f"{_read_triple(val, full)} {units[idx]}".strip())
    txt = " ".join(out_parts).strip()
    return (txt[0].upper() + txt[1:] + " đồng") if txt else "Không đồng"


def _paginate_rows(table: _sk.VectorTable, rows: list[dict[str, Any]], y_top: float, y_min: float) -> list[list[dict[str, Any]]]:
    """Split rows into exact page chunks matching `VectorTable.draw_rows_fit` row height math."""
    pages: list[list[dict[str, Any]]] = []
    cur_chunk: list[dict[str, Any]] = []
    cur_y = y_top - 18.0  # table header height
    for raw in rows:
        vals = raw.get("cells") or []
        is_bold = bool(raw.get("bold", False))
        _, row_h = table._prepare_row(vals, is_bold=is_bold)
        if cur_y - row_h < y_min and cur_chunk:
            pages.append(cur_chunk)
            cur_chunk = []
            cur_y = y_top - 18.0
        cur_chunk.append(raw)
        cur_y -= row_h
    if cur_chunk or not pages:
        pages.append(cur_chunk)
    return pages


def _build_detailed_boq_rows(est_data: dict[str, Any]) -> list[dict[str, Any]]:
    boq_lines = list(est_data.get("boq_lines") or [])
    grouped: dict[str, list[dict[str, Any]]] = {}
    group_names: dict[str, str] = {}
    for ln in boq_lines:
        ltr = str(ln.get("wbs_group_letter") or "K")
        grouped.setdefault(ltr, []).append(ln)
        group_names[ltr] = str(ln.get("wbs_group_name_vi") or f"{ltr}. Hạng mục {ln.get('wbs', '')}")

    rows: list[dict[str, Any]] = []
    for ltr in sorted(grouped.keys()):
        g_lines = grouped[ltr]
        g_sub = sum(int(x["line_total_vnd"]) for x in g_lines if x.get("line_total_vnd") is not None)
        has_null = any(x.get("line_total_vnd") is None for x in g_lines)
        if g_sub == 0 and has_null:
            sub_txt = "Chờ duyệt KS (Null != 0)"
        else:
            sub_txt = _fmt_vnd(g_sub) + (" (+ Null)" if has_null else "")
        rows.append({
            "cells": ["", ltr, group_names[ltr], "", "", "Cộng nhóm:", sub_txt, f"{len(g_lines)} công tác"],
            "bg": "#E2E8F0",
            "fg": _sk.Palette.INK,
            "bold": True,
        })
        for ln in g_lines:
            is_null = ln.get("line_total_vnd") is None
            disp_code = str(ln.get("display_norm_code") or f"[DEMO / TT] {ln.get('work_code', '')}")
            qty_s = _fmt_qty(ln.get("qty"))
            up_s = _fmt_vnd(ln.get("unit_price_vnd"))
            tot_s = "Chờ duyệt KS" if is_null else _fmt_vnd(ln.get("line_total_vnd"))
            explain_s = str(ln.get("formula_explain_vi") or ln.get("formula") or "")
            if ln.get("storey_id"):
                explain_s = f"[{ln['storey_id']}] {explain_s}"
            rows.append({
                "cells": [
                    str(ln.get("line_no", "")),
                    disp_code,
                    str(ln.get("description") or ""),
                    str(ln.get("unit") or ""),
                    qty_s,
                    up_s,
                    tot_s,
                    explain_s,
                ],
                "bg": "#FEF2F2" if is_null else None,
                "cell_colors": ({4: _sk.Palette.ACCENT_RED_BRIGHT, 5: _sk.Palette.ACCENT_RED_BRIGHT, 6: _sk.Palette.ACCENT_RED_BRIGHT} if is_null else {}),
            })
    return rows


def _classify_material_group(code: str, category: str = "") -> str:
    u = f"{code} {category}".upper()
    if any(k in u for k in ("REBAR", "STEEL", "THÉP")):
        return "2. THÉP XÂY DỰNG"
    if any(k in u for k in ("DOOR", "WINDOW", "CỬA")):
        return "4. CỬA ĐI – CỬA SỔ"
    if any(k in u for k in ("ELEC", "LIGHT", "WIFI", "CCTV", "ELV", "FIRE", "BACKUP", "ĐÈN", "CÁP")):
        return "5. THIẾT BỊ ĐIỆN & ĐIỆN NHẸ"
    if any(k in u for k in ("SAN-", "SANITARY", "PLUMB", "PPR", "PVC", "SEPTIC", "TANK", "PUMP", "SOLAR", "GREASE", "HVAC")):
        return "6. THIẾT BỊ & PHỤ KIỆN CẤP THOÁT NƯỚC / ĐHKK"
    if any(k in u for k in ("CEMENT", "SAND", "STONE", "READYMIX", "BRICK", "FILM_PLYWOOD", "WATER", "SHORING")):
        return "1. VẬT LIỆU THÔ & CỐP PHA"
    return "3. VẬT LIỆU HOÀN THIỆN & NỘI THẤT"


def _build_principal_materials_rows(est_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Build 100%-covered rows from `method_b_resources` + `procurement_bom` grouped into 6 standard sections."""
    mb_lines = list((est_data.get("method_b_resources") or {}).get("resource_lines") or [])
    bom_lines = list(est_data.get("procurement_bom") or [])
    missing_items = list((est_data.get("mode_2_detailed_boq_summary") or {}).get("missing_or_unapproved_items") or [])
    norm_disp = load_norm_display_map()
    wc_disp = norm_disp.get("work_codes") or {}
    cat_disp = norm_disp.get("catalog_categories") or {}

    buckets: dict[str, list[dict[str, Any]]] = {
        "1. VẬT LIỆU THÔ & CỐP PHA": [],
        "2. THÉP XÂY DỰNG": [],
        "3. VẬT LIỆU HOÀN THIỆN & NỘI THẤT": [],
        "4. CỬA ĐI – CỬA SỔ": [],
        "5. THIẾT BỊ ĐIỆN & ĐIỆN NHẸ": [],
        "6. THIẾT BỊ & PHỤ KIỆN CẤP THOÁT NƯỚC / ĐHKK": [],
    }
    stt = 1
    for rl in mb_lines:
        rc = str(rl.get("resource_code") or "")
        grp = _classify_material_group(rc)
        mfg_hint = "Hòa Phát / Pomina" if "REBAR" in rc.upper() else (
            "Vicem / Hà Tiên / Cát đá địa phương" if grp.startswith("1.") else (
                "Dulux / Jotun / Weber / Tekcom" if grp.startswith("3.") else "Tiêu chuẩn TCVN / NCC địa phương"
            )
        )
        buckets[grp].append({
            "cells": [
                str(stt),
                f"[PP-B] {rc}",
                str(rl.get("name") or rc),
                mfg_hint,
                str(rl.get("purchase_pack_unit") or ""),
                _fmt_qty(rl.get("purchase_qty_rounded")),
                _fmt_vnd(rl.get("unit_price_demo_vnd")),
                f"Định mức ròng: {_fmt_qty(rl.get('consumption_net'))} {rl.get('consumption_unit', '')}",
            ],
        })
        stt += 1

    # Add unapproved structural rebar gate row if still Null != 0
    if any(m.get("work_code") == "STRUCTURAL_REBAR_UNSPECIFIED" for m in missing_items):
        rebar_mfg = (wc_disp.get("REBAR_CB400V_FABRICATED_KG") or {}).get("ref_manufacturers") or "Hòa Phát / Pomina / Việt Nhật"
        buckets["2. THÉP XÂY DỰNG"].append({
            "cells": [
                str(stt),
                "[NULL != 0] REBAR",
                "Cốt thép chịu lực CB400-V / CB240-T (cây 11.7m)",
                rebar_mfg,
                "kg / cây 11.7m",
                "Chờ duyệt KS",
                "Chờ duyệt KS",
                "Chờ Kỹ sư Kết cấu ký duyệt BBS",
            ],
            "bg": "#FEF2F2",
            "cell_colors": {5: _sk.Palette.ACCENT_RED_BRIGHT, 6: _sk.Palette.ACCENT_RED_BRIGHT},
        })
        stt += 1

    for b in bom_lines:
        sku = str(b.get("sku") or "")
        bcat = str(b.get("category") or "").lower()
        grp = _classify_material_group(sku, bcat)
        mfg_hint = (wc_disp.get(sku) or {}).get("ref_manufacturers") or (cat_disp.get(bcat) or {}).get("ref_manufacturers") or "Theo tiêu chuẩn dự án"
        note = str(b.get("bundled_accessories_do_not_double_buy") or "").strip()
        note_s = f"Đã gồm: {note}" if note else f"Nguồn: {b.get('responsibility', 'NCC')}"
        buckets[grp].append({
            "cells": [
                str(stt),
                f"[SKU] {sku}",
                str(b.get("name") or sku),
                mfg_hint,
                str(b.get("unit") or "bộ"),
                _fmt_qty(b.get("total_qty")),
                _fmt_vnd(b.get("unit_price_vnd")),
                note_s,
            ],
        })
        stt += 1

    rows: list[dict[str, Any]] = []
    for grp_title, items in buckets.items():
        if not items:
            continue
        rows.append({
            "cells": ["", grp_title, f"Tổng {len(items)} dòng vật tư / thiết bị trong nhóm", "", "", "", "", ""],
            "bg": "#E2E8F0",
            "fg": _sk.Palette.INK,
            "bold": True,
        })
        rows.extend(items)
    return rows


def _boq_tables(f_reg: str, f_bld: str) -> tuple[_sk.VectorTable, _sk.VectorTable]:
    boq_tbl = _sk.VectorTable(
        [
            _sk.TableColumn("TT", 28.0, "center"),
            _sk.TableColumn("Mã hiệu", 125.0, "left"),
            _sk.TableColumn("Nội dung công việc", 255.0, "left"),
            _sk.TableColumn("ĐV", 42.0, "center"),
            _sk.TableColumn("Khối lượng", 62.0, "right"),
            _sk.TableColumn("Đơn giá (đ)", 78.0, "right"),
            _sk.TableColumn("Thành tiền (đ)", 88.0, "right"),
            _sk.TableColumn("Diễn giải khối lượng", _sk.WORK_W - 678.0, "left"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.8, row_pad_y=2.4, max_lines_per_cell=3,
    )
    mat_tbl = _sk.VectorTable(
        [
            _sk.TableColumn("TT", 28.0, "center"),
            _sk.TableColumn("Nhóm / Mã VT", 125.0, "left"),
            _sk.TableColumn("Tên Vật tư / Thiết bị Chủ yếu", 265.0, "left"),
            _sk.TableColumn("Đơn vị SX tham khảo", 155.0, "left"),
            _sk.TableColumn("ĐV mua", 62.0, "center"),
            _sk.TableColumn("SL đặt mua", 78.0, "right"),
            _sk.TableColumn("Đơn giá (đ)", 78.0, "right"),
            _sk.TableColumn("Ghi chú quy đổi & hao hụt", _sk.WORK_W - 791.0, "left"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.8, row_pad_y=2.4, max_lines_per_cell=2,
    )
    return boq_tbl, mat_tbl


def plan_boq_sheets(
    spec: dict[str, Any] | None,
    qto_data: dict[str, Any],
    est_data: dict[str, Any],
) -> list[dict[str, Any]]:
    """Plan exact dynamic BOQ & Principal Materials pages (`DT-00..DT-NN`)."""
    del spec, qto_data
    from ..drawings_2d import _register_pdf_fonts

    f_reg, f_bld = _register_pdf_fonts()
    boq_tbl, mat_tbl = _boq_tables(f_reg, f_bld)
    boq_rows = _build_detailed_boq_rows(est_data)
    mat_rows = _build_principal_materials_rows(est_data)
    table_y_top = _sk.WORK_Y1 - 24.0
    table_y_min = _sk.WORK_Y0 + 18.0
    boq_chunks = _paginate_rows(boq_tbl, boq_rows, table_y_top, table_y_min)
    mat_chunks = _paginate_rows(mat_tbl, mat_rows, table_y_top, table_y_min)
    total = 2 + len(boq_chunks) + len(mat_chunks)

    items: list[dict[str, Any]] = [
        {"code": "DT-00", "group": "D0", "kind": "DT_COVER_TOC", "title": "BÌA, DANH MỤC & NGUỒN ĐƠN GIÁ (SOURCES.LOCK)", "scale": "Không TL"},
        {"code": "DT-01", "group": "D1", "kind": "DT_SUMMARY_DASHBOARD", "title": "BẢNG TỔNG HỢP DỰ TOÁN SƠ BỘ & KIỂM TRA KHỐI LƯỢNG", "scale": "Bảng / Biểu đồ"},
    ]
    sheet_num = 2
    for idx_b in range(len(boq_chunks)):
        items.append({
            "code": f"DT-{sheet_num:02d}",
            "group": "D2",
            "kind": "DT_DETAILED_BOQ",
            "part_index": idx_b + 1,
            "part_total": len(boq_chunks),
            "title": f"BẢNG DỰ TOÁN CHI TIẾT CÔNG VIỆC (PHẦN {idx_b + 1}/{len(boq_chunks)})",
            "scale": "Bảng tính",
        })
        sheet_num += 1
    for idx_m in range(len(mat_chunks)):
        items.append({
            "code": f"DT-{sheet_num:02d}",
            "group": "D3",
            "kind": "DT_PRINCIPAL_MATERIALS",
            "part_index": idx_m + 1,
            "part_total": len(mat_chunks),
            "title": f"BẢNG VẬT TƯ CHỦ YẾU & MUA SẮM (PHẦN {idx_m + 1}/{len(mat_chunks)})",
            "scale": "Bảng BOM",
        })
        sheet_num += 1

    for idx, it in enumerate(items, start=1):
        it["sheet_index"] = idx
        it["total_sheets"] = total
    return items


def _render_dt01_dashboard(
    c,
    spec: dict[str, Any],
    qto_data: dict[str, Any],
    est_data: dict[str, Any],
    sheet_idx: int,
    total_sheets: int,
    f_reg: str,
    f_bld: str,
    company_dir: str | None = None,
) -> None:
    m1 = est_data["mode_1_quick_contract_m2_reference"]
    m2 = est_data["mode_2_detailed_boq_summary"]
    kpi = est_data.get("sanity_kpi_metrics") or {}
    mkt = est_data.get("market_benchmark_m2") or {}
    areas = qto_data.get("areas") or {}

    meta = _sk.SheetMeta(
        code="DT-01",
        title="BẢNG TỔNG HỢP DỰ TOÁN SƠ BỘ\n& CHỈ TIÊU KIỂM TRA KHỐI LƯỢNG",
        discipline="Dự toán sơ bộ",
        scale_str="Bảng / Biểu đồ",
        sheet_index=sheet_idx,
        total_sheets=total_sheets,
        stage="TK THI CÔNG",
        spec_notes=[
            f"• Nguồn giá: {est_data.get('pricebook_source_id', 'DEMO')}",
            f"• Trạng thái: {est_data.get('pricebook_status', 'DEMO')} (Chưa VAT)",
            f"• Độ phủ: {est_data.get('coverage', {}).get('coverage_pct', 0)}%",
            "• Giữ nguyên luật an toàn Null != 0.",
        ],
        approval_status="PRELIM" if m2.get("final_closed_total_vnd") is None else "APPROVED",
    )
    _sk.draw_unified_title_block(c, spec, meta, f_reg, f_bld, company_dir=company_dir)

    # Top Banner
    top_y = _sk.WORK_Y1
    c.setFillColor(colors.HexColor(_sk.Palette.SURFACE_HEADER))
    c.rect(_sk.WORK_X0, top_y - 20.0, _sk.WORK_W, 20.0, fill=1, stroke=0)
    _sk.draw_text(
        c, _sk.WORK_X0 + 8.0, top_y - 13.5,
        f"I. TỔNG HỢP DỰ TOÁN SƠ BỘ ({est_data.get('project_id', '')})  ·  NGUỒN: {est_data.get('pricebook_source_id', '')} [{est_data.get('pricebook_status', 'DEMO')}]",
        f_bld, 7.6, color_hex="#FFFFFF", region="work", clip_rect=(_sk.WORK_X0, top_y - 20.0, _sk.WORK_X1, top_y),
        max_w=_sk.WORK_W - 16.0, auto_shrink=True,
    )

    lx = _sk.WORK_X0
    lw = 505.0
    rx = lx + lw + 13.0
    rw = _sk.WORK_X1 - rx

    # --- LEFT BLOCK 1: WBS A..K Cost Summary Table ---
    group_totals: dict[str, tuple[str, int, bool]] = {}
    for ln in est_data.get("boq_lines") or []:
        ltr = str(ln.get("wbs_group_letter") or "K")
        gname = str(ln.get("wbs_group_name_vi") or f"{ltr}. Khác")
        prev_n, prev_v, prev_null = group_totals.get(ltr, (gname, 0, False))
        v = int(ln["line_total_vnd"]) if ln.get("line_total_vnd") is not None else 0
        group_totals[ltr] = (prev_n, prev_v + v, prev_null or (ln.get("line_total_vnd") is None))

    wbs_tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Nhóm", 34.0, "center"),
            _sk.TableColumn("Hạng mục Công việc (theo WBS A..K)", 275.0, "left"),
            _sk.TableColumn("Giá trị Đã đủ Dữ liệu", 116.0, "right"),
            _sk.TableColumn("Tỷ trọng", 80.0, "right"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=6.0, row_pad_y=2.2, max_lines_per_cell=1,
    )
    combined_total = int(m2["known_combined_subtotal_vnd"])
    wbs_rows: list[dict[str, Any]] = []
    chart_bars: list[tuple[str, float, str]] = []
    bar_colors = ("#1D4ED8", "#0F766E", "#D97706", "#7C3AED", "#DC2626", "#0284C7", "#059669", "#9333EA", "#EA580C", "#475569", "#334155")
    for idx_g, ltr in enumerate(sorted(group_totals.keys())):
        gname, gval, has_null = group_totals[ltr]
        pct = (gval / max(1, combined_total)) * 100.0 if gval > 0 else 0.0
        val_txt = "Chờ duyệt KS" if (gval == 0 and has_null) else (_fmt_vnd(gval) + (" (+Null)" if has_null else ""))
        wbs_rows.append({
            "cells": [ltr, gname, val_txt, f"{pct:.1f}%"],
            "cell_colors": ({2: _sk.Palette.ACCENT_RED_BRIGHT} if has_null else {}),
        })
        if gval > 0:
            chart_bars.append((gname[:26], pct, bar_colors[idx_g % len(bar_colors)]))

    wbs_rows.append({
        "cells": ["Σ", "TỔNG CỘNG HẠNG MỤC ĐÃ ĐỦ DỮ LIỆU (MODE 2)", _fmt_vnd(combined_total), "100.0%"],
        "bg": "#FEF3C7",
        "fg": "#92400E",
        "bold": True,
    })
    y_after_wbs, _ = wbs_tbl.draw_rows_fit(c, lx, top_y - 26.0, 480.0, wbs_rows)

    # Words & unit rate strip
    words_h = 28.0
    c.setFillColor(colors.HexColor("#EFF6FF"))
    c.setStrokeColor(colors.HexColor("#93C5FD"))
    c.rect(lx, y_after_wbs - words_h - 3.0, lw, words_h, fill=1, stroke=1)
    _sk.draw_text(
        c, lx + 6.0, y_after_wbs - 14.0,
        f"Bằng chữ: {_vnd_to_words_vi(combined_total)}", f_bld, 6.2,
        color_hex="#1E3A8A", region="work", clip_rect=(lx, y_after_wbs - words_h - 3.0, lx + lw, y_after_wbs), max_w=lw - 12.0, auto_shrink=True,
    )
    _sk.draw_text(
        c, lx + 6.0, y_after_wbs - 26.0,
        f"Đơn giá tạm tính / m² sàn GFA: {_fmt_vnd(kpi.get('cost_per_m2_vnd'))}/m² (Chưa gồm VAT, Chi phí chung 6%, Dự phòng 5%)",
        f_reg, 5.9, color_hex="#1E3A8A", region="work", clip_rect=(lx, y_after_wbs - words_h - 3.0, lx + lw, y_after_wbs), max_w=lw - 12.0, auto_shrink=True,
    )

    # --- LEFT BLOCK 2: Engineering Sanity Checks (with Market Reference Subtitle & Null != 0) ---
    y_kpi_top = y_after_wbs - words_h - 10.0
    c.setFillColor(colors.HexColor("#0F766E"))
    c.rect(lx, y_kpi_top - 16.0, lw, 16.0, fill=1, stroke=0)
    _sk.draw_text(
        c, lx + 6.0, y_kpi_top - 11.5,
        "II. CHỈ TIÊU KIỂM TRA KHỐI LƯỢNG (ENGINEERING SANITY CHECKS)",
        f_bld, 6.6, color_hex="#FFFFFF", region="work", clip_rect=(lx, y_kpi_top - 16.0, lx + lw, y_kpi_top),
    )
    _sk.draw_text(
        c, lx + 4.0, y_kpi_top - 26.0,
        str(kpi.get("benchmark_subtitle") or "Ngưỡng tham khảo thông lệ thị trường nhà ở dân dụng (không phải quy chuẩn pháp lý bắt buộc)"),
        f_reg, 5.6, color_hex=_sk.Palette.INK_MUTED, region="work", clip_rect=(lx, y_kpi_top - 30.0, lx + lw, y_kpi_top - 16.0), max_w=lw - 8.0, auto_shrink=True,
    )
    kpi_tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Chỉ tiêu Kiểm tra", 185.0, "left"),
            _sk.TableColumn("Giá trị Hồ sơ", 118.0, "right"),
            _sk.TableColumn("Ngưỡng tham khảo", 102.0, "center"),
            _sk.TableColumn("Đánh giá / Trạng thái", 100.0, "center"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.8, row_pad_y=2.0, max_lines_per_cell=1,
    )
    conc_m2 = float(kpi.get("concrete_m3_per_m2") or 0.0)
    rebar_app = bool(kpi.get("rebar_approved"))
    cost_m_m2 = float(kpi.get("cost_per_m2_vnd") or 0) / 1e6
    kpi_rows_tbl = [
        {"cells": ["Bê tông kết cấu / m² sàn GFA", f"{conc_m2:.3f} m³/m²", "0.25 - 0.45 m³/m²", "Hợp lý" if 0.20 <= conc_m2 <= 0.55 else "Kiểm tra lại"]},
        {
            "cells": [
                "Hàm lượng cốt thép / m³ bê tông",
                f"{kpi.get('rebar_kg_per_m3_concrete', 0)} kg/m³" if rebar_app else "Chờ duyệt KS (Null != 0)",
                "80 - 130 kg/m³",
                "Đã duyệt KS" if rebar_app else "Null != 0",
            ],
            "cell_colors": ({} if rebar_app else {1: _sk.Palette.ACCENT_RED_BRIGHT, 3: _sk.Palette.ACCENT_RED_BRIGHT}),
        },
        {
            "cells": [
                "Cốt thép bình quân / m² sàn GFA",
                f"{kpi.get('rebar_kg_per_m2_floor', 0)} kg/m²" if rebar_app else "Chờ duyệt KS (Null != 0)",
                "25 - 50 kg/m²",
                "Đã duyệt KS" if rebar_app else "Null != 0",
            ],
            "cell_colors": ({} if rebar_app else {1: _sk.Palette.ACCENT_RED_BRIGHT, 3: _sk.Palette.ACCENT_RED_BRIGHT}),
        },
        {"cells": ["Suất đầu tư đã đủ dữ liệu / m² GFA", f"{cost_m_m2:.2f} triệu đ/m²", "5.5 - 9.5 triệu/m²", "Tham khảo DEMO"]},
    ]
    y_after_kpi, _ = kpi_tbl.draw_rows_fit(c, lx, y_kpi_top - 30.0, 220.0, kpi_rows_tbl)
    p_note = kpi.get("prelim_rebar_note")
    if not p_note and not rebar_app and isinstance(spec.get("prelim_rebar_bbs"), dict):
        prb = spec["prelim_rebar_bbs"]
        if float(prb.get("total_mass_kg_prelim") or 0.0) > 0:
            p_note = {
                "prelim_kg_per_m3": prb.get("steel_ratio_kg_m3_prelim", 0),
                "prelim_kg": prb.get("total_mass_kg_prelim", 0),
                "disclaimer": "chỉ tham khảo kỹ thuật, TUYỆT ĐỐI KHÔNG cộng vào tổng tiền dự toán",
            }
    if isinstance(p_note, dict):
        _sk.draw_text(
            c, lx + 4.0, y_after_kpi - 10.0,
            f"(Ước tính sơ bộ TCVN 5574: ~{p_note.get('prelim_kg_per_m3')} kg/m³ ({p_note.get('prelim_kg')} kg) — {p_note.get('disclaimer')})",
            f_reg, 5.4, color_hex=_sk.Palette.ACCENT_AMBER, region="work", clip_rect=(lx, y_after_kpi - 14.0, lx + lw, y_after_kpi), max_w=lw - 8.0, auto_shrink=True,
        )
        y_after_kpi -= 13.0

    # --- LEFT BLOCK 3: 3-Tier Comparison + Market Benchmark ---
    y_tier_top = y_after_kpi - 8.0
    tier_tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Gói Vật tư Hoàn thiện (Chế độ 2)", 245.0, "left"),
            _sk.TableColumn("BH", 45.0, "center"),
            _sk.TableColumn("Tổng tạm tính (đ)", 110.0, "right"),
            _sk.TableColumn("Chênh lệch vs Standard", 105.0, "right"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.8, row_pad_y=2.0, max_lines_per_cell=1,
    )
    tier_rows = [
        {
            "cells": [
                str(t.get("label") or t.get("tier_id", "")),
                f"{t.get('warranty_months', 12)} th",
                _fmt_vnd(t.get("known_subtotal_vnd")),
                f"{int(t.get('delta_vs_standard_vnd') or 0):+,} đ",
            ],
            "bold": (t.get("tier_id") == "standard"),
        }
        for t in (est_data.get("material_tiers_comparison") or [])
    ]
    y_after_tiers, _ = tier_tbl.draw_rows_fit(c, lx, y_tier_top, 110.0, tier_rows)

    # Market Mode 1 quick reference + Equivalent Area + Indirect Cost Waterfall box at bottom left
    y_mkt_top = y_after_tiers - 8.0
    mkt_h = max(48.0, y_mkt_top - (_sk.WORK_Y0 + 6.0))
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.rect(lx, y_mkt_top - mkt_h, lw, mkt_h, fill=1, stroke=1)
    mkt_clip = (lx, y_mkt_top - mkt_h, lx + lw, y_mkt_top)
    _sk.draw_text(
        c, lx + 6.0, y_mkt_top - 12.0,
        f"III. ĐỐI CHIẾU SUẤT ĐẦU TƯ / M² QUY ĐỔI & THAM CHIẾU CHI PHÍ GIÁN TIẾP (KHÔNG CỘNG CHUNG MODE 2)",
        f_bld, 6.0, color_hex=_sk.Palette.INK, region="work", clip_rect=mkt_clip, max_w=lw - 12.0, auto_shrink=True,
    )
    _sk.draw_text(
        c, lx + 6.0, y_mkt_top - 24.5,
        f"• Diện tích quy đổi hợp đồng: {m1['contract_equivalent_m2']:.2f} m² × {m1['rate_vnd_per_m2']:,} đ/m² = {_fmt_vnd(m1['quick_reference_total_vnd'])}",
        f_bld, 5.9, color_hex=_sk.Palette.ACCENT_BLUE, region="work", clip_rect=mkt_clip, max_w=lw - 12.0, auto_shrink=True,
    )
    eq_b = areas.get("contract_equivalent_breakdown_m2") or {}
    y_cur = y_mkt_top - 36.0
    if eq_b and y_cur >= y_mkt_top - mkt_h + 6.0:
        eq_str = (
            f"• Chi tiết quy đổi: Sàn {float(eq_b.get('indoor_floors_equiv_m2') or 0):.1f} + "
            f"Móng {float(eq_b.get('foundation_equiv_m2') or 0):.1f} + "
            f"Mái {float(eq_b.get('roof_equiv_m2') or 0):.1f} + "
            f"Sân/Ban công {float(eq_b.get('terrace_equiv_m2') or 0) + float(eq_b.get('courtyard_equiv_m2') or 0):.1f} "
            f"= {float(eq_b.get('total_contract_equiv_m2') or m1['contract_equivalent_m2']):.2f} m²"
        )
        _sk.draw_text(
            c, lx + 10.0, y_cur, eq_str, f_reg, 5.5,
            color_hex=_sk.Palette.INK, region="work", clip_rect=mkt_clip, max_w=lw - 16.0, auto_shrink=True,
        )
        y_cur -= 11.5

    if y_cur >= y_mkt_top - mkt_h + 6.0:
        base_dec = Decimal(str(combined_total))
        cpc_vnd = int((base_dec * Decimal("0.06")).quantize(Decimal("1")))
        tn_vnd = int((base_dec * Decimal("0.05")).quantize(Decimal("1")))
        dp_vnd = int((base_dec * Decimal("0.05")).quantize(Decimal("1")))
        gt_tot = combined_total + cpc_vnd + tn_vnd + dp_vnd
        ind_str = (
            f"• Tham chiếu gián tiếp (TT): CP chung 6% ({_fmt_vnd(cpc_vnd)}) + "
            f"Thu nhập 5% ({_fmt_vnd(tn_vnd)}) + Dự phòng 5% ({_fmt_vnd(dp_vnd)}) = {_fmt_vnd(gt_tot)}"
        )
        _sk.draw_text(
            c, lx + 10.0, y_cur, ind_str, f_reg, 5.4,
            color_hex=_sk.Palette.ACCENT_TEAL, region="work", clip_rect=mkt_clip, max_w=lw - 16.0, auto_shrink=True,
        )
        y_cur -= 11.5

    ref_tiers = mkt.get("reference_tiers_vnd_m2") or []
    for ri, rt in enumerate(ref_tiers[:3]):
        if y_cur < y_mkt_top - mkt_h + 4.0:
            break
        _sk.draw_text(
            c, lx + 10.0, y_cur,
            f"• {rt['name']}: {rt['range']}", f_reg, 5.5,
            color_hex=_sk.Palette.INK_MUTED, region="work", clip_rect=mkt_clip, max_w=lw - 16.0, auto_shrink=True,
        )
        y_cur -= 11.0

    # --- RIGHT BLOCK 4: Cost Structure Horizontal Bar Chart ---
    chart = _sk.HorizontalBarChart(f_reg, f_bld)
    chart_h = 240.0
    chart.draw(c, rx, top_y - 26.0, rw, chart_h, "IV. CƠ CẤU CHI PHÍ TRỰC TIẾP (%)", chart_bars[:10])

    # --- RIGHT BLOCK 5: Storey Floor Areas Table ---
    y_area_top = top_y - 26.0 - chart_h - 10.0
    area_tbl = _sk.VectorTable(
        [
            _sk.TableColumn("Tầng", 58.0, "center"),
            _sk.TableColumn("Tên tầng / Hạng mục diện tích", 200.0, "left"),
            _sk.TableColumn("Sàn GFA (m²)", 90.0, "right"),
            _sk.TableColumn("Thông thủy (m²)", 91.95, "right"),
        ],
        font_reg=f_reg, font_bld=f_bld, font_size=5.8, row_pad_y=2.0, max_lines_per_cell=1,
    )
    area_rows = [
        {
            "cells": [
                str(sa.get("storey_id", "")),
                str(sa.get("name", sa.get("storey_id", ""))),
                f"{float(sa.get('gross_floor_m2') or sa.get('gfa_m2') or 0.0):.2f}",
                f"{float(sa.get('net_indoor_m2') or sa.get('nfa_m2') or 0.0):.2f}",
            ]
        }
        for sa in (areas.get("storeys") or areas.get("storey_areas") or [])
    ]
    area_rows.append({
        "cells": [
            "TỔNG",
            f"Mật độ XD: {float(areas.get('building_density_pct') or 0.0):.1f}% · Quy đổi: {float((areas.get('contract_equivalent_breakdown_m2') or {}).get('total_contract_equiv_m2') or 0.0):.1f} m²",
            f"{float(areas.get('gross_floor_area_m2') or 0.0):.2f}",
            f"{float(areas.get('net_usable_indoor_m2') or 0.0):.2f}",
        ],
        "bg": "#EFF6FF",
        "bold": True,
    })
    y_after_area, _ = area_tbl.draw_rows_fit(c, rx, y_area_top, 260.0, area_rows)

    # --- RIGHT BLOCK 6: Transparency & Null != 0 Box ---
    miss_items = list(m2.get("missing_or_unapproved_items") or [])
    y_miss_top = y_after_area - 10.0
    miss_h = max(60.0, y_miss_top - (_sk.WORK_Y0 + 6.0))
    c.setFillColor(colors.HexColor("#FEF2F2" if miss_items else "#ECFDF5"))
    c.setStrokeColor(colors.HexColor("#DC2626" if miss_items else "#16A34A"))
    c.rect(rx, y_miss_top - miss_h, rw, miss_h, fill=1, stroke=1)
    miss_clip = (rx, y_miss_top - miss_h, rx + rw, y_miss_top)
    _sk.draw_text(
        c, rx + 7.0, y_miss_top - 13.0,
        f"V. MINH BẠCH PHÁP LÝ & CỔNG AN TOÀN NULL != 0 ({len(miss_items)} CỔNG CHỜ DUYỆT)",
        f_bld, 6.4, color_hex="#991B1B" if miss_items else "#166534", region="work", clip_rect=miss_clip, max_w=rw - 14.0, auto_shrink=True,
    )
    notes_r6: list[str] = []
    for mi in miss_items:
        notes_r6.append(f"• [{mi['work_code']}] {mi['description']} -> CHỜ DUYỆT KS (Null != 0)")
    notes_r6.extend([
        "• Không sử dụng hoặc suy diễn mã định mức BXD chưa nạp từ SOURCES.lock.json.",
        "• Mọi dòng thuộc base_norms_vn.json giữ nhãn minh bạch [DEMO / TT].",
        "• Đã trừ giao cắt tường/cột/cầu thang & ô mở cửa theo OpenBIM QTO.",
    ])
    ny = y_miss_top - 26.0
    for nt in notes_r6:
        for wl in _sk.wrap_text_exact(nt, f_reg, 5.7, rw - 16.0, max_lines=2):
            if ny < y_miss_top - miss_h + 6.0:
                break
            _sk.draw_text(c, rx + 7.0, ny, wl, f_reg, 5.7, color_hex="#0F172A", region="work", clip_rect=miss_clip)
            ny -= 10.5

    c.showPage()


def generate_boq_dossier_pdf(
    qto_data: dict[str, Any],
    est_data: dict[str, Any],
    out_pdf_path: str,
    spec: dict[str, Any] | None = None,
    *,
    copy_to_drawings_path: str | None = None,
    company_dir: str | None = None,
) -> dict[str, Any]:
    """Generate full A3 Landscape BOQ Dossier (`DT-00..DT-N`) at `out_pdf_path` and optional drawings copy."""
    from ..drawings_2d import _register_pdf_fonts

    os.makedirs(os.path.dirname(os.path.abspath(out_pdf_path)), exist_ok=True)
    f_reg, f_bld = _register_pdf_fonts()
    pmeta = est_data.get("project_meta") or {}
    if spec:
        work_spec = dict(spec)
    else:
        st_cnt = max(1, int(pmeta.get("storey_count") or 1))
        work_spec = {
            "project_id": est_data.get("project_id", "ARCH-001"),
            "name": pmeta.get("name") or est_data.get("project_id", "CÔNG TRÌNH"),
            "owner": pmeta.get("owner") or "Chủ đầu tư OpenBIM",
            "site": pmeta.get("site") or {"width_mm": 5000, "depth_mm": 15000, "address": "Việt Nam"},
            "storeys": [{"id": f"F{i}", "is_roof": False} for i in range(1, st_cnt + 1)],
            "revision": pmeta.get("revision") or "rev1",
        }

    # Prepare paginated Detailed BOQ & Principal Materials tables beforehand so `X/N` & `DT-00` TOC are exact
    boq_tbl, mat_tbl = _boq_tables(f_reg, f_bld)

    boq_rows = _build_detailed_boq_rows(est_data)
    mat_rows = _build_principal_materials_rows(est_data)
    table_y_top = _sk.WORK_Y1 - 24.0
    table_y_min = _sk.WORK_Y0 + 18.0
    boq_chunks = _paginate_rows(boq_tbl, boq_rows, table_y_top, table_y_min)
    mat_chunks = _paginate_rows(mat_tbl, mat_rows, table_y_top, table_y_min)

    total_sheets = 2 + len(boq_chunks) + len(mat_chunks)
    toc_rows: list[tuple[str, str]] = [
        ("DT-00", "BÌA, DANH MỤC & NGUỒN ĐƠN GIÁ (SOURCES.LOCK)"),
        ("DT-01", "BẢNG TỔNG HỢP DỰ TOÁN SƠ BỘ & KIỂM TRA KHỐI LƯỢNG"),
    ]
    sheet_num = 2
    for idx_b in range(len(boq_chunks)):
        toc_rows.append((f"DT-{sheet_num:02d}", f"BẢNG DỰ TOÁN CHI TIẾT CÔNG VIỆC (PHẦN {idx_b + 1}/{len(boq_chunks)})"))
        sheet_num += 1
    for idx_m in range(len(mat_chunks)):
        toc_rows.append((f"DT-{sheet_num:02d}", f"BẢNG VẬT TƯ CHỦ YẾU & MUA SẮM (PHẦN {idx_m + 1}/{len(mat_chunks)})"))
        sheet_num += 1

    c = pdf_canvas.Canvas(out_pdf_path, pagesize=_sk.A3_LANDSCAPE)
    ledger = _sk.attach_ledger(c)

    # DT-00 Cover + SOURCES.lock.json notice
    _sk.draw_section_cover_sheet_unified(
        c, work_spec, "DT-00", "PHẦN DỰ TOÁN SƠ BỘ & VẬT TƯ CHỦ YẾU",
        toc_rows, f_reg, f_bld, show_page=False, sheet_index=1, total_sheets=total_sheets,
        subtitle=f"Nguồn đơn giá: {est_data.get('pricebook_source_id')} [{est_data.get('pricebook_status')}] · Tuân thủ Decimal VND & Null != 0",
        company_dir=company_dir,
    )
    # Add SOURCES.lock.json transparency card in upper open half of DT-00
    sources_doc = load_sources_lock()
    src_list = sources_doc.get("sources") or []
    sx, sy_top, sw = _sk.FRAME_X0 + 24.0, _sk.FRAME_Y1 - 62.0, _sk.FRAME_W - 48.0
    sh_card = 128.0
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#334155"))
    c.rect(sx, sy_top - sh_card, sw, sh_card, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(sx, sy_top - 20.0, sw, 20.0, fill=1, stroke=0)
    _sk.draw_text(c, sx + 8.0, sy_top - 13.5, "CƠ SỞ PHÁP LÝ & TRẠNG THÁI NGUỒN ĐỊNH MỨC (SOURCES.LOCK.JSON)", f_bld, 7.6, color_hex="#FFFFFF", region="cover", clip_rect=(sx, sy_top - 20.0, sx + sw, sy_top))
    for si, src_it in enumerate(src_list[:5]):
        _sk.draw_text(
            c, sx + 10.0, sy_top - 35.0 - si * 17.0,
            f"• [{src_it.get('source_id')}] {src_it.get('title')}  —  Trạng thái: {src_it.get('review_state')}",
            f_reg, 6.6, color_hex="#0F172A", region="cover", clip_rect=(sx, sy_top - sh_card, sx + sw, sy_top - 20.0), max_w=sw - 20.0, auto_shrink=True,
        )
    c.showPage()

    # DT-01 Dashboard
    _render_dt01_dashboard(c, work_spec, qto_data, est_data, 2, total_sheets, f_reg, f_bld, company_dir=company_dir)

    # DT-02.. Detailed BOQ pages
    m2 = est_data["mode_2_detailed_boq_summary"]
    cur_idx = 3
    for idx_b, chunk in enumerate(boq_chunks):
        scode = f"DT-{cur_idx - 1:02d}"
        meta_b = _sk.SheetMeta(
            code=scode,
            title=f"BẢNG DỰ TOÁN CHI TIẾT CÔNG VIỆC\n(TRANG {idx_b + 1}/{len(boq_chunks)})",
            discipline="Dự toán sơ bộ",
            scale_str="Bảng tính",
            sheet_index=cur_idx,
            total_sheets=total_sheets,
            stage="TK THI CÔNG",
            spec_notes=[
                "• Mã hiệu gắn [DEMO / TT] theo SOURCES.lock.",
                "• Khối lượng truy xuất từ OpenBIM QTO.",
                "• Dòng NULL giữ nguyên Chờ duyệt KS.",
            ],
            approval_status="PRELIM" if m2.get("final_closed_total_vnd") is None else "APPROVED",
        )
        _sk.draw_unified_title_block(c, work_spec, meta_b, f_reg, f_bld, company_dir=company_dir)
        c.setFillColor(colors.HexColor("#1E293B"))
        c.rect(_sk.WORK_X0, _sk.WORK_Y1 - 18.0, _sk.WORK_W, 18.0, fill=1, stroke=0)
        _sk.draw_text(
            c, _sk.WORK_X0 + 8.0, _sk.WORK_Y1 - 12.0,
            f"BẢNG DỰ TOÁN CHI TIẾT (TỔNG {len(est_data.get('boq_lines') or [])} DÒNG CÔNG TÁC — PHẦN {idx_b + 1}/{len(boq_chunks)})",
            f_bld, 7.2, color_hex="#FFFFFF", region="work", clip_rect=(_sk.WORK_X0, _sk.WORK_Y1 - 18.0, _sk.WORK_X1, _sk.WORK_Y1),
        )
        boq_tbl.draw_rows_fit(c, _sk.WORK_X0, table_y_top, table_y_min, chunk)
        _sk.draw_text(
            c, _sk.WORK_X0, _sk.WORK_Y0 + 3.0,
            f"Ghi chú: Giá trị cộng dồn đã đủ dữ liệu toàn bộ công trình = {_fmt_vnd(m2['known_combined_subtotal_vnd'])} (Chưa gồm VAT).",
            f_reg, 6.2, color_hex=_sk.Palette.INK_MUTED, region="work",
        )
        c.showPage()
        cur_idx += 1

    # DT-.. Principal Materials & Procurement BOM
    for idx_m, chunk in enumerate(mat_chunks):
        scode = f"DT-{cur_idx - 1:02d}"
        meta_m = _sk.SheetMeta(
            code=scode,
            title=f"BẢNG VẬT TƯ CHỦ YẾU & MUA SẮM\n(TRANG {idx_m + 1}/{len(mat_chunks)})",
            discipline="Dự toán sơ bộ",
            scale_str="Bảng BOM",
            sheet_index=cur_idx,
            total_sheets=total_sheets,
            stage="TK THI CÔNG",
            spec_notes=[
                "• Phương pháp B + BOM thiết bị SKU.",
                "• Đã quy đổi bao 50kg / thùng 18L / viên.",
                "• Hãng SX tham khảo theo gói vật tư.",
            ],
            approval_status="PRELIM" if m2.get("final_closed_total_vnd") is None else "APPROVED",
        )
        _sk.draw_unified_title_block(c, work_spec, meta_m, f_reg, f_bld, company_dir=company_dir)
        c.setFillColor(colors.HexColor("#0F766E"))
        c.rect(_sk.WORK_X0, _sk.WORK_Y1 - 18.0, _sk.WORK_W, 18.0, fill=1, stroke=0)
        _sk.draw_text(
            c, _sk.WORK_X0 + 8.0, _sk.WORK_Y1 - 12.0,
            f"BẢNG TỔNG HỢP VẬT TƯ CHỦ YẾU & MUA SẮM CÔNG TRÌNH (PHẦN {idx_m + 1}/{len(mat_chunks)})",
            f_bld, 7.2, color_hex="#FFFFFF", region="work", clip_rect=(_sk.WORK_X0, _sk.WORK_Y1 - 18.0, _sk.WORK_X1, _sk.WORK_Y1),
        )
        mat_tbl.draw_rows_fit(c, _sk.WORK_X0, table_y_top, table_y_min, chunk)
        _sk.draw_text(
            c, _sk.WORK_X0, _sk.WORK_Y0 + 3.0,
            "Ghi chú: Vật tư Phương pháp B là tham chiếu mua sắm tách biệt, KHÔNG cộng trùng vào đơn giá trọn gói Chế độ 2.",
            f_reg, 6.2, color_hex=_sk.Palette.INK_MUTED, region="work",
        )
        c.showPage()
        cur_idx += 1

    c.save()

    if copy_to_drawings_path:
        os.makedirs(os.path.dirname(os.path.abspath(copy_to_drawings_path)), exist_ok=True)
        shutil.copyfile(out_pdf_path, copy_to_drawings_path)

    plan_items = plan_boq_sheets(work_spec, qto_data, est_data)
    return {
        "pdf_path": out_pdf_path,
        "copy_path": copy_to_drawings_path,
        "sheet_count": total_sheets,
        "sheet_codes": [r[0] for r in toc_rows],
        "sheet_plan": plan_items,
        "ledger": ledger,
        "ledger_audit": ledger.audit_all(),
    }


__all__ = [
    "generate_boq_dossier_pdf",
    "plan_boq_sheets",
]
