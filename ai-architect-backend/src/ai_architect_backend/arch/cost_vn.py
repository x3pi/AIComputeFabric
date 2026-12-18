"""4-Layer Cost Estimation (`Decimal` VND), `Scope Ledger`, `Null != 0` & Excel/CSV Exporters."""
import csv
from datetime import date
import re
from decimal import Decimal, ROUND_HALF_UP
import json
import os
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from .estimate_pdf import export_estimate_pdf
from .lib_store import load_catalog, load_norm_display_map, load_norms_and_prices
from .material_tiers import MATERIAL_TIER_PROFILES, compare_material_tiers, compute_method_b_resources
from .qto_engine import compute_golden_demo_qto_and_cost, compute_project_qto
from .rebar_bbs import csv_safe_cell, export_bbs_csv
from .spec_schema import is_golden_demo_fixture


def _dec(v) -> Decimal:
    return Decimal(str(v))


def estimate_project_cost(spec: dict, qto_data: dict = None, pricebook_path: str = None, company_dir: str = None) -> dict:
    """Compute both independent estimate modes:
      1. Quick Contract-Equivalent m² Estimate (`quick_m2_estimate`, independent reference).
      2. Detailed WBS BOQ + Procurement BOM (`detailed_boq`, enforcing `Scope Ledger` & `Null != 0`).
    """
    if is_golden_demo_fixture(spec):
        return qto_data or compute_golden_demo_qto_and_cost(spec)

    if qto_data is None:
        qto_data = compute_project_qto(spec, company_dir=company_dir, pricebook_path=pricebook_path)

    cat = load_catalog(company_dir)["items"]
    norms = load_norms_and_prices(pricebook_path)
    norm_disp_map = load_norm_display_map()
    wc_disp = norm_disp_map.get("work_codes") or {}
    cat_disp = norm_disp_map.get("catalog_categories") or {}
    factors = norms["area_contract_factors"]
    wall_asms = norms["wall_assemblies"]
    work_rates = norms["work_rates_vnd"]

    # Check quote staleness
    eff_to = str(norms.get("effective_to") or "2099-12-31")
    is_stale = eff_to < date.today().isoformat()
    pricebook_status = "STALE" if is_stale else str(norms.get("status") or "DEMO")

    # Mode 1: Quick Contract-Equivalent m2 (strictly separate!)
    eq_m2 = _dec(qto_data["areas"]["contract_equivalent_breakdown_m2"]["total_contract_equiv_m2"])
    rate_m2 = _dec(factors["quick_turnkey_rate_vnd_per_m2"])
    quick_total_vnd = int((eq_m2 * rate_m2).quantize(Decimal("1"), rounding=ROUND_HALF_UP))

    # Resolve unit price lookup table with Scope Ledger tags
    price_lookup = {}
    for k, asm in wall_asms.items():
        price_lookup[k] = {
            "unit": "m2",
            "unit_price_vnd": asm["work_unit_price_vnd_m2"],
            "scope_responsibility": "contractor_turnkey",
            "price_basis": "work_installed",
        }
    for k, wr in work_rates.items():
        price_lookup[k] = {
            "unit": wr["unit"],
            "unit_price_vnd": wr["price_vnd"],
            "scope_responsibility": "contractor_turnkey",
            "price_basis": wr["scope"],
        }
    for sku, item in cat.items():
        resp = "owner_loose_furniture" if item.get("scope_default") == "owner_loose_furniture" else "contractor_or_owner_supply"
        price_lookup[sku] = {
            "unit": item.get("unit", "bộ"),
            "unit_price_vnd": (work_rates[sku].get("price_vnd") if (sku in set(norms.get("_user_priced_keys") or []) and isinstance(work_rates.get(sku), dict) and work_rates[sku].get("price_vnd") is not None) else item.get("price_vnd_demo")),
            "scope_responsibility": resp,
            "price_basis": "supply_and_install",
            "bundled_accessories": item.get("bundled_accessories", []),
        }

    # Mode 2: Detailed WBS BOQ lines + Scope Ledger deduplication
    boq_lines = []
    missing_lines = []
    known_construction_vnd = Decimal("0")
    known_loose_furniture_vnd = Decimal("0")
    by_wbs = {}
    scope_ledger_keys = set()

    active_tier = str(spec.get("material_tier") or "standard").lower()
    if active_tier not in MATERIAL_TIER_PROFILES:
        active_tier = "standard"
    tier_prof = MATERIAL_TIER_PROFILES[active_tier]

    for idx, rec in enumerate(qto_data["qto_records"], start=1):
        ledger_key = (rec["element_id"], rec["work_code"])
        if ledger_key in scope_ledger_keys:
            raise ValueError(f"Scope Ledger violation: duplicate charge on {ledger_key}")
        scope_ledger_keys.add(ledger_key)

        wc = rec["work_code"]
        pinfo = price_lookup.get(wc, {"unit": rec["unit"], "unit_price_vnd": None, "scope_responsibility": "unspecified", "price_basis": "unknown"})
        if pinfo["unit"] != rec["unit"]:
            raise ValueError(f"Unit mismatch on {wc}: QTO has {rec['unit']} vs Pricebook {pinfo['unit']}")

        qty = rec["qty"]
        base_uprice = pinfo["unit_price_vnd"]
        if base_uprice is not None and rec.get("price_factor") is not None:
            base_uprice = int((_dec(base_uprice) * _dec(rec["price_factor"])).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if qty is None or base_uprice is None:
            uprice = base_uprice
            line_total = None
            base_line_total = None
            missing_lines.append({
                "line_no": idx,
                "element_id": rec["element_id"],
                "work_code": wc,
                "description": rec["description"],
                "reason": rec.get("formula", "MISSING_UNIT_PRICE"),
            })
        else:
            base_line_total = int((_dec(qty) * _dec(base_uprice)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            if rec["wbs"] in ("01_FOUNDATION_AND_REBAR_GATE", "02_STRUCTURE"):
                mult = Decimal("1")
            elif rec["wbs"] in ("05_DOORS_FACADE", "06_SANITARY_MEP_KITCHEN", "07_LOOSE_INTERIOR"):
                mult = _dec(tier_prof["sku_multiplier"])
            else:
                mult = _dec(tier_prof["finish_rate_multiplier"])
            uprice = int((_dec(base_uprice) * mult).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            line_dec = (_dec(qty) * _dec(uprice)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
            line_total = int(line_dec)
            if pinfo["scope_responsibility"] == "owner_loose_furniture":
                known_loose_furniture_vnd += line_dec
            else:
                known_construction_vnd += line_dec
            by_wbs[rec["wbs"]] = int(_dec(by_wbs.get(rec["wbs"], 0)) + line_dec)

        disp_info = wc_disp.get(wc)
        if disp_info is None and wc in cat:
            c_cat = str(cat[wc].get("category") or "").lower()
            base_cat_meta = cat_disp.get(c_cat) or {}
            disp_info = {
                "display_code": f"{base_cat_meta.get('display_code_prefix', '[DEMO / CAT]')} {wc}",
                "source_id": base_cat_meta.get("source_id", norms["source_id"]),
                "review_state": base_cat_meta.get("review_state", "DEMO_FIXTURE"),
                "wbs_group_letter": base_cat_meta.get("wbs_group_letter", "K"),
                "wbs_group_name_vi": base_cat_meta.get("wbs_group_name_vi", "K. Thiết bị & Vật tư"),
                "waste_pct": base_cat_meta.get("waste_pct", 0.0),
                "unit_pack": base_cat_meta.get("unit_pack", rec["unit"]),
                "ref_manufacturers": base_cat_meta.get("ref_manufacturers", "Theo tiêu chuẩn dự án"),
                "sanity_kpi_group": base_cat_meta.get("sanity_kpi_group", "other"),
            }
        if disp_info is None:
            disp_info = {
                "display_code": f"[DEMO / TT] {wc}",
                "source_id": norms["source_id"],
                "review_state": "DEMO_FIXTURE",
                "wbs_group_letter": "K",
                "wbs_group_name_vi": "K. Hạng mục khác",
                "waste_pct": 0.0,
                "unit_pack": rec["unit"],
                "ref_manufacturers": "Theo hồ sơ kỹ thuật",
                "sanity_kpi_group": "other",
            }
        formula_raw = str(rec.get("formula") or "").strip()
        qty_disp = f"{qty}" if qty is not None else "NULL (Chờ duyệt KS)"
        formula_vi = f"{formula_raw} => {qty_disp} {rec['unit']}" if formula_raw else f"{qty_disp} {rec['unit']}"

        boq_lines.append({
            "line_no": idx,
            "wbs": rec["wbs"],
            "wbs_group_letter": disp_info["wbs_group_letter"],
            "wbs_group_name_vi": disp_info["wbs_group_name_vi"],
            "storey_id": rec["storey_id"],
            "element_id": rec["element_id"],
            "ifc_guid": rec["ifc_guid"],
            "work_code": wc,
            "display_norm_code": disp_info["display_code"],
            "norm_review_state": disp_info["review_state"],
            "ref_manufacturers": disp_info["ref_manufacturers"],
            "description": rec["description"],
            "qty": qty,
            "unit": rec["unit"],
            "formula": formula_raw,
            "formula_explain_vi": formula_vi,
            "unit_price_vnd": uprice,
            "line_total_vnd": line_total,
            "base_line_total_vnd": base_line_total,
            "scope_responsibility": pinfo["scope_responsibility"],
            "bundled_included": ", ".join(pinfo.get("bundled_accessories") or []),
            "epistemic_status": rec["status"],
            "source_id": norms["source_id"],
            "size_label": rec.get("size_label"),
            "price_factor": rec.get("price_factor"),
        })

    # Aggregate SKU Procurement BOM (grouped by SKU / work_code for purchasable items)
    bom_groups = {}
    for ln in boq_lines:
        wc = ln["work_code"]
        if wc in cat and ln["qty"] is not None:
            # one BOM row per (SKU, built size): unit price x qty must equal the row total
            g = bom_groups.setdefault((wc, ln.get("size_label")), {
                "sku": wc,
                "size_label": ln.get("size_label"),
                "name": cat[wc]["name"] + (f" — {ln['size_label']} mm" if ln.get("size_label") else ""),
                "category": cat[wc]["category"],
                "unit": ln["unit"],
                "total_qty": 0,
                "unit_price_vnd": ln["unit_price_vnd"],
                "total_vnd": 0,
                "responsibility": ln["scope_responsibility"],
                "bundled_accessories_do_not_double_buy": ln["bundled_included"],
                "source_id": ln["source_id"],
            })
            g["total_qty"] += ln["qty"]
            if ln["line_total_vnd"] is not None:
                g["total_vnd"] += ln["line_total_vnd"]

    # A closed total needs EVERY priced line to rest on a sourced price: demo book / catalog demo prices / base rows under a user book do not qualify.
    book_demo = pricebook_status.upper() in ("DEMO", "STALE") or bool(re.search(r"demo|not.?official", str(norms.get("source_id")), re.I))
    user_keys = set(norms.get("_user_priced_keys") or [])
    unsourced = sorted({ln["work_code"] for ln in boq_lines if ln["line_total_vnd"] is not None and (book_demo or ln["work_code"] not in user_keys)})
    priced_count = sum(1 for ln in boq_lines if ln["line_total_vnd"] is not None)
    total_count = len(boq_lines)

    out_est = {
        "project_id": spec["project_id"],
        "project_meta": {
            "name": str(spec.get("name") or spec.get("project_id") or "CÔNG TRÌNH KIẾN TRÚC"),
            "owner": str(spec.get("owner") or spec.get("client_name") or "Chủ đầu tư OpenBIM"),
            "site": {
                "width_mm": int(round(float((spec.get("site") or {}).get("width_mm") or 5000))),
                "depth_mm": int(round(float((spec.get("site") or {}).get("depth_mm") or 15000))),
                "address": str((spec.get("site") or {}).get("address") or spec.get("address") or "Việt Nam"),
            },
            "storey_count": len([s for s in (spec.get("storeys") or []) if not s.get("is_roof")]),
            "revision": str(spec.get("revision") or "rev1"),
        },
        "currency": "VND",
        "pricebook_source_id": norms["source_id"],
        "pricebook_status": pricebook_status,
        "vat_included": bool(norms.get("vat_included", False)),
        "estimate_status": "INCOMPLETE_HAS_UNSPECIFIED_GATES" if missing_lines else ("UNSOURCED_PRICES_NOT_QUOTABLE" if unsourced else "COMPLETE_PRICED_SCOPE"),
        "unsourced_price_codes": unsourced,
        "coverage": {
            "priced_lines": priced_count,
            "total_lines": total_count,
            "coverage_pct": round((priced_count / max(1, total_count)) * 100.0, 1),
        },
        "mode_1_quick_contract_m2_reference": {
            "contract_equivalent_m2": float(eq_m2),
            "rate_vnd_per_m2": int(rate_m2),
            "quick_reference_total_vnd": quick_total_vnd,
            "warning": "CHẾ ĐỘ 1 (Khái toán nhanh theo m² quy đổi DEMO) — Hiển thị độc lập để tham khảo ngân sách, KHÔNG cộng chung với Chế độ 2.",
        },
        "mode_2_detailed_boq_summary": {
            "known_construction_and_mep_subtotal_vnd": int(known_construction_vnd),
            "known_loose_furniture_subtotal_vnd": int(known_loose_furniture_vnd),
            "known_combined_subtotal_vnd": int(known_construction_vnd + known_loose_furniture_vnd),
            "final_closed_total_vnd": None if (missing_lines or unsourced) else int(known_construction_vnd + known_loose_furniture_vnd),
            "by_wbs_known_vnd": by_wbs,
            "missing_or_unapproved_items": missing_lines,
        },
        "boq_lines": boq_lines,
        "procurement_bom": list(bom_groups.values()),
    }
    concrete_mode = str(spec.get("concrete_supply_mode") or "readymix")
    out_est["method_b_resources"] = compute_method_b_resources(qto_data, concrete_supply_mode=concrete_mode)
    out_est["material_tiers_comparison"] = compare_material_tiers(out_est)

    # Engineering Sanity KPI Metrics & Market Reference Benchmarks (strict Null != 0 compliance)
    areas_rep = qto_data.get("areas") or {}
    gfa_m2 = max(1.0, float(areas_rep.get("gross_floor_area_m2") or float(eq_m2) or 1.0))
    total_conc_m3 = sum(float(ln["qty"]) for ln in boq_lines if ln["work_code"] == "CONCRETE_C25_READYMIX_M3" and ln["qty"] is not None)
    rebar_bbs_res = qto_data.get("rebar_bbs") or {}
    rebar_approved = bool(rebar_bbs_res.get("approved"))
    rebar_kg_val = float(rebar_bbs_res.get("total_net_mass_kg") or 0.0) if rebar_approved else None
    prelim_bbs = spec.get("prelim_rebar_bbs") if isinstance(spec.get("prelim_rebar_bbs"), dict) else None
    prelim_note = None
    if (not rebar_approved) and prelim_bbs and prelim_bbs.get("total_prelim_mass_kg"):
        p_kg = float(prelim_bbs["total_prelim_mass_kg"])
        prelim_note = {
            "prelim_kg": round(p_kg, 1),
            "prelim_kg_per_m3": round(p_kg / max(0.1, total_conc_m3), 1) if total_conc_m3 > 0 else None,
            "prelim_kg_per_m2": round(p_kg / gfa_m2, 1),
            "disclaimer": "Ước tính sơ bộ TCVN 5574 — chỉ tham khảo kỹ thuật, TUYỆT ĐỐI KHÔNG cộng vào tổng tiền dự toán",
        }
    combined_dec = known_construction_vnd + known_loose_furniture_vnd
    cost_per_m2_vnd = int((combined_dec / _dec(gfa_m2)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    out_est["sanity_kpi_metrics"] = {
        "benchmark_subtitle": "Ngưỡng tham khảo thông lệ thị trường nhà ở dân dụng (không phải quy chuẩn pháp lý bắt buộc)",
        "total_gfa_m2": round(gfa_m2, 2),
        "total_concrete_m3": round(total_conc_m3, 2),
        "concrete_m3_per_m2": round(total_conc_m3 / gfa_m2, 3),
        "concrete_target_range": "0.25 - 0.45 m³/m²",
        "rebar_approved": rebar_approved,
        "rebar_status_label": "Đã duyệt KS" if rebar_approved else "Chờ duyệt KS (Null != 0)",
        "rebar_kg_per_m3_concrete": round(rebar_kg_val / max(0.1, total_conc_m3), 1) if (rebar_approved and total_conc_m3 > 0 and rebar_kg_val is not None) else None,
        "rebar_m3_target_range": "80 - 130 kg/m³",
        "rebar_kg_per_m2_floor": round(rebar_kg_val / gfa_m2, 1) if (rebar_approved and rebar_kg_val is not None) else None,
        "rebar_m2_target_range": "25 - 50 kg/m²",
        "prelim_rebar_note": prelim_note,
        "cost_per_m2_vnd": cost_per_m2_vnd,
        "cost_m2_target_range": "5.5 - 9.5 triệu đ/m²",
    }
    out_est["market_benchmark_m2"] = {
        "label": "Suất đầu tư tham khảo theo m² quy đổi (Tham khảo thị trường)",
        "contract_equivalent_m2": float(eq_m2),
        "factors_summary": [
            ("Móng (băng / cọc quy đổi)", f"{float(factors.get('foundation_pile_or_strip', 0.45)) * 100:.0f}%"),
            ("Các tầng nổi có mái che", f"{float(factors.get('ground_and_upper_floors', 1.0)) * 100:.0f}%"),
            ("Ban công / Loggia có mái", f"{float(factors.get('covered_balcony_loggia', 1.0)) * 100:.0f}%"),
            ("Sân thượng / Pergola", f"{float(factors.get('open_terrace_pergola', 0.65)) * 100:.0f}%"),
            ("Mái BTCT / Sân sau", f"{float(factors.get('rc_flat_roof', 0.5)) * 100:.0f}% / {float(factors.get('rear_courtyard_paved', 0.35)) * 100:.0f}%"),
        ],
        "reference_tiers_vnd_m2": [
            {"name": "Phần Thô & Nhân công hoàn thiện (Tham khảo)", "range": "3,600,000 - 4,300,000 đ/m²"},
            {"name": "Hoàn thiện Cơ bản (Tham khảo)", "range": "5,500,000 - 6,800,000 đ/m²"},
            {"name": "Hoàn thiện Khá (Tham khảo)", "range": "6,800,000 - 8,500,000 đ/m²"},
            {"name": "Hoàn thiện Cao cấp (Tham khảo)", "range": "8,500,000 - 12,000,000 đ/m²"},
        ],
    }
    return out_est


def export_cost_deliverables(qto_data: dict, est_data: dict, out_dir: str) -> dict:
    """Export `areas.json`, `qto.csv`, `bom_procurement.csv`, and multi-sheet formatted `boq.xlsx`."""
    os.makedirs(out_dir, exist_ok=True)
    areas_path = os.path.join(out_dir, "areas.json")
    qto_csv_path = os.path.join(out_dir, "qto.csv")
    bom_csv_path = os.path.join(out_dir, "bom_procurement.csv")
    est_json_path = os.path.join(out_dir, "estimate.json")
    est_pdf_path = os.path.join(out_dir, "estimate.pdf")
    res_csv_path = os.path.join(out_dir, "resource_summary.csv")
    bbs_csv_target = os.path.join(out_dir, "bbs.csv")
    boq_xlsx_path = os.path.join(out_dir, "boq.xlsx")

    with open(areas_path, "w", encoding="utf-8") as f:
        json.dump(qto_data.get("areas", {}), f, ensure_ascii=False, indent=2)
    with open(est_json_path, "w", encoding="utf-8") as f:
        json.dump(est_data, f, ensure_ascii=False, indent=2)

    with open(qto_csv_path, "w", encoding="utf-8", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["element_id", "ifc_guid", "storey_id", "wbs", "work_code", "description", "qty", "unit", "formula", "status"])
        for r in qto_data.get("qto_records", []):
            wr.writerow([
                csv_safe_cell(r["element_id"]), csv_safe_cell(r["ifc_guid"]), csv_safe_cell(r["storey_id"]),
                csv_safe_cell(r["wbs"]), csv_safe_cell(r["work_code"]), csv_safe_cell(r["description"]),
                "" if r["qty"] is None else r["qty"], csv_safe_cell(r["unit"]), csv_safe_cell(r["formula"]), csv_safe_cell(r["status"]),
            ])

    with open(bom_csv_path, "w", encoding="utf-8", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["sku", "name", "category", "total_qty", "unit", "unit_price_vnd", "total_vnd", "responsibility", "bundled_accessories_included", "source_id"])
        for b in est_data.get("procurement_bom", []):
            wr.writerow([
                csv_safe_cell(b["sku"]), csv_safe_cell(b["name"]), csv_safe_cell(b["category"]),
                b["total_qty"], csv_safe_cell(b["unit"]), b["unit_price_vnd"], b["total_vnd"],
                csv_safe_cell(b["responsibility"]), csv_safe_cell(b["bundled_accessories_do_not_double_buy"]), csv_safe_cell(b["source_id"]),
            ])

    with open(res_csv_path, "w", encoding="utf-8", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["resource_code", "name", "consumption_net", "consumption_unit", "purchase_qty_rounded", "purchase_pack_unit", "unit_price_demo_vnd", "line_total_demo_vnd"])
        for rl in (est_data.get("method_b_resources") or {}).get("resource_lines", []):
            wr.writerow([
                csv_safe_cell(rl["resource_code"]), csv_safe_cell(rl["name"]), rl["consumption_net"],
                csv_safe_cell(rl["consumption_unit"]), rl["purchase_qty_rounded"], csv_safe_cell(rl["purchase_pack_unit"]),
                rl["unit_price_demo_vnd"], rl["line_total_demo_vnd"],
            ])

    bbs_written = export_bbs_csv(qto_data.get("rebar_bbs"), bbs_csv_target)
    export_estimate_pdf(qto_data, est_data, est_pdf_path, spec=None)

    # Build clean multi-sheet Excel Workbook
    wb = openpyxl.Workbook()
    ws_sum = wb.active
    ws_sum.title = "01_TONG_HOP"
    hdr_fill = PatternFill("solid", fgColor="1E293B")
    hdr_font = Font(color="FFFFFF", bold=True)
    warn_fill = PatternFill("solid", fgColor="FEF3C7")
    miss_fill = PatternFill("solid", fgColor="FEE2E2")
    thin = Side(border_style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    m1 = est_data["mode_1_quick_contract_m2_reference"]
    m2 = est_data["mode_2_detailed_boq_summary"]
    rows_sum = [
        ["BẢNG TỔNG HỢP DỰ TOÁN KỸ THUẬT KIẾN TRÚC (CADFABRIC ARCH)", "", ""],
        ["Mã dự án", est_data["project_id"], f"Nguồn giá: {est_data['pricebook_source_id']} [{est_data['pricebook_status']}]"],
        ["Trạng thái báo giá", est_data["estimate_status"], f"Độ phủ dòng có giá: {est_data['coverage']['coverage_pct']}% (Chưa gồm thuế VAT)"],
        ["", "", ""],
        ["I. CHẾ ĐỘ 1 — KHÁI TOÁN NHANH THEO M² QUY ĐỔI (ĐỘC LẬP, KHÔNG CỘNG CHUNG VỚI CHẾ ĐỘ 2)", "", ""],
        ["Tổng diện tích quy đổi hợp đồng", m1["contract_equivalent_m2"], "m²"],
        ["Suất chi phí tham khảo (DEMO)", m1["rate_vnd_per_m2"], "VND/m²"],
        ["Tổng khái toán tham khảo theo m²", m1["quick_reference_total_vnd"], "VND"],
        ["", "", ""],
        ["II. CHẾ ĐỘ 2 — DỰ TOÁN BÓC TÁCH CHI TIẾT THEO MÔ HÌNH BIM (LUẬT NULL ≠ 0)", "", ""],
        ["1. Tổng phần Xây dựng + Hoàn thiện + Cửa + Thiết bị gắn tường (đã có giá)", m2["known_construction_and_mep_subtotal_vnd"], "VND"],
        ["2. Tổng phần Nội thất rời chủ nhà tự trang bị (bàn ghế quán, giường...)", m2["known_loose_furniture_subtotal_vnd"], "VND"],
        ["3. Tạm tính tổng các hạng mục ĐÃ ĐỦ DỮ LIỆU (1 + 2)", m2["known_combined_subtotal_vnd"], "VND"],
        ["4. Tổng chốt thi công trọn gói cuối cùng", "CHƯA CHỐT (CÒN HẠNG MỤC CHỜ KỸ SƯ KẾT CẤU / ĐỊA CHẤT)" if m2["final_closed_total_vnd"] is None else m2["final_closed_total_vnd"], "VND"],
    ]
    for r_i, row in enumerate(rows_sum, start=1):
        ws_sum.append(row)
        if r_i in (1, 5, 10):
            for c_i in range(1, 4):
                ws_sum.cell(r_i, c_i).fill = hdr_fill
                ws_sum.cell(r_i, c_i).font = hdr_font
        if isinstance(row[1], int):
            ws_sum.cell(r_i, 2).number_format = "#,##0"
    ws_sum.column_dimensions["A"].width = 64
    ws_sum.column_dimensions["B"].width = 28
    ws_sum.column_dimensions["C"].width = 48

    # Sheet 2: Detailed BOQ
    ws_boq = wb.create_sheet("02_BOQ_CHI_TIET")
    headers = ["STT", "WBS", "Tầng", "Mã cấu kiện", "IFC GUID", "Mã hiệu", "Nội dung công việc", "Khối lượng", "Đơn vị", "Đơn giá (VND)", "Thành tiền (VND)", "Phạm vi", "Trạng thái"]
    ws_boq.append(headers)
    for c_i in range(1, len(headers) + 1):
        ws_boq.cell(1, c_i).fill = hdr_fill
        ws_boq.cell(1, c_i).font = hdr_font

    for ln in est_data["boq_lines"]:
        row = [
            ln["line_no"], ln["wbs"], ln["storey_id"], ln["element_id"], ln["ifc_guid"],
            ln["work_code"], ln["description"],
            "CHƯA XÁC ĐỊNH (NULL)" if ln["qty"] is None else ln["qty"],
            ln["unit"],
            "THIẾU GIÁ / CHỜ HỒ SƠ" if ln["unit_price_vnd"] is None else ln["unit_price_vnd"],
            "CHƯA TÍNH (NULL ≠ 0)" if ln["line_total_vnd"] is None else ln["line_total_vnd"],
            ln["scope_responsibility"], ln["epistemic_status"],
        ]
        ws_boq.append(row)
        r_idx = ws_boq.max_row
        for c_i in range(1, len(headers) + 1):
            ws_boq.cell(r_idx, c_i).border = border
        if ln["line_total_vnd"] is None:
            for c_i in range(1, len(headers) + 1):
                ws_boq.cell(r_idx, c_i).fill = miss_fill
        elif ln["epistemic_status"] == "ASSUMED":
            ws_boq.cell(r_idx, 13).fill = warn_fill
        if isinstance(ln["unit_price_vnd"], int):
            ws_boq.cell(r_idx, 10).number_format = "#,##0"
        if isinstance(ln["line_total_vnd"], int):
            ws_boq.cell(r_idx, 11).number_format = "#,##0"

    for col_letter, width in [("A", 6), ("B", 24), ("C", 8), ("D", 18), ("E", 26), ("F", 26), ("G", 56), ("H", 16), ("I", 10), ("J", 18), ("K", 20), ("L", 22), ("M", 16)]:
        ws_boq.column_dimensions[col_letter].width = width

    # Sheet 3: TileLayout2D
    ws_tile = wb.create_sheet("03_CHIA_GACH_OP_LAT")
    th = ["Mã phòng", "Tên phòng", "Tầng", "Mã gạch SKU", "Diện tích ròng (m²)", "Viên nguyên", "Mảnh cắt biên", "Tận dụng đề-xê", "Viên thực cần", "Số thùng mua (+3% dự phòng)"]
    ws_tile.append(th)
    for c_i in range(1, len(th) + 1):
        ws_tile.cell(1, c_i).fill = hdr_fill
        ws_tile.cell(1, c_i).font = hdr_font
    for tl in qto_data.get("tile_layouts", []):
        ws_tile.append([
            tl["space_id"], tl["space_name"], tl["storey_id"], tl["tile_sku"],
            tl["net_area_m2"], tl["whole_tiles"], tl["cut_pieces"],
            tl["reused_offcuts"], tl["net_tiles_needed"], tl["boxes_to_buy"],
        ])
    for col_letter in ("A", "B", "C", "D", "E", "F", "G", "H", "I", "J"):
        ws_tile.column_dimensions[col_letter].width = 20

    # Sheet 4: Procurement BOM
    ws_bom = wb.create_sheet("04_BOM_MUA_SAM_SKU")
    bh = ["Mã SKU", "Tên thiết bị / Vật tư", "Nhóm", "Tổng SL mua", "Đơn vị", "Đơn giá DEMO (VND)", "Thành tiền (VND)", "Trách nhiệm", "Phụ kiện đã kèm bộ (không mua trùng)"]
    ws_bom.append(bh)
    for c_i in range(1, len(bh) + 1):
        ws_bom.cell(1, c_i).fill = hdr_fill
        ws_bom.cell(1, c_i).font = hdr_font
    for b in est_data.get("procurement_bom", []):
        ws_bom.append([
            b["sku"], b["name"], b["category"], b["total_qty"], b["unit"],
            b["unit_price_vnd"], b["total_vnd"], b["responsibility"], b["bundled_accessories_do_not_double_buy"],
        ])
        r_idx = ws_bom.max_row
        ws_bom.cell(r_idx, 6).number_format = "#,##0"
        ws_bom.cell(r_idx, 7).number_format = "#,##0"
    ws_bom.column_dimensions["A"].width = 28
    ws_bom.column_dimensions["B"].width = 52
    ws_bom.column_dimensions["I"].width = 48

    # Sheet 5: Course-by-Course Brick Engine (`05_XEP_GACH_XAY_HANG`)
    ws_brk = wb.create_sheet("05_XEP_GACH_XAY_HANG")
    br_h = ["Mã tường", "Tầng", "Số lớp xây", "Số hàng gạch", "DT mặt ròng (m²)", "Viên nguyên", "Viên nửa đầu hồi", "Mảnh cắt cửa", "Tận dụng đề-xê", "Viên mua (+3%)"]
    ws_brk.append(br_h)
    for c_i in range(1, len(br_h) + 1):
        ws_brk.cell(1, c_i).fill = hdr_fill
        ws_brk.cell(1, c_i).font = hdr_font
    for bc in qto_data.get("brick_courses", []):
        ws_brk.append([
            bc["wall_id"], bc["storey_id"], bc["wyths"], bc["courses_count"], bc.get("net_face_m2", 0.0),
            bc["whole_bricks"], bc["half_closers"], bc["other_cuts"], bc["reused_offcuts"], bc["purchase_bricks"],
        ])

    # Sheet 6: Method-B Resource Breakdown & Material Tiers (`06_HAO_PHI_VAT_TU_GOI`)
    ws_res = wb.create_sheet("06_HAO_PHI_VAT_TU_GOI")
    rh = ["Mã nguồn lực", "Tên vật tư rời / Nhân công / Ca máy (Phương pháp B)", "Định mức ròng", "ĐVT ròng", "SL đặt mua (làm tròn bao/thùng)", "Quy cách mua", "Đơn giá DEMO", "Thành tiền DEMO"]
    ws_res.append(rh)
    for c_i in range(1, len(rh) + 1):
        ws_res.cell(1, c_i).fill = hdr_fill
        ws_res.cell(1, c_i).font = hdr_font
    for rl in (est_data.get("method_b_resources") or {}).get("resource_lines", []):
        ws_res.append([
            rl["resource_code"], rl["name"], rl["consumption_net"], rl["consumption_unit"],
            rl["purchase_qty_rounded"], rl["purchase_pack_unit"], rl["unit_price_demo_vnd"], rl["line_total_demo_vnd"],
        ])

    wb.save(boq_xlsx_path)
    out_files = {
        "areas_json": areas_path,
        "estimate_json": est_json_path,
        "estimate_pdf": est_pdf_path,
        "qto_csv": qto_csv_path,
        "bom_csv": bom_csv_path,
        "resource_csv": res_csv_path,
        "boq_xlsx": boq_xlsx_path,
        "bbs_csv": bbs_written,
    }
    return out_files


def diff_revisions(spec_a: dict, spec_b: dict, pricebook_path: str = None) -> dict:
    """Compare two revisions (`rev1` vs `rev2`) on the EXACT same pricebook snapshot."""
    qto_a = compute_project_qto(spec_a, pricebook_path=pricebook_path)
    est_a = estimate_project_cost(spec_a, qto_a, pricebook_path=pricebook_path)
    qto_b = compute_project_qto(spec_b, pricebook_path=pricebook_path)
    est_b = estimate_project_cost(spec_b, qto_b, pricebook_path=pricebook_path)

    gfa_a = qto_a["areas"]["gross_floor_area_m2"]
    gfa_b = qto_b["areas"]["gross_floor_area_m2"]
    sub_a = est_a["mode_2_detailed_boq_summary"]["known_combined_subtotal_vnd"]
    sub_b = est_b["mode_2_detailed_boq_summary"]["known_combined_subtotal_vnd"]

    guids_a = {ln["ifc_guid"] for ln in est_a["boq_lines"]}
    guids_b = {ln["ifc_guid"] for ln in est_b["boq_lines"]}

    return {
        "delta_gfa_m2": round(gfa_b - gfa_a, 3),
        "delta_known_subtotal_vnd": int(sub_b - sub_a),
        "preserved_ifc_guids": len(guids_a & guids_b),
        "added_ifc_guids": len(guids_b - guids_a),
        "removed_ifc_guids": len(guids_a - guids_b),
    }

