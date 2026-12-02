"""Domain-neutral engineering verification harness (`mech` mode).

Dual-use module (pure Python stdlib, zero external dependencies):
1. Host: `inspect_calc_script(source)` validates AST safety of advisor-written
   calculation scripts before execution in the Docker sandbox.
2. Sandbox (`python calc.py`): provides `CalcSuite` and `safety_factor` for
   machine-readable `CALC {...}` verification across any engineering domain
   (re-exporting optional domain helpers from `englib_structural` for compat).
"""
import ast
import json
import math

ALLOWED_IMPORTS = {
    "math", "json", "os", "sys", "re", "itertools", "statistics",
    "collections", "functools", "englib", "englib_structural",
}
FORBIDDEN_CALLS = {"eval", "exec", "compile", "__import__", "system", "popen", "open"}

ENGLIB_DOC = """`englib` sandbox verification API (`import englib`):
- `suite = englib.CalcSuite(params={...})`
- `suite.check(id, ok_or_fn, text="", detail="")` -> records named check (`fn` returns `(bool, detail)` or `(ok, text, detail)`)
- `suite.set_param(key, value)` -> stores verified numeric dimensions/parameters for `spec.md` & `plan.py`
- `suite.emit()` -> prints required `CALC {...}` JSON line
- `englib.safety_factor(capacity, demand)` -> `{"sf": ..., "utilization": ...}` (domain-neutral ratio helper; returns `sf=999.0` when `demand <= 0`)"""


def safety_factor(capacity, demand):
    """Domain-neutral safety factor (`capacity / demand`) and utilization (`demand / capacity`)."""
    cap = float(capacity)
    dem = float(demand)
    if dem <= 0.0:
        return {"sf": 999.0 if cap >= 0.0 else 0.0, "utilization": 0.0}
    if cap <= 0.0:
        return {"sf": 0.0, "utilization": 999.0}
    return {"sf": cap / dem, "utilization": dem / cap}


def inspect_calc_script(source):
    """Validate AST safety of a generated engineering calculation script -> problem description or ''."""
    if not source or not str(source).strip():
        return "empty script"
    try:
        tree = ast.parse(source)
    except SyntaxError as err:
        return "SyntaxError at line %s: %s" % (err.lineno, err.msg)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root not in ALLOWED_IMPORTS:
                    return "forbidden import %r" % alias.name
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".")[0]
            if root not in ALLOWED_IMPORTS:
                return "forbidden import from %r" % node.module
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                return "forbidden call %r" % node.func.id
            elif isinstance(node.func, ast.Attribute) and node.func.attr in FORBIDDEN_CALLS:
                return "forbidden call %r" % node.func.attr
    return ""


class CalcSuite:
    """Collector and JSON reporter for sandbox verification scripts."""

    def __init__(self, params=None):
        self.params = dict(params or {})
        self.results = []

    def set_param(self, key, value):
        self.params[str(key)] = value
        return value

    def check(self, check_id, ok_or_fn, text="", detail=""):
        cid = str(check_id or ("C%d" % (len(self.results) + 1))).strip()
        txt = str(text or cid).strip()
        det = str(detail or "").strip()
        ok = False
        if callable(ok_or_fn):
            try:
                res = ok_or_fn()
                if isinstance(res, tuple):
                    if len(res) >= 3:
                        ok, txt, det = bool(res[0]), str(res[1] or txt), str(res[2] or det)
                    elif len(res) == 2:
                        ok, det = bool(res[0]), str(res[1] or det)
                    elif len(res) == 1:
                        ok = bool(res[0])
                else:
                    ok = bool(res)
            except Exception as err:
                ok = False
                det = "%s: %s" % (type(err).__name__, err)
        else:
            ok = bool(ok_or_fn)
        self.results.append({"id": cid, "ok": ok, "text": txt, "detail": det})
        return ok

    def summary(self):
        passed = sum(1 for r in self.results if r["ok"])
        return {
            "passed": passed,
            "total": len(self.results),
            "results": self.results,
            "params": self.params,
        }

    def emit(self):
        payload = self.summary()
        print("CALC " + json.dumps(payload, ensure_ascii=False))
        return payload


try:  # Optional structural helpers (packaged for `structural-eurocode` skill & backward compatibility)
    from .englib_structural import (
        IMPERFECTION,
        bolt_iso,
        chs,
        concrete_cone_ec2,
        ec3_buckling,
        hbeam,
        hydraulic_thrust_kN,
        p_delta_factor,
        pier_stability,
        pin_ec3,
        rhs,
        shs,
        stepped_column_flex,
        tilt_up_kinematics,
        wire_rope_6x36,
    )
except ImportError:  # Flat sandbox module layout (`python calc.py`)
    try:
        from englib_structural import (  # type: ignore[no-redef]
            IMPERFECTION,
            bolt_iso,
            chs,
            concrete_cone_ec2,
            ec3_buckling,
            hbeam,
            hydraulic_thrust_kN,
            p_delta_factor,
            pier_stability,
            pin_ec3,
            rhs,
            shs,
            stepped_column_flex,
            tilt_up_kinematics,
            wire_rope_6x36,
        )
    except ImportError:
        pass
