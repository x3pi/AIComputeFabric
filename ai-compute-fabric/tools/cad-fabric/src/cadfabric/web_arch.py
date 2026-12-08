"""HTTP handlers for `cadfabric arch` mode in Web/Desktop UI (`web.py`)."""
import json
import os
from .arch import engine as arch_engine


def element_map_action(sess, project_dir: str, query: dict):
    """Return `element_map.json` + BOQ summary + tier comparison + storey heights for 3D BIM click-to-cost & sectioning."""
    if not sess.local:
        return 403, {"error": "local only"}
    if not project_dir or not os.path.isdir(project_dir):
        return 404, {"error": "no arch project"}
    rev = str((query.get("rev") or [""])[0] or "").strip()
    if not rev:
        rev, _ = arch_engine.latest_and_next_rev(project_dir)
    rdir = arch_engine.rev_dir(project_dir, rev)
    map_p = os.path.join(rdir, "build", "element_map.json")
    est_p = os.path.join(rdir, "cost", "estimate.json")
    spec_p = os.path.join(rdir, "design_spec.json")
    if not os.path.isfile(map_p):
        return 404, {"error": "no element_map.json"}
    try:
        with open(map_p, encoding="utf-8") as fm:
            emap = json.load(fm)
        if os.path.isfile(est_p):
            with open(est_p, encoding="utf-8") as fe:
                est = json.load(fe)
        else:
            est = {}
        if os.path.isfile(spec_p):
            with open(spec_p, encoding="utf-8") as fs:
                spec = json.load(fs)
        else:
            spec = {}
        storeys = [
            {"id": s["id"], "name": s.get("name", s["id"]), "elevation_mm": s["elevation_mm"], "height_mm": s.get("height_mm", 3400)}
            for s in (spec.get("storeys") or [])
        ]
        return 200, {
            "ok": True,
            "rev": rev,
            "project_id": emap.get("project_id", ""),
            "storeys": storeys,
            "elements": emap.get("elements", {}),
            "mode_1_quick_m2": est.get("mode_1_quick_contract_m2_reference"),
            "mode_2_summary": est.get("mode_2_detailed_boq_summary"),
            "material_tiers": est.get("material_tiers_comparison", []),
        }
    except (OSError, ValueError) as e:
        return 500, {"error": str(e)[:200]}


def build_action(sess, project_dir: str, body: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    if not project_dir or not os.path.isdir(project_dir):
        return 400, {"error": "Chưa chọn thư mục dự án kiến trúc."}
    rev = str((body or {}).get("rev") or "rev1")
    mirror = bool((body or {}).get("mirror_lot", False))
    try:
        res = arch_engine.build_full_bim_package(project_dir, rev=rev, mirror=mirror)
        return 200, {"ok": True, "result": res}
    except Exception as e:  # noqa: BLE001
        return 400, {"error": str(e)[:400]}


def render_action(sess, project_dir: str, body: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    if not project_dir or not os.path.isdir(project_dir):
        return 400, {"error": "Chưa chọn thư mục dự án kiến trúc."}
    rev = str((body or {}).get("rev") or "rev1")
    samples = int((body or {}).get("samples") or 96)
    try:
        res = arch_engine.render_architectural_views(project_dir, rev=rev, blender_exe=sess.blender_exe(), samples=samples)
        return 200, {"ok": True, "renders": res["renders"], "blend": res["blend"]}
    except Exception as e:  # noqa: BLE001
        return 500, {"error": str(e)[:400]}



# ---------------------------------------------------------------- design studio (multi-role pipeline view/editor)
def _studio_project(project_dir: str):
    return project_dir if project_dir and os.path.isdir(os.path.join(project_dir, "revisions")) else ""


def studio_state(sess, project_dir: str, query: dict):
    """Effective pipeline + its source layer, tool whitelist, validation, rounds and one round's minutes."""
    if not sess.local:
        return 403, {"error": "local only"}
    from .arch.studio import runner, tools as st_tools
    pd = _studio_project(project_dir)
    pl, src = runner.load_pipeline(pd or None)
    out = {"project": pd, "pipeline": pl, "source": src, "errors": runner.validate_pipeline(pl, pd or None), "tools": st_tools.describe(),
           "checks": st_tools.load_checks(pd or None),
           "checks_layers": {k: st_tools._load(v) if v else None for k, v in st_tools.checks_source(pd or None).items() if k != "base"},
           "severities": list(st_tools.SEVERITIES), "rounds": runner.list_rounds(pd) if pd else []}
    rev = str((query.get("rev") or [""])[0] or "")
    rnd = str((query.get("round") or [""])[0] or "")
    if pd and not rev and out["rounds"]:
        rev, rnd = out["rounds"][-1]["rev"], str(out["rounds"][-1]["round"])
    if pd and rev and rnd.isdigit():
        try:
            out["round_detail"] = runner.load_round(pd, rev, int(rnd))
        except (OSError, ValueError, KeyError):
            pass
    if pd:
        out["revisions"] = sorted(d for d in os.listdir(os.path.join(pd, "revisions")) if os.path.isdir(os.path.join(pd, "revisions", d)))
    return 200, out


def studio_save(sess, project_dir: str, body: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    from .arch.studio import runner
    scope = str(body.get("scope") or "office")
    pd = _studio_project(project_dir)
    try:
        if body.get("checks") is not None:
            if body.get("validate_only"):
                from .arch.studio import tools as st_tools
                errs = st_tools.validate_checks({k: v for k, v in (body["checks"].get("checks") or {}).items() if v is not None}) if isinstance(body["checks"], dict) else ["cần object"]
                return 200, {"ok": not errs, "errors": errs}
            return 200, {"ok": True, "path": runner.save_checks(body["checks"], scope, pd or None)}
        if body.get("reset"):
            return 200, {"ok": True, "removed": runner.reset_pipeline(scope, _studio_project(project_dir))}
        errs = runner.validate_pipeline(body.get("pipeline"), pd or None)
        if body.get("validate_only"):
            return 200, {"ok": not errs, "errors": errs}
        if errs:
            return 400, {"error": "Quy trình không hợp lệ", "errors": errs}
        return 200, {"ok": True, "path": runner.save_pipeline(body["pipeline"], scope, _studio_project(project_dir))}
    except (ValueError, OSError) as e:
        return 400, {"error": str(e)[:400]}


def studio_run(sess, project_dir: str, body: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    pd = _studio_project(project_dir)
    if not pd:
        return 400, {"error": "Thư mục làm việc không phải dự án kiến trúc (thiếu revisions/)."}
    from .arch.studio import runner
    try:
        res = runner.run_studio(pd, rev=str(body.get("rev") or "") or None, apply=bool(body.get("apply")),
                                max_rounds=int(body.get("max_rounds") or 0) or None)
        return 200, {"ok": True, "result": res}
    except Exception as e:  # noqa: BLE001
        return 400, {"error": str(e)[:400]}


def studio_decide(sess, project_dir: str, body: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    pd = _studio_project(project_dir)
    from .arch.studio import runner
    try:
        e = runner.decide(pd, str(body.get("rev") or ""), int(body.get("round") or 0), str(body.get("markup_id") or ""),
                          str(body.get("decision") or ""), str(body.get("by") or ""), str(body.get("note") or ""))
        return 200, {"ok": True, "decision": e}
    except (ValueError, OSError) as e:
        return 400, {"error": str(e)[:400]}


def studio_apply(sess, project_dir: str, body: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    pd = _studio_project(project_dir)
    from .arch.studio import runner
    try:
        return 200, {"ok": True, "applied": runner.apply_round(pd, str(body.get("rev") or ""), int(body.get("round") or 0), build=body.get("build", True) is not False)}
    except Exception as e:  # noqa: BLE001
        return 400, {"error": str(e)[:400]}
