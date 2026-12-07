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

