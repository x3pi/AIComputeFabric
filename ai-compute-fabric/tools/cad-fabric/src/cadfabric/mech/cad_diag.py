"""Dynamic live runtime & AST API introspector for the mechanical CAD sandbox.

Never hardcodes static advice strings for one bug: inspects the live `build123d` / `cadlib` /
Python objects in memory (`inspect.signature`, `dir()`, enum classes, nested properties) and
audits all module attribute/signature mismatches across the submitted file in one pass.
"""
import ast
import difflib
import inspect
import os
import traceback
import types

_MAX_ITEMS = 10


def _public_names(obj):
    return [n for n in dir(obj) if not n.startswith("_")]


def _signature_of(target):
    """Return `(Signature | None, display_str)` inspecting `cls.__init__` when `target` is a class."""
    try:
        if isinstance(target, type):
            sig = inspect.signature(target.__init__)
            params = list(sig.parameters.values())
            if params and params[0].name in ("self", "cls"):
                sig = sig.replace(parameters=params[1:])
        else:
            sig = inspect.signature(target)
        name = getattr(target, "__name__", type(target).__name__)
        return sig, "%s%s" % (name, sig)
    except (TypeError, ValueError):
        return None, ""


def _enum_member_hints(mod_obj, missing):
    """Find enum/class containers on `mod_obj` holding `missing` (or close case-insensitive name)."""
    hints = []
    target_low = missing.lower()
    if target_low.endswith("_axis") and len(target_low) > 5:
        target_low = target_low[:-5]
    for cls_name in _public_names(mod_obj):
        if not cls_name[0].isupper() or cls_name.endswith("Meta"):
            continue
        cls_obj = getattr(mod_obj, cls_name, None)
        if cls_obj is None:
            continue
        members = _public_names(cls_obj)
        if isinstance(cls_obj, type):
            for mn in _public_names(type(cls_obj)):
                if mn not in members:
                    members.append(mn)
        for member in members:
            if member == missing or member.lower() == target_low:
                hints.append("%s.%s.%s" % (mod_obj.__name__.split(".")[-1], cls_name, member))
    return hints[:4]


def _check_call_against_sig(call_node, target):
    """Validate positional & keyword args in `ast.Call` against live `target` signature -> error or ''."""
    sig, disp = _signature_of(target)
    if sig is None:
        return ""
    params = list(sig.parameters.values())
    has_var_pos = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params)
    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params)
    pos_params = [p for p in params if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)]
    valid_kw = {p.name for p in params if p.kind in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)}

    if any(isinstance(k, ast.keyword) and k.arg is None for k in call_node.keywords):
        return ""  # dynamic **kwargs unpack cannot be checked statically

    kw_names = [k.arg for k in call_node.keywords if k.arg is not None]
    if not has_var_kw:
        bad_kw = [k for k in kw_names if k not in valid_kw]
        if bad_kw:
            return "unexpected keyword %s; live signature: %s" % (", ".join(repr(k) for k in bad_kw), disp)

    has_star = any(isinstance(a, ast.Starred) for a in call_node.args)
    if not has_star:
        n_pos = len(call_node.args)
        if not has_var_pos and n_pos > len(pos_params):
            return "too many positional arguments (%d > %d); live signature: %s" % (n_pos, len(pos_params), disp)
        assigned = {p.name for p in pos_params[:n_pos]} | set(kw_names)
        missing_req = [
            p.name for p in params
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)
            and p.default is inspect.Parameter.empty
            and p.name not in assigned
        ]
        if missing_req:
            return "missing required argument(s) %s; live signature: %s" % (", ".join(repr(m) for m in missing_req), disp)
    return ""


def audit_module_calls(source, namespace=None):
    """Statically walk `source` and verify module attributes and call signatures against `namespace`."""
    if not source or not namespace:
        return []
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []

    findings = []
    seen = set()

    def _add(lineno, msg):
        key = (lineno, msg)
        if key not in seen and len(findings) < _MAX_ITEMS:
            seen.add(key)
            findings.append("line %d: %s" % (lineno, msg))

    # Map call nodes to their func attribute node so we check missing attrs cleanly without double reporting
    call_func_ids = {id(n.func): n for n in ast.walk(tree) if isinstance(n, ast.Call)}

    for node in ast.walk(tree):
        if not (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)):
            continue
        mod_alias = node.value.id
        mod_obj = namespace.get(mod_alias)
        if not isinstance(mod_obj, types.ModuleType):
            continue
        attr = node.attr
        if not hasattr(mod_obj, attr):
            names = _public_names(mod_obj)
            close = difflib.get_close_matches(attr, names, n=4, cutoff=0.55)
            enum_hits = _enum_member_hints(mod_obj, attr)
            hints = enum_hits + [m for m in close if m not in enum_hits]
            hint_txt = (" — did you mean: %s?" % ", ".join(hints)) if hints else ""
            _add(getattr(node, "lineno", 0), "`%s.%s` does not exist%s" % (mod_alias, attr, hint_txt))
            continue

        call_node = call_func_ids.get(id(node))
        if call_node is not None:
            target = getattr(mod_obj, attr)
            err = _check_call_against_sig(call_node, target)
            if err:
                _add(getattr(call_node, "lineno", 0), "`%s.%s(...)`: %s" % (mod_alias, attr, err))

    return findings


def _describe_attribute_error(exc):
    """Introspect the live receiver of a Python 3.12 `AttributeError`."""
    obj = getattr(exc, "obj", None)
    missing = getattr(exc, "name", "") or ""
    if obj is None:
        return []
    lines = []
    tname = "%s.%s" % (type(obj).__module__, type(obj).__name__) if not isinstance(obj, types.ModuleType) else ("module %s" % obj.__name__)
    names = _public_names(obj)
    close = difflib.get_close_matches(missing, names, n=5, cutoff=0.45)
    enum_hits = _enum_member_hints(obj, missing) if isinstance(obj, types.ModuleType) else []
    lines.append("AttributeError target: `%s` has no `.%s`." % (tname, missing))
    if enum_hits or close:
        lines.append("Closest matches on `%s`: %s" % (type(obj).__name__, ", ".join(enum_hits + [c for c in close if c not in enum_hits])))
    # Probe coordinate/value container properties (e.g., BoundBox -> .min/.max/.size -> .X/.Y/.Z) dynamically
    sub_hints = []
    for attr in names[:30]:
        if attr in ("wrapped",):
            continue
        try:
            val = getattr(obj, attr)
        except Exception:
            continue
        if callable(val) or isinstance(val, (int, float, str, bool, bytes)):
            continue
        sub_names = [s for s in _public_names(val) if len(s) <= 4 or s in ("X", "Y", "Z")]
        if sub_names:
            sub_hints.append(".%s -> (%s)" % (attr, ", ".join("." + s for s in sub_names[:6])))
        if len(sub_hints) >= 3:
            break
    if sub_hints:
        lines.append("Nested attributes on `%s`: %s" % (type(obj).__name__, "; ".join(sub_hints)))
    elif names:
        lines.append("Public members on `%s`: %s" % (type(obj).__name__, ", ".join(names[:18])))
    return lines


def _resolve_expr(expr, frame_locals, frame_globals):
    if isinstance(expr, ast.Name):
        if expr.id in frame_locals:
            return frame_locals[expr.id], expr.id
        if expr.id in frame_globals:
            return frame_globals[expr.id], expr.id
        return None, expr.id
    if isinstance(expr, ast.Attribute):
        base, bname = _resolve_expr(expr.value, frame_locals, frame_globals)
        if base is not None and hasattr(base, expr.attr):
            return getattr(base, expr.attr), "%s.%s" % (bname, expr.attr)
        return None, "%s.%s" % (bname, expr.attr)
    return None, ""


def _describe_frame_calls(tb, source, source_base):
    """Find the innermost traceback frame in `source_base` and report live call signatures."""
    target_frame = None
    target_lineno = 0
    cur = tb
    while cur is not None:
        fn = cur.tb_frame.f_code.co_filename or ""
        if os.path.basename(fn) == source_base:
            target_frame = cur.tb_frame
            target_lineno = cur.tb_lineno
        cur = cur.tb_next
    if target_frame is None or not target_lineno:
        return []
    lines = source.splitlines()
    if not (1 <= target_lineno <= len(lines)):
        return []
    src_line = lines[target_lineno - 1].strip()
    sigs = []
    seen = set()
    try:
        snippet = ast.parse(src_line)
    except SyntaxError:
        return ["Failing line %d: `%s`" % (target_lineno, src_line[:160])]
    for node in ast.walk(snippet):
        if not isinstance(node, ast.Call):
            continue
        obj, label = _resolve_expr(node.func, target_frame.f_locals, target_frame.f_globals)
        if obj is not None:
            _, disp = _signature_of(obj)
            if disp and label not in seen:
                seen.add(label)
                sigs.append("%s -> %s" % (label, disp))
        elif isinstance(node.func, ast.Attribute) and isinstance(node.func.value, (ast.Subscript, ast.Call)):
            # Handles P["spout"].translate(...).rotate(...) by scanning known Shape methods on any solid in locals
            mname = node.func.attr
            for v in target_frame.f_locals.values():
                cand = v[next(iter(v))] if isinstance(v, dict) and v else v
                if hasattr(cand, mname):
                    _, disp = _signature_of(getattr(cand, mname))
                    if disp and mname not in seen:
                        seen.add(mname)
                        sigs.append("%s.%s -> %s" % (type(cand).__name__, mname, disp))
                        break
    out = ["Failing line %d: `%s`" % (target_lineno, src_line[:160])]
    if sigs:
        out.append("Live call signatures at failing line: " + " | ".join(sigs[:4]))
    return out


def format_sandbox_failure(exc, namespace=None, source_path="module.py"):
    """Format full Python traceback plus live object/signature/AST API diagnostics."""
    tb_text = traceback.format_exc().rstrip()
    source = ""
    try:
        with open(source_path, encoding="utf-8") as f:
            source = f.read()
    except OSError:
        pass
    ns = dict(namespace or {})
    notes = []
    notes.extend(_describe_attribute_error(exc))
    if source:
        notes.extend(_describe_frame_calls(exc.__traceback__, source, os.path.basename(source_path)))
        for item in audit_module_calls(source, ns):
            notes.append("AST audit: " + item)
    if not notes:
        return tb_text
    return tb_text + "\n\nSANDBOX API DIAGNOSTIC:\n" + "\n".join("- " + n for n in notes[:14])
