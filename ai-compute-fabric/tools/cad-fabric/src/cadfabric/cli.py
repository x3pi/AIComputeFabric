"""cadfabric command line.
  cadfabric init            write a starter config (never writes a key)
  cadfabric configure       set url/model/planner (and --key-stdin to store a key) without opening the UI; used by the installers
  cadfabric doctor          check CadQuery, the worker, the gateway and the chosen planner
  cadfabric run "request"   build a multi-part Blender scene from a request (director + local worker); --planner overrides the config
  cadfabric app             the desktop app: starts the web chat on a free local port and opens your browser (reuses a running one)
  cadfabric serve           web chat on http://127.0.0.1:8765 (prints a one-time access URL); --open also opens the browser"""
from . import tunables as _tn
import sys, argparse, json, os, time
from . import __version__, advisors, config, dropbridge, navguard, userpath


def cmd_init(a):
    path = a.path or os.path.join(config.config_dir(), "config.json")
    if os.path.exists(path) and not a.force:
        print("exists: %s (use --force to overwrite)" % path); return 1
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cfg = {"url": a.url, "model": a.model, "key_file": a.key_file, "planner": a.planner, "worker": a.worker,
           "relay": {"host": "", "workdir": "", "codex": "codex"}, "codex_bin": None, "data_dir": None}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2); f.write("\n")
    print("wrote %s\nSet key_file to a file that holds your API key (or export CADFABRIC_KEY). No key is stored in this file." % path)
    return 0


def cmd_configure(a):
    cur = config.load()
    advs = list(cur.get("advisors") or [])
    aid = (a.advisor_cli or "") + "-cli"                                    # "codex" itself is a built-in advisor, so the CLI one is codex-cli
    if a.advisor_cli:
        ent = next((x for x in advs if x.get("id") == aid), None)
        if ent is None:
            ent = {"id": aid, "label": advisors.CLI_PRESETS[a.advisor_cli]["label"], "type": "cli", "preset": a.advisor_cli}
            advs.append(ent)
        if getattr(a, "advisor_model", None):
            ent["model"] = a.advisor_model
        if getattr(a, "advisor_effort", None):
            ent["effort"] = a.advisor_effort
        if getattr(a, "advisor_fallback_model", None) and a.advisor_cli == "claude":
            ent["fallback_model"] = a.advisor_fallback_model
    kept = {k: cur[k] for k in ("design_mode", "planner_model", "planner_effort", "worker_model", "worker_effort", "followup_effort", "mech_budget_usd", "mech_auto_run", "mech_agent_edit", "mech_edit_budget_usd", "advisor_hours") if k in cur}
    clean, err = config.validate_settings({**kept, "advisors": [{k: v for k, v in x.items() if k != "key_file"} for x in advs], "url": a.url or cur["url"], "model": cur["model"] if a.model is None else a.model, "planner": a.planner or cur["planner"],
                                           "worker": getattr(a, "worker", None) or cur.get("worker") or "qwen",
                                           "relay": {"host": a.relay_host if a.relay_host is not None else cur["relay"].get("host", ""),
                                                     "workdir": a.relay_workdir if a.relay_workdir is not None else cur["relay"].get("workdir", ""),
                                                     "codex": a.relay_codex or cur["relay"].get("codex", "codex")}})
    if err:
        print("error: " + err); return 2
    key = sys.stdin.readline().strip() if a.key_stdin else None
    print("saved " + config.save_settings(clean, key) + (" (key stored in its own file)" if key else ""))
    return 0


def cmd_pipeline(a):
    """list | use <id> | status | run: the pipelines (architecture, mechanical...) a project can run, and the one it uses."""
    from .pipelines import registry as PR
    from .arch import dashboard
    pd = os.path.abspath(a.project)
    if a.action == "list":
        d = PR.describe(pd)
        for p in d["profiles"]:
            print("%s %-5s %s%s" % ("*" if p["id"] == d["active"] else " ", p["id"], p["name_vi"], "  (thư mục có dữ liệu loại này)" if p["detected"] else ""))
        return 0
    if a.action == "use":
        if not a.id:
            print("cần id: cadfabric pipeline use <id>", file=sys.stderr); return 2
        try:
            print("đã chọn %s -> %s" % (a.id, PR.select(pd, a.id)))
        except ValueError as e:
            print("error: %s" % e, file=sys.stderr); return 2
        return 0
    prof = PR.for_project(pd)
    if a.action == "status":
        st = dashboard.flow_status(pd, a.rev or "", prof)
        print("đường ống %s · bản %s" % (prof.id, st["rev"]))
        for s in st["steps"]:
            print("  %-18s %s%s" % (s["id"], s["status"], "  ⛔ thiếu " + ", ".join(b["path"] for b in s["blocked_by"]) if s["blocked_by"] else ""))
        return 0
    try:
        r = dashboard.run_flow(pd, a.rev or "", start=a.start, stop_after=a.stop_after, only=a.only or None, by="cli", profile=prof, log=lambda m: print(m, flush=True))
    except (ValueError, OSError) as e:
        print("error: %s" % e, file=sys.stderr); return 2
    print("kết quả: %s · đã chạy: %s%s" % (r["outcome"], ", ".join(r["ran"]) or "-", " · dừng trước " + r["paused_before"] if r["paused_before"] else ""))
    return 0 if r["outcome"] in ("done", "paused") else 1


def cmd_tunables(a):
    from . import tunables
    pd = os.path.abspath(a.project)
    rows = tunables.describe(pd if os.path.isdir(pd) else None)
    if a.key:
        rows = [r for r in rows if r["key"] == a.key]
        if not rows:
            print("error: tunable chưa đăng ký: %s" % a.key, file=sys.stderr); return 2
    for r in rows:
        print("%-34s %-14s %s%s\n    %s  [env %s]" % (r["key"], r["value"], r["unit"], "" if r["value"] == r["default"] else "  (khác mặc định %s)" % r["default"], r["doc"], r["env"]))
    return 0


def cmd_doctor(a):
    ok = True
    def line(good, what, detail=""):
        nonlocal ok
        ok = ok and good
        print("%s %-22s %s" % ("OK  " if good else "FAIL", what, detail))
    print("cadfabric %s, python %s" % (__version__, sys.version.split()[0]))
    cfg = config.load()
    line(True, "config", cfg["_path"] or "(defaults; run `cadfabric init`)")
    try:
        import cadquery
        line(True, "cadquery", cadquery.__version__)
    except Exception as e:                                                  # noqa: BLE001
        line(False, "cadquery", "%s: %s -- pip install cadquery (mechanical mode only)" % (type(e).__name__, e))
        cq_ok = False
    else:
        cq_ok = True
    if cq_ok:
        from .cq_backend import CadQueryBackend
        be = CadQueryBackend(timeout=_tn.get("cli.cmd_doctor_3.timeout_s"))
        try:
            r = be.execute("result = cq.Workplane('XY').box(10, 10, 10)")
            line(bool(r.ok and r.measure and abs(r.measure.volume - 1000) < 1e-6), "worker + kernel", "box 10x10x10 -> %s" % (r.measure.text()[:40] if r.measure else r.error))
            r = be.execute("import os")
            line(not r.ok, "sandbox", "import of os is blocked" if not r.ok else "import os was NOT blocked")
        finally:
            be.close()
    try:                                                                    # architecture mode lives in its own Python: check it too, never stop on it
        from .arch import env_check
        rep = env_check.check()
        line(rep["ok_hard"], "architecture", ("all %d required libraries import (%s)" % (sum(r["hard"] for r in rep["modules"]), rep["python"])) if rep["ok_hard"]
             else "missing: %s -- run `cadfabric arch setup --install`" % ", ".join(rep["missing_hard"]))
        print("%s %-22s %s" % ("OK  " if rep["blender"] else "WARN", "blender", rep["blender"] or "not found (renders/video need Blender 4.x)"))
    except Exception as e:                                                  # noqa: BLE001
        line(False, "architecture", "check failed: %s" % str(e)[:120])
    from .llm import LLM
    try:
        m = LLM(cfg, timeout=_tn.get("cli.cmd_doctor_2.timeout_s")).chat([{"role": "user", "content": "Reply with the single word OK."}], max_tokens=20)
        line(True, "gateway", "%s -> %r" % (cfg["url"], m["content"][:20]))
    except Exception as e:                                                  # noqa: BLE001
        line(False, "gateway", str(e)[:160])
    from . import planners
    if cfg["planner"] == "codex":
        exe = planners.find_codex(cfg); line(bool(exe), "codex (local)", exe or "not found; install the Codex CLI and log in")
    elif cfg["planner"] == "agy":
        exe = advisors.find_exe("agy", cfg); line(bool(exe), "agy (local)", exe or "not found; install Antigravity CLI and log in")
    elif cfg["planner"] == "codex-relay":
        t, e = planners.ask_relay("Reply with the single word OK.", cfg, timeout=_tn.get("cli.cmd_doctor.timeout_s")); line(bool(t), "codex relay", (t or e)[:100])
    else:
        line(True, "planner", cfg["planner"])
    return 0 if ok else 1


def cmd_run_scene(a):
    """Headless scene build: `cadfabric run "<request>" [--planner claude:sonnet@medium] [--worker qwen]`. Writes <data dir>/scenes/<id>/ and prints the result."""
    from .llm import LLM
    from . import scene3d, skills, viewers
    cfg = config.load()
    skills.ensure_builtin(config.data_dir(cfg))
    mode, pm0, pe0 = advisors.parse_model_spec(a.planner or cfg["planner"], cfg)
    wmode, wm0, we0 = advisors.parse_model_spec(getattr(a, "worker", None) or cfg.get("worker") or "qwen", cfg)
    p_model = (getattr(a, "planner_model", None) or getattr(a, "advisor_model", None) or pm0 or "").strip()
    p_effort = (getattr(a, "planner_effort", None) or getattr(a, "advisor_effort", None) or pe0 or "").strip()
    w_model = (getattr(a, "worker_model", None) or wm0 or "").strip()
    w_effort = (getattr(a, "worker_effort", None) or we0 or "").strip()
    if mode not in advisors.names(cfg) and mode not in ("codex",):
        print("unknown planner %r; choose one of: %s" % (mode, ", ".join(advisors.names(cfg)))); return 2
    if wmode not in advisors.worker_names(cfg):
        print("unknown worker %r; choose one of: %s" % (wmode, ", ".join(advisors.worker_names(cfg)))); return 2
    for lbl, val, fn in (("planner model", p_model, advisors.valid_model_override), ("worker model", w_model, advisors.valid_model_override),
                         ("planner effort", p_effort, lambda e: advisors.valid_effort_override(e, cfg)), ("worker effort", w_effort, lambda e: advisors.valid_effort_override(e, cfg))):
        if val and not fn(val):
            print("invalid %s %r" % (lbl, val)); return 2
    blender = (cfg.get("blender") if os.path.isfile(str(cfg.get("blender") or "")) else None) or viewers.blender_path()
    if not blender:
        print("Blender not found: install Blender 4.x or set the BLENDER environment variable (or \"blender\" in the config file)"); return 2
    llm = LLM(cfg)
    wd = os.path.join(config.data_dir(cfg), "scenes", time.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(wd, exist_ok=True)

    def director(prompt, system, images=None):
        try:
            return advisors.chat_model(cfg, mode, llm, system, prompt, timeout=_tn.get("cli.director.timeout_s"), max_tokens=8192, temperature=0.2,
                                       images=images, submodel=p_model or None, effort=p_effort or None)
        except RuntimeError as e:
            raise RuntimeError("advisor: " + str(e)) from e

    def worker_fn(system, user, temperature=0.3):
        return advisors.chat_model(cfg, wmode, llm, system, user, timeout=_tn.get("cli.worker_fn.timeout_s"), max_tokens=3000, temperature=temperature,
                                   submodel=w_model or None, effort=w_effort or None)

    r = scene3d.run(" ".join(a.request), wd, blender, director, worker_fn, log=print, on_event=lambda k, **kw: print("[%s] %s" % (k, kw.get("what") or kw.get("describe", "")[:80] or kw.get("n", ""))))
    print("\n" + r["final"]); print("\nSCENE: %s" % (r["scene"] or "(none)"))
    return 0 if r["ok"] else 2


def cmd_models(a):
    """List unified model pool plus auto-discovered sub-models and efforts for Claude CLI & Codex CLI."""
    cfg = config.load()
    print("=== Model Pool (Cố vấn / Thực thi) ===")
    for m in advisors.models_meta(cfg):
        ext = "external" if m.get("external") else "local"
        extra = " ".join(x for x in (m.get("model"), m.get("effort"), ("fallback=" + m["fallback_model"]) if m.get("fallback_model") else "") if x)
        print("  %-14s %-8s %s%s" % (m["id"], ext, m["label"], (" [" + extra + "]") if extra else ""))
    pi = advisors.presets_info(cfg)
    for k in ("claude", "agy", "codex"):
        if k == "agy":
            info = advisors.discover_agy_models(cfg, probe_cli=True)
        elif k == "codex":
            info = advisors.discover_codex_models(cfg, probe_rpc=True)
        else:
            info = pi.get(k) or {}
        print("\n=== Auto-discovered: %s ===" % (CLI_PRESETS_LABEL(k)))
        print("  efforts: %s" % ", ".join(info.get("efforts") or []))
        ms = info.get("models") or []
        print("  models : %s" % (", ".join(ms) if ms else "(none cached; type any model name manually)"))
    return 0


def CLI_PRESETS_LABEL(k):
    return (advisors.CLI_PRESETS.get(k) or {}).get("label") or k


def cmd_run(a):
    return cmd_run_scene(a)


def cmd_serve(a):
    from .llm import LLM
    from . import skills, web
    cfg = config.load()
    skills.ensure_builtin(config.data_dir(cfg))
    if a.host not in ("127.0.0.1", "localhost") and not a.allow_remote:
        print("refusing to listen on %s without --allow-remote (the chat can run CAD code and spend your LLM quota; anyone with the token can use it)" % a.host); return 2
    srv = web.serve(_make_llm(cfg), cfg, a.host, a.port, token=os.environ.get("CADFABRIC_TOKEN"))
    if a.open:
        import threading, webbrowser
        threading.Timer(0.4, lambda: webbrowser.open("http://127.0.0.1:%d/?t=%s" % (srv.port, srv.token))).start()
    _wait_quit(srv)
    return 0


def _make_llm(cfg):
    from .llm import LLM
    try:
        return LLM(cfg)
    except SystemExit:                                      # unreadable key file: still start, so the user can fix it in the settings dialog
        return LLM(dict(cfg, key_file=None))


def _wait_quit(srv):
    import threading
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        while not srv.sess.quit:
            time.sleep(_tn.get("cli.serve_poll_s"))
    except KeyboardInterrupt:
        pass
    srv.shutdown(); srv.sess.close()


def _drop_reporter(port, token, key):
    """For a window of an app that already runs in another process: tell that app what is being dragged over this window."""
    import json, threading, urllib.request
    from . import web

    def post(uris):
        rq = urllib.request.Request("http://127.0.0.1:%d/api/native_drop" % port, data=json.dumps({"uris": uris}).encode(),
                                    headers={"Cookie": web.cookie_name(port) + "=" + token, "X-Requested-With": "cadfabric", "X-CadFabric-Native": key, "Content-Type": "application/json"})
        try:
            urllib.request.urlopen(rq, timeout=_tn.get("cli.post.timeout_s")).read()
        except OSError:
            pass
    return lambda uris: threading.Thread(target=post, args=(uris,), daemon=True).start()


def _desktop_window(url, srv, title="CadFabric", report_drop=None):
    """Show the app in its own window (pywebview). Blocks until the window is closed. -> True if a window was shown, False if it is not available
    (pywebview or the system web view missing): the caller then uses the browser. Folder picking goes through a local endpoint (the page CSP forbids pywebview's js_api, which needs eval)."""
    import threading
    try:
        import webview
    except Exception:                                      # noqa: BLE001 - not installed / no GUI toolkit
        return False

    try:
        try:
            webview.settings["ALLOW_DOWNLOADS"] = True     # pywebview blocks every download (.3mf/.stl/.blend/.step) by default
        except Exception:                                  # noqa: BLE001 - older pywebview without settings
            pass
        win = webview.create_window(title, url, width=1280, height=860, min_size=(900, 600))
        dropbridge.watch(win, srv.sess.drops.noted if srv is not None else report_drop or (lambda uris: None))
        navguard.watch(win, url)                            # a link must never replace the app: there is no Back button here
        def pick():
            try:
                r = win.create_file_dialog(webview.FOLDER_DIALOG)
                return r[0] if r else ""
            except Exception:                              # noqa: BLE001
                return ""
        if srv is not None:
            srv.sess.picker = pick
            _WINDOWS["/"] = win                           # the chat window: "/" brings it forward instead of opening another
            srv.sess.opener = lambda path, title: _second_window(webview, url, path, title)
        if srv is not None:                                 # srv None = only show a window for an app that is already running
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            threading.Thread(target=lambda: _watch_quit(srv, win), daemon=True).start()
        ico = window_icon()
        try:
            webview.start(icon=ico) if ico else webview.start()
        except Exception:                                   # noqa: BLE001 - a bad icon must never keep the window from opening
            webview.start()
    except Exception as e:                                 # noqa: BLE001
        print("desktop window failed (%s: %s); using the browser" % (type(e).__name__, str(e)[:120]), flush=True)
        return False
    return True


_WINDOWS = {}


def _second_window(webview, url, path, title):
    """Open (or bring forward) one more app window for a page of this app, e.g. /studio: same server, same login token.
    A `_blank` link in the app window would go to the system browser, which has no login cookie."""
    base, _, query = str(url).partition("?")
    target = base.rstrip("/") + path + ("?" + query if query else "")
    old = _WINDOWS.get(path)
    if old is not None:
        try:
            old.restore(); old.show()
            return True
        except Exception:                                  # noqa: BLE001 - it was closed: open a new one
            _WINDOWS.pop(path, None)
    w = webview.create_window(title, target, width=1360, height=900, min_size=(820, 560))
    _WINDOWS[path] = w
    w.events.closed += lambda *_a: _WINDOWS.pop(path, None)
    navguard.watch(w, target, paths=(path,))
    return True


def _watch_quit(srv, win):
    import time
    while not srv.sess.quit:
        time.sleep(_tn.get("cli.watch_quit_poll_s"))
    try:
        win.destroy()
    except Exception:                                      # noqa: BLE001
        pass


def cmd_app(a):
    import socket, threading, urllib.parse, urllib.request, webbrowser
    from . import skills, web
    import hashlib
    from . import workspace as ws_mod
    cfg = config.load()
    data = config.data_dir(cfg)
    skills.ensure_builtin(data)
    if sys.stdout is None or sys.stderr is None:            # started with pythonw / a shortcut: no console, log to a file
        sys.stdout = sys.stderr = open(os.path.join(data, "app.log"), "a", buffering=1, encoding="utf-8")
    if getattr(a, "project", None):                          # one window per project: this one is for that folder
        ws, err = ws_mod.check_folder(a.project)
        if err or not ws:
            print("project: " + (err or "empty")); return 2
        cfg["workspace"] = ws
        if not getattr(a, "mode", None) and os.path.isdir(os.path.join(ws, "revisions")):
            cfg["design_mode"] = "arch"
    if getattr(a, "mode", None):
        cfg["design_mode"] = a.mode
    project = cfg.get("workspace") or ""
    key = hashlib.sha1(os.path.realpath(project).encode()).hexdigest()[:10] if project else "none"
    state = os.path.join(data, "app.json" if key == "none" else "app-%s.json" % key)
    title = "CadFabric" + (" — " + (os.path.basename(project.rstrip("/\\")) or project) if project else "")
    vq = ("&view=" + urllib.parse.quote(a.view)) if getattr(a, "view", None) else ""
    try:                                                    # a running app: just open it again
        with open(state, encoding="utf-8") as f:
            st = json.load(f)
        rq = urllib.request.Request("http://127.0.0.1:%d/api/config" % st["port"], headers={"Cookie": web.cookie_name(st["port"]) + "=" + st["token"]})
        urllib.request.urlopen(rq, timeout=_tn.get("cli.cmd_app_2.timeout_s")).read()
        old = "http://127.0.0.1:%d/?t=%s%s" % (st["port"], st["token"], vq)
        if getattr(a, "session", None):                      # open that saved conversation in the running window of this project
            try:
                rq2 = urllib.request.Request(old.split("?")[0] + "api/history/load", data=json.dumps({"id": a.session}).encode(),
                                             headers={"Cookie": web.cookie_name(st["port"]) + "=" + st["token"], "X-Requested-With": "cadfabric", "Content-Type": "application/json"})
                urllib.request.urlopen(rq2, timeout=_tn.get("cli.cmd_app.timeout_s")).read()
            except OSError:
                pass
        report = _drop_reporter(st["port"], st["token"], st.get("native_key") or "")
        if not a.no_browser and not getattr(a, "browser", False) and _desktop_window(old, None, title, report):
            return 0                                         # a window for the running app (closing it leaves the app running)
        webbrowser.open(old)
        print("already running on port %d" % st["port"]); return 0
    except (OSError, ValueError, KeyError):
        pass
    srv = None
    for port in range(a.port, a.port + 30):
        try:
            srv = web.serve(_make_llm(cfg), cfg, "127.0.0.1", port, quiet=True)
            break
        except OSError:
            continue
    if srv is None:
        print("no free port near %d" % a.port); return 2
    url = "http://127.0.0.1:%d/?t=%s%s" % (srv.port, srv.token, vq)
    with open(state, "w", encoding="utf-8") as f:
        json.dump({"port": srv.port, "token": srv.token, "pid": os.getpid(), "project": project, "native_key": srv.sess.native_key}, f)
    if getattr(a, "session", None):
        srv.sess.load_history(a.session)
    print("cadfabric app: " + url, flush=True)
    window = False
    if not a.no_browser and not getattr(a, "browser", False):
        window = _desktop_window(url, srv, title)                  # a native window (WebView2 on Windows); falls back to the browser
    elif not a.no_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        if window:                                         # the window closed: the app quits with it
            srv.shutdown(); srv.sess.close()
        else:
            if not a.no_browser and not getattr(a, "browser", False):
                threading.Timer(0.4, lambda: webbrowser.open(url)).start()
            _wait_quit(srv)
    finally:
        try:
            os.unlink(state)
        except OSError:
            pass
    return 0


def window_icon(osname=None):
    """Path of the window icon for this platform: WinForms needs a real .ico, GTK/Qt take a PNG. '' when the file is missing."""
    name = "cadfabric.ico" if (osname or os.name) == "nt" else "cadfabric.png"
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", name)
    return p if os.path.isfile(p) else ""


def main(argv=None):
    for st in (sys.stdout, sys.stderr):                         # a Windows pipe or redirect is cp1252: Vietnamese text must not crash the command
        try:
            st.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    userpath.extend()                                           # started from the menu: claude, codex, blender... in the user's own folders must be found
    ap = argparse.ArgumentParser(prog="cadfabric", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init"); p.add_argument("--path"); p.add_argument("--force", action="store_true")
    p.add_argument("--url", default=config.DEFAULTS["url"]); p.add_argument("--model", default=""); p.add_argument("--key-file", dest="key_file"); p.add_argument("--planner", default="nothink"); p.add_argument("--worker", default="qwen")
    p.set_defaults(fn=cmd_init)
    p = sub.add_parser("configure"); p.add_argument("--url"); p.add_argument("--model"); p.add_argument("--planner"); p.add_argument("--worker"); p.add_argument("--advisor-cli", choices=sorted(advisors.CLI_PRESETS), help="add a CLI advisor; its id is <name>-cli (claude-cli, codex-cli)"); p.add_argument("--advisor-model"); p.add_argument("--advisor-effort"); p.add_argument("--advisor-fallback-model")
    p.add_argument("--relay-host"); p.add_argument("--relay-workdir"); p.add_argument("--relay-codex"); p.add_argument("--key-stdin", action="store_true"); p.set_defaults(fn=cmd_configure)
    p = sub.add_parser("pipeline", help="list / use <id> / status / run: the pipelines of a project (architecture, mechanical)")
    p.add_argument("action", choices=("list", "use", "status", "run")); p.add_argument("id", nargs="?"); p.add_argument("--project", default=".")
    p.add_argument("--rev"); p.add_argument("--start"); p.add_argument("--stop-after", dest="stop_after"); p.add_argument("--only", action="append"); p.set_defaults(fn=cmd_pipeline)
    p = sub.add_parser("tunables", help="list the operational tunables (timeouts, retries, limits) and where each value comes from"); p.add_argument("key", nargs="?"); p.add_argument("--project", default="."); p.set_defaults(fn=cmd_tunables)
    sub.add_parser("doctor").set_defaults(fn=cmd_doctor)
    sub.add_parser("models").set_defaults(fn=cmd_models)
    p = sub.add_parser("run"); p.add_argument("request", nargs="+"); p.add_argument("--planner"); p.add_argument("--planner-model"); p.add_argument("--planner-effort"); p.add_argument("--advisor-model"); p.add_argument("--advisor-effort"); p.add_argument("--worker"); p.add_argument("--worker-model"); p.add_argument("--worker-effort"); p.add_argument("--step"); p.set_defaults(fn=cmd_run)
    p = sub.add_parser("serve"); p.add_argument("--host", default="127.0.0.1"); p.add_argument("--port", type=int, default=8765); p.add_argument("--allow-remote", action="store_true"); p.add_argument("--open", action="store_true"); p.set_defaults(fn=cmd_serve)
    p = sub.add_parser("app"); p.add_argument("--port", type=int, default=8765); p.add_argument("--project", help="folder of the project this window is for (a different project = a different window)"); p.add_argument("--mode", choices=("mech", "arch", "scene"), help="initial design mode for this window"); p.add_argument("--session", help="open this saved conversation"); p.add_argument("--view", help="relative file inside --project to open immediately (e.g. out/assembly.step)"); p.add_argument("--no-browser", action="store_true"); p.add_argument("--browser", action="store_true", help="use the web browser instead of the app window"); p.set_defaults(fn=cmd_app)
    sub.add_parser("mech", add_help=False, help="mechanical mode: advisor plans, local model builds, checks decide (see: cadfabric mech --help)")
    sub.add_parser("arch", add_help=False, help="architectural & OpenBIM mode: DesignSpec -> IFC4/STEP -> QTO/BOQ -> SVG/DXF/PDF/Cycles (see: cadfabric arch --help)")
    sub.add_parser("style", add_help=False, help="industrial styling & Class-A mode: SubD/Gordon -> Flanged NURBS B-Rep STEP -> B-Side Mounts -> Zebra QA (see: cadfabric style --help)")
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["mech"]:
        from .mech import cli as mech_cli
        return mech_cli.main(argv[1:])
    if argv[:1] == ["arch"]:
        from .arch import cli as arch_cli
        return arch_cli.main(argv[1:])
    if argv[:1] == ["style"]:
        from .style import cli as style_cli
        return style_cli.main(argv[1:])
    a = ap.parse_args(argv)
    return a.fn(a)


def app_main():
    """Entry point for the windowless launcher (`cadfabric-app.exe` on Windows): same as `cadfabric app`."""
    return main(["app"] + sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
