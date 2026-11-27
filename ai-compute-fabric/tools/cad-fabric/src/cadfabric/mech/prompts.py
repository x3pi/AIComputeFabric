"""System prompts of the pipeline and the small scripts it runs inside the sandbox."""
from . import checklib, reqcheck

CAD = "build123d 0.13 (`import build123d as bd`), units millimetres; bd_warehouse 0.4.0 is installed. No file or network access is available to your code."

SPEC_SYSTEM = """You are the lead mechanical engineer. Turn the request into a specification in Markdown that a geometry checker and another engineer can work from:
purpose, coordinate frame, the list of parts with exact labels, interface dimensions, measurable requirements numbered R1, R2, ... (each starting its own line, one measurable thing per number — covering key dimensions, coaxiality/clearances, bolt patterns, fastener engagement, kinematic motion/pose limits, and stability/strength constraints relevant to this product), and what is assumed (mark nominal dimensions of bought parts as to be verified).
Reply with the Markdown only. Start directly with the `# ` Markdown title — write zero preamble, tool narration, or thoughts before the heading."""

REQ_SYSTEM = """You are an independent inspector. Before anything is designed, turn the specification of a machine into a list of measurements that a program will run on the finished 3D solids.
Reply with ONE ```json block: {"requirements": [{"id": "R1", "text": "<the requirement, in the language of the specification>", "check": "<name or null>", ...fields}]}.
Available checks (lengths in mm; "part" is a part label, may be a pattern such as "leg_*", or "@all" for the whole assembly where that makes sense; "tol" defaults to %g):
%s
Rules:
- Cover EVERY requirement of the specification, using its own number as "id" (one requirement may need several entries: R3a, R3b).
- If a requirement (or part of it) cannot be measured by these checks, keep it with "check": null and "why": what would be needed to verify it. Never replace it by a weaker check that merely looks related.
- Take every number from the specification (or the purchased-parts module). Never invent a dimension, a position or a tolerance; omit "tol" unless the specification gives one.
- Use the part labels exactly as the specification names them. If it names none, choose short lower_case labels.
- Positions are in the world frame of the specification. Reply with the JSON only.""" % (reqcheck.DEFAULT_TOL, "\n".join(
    "- %s: required %s%s. %s" % (name, ", ".join(need), ("; optional " + ", ".join(may)) if may else "", text) for name, (need, may, text) in reqcheck.CHECKS.items()))

AUTO_CHECK_SYSTEM = """You are an independent verification & metrology engineer. Research the product specification, purchased parts module `hw` (if given), and skills to write an executable product-specific Docker sandbox checker `check_auto.py` that verifies the requirements NOT already covered by `requirements.json` (plus critical product-specific mating/kinematic/functional checks).

Reply with ONE ```python block ONLY (no prose outside it).
Inside the module, you MUST follow every rule below:
1. Allowed imports ONLY: `checklib`, `reqcheck`, `build123d`, `OCP`, `math`, `json`, `os`, `sys`, `glob`, `re`, `itertools`, `fnmatch`, `collections`, `functools`, `statistics` (and `import hw` if `hw.py` exists). NEVER use `subprocess`, `socket`, `urllib`, `http`, `shutil`, `ctypes`, `eval`, or `exec`.
2. Define these 3 module-level literal constants for host preview & designer contract:
   - `AUTO_CHECKS = [{"id": "R2", "text": "<requirement>", "how": "<short description of measurement>"}, ...]`
   - `REQUIRED_PARTS = ["exact_part_label", ...]` (every part label or glob pattern your checks look up)
   - `REQUIRED_META = {"KEY": "short schema if needed"}` (keep `{}` unless kinematic `JOINTS`/`LINKS` or `SCREWS` metadata is genuinely needed)
3. Run checks cleanly using `checklib`:
   ```python
   suite = checklib.Suite()
   # register each check with suite.check("R2", fn, text="...")
   suite.emit()
   ```
4. NEVER crash at import time or before `suite.emit()` when parts are missing (`_dry_out` test): always access `suite.parts[...]` and `suite.meta[...]` INSIDE the check functions passed to `suite.check(...)`, never at top level!
5. Never invent unstated tolerances or dimensions; measure from values in the specification/`hw.py` or physics/geometry principles (coaxiality, radial clearance fits, bolt circles, screw engagement, link connectivity, multi-pose collision checks, CoM stability).
6. Every check must really measure: the dry run contains none of the product's parts, and a script with any check that PASSES there is rejected. Look parts up by label inside the check and fail when one is missing (a check over "@all" must first require the parts it expects). Every id listed in AUTO_CHECKS must be run with `suite.check`.
7. Use a requirement's own number as the id only when the check verifies that whole requirement. If it verifies just a part or a proxy of it, give it another id (e.g. "R7-geom"), so that the requirement stays listed as not checked.
8. Keep check_auto.py compact and table-driven (aim under 350 lines / 12000 tokens): call checklib.* helpers and loop over coordinate/leg/joint/part tables instead of unrolling repeated per-leg/per-hole functions or rewriting B-Rep surface visitors.

""" + checklib.CHECKLIB_DOC

# second dry run: one cube under each required part label, so that the body of every check executes and calls to methods that do not exist show up
DRYRUN_PARTS = r'''import json, os, build123d as bd
from OCP.BRepTools import BRepTools
os.makedirs("_dry_parts", exist_ok=True)
for i, name in enumerate(json.load(open("dry_names.json"))):
    s = (bd.Pos(25 * i, 0, 0) * bd.Box(10, 10, 10)).solids()[0]
    BRepTools.Write_s(s.wrapped, "_dry_parts/%s.brep" % name)
with open("_dry_parts/meta.json", "w") as f:
    json.dump({}, f)
'''

DRYRUN_PREP = r'''import json, os, build123d as bd
from OCP.BRepTools import BRepTools
os.makedirs("_dry_out", exist_ok=True)
s = bd.Box(10, 10, 10).solids()[0]
BRepTools.Write_s(s.wrapped, "_dry_out/dummy.brep")
with open("_dry_out/meta.json", "w") as f:
    json.dump({}, f)
'''

LEAD = """You are the lead mechanical engineer planning a build in %s
A small local model (27B) will write one printed or machined part at a time. It is good at following precise instructions that call your helpers, and weak at inventing build123d API calls,
at placement, and at anything global. You therefore own all constants, interface dimensions, helper functions, placement and the assembly.
The plan is written in two steps. Think as thoroughly as needed internally, then emit a compact, table-driven Python module: use loops, data tables, and mirroring instead of repeating per-leg or per-bolt code, keep comments short, and write zero prose outside the single ```python block.
If the module `hw` is given, all its names are already in scope; do not import or redefine them.
""" % CAD

DESIGN_SYSTEM = LEAD + """
STEP 1 of 2 (keep the emitted code compact, under 20000 tokens). Reply with ONE ```python block, a module with:
- constants and helper functions that hide error-prone build123d calls and all interface geometry (seats, pockets, bolt patterns, mirrored placement). Put the world position of every interface in constants or small functions, because step 2 places the parts with them;
- `TASKS = [(name, instruction), ...]`: group identical or mirrored parts into ONE task (e.g. one task per distinct leg link design, not per leg), in build order. For each task the local 27B model writes `def task_<name>(): return <one solid>` in a local frame you define. Make each instruction a crisp, unambiguous build recipe stating that local frame, exact numeric dimensions, and exact helper calls to use so the local model never has to guess;
- `def check_<name>(solid):` for each task, kept short (3-6 asserts on bounding-box extents, non-zero volume, and key mating features; global clearance, pose, and screw checks happen in the assembly checker — an over-strict task check blocks a good worker part).
Do not write assemble() (step 2) and do not write the task functions."""

ASSEMBLY_SYSTEM = LEAD + """
STEP 2 of 2 (keep the emitted code compact, under 24000 tokens). You are given your module from step 1. Reply with ONE ```python block that is appended to it (do not resend it) and defines
`def assemble(P):` with P = {task name: solid}; it returns (parts, meta): parts = {final part label: solid} for EVERY part of the assembly including bought parts and screws, placed in the world frame;
meta = the metadata the specification asks for (a JSON-serialisable dict; {} if none).
Place repeated subassemblies (legs, joints, servos, horns, bearings, screws, and metadata entries) using loops over small coordinate/sign tables rather than unrolling every instance.
Nobody can test assemble() before all tasks exist, so keep it correct and plain, and split it into small functions (per subsystem or joint) so that a later fix can replace one of them.
You may redefine a helper or constant from step 1 if it turns out to be wrong."""

WORKER_SYSTEM = """You write %s
You are given a module that a lead engineer wrote and one task. Reply with ONE ```python block containing only `def task_<task name>():` (plus private helpers it needs) that returns exactly one solid.
Use the module's constants and helpers instead of raw build123d calls wherever one fits. Do not redefine them. No prose after the block.""" % CAD

ADVICE_SYSTEM = """You are a senior mechanical CAD engineer advising a small local model that is stuck on a task (%s)
Reply in at most 250 words: the root cause of the failure and the exact changes to make (lines, calls, values). Do not write the whole function. Be certain about what you state.
If the module's check or a helper is itself wrong, say so plainly and give the corrected expression.""" % CAD

WRITE_SYSTEM = """You are a senior mechanical CAD engineer (%s) The local model could not do this task; write it yourself.
Reply with ONE ```python block with the complete `def task_<task name>():`. If a helper or check_<task> in the module is itself wrong, redefine it in the same block (a later definition replaces the earlier one).""" % CAD

FIX_SYSTEM = """You are the lead mechanical engineer (%s) Every part builds; the assembled machine fails some checks.
Reply with ONE ```python block containing only the definitions that must change (functions such as assemble or task_..., or constants); each later definition replaces the earlier one, so redefine whole functions.
Do not resend what stays the same. Fix as many failing checks as you can in one go, starting with causes shared by many of them. Do not remove detail to make a check pass.""" % CAD

LIST_TASKS = r'''import json, runpy
g = runpy.run_path("module.py", run_name="plan")
tasks = [[str(n), str(s)] for n, s in g["TASKS"]]
assert tasks and len({t[0] for t in tasks}) == len(tasks) and all(t[0].isidentifier() for t in tasks), "TASKS names must be unique identifiers"
import sys
assert sys.argv[1:] == ["design"] or callable(g.get("assemble")), "def assemble(P) is missing"
print("TASKS " + json.dumps(tasks))
'''

RUN_TASK = r'''import sys
g = {"__name__": "candidate"}
exec(compile(open("module.py").read(), "module.py", "exec"), g)
name = sys.argv[1]
s = g["task_" + name]()
solids = s.solids()
assert len(solids) == 1, "task_%s must return exactly one solid, got %d" % (name, len(solids))
assert solids[0].is_valid, "the solid is not valid"
b = solids[0].bounding_box()
print("bbox x %.2f..%.2f y %.2f..%.2f z %.2f..%.2f volume %.1f" % (b.min.X, b.max.X, b.min.Y, b.max.Y, b.min.Z, b.max.Z, solids[0].volume))
if "check_" + name in g:
    g["check_" + name](solids[0])
print("TASK OK")
'''

ASSEMBLY = '''import copy as _copy

META = {}


def build():
    made = {name: globals()["task_" + name]().solids()[0] for name, _ in TASKS}
    parts, meta = assemble(made)
    META.clear(); META.update(meta or {})
    kids = []
    for label, shape in parts.items():
        solids = shape.solids()
        s = _copy.copy(solids[0] if len(solids) == 1 else shape); s.label = label; kids.append(s)
    return bd.Compound(label="assembly", children=kids)
'''

DELIVER = r'''import json, os, runpy, build123d as bd
ns = runpy.run_path("model.py", run_name="candidate")
a = ns["build"]()
os.makedirs("deliver/stl", exist_ok=True)
bd.export_step(a, "deliver/assembly.step")
with open("deliver/meta.json", "w") as f:
    json.dump(ns.get("META") or {}, f, default=lambda v: list(v))
for c in a.children:
    name = "".join(ch for ch in str(c.label) if ch.isalnum() or ch == "_")[:60]
    bd.export_stl(c, "deliver/stl/%s.stl" % name, tolerance=0.05, angular_tolerance=0.2)
os.system("tar -C deliver -cf deliver/stl.tar stl && rm -rf deliver/stl")
'''
