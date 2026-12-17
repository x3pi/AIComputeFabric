"""Regional & Contractor Custom Pricebook Manager (`pricebook_manager.py`).

Allows contractors or homeowners to apply Vietnamese regional rate presets (TP.HCM, Hà Nội,
Đà Nẵng) OR upload an official contractor quote CSV/JSON (`work_code,price_vnd`) directly
to `<project_dir>/pricebook.json`, immediately recalculating BOQ (`boq.xlsx`, `estimate.json`,
`estimate.pdf`, `bom_procurement.csv`) while preserving `Null != 0` discipline on
`STRUCTURAL_REBAR_UNSPECIFIED` and `FOUNDATION_PILING_UNSPECIFIED`.
"""
from __future__ import annotations

import csv
import datetime
import io
import json
import os
from typing import Any

from .cost_vn import estimate_project_cost, export_cost_deliverables
from .lib_store import load_catalog, load_norms_and_prices
from .pricebook_io import parse_date, parse_price
from .qto_engine import compute_project_qto
from .spec_schema import is_golden_demo_fixture
from . import engine as E


REGIONAL_PRICEBOOK_PRESETS: dict[str, dict[str, Any]] = {
    "vn_base_demo": {
        "id": "vn_base_demo",
        "label": "Đơn giá tham khảo chuẩn (Mặc định DEMO)",
        "multiplier": 1.0,
        "status": "DEMO",
        "source_id": "VN_BASE_NORMS_DEMO_2026",
    },
    "vn_hcm_2026": {
        "id": "vn_hcm_2026",
        "label": "TP.HCM & Đông Nam Bộ (+8%)",
        "multiplier": 1.08,
        "status": "REGIONAL_ESTIMATE",
        "source_id": "VN_HCM_REGIONAL_2026",
    },
    "vn_hn_2026": {
        "id": "vn_hn_2026",
        "label": "Hà Nội & Miền Bắc (+2%)",
        "multiplier": 1.02,
        "status": "REGIONAL_ESTIMATE",
        "source_id": "VN_HN_REGIONAL_2026",
    },
    "vn_central_2026": {
        "id": "vn_central_2026",
        "label": "Đà Nẵng & Miền Trung (-4%)",
        "multiplier": 0.96,
        "status": "REGIONAL_ESTIMATE",
        "source_id": "VN_CENTRAL_REGIONAL_2026",
    },
    "contractor_custom": {
        "id": "contractor_custom",
        "label": "Bảng báo giá Nhà thầu chính thức (CSV/JSON)",
        "multiplier": 1.0,
        "status": "OFFICIAL",
        "source_id": "CONTRACTOR_QUOTE_2026",
    },
}


def list_pricebook_presets() -> list[dict[str, Any]]:
    return [dict(v) for v in REGIONAL_PRICEBOOK_PRESETS.values()]


def export_pricebook_csv_template(project_dir: str, rev: str = "rev1") -> str:
    """Export a pre-filled CSV template (`work_code,description,unit,current_price_vnd,custom_price_vnd`) from BOQ lines."""
    rdir = os.path.abspath(E.rev_dir(os.path.abspath(project_dir), rev))
    est_path = os.path.join(rdir, "cost", "estimate.json")
    est_doc: dict[str, Any] = {}
    if os.path.isfile(est_path):
        try:
            with open(est_path, encoding="utf-8") as ef:
                est_doc = json.load(ef) or {}
        except Exception:
            est_doc = {}

    if not est_doc.get("boq_lines"):
        spec, _ = E.load_spec(project_dir, rev)
        if not is_golden_demo_fixture(spec):
            pb = E.project_pricebook(project_dir)
            qto = compute_project_qto(spec, pricebook_path=pb)
            est_doc = estimate_project_cost(spec, qto, pricebook_path=pb)

    seen_codes: dict[str, dict[str, Any]] = {}
    for ln in est_doc.get("boq_lines") or []:
        if not isinstance(ln, dict):
            continue
        wc = str(ln.get("work_code") or "").strip()
        if not wc or wc in ("STRUCTURAL_REBAR_UNSPECIFIED", "FOUNDATION_PILING_UNSPECIFIED"):
            continue
        if wc not in seen_codes:
            seen_codes[wc] = {
                "work_code": wc,
                "description": str(ln.get("description") or wc),
                "unit": str(ln.get("unit") or ""),
                "unit_price_vnd": ln.get("unit_price_vnd"),
            }

    buf = io.StringIO()
    wr = csv.writer(buf)
    wr.writerow(["work_code", "description", "unit", "current_price_vnd", "custom_price_vnd"])
    for wc, row in sorted(seen_codes.items()):
        wr.writerow([
            row["work_code"],
            row["description"],
            row["unit"],
            "" if row["unit_price_vnd"] is None else int(row["unit_price_vnd"]),
            "",
        ])
    return buf.getvalue()


def _parse_custom_csv_rates(csv_text: str) -> dict[str, int]:
    rates: dict[str, int] = {}
    text = str(csv_text or "").strip().lstrip("\ufeff")
    if not text:
        return rates
    sample = text[:1024]
    delim = ";" if sample.count(";") > sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    if not reader.fieldnames:
        return rates
    fields = {f.strip().lower(): f for f in reader.fieldnames if f}
    code_col = next((fields[k] for k in ("work_code", "code", "ma", "mã") if k in fields), None)
    custom_col = next(
        (fields[k] for k in ("custom_price_vnd", "price_vnd", "don_gia", "đơn giá", "price", "gia") if k in fields),
        None,
    )
    fallback_col = next((fields[k] for k in ("current_price_vnd",) if k in fields), None)
    if not code_col or (not custom_col and not fallback_col):
        raise ValueError("File CSV bảng đơn giá cần có cột `work_code` và `custom_price_vnd` (hoặc `price_vnd`).")

    for row in reader:
        wc = str(row.get(code_col) or "").strip()
        if not wc or wc in ("STRUCTURAL_REBAR_UNSPECIFIED", "FOUNDATION_PILING_UNSPECIFIED"):
            continue
        raw_p = row.get(custom_col) if custom_col else None
        if (raw_p is None or not str(raw_p).strip()) and fallback_col:
            # Keep custom empty unless filled; only skip empty custom price rows
            continue
        val = parse_price(raw_p)
        if val is not None:
            rates[wc] = int(val)
    return rates


def apply_project_pricebook(
    project_dir: str,
    rev: str = "rev1",
    *,
    preset_id: str | None = None,
    source_id: str | None = None,
    effective_from: str | None = None,
    effective_to: str | None = None,
    vat_included: bool = False,
    status: str | None = None,
    regional_multiplier: float | None = None,
    csv_text: str | None = None,
    custom_rates: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Apply regional preset and/or contractor CSV/JSON rates to `<project>/pricebook.json` and recompute BOQ."""
    pdir = os.path.abspath(project_dir)
    rdir = os.path.abspath(E.rev_dir(pdir, rev))
    pb_path = os.path.join(pdir, "pricebook.json")
    legacy_pb = os.path.join(pdir, "inputs", "project_pricebook.json")

    pid = str(preset_id or "").strip()
    preset = REGIONAL_PRICEBOOK_PRESETS.get(pid) or {}
    parsed_csv = _parse_custom_csv_rates(csv_text) if csv_text else {}

    parsed_custom: dict[str, int] = dict(parsed_csv)
    if isinstance(custom_rates, dict):
        for k, v in custom_rates.items():
            wc = str(k or "").strip()
            if not wc or wc in ("STRUCTURAL_REBAR_UNSPECIFIED", "FOUNDATION_PILING_UNSPECIFIED"):
                continue
            pv = parse_price(v)
            if pv is not None:
                parsed_custom[wc] = int(pv)

    # Reset cleanly to Base DEMO if vn_base_demo requested without overrides
    if pid == "vn_base_demo" and not parsed_custom and (regional_multiplier is None or abs(float(regional_multiplier) - 1.0) < 1e-4):
        for candidate in (pb_path, legacy_pb):
            if os.path.isfile(candidate):
                os.remove(candidate)
        spec, _ = E.load_spec(pdir, rev)
        qto = compute_project_qto(spec)
        est = estimate_project_cost(spec, qto)
        files = export_cost_deliverables(qto, est, os.path.join(rdir, "cost"))
        return {
            "ok": True,
            "preset_id": "vn_base_demo",
            "pricebook_path": None,
            "pricebook_status": est.get("pricebook_status", "DEMO"),
            "pricebook_source_id": est.get("pricebook_source_id"),
            "estimate": est,
            "files": files,
        }

    mult = float(regional_multiplier if regional_multiplier is not None else preset.get("multiplier", 1.0))
    if not (0.4 <= mult <= 3.0):
        raise ValueError("Hệ số đơn giá khu vực phải nằm trong khoảng 0.40 – 3.00.")

    eff_src = str(source_id or preset.get("source_id") or ("CONTRACTOR_QUOTE_2026" if parsed_custom else "CUSTOM_REGIONAL_2026")).strip()
    today = datetime.date.today()
    eff_from = parse_date(effective_from) if effective_from else today.isoformat()
    eff_to = parse_date(effective_to) if effective_to else (today + datetime.timedelta(days=90)).isoformat()
    eff_status = str(status or ("OFFICIAL" if parsed_custom else preset.get("status") or "REGIONAL_ESTIMATE")).strip()

    base = load_norms_and_prices()
    cat = load_catalog()["items"]

    # Scale area factors, wall assemblies, work rates, and catalog items uniformly (Null != 0 preserved)
    area_factors = dict(base.get("area_contract_factors") or {})
    if area_factors.get("quick_turnkey_rate_vnd_per_m2") is not None:
        area_factors["quick_turnkey_rate_vnd_per_m2"] = int(round(float(area_factors["quick_turnkey_rate_vnd_per_m2"]) * mult / 1000.0) * 1000)

    wall_asms: dict[str, Any] = {}
    for k, asm in (base.get("wall_assemblies") or {}).items():
        if not isinstance(asm, dict):
            continue
        new_asm = dict(asm)
        base_p = asm.get("work_unit_price_vnd_m2")
        if k in parsed_custom:
            new_asm["work_unit_price_vnd_m2"] = parsed_custom[k]
        elif base_p is not None:
            new_asm["work_unit_price_vnd_m2"] = int(round(float(base_p) * mult / 100.0) * 100)
        wall_asms[k] = new_asm

    work_rates: dict[str, Any] = {}
    for k, wr in (base.get("work_rates_vnd") or {}).items():
        if not isinstance(wr, dict):
            continue
        new_wr = dict(wr)
        base_p = wr.get("price_vnd")
        if k in parsed_custom and base_p is not None:
            new_wr["price_vnd"] = parsed_custom[k]
        elif base_p is not None:
            new_wr["price_vnd"] = int(round(float(base_p) * mult / 100.0) * 100)
        work_rates[k] = new_wr

    # Also write catalog SKU overrides into work_rates_vnd using each item's exact unit (`cost_vn.py:69` & `L96` unit parity!)
    for sku, item in cat.items():
        if not isinstance(item, dict) or sku in work_rates:
            continue
        demo_p = item.get("price_vnd_demo")
        unit = item.get("unit", "bộ")
        if sku in parsed_custom:
            work_rates[sku] = {
                "unit": unit,
                "price_vnd": int(parsed_custom[sku]),
                "scope": "supply_and_install",
                "name": item.get("name") or sku,
            }
        elif demo_p is not None:
            work_rates[sku] = {
                "unit": unit,
                "price_vnd": int(round(float(demo_p) * mult / 100.0) * 100),
                "scope": "supply_and_install",
                "name": item.get("name") or sku,
            }

    book_doc = {
        "source_id": eff_src,
        "status": eff_status,
        "preset_id": pid or ("contractor_custom" if parsed_custom else "custom"),
        "regional_multiplier": round(mult, 4),
        "effective_from": eff_from,
        "effective_to": eff_to,
        "vat_included": bool(vat_included),
        "custom_rates_applied": len(parsed_custom),
        "area_contract_factors": area_factors,
        "wall_assemblies": wall_asms,
        "work_rates_vnd": work_rates,
    }
    with open(pb_path, "w", encoding="utf-8") as f:
        json.dump(book_doc, f, ensure_ascii=False, indent=2)

    spec, _ = E.load_spec(pdir, rev)
    qto = compute_project_qto(spec, pricebook_path=pb_path)
    est = estimate_project_cost(spec, qto, pricebook_path=pb_path)
    files = export_cost_deliverables(qto, est, os.path.join(rdir, "cost"))

    return {
        "ok": True,
        "preset_id": book_doc["preset_id"],
        "pricebook_path": pb_path,
        "pricebook_status": est.get("pricebook_status"),
        "pricebook_source_id": est.get("pricebook_source_id"),
        "effective_from": eff_from,
        "effective_to": eff_to,
        "vat_included": bool(vat_included),
        "custom_rates_applied": len(parsed_custom),
        "estimate": est,
        "files": files,
    }
