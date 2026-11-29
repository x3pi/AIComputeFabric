"""cadfabric mech: the mechanical mode on the command line."""
import argparse, os, shutil, subprocess, sys
from .. import config, viewers
from . import engine, models, sandbox

HERE = os.path.dirname(os.path.abspath(__file__))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="cadfabric mech", description=__doc__)
    ap.add_argument("action", choices=("setup", "plan", "requirements", "approve", "run", "edit", "revise", "status", "view", "animate"))
    ap.add_argument("--project", default=".", help="folder with spec.md (and optionally hw.py, check.py)")
    ap.add_argument("--request", help="plan/revise: describe the machine or requested design revision")
    ap.add_argument("--task", help="edit: task/part name to rebuild (without task_ prefix)")
    ap.add_argument("--change", help="edit/revise: requested modification")
    ap.add_argument("--advisor", help="advisor id from the settings (default: the configured planner)")
    ap.add_argument("--advisor-model"); ap.add_argument("--advisor-effort")
    ap.add_argument("--followup-effort", help="effort override for follow-up stages: auto, low, medium, high (default from settings)")
    ap.add_argument("--budget-usd", type=float, help="stop calling the advisor beyond this total (default 10)")
    ap.add_argument("--fix-rounds", type=int)
    ap.add_argument("--no-requirements", action="store_true", help="plan: do not ask the advisor for the list of checks (requirements.json)")
    ap.add_argument("--no-auto-check", action="store_true", help="plan: do not generate product-specific sandbox checks (check_auto.py)")
    ap.add_argument("--auto-eng", action="store_true", help="plan/revise: run autonomous engineering research & Python calculation verification before spec/plan (default on)")
    ap.add_argument("--no-auto-eng", action="store_true", help="plan/revise: skip autonomous engineering research & calculation verification")
    ap.add_argument("--web", action="store_true", help="auto-eng: allow public internet search for patents, standards, and catalogs (default on)")
    ap.add_argument("--no-web", action="store_true", help="auto-eng: disable public internet search")
    ap.add_argument("--frames", type=int, default=144, help="animate: number of frames at 24 fps (default 144 = 6s)")
    ap.add_argument("--no-browser", action="store_true", help="view: print the URL without opening a window/browser")
    ap.add_argument("--browser", action="store_true", help="view: open in the web browser instead of the desktop window")
    a = ap.parse_args(argv)
    if a.action == "setup":
        with open(os.path.join(HERE, "Dockerfile"), "rb") as df:
            return subprocess.call(["docker", "build", "-t", sandbox.IMAGE, "-"], stdin=df)
    if a.action == "view":
        target = ("out/assembly.step" if os.path.isfile(os.path.join(a.project, "out", "assembly.step"))
                  else ("plan.md" if os.path.isfile(os.path.join(a.project, "plan.md")) else ""))
        from .. import cli as root_cli
        return root_cli.main(["app", "--project", a.project]
                             + (["--view", target] if target else [])
                             + (["--no-browser"] if a.no_browser else [])
                             + (["--browser"] if a.browser else []))
    cfg = config.load()
    if a.action == "animate":
        blender = (cfg.get("blender") if os.path.isfile(str(cfg.get("blender") or "")) else None) or viewers.blender_path()
        try:
            res = engine.animate(a.project, blender, shutil.which("ffmpeg"), sandbox.Box, frames=a.frames, log=lambda m: print(m, flush=True))
            print("blend: %s\nglb:   %s\nmp4:   %s" % (res["blend"], res["glb"], res["mp4"]))
            return 0
        except (RuntimeError, OSError) as e:
            print("error: %s" % e, file=sys.stderr); return 2
    advisor = a.advisor or cfg["planner"]
    adv_model = a.advisor_model or cfg.get("planner_model") or None
    adv_effort = a.advisor_effort or cfg.get("planner_effort") or None
    fu_effort = a.followup_effort or cfg.get("followup_effort", "auto")
    w_model = cfg.get("worker_model") or None
    w_effort = cfg.get("worker_effort") or None
    budget_usd = a.budget_usd if a.budget_usd is not None else cfg.get("mech_budget_usd", 10.0)
    p = engine.Project(a.project,
                       worker=lambda s, u: models.worker(cfg, s, u, model=w_model, effort=w_effort),
                       strong=lambda s, u, st=None, web=False: models.strong(cfg, advisor, s, u, model=adv_model, effort=adv_effort, stage=st, followup_effort=fu_effort, web=web),
                       box=sandbox.Box, log=lambda m: print(m, flush=True), budget_usd=budget_usd, fix_rounds=a.fix_rounds,
                       requirements=not a.no_requirements, auto_check=(not a.no_requirements and not a.no_auto_check),
                       auto_eng=(not a.no_auto_eng), web_search=(not a.no_web))
    try:
        if a.action == "plan":
            tasks = p.plan(a.request)
            print("\nplan with %d tasks: %s\n\n%s\nread %s, then: cadfabric mech approve --project %s" % (len(tasks), ", ".join(t[0] for t in tasks), p._checks_markdown(), p.path("plan.md"), p.dir))
        elif a.action == "revise":
            req = a.change or a.request
            if not req:
                print("error: revise requires --request or --change", file=sys.stderr); return 2
            res = p.revise(req)
            print("\nrevised %d tasks (kept %d unchanged: %s; rebuild %d: %s), cost %.2f USD\nread %s, then: cadfabric mech approve --project %s && cadfabric mech run --project %s"
                  % (len(res["tasks"]), len(res["kept"]), ", ".join(res["kept"]) or "-", len(res["rebuilt"]), ", ".join(res["rebuilt"]) or "-", p.state["usd"], p.path("plan.md"), p.dir, p.dir))
        elif a.action == "requirements":                                     # show the list; make it when the project has none
            if p.requirements() is None and p.make_requirements() is None:
                print("error: the advisor gave no usable list", file=sys.stderr); return 2
            if p.opt.get("auto_check") and not p.read("check.py", "") and not p.read("check_auto.py", "") and p._needs_auto_checks():
                p.make_auto_checks()
            print(p._checks_markdown() + "\nedit %s if needed, then: cadfabric mech approve --project %s" % (p.path("requirements.json"), p.dir))
        elif a.action == "approve":
            p.approve(); print("approved")
        elif a.action == "run":
            r = p.run(); print("\n" + p.read("out/report.md")); return 0 if not r["stopped"] and r["grade"] and r["grade"].get("passed") == r["grade"].get("total") else 1
        elif a.action == "edit":
            if not a.task or not (a.change or a.request):
                print("error: edit requires --task <name> and --change <description> (or --request)", file=sys.stderr); return 2
            r = p.edit_task(a.task, a.change or a.request)
            print("\n" + p.read("out/report.md"))
            return 0 if not r["stopped"] and r["grade"] and r["grade"].get("passed") == r["grade"].get("total") else 1
        else:
            print("advisor cost %.2f USD, %d calls, approved: %s" % (p.state["usd"], len(p.state["calls"]), bool(p.state.get("approved"))))
            for n, t in p.state["tasks"].items():
                print("  %s: %s after %s attempts" % (n, t.get("by"), t.get("tries")))
            for r in p.state["assembly"]:
                print("  assembly %s: %s/%s %s" % (r["round"], r["passed"], r["total"], r["error"][:100]))
    except (RuntimeError, OSError) as e:
        print("error: %s" % e, file=sys.stderr); return 2
    return 0
