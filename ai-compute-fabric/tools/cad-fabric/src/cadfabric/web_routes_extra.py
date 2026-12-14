"""Skills, materials, lessons, advisors/settings, and document-QA HTTP handlers extracted from `web.py`."""
import os
import re
import shutil
import tempfile
import unicodedata

from . import (
    advisors,
    config,
    docqa,
    lessons as lessons_mod,
    llm as llm_mod,
    materials as materials_mod,
    materials_3d,
    materials_preview,
    skills as skills_mod,
    workspace as ws_mod,
)
from .mech import commands as mech_commands
from .web_auth import public_settings


def _require_local(handler, sess, msg: str) -> bool:
    if not sess.local:
        handler._send(403, {"error": msg})
        return False
    return True


def can_see_images(sess, model: str) -> bool:
    """Return True if the selected model can inspect images (internal Qwen supports it)."""
    if model in ("off", "qwen", "nothink", "think"):
        return True
    a = {"id": model, "type": "cli", "preset": model} if model in ("codex", "agy") else advisors.find(sess.cfg, model)
    return advisors.can_see_images(a)


def dispatch_library_get(handler, sess, data_dir: str, path: str, query: dict) -> bool:
    """Serve GET `/api/skills`, `/api/lessons`, and `/api/materials*`; return True if handled."""
    ws = sess.cfg.get("workspace") or ""
    if path == "/api/skills":
        if not _require_local(handler, sess, "skills are only available when the chat is bound to this computer"):
            return True
        sess.sync_skills(emit_events=False)
        if query.get("pack_map"):
            pm = skills_mod.read_pack_map(data_dir, ws, query["pack_map"][0])
            handler._send(404 if not pm else 200, {"error": "no such pack map"} if not pm else {"pack_map": pm})
            return True
        if query.get("name"):
            t, files, err = skills_mod.read_text(data_dir, ws, query["name"][0], (query.get("file") or ["SKILL.md"])[0], approved_only=False)
            handler._send(404 if err else 200, {"error": err} if err else {"text": t, "files": files})
            return True
        handler._send(200, {"skills": skills_mod.list_for(data_dir, ws), "pack_maps": skills_mod.list_pack_maps(data_dir, ws), "project": ws})
        return True
    if path == "/api/lessons":
        if not _require_local(handler, sess, "lessons are only available when the chat is bound to this computer"):
            return True
        handler._send(200, {"lessons": lessons_mod.list_for(data_dir, ws), "project": ws, "reflecting": sess.reflecting, "auto": bool(sess.cfg.get("lessons_auto", True))})
        return True
    if path == "/api/materials/preview.svg":
        if not _require_local(handler, sess, "materials library is only available when the chat is bound to this computer"):
            return True
        it = materials_mod.get_item(data_dir, ws, (query.get("id") or [""])[0])
        if not it:
            handler._send(404, {"error": "not found"})
            return True
        handler._send(200, materials_preview.render_preview_svg(it), "image/svg+xml; charset=utf-8")
        return True
    if path == "/api/materials/mesh":
        if not _require_local(handler, sess, "materials library is only available when the chat is bound to this computer"):
            return True
        it = materials_mod.get_item(data_dir, ws, (query.get("id") or [""])[0])
        if not it:
            handler._send(404, {"error": "not found"})
            return True
        code, body = materials_3d.mesh_for_item(data_dir, it, variant=((query.get("v") or [""])[0][:60] or None))
        handler._send(code, body, "application/json", [("Cache-Control", "private, max-age=300")] if code == 200 else ())
        return True
    if path == "/api/materials":
        if not _require_local(handler, sess, "materials library is only available when the chat is bound to this computer"):
            return True
        if query.get("id"):
            it = materials_mod.get_item(data_dir, ws, query["id"][0])
            handler._send(404 if not it else 200, {"error": "not found"} if not it else {"item": it})
            return True
        all_items = materials_mod.list_items(data_dir, ws)
        filtered = materials_mod.list_items(
            data_dir, ws,
            kind=(query.get("kind") or [""])[0],
            query=(query.get("q") or [""])[0],
            origin=(query.get("origin") or [""])[0],
            category=(query.get("category") or [""])[0],
        )
        counts = {
            "total": len(all_items),
            "material": sum(1 for x in all_items if x.get("kind") == "material"),
            "standard_part": sum(1 for x in all_items if x.get("kind") == "standard_part"),
            "web_auto": sum(1 for x in all_items if x.get("origin") == "web_auto"),
        }
        cats = sorted({x["category"] for x in all_items if x.get("category")})
        handler._send(200, {"items": filtered, "counts": counts, "categories": cats, "project": ws})
        return True
    return False


def dispatch_skills_post(handler, sess, data_dir: str, body: dict):
    """Serve POST `/api/skills` operations."""
    ws = sess.cfg.get("workspace") or ""
    op = str(body.get("op", ""))
    name = str(body.get("name", ""))
    if op in ("install", "install_local"):
        src = str(body.get("url" if op == "install" else "path", ""))
        res, err = skills_mod.install(data_dir, ws, src, body.get("scope")) if op == "install" else skills_mod.install_local(data_dir, ws, src, body.get("scope"))
        return handler._send(200 if res and res["added"] else 400, dict(res or {}, error=err or "; ".join("%s: %s" % x for x in (res or {}).get("skipped", []))[:300]))
    if op == "delete":
        return handler._send(200 if skills_mod.delete(data_dir, ws, name) else 404, {"ok": True})
    if op == "scan":
        sync_r = sess.sync_skills(emit_events=False)
        disc = skills_mod.discover(data_dir, ws)
        return handler._send(200, {"added": list(dict.fromkeys((sync_r.get("added") or []) + disc)), "auto_approved": sync_r.get("auto_approved") or []})
    if op == "install_zip_project":
        rel_p = str(body.get("path") or "")
        full, _m, err = ws_mod.binary_file(ws, rel_p, "zip")
        if err:
            return handler._send(400, {"error": err})
        with open(full, "rb") as f:
            raw = f.read(skills_mod.MAX_LOCAL_ZIP + 1)
        res, err = skills_mod.install_zip_bytes(
            data_dir, ws, raw, "zip:" + str(rel_p).replace("\\", "/"), scope="project",
            auto_approve=True, default_pack=os.path.splitext(os.path.basename(full))[0],
        )
        return handler._send(200 if res and res["added"] else 400, dict(res or {}, error=err or "không cài được skill từ .zip"))
    if op == "implicit":
        x, err = skills_mod.set_field(data_dir, ws, name, implicit=bool(body.get("value")))
        return handler._send(200 if x else 400, {"ok": bool(x), "error": err})
    if op == "audience":
        x, err = skills_mod.set_field(data_dir, ws, name, audience=str(body.get("value")))
        return handler._send(200 if x else 400, {"ok": bool(x), "error": err})
    if op == "export":
        path, err = skills_mod.export(data_dir, ws, name, str(body.get("value") or "agents"))
        return handler._send(200 if path else 400, {"ok": bool(path), "path": path, "error": err})
    if op in ("approve", "reject", "pending"):
        st_val = {"approve": "approved", "reject": "rejected", "pending": "pending"}[op]
        x, err = skills_mod.set_field(data_dir, ws, name, status=st_val, paused=(op == "pending"))
    elif op == "scope":
        x, err = skills_mod.set_field(data_dir, ws, name, scope=body.get("scope"))
    else:
        return handler._send(400, {"error": "unknown op"})
    return handler._send(200 if x else 400, {"ok": bool(x), "skill": x, "error": err})


def dispatch_materials_post(handler, sess, data_dir: str, body: dict):
    """Serve POST `/api/materials` operations."""
    ws = sess.cfg.get("workspace") or ""
    op = str(body.get("op", ""))
    if op == "web_search":
        r = materials_mod.lookup_and_save_from_web(data_dir, ws, body.get("query") or "", kind=body.get("kind") or "auto", scope=body.get("scope") or "global")
        return handler._send(200 if r.get("ok") else 400, r)
    if op == "evaluate":
        r = materials_mod.evaluate_for_request(data_dir, ws, body.get("text") or "", allow_web=bool(body.get("allow_web", True)), scope=body.get("scope") or "global")
        return handler._send(200, {"ok": True, **r})
    if op in ("add", "edit"):
        try:
            saved = materials_mod.upsert_item(data_dir, ws, body.get("item") or body, scope=body.get("scope") or "global")
            return handler._send(200, {"ok": True, "item": saved})
        except ValueError as exc:
            return handler._send(400, {"error": str(exc)})
    if op == "status":
        up = materials_mod.set_status(data_dir, ws, body.get("id") or "", body.get("status") or "verified")
        return handler._send(200 if up else 404, {"ok": bool(up), "item": up, "error": "" if up else "not found"})
    if op == "scope":
        it = materials_mod.get_item(data_dir, ws, body.get("id") or "")
        if not it:
            return handler._send(404, {"error": "not found"})
        new_scope = "project" if body.get("scope") == "project" else "global"
        if it["origin"] == "builtin":
            it["origin"] = "user"
        materials_mod.delete_item(data_dir, ws, it["id"])
        up = materials_mod.upsert_item(data_dir, ws, it, scope=new_scope)
        return handler._send(200, {"ok": True, "item": up})
    if op == "delete":
        ok = materials_mod.delete_item(data_dir, ws, body.get("id") or "")
        return handler._send(200 if ok else 404, {"ok": ok, "error": "" if ok else "Không thể xoá mục tích hợp mặc định"})
    return handler._send(400, {"error": "unknown op"})


def dispatch_lessons_post(handler, sess, data_dir: str, body: dict):
    """Serve POST `/api/lessons` operations."""
    ws = sess.cfg.get("workspace") or ""
    op = body.get("op")
    lid = str(body.get("id", ""))
    if op == "reflect":
        if sess.busy:
            return handler._send(409, {"error": "busy: wait for the current job"})
        return handler._send(*sess.reflect(False))
    if op == "clear_pending":
        return handler._send(200, {"ok": True, "deleted": lessons_mod.clear_pending(data_dir, ws)})
    if op == "dedupe":
        return handler._send(200, {"ok": True, "removed": lessons_mod.dedupe_store(data_dir, ws)})
    if op == "delete":
        return handler._send(200 if lessons_mod.delete(data_dir, ws, lid) else 404, {"ok": True})
    if op == "add":
        added, skipped = lessons_mod.add(data_dir, ws, [{k: body.get(k, "") for k in ("title", "rule", "when", "audience")}], source="user", scope=body.get("scope"), status="approved")
        return handler._send(200 if added else 400, {"ok": bool(added), "error": (skipped[0][1] if skipped else "")})
    if op == "auto":
        x, err = lessons_mod.update(data_dir, ws, lid, auto=bool(body.get("value")))
        return handler._send(200 if x else 400, {"ok": bool(x), "error": err})
    if op == "audience":
        x, err = lessons_mod.update(data_dir, ws, lid, audience=str(body.get("value", "")))
        return handler._send(200 if x else 400, {"ok": bool(x), "lesson": x, "error": err})
    if op == "to_skill":
        items = [x for x in lessons_mod.list_for(data_dir, ws) if x["status"] == "approved" and (not body.get("ids") or x["id"] in body["ids"])]
        sname = str(body.get("name", "")).strip().lower().replace(" ", "-")
        if not items or not skills_mod.NAME.match(sname):
            return handler._send(400, {"error": "need approved lessons and a skill name (a-z, 0-9, -)"})
        tmp = tempfile.mkdtemp(prefix="cflesson-")
        try:
            os.makedirs(os.path.join(tmp, sname))
            with open(os.path.join(tmp, sname, "SKILL.md"), "w", encoding="utf-8") as fh:
                fh.write(lessons_mod.export_skill_md(items, sname, str(body.get("description", "")) or "General practices from approved lessons"))
            m, e = skills_mod.import_folder(data_dir, ws, os.path.join(tmp, sname), "lessons (%d)" % len(items), body.get("scope"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return handler._send(200 if m else 400, {"ok": bool(m), "name": sname, "count": len(items), "error": e})
    if op in ("approve", "reject", "pending"):
        x, err = lessons_mod.update(data_dir, ws, lid, status={"approve": "approved", "reject": "rejected", "pending": "pending"}[op])
    elif op == "scope":
        x, err = lessons_mod.update(data_dir, ws, lid, scope=body.get("scope"))
    elif op == "edit":
        x, err = lessons_mod.update(data_dir, ws, lid, **{k: str(body.get(k, "")) for k in ("title", "rule", "when", "audience") if k in body})
    else:
        return handler._send(400, {"error": "unknown op"})
    return handler._send(200 if x else 400, {"ok": bool(x), "lesson": x, "error": err})


def _discover_cli_preset(preset: str, cur: dict):
    """Discover available models for one built-in CLI preset (`claude`, `codex`, `agy`)."""
    if preset == "claude":
        res = dict(advisors.discover_claude_models(), ok=True)
        res["detail"] = "%d model" % len(res["models"])
        if not advisors.find_exe("claude", cur):
            res.update(ok=False, callable=False, badge="chưa cài", reason="Chưa cài lệnh claude trên máy này.")
        return res
    if preset == "codex":
        res = dict(advisors.discover_codex_models(cur, probe_rpc=True))
    elif preset == "agy":
        res = dict(advisors.discover_agy_models(cur, probe_cli=True))
    else:
        return None
    res["ok"] = bool(res.get("callable", True))
    res["detail"] = res.get("reason") or ("%d model" % len(res["models"]))
    return res


def dispatch_advisor_post(handler, sess, path: str, body, public_settings_fn=public_settings) -> bool:
    """Serve POST `/api/advisor_test`, `/api/discover_models`, `/api/test`, `/api/settings`; return True if handled."""
    if path not in ("/api/advisor_test", "/api/discover_models", "/api/test", "/api/settings"):
        return False
    cur = sess.cfg
    saved = {a["id"]: a for a in cur.get("advisors") or []}
    if path == "/api/advisor_test":
        a, err = advisors.validate(dict(body.get("advisor") or {}))
        if err:
            handler._send(400, {"error": err})
            return True
        if a["type"] == "api":
            a["key_file"] = (saved.get(a["id"]) or {}).get("key_file")
        k = str(body.get("key") or "").strip()
        handler._send(200, advisors.self_test(a, cur, key=k if k else None))
        return True
    if path == "/api/discover_models":
        src = str(body.get("source") or "").strip() if isinstance(body, dict) else ""
        aid = str(body.get("advisor_id") or "").strip() if isinstance(body, dict) else ""
        res = _discover_cli_preset(src, cur)
        if res is None:
            if src == "gateway" or aid in ("qwen", "nothink", "think"):
                try:
                    gk = config.read_key(cur)
                except SystemExit:
                    gk = ""
                res = advisors.discover_api_models(cur["url"], "openai", gk)
            elif aid in ("codex", "agy"):
                res = _discover_cli_preset(aid, cur)
            elif aid:
                a = saved.get(aid)
                if not a:
                    handler._send(404, {"error": "unknown advisor"})
                    return True
                if a["type"] == "api":
                    res = advisors.discover_api_models(a["url"], a["kind"], advisors._read_key(a))
                else:
                    res = _discover_cli_preset(a.get("preset") or "", cur)
                    if res is None:
                        exe_ok = advisors.availability(cur).get(aid, {}).get("ok", True)
                        res = {"ok": exe_ok, "callable": exe_ok, "models": [], "catalog": [], "detail": "custom CLI" if exe_ok else "chưa cài lệnh"}
            elif isinstance(body, dict) and body.get("advisor"):
                raw_adv = dict(body.get("advisor") or {})
                raw_adv.pop("key_file", None)
                a, err = advisors.validate(raw_adv)
                if err:
                    handler._send(400, {"error": err})
                    return True
                if a["type"] == "api":
                    a["key_file"] = (saved.get(a["id"]) or {}).get("key_file")
                    k = str(body.get("key") or "").strip() or advisors._read_key(a)
                    res = advisors.discover_api_models(a["url"], a["kind"], k)
                else:
                    res = _discover_cli_preset(a.get("preset") or "", cur) or {"ok": True, "models": [], "catalog": [], "detail": "custom CLI"}
            else:
                res = {"ok": True, "cli_presets": advisors.presets_info(cur)}
        if src in ("claude", "codex", "agy") or (aid and aid not in ("qwen", "nothink", "think")):
            res["cli_presets"] = advisors.presets_info(cur)
        res["availability"] = advisors.availability(cur)
        handler._send(200, res)
        return True
    for a in body.get("advisors") or []:
        if isinstance(a, dict):
            a.pop("key_file", None)
    adv_in = body.get("advisors", [{k: v for k, v in a.items() if k != "key_file"} for a in saved.values()])
    clean, err = config.validate_settings({
        "url": body.get("url", cur["url"]), "model": body.get("model", cur["model"]),
        "advisors": adv_in, "viewer": body.get("viewer", cur.get("viewer") or {}),
        "workspace": body.get("workspace", cur.get("workspace") or ""),
        "planner": body.get("planner", cur["planner"]), "worker": body.get("worker", cur.get("worker") or "qwen"),
        "design_mode": body.get("design_mode", cur.get("design_mode") or "mech"),
        "planner_model": body.get("planner_model", cur.get("planner_model") or ""),
        "planner_effort": body.get("planner_effort", cur.get("planner_effort") or ""),
        "followup_effort": body.get("followup_effort", cur.get("followup_effort") or "auto"),
        "worker_model": body.get("worker_model", cur.get("worker_model") or ""),
        "worker_effort": body.get("worker_effort", cur.get("worker_effort") or ""),
        "mech_budget_usd": body.get("mech_budget_usd", cur.get("mech_budget_usd", 10.0)),
        "mech_auto_run": body.get("mech_auto_run", cur.get("mech_auto_run", True)),
        "mech_agent_edit": body.get("mech_agent_edit", cur.get("mech_agent_edit", True)),
        "mech_edit_budget_usd": body.get("mech_edit_budget_usd", cur.get("mech_edit_budget_usd", 5.0)),
        "mech_auto_eng": body.get("mech_auto_eng", cur.get("mech_auto_eng", False)),
        "mech_route": body.get("mech_route", cur.get("mech_route", "advisor")),
        "mech_web_search": body.get("mech_web_search", cur.get("mech_web_search", False)),
        "mech_auto_library": body.get("mech_auto_library", cur.get("mech_auto_library", True)),
        "mech_library_web": body.get("mech_library_web", cur.get("mech_library_web", True)),
        "ask_external": body.get("ask_external", cur.get("ask_external", True)),
        "require_token": body.get("require_token", cur.get("require_token")),
        "advisor_hours": body.get("advisor_hours", cur.get("advisor_hours")),
        "agent_hours": body.get("agent_hours", cur.get("agent_hours")),
        "auto_rounds": body.get("auto_rounds", cur.get("auto_rounds")),
        "auto_review_usd": body.get("auto_review_usd", cur.get("auto_review_usd")),
        "relay": body.get("relay", cur.get("relay") or {}),
    })
    if err:
        handler._send(400, {"error": err})
        return True
    key = str(body.get("key") or "").strip()
    if len(key) > 500 or re.search(r"[\r\n]", key):
        handler._send(400, {"error": "key is not valid"})
        return True
    if path == "/api/test":
        handler._send(200, llm_mod.probe(clean["url"], clean["model"], key or config.read_key(cur)))
        return True
    akeys = {str(k): str(v).strip() for k, v in (body.get("advisor_keys") or {}).items() if isinstance(v, str) and v.strip() and len(v) < 500 and not re.search(r"[\r\n]", v)}
    saved_path = sess.apply_settings(clean, key, akeys)
    handler._send(200 if saved_path else 409, {"ok": True, "path": saved_path, "settings": public_settings_fn(sess.cfg)} if saved_path else {"error": "busy: wait for the current job"})
    return True


def dispatch_docs_check(handler, sess, body: dict, max_text: int):
    """Serve POST `/api/docs_check` (classify intent and preview matched workspace files)."""
    flag = str(body.get("docs") or "auto")
    mode = flag if flag in ("auto", "on", "off", "search", "chat", "qwen", "advisor") else "auto"
    d_mode = str(body.get("design_mode") or sess.cfg.get("design_mode") or "mech").strip().lower()
    files = body.get("files") or []
    has_docs = bool(body.get("n_uploads")) or (isinstance(files, list) and any(docqa.is_document(x) for x in files))
    q_txt = str(body.get("text", "")).strip()[:max_text]
    has_part = sess.has_active_part()
    ae_flag = bool(d_mode == "mech" and (sess.cfg.get("mech_auto_eng", False) if body.get("auto_eng") is None else body.get("auto_eng")))
    kind, _q = docqa.route_research(q_txt, mode, has_docs, has_part=has_part, auto_eng=ae_flag)
    is_greet = bool(mode == "auto" and not (has_docs or body.get("n_images")) and docqa.is_greeting(q_txt))
    if mode == "auto" and not kind and not (has_docs or body.get("n_images")):
        if is_greet or (len(q_txt.split()) < 2 and not has_part and not q_txt.startswith(("/", "@", "$")) and not mech_commands.command(q_txt)):
            kind = "search"
    if d_mode == "mech" and mech_commands.video_words(q_txt) is not None:
        kind = ""
    if kind == "search" and mode == "auto" and d_mode == "mech" and sess._agent_takes(
            q_txt, advisors.parse_model_spec(str(body.get("planner") or sess.cfg["planner"]).strip(), sess.cfg)[0], extra=has_docs):
        kind = ""
    is_casual = bool(mode == "auto" and kind == "search" and not (has_docs or body.get("n_images")) and docqa.is_casual_chat(q_txt))
    pic_planner = None
    if body.get("n_images"):
        kind, _q = docqa.route_picture(q_txt, mode, kind, _q)
        chosen = advisors.parse_model_spec(str(body.get("planner") or sess.cfg["planner"]).strip(), sess.cfg)[0]
        pic_planner = chosen if can_see_images(sess, chosen) else "off"
    root = sess.cfg.get("workspace") or ""
    inf_dm = docqa.infer_design_mode(q_txt, d_mode, has_workspace=bool(sess.local and root and os.path.isdir(root)), planner=str(body.get("planner") or sess.cfg["planner"]).strip(), workspace_dir=root)
    out = {"docs": kind == "docs", "research": kind == "search", "greeting": is_greet, "casual_chat": is_casual, "kind": kind, "inferred_design_mode": inf_dm, "n": 0, "names": [], "auto_files": []}
    if kind == "docs" and sess.local and root and isinstance(files, list) and not (body.get("n_uploads") and not files):
        found = docqa.scan(root, [str(x) for x in files[:ws_mod.MAX_ATTACH]] or None)
        out.update(n=len(found["docs"]), names=found["docs"][:15])
    elif not (is_greet or is_casual) and sess.local and root and os.path.isdir(root):
        matched, _ws_ref, _vis = docqa.preview_workspace_matches(root, q_txt, explicit_files=(files if isinstance(files, list) else ()), for_design=(kind == ""))
        out["auto_files"] = matched[:8]
    if pic_planner is not None:
        out["picture_planner"] = pic_planner
    return handler._send(200, out)


def send_docs_action(handler, sess, body, text, question, flag, planner, p_model, p_effort):
    """Handle a document Q&A chat turn (`docs` route)."""
    if not _require_local(handler, sess, "questions about documents are only available when the chat is bound to this computer"):
        return
    files, ups = body.get("files") or [], body.get("uploads") or []
    if not isinstance(files, list) or not isinstance(ups, list) or len(files) + len(ups) > ws_mod.MAX_ATTACH or not all(isinstance(x, str) and len(x) < 300 for x in files):
        return handler._send(400, {"error": "at most %d attached or dropped files" % ws_mod.MAX_ATTACH})
    if body.get("images"):
        return handler._send(400, {"error": "Hỏi tài liệu chưa đọc được ảnh: bỏ ảnh đính kèm rồi gửi lại."})
    if not sess.cfg.get("workspace") and not ups:
        return handler._send(400, {"error": "Chưa chọn dự án: bấm 📁 Chọn dự án (thư mục chứa tài liệu) rồi hỏi lại."})
    if ups:
        _b, _n, uerr = ws_mod.uploads(ups)
        if uerr:
            return handler._send(400, {"error": uerr})
    model = "qwen"
    if body.get("docs_model") == "advisor" and planner not in ("off", "qwen", "nothink", "think"):
        if planner == "codex-relay" or planner not in advisors.worker_names(sess.cfg):
            return handler._send(400, {"error": "Cố vấn '%s' chưa dùng được để hỏi tài liệu" % planner})
        if sess.cfg.get("ask_external", True) is not False and advisors.is_external(sess.cfg, planner) and body.get("confirm_docs_external") is not True:
            return handler._send(409, {"error": "the documents would be sent to an external service; confirm_docs_external is required"})
        av = advisors.availability(sess.cfg)
        if av.get(planner) and not av[planner]["ok"]:
            return handler._send(400, {"error": "Cố vấn '%s' hiện không dùng được: %s" % (planner, av[planner]["reason"])})
        if not advisors.valid_model_override(p_model) or not advisors.valid_effort_override(p_effort, sess.cfg):
            return handler._send(400, {"error": "invalid model or reasoning effort"})
        model = planner
    ok = sess.send(
        text, planner if model != "qwen" else "off", files, ups,
        planner_model=p_model if model != "qwen" else "",
        planner_effort=p_effort if model != "qwen" else "",
        docs={"model": model, "question": question, "auto": flag == "auto" and not text.startswith("/")},
    )
    handler._send(200 if ok else 409, {"ok": True} if ok else {"error": "busy"})


def send_research_action(handler, sess, body, text, question, flag, planner, p_model, p_effort):
    """Handle pre-design search, standard lookup, or chat consultation (`search` route)."""
    if docqa.is_greeting(question) and not (body.get("files") or body.get("uploads") or body.get("images")) and sess.cfg.get("url"):
        planner, model, p_model, p_effort = "nothink", "nothink", "", ""
    else:
        if planner not in advisors.names(sess.cfg):
            return handler._send(400, {"error": "unknown planner"})
        if planner == "codex-relay":
            return handler._send(400, {"error": "Cố vấn 'codex-relay' chưa dùng được cho Tra cứu & Thảo luận. Chọn Claude, Codex, Antigravity hoặc Qwen."})
        model = "qwen" if planner == "off" else planner
    if body.get("images") and not can_see_images(sess, model):
        model, planner, p_model, p_effort = "qwen", "off", "", ""
    outside = model not in ("qwen", "nothink", "think")
    if sess.cfg.get("ask_external", True) is not False and outside and advisors.is_external(sess.cfg, model) and not body.get("confirm_external"):
        return handler._send(409, {"error": "selected advisor sends your research question to an external service; confirm_external is required"})
    av = advisors.availability(sess.cfg)
    if av.get(model) and not av[model]["ok"]:
        return handler._send(400, {"error": "Cố vấn '%s' hiện không dùng được: %s" % (model, av[model]["reason"])})
    if not advisors.valid_model_override(p_model) or not advisors.valid_effort_override(p_effort, sess.cfg):
        return handler._send(400, {"error": "invalid model or reasoning effort"})
    files = body.get("files") or []
    if files and (not sess.local or not isinstance(files, list) or len(files) > ws_mod.MAX_ATTACH or not all(isinstance(x, str) and len(x) < 300 for x in files)):
        return handler._send(400, {"error": "attached files are only available locally (at most %d)" % ws_mod.MAX_ATTACH})
    _b, _u, ferr = ws_mod.attachments(sess.cfg.get("workspace") or "", files) if files else ("", [], "")
    if ferr:
        return handler._send(400, {"error": ferr})
    ups = body.get("uploads") or []
    if ups:
        if not sess.local or len(files) + len(ups) > ws_mod.MAX_ATTACH:
            return handler._send(400, {"error": "dropped files are only available locally (at most %d files in total)" % ws_mod.MAX_ATTACH})
        _b, _u, uerr = ws_mod.uploads(ups)
        if uerr:
            return handler._send(400, {"error": uerr})
    imgs = body.get("images") or []
    if imgs:
        if not sess.local:
            return handler._send(400, {"error": "pictures are only available locally"})
        imgs, ierr = ws_mod.images(imgs)
        if ierr:
            return handler._send(400, {"error": ierr})
    ok = sess.send(
        text, planner, files, ups, imgs or None,
        planner_model=p_model if outside else "", planner_effort=p_effort if outside else "",
        research={"model": model, "question": question, "auto": flag == "auto" and not text.startswith("/")},
    )
    handler._send(200 if ok else 409, {"ok": True} if ok else {"error": "busy"})


def upload_doc_action(handler, sess, data_dir: str, q: dict, n: int):
    """Handle dropped file upload (`POST /api/upload_doc`)."""
    if not _require_local(handler, sess, "dropped files are only available locally"):
        return
    if n <= 0 or n > ws_mod.MAX_DROP_BYTES:
        return handler._send(413, {"error": "tệp rỗng hoặc lớn hơn %d MB" % (ws_mod.MAX_DROP_BYTES // 1_000_000)})
    data = handler.rfile.read(n)
    name = os.path.basename((q.get("name") or [""])[0].replace("\\", "/"))
    if not name or len(name) > 120 or re.search(r"[\x00-\x1f]", name):
        return handler._send(400, {"error": "tên tệp không hợp lệ (tối đa 120 ký tự)"})
    if ws_mod._denied([name]):
        return handler._send(400, {"error": "tên tệp thuộc loại bí mật (khoá, mật khẩu): app cố ý không mở"})
    if name.lower().endswith(".zip"):
        if not skills_mod.is_skill_zip(data):
            return handler._send(400, {"error": "Tệp .zip này không chứa SKILL.md (nếu là tài liệu nén, hãy giải nén .pdf/.docx/.md rồi thả vào)."})
        ws = sess.cfg.get("workspace") or ""
        req_scope = (q.get("scope") or [""])[0]
        use_scope = req_scope if req_scope in ("project", "global") and (req_scope != "project" or ws) else ("project" if ws else "global")
        res, err = skills_mod.install_zip_bytes(data_dir, ws, data, "dropped:" + name, scope=use_scope, auto_approve=True, default_pack=os.path.splitext(name)[0])
        if not res or not res.get("added"):
            return handler._send(400, {"error": err or "; ".join("%s: %s" % x for x in (res or {}).get("skipped", []))[:250] or "không cài được skill từ .zip"})
        if res.get("auto_approved"):
            sess.emit("skill", name=sess._fmt_skill_names(res["auto_approved"], " (tự động nạp từ .zip)"), ok=True, explicit=False)
        if res.get("pending"):
            sess.emit("skill_blocked", name=sess._fmt_skill_names(res["pending"]))
        return handler._send(200, {"skill_installed": True, "name": name, "added": res["added"], "auto_approved": res["auto_approved"], "pending": res["pending"], "pack_maps": res.get("pack_maps") or []})
    try:
        text, info, note = docqa.extract_upload(name, data)
    except Exception as e:  # noqa: BLE001
        return handler._send(400, {"error": "không đọc được tệp (%s)" % type(e).__name__})
    if text is None:
        return handler._send(400, {"error": note or "không đọc được tệp"})
    return handler._send(200, {"name": name, "text": text, "info": info, "note": note})


def save_note_action(handler, sess, body):
    """Save a research note / spec summary as a unique Markdown file inside the workspace."""
    ws = sess.cfg.get("workspace") or ""
    if not ws or not os.path.isdir(ws):
        return handler._send(400, {"error": "Chưa chọn thư mục dự án."})
    text = str((body or {}).get("text") or "").strip()
    if not text or len(text) > 200_000:
        return handler._send(400, {"error": "empty or note too long"})
    title = str((body or {}).get("title") or "research").strip()
    slug = unicodedata.normalize("NFKD", title.replace("đ", "d").replace("Đ", "D")).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", slug.lower()).strip("-")[:48] or "research"
    if not slug.startswith("research"):
        slug = "research-" + slug
    rel, full = None, None
    for i in range(100):
        cand = "%s%s.md" % (slug, "" if i == 0 else "-%d" % (i + 1))
        p_full, err = ws_mod.resolve(ws, cand)
        if err:
            return handler._send(400, {"error": err})
        if not os.path.exists(p_full):
            rel, full = cand, p_full
            break
    if not full:
        return handler._send(409, {"error": "too many saved research notes with the same name"})
    tmp = full + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text.rstrip() + "\n")
    os.replace(tmp, full)
    sess.emit("file", op="saved", path=rel)
    return handler._send(200, {"ok": True, "path": rel})
