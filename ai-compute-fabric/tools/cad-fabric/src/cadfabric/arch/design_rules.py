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
