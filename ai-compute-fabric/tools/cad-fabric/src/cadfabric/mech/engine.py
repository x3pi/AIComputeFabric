"""The pipeline:  plan (advisor) -> approve (user) -> per task: local model -> check -> advice -> local model -> advisor writes it -> assembly -> check -> advisor fixes.

Project folder:  spec.md, [hw.py], [check.py]  |  plan.py, plan.md  |  work/ (state, accepted task code, every model reply)  |  out/ (STEP, parts, report)."""
from .. import tunables as _tn
import ast, concurrent.futures, fnmatch, hashlib, inspect, json, os, pprint, re, shutil, subprocess, tempfile, time, tarfile
from . import assembly_audit, cad_diag, cadlib, checklib, englib, exporters, mutate, params, prompts, reqcheck, video
from .. import activity, advisors, config as _cf_config, idioms as idioms_mod, materials as materials_mod
from ..cq_backend import NOWIN

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULTS = {"worker_tries": 3, "worker_tries_after_advice": 2, "strong_tries": 2, "fix_rounds": 10, "budget_usd": 10.0,
            "worker_bon": 1, "use_idioms": True,
            "requirements": False, "auto_check": False, "auto_eng": False, "web_search": False, "calc_tries": 3,
            "auto_library": True, "library_web": False,
            "self_repair_rounds": 3, "plan_redesign_rounds": 1,
            # route "auto": a simple design (judged from spec/requirements, 0 tokens) is planned by the local model (`local`), which also
            # writes check_auto.py (the advisor writes it when it cannot); a failing part: 2 local tries (3 when the errors differ), advice, 1 more, then the advisor
            "route": "advisor", "simple_max_parts": 3, "simple_max_reqs": 40,
            # a large design is written in subsystems ("plan-outline" + one answer per group), so that no single answer hits the advisor's output limit
            "design_groups": "auto", "group_min_parts": 14, "group_min_spec_chars": 12000,
            # fix rounds that leave the same checks failing: after this many, the failing checks are reviewed (triage) and fixing stops
            # when none of them is the model's fault; "triage" also reviews what still fails at the end and the AI-written advisory checks
            "fix_stall_rounds": 2, "triage": True,
            # after the specification is written from calc.py: one review for contradictions between the two, handed back once
            "spec_crosscheck": True,
            # after a build that passes, its solids are changed on purpose (moved, stretched, holes filled, removed) and measured again:
            # how many changes the requirement list notices (information only, no tokens; capped in parts and seconds)
            "mutation": True, "mutation_parts": 40, "mutation_seconds": 300}

# a spec naming any of these is a mechanism, not a simple part: the advisor plans it
MECHANISM_WORDS = re.compile(
    r"\b(gears?|gearbox|bearings?|joints?|hinges?|servos?|motors?|springs?|linkages?|pistons?|ratchets?|pulleys?|belts?|cams?|sliders?|actuators?|mechanisms?)\b"
    r"|bánh răng|hộp số|ổ bi|ổ lăn|bạc đạn|khớp (?:quay|nối|bản lề|cầu|trượt)|bản lề|động cơ|lò xo|cơ cấu|pít-?tông|puly|dây đai|con trượt|xi lanh",
    re.I)


# wording of Python errors that mean the checker itself is wrong ("'NoneType' object ..." excluded: that is an expected lack of data)
CODE_ERROR = re.compile(r"(?<!'NoneType' object )has no attribute|is not defined|unexpected keyword argument|required positional argument|positional arguments? but|is not callable|cannot import name|No module named|cannot access local variable")


STEP_LABELS = {"spec": "viết đặc tả spec.md", "spec-research": "tra cứu tiêu chuẩn & sáng chế", "spec-calc": "tính toán & kiểm bền sandbox",
               "spec-revise": "cập nhật đặc tả spec.md", "spec-requirements": "lập danh sách kiểm", "spec-autocheck": "viết bộ kiểm riêng", "spec-crosscheck": "đối chiếu spec với calc", "triage": "rà lỗi còn trượt",
               "plan-design": "kế hoạch bước 1/2 (thiết kế)", "plan-outline": "chia thiết kế thành các cụm", "plan-assembly": "kế hoạch bước 2/2 (lắp ghép)",
               "plan-revise": "cập nhật kế hoạch thông minh", "plan-edit": "cập nhật thiết kế & lắp ghép bộ phận chọn",
               "fix": "đề xuất sửa lắp ghép"}


def code_block(reply):
    found = re.findall(r"```(?:python|py)?[ \t]*\n(.*?)```", reply or "", re.S)
    return max(found, key=len) if found else None


def salvage_code(reply):
    """Extract a complete ```python block, or salvage complete top-level statements from a cut-off block -> (code_or_None, was_cut)."""
    full = code_block(reply)
    if full is not None:
        return full, False
    m = re.search(r"```(?:python|py)?[ \t]*\n(.+)", reply or "", re.S)
    if not m:
        return None, False
    lines = m.group(1).splitlines()
    for end in range(len(lines), 0, -1):
        try:
            tree = ast.parse("\n".join(lines[:end]))
        except SyntaxError:
            continue
        if not tree.body:
            return None, True
        next_line = lines[end] if end < len(lines) else ""
        # Keep the last parsed statement only when a new unindented top-level statement after it was what failed to parse;
        # otherwise the cut happened inside that last statement, so drop it and stop at the previous complete one.
        new_top = bool(end < len(lines) and next_line and not next_line[0].isspace()
                       and not next_line.lstrip().startswith((")", "]", "}", "else:", "elif ", "except", "finally:")))
        keep = tree.body[-1] if new_top else (tree.body[-2] if len(tree.body) >= 2 else None)
        if keep is not None:
            return "\n".join(lines[:keep.end_lineno]).strip(), True
        return None, True
    return None, True


def without(source, names=(), prefixes=()):
    """The module source minus the named top-level functions (what the local model does not need to read)."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return source
    lines = source.splitlines(); drop = set()
    for n in tree.body:
        if isinstance(n, ast.FunctionDef) and (n.name in names or any(n.name.startswith(p) for p in prefixes)):
            first = min([n.lineno] + [d.lineno for d in n.decorator_list])
            drop.update(range(first - 1, n.end_lineno))
    return "\n".join(x for i, x in enumerate(lines) if i not in drop)


def latest(source):
    """The module without function definitions that a later definition replaces (what a model needs to read)."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return source
    lines = source.splitlines(); last, drop = {}, set()
    for n in tree.body:
        if isinstance(n, ast.FunctionDef):
            if n.name in last:
                o = last[n.name]; drop.update(range(min([o.lineno] + [d.lineno for d in o.decorator_list]) - 1, o.end_lineno))
            last[n.name] = n
    return "\n".join(x for i, x in enumerate(lines) if i not in drop)


def strip_private_blocks(text):
    """Strip attached file blocks, image markers, emails, and local paths before public query/search generation."""
    s = str(text or "")
    s = re.split(r"\n\n(?:ATTACHED FILES:|ATTACHED PICTURES \()", s, maxsplit=1)[0]
    s = re.sub(r"[A-Za-z]:\\[^\s'\"]+|/(?:home|mnt|Users|var|etc|tmp)/[^\s'\"]+", "", s)
    s = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "", s)
    return " ".join(s.split()).strip()


def _extract_tasks_ast(source):
    """Extract literal `TASKS = [(name, instruction), ...]` from plan.py source without executing it."""
    try:
        tree = ast.parse(source or "")
    except SyntaxError:
        return []
    found = []
    for n in tree.body:
        if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "TASKS" for t in n.targets):
            try:
                val = ast.literal_eval(n.value)
                if isinstance(val, (list, tuple)):
                    found = [(str(x[0]), str(x[1])) for x in val if isinstance(x, (list, tuple)) and len(x) >= 2]
            except (ValueError, TypeError):
                pass
    return found


def _top_defs_ast(source):
    """Map top-level symbol name -> (ast_dump, referenced_identifiers) using last definition of each symbol."""
    defs = {}
    try:
        tree = ast.parse(source or "")
    except SyntaxError:
        return defs
    for n in tree.body:
        names = []
        if isinstance(n, ast.FunctionDef):
            names = [n.name]
        elif isinstance(n, ast.Assign):
            names = [t.id for t in n.targets if isinstance(t, ast.Name)]
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
            names = [n.target.id]
        if not names:
            continue
        dump = ast.dump(n)
        refs = {x.id for x in ast.walk(n) if isinstance(x, ast.Name)}
        for sym in names:
            defs[sym] = (dump, refs)
    return defs


def unchanged_tasks(old_plan, new_plan, task_sources=None):
    """Return task names whose `work/tasks/<name>.py` solid remains valid under `new_plan`."""
    old_tasks = dict(_extract_tasks_ast(old_plan))
    new_tasks = _extract_tasks_ast(new_plan)
    if not old_tasks or not new_tasks:
        return set()
    old_defs = _top_defs_ast(old_plan)
    new_defs = _top_defs_ast(new_plan)
    ignored = {"TASKS", "assemble", "build", "META"}
    dirty_syms = set()
    for sym in set(old_defs) | set(new_defs):
        if sym in ignored or sym.startswith(("check_", "task_")):
            continue
        if (old_defs.get(sym) or (None,))[0] != (new_defs.get(sym) or (None,))[0]:
            dirty_syms.add(sym)
    # Propagate changes through helper call/reference graph
    changed = True
    while changed:
        changed = False
        for sym, (_, refs) in new_defs.items():
            if sym in ignored or sym.startswith(("check_", "task_")) or sym in dirty_syms:
                continue
            if refs & dirty_syms:
                dirty_syms.add(sym)
                changed = True
    kept = set()
    srcs = task_sources or {}
    for name, instr in new_tasks:
        if old_tasks.get(name) != instr:
            continue
        chk = "check_" + name
        if (old_defs.get(chk) or (None,))[0] != (new_defs.get(chk) or (None,))[0]:
            continue
        chk_refs = (new_defs.get(chk) or (None, set()))[1]
        if chk_refs & dirty_syms:
            continue
        instr_tokens = set(re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", instr))
        if instr_tokens & dirty_syms:
            continue
        src = srcs.get(name, "")
        if src:
            src_tokens = set(re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", src))
            if src_tokens & dirty_syms:
                continue
        kept.add(name)
    return kept


def map_part_labels_to_tasks(plan_src, task_names=None, spec_src=""):
    """Map exported 3D part labels (e.g. 'P04') back to `TASKS` names (e.g. 'spout') via AST & spec provenance."""
    extracted = _extract_tasks_ast(plan_src)
    task_list = list(task_names) if task_names else [n for n, _ in extracted]
    task_set = set(task_list)
    mapping = {}
    if not task_set:
        return mapping

    def _direct_tasks(node):
        found = set()
        for sub in ast.walk(node):
            if isinstance(sub, ast.Subscript) and isinstance(sub.slice, ast.Constant) and isinstance(sub.slice.value, str):
                if sub.slice.value in task_set:
                    found.add(sub.slice.value)
            elif (isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute) and sub.func.attr == "get"
                  and sub.args and isinstance(sub.args[0], ast.Constant) and isinstance(sub.args[0].value, str)):
                if sub.args[0].value in task_set:
                    found.add(sub.args[0].value)
        return found

    try:
        tree = ast.parse(plan_src or "")
    except SyntaxError:
        tree = None

    if tree is not None:
        fn_nodes = {}
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                fn_nodes[node.name] = node  # later definitions override earlier ones
        fn_deps = {fn: _direct_tasks(nd) for fn, nd in fn_nodes.items()}
        fn_calls = {}
        for fn, nd in fn_nodes.items():
            fn_calls[fn] = {c.func.id for c in ast.walk(nd) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id in fn_nodes}
        changed = True
        while changed:
            changed = False
            for fn, calms in fn_calls.items():
                for callee in calms:
                    before = len(fn_deps[fn])
                    fn_deps[fn] |= fn_deps.get(callee, set())
                    if len(fn_deps[fn]) > before:
                        changed = True

        def _expr_tasks(expr, var_deps=None):
            t = _direct_tasks(expr)
            for sub in ast.walk(expr):
                if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name) and sub.func.id in fn_deps:
                    t |= fn_deps[sub.func.id]
                elif var_deps and isinstance(sub, ast.Name) and sub.id in var_deps:
                    t |= var_deps[sub.id]
            return t

        def _record_pair(k_node, v_node, var_deps=None):
            vt = _expr_tasks(v_node, var_deps)
            if len(vt) != 1:
                return
            tname = next(iter(vt))
            if isinstance(k_node, ast.Constant) and isinstance(k_node.value, str) and k_node.value.strip():
                mapping[k_node.value.strip()] = tname
            elif isinstance(k_node, ast.JoinedStr) and k_node.values and isinstance(k_node.values[0], ast.Constant) and isinstance(k_node.values[0].value, str):
                pref = k_node.values[0].value.strip()
                if pref:
                    mapping[pref + "*"] = tname

        scan_fns = ([fn_nodes["assemble"]] if "assemble" in fn_nodes else []) + [nd for fn, nd in fn_nodes.items() if fn != "assemble"]
        for fn_nd in scan_fns:
            var_deps = {}
            for sub in ast.walk(fn_nd):
                if isinstance(sub, ast.Assign):
                    for tgt in sub.targets:
                        if isinstance(tgt, ast.Name):
                            var_deps[tgt.id] = var_deps.get(tgt.id, set()) | _expr_tasks(sub.value, var_deps)
                        elif isinstance(tgt, ast.Subscript):
                            _record_pair(tgt.slice, sub.value, var_deps)
                elif isinstance(sub, ast.Dict):
                    for k_nd, v_nd in zip(sub.keys, sub.values):
                        if k_nd is not None:
                            _record_pair(k_nd, v_nd, var_deps)

    # Secondary provenance from task instructions and spec.md tables (when not covered by assemble AST)
    token_tasks = {}
    for tname, instr in extracted:
        if tname not in task_set:
            continue
        for tok in re.findall(r"\b([A-Za-z]{1,4}\d{1,3})\b", instr or ""):
            token_tasks.setdefault(tok, set()).add(tname)
    for tok, ts in token_tasks.items():
        if len(ts) == 1 and tok not in mapping:
            mapping[tok] = next(iter(ts))

    if spec_src:
        low_tasks = {t.lower(): t for t in task_set}
        for ln in spec_src.splitlines():
            if "|" not in ln:
                continue
            codes = [c for c in re.findall(r"\b([A-Za-z]{1,4}\d{1,3})\b", ln) if c not in mapping]
            words = {low_tasks[w] for w in re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\b", ln.lower()) if w in low_tasks}
            if len(codes) == 1 and len(words) == 1:
                mapping[codes[0]] = next(iter(words))

    return mapping


def resolve_task_target(name, tasks, plan_src="", spec_src="", fixes_src=""):
    """Resolve `@part` selector (`@P04`, `@spout`, `@leg_1`, `@P04_spout`) to matching `(task_name, instr)` or `None`."""
    raw = str(name or "").strip().lstrip("@")
    if not raw or not tasks:
        return None
    by_name = {n: (n, instr) for n, instr in tasks}
    by_low = {n.lower(): (n, instr) for n, instr in tasks}
    if raw in by_name:
        return by_name[raw]
    if raw.lower() in by_low:
        return by_low[raw.lower()]
    # Prefix match (`leg_1` -> `leg`, longest task name wins)
    pref = sorted([(n, instr) for n, instr in tasks if raw.lower().startswith(n.lower() + "_")], key=lambda x: len(x[0]), reverse=True)
    if pref:
        return pref[0]
    stripped = re.sub(r"^[A-Za-z]{1,4}\d+[_-]+", "", raw)
    if stripped and stripped.lower() in by_low:
        return by_low[stripped.lower()]
    # Provenance match (`P04` -> `spout` via assemble(P) / instructions / spec table)
    merged = (plan_src or "") + ("\n\n" + fixes_src if fixes_src else "")
    pmap = map_part_labels_to_tasks(merged, [n for n, _ in tasks], spec_src=spec_src)
    pmap_low = {k.lower(): v for k, v in pmap.items()}
    mapped = pmap.get(raw) or pmap_low.get(raw.lower())
    if not mapped:
        for pat, tn in pmap_low.items():
            if any(ch in pat for ch in "*?[") and fnmatch.fnmatchcase(raw.lower(), pat):
                mapped = tn
                break
    return by_name.get(mapped) if mapped else None


def clean_spec_markdown(text):
    """Strip outer ```markdown fences and pre-heading CLI agent chatter before the first Markdown heading."""
    s = str(text or "").strip()
    if not s:
        return ""
    m_fence = re.match(r"^```(?:markdown|md)[ \t]*\n(.*)\n```[ \t]*$", s, re.S | re.I)
    if m_fence:
        s = m_fence.group(1).strip()
    if s.startswith("#"):
        return s
    lines = s.splitlines()
    in_code = False
    for idx, ln in enumerate(lines):
        if ln.lstrip().startswith("```"):
            in_code = not in_code
            continue
        if not in_code and re.match(r"^#{1,2}[ \t]+\S", ln):
            prefix = "\n".join(lines[:idx]).strip()
            if prefix and len(prefix) < 4000 and not reqcheck.numbered(prefix):
                return "\n".join(lines[idx:]).strip()
            break
    return s


_DIAGNOSTIC_RULES = (
    (("line requires two pts",), "build123d `bd.Line(p1, p2)` requires TWO endpoints (never 1 point). Use `bd.Line((x0, y0), (x1, y1))` or `with bd.BuildLine(): bd.Polyline(...)`."),
    (("has no attribute 'xmax'", "has no attribute 'xmin'", "has no attribute 'ymax'", "has no attribute 'ymin'", "has no attribute 'zmax'", "has no attribute 'zmin'", "has no attribute 'xlen'", "has no attribute 'ylen'", "has no attribute 'zlen'"),
     "build123d `BoundBox` uses `bb.min.X`, `bb.max.X`, `bb.size.X` (likewise Y, Z) — NOT `.xmax`/`.xmin`/`.xlen`. If this comes from `check_<task>` or a shared helper in MODULE, redefine `check_<task>`/that helper in your code block."),
    (("has no attribute 'translate'", "has no attribute 'rotate'"), "build123d Shape/Solid has NO `.translate()` or `.rotate()`. Use `bd.Pos(x, y, z) * shape` and `bd.Rot(X=deg, Y=deg, Z=deg) * shape`."),
    (("unexpected keyword argument 'pos'", "unexpected keyword argument 'r'", "unexpected keyword argument 'h'"),
     "build123d primitives use `radius=` and `height=` (not `r=`/`h=`) and `bd.Pos(x, y, z) * ...` (no `pos=` keyword)."),
    (("has no attribute 'thicken'",), "Solid has NO `.thicken()` in build123d — shell with `bd.offset(solid, amount=-wall, openings=[...])` or subtract an inner solid (`outer - inner`)."),
    (("brep_api: command not done", "stdFail_notdone", "stdfail_notdone", "brepoffset"),
     "OCCT topology kernel rejected `fillet`/`offset`/`thicken` (`BRep_API: command not done`). Reduce fillet radius (< half wall thickness), replace shelling with `outer - inner` boolean subtraction or revolve, or fillet fewer edges."),
)


def diagnose_cad_error(output):
    """Return targeted build123d/OCCT remediation hints matched from an execution failure traceback."""
    text = str(output or "")
    low = text.lower()
    hints = []
    for needles, hint in _DIAGNOSTIC_RULES:
        if any(n in low for n in needles):
            hints.append("- " + hint)
    if ("check_" in low or "assertionerror" in low) and "boundbox" not in low:
        hints.append("- A `check_<task>` assertion failed: check geometric dimensions/alignment AND verify `check_<task>` itself doesn't have an inverted check or bad helper.")
    return ("DIAGNOSTIC HINTS:\n" + "\n".join(hints)) if hints else ""


class Budget(RuntimeError):
    pass


class Refused(RuntimeError):
    """The advisor declined to answer (a safety filter, a usage-policy stop). Asking again the same way only costs more."""
    usd = 0.0                                                                # the call is already counted by ask()


REFUSAL = re.compile(r"stopped by a safety check|(?:can't|cannot|can not) continue with this request|violates? (?:our|the|Anthropic's) usage polic"
                     r"|unable to respond to this request|I (?:can't|cannot) help with (?:this|that) request", re.I)


class OutputCap(RuntimeError):
    """The advisor's answer ran past its output limit and nothing usable came back."""
    usd = 0.0


OUTPUT_CAP = re.compile(r"exceeded the \d+ output token maximum|max(?:imum)?[_ ]output[_ ]tokens? (?:limit )?(?:reached|exceeded)", re.I)


def is_output_cap(reply):
    t = (reply or "").strip()
    return bool(t) and len(t) < 800 and "```" not in t and bool(OUTPUT_CAP.search(t))


def is_refusal(reply):
    """A short answer that only says no: not a design, not code."""
    t = (reply or "").strip()
    return bool(t) and len(t) < 800 and "```" not in t and bool(REFUSAL.search(t))


class Project:
    def __init__(self, folder, worker, strong, box, log=print, on_event=None, should_stop=None, skills=None, local=None, worker_batch=None, **options):
        """worker/strong: f(system, user) -> (text, usage). box: f(tag) -> sandbox with put/run/pull_tar/push_tar/save_folder/close.
        local: optional f(system, user, stage) -> (text, usage), the local model as planner of simple designs (option route="auto").
        worker_batch: optional f(system, user, k) -> [(text, usage), ...] for prefix-cached Best-of-N candidate sampling."""
        self.dir = os.path.abspath(folder); self.work = os.path.join(self.dir, "work"); self.out = os.path.join(self.dir, "out")
        os.makedirs(os.path.join(self.work, "tasks"), exist_ok=True)
        self.worker, self.strong, self.box, self.log = worker, strong, box, log
        self.worker_batch = worker_batch
        self.local, self._local_plan = local, False
        self.picture_key = ""                       # stands for the pictures that go with the design request
        self.on_event, self.should_stop, self.skills = on_event, should_stop, (skills or {})
        self.opt = dict(DEFAULTS, **{k: v for k, v in options.items() if v is not None})
        self._materials_block = str(self.opt.get("materials_block") or "").strip()
        try:
            self.state = json.loads(self.read("work/state.json"))
        except (OSError, ValueError):
            self.state = {"calls": [], "tasks": {}, "usd": 0.0, "assembly": []}

    def _resolve_materials(self, request_text):
        """Evaluate request against Standard Materials & Parts Library (auto-search web & auto-save when enabled)."""
        if self._materials_block:
            return self._materials_block
        if not self.opt.get("auto_library", True):
            return ""
        dd = self.opt.get("data_dir") or _cf_config.data_dir(_cf_config.load())
        allow_web = bool(self.opt.get("web_search") or self.opt.get("library_web"))
        try:
            res = materials_mod.evaluate_for_request(dd, self.dir, request_text, allow_web=allow_web)
        except Exception:  # noqa: BLE001
            return ""
        if res.get("matched") or res.get("auto_saved"):
            self._ev("materials_used",
                     matched=[{"id": x["id"], "name": x["name"], "kind": x["kind"], "origin": x.get("origin")} for x in res["matched"][:8]],
                     auto_saved=[{"id": x["id"], "name": x["name"], "kind": x["kind"], "url": (x.get("source") or {}).get("url", "")} for x in res["auto_saved"]])
        self._materials_block = res.get("prompt_block") or ""
        return self._materials_block

    def _ev(self, kind, **kw):
        if self.on_event:
            try:
                self.on_event(kind, **kw)
            except Exception:
                pass

    def _check_stop(self):
        if self.should_stop and self.should_stop():
            raise RuntimeError("stopped by user")

    # ---------- files
    def path(self, name):
        return os.path.join(self.dir, name)

    def read(self, name, default=None):
        try:
            with open(self.path(name), encoding="utf-8") as f:
                return f.read()
        except OSError:
            if default is None:
                raise
            return default

    def write(self, name, text):
        p = self.path(name); os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(p + ".tmp", p)

    def save(self):
        self.write("work/state.json", json.dumps(self.state, indent=1))

    def ask(self, who, stage, system, user, web=False):
        self._check_stop()
        if who == "strong" and self._local_plan and self.local and (stage.startswith("plan-") or stage == "spec-autocheck"):
            who = "local"                                                    # a simple design: the local model plans it and writes its own checks
        if who == "strong" and self.state["usd"] >= self.opt["budget_usd"]:
            raise Budget("advisor budget of %.2f USD is used up (%.2f spent); raise --budget-usd to continue" % (self.opt["budget_usd"], self.state["usd"]))
        what = ("mech-research" if stage == "spec-research"
                else "mech-calc" if stage == "spec-calc"
                else "mech-plan" if stage.startswith(("spec", "plan"))
                else ("mech-worker" if who == "worker" else "mech-strong"))
        self._ev("phase", what=what, stage=stage)
        sel = self.skills.get("select") if isinstance(self.skills, dict) else None
        if callable(sel):
            extra = sel(who, stage, user) or ""
        else:
            extra = (self.skills.get("worker") if who == "worker" else self.skills.get("director")) or ""
        user_full = (user + "\n\n" + extra) if extra else user
        t = time.time()
        fn = self.worker if who == "worker" else self.local if who == "local" else self.strong
        try:
            if who in ("strong", "local"):
                sig = inspect.signature(fn)
                pos = [p for p in sig.parameters.values() if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)]
                has_var = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in sig.parameters.values())
                kw = {"web": True} if (web and ("web" in sig.parameters or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()))) else {}
                if has_var or len(pos) >= 3 or "stage" in sig.parameters:
                    reply, usage = fn(system, user_full, stage, **kw)
                else:
                    reply, usage = fn(system, user_full, **kw)
            else:
                reply, usage = fn(system, user_full)
        except RuntimeError as e:                                            # a failed advisor call may still have cost money: count what is reported
            usd = float(getattr(e, "usd", 0) or 0)
            self.state["calls"].append({"n": len(self.state["calls"]) + 1, "who": who, "stage": stage, "s": round(time.time() - t, 1), "usd": usd, "error": str(e)[:300]})
            self.state["usd"] = round(self.state["usd"] + usd, 4); self.save()
            self._check_stop()                                                # ended by the Stop button: say that, not "the advisor failed"
            raise
        n = len(self.state["calls"]) + 1; usd = float(usage.get("usd") or 0)
        self.state["calls"].append({"n": n, "who": who, "stage": stage, "s": round(time.time() - t, 1), "usd": usd,
                                    "input": usage.get("input"), "cache_read": usage.get("cache_read", 0),
                                    "cache_write": usage.get("cache_write", 0), "output": usage.get("output"),
                                    **({"discarded_output": usage["discarded_output"]} if usage.get("discarded_output") else {})})
        refused = who != "worker" and is_refusal(reply)
        capped = who != "worker" and not refused and is_output_cap(reply)
        if refused:
            self.state["calls"][-1]["refused"] = True
        if capped:
            self.state["calls"][-1]["output_cap"] = True
        self.state["usd"] = round(self.state["usd"] + usd, 4); self.save()
        self.write("work/replies/%03d-%s-%s.md" % (n, who, stage), reply)
        if refused:
            label = STEP_LABELS.get(stage) or stage
            self.log("  [%03d] %s %s: REFUSED after %.0f s (total %.2f USD)" % (n, who, stage, time.time() - t, self.state["usd"]))
            self._ev("notice", ok=False, text="Cố vấn từ chối trả lời bước %s (%s). Không hỏi lại bước này." % (label, (reply or "").strip()[:160]))
            raise Refused("the advisor refused the step %s: %s" % (stage, (reply or "").strip()[:200]))
        if capped:
            label = STEP_LABELS.get(stage) or stage
            self._ev("notice", ok=False, text="Câu trả lời bước %s vượt giới hạn token đầu ra của cố vấn, không dùng được." % label)
            raise OutputCap("the answer of %s ran past the advisor's output limit: %s" % (stage, (reply or "").strip()[:200]))
        self.log("  [%03d] %s %s: %.0f s%s (total %.2f USD)" % (n, who, stage, time.time() - t, ", %.3f USD" % usd if usd else "", self.state["usd"]))
        if usage.get("discarded_output"):
            self._ev("notice", ok=False, text="%s: phần suy nghĩ hết giới hạn token chưa kịp trả lời, đã làm lại (bỏ %d token)." % (STEP_LABELS.get(stage) or stage, usage["discarded_output"]))
        if stage.startswith(("spec", "plan", "advice-")) or stage == "fix":      # a milestone the user waits for (task code is reported when the task passes)
            label = STEP_LABELS.get(stage) or "gợi ý cho chi tiết %s" % stage[len("advice-"):]
            self._ev("mark", text="Xong: " + label, sec=round(time.time() - t, 1), ok=True)
        return reply

    # ---------- sources
    def _put_runtime(self, box):
        for mod in (cadlib, cad_diag, exporters):
            with open(mod.__file__, encoding="utf-8") as f:
                box.put(os.path.basename(mod.__file__), f.read())

    def prelude(self):
        hw = self.read("hw.py", "")
        return "import build123d as bd\nimport cadlib\n" + hw + "\n"

    def module(self, plan, extra=""):
        ov = params.override_prelude(params.load_overrides(self.dir))
        return self.prelude() + plan + ov + "\n\n" + extra

    def fingerprint(self):
        text = self.read("spec.md") + "\0" + self.read("hw.py", "") + "\0" + self.read("plan.py")
        reqs = self.read("requirements.json", "")                           # what will be measured is approved together with the plan
        auto_c = self.read("check_auto.py", "")
        return hashlib.sha256((text + ("\0requirements\0" + reqs if reqs else "") + ("\0check_auto\0" + auto_c if auto_c else "")).encode()).hexdigest()

    # ---------- what will be checked
    def requirements(self):
        """-> (entries to measure, entries NOT checked) from requirements.json, or None when the project has none."""
        text = self.read("requirements.json", "")
        if not text:
            return None
        try:
            return reqcheck.load(text, self.read("spec.md", ""))
        except ValueError as e:
            raise RuntimeError("requirements.json không đọc được (%s): sửa tệp hoặc xoá đi để lập lại" % str(e)[:150])

    def auto_checker_info(self):
        """-> validated dict from check_auto.py ({ok, checks, parts, meta}), or None when absent."""
        text = self.read("check_auto.py", "")
        if not text:
            return None
        info = checklib.inspect_auto_checker(text)
        if not info["ok"]:
            raise RuntimeError("check_auto.py không hợp lệ (%s): sửa tệp hoặc xoá đi để lập lại" % info["error"][:150])
        return info

    def _auto_outdated(self):
        made = self.state.get("auto_check")
        return bool(made and self.read("check_auto.py", "") and (made.get("spec") != self._spec_mark() or made.get("reqs") != _digest(self.read("requirements.json", ""))))

    def coverage(self, strict=True):
        """-> (measured through requirements.json, requirements that only AI-written code claims to check, NOT checked, checks of check_auto.py).
        Only the very same number counts: a check called "R3a" says nothing about "R3b" or "R3". With strict=False an unreadable file is listed as not checked."""
        broken = []

        def read(name, fn):
            try:
                return fn()
            except RuntimeError as e:
                if strict:
                    raise
                broken.append({"id": "-", "text": name, "why": str(e)})
        found = read("requirements.json", self.requirements)
        auto = read("check_auto.py", self.auto_checker_info)
        checks = auto["checks"] if auto else []
        if found is None:                                  # no list: the numbers of the specification still have to be accounted for
            found = reqcheck.load("", self.read("spec.md", "")) if checks else ([], [])
        measured, rest = found
        claims = {c["id"].strip().upper(): c for c in checks}
        ai, unchecked = [], []
        for u in rest:
            claim = claims.get(str(u["id"]).strip().upper())
            if claim:
                ai.append(dict(u, how=claim["how"]))
            else:
                unchecked.append(u)
        return measured, ai, unchecked + broken, checks

    def _needs_auto_checks(self):
        """True when a project needs custom OpenCascade checks beyond basic check_generic / JSON requirements."""
        if self.read("check.py", ""):
            return False
        found = self.requirements()
        _run, skipped = found or ([], [])
        if skipped or self.read("hw.py", "").strip():
            return True
        spec = self.read("spec.md", "").lower()
        return bool(re.search(
            r"(coaxial|dong truc|đồng trục|dong tam|đồng tâm|lap ghep|lắp ghép|clearance|interference|"
            r"joint|khớp|khop|servo|bearing|ổ bi|bạc đạn|gear|bánh răng|screw|bu lông|bulong|vít|"
            r"bolt circle|pcd|vòng chia|trọng tâm|mô-men|torque|độ võng|deflection|bề dày thành|wall thickness)",
            spec,
        ))

    def make_auto_checks(self, box=None, tries=2):
        """Ask the independent inspector to write & sandbox-dry-run `check_auto.py` for product-specific checks."""
        spec, hw = self.read("spec.md"), self.read("hw.py", "")
        found = self.requirements()
        run, skipped = found or ([], [])
        lines = ["SPECIFICATION:\n" + spec]
        if hw:
            lines.append("PURCHASED PARTS (module `hw`, already in scope):\n```python\n%s\n```" % hw)
        if run:
            lines.append("ALREADY COVERED BY requirements.json:\n" + "\n".join("- %s: %s -> %s" % (r["id"], r["text"], reqcheck.describe(r)) for r in run))
        if skipped:
            lines.append("UNCHECKED / ADVANCED REQUIREMENTS NEEDING SANDBOX VERIFICATION:\n" + "\n".join("- %s: %s (%s)" % (u["id"], u["text"], u["why"]) for u in skipped))
        try:
            calc = json.loads(self.read("work/calc.json", "") or "null") or {}
        except ValueError:
            calc = {}
        calc_rows = [r for r in calc.get("results") or [] if isinstance(r, dict) and r.get("id")]
        if calc_rows:
            lines.append("CALCULATION CHECKS of calc.py (computed on the geometry the calculation ASSUMED, not on the CAD):\n"
                         + "\n".join("- %s: %s (%s)" % (r["id"], r.get("text", ""), str(r.get("detail", ""))[:160]) for r in calc_rows[:80]))
        built = self.part_labels()
        if built:
            lines.append("EXISTING PART LABELS (map checks onto these): " + ", ".join(built))
        user = "\n\n".join(lines)
        own_box = box is None
        if own_box:
            box = self.box("plan")
        added, prev_code, error, cut, bad, cont, max_cont = "", "", "", False, 0, 0, 2
        try:
            while bad < tries:
                if not prev_code and not added and not error:
                    prompt_u = user
                elif cut and added:
                    prompt_u = ("%s\n\nYOUR ANSWER SO FAR (was cut off at the output limit):\n```python\n%s\n```\nDo NOT repeat the definitions above. "
                                "Reply with ONE ```python block containing ONLY the remaining definitions and final `suite = checklib.Suite() ... suite.emit()` needed to finish (%s); it will be appended." % (user, latest(added), error))
                else:
                    shown_prev = prev_code if len(prev_code) <= 32000 else (prev_code[:16000] + "\n# ... [middle omitted] ...\n" + prev_code[-14000:])
                    prompt_u = (user
                                + ("\n\nYOUR PREVIOUS CODE:\n```python\n%s\n```" % shown_prev if shown_prev else "")
                                + ("\n\nYOUR PREVIOUS CHECKER FAILED:\n%s\nFix all issues (keep code compact & table-driven) and reply with ONE complete ```python block." % error if error else ""))
                reply = self.ask("strong", "spec-autocheck", prompts.AUTO_CHECK_SYSTEM, prompt_u)
                new, is_cut = salvage_code(reply)
                if is_cut:
                    if new and cont < max_cont:
                        added = latest((added + "\n\n" + new).strip())
                        cont += 1; cut = True
                        error = "finish any remaining check functions and end with suite.emit()"
                        continue
                    prev_code = (reply or "").strip()[:8000]
                    added = ""; cut = False; bad += 1
                    error = "answer was cut off before completing definitions — keep check_auto.py compact (< 350 lines) using loops and checklib helpers"
                    continue
                if cut and added and "AUTO_CHECKS" not in (new or ""):
                    code = latest((added + "\n\n" + (new or "")).strip())
                else:
                    code = new if new is not None else (code_block(reply) or (reply or "").strip())
                added = ""; cut = False; prev_code = code
                info = checklib.inspect_auto_checker(code)
                if not info["ok"]:
                    error = "AST check rejected: " + info["error"]; bad += 1
                    continue
                with open(checklib.__file__, encoding="utf-8") as f:
                    box.put("checklib.py", f.read())
                with open(reqcheck.__file__, encoding="utf-8") as f:
                    box.put("reqcheck.py", f.read())
                if hw:
                    box.put("hw.py", hw)
                box.put("check_auto.py", code)
                box.put("dry_prep.py", prompts.DRYRUN_PREP)
                rc0, out0 = box.run(["python", "dry_prep.py"], 120)
                if rc0:
                    error = "sandbox dry_prep failed:\n" + out0[-1000:]; bad += 1
                    continue
                rc, out = box.run(["python", "check_auto.py", "_dry_out"], 120)
                line = next((x for x in reversed(out.splitlines()) if x.startswith("GRADE ")), None)
                if rc or not line:
                    error = "sandbox dry-run failed (exit %d):\n%s" % (rc, out[-1200:]); bad += 1
                    continue
                try:
                    g = json.loads(line[6:])
                    if not isinstance(g.get("total"), int) or g["total"] < 1:
                        raise ValueError("GRADE total must be >= 1")
                    results = g.get("results")
                    if not isinstance(results, list) or not all(isinstance(x, dict) for x in results):
                        raise ValueError('GRADE needs a "results" list')
                except ValueError as e:
                    error = "bad GRADE json: %s" % str(e); bad += 1
                    continue
                # the dry run has none of the product's parts (one dummy cube): a check that passes here measures nothing
                empty = [str(x.get("id") or x.get("check")) for x in results if x.get("ok")]
                if empty or g.get("passed") != 0:
                    error = ("these checks PASS although none of the product's parts exist (the dry run has only a dummy cube): %s. Every check must look up the parts it needs by label and FAIL when they are missing."
                             % (", ".join(empty[:10]) or "passed = %r" % g.get("passed"))); bad += 1
                    continue
                ran = {str(x.get("id") or "").strip().upper() for x in results}
                idle = [c["id"] for c in info["checks"] if c["id"].strip().upper() not in ran]
                if idle:
                    error = "declared in AUTO_CHECKS but never run through suite.check(): " + ", ".join(idle[:10]); bad += 1
                    continue
                broken = self._code_errors(box, info["parts"])
                if broken:
                    error = "these checks call things that do not exist in the sandbox (build123d 0.13; use the checklib helpers): " + broken; bad += 1
                    continue
                self.write("check_auto.py", code.rstrip() + "\n")
                self.state["auto_check"] = {"spec": self._spec_mark(), "reqs": _digest(self.read("requirements.json", "")), "file": _digest(self.read("check_auto.py"))}
                self.state.pop("auto_rejected", None)
                self.save()
                return info
            self.log("could not make adaptive sandbox checker: " + error)
            self.state["auto_rejected"] = error[:300]; self.save()
            return None
        finally:
            if own_box:
                box.close()

    def _code_errors(self, box, labels):
        """Run the checker once more on stand-in cubes named like the required parts -> description of programming errors, "" when none."""
        names = sorted({n for n in (re.sub(r"\[[^\]]*\]|[*?]", "1", x) for x in labels) if re.fullmatch(r"[\w.\-]{1,60}", n)})
        if not names:
            return ""
        box.put("dry_names.json", json.dumps(names)); box.put("dry_parts.py", prompts.DRYRUN_PARTS)
        rc, out = box.run(["python", "dry_parts.py"], 120)
        if rc:
            return "stand-in parts could not be made: " + out[-500:]
        rc, out = box.run(["python", "check_auto.py", "_dry_parts"], 120)
        line = next((x for x in reversed(out.splitlines()) if x.startswith("GRADE ")), None)
        if rc or not line:
            return "the script crashed (exit %d): %s" % (rc, out[-800:])
        try:
            results = json.loads(line[6:]).get("results") or []
            return "; ".join("%s: %s" % (x.get("id"), str(x.get("detail"))[:160]) for x in results if CODE_ERROR.search(str(x.get("detail"))))[:700]
        except (ValueError, AttributeError) as err:
            return "bad GRADE json: %s" % err

    def make_requirements(self, tries=2):
        """Ask the advisor to turn the specification into measurements, before and apart from the design -> requirements() or None."""
        spec, hw = self.read("spec.md"), self.read("hw.py", "")
        user = "SPECIFICATION:\n" + spec + ("\n\nPURCHASED PARTS (module `hw`):\n```python\n%s\n```" % hw if hw else "")
        built = self.part_labels()
        if built:                                       # a list made for a model that already exists: the names only, never its code
            user += "\n\nPART LABELS the existing model uses (map the requirements onto these): " + ", ".join(built)
        error = ""
        for left in range(tries - 1, -1, -1):
            reply = self.ask("strong", "spec-requirements", prompts.REQ_SYSTEM, user + ("\n\nYOUR PREVIOUS ANSWER COULD NOT BE USED: " + error if error else ""))
            found = re.search(r"```(?:json)?[ \t]*\n(.*?)```", reply or "", re.S)
            try:
                data = json.loads(found.group(1) if found else (reply or "").strip())
                items = data.get("requirements") if isinstance(data, dict) else data
                if not isinstance(items, list) or not items:
                    raise ValueError('no "requirements" list')
                wrong = ["%s: %s" % (x.get("id"), reqcheck.problem(x)) for x in items if isinstance(x, dict) and x.get("check") is not None and reqcheck.problem(x)]
                if wrong and left:                              # one chance to repair; after that they are listed as not checked
                    raise ValueError("entries that cannot be run (repair them, or give \"check\": null): " + "; ".join(wrong[:8]))
            except ValueError as e:
                error = str(e)[:900]
                continue
            self.write("requirements.json", json.dumps({"requirements": items}, ensure_ascii=False, indent=1) + "\n")
            self.state["list"] = {"spec": self._spec_mark(), "file": _digest(self.read("requirements.json"))}; self.save()
            return self.requirements()
        self.log("could not make the list of checks: " + error)
        return None

    def part_labels(self):
        """Part names of the last delivered model (out/stl.tar), [] when nothing was built."""
        try:
            with tarfile.open(self.path("out/stl.tar")) as t:
                return sorted({os.path.basename(m.name)[:-4] for m in t.getmembers() if m.isfile() and m.name.endswith(".stl")})[:200]
        except (OSError, tarfile.TarError):
            return []

    def _spec_mark(self):
        return _digest(self.read("spec.md", "") + "\0" + self.read("hw.py", ""))

    def _list_outdated(self):
        """True when the specification changed after the list was made from it."""
        made = self.state.get("list")
        return bool(made and self.read("requirements.json", "") and made["spec"] != self._spec_mark())

    def checks_summary(self):
        """For the person who approves: what will be measured, what rests on AI-written code and what will not be checked."""
        measured, ai, unchecked, auto_checks = self.coverage()
        has_list, has_auto = self.requirements() is not None, bool(self.read("check_auto.py", ""))
        notes = []
        if has_list:
            if self._list_outdated():
                notes.append("spec.md đã đổi sau khi lập danh sách kiểm: hãy đối chiếu lại requirements.json (hoặc xoá tệp này rồi lập lại).")
            if not reqcheck.numbered(self.read("spec.md", "")):
                notes.append("spec.md không đánh số yêu cầu dạng R1, R2… đầu dòng, nên máy không tự phát hiện được yêu cầu bị bỏ sót khỏi danh sách.")
        if has_auto and self._auto_outdated():
            notes.append("spec.md hoặc requirements.json đã đổi sau khi sinh check_auto.py: hãy đối chiếu hoặc xoá check_auto.py để sinh lại.")
        if not has_auto and self.state.get("auto_rejected"):
            notes.append("Bộ kiểm do AI viết (check_auto.py) bị từ chối nên không dùng: " + self.state["auto_rejected"])
        return {"list": has_list, "custom": bool(self.read("check.py", "")),
                "auto_file": has_auto, "auto_checks": auto_checks, "ai_checked": ai, "notes": notes,
                "checks": [{"id": r["id"], "text": r["text"], "how": reqcheck.describe(r)} for r in measured], "unchecked": unchecked}

    def _checks_markdown(self):
        s = self.checks_summary()
        lines = ["## Kiểm tra", ""]
        if s["custom"]:
            lines.append("- Bộ kiểm riêng của dự án (`check.py`).")
        if s["auto_file"]:
            lines.append("- Bộ kiểm do AI viết cho sản phẩm (`check_auto.py`, %d phép kiểm) — **chỉ để tham khảo, không tính đạt/trượt; hãy đọc tệp này trước khi tin**; mô tả dưới đây là lời của chính nó:" % len(s["auto_checks"]))
            lines += ["  - %s: %s → %s" % (c["id"], c["text"], c["how"]) for c in s["auto_checks"]]
        if not s["list"] and not s["custom"]:
            lines.append("- **Chỉ kiểm cơ bản** (mỗi chi tiết là một khối hợp lệ, không lấn nhau). Không yêu cầu nào trong spec.md được đo.")
        if s["notes"]:
            lines += [""] + ["**Lưu ý:** " + n for n in s["notes"]] + [""]
        lines += ["- %s: %s → đo: %s" % (c["id"], c["text"], c["how"]) for c in s["checks"]]
        if s["ai_checked"]:
            lines += ["", "### CHỈ KIỂM BẰNG MÃ DO AI VIẾT (%d) — tham khảo, chưa được đo, cần người xem" % len(s["ai_checked"])] + ["- %s: %s — danh sách kiểm ghi: %s" % (u["id"], u["text"], u["why"]) for u in s["ai_checked"]]
        if s["unchecked"]:
            lines += ["", "### CHƯA KIỂM (%d)" % len(s["unchecked"])] + ["- %s: %s — %s" % (u["id"], u["text"], u["why"]) for u in s["unchecked"]]
        return "\n".join(lines) + "\n"

    def tasks_of(self, box, plan, design_only=False, wanted_parts=None):
        self._put_runtime(box)
        box.put("module.py", self.module(plan)); box.put("list_tasks.py", prompts.LIST_TASKS)
        box.put("wanted_parts.json", json.dumps(list(wanted_parts)) if (wanted_parts and not design_only) else "[]")
        rc, out = box.run(["python", "list_tasks.py"] + (["design"] if design_only else []), 300)
        line = next((x for x in out.splitlines() if x.startswith("TASKS ")), None)
        if rc or not line:
            return None, out[-3000:]
        return json.loads(line[6:]), ""

    # ---------- 0. plan & engineering research
    def research_and_verify(self, request, box=None, tries=None, prev_context=""):
        """Autonomous engineering research (optional public web search) & Python calc verification loop (`calc.py`)."""
        clean_req = strip_private_blocks(request or self.read("work/request.md", ""))
        use_web = bool(self.opt.get("web_search"))
        web_hits = []
        key = hashlib.sha256(clean_req.encode("utf-8")).hexdigest()[:16]
        old_md = self.read("research.md", "").strip()
        reuse = bool(old_md and not prev_context and self.read("work/research.key", "").strip() == key)
        if use_web and not reuse:
            queries = []
            try:
                q_reply = self.ask("strong", "spec-research", prompts.QUERY_EXTRACT_SYSTEM, clean_req)
                m = re.search(r"\{.*\}", q_reply or "", re.S)
                data = json.loads(m.group(0) if m else (q_reply or ""))
                raw_qs = data.get("queries") if isinstance(data, dict) else (data if isinstance(data, list) else [])
                queries = [strip_private_blocks(x) for x in raw_qs if isinstance(x, str) and strip_private_blocks(x)][:4]
            except (ValueError, TypeError, AttributeError, Refused):
                queries = []
            if not queries and clean_req:
                queries = [clean_req[:160]]
            web_hits = advisors.public_web_search(queries, max_results=4, timeout=_tn.get("mech.engine.research_and_verify.timeout_s"))
        hits_md = ("\n".join("- [%s](%s): %s" % (h["title"], h["url"], h["snippet"]) for h in web_hits)
                   if web_hits else "(no external search snippets used or network unavailable)")
        mat_blk = self._resolve_materials(clean_req)
        r_user = ("ENGINEERING DESIGN REQUEST:\n%s\n\nPUBLIC WEB SEARCH FINDINGS:\n%s" % (clean_req, hits_md)
                  + ("\n\n" + mat_blk if mat_blk else "")
                  + (("\n\nEXISTING SPECIFICATION:\n" + prev_context[:4000]) if prev_context else ""))
        if reuse:
            research_md = old_md                                             # the same request was researched already: no second bill
            self._ev("notice", ok=True, text="Dùng lại research.md đã tra cho đúng yêu cầu này (không tra lại).")
        else:
            try:
                research_md = (self.ask("strong", "spec-research", prompts.WEB_RESEARCH_SYSTEM, r_user, web=use_web) or "").strip()
            except Refused:
                research_md = ""
            if research_md:
                self.write("research.md", research_md + "\n")
                self.write("work/research.key", key + "\n")

        calc_tries = max(1, int(tries or self.opt.get("calc_tries") or 3))
        own_box = box is None
        if own_box:
            box = self.box("calc")
        best = None  # (score_tuple, code, parsed_json)
        error = ""
        last_code = ""
        try:
            with open(englib.__file__, encoding="utf-8") as f:
                box.put("englib.py", f.read())
            _est_path = os.path.join(os.path.dirname(englib.__file__), "englib_structural.py")
            if os.path.isfile(_est_path):
                with open(_est_path, encoding="utf-8") as f:
                    box.put("englib_structural.py", f.read())
            try:
                _dd = self.opt.get("data_dir") or _cf_config.data_dir(_cf_config.load())
                _mdb = materials_mod.list_items(_dd, self.dir, kind="material")
                box.put("materials_db.json", json.dumps(_mdb, ensure_ascii=False))
            except Exception:  # noqa: BLE001
                pass
            for _ in range(calc_tries):
                c_user = "DESIGN REQUEST:\n%s\n\nENGINEERING RESEARCH:\n%s" % (clean_req, research_md[:6000])
                if prev_context:
                    c_user += "\n\nCURRENT SPEC SUMMARY:\n" + prev_context[:2500]
                if error:
                    c_user += "\n\nYOUR PREVIOUS SCRIPT:\n```python\n%s\n```\n\nFAILURE / UNMET CHECKS (adjust sections, thickness, or geometry until ALL checks pass):\n%s" % (last_code[-4000:], error[-2500:])
                try:
                    reply = self.ask("strong", "spec-calc", prompts.CALC_SYSTEM, c_user)
                except Refused as e:
                    error = "the advisor refused to write calc.py (%s)" % str(e)[-200:]
                    break
                code = (code_block(reply) or (reply or "")).strip()
                last_code = code
                ast_err = englib.inspect_calc_script(code)
                if ast_err:
                    error = "AST rejected: " + ast_err
                    continue
                box.put("calc.py", code)
                rc, out = box.run(["python", "calc.py"], 120)
                line = next((ln for ln in reversed((out or "").splitlines()) if ln.startswith("CALC ")), None)
                if rc or not line:
                    error = "calc.py crashed (exit %d):\n%s" % (rc, (out or "")[-1200:])
                    continue
                try:
                    g = json.loads(line[5:])
                    if not isinstance(g.get("total"), int) or g["total"] < 1:
                        raise ValueError("CALC total must be >= 1")
                except (ValueError, TypeError) as err:
                    error = "bad CALC json: %s" % err
                    continue
                passed = int(g.get("passed") or 0)
                total = int(g["total"])
                score = (1 if passed == total else 0, passed, -total)
                if best is None or score > best[0]:
                    best = (score, code, g)
                if passed == total:
                    break
                fails = [r for r in (g.get("results") or []) if not r.get("ok")]
                error = "%d/%d passed. Failing checks:\n%s" % (
                    passed, total, "\n".join("- %s (%s): %s" % (r.get("id"), r.get("text"), r.get("detail")) for r in fails)
                )
        finally:
            if own_box:
                box.close()

        if best:
            _, b_code, b_g = best
            p_items = b_g.get("params") or {}
            calc_md = write_calc(self.dir, b_code, b_g)
            out_info = {"research": research_md, "calc": b_g, "passed": b_g.get("passed", 0),
                        "total": b_g.get("total", 0), "calc_md": calc_md, "params": p_items, "web_hits": len(web_hits)}
        else:
            calc_md = "# Engineering Verification Report\n\nCalculation loop did not yield a valid script (%s).\n" % (error[:400] or "no output")
            self.write("calc_report.md", calc_md)
            out_info = {"research": research_md, "calc": None, "passed": 0, "total": 0,
                        "calc_md": calc_md, "params": {}, "web_hits": len(web_hits)}
        self._ev("mech_engineering", research_md=research_md, calc_report_md=calc_md,
                 passed=out_info["passed"], total=out_info["total"], params=out_info["params"], web_hits=len(web_hits))
        return out_info

    def complexity(self):
        """0-token judgement from spec.md, requirements.json and hw.py -> {"simple", "reasons", "parts", "reqs"}.
        Simple = few parts, no purchased parts, no mechanism words, a list of checks to judge it by."""
        o, reasons = self.opt, []
        found = self.requirements()
        run, skipped = found or ([], [])
        parts = [x for x in reqcheck.labels(run) if "*" not in x]
        n_req = len(run) + len(skipped)
        if found is None or not run:
            reasons.append("chưa có danh sách kiểm để chấm bài")
        if self.read("hw.py", "").strip():
            reasons.append("có linh kiện mua sẵn (hw.py)")
        if len(parts) > int(o["simple_max_parts"]):
            reasons.append("%d chi tiết (> %d)" % (len(parts), int(o["simple_max_parts"])))
        if n_req > int(o["simple_max_reqs"]):
            reasons.append("%d yêu cầu (> %d)" % (n_req, int(o["simple_max_reqs"])))
        words = sorted({m.group(0).lower() for m in MECHANISM_WORDS.finditer(self.read("spec.md", ""))})
        if words:
            reasons.append("có cơ cấu: " + ", ".join(words[:5]))
        return {"simple": not reasons, "reasons": reasons, "parts": len(parts), "reqs": n_req}

    def _choose_route(self):
        """Decides once per plan who plans: sets self._local_plan, records it in the state, tells the user."""
        self._local_plan = False
        if self.opt.get("route") != "auto" or not self.local:
            self.state["route"] = {"simple": False, "by": "advisor"}; self.save()
            return False
        c = self.complexity()
        self._local_plan = c["simple"]
        self.state["route"] = dict(c, by="local" if c["simple"] else "advisor"); self.save()
        self._ev("notice", ok=True, text=("🪶 Thiết kế đơn giản (%d chi tiết, %d yêu cầu): Qwen lập kế hoạch, viết bộ kiểm riêng và dựng; cố vấn chỉ làm thay phần Qwen không làm được."
                                           % (c["parts"], c["reqs"])) if c["simple"]
                 else "🧭 Cố vấn lập kế hoạch: " + "; ".join(c["reasons"]))
        return c["simple"]

    def _draft_routed(self, box, stage, system, user, base, design_only, tries, wanted_parts=None, keep=""):
        """draft(), but a local plan that cannot be used falls back to the advisor (the rest of this plan too)."""
        if self._local_plan:
            try:
                return self.draft(box, stage, system, user, base, design_only, 2, wanted_parts=wanted_parts)
            except RuntimeError as e:
                self._local_plan = False
                self.state.setdefault("route", {})["fallback"] = "%s: %s" % (stage, str(e)[:200]); self.save()
                self._ev("notice", ok=False, text="Qwen chưa lập được kế hoạch (%s): chuyển cho cố vấn." % stage)
        return self.draft(box, stage, system, user, base, design_only, tries, wanted_parts=wanted_parts, keep=keep)

    def _group_design(self, user, wanted):
        """Write the design module in subsystems? "auto": a long specification or many part labels (never for a simple design planned locally)."""
        mode = str(self.opt.get("design_groups", "auto")).lower()
        if mode in ("off", "false", "0", "no") or self._local_plan:
            return False
        if mode in ("on", "true", "1", "yes"):
            return True
        return len(wanted or ()) >= int(self.opt.get("group_min_parts") or 14) or len(user) >= int(self.opt.get("group_min_spec_chars") or 12000)

    def design_in_groups(self, box, user, key, tries=3):
        """Step 1 in parts: an outline of 2-6 subsystems, then one answer per subsystem appended to the module.
        Each group defines a literal `TASKS_G<i>`; the finished module gets one literal `TASKS`. Every finished group is kept on disk,
        so a stopped run (limit, restart) goes on with the next group."""
        o_path = "work/design-%s-outline.json" % key
        groups = None
        try:
            groups = json.loads(self.read(o_path, "") or "null")
        except ValueError:
            groups = None
        if not groups:
            reply = self.ask("strong", "plan-outline", prompts.OUTLINE_SYSTEM, user)
            m = re.search(r"\{.*\}", reply or "", re.S)
            try:
                data = json.loads(m.group(0) if m else "")
                groups = [{"name": str(g["name"])[:80], "parts": [str(x)[:120] for x in g.get("parts") or []][:20]}
                          for g in data.get("groups") or [] if isinstance(g, dict) and g.get("name")][:8]
            except (ValueError, TypeError, AttributeError, KeyError):
                groups = None
            if not groups:
                raise RuntimeError("no usable subsystem outline from the advisor: %s" % (reply or "")[:300])
            self.write(o_path, json.dumps(groups, ensure_ascii=False, indent=1))
        n = len(groups)
        outline = "\n".join("%d. %s: %s" % (i + 1, g["name"], ", ".join(g["parts"])) for i, g in enumerate(groups))
        module, tasks = "", []
        for i in range(n, 0, -1):                                           # the furthest group already written
            done = self.read("work/design-%s-g%d.py" % (key, i), "")
            if done:
                module, start = done, i + 1
                break
        else:
            start = 1
        if start > 1:
            self._ev("notice", ok=True, text="Kế hoạch theo cụm: dùng lại %d/%d cụm đã viết." % (start - 1, n))
        for i in range(start, n + 1):
            g = groups[i - 1]
            system = prompts.DESIGN_GROUP_FIRST if i == 1 else prompts.DESIGN_GROUP_NEXT
            ask = "%s\n\nSUBSYSTEMS OF THIS DESIGN (written one per answer):\n%s\n\nNOW WRITE PART %d of %d: %s\nParts of this group: %s\nName its list `TASKS_G%d`." % (
                user, outline, i, n, g["name"], ", ".join(g["parts"]), i)
            tail = "\nTASKS = " + " + ".join("TASKS_G%d" % j for j in range(1, i + 1)) + "\n"
            self._ev("notice", ok=True, text="Kế hoạch theo cụm %d/%d: %s" % (i, n, g["name"]))
            whole, tasks = self.draft(box, "design", system, ask, module, True, tries, tail=tail)
            module = whole[:-len(tail)] if whole.endswith(tail) else whole
            self.write("work/design-%s-g%d.py" % (key, i), module)
        if not tasks:
            tasks, err = self.tasks_of(box, module + "\nTASKS = " + " + ".join("TASKS_G%d" % j for j in range(1, n + 1)) + "\n", True)
            if not tasks:
                raise RuntimeError("the grouped design does not load: %s" % (err or "")[-600:])
        return module.rstrip() + "\n\n# all subsystems, in build order\nTASKS = %s\n" % pprint.pformat([tuple(t) for t in tasks], width=160)

    def plan(self, request=None, tries=3):
        """Two advisor steps, so that no single answer gets too long: the design (kept on disk and reused on a retry), then the assembly."""
        box = self.box("plan")
        try:
            if not os.path.isfile(self.path("spec.md")):
                if not request:
                    raise RuntimeError("the project has no spec.md: give a request")
                self.write("work/request.md", request)                      # kept, so that an interrupted first step can be taken up again
                spec_in = request
                mat_blk = self._resolve_materials(request)
                if mat_blk:
                    spec_in += "\n\n" + mat_blk
                if self.opt.get("auto_eng") and not os.path.isfile(self.path("work/calc.json")):
                    eng = self.research_and_verify(request, box=box)
                    spec_in += ("\n\nVERIFIED ENGINEERING RESEARCH (`research.md`):\n" + eng["research"]
                                + "\n\nVERIFIED CALCULATIONS & PARAMETERS (`calc_report.md`):\n" + eng["calc_md"])
                self.write("spec.md", clean_spec_markdown(self.ask("strong", "spec", prompts.SPEC_SYSTEM, spec_in)) + "\n")
                self.crosscheck_spec(spec_in)
            have, made = self.read("requirements.json", ""), self.state.get("list")
            untouched = bool(have and made and made["file"] == _digest(have))     # nobody edited the generated list: safe to make it again
            if self.opt["requirements"] and not self.read("check.py", "") and (not have or (untouched and self._list_outdated())):
                self.make_requirements()                                    # from the specification alone: the designer cannot shape its own test
            simple = self._choose_route()
            have_a, made_a = self.read("check_auto.py", ""), self.state.get("auto_check")
            untouched_a = bool(have_a and made_a and made_a.get("file") == _digest(have_a))
            if self.opt.get("auto_check") and not self.read("check.py", "") and (not have_a or (untouched_a and self._auto_outdated())) and self._needs_auto_checks():
                if self.make_auto_checks(box=box) is None and simple:
                    self._ev("notice", ok=False, text="Qwen chưa viết được bộ kiểm riêng (check_auto.py): chuyển cho cố vấn viết.")
                    self._local_plan = False                                 # the advisor writes the checker; the plan stays with Qwen
                    try:
                        self.make_auto_checks(box=box)
                    finally:
                        self._local_plan = True
            spec, hw = self.read("spec.md"), self.read("hw.py", "")
            auto_info = self.auto_checker_info()
            wanted = sorted(set(reqcheck.labels((self.requirements() or ([], []))[0])) | set(auto_info["parts"] if auto_info else []))
            user = spec + ("\n\nSOURCE OF MODULE `hw` (already in scope):\n```python\n%s\n```" % hw if hw else "")
            key = hashlib.sha256((user + self.picture_key).encode()).hexdigest()
            design = self.read("work/design-%s.py" % key[:12], "") or None
            if design is None:
                if self._group_design(user, wanted):
                    design = self.design_in_groups(box, user, key[:12], tries)
                else:
                    design = self._draft_routed(box, "design", prompts.DESIGN_SYSTEM, user, "", True, tries)[0]
                self.write("work/design-%s.py" % key[:12], design)
            names = ("\n\nPART LABELS an independent checker will look for (use exactly these as keys of `parts`; * stands for any text): " + ", ".join(wanted)) if wanted else ""
            meta_c = ""
            if auto_info and auto_info.get("meta"):
                meta_c = "\n\nREQUIRED `META` DICTIONARY KEYS from `assemble(P)`:\n" + "\n".join("- %s: %s" % (k, v) for k, v in auto_info["meta"].items())
            plan, tasks = self._draft_routed(box, "assembly", prompts.ASSEMBLY_SYSTEM, user + names + meta_c + "\n\nYOUR MODULE FROM STEP 1:\n```python\n%s\n```" % design, design, False, tries, wanted_parts=wanted,
                                             keep="assembly-%s.json" % key[:12])
            self.write("plan.py", plan)
            self.write("plan.md", "# Build plan (review, then approve)\n\nAdvisor cost so far: %.2f USD\n\n" % self.state["usd"] + "".join("## %d. %s\n%s\n\n" % (i + 1, t, s) for i, (t, s) in enumerate(tasks)) + self._checks_markdown())
            self.state.update(tasks={}, assembly=[], approved=None); self.save()
            for f in os.listdir(os.path.join(self.work, "tasks")):
                os.remove(os.path.join(self.work, "tasks", f))
            if os.path.isfile(self.path("work/fixes.py")):
                os.remove(self.path("work/fixes.py"))
            return tasks
        finally:
            self._local_plan = False
            box.close()

    def revise(self, request, auto_eng=None, tries=3):
        """Incrementally revise research/calc/spec/plan while keeping unaffected `work/tasks/*.py` solids."""
        if not os.path.isfile(self.path("spec.md")) or not os.path.isfile(self.path("plan.py")):
            raise RuntimeError("project needs existing spec.md and plan.py before revise (run plan first)")
        old_spec = self.read("spec.md")
        old_plan = self.read("plan.py")
        hw = self.read("hw.py", "")
        box = self.box("plan")
        try:
            use_eng = self.opt.get("auto_eng") if auto_eng is None else bool(auto_eng)
            eng = self.research_and_verify(request, box=box, prev_context=old_spec) if use_eng else None
            spec_rev_user = ("CURRENT SPEC (`spec.md`):\n%s\n\nUSER REVISION REQUEST:\n%s" % (old_spec, request)
                             + (("\n\nUPDATED VERIFIED RESEARCH & CALCULATIONS:\n%s\n\n%s" % (eng["research"], eng["calc_md"])) if eng else ""))
            new_spec = clean_spec_markdown(self.ask("strong", "spec-revise", prompts.SPEC_REVISE_SYSTEM, spec_rev_user)) + "\n"
            self.write("spec.md", new_spec)

            if self.opt["requirements"] and not self.read("check.py", ""):
                self.make_requirements()
            if self.opt.get("auto_check") and not self.read("check.py", "") and self._needs_auto_checks():
                self.make_auto_checks(box=box)

            auto_info = self.auto_checker_info()
            wanted = sorted(set(reqcheck.labels((self.requirements() or ([], []))[0])) | set(auto_info["parts"] if auto_info else []))
            names = ("\n\nPART LABELS an independent checker will look for: " + ", ".join(wanted)) if wanted else ""
            meta_c = ""
            if auto_info and auto_info.get("meta"):
                meta_c = "\n\nREQUIRED `META` DICTIONARY KEYS from `assemble(P)`:\n" + "\n".join("- %s: %s" % (k, v) for k, v in auto_info["meta"].items())
            rev_plan_user = ("REVISED SPECIFICATION:\n%s" % new_spec
                             + ("\n\nSOURCE OF MODULE `hw` (already in scope):\n```python\n%s\n```" % hw if hw else "")
                             + names + meta_c
                             + "\n\nREVISION REQUEST:\n%s\n\nPREVIOUS `plan.py`:\n```python\n%s\n```" % (request, latest(old_plan)))
            new_plan_raw, tasks = self.draft(box, "revise", prompts.PLAN_REVISE_SYSTEM, rev_plan_user, old_plan, False, tries, wanted_parts=wanted)
            new_plan = latest(new_plan_raw).strip() + "\n"
            task_dir = os.path.join(self.work, "tasks")
            task_srcs = {}
            for fn in os.listdir(task_dir):
                if fn.endswith(".py"):
                    tn = fn[:-3]
                    task_srcs[tn] = self.read("work/tasks/" + fn, "")
            kept = unchanged_tasks(old_plan, new_plan, task_srcs) & {t[0] for t in tasks}
            self.write("plan.py", new_plan)
            self.write("plan.md", "# Build plan (revised — review, then approve)\n\nAdvisor cost so far: %.2f USD\nKept unchanged parts: %s\n\n"
                       % (self.state["usd"], ", ".join(sorted(kept)) or "(none)")
                       + "".join("## %d. %s\n%s\n\n" % (i + 1, t, s) for i, (t, s) in enumerate(tasks))
                       + self._checks_markdown())
            for fn in os.listdir(task_dir):
                if fn.endswith(".py") and fn[:-3] not in kept:
                    os.remove(os.path.join(task_dir, fn))
            prev_tasks_state = self.state.get("tasks") or {}
            self.state["tasks"] = {k: v for k, v in prev_tasks_state.items() if k in kept}
            self.state.update(assembly=[], approved=None)
            self.save()
            if os.path.isfile(self.path("work/fixes.py")):
                os.remove(self.path("work/fixes.py"))
            return {"tasks": tasks, "kept": sorted(kept), "rebuilt": [n for n, _ in tasks if n not in kept], "eng": eng}
        finally:
            box.close()

    def draft(self, box, stage, system, user, base, design_only, tries, wanted_parts=None, tail="", keep=""):
        """Ask for a module (or the part appended to `base`) until it loads -> (whole module, tasks). Cut-off answers keep complete definitions and continue.
        keep: a file name under work/ where the answer so far is kept, so that a stopped run (limit, restart) corrects it instead of asking anew."""
        added, error, cut, bad, cont, max_cont = "", "", False, 0, 0, 3

        def _keep():
            if keep:
                self.write("work/" + keep, json.dumps({"base": hashlib.sha256((base + "\0" + user).encode()).hexdigest(), "added": added}))

        def _done():                                                  # kept only for a stopped run: a later "replan" asks anew
            if keep and os.path.isfile(self.path("work/" + keep)):
                os.remove(self.path("work/" + keep))

        if keep:
            try:
                saved = json.loads(self.read("work/" + keep, "") or "null") or {}
            except ValueError:
                saved = {}
            if saved.get("base") == hashlib.sha256((base + "\0" + user).encode()).hexdigest() and saved.get("added"):
                added = saved["added"]
                module = (base + "\n\n" + added).strip() + "\n" + tail
                tasks, error = self.tasks_of(box, module, design_only, wanted_parts=wanted_parts)
                self._ev("notice", ok=True, text="Dùng lại câu trả lời %s đã có%s." % (stage, "" if tasks else ", chỉ yêu cầu sửa chỗ lỗi"))
                if tasks:
                    _done()
                    return module, tasks

        while bad < tries:
            if not added and not error:
                ask = user
            elif not added:
                ask = "%s\n\nPREVIOUS ATTEMPT FAILED:\n%s\nReply with ONE complete ```python block." % (user, error)
            elif cut:
                ask = ("%s\n\nYOUR ANSWER SO FAR (was cut off at the output limit):\n```python\n%s\n```\nDo NOT repeat the definitions above. "
                       "Reply with ONE ```python block containing ONLY the remaining definitions needed to finish (%s); it will be appended." % (user, latest(added), error))
            else:
                ask = ("%s\n\nYOUR ANSWER SO FAR:\n```python\n%s\n```\nIt cannot be used:\n%s\nReply with ONE ```python block containing only the corrected or missing definitions; "
                       "it is appended, and a later definition replaces an earlier one." % (user, latest(added), error))
            try:
                new, is_cut = salvage_code(self.ask("strong", "plan-" + stage, system, ask))
            except OutputCap:
                error = ("your answer ran past the output limit and was lost: write FAR less this time "
                         "(no comments or docstrings, loops over small tables, helpers instead of repeated code)")
                cut = False; bad += 1
                continue
            if not new:
                error = "answer was cut off before completing definitions — keep helpers compact" if is_cut else "no complete ```python block"
                cut = False; bad += 1
                continue
            added = latest((added + "\n\n" + new).strip())
            _keep()
            module = (base + "\n\n" + added).strip() + "\n" + tail
            tasks, error = self.tasks_of(box, module, design_only, wanted_parts=wanted_parts)
            if tasks and not is_cut:
                _done()
                return module, tasks
            if is_cut and cont < max_cont:
                cont += 1; cut = True
                error = error or "finish any remaining definitions that were cut off"
                continue
            if tasks:
                _done()
                return module, tasks
            cut = False; bad += 1
        raise RuntimeError("no usable %s after %d tries: %s" % (stage, tries, error[-600:]))

    def approve(self):
        self.requirements()                                                  # an unreadable list or auto-checker must not be approved
        self.auto_checker_info()
        reqs = self.read("requirements.json", "")
        auto_c = self.read("check_auto.py", "")
        mark = _digest(reqs + ("\0" + auto_c if auto_c else "")) if (reqs or auto_c) else ""
        if mark != self.state.get("checks", ""):                             # other measurements: the fix rounds start again
            self.state["assembly"], self.state["checks"] = [], mark
        self.state["approved"] = self.fingerprint(); self.save()

    # ---------- 1-3. one task
    def build_task(self, box, plan, name, instruction, steps=None):
        """steps: only these rungs of the ladder (the editing agent runs the local model's rungs and advises itself); a failure then leaves the record alone."""
        self._put_runtime(box)
        spec = self.read("spec.md")
        view = self.prelude() + without(plan, ("assemble",))
        code, output, advice = None, "", ""
        failed_history = []
        started = time.time()
        o = self.opt
        partial = steps is not None
        if steps is None and (self.state.get("route") or {}).get("simple"):
            steps = ["worker", "worker", "worker_if_new", "advise", "worker"] + ["strong"] * o["strong_tries"]    # simple design: shorter local rungs, same teacher hint then teacher writes
        steps = steps or (["worker"] * o["worker_tries"] + ["advise"] + ["worker"] * o["worker_tries_after_advice"] + ["strong"] * o["strong_tries"])
        tries = 0

        idiom_blk = ""
        if o.get("use_idioms", True):
            dd = o.get("data_dir") or _cf_config.data_dir(_cf_config.load())
            idiom_blk = idioms_mod.format_idioms_prompt(name + " " + str(instruction or ""), domain="mech", data_dir=dd, limit=2)

        def _prompt_head(include_advice=True):
            head = "SPECIFICATION:\n%s\n\nMODULE:\n```python\n%s\n```\n\nTASK `%s`:\n%s" % (spec, view, name, instruction)
            if idiom_blk:
                head += "\n\n" + idiom_blk
            if code or output:
                head += "\n\nLAST ATTEMPT:\n```python\n%s\n```\nITS RESULT:\n%s" % (code or "(none)", output)
                if "SANDBOX API DIAGNOSTIC:" not in output:
                    diag = diagnose_cad_error(output)
                    if diag:
                        head += "\n\n" + diag
            if len(failed_history) > 1:
                hist = "\n".join("- [%s] failed with: %s" % (lbl, err) for lbl, err in failed_history[-4:])
                head += "\n\nFAILED HISTORY (DO NOT REPEAT THESE FAILING CALLS):\n" + hist
            if include_advice and advice:
                head += "\n\nADVICE FROM A SENIOR ENGINEER:\n" + advice
            return head

        def _attempt(who, stage, system_prompt, head, repair=False):
            nonlocal code, output, tries
            tries += 1
            reply = self.ask(who, stage, system_prompt, head)
            new = code_block(reply)
            if not new or "def task_%s(" % name not in new:
                output = "no ```python block defining task_%s()" % name
                failed_history.append(("%s try %d" % (who, tries), output))
                return False
            code = new
            box.put("module.py", self.module(plan, code)); box.put("run_task.py", prompts.RUN_TASK)
            rc, out = box.run(["python", "run_task.py", name], 600)
            output = out[-4000:]
            tb_part = out.split("\nSANDBOX API DIAGNOSTIC:")[0].strip()
            last_ln = (tb_part.splitlines() or ["?"])[-1]
            self.write("work/replies/%03d-%s-result.txt" % (len(self.state["calls"]), name), "exit %d\n%s" % (rc, out))
            self.log("    %s try %d by %s: %s" % (name, tries, stage if repair else who, "ok" if rc == 0 else last_ln[:160]))
            self._ev("cell", n=len(self.state["calls"]), ok=(rc == 0), code="# task_%s (try %d, %s)\n%s" % (name, tries, stage if repair else who, code),
                     output=out[-1500:] if rc == 0 else "", error="" if rc == 0 else last_ln[:300])
            if rc == 0:
                self.write("work/tasks/%s.py" % name, code)
                rec = {"by": "strong" if repair else who, "tries": tries, "advised": bool(advice), "chars": len(code)}
                if repair:
                    rec["repaired"] = True
                self.state["tasks"][name] = rec; self.save()
                self._ev("mark", text="Xong chi tiết %s (%s viết, %d lần thử)" % (name, "Qwen" if (who == "worker" and not repair) else "cố vấn", tries), sec=round(time.time() - started, 1), ok=True)
                return True
            failed_history.append(("%s try %d" % (stage if repair else who, tries), last_ln[:200]))
            return False

        def _attempt_bon(stage, system_prompt, head, k):
            """Parallel Best-of-N (`k >= 2`) sampling + concurrent warm-kernel verification & deterministic solid ranking."""
            nonlocal code, output, tries
            tries += 1
            if callable(self.worker_batch):
                t0 = time.time()
                raw_pairs = self.worker_batch(system_prompt, head, k)
                dt = round(time.time() - t0, 1)
                replies = []
                for reply_txt, usage in raw_pairs:
                    self.state["calls"].append({"n": len(self.state["calls"]) + 1, "who": "worker", "stage": stage, "s": dt, "usd": 0.0,
                                                "input": (usage or {}).get("input"), "output": (usage or {}).get("output")})
                    replies.append(reply_txt)
            else:
                with concurrent.futures.ThreadPoolExecutor(max_workers=min(k, 8)) as pool:
                    futs = [pool.submit(self.ask, "worker", stage, system_prompt, head) for _ in range(k)]
                    replies = [f.result() for f in futs]

            candidates = []
            for idx, r_txt in enumerate(replies):
                cand_code = code_block(r_txt)
                if cand_code and "def task_%s(" % name in cand_code:
                    candidates.append((idx, cand_code))
            if not candidates:
                output = "no ```python block defining task_%s() in %d Best-of-N candidates" % (name, len(replies))
                failed_history.append(("worker bon(%d) try %d" % (k, tries), output))
                return False

            def _eval_cand(item):
                c_idx, c_code = item
                sub_box = self.box("bon%d" % c_idx)
                try:
                    self._put_runtime(sub_box)
                    sub_box.put("module.py", self.module(plan, c_code))
                    sub_box.put("run_task.py", prompts.RUN_TASK)
                    rc, out = sub_box.run(["python", "run_task.py", name], 600)
                    # Deterministic ranking penalty: fewer diagnostic hints + compact clean AST wins
                    diag_pen = 500 if "SANDBOX API DIAGNOSTIC:" in out else 0
                    return (rc, diag_pen + len(c_code), c_idx, c_code, out)
                finally:
                    sub_box.close()

            with concurrent.futures.ThreadPoolExecutor(max_workers=min(len(candidates), 4)) as pool:
                evals = list(pool.map(_eval_cand, candidates))

            passing = [ev for ev in evals if ev[0] == 0]
            if passing:
                passing.sort(key=lambda ev: (ev[1], ev[2]))
                _, _, win_idx, win_code, win_out = passing[0]
                code, output = win_code, win_out[-4000:]
                self.write("work/tasks/%s.py" % name, win_code)
                self.state["tasks"][name] = {"by": "worker", "tries": tries, "advised": bool(advice), "chars": len(win_code), "bon_k": k, "bon_passed": len(passing)}
                self.save()
                self._ev("mark", text="Xong chi tiết %s (Qwen Best-of-%d: %d/%d đạt)" % (name, k, len(passing), len(candidates)), sec=round(time.time() - started, 1), ok=True)
                return True

            # Keep informative error from closest candidate
            evals.sort(key=lambda ev: len(ev[4]))
            _, _, _, best_fail_code, best_fail_out = evals[0]
            code, output = best_fail_code, best_fail_out[-4000:]
            tb_part = best_fail_out.split("\nSANDBOX API DIAGNOSTIC:")[0].strip()
            last_ln = (tb_part.splitlines() or ["?"])[-1]
            failed_history.append(("worker bon(%d) try %d" % (k, tries), last_ln[:200]))
            return False

        for step in steps:
            if step == "worker_if_new":                                     # a third local try only when the last two failed differently
                if len(failed_history) >= 2 and failed_history[-1][1] == failed_history[-2][1]:
                    continue
                step = "worker"
            if step == "advise":
                advice = self.ask("strong", "advice-" + name, prompts.ADVICE_SYSTEM, _prompt_head(include_advice=False))
                continue
            sys_p = prompts.WORKER_SYSTEM if step == "worker" else prompts.WRITE_SYSTEM
            bon_k = max(1, int(o.get("worker_bon") or 1))
            if step == "worker" and bon_k > 1:
                if _attempt_bon(name, sys_p, _prompt_head(include_advice=True), bon_k):
                    return True
                continue
            if _attempt(step, name, sys_p, _prompt_head(include_advice=True), repair=False):
                return True

        if partial:
            return False
        repair_rounds = max(0, int(o.get("self_repair_rounds", 0) or 0))
        if repair_rounds > 0:
            self._ev("gate", text="Chi tiết %s kẹt sau %d lần thử — chuyển sang chế độ tự chẩn đoán & sửa sâu" % (name, tries))
            for r in range(1, repair_rounds + 1):
                head = _prompt_head(include_advice=True) + "\n\nREPAIR ROUND %d/%d: Switch strategy or fix broken check_/helper definitions in MODULE." % (r, repair_rounds)
                if _attempt("strong", "repair-" + name, prompts.TASK_REPAIR_SYSTEM, head, repair=True):
                    return True

        self.state["tasks"][name] = {"by": None, "tries": tries, "advised": bool(advice)}; self.save()
        self._ev("mark", text="Chi tiết %s chưa đạt sau %d lần thử" % (name, tries), sec=round(time.time() - started, 1), ok=False)
        return False

    # ---------- 4. assembly
    def grade(self, work, judge, module):
        self._put_runtime(work)
        work.put("model.py", module + "\n\n" + prompts.ASSEMBLY)
        with open(os.path.join(HERE, "export_parts.py"), encoding="utf-8") as f:
            work.put("export_parts.py", f.read())
        work.run(["rm", "-rf", "out"], 60)
        took, t = {}, time.time()
        rc, out = work.run(["python", "export_parts.py", "model.py", "out"], 1800)
        took["build+export"] = round(time.time() - t, 1)
        if rc:
            work.built_model = None
            return {"error": "the assembly does not build:\n" + out[-3500:]}
        work.built_model = _digest(module)                            # work's out/ holds this model: advisory() need not build it again
        t = time.time()
        judge.run(["rm", "-rf", "out"], 60); judge.push_tar(work.pull_tar("out"))
        took["copy to checker"] = round(time.time() - t, 1)
        result = None
        scripts = ["check.py"] + (["check_requirements.py"] if self.read("requirements.json", "") else [])    # check_auto.py never counts: see advisory()
        for script in scripts:
            t = time.time()
            rc, out = judge.run(["python", script, "out"], 3600)
            took[script] = round(time.time() - t, 1)
            line = next((x for x in reversed(out.splitlines()) if x.startswith("GRADE ")), None)
            if not line:
                return {"error": "the checker %s failed:\n%s" % (script, out[-2000:])}
            g = json.loads(line[6:])
            if result is None:
                result = g
            else:
                result.update(passed=result.get("passed", 0) + g["passed"], total=result.get("total", 0) + g["total"],
                              results=result.get("results", []) + g["results"])
        self._timing("grade", took)
        return result

    def _timing(self, what, took):
        """Seconds of each step of a build, kept in work/timing.json (last 40) and shown: where the time of a build goes."""
        try:
            rows = json.loads(self.read("work/timing.json", "") or "[]")
        except ValueError:
            rows = []
        rows = (rows + [{"at": time.strftime("%Y-%m-%d %H:%M:%S"), "what": what, "sec": took}])[-40:]
        self.write("work/timing.json", json.dumps(rows, indent=1))
        self._ev("notice", ok=True, text="⏱ %s: %s" % (what, ", ".join("%s %ss" % kv for kv in took.items())))

    def crosscheck_spec(self, spec_in):
        """Before anything is designed: does the specification contradict the calculation it came from? Contradictions found are
        handed back to the specification writer once (a model cannot meet two numbers that exclude each other, and fix rounds
        cannot repair that); what is left is written into the specification for the person who approves the plan.
        -> the list of issues (work/spec_crosscheck.json)."""
        calc = self.read("calc.py", "")
        if not (self.opt.get("spec_crosscheck", True) and calc and self.read("spec.md", "")):
            return []
        user = "SPECIFICATION (spec.md):\n%s\n\nCALCULATION SCRIPT (calc.py):\n```python\n%s\n```\n\nITS REPORT (calc_report.md):\n%s" % (
            self.read("spec.md")[:40000], calc[:40000], self.read("calc_report.md", "")[:12000])
        try:
            issues = [i for i in (_json_object(self.ask("strong", "spec-crosscheck", prompts.SPEC_CROSSCHECK_SYSTEM, user)).get("issues") or [])
                      if isinstance(i, dict) and i.get("what")]
        except (Budget, Refused) as e:
            self.log(str(e)); return []
        if issues:
            listed = "\n".join("- %s: specification says \"%s\"; calc.py says \"%s\". %s Resolve: %s" % (
                i.get("what"), i.get("spec", ""), i.get("calc", ""), i.get("why", ""), i.get("resolve", "")) for i in issues)
            self._ev("gate", text="Spec mâu thuẫn với calc ở %d chỗ — viết lại spec cho nhất quán" % len(issues))
            try:
                fixed = clean_spec_markdown(self.ask("strong", "spec", prompts.SPEC_SYSTEM, spec_in + "\n\nYOUR FIRST SPECIFICATION:\n" + self.read("spec.md")
                                                     + "\n\nCONTRADICTIONS FOUND BETWEEN IT AND calc.py (resolve each one; keep one meaning per word, "
                                                       "and mark any number that must be recomputed because of the choice):\n" + listed))
                self.write("spec.md", fixed + "\n\n## Mâu thuẫn spec – calc đã xử lý (cần người duyệt xem lại)\n\n" + listed + "\n")
            except (Budget, Refused) as e:
                self.log(str(e))
                self.write("spec.md", self.read("spec.md") + "\n\n## Mâu thuẫn spec – calc CHƯA xử lý (người duyệt phải quyết)\n\n" + listed + "\n")
        self.write("work/spec_crosscheck.json", json.dumps(issues, indent=1, ensure_ascii=False))
        self._ev("mark", text="Đối chiếu spec với calc: %s" % ("%d mâu thuẫn" % len(issues) if issues else "nhất quán"), ok=not issues)
        return issues

    def triage(self, work, grade, what="assembly", sources=""):
        """Review checks that keep failing: who is wrong, the model, the checker or the specification?
        One advisor answer proposes probes, they run on the built model in `work`, a second answer decides from the measurements.
        -> {check: {"verdict": "model"|"checker"|"spec", "why"}}, kept in work/triage-<what>.json."""
        failing = _fail_ids(grade)
        if not failing or not self.strong or self.opt.get("budget_usd", 1) <= 0:     # a build without an advisor (the design assistant's)
            return {}
        self._ev("gate", text="Rà lại %d phép kiểm còn trượt (%s): lỗi ở mô hình, bộ kiểm hay spec?" % (len(failing), what))
        shown = "\n".join("- %s: %s" % (r["check"], r["detail"]) for r in grade["results"] if not r.get("ok"))[:7000]
        reqs = []
        try:
            for r in json.loads(self.read("requirements.json", "") or "[]") or []:
                if isinstance(r, dict) and any(str(r.get("id", "")) and c.startswith(str(r["id"]) + " ") for c in failing):
                    reqs.append(json.dumps(r, ensure_ascii=False))
        except ValueError:
            pass
        user = "SPECIFICATION:\n%s\n\nFAILING CHECKS:\n%s%s%s" % (
            self.read("spec.md", "")[:30000], shown,
            ("\n\nTHEIR REQUIREMENT ENTRIES (requirements.json; checked by reqcheck.py):\n" + "\n".join(reqs)) if reqs else "",
            ("\n\nCHECK SOURCE:\n```python\n%s\n```" % sources[:20000]) if sources else "")
        first = _json_object(self.ask("strong", "triage", prompts.TRIAGE_SYSTEM, user))
        probes = [(it.get("check"), it.get("probe")) for it in (first.get("items") or []) if isinstance(it, dict) and it.get("probe")]
        if probes:
            outs = []
            for i, (check, code) in enumerate(probes[:12]):
                self._check_stop()
                work.put("probe_%d.py" % i, PROBE_HEAD + str(code))
                rc, out = work.run(["python", "probe_%d.py" % i], 900)
                outs.append("### %s (exit %d)\n%s" % (check, rc, out[-1500:]))
            final = _json_object(self.ask("strong", "triage", prompts.TRIAGE_VERDICT_SYSTEM,
                                          user + "\n\nYOUR FIRST VIEW:\n" + json.dumps(first, ensure_ascii=False)[:6000]
                                          + "\n\nPROBE OUTPUT:\n" + "\n\n".join(outs)))
        else:
            final = first
        found = _verdicts(final, failing)
        self.write("work/triage-%s.json" % what, json.dumps(found, indent=1, ensure_ascii=False))
        counts = {v: sum(1 for x in found.values() if x["verdict"] == v) for v in TRIAGE_VERDICTS}
        self._ev("mark", text="Rà lỗi %s: %d do mô hình, %d do bộ kiểm, %d do spec mâu thuẫn" % (what, counts["model"], counts["checker"], counts["spec"]),
                 ok=not counts["model"])
        return found

    def advisory(self, work, module):
        """Run the AI-written check_auto.py on the delivered model -> {passed, total, results} or {error}, None when there is none.
        For information only: it decides neither pass/fail nor a fix round, and it runs in a container of its own so that it cannot touch the real checkers."""
        code = self.read("check_auto.py", "")
        if not code:
            return None
        self._check_stop()
        started, box = time.time(), None
        try:
            box = self.box("advisory")
            for name, source in (("checklib.py", checklib.__file__), ("reqcheck.py", reqcheck.__file__), ("export_parts.py", os.path.join(HERE, "export_parts.py"))):
                with open(source, encoding="utf-8") as f:
                    (work if name == "export_parts.py" else box).put(name, f.read())
            box.put("hw.py", self.read("hw.py", "")); box.put("check_auto.py", code)
            if getattr(work, "built_model", None) != _digest(module):
                self._put_runtime(work)
                work.put("model.py", module + "\n\n" + prompts.ASSEMBLY)
                work.run(["rm", "-rf", "out"], 60)
                rc, out = work.run(["python", "export_parts.py", "model.py", "out"], 1800)
                if rc:
                    work.built_model = None
                    raise RuntimeError("the delivered model does not build: " + out[-400:])
                work.built_model = _digest(module)
            box.push_tar(work.pull_tar("out"))
            rc, out = box.run(["python", "check_auto.py", "out"], 900)
            line = next((x for x in reversed(out.splitlines()) if x.startswith("GRADE ")), None)
            if not line:
                raise RuntimeError("check_auto.py failed (exit %d): %s" % (rc, out[-600:]))
            data = json.loads(line[6:])
            results = [x for x in data.get("results") or [] if isinstance(x, dict)]
            found = {"passed": sum(bool(x.get("ok")) for x in results), "total": len(results), "results": results}
        except (RuntimeError, ValueError, AttributeError, OSError) as err:
            found = {"error": str(err)[:700]}
        finally:
            if box:
                box.close()
        self.write("work/advisory.json", json.dumps(found, indent=1))
        self._ev("mark", text="Kiểm tham khảo bằng mã AI (không tính đạt/trượt): " + ("%d/%d đạt" % (found["passed"], found["total"]) if "total" in found else "mã kiểm không chạy được"),
                 sec=round(time.time() - started, 1), ok="total" in found and found["passed"] == found["total"])
        if self.opt.get("triage", True) and found.get("total") and found["passed"] < found["total"]:
            try:                                                      # the work box still holds this model and its out/
                found["triage"] = self.triage(work, found, "advisory", sources=code)
                self.write("work/advisory.json", json.dumps(found, indent=1))
            except Budget as e:
                self.log(str(e))
        return found

    def _assemble_and_deliver(self, work, plan, tasks, fresh=False):
        judge = self.box("judge")
        try:
            check = self.read("check.py", "")
            if not check:
                with open(os.path.join(HERE, "check_generic.py"), encoding="utf-8") as f:
                    check = f.read()
            judge.put("check.py", check); judge.put("hw.py", self.read("hw.py", ""))
            for mod in (checklib, reqcheck, assembly_audit):
                with open(mod.__file__, encoding="utf-8") as f:
                    judge.put(os.path.basename(mod.__file__), f.read())
            reqs = self.read("requirements.json", "")
            if reqs:
                with open(reqcheck.__file__, encoding="utf-8") as f:
                    judge.put("check_requirements.py", f.read())
                judge.put("requirements.json", reqs)
            codes = "\n\n".join(self.read("work/tasks/%s.py" % n) for n, _ in tasks)
            if fresh:
                self.state["assembly"] = []; self.save()
                if os.path.isfile(self.path("work/fixes.py")):
                    os.remove(self.path("work/fixes.py"))
                fixes = ""
            else:
                fixes = self.read("work/fixes.py", "")
            best = None                                               # (score, fixes, grade)
            last_error = ""
            stall, reviewed, not_model, triaged = 0, set(), {}, None      # rounds that changed nothing; failing sets already reviewed
            for n in range(min(len(self.state["assembly"]), self.opt["fix_rounds"]), self.opt["fix_rounds"] + 1):    # always measures at least once
                self._check_stop()
                self._ev("phase", what="mech-assembly", round=n)
                started = time.time()
                g = self.grade(work, judge, self.module(plan, codes + "\n\n" + fixes))
                score = g.get("passed", -1)
                self._ev("mark", text="Kiểm lắp ghép vòng %d: %s" % (n, "%d/%d đạt" % (g["passed"], g["total"]) if "total" in g else "không dựng hoặc không chấm được"),
                         sec=round(time.time() - started, 1), ok=bool(g.get("total")) and g["passed"] == g["total"])
                self.state["assembly"].append({"round": n, "passed": g.get("passed"), "total": g.get("total"), "error": (g.get("error") or "")[:300]}); self.save()
                self.write("work/grade-%02d.json" % n, json.dumps(g, indent=1))
                self.log("assembly round %d: %s" % (n, "%d/%d" % (g["passed"], g["total"]) if "total" in g else g["error"][-200:]))
                same = bool(g.get("total")) and best is not None and score == best[0] and _fail_ids(g) == _fail_ids(best[2])
                stall = stall + 1 if same else 0
                if best is None or score >= best[0]:                  # ties and a new build error after a build error are kept: both can be progress
                    best = (score, fixes, g); self.write("work/fixes.py", fixes); last_error = ""
                else:
                    last_error = "Your last change did not improve the result (it gave %s) and was discarded:\n%s" % (
                        "%d passing" % score if score >= 0 else "a build failure", (g.get("error") or _failures(g))[:2500])
                    fixes = best[1]
                if g.get("total") and g["passed"] == g["total"]:
                    break
                if n == self.opt["fix_rounds"]:
                    break
                if stall >= max(1, int(self.opt.get("fix_stall_rounds") or 2)) and self.opt.get("triage", True) and best[2].get("total"):
                    key = tuple(_fail_ids(best[2]))
                    if key in reviewed:                               # reviewed already and fixing still changes nothing
                        self._ev("notice", ok=False, text="Dừng sửa: %d vòng liền không đổi kết quả sau khi đã rà lỗi." % stall)
                        break
                    reviewed.add(key)
                    try:
                        triaged = self.triage(work, best[2])
                    except Budget as e:
                        self.log(str(e)); break
                    not_model = {c: v for c, v in triaged.items() if v["verdict"] != "model"}
                    if len(not_model) == len(triaged):
                        self._ev("notice", ok=True, text="Dừng sửa: các phép kiểm còn trượt đều không do mô hình (bộ kiểm hoặc spec) — xem work/triage-assembly.json.")
                        break
                    stall = 0
                shown = best[2].get("error") or "%d of %d checks pass. Failing:\n%s" % (best[2]["passed"], best[2]["total"], _failures(best[2]))
                if not_model:
                    shown += ("\n\nAn independent review found these failures are NOT the model's fault; do not change the model for them:\n"
                              + "\n".join("- %s (%s): %s" % (c, v["verdict"], v["why"]) for c, v in not_model.items()))
                self._ev("gate", text=shown[:400])
                diag = diagnose_cad_error(shown)
                user = "SPECIFICATION:\n%s\n\nCURRENT MODULE:\n```python\n%s\n```\n\nCHECK RESULT:\n%s%s\n\n%s" % (
                    self.read("spec.md"), latest(self.module(plan, codes + "\n\n" + fixes)), shown,
                    ("\n\n" + diag) if diag else "", last_error)
                stage = "fix-think" if (n >= 2 and (best[2].get("error") or best[0] <= 0)) else "fix"
                try:
                    new = code_block(self.ask("strong", stage, prompts.FIX_SYSTEM, user))
                except Budget as e:
                    self.log(str(e)); break
                if new:
                    fixes = fixes + "\n\n# --- fix %d ---\n" % (n + 1) + new
            if best and best[2].get("error"):
                self._ev("gate", text="Lắp ghép gặp lỗi build123d — tự động giải cứu bằng chế độ suy luận sâu")
                for r in range(1, 3):
                    self._check_stop()
                    shown = best[2].get("error") or ""
                    diag = diagnose_cad_error(shown)
                    user = "SPECIFICATION:\n%s\n\nCURRENT MODULE:\n```python\n%s\n```\n\nASSEMBLY/BUILD ERROR:\n%s%s\n\n%s" % (
                        self.read("spec.md"), latest(self.module(plan, codes + "\n\n" + fixes)), shown,
                        ("\n\n" + diag) if diag else "", last_error)
                    try:
                        new = code_block(self.ask("strong", "rescue-assembly", prompts.ASSEMBLY_RESCUE_SYSTEM, user))
                    except Budget as e:
                        self.log(str(e)); break
                    if not new:
                        continue
                    cand = fixes + "\n\n# --- rescue %d ---\n" % r + new
                    started = time.time()
                    g = self.grade(work, judge, self.module(plan, codes + "\n\n" + cand))
                    score = g.get("passed", -1)
                    self._ev("mark", text="Giải cứu lắp ghép vòng %d: %s" % (r, "%d/%d đạt" % (g["passed"], g["total"]) if "total" in g else "vẫn lỗi dựng"),
                             sec=round(time.time() - started, 1), ok=bool(g.get("total")) and g["passed"] == g["total"])
                    self.state["assembly"].append({"round": "rescue-%d" % r, "passed": g.get("passed"), "total": g.get("total"), "error": (g.get("error") or "")[:300]}); self.save()
                    if score >= best[0]:
                        best = (score, cand, g); fixes = cand; self.write("work/fixes.py", fixes); last_error = ""
                    else:
                        last_error = "Previous rescue did not improve:\n%s" % (g.get("error") or _failures(g))[:2000]
                    if g.get("total") and g["passed"] == g["total"]:
                        break
            final = self.module(plan, codes + "\n\n" + best[1])
            if (self.opt.get("triage", True) and best[2].get("total") and best[2]["passed"] < best[2]["total"]
                    and tuple(_fail_ids(best[2])) not in reviewed):   # what still fails at the end is reviewed once, for the report
                try:
                    if best[2] is not g:
                        self.grade(work, judge, final)                # the work box must hold the delivered model for the probes
                    triaged = self.triage(work, best[2])
                except Budget as e:
                    self.log(str(e))
            found = None
            if self.opt.get("mutation", True) and best[2].get("total") and best[2]["passed"] == best[2]["total"]:
                if best[2] is not g:
                    self.grade(work, judge, final)                    # the judge must hold the delivered solids
                found = self.mutation(judge)
            advice = self.advisory(work, final)                       # before finish(): it rewrites model.py in the work box
            self.finish(work, final)
            return self.report(None, best[2], advice, triaged, mutation=found)
        finally:
            if judge:
                judge.close()

    def _redesign_task_in_plan(self, work, plan, name, instruction):
        """Ask the advisor to fix broken helpers/checks or simplify instructions for a stuck task in `plan.py`."""
        self._ev("gate", text="Đang tự tái thiết kế công thức cho chi tiết %s" % name)
        view = self.prelude() + without(plan, ("assemble",))
        user = "SPECIFICATION:\n%s\n\nMODULE:\n```python\n%s\n```\n\nSTUCK TASK `%s`:\n%s" % (self.read("spec.md"), view, name, instruction)
        reply = self.ask("strong", "repair-plan-" + name, prompts.PLAN_TASK_REDESIGN_SYSTEM % (name, name), user)
        patch = code_block(reply)
        m_instr = re.search(r"(?m)^#\s*TASK\s+%s\s*:\s*(.+)$" % re.escape(name), reply)
        new_instr = m_instr.group(1).strip() if m_instr else instruction
        if not patch or "def assemble(" in patch:
            return plan, new_instr, False
        marker = re.search(r"(?m)^def assemble\s*\(", plan)
        block = "\n\n# --- auto-redesigned %s ---\n%s\n\n" % (name, patch)
        candidate = (plan[:marker.start()] + block + plan[marker.start():]) if marker else (plan + block)
        new_tasks, err = self.tasks_of(work, candidate)
        if not new_tasks or err:
            return plan, instruction, False
        if not (set(self.built()) | {name}).issubset({n for n, _ in new_tasks}):
            return plan, instruction, False
        self.write("plan.py", candidate)
        self.state["approved"] = self.fingerprint(); self.save()
        self.log("    auto-redesigned plan helper/check for task %s" % name)
        return candidate, new_instr, True

    def _preflight_validate_or_repair_plan(self, work, plan):
        """Dry-run `plan.py` (including check_* and assemble); heal broken API idioms automatically."""
        tasks, error = self.tasks_of(work, plan)
        if tasks:
            return plan, tasks
        cur_plan = plan
        for r in range(1, 3):
            self._check_stop()
            self._ev("gate", text="Kiểm tra khô plan.py phát hiện lỗi build123d — tự sửa trước khi dựng (vòng %d)" % r)
            user = "SPECIFICATION:\n%s\n\nCURRENT `plan.py`:\n```python\n%s\n```\n\nSANDBOX DRY-RUN FAILURE:\n%s" % (
                self.read("spec.md", ""), latest(cur_plan), error[-3500:])
            reply = self.ask("strong", "repair-plan-preflight", prompts.PLAN_PREFLIGHT_REPAIR_SYSTEM, user)
            patch = code_block(reply)
            if not patch:
                continue
            cand = latest((cur_plan + "\n\n# --- preflight repair %d ---\n" % r + patch).strip()) + "\n"
            tasks, err2 = self.tasks_of(work, cand)
            if tasks:
                cur_plan = cand
                self.write("plan.py", cur_plan)
                self.state["approved"] = self.fingerprint(); self.save()
                self.log("    preflight repaired plan.py (round %d)" % r)
                return cur_plan, tasks
            error = err2
        raise RuntimeError(error)

    def run(self):
        if not os.path.isfile(self.path("plan.py")):
            raise RuntimeError("no plan yet: cadfabric mech plan")
        if self.state.get("approved") != self.fingerprint():
            raise RuntimeError("the plan (or spec / hw) is not approved in its current form: read plan.md, then cadfabric mech approve")
        plan = self.read("plan.py"); work = self.box("work")
        try:
            plan, tasks = self._preflight_validate_or_repair_plan(work, plan)
            redesign_rounds = max(0, int(self.opt.get("plan_redesign_rounds", 0) or 0))
            for name, instruction in tasks:
                if self.state["tasks"].get(name, {}).get("by") and os.path.isfile(self.path("work/tasks/%s.py" % name)):
                    continue
                self.log("task %s" % name)
                ok = self.build_task(work, plan, name, instruction)
                if not ok and redesign_rounds > 0:
                    for _ in range(redesign_rounds):
                        plan, cur_instr, changed = self._redesign_task_in_plan(work, plan, name, instruction)
                        if changed and self.build_task(work, plan, name, cur_instr):
                            ok = True
                            break
                if not ok:
                    return self.report("task %s did not pass, not even written by the advisor" % name)
            return self._assemble_and_deliver(work, plan, tasks, fresh=False)
        except Budget as e:
            return self.report(str(e))
        finally:
            work.close()

    def built(self):
        """Names of the parts that are built and passed their checks: what a new plan would throw away."""
        return [n for n, t in (self.state.get("tasks") or {}).items() if t.get("by") and os.path.isfile(self.path("work/tasks/%s.py" % n))]

    def edit_task(self, name, change_request):
        """Rebuild one existing task (`@name` or exported `@part` label) with the local worker and re-assemble/re-deliver."""
        if not os.path.isfile(self.path("plan.py")):
            raise RuntimeError("no plan yet: cadfabric mech plan")
        plan = self.read("plan.py"); spec_src = self.read("spec.md", ""); fixes_src = self.read("work/fixes.py", "")
        work = self.box("work")
        try:
            plan, tasks = self._preflight_validate_or_repair_plan(work, plan)
            match = resolve_task_target(name, tasks, plan, spec_src, fixes_src)
            if not match:
                pmap = map_part_labels_to_tasks(plan + ("\n\n" + fixes_src if fixes_src else ""), [t[0] for t in tasks], spec_src=spec_src)
                rev = {}
                for lb, tn in pmap.items():
                    rev.setdefault(tn, []).append(lb)
                avail = ", ".join("@" + t[0] + (" (" + "/".join("@" + lb for lb in rev[t[0]][:2]) + ")" if t[0] in rev else "") for t in tasks)
                raise RuntimeError("Bộ phận '%s' không có task thiết kế riêng (hoặc là linh kiện tiêu chuẩn); các bộ phận sửa được: %s" % (name, avail))
            target = match[0]
            for tn, instr in tasks:
                if tn != target and not os.path.isfile(self.path("work/tasks/%s.py" % tn)):
                    self.log("task %s" % tn)
                    if not self.build_task(work, plan, tn, instr):
                        return self.report("task %s did not pass, not even written by the advisor" % tn)
            prev_code = self.read("work/tasks/%s.py" % target, "")
            edit_instr = match[1] + "\n\nUSER EDIT REQUEST FOR @" + target + ((" (instance selected: %s)" % name) if target != name else "") + ":\n" + change_request.strip()
            if prev_code:
                edit_instr += ("\n\nPREVIOUS WORKING IMPLEMENTATION OF task_%s:\n```python\n%s\n```\n"
                               "Modify `task_%s()` to satisfy the edit request while preserving mating interfaces from plan.py; if `check_%s` rejects the new dimensions requested by the user, redefine `check_%s` consistently in the same block." % (target, prev_code, target, target, target))
            self.log("edit task %s" % target)
            if not self.build_task(work, plan, target, edit_instr):
                return self.report("edited task %s did not pass, not even written by the advisor" % target)
            return self._assemble_and_deliver(work, plan, tasks, fresh=True)
        except Budget as e:
            return self.report(str(e))
        finally:
            work.close()

    def edit_parts(self, raw_tags, change_request):
        """Scoped advisor plan/interface edit for selected `@part` / `@task` tags, keeping untouched parts cached."""
        if not os.path.isfile(self.path("plan.py")):
            raise RuntimeError("no plan yet: cadfabric mech plan")
        plan = self.read("plan.py"); spec_src = self.read("spec.md", ""); fixes_src = self.read("work/fixes.py", "")
        work = self.box("work")
        try:
            plan, tasks = self._preflight_validate_or_repair_plan(work, plan)
            pmap = map_part_labels_to_tasks(plan + ("\n\n" + fixes_src if fixes_src else ""), [n for n, _ in tasks], spec_src=spec_src)
            rev_labels = {}
            for k, v in pmap.items():
                rev_labels.setdefault(v, []).append(k)
            known_low = {k.lower() for k in set(self.part_labels()) | set(pmap)}
            resolved_items, target_tasks, bad_tags = [], [], []
            for tag in raw_tags:
                clean = str(tag or "").strip().lstrip("@")
                m = resolve_task_target(clean, tasks, plan, spec_src, fixes_src)
                if m:
                    resolved_items.append("@%s -> task_%s" % (clean, m[0]))
                    if m[0] not in target_tasks:
                        target_tasks.append(m[0])
                elif clean.lower() in known_low:
                    resolved_items.append("@%s -> assemble/part layout" % clean)
                else:
                    bad_tags.append(clean)
            if bad_tags:
                opts = ", ".join("@" + n + (" (" + "/".join("@" + lb for lb in rev_labels[n][:2]) + ")" if n in rev_labels else "") for n, _ in tasks)
                raise RuntimeError("Bộ phận '%s' không có trong kế hoạch; các bộ phận sửa được: %s" % (", ".join(bad_tags), opts))

            cur_plan = latest((plan + ("\n\n" + fixes_src if fixes_src.strip() else "")).strip()) + "\n"
            auto_info = self.auto_checker_info()
            wanted = sorted(set(reqcheck.labels((self.requirements() or ([], []))[0])) | set(auto_info["parts"] if auto_info else []))
            hw = self.read("hw.py", "")
            user_prompt = (
                "SPECIFICATION:\n%s\n" % spec_src
                + ("\nSOURCE OF MODULE `hw` (already in scope):\n```python\n%s\n```\n" % hw if hw else "")
                + ("\nSELECTED PARTS TO MODIFY:\n- " + "\n- ".join(resolved_items) + "\n" if resolved_items else "")
                + "\nUSER EDIT REQUEST:\n%s\n" % change_request.strip()
                + ("\nREQUIRED PART LABELS in `assemble(P)`: %s\n" % ", ".join(wanted) if wanted else "")
                + "\nCURRENT `plan.py`:\n```python\n%s\n```\n" % cur_plan
            )
            new_plan_raw, new_tasks = self.draft(work, "edit", prompts.PLAN_SCOPED_EDIT_SYSTEM, user_prompt, cur_plan, False, 3, wanted_parts=wanted or None)
            new_plan = latest(new_plan_raw).strip() + "\n"
            task_dir = os.path.join(self.work, "tasks")
            os.makedirs(task_dir, exist_ok=True)
            task_srcs = {}
            for fn in os.listdir(task_dir):
                if fn.endswith(".py"):
                    task_srcs[fn[:-3]] = self.read("work/tasks/" + fn, "")
            kept = unchanged_tasks(cur_plan, new_plan, task_srcs) & {t[0] for t in new_tasks}
            old_asm = _top_defs_ast(cur_plan).get("assemble", (None,))[0]
            new_asm = _top_defs_ast(new_plan).get("assemble", (None,))[0]
            if target_tasks and all(t in kept for t in target_tasks) and old_asm == new_asm:
                kept -= set(target_tasks)
            self.write("plan.py", new_plan)
            self.write("plan.md", "# Build plan (scoped edit — auto-approved)\n\nAdvisor cost so far: %.2f USD\nKept unchanged parts: %s\n\n"
                       % (self.state["usd"], ", ".join(sorted(kept)) or "(none)")
                       + "".join("## %d. %s\n%s\n\n" % (i + 1, t, s) for i, (t, s) in enumerate(new_tasks))
                       + self._checks_markdown())
            for fn in os.listdir(task_dir):
                if fn.endswith(".py") and fn[:-3] not in kept:
                    os.remove(os.path.join(task_dir, fn))
            prev_tasks_state = self.state.get("tasks") or {}
            self.state["tasks"] = {k: v for k, v in prev_tasks_state.items() if k in kept}
            self.state.update(assembly=[], approved=None)
            if os.path.isfile(self.path("work/fixes.py")):
                os.remove(self.path("work/fixes.py"))
            self.approve()
            redesign_rounds = max(0, int(self.opt.get("plan_redesign_rounds", 0) or 0))
            for name, instruction in new_tasks:
                if self.state["tasks"].get(name, {}).get("by") and os.path.isfile(self.path("work/tasks/%s.py" % name)):
                    continue
                self.log("task %s" % name)
                ok = self.build_task(work, new_plan, name, instruction)
                if not ok and redesign_rounds > 0:
                    for _ in range(redesign_rounds):
                        new_plan, cur_instr, changed = self._redesign_task_in_plan(work, new_plan, name, instruction)
                        if changed and self.build_task(work, new_plan, name, cur_instr):
                            ok = True
                            break
                if not ok:
                    return self.report("edited task %s did not pass, not even written by the advisor" % name)
            return self._assemble_and_deliver(work, new_plan, new_tasks, fresh=True)
        except Budget as e:
            return self.report(str(e))
        finally:
            work.close()

    def finish(self, work, module):
        with open(cadlib.__file__, encoding="utf-8") as f:
            self.write("out/cadlib.py", f.read())
        self.write("out/model.py", module + "\n\n" + prompts.ASSEMBLY)
        self._put_runtime(work)
        work.put("model.py", module + "\n\n" + prompts.ASSEMBLY); work.put("deliver.py", prompts.DELIVER)
        work.run(["rm", "-rf", "deliver"], 60)
        rc, out = work.run(["python", "deliver.py"], 1800)
        if rc:
            self.log("could not write the STEP/STL files: " + out[-500:]); return
        work.save_folder("deliver", self.out)

    def mutation(self, judge):
        """Mutation analysis of requirements.json on the solids the judge box holds (after grade()): work/mutation.json.
        Information for whoever reads the list; it never changes pass/fail and costs no tokens."""
        if not self.read("requirements.json", ""):
            return None
        started = time.time()
        parts, seconds = int(self.opt.get("mutation_parts") or 40), float(self.opt.get("mutation_seconds") or 300)
        try:
            for mod in (reqcheck, mutate):
                with open(mod.__file__, encoding="utf-8") as f:
                    judge.put(os.path.basename(mod.__file__), f.read())
            judge.put("requirements.json", self.read("requirements.json"))
            rc, out = judge.run(["python", "mutate.py", "out", "requirements.json", str(parts), str(seconds)], int(seconds) + 900)
            line = next((x for x in reversed(out.splitlines()) if x.startswith("MUTATION ")), None)
            if not line:
                raise RuntimeError("mutate.py failed (exit %d): %s" % (rc, out[-500:]))
            found = json.loads(line[9:])
        except (RuntimeError, ValueError, OSError) as err:
            found = {"error": str(err)[:500]}
        self.write("work/mutation.json", json.dumps(found, indent=1))
        ok = found.get("score") is not None
        self._ev("mark", text="Độ mạnh danh sách kiểm (đột biến): " + ("bắt %d/%d, %d điểm mù" % (found["killed"], found["mutants"], len(found["survivors"])) if ok else "không chạy được"),
                 sec=round(time.time() - started, 1), ok=ok and not found["survivors"])
        return found

    def report(self, stopped=None, grade=None, advisory=None, triaged=None, mutation=None):
        s = self.state; calls = s["calls"]
        by = {}
        for c in calls:
            b = by.setdefault(c["who"], {"calls": 0, "output": 0, "s": 0.0}); b["calls"] += 1; b["output"] += c.get("output") or 0; b["s"] += c["s"]
        measured, ai, unchecked, auto_checks = self.coverage(strict=False)
        basic = not measured and not self.read("check.py", "")                  # AI-written checks never make a build "checked"
        status = stopped or ("ALL %d CHECKS PASS" % grade["total"] if grade and grade.get("passed") == grade.get("total") and grade.get("total") else "checks NOT all passing")
        if basic:
            status += " — BASIC CHECKS ONLY: no requirement of the specification was measured"
        if ai:
            status += " — %d requirement(s) looked at only by AI-written code (advisory, not counted: review check_auto.py)" % len(ai)
        if unchecked and not basic:
            status += " — %d requirement(s) NOT checked" % len(unchecked)
        failed = (advisory or {}).get("total", 0) - (advisory or {}).get("passed", 0)
        if failed:
            status += " — %d advisory AI check(s) failed (not counted)" % failed
        try:
            calc = json.loads(self.read("work/calc.json", "") or "null")
        except ValueError:
            calc = None
        calc_bad, calc_open = calc_coverage(calc, [c["id"] for c in auto_checks or ()])
        if calc_bad:
            status += " — %d calculation check(s) in calc.py FAIL" % len(calc_bad)
        lines = ["# Mechanical build report", "", "Status: %s" % status, "Advisor cost: %.2f USD (local model: 0 USD cloud)" % s["usd"]]
        listed = len(measured) + len(ai) + len(unchecked)
        if listed:
            lines.append("Coverage: %d/%d requirement entries measured by the kernel (%.0f%%), %d only by AI-written code, %d not checked" % (
                len(measured), listed, 100.0 * len(measured) / listed, len(ai), len(unchecked)))
        lines.append("")
        if grade and grade.get("total"):
            lines += ["Checks: %d/%d%s" % (grade["passed"], grade["total"], "".join(", %s %s" % (k, grade[k]) for k in ("parts", "mass_g") if k in grade)), "", _failures(grade), ""]
        for title, found in (("still failing", triaged), ("advisory AI checks failing", (advisory or {}).get("triage"))):
            if found:
                lines += ["## Review of the %s (independent re-measurement)" % title, "",
                          "| check | fault of | why |", "|---|---|---|"]
                lines += ["| %s | %s | %s |" % (c, {"model": "the model", "checker": "the checker", "spec": "the specification"}[v["verdict"]],
                                                  v["why"].replace("|", "/").replace("\n", " ")) for c, v in found.items()] + [""]
        try:
            lines += ["**Lưu ý:** " + n for n in self.checks_summary()["notes"]]
        except RuntimeError:
            pass                                                             # unreadable list: already reported as not checked
        if measured:
            by_id = {}
            for x in (grade or {}).get("results", []):
                if x.get("id"):
                    by_id.setdefault(x["check"], x)
            lines += ["## Requirements measured", ""]
            for r in measured:
                x = by_id.get("%s %s" % (r["id"], reqcheck.describe(r)))
                lines.append("- %s %s: %s%s" % (r["id"], "not run" if x is None else "PASS" if x["ok"] else "FAIL", reqcheck.describe(r), " — " + x["detail"] if x else ""))
            lines.append("")
        if auto_checks:
            by_auto = {str(x.get("id") or "").strip(): x for x in (advisory or {}).get("results", []) if x.get("id")}
            lines += ["## Product-specific sandbox checks (`check_auto.py`, AI-written, advisory: not counted in pass/fail)", ""]
            if (advisory or {}).get("error"):
                lines += ["The checker did not run: " + advisory["error"], ""]
            for c in auto_checks:
                x = by_auto.get(c["id"])
                lines.append("- %s %s: %s → %s%s" % (c["id"], "not run" if x is None else "PASS" if x["ok"] else "FAIL", c["text"], c["how"], (" — " + x["detail"] if x else "")))
            lines.append("")
        if ai:
            lines += ["## Checked only by AI-written code (%d): a person should read check_auto.py" % len(ai), ""]
            lines += ["- %s: %s — requirement list: %s — the code says it measures: %s" % (u["id"], u["text"], u["why"], u["how"]) for u in ai] + [""]
        if calc_bad:
            lines += ["## Calculation checks failing in calc.py (%d): engineering findings, not counted above" % len(calc_bad), ""]
            lines += ["- %s: %s — %s" % (r["id"], r.get("text", ""), str(r.get("detail", ""))[:300]) for r in calc_bad] + [""]
        if calc_open:
            lines += ["## Calculation checks not re-measured on the CAD (%d): calc.py used its own assumed geometry for these" % len(calc_open), ""]
            lines += ["- %s: %s" % (r["id"], r.get("text", "")) for r in calc_open] + [""]
        if mutation:
            lines += mutate.markdown(mutation)
        if unchecked:
            lines += ["## NOT checked (%d): passing the checks says nothing about these" % len(unchecked), ""]
            lines += ["- %s: %s — %s" % (u["id"], u["text"], u["why"]) for u in unchecked] + [""]
        lines += ["## Who built what", "", "| task | written by | attempts | needed advice |", "|---|---|---|---|"]
        lines += ["| %s | %s | %s | %s |" % (n, {"worker": "local model", "strong": "advisor", None: "not passed"}[t.get("by")], t.get("tries"), "yes" if t.get("advised") else "no") for n, t in s["tasks"].items()]
        lines += ["", "Assembly fixes by the advisor: %d rounds" % max(len(s["assembly"]) - 1, 0), "", "## Model calls", ""]
        lines += ["- %s: %d calls, %d output tokens, %.0f min" % (k, v["calls"], v["output"], v["s"] / 60) for k, v in by.items()]
        text = "\n".join(lines) + "\n"
        self.write("out/report.md", text)
        return {"stopped": stopped, "grade": grade, "usd": s["usd"], "report": self.path("out/report.md"), "unchecked": unchecked, "ai_checked": ai, "basic_only": basic, "measured": len(measured), "advisory": advisory}


def _digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _fail_ids(grade):
    return sorted(r["check"] for r in (grade or {}).get("results", []) if not r.get("ok"))


TRIAGE_VERDICTS = ("model", "checker", "spec")

PROBE_HEAD = '''import glob, json, math, os, sys
sys.path.insert(0, os.getcwd())
import build123d as bd
PARTS = {os.path.basename(f)[:-5]: bd.import_brep(f) for f in sorted(glob.glob("out/*.brep"))}
try:
    META = json.load(open("out/meta.json"))
except (OSError, ValueError):
    META = {}


def posed(**params):
    import model as M
    made = {n: getattr(M, "task_" + n)().solids()[0] for n, _ in M.TASKS}
    parts, _ = M.assemble(dict(made, **params))
    return parts


'''


def _json_object(reply):
    """The first JSON object of a reply (a ```json block or bare) -> dict, {} when there is none."""
    text = reply or ""
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    cands = [m.group(1)] if m else []
    if "{" in text:
        cands.append(text[text.find("{"):text.rfind("}") + 1])
    for cand in cands:
        try:
            obj = json.loads(cand)
            if isinstance(obj, dict):
                return obj
        except ValueError:
            continue
    return {}


def _verdicts(obj, failing):
    """{check: {"verdict", "why"}} for every failing check; a check the reply leaves out or marks oddly counts as the model's fault."""
    got = {}
    for it in (obj or {}).get("items") or []:
        if isinstance(it, dict) and it.get("check") in failing:
            v = str(it.get("verdict") or "").strip().lower()
            got[it["check"]] = {"verdict": v if v in TRIAGE_VERDICTS else "model", "why": str(it.get("why") or "")[:600]}
    return {c: got.get(c, {"verdict": "model", "why": "not reviewed"}) for c in failing}


def _failures(grade):
    return "\n".join("- %s: %s" % (r["check"], r["detail"]) for r in grade.get("results", []) if not r["ok"])[:7000]


def _tar_of(folder, files):
    """An in-memory tar of host files, placed under `folder`/ in the sandbox."""
    import io
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        for path in files:
            t.add(path, arcname="%s/%s" % (folder, os.path.basename(path)))
    return buf.getvalue()


def _sweep(box_cls, helpers, model_src, motion, sweep_dir, log=print, key=""):
    """Build the model at every step of its motion into `sweep_dir` (mech/video.py SWEEP_SCRIPT). The parts are built once, then the
    steps are shared out over several sandboxes that run at the same time; every call has its own time limit, the whole has none.
    What is done is kept at once in `sweep_dir`.partial (for the same `key`): a stopped run is taken up where it was, nothing is redone."""
    import concurrent.futures, threading
    args = [motion["param"], str(motion["from"]), str(motion["to"]), str(motion["steps"])]
    parts = video.chunks(motion["steps"])
    n_boxes = max(1, min(video.SWEEP_BOXES, len(parts), (os.cpu_count() or 2) // 4))
    keep = sweep_dir + ".partial"
    try:
        with open(os.path.join(keep, "KEY"), encoding="utf-8") as f:
            same = f.read().strip() == key
    except OSError:
        same = False
    if not same:
        shutil.rmtree(keep, ignore_errors=True)
    os.makedirs(os.path.join(keep, "made"), exist_ok=True); os.makedirs(os.path.join(keep, "sweep"), exist_ok=True)
    with open(os.path.join(keep, "KEY"), "w", encoding="utf-8") as f:
        f.write(key)
    lock, boxes = threading.Lock(), []

    def kept(sub):
        d = os.path.join(keep, sub)
        return sorted(os.path.join(d, n) for n in os.listdir(d))

    def done(a, z):
        return all(os.path.isfile(os.path.join(keep, "sweep", "sig_%03d.json" % k)) for k in range(a, z))

    def call(box, argv, limit, what):
        log(what)
        with activity.track(what, "tool", limit):
            rc, out = box.run(["python", "sweep.py"] + argv, limit)
        if rc:
            raise RuntimeError("cannot build the model along %s (%s):\n%s" % (motion["param"], what, out[-1200:]))

    def save(box, sub):
        with lock:
            box.save_folder(sub, os.path.join(keep, sub))

    def new_box(tag):
        b = box_cls(tag)
        boxes.append(b)
        for name, text in helpers:
            b.put(name, text)
        b.put("model.py", model_src); b.put("sweep.py", video.SWEEP_SCRIPT)
        for sub in ("made", "sweep"):                                 # what earlier runs and the first box made
            files = kept(sub)
            if files:
                b.push_tar(_tar_of(sub, files))
        return b

    try:
        first = new_box("sweep")
        if kept("made"):
            log("the parts are kept from the stopped run")
        else:
            call(first, ["parts"], video.PARTS_TIMEOUT, "Dựng các chi tiết cho video")
            save(first, "made")
        k0, k1 = parts[0]                                            # step 0 first: the others are compared with it
        if not done(k0, k1):
            call(first, ["poses"] + args + [str(k0), str(k1)], video.CHUNK_TIMEOUT, "Dựng tư thế %d–%d/%d cho video" % (k0 + 1, k1, motion["steps"]))
            save(first, "sweep")
        rest = [(a, z) for a, z in parts[1:] if not done(a, z)]
        if len(rest) < len(parts) - 1:
            log("%d of %d groups of steps are kept from the stopped run" % (len(parts) - 1 - len(rest), len(parts) - 1))
        if rest:
            workers = [first] + [new_box("sweep%d" % i) for i in range(1, min(n_boxes, len(rest)))]
            queues = [rest[i::len(workers)] for i in range(len(workers))]

            def work(b, todo):
                for a, z in todo:
                    call(b, ["poses"] + args + [str(a), str(z)], video.CHUNK_TIMEOUT, "Dựng tư thế %d–%d/%d cho video" % (a + 1, z, motion["steps"]))
                    save(b, "sweep")                                  # kept at once: a stop loses at most the group being built
            with concurrent.futures.ThreadPoolExecutor(len(workers)) as pool:
                for f in [pool.submit(work, b, q) for b, q in zip(workers, queues) if q]:
                    f.result()
            first.push_tar(_tar_of("sweep", kept("sweep")))
        call(first, ["finish"] + args, video.CHUNK_TIMEOUT, "Gom lưới chuyển động cho video")
        shutil.rmtree(sweep_dir, ignore_errors=True)
        first.save_folder("sweep", sweep_dir)
        shutil.rmtree(keep, ignore_errors=True)
    finally:
        for b in boxes:
            b.close()


def calc_coverage(calc, auto_ids):
    """-> (calc checks that fail, calc checks no CAD measurement confirms). A calc check is confirmed by a check_auto id "CALC-<its id>"."""
    rows = [r for r in (calc or {}).get("results") or [] if isinstance(r, dict) and r.get("id")]
    have = {str(i).strip().lower() for i in auto_ids or ()}
    return ([r for r in rows if not r.get("ok")],
            [r for r in rows if "calc-%s" % str(r["id"]).strip().lower() not in have])


def write_calc(project_dir, code, g, note=""):
    """calc.py, its result (work/calc.json) and calc_report.md, written together. -> the report text."""
    lines = ["# Engineering Verification Report", ""] + ([note, ""] if note else []) + [
             "Result: **%d/%d checks passed**" % (g.get("passed", 0), g.get("total", 0)), ""]
    p_items = g.get("params") or {}
    if p_items:
        lines += ["## Verified Design Parameters", ""] + ["- `%s`: `%r`" % (k, v) for k, v in p_items.items()] + [""]
    lines += ["## Checks", ""] + [
        "- **[%s] %s**: %s%s" % ("PASS" if r.get("ok") else "FAIL", r.get("id"), r.get("text"), (" — " + str(r.get("detail"))) if r.get("detail") else "")
        for r in (g.get("results") or [])]
    calc_md = "\n".join(lines) + "\n"
    for rel, text in (("calc.py", code.rstrip() + "\n"), ("work/calc.json", json.dumps(g, indent=1, ensure_ascii=False)), ("calc_report.md", calc_md)):
        full = os.path.join(project_dir, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full + ".tmp", "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(full + ".tmp", full)
    return calc_md


def _frame_cache(out_dir, inputs, frames):
    """out/frames.partial: the finished frames of a render, kept at once so that a stopped render is taken up where it was. Its KEY is the
    content of everything the frames depend on; a different key empties it. -> the folder."""
    h = hashlib.sha1(str(frames).encode())
    for path in inputs:
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
    key, cache = h.hexdigest(), os.path.join(out_dir, "frames.partial")
    try:
        with open(os.path.join(cache, "KEY"), encoding="utf-8") as f:
            same = f.read().strip() == key
    except OSError:
        same = False
    if not same:
        shutil.rmtree(cache, ignore_errors=True)
    os.makedirs(cache, exist_ok=True)
    with open(os.path.join(cache, "KEY"), "w", encoding="utf-8") as f:
        f.write(key)
    return cache


def _run_watching_frames(argv, frames_dir, idle, log=print, env=None):
    """Run a renderer with no limit on the total time; stop it only when no new file appears in `frames_dir` for `idle` seconds
    (the scene set-up before the first frame counts too). -> (returncode, its output)."""
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as said:
        proc = subprocess.Popen(argv, stdout=said, stderr=subprocess.STDOUT, env=env, **NOWIN)
        seen, last = -1, time.monotonic()
        while proc.poll() is None:
            time.sleep(_tn.get("mech.engine.frames_poll_s"))
            n = len(os.listdir(frames_dir)) if os.path.isdir(frames_dir) else 0
            if n != seen:
                seen, last = n, time.monotonic()
                log("%d frames" % n)
            elif time.monotonic() - last > idle:
                proc.kill(); proc.wait()
                said.seek(0)
                return 124, said.read() + "\nstopped: no new frame for %d s (%d frames made)" % (idle, n)
        said.seek(0)
        return proc.returncode, said.read()


def animate(project_dir, blender_exe, ffmpeg_exe, box_cls, frames=144, log=print, style=None):
    """Build articulated Blender scene (.blend + animated .glb) and render HD MP4 animation from out/stl.tar + out/meta.json.
    `style` (mech/video.py; the project's saved one when None): what moves, what is see-through, hidden, recoloured or cut, the camera.
    A model that moves with an assembly parameter (e.g. P.get("CRANK_DEG", 0)) is rebuilt at every step of it in the sandbox."""
    from . import video
    style = style or video.load(project_dir)
    out_dir = os.path.join(os.path.abspath(project_dir), "out")
    stl_tar = os.path.join(out_dir, "stl.tar")
    if not os.path.isfile(stl_tar):
        raise RuntimeError("missing %s: run `cadfabric mech run` first" % stl_tar)
    if not blender_exe or not os.path.isfile(blender_exe):
        raise RuntimeError("Blender not found: install Blender 4.x or configure 'blender' in cadfabric settings")
    if not ffmpeg_exe:
        raise RuntimeError("ffmpeg not found: install ffmpeg to encode animation.mp4")

    meta_path = os.path.join(out_dir, "meta.json")
    if not os.path.isfile(meta_path):
        model_path = os.path.join(out_dir, "model.py")
        if not os.path.isfile(model_path):
            raise RuntimeError("missing out/meta.json and out/model.py")
        log("extracting meta.json from out/model.py...")
        box = box_cls("meta")
        try:
            for mod in (cadlib, cad_diag):
                with open(mod.__file__, encoding="utf-8") as f:
                    box.put(os.path.basename(mod.__file__), f.read())
            with open(model_path, encoding="utf-8") as f:
                box.put("model.py", f.read())
            box.put("dump_meta.py", "import json, os, runpy\nns = runpy.run_path('model.py', run_name='candidate')\n"
                                    "ns['build']()\nos.makedirs('meta_out', exist_ok=True)\n"
                                    "with open('meta_out/meta.json', 'w') as f:\n"
                                    "    json.dump(ns.get('META') or {}, f, default=lambda v: list(v))\n")
            rc, out = box.run(["python", "dump_meta.py"], 600)
            if rc:
                raise RuntimeError("cannot extract meta.json from out/model.py:\n" + out[-1200:])
            box.save_folder("meta_out", out_dir)
        finally:
            box.close()

    try:
        with open(os.path.join(out_dir, "model.py"), encoding="utf-8") as f:
            model_src = f.read()
    except OSError:
        model_src = ""
    try:
        with open(meta_path, encoding="utf-8") as f:
            timeline = (json.load(f) or {}).get("TIMELINE") or {}
    except (OSError, ValueError):
        timeline = {}
    scripted = bool(timeline.get("tracks"))
    morph = timeline.get("morph") if scripted else None
    # a scripted TIMELINE moves the parts itself; only the parts it names in "morph" (they change shape) are rebuilt along its parameter
    motion = video.morph_motion(morph) if scripted else video.resolve_motion(style, model_src)
    swap = None
    if motion and model_src:
        sweep_dir = os.path.join(out_dir, "sweep")
        helpers = []
        for mod in (cadlib, cad_diag):
            with open(mod.__file__, encoding="utf-8") as f:
                helpers.append((os.path.basename(mod.__file__), f.read()))
        key = video.sweep_key(model_src, motion, video.SWEEP_SCRIPT, *[t for _, t in helpers])
        try:
            with open(os.path.join(sweep_dir, "index.json"), encoding="utf-8") as f:
                kept = json.load(f).get("key") == key
        except (OSError, ValueError):
            kept = False
        if kept:
            log("the model at %d steps of %s is kept from the last video" % (motion["steps"], motion["param"]))
        else:
            _sweep(box_cls, helpers, model_src, motion, sweep_dir, log, key=key)
            with open(os.path.join(sweep_dir, "index.json"), encoding="utf-8") as f:
                index = json.load(f)
            index["key"] = key
            with open(os.path.join(sweep_dir, "index.json"), "w", encoding="utf-8") as f:
                json.dump(index, f)
        with open(os.path.join(sweep_dir, "index.json"), encoding="utf-8") as f:
            index = json.load(f)
        swap = {"steps": index["steps"], "cycles": int(style.get("cycles") or 1), "mats": index.get("mats") or {},
                "files": {n: [os.path.join(sweep_dir, x) for x in fs] for n, fs in index["files"].items()}}
        if scripted:                                     # only the shape-changing parts; the frame's value picks the step
            mine = lambda n: any(fnmatch.fnmatchcase(n, g) for g in morph["parts"])
            swap["files"] = {n: f for n, f in swap["files"].items() if mine(n)}
            swap["mats"] = {n: m for n, m in swap["mats"].items() if mine(n)}
            swap.update(keys=morph["keys"], **{"from": motion["from"], "to": motion["to"]})
        if style.get("xray") == "auto":
            style = dict(style, xray=video.auto_xray(index.get("boxes"), index.get("moving")))
    if style.get("xray") == "auto":
        style = dict(style, xray=[])
    frames = video.frames(style, motion) if ((motion and not scripted) or style.get("seconds")) else frames
    with open(meta_path, encoding="utf-8") as f:
        meta_all = json.load(f) or {}
    meta_all["VIDEO"] = style
    if swap:
        meta_all["SWAP"] = swap
    styled_meta = os.path.join(out_dir, "video_meta.json")
    with open(styled_meta, "w", encoding="utf-8") as f:
        json.dump(meta_all, f)

    blend_path = os.path.join(out_dir, "scene.blend")
    glb_path = os.path.join(out_dir, "scene.glb")
    mp4_path = os.path.join(out_dir, "animation.mp4")
    mp4_tmp = mp4_path + ".tmp.mp4"
    script = os.path.join(HERE, "blender_anim.py")

    cache = _frame_cache(out_dir, [styled_meta, script, stl_tar] + ([os.path.join(out_dir, "sweep", "index.json")] if swap else []), frames)
    with tempfile.TemporaryDirectory(prefix="cf-mech-anim-") as frames_dir:
        kept = len([n for n in os.listdir(cache) if n.startswith("done_")])
        log("rendering %d frames in Blender...%s" % (frames, (" (%d kept from the stopped run)" % kept) if kept else ""))
        with activity.track("Blender dựng %d khung hình" % frames, "tool", video.BLENDER_IDLE):
            rc, said = _run_watching_frames([blender_exe, "-b", "--factory-startup", "--python", script, "--",
                                             stl_tar, styled_meta, blend_path, glb_path, frames_dir, str(frames)], frames_dir, video.BLENDER_IDLE, log,
                                            env=dict(os.environ, CADFABRIC_FRAME_CACHE=cache))
        if rc != 0 or not os.path.isfile(os.path.join(frames_dir, "frame_0000.png")):
            raise RuntimeError("Blender animation failed (exit %d): %s" % (rc, said[-1000:].strip()))
        log("encoding %s..." % mp4_path)
        r2 = subprocess.run([ffmpeg_exe, "-y", "-loglevel", "error", "-framerate", "24",
                             "-i", os.path.join(frames_dir, "frame_%04d.png"),
                             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "19", "-movflags", "+faststart", mp4_tmp],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=_tn.get("mech.engine.animate_encode_base_s") + _tn.get("mech.engine.animate_encode_per_frame_s") * frames, **NOWIN)
        if r2.returncode != 0 or not os.path.isfile(mp4_tmp):
            raise RuntimeError("ffmpeg encoding failed: " + (r2.stderr or "")[-400:])
        os.replace(mp4_tmp, mp4_path)
    shutil.rmtree(cache, ignore_errors=True)
    return {"blend": blend_path, "glb": glb_path, "mp4": mp4_path, "meta": meta_path, "frames": frames}


def check_project(project_dir, box_cls, log=print, mutation=False, **options):
    """Re-run all deterministic checks (`requirements.json`, `check_auto.py`, `check_generic.py`) without calling any LLM;
    `mutation`: also measure how strong the requirement list is (mutate.py) when every check passes."""
    project_dir = os.path.abspath(project_dir)
    if os.path.isfile(os.path.join(project_dir, "part.py")) and not os.path.isfile(os.path.join(project_dir, "plan.py")):
        from . import quick
        return quick.run_quick_part(project_dir, box_cls, log=log)

    p = Project(project_dir, worker=lambda *_: ("", {}), strong=lambda *_, **__: ("", {}), box=box_cls, log=log, **options)
    plan = p.read("plan.py", "")
    model_py = p.read("out/model.py", "")
    if plan and os.path.isdir(p.path("work/tasks")):
        tasks = _extract_tasks_ast(plan)
        codes = "\n\n".join(p.read("work/tasks/%s.py" % n, "") for n, _ in tasks if os.path.isfile(p.path("work/tasks/%s.py" % n)))
        fixes = p.read("work/fixes.py", "")
        module = p.module(plan, codes + "\n\n" + fixes)
    elif model_py:
        module = model_py
    else:
        raise RuntimeError("missing plan.py or out/model.py in " + project_dir)

    work = p.box("chk")
    judge = p.box("chkj")
    try:
        check = p.read("check.py", "")
        if not check:
            with open(os.path.join(HERE, "check_generic.py"), encoding="utf-8") as f:
                check = f.read()
        judge.put("check.py", check)
        judge.put("hw.py", p.read("hw.py", ""))
        for mod in (checklib, reqcheck, assembly_audit):
            with open(mod.__file__, encoding="utf-8") as f:
                judge.put(os.path.basename(mod.__file__), f.read())
        reqs = p.read("requirements.json", "")
        if reqs:
            with open(reqcheck.__file__, encoding="utf-8") as f:
                judge.put("check_requirements.py", f.read())
            judge.put("requirements.json", reqs)
        g = p.grade(work, judge, module)
        found = p.mutation(judge) if mutation and g.get("total") and g["passed"] == g["total"] else None
        if mutation and found is None:
            log("mutation analysis skipped: it needs requirements.json and a build that passes every check")
        adv = p.advisory(work, module)
        return p.report(None, g, adv, mutation=found)
    finally:
        work.close()
        judge.close()


def export_deliverables(project_dir, formats, box_cls, log=print):
    """Export requested manufacturing & CAD outputs (`bom`, `svg`, `dxf`, `3mf`) from the built model."""
    project_dir = os.path.abspath(project_dir)
    out_dir = os.path.join(project_dir, "out")
    os.makedirs(out_dir, exist_ok=True)
    fmts = [f.strip().lower() for f in (formats if isinstance(formats, (list, tuple)) else str(formats).split(",")) if f.strip()]
    produced = {}

    meta_path = os.path.join(out_dir, "meta.json")
    meta = {}
    if os.path.isfile(meta_path):
        try:
            with open(meta_path, encoding="utf-8") as f:
                meta = json.load(f) or {}
        except (OSError, ValueError):
            meta = {}

    if "3mf" in fmts:
        stl_tar = os.path.join(out_dir, "stl.tar")
        out_3mf = os.path.join(out_dir, "assembly.3mf")
        exporters.export_3mf_from_stl_tar(stl_tar, out_3mf, meta=meta)
        produced["3mf"] = out_3mf
        log("3MF: " + out_3mf)

    need_occt = [x for x in ("bom", "svg", "dxf") if x in fmts]
    if need_occt:
        model_path = os.path.join(out_dir, "model.py")
        if not os.path.isfile(model_path):
            raise RuntimeError("missing out/model.py in %s: run `cadfabric mech run` or `quick` first" % project_dir)
        box = box_cls("exp")
        try:
            for mod in (cadlib, cad_diag, exporters):
                with open(mod.__file__, encoding="utf-8") as f:
                    box.put(os.path.basename(mod.__file__), f.read())
            with open(model_path, encoding="utf-8") as f:
                box.put("model.py", f.read())
            hw_path = os.path.join(project_dir, "hw.py")
            if os.path.isfile(hw_path):
                with open(hw_path, encoding="utf-8") as f:
                    box.put("hw.py", f.read())
            title = os.path.basename(project_dir.rstrip("/\\")) or "CadFabric"
            box.put(
                "run_export.py",
                "import os, runpy, exporters\n"
                "ns = runpy.run_path('model.py', run_name='candidate')\n"
                "a = ns['build']()\n"
                "meta = ns.get('META') or {}\n"
                "os.makedirs('exp_out', exist_ok=True)\n"
                "bom = exporters.compute_bom(a, meta)\n"
                f"fmts = {need_occt!r}\n"
                "if 'bom' in fmts:\n"
                "    exporters.export_bom_files(bom, 'exp_out/bom.json', 'exp_out/bom.csv')\n"
                "if 'svg' in fmts or 'dxf' in fmts:\n"
                "    exporters.export_drawing_svg_dxf(\n"
                "        a,\n"
                "        svg_path='exp_out/drawing.svg' if 'svg' in fmts else None,\n"
                "        dxf_path='exp_out/drawing.dxf' if 'dxf' in fmts else None,\n"
                f"        title={title!r},\n"
                "        bom=bom,\n"
                "    )\n"
                "print('EXPORT_OK')\n",
            )
            rc, out = box.run(["python", "run_export.py"], 900)
            if rc != 0 or "EXPORT_OK" not in out:
                raise RuntimeError("CAD export failed:\n" + out[-1200:])
            saved = box.save_folder("exp_out", out_dir)
            for fn in saved:
                ext = os.path.splitext(fn)[1].lstrip(".")
                produced[ext] = os.path.join(out_dir, fn)
                log("%s: %s" % (ext.upper(), produced[ext]))
        finally:
            box.close()
    return produced


def render_studio(project_dir, blender_exe, views=("hero", "wireframe"), res="1920x1080", samples=96, log=print):
    """Render Cycles GPU + AgX studio stills (`Render_<view>.png`) + `out/studio.blend` from `out/stl.tar`."""
    project_dir = os.path.abspath(project_dir)
    out_dir = os.path.join(project_dir, "out")
    stl_tar = os.path.join(out_dir, "stl.tar")
    if not os.path.isfile(stl_tar):
        raise RuntimeError("missing %s: build the model first" % stl_tar)
    if not blender_exe or not os.path.isfile(blender_exe):
        raise RuntimeError("Blender not found: install Blender 4.x or set BLENDER / config.blender")
    meta_json = os.path.join(out_dir, "meta.json")
    renders_dir = os.path.join(out_dir, "renders")
    blend_out = os.path.join(out_dir, "studio.blend")
    script = os.path.join(HERE, "blender_studio.py")
    views_list = [v.strip().lower() for v in (views if isinstance(views, (list, tuple)) else str(views).split(",")) if v.strip()]
    if not views_list:
        views_list = ["hero", "wireframe"]

    log("Cycles AgX rendering (%s, %d samples): %s" % (res, int(samples), ", ".join(views_list)))
    with activity.track("Blender Cycles AgX render (%d views)" % len(views_list), "tool", 900):
        r = subprocess.run(
            [blender_exe, "-b", "--factory-startup", "--python", script, "--",
             stl_tar, meta_json if os.path.isfile(meta_json) else "", renders_dir, blend_out, str(res), str(int(samples)), ",".join(views_list)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=_tn.get("mech.engine.render_studio.timeout_s"), **NOWIN,
        )
    if r.returncode != 0 or "STUDIO_RENDER_OK" not in (r.stdout or ""):
        raise RuntimeError("Cycles studio render failed (exit %d): %s" % (r.returncode, ((r.stderr or r.stdout or "")[-1000:]).strip()))
    files = [os.path.join(renders_dir, f"Render_{v}.png") for v in views_list if os.path.isfile(os.path.join(renders_dir, f"Render_{v}.png"))]
    return {"blend": blend_out, "renders": files}


def audit_project(project_dir, box_cls, strict=True, log=print):
    """Run the 6-gate OpenCASCADE B-Rep assembly audit on `<project_dir>` -> `{passed, total, results, audit_json}`."""
    project_dir = os.path.abspath(project_dir)
    p = Project(project_dir, worker=lambda *_: ("", {}), strong=lambda *_, **__: ("", {}), box=box_cls, log=log)
    plan = p.read("plan.py", "")
    model_py = p.read("out/model.py", "")
    if plan and os.path.isdir(p.path("work/tasks")):
        tasks = _extract_tasks_ast(plan)
        codes = "\n\n".join(p.read("work/tasks/%s.py" % n, "") for n, _ in tasks if os.path.isfile(p.path("work/tasks/%s.py" % n)))
        fixes = p.read("work/fixes.py", "")
        module = p.module(plan, codes + "\n\n" + fixes) + "\n\n" + prompts.ASSEMBLY
    elif model_py:
        module = model_py
    else:
        raise RuntimeError("missing plan.py or out/model.py in " + project_dir)

    work = p.box("audit")
    try:
        p._put_runtime(work)
        work.put("model.py", module)
        for src_name in ("export_parts.py", "assembly_audit.py"):
            with open(os.path.join(HERE, src_name), encoding="utf-8") as f:
                work.put(src_name, f.read())
        work.run(["rm", "-rf", "out"], 60)
        rc, out = work.run(["python", "export_parts.py", "model.py", "out"], 1800)
        if rc:
            raise RuntimeError("assembly build failed during audit:\n" + out[-2000:])
        cmd = ["python", "assembly_audit.py", "out"] + (["--strict"] if strict else [])
        _, aout = work.run(cmd, 1800)
        line = next((x for x in reversed(aout.splitlines()) if x.startswith("GRADE ")), None)
        if not line:
            raise RuntimeError("assembly_audit failed:\n" + aout[-1500:])
        summary = json.loads(line[6:])
        out_dir = p.path("out")
        os.makedirs(out_dir, exist_ok=True)
        audit_path = os.path.join(out_dir, "audit.json")
        with open(audit_path, "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)
        summary["audit_json"] = audit_path
        return summary
    finally:
        work.close()


def inspect_joints(project_dir, blender_exe, res="1280x960", samples=64, log=print):
    """Render Cycles AgX close-up & X-ray cutaway views of joints/mates (`out/renders/Joint_*.png`)."""
    project_dir = os.path.abspath(project_dir)
    out_dir = os.path.join(project_dir, "out")
    stl_tar = os.path.join(out_dir, "stl.tar")
    if not os.path.isfile(stl_tar):
        raise RuntimeError("missing %s: build the model first" % stl_tar)
    if not blender_exe or not os.path.isfile(blender_exe):
        raise RuntimeError("Blender not found: install Blender 4.x or set BLENDER / config.blender")
    meta_json = os.path.join(out_dir, "meta.json")
    renders_dir = os.path.join(out_dir, "renders")
    script = os.path.join(HERE, "blender_inspect_joints.py")
    log("Cycles AgX joint inspection (%s, %d samples)..." % (res, int(samples)))
    with activity.track("Blender Cycles Joint Inspection", "tool", 900):
        r = subprocess.run(
            [blender_exe, "-b", "--factory-startup", "--python", script, "--",
             stl_tar, meta_json if os.path.isfile(meta_json) else "", renders_dir, str(res), str(int(samples))],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=_tn.get("mech.engine.inspect_joints.timeout_s"), **NOWIN,
        )
    out = r.stdout or ""
    if r.returncode != 0 or "INSPECT_JOINTS_OK" not in out:
        raise RuntimeError("Joint inspection render failed (exit %d): %s" % (r.returncode, ((r.stderr or out or "")[-1000:]).strip()))
    line = [x for x in out.splitlines() if x.startswith("INSPECT_JOINTS_OK ")][-1]
    files = json.loads(line.split(" ", 1)[1])
    return {"renders": files}
