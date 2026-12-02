"""Parametric override support (`PARAMS` in `plan.py` / `part.py` -> zero-token rebuilds).

Usage:
  1. `plan.py` or `part.py` declares top-level `PARAMS = {"shaft_d": {"value": 20, "min": 10, "max": 60, "unit": "mm"}, "wall": 4}`
  2. Overrides live in `<project>/work/params.json` (`{"shaft_d": 25}`).
  3. On build, `override_prelude(overrides)` updates `PARAMS` and matching globals before tasks/assemble run.
"""
import ast
import json
import os
import re

PARAMS_FILE = "work/params.json"


def _normalize_entry(name, spec):
    if isinstance(spec, dict) and "value" in spec:
        val = spec["value"]
        out = {
            "name": name,
            "value": val,
            "default": spec.get("default", val),
            "type": spec.get("type") or ("bool" if isinstance(val, bool) else "int" if isinstance(val, int) else "float" if isinstance(val, float) else "str"),
            "min": spec.get("min"),
            "max": spec.get("max"),
            "step": spec.get("step"),
            "unit": str(spec.get("unit") or ""),
            "label": str(spec.get("label") or name),
            "rich": True,
        }
        return out
    typ = "bool" if isinstance(spec, bool) else "int" if isinstance(spec, int) else "float" if isinstance(spec, float) else "str"
    return {
        "name": name, "value": spec, "default": spec, "type": typ,
        "min": None, "max": None, "step": None, "unit": "", "label": name, "rich": False,
    }


def extract_params(source):
    """Safely extract top-level `PARAMS = {...}` from Python source via AST -> {name: normalized_spec}."""
    if not source:
        return {}
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}
    found = {}
    for node in tree.body:
        target_ok = False
        val_node = None
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == "PARAMS":
                    target_ok = True
                    val_node = node.value
                    break
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id == "PARAMS":
                target_ok = True
                val_node = node.value
        if target_ok and val_node is not None:
            try:
                raw = ast.literal_eval(val_node)
            except (ValueError, SyntaxError):
                continue
            if isinstance(raw, dict):
                for k, v in raw.items():
                    if isinstance(k, str) and k.isidentifier():
                        found[k] = _normalize_entry(k, v)
    return found


def parse_value(raw):
    """Parse CLI/string parameter value cleanly into bool | int | float | str."""
    if isinstance(raw, (bool, int, float)):
        return raw
    s = str(raw).strip()
    low = s.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if re.fullmatch(r"[+-]?\d+", s):
        return int(s)
    try:
        return float(s)
    except ValueError:
        return s


def parse_set_args(items):
    """Parse `['k=v', ...]` into `{k: typed_value}`."""
    out = {}
    for item in items or ():
        s = str(item or "").strip()
        if "=" not in s:
            raise ValueError("expected KEY=VALUE for --set, got %r" % item)
        k, v = s.split("=", 1)
        k = k.strip()
        if not k or not k.isidentifier():
            raise ValueError("invalid parameter name %r" % k)
        out[k] = parse_value(v)
    return out


def load_overrides(project_dir):
    """Read `<project>/work/params.json` -> dict."""
    p = os.path.join(project_dir, PARAMS_FILE)
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_overrides(project_dir, overrides):
    """Persist overrides cleanly to `<project>/work/params.json`."""
    p = os.path.join(project_dir, PARAMS_FILE)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    clean = {str(k): v for k, v in (overrides or {}).items() if str(k).isidentifier()}
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(clean, f, indent=2)
    os.replace(p + ".tmp", p)
    return clean


def resolve_params(project_dir):
    """Merge declared `PARAMS` from `plan.py` or `part.py` with `work/params.json` overrides -> list[dict]."""
    src = ""
    for rel in ("plan.py", "part.py"):
        fp = os.path.join(project_dir, rel)
        if os.path.isfile(fp):
            try:
                with open(fp, encoding="utf-8") as f:
                    src = f.read()
                break
            except OSError:
                pass
    declared = extract_params(src)
    overrides = load_overrides(project_dir)
    for k, v in overrides.items():
        if k in declared:
            declared[k]["value"] = v
            declared[k]["overridden"] = True
        else:
            ent = _normalize_entry(k, v)
            ent["overridden"] = True
            declared[k] = ent
    return list(declared.values())


def override_prelude(overrides):
    """Return Python snippet injected after `plan.py`/`part.py` to apply parameter overrides."""
    if not overrides:
        return ""
    payload = json.dumps(overrides)
    return (
        "\n# --- parameter overrides (cadfabric zero-token rebuild) ---\n"
        "_CF_OVERRIDES = " + payload + "\n"
        "_CF_P = globals().get('PARAMS')\n"
        "if isinstance(_CF_P, dict):\n"
        "    for _k, _v in _CF_OVERRIDES.items():\n"
        "        if isinstance(_CF_P.get(_k), dict) and 'value' in _CF_P[_k]:\n"
        "            _CF_P[_k]['value'] = _v\n"
        "        else:\n"
        "            _CF_P[_k] = _v\n"
        "        if _k in globals():\n"
        "            globals()[_k] = _v\n"
        "else:\n"
        "    for _k, _v in _CF_OVERRIDES.items():\n"
        "        if _k in globals():\n"
        "            globals()[_k] = _v\n"
    )

