"""Studio tools = a few GENERIC primitives. All domain knowledge (which report, which list, what counts as a problem,
severity, wording, who is responsible, which proposal files exist) is data: presets in studio_checks.json (layered
base <- office <- project) and per-step overrides in the pipeline. A new discipline, report or proposer is added by
data, not code; a step can only run these primitives, so editing the pipeline never runs arbitrary code.

Markup (phiếu góp ý): {"severity", "title_vi", "evidence", "gate", "targets", "needs": machine|human, "assignee",
"proposed_patch": {"operations": [...]} | None}. Tools never invent engineering values: a machine patch only comes
from a file a deterministic proposer wrote.
"""
import glob as _glob
import json
import os
import re

SEVERITIES = ("BLOCKER", "MAJOR", "MINOR", "INFO")
NEEDS = ("human", "machine")
OPS = ("eq", "ne", "in", "not_in", "falsy", "truthy", "exists", "missing", "lt", "gt")
CHECKS_FILE = "studio_checks.json"


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


# ------------------------------------------------------------------ data helpers (no eval, no attribute access)
def get_path(obj, path):
    """Dotted lookup in dicts/lists: 'a.b.0.c'. '' -> obj. Missing -> None."""
    if path in (None, ""):
        return obj
    for part in str(path).split("."):
        if isinstance(obj, dict):
            obj = obj.get(part)
        elif isinstance(obj, list) and part.lstrip("-").isdigit():
            i = int(part)
            obj = obj[i] if -len(obj) <= i < len(obj) else None
        else:
            return None
    return obj


def _show(v, limit=6):
    if v is None:
        return "?"
    if isinstance(v, list):
        return "; ".join(_show(x) for x in v[:limit]) + (" …" if len(v) > limit else "")
    if isinstance(v, dict):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


_TPL = re.compile(r"\{([$A-Za-z0-9_.\-]+)\}")


def render(tpl, item, root=None, extra=None):
    """'{field}', '{a.b}', '{$root.x.y}' and extra names; nothing else is interpreted."""
    def rep(m):
        name = m.group(1)
        if extra and name in extra:
            return _show(extra[name])
        if name.startswith("$root."):
            return _show(get_path(root, name[6:]))
        return _show(get_path(item, name))
    return _TPL.sub(rep, str(tpl or ""))


def match(item, conds) -> bool:
    for c in conds or []:
        v = get_path(item, c.get("field"))
        op, ref = c.get("op", "eq"), c.get("value")
        ok = {"eq": lambda: v == ref, "ne": lambda: v != ref, "in": lambda: v in (ref or []), "not_in": lambda: v not in (ref or []),
              "falsy": lambda: not v, "truthy": lambda: bool(v), "exists": lambda: v is not None, "missing": lambda: v is None,
              "lt": lambda: isinstance(v, (int, float)) and v < ref, "gt": lambda: isinstance(v, (int, float)) and v > ref}[op]()
        if not ok:
            return False
    return True


def _pick(rules, item, default):
    """rules: {"field": f, "map": {value: out}, "default": d}  or  [{"when": [conds], "value"|"field": ...}, ...]."""
    if isinstance(rules, dict):
        return (rules.get("map") or {}).get(get_path(item, rules.get("field")), rules.get("default", default))
    for r in rules or []:
        if match(item, r.get("when")):
            return r["value"] if "value" in r else get_path(item, r.get("field"))
    return default


def safe_rel(path) -> bool:
    return isinstance(path, str) and path != "" and not os.path.isabs(path) and ".." not in path.replace("\\", "/").split("/")


def _resolve(ctx, path, base="rev"):
    return os.path.join(ctx["rdir"] if base == "rev" else ctx["project_dir"], path)


def role_owned_gates(pipeline: dict, role: str, all_gates: list) -> list:
    """Gates a role answers for: `owned_gates` of the role in the pipeline (data), else the R role of the design-process
    steps. The chair also takes every gate nobody owns, so no failed gate is lost."""
    from ..design_process import STEPS
    roles = {r["id"]: r for r in pipeline.get("roles") or []}

    def owned(rid):
        if isinstance(roles.get(rid, {}).get("owned_gates"), list):
            return list(roles[rid]["owned_gates"])
        return sorted({g for s in STEPS if s[3] == rid for g in s[8] if g != "ALL"})

    mine = set(owned(role))
    if role == (pipeline.get("arbitration") or {}).get("chair"):
        claimed = {g for rid in roles for g in owned(rid)}
        mine |= {g for g in all_gates if g not in claimed}
    return sorted(mine)


def _missing_markup(spec, default_title):
    if not spec:
        return []
    return [{"severity": spec.get("severity", "INFO"), "needs": spec.get("needs", "machine"), "gate": None, "targets": [],
             "title_vi": spec.get("title_vi") or default_title, "evidence": spec.get("evidence", ""), "assignee": spec.get("assignee")}]


# ------------------------------------------------------------------ primitive 1: any JSON report -> markups
def t_report_items(ctx, p):
    doc = _load(_resolve(ctx, p["path"], p.get("base", "rev")))
    if doc is None:
        return _missing_markup(p.get("on_missing"), f"Chưa có {p['path']}")
    raw = get_path(doc, p.get("items", ""))
    if raw is None:
        return []
    raw = [raw] if isinstance(raw, dict) else [it for it in raw if isinstance(it, dict)]
    items = [it for it in raw if match(it, p.get("where"))]
    gf = p.get("gate_field")
    if gf and p.get("only"):
        items = [it for it in items if get_path(it, gf) in p["only"]]
    elif gf and p.get("owned_gates"):
        want = set(role_owned_gates(ctx["pipeline"], ctx["role"], [get_path(it, gf) for it in raw]))
        items = [it for it in items if get_path(it, gf) in want]
    if not items:
        return []
    if p.get("group_by"):   # one markup summarising the whole list
        groups = sorted({_show(get_path(it, p["group_by"])) for it in items})
        n = int(p.get("max_list", 30))
        extra = {"count": len(items), "n_groups": len(groups), "groups": ", ".join(groups[:n]) + (" …" if len(groups) > n else "")}
        first = items[0]
        return [{"severity": _pick(p.get("severity_by"), first, p.get("severity", "MAJOR")), "needs": p.get("needs", "human"), "gate": None,
                 "targets": [], "assignee": p.get("assignee"),
                 "title_vi": render(p.get("title", "{count} mục"), first, doc, extra)[:300],
                 "evidence": render(p.get("evidence", "{groups}"), first, doc, extra)[:600]}]
    out = []
    for it in items[: int(p.get("max_items", 200))]:
        tv = get_path(it, p["targets_field"]) if p.get("targets_field") else None
        out.append({"severity": _pick(p.get("severity_by"), it, p.get("severity", "MAJOR")),
                    "needs": _pick(p.get("needs_by"), it, p.get("needs", "human")),
                    "gate": get_path(it, gf) if gf else None,
                    "targets": [str(x) for x in (tv if isinstance(tv, list) else [tv] if tv else [])],
                    "assignee": _pick(p.get("assignee_by"), it, p.get("assignee")),
                    "title_vi": render(p.get("title", "{id}"), it, doc)[:300],
                    "evidence": render(p.get("evidence", ""), it, doc)[:600]})
    return out


# ------------------------------------------------------------------ primitive 2: required inputs only people can supply
def t_input_present(ctx, p):
    out = []
    for i in p.get("inputs") or []:
        where, path = i.get("where", "spec"), i.get("path", "")
        if where == "spec":
            present = any(get_path(ctx["spec"], alt) for alt in str(path).split("|"))
        else:
            doc = _load(_resolve(ctx, path, "project" if where == "project_file" else "rev"))
            present = doc is not None and (not i.get("field") or bool(get_path(doc, i["field"])))
        if not present:
            out.append({"severity": i.get("severity", "MAJOR"), "needs": "human", "gate": i.get("gate"), "targets": [],
                        "assignee": i.get("assignee"), "title_vi": i.get("title_vi") or f"Thiếu dữ liệu đầu vào: {i.get('id')}",
                        "evidence": i.get("hint", "")})
    return out


# ------------------------------------------------------------------ primitive 3: patches written by deterministic proposers
def _proposal(ctx, src, env):
    ops = (env or {}).get("operations") or []
    if not ops:
        return None
    info = (_load(_resolve(ctx, src["info"])) if src.get("info") else env) or {}
    extra = {"n_ops": len(ops)}
    return {"severity": env.get("severity") or src.get("severity", "MAJOR"), "needs": "machine",
            "gate": env.get("gate") or src.get("gate"),
            "targets": sorted({str(o.get("target_id") or o.get("storey_id")) for o in ops if o.get("target_id") or o.get("storey_id")}),
            "assignee": src.get("assignee"),
            "title_vi": (env.get("title_vi") or render(src.get("title", "Đề xuất sửa ({n_ops} thao tác)"), info, info, extra))[:300],
            "evidence": (env.get("evidence") or render(src.get("evidence", ""), info, info, extra))[:600],
            "proposed_patch": {"operations": ops}}


def t_machine_proposals(ctx, p):
    out, seen = [], set()
    for src in p.get("sources") or []:
        full = _resolve(ctx, src["path"])
        seen.add(os.path.abspath(full))
        m = _proposal(ctx, src, _load(full))
        if m:
            out.append(m)
    if p.get("glob"):   # self-describing envelopes: {"operations", "title_vi", "gate", "severity", "evidence"}
        for f in sorted(_glob.glob(_resolve(ctx, p["glob"]))):
            if os.path.abspath(f) not in seen:
                m = _proposal(ctx, {}, _load(f))
                if m:
                    out.append(m)
    return out


# ------------------------------------------------------------------ primitive 4: office review checklist (learned + approved)
def t_office_checklist(ctx, p):
    from ..practice_learning import review_checklist
    return [{"severity": p.get("severity", "INFO"), "gate": it.get("topic"), "needs": "human", "targets": [], "assignee": p.get("assignee"),
             "title_vi": f"Mục rà soát văn phòng: {it['text_vi']}", "evidence": f"duyệt bởi {it.get('approved_by')}"} for it in review_checklist()]


# ------------------------------------------------------------------ validation of the data each primitive reads
def _cond_errs(conds, where):
    if conds is None:
        return []
    if not isinstance(conds, list):
        return [f"{where}: phải là danh sách điều kiện"]
    errs = []
    for c in conds:
        if not isinstance(c, dict) or not isinstance(c.get("field"), str):
            errs.append(f"{where}: mỗi điều kiện cần 'field'")
        elif c.get("op", "eq") not in OPS:
            errs.append(f"{where}: op '{c.get('op')}' không hỗ trợ ({', '.join(OPS)})")
    return errs


def _pick_errs(rules, where, allowed=None):
    if rules is None:
        return []
    if isinstance(rules, dict):
        vals = list((rules.get("map") or {}).values()) + ([rules["default"]] if "default" in rules else [])
        bad = [v for v in vals if allowed and v not in allowed]
        return [f"{where}: giá trị {bad} không hợp lệ"] if bad else []
    if not isinstance(rules, list):
        return [f"{where}: phải là object {{field,map}} hoặc danh sách luật"]
    errs = []
    for r in rules:
        if not isinstance(r, dict):
            errs.append(f"{where}: mỗi luật phải là object")
            continue
        errs += _cond_errs(r.get("when"), where)
        if allowed and "value" in r and r["value"] not in allowed:
            errs.append(f"{where}: giá trị '{r['value']}' không hợp lệ")
    return errs


def _v_common(p):
    errs = []
    if p.get("severity") is not None and p["severity"] not in SEVERITIES:
        errs.append(f"severity phải là {'/'.join(SEVERITIES)}")
    if p.get("needs") is not None and p["needs"] not in NEEDS:
        errs.append("needs phải là human/machine")
    om = p.get("on_missing")
    if om is not None and (not isinstance(om, dict) or om.get("severity", "INFO") not in SEVERITIES):
        errs.append("on_missing phải là object có severity hợp lệ")
    return errs


def v_report_items(p):
    errs = _v_common(p)
    if not safe_rel(p.get("path")):
        errs.append("path phải là đường dẫn tương đối trong revision/dự án (không '..', không tuyệt đối)")
    if p.get("base", "rev") not in ("rev", "project"):
        errs.append("base phải là rev/project")
    errs += _cond_errs(p.get("where"), "where")
    errs += _pick_errs(p.get("severity_by"), "severity_by", SEVERITIES)
    errs += _pick_errs(p.get("needs_by"), "needs_by", NEEDS)
    errs += _pick_errs(p.get("assignee_by"), "assignee_by")
    return errs


def v_input_present(p):
    errs = _v_common(p)
    for i in p.get("inputs") or []:
        if not isinstance(i, dict) or i.get("where", "spec") not in ("spec", "project_file", "rev_file"):
            errs.append("inputs[].where phải là spec/project_file/rev_file")
        elif i.get("where", "spec") != "spec" and not safe_rel(i.get("path")):
            errs.append(f"inputs[{i.get('id')}].path không an toàn")
        elif i.get("severity", "MAJOR") not in SEVERITIES:
            errs.append(f"inputs[{i.get('id')}].severity không hợp lệ")
    return errs


def v_machine_proposals(p):
    errs = _v_common(p)
    for s in p.get("sources") or []:
        if not isinstance(s, dict) or not safe_rel(s.get("path")) or (s.get("info") and not safe_rel(s["info"])):
            errs.append("sources[].path/info phải là đường dẫn tương đối an toàn")
        elif s.get("severity", "MAJOR") not in SEVERITIES:
            errs.append("sources[].severity không hợp lệ")
    if p.get("glob") and not safe_rel(p["glob"]):
        errs.append("glob không an toàn")
    return errs


NONE = type(None)
# id -> (function, {param: (types, default, description)}, description, validator)
REGISTRY = {
    "report_items": (t_report_items, {
        "path": (str, "", "file JSON trong revision (hoặc dự án nếu base=project)"),
        "base": (str, "rev", "rev | project"),
        "items": (str, "", "đường dẫn chấm tới danh sách trong file ('' = cả file)"),
        "where": ((list, NONE), None, "điều kiện lọc [{field, op, value}]"),
        "gate_field": ((str, NONE), None, "trường mã cổng"),
        "owned_gates": (bool, False, "chỉ lấy cổng vai này phụ trách"),
        "only": ((list, NONE), None, "chỉ lấy các giá trị gate_field này"),
        "severity": (str, "MAJOR", "mức mặc định"),
        "severity_by": ((dict, list, NONE), None, "mức theo trường {field,map,default} hoặc luật [{when,value}]"),
        "needs": (str, "human", "human | machine"),
        "needs_by": ((dict, list, NONE), None, "human/machine theo trường"),
        "assignee": ((str, NONE), None, "vai chịu trách nhiệm (mặc định: vai của bước)"),
        "assignee_by": ((dict, list, NONE), None, "vai theo trường/luật [{when, field|value}]"),
        "title": (str, "{id}", "mẫu câu: {trường}, {a.b}, {$root.x}"),
        "evidence": (str, "", "mẫu bằng chứng"),
        "targets_field": ((str, NONE), None, "trường chứa mã cấu kiện"),
        "group_by": ((str, NONE), None, "gộp thành 1 phiếu theo trường; mẫu có {count} {n_groups} {groups}"),
        "max_items": (int, 200, "số phiếu tối đa"),
        "max_list": (int, 30, "số nhóm liệt kê tối đa"),
        "on_missing": ((dict, NONE), None, "phiếu khi thiếu file {severity, needs, title_vi}; null = im lặng"),
    }, "Đọc BẤT KỲ báo cáo JSON nào, lọc theo điều kiện, ra phiếu theo mẫu", v_report_items),
    "input_present": (t_input_present, {
        "inputs": (list, [], "[{id, where: spec|project_file|rev_file, path ('a|b' = một trong), field, title_vi, hint, severity, assignee}]"),
    }, "Báo dữ liệu đầu vào chỉ người cung cấp được còn thiếu", v_input_present),
    "machine_proposals": (t_machine_proposals, {
        "sources": (list, [], "[{path, info, gate, severity, title, evidence, assignee}] — patch do bộ đề xuất tất định ghi"),
        "glob": ((str, NONE), None, "phong bì đề xuất tự mô tả, vd build/proposals/*.json"),
    }, "Đưa SpecPatch do máy tính sẵn vào họp (máy không tự bịa thông số)", v_machine_proposals),
    "office_checklist": (t_office_checklist, {
        "severity": (str, "INFO", "mức"),
        "assignee": ((str, NONE), None, "vai chịu trách nhiệm"),
    }, "Mục rà soát văn phòng đã duyệt (học từ dự án trước)", _v_common),
}


# ------------------------------------------------------------------ presets library (data, layered)
def _base_checks_path():
    from ..lib_store import _base_dir
    return os.path.join(_base_dir(), "studio", CHECKS_FILE)


def load_checks(project_dir: str = None) -> dict:
    """Named presets {name: {tool, params, description_vi}}; office then project files add/replace by name (null removes)."""
    from ..lib_store import office_dir
    out = dict((_load(_base_checks_path()) or {}).get("checks") or {})
    for d in (office_dir(), project_dir):
        if d:
            for k, v in ((_load(os.path.join(d, CHECKS_FILE)) or {}).get("checks") or {}).items():
                if v is None:
                    out.pop(k, None)
                else:
                    out[k] = v
    return out


def checks_source(project_dir: str = None) -> dict:
    from ..lib_store import office_dir
    od = office_dir()
    return {"base": _base_checks_path(), "office": os.path.join(od, CHECKS_FILE) if od else None,
            "project": os.path.join(project_dir, CHECKS_FILE) if project_dir else None}


def resolve_params(tool: str, params: dict, checks: dict) -> tuple:
    """defaults <- preset params <- step params (any field can be overridden). -> (merged, errors)."""
    if tool not in REGISTRY:
        return {}, [f"công cụ '{tool}' không có ({', '.join(sorted(REGISTRY))})"]
    _fn, schema, _d, validator = REGISTRY[tool]
    params = dict(params or {})
    merged = {k: v[1] for k, v in schema.items()}
    errs = []
    pre = params.pop("preset", None)
    if pre is not None:
        c = checks.get(pre)
        if not c:
            errs.append(f"preset '{pre}' không có trong thư viện phép kiểm")
        elif c.get("tool") != tool:
            errs.append(f"preset '{pre}' dành cho công cụ '{c.get('tool')}', không phải '{tool}'")
        else:
            merged.update(c.get("params") or {})
    merged.update(params)
    for k, v in merged.items():
        if k not in schema:
            errs.append(f"tham số lạ '{k}' cho {tool}")
        elif not isinstance(v, schema[k][0]) or (schema[k][0] is int and isinstance(v, bool)):
            errs.append(f"tham số '{k}' sai kiểu")
    if not errs:
        errs += validator(merged)
    return merged, errs


def validate_checks(checks: dict) -> list:
    errs = []
    for name, c in (checks or {}).items():
        if not isinstance(c, dict) or c.get("tool") not in REGISTRY:
            errs.append(f"phép kiểm '{name}': tool phải là một trong {', '.join(sorted(REGISTRY))}")
            continue
        _m, e = resolve_params(c["tool"], c.get("params") or {}, {})
        errs += [f"phép kiểm '{name}': {x}" for x in e]
    return errs


def describe() -> dict:
    def tn(t):
        return [x.__name__ for x in t] if isinstance(t, tuple) else [t.__name__]
    return {tid: {"description_vi": d, "params": {k: {"type": tn(v[0]), "default": v[1], "description_vi": v[2]} for k, v in schema.items()}}
            for tid, (_fn, schema, d, _v) in REGISTRY.items()}
