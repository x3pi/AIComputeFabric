"""Modular HTTP handlers for parametric rebuilds, BOM inspection, 2D/3MF exports, and Cycles AgX studio renders."""
import json
import os

from .mech import engine as mech_engine, params as mech_params, quick as mech_quick, sandbox as mech_sandbox


def get_params(unit_dir):
    if not unit_dir or not os.path.isdir(unit_dir):
        return 400, {"error": "no workspace selected"}
    return 200, {"ok": True, "params": mech_params.resolve_params(unit_dir)}


def set_params(sess, unit_dir, body):
    if not sess.local:
        return 403, {"error": "local only"}
    if not unit_dir or not os.path.isdir(unit_dir):
        return 400, {"error": "Chưa chọn thư mục dự án."}
    raw = (body or {}).get("values")
    if not isinstance(raw, dict):
        return 400, {"error": "expected object in `values`"}
    cur = mech_params.load_overrides(unit_dir)
    for k, v in raw.items():
        if isinstance(k, str) and k.isidentifier():
            cur[k] = mech_params.parse_value(v)
    mech_params.save_overrides(unit_dir, cur)
    if (body or {}).get("rebuild", True):
        box_cls = mech_sandbox.get_box_cls("auto")
        if os.path.isfile(os.path.join(unit_dir, "part.py")) and not os.path.isfile(os.path.join(unit_dir, "plan.py")):
            res = mech_quick.run_quick_part(unit_dir, box_cls, log=lambda m: None)
        else:
            p = mech_engine.Project(unit_dir, worker=None, strong=None, box=box_cls, log=lambda m: None, budget_usd=0, fix_rounds=0)
            plan = p.read("plan.py", "")
            if not plan:
                return 400, {"error": "saved params; missing plan.py or part.py to rebuild"}
            tasks = mech_engine._extract_tasks_ast(plan)
            work = box_cls("param")
            try:
                res = p._assemble_and_deliver(work, plan, tasks, fresh=False)
            finally:
                work.close()
        pref = sess.active_mech_prefix()
        for fn in ("out/assembly.step", "out/bom.json", "out/bom.csv"):
            if os.path.isfile(os.path.join(unit_dir, fn)):
                sess.emit("file", op="saved", path=pref + fn)
        return 200, {"ok": True, "params": mech_params.resolve_params(unit_dir), "rebuilt": True, "res": {"passed": ((res.get("grade") or {}).get("passed") if isinstance(res, dict) else None)}}
    return 200, {"ok": True, "params": mech_params.resolve_params(unit_dir), "rebuilt": False}


def get_bom(unit_dir):
    if not unit_dir or not os.path.isdir(unit_dir):
        return 400, {"error": "no workspace selected"}
    bom_path = os.path.join(unit_dir, "out", "bom.json")
    if not os.path.isfile(bom_path):
        return 200, {"ok": True, "exists": False, "summary": {}, "items": []}
    try:
        with open(bom_path, encoding="utf-8") as f:
            data = json.load(f) or {}
        return 200, {"ok": True, "exists": True, "summary": data.get("summary") or {}, "items": data.get("items") or []}
    except (OSError, ValueError) as e:
        return 500, {"error": str(e)[:160]}


def export_action(sess, unit_dir, body):
    if not sess.local:
        return 403, {"error": "local only"}
    if not unit_dir or not os.path.isdir(unit_dir):
        return 400, {"error": "Chưa chọn thư mục dự án."}
    formats = (body or {}).get("formats") or "bom,svg,dxf,3mf"
    box_cls = mech_sandbox.get_box_cls("auto")
    try:
        res = mech_engine.export_deliverables(unit_dir, formats, box_cls, log=lambda m: None)
    except (RuntimeError, OSError) as e:
        return 400, {"error": str(e)[:300]}
    pref = sess.active_mech_prefix()
    saved = []
    for k, full in res.items():
        rel = pref + "out/" + os.path.basename(full)
        saved.append(rel)
        sess.emit("file", op="saved", path=rel)
    return 200, {"ok": True, "files": saved}


def render_action(sess, unit_dir, body):
    if not sess.local:
        return 403, {"error": "local only"}
    if not unit_dir or not os.path.isdir(unit_dir):
        return 400, {"error": "Chưa chọn thư mục dự án."}
    blender = sess.blender_exe()
    if not blender:
        return 400, {"error": "Không tìm thấy Blender 4.x trên máy này."}
    views = (body or {}).get("views") or "hero,wireframe"
    res = str((body or {}).get("res") or "1920x1080")
    samples = int((body or {}).get("samples") or 96)
    try:
        out = mech_engine.render_studio(unit_dir, blender, views=views, res=res, samples=samples, log=lambda m: None)
    except (RuntimeError, OSError) as e:
        return 500, {"error": str(e)[:300]}
    pref = sess.active_mech_prefix()
    rels = [pref + "out/renders/" + os.path.basename(p) for p in out.get("renders", [])]
    for rel in rels:
        sess.emit("file", op="saved", path=rel)
    return 200, {"ok": True, "renders": rels, "blend": pref + "out/" + os.path.basename(out["blend"])}

