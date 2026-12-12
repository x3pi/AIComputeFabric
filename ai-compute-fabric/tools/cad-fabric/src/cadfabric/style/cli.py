"""CLI subcommands for `cadfabric style` (Industrial Styling & Class-A Surface-to-B-Rep Mode).

Usage:
  cadfabric style packs
  cadfabric style build --project <dir> [--pack moto] [--archetype sport_touring_nt1100] [--chassis-brep <dir>] [--chassis-stl <dir>]
  cadfabric style check --project <dir> [--only R1,R2] [--mutation]
  cadfabric style zebra --project <dir>
"""
from __future__ import annotations

from .. import tunables as _tn
import argparse
import json
import os
import subprocess
import sys

from .. import config as cf_config, viewers
from . import STYLE_VERSION
from .packs import MOTO_ARCHETYPES


def cmd_packs(_a) -> int:
    print(f"=== CadFabric Style Pipeline v{STYLE_VERSION} — Domain Packs ===")
    print("\n[Pack: moto — Motorcycle Class-A Bodywork & Packaging Rig]")
    for k, desc in MOTO_ARCHETYPES.items():
        print(f"  - {k:<24s} : {desc}")
    print("\n[Planned Extensible Packs on Shared SubD/Gordon -> Flanged OCCT Kernel]")
    print("  - agv                      : Industrial Autonomous Mobile Robot / AGV Class-A Fairing")
    print("  - robot_shell              : Quadruped / Humanoid Smooth Protective Exoskeleton")
    print("  - enclosure                : Consumer / Medical Injection-Molded Split Housing")
    return 0


def cmd_build(a) -> int:
    proj = os.path.abspath(a.project)
    os.makedirs(proj, exist_ok=True)
    brep_dir = a.chassis_brep or os.path.join(proj, "assets", "chassis_brep")
    stl_dir = a.chassis_stl or os.path.join(proj, "assets", "chassis_stl")
    if not os.path.isdir(brep_dir):
        brep_dir = None
    if not os.path.isdir(stl_dir):
        stl_dir = None

    print(f"[cadfabric style] Compiling Class-A SubD + Gordon + 8.5mm Return-Flange B-Rep in {proj} ...")
    from .packs import build_nt1100_class_a_project
    rep = build_nt1100_class_a_project(
        project_dir=proj,
        chassis_brep_dir=brep_dir,
        chassis_stl_dir=stl_dir,
        include_p2_in_step=not a.bodywork_only,
    )
    print(json.dumps(rep, indent=2))
    rc = 0 if not rep["invalid_solids"] else 1
    if not a.no_check and os.path.isfile(os.path.join(proj, "requirements.json")):
        rc = max(rc, cmd_check(argparse.Namespace(project=proj, only=None, mutation=False, mutation_parts=40,
                                                  mutation_seconds=300, backend="auto", chassis_brep=brep_dir)))
    return rc


def cmd_check(a) -> int:
    """Measure the built solids with the project's requirements.json (same checker and list format as `cadfabric mech`)."""
    from . import asbuilt
    proj = os.path.abspath(a.project)
    only = [x for x in (a.only or "").split(",") if x] or None
    res = asbuilt.check(proj, chassis_brep_dir=a.chassis_brep, only=only, mutation=a.mutation, mutation_parts=a.mutation_parts,
                        mutation_seconds=a.mutation_seconds, backend=a.backend)
    print("\n".join(asbuilt.summary_lines(res)))
    g = res.get("grade")
    return 0 if g and g["passed"] == g["total"] else 1


NOWIN = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


def cmd_zebra(a) -> int:
    proj = os.path.abspath(a.project)
    zscript = os.path.join(proj, "work", "render_zebra.py")
    if not os.path.isfile(zscript):
        print(f"Zebra script not found at {zscript}; run `cadfabric style build --project {proj}` first.")
        return 2
    cfg = cf_config.load()
    blender = (cfg.get("blender") if os.path.isfile(str(cfg.get("blender") or "")) else None) or viewers.blender_path()
    if not blender:
        print("Blender 4.x not found; set `blender` in ~/.config/cadfabric/config.json")
        return 2
    r = subprocess.run([blender, "--background", "--python", zscript], check=False, **NOWIN)
    return r.returncode


def cmd_audit(a) -> int:
    proj = os.path.abspath(a.project)
    srep_path = os.path.join(proj, "out", "style_report.json")
    seam_res, fair_res = None, None
    if os.path.isfile(srep_path):
        with open(srep_path, encoding="utf-8") as f:
            sr = json.load(f)
        seam_res = sr.get("dts_seam_qa") or sr.get("seam_nose_to_side_qa")
        fair_res = sr.get("cagd_fairness_qa")
    from . import run_full_style_metrology
    rep = run_full_style_metrology(
        project_dir=proj,
        ref_sheet_path=a.ref_sheet,
        seam_Result=seam_res,
        fairness_result=fairness_res if (fairness_res := fair_res) else None,
    )
    if getattr(a, "review", False):
        rep["external_review"] = _run_external_style_review(proj, advisor_override=getattr(a, "advisor", None))
    print(json.dumps(rep, indent=2, ensure_ascii=False))
    return 0 if rep["summary"]["all_pass"] else 1


def _run_external_style_review(proj: str, advisor_override: str | None = None) -> dict:
    import base64
    from .. import advisors, llm as llm_mod, workspace as ws_mod
    cfg = cf_config.load()
    ext_id, ext_mod, ext_eff, ext_vis, ext_lbl = advisors.resolve_external_reviewer(
        cfg, advisor_override or "", confirm_external=True
    )
    use_id = ext_id or "think"
    use_lbl = ext_lbl or "Qwen Think"
    mrep_p = os.path.join(proj, "out", "metrology_report.json")
    srep_p = os.path.join(proj, "out", "style_report.json")
    mrep = json.loads(open(mrep_p, encoding="utf-8").read()) if os.path.isfile(mrep_p) else {}
    srep = json.loads(open(srep_p, encoding="utf-8").read()) if os.path.isfile(srep_p) else {}

    imgs = []
    if ext_vis or not ext_id:
        for rdir in (os.path.join(proj, "out", "renders"), os.path.join(proj, "out"), os.path.join(proj, "renders")):
            if not os.path.isdir(rdir):
                continue
            for fn in sorted(os.listdir(rdir)):
                if len(imgs) >= ws_mod.MAX_SEND_IMAGES:
                    break
                if fn.lower().endswith(".png"):
                    fp = os.path.join(rdir, fn)
                    if os.path.isfile(fp) and os.path.getsize(fp) <= ws_mod.MAX_SEND_IMAGE_BYTES:
                        with open(fp, "rb") as fi:
                            imgs.append({"name": fn, "mime": "image/png", "data": base64.b64encode(fi.read()).decode("ascii")})

    sys_p = (
        "You are the Independent Principal Class-A Industrial Styling & DFM Reviewer for `cadfabric style`. "
        "Review the 7-gate quantitative metrology telemetry, B-Rep seam/fairness checks, and any attached Zebra/Studio renders. "
        "Reply in concise Vietnamese Markdown covering: (1) Overall Class-A surface continuity & silhouette verdict, "
        "(2) Packaging/clearance & injection-mold flange DFM findings, and (3) Concrete next improvements."
    )
    usr_p = json.dumps({"metrology_summary": mrep.get("summary"), "gates": mrep.get("gates"), "style_report": srep}, ensure_ascii=False, indent=2)[:12000]
    reply, usage = advisors.chat_model(
        cfg, use_id, llm_mod.LLM(cfg), sys_p, usr_p, timeout=_tn.get("style.cli.run_external_style_review.timeout_s"), max_tokens=2000, temperature=0.15,
        images=imgs or None, vision=bool(imgs),
        submodel=(ext_mod or None) if ext_id else None,
        effort=(ext_eff or None) if ext_id else None,
    )
    out = {
        "reviewer_model": use_lbl,
        "inspected_images": [im["name"] for im in imgs],
        "review_markdown": (reply or "").strip(),
        "usage": usage,
    }
    out_p = os.path.join(proj, "out", "external_style_review.json")
    os.makedirs(os.path.dirname(out_p), exist_ok=True)
    with open(out_p, "w", encoding="utf-8") as fo:
        json.dump(out, fo, ensure_ascii=False, indent=2)
    return out


def cmd_review(a) -> int:
    proj = os.path.abspath(a.project)
    if not os.path.isfile(os.path.join(proj, "out", "metrology_report.json")):
        cmd_audit(argparse.Namespace(project=proj, ref_sheet=getattr(a, "ref_sheet", None), review=False, advisor=None))
    res = _run_external_style_review(proj, advisor_override=a.advisor)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="cadfabric style",
        description="Industrial Styling & Class-A Surface-to-B-Rep Engine (SubD + Gordon -> Flanged OCCT STEP + 7-Gate Metrology)",
    )
    sub = ap.add_subparsers(dest="subcmd", required=True)
    sub.add_parser("packs", help="List available Industrial Styling domain packs & archetypes").set_defaults(fn=cmd_packs)

    pb = sub.add_parser("build", help="Compile Class-A surfaces, return flanges, optics, B-side bosses & unified STEP")
    pb.add_argument("--project", required=True, help="Target style project directory")
    pb.add_argument("--pack", default="moto", choices=["moto"])
    pb.add_argument("--archetype", default="sport_touring_nt1100", choices=sorted(MOTO_ARCHETYPES))
    pb.add_argument("--chassis-brep", help="Optional cached chassis .brep folder (defaults to <project>/assets/chassis_brep)")
    pb.add_argument("--chassis-stl", help="Optional cached chassis .stl folder (defaults to <project>/assets/chassis_stl)")
    pb.add_argument("--bodywork-only", action="store_true", help="Omit chassis B-Reps from out/assembly.step")
    pb.add_argument("--no-check", action="store_true", help="Do not run <project>/requirements.json on the built solids afterwards")
    pb.set_defaults(fn=cmd_build)

    pc = sub.add_parser("check", help="Measure the built solids (work/parts + chassis) with <project>/requirements.json, the mech checker")
    pc.add_argument("--project", required=True)
    pc.add_argument("--only", help="Comma-separated requirement ids to run (a quick subset while iterating; never counts as a full pass)")
    pc.add_argument("--chassis-brep", help="Chassis .brep folder (default <project>/assets/chassis_brep)")
    pc.add_argument("--mutation", action="store_true", help="After a full pass, measure the strength of the list (mutation analysis)")
    pc.add_argument("--mutation-parts", type=int, default=40)
    pc.add_argument("--mutation-seconds", type=float, default=300.0)
    pc.add_argument("--backend", default="auto", choices=["auto", "docker", "local"])
    pc.set_defaults(fn=cmd_check)

    pz = sub.add_parser("zebra", help="Render Automotive Class-A Zebra-Stripe Isophote inspection image via Blender Cycles")
    pz.add_argument("--project", required=True, help="Target style project directory")
    pz.set_defaults(fn=cmd_zebra)

    pa = sub.add_parser("audit", help="Run 7-Gate Quantitative Design Metrology (Reference IoU/Skyline, DTS Gap/Flush, CAGD Fairness, Lean, 4D Jounce, UNECE R53, Mold DFM)")
    pa.add_argument("--project", required=True, help="Target style project directory")
    pa.add_argument("--ref-sheet", help="Optional multi-view reference blueprint image for axle-calibrated IoU & GOM overlay")
    pa.add_argument("--review", action="store_true", help="Also run independent external advisor Class-A + Zebra visual critique")
    pa.add_argument("--advisor", default=None, help="External advisor id override (e.g. claude, agy, codex)")
    pa.set_defaults(fn=cmd_audit)

    pr = sub.add_parser("review", help="Run independent external advisor Class-A surface, Zebra & DFM review")
    pr.add_argument("--project", required=True, help="Target style project directory")
    pr.add_argument("--ref-sheet", help="Optional multi-view reference blueprint image")
    pr.add_argument("--advisor", default=None, help="External advisor id (defaults to configured external advisor)")
    pr.set_defaults(fn=cmd_review)

    args = ap.parse_args(sys.argv[1:] if argv is None else list(argv))
    return args.fn(args)

