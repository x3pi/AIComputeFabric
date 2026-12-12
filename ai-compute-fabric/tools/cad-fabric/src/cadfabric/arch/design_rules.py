"""Gate / planner thresholds (data, not code). Pure stdlib: importable by the host app (no ifcopenshell/shapely)."""
import os

RULES_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "arch_libraries", "norms_materials", "design_rules_vn.json")


def load_design_rules(company_dir=None):
    """Thresholds of the gates (data, not code): base `design_rules_vn.json`, then `<company_dir>/design_rules.json` key by key.
    -> {name: value or {"min", "max"}} plus "_sources" {name: (source, status)} for the report."""
    import json
    from .lib_store import office_dir
    company_dir = office_dir(company_dir)
    with open(RULES_FILE, encoding="utf-8") as f:
        rules = dict(json.load(f)["rules"])
    if company_dir and os.path.isfile(os.path.join(company_dir, "design_rules.json")):
        with open(os.path.join(company_dir, "design_rules.json"), encoding="utf-8") as f:
            over = json.load(f)
        for k, v in (over.get("rules") or {}).items():
            if k not in rules:
                raise ValueError("design_rules.json: không có quy tắc tên %r (có: %s)" % (k, ", ".join(sorted(rules))))
            rules[k] = dict(rules[k], **v) if isinstance(v, dict) else dict(rules[k], value=v)
    out = {k: (v["value"] if "value" in v else {"min": v.get("min"), "max": v.get("max")}) for k, v in rules.items()}
    out["_sources"] = {k: (v.get("source", ""), v.get("status", "")) for k, v in rules.items()}
    return out


def verification_ratio(company_dir=None) -> dict:
    """{verified, total, label}: how many gate thresholds a named person confirmed. Every 'passed' line must carry `label`."""
    src = load_design_rules(company_dir).get("_sources") or {}
    ver = sum(1 for _s, st in src.values() if str(st).upper() == "VERIFIED")
    return {"verified": ver, "total": len(src), "label": "ngưỡng xác nhận %d/%d" % (ver, len(src))}


def confirm_rules(names, status: str, person: str, cert_no: str, clause: str, company_dir=None) -> dict:
    """Confirm several thresholds that share ONE source (e.g. the same code clause/table). Same demands as confirm_rule — a named person, a
    certificate and the clause — and all-or-nothing: if any name is unknown nothing is written."""
    names = [str(n) for n in (names or [])]
    if not names:
        raise ValueError("chưa chọn ngưỡng nào")
    known = load_design_rules(company_dir).get("_sources") or {}
    bad = [n for n in names if n not in known]
    if bad:
        raise ValueError("không có quy tắc tên: " + ", ".join(bad[:5]))
    if status == "VERIFIED" and not str(clause or "").strip():
        raise ValueError("xác nhận phải ghi điều khoản/văn bản gốc")
    for n in names:
        confirm_rule(n, status, person, cert_no, clause, company_dir)
    return {"confirmed": len(names), **verification_ratio(company_dir)}


def confirm_rule(name: str, status: str, person: str, cert_no: str, clause: str, company_dir=None) -> dict:
    """Record a person's decision on one threshold in <office>/design_rules.json: VERIFIED (clause cited) or REJECTED.
    Needs a real name, a certificate number and (for VERIFIED) the clause; stamps the date. The machine never calls this on its own."""
    import datetime
    import json
    from .lib_store import office_dir
    if status not in ("VERIFIED", "REJECTED", "ASSUMED"):
        raise ValueError("trạng thái phải là VERIFIED, REJECTED hoặc ASSUMED")
    if not str(person or "").strip() or not str(cert_no or "").strip():
        raise ValueError("phải có họ tên và số chứng chỉ của người xác nhận")
    if status == "VERIFIED" and not str(clause or "").strip():
        raise ValueError("xác nhận phải ghi điều khoản/văn bản gốc")
    base = load_design_rules(company_dir)
    if name not in (base.get("_sources") or {}):
        raise ValueError("không có quy tắc tên %r" % name)
    d = office_dir(company_dir, create=True)
    if not d:
        raise ValueError("không có thư mục tiêu chuẩn văn phòng để ghi")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, "design_rules.json")
    doc = {}
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            doc = json.load(f)
    r = (doc.setdefault("rules", {}).setdefault(name, {}))
    r.update({"status": status, "source": str(clause or r.get("source") or "").strip()[:300], "verified_by": str(person).strip()[:120],
              "verified_cert": str(cert_no).strip()[:60], "verified_at": datetime.date.today().isoformat()})
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)
    return {"rule": name, "status": status}
