"""The pipeline:  plan (advisor) -> approve (user) -> per task: local model -> check -> advice -> local model -> advisor writes it -> assembly -> check -> advisor fixes.

Project folder:  spec.md, [hw.py], [check.py]  |  plan.py, plan.md  |  work/ (state, accepted task code, every model reply)  |  out/ (STEP, parts, report)."""
import ast, hashlib, inspect, json, os, re, subprocess, tempfile, time
from . import prompts
from .. import activity

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULTS = {"worker_tries": 3, "worker_tries_after_advice": 2, "strong_tries": 2, "fix_rounds": 10, "budget_usd": 10.0}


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
        return reply

    # ---------- sources
    def prelude(self):
        hw = self.read("hw.py", "")
        return "import build123d as bd\n" + hw + "\n"

    def module(self, plan, extra=""):
        return self.prelude() + plan + "\n\n" + extra

    def fingerprint(self):
        return hashlib.sha256((self.read("spec.md") + "\0" + self.read("hw.py", "") + "\0" + self.read("plan.py")).encode()).hexdigest()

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
                self.write("spec.md", self.ask("strong", "spec", prompts.SPEC_SYSTEM, request).strip() + "\n")
            spec, hw = self.read("spec.md"), self.read("hw.py", "")
            user = spec + ("\n\nSOURCE OF MODULE `hw` (already in scope):\n```python\n%s\n```" % hw if hw else "")
            key = hashlib.sha256(user.encode()).hexdigest()
            design = self.read("work/design-%s.py" % key[:12], "") or None
            if design is None:
                design = self.draft(box, "design", prompts.DESIGN_SYSTEM, user, "", True, tries)[0]
                self.write("work/design-%s.py" % key[:12], design)
            plan, tasks = self.draft(box, "assembly", prompts.ASSEMBLY_SYSTEM, user + "\n\nYOUR MODULE FROM STEP 1:\n```python\n%s\n```" % design, design, False, tries)
            self.write("plan.py", plan)
            self.write("plan.md", "# Build plan (review, then approve)\n\nAdvisor cost so far: %.2f USD\n\n" % self.state["usd"] + "".join("## %d. %s\n%s\n\n" % (i + 1, t, s) for i, (t, s) in enumerate(tasks)))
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
        self.state["approved"] = self.fingerprint(); self.save()

    # ---------- 1-3. one task
    def build_task(self, box, plan, name, instruction):
        spec = self.read("spec.md")
        view = self.prelude() + without(plan, ("assemble",))
        code, output, advice = None, "", ""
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
                return True
        self.state["tasks"][name] = {"by": None, "tries": tries, "advised": bool(advice)}; self.save()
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
        rc, out = judge.run(["python", "check.py", "out"], 3600)
        line = next((x for x in reversed(out.splitlines()) if x.startswith("GRADE ")), None)
        return json.loads(line[6:]) if line else {"error": "the checker failed:\n" + out[-2000:]}

    def _assemble_and_deliver(self, work, plan, tasks, fresh=False):
        judge = self.box("judge")
        try:
            check = self.read("check.py", "")
            if not check:
                with open(os.path.join(HERE, "check_generic.py"), encoding="utf-8") as f:
                    check = f.read()
            judge.put("check.py", check); judge.put("hw.py", self.read("hw.py", ""))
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
            for n in range(len(self.state["assembly"]), self.opt["fix_rounds"] + 1):
                self._check_stop()
                self._ev("phase", what="mech-assembly", round=n)
                g = self.grade(work, judge, self.module(plan, codes + "\n\n" + fixes))
                score = g.get("passed", -1)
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
            self.finish(work, final)
            return self.report(None, best[2])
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

    def report(self, stopped=None, grade=None):
        s = self.state; calls = s["calls"]
        by = {}
        for c in calls:
            b = by.setdefault(c["who"], {"calls": 0, "output": 0, "s": 0.0}); b["calls"] += 1; b["output"] += c.get("output") or 0; b["s"] += c["s"]
        lines = ["# Mechanical build report", "", "Status: %s" % (stopped or ("ALL %d CHECKS PASS" % grade["total"] if grade and grade.get("passed") == grade.get("total") and grade.get("total") else "checks NOT all passing")),
                 "Advisor cost: %.2f USD (local model: 0 USD cloud)" % s["usd"], ""]
        if grade and grade.get("total"):
            lines += ["Checks: %d/%d%s" % (grade["passed"], grade["total"], "".join(", %s %s" % (k, grade[k]) for k in ("parts", "mass_g") if k in grade)), "", _failures(grade), ""]
        lines += ["## Who built what", "", "| task | written by | attempts | needed advice |", "|---|---|---|---|"]
        lines += ["| %s | %s | %s | %s |" % (n, {"worker": "local model", "strong": "advisor", None: "not passed"}[t.get("by")], t.get("tries"), "yes" if t.get("advised") else "no") for n, t in s["tasks"].items()]
        lines += ["", "Assembly fixes by the advisor: %d rounds" % max(len(s["assembly"]) - 1, 0), "", "## Model calls", ""]
        lines += ["- %s: %d calls, %d output tokens, %.0f min" % (k, v["calls"], v["output"], v["s"] / 60) for k, v in by.items()]
        text = "\n".join(lines) + "\n"
        self.write("out/report.md", text)
        return {"stopped": stopped, "grade": grade, "usd": s["usd"], "report": self.path("out/report.md")}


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
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
        if r.returncode != 0 or not os.path.isfile(os.path.join(frames_dir, "frame_000.png")):
            raise RuntimeError("Blender animation failed (exit %d): %s" % (r.returncode, ((r.stderr or r.stdout or "")[-1000:]).strip()))
        log("encoding %s..." % mp4_path)
        r2 = subprocess.run([ffmpeg_exe, "-y", "-loglevel", "error", "-framerate", "24",
                             "-i", os.path.join(frames_dir, "frame_%03d.png"),
                             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "19", "-movflags", "+faststart", mp4_tmp],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        if r2.returncode != 0 or not os.path.isfile(mp4_tmp):
            raise RuntimeError("ffmpeg encoding failed: " + (r2.stderr or "")[-400:])
        os.replace(mp4_tmp, mp4_path)
    return {"blend": blend_path, "glb": glb_path, "mp4": mp4_path, "meta": meta_path, "frames": frames}
