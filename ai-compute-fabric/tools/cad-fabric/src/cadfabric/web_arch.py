"""HTTP handlers for `cadfabric arch` mode in Web/Desktop UI (`web.py`)."""
import json
import os
import re
import shutil
import urllib.parse
import threading
from . import tunables as _tn
from .arch import engine as arch_engine
from .arch import chat_edit as _chat_edit


_ctx = threading.local()


def set_request_role(role: str, name: str = "") -> None:
    """Called by the web handler at the start of every request: who is asking (staff = the architect at the machine, remote = a staff token over the network, guest = a customer link)."""
    _ctx.role, _ctx.name = role, name


def staff_or_remote(server_is_local: bool, client_ip: str) -> str:
    """A staff token used from this machine is the architect (even when the server is open to the network for customers); from elsewhere it may propose but not create revisions."""
    return "staff" if (server_is_local or client_ip in ("127.0.0.1", "::1")) else "remote"


def role_of(sess) -> str:
    r = getattr(_ctx, "role", None)
    if r:
        return r
    return "staff" if sess.local else ""


def _staff_only(sess):
    return None if role_of(sess) == "staff" else (403, {"error": "chỉ kiến trúc sư (tại máy chủ) làm được việc này; khách và người truy cập từ xa chỉ xem và đưa đề xuất vào giỏ"})


def _any_editor_role(sess):
    return None if role_of(sess) in ("staff", "remote", "guest") else (403, {"error": "không có quyền"})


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
        out["revisions"] = sorted((d for d in os.listdir(os.path.join(pd, "revisions")) if os.path.isdir(os.path.join(pd, "revisions", d))),
                                  key=_rev_key)                     # rev2 before rev10
    out["workspace"] = project_dir if project_dir and os.path.isdir(project_dir) else ""
    out["default_who"] = default_who()
    return 200, out


def _rev_key(name: str):
    m = re.match(r"^(\D*)(\d+)(.*)$", name)
    return (m.group(1), int(m.group(2)), m.group(3)) if m else (name, -1, "")


def default_who() -> str:
    """The person at this computer (full name from the account if set, else the login), so nobody is asked to type it."""
    try:
        import getpass
        login = getpass.getuser()
    except Exception:  # noqa: BLE001
        return ""
    try:
        import pwd
        full = (pwd.getpwnam(login).pw_gecos or "").split(",")[0].strip()
        if full:
            return full
    except Exception:  # noqa: BLE001 - Windows has no pwd
        pass
    return login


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
        return 200, {"ok": True, "applied": runner.apply_round(pd, str(body.get("rev") or ""), int(body.get("round") or 0), build=body.get("build", True) is not False, ack_warnings=body.get("ack_warnings") is True,
                                                          by=str(body.get("by") or ""), request=str(body.get("request") or ""))}
    except Exception as e:  # noqa: BLE001
        return 400, {"error": str(e)[:400]}


# ---------------------------------------------------------------- control dashboard: flow, locks, assets, AI roles
import threading
import time as _time

_JOB_LOCK = threading.Lock()
_JOB = {"id": 0, "status": "idle", "kind": "", "log": [], "stop": False}


def _q(query: dict, k: str, d: str = "") -> str:
    return str((query.get(k) or [d])[0] or d)


def _arch_project(project_dir: str) -> str:
    return project_dir if project_dir and os.path.isdir(os.path.join(project_dir, "revisions")) else ""


def _flow_project(project_dir: str):
    """-> (folder, profile): the project folder the flow runs in and its pipeline. Folder '' = nothing to run yet (an architecture folder with
    no revisions/, or no folder at all)."""
    from .pipelines import registry as PR
    if not project_dir or not os.path.isdir(project_dir):
        return "", PR.default()
    prof = PR.for_project(project_dir)
    return (_arch_project(project_dir) if prof.id == "arch" else project_dir), prof


def pipelines_state(sess, project_dir: str, query: dict):
    """The pipelines on offer, the one this project uses, and which ones the folder looks like."""
    if not sess.local:
        return 403, {"error": "local only"}
    from .pipelines import registry as PR
    return 200, dict(PR.describe(project_dir if project_dir and os.path.isdir(project_dir) else ""), project=project_dir or "")


def pipelines_select(sess, project_dir: str, body: dict):
    """Switch the project to another pipeline. Only pipeline.json changes: each pipeline keeps its own step file, state and history."""
    if not sess.local:
        return 403, {"error": "local only"}
    from .pipelines import registry as PR
    with _JOB_LOCK:
        if _JOB["status"] == "running":
            return 409, {"error": "đang chạy một việc; chờ xong hoặc bấm Dừng rồi hãy đổi đường ống"}
    try:
        path = PR.select(project_dir, str(body.get("id") or ""))
    except ValueError as e:
        return 400, {"error": str(e)}
    return 200, dict(PR.describe(project_dir), ok=True, path=path)


def job_state(sess, project_dir: str = "", query: dict = None):
    if not sess.local:
        return 403, {"error": "local only"}
    with _JOB_LOCK:
        j = {k: v for k, v in _JOB.items() if k != "log"}
        since = int(_q(query or {}, "since", "0") or 0)
        j["log"] = _JOB["log"][since:]
        j["log_len"] = len(_JOB["log"])
    j["chat"] = chat_state(sess)
    return 200, j


def chat_state(sess) -> dict:
    """What the chat window is doing now (the dashboard shows it: work started there is not the dashboard's own job)."""
    from . import activity
    busy = bool(getattr(sess, "busy", False))
    return {"busy": busy, "phase": getattr(sess, "phase", None) if busy else None, "since": getattr(sess, "busy_since", None) if busy else None,
            "mode": (getattr(sess, "cfg", None) or {}).get("design_mode") or "",
            "activity": [{k: a.get(k) for k in ("who", "kind", "state", "sec")} for a in activity.snapshot()] if busy else []}


def _start_job(kind: str, fn, meta: dict):
    with _JOB_LOCK:
        if _JOB["status"] == "running":
            return 409, {"error": f"đang chạy việc khác ({_JOB['kind']}); chờ xong hoặc bấm Dừng"}
        _JOB.update({"id": _JOB["id"] + 1, "status": "running", "kind": kind, "log": [], "stop": False, "started": _time.time(),
                     "ended": None, "result": None, "error": None, "meta": meta})
        jid = _JOB["id"]

    def log(msg):
        with _JOB_LOCK:
            _JOB["log"].append(f"{_time.strftime('%H:%M:%S')} {msg}")
            del _JOB["log"][:-800]

    def runner():
        try:
            res = fn(log, lambda: _JOB["stop"])
            st, err = ("stopped" if _JOB["stop"] else "done"), None
        except Exception as e:  # noqa: BLE001
            res, st, err = None, "error", str(e)[:1500]
            log("✖ " + err[:400])
        with _JOB_LOCK:
            if _JOB["id"] == jid:
                _JOB.update({"status": st, "ended": _time.time(), "result": res, "error": err})

    threading.Thread(target=runner, name=f"cf-arch-job-{jid}", daemon=True).start()
    return 200, {"ok": True, "job": jid}


def job_stop(sess, project_dir: str, body: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    with _JOB_LOCK:
        if _JOB["status"] != "running":
            return 200, {"ok": True, "note": "không có việc đang chạy"}
        _JOB["stop"] = True
    return 200, {"ok": True, "note": "sẽ dừng sau bước đang chạy (không cắt ngang Blender giữa chừng)"}


def flow_state(sess, project_dir: str, query: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    pd, prof = _flow_project(project_dir)
    from .arch import dashboard
    if not pd:
        if project_dir and os.path.isdir(project_dir):     # a project folder with no design yet: show the flow, every step not run
            flow, src = dashboard.load_flow(project_dir, prof)
            return 200, {"project": project_dir, "empty": True, "rev": "", "revisions": [], "flow": flow, "source": src, "state": {}, "profile": prof.brief(),
                         "steps": [dict(s, status="CHƯA_CHẠY", outputs_info=[], last_run={}, newest_output=None) for s in flow["steps"]],
                         "errors": dashboard.validate_flow(flow, prof), "param_spec": {k: v[0].__name__ for k, v in dashboard._PARAM_SPEC.items()},
                         "ai_options": dashboard.step_ai_options(sess.cfg)}
        flow, src = dashboard.load_flow(None)
        return 200, {"project": "", "flow": flow, "source": src, "steps": [], "errors": dashboard.validate_flow(flow), "profile": prof.brief()}
    try:
        out = dashboard.flow_status(pd, _q(query, "rev"), prof)
    except (OSError, ValueError) as e:
        return 400, {"error": str(e)[:400]}
    out["ai_options"] = dashboard.step_ai_options(sess.cfg)
    out["project"] = pd
    return 200, out


def inputs_state(sess, project_dir: str, query: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    pd = _arch_project(project_dir)
    if not pd:
        return 400, {"error": "chưa mở dự án kiến trúc"}
    from .arch import inputs
    return 200, inputs.state(pd)


def inputs_image(sess, project_dir: str, query: dict):
    """-> (code, bytes|dict, ctype)"""
    if not sess.local:
        return 403, {"error": "local only"}, "application/json"
    pd = _arch_project(project_dir)
    if not pd:
        return 400, {"error": "chưa mở dự án kiến trúc"}, "application/json"
    from .arch import inputs
    try:
        data, ct = inputs.image_bytes(pd, _q(query, "name"))
        return 200, data, ct
    except (OSError, ValueError) as e:
        return 404, {"error": str(e)[:200]}, "application/json"


def inputs_save(sess, project_dir: str, body: dict):
    """body: {brief: text} | {undo: true} | {image_name, image_b64} | {image_delete: name}"""
    if not sess.local:
        return 403, {"error": "local only"}
    pd = _arch_project(project_dir)
    if not pd:
        return 400, {"error": "chưa mở dự án kiến trúc"}
    from .arch import inputs
    import base64
    import binascii
    try:
        if body.get("undo"):
            return 200, {"ok": True, **inputs.undo_brief(pd)}
        if "brief" in body:
            return 200, {"ok": True, **inputs.save_brief(pd, body.get("brief"))}
        if body.get("image_b64"):
            try:
                raw = base64.b64decode(str(body["image_b64"]), validate=True)
            except (binascii.Error, ValueError):
                return 400, {"error": "ảnh gửi lên bị hỏng"}
            return 200, {"ok": True, **inputs.save_image(pd, str(body.get("image_name") or ""), raw)}
        if body.get("image_delete"):
            return 200, {"ok": True, **inputs.delete_image(pd, str(body["image_delete"]))}
    except (OSError, ValueError) as e:
        return 400, {"error": str(e)[:300]}
    return 400, {"error": "không có gì để lưu"}


def data_needs_state(sess, project_dir: str, query: dict):
    """What the flow needs from the user (survey, planning figures, prices, signers…) and what is already there."""
    if not sess.local:
        return 403, {"error": "local only"}
    pd = _arch_project(project_dir)
    if not pd:
        return 400, {"error": "chưa mở dự án kiến trúc"}
    from .arch import data_needs
    from .pipelines import registry as PR
    vs = PR.get("arch").versions(pd)
    rev = _q(query, "rev") or (vs[-1] if vs else "")
    if rev and not PR.get("arch").valid_version(rev):
        return 400, {"error": "phiên bản không hợp lệ"}
    items = data_needs.needs(pd, rev, compare=_q(query, "compare") == "1")
    return 200, {"rev": rev, "needs": items, "summary": data_needs.summary(items), "drop_dir": data_needs.DATA_DIR}


def data_needs_save(sess, project_dir: str, body: dict):
    """body: {planning:{…}} | {location:{latitude_deg,longitude_deg,[utc_offset_h],nguon}} | {signers:{role:{name,cert_no}}} | {local:{dia_phuong,nguon_danh_muc,nguoi_doi_chieu,chung_chi}} | {context:{nguon,none|blocks}} | {need, name, b64} (attach) | {need, delete: name}"""
    if not sess.local:
        return 403, {"error": "local only"}
    pd = _arch_project(project_dir)
    if not pd:
        return 400, {"error": "chưa mở dự án kiến trúc"}
    from .arch import data_needs
    import base64
    import binascii
    try:
        if isinstance(body.get("planning"), dict):
            return 200, {"ok": True, **data_needs.save_planning(pd, body["planning"])}
        if isinstance(body.get("location"), dict):
            return 200, {"ok": True, **data_needs.save_location(pd, body["location"])}
        if isinstance(body.get("signers"), dict):
            res = data_needs.save_signers(pd, body["signers"])
            if body.get("remember"):
                res.update(data_needs.remember_signers(body["signers"]))
            return 200, {"ok": True, **res}
        if isinstance(body.get("location_parse"), str):
            return 200, {"ok": True, **data_needs.parse_coordinates(body["location_parse"])}
        if isinstance(body.get("pricebook"), dict):
            from .arch import pricebook_io
            pb = body["pricebook"]
            return 200, {"ok": True, **pricebook_io.save(pd, str(body.get("rev") or ""), pb.get("meta") or {}, pb.get("prices") or {}, "office" if pb.get("scope") == "office" else "project")}
        if isinstance(body.get("pricebook_upload"), dict):
            from .arch import pricebook_io
            up = body["pricebook_upload"]
            try:
                raw = base64.b64decode(str(up.get("b64") or ""), validate=True)
            except (binascii.Error, ValueError):
                return 400, {"error": "tệp gửi lên bị hỏng"}
            if len(raw) > 2_000_000:
                return 400, {"error": "tệp lớn hơn 2 MB"}
            rd = pricebook_io.read_upload(str(up.get("name") or ""), raw)
            known = {r["code"] for r in pricebook_io.table(pd, str(body.get("rev") or ""))["rows"]}
            chk = pricebook_io.validate({"source_id": "x", "effective_from": "2000-01-01"}, rd["prices"], known or None)
            return 200, {"ok": True, "prices": {k: v for k, v in rd["prices"].items() if k in chk["clean"]}, "problems": rd["problems"] + [e for e in chk["errors"] if e.get("row")] , "warnings": chk["warnings"]}
        if isinstance(body.get("rules"), dict):                 # several thresholds, one shared source
            from .arch.design_rules import confirm_rules
            r = body["rules"]
            return 200, {"ok": True, **confirm_rules(r.get("names"), str(r.get("status") or ""), r.get("person"), r.get("cert_no"), r.get("clause"))}
        if isinstance(body.get("rule"), dict):
            from .arch.design_rules import confirm_rule
            r = body["rule"]
            return 200, {"ok": True, **confirm_rule(str(r.get("name") or ""), str(r.get("status") or ""), r.get("person"), r.get("cert_no"), r.get("clause"))}
        if isinstance(body.get("local"), dict):
            return 200, {"ok": True, **data_needs.save_local(pd, body["local"])}
        if isinstance(body.get("context"), dict):
            site = {}
            try:
                revs = sorted(os.listdir(os.path.join(pd, "revisions")))
                rv = str(body.get("rev") or (revs[-1] if revs else ""))
                site = (json.load(open(os.path.join(pd, "revisions", os.path.basename(rv), "design_spec.json"), encoding="utf-8")).get("site") or {}) if rv else {}
            except (OSError, ValueError):
                site = {}
            return 200, {"ok": True, **data_needs.save_context(pd, body["context"], site)}
        if body.get("b64"):
            try:
                raw = base64.b64decode(str(body["b64"]), validate=True)
            except (binascii.Error, ValueError):
                return 400, {"error": "tệp gửi lên bị hỏng"}
            return 200, {"ok": True, **data_needs.save_attachment(pd, str(body.get("need") or ""), str(body.get("name") or ""), raw)}
        if body.get("delete"):
            return 200, {"ok": True, **data_needs.remove_attachment(pd, str(body.get("need") or ""), str(body["delete"]))}
    except (OSError, ValueError) as e:
        return 400, {"error": str(e)[:300]}
    return 400, {"error": "không có gì để lưu"}


def flow_graph(sess, project_dir: str, query: dict):
    """The flow as a graph (steps, ArchViz sub-steps with status and seconds) plus its Mermaid text, for the /studio diagram and its export."""
    if not sess.local:
        return 403, {"error": "local only"}
    pd = _arch_project(project_dir)
    if not pd:
        return 400, {"error": "chưa mở dự án kiến trúc"}
    from .arch import flow_graph as FG
    try:
        g = FG.graph_for(pd, _q(query, "rev"))
    except (OSError, ValueError) as e:
        return 400, {"error": str(e)[:400]}
    return 200, {"graph": g, "mermaid": FG.to_mermaid(g), "json": FG.export_json(g)}


def options_state(sess, project_dir: str, query: dict):
    """The optioneering round of a revision: candidates with Pareto scores, for the "chọn phương án" step in /studio."""
    if not sess.local:
        return 403, {"error": "local only"}
    pd = _arch_project(project_dir)
    if not pd:
        return 400, {"error": "chưa mở dự án kiến trúc"}
    import json as _json
    from .arch import engine as E
    rev = _q(query, "rev") or E.latest_and_next_rev(pd)[0]
    p = os.path.join(E.rev_dir(pd, rev), "options_comparison.json")
    if not os.path.isfile(p):
        return 200, {"rev": rev, "missing": True}
    try:
        with open(p, encoding="utf-8") as f:
            doc = _json.load(f)
    except (OSError, ValueError) as e:
        return 400, {"error": str(e)[:200]}
    return 200, {"rev": rev, "missing": False, "winner_option_id": doc.get("winner_option_id"),
                 "winner_strategy": doc.get("winner_strategy"), "candidates": doc.get("candidates") or []}


def options_choose(sess, project_dir: str, body: dict):
    """User picks a non-winning optioneering candidate: recompile the saved building program with that core_strategy
    into a NEW revision (no LLM), so the pipeline continues on the design the user actually chose."""
    if not sess.local:
        return 403, {"error": "local only"}
    pd = _arch_project(project_dir)
    if not pd:
        return 400, {"error": "chưa mở dự án kiến trúc"}
    import json as _json
    from .arch import engine as E
    from .arch import nl_planner
    strategy = str(body.get("strategy") or "").strip().lower()
    from_rev = str(body.get("rev") or "") or E.latest_and_next_rev(pd)[0]
    src_dir = E.rev_dir(pd, from_rev)
    prog_p = os.path.join(src_dir, "building_program.json")
    if not os.path.isfile(prog_p):
        return 400, {"error": "revision này không có building_program.json để dịch lại phương án"}
    try:
        with open(prog_p, encoding="utf-8") as f:
            program = _json.load(f)
    except (OSError, ValueError) as e:
        return 400, {"error": str(e)[:200]}
    brief_p = os.path.join(src_dir, "adaptive_brief.json")
    brief = None
    if os.path.isfile(brief_p):
        try:
            with open(brief_p, encoding="utf-8") as f:
                brief = _json.load(f)
        except (OSError, ValueError):
            brief = None
    try:
        spec = nl_planner.recompile_program_with_strategy(program, strategy, adaptive_brief=brief)
    except ValueError as e:
        return 400, {"error": str(e)}
    except Exception as e:  # noqa: BLE001
        return 400, {"error": "dịch phương án thất bại: " + str(e)[:300]}
    _, next_rev = E.latest_and_next_rev(pd)
    to_dir = os.path.join(pd, "revisions", next_rev)
    os.makedirs(to_dir, exist_ok=True)
    with open(os.path.join(to_dir, "design_spec.json"), "w", encoding="utf-8") as f:
        _json.dump(spec, f, ensure_ascii=False, indent=2)
    for name in ("building_program.json", "adaptive_brief.json", "options_comparison.json"):
        src = os.path.join(src_dir, name)
        if os.path.isfile(src):
            shutil.copy2(src, os.path.join(to_dir, name))
    return 200, {"ok": True, "to_rev": next_rev, "strategy": strategy}


def flow_save(sess, project_dir: str, body: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    from .arch import dashboard
    pd, prof = _flow_project(project_dir)
    scope = str(body.get("scope") or "office")
    try:
        if body.get("reset"):
            return 200, {"ok": True, "removed": dashboard.reset_flow(scope, pd or None, prof)}
        errs = dashboard.validate_flow(body.get("flow"), prof)
        if body.get("validate_only") or errs:
            return (200 if body.get("validate_only") else 400), {"ok": not errs, "errors": errs, "error": "; ".join(errs) if errs else None}
        return 200, {"ok": True, "path": dashboard.save_flow(body["flow"], scope, pd or None, prof)}
    except (ValueError, OSError) as e:
        return 400, {"error": str(e)[:400]}


def flow_run(sess, project_dir: str, body: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    pd, prof = _flow_project(project_dir)
    if not pd:
        return 400, {"error": "Thư mục làm việc không phải dự án kiến trúc (thiếu revisions/)." if prof.id == "arch" else "chưa mở thư mục dự án"}
    from .arch import dashboard
    rev = str(body.get("rev") or "")
    start, stop_after = (str(body.get("start") or "") or None), (str(body.get("stop_after") or "") or None)
    only = [str(x) for x in body.get("only") or []] or None
    params = body.get("params") if isinstance(body.get("params"), dict) else None
    if params:
        probe = {"steps": [{"id": k, "params": v} for k, v in params.items() if isinstance(v, dict)]}
        errs = [e for e in dashboard.validate_flow(probe, prof) if "thứ tự" not in e]
        if errs:
            return 400, {"error": "; ".join(errs)}
    by = str(body.get("by") or "")[:80]
    rerun_of = str(body.get("rerun_of") or "")
    return _start_job("flow", lambda log, stop: dashboard.run_flow(pd, rev, start=start, stop_after=stop_after, params=params,
                                                                  only=only, should_stop=stop, log=log, by=by, rerun_of=rerun_of, profile=prof),
                      {"rev": rev, "start": start, "stop_after": stop_after, "only": only})


def runs_list(sess, project_dir: str, query: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    pd, prof = _flow_project(project_dir)
    if not pd:
        return 200, {"rev": "", "runs": []}
    from .arch import dashboard
    try:
        return 200, dashboard.list_runs(pd, _q(query, "rev"), int(_q(query, "limit", "50") or 50))
    except (OSError, ValueError) as e:
        return 400, {"error": str(e)[:400]}


def run_detail(sess, project_dir: str, query: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    pd, prof = _flow_project(project_dir)
    from .arch import dashboard
    rev = _q(query, "rev")
    if not pd or not prof.valid_version(rev):
        return 400, {"error": "bad request"}
    try:
        return 200, dashboard.run_detail(pd, rev, _q(query, "id"))
    except (OSError, ValueError) as e:
        return 400, {"error": str(e)[:400]}


def step_files(sess, project_dir: str, query: dict):
    """The real files behind a step's inputs and outputs (folders opened), so /studio can show them in place."""
    if not sess.local:
        return 403, {"error": "local only"}
    pd, prof = _flow_project(project_dir)
    from .arch import dashboard, flow_files
    rev = _q(query, "rev") or (dashboard._default_rev(pd, prof) if pd else "")
    step = _q(query, "step")
    if not pd or not prof.valid_version(rev) or not re.match(r"^[a-z_0-9]{1,40}$", step):
        return 400, {"error": "bad request"}
    try:
        return 200, flow_files.step_files(pd, rev, step)
    except OSError as e:
        return 400, {"error": str(e)[:300]}


def renders_state(sess, project_dir: str, query: dict):
    """All pictures and videos made so far by any step of the project's pipeline (shown on the pipeline page without opening a step)."""
    if not sess.local:
        return 403, {"error": "local only"}
    pd, prof = _flow_project(project_dir)
    from .arch import dashboard, flow_files
    rev = _q(query, "rev") or (dashboard._default_rev(pd, prof) if pd else "")
    if not pd or not prof.valid_version(rev):
        return 200, {"rev": rev, "groups": [], "count": 0}
    try:
        return 200, flow_files.renders(pd, rev)
    except OSError as e:
        return 400, {"error": str(e)[:300]}


def requirements_state(sess, project_dir: str, query: dict):
    """The requirement matrix of a revision as last written by the 'requirements' step (no model call here)."""
    if not sess.local:
        return 403, {"error": "local only"}
    pd = _arch_project(project_dir)
    from .arch import engine as E, req_matrix
    rev = _q(query, "rev") or (E.latest_and_next_rev(pd)[0] if pd else "")
    if not pd or not re.match(r"^rev\d{1,4}$", str(rev or "")):
        return 400, {"error": "bad request"}
    p = os.path.join(E.rev_dir(pd, rev), req_matrix.OUT)
    if not os.path.isfile(p):
        return 200, {"rev": rev, "missing": True}
    with open(p, encoding="utf-8") as f:
        doc = json.load(f)
    doc.pop("brief", None)
    doc["summary"] = req_matrix.summary_line(doc) if doc.get("rows") else ""
    doc["mtime"] = os.path.getmtime(p)
    return 200, doc


def flow_rerun(sess, project_dir: str, body: dict):
    """Rewind & replay: run again exactly what an earlier run asked for (same steps and per-run params)."""
    if not sess.local:
        return 403, {"error": "local only"}
    pd, prof = _flow_project(project_dir)
    from .arch import dashboard
    rev = str(body.get("rev") or "")
    if not pd or not prof.valid_version(rev):
        return 400, {"error": "bad request"}
    try:
        req = dashboard.rerun_request(pd, rev, str(body.get("id") or ""))
    except (OSError, ValueError) as e:
        return 400, {"error": str(e)[:400]}
    return flow_run(sess, project_dir, {**req, "rev": rev, "by": body.get("by"), "rerun_of": str(body.get("id"))})


def edit_summary_state(sess, project_dir: str, query: dict):
    """What the pipeline's 'edit' stage recorded for a revision (edit/edit_summary.json), plus how many changes wait in the basket."""
    if not sess.local:
        return 403, {"error": "local only"}
    pd = _arch_project(project_dir)
    rev = _q(query, "rev")
    if not pd or not re.fullmatch(r"rev\d{1,4}", rev or ""):
        return 400, {"error": "bad request"}
    from .arch import edit_stage
    p = os.path.join(pd, "revisions", rev, edit_stage.REL)
    ready = edit_stage.model_ready(pd, rev)
    if not os.path.isfile(p):
        return 200, {"rev": rev, "missing": True, "model_ready": ready}
    with open(p, encoding="utf-8") as f:
        return 200, dict(json.load(f), model_ready=ready)


def locks_state(sess, project_dir: str, query: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    pd = _arch_project(project_dir)
    if not pd:
        return 200, {"locks": {}, "elements": []}
    from .arch import dashboard
    rev = _q(query, "rev") or arch_engine.latest_and_next_rev(pd)[0]
    d = dashboard.load_locks(pd)
    return 200, {"rev": rev, "locks": d.get("locks") or {}, "history": (d.get("history") or [])[-40:], "elements": dashboard.element_index(pd, rev)}


def locks_set(sess, project_dir: str, body: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    pd = _arch_project(project_dir)
    if not pd:
        return 400, {"error": "chưa mở dự án kiến trúc"}
    from .arch import dashboard
    try:
        return 200, {"ok": True, **dashboard.set_lock(pd, str(body.get("id") or ""), str(body.get("by") or ""), str(body.get("note") or ""),
                                                      unlock=bool(body.get("unlock")))}
    except ValueError as e:
        return 400, {"error": str(e)}


def check_actions_state(sess, project_dir: str, query: dict):
    """Actionable remediation hints & controlled waivers for a pipeline check step."""
    if not sess.local:
        return 403, {"error": "local only"}
    pd = _arch_project(project_dir)
    if not pd:
        return 400, {"error": "chưa mở dự án kiến trúc"}
    from .arch import check_actions, engine as E
    rev = _q(query, "rev") or E.latest_and_next_rev(pd)[0]
    step = _q(query, "step")
    if not re.fullmatch(r"rev\d{1,4}", str(rev or "")) or not step:
        return 400, {"error": "bad request"}
    return 200, check_actions.inspect_step_findings(pd, rev, step)


def waiver_set(sess, project_dir: str, body: dict):
    """Save or clear a controlled note-and-waive decision (local only; refuses hard blockers)."""
    if not sess.local:
        return 403, {"error": "local only"}
    pd = _arch_project(project_dir)
    if not pd:
        return 400, {"error": "chưa mở dự án kiến trúc"}
    from .arch import check_actions, engine as E
    rev = str(body.get("rev") or "") or E.latest_and_next_rev(pd)[0]
    if not re.fullmatch(r"rev\d{1,4}", rev or ""):
        return 400, {"error": "bad request"}
    try:
        res = check_actions.set_waiver(
            pd,
            rev,
            str(body.get("id") or ""),
            str(body.get("by") or ""),
            str(body.get("note") or ""),
            step_id=str(body.get("step") or ""),
            title=str(body.get("title") or ""),
            remove=bool(body.get("remove")),
        )
        return 200, {"ok": True, **res}
    except ValueError as e:
        return 400, {"error": str(e)}


def assets_state(sess, project_dir: str, query: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    pd = _arch_project(project_dir)
    if not pd:
        return 200, {"fixtures": [], "dressing": [], "has_scene": False, "note": "chưa mở dự án kiến trúc"}
    from .arch import dashboard
    try:
        return 200, dashboard.asset_slots(pd, _q(query, "rev"), cfg=sess.cfg)
    except (OSError, ValueError) as e:
        return 400, {"error": str(e)[:400]}


def assets_search(sess, project_dir: str, query: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    from .arch.archviz import asset_search
    kind = _q(query, "kind", "model_3d")
    if kind not in ("model_3d", "pbr_texture", "hdri_sky"):
        return 400, {"error": "kind không hợp lệ"}
    try:
        res = asset_search.search(_q(query, "q")[:200], kind=kind, category=_q(query, "category")[:60],
                                  limit=min(80, int(_q(query, "limit", "40") or 40)), online=_q(query, "online", "1") != "0", cfg=sess.cfg,
                                  target_mm=[float(x) for x in _q(query, "target_mm").split(",")] if re.match(r"^\d+(\.\d+)?(,\d+(\.\d+)?){2}$", _q(query, "target_mm")) else None)
    except (OSError, ValueError) as e:
        return 400, {"error": str(e)[:400]}
    for r in res["results"]:
        if r.get("thumbnail_url"):
            r["thumb"] = "/api/arch/assets/thumb?u=" + urllib.parse.quote(r["thumbnail_url"], safe="")
    return 200, res


def furnish_thumb(sess, project_dir: str, query: dict):
    """Illustration of a catalog item that has no model file (arch/thumbs.py). Read-only catalog data, so guests of the editor may load it."""
    from .arch import furnish, thumbs
    sku = _q(query, "sku")
    it = furnish._items().get(sku) if re.fullmatch(r"[A-Za-z0-9_.\-]{1,80}", sku or "") else None
    if not it:
        return 404, {"error": "không có món này"}, "application/json"
    return 200, thumbs.svg(dict(it, id=sku)).encode("utf-8"), "image/svg+xml"


def assets_thumb(sess, project_dir: str, query: dict):
    """-> (code, bytes|dict, ctype)"""
    if not sess.local:
        return 403, {"error": "local only"}, "application/json"
    from .arch.archviz import asset_search
    try:
        data, ct = asset_search.thumbnail(_q(query, "u"), cfg=sess.cfg)
        return 200, data, ct
    except Exception as e:  # noqa: BLE001
        return 404, {"error": str(e)[:200]}, "application/json"


def assets_import(sess, project_dir: str, body: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    from .arch.archviz import asset_search
    if not _IMPORT_LOCK.acquire(blocking=False):
        return 409, {"error": "đang tải một mẫu khác — chờ xong rồi tải tiếp"}
    try:
        res = asset_search.import_online(str(body.get("provider") or ""), str(body.get("provider_id") or ""), str(body.get("kind") or "model_3d"),
                                         str(body.get("category") or ""), str(body.get("by") or ""),
                                         tags=[str(t)[:40] for t in (body.get("tags") or [])][:20], cfg=sess.cfg)
        return 200, {"ok": True, **res}
    except Exception as e:  # noqa: BLE001
        return 400, {"error": str(e)[:400]}
    finally:
        _IMPORT_LOCK.release()


def library_state(sess, project_dir: str, query: dict):
    """The user's own collection of downloaded assets + the categories a download can be filed under."""
    if not sess.local:
        return 403, {"error": "local only"}
    from .arch.archviz import asset_search, library
    kind = _q(query, "kind")
    if kind and kind not in library.KINDS:
        return 400, {"error": "kind không hợp lệ"}
    status = _q(query, "status", "all")
    if status not in ("all",) + library.ALLOWED_STATUS:
        return 400, {"error": "status không hợp lệ"}
    try:
        res = library.list_library(sess.cfg, kind=kind, q=_q(query, "q")[:100], status=status)
    except (OSError, ValueError) as e:
        return 400, {"error": str(e)[:400]}
    for r in res["assets"]:
        if r.get("thumbnail_url"):
            r["thumb"] = "/api/arch/assets/thumb?u=" + urllib.parse.quote(r["thumbnail_url"], safe="")
    res["categories"] = library.categories(asset_search.load_rules())
    from .arch.archviz import vault
    res["licenses"] = [{"id": k, "commercial_render": bool(v.get("commercial_render")), "redistribute_model": bool(v.get("redistribute_model")),
                        "requires_attribution": bool(v.get("requires_attribution")), "note": v.get("_note", "")}
                       for k, v in (vault._catalog().get("license_policies") or {}).items() if isinstance(v, dict)]
    res["mount_types"] = list(vault.MOUNT_TYPES)
    res["providers"] = [p for p in (asset_search.load_rules().get("providers", {}).get("order") or []) if p != "local"]
    return 200, res


def library_set(sess, project_dir: str, body: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    from .arch.archviz import library
    try:
        return 200, {"ok": True, **library.set_status(str(body.get("asset_id") or ""), str(body.get("status") or ""), str(body.get("by") or ""), cfg=sess.cfg)}
    except (ValueError, OSError) as e:
        return 400, {"error": str(e)[:300]}


_IMPORT_LOCK = threading.Lock()
UPLOAD_MAX_BYTES = 40_000_000
_SAFE_NAME = re.compile(r"^[A-Za-z0-9_\-. ()]{1,120}$")


def assets_upload(sess, project_dir: str, body: dict):
    """The user's OWN 3D model into the collection (studio vault): normalised to real metres in headless Blender, licence taken from the office's
    licence list, never approved without a named person. An unknown licence is quarantined."""
    if not sess.local:
        return 403, {"error": "local only"}
    import base64
    import binascii
    import tempfile
    from .arch.archviz import vault
    name = os.path.basename(str(body.get("filename") or ""))
    if not _SAFE_NAME.match(name) or not name.lower().endswith(vault.MODEL_EXTS):
        return 400, {"error": "tên tệp không hợp lệ hoặc định dạng không hỗ trợ (cho phép %s)" % ", ".join(vault.MODEL_EXTS)}
    try:
        raw = base64.b64decode(str(body.get("data_b64") or ""), validate=True)
    except (binascii.Error, ValueError):
        return 400, {"error": "dữ liệu tệp không đọc được"}
    if not raw:
        return 400, {"error": "tệp rỗng"}
    if len(raw) > UPLOAD_MAX_BYTES:
        return 400, {"error": "tệp lớn hơn %d MB" % (UPLOAD_MAX_BYTES // 1_000_000)}
    phys = None
    ps = str(body.get("phys_size_mm") or "").strip()
    if ps:
        try:
            phys = [int(float(v)) for v in re.split(r"[x×*, ]+", ps.lower()) if v]
            assert len(phys) == 3 and all(0 < v < 50000 for v in phys)
        except (ValueError, AssertionError):
            return 400, {"error": "kích thước thật phải dạng DàixRộngxCao theo mm, ví dụ 450x520x820"}
    if not _IMPORT_LOCK.acquire(blocking=False):
        return 409, {"error": "đang xử lý một mẫu khác — chờ xong rồi thêm tiếp"}
    try:
        with tempfile.TemporaryDirectory(prefix="cf-upload-") as td:
            src = os.path.join(td, name)
            with open(src, "wb") as f:
                f.write(raw)
            res = vault.import_asset(src, "model_3d", str(body.get("category") or ""), str(body.get("license_id") or ""),
                                     tags=[str(t)[:40] for t in (body.get("tags") or [])][:20], phys_size_mm=phys,
                                     mount_type=str(body.get("mount_type") or "floor"), approved_by=None,
                                     source_note=str(body.get("source_note") or "")[:300], cfg=sess.cfg)
        from .arch.archviz import asset_search
        asset_search._log_event(sess.cfg, {"ts": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(), "event": "upload",
                                           "asset_id": res["asset_id"], "by": str(body.get("by") or "").strip(), "license": res["license"]["id"], "status": res["review_status"]})
        return 200, {"ok": True, **{k: res[k] for k in ("asset_id", "category", "review_status", "dimensions_mm")}, "license_id": res["license"]["id"]}
    except (ValueError, FileNotFoundError, RuntimeError, OSError) as e:
        return 400, {"error": str(e)[:400]}
    finally:
        _IMPORT_LOCK.release()


def assets_approve(sess, project_dir: str, body: dict):
    """A named person accepts the licence of an uploaded model (PENDING_REVIEW -> APPROVED). The machine never approves."""
    if not sess.local:
        return 403, {"error": "local only"}
    from .arch.archviz import vault
    try:
        return 200, {"ok": True, **vault.approve_asset(str(body.get("asset_id") or ""), str(body.get("by") or ""), cfg=sess.cfg)}
    except KeyError:
        return 400, {"error": "không có mẫu này"}
    except (ValueError, OSError) as e:
        return 400, {"error": str(e)[:300]}


def assets_choose(sess, project_dir: str, body: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    pd = _arch_project(project_dir)
    if not pd:
        return 400, {"error": "chưa mở dự án kiến trúc"}
    from .arch.archviz import asset_search
    try:
        yaw = body.get("yaw_deg")
        res = asset_search.set_choice(pd, str(body.get("key") or ""), str(body.get("by") or ""), asset_id=str(body.get("asset_id") or "") or None,
                                      yaw_deg=(float(yaw) if yaw not in (None, "") else None), keep_procedural=bool(body.get("keep_procedural")),
                                      remove=bool(body.get("remove")), clear=bool(body.get("clear")), note=str(body.get("note") or ""), cfg=sess.cfg)
        return 200, {"ok": True, "choice": res}
    except (ValueError, OSError) as e:
        return 400, {"error": str(e)[:400]}


def shot_image(sess, project_dir: str, query: dict):
    """A final ArchViz render of a revision (name only, no path)."""
    if not sess.local:
        return 403, {"error": "local only"}, "application/json"
    pd = _arch_project(project_dir)
    name, rev = _q(query, "name"), _q(query, "rev")
    if not pd or not re.match(r"^[A-Za-z0-9_.\-]{1,120}\.png$", name) or not re.match(r"^[A-Za-z0-9_\-]{1,40}$", rev):
        return 400, {"error": "bad request"}, "application/json"
    sub = "previous_run" if _q(query, "set") == "previous" else "final"
    p = os.path.join(arch_engine.rev_dir(pd, rev), "archviz", "renders", sub, name)
    if not os.path.isfile(p):
        return 404, {"error": "không có ảnh"}, "application/json"
    with open(p, "rb") as f:
        return 200, f.read(), "image/png"


def roles_state(sess, project_dir: str, query: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    from .arch import dashboard
    return 200, dashboard.ai_roles(sess.cfg, _arch_project(project_dir), _q(query, "rev"))


def roles_save(sess, project_dir: str, body: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    from . import config as _config
    from .arch import dashboard
    try:
        clean = dashboard.save_ai_roles(body.get("values") or {}, sess.cfg)
    except ValueError as e:
        return 400, {"error": str(e)}
    sess.cfg.update(clean)
    try:
        fresh = _config.load()
        sess.cfg.update({k: fresh.get(k) for k in clean})
    except Exception:  # noqa: BLE001
        pass
    return 200, {"ok": True, "saved": clean}


def _latest_rev(pd: str) -> str:
    d = os.path.join(pd, "revisions")
    revs = sorted((n for n in (os.listdir(d) if os.path.isdir(d) else []) if re.fullmatch(r"rev\d+", n)), key=lambda n: int(n[3:]))
    return revs[-1] if revs else "rev1"


def edit_propose(sess, project_dir: str, body: dict):
    """Say what to change -> readable preview (nothing is written). `patch` may be sent directly (no model); otherwise `request` goes to the worker model,
    which can only answer with the fixed list of operations; every operation is then validated against the design."""
    _e = _staff_only(sess)
    if _e:
        return _e
    pd = _arch_project(project_dir)
    if not pd:
        return 400, {"error": "chưa mở dự án kiến trúc"}
    from .arch import chat_edit, engine, nl_planner
    rev = str(body.get("rev") or "") or _latest_rev(pd)
    if not re.fullmatch(r"rev\d+", rev):
        return 400, {"error": "revision không hợp lệ"}
    try:
        spec, _ = engine.load_spec(pd, rev)
    except (OSError, ValueError) as e:
        return 400, {"error": str(e)[:300]}
    patch, usage, note = body.get("patch"), {}, ""
    if not isinstance(patch, dict):
        text = str(body.get("request") or "").strip()
        if not text:
            return 400, {"error": "hãy gõ điều cần sửa"}
        if len(text) > 1200:
            return 400, {"error": "câu quá dài (tối đa 1200 ký tự)"}
        from . import advisors
        wmode, w_mod, w_eff = advisors.parse_model_spec(sess.cfg.get("worker") or "qwen", sess.cfg)

        def ask(system, user, **_kw):
            reply, u = advisors.chat_model(sess.cfg, wmode, sess.llm, system, user, timeout=_tn.get("arch.cli.ask_worker.timeout_s"), max_tokens=2048, temperature=0.1,
                                           submodel=(w_mod or sess.cfg.get("worker_model") or None), effort=(w_eff or sess.cfg.get("worker_effort") or None))
            return reply, u or {}
        try:
            patch, usage = nl_planner.patch_from_nl(text, spec, ask)
        except Exception as e:  # noqa: BLE001
            return 502, {"error": "mô hình không trả được bản sửa hợp lệ: " + str(e)[:300]}
        note = str(patch.get("note") or patch.get("summary") or "")
    if patch.get("clarify") and not patch.get("operations"):
        return 200, {"ok": True, "rev": rev, "clarify": str(patch["clarify"])[:400], "patch": patch, "usage": usage or {}}
    pv = chat_edit.preview(spec, patch, pd)
    return 200, {"ok": True, "rev": rev, "patch": patch, "note": note, "preview": pv, "usage": usage or {}}


def _furnish_spec(project_dir: str, rev_q: str):
    pd = _arch_project(project_dir)
    if not pd:
        return None, None, None, (400, {"error": "chưa mở dự án kiến trúc"})
    from .arch import engine
    rev = str(rev_q or "") or _latest_rev(pd)
    if not re.fullmatch(r"rev\d+", rev):
        return None, None, None, (400, {"error": "revision không hợp lệ"})
    try:
        from .arch import change_set
        spec = change_set.working_spec(pd, rev)               # with the basket applied: the next proposal is checked against what the design will be
    except (OSError, ValueError) as e:
        return None, None, None, (400, {"error": str(e)[:300]})
    return pd, rev, spec, None


def _with_base(furnish, change_set, pd, rev, draft, spec, cfg=None):
    st = furnish.state(spec, cfg=cfg, project_dir=pd)
    if draft["items"] and draft["base_rev"] == rev:
        furnish.annotate_base(st, change_set._spec(pd, rev))
    return st


def furnish_state(sess, project_dir: str, query: dict):
    """What a customer may swap or add, room by room (read-only)."""
    _e = _any_editor_role(sess)
    if _e:
        return _e
    pd, rev, spec, err = _furnish_spec(project_dir, (query.get("rev") or [""])[0])
    if err:
        return err
    from .arch import furnish
    from .arch import change_set
    d = change_set.load(pd)
    return 200, {"ok": True, "rev": rev, "latest": change_set._latest(pd), "role": role_of(sess), "project": spec.get("name") or spec.get("project_id"), "basket": len(d["items"]) if d["base_rev"] == rev else 0, **furnish.compact(_with_base(furnish, change_set, pd, rev, d, spec, cfg=getattr(sess, "cfg", None)))}


def _num_or0(v):
    try:
        return int(round(float(v)))
    except (TypeError, ValueError):
        return 0


def furnish_fit(sess, project_dir: str, query: dict):
    """Alternatives of one item that do not fit its place (reason each), for the swap dialog."""
    _e = _any_editor_role(sess)
    if _e:
        return _e
    pd, rev, spec, err = _furnish_spec(project_dir, (query.get("rev") or [""])[0])
    if err:
        return err
    from .arch import furnish
    return 200, {"ok": True, "no_fit": furnish.fit_check(spec, (query.get("id") or [""])[0])}


def furnish_models(sess, project_dir: str, query: dict):
    """The editor's model search. Library models not yet in the catalog are listed for the architect only (a guest can only pick what
    is already a catalog item); the online providers are searched only from the server itself (like the studio's own search)."""
    _e = _any_editor_role(sess)
    if _e:
        return _e
    if role_of(sess) != "staff":
        return 200, {"results": [], "can_use_library": False}
    from .arch import custom_items
    online = (query.get("online") or ["0"])[0] == "1" and sess.local
    try:
        rows = custom_items.find((query.get("q") or [""])[0], sess.cfg, online=online)
    except (OSError, ValueError) as e:
        return 400, {"error": str(e)[:300]}
    from .arch.archviz import viewer_glb
    cfg = getattr(sess, "cfg", None)
    for r in rows:
        if r.get("thumbnail_url"):
            r["thumb"] = "/api/arch/assets/thumb?u=" + urllib.parse.quote(r["thumbnail_url"], safe="")
        if r.get("in_library") and r.get("asset_id"):
            r["warm"] = viewer_glb.is_asset_warm(str(r["asset_id"]), cfg=cfg)
        if r.get("sku"):
            r["glb_url"] = "/api/arch/furnish/model_glb?sku=" + urllib.parse.quote(str(r["sku"]), safe="")
        elif r.get("in_library") and r.get("asset_id"):
            if viewer_glb.resolve_asset_glb(str(r["asset_id"]), cfg=cfg, allow_convert=False):
                r["glb_url"] = "/api/arch/furnish/model_glb?asset_id=" + urllib.parse.quote(str(r["asset_id"]), safe="")
    return 200, {"results": rows, "can_use_library": True, "online": online}


def furnish_prewarm_state(sess, project_dir: str, query: dict):
    _e = _any_editor_role(sess)
    if _e:
        return _e
    from .arch.archviz import viewer_glb
    return 200, {"ok": True, **viewer_glb.prewarm_status()}


def furnish_prewarm(sess, project_dir: str, body: dict):
    _e = _staff_only(sess)
    if _e:
        return _e
    from .arch.archviz import viewer_glb
    aids = body.get("asset_ids") if isinstance(body, dict) and isinstance(body.get("asset_ids"), list) else None
    return 200, {"ok": True, **viewer_glb.start_prewarm(getattr(sess, "cfg", None), aids)}


def furnish_use_model(sess, project_dir: str, body: dict):
    """Make a library model a catalog item (downloading it first when it is an online result); the page then proposes adding it."""
    _e = _staff_only(sess)
    if _e:
        return _e
    from .arch import custom_items
    pd = _arch_project(project_dir)
    by = str(body.get("by") or "").strip()
    try:
        if body.get("asset_id"):
            res = custom_items.register(str(body["asset_id"]), by, sess.cfg, pd, name=str(body.get("name") or ""))
        else:
            if not sess.local:
                return 403, {"error": "tải mẫu từ internet chỉ làm được tại máy chủ"}
            if not _IMPORT_LOCK.acquire(blocking=False):
                return 409, {"error": "đang tải một mẫu khác — chờ xong rồi thử lại"}
            try:
                res = custom_items.use_online(str(body.get("provider") or ""), str(body.get("provider_id") or ""), str(body.get("category") or ""), by, sess.cfg, pd)
            finally:
                _IMPORT_LOCK.release()
    except Exception as e:  # noqa: BLE001 - network / provider errors are reported, never crash the handler
        return 400, {"error": str(e)[:400]}
    if res.get("sku") and not res.get("glb_url"):
        res["glb_url"] = "/api/arch/furnish/model_glb?sku=" + urllib.parse.quote(str(res["sku"]), safe="")
    return 200, {"ok": True, **res}


def furnish_gen_engines(sess, project_dir: str, query: dict):
    """List available AI prompt & open-source multi-view image-to-3D engines."""
    _e = _any_editor_role(sess)
    if _e:
        return _e
    if role_of(sess) != "staff":
        return 200, {"ok": True, "can_generate": False, "gpu": {"available": False}, "engines": []}
    from .arch import model_gen
    return 200, {"ok": True, "can_generate": True, **model_gen.list_engines(getattr(sess, "cfg", None))}


def furnish_generate_model(sess, project_dir: str, body: dict):
    """Generate a 3D `.glb` from an AI prompt/reference photo or open-source multi-view photos and save it into the collection."""
    _e = _staff_only(sess)
    if _e:
        return _e
    if not isinstance(body, dict):
        return 400, {"error": "dữ liệu không hợp lệ"}
    if not _IMPORT_LOCK.acquire(blocking=False):
        return 409, {"error": "đang xử lý một mẫu 3D khác — chờ xong rồi thử lại"}
    from .arch import model_gen
    pd = _arch_project(project_dir)
    by = str(body.get("by") or "").strip()
    try:
        res = model_gen.generate_and_save(body, by, getattr(sess, "cfg", None), pd)
    except ValueError as e:
        return 400, {"error": str(e)[:300]}
    except Exception as e:  # noqa: BLE001
        return 500, {"error": str(e)[:300]}
    finally:
        _IMPORT_LOCK.release()
    thumb_path = res.pop("thumb_path", "")
    res["glb_url"] = "/api/arch/furnish/model_glb?sku=" + urllib.parse.quote(str(res["sku"]), safe="")
    res["thumb"] = ("/api/arch/assets/thumb?u=" + urllib.parse.quote("file:" + thumb_path, safe="")) if thumb_path else ""
    return 200, res


def furnish_snap(sess, project_dir: str, query: dict):
    """Live preview while dragging: where would the item land, and is that allowed? (fast: positions only, no gates). Query: rev, x, y, and either
    sku + storey_id (adding) or move_id (moving an existing item); optional rot, snap=0 to switch snapping off."""
    _e = _any_editor_role(sess)
    if _e:
        return _e
    pd, rev, spec, err = _furnish_spec(project_dir, (query.get("rev") or [""])[0])
    if err:
        return err
    from .arch import chat_edit, furnish
    q = lambda k, d="": (query.get(k) or [d])[0]
    try:
        x, y = float(q("x")), float(q("y"))
    except ValueError:
        return 400, {"error": "toạ độ không hợp lệ"}
    rot = q("rot")
    rot = int(float(rot)) if rot not in ("",) else None
    mid = q("move_id")
    if mid:
        fx = next((f for f in spec.get("fixtures") or [] if f.get("id") == mid), None)
        if fx is None:
            return 200, {"ok": False, "errors": ["không tìm thấy món"]}
        sku, storey = fx["sku"], fx["storey_id"]
        rot = rot if rot is not None else fx.get("rot_deg")
    else:
        sku, storey = q("sku"), q("storey_id")
        if sku not in furnish._items():
            return 200, {"ok": False, "errors": ["không có món này trong danh mục"]}
    pose = furnish.snap_pose(spec, storey, sku, x, y, rot, mid or "") if q("snap", "1") != "0" else {"pos_mm": [round(x / 50) * 50, round(y / 50) * 50], "rot_deg": int(rot or 0), "snapped": ""}
    zone = chat_edit.zone_near(spec, storey, pose["pos_mm"][0], pose["pos_mm"][1])
    sp = {"id": zone["space_id"] if zone else ""}
    if mid:
        patch = {"operations": [{"op": "move_element", "target_id": mid, "pos_mm": pose["pos_mm"], "rot_deg": pose["rot_deg"]}]}
    else:
        patch = furnish.add_patch(spec, sp["id"], sku, pose["pos_mm"], pose["rot_deg"])
    errs = [e["error"] for e in chat_edit.validate_patch(spec, patch)]
    fp = (furnish._items().get(sku) or {}).get("bbox_mm")
    st_obj = next((s_ for s_ in (spec.get("storeys") or []) if s_["id"] == storey), None) or {"elevation_mm": 0, "height_mm": 3300}
    z_mm = chat_edit._mount_z(st_obj, furnish._items().get(sku) or {})
    return 200, {"ok": not errs, "errors": errs[:3], "zone": zone, "bbox_mm": fp, "z": z_mm, **pose}


def furnish_propose(sess, project_dir: str, body: dict):
    """Turn a customer's click into a patch and preview it (nothing written): body {rev, kind: swap|add|remove, target_id | space_id, sku}."""
    _e = _any_editor_role(sess)
    if _e:
        return _e
    pd, rev, spec, err = _furnish_spec(project_dir, str(body.get("rev") or ""))
    if err:
        return err
    from .arch import chat_edit, furnish
    kind = str(body.get("kind") or "")
    try:
        if kind == "swap":
            patch = furnish.swap_patch(str(body.get("target_id") or ""), str(body.get("sku") or ""))
            pv = chat_edit.preview(spec, patch, pd, quick=body.get("quick") is True)
        elif kind == "remove":
            patch = furnish.remove_patch(str(body.get("target_id") or ""))
            pv = chat_edit.preview(spec, patch, pd, quick=body.get("quick") is True)
        elif kind == "move":
            rot = body.get("rot_deg")
            target_sid = str(body.get("storey_id") or "").strip() or None
            if body.get("snap") and body.get("pos_mm"):            # dragged: land where the snap says (against a wall, back to it)
                fx = next((f for f in spec.get("fixtures") or [] if f.get("id") == str(body.get("target_id") or "")), None)
                if fx is None:
                    return 200, {"ok": False, "error": "không tìm thấy món cần dời"}
                pose = furnish.snap_pose(spec, target_sid or fx["storey_id"], fx["sku"], float(body["pos_mm"][0]), float(body["pos_mm"][1]), rot if rot is not None else fx.get("rot_deg"), fx["id"])
                body = dict(body, dx_mm=pose["pos_mm"][0] - fx["pos_mm"][0], dy_mm=pose["pos_mm"][1] - fx["pos_mm"][1], rot_deg=pose["rot_deg"])
                rot = body["rot_deg"]
            patch = furnish.move_patch(str(body.get("target_id") or ""), _num_or0(body.get("dx_mm")), _num_or0(body.get("dy_mm")), None if rot is None else _num_or0(rot), None if body.get("z_mm") is None else _num_or0(body.get("z_mm")), storey_id=target_sid, size_mm=body.get("size_mm"))
            pv = chat_edit.preview(spec, patch, pd, quick=body.get("quick") is True)
        elif kind == "attr":                                    # change an attribute of the same object; which ones is the standard's decision (edit_schema)
            from .arch import edit_schema
            patch = edit_schema.attribute_patch(spec, str(body.get("target_id") or ""), body.get("changes"))
            pv = chat_edit.preview(spec, patch, pd, quick=body.get("quick") is True)
        elif kind == "replace":
            if (furnish._items().get(str(body.get("sku") or "")) or {}).get("category") not in furnish.ADD_CATEGORIES:
                return 200, {"ok": False, "error": "món này không đặt vào phòng được"}
            patch = furnish.replace_patch(spec, str(body.get("target_id") or ""), str(body.get("sku") or ""))
            pv = chat_edit.preview(spec, patch, pd, quick=body.get("quick") is True)
        elif kind == "palette":
            patch = furnish.palette_patch(str(body.get("key") or ""), str(body.get("hex") or ""))
            pv = chat_edit.preview(spec, patch, pd, quick=body.get("quick") is True)
        elif kind == "add":
            if (furnish._items().get(str(body.get("sku") or "")) or {}).get("category") not in furnish.ADD_CATEGORIES:
                return 200, {"ok": False, "error": "món này không thêm vào phòng được"}
            if body.get("pos_mm"):                 # dropped at a point (drag and drop / tap to place): that spot, not a search
                try:
                    px, py = float(body["pos_mm"][0]), float(body["pos_mm"][1])
                except (TypeError, ValueError, IndexError, KeyError):
                    return 400, {"error": "vị trí thả không hợp lệ"}
                sid_in = str(body.get("storey_id") or "")
                z_in = None if body.get("z_mm") is None else _num_or0(body.get("z_mm"))
                zone = _chat_edit.zone_near(spec, sid_in, px, py)
                sp = {"id": zone["space_id"] if zone else ""}
                rot_in = body.get("rot_deg")
                pose = (furnish.snap_pose(spec, sid_in, str(body.get("sku") or ""), px, py, rot_in) if body.get("snap", True)
                        else {"pos_mm": [int(round(px)), int(round(py))], "rot_deg": int(rot_in or 0)})
                patch = furnish.add_patch(spec, sp["id"], str(body.get("sku") or ""), pose["pos_mm"], pose["rot_deg"], z_mm=z_in, storey_id=sid_in or None)
                r = {"patch": patch, "preview": chat_edit.preview(spec, patch, pd, quick=body.get("quick") is True)}
            else:
                r = furnish.propose_add(spec, str(body.get("space_id") or ""), str(body.get("sku") or ""), pd)
            patch, pv = r["patch"], r["preview"]
            if r.get("note"):
                pv["warnings"] = list(pv.get("warnings") or []) + [r["note"]]
        else:
            return 400, {"error": "kind phải là swap, add, remove, move, attr, replace hoặc palette"}
    except ValueError as e:
        return 200, {"ok": False, "error": str(e)}
    cat = furnish._items()
    delta = 0
    for op in patch["operations"]:
        if op["op"] == "add_fixture":
            delta += int((cat.get(op["sku"]) or {}).get("price_vnd_demo") or 0)
        elif op["op"] == "remove_element":
            fx = next((f for f in spec.get("fixtures") or [] if f["id"] == op["target_id"]), None)
            delta -= int((cat.get((fx or {}).get("sku")) or {}).get("price_vnd_demo") or 0)
        elif op["op"] == "swap_sku":
            fx = next((f for f in spec.get("fixtures") or [] if f["id"] == op["target_id"]), None)
            delta += int((cat.get(op["new_sku"]) or {}).get("price_vnd_demo") or 0) - int((cat.get((fx or {}).get("sku")) or {}).get("price_vnd_demo") or 0)
    unpriced = [(cat.get(op.get("sku") or op.get("new_sku")) or {}).get("name") or op.get("sku") or op.get("new_sku") for op in patch["operations"]
                if op["op"] in ("add_fixture", "swap_sku") and (cat.get(op.get("sku") or op.get("new_sku")) or {}).get("price_vnd_demo") is None
                and (op.get("sku") or op.get("new_sku")) in cat]
    note = "Giá là giá tạm (DEMO), chưa phải báo giá của nhà cung cấp."
    if unpriced:
        note = "Chưa có giá cho: " + "; ".join(unpriced[:3]) + " — chưa tính vào chênh lệch. " + note
    zone = None
    for op_ in patch.get("operations") or []:
        if op_.get("op") in ("add_fixture", "move_element") and op_.get("pos_mm"):
            sid_ = op_.get("storey_id") or next((f.get("storey_id") for f in spec.get("fixtures") or [] if f.get("id") == op_.get("target_id")), "")
            zone = _chat_edit.zone_near(spec, sid_, float(op_["pos_mm"][0]), float(op_["pos_mm"][1]))
    return 200, {"ok": True, "rev": rev, "patch": patch, "preview": pv, "advice": furnish.advice(spec, patch), "zone": zone,
                 "price_delta_vnd": (None if unpriced and delta == 0 else delta), "price_note": note}


def edit_apply(sess, project_dir: str, body: dict):
    """Make the next revision from a previewed patch (checks again against the current design; locks respected) and rebuild."""
    _e = _staff_only(sess)
    if _e:
        return _e
    pd = _arch_project(project_dir)
    if not pd:
        return 400, {"error": "chưa mở dự án kiến trúc"}
    patch = body.get("patch")
    rev = str(body.get("rev") or "")
    if not isinstance(patch, dict) or not re.fullmatch(r"rev\d+", rev):
        return 400, {"error": "thiếu bản sửa hoặc revision"}
    if not str(body.get("by") or "").strip():
        return 400, {"error": "cần ghi tên người yêu cầu sửa (ô tên ở đầu trang)"}
    from .arch import chat_edit
    try:
        return 200, {"ok": True, **chat_edit.commit(pd, rev, patch, build=body.get("build", True) is not False, ack_warnings=body.get("ack_warnings") is True,
                                                          by=str(body.get("by") or ""), request=str(body.get("request") or ""))}
    except (ValueError, OSError) as e:
        return 400, {"error": str(e)[:600]}
    except Exception as e:  # noqa: BLE001
        return 500, {"error": "lỗi khi tạo revision: " + str(e)[:300]}


AUTO_FINISH_REL = os.path.join("inputs", "auto_finish.json")


def chat_auto_finish(sess, project_dir: str, rev: str, text: str) -> dict:
    """After a design turn in the chat: if the brief asked for renders (flow `chat_auto_finish`), go on with the flow's
    remaining steps (interior -> build -> quick render -> archviz with real downloaded models) as a dashboard job, so the
    renders are not left as the drawn quick preview. The first brief that asks marks the project (inputs/auto_finish.json):
    later edit turns of the same project go on too. -> {"started": bool, "reason"/"error": str}."""
    from .arch import dashboard
    pd = _arch_project(project_dir)
    if not pd:
        return {"started": False, "reason": "không phải dự án kiến trúc"}
    flow, _src = dashboard.load_flow(pd, dashboard.ARCH())
    af = flow.get("chat_auto_finish") or {}
    if not af.get("enabled"):
        return {"started": False, "reason": "tắt trong luồng (chat_auto_finish.enabled)"}
    mark = os.path.join(pd, AUTO_FINISH_REL)
    asked = any(re.search(rx, str(text or ""), re.I) for rx in af.get("when_text_matches") or [])
    if not asked and not os.path.isfile(mark):
        return {"started": False, "reason": "đề bài không yêu cầu render"}
    if asked and not os.path.isfile(mark):
        os.makedirs(os.path.dirname(mark), exist_ok=True)
        with open(mark, "w", encoding="utf-8") as f:
            json.dump({"asked_in": str(text or "")[:300], "rev": rev, "at": _time.strftime("%Y-%m-%d %H:%M:%S")}, f, ensure_ascii=False, indent=2)
    code, out = flow_run(sess, pd, {"rev": rev, "start": af.get("start") or "interior", "stop_after": af.get("stop_after") or "archviz",
                                    "by": "khung chat (tự làm tiếp)"})
    return {"started": code == 200, **({"error": out.get("error")} if code != 200 else {}),
            "start": af.get("start"), "stop_after": af.get("stop_after")}


# ------------------------------------------------------------------ basket, compare, go back, 3D file
def _pd_or_err(project_dir):
    pd = _arch_project(project_dir)
    return (pd, None) if pd else (None, (400, {"error": "chưa mở dự án kiến trúc"}))


def basket_state(sess, project_dir: str, query: dict):
    _e = _any_editor_role(sess)
    if _e:
        return _e
    pd, err = _pd_or_err(project_dir)
    if err:
        return err
    from .arch import change_set
    d = change_set.load(pd)
    out = {"ok": True, "busy": _chat_edit.is_busy(pd), "base_rev": d["base_rev"], "latest": change_set._latest(pd), "items": [dict({k: x.get(k) for k in ("id", "label", "by", "ts", "price_delta_vnd", "guest")}, ops=x["patch"].get("operations") or []) for x in d["items"] if role_of(sess) != "guest" or x.get("by") == _ctx.name], "role": role_of(sess), "total_items": len(d["items"])}
    if (query.get("preview") or [""])[0] == "1" and d["items"]:
        out["preview"] = change_set.preview(pd)
    return 200, out


def basket_post(sess, project_dir: str, body: dict, action: str):
    _e = _any_editor_role(sess)
    if _e:
        return _e
    pd, err = _pd_or_err(project_dir)
    if err:
        return err
    from .arch import change_set
    guest = role_of(sess) == "guest"
    if action in ("commit", "clear", "approve") and role_of(sess) != "staff":
        return 403, {"error": "chỉ kiến trúc sư tạo bản mới hoặc xoá giỏ; đề xuất của bạn nằm trong giỏ để kiến trúc sư xem"}
    try:
        if action == "add":
            patch = body.get("patch")
            if not isinstance(patch, dict):
                return 400, {"error": "thiếu bản sửa"}
            who = _ctx.name if guest else str(body.get("by") or "")
            if guest and sum(1 for x in change_set.load(pd)["items"] if x.get("by") == who) >= int(_tn.get("access.guest_max_basket_items")):
                return 400, {"error": "giỏ của bạn đã đầy; hãy liên hệ kiến trúc sư để xử lý các đề xuất trước"}
            d = change_set.add(pd, str(body.get("rev") or ""), patch, str(body.get("label") or ""), who, int(body.get("price_delta_vnd") or 0), guest=guest)
            return 200, {"ok": True, "items": len(d["items"]), "last": d["items"][-1]["id"]}
        if action == "remove":
            if guest:
                mine = [x["id"] for x in change_set.load(pd)["items"] if x.get("by") == _ctx.name]
                if str(body.get("id") or "") not in mine:
                    return 403, {"error": "bạn chỉ bỏ được đề xuất của chính mình"}
            d = change_set.remove_item(pd, str(body.get("id") or ""))
            return 200, {"ok": True, "items": len(d["items"])}
        if action == "approve":
            ids = body.get("ids")
            return 200, {"ok": True, **change_set.approve(pd, set(map(str, ids)) if isinstance(ids, list) else None, str(body.get("by") or ""))}
        if action == "clear":
            change_set.clear(pd)
            return 200, {"ok": True, "items": 0}
        if action == "commit":
            return 200, {"ok": True, **change_set.commit(pd, str(body.get("title") or ""), str(body.get("by") or ""), str(body.get("why") or ""), ack_warnings=body.get("ack_warnings") is True)}
    except (ValueError, OSError) as e:
        return 400, {"error": str(e)[:600]}
    except Exception as e:  # noqa: BLE001
        return 500, {"error": "lỗi: " + str(e)[:300]}
    return 400, {"error": "hành động không có"}


def basket_add(sess, project_dir, body):
    return basket_post(sess, project_dir, body, "add")


def basket_remove(sess, project_dir, body):
    return basket_post(sess, project_dir, body, "remove")


def basket_clear(sess, project_dir, body):
    return basket_post(sess, project_dir, body, "clear")


def basket_approve(sess, project_dir, body):
    return basket_post(sess, project_dir, body, "approve")


def basket_commit(sess, project_dir, body):
    return basket_post(sess, project_dir, body, "commit")


def basket_progress(sess, project_dir: str, query: dict):
    _e = _staff_only(sess)
    if _e:
        return _e
    pd, err = _pd_or_err(project_dir)
    if err:
        return err
    from .arch import change_set
    return 200, {"ok": True, **change_set.commit_progress(pd)}


def furnish_model_glb(sess, project_dir: str, query: dict):
    if _any_editor_role(sess):
        return 403, b"forbidden", "text/plain"
    sku = (query.get("sku") or [""])[0].strip()
    asset_id = (query.get("asset_id") or [""])[0].strip()
    p = None
    cfg = getattr(sess, "cfg", None)
    if sku:
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", sku):
            return 400, b"bad sku", "text/plain"
        from .arch import furnish
        pd = _arch_project(project_dir) or ""
        p = furnish.model_glb_path(sku, cfg=cfg, project_dir=pd, allow_convert=True)
    elif asset_id:
        if not re.fullmatch(r"[a-z0-9_]{3,80}", asset_id):
            return 400, b"bad asset_id", "text/plain"
        from .arch.archviz import viewer_glb
        preview = (query.get("preview") or ["0"])[0] == "1" and role_of(sess) == "staff"
        p = viewer_glb.resolve_asset_glb(asset_id, cfg=cfg, allow_convert=True, allow_unapproved=preview)
    else:
        return 400, b"bad sku", "text/plain"
    if not p or not os.path.isfile(p):
        return 404, b"no model", "text/plain"
    with open(p, "rb") as f:
        return 200, f.read(), "model/gltf-binary"


def revisions_state(sess, project_dir: str, query: dict):
    _e = _staff_only(sess) if role_of(sess) == "guest" else None
    if _e:
        return _e
    pd, err = _pd_or_err(project_dir)
    if err:
        return err
    from .arch import change_set
    return 200, {"ok": True, "revisions": change_set.revisions(pd), "latest": change_set._latest(pd), "busy": _chat_edit.is_busy(pd)}


def compare_state(sess, project_dir: str, query: dict):
    _e = _staff_only(sess) if role_of(sess) == "guest" else None
    if _e:
        return _e
    pd, err = _pd_or_err(project_dir)
    if err:
        return err
    from .arch import change_set
    a, b = (query.get("a") or [""])[0], (query.get("b") or [""])[0]
    if not (re.fullmatch(r"rev\d+", a) and re.fullmatch(r"rev\d+", b)):
        return 400, {"error": "a và b phải là revision (rev1, rev2…)"}
    try:
        return 200, {"ok": True, **change_set.compare(pd, a, b)}
    except (OSError, ValueError) as e:
        return 400, {"error": str(e)[:300]}


def revert_post(sess, project_dir: str, body: dict):
    _e = _staff_only(sess)
    if _e:
        return _e
    pd, err = _pd_or_err(project_dir)
    if err:
        return err
    from .arch import change_set
    try:
        return 200, {"ok": True, **change_set.revert(pd, str(body.get("to") or ""), str(body.get("by") or ""), str(body.get("why") or ""))}
    except (ValueError, OSError) as e:
        return 400, {"error": str(e)[:600]}
    except Exception as e:  # noqa: BLE001
        return 500, {"error": "lỗi khi quay lại bản: " + str(e)[:300]}


def glb_file(sess, project_dir: str, query: dict):
    """The 3D model of a revision for the editor: (code, bytes, content type)."""
    if _any_editor_role(sess):
        return 403, b"forbidden", "text/plain"
    pd = _arch_project(project_dir)
    rev = (query.get("rev") or [""])[0]
    if not pd or not re.fullmatch(r"rev\d+", rev):
        return 400, b"bad request", "text/plain"
    p = os.path.join(pd, "revisions", rev, "build", "building.glb")
    if not os.path.isfile(p):
        return 404, b"no model yet", "text/plain"
    with open(p, "rb") as f:
        return 200, f.read(), "model/gltf-binary"


# ------------------------------------------------------------------ guest links (staff only)
def access_state(sess, project_dir: str, query: dict):
    e = _staff_only(sess)
    if e:
        return e
    pd, err = _pd_or_err(project_dir)
    if err:
        return err
    from .arch import access
    from .web import token_required
    return 200, {"ok": True, "links": access.listing(pd), "can_share": bool(token_required(sess))}


def access_create(sess, project_dir: str, body: dict):
    e = _staff_only(sess)
    if e:
        return e
    pd, err = _pd_or_err(project_dir)
    if err:
        return err
    from .arch import access
    from .web import token_required
    if not token_required(sess):
        return 400, {"error": "link cho khách cần bật yêu cầu mã truy cập (Cài đặt → Truy cập) và mở máy chủ cho mạng (--allow-remote); hiện ứng dụng chỉ chạy trên máy này"}
    try:
        return 200, {"ok": True, **access.create(pd, str(body.get("name") or ""), int(body.get("days") or 0), str(body.get("by") or ""))}
    except (ValueError, OSError) as ex:
        return 400, {"error": str(ex)[:300]}


def access_revoke(sess, project_dir: str, body: dict):
    e = _staff_only(sess)
    if e:
        return e
    pd, err = _pd_or_err(project_dir)
    if err:
        return err
    from .arch import access
    try:
        access.revoke(pd, str(body.get("id") or ""))
    except ValueError as ex:
        return 400, {"error": str(ex)}
    return 200, {"ok": True}
