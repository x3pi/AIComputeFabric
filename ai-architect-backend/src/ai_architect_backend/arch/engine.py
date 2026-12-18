"""Orchestrator for `cadfabric arch` projects (runs deterministic kernel inside `.venv-arch` / `cadfabric-arch` sandbox)."""
from .. import tunables as _tn
import hashlib
import json
import os
import subprocess
from .. import config as _cf_config, viewers
from ..process_env import NOWIN
from . import sandbox as arch_sandbox
from .flow_record import recorded
from .elec_router import route_building_electrical
from .hvac_router import route_building_hvac
from .mep_router import route_building_mep
from .spec_schema import apply_spec_patch, is_golden_demo_fixture, mirror_lot, propagate_spec, spec_sha256, validate_design_spec
from .struct_builder import ensure_structural_framing
from .struct_presize import presize_structure
from .struct_detailing import compute_structural_detailing, export_structural_handoff_package
from .life_safety import apply_life_safety_provisions
from .subsystems import synthesize_all_subsystems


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


def latest_and_next_rev(project_dir: str) -> tuple[str, str]:
    """Discover the highest existing `rev<N>` under `<project_dir>/revisions/` and return `(latest_rev, next_rev)`."""
    import re

    revs_root = os.path.join(project_dir, "revisions")
    nums = []
    if os.path.isdir(revs_root):
        for fn in os.listdir(revs_root):
            m = re.match(r"^rev(\d+)$", fn)
            if m and os.path.isfile(os.path.join(revs_root, fn, "design_spec.json")):
                nums.append(int(m.group(1)))
    if not nums:
        return "rev1", "rev2"
    mx = max(nums)
    return f"rev{mx}", f"rev{mx + 1}"


REQUIRED_APPROVAL_ROLES = ("architect", "structural", "mep", "qs")
# process sign-offs that do not gate construction release (design_process.SIGN_ROLE)
OPTIONAL_APPROVAL_ROLES = ("client", "fire", "qa_internal", "project_director", "bim")
FORBIDDEN_AI_APPROVERS = {"ai", "llm", "qwen", "claude", "codex", "gpt", "gemini", "antigravity", "cadfabric", "bot"}


def record_role_approval(project_dir: str, rev: str, role: str, approver_name: str, license_id: str = "", note: str = "") -> dict:
    """Record a human professional sign-off (`architect`, `structural`, `mep`, `qs`) bound to `spec_sha256`."""
    import time

    role_norm = str(role or "").strip().lower()
    if role_norm not in REQUIRED_APPROVAL_ROLES + OPTIONAL_APPROVAL_ROLES:
        raise ValueError(f"Invalid approval role {role!r}; must be one of {REQUIRED_APPROVAL_ROLES + OPTIONAL_APPROVAL_ROLES}")
    who = str(approver_name or "").strip()
    if len(who) < 3 or who.lower() in FORBIDDEN_AI_APPROVERS or any(tok in FORBIDDEN_AI_APPROVERS for tok in who.lower().split()):
        raise ValueError("AI cannot sign off engineering approvals; provide a real licensed human professional name.")

    spec, _ = load_spec(project_dir, rev)
    cur_hash = spec_sha256(spec)
    rdir = os.path.abspath(rev_dir(project_dir, rev))
    ap_path = os.path.join(rdir, "approvals.json")
    data = {"project_id": spec["project_id"], "revision": rev, "approvals": {}}
    if os.path.isfile(ap_path):
        try:
            with open(ap_path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            pass

    data.setdefault("approvals", {})[role_norm] = {
        "role": role_norm,
        "approver_name": who,
        "license_id": str(license_id or "").strip(),
        "spec_sha256": cur_hash,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "note": str(note or "").strip(),
    }
    valid_roles = [
        r for r in REQUIRED_APPROVAL_ROLES
        if (data["approvals"].get(r) or {}).get("spec_sha256") == cur_hash
    ]
    data["current_spec_sha256"] = cur_hash
    data["valid_signed_roles"] = valid_roles
    data["missing_roles"] = [r for r in REQUIRED_APPROVAL_ROLES if r not in valid_roles]
    data["is_construction_released"] = len(valid_roles) == len(REQUIRED_APPROVAL_ROLES)
    with open(ap_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return data


def load_spec(project_dir: str, rev: str = "rev1") -> tuple[dict, str]:
    rdir = rev_dir(project_dir, rev)
    for name in ("design_spec.json", "demo.json", "spec.json"):
        p = os.path.join(rdir, name)
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                raw = json.load(f)
            if not is_golden_demo_fixture(raw):
                if isinstance(raw.get("interior_studio"), dict) and raw["interior_studio"].get("enabled") and not raw.get("interior_elements"):
                    from .interior_studio import synthesize_interior_studio
                    raw = synthesize_interior_studio(raw, style_id=raw["interior_studio"].get("style_id", ""))
                raw = propagate_spec(raw)
                raw = ensure_structural_framing(raw)
                raw = presize_structure(raw)  # load-based column/beam/slab/footing sizes (was a fixed 200x300)
                raw = compute_structural_detailing(raw)  # TCVN 5574:2018 preliminary rebar detailing (Null != 0 preserved)
                raw = apply_life_safety_provisions(raw)  # high-rise stairs/fire lift/sprinkler + WC by occupant load
                raw = route_building_mep(raw)
                raw = route_building_electrical(raw)
                raw = route_building_hvac(raw)
                raw = synthesize_all_subsystems(raw)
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
        rc2, raw_json = box.run(["python3", "-c", "print(open('job_output.json', encoding='utf-8').read())"], timeout=_tn.get("arch.engine.run_in_sandbox.timeout_s"))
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


def project_pricebook(project_dir: str, pricebook_path: str = None):
    """Explicit --pricebook wins; else the office pricebook merged with the project's own `pricebook.json` (project prices win per code)."""
    if pricebook_path:
        return pricebook_path
    from . import pricebook_io
    eff = pricebook_io.write_effective(project_dir)          # office book (if any) + the project's own prices on top
    if eff:
        return eff
    p = os.path.join(os.path.abspath(project_dir), "pricebook.json")
    return p if os.path.isfile(p) else None


def run_qto_and_estimate(project_dir: str, rev: str = "rev1", pricebook_path: str = None, backend: str = "auto") -> dict:
    pricebook_path = project_pricebook(project_dir, pricebook_path)
    spec, _ = load_spec(project_dir, rev)
    rdir = os.path.abspath(rev_dir(project_dir, rev))
    cost_dir = os.path.join(rdir, "cost")
    code = (
        "from ai_architect_backend.arch.qto_engine import compute_project_qto\n"
        "from ai_architect_backend.arch.cost_vn import estimate_project_cost, export_cost_deliverables\n"
        "from ai_architect_backend.arch.spec_schema import is_golden_demo_fixture\n"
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


@recorded("build", "rev1")
def build_full_bim_package(project_dir: str, rev: str = "rev1", mirror: bool = False, pricebook_path: str = None, backend: str = "auto", progress_cb=None, progress_file: str = None) -> dict:
    """Compile `DesignSpec` -> `IFC4` + `STEP` details + 6 Gates (`A1..A6`) + `QTO/BOQ` + `GLB` + `Smart SVG / DXF / PDF` + `manifest.json`."""
    if callable(progress_cb):
        progress_cb("validate", 35, "Đang kiểm tra thiết kế và chuẩn bị dựng hồ sơ…")
    pricebook_path = project_pricebook(project_dir, pricebook_path)
    spec, spath = load_spec(project_dir, rev)
    if mirror:
        spec = mirror_lot(spec)
    from . import data_needs, party_walls
    ctx = data_needs.load_context(project_dir) or {}
    blocks = ctx.get("blocks") or ((spec.get("site_context") or {}).get("blocks") if isinstance(spec.get("site_context"), dict) else None) or []
    if blocks:
        party_walls.drop_party_wall_openings(spec, blocks)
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
from ai_architect_backend.arch.ifc_builder import compile_ifc4
from ai_architect_backend.arch.detail_brep import build_architectural_step_details
from ai_architect_backend.arch.arch_checks import run_all_arch_checks
from ai_architect_backend.arch.qto_engine import compute_project_qto
from ai_architect_backend.arch.cost_vn import estimate_project_cost, export_cost_deliverables
from ai_architect_backend.arch.openbim_handover import export_cobie_xlsx, export_bcfzip, export_technical_submittal_pdf
from ai_architect_backend.arch.struct_detailing import export_structural_handoff_package
from ai_architect_backend.arch.viewer_bridge import export_glb_and_element_map
from ai_architect_backend.arch.drawings_2d import generate_smart_svg_floorplans, generate_dxf_drawings, generate_pdf_and_png_sheets
from ai_architect_backend.arch.stage_scorecard import write_stage_scorecard
from ai_architect_backend.arch.elevations_2d import generate_elevation_section_set
from ai_architect_backend.arch.egress_2d import generate_egress_sheet
from ai_architect_backend.visual_judge import items_from_arch_spec, run_visual_judge, check_drawing_sheet_margins

spec = JOB["spec"]
spec["revision"] = JOB.get("revision", "rev1")
os.makedirs(JOB["build_dir"], exist_ok=True)
ifc_path = os.path.join(JOB["build_dir"], "design.ifc")
glb_path = os.path.join(JOB["build_dir"], "building.glb")
map_path = os.path.join(JOB["build_dir"], "element_map.json")
chk_path = os.path.join(JOB["build_dir"], "check_report.json")

def _emit_prog(stage, pct, msg):
    pf = JOB.get("progress_file")
    if not pf:
        return
    try:
        import time as _tm
        tmp = pf + ".tmp"
        with open(tmp, "w", encoding="utf-8") as _fp:
            json.dump({"active": True, "stage": stage, "pct": int(pct), "message": msg, "rev": JOB.get("revision", ""), "error": "", "updated_at": round(_tm.time(), 2)}, _fp, ensure_ascii=False)
        os.replace(tmp, pf)
    except OSError:
        pass

_emit_prog("ifc", 45, "Đang biên dịch mô hình IFC4…")
ifc_res = compile_ifc4(spec, ifc_path)
_emit_prog("details", 58, "Đang tạo chi tiết STEP và kiểm tra cổng quy chuẩn…")
step_res = build_architectural_step_details(spec, JOB["details_dir"])
chk_res = run_all_arch_checks(spec, ifc_path=ifc_path)
with open(chk_path, "w", encoding="utf-8") as fc:
    json.dump(chk_res, fc, ensure_ascii=False, indent=2)

# WC core too small for the occupant load: write a checked SpecPatch proposal for the lead architect (never applied here)
if (spec.get("life_safety_strategy") or {}).get("wc_shortfall"):
    from ai_architect_backend.arch.life_safety import propose_wc_core_expansion
    wc_prop = propose_wc_core_expansion(spec)
    with open(os.path.join(JOB["build_dir"], "de_xuat_mo_rong_wc.json"), "w", encoding="utf-8") as fw:
        json.dump(wc_prop, fw, ensure_ascii=False, indent=2)
    if wc_prop["operations"]:
        with open(os.path.join(JOB["build_dir"], "de_xuat_mo_rong_wc_patch.json"), "w", encoding="utf-8") as fw:
            json.dump({"operations": wc_prop["operations"]}, fw, ensure_ascii=False, indent=2)

_emit_prog("qto", 68, "Đang bóc khối lượng và tính dự toán…")
qto_res = compute_project_qto(spec, pricebook_path=JOB.get("pricebook"))
est_res = estimate_project_cost(spec, qto_res, pricebook_path=JOB.get("pricebook"))
cost_files = export_cost_deliverables(qto_res, est_res, JOB["cost_dir"])
export_cobie_xlsx(spec, qto_res, os.path.join(JOB["cost_dir"], "COBie_Handover.xlsx"))
export_technical_submittal_pdf(spec, qto_res, chk_res, os.path.join(JOB["cost_dir"], "Thuyet_Minh_Ky_Thuat_va_Submittal.pdf"))
export_structural_handoff_package(spec, os.path.join(JOB["build_dir"], "structure_handoff"))
_emit_prog("glb", 78, "Đang xuất mô hình 3D GLB cho trình xem…")
glb_res = export_glb_and_element_map(ifc_path, spec, est_res, glb_path, map_path)

# Export unified `issues.json` per AI-House-BIM Section 07 & 08
from ai_architect_backend.arch.spec_schema import validate_design_spec
unified_issues = list(validate_design_spec(spec))
for g_res in chk_res.get("results", []):
    for iss_txt in g_res.get("issues", []):
        unified_issues.append({"code": g_res["gate"].upper(), "severity": "ERROR", "field": g_res["gate"], "message": iss_txt})
for miss_it in est_res["mode_2_detailed_boq_summary"]["missing_or_unapproved_items"]:
    unified_issues.append({
        "code": "MISSING_MANDATORY_ENGINEERING_DATA",
        "severity": "BLOCKED",
        "field": miss_it["element_id"],
        "work_code": miss_it["work_code"],
        "message": miss_it["description"],
    })
issues_path = os.path.join(JOB["build_dir"], "issues.json")
with open(issues_path, "w", encoding="utf-8") as fi:
    json.dump({"project_id": spec["project_id"], "issues_count": len(unified_issues), "issues": unified_issues}, fi, ensure_ascii=False, indent=2)
export_bcfzip(unified_issues, spec, os.path.join(JOB["build_dir"], "QA_Issues.bcfzip"))

_emit_prog("drawings", 88, "Đang xuất bản vẽ 2D SVG / DXF / PDF…")
svg_files = generate_smart_svg_floorplans(spec, JOB["drawings_dir"])
# Gate X2: the plan drawings show the same treads / landings as the built geometry
from ai_architect_backend.arch.model_consistency import expected_inventory, svg_compare, svg_inventory
from ai_architect_backend.arch.lib_store import load_catalog as _lc_x2
x2_issues = svg_compare(expected_inventory(spec, _lc_x2()["items"]), svg_inventory(svg_files))
chk_res["results"].append({"gate": "X2_model_consistency_plans", "title": "Bản vẽ mặt bằng = hình học dựng (bậc, chiếu nghỉ)",
                           "ok": not x2_issues, "issues": x2_issues,
                           "summary": "Mặt bằng khớp hình học dựng" if not x2_issues else "; ".join(x2_issues[:4])})
chk_res["passed"] = sum(1 for r in chk_res["results"] if r["ok"])
chk_res["total"] = len(chk_res["results"])
chk_res["all_ok"] = chk_res["passed"] == chk_res["total"]
with open(chk_path, "w", encoding="utf-8") as fc:
    json.dump(chk_res, fc, ensure_ascii=False, indent=2)
dxf_files = generate_dxf_drawings(spec, JOB["drawings_dir"])
pdf_res = generate_pdf_and_png_sheets(spec, qto_res, est_res, chk_res, JOB["drawings_dir"])
elev_res = generate_elevation_section_set(spec, JOB["drawings_dir"], ifc_path)          # 4 elevations + transverse sections, tied to the same spec
egress_res = generate_egress_sheet(spec, JOB["drawings_dir"])                   # PC-01 preliminary escape diagram (no limit invented)

som_png = os.path.join(JOB["build_dir"], "som_visual_judge.png")
vj_res = run_visual_judge(items_from_arch_spec(spec), som_png, check_connectivity=False)
vj_res["sheet_margin_issues"] = check_drawing_sheet_margins(pdf_res.get("sheet_pngs") or [])
vj_res["ok"] = vj_res["ok"] and len(vj_res["sheet_margin_issues"]) == 0
with open(os.path.join(JOB["build_dir"], "visual_judge.json"), "w", encoding="utf-8") as fvj:
    json.dump(vj_res, fvj, ensure_ascii=False, indent=2)

sc_res = write_stage_scorecard(
    JOB["rev_dir"], spec, chk_res, qto_res, est_res,
    visual_judge=vj_res, revision=JOB.get("revision", "rev1"),
)

OUT = {
    "ifc": ifc_res,
    "step_details": step_res,
    "checks": chk_res,
    "visual_judge": vj_res,
    "stage_scorecard": {
        "overall_score_100": sc_res["scorecard"]["overall_score_100"],
        "overall_status": sc_res["scorecard"]["overall_status"],
        "json_path": sc_res["json_path"],
        "markdown_path": sc_res["markdown_path"],
    },
    "areas": qto_res["areas"],
    "estimate_summary": {
        "status": est_res["estimate_status"],
        "coverage": est_res["coverage"],
        "mode_1_quick_m2_vnd": est_res["mode_1_quick_contract_m2_reference"]["quick_reference_total_vnd"],
        "mode_2_known_subtotal_vnd": est_res["mode_2_detailed_boq_summary"]["known_combined_subtotal_vnd"],
        "missing_gates_count": len(est_res["mode_2_detailed_boq_summary"]["missing_or_unapproved_items"]),
        "material_tiers": est_res.get("material_tiers_comparison", []),
    },
    "viewer": glb_res,
    "drawings": {
        "svgs": svg_files,
        "dxfs": dxf_files + [f for f in elev_res["files"] if f.endswith(".dxf")],
        "elevation_check": elev_res["check"],
        "egress_check": egress_res["report"],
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
            "revision": rev,
            "rev_dir": rdir,
            "build_dir": build_dir,
            "details_dir": details_dir,
            "drawings_dir": drawings_dir,
            "cost_dir": cost_dir,
            "pricebook": pricebook_path,
            "progress_file": os.path.abspath(progress_file) if progress_file else "",
        },
        backend=backend,
        timeout=_tn.get("arch.engine.build_full_bim_package.timeout_s"),
    )
    if callable(progress_cb):
        progress_cb("manifest", 96, "Đang niêm phong manifest phiên bản mới…")

    # Write `manifest.json` with SHA-256 checksums, explicit `not_generated` registry & role `approvals` status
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
    not_generated = []
    if not res["cost_files"].get("bbs_csv"):
        not_generated.append({
            "rel_path": "cost/bbs.csv",
            "status": "NOT_GENERATED",
            "reason": "MISSING_ENGINEER_APPROVED_BBS (Null != 0 enforced; no fake placeholder file created)",
        })
    ap_file = os.path.join(rdir, "approvals.json")
    cur_hash = spec_sha256(spec)
    ap_state = {"valid_signed_roles": [], "missing_roles": list(REQUIRED_APPROVAL_ROLES), "is_construction_released": False}
    if os.path.isfile(ap_file):
        try:
            with open(ap_file, encoding="utf-8") as af:
                ap_raw = json.load(af)
            valid_r = [r for r in REQUIRED_APPROVAL_ROLES if (ap_raw.get("approvals", {}).get(r) or {}).get("spec_sha256") == cur_hash]
            ap_state = {
                "valid_signed_roles": valid_r,
                "missing_roles": [r for r in REQUIRED_APPROVAL_ROLES if r not in valid_r],
                "is_construction_released": len(valid_r) == len(REQUIRED_APPROVAL_ROLES),
            }
        except (OSError, ValueError):
            pass

    manifest = {
        "project_id": spec["project_id"],
        "revision": rev,
        "manifest_version": "0.29.0",
        "cadfabric_version": __import__("ai_architect_backend").__version__,
        "spec_sha256": cur_hash,
        "all_checks_passed": res["checks"]["all_ok"],
        "gates_passed": f"{res['checks']['passed']}/{res['checks']['total']}",
        "release_stage": "CONSTRUCTION_APPROVED" if (ap_state["is_construction_released"] and res["estimate_summary"]["missing_gates_count"] == 0) else "TECHNICAL_PROPOSAL_NOT_FOR_CONSTRUCTION",
        "approvals": ap_state,
        "artifacts_count": len(artifacts),
        "artifacts": artifacts,
        "not_generated": not_generated,
    }
    manifest_path = os.path.join(rdir, "manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as fm:
        json.dump(manifest, fm, ensure_ascii=False, indent=2)
    res["manifest_path"] = manifest_path
    from . import practice_learning
    practice_learning.log_event(project_dir, "build", {"rev": rev, "spec_sha256": cur_hash,
                                                       "failed_gates": practice_learning.gate_failures((res.get("checks") or {}).get("results"))})
    return res


@recorded("scorecard", "rev1")
def generate_project_scorecard(project_dir: str, rev: str = "rev1", pricebook_path: str = None, backend: str = "auto") -> dict:
    """Compute/refresh the 8-Stage Architectural Audit Scorecard (`S1–S8`) for an existing revision."""
    pricebook_path = project_pricebook(project_dir, pricebook_path)
    spec, _ = load_spec(project_dir, rev)
    rdir = os.path.abspath(rev_dir(project_dir, rev))
    chk_p = os.path.join(rdir, "build", "check_report.json")
    est_p = os.path.join(rdir, "cost", "estimate.json")
    vj_p = os.path.join(rdir, "build", "visual_judge.json")
    chk_res = None
    if os.path.isfile(chk_p):
        with open(chk_p, encoding="utf-8") as cf:
            chk_res = json.load(cf)
    est_raw = None
    if os.path.isfile(est_p):
        with open(est_p, encoding="utf-8") as ef:
            est_raw = json.load(ef)
    vj_res = {}
    if os.path.isfile(vj_p):
        with open(vj_p, encoding="utf-8") as vf:
            vj_res = json.load(vf)
    # Always compute inside the arch sandbox: the host CLI venv has no shapely/ifcopenshell,
    # so importing qto_engine in-process crashed `cadfabric arch scorecard` after every build.
    code = (
        "from ai_architect_backend.arch.arch_checks import run_all_arch_checks\n"
        "from ai_architect_backend.arch.qto_engine import compute_project_qto\n"
        "from ai_architect_backend.arch.cost_vn import estimate_project_cost\n"
        "from ai_architect_backend.arch.stage_scorecard import write_stage_scorecard\n"
        "spec = JOB['spec']\n"
        "chk = JOB['chk'] or run_all_arch_checks(spec, ifc_path=None)\n"
        "qto = compute_project_qto(spec, pricebook_path=JOB.get('pricebook'))\n"
        "est = JOB['est'] or estimate_project_cost(spec, qto, pricebook_path=JOB.get('pricebook'))\n"
        "OUT = write_stage_scorecard(JOB['rev_dir'], spec, chk, qto, est, visual_judge=JOB['vj'], revision=JOB['rev'])\n"
    )
    return _run_in_sandbox(
        code,
        {"spec": spec, "chk": chk_res, "est": est_raw, "vj": vj_res, "rev_dir": rdir, "rev": rev, "pricebook": pricebook_path},
        backend=backend,
    )


def _resolve_blender(blender_exe: str = None) -> str:
    if blender_exe and os.path.isfile(blender_exe):
        return blender_exe
    cfg_b = _cf_config.load().get("blender")
    if cfg_b and os.path.isfile(str(cfg_b)):
        return str(cfg_b)
    b = viewers.blender_path()
    if b:
        return b
    raise RuntimeError("Blender 4.x not found in config.json or PATH.")


@recorded("render", "rev1")
def render_architectural_views(project_dir: str, rev: str = "rev1", blender_exe: str = None, samples: int = 96) -> dict:
    blender = _resolve_blender(blender_exe)
    _, spath = load_spec(project_dir, rev)
    rdir = os.path.abspath(rev_dir(project_dir, rev))
    renders_dir = os.path.join(rdir, "renders")
    blend_out = os.path.join(rdir, "build", "architecture_studio.blend")
    script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "blender_arch.py")
    # main interior view chosen from the programme (use-based name + camera), handed to Blender in a render copy
    from .render_views import main_interior_view
    with open(spath, encoding="utf-8") as f:
        spec_r = json.load(f)
    spec_r["main_interior_view"] = main_interior_view(spec_r)
    from .lib_store import render_spec_extras
    spec_r.update(render_spec_extras(spec_r))
    os.makedirs(os.path.join(rdir, "build"), exist_ok=True)
    spath = os.path.join(rdir, "build", "_render_spec.json")
    with open(spath, "w", encoding="utf-8") as f:
        json.dump(spec_r, f, ensure_ascii=False)

    cmd = [blender, "-b", "--factory-startup", "--python", script_path, "--", spath, renders_dir, blend_out, str(int(samples))]
    from ..proc import oom_first
    r = subprocess.run(oom_first(cmd), capture_output=True, timeout=_tn.get("arch.engine.render_architectural_views.timeout_s"), **NOWIN)
    out_txt = (r.stdout + r.stderr).decode("utf-8", "replace")
    if r.returncode != 0 or "ARCH_RENDERS_OK:" not in out_txt:
        raise RuntimeError(f"Blender architectural render failed (rc={r.returncode}):\n{out_txt[-1200:]}")
    marker = out_txt.split("ARCH_RENDERS_OK:", 1)[1].strip().splitlines()[0].strip()
    files = json.loads(marker)
    # provenance stamp: which design these quick renders were drawn from (checked by `package`)
    # Gate X3: the 3D model the pictures were rendered from = the built geometry (stairs, real chairs)
    from .lib_store import load_catalog
    from .model_consistency import compare_inventory, expected_inventory
    inv_p = os.path.join(rdir, "build", "model_inventory_blender.json")
    if os.path.isfile(inv_p) and os.path.getmtime(inv_p) >= os.path.getmtime(spath) - 1:
        with open(inv_p, encoding="utf-8") as f:
            x3_issues = compare_inventory(expected_inventory(spec_r, load_catalog()["items"]), json.load(f), "mô hình 3D")
    else:
        x3_issues = ["mô hình 3D: không đo được kiểm kê (model_inventory_blender.json thiếu/cũ)"]
    stamp = {"kind": "quick_render", "design_spec_sha256": _sha256_file(os.path.join(rdir, "design_spec.json")),
             "design_ifc_sha256": _sha256_file(os.path.join(rdir, "build", "design.ifc")) if os.path.isfile(os.path.join(rdir, "build", "design.ifc")) else None,
             "files": sorted(os.path.basename(f) for f in files),
             "model_consistency_issues": x3_issues}
    with open(os.path.join(renders_dir, "render_stamp.json"), "w", encoding="utf-8") as f:
        json.dump(stamp, f, ensure_ascii=False, indent=2)
    full_glb = os.path.join(rdir, "build", "building_visual_full.glb")
    return {"renders": files, "blend": blend_out, "full_visual_glb": full_glb if os.path.isfile(full_glb) else None,
            "model_consistency_issues": x3_issues}


def render_architectural_video(
    project_dir: str,
    rev: str = "rev1",
    out_mp4: str = None,
    samples: int = 24,
    frames_per_act: int = 60,
    blender_exe: str = None,
) -> dict:
    """Render 4-act 24fps Cycles OptiX architectural video and stitch via ffmpeg xfade H.264."""
    import shutil

    blender = _resolve_blender(blender_exe)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("`ffmpeg` not found on PATH.")
    _, spath = load_spec(project_dir, rev)
    rdir = os.path.abspath(rev_dir(project_dir, rev))
    blend_file = os.path.join(rdir, "build", "architecture_studio.blend")
    # one private frames dir per run: two concurrent video jobs on the same revision used to share
    # build/video_frames, and the first to finish deleted the other's frames before ffmpeg ran
    import tempfile
    os.makedirs(os.path.join(rdir, "build"), exist_ok=True)
    frames_dir = tempfile.mkdtemp(prefix="video_frames_", dir=os.path.join(rdir, "build"))
    os.makedirs(frames_dir, exist_ok=True)

    script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "blender_arch_video.py")
    cmd = [blender, "-b"]
    if os.path.isfile(blend_file):
        cmd.append(blend_file)
    else:
        cmd.append("--factory-startup")
    cmd.extend(["--python", script_path, "--", spath, frames_dir, str(int(samples)), str(int(frames_per_act))])

    from ..proc import oom_first
    r = subprocess.run(oom_first(cmd), capture_output=True, timeout=_tn.get("arch.engine.render_architectural_video_2.timeout_s"), **NOWIN)
    out_txt = (r.stdout + r.stderr).decode("utf-8", "replace")
    if r.returncode != 0 or "ARCH_VIDEO_ACTS_OK:" not in out_txt:
        raise RuntimeError(f"Blender architectural video failed (rc={r.returncode}):\n{out_txt[-1200:]}")
    act_dirs = json.loads(out_txt.split("ARCH_VIDEO_ACTS_OK:", 1)[1].strip().splitlines()[0].strip())

    mp4_path = out_mp4 or os.path.join(rdir, "renders", "Video_3D_Kien_Truc_Full.mp4")
    os.makedirs(os.path.dirname(os.path.abspath(mp4_path)), exist_ok=True)

    act_dur = float(frames_per_act) / 24.0
    fade_d = min(0.375, act_dur * 0.2)
    off1 = round(act_dur - fade_d, 4)
    off2 = round(2.0 * act_dur - 2.0 * fade_d, 4)
    off3 = round(3.0 * act_dur - 3.0 * fade_d, 4)

    ff_cmd = [
        ffmpeg, "-y",
        "-framerate", "24", "-i", os.path.join(act_dirs[0], "f_%04d.png"),
        "-framerate", "24", "-i", os.path.join(act_dirs[1], "f_%04d.png"),
        "-framerate", "24", "-i", os.path.join(act_dirs[2], "f_%04d.png"),
        "-framerate", "24", "-i", os.path.join(act_dirs[3], "f_%04d.png"),
        "-filter_complex",
        f"[0:v][1:v]xfade=transition=fade:duration={fade_d}:offset={off1}[v01];"
        f"[v01][2:v]xfade=transition=fade:duration={fade_d}:offset={off2}[v012];"
        f"[v012][3:v]xfade=transition=fade:duration={fade_d}:offset={off3}[vout]",
        "-map", "[vout]",
        "-c:v", "libx264",
        "-preset", "slow",
        "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        mp4_path,
    ]
    rf = subprocess.run(ff_cmd, capture_output=True, timeout=_tn.get("arch.engine.render_architectural_video.timeout_s"), **NOWIN)
    if rf.returncode != 0:
        raise RuntimeError("ffmpeg encode failed:\n" + (rf.stdout + rf.stderr).decode("utf-8", "replace")[-800:])

    shutil.rmtree(frames_dir, ignore_errors=True)
    return {
        "mp4_path": mp4_path,
        "size_bytes": os.path.getsize(mp4_path),
        "total_rendered_frames": int(frames_per_act) * 4,
        "duration_sec": round(4.0 * act_dur - 3.0 * fade_d, 2),
    }


def render_provenance(rdir: str) -> dict:
    """Which render set provably shows THIS revision's current design (hash evidence, no timestamps):
    - build is current: design_spec.json now == the one hashed into manifest.json at build time;
    - ArchViz stills: archviz/reports/baseline.json hashed the same engineering files (IFC, drawings, BOQ) as now;
    - quick renders: renders/render_stamp.json hashed the same design_spec.json + design.ifc as now.
    Anything without matching evidence is not delivered as a picture of the design."""
    def _sha(p):
        return _sha256_file(p) if os.path.isfile(p) else None
    out = {"build_current": False, "archviz": {"ok": False}, "quick": {"ok": False}, "reasons": []}
    cur_spec = _sha(os.path.join(rdir, "design_spec.json"))
    man_p = os.path.join(rdir, "manifest.json")
    man = json.load(open(man_p, encoding="utf-8")) if os.path.isfile(man_p) else {}
    built_spec = next((a.get("sha256") for a in man.get("artifacts") or [] if a.get("rel_path") == "design_spec.json"), None)
    out["build_current"] = bool(cur_spec and built_spec == cur_spec)
    if not out["build_current"]:
        out["reasons"].append("design_spec.json đã đổi sau lần build (hoặc thiếu manifest.json): chạy lại build")
    cur_ifc = _sha(os.path.join(rdir, "build", "design.ifc"))
    base_p = os.path.join(rdir, "archviz", "reports", "baseline.json")
    final_dir = os.path.join(rdir, "archviz", "renders", "final")
    if os.path.isfile(base_p) and os.path.isdir(final_dir):
        from .archviz.pipeline import _collect_engineering_hashes
        rec = (json.load(open(base_p, encoding="utf-8")).get("engineering_sha256") or {})
        now = _collect_engineering_hashes(rdir)
        stale = sorted(k for k in set(rec) | set(now) if rec.get(k) != now.get(k))
        # G14: the ArchViz scene was measured equal to the built geometry (stairs, real chairs)
        qa_p = os.path.join(rdir, "archviz", "reports", "qa_report.json")
        g14 = next((g for g in ((json.load(open(qa_p, encoding="utf-8")).get("gates") or {}).get("gates") or [])
                    if g.get("gate") == "G14_model_consistency"), None) if os.path.isfile(qa_p) else None
        g14_ok = bool(g14 and g14.get("status") == "PASS")
        out["archviz"] = {"ok": out["build_current"] and bool(rec) and not stale and "design.ifc" in rec and g14_ok, "stale_files": stale,
                          "g14_model_consistency": (g14 or {}).get("status", "MISSING"),
                          "dir": final_dir, "files": sorted(f for f in os.listdir(final_dir) if f.endswith(".png"))}
        if stale:
            out["reasons"].append("ảnh ArchViz dựng từ bản build cũ (khác: " + ", ".join(stale[:5]) + "): chạy lại archviz")
        if not g14_ok:
            out["reasons"].append("ảnh ArchViz chưa được chứng minh dựng từ đúng hình học (G14 " + (g14 or {}).get("status", "chưa chạy")
                                  + "): chạy lại archviz")
    st_p = os.path.join(rdir, "renders", "render_stamp.json")
    if os.path.isfile(st_p):
        st = json.load(open(st_p, encoding="utf-8"))
        mc = st.get("model_consistency_issues")
        ok = out["build_current"] and st.get("design_spec_sha256") == cur_spec and st.get("design_ifc_sha256") == cur_ifc and mc == []
        out["quick"] = {"ok": ok, "dir": os.path.join(rdir, "renders"), "files": [f for f in st.get("files") or []
                                                                                 if os.path.isfile(os.path.join(rdir, "renders", f))]}
        if not ok:
            out["reasons"].append("ảnh dựng nhanh (render) không khớp thiết kế hiện tại: chạy lại render"
                                  + (" — mô hình 3D lệch hình học dựng: " + "; ".join(mc[:3]) if mc else ""))
    elif os.path.isdir(os.path.join(rdir, "renders")):
        out["reasons"].append("ảnh dựng nhanh không có dấu nguồn gốc render_stamp.json (bản cũ): chạy lại render")
    return out


def collect_sovereign_handover_entries(project_dir: str, rev: str = "rev1") -> list[tuple[str, str]]:
    """Collect finished architectural/interior renders and client reference images for construction handover ZIP."""
    rdir = os.path.abspath(rev_dir(project_dir, rev))
    pdir = os.path.abspath(project_dir)
    out: list[tuple[str, str]] = []

    sov_rdir = os.path.join(rdir, "sovereign_studio", "renders")
    if os.path.isdir(sov_rdir):
        for fn in sorted(os.listdir(sov_rdir)):
            fl = fn.lower()
            if not fl.endswith((".png", ".jpg", ".jpeg", ".webp", ".mp4")):
                continue
            # Only final presentation renders/video (no internal AI progression/comparison/suggestion matrices)
            if fl.startswith(("0", "final_")) and "progression" not in fl and "comparison" not in fl and "before_vs_after" not in fl:
                fp = os.path.join(sov_rdir, fn)
                if os.path.isfile(fp):
                    out.append((fp, f"05_Anh_Phoi_Canh_Render/{fn}"))

    inputs_dir = os.path.join(pdir, "inputs")
    if os.path.isdir(inputs_dir):
        for fn in sorted(os.listdir(inputs_dir)):
            fl = fn.lower()
            fp = os.path.join(inputs_dir, fn)
            if os.path.isfile(fp) and fl.endswith((".jpg", ".jpeg", ".png", ".webp")):
                out.append((fp, f"07_Anh_Tham_Chieu_Chu_Dau_Tu/{fn}"))
    return out


@recorded("package", "rev1")
def package_handover_zip(project_dir: str, rev: str = "rev1", out_zip: str = None) -> dict:
    """Deterministically package only construction & design deliverables (PDF/DXF/IFC4/GLB/BLEND/BOQ/Renders) into ZIP."""
    import zipfile

    rdir = os.path.abspath(rev_dir(project_dir, rev))
    zip_path = out_zip or os.path.join(os.path.abspath(project_dir), f"Ho_So_Ban_Giao_{rev}_Full.zip")
    spec = {}
    try:
        spec, _ = load_spec(project_dir, rev)
    except Exception:
        spec = {}
    has_stairs = bool(spec.get("stairs"))

    full_glb = next(
        (
            cand
            for cand in (
                os.path.join(rdir, "sovereign_studio", "sovereign_scene.glb"),
                os.path.join(rdir, "build", "building_visual_full.glb"),
                os.path.join(rdir, "build", "nha_hang_3d_day_du.glb"),
                os.path.join(rdir, "ai_architect", "building_standalone.glb"),
            )
            if os.path.isfile(cand)
        ),
        os.path.join(rdir, "build", "building_visual_full.glb"),
    )
    blend_src = next(
        (
            cand
            for cand in (
                os.path.join(rdir, "sovereign_studio", "scene.blend"),
                os.path.join(rdir, "build", "architecture_studio.blend"),
            )
            if os.path.isfile(cand)
        ),
        os.path.join(rdir, "sovereign_studio", "scene.blend"),
    )

    required = [
        (os.path.join(rdir, "drawings", "Ho_So_Ban_Ve_Kien_Truc_A3.pdf"), "01_Ban_Ve_PDF_A3/Ho_So_Ban_Ve_Kien_Truc_A3.pdf"),
        (os.path.join(rdir, "drawings", "A01_Mat_Bang_Cac_Tang.dxf"), "02_Ban_Ve_AutoCAD_DXF/A01_Mat_Bang_Cac_Tang.dxf"),
        (os.path.join(rdir, "drawings", "A02_Mat_Dung_Va_Mat_Cat_AA.dxf"), "02_Ban_Ve_AutoCAD_DXF/A02_Mat_Dung_Va_Mat_Cat_AA.dxf"),
        (os.path.join(rdir, "build", "design.ifc"), "03_Mo_Hinh_3D_BIM/design.ifc"),
        (full_glb, f"03_Mo_Hinh_3D_BIM/{os.path.basename(full_glb)}"),
        (blend_src, f"03_Mo_Hinh_3D_BIM/{os.path.basename(blend_src)}"),
        (os.path.join(rdir, "cost", "boq.xlsx"), "04_Du_Toan_BOQ_Excel/boq.xlsx"),
        (os.path.join(rdir, "cost", "bom_procurement.csv"), "04_Du_Toan_BOQ_Excel/bom_procurement.csv"),
    ]
    missing = [src for src, _ in required if not os.path.isfile(src)]
    if missing:
        raise FileNotFoundError(
            "Cannot package incomplete handover ZIP — missing required 3D/2D deliverables (run `build` and `render` first): "
            + ", ".join(os.path.basename(m) for m in missing)
        )

    entries = list(required)
    for opt_pdf in (
        "Ho_So_Tron_Bo_A3.pdf",
        "Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf",
        "Ho_So_Ban_Ve_Ket_Cau_A3.pdf",
    ):
        opt_pdf_path = os.path.join(rdir, "drawings", opt_pdf)
        if os.path.isfile(opt_pdf_path):
            entries.append((opt_pdf_path, f"01_Ban_Ve_PDF_A3/{opt_pdf}"))
    for extra_dxf in (
        "S01_Ket_Cau_Mong_Cot_Dam.dxf",
        "M01_Cap_Thoat_Nuoc_Cac_Tang.dxf",
        "E01_Dien_Chieu_Sang_Dong_Luc_Tu_Dien.dxf",
        "Ban_Ve_MEP_AutoCAD.dxf",
    ):
        dp = os.path.join(rdir, "drawings", extra_dxf)
        if os.path.isfile(dp):
            entries.append((dp, f"02_Ban_Ve_AutoCAD_DXF/{extra_dxf}"))
    for opt_src, opt_arc in (
        (os.path.join(rdir, "build", "00_Bien_Ban_Tham_Tra_Ky_Ket.pdf"), "00_Bien_Ban_Tham_Tra_Ky_Ket.pdf"),
        (os.path.join(rdir, "cost", "Thuyet_Minh_Ky_Thuat_va_Submittal.pdf"), "01_Ban_Ve_PDF_A3/Thuyet_Minh_Ky_Thuat_va_Submittal.pdf"),
        (os.path.join(rdir, "drawings", "opening_schedule.csv"), "01_Ban_Ve_PDF_A3/Bang_Thong_Ke_Cua.csv"),
        (os.path.join(rdir, "build", "QA_Issues.bcfzip"), "03_Mo_Hinh_3D_BIM/QA_Issues.bcfzip"),
        (os.path.join(rdir, "cost", "Ho_So_Du_Toan_A3.pdf"), "04_Du_Toan_BOQ_Excel/Ho_So_Du_Toan_A3.pdf"),
        (os.path.join(rdir, "cost", "estimate.pdf"), "04_Du_Toan_BOQ_Excel/estimate.pdf"),
        (os.path.join(rdir, "cost", "COBie_Handover.xlsx"), "04_Du_Toan_BOQ_Excel/COBie_Handover.xlsx"),
        (os.path.join(rdir, "cost", "resource_summary.csv"), "04_Du_Toan_BOQ_Excel/resource_summary.csv"),
        (os.path.join(rdir, "cost", "bbs.csv"), "04_Du_Toan_BOQ_Excel/bbs.csv"),
    ):
        if os.path.isfile(opt_src):
            entries.append((opt_src, opt_arc))
    details_dir = os.path.join(rdir, "build", "details")
    if os.path.isdir(details_dir):
        for fn in sorted(os.listdir(details_dir)):
            if fn.endswith(".step"):
                if not has_stairs and "stair" in fn.lower():
                    continue
                entries.append((os.path.join(details_dir, fn), f"06_Chi_Tiet_Co_Khi_STEP/{fn}"))

    sov_entries = collect_sovereign_handover_entries(project_dir, rev)
    seen_arcs = {arc for _, arc in entries}
    seen_realpaths = {os.path.realpath(src) for src, _ in entries if os.path.isfile(src)}
    for src, arc in sov_entries:
        if not os.path.isfile(src) or arc in seen_arcs:
            continue
        rp = os.path.realpath(src)
        if rp in seen_realpaths and os.path.basename(src) in ("scene.blend", "sovereign_scene.glb"):
            continue
        entries.append((src, arc))
        seen_arcs.add(arc)
        seen_realpaths.add(rp)

    prov = {"ok": False, "reasons": [], "archviz": {"ok": False, "files": []}, "quick": {"ok": False, "files": []}}
    try:
        prov = render_provenance(rdir)
    except Exception:
        pass
    has_sov_renders = any(arc.startswith("05_Anh_Phoi_Canh_Render/") and arc.endswith(".png") for _, arc in sov_entries)
    img_kind, img_dir, img_files, img_folder = (
        ("sovereign_studio", os.path.join(rdir, "sovereign_studio", "renders"), [arc for _, arc in sov_entries if arc.startswith("05_Anh_Phoi_Canh_Render/") and arc.endswith(".png")], "05_Anh_Phoi_Canh_Render")
        if has_sov_renders
        else (None, None, [], None)
    )
    if prov.get("build_current") and prov["archviz"]["ok"]:
        img_kind, img_dir, img_files, img_folder = "archviz", prov["archviz"]["dir"], prov["archviz"]["files"], "05_Anh_Phoi_Canh_ArchViz"
        for fn in img_files:
            arch_p = f"{img_folder}/{fn}"
            if arch_p not in seen_arcs:
                entries.append((os.path.join(img_dir, fn), arch_p))
                seen_arcs.add(arch_p)

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for src, arc in entries:
            zf.write(src, arcname=arc)
    return {
        "zip_path": zip_path,
        "files_count": len(entries),
        "size_bytes": os.path.getsize(zip_path),
        "images_kind": img_kind,
        "images_count": len(img_files),
        "images_not_included_reasons": prov.get("reasons", []),
    }


def apply_patch_with_geometry(spec: dict, patch: dict, backend: str = "auto") -> dict:
    """Apply a SpecPatch where the geometry stack (shapely) exists.

    The app's host venv has no shapely: in-process, `upgrade_spec_vertical_circulation` skipped raising landings
    over doors, so an interior patch silently undid the stair fixes of the previous revision (gate A3 then failed).
    """
    import importlib.util
    if importlib.util.find_spec("shapely") is not None:
        return apply_spec_patch(spec, patch)
    return _run_in_sandbox(
        "from ai_architect_backend.arch.spec_schema import apply_spec_patch\nOUT = apply_spec_patch(JOB['spec'], JOB['patch'])\n",
        {"spec": spec, "patch": patch}, backend=backend)


def patch_and_diff(project_dir: str, from_rev: str, to_rev: str, patch: dict, pricebook_path: str = None, backend: str = "auto") -> dict:
    from . import dashboard
    blocked = dashboard.locked_ops(project_dir, patch)
    if blocked:
        raise ValueError("Bản sửa chạm phần tử đang bị khóa (mở khóa ở /studio → Luồng xử lý → Khóa phần tử, hoặc bỏ thao tác): "
                         + "; ".join(f"thao tác #{b['index']} {b['op']} → {', '.join(b['ids'])} (khóa bởi {', '.join(x or '?' for x in b['locked_by'])})" for b in blocked))
    pricebook_path = project_pricebook(project_dir, pricebook_path)
    spec_a, _ = load_spec(project_dir, from_rev)
    spec_b = apply_patch_with_geometry(spec_a, patch, backend=backend)
    to_dir = os.path.join(project_dir, "revisions", to_rev)
    os.makedirs(to_dir, exist_ok=True)
    with open(os.path.join(to_dir, "design_spec.json"), "w", encoding="utf-8") as f:
        json.dump(spec_b, f, ensure_ascii=False, indent=2)

    code = (
        "from ai_architect_backend.arch.cost_vn import diff_revisions\n"
        "OUT = diff_revisions(JOB['spec_a'], JOB['spec_b'], pricebook_path=JOB.get('pricebook'))\n"
    )
    diff = _run_in_sandbox(code, {"spec_a": spec_a, "spec_b": spec_b, "pricebook": pricebook_path}, backend=backend)
    diffs_dir = os.path.join(project_dir, "diffs")
    os.makedirs(diffs_dir, exist_ok=True)
    diff_path = os.path.join(diffs_dir, f"{from_rev}_vs_{to_rev}.json")
    with open(diff_path, "w", encoding="utf-8") as fd:
        json.dump(diff, fd, ensure_ascii=False, indent=2)
    diff["diff_file"] = diff_path
    from . import practice_learning
    diff["revision_log"] = practice_learning.record_revision(project_dir, from_rev, to_rev, patch, spec_a, spec_b)
    return diff


def restore_revision(project_dir: str, from_rev: str, to_rev: str, target_rev: str, meta: dict = None, pricebook_path: str = None, backend: str = "auto") -> dict:
    """Make `to_rev` whose design is the design of `target_rev` ("go back to that version"): nothing is deleted, history only grows; cost diff and revision log are written like for a patch."""
    import copy
    spec_a, _ = load_spec(project_dir, from_rev)
    spec_t, _ = load_spec(project_dir, target_rev)
    spec_b = copy.deepcopy(spec_t)
    pricebook_path = project_pricebook(project_dir, pricebook_path)
    to_dir = os.path.join(project_dir, "revisions", to_rev)
    os.makedirs(to_dir, exist_ok=True)
    with open(os.path.join(to_dir, "design_spec.json"), "w", encoding="utf-8") as f:
        json.dump(spec_b, f, ensure_ascii=False, indent=2)
    code = ("from ai_architect_backend.arch.cost_vn import diff_revisions\n"
            "OUT = diff_revisions(JOB['spec_a'], JOB['spec_b'], pricebook_path=JOB.get('pricebook'))\n")
    diff = _run_in_sandbox(code, {"spec_a": spec_a, "spec_b": spec_b, "pricebook": pricebook_path}, backend=backend)
    os.makedirs(os.path.join(project_dir, "diffs"), exist_ok=True)
    diff_path = os.path.join(project_dir, "diffs", f"{from_rev}_vs_{to_rev}.json")
    with open(diff_path, "w", encoding="utf-8") as fd:
        json.dump(diff, fd, ensure_ascii=False, indent=2)
    diff["diff_file"] = diff_path
    from . import practice_learning
    patch = {"operations": [{"op": "restore_revision", "target_prefix": "REV", "fields": [target_rev]}], "meta": dict(meta or {})}
    diff["revision_log"] = practice_learning.record_revision(project_dir, from_rev, to_rev, patch, spec_a, spec_b)
    return diff


def run_auto_studio(
    project_dir: str,
    rev: str = "",
    to_rev: str = "",
    brief: str = "",
    profile: str = "",
    style: str = "",
    samples: int = 48,
    archviz_mode: str = "hero",
    offline: bool = False,
    run_critic: bool = False,
    studio_apply: bool = False,
    package: bool = True,
    pricebook_path: str = None,
    backend: str = "auto",
    plan_fn=None,
) -> dict:
    """Single-command end-to-end studio autopilot:
      1) Optional Plan + CP-SAT/Pareto Optioneering (`rev1`) when no spec exists yet
      2) Typology-matched Interior Studio (`grade_a_office`, `japandi_zen_resort`, `tropical_heritage_fnb`, ...)
      3) Full OpenBIM Build (15+ gates, IFC4, STEP, LOD 350 CAD, BOQ with Null != 0)
      4) Baseline 3D Cycles Render + Visual GLB
      5) ArchViz PBR Hero/Full Suite + G01-G10 QA + Refresh S8 Scorecard
      6) Multi-Role Studio Coordination Round (`/studio` markups + RACI minutes)
      7) Handover ZIP, stopping cleanly at the mandatory human sign-off gate.
    """
    from . import dashboard as D
    from . import interior_studio as ist_mod

    revs_root = os.path.join(project_dir, "revisions")
    has_existing = os.path.isdir(revs_root) and any(
        os.path.isfile(os.path.join(revs_root, d, "design_spec.json"))
        for d in os.listdir(revs_root)
    )
    plan_res = None
    if not has_existing:
        if not brief.strip():
            raise ValueError("Dự án chưa có `design_spec.json`; cần truyền `--brief` hoặc tạo `rev1` trước.")
        if plan_fn is None:
            raise ValueError("Cần `plan_fn` để khởi tạo `rev1` từ `--brief`.")
        _bp = os.path.join(project_dir, "inputs", "brief.txt")        # keep the person's words: the requirement check and the handover read them from here
        if not os.path.isfile(_bp):
            os.makedirs(os.path.dirname(_bp), exist_ok=True)
            with open(_bp, "w", encoding="utf-8") as _f:
                _f.write(brief.strip() + "\n")
        plan_res = plan_fn(brief, project_dir, profile)
        active_rev = "rev1"
    else:
        active_rev = rev or latest_and_next_rev(project_dir)[0]

    spec_cur, _spath = load_spec(project_dir, active_rev)
    target_style_id = ist_mod.resolve_interior_style(style_hint=style, spec=spec_cur, request_text=brief or spec_cur.get("name", ""))["id"]

    diff_res = None
    if to_rev and to_rev != active_rev:                       # a new revision for the style change (revision log + learning loop)
        diff_res = patch_and_diff(
            project_dir, active_rev, to_rev,
            {"operations": [{"op": "enable_interior_studio", "style_id": target_style_id}],
             "meta": {"reason": f"Auto-Studio kích hoạt gói nội thất {target_style_id}", "requested_by": "CNDA", "source": "architect_review"}},
            pricebook_path=pricebook_path, backend=backend)
        active_rev = to_rev

    # The steps themselves are the dashboard flow (one runner, one set of rules: contract, pauses, switched-off steps, history).
    # Only what this command adds is decided here: which steps to leave out and the per-run parameters.
    skip = set()
    if archviz_mode not in ("hero", "full"):
        skip.add("archviz")
    if not package:
        skip.add("package")
    flow, _src = D.load_flow(project_dir, D.ARCH())
    ids = [s["id"] for s in flow["steps"]]
    params = {"interior": {"style": target_style_id},
              "archviz": {"samples": int(samples), "mode": archviz_mode if archviz_mode in ("hero", "full") else "hero",
                          "sync_assets": not offline, "run_critic": bool(run_critic)},
              "studio": {"apply": bool(studio_apply)}}

    def _run(rev_, start=None, stop_after=None):
        return D.run_flow(project_dir, rev=rev_, start=start, stop_after=stop_after, params=params,
                          skip=sorted(skip), by="arch auto", profile=D.ARCH())

    part1 = _run(active_rev, stop_after="studio" if "studio" in ids else None)
    runs = [part1]
    state = D._read_json(os.path.join(os.path.abspath(rev_dir(project_dir, active_rev)), "flow", "state.json"), {}) or {}
    res_of = lambda sid: ((state.get("steps") or {}).get(sid) or {}).get("result") or {}  # noqa: E731
    applied = res_of("studio").get("applied_to_rev")
    if part1["outcome"] == "done" and "studio" in ids:        # steps after the studio round (requirements, package) run on the final revision
        if applied:
            active_rev = applied
        if ids.index("studio") + 1 < len(ids):
            runs.append(_run(active_rev, start=ids[ids.index("studio") + 1]))
    failed = next((r for r in runs if r["outcome"] != "done"), None)
    if failed:
        state2 = D._read_json(os.path.join(os.path.abspath(rev_dir(project_dir, active_rev)), "flow", "state.json"), {}) or {}
        bad = next((f"{k}: {v.get('error')}" for k, v in (state2.get("steps") or {}).items() if v.get("status") == "error" and v.get("run_id") == failed["run_id"]), "")
        raise RuntimeError(f"luồng dừng ({failed['outcome']}) ở lần chạy {failed['run_id']}" + (f" — {bad}" if bad else ""))

    state = D._read_json(os.path.join(os.path.abspath(rev_dir(project_dir, active_rev)), "flow", "state.json"), {}) or {}
    res_of = lambda sid: ((state.get("steps") or {}).get(sid) or {}).get("result") or {}  # noqa: E731
    manifest_p = os.path.join(os.path.abspath(rev_dir(project_dir, active_rev)), "manifest.json")
    manifest = json.load(open(manifest_p, encoding="utf-8")) if os.path.isfile(manifest_p) else {}
    ap_state = manifest.get("approvals") or {"missing_roles": list(REQUIRED_APPROVAL_ROLES), "is_construction_released": False}
    bld, sc, st, av, pk = res_of("build"), res_of("scorecard"), res_of("studio"), res_of("archviz"), res_of("package")
    return {
        "ok": bool(bld.get("all_ok")),
        "active_rev": active_rev,
        "interior_style": target_style_id,
        "plan": plan_res,
        "diff": diff_res,
        "checks": {"all_ok": bld.get("all_ok"), "failed": bld.get("failed")},
        "estimate_summary": bld.get("estimate_summary"),
        "renders": res_of("archviz"),
        "archviz": {"gates": av.get("gates")} if av else None,
        "scorecard": {"overall_score_100": sc.get("overall_score_100"), "overall_status": sc.get("overall_status"),
                      "current_stage": sc.get("current_stage")},
        "studio_round": {"rounds_run": 1 if st else 0, "summary": st.get("summary")} if st else None,
        "requirements": res_of("requirements") or None,
        "handover_zip": pk or None,
        "flow_runs": [r["run_id"] for r in runs],
        "human_signoff_required": not bool(ap_state.get("is_construction_released")),
        "pending_approval_roles": ap_state.get("missing_roles") or list(REQUIRED_APPROVAL_ROLES),
    }
