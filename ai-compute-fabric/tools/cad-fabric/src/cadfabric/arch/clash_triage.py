"""Triage of 3D clashes into what a coordinator must do (sleeve, structural sign-off, move device, look) — rules are DATA
(arch_libraries/coordination/clash_triage.json). It sorts and groups; it never declares a design error and never hides a clash:
every input clash gets exactly one category, and the category counts add up to the input."""
import json
import os

RULES_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "arch_libraries", "coordination", "clash_triage.json")


def load_rules(path: str = None) -> dict:
    with open(path or RULES_FILE, encoding="utf-8") as f:
        return json.load(f)


def _in(cls: str, spec, classes: dict) -> bool:
    names = [spec] if isinstance(spec, str) else list(spec)
    return any(cls in classes.get(n, [n]) for n in names)


def classify(clash: dict, rules: dict) -> dict:
    ca, cb = clash["a_class"], clash["b_class"]
    for r in rules["rules"]:
        w = r.get("when")
        if w is not None:
            if clash.get("severity") in w.get("severity", []):
                return r
            continue
        if "a" not in r:
            return r                                              # fallback
        if (_in(ca, r["a"], rules["classes"]) and _in(cb, r["b"], rules["classes"])) or (_in(cb, r["a"], rules["classes"]) and _in(ca, r["b"], rules["classes"])):
            if clash.get("severity") == "soft":
                continue                                          # soft pairs are already declared tolerated by the clash rules
            if "min_linear_inside_frac" in r:                     # needs the exact-intersection share of the linear element; absent -> rule does not apply
                lin = "a" if _in(ca, "linear_mep", rules["classes"]) else "b"
                fr = clash.get(lin + "_inside_frac")
                if fr is None or fr < r["min_linear_inside_frac"]:
                    continue
            return r
    return rules["rules"][-1]


def triage(clashes: list, rules: dict = None) -> dict:
    rules = rules or load_rules()
    by = {}
    for c in clashes:
        r = classify(c, rules) if c.get("severity") != "soft" else {"id": "tiep_xuc_cho_phep", "verdict": "bo_qua_co_chu_y", "priority": 4, "action": "Cặp đã khai báo là tiếp xúc/lắp âm cho phép trong clash_rules (soft)."}
        k = by.setdefault(r["id"], {"id": r["id"], "verdict": r["verdict"], "priority": r["priority"], "action": r["action"], "count": 0, "hosts": set(), "examples": []})
        k["count"] += 1
        host = c["a_guid"] if _in(c["a_class"], ["plate", "frame", "foundation", "opening", "guard", "stair"], rules["classes"]) else c["b_guid"]
        k["hosts"].add(host)
        if len(k["examples"]) < 3:
            k["examples"].append({"a": c["a_name"], "b": c["b_name"], "depth_mm": c.get("depth_mm"), "point_mm": c.get("point_mm")})
    cats = sorted(({**v, "hosts": len(v["hosts"])} for v in by.values()), key=lambda x: (x["priority"], -x["count"]))
    total = sum(c["count"] for c in cats)
    verdicts = {}
    for c in cats:
        verdicts[c["verdict"]] = verdicts.get(c["verdict"], 0) + c["count"]
    return {"schema": "cadfabric.clash_triage.v1", "status": rules.get("status"), "disclaimer": rules.get("disclaimer"), "total": total,
            "by_verdict": verdicts, "categories": cats}
