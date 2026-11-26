"""cadfabric mech: the mechanical mode on the command line."""
import argparse, os, subprocess, sys
from .. import config
from . import engine, models, sandbox

HERE = os.path.dirname(os.path.abspath(__file__))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="cadfabric mech", description=__doc__)
    ap.add_argument("action", choices=("setup", "plan", "approve", "run", "status"))
    ap.add_argument("--project", default=".", help="folder with spec.md (and optionally hw.py, check.py)")
    ap.add_argument("--request", help="plan: describe the machine when the folder has no spec.md")
    ap.add_argument("--advisor", help="advisor id from the settings (default: the configured planner)")
    ap.add_argument("--advisor-model"); ap.add_argument("--advisor-effort")
    ap.add_argument("--budget-usd", type=float, help="stop calling the advisor beyond this total (default 10)")
    ap.add_argument("--fix-rounds", type=int)
    a = ap.parse_args(argv)
    if a.action == "setup":
        return subprocess.call(["docker", "build", "-t", sandbox.IMAGE, "-"], stdin=open(os.path.join(HERE, "Dockerfile"), "rb"))
    cfg = config.load()
    advisor = a.advisor or cfg["planner"]
    p = engine.Project(a.project, worker=lambda s, u: models.worker(cfg, s, u),
                       strong=lambda s, u: models.strong(cfg, advisor, s, u, model=a.advisor_model, effort=a.advisor_effort),
                       box=sandbox.Box, log=lambda m: print(m, flush=True), budget_usd=a.budget_usd, fix_rounds=a.fix_rounds)
    try:
        if a.action == "plan":
            tasks = p.plan(a.request)
            print("\nplan with %d tasks: %s\nread %s, then: cadfabric mech approve --project %s" % (len(tasks), ", ".join(t[0] for t in tasks), p.path("plan.md"), p.dir))
        elif a.action == "approve":
            p.approve(); print("approved")
        elif a.action == "run":
            r = p.run(); print("\n" + p.read("out/report.md")); return 0 if not r["stopped"] and r["grade"] and r["grade"].get("passed") == r["grade"].get("total") else 1
        else:
            print("advisor cost %.2f USD, %d calls, approved: %s" % (p.state["usd"], len(p.state["calls"]), bool(p.state.get("approved"))))
            for n, t in p.state["tasks"].items():
                print("  %s: %s after %s attempts" % (n, t.get("by"), t.get("tries")))
            for r in p.state["assembly"]:
                print("  assembly %s: %s/%s %s" % (r["round"], r["passed"], r["total"], r["error"][:100]))
    except (RuntimeError, OSError) as e:
        print("error: %s" % e, file=sys.stderr); return 2
    return 0
