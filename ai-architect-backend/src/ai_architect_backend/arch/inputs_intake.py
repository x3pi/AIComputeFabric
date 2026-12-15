"""Intake of the data only people can supply: company unit prices and the geotechnical report.

The machine never guesses either. It writes a fill-in template from what the current revision actually lacks,
and it accepts a filled file only with its provenance (source / date / issuer) and values inside plausible ranges.
Prices go to `<project>/pricebook.json` (used automatically by every estimate); the geotech report enters the
design as a SpecPatch op `set_geotech` (new revision, traceable diff), which re-runs the foundation presize.
"""
import glob
import json
import os

from .lib_store import load_engineering_rules


def _generic_name(desc: str) -> str:
    """BOQ line text without its location ('... tầng F3 (6 vị trí)') so the row names the item, not one storey."""
    import re
    return re.sub(r"\s+tầng\s+\S+.*$", "", str(desc)).replace("Thiết bị điện/ĐH ", "").strip()


def price_template(project_dir: str, rev: str) -> dict:
    """Pricebook skeleton for every work code the revision's BOQ has no price for (blank price_vnd)."""
    from .engine import rev_dir
    hits = glob.glob(os.path.join(rev_dir(project_dir, rev), "cost", "estimate.json"))
    if not hits:
        raise FileNotFoundError(f"Chưa có dự toán cho {rev}: chạy `cadfabric arch build` trước")
    with open(hits[0], encoding="utf-8") as f:
        return price_template_from_estimate(json.load(f))


def price_template_from_estimate(est: dict) -> dict:
    rates, engineer = {}, {}
    for ln in est.get("boq_lines") or []:
        if ln.get("unit_price_vnd") is not None:
            continue
        wc = ln["work_code"]
        if ln.get("qty") is None or wc.endswith("_UNSPECIFIED"):
            engineer.setdefault(wc, {"unit": ln.get("unit"), "why": "Khối lượng chờ KS kết cấu/địa chất — nhập giá không thay được hồ sơ kỹ thuật"})
            continue
        r = rates.setdefault(wc, {"unit": ln.get("unit"), "price_vnd": None, "scope": "work_installed",
                                  "name": _generic_name(ln.get("description", wc)), "_qty_in_project": 0.0, "_lines": 0})
        r["_qty_in_project"] = round(r["_qty_in_project"] + float(ln.get("qty") or 0), 2)
        r["_lines"] += 1
    return {
        "_huong_dan": "Điền price_vnd (VND, số nguyên) cho từng mã; ghi source_id (báo giá/hợp đồng/đơn giá công ty), "
                      "effective_from (YYYY-MM-DD), vat_included. Ô để trống giữ Null trong dự toán. Lưu thành "
                      "<dự án>/pricebook.json để mọi lần dựng tự dùng.",
        "source_id": None,
        "status": "COMPANY_PRICES_DRAFT",
        "effective_from": None,
        "vat_included": None,
        "work_rates_vnd": rates,
        "_cho_ky_su_khong_phai_gia": engineer,
    }


def geotech_template() -> dict:
    return {
        "_huong_dan": "Chép số liệu từ báo cáo khảo sát địa chất đã ký. Không có số liệu thì để null — máy sẽ từ chối.",
        "report_id": None, "issued_by": None, "issue_date": None,
        "soil_allowable_kPa": None, "groundwater_depth_m": None,
        "pile_working_load_kN": {"bored_D500": None, "pressed_250": None},
        "notes": None,
    }


def validate_geotech(g: dict, spec: dict = None) -> list:
    gi = load_engineering_rules(None, spec)["geotech_intake"]
    errs = [f"thiếu {k}" for k in gi["required"] if g.get(k) in (None, "")]
    rng = gi["plausible_ranges"]

    def _chk(name, v, key):
        lo, hi = rng[key]
        try:
            fv = float(v)
        except (TypeError, ValueError):
            errs.append(f"{name} không phải số: {v!r}")
            return
        if not lo <= fv <= hi:
            errs.append(f"{name} = {fv:g} ngoài khoảng hợp lý [{lo}, {hi}]")

    if g.get("soil_allowable_kPa") is not None:
        _chk("soil_allowable_kPa", g["soil_allowable_kPa"], "soil_allowable_kPa")
    if g.get("groundwater_depth_m") is not None:
        _chk("groundwater_depth_m", g["groundwater_depth_m"], "groundwater_depth_m")
    for pt, v in (g.get("pile_working_load_kN") or {}).items():
        if v is not None:
            _chk(f"pile_working_load_kN.{pt}", v, "pile_working_load_kN")
    return errs


def apply_geotech(spec: dict, g: dict) -> dict:
    """SpecPatch op `set_geotech`: record the report and feed its numbers to the presize rules."""
    errs = validate_geotech(g, spec)
    if errs:
        raise ValueError("Số liệu địa chất bị từ chối: " + "; ".join(errs))
    rec = {k: v for k, v in g.items() if not str(k).startswith("_")}
    rec["status"] = "SURVEY_DATA_ENTERED_REQUIRES_STRUCTURAL_ENGINEER"
    spec["geotech"] = rec
    eo = spec.setdefault("engineering_overrides", {}).setdefault("structure", {})
    eo["soil_allowable_kPa"] = float(g["soil_allowable_kPa"])
    piles = {k: float(v) for k, v in (g.get("pile_working_load_kN") or {}).items() if v is not None}
    if piles:
        pts = eo.setdefault("pile_types", {})
        for k, v in piles.items():
            pts.setdefault(k, {})["working_load_kN"] = v
    # footings were sized on the assumed soil: let presize resize them from the report
    for f in spec.get("footings") or []:
        if f.get("presized"):
            f["status"] = "ASSUMED"
    return spec
