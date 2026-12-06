"""Orchestrator for `cadfabric arch` projects (runs deterministic kernel inside `.venv-arch` / `cadfabric-arch` sandbox)."""
import hashlib
import json
import os
import subprocess
from .. import viewers
from ..cq_backend import NOWIN
from . import sandbox as arch_sandbox
from .mep_router import route_building_mep
from .spec_schema import apply_spec_patch, is_golden_demo_fixture, mirror_lot, propagate_spec, spec_sha256, validate_design_spec
from .struct_builder import ensure_structural_framing


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def rev_dir(project_dir: str, rev: str = "rev1") -> str:
    d = os.path.join(project_dir, "revisions", rev)
    if os.path.isdir(d):
        return d
    return project_dir


def load_spec(project_dir: str, rev: str = "rev1") -> tuple[dict, str]:
    rdir = rev_dir(project_dir, rev)
    for name in ("design_spec.json", "demo.json", "spec.json"):
        p = os.path.join(rdir, name)
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                raw = json.load(f)
            if not is_golden_demo_fixture(raw):
                raw = propagate_spec(raw)
                raw = ensure_structural_framing(raw)
                raw = route_building_mep(raw)
            return raw, p
    raise FileNotFoundError(f"No `design_spec.json` found in {rdir}")


def _run_in_sandbox(py_code: str, payload: dict, backend: str = "auto", timeout: int = 600) -> dict:
    box_cls = arch_sandbox.get_arch_box_cls(backend)
    box = box_cls("archjob")
    try:
        box.put("job_input.json", json.dumps(payload, ensure_ascii=False))
        runner = (
            "import json\n"
            "with open('job_input.json', encoding='utf-8') as _f:\n"
            "    JOB = json.load(_f)\n"
            + py_code + "\n"
            "with open('job_output.json', 'w', encoding='utf-8') as _fo:\n"
            "    json.dump(OUT, _fo, ensure_ascii=False, indent=2)\n"
            "print('ARCH_JOB_OK')\n"
        )
        box.put("run_job.py", runner)
        rc, out = box.run(["python3", "run_job.py"], timeout=timeout)
        if rc != 0 or "ARCH_JOB_OK" not in out:
            raise RuntimeError(f"Arch sandbox failed (rc={rc}):\n{out[-1200:]}")
        tmp_out = os.path.join(box.workdir, "job_output.json") if hasattr(box, "workdir") else None
        if tmp_out and os.path.isfile(tmp_out):
            with open(tmp_out, encoding="utf-8") as f:
                return json.load(f)
        rc2, raw_json = box.run(["python3", "-c", "print(open('job_output.json', encoding='utf-8').read())"], timeout=30)
        if rc2 != 0:
            raise RuntimeError(raw_json)
        return json.loads(raw_json)
    finally:
        box.close()


def validate_project(project_dir: str, rev: str = "rev1") -> dict:
    spec, spath = load_spec(project_dir, rev)
    issues = validate_design_spec(spec)
    errors = [i for i in issues if i["severity"] == "ERROR"]
    return {
        "ok": len(errors) == 0,
        "spec_path": spath,
        "spec_sha256": spec_sha256(spec),
        "errors_count": len(errors),
        "issues": issues,
    }


def run_qto_and_estimate(project_dir: str, rev: str = "rev1", pricebook_path: str = None, backend: str = "auto") -> dict:
    spec, _ = load_spec(project_dir, rev)
    rdir = os.path.abspath(rev_dir(project_dir, rev))
    cost_dir = os.path.join(rdir, "cost")
    code = (
        "from cadfabric.arch.qto_engine import compute_project_qto\n"
        "from cadfabric.arch.cost_vn import estimate_project_cost, export_cost_deliverables\n"
        "from cadfabric.arch.spec_schema import is_golden_demo_fixture\n"
        "spec = JOB['spec']\n"
        "qto = compute_project_qto(spec, pricebook_path=JOB.get('pricebook'))\n"
        "if is_golden_demo_fixture(spec):\n"
        "    OUT = {'golden': qto}\n"
        "else:\n"
        "    est = estimate_project_cost(spec, qto, pricebook_path=JOB.get('pricebook'))\n"
        "    files = export_cost_deliverables(qto, est, JOB['cost_dir'])\n"
        "    OUT = {'qto_summary': {'areas': qto['areas'], 'masonry': qto['masonry_consumption_summary']}, 'estimate': est, 'files': files}\n"
    )
    return _run_in_sandbox(code, {"spec": spec, "cost_dir": cost_dir, "pricebook": pricebook_path}, backend=backend)


def build_full_bim_package(project_dir: str, rev: str = "rev1", mirror: bool = False, pricebook_path: str = None, backend: str = "auto") -> dict:
    """Compile `DesignSpec` -> `IFC4` + `STEP` details + 6 Gates (`A1..A6`) + `QTO/BOQ` + `GLB` + `Smart SVG / DXF / PDF` + `manifest.json`."""
    spec, spath = load_spec(project_dir, rev)
    if mirror:
        spec = mirror_lot(spec)
    issues = validate_design_spec(spec)
    if any(i["severity"] == "ERROR" for i in issues):
        raise ValueError(f"DesignSpec validation failed: {issues}")

    rdir = os.path.abspath(rev_dir(project_dir, rev))
    # Persist propagated spec (with deterministic IFC GUIDs)
    with open(spath, "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)

    build_dir = os.path.join(rdir, "build")
    details_dir = os.path.join(build_dir, "details")
    drawings_dir = os.path.join(rdir, "drawings")
    cost_dir = os.path.join(rdir, "cost")

    code = """
import json, os
from cadfabric.arch.ifc_builder import compile_ifc4
from cadfabric.arch.detail_brep import build_architectural_step_details
from cadfabric.arch.arch_checks import run_all_arch_checks
from cadfabric.arch.qto_engine import compute_project_qto
from cadfabric.arch.cost_vn import estimate_project_cost, export_cost_deliverables
from cadfabric.arch.viewer_bridge import export_glb_and_element_map
from cadfabric.arch.drawings_2d import generate_smart_svg_floorplans, generate_dxf_drawings, generate_pdf_and_png_sheets
from cadfabric.visual_judge import items_from_arch_spec, run_visual_judge, check_drawing_sheet_margins

spec = JOB["spec"]
os.makedirs(JOB["build_dir"], exist_ok=True)
ifc_path = os.path.join(JOB["build_dir"], "design.ifc")
glb_path = os.path.join(JOB["build_dir"], "building.glb")
map_path = os.path.join(JOB["build_dir"], "element_map.json")
chk_path = os.path.join(JOB["build_dir"], "check_report.json")

ifc_res = compile_ifc4(spec, ifc_path)
step_res = build_architectural_step_details(spec, JOB["details_dir"])
chk_res = run_all_arch_checks(spec, ifc_path=ifc_path)
with open(chk_path, "w", encoding="utf-8") as fc:
    json.dump(chk_res, fc, ensure_ascii=False, indent=2)

qto_res = compute_project_qto(spec, pricebook_path=JOB.get("pricebook"))
est_res = estimate_project_cost(spec, qto_res, pricebook_path=JOB.get("pricebook"))
cost_files = export_cost_deliverables(qto_res, est_res, JOB["cost_dir"])
glb_res = export_glb_and_element_map(ifc_path, spec, est_res, glb_path, map_path)

svg_files = generate_smart_svg_floorplans(spec, JOB["drawings_dir"])
dxf_files = generate_dxf_drawings(spec, JOB["drawings_dir"])
pdf_res = generate_pdf_and_png_sheets(spec, qto_res, est_res, chk_res, JOB["drawings_dir"])

som_png = os.path.join(JOB["build_dir"], "som_visual_judge.png")
vj_res = run_visual_judge(items_from_arch_spec(spec), som_png, check_connectivity=False)
vj_res["sheet_margin_issues"] = check_drawing_sheet_margins(pdf_res.get("sheet_pngs") or [])
vj_res["ok"] = vj_res["ok"] and len(vj_res["sheet_margin_issues"]) == 0
with open(os.path.join(JOB["build_dir"], "visual_judge.json"), "w", encoding="utf-8") as fvj:
    json.dump(vj_res, fvj, ensure_ascii=False, indent=2)

OUT = {
    "ifc": ifc_res,
    "step_details": step_res,
    "checks": chk_res,
    "visual_judge": vj_res,
    "areas": qto_res["areas"],
    "estimate_summary": {
        "status": est_res["estimate_status"],
        "coverage": est_res["coverage"],
        "mode_1_quick_m2_vnd": est_res["mode_1_quick_contract_m2_reference"]["quick_reference_total_vnd"],
        "mode_2_known_subtotal_vnd": est_res["mode_2_detailed_boq_summary"]["known_combined_subtotal_vnd"],
        "missing_gates_count": len(est_res["mode_2_detailed_boq_summary"]["missing_or_unapproved_items"]),
    },
    "viewer": glb_res,
    "drawings": {
        "svgs": svg_files,
        "dxfs": dxf_files,
        "pdf": pdf_res["pdf_path"],
        "sheet_pngs": pdf_res["sheet_pngs"],
    },
    "cost_files": cost_files,
}
"""
    res = _run_in_sandbox(
        code,
        {
            "spec": spec,
            "build_dir": build_dir,
            "details_dir": details_dir,
            "drawings_dir": drawings_dir,
            "cost_dir": cost_dir,
            "pricebook": pricebook_path,
        },
        backend=backend,
        timeout=600,
    )

    # Write `manifest.json` with SHA-256 checksums for every deliverable
    artifacts = []
    for root, _, fnames in os.walk(rdir):
        for fn in sorted(fnames):
            if fn == "manifest.json":
                continue
            fp = os.path.join(root, fn)
            artifacts.append({
                "rel_path": os.path.relpath(fp, rdir),
                "bytes": os.path.getsize(fp),
                "sha256": _sha256_file(fp),
            })
    manifest = {
        "project_id": spec["project_id"],
        "revision": rev,
        "spec_sha256": spec_sha256(spec),
        "all_checks_passed": res["checks"]["all_ok"],
        "gates_passed": f"{res['checks']['passed']}/{res['checks']['total']}",
        "artifacts_count": len(artifacts),
        "artifacts": artifacts,
    }
    manifest_path = os.path.join(rdir, "manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as fm:
        json.dump(manifest, fm, ensure_ascii=False, indent=2)
    res["manifest_path"] = manifest_path
    return res


def render_architectural_views(project_dir: str, rev: str = "rev1", blender_exe: str = None, samples: int = 96) -> dict:
    blender = blender_exe or viewers.blender_path()
    if not blender:
        raise RuntimeError("Blender 4.x not found on PATH / ~/.local/bin/blender.")
    _, spath = load_spec(project_dir, rev)
    rdir = os.path.abspath(rev_dir(project_dir, rev))
    renders_dir = os.path.join(rdir, "renders")
    blend_out = os.path.join(rdir, "build", "architecture_studio.blend")
    script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "blender_arch.py")

    cmd = [blender, "-b", "--factory-startup", "--python", script_path, "--", spath, renders_dir, blend_out, str(int(samples))]
    r = subprocess.run(cmd, capture_output=True, timeout=900, **NOWIN)
    out_txt = (r.stdout + r.stderr).decode("utf-8", "replace")
    if r.returncode != 0 or "ARCH_RENDERS_OK:" not in out_txt:
        raise RuntimeError(f"Blender architectural render failed (rc={r.returncode}):\n{out_txt[-1200:]}")
    marker = out_txt.split("ARCH_RENDERS_OK:", 1)[1].strip().splitlines()[0].strip()
    files = json.loads(marker)
    return {"renders": files, "blend": blend_out}


def patch_and_diff(project_dir: str, from_rev: str, to_rev: str, patch: dict, pricebook_path: str = None, backend: str = "auto") -> dict:
    spec_a, _ = load_spec(project_dir, from_rev)
    spec_b = apply_spec_patch(spec_a, patch)
    to_dir = os.path.join(project_dir, "revisions", to_rev)
    os.makedirs(to_dir, exist_ok=True)
    with open(os.path.join(to_dir, "design_spec.json"), "w", encoding="utf-8") as f:
        json.dump(spec_b, f, ensure_ascii=False, indent=2)

    code = (
        "from cadfabric.arch.cost_vn import diff_revisions\n"
        "OUT = diff_revisions(JOB['spec_a'], JOB['spec_b'], pricebook_path=JOB.get('pricebook'))\n"
    )
    diff = _run_in_sandbox(code, {"spec_a": spec_a, "spec_b": spec_b, "pricebook": pricebook_path}, backend=backend)
    diffs_dir = os.path.join(project_dir, "diffs")
    os.makedirs(diffs_dir, exist_ok=True)
    diff_path = os.path.join(diffs_dir, f"{from_rev}_vs_{to_rev}.json")
    with open(diff_path, "w", encoding="utf-8") as fd:
        json.dump(diff, fd, ensure_ascii=False, indent=2)
    diff["diff_file"] = diff_path
    return diff

