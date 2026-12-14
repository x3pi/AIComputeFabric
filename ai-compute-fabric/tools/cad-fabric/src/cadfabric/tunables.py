"""Operational tunables (timeouts, retries, limits): one registry, layered overrides, no numbers hidden in code.

Layers (later wins):  arch_libraries/tunables/tunables.json  <  config.json "tunables" {key: value}
                      <  <project_dir>/tunables.json {key: value}  <  env CADFABRIC_TUNE_<KEY>  (dots -> "__", upper case)
Example: archviz.blender_timeout_s  ->  CADFABRIC_TUNE_ARCHVIZ__BLENDER_TIMEOUT_S=7200
An unknown key is an error on purpose: every tunable must be registered (type, bounds, unit, doc) so it can be listed and tested.
"""
import json
import os

_REG = None
_KW = None


def keyword_groups() -> dict:
    global _KW
    if _KW is None:
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "arch_libraries", "tunables", "keyword_rules.json")
        with open(p, encoding="utf-8") as f:
            _KW = {k: tuple(v) for k, v in (json.load(f).get("groups") or {}).items()}
    return _KW


def keywords(group: str) -> tuple:
    return keyword_groups()[group]


def has_keyword(text: str, group: str) -> bool:
    s = str(text or "")
    for kw in keywords(group):
        if kw in s:
            return True
    return False


def registry() -> dict:
    global _REG
    if _REG is None:
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "arch_libraries", "tunables", "tunables.json")
        with open(p, encoding="utf-8") as f:
            _REG = json.load(f)["params"]
    return _REG


def env_name(key: str) -> str:
    return "CADFABRIC_TUNE_" + key.replace(".", "__").upper()


def _coerce(key: str, spec: dict, v):
    t = spec.get("type", "str")
    try:
        if t == "int":
            x = int(float(v))
        elif t == "float":
            x = float(v)
        elif t == "bool":
            x = v if isinstance(v, bool) else str(v).strip().lower() in ("1", "true", "yes", "on")
        elif t == "list":
            x = v if isinstance(v, list) else [s.strip() for s in str(v).split(",") if s.strip()]
        else:
            x = str(v)
    except (TypeError, ValueError):
        raise ValueError("tunable %s: giá trị %r không phải kiểu %s" % (key, v, t))
    if t in ("int", "float"):
        if "min" in spec and x < spec["min"]:
            x = type(x)(spec["min"])
        if "max" in spec and x > spec["max"]:
            x = type(x)(spec["max"])
    return x


def _read(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def get(key: str, project_dir: str = None):
    spec = registry().get(key)
    if spec is None:
        raise KeyError("tunable chưa đăng ký: %s (thêm vào arch_libraries/tunables/tunables.json)" % key)
    val = spec["value"]
    try:
        from . import config
        user = (config.load().get("tunables") or {}) if config.config_path() else {}
    except SystemExit:
        user = {}
    for layer in (user, _read(os.path.join(project_dir, "tunables.json")) if project_dir else {}, {key: os.environ[env_name(key)]} if env_name(key) in os.environ else {}):
        if key in layer:
            try:
                val = _coerce(key, spec, layer[key])
            except ValueError:
                pass                       # a bad override never breaks a run: keep the lower layer
    return _coerce(key, spec, val)


def describe(project_dir: str = None) -> list:
    out = []
    for k, s in sorted(registry().items()):
        out.append({"key": k, "value": get(k, project_dir), "default": s["value"], "unit": s.get("unit", ""), "doc": s.get("doc", ""), "env": env_name(k)})
    return out
