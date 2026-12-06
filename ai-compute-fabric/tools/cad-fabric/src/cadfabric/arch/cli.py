"""CLI entry point for `cadfabric arch`."""
import argparse
import json
import sys
from . import engine, nl_planner, sandbox


def cmd_setup(a):
    py = sandbox.local_arch_python()
    if py and a.backend != "docker":
        print(f"OK  local arch sandbox: {py}")
        return 0
    img = sandbox.ensure_arch_image(log=print)
    print(f"OK  docker arch image: {img}")
    return 0


def cmd_validate(a):
    res = engine.validate_project(a.project, rev=a.rev)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 2


def cmd_qto(a):
    res = engine.run_qto_and_estimate(a.project, rev=a.rev, pricebook_path=a.pricebook, backend=a.backend)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_build(a):
    try:
        res = engine.build_full_bim_package(
            a.project, rev=a.rev, mirror=bool(a.mirror_lot), pricebook_path=a.pricebook, backend=a.backend
        )
    except ValueError as e:
        print("VALIDATION ERROR:", e, file=sys.stderr)
        return 2
    except RuntimeError as e:
        print("BUILD ERROR:", e, file=sys.stderr)
        return 4
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["checks"]["all_ok"] else 4


def cmd_render(a):
    res = engine.render_architectural_views(a.project, rev=a.rev, samples=a.samples)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_diff(a):
    patch = json.loads(a.patch_json) if a.patch_json else {"operations": []}
    res = engine.patch_and_diff(a.project, a.from_rev, a.to_rev, patch, pricebook_path=a.pricebook, backend=a.backend)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_plan(a):
    from .. import advisors, config
    from ..llm import LLM
    cfg = config.load()
    llm = LLM(cfg)
    mode, p_mod, p_eff = advisors.parse_model_spec(a.advisor or cfg["planner"], cfg)

    def ask_fn(system, user):
        m = advisors.chat_model(cfg, mode, llm, system, user, timeout=600, max_tokens=4096, temperature=0.1,
                                submodel=p_mod or None, effort=p_eff or None)
        return m["content"], m.get("usage") or {}

    res = nl_planner.plan_from_nl(" ".join(a.request), a.project, ask_fn)
    print(json.dumps({"ok": True, "spec_path": res["spec_path"], "usage": res["usage"]}, ensure_ascii=False, indent=2))
    return 0


def cmd_edit(a):
    from .. import advisors, config
    from ..llm import LLM
    cfg = config.load()
    llm = LLM(cfg)
    wmode, w_mod, w_eff = advisors.parse_model_spec(a.worker or cfg.get("worker") or "qwen", cfg)
    spec, _ = engine.load_spec(a.project, a.from_rev)

    def ask_worker(system, user):
        m = advisors.chat_model(cfg, wmode, llm, system, user, timeout=300, max_tokens=2048, temperature=0.1,
                                submodel=w_mod or None, effort=w_eff or None)
        return m["content"], m.get("usage") or {}

    patch, usage = nl_planner.patch_from_nl(" ".join(a.request), spec, ask_worker)
    diff = engine.patch_and_diff(a.project, a.from_rev, a.to_rev, patch, backend=a.backend)
    built = engine.build_full_bim_package(a.project, rev=a.to_rev, backend=a.backend)
    print(json.dumps({"ok": built["checks"]["all_ok"], "patch": patch, "diff": diff, "worker_usage": usage}, ensure_ascii=False, indent=2))
    return 0 if built["checks"]["all_ok"] else 4


def main(argv=None):
    ap = argparse.ArgumentParser(prog="cadfabric arch", description="Architectural & OpenBIM design, QTO, drawings & Cycles rendering")
    sub = ap.add_subparsers(dest="subcmd", required=True)

    p = sub.add_parser("setup", help="Verify `.venv-arch` or build `cadfabric-arch` Docker sandbox")
    p.add_argument("--backend", default="auto", choices=("auto", "local", "docker"))
    p.set_defaults(fn=cmd_setup)

    p = sub.add_parser("validate", help="Validate DesignSpec or Golden Fixture JSON")
    p.add_argument("--project", required=True)
    p.add_argument("--rev", default="rev1")
    p.set_defaults(fn=cmd_validate)

    p = sub.add_parser("qto", help="Compute 4-layer QTO & Decimal VND Estimate")
    p.add_argument("--project", required=True)
    p.add_argument("--rev", default="rev1")
    p.add_argument("--pricebook", default=None)
    p.add_argument("--backend", default="auto", choices=("auto", "local", "docker"))
    p.set_defaults(fn=cmd_qto)

    p = sub.add_parser("build", help="Compile IFC4, STEP details, 6 Gates, Smart SVG/DXF/PDF, GLB & BOQ")
    p.add_argument("--project", required=True)
    p.add_argument("--rev", default="rev1")
    p.add_argument("--mirror-lot", action="store_true")
    p.add_argument("--pricebook", default=None)
    p.add_argument("--backend", default="auto", choices=("auto", "local", "docker"))
    p.set_defaults(fn=cmd_build)

    p = sub.add_parser("render", help="Render architectural views via Blender 4.x Cycles GPU + AgX")
    p.add_argument("--project", required=True)
    p.add_argument("--rev", default="rev1")
    p.add_argument("--samples", type=int, default=96)
    p.set_defaults(fn=cmd_render)

    p = sub.add_parser("diff", help="Apply typed SpecPatch to create a new revision and diff areas/costs")
    p.add_argument("--project", required=True)
    p.add_argument("--from-rev", default="rev1")
    p.add_argument("--to-rev", default="rev2")
    p.add_argument("--patch-json", default="")
    p.add_argument("--pricebook", default=None)
    p.add_argument("--backend", default="auto", choices=("auto", "local", "docker"))
    p.set_defaults(fn=cmd_diff)

    p = sub.add_parser("plan", help="Synthesize DesignSpec rev1 from natural-language architectural brief")
    p.add_argument("--project", required=True)
    p.add_argument("--advisor", default=None)
    p.add_argument("request", nargs="+")
    p.set_defaults(fn=cmd_plan)

    p = sub.add_parser("edit", help="Translate natural-language edit via Local Qwen into SpecPatch, rebuild & diff")
    p.add_argument("--project", required=True)
    p.add_argument("--from-rev", default="rev1")
    p.add_argument("--to-rev", default="rev2")
    p.add_argument("--worker", default=None)
    p.add_argument("--backend", default="auto", choices=("auto", "local", "docker"))
    p.add_argument("request", nargs="+")
    p.set_defaults(fn=cmd_edit)

    args = ap.parse_args(argv)
    return args.fn(args)

