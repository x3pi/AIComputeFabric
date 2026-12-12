"""The functions behind the mechanical pipeline steps: each is one `cadfabric mech <command>` run from the dashboard.

Signature of every step: (project_dir, rev, params, log) -> dict. A step raises when it did not do its job, so the flow stops and the
page shows why; a step that finished but found problems (checks that fail) reports them in its result and still counts as run.
"""
import datetime
import json
import os
import shutil

from .. import config, viewers
from ..mech import engine, runtime, sandbox

APPROVAL = "approval.json"
CHECK_RESULT = os.path.join("out", "check_result.json")


def _box(log):
    return sandbox.get_box_cls("auto", log=log)


def _project(pd, log, **kw):
    cfg = config.load()                                   # inside the step's own model choice (config.override)
    return runtime.make_project(cfg, pd, log, box_cls=_box(log), **kw)


def _write(pd, rel, text):
    p = os.path.join(pd, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)


def _read(pd, rel, default=""):
    try:
        with open(os.path.join(pd, rel), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return default


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _blender():
    cfg = config.load()
    b = cfg.get("blender")
    return (b if b and os.path.isfile(str(b)) else None) or viewers.blender_path()


def step_plan(pd, rev, p, log):
    request = str(p.get("request") or "").strip()
    if request:
        _write(pd, "request.md", request + "\n")          # the person's words stay in the project, visible as the step's input
    else:
        request = _read(pd, "request.md").strip()
    if not request and not os.path.isfile(os.path.join(pd, "spec.md")):
        raise RuntimeError("chưa có yêu cầu: điền ô \"Yêu cầu thiết kế\" của bước này (hoặc tạo request.md / spec.md trong thư mục dự án)")
    proj = _project(pd, log)
    tasks = proj.plan(request or None)
    return {"tasks": [t[0] for t in tasks], "usd": round(proj.state.get("usd", 0), 3)}


def step_requirements(pd, rev, p, log):
    proj = _project(pd, log)
    made = False
    if proj.requirements() is None:
        if proj.make_requirements() is None:
            raise RuntimeError("cố vấn không đưa ra được danh sách phép kiểm dùng được")
        made = True
    if proj.opt.get("auto_check") and not proj.read("check.py", "") and not proj.read("check_auto.py", "") and proj._needs_auto_checks():
        proj.make_auto_checks()
    reqs = json.loads(proj.read("requirements.json", "[]") or "[]")
    n = len(reqs.get("requirements") if isinstance(reqs, dict) else reqs)
    return {"requirements": n, "made": made, "usd": round(proj.state.get("usd", 0), 3)}


def step_approve(pd, rev, p, log):
    """The person's decision. The flow stops before this step (pause_before); pressing Run here IS the approval."""
    proj = _project(pd, log)
    proj.approve()
    fp = proj.fingerprint()
    _write(pd, APPROVAL, json.dumps({"approved_at": _now(), "fingerprint": fp, "note": "đóng dấu bởi nút Chạy ở bước mech_approve"}, indent=1))
    return {"approved": True, "fingerprint": fp[:12]}


def grade_ok(g) -> bool:
    """A grade counts as passing only when checks actually ran (total > 0) and every one passed. An empty grade ({} / None: the model
    could not be built so nothing was measured) is NOT a pass — `None == None` used to report it as all_ok."""
    return bool(g) and bool(g.get("total")) and g.get("passed") == g.get("total")


def step_build(pd, rev, p, log):
    proj = _project(pd, log, bon=int(p.get("bon") or 1) or None)
    r = proj.run()
    if r.get("stopped"):
        raise RuntimeError("dựng chưa xong: " + str(r["stopped"])[:600])
    g = r.get("grade") or {}
    return {"passed": g.get("passed"), "total": g.get("total"), "all_ok": grade_ok(g),
            "usd": round(proj.state.get("usd", 0), 3)}


def step_check(pd, rev, p, log):
    r = engine.check_project(pd, _box(log), log=log, mutation=bool(p.get("mutation")))
    g = r.get("grade") or {}
    ok = grade_ok(g) if "report" in r else bool(r.get("ok"))
    out = {"passed": g.get("passed"), "total": g.get("total"), "all_ok": ok}
    if "report" in r and not g.get("total"):
        out["note"] = "không có phép kiểm nào chạy được (mô hình chưa dựng được); KHÔNG phải đạt"
    _write(pd, CHECK_RESULT, json.dumps(dict(out, at=_now()), indent=1))
    return out


def step_audit(pd, rev, p, log):
    r = engine.audit_project(pd, _box(log), strict=p.get("strict", True) is not False, log=log)
    return {"passed": r["passed"], "total": r["total"], "all_ok": bool(r.get("total")) and r["passed"] == r["total"]}


def step_export(pd, rev, p, log):
    fmts = p.get("formats") or ["bom", "svg", "dxf", "3mf"]
    res = engine.export_deliverables(pd, fmts, _box(log), log=log)
    return {"files": sorted(os.path.relpath(v, pd).replace(os.sep, "/") for v in res.values())}


def step_render(pd, rev, p, log):
    from ..arch.dashboard import _ram_guard
    _ram_guard(p, log, "render Cycles")
    b = _blender()
    res = engine.render_studio(pd, b, views=",".join(p.get("views") or ["hero", "wireframe"]), res=p.get("res") or "1920x1080",
                               samples=int(p.get("samples") or 96), log=log)
    return {"renders": [os.path.basename(x) for x in res["renders"]]}


def step_animate(pd, rev, p, log):
    from ..arch.dashboard import _ram_guard
    _ram_guard(p, log, "hoạt ảnh Blender")
    res = engine.animate(pd, _blender(), shutil.which("ffmpeg"), _box(log), frames=int(p.get("frames") or 144), log=log)
    return {"mp4": os.path.relpath(res["mp4"], pd).replace(os.sep, "/")}


FUNCS = {"mech_plan": step_plan, "mech_requirements": step_requirements, "mech_approve": step_approve, "mech_build": step_build,
         "mech_check": step_check, "mech_audit": step_audit, "mech_export": step_export, "mech_render": step_render, "mech_animate": step_animate}
