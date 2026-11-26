#!/usr/bin/env python3
"""Pilot, split arm: Claude designs (constants, helpers, task list, checks), local Qwen writes each task's function,
the harness runs and checks every task, Claude is called again only for a task Qwen cannot pass. Same spec and hidden grader as pilot.py.
Usage: split.py [--rep 1] [--claude-model opus] [--effort low]"""
import argparse, json, os, re, time
import pilot as P

SPEC_PARTS = ["pinion", "gear", "shaft_in", "shaft_out", "bearing_in_a", "bearing_in_b", "bearing_out_a", "bearing_out_b", "housing_base", "housing_cover"]
QWEN_TRIES, CLAUDE_TRIES = 4, 2

DESIGN_SYSTEM = P.SYSTEM.split("The file must define")[0] + """
You are the lead engineer. A small local model (27B) will write the geometry. It often invents build123d API names and misplaces solids through `align` arguments.
Your tokens are expensive and its tokens are free: think and write as little as is needed for it to succeed, and do NOT write the task functions yourself.
Answer with ONE ```python block, a module with:
- `import build123d as bd` (bd_warehouse 0.4.0 is installed: `from bd_warehouse.gear import SpurGear`; `SpurGear(module, tooth_count, pressure_angle, thickness)` is centred on the origin, axis +Z; take `.solids()[0]`),
- shared constants and small helper functions that hide the error-prone API calls and any hard step,
- `TASKS = [(task_name, [part names it makes], instruction), ...]` in build order, together making exactly the parts the specification names,
- optionally `def check_<task_name>(new, built):` with asserts on numbers measured from the geometry (`new` and `built` are dicts part name -> solid).
For each task the local model writes `def task_<task_name>(built): return {part_name: solid}`. The harness already checks that every part is one valid solid
and that no two parts share volume; do not repeat those checks. A wrong check blocks the task, so only assert what you are sure of.
No file or network access is available.
"""

EXECUTOR_SYSTEM = """You write build123d 0.13 Python (`import build123d as bd`), units millimetres. You are given a module that a lead engineer wrote and one task.
Reply with ONE ```python block containing only `def task_<task name>(built):` that returns a dict {part_name: solid} (plus any private helper it needs).
`built` holds the solids of earlier tasks. Use the module's constants and helpers instead of raw build123d calls wherever one fits. Do not redefine them. No prose after the block."""

FIX_SYSTEM = DESIGN_SYSTEM.split("Answer with ONE")[0] + """
The local model failed this task. Reply with ONE ```python block with the corrected `def task_<task name>(built):` returning {part_name: solid}.
If one of your helpers or checks is itself wrong, redefine it in the same block (a later definition replaces the earlier one)."""

RUNNER = r'''import glob, os, sys, build123d as bd
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.GProp import GProp_GProps
from OCP.BRepGProp import BRepGProp
g = {"__name__": "candidate"}
exec(compile(open("module.py").read(), "module.py", "exec"), g)
name = sys.argv[1]
names = next(list(t[1]) for t in g["TASKS"] if t[0] == name)
built = {os.path.basename(p)[:-5]: bd.import_brep(p).solids()[0] for p in sorted(glob.glob("parts/*.brep"))}
new = g["task_" + name](dict(built))
assert isinstance(new, dict) and sorted(new) == sorted(names), "task_%s must return a dict with exactly the keys %s" % (name, names)
for k in names:
    s = new[k].solids()
    assert len(s) == 1, "%s must be exactly one solid, got %d" % (k, len(s))
    assert s[0].is_valid, "%s is not a valid solid" % k
    new[k] = s[0]
def common(a, b):
    p = GProp_GProps(); BRepGProp.VolumeProperties_s(BRepAlgoAPI_Common(a.wrapped, b.wrapped).Shape(), p); return p.Mass()
done, bad = dict(built), []
for k in names:
    bb = new[k].bounding_box(); print(k, "bbox x %.3f..%.3f y %.3f..%.3f z %.3f..%.3f volume %.1f" % (bb.min.X, bb.max.X, bb.min.Y, bb.max.Y, bb.min.Z, bb.max.Z, new[k].volume))
    for o, s in done.items():
        v = common(new[k], s)
        if v > 0.5:
            bad.append("%s and %s share %.1f mm3" % (k, o, v))
    done[k] = new[k]
assert not bad, "parts share volume: " + "; ".join(bad)
if "check_" + name in g:
    g["check_" + name](dict(new), dict(built))
os.makedirs("parts", exist_ok=True)
for k in names:
    bd.export_brep(new[k], "parts/%s.brep" % k)
print("TASK OK")
'''

ASSEMBLY = '''import build123d as bd


def build():
    kids = []
    for name in %r:
        s = bd.import_brep("/home/cad/work/parts/%%s.brep" %% name).solids()[0]
        s.label = name
        kids.append(s)
    return bd.Compound(label="spur_reducer", children=kids)
'''


def block(reply):
    found = re.findall(r"```(?:python|py)?[ \t]*\n(.*?)```", reply, re.S)
    return max(found, key=len) if found else None


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--rep", type=int, default=1)
    ap.add_argument("--claude-model", default="opus"); ap.add_argument("--effort", choices=("low", "medium", "high", "xhigh", "max"))
    a = ap.parse_args(); P.CLAUDE.update(model=a.claude_model, effort=a.effort)
    arm = "-".join(filter(None, ("split", a.claude_model, a.effort)))
    out_dir = os.path.join(P.HERE, "runs", "%s-r%d" % (arm, a.rep)); os.makedirs(out_dir, exist_ok=True)
    work, judge = P.Box("cfm_work_%s_%d" % (arm, a.rep)), P.Box("cfm_judge_%s_%d" % (arm, a.rep))
    spec, calls, tasks_log, t0 = P.read("spec.md"), [], [], time.time()

    def save(name, text):
        with open(os.path.join(out_dir, name), "w") as f:
            f.write(text)

    def llm(who, stage, user, system, **kw):
        t = time.time(); reply, meta = (P.ask_qwen if who == "qwen" else P.ask_claude)(user, system=system, **kw)
        calls.append({"who": who, "stage": stage, "s": round(time.time() - t, 1), "meta": meta}); save("%02d-%s-%s.md" % (len(calls), who, stage), reply)
        save("calls.json", json.dumps(calls, indent=1))
        return reply

    def summary(**extra):
        d = {"arm": arm, "rep": a.rep, "seconds": round(time.time() - t0), "usd": round(sum((c["meta"].get("usd") or 0) for c in calls), 4),
             "claude_calls": sum(c["who"] == "claude" for c in calls), "qwen_calls": sum(c["who"] == "qwen" for c in calls), "tasks": tasks_log, **extra}
        save("summary.json", json.dumps(d, indent=1)); print("SUMMARY " + json.dumps({k: v for k, v in d.items() if k != "failed"}), flush=True)

    try:
        work.put("/home/cad/work/export.py", P.read("export.py")); judge.put("/home/cad/work/check.py", P.read("check.py"))
        work.put("/home/cad/work/runner.py", RUNNER)
        # 1. design
        design, tasks, error = None, None, ""
        for n in range(1, 3):
            user = spec if not design else "%s\n\nYOUR MODULE:\n```python\n%s\n```\nIt cannot be used:\n%s\nSend the whole corrected module." % (spec, design, error)
            design = block(llm("claude", "design", user, DESIGN_SYSTEM)) or ""
            work.put("/home/cad/work/module.py", design)
            rc, o, raw = work.run("python -c 'import runpy, json; g = runpy.run_path(\"module.py\"); print(\"TASKS \" + json.dumps([[t[0], list(t[1]), t[2]] for t in g[\"TASKS\"]]))'", 200)
            line = next((x for x in o.splitlines() if x.startswith("TASKS ")), None)
            if line:
                t = json.loads(line[6:])
                if sorted(p for x in t for p in x[1]) == sorted(SPEC_PARTS) and all(re.fullmatch(r"\w+", x[0]) for x in t):
                    tasks = t; break
                error = "TASKS must produce exactly these parts once each: %s" % SPEC_PARTS
            else:
                error = o[-1500:]
        if not tasks:
            return summary(final=None, error="no usable design")
        save("design.py", design); module = design
        print("design: %d tasks %s" % (len(tasks), [x[0] for x in tasks]), flush=True)
        # 2. build task by task
        for name, parts, instruction in tasks:
            code, output, passed, by = None, "", False, None
            for who, n in [("qwen", i) for i in range(QWEN_TRIES)] + [("claude", i) for i in range(CLAUDE_TRIES)]:
                head = "SPECIFICATION:\n%s\n\nMODULE:\n```python\n%s\n```\n\nTASK `%s`, parts %s:\n%s" % (spec, module, name, parts, instruction)
                if code:
                    head += "\n\nLAST ATTEMPT:\n```python\n%s\n```\nITS RESULT:\n%s" % (code, output)
                if who == "qwen":
                    reply = llm("qwen", name, head, EXECUTOR_SYSTEM, max_tokens=4000)
                else:
                    reply = llm("claude", "fix-" + name, head, FIX_SYSTEM)
                new = block(reply)
                if not new or "def task_%s" % name not in new:
                    output = "no ```python block defining task_%s" % name
                    continue
                code = new
                work.put("/home/cad/work/module.py", module + "\n\n" + code)
                rc, o, _ = work.run("python runner.py " + name, 300)
                output = o[-3000:]; save("%02d-%s-result.txt" % (len(calls), name), "exit %d\n%s" % (rc, o))
                print("  %s %s try %d: %s" % (name, who, n + 1, "ok" if rc == 0 else (o.strip().splitlines() or ["?"])[-1][:150]), flush=True)
                if rc == 0:
                    module += "\n\n" + code; passed, by = True, who
                    break
            tasks_log.append({"task": name, "parts": parts, "passed": passed, "by": by, "chars": len(code or "")})
            if not passed:
                return summary(final=None, error="task %s never passed" % name)
        # 3. hidden grade
        save("module.py", module)
        g = P.grade(work, judge, ASSEMBLY % SPEC_PARTS)
        if not g.get("total"):
            return summary(final=None, error=g.get("error"))
        summary(final="%d/%d" % (g["passed"], g["total"]), failed=[x for x in g["results"] if not x["ok"]], design_chars=len(design))
    finally:
        work.close(); judge.close()


if __name__ == "__main__":
    main()
