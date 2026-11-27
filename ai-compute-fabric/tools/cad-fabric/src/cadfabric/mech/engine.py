"""The pipeline:  plan (advisor) -> approve (user) -> per task: local model -> check -> advice -> local model -> advisor writes it -> assembly -> check -> advisor fixes.

Project folder:  spec.md, [hw.py], [check.py]  |  plan.py, plan.md  |  work/ (state, accepted task code, every model reply)  |  out/ (STEP, parts, report)."""
import ast, hashlib, inspect, json, os, re, subprocess, tempfile, time, tarfile
from . import checklib, prompts, reqcheck
from .. import activity
from ..cq_backend import NOWIN

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULTS = {"worker_tries": 3, "worker_tries_after_advice": 2, "strong_tries": 2, "fix_rounds": 10, "budget_usd": 10.0, "requirements": False, "auto_check": False}


# wording of Python errors that mean the checker itself is wrong ("'NoneType' object ..." excluded: that is an expected lack of data)
CODE_ERROR = re.compile(r"(?<!'NoneType' object )has no attribute|is not defined|unexpected keyword argument|required positional argument|positional arguments? but|is not callable|cannot import name|No module named|cannot access local variable")


STEP_LABELS = {"spec": "viết đặc tả spec.md", "spec-requirements": "lập danh sách kiểm", "spec-autocheck": "viết bộ kiểm riêng",
               "plan-design": "kế hoạch bước 1/2 (thiết kế)", "plan-assembly": "kế hoạch bước 2/2 (lắp ghép)", "fix": "đề xuất sửa lắp ghép"}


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


class Budget(RuntimeError):
    pass


class Project:
    def __init__(self, folder, worker, strong, box, log=print, on_event=None, should_stop=None, skills=None, **options):
        """worker/strong: f(system, user) -> (text, usage). box: f(tag) -> sandbox with put/run/pull_tar/push_tar/save_folder/close."""
        self.dir = os.path.abspath(folder); self.work = os.path.join(self.dir, "work"); self.out = os.path.join(self.dir, "out")
        os.makedirs(os.path.join(self.work, "tasks"), exist_ok=True)
        self.worker, self.strong, self.box, self.log = worker, strong, box, log
        self.on_event, self.should_stop, self.skills = on_event, should_stop, (skills or {})
        self.opt = dict(DEFAULTS, **{k: v for k, v in options.items() if v is not None})
        try:
            self.state = json.loads(self.read("work/state.json"))
        except (OSError, ValueError):
            self.state = {"calls": [], "tasks": {}, "usd": 0.0, "assembly": []}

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

    def ask(self, who, stage, system, user):
        self._check_stop()
        if who == "strong" and self.state["usd"] >= self.opt["budget_usd"]:
            raise Budget("advisor budget of %.2f USD is used up (%.2f spent); raise --budget-usd to continue" % (self.opt["budget_usd"], self.state["usd"]))
        self._ev("phase", what=("mech-plan" if stage.startswith(("spec", "plan")) else ("mech-worker" if who == "worker" else "mech-strong")), stage=stage)
        sel = self.skills.get("select") if isinstance(self.skills, dict) else None
        if callable(sel):
            extra = sel(who, stage, user) or ""
        else:
            extra = (self.skills.get("worker") if who == "worker" else self.skills.get("director")) or ""
        user_full = (user + "\n\n" + extra) if extra else user
        t = time.time()
        fn = self.worker if who == "worker" else self.strong
        try:
            if who == "strong":
                sig = inspect.signature(fn)
                pos = [p for p in sig.parameters.values() if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)]
                has_var = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in sig.parameters.values())
                if has_var or len(pos) >= 3 or "stage" in sig.parameters:
                    reply, usage = fn(system, user_full, stage)
                else:
                    reply, usage = fn(system, user_full)
            else:
                reply, usage = fn(system, user_full)
        except RuntimeError as e:                                            # a failed advisor call may still have cost money: count what is reported
            usd = float(getattr(e, "usd", 0) or 0)
            self.state["calls"].append({"n": len(self.state["calls"]) + 1, "who": who, "stage": stage, "s": round(time.time() - t, 1), "usd": usd, "error": str(e)[:300]})
            self.state["usd"] = round(self.state["usd"] + usd, 4); self.save()
            raise
        n = len(self.state["calls"]) + 1; usd = float(usage.get("usd") or 0)
        self.state["calls"].append({"n": n, "who": who, "stage": stage, "s": round(time.time() - t, 1), "usd": usd,
                                    "input": usage.get("input"), "cache_read": usage.get("cache_read", 0),
                                    "cache_write": usage.get("cache_write", 0), "output": usage.get("output")})
        self.state["usd"] = round(self.state["usd"] + usd, 4); self.save()
        self.write("work/replies/%03d-%s-%s.md" % (n, who, stage), reply)
        self.log("  [%03d] %s %s: %.0f s%s (total %.2f USD)" % (n, who, stage, time.time() - t, ", %.3f USD" % usd if usd else "", self.state["usd"]))
        if stage.startswith(("spec", "plan", "advice-")) or stage == "fix":      # a milestone the user waits for (task code is reported when the task passes)
            label = STEP_LABELS.get(stage) or "gợi ý cho chi tiết %s" % stage[len("advice-"):]
            self._ev("mark", text="Xong: " + label, sec=round(time.time() - t, 1), ok=True)
        return reply

    # ---------- sources
    def prelude(self):
        hw = self.read("hw.py", "")
        return "import build123d as bd\n" + hw + "\n"

    def module(self, plan, extra=""):
        return self.prelude() + plan + "\n\n" + extra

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

    def tasks_of(self, box, plan, design_only=False):
        box.put("module.py", self.module(plan)); box.put("list_tasks.py", prompts.LIST_TASKS)
        rc, out = box.run(["python", "list_tasks.py"] + (["design"] if design_only else []), 300)
        line = next((x for x in out.splitlines() if x.startswith("TASKS ")), None)
        if rc or not line:
            return None, out[-2000:]
        return json.loads(line[6:]), ""

    # ---------- 0. plan
    def plan(self, request=None, tries=3):
        """Two advisor steps, so that no single answer gets too long: the design (kept on disk and reused on a retry), then the assembly."""
        box = self.box("plan")
        try:
            if not os.path.isfile(self.path("spec.md")):
                if not request:
                    raise RuntimeError("the project has no spec.md: give a request")
                self.write("spec.md", clean_spec_markdown(self.ask("strong", "spec", prompts.SPEC_SYSTEM, request)) + "\n")
            have, made = self.read("requirements.json", ""), self.state.get("list")
            untouched = bool(have and made and made["file"] == _digest(have))     # nobody edited the generated list: safe to make it again
            if self.opt["requirements"] and not self.read("check.py", "") and (not have or (untouched and self._list_outdated())):
                self.make_requirements()                                    # from the specification alone: the designer cannot shape its own test
            have_a, made_a = self.read("check_auto.py", ""), self.state.get("auto_check")
            untouched_a = bool(have_a and made_a and made_a.get("file") == _digest(have_a))
            if self.opt.get("auto_check") and not self.read("check.py", "") and (not have_a or (untouched_a and self._auto_outdated())) and self._needs_auto_checks():
                self.make_auto_checks(box=box)
            spec, hw = self.read("spec.md"), self.read("hw.py", "")
            auto_info = self.auto_checker_info()
            wanted = sorted(set(reqcheck.labels((self.requirements() or ([], []))[0])) | set(auto_info["parts"] if auto_info else []))
            user = spec + ("\n\nSOURCE OF MODULE `hw` (already in scope):\n```python\n%s\n```" % hw if hw else "")
            key = hashlib.sha256(user.encode()).hexdigest()
            design = self.read("work/design-%s.py" % key[:12], "") or None
            if design is None:
                design = self.draft(box, "design", prompts.DESIGN_SYSTEM, user, "", True, tries)[0]
                self.write("work/design-%s.py" % key[:12], design)
            names = ("\n\nPART LABELS an independent checker will look for (use exactly these as keys of `parts`; * stands for any text): " + ", ".join(wanted)) if wanted else ""
            meta_c = ""
            if auto_info and auto_info.get("meta"):
                meta_c = "\n\nREQUIRED `META` DICTIONARY KEYS from `assemble(P)`:\n" + "\n".join("- %s: %s" % (k, v) for k, v in auto_info["meta"].items())
            plan, tasks = self.draft(box, "assembly", prompts.ASSEMBLY_SYSTEM, user + names + meta_c + "\n\nYOUR MODULE FROM STEP 1:\n```python\n%s\n```" % design, design, False, tries)
            self.write("plan.py", plan)
            self.write("plan.md", "# Build plan (review, then approve)\n\nAdvisor cost so far: %.2f USD\n\n" % self.state["usd"] + "".join("## %d. %s\n%s\n\n" % (i + 1, t, s) for i, (t, s) in enumerate(tasks)) + self._checks_markdown())
            self.state.update(tasks={}, assembly=[], approved=None); self.save()
            for f in os.listdir(os.path.join(self.work, "tasks")):
                os.remove(os.path.join(self.work, "tasks", f))
            if os.path.isfile(self.path("work/fixes.py")):
                os.remove(self.path("work/fixes.py"))
            return tasks
        finally:
            box.close()

    def draft(self, box, stage, system, user, base, design_only, tries):
        """Ask for a module (or the part appended to `base`) until it loads -> (whole module, tasks). Cut-off answers keep complete definitions and continue."""
        added, error, cut, bad, cont, max_cont = "", "", False, 0, 0, 3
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
            new, is_cut = salvage_code(self.ask("strong", "plan-" + stage, system, ask))
            if not new:
                error = "answer was cut off before completing definitions — keep helpers compact" if is_cut else "no complete ```python block"
                cut = False; bad += 1
                continue
            added = latest((added + "\n\n" + new).strip())
            module = (base + "\n\n" + added).strip() + "\n"
            tasks, error = self.tasks_of(box, module, design_only)
            if tasks and not is_cut:
                return module, tasks
            if is_cut and cont < max_cont:
                cont += 1; cut = True
                error = error or "finish any remaining definitions that were cut off"
                continue
            if tasks:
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
    def build_task(self, box, plan, name, instruction):
        spec = self.read("spec.md")
        view = self.prelude() + without(plan, ("assemble",))
        code, output, advice = None, "", ""
        started = time.time()
        o = self.opt
        steps = ["worker"] * o["worker_tries"] + ["advise"] + ["worker"] * o["worker_tries_after_advice"] + ["strong"] * o["strong_tries"]
        tries = 0
        for step in steps:
            head = "SPECIFICATION:\n%s\n\nMODULE:\n```python\n%s\n```\n\nTASK `%s`:\n%s" % (spec, view, name, instruction)
            if code or output:
                head += "\n\nLAST ATTEMPT:\n```python\n%s\n```\nITS RESULT:\n%s" % (code or "(none)", output)
            if step == "advise":
                advice = self.ask("strong", "advice-" + name, prompts.ADVICE_SYSTEM, head)
                continue
            if advice:
                head += "\n\nADVICE FROM A SENIOR ENGINEER:\n" + advice
            tries += 1
            reply = self.ask(step, name, prompts.WORKER_SYSTEM if step == "worker" else prompts.WRITE_SYSTEM, head)
            new = code_block(reply)
            if not new or "def task_%s(" % name not in new:
                output = "no ```python block defining task_%s()" % name
                continue
            code = new
            box.put("module.py", self.module(plan, code)); box.put("run_task.py", prompts.RUN_TASK)
            rc, out = box.run(["python", "run_task.py", name], 600)
            output = out[-3000:]
            self.write("work/replies/%03d-%s-result.txt" % (len(self.state["calls"]), name), "exit %d\n%s" % (rc, out))
            self.log("    %s try %d by %s: %s" % (name, tries, step, "ok" if rc == 0 else (out.strip().splitlines() or ["?"])[-1][:160]))
            self._ev("cell", n=len(self.state["calls"]), ok=(rc == 0), code="# task_%s (try %d, %s)\n%s" % (name, tries, step, code),
                     output=out[-1500:] if rc == 0 else "", error="" if rc == 0 else (out.strip().splitlines() or ["?"])[-1][:300])
            if rc == 0:
                self.write("work/tasks/%s.py" % name, code)
                self.state["tasks"][name] = {"by": step, "tries": tries, "advised": bool(advice), "chars": len(code)}; self.save()
                self._ev("mark", text="Xong chi tiết %s (%s viết, %d lần thử)" % (name, "Qwen" if step == "worker" else "cố vấn", tries), sec=round(time.time() - started, 1), ok=True)
                return True
        self.state["tasks"][name] = {"by": None, "tries": tries, "advised": bool(advice)}; self.save()
        self._ev("mark", text="Chi tiết %s chưa đạt sau %d lần thử" % (name, tries), sec=round(time.time() - started, 1), ok=False)
        return False

    # ---------- 4. assembly
    def grade(self, work, judge, module):
        work.put("model.py", module + "\n\n" + prompts.ASSEMBLY)
        with open(os.path.join(HERE, "export_parts.py"), encoding="utf-8") as f:
            work.put("export_parts.py", f.read())
        work.run(["rm", "-rf", "out"], 60)
        rc, out = work.run(["python", "export_parts.py", "model.py", "out"], 1800)
        if rc:
            return {"error": "the assembly does not build:\n" + out[-2500:]}
        judge.run(["rm", "-rf", "out"], 60); judge.push_tar(work.pull_tar("out"))
        result = None
        scripts = ["check.py"] + (["check_requirements.py"] if self.read("requirements.json", "") else [])    # check_auto.py never counts: see advisory()
        for script in scripts:
            rc, out = judge.run(["python", script, "out"], 3600)
            line = next((x for x in reversed(out.splitlines()) if x.startswith("GRADE ")), None)
            if not line:
                return {"error": "the checker %s failed:\n%s" % (script, out[-2000:])}
            g = json.loads(line[6:])
            if result is None:
                result = g
            else:
                result.update(passed=result.get("passed", 0) + g["passed"], total=result.get("total", 0) + g["total"],
                              results=result.get("results", []) + g["results"])
        return result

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
            work.put("model.py", module + "\n\n" + prompts.ASSEMBLY)
            work.run(["rm", "-rf", "out"], 60)
            rc, out = work.run(["python", "export_parts.py", "model.py", "out"], 1800)
            if rc:
                raise RuntimeError("the delivered model does not build: " + out[-400:])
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
        return found

    def _assemble_and_deliver(self, work, plan, tasks, fresh=False):
        judge = self.box("judge")
        try:
            check = self.read("check.py", "")
            if not check:
                with open(os.path.join(HERE, "check_generic.py"), encoding="utf-8") as f:
                    check = f.read()
            judge.put("check.py", check); judge.put("hw.py", self.read("hw.py", ""))
            with open(checklib.__file__, encoding="utf-8") as f:
                judge.put("checklib.py", f.read())
            with open(reqcheck.__file__, encoding="utf-8") as f:
                judge.put("reqcheck.py", f.read())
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
                shown = best[2].get("error") or "%d of %d checks pass. Failing:\n%s" % (best[2]["passed"], best[2]["total"], _failures(best[2]))
                self._ev("gate", text=shown[:400])
                user = "SPECIFICATION:\n%s\n\nCURRENT MODULE:\n```python\n%s\n```\n\nCHECK RESULT:\n%s\n\n%s" % (self.read("spec.md"), latest(self.module(plan, codes + "\n\n" + fixes)), shown, last_error)
                try:
                    new = code_block(self.ask("strong", "fix", prompts.FIX_SYSTEM, user))
                except Budget as e:
                    self.log(str(e)); break
                if new:
                    fixes = fixes + "\n\n# --- fix %d ---\n" % (n + 1) + new
            final = self.module(plan, codes + "\n\n" + best[1])
            advice = self.advisory(work, final)                       # before finish(): it rewrites model.py in the work box
            self.finish(work, final)
            return self.report(None, best[2], advice)
        finally:
            if judge:
                judge.close()

    def run(self):
        if not os.path.isfile(self.path("plan.py")):
            raise RuntimeError("no plan yet: cadfabric mech plan")
        if self.state.get("approved") != self.fingerprint():
            raise RuntimeError("the plan (or spec / hw) is not approved in its current form: read plan.md, then cadfabric mech approve")
        plan = self.read("plan.py"); work = self.box("work")
        try:
            tasks, error = self.tasks_of(work, plan)
            if not tasks:
                raise RuntimeError(error)
            for name, instruction in tasks:
                if self.state["tasks"].get(name, {}).get("by") and os.path.isfile(self.path("work/tasks/%s.py" % name)):
                    continue
                self.log("task %s" % name)
                if not self.build_task(work, plan, name, instruction):
                    return self.report("task %s did not pass, not even written by the advisor" % name)
            return self._assemble_and_deliver(work, plan, tasks, fresh=False)
        except Budget as e:
            return self.report(str(e))
        finally:
            work.close()

    def edit_task(self, name, change_request):
        """Rebuild one existing task (`@name`) with the local worker and re-assemble/re-deliver."""
        if not os.path.isfile(self.path("plan.py")):
            raise RuntimeError("no plan yet: cadfabric mech plan")
        plan = self.read("plan.py"); work = self.box("work")
        try:
            tasks, error = self.tasks_of(work, plan)
            if not tasks:
                raise RuntimeError(error)
            match = next(((n, instr) for n, instr in tasks if n == name), None)
            if not match:
                pref = sorted([(n, instr) for n, instr in tasks if name.startswith(n + "_")], key=lambda x: len(x[0]), reverse=True)
                match = pref[0] if pref else None
            if not match:
                raise RuntimeError("Bộ phận '%s' không có task thiết kế riêng (hoặc là linh kiện tiêu chuẩn); các bộ phận sửa được: %s" % (name, ", ".join("@" + t[0] for t in tasks)))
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
                               "Modify ONLY task_%s() to satisfy the edit request while preserving all parameter signatures and mating interfaces from plan.py." % (target, prev_code, target))
            self.log("edit task %s" % target)
            if not self.build_task(work, plan, target, edit_instr):
                return self.report("edited task %s did not pass, not even written by the advisor" % target)
            return self._assemble_and_deliver(work, plan, tasks, fresh=True)
        except Budget as e:
            return self.report(str(e))
        finally:
            work.close()

    def finish(self, work, module):
        self.write("out/model.py", module + "\n\n" + prompts.ASSEMBLY)
        work.put("model.py", module + "\n\n" + prompts.ASSEMBLY); work.put("deliver.py", prompts.DELIVER)
        work.run(["rm", "-rf", "deliver"], 60)
        rc, out = work.run(["python", "deliver.py"], 1800)
        if rc:
            self.log("could not write the STEP/STL files: " + out[-500:]); return
        work.save_folder("deliver", self.out)

    def report(self, stopped=None, grade=None, advisory=None):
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
        lines = ["# Mechanical build report", "", "Status: %s" % status, "Advisor cost: %.2f USD (local model: 0 USD cloud)" % s["usd"], ""]
        if grade and grade.get("total"):
            lines += ["Checks: %d/%d%s" % (grade["passed"], grade["total"], "".join(", %s %s" % (k, grade[k]) for k in ("parts", "mass_g") if k in grade)), "", _failures(grade), ""]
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


def _failures(grade):
    return "\n".join("- %s: %s" % (r["check"], r["detail"]) for r in grade.get("results", []) if not r["ok"])[:7000]


def animate(project_dir, blender_exe, ffmpeg_exe, box_cls, frames=144, log=print):
    """Build articulated Blender scene (.blend + animated .glb) and render HD MP4 animation from out/stl.tar + out/meta.json."""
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

    blend_path = os.path.join(out_dir, "scene.blend")
    glb_path = os.path.join(out_dir, "scene.glb")
    mp4_path = os.path.join(out_dir, "animation.mp4")
    mp4_tmp = mp4_path + ".tmp.mp4"
    script = os.path.join(HERE, "blender_anim.py")

    with tempfile.TemporaryDirectory(prefix="cf-mech-anim-") as frames_dir:
        log("rendering %d frames in Blender..." % frames)
        with activity.track("Blender dựng %d khung hình" % frames, "tool", 900):
            r = subprocess.run([blender_exe, "-b", "--factory-startup", "--python", script, "--",
                                stl_tar, meta_path, blend_path, glb_path, frames_dir, str(frames)],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900, **NOWIN)
        if r.returncode != 0 or not os.path.isfile(os.path.join(frames_dir, "frame_000.png")):
            raise RuntimeError("Blender animation failed (exit %d): %s" % (r.returncode, ((r.stderr or r.stdout or "")[-1000:]).strip()))
        log("encoding %s..." % mp4_path)
        r2 = subprocess.run([ffmpeg_exe, "-y", "-loglevel", "error", "-framerate", "24",
                             "-i", os.path.join(frames_dir, "frame_%03d.png"),
                             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "19", "-movflags", "+faststart", mp4_tmp],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300, **NOWIN)
        if r2.returncode != 0 or not os.path.isfile(mp4_tmp):
            raise RuntimeError("ffmpeg encoding failed: " + (r2.stderr or "")[-400:])
        os.replace(mp4_tmp, mp4_path)
    return {"blend": blend_path, "glb": glb_path, "mp4": mp4_path, "meta": meta_path, "frames": frames}
