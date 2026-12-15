"""User-defined advisors: who writes the verification plan. Two kinds, both TEXT ONLY (the advisor never gets tools or files):
  api  an HTTP endpoint: `openai` (any OpenAI-compatible /chat/completions) or `anthropic` (Messages API). The key lives in its own file.
  cli  a command line program on THIS machine. Presets: Codex CLI, Claude Code CLI (flags checked against the real CLIs), or a custom command.
       Run without a shell, in an EMPTY temporary directory, prompt on stdin (or in a {prompt} argument), with a timeout.
An advisor flagged `external` sends the request text to a third party, so the UI asks for confirmation before every use."""
from . import tunables as _tn
import base64, json, os, re, shlex, shutil, subprocess, tempfile, threading, time, urllib.error, urllib.parse, urllib.request
from . import activity, proc
from .process_env import NOWIN

BUILTIN = ("off", "qwen", "nothink", "think", "codex", "agy", "codex-relay")
BUILTIN_LABELS = {"off": "Không cố vấn", "qwen": "Qwen API (gateway mặc định)", "nothink": "Qwen lập kế hoạch (nhanh)", "think": "Qwen suy nghĩ sâu (chậm)", "codex": "Codex trên máy này", "agy": "Antigravity CLI trên máy này", "codex-relay": "Codex trên máy khác (ssh)"}
BUILTIN_EXTERNAL = ("codex", "agy", "codex-relay")

# model_flag / effort_flag: how the CLI takes a model and a reasoning effort (checked against `codex exec --help`, `claude --help`, and `agy --help`).
# `at`: where the extra flags go (codex needs the final "-" to stay last, so they go right after "exec").
CLI_PRESETS = {
    "codex": {"label": "Codex CLI", "exe": "codex", "args": ["exec", "--ephemeral", "--skip-git-repo-check", "-s", "read-only", "-C", "{cwd}", "-"],
              "web_args": ["--search"], "web_at": 0, "model_flag": ["-m"], "effort_flag": lambda e: ["-c", 'model_reasoning_effort="%s"' % e], "efforts": ("minimal", "low", "medium", "high", "xhigh", "max"), "at": 1, "models": ()},
    "claude": {"label": "Claude Code CLI", "exe": "claude", "args": ["-p", "--tools", "", "--no-session-persistence", "--disable-slash-commands", "--strict-mcp-config",
                                                                      "--output-format", "text"],
               "web_tools": ["--tools", "WebSearch,WebFetch", "--allowedTools", "WebSearch,WebFetch"], "model_flag": ["--model"], "fallback_flag": ["--fallback-model"],
               "effort_flag": lambda e: ["--effort", e], "efforts": ("low", "medium", "high", "xhigh", "max"), "at": None,
               "models": ("haiku", "sonnet", "opus", "fable")},
    "agy": {"label": "Antigravity CLI (agy)", "exe": "agy",
            "args": ["--disable-slash-commands", "--input-format", "stream-json", "--output-format", "stream-json"],
            "model_flag": ["--model"], "effort_flag": lambda e: ["--effort", e],
            "efforts": ("low", "medium", "high", "xhigh", "max"), "at": 0,
            "models": ("gemini-4-neon", "gemini-4-hydrogen", "gemini-4-carbon", "gemini-3.8-flash", "claude-opus-5-5", "claude-sonnet-5-5")},
}
_MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@\-]{0,79}$")
_FOREIGN_GATEWAY_MODEL = re.compile(r"^(?:gemini-|claude-|gpt-(?!oss)|o[134]-|(?:sonnet|opus|haiku|fable)(?:-[\w.]+)?$)", re.I)


def foreign_to_gateway(m):
    """True if model id is clearly an external CLI/API model name that must not be forwarded to the local Qwen gateway."""
    return bool(_FOREIGN_GATEWAY_MODEL.match(str(m or "").strip()))
_EFFORT = re.compile(r"^[a-z][a-z0-9_-]{0,19}$")
_AGY_SUFFIX = re.compile(r"^(.+?)-(minimal|low|medium|high|xhigh|max)$")
ALL_EFFORTS = ("minimal", "low", "medium", "high", "xhigh", "max", "think", "nothink")
_AGY_CACHE = {"models": [], "efforts": [], "catalog": []}
API_KINDS = ("openai", "anthropic")
WEB_PREFIX = ("You are an advisor for a CAD automation agent. You MAY search the web or open public web pages to check standards, standard part dimensions or formulas; "
              "name the source in one short line. Do not run any command and do not read or write any local file. Answer in plain text, concisely.\n\n")
PREFIX = ("You are an advisor for a CAD automation agent. Answer ONLY from the text below, in plain text, concisely. "
          "Do not run any command, do not read or write any file, do not browse.\n\n")
_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,23}$")


def find_exe(name, cfg=None):
    """Resolve a CLI program: PATH first, then (for codex/agy) common install folders."""
    if name == "codex":
        from . import planners
        return planners.find_codex(cfg or {})
    if name == "agy":
        cands = [os.environ.get("CADFABRIC_AGY"), shutil.which("agy"),
                 os.path.expanduser("~/.local/bin/agy"), os.path.expanduser("~/.antigravity/bin/agy")]
        if os.name == "nt":
            cands += [os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Antigravity", "bin", "agy.exe"),
                      os.path.join(os.environ.get("USERPROFILE", ""), ".local", "bin", "agy.exe"),
                      os.path.join(os.environ.get("APPDATA", ""), "npm", "agy.cmd")]
        for c in cands:
            if c and (os.path.isfile(c) or shutil.which(c)):
                return c
        return None
    p = shutil.which(name)
    if p:
        return p
    if os.name == "nt" and name == "claude":
        for c in (os.path.join(os.environ.get("USERPROFILE", ""), ".local", "bin", "claude.exe"), os.path.join(os.environ.get("APPDATA", ""), "npm", "claude.cmd")):
            if os.path.isfile(c):
                return c
    return None


def _valid_efforts(raw, dst):
    """Collect valid lowercase effort identifiers while keeping order."""
    out = []
    for item in raw or ():
        s = str((item.get("id") or item.get("effort") or item.get("reasoningEffort")) if isinstance(item, dict) else (item or "")).strip().lower()
        if s and _EFFORT.match(s):
            if s not in out:
                out.append(s)
            if s not in dst:
                dst.append(s)
    return out


def discover_claude_models(home=None):
    """Read Claude CLI's local model-catalog cache (no secrets) + rolling aliases so new releases appear automatically."""
    cdir = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(home or os.path.expanduser("~"), ".claude")
    mc_dir = os.path.join(cdir, "cache", "model-catalog")
    aliases = ["haiku", "sonnet", "opus", "fable"]
    efforts = list(CLI_PRESETS["claude"]["efforts"])
    main_items, other_items, seen = [], [], set()
    if os.path.isdir(mc_dir):
        files = sorted((os.path.join(mc_dir, f) for f in os.listdir(mc_dir) if f.endswith("-cc.json")), key=os.path.getmtime, reverse=True)
        for fp in files:
            try:
                with open(fp, encoding="utf-8") as f:
                    d = json.load(f)
                ms = ((d.get("catalog") or {}).get("config") or {}).get("models") or []
            except (OSError, ValueError, TypeError):
                ms = []
            family_meta = {}
            for m in ms:
                if not isinstance(m, dict):
                    continue
                mid = str(m.get("id") or "").strip()
                if not mid or not _MODEL.match(mid) or mid in seen:
                    continue
                rt = m.get("runtime") if isinstance(m.get("runtime"), dict) else {}
                th = m.get("thinking") if isinstance(m.get("thinking"), dict) else {}
                short = str(m.get("short_name") or rt.get("family") or "").strip().lower()
                if short and _MODEL.match(short) and short not in aliases:
                    aliases.append(short)
                no_think = str(th.get("type") or "").strip().lower() == "none"
                meffs = [] if no_think else _valid_efforts(rt.get("effort_levels") or (th.get("effort_options") or []), efforts)
                eff_list = [] if no_think else (meffs or list(efforts))
                def_eff = "" if no_think else str(rt.get("default_effort") or th.get("effort") or "").strip().lower()
                sec = "main" if m.get("section") == "main" else "overflow"
                item = {"id": mid, "label": str(m.get("name") or mid).strip(), "efforts": eff_list,
                        "no_effort": no_think, "default_effort": (def_eff if def_eff in eff_list else ""),
                        "alias": False, "section": sec}
                if short and short not in family_meta and sec == "main":
                    family_meta[short] = item
                seen.add(mid)
                (main_items if sec == "main" else other_items).append(item)
            if main_items or other_items:
                break
        if not (main_items or other_items):
            family_meta = {}
            pfiles = sorted((os.path.join(mc_dir, f) for f in os.listdir(mc_dir) if f.startswith("published-") and f.endswith(".json") and f != "published-floor.json"),
                            key=os.path.getmtime, reverse=True)
            for fp in pfiles:
                try:
                    with open(fp, encoding="utf-8") as f:
                        d = json.load(f)
                    doc = json.loads(base64.b64decode(d.get("documentBytes") or "").decode("utf-8"))
                    cc = ((doc.get("surfaces") or {}).get("cc") or {})
                except (OSError, ValueError, TypeError):
                    cc = {}
                for st in cc.get("model_selector_state") or []:
                    if not isinstance(st, dict):
                        continue
                    cands = [{"id": st.get("model"), "thinking": st.get("thinking")}] + [x for x in (st.get("thinking_by_model") or []) if isinstance(x, dict)]
                    for c in cands:
                        mid = str(c.get("id") or "").strip()
                        if not mid or not _MODEL.match(mid) or mid in seen:
                            continue
                        th = c.get("thinking") or {}
                        _valid_efforts([th.get("effort")] if th.get("effort") else [], efforts)
                        seen.add(mid)
                        main_items.append({"id": mid, "label": mid, "efforts": list(efforts), "alias": False})
                if main_items:
                    break
    else:
        family_meta = {}
    catalog = []
    for a in aliases:
        fm = family_meta.get(a)
        catalog.append({"id": a, "label": a + " (mới nhất)",
                        "efforts": list(fm["efforts"]) if fm else list(efforts),
                        "no_effort": bool(fm and fm.get("no_effort")),
                        "default_effort": (fm.get("default_effort") or "") if fm else "",
                        "alias": True})
    for it in main_items + other_items:
        if it["id"] not in aliases:
            catalog.append(it)
    return {"models": [c["id"] for c in catalog], "efforts": efforts, "catalog": catalog}


def discover_codex_models(cfg=None, home=None, probe_rpc=False):
    """Discover Codex CLI models & reasoning efforts from local cache, config.toml, and optionally `codex app-server` JSON-RPC."""
    cdir = os.environ.get("CODEX_HOME") or os.path.join(home or os.path.expanduser("~"), ".codex")
    efforts = list(CLI_PRESETS["codex"]["efforts"])
    catalog, seen = [], set()

    def add(mid, label="", meffs=()):
        s = str(mid or "").strip()
        if not s or not _MODEL.match(s) or s in seen:
            return
        seen.add(s)
        clean_e = _valid_efforts(meffs, efforts)
        catalog.append({"id": s, "label": str(label or s).strip(), "efforts": clean_e or list(efforts), "alias": False})

    cache_p = os.path.join(cdir, "models_cache.json")
    if os.path.isfile(cache_p):
        try:
            with open(cache_p, encoding="utf-8") as f:
                cd = json.load(f)
            ms = cd.get("models") if isinstance(cd, dict) else (cd if isinstance(cd, list) else [])
            for m in ms or []:
                if not isinstance(m, dict):
                    continue
                lv = m.get("supported_reasoning_levels") or []
                _valid_efforts(lv, efforts)
                if m.get("visibility") != "hide":
                    add(m.get("slug") or m.get("id") or m.get("model"), m.get("name") or m.get("description") or "", lv)
        except (OSError, ValueError, TypeError):
            pass

    toml_p = os.path.join(cdir, "config.toml")
    if os.path.isfile(toml_p):
        try:
            with open(toml_p, encoding="utf-8", errors="replace") as f:
                for ln in f:
                    m = re.match(r'^\s*model\s*=\s*["\']([^"\']+)["\']', ln)
                    if m:
                        add(m.group(1), m.group(1) + " (config.toml)")
        except OSError:
            pass

    rpc_err = ""
    rpc_ok = None
    if probe_rpc:
        exe = find_exe("codex", cfg)
        if not exe:
            return {"models": [c["id"] for c in catalog], "efforts": efforts, "catalog": catalog,
                    "callable": False, "badge": "chưa cài", "reason": "Chưa cài lệnh codex trên máy này."}
        try:
            msgs = [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"clientInfo": {"name": "ai_architect_backend", "version": __import__("ai_architect_backend").__version__}}},
                {"jsonrpc": "2.0", "method": "initialized", "params": {}},
                {"jsonrpc": "2.0", "id": 2, "method": "model/list", "params": {}},
            ]
            r = subprocess.run([exe, "app-server"], input="\n".join(json.dumps(x) for x in msgs) + "\n",
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=_tn.get("advisors.discover_codex_models.timeout_s"), **NOWIN)
            rpc_ok = (r.returncode == 0)
            for ln in (r.stdout or "").splitlines():
                try:
                    resp = json.loads(ln)
                except ValueError:
                    continue
                if isinstance(resp, dict) and resp.get("id") == 2:
                    if resp.get("error"):
                        rpc_err = str((resp["error"] or {}).get("message") or resp["error"])[:120]
                        rpc_ok = False
                    for m in ((resp.get("result") or {}).get("data") or []):
                        if isinstance(m, dict):
                            add(m.get("id") or m.get("model"), m.get("displayName") or m.get("id") or "", m.get("supportedReasoningEfforts") or [])
            if not rpc_ok and not rpc_err:
                rpc_err = ((r.stderr or "").strip().splitlines() or ["exit %d" % r.returncode])[-1][:120]
        except (OSError, subprocess.TimeoutExpired, ValueError) as e:
            rpc_ok = False
            rpc_err = str(e)[:120]
    out = {"models": [c["id"] for c in catalog], "efforts": efforts, "catalog": catalog}
    if probe_rpc:
        ok_call = bool(catalog) or bool(rpc_ok)
        out["callable"] = ok_call
        out["badge"] = "sẵn sàng" if ok_call else "không gọi được"
        if not ok_call:
            out["reason"] = "Không gọi được codex app-server (%s)." % (rpc_err or "lỗi không rõ")
    return out


def discover_api_models(url, kind="openai", key="", timeout=None):
    """Query `GET /models` on an OpenAI-compatible or Anthropic Messages API endpoint. Never raises."""
    from . import tunables as _tn
    timeout = _tn.get("advisors.discover_api_models.timeout_s") if timeout is None else timeout
    u = str(url or "").strip()
    if not re.match(r"^https?://[^\s\"'<>]{1,300}$", u):
        return {"ok": False, "models": [], "catalog": [], "detail": "invalid URL", "callable": False, "badge": "chưa cấu hình", "reason": "Chưa cấu hình URL API hợp lệ."}
    hdr = {"User-Agent": "cadfabric"}
    if kind == "anthropic":
        base = re.sub(r"/messages/?$", "", u.rstrip("/"))
        if not urllib.parse.urlparse(base).path.rstrip("/"):
            base = base.rstrip("/") + "/v1"
        target = base + "/models?limit=100"
        hdr["anthropic-version"] = "2023-06-01"
        if key:
            hdr["x-api-key"] = key
    else:
        base = u.split("/chat/completions")[0].rstrip("/")
        target = base + "/models"
        if key:
            hdr["Authorization"] = "Bearer " + key
    try:
        with urllib.request.urlopen(urllib.request.Request(target, headers=hdr), timeout=timeout) as r:
            d = json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code in (404, 405):
            return {"ok": False, "models": [], "catalog": [], "detail": "HTTP %d" % e.code, "callable": True, "badge": "sẵn sàng"}
        if e.code in (401, 403):
            return {"ok": False, "models": [], "catalog": [], "detail": "HTTP %d" % e.code, "callable": False, "badge": "lỗi khoá API", "reason": "Máy chủ từ chối khoá API (HTTP %d)." % e.code}
        return {"ok": False, "models": [], "catalog": [], "detail": "HTTP %d" % e.code, "callable": False, "badge": "lỗi HTTP %d" % e.code, "reason": "Máy chủ API trả lỗi HTTP %d." % e.code}
    except Exception as e:                                                   # noqa: BLE001 - discovery must stay safe
        det = str(getattr(e, "reason", None) or type(e).__name__)[:120]
        return {"ok": False, "models": [], "catalog": [], "detail": det, "callable": False, "badge": "mất kết nối", "reason": "Không kết nối được tới máy chủ API (%s)." % det}
    catalog, seen = [], set()
    raw_items = (d.get("data") if isinstance(d, dict) else None) or (d.get("models") if isinstance(d, dict) else None) or []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        mid = str(item.get("id") or item.get("name") or item.get("model") or "").strip()
        if not mid or not _MODEL.match(mid) or mid in seen:
            continue
        seen.add(mid)
        catalog.append({"id": mid, "label": str(item.get("display_name") or mid).strip()})
    return {"ok": True, "models": [c["id"] for c in catalog], "catalog": catalog, "detail": "%d model" % len(catalog), "callable": True, "badge": "sẵn sàng"}


def agy_direct_model(home=None):
    """Return a direct agy model when ~/.gemini/antigravity-cli/settings.json defaults to an Orchestrator."""
    sp = os.path.join(home or os.path.expanduser("~"), ".gemini", "antigravity-cli", "settings.json")
    try:
        with open(sp, encoding="utf-8") as f:
            sd = json.load(f)
    except (OSError, ValueError, TypeError):
        return ""
    raw = str((sd or {}).get("model") or "").strip().lower() if isinstance(sd, dict) else ""
    if "orchestrator" in raw:
        if "neon" in raw:
            return "gemini-4-neon"
        if "argon" in raw:
            return "gemini-4-argon"
        return "gemini-4-carbon"
    return ""


def _agy_model_effort(model, effort, home=None):
    """Strip any baked effort suffix (-low/-medium/-high/-xhigh/-max) when an explicit --effort is also chosen so `agy` does not reject the pair."""
    m = str(model or "").strip()
    e = str(effort or "").strip()
    if m and e:
        m = _AGY_SUFFIX.sub(r"\1", m)
    elif not m and e:
        sp = os.path.join(home or os.path.expanduser("~"), ".gemini", "antigravity-cli", "settings.json")
        try:
            with open(sp, encoding="utf-8") as f:
                sd = json.load(f)
        except (OSError, ValueError, TypeError):
            sd = None
        raw = str(sd.get("model") or "").strip() if isinstance(sd, dict) else ""
        if not raw or "orchestrator" in raw.lower():
            m = agy_direct_model(home) or "gemini-4-carbon"
    return m, e


def discover_agy_models(cfg=None, home=None, probe_cli=False):
    """Discover Antigravity CLI (`agy`) models & per-model efforts from settings/cache and live `agy models` output."""
    efforts = list(CLI_PRESETS["agy"]["efforts"])
    for e in _AGY_CACHE.get("efforts") or ():
        if e not in efforts:
            efforts.append(e)
    catalog, seen = [], set()
    _ord = ("minimal", "low", "medium", "high", "xhigh", "max")

    def add(mid, label="", meffs=(), sec="main", no_effort=False, baked_effort=""):
        s = str(mid or "").strip()
        if not s or not _MODEL.match(s) or s in seen:
            return
        seen.add(s)
        if no_effort:
            eff_list = []
        else:
            clean_e = _valid_efforts(meffs, efforts)
            eff_list = clean_e or list(efforts)
        catalog.append({"id": s, "label": str(label or s).strip(), "efforts": eff_list,
                        "no_effort": bool(no_effort), "baked_effort": str(baked_effort or ""),
                        "alias": False, "section": sec})

    for c in _AGY_CACHE.get("catalog") or ():
        if isinstance(c, dict):
            add(c.get("id"), c.get("label") or "", c.get("efforts") or (),
                sec=c.get("section") or "main", no_effort=bool(c.get("no_effort")), baked_effort=c.get("baked_effort") or "")

    sdir = os.path.join(home or os.path.expanduser("~"), ".gemini", "antigravity-cli")
    sp = os.path.join(sdir, "settings.json")
    settings_model = ""
    if os.path.isfile(sp):
        try:
            with open(sp, encoding="utf-8") as f:
                sd = json.load(f)
            if isinstance(sd, dict) and sd.get("model"):
                settings_model = str(sd["model"]).strip()
                add(settings_model, settings_model + " (settings.json)", sec="main", no_effort=("orchestrator" in settings_model.lower()))
        except (OSError, ValueError, TypeError):
            pass

    for base in CLI_PRESETS["agy"]["models"]:
        add(base, base + " (base)", sec="main")

    agy_err = ""
    agy_ok = None
    if probe_cli:
        exe = find_exe("agy", cfg)
        if not exe:
            return {"models": [c["id"] for c in catalog], "efforts": efforts, "catalog": catalog,
                    "callable": False, "badge": "chưa cài", "reason": "Chưa cài lệnh agy trên máy này."}
        try:
            r = subprocess.run([exe, "models"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=_tn.get("advisors.discover_agy_models.timeout_s"), **NOWIN)
            agy_ok = (r.returncode == 0)
            clean = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", r.stdout or "")
            base_effs, base_labels, variants, plain_mains = {}, {}, [], []
            for ln in re.split(r"[\r\n]+", clean):
                m = re.match(r"^\s*([A-Za-z0-9][A-Za-z0-9._:/@\-]{0,79})(?:\t|\s{2,})(.+?)\s*$", ln)
                if not m:
                    continue
                slug, label = m.group(1).strip(), m.group(2).strip()
                msuf = _AGY_SUFFIX.match(slug)
                if msuf:
                    base_slug, suf_eff = msuf.group(1), msuf.group(2)
                    if suf_eff not in efforts:
                        efforts.append(suf_eff)
                    es = base_effs.setdefault(base_slug, [])
                    if suf_eff not in es:
                        es.append(suf_eff)
                    base_labels.setdefault(base_slug, re.sub(r"\s*\([^)]+\)\s*$", "", label))
                    variants.append((slug, label, suf_eff))
                else:
                    plain_mains.append((slug, label))
            if base_effs or plain_mains:
                catalog.clear()
                seen.clear()
                for b, raw_es in base_effs.items():
                    ordered = [x for x in _ord if x in raw_es] + [x for x in raw_es if x not in _ord]
                    add(b, base_labels.get(b, b), meffs=ordered, sec="main")
                for slug, label in plain_mains:
                    add(slug, label, sec="main", no_effort=True)
                if settings_model:
                    add(settings_model, settings_model + " (settings.json)", sec="main", no_effort=("orchestrator" in settings_model.lower()))
                for base in CLI_PRESETS["agy"]["models"]:
                    add(base, base + " (base)", sec="main")
                for slug, label, suf_eff in variants:
                    add(slug, label, sec="variant", no_effort=True, baked_effort=suf_eff)
                _AGY_CACHE["models"] = [c["id"] for c in catalog]
                _AGY_CACHE["efforts"] = list(efforts)
                _AGY_CACHE["catalog"] = list(catalog)
            if not agy_ok:
                agy_err = ((r.stderr or "").strip().splitlines() or (r.stdout or "").strip().splitlines() or ["exit %d" % r.returncode])[-1][:140]
        except (OSError, subprocess.TimeoutExpired, ValueError) as e:
            agy_ok = False
            agy_err = str(e)[:140]
    out = {"models": [c["id"] for c in catalog], "efforts": efforts, "catalog": catalog}
    if probe_cli:
        out["callable"] = bool(agy_ok)
        out["badge"] = "sẵn sàng" if agy_ok else "không gọi được"
        if not agy_ok:
            out["reason"] = "Lệnh agy lỗi: %s" % (agy_err or "không trả về danh sách model")
    return out


def presets_info(cfg=None):
    """What the UI needs to build the model / effort pickers (merging CLI_PRESETS with live local discovery)."""
    cl = discover_claude_models()
    cx = discover_codex_models(cfg, probe_rpc=False)
    ag = discover_agy_models(cfg, probe_cli=False)
    return {
        "codex": {"label": CLI_PRESETS["codex"]["label"], "efforts": cx["efforts"], "models": cx["models"], "catalog": cx["catalog"]},
        "claude": {"label": CLI_PRESETS["claude"]["label"], "efforts": cl["efforts"], "models": cl["models"], "catalog": cl["catalog"]},
        "agy": {"label": CLI_PRESETS["agy"]["label"], "efforts": ag["efforts"], "models": ag["models"], "catalog": ag["catalog"]},
    }


def detected(cfg=None):
    return {k: find_exe(v["exe"], cfg) for k, v in CLI_PRESETS.items()}


def cli_auth_status(preset, home=None):
    """Best-effort check whether local CLI credentials/session files exist (never reads secret contents)."""
    h = home or os.path.expanduser("~")
    if preset == "claude":
        cdir = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(h, ".claude")
        return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")
                    or os.path.isfile(os.path.join(cdir, ".credentials.json"))
                    or os.path.isfile(os.path.join(h, ".claude.json")))
    if preset == "codex":
        cxdir = os.environ.get("CODEX_HOME") or os.path.join(h, ".codex")
        return bool(os.environ.get("OPENAI_API_KEY") or os.path.isfile(os.path.join(cxdir, "auth.json")))
    if preset == "agy":
        adir = os.path.join(h, ".gemini", "antigravity-cli")
        return bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
                    or os.path.isfile(os.path.join(adir, "antigravity-oauth-token"))
                    or os.path.isfile(os.path.join(adir, "settings.json")))
    return True


def availability(cfg=None, home=None, scene_mode=True):
    """Compute per-model availability, installation & auth hints without network I/O. -> {id: {ok, state, badge, reason, warn, exe}}."""
    cfg = cfg or {}
    out = {"off": {"ok": True, "state": "ready", "badge": "tắt", "reason": "Tắt bước lập kế hoạch riêng.", "warn": "", "exe": ""}}
    gw_url = str(cfg.get("url") or "").strip()
    gw_ok = bool(re.match(r"^https?://[^\s\"'<>]{1,300}$", gw_url))
    for qid in ("qwen", "nothink", "think"):
        out[qid] = (
            {"ok": True, "state": "ready", "badge": "nội bộ", "reason": "Gateway API mặc định (" + gw_url + ")", "warn": "", "exe": ""}
            if gw_ok else
            {"ok": False, "state": "unconfigured", "badge": "chưa cấu hình", "reason": "Chưa nhập địa chỉ URL API Qwen trong Cài đặt.", "warn": "", "exe": ""}
        )
    relay = cfg.get("relay") or {}
    if scene_mode:
        out["codex-relay"] = {"ok": False, "state": "unsupported", "badge": "không hỗ trợ 3D",
                              "reason": "Codex qua SSH chưa hỗ trợ chế độ dựng cảnh 3D Blender — hãy chọn model trên máy này hoặc API.", "warn": "", "exe": ""}
    elif not (relay.get("host") and relay.get("workdir")):
        out["codex-relay"] = {"ok": False, "state": "unconfigured", "badge": "chưa cấu hình",
                              "reason": "Chưa cấu hình máy chủ SSH và thư mục rỗng trong Cài đặt.", "warn": "", "exe": ""}
    else:
        out["codex-relay"] = {"ok": True, "state": "ready", "badge": "SSH", "reason": str(relay.get("host") or ""), "warn": "", "exe": ""}

    def _cli_entry(preset, cmd=""):
        if preset in CLI_PRESETS:
            exe_name = CLI_PRESETS[preset]["exe"]
            exe = find_exe(exe_name, cfg)
            if not exe:
                return {"ok": False, "state": "missing_cli", "badge": "chưa cài",
                        "reason": "Chưa cài chương trình '%s' trên máy này (cài đặt rồi bấm ↻ Quét lại)." % exe_name, "warn": "", "exe": ""}
            if cli_auth_status(preset, home=home):
                return {"ok": True, "state": "ready", "badge": "đã cài", "reason": "Thấy tại %s" % exe, "warn": "", "exe": exe}
            return {"ok": True, "state": "auth_warn", "badge": "kiểm tra đăng nhập", "reason": "Thấy tại %s" % exe,
                    "warn": "Chưa thấy tệp phiên đăng nhập chuẩn của '%s' — bấm ✓ thử hoặc đăng nhập trong terminal nếu gọi bị lỗi." % exe_name, "exe": exe}
        try:
            parts = shlex.split(str(cmd or ""), posix=(os.name != "nt"))
        except ValueError:
            parts = []
        p0 = parts[0] if parts else ""
        exe = (shutil.which(p0) or (p0 if os.path.isfile(p0) else None)) if p0 else None
        if not exe:
            return {"ok": False, "state": "missing_cli", "badge": "chưa cài",
                    "reason": "Không tìm thấy lệnh '%s' trên máy này." % (p0 or "?"), "warn": "", "exe": ""}
        return {"ok": True, "state": "ready", "badge": "đã cài", "reason": "Thấy tại %s" % exe, "warn": "", "exe": exe}

    for cid in ("codex", "agy"):
        out[cid] = _cli_entry(cid)
    for a in cfg.get("advisors") or []:
        aid = a.get("id")
        if not aid:
            continue
        if a.get("type") == "cli":
            out[aid] = _cli_entry(a.get("preset") or "custom", a.get("command") or "")
        else:
            u = str(a.get("url") or "").strip()
            if not re.match(r"^https?://[^\s\"'<>]{1,300}$", u):
                out[aid] = {"ok": False, "state": "unconfigured", "badge": "chưa cấu hình", "reason": "Chưa cấu hình URL API hợp lệ.", "warn": "", "exe": ""}
            elif a.get("kind") == "anthropic" and not _read_key(a):
                out[aid] = {"ok": False, "state": "unconfigured", "badge": "thiếu khoá API", "reason": "API Anthropic cần khoá API (nhập trong Cài đặt).", "warn": "", "exe": ""}
            else:
                out[aid] = {"ok": True, "state": "ready", "badge": "API" if a.get("external") else "nội bộ", "reason": u, "warn": "", "exe": ""}
    return out


def probe_id(cfg, llm, model_id, timeout=None):
    """Run a live callability check for a single configured/built-in model id. -> {ok, callable, badge, detail, sec, availability}."""
    from . import tunables as _tn
    timeout = _tn.get("advisors.probe_id.timeout_s") if timeout is None else timeout
    av_all = availability(cfg)
    av = av_all.get(model_id)
    if av and not av.get("ok"):
        return {"ok": False, "callable": False, "badge": av.get("badge") or "không dùng được", "detail": av.get("reason") or "", "sec": 0.0, "availability": av_all}
    if model_id == "off":
        return {"ok": True, "callable": True, "badge": "tắt", "detail": "OK", "sec": 0.0, "availability": av_all}
    t0 = time.time()
    if model_id in ("qwen", "nothink", "think"):
        from . import config as cfg_mod, llm as llm_mod
        try:
            key = cfg_mod.read_key(cfg)
        except SystemExit:
            key = ""
        r = llm_mod.probe(cfg.get("url") or "", cfg.get("model") or "", key, timeout=timeout)
        ok = bool(r.get("ok"))
        return {"ok": ok, "callable": ok, "badge": "sẵn sàng" if ok else "không gọi được",
                "detail": r.get("detail") or ("OK" if ok else "Lỗi"), "sec": round(time.time() - t0, 1), "availability": av_all}
    a = {"id": model_id, "type": "cli", "preset": model_id} if model_id in ("codex", "agy") else find(cfg, model_id)
    if not a:
        return {"ok": False, "callable": False, "badge": "không tìm thấy", "detail": "Model '%s' chưa có trong cấu hình." % model_id, "sec": 0.0, "availability": av_all}
    res = self_test(a, cfg, timeout=timeout)
    ok = bool(res.get("ok"))
    det = str(res.get("detail") or "")
    low = det.lower()
    if ok:
        badge = "sẵn sàng"
    elif "not found" in low:
        badge = "chưa cài"
    elif _tn.has_keyword(low, "advisors.auth_error"):
        badge = "lỗi đăng nhập / khoá"
    else:
        badge = "không gọi được"
    return {"ok": ok, "callable": ok, "badge": badge, "detail": det, "sec": res.get("sec", 0.0), "availability": av_all}


def is_private_host(url):
    try:
        h = urllib.parse.urlparse(url).hostname or ""
    except ValueError:
        return False
    if h in ("localhost", "::1") or h.endswith(".local"):
        return True
    m = re.match(r"^(\d+)\.(\d+)\.\d+\.\d+$", h)
    return bool(m and (m.group(1) in ("10", "127") or (m.group(1) == "192" and m.group(2) == "168") or (m.group(1) == "172" and 16 <= int(m.group(2)) <= 31)))


def validate(a):
    """-> (clean advisor dict, error). Raises nothing. `key` is not part of the dict (it goes to its own file)."""
    if not isinstance(a, dict):
        return None, "advisor must be an object"
    aid = str(a.get("id", "")).strip().lower()
    if not _ID.match(aid) or aid in BUILTIN:
        return None, "advisor id must be 1-24 chars of a-z 0-9 _ - and not a built-in name"
    label = str(a.get("label", "")).strip() or aid
    if len(label) > 40 or re.search(r"[\x00-\x1f<>]", label):
        return None, "advisor name is not valid"
    out = {"id": aid, "label": label, "type": a.get("type")}
    if out["type"] == "api":
        kind, url = a.get("kind") or "openai", str(a.get("url", "")).strip()
        if kind not in API_KINDS:
            return None, "api kind must be openai or anthropic"
        if not re.match(r"^https?://[^\s\"'<>]{1,300}$", url):
            return None, "advisor URL must start with http:// or https://"
        model = str(a.get("model", "")).strip()
        if len(model) > 120 or re.search(r"[\s\"'<>]", model) or (kind == "anthropic" and not model):
            return None, "model name is not valid (the Anthropic API needs one)"
        out.update(kind=kind, url=url, model=model, key_file=a.get("key_file") or None)
        if kind == "openai" and a.get("think"):
            out["think"] = True
        out["external"] = bool(a["external"]) if "external" in a else not is_private_host(url)
    elif out["type"] == "cli":
        preset = a.get("preset") or "custom"
        if preset not in CLI_PRESETS and preset != "custom":
            return None, "unknown CLI preset"
        out["preset"] = preset
        if preset != "custom":
            model, effort = str(a.get("model", "") or "").strip(), str(a.get("effort", "") or "").strip()
            fb = str(a.get("fallback_model", "") or "").strip() if preset == "claude" else ""
            pi = presets_info().get(preset) or {}
            allowed_efforts = tuple(dict.fromkeys(list(CLI_PRESETS[preset]["efforts"]) + list(pi.get("efforts") or ())))
            if model and not _MODEL.match(model):
                return None, "model name is not valid"
            if fb and not _MODEL.match(fb):
                return None, "fallback model name is not valid"
            if effort and effort not in allowed_efforts:
                return None, "effort must be one of: " + ", ".join(allowed_efforts)
            out.update({k: v for k, v in (("model", model), ("effort", effort), ("fallback_model", fb)) if v})
            if a.get("web"):
                out["web"] = True                                                    # may search / fetch web pages; local files stay out of reach
        if preset == "custom":
            cmd = str(a.get("command", "")).strip()
            if not cmd or len(cmd) > 500 or re.search(r"[\x00\r\n]", cmd):
                return None, "custom command is empty or contains control characters"
            try:
                parts = shlex.split(cmd, posix=(os.name != "nt"))
            except ValueError as e:
                return None, "custom command cannot be parsed (%s)" % e
            if not parts or parts[0].startswith("-"):
                return None, "custom command must start with a program"
            out["command"] = cmd
        out["external"] = bool(a["external"]) if "external" in a else True        # a CLI normally talks to a cloud service
    else:
        return None, "advisor type must be api or cli"
    return out, ""


def validate_list(lst):
    if not isinstance(lst, list) or len(lst) > 24:
        return None, "advisors must be a list of at most 24"
    out, seen = [], set()
    for a in lst:
        c, err = validate(a)
        if err:
            return None, "%s: %s" % ((a or {}).get("id", "?") if isinstance(a, dict) else "?", err)
        if c["id"] in seen:
            return None, "duplicate advisor id " + c["id"]
        seen.add(c["id"]); out.append(c)
    return out, ""


def find(cfg, aid):
    for a in (cfg or {}).get("advisors") or []:
        if a.get("id") == aid:
            return a
    return None


def names(cfg):
    return list(BUILTIN) + [a["id"] for a in (cfg.get("advisors") or [])]


def worker_names(cfg):
    """Any model in the unified pool (default Qwen API gateway, custom API/CLI models, Codex CLI, Antigravity CLI) can act as the worker."""
    return ["qwen", "nothink", "think", "codex", "agy"] + [a["id"] for a in (cfg.get("advisors") or [])]


def is_external(cfg, aid):
    a = find(cfg, aid)
    return aid in BUILTIN_EXTERNAL if a is None else bool(a.get("external"))


def meta(cfg):
    """What the UI lists: built-ins first, then the user's advisors."""
    out = [{"id": b, "label": BUILTIN_LABELS[b], "external": b in BUILTIN_EXTERNAL, "builtin": True} for b in BUILTIN]
    for a in cfg.get("advisors") or []:
        d = {"id": a["id"], "label": a["label"], "external": bool(a.get("external")), "builtin": False, "type": a["type"]}
        d.update({k: a[k] for k in ("kind", "url", "model", "effort", "fallback_model", "preset", "command", "web", "think") if a.get(k)})
        d["has_key"] = bool(a.get("key_file") and os.path.isfile(os.path.expanduser(a["key_file"])))
        out.append(d)
    return out


def models_meta(cfg):
    """Unified model pool displayed in Settings and role pickers (Cố vấn / Thực thi)."""
    gw_model = (cfg or {}).get("model") or ""
    gw_url = (cfg or {}).get("url") or ""
    out = [
        {"id": "qwen", "label": ("Qwen API (" + gw_model + ")") if gw_model else "Qwen API (gateway mặc định)",
         "external": False, "builtin": True, "gateway": True, "type": "api", "kind": "openai", "url": gw_url, "model": gw_model},
        {"id": "think", "label": "Qwen API (suy nghĩ sâu)",
         "external": False, "builtin": True, "gateway": True, "type": "api", "kind": "openai", "url": gw_url, "model": gw_model, "think": True},
    ]
    for a in meta(cfg):
        if not a.get("builtin"):
            out.append(a)
    out.append({"id": "codex", "label": BUILTIN_LABELS["codex"], "external": True, "builtin": True, "type": "cli", "preset": "codex"})
    out.append({"id": "agy", "label": BUILTIN_LABELS["agy"], "external": True, "builtin": True, "type": "cli", "preset": "agy"})
    out.append({"id": "codex-relay", "label": BUILTIN_LABELS["codex-relay"], "external": True, "builtin": True, "planner_only": True})
    return out


def _read_key(a):
    p = a.get("key_file")
    if not p:
        return ""
    try:
        with open(os.path.expanduser(p), encoding="utf-8-sig") as f:
            return f.read().strip()
    except OSError:
        return ""


def ask(a, prompt, cfg=None, timeout=None, key=None, raw=False, skills=False):
    """-> (text, error). Never raises."""
    from . import tunables as _tn
    timeout = _tn.get("advisors.ask.timeout_s") if timeout is None else timeout
    try:
        with _tracked(a, timeout):
            if a["type"] == "api":
                return _ask_api(a, prompt, timeout, key if key is not None else _read_key(a))
            return _ask_cli(a, prompt, cfg, timeout, raw, skills)
    except Exception as e:                                                   # noqa: BLE001 - an advisor must never crash the agent
        return "", "%s: %s" % (type(e).__name__, str(e)[:160])


_CODEX_ITEM = {"reasoning": "đang suy luận", "command_execution": "đang chạy lệnh trong thư mục tạm", "web_search": "đang tra cứu internet",
               "agent_message": "đã viết câu trả lời", "todo_list": "đang lập danh sách việc", "mcp_tool_call": "đang gọi công cụ"}


def _codex_event(x, act, seen):
    """One line of `codex exec --json`: tell the user what Codex reports, remember the answer and the failure."""
    kind = str(x.get("type") or "")
    item = x.get("item") if isinstance(x.get("item"), dict) else {}
    it, said = str(item.get("type") or ""), str(item.get("text") or item.get("query") or item.get("command") or "")
    if kind == "thread.started":
        act.step("Codex đã khởi động")
    elif kind == "turn.started":
        act.step("Codex đã nhận yêu cầu và đang suy luận")
    elif kind.startswith("item.") and it in _CODEX_ITEM:
        act.step("Codex " + _CODEX_ITEM[it], said)
        if it == "agent_message" and kind == "item.completed":
            seen["answer"] = said
    elif kind == "turn.completed":
        act.step("Codex đã xong")
    elif kind in ("error", "turn.failed"):
        err = x.get("error") if isinstance(x.get("error"), dict) else x
        seen["error"] = str(err.get("message") or err)
        act.step("Codex báo lỗi", seen["error"])
    else:
        act.step("")


def _run_codex(argv, text, wd, timeout):
    """`codex exec` with its progress events read as they come -> (answer, error). The answer is taken from the -o file."""
    last = os.path.join(wd, "last-message.txt")
    argv = argv[:-1] + ["--json", "-o", last, "-"]
    seen, plain, errors = {"answer": "", "error": ""}, [], []
    with activity.track("Cố vấn Codex", "cli", int(timeout or 0)) as act:
        p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", cwd=wd, **NOWIN)

        def feed():
            try:
                p.stdin.write(text); p.stdin.close()
            except OSError:
                pass

        def out():
            for ln in p.stdout:
                try:
                    x = json.loads(ln)
                except ValueError:
                    x = None
                if isinstance(x, dict) and "type" in x:
                    _codex_event(x, act, seen)
                else:
                    plain.append(ln)

        def err():
            for ln in p.stderr:
                errors.append(ln.rstrip()); del errors[:-20]
        threads = [threading.Thread(target=f, daemon=True) for f in (feed, out, err)]
        for t in threads:
            t.start()
        try:
            with proc.stoppable(p) as state:
                p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill_tree(p); p.wait()
            return "", "timed out after %ds" % timeout
        finally:
            for t, pipe in zip(threads, (None, p.stdout, p.stderr)):
                t.join(5)
                if pipe and not t.is_alive():
                    pipe.close()
        if state["stopped"]:
            return "", "stopped by user"
    answer = ""
    try:
        with open(last, encoding="utf-8", errors="replace") as f:
            answer = f.read().strip()
    except OSError:
        pass
    answer = answer or seen["answer"].strip() or "".join(plain).strip()
    if p.returncode != 0 or not answer:
        why = seen["error"] or ([x for x in errors if x.strip()] or [x.strip() for x in plain if x.strip()] or ["no output"])[-1]
        return "", "exit %d: %s" % (p.returncode, why[:200])
    return answer, ""


def _tracked(a, timeout):
    who = "Cố vấn " + str(a.get("label") or a.get("preset") or a.get("id") or "")
    return activity.track(who, "cli", int(timeout or 0))


def can_see_images(a):
    """Claude Code CLI, Antigravity CLI (agy), and Anthropic Messages API advisors accept image inputs."""
    return bool(a) and ((a.get("type") == "cli" and a.get("preset") in ("claude", "agy")) or (a.get("type") == "api" and a.get("kind") == "anthropic"))


def resolve_external_reviewer(cfg, current_planner="", planner_model="", planner_effort="", confirm_external=False):
    """Resolve an independent external/strong advisor model `(id, submodel, effort, can_vision, label)` for post-build review across all flows.
    Respects `ask_external`: never auto-elevates to an unconfirmed external service when `ask_external` is True.
    Returns `('', '', '', False, '')` when no external/independent advisor is configured, available, or authorized.
    """
    cfg = cfg or {}
    local_ids = {"", "off", "qwen", "nothink", "think"}
    cur_base, cur_m, cur_e = parse_model_spec(str(current_planner or "").strip(), cfg) if current_planner else ("", "", "")
    cfg_base, cfg_m, cfg_e = parse_model_spec(str(cfg.get("planner") or "").strip(), cfg) if cfg.get("planner") else ("", "", "")
    av = availability(cfg, scene_mode=False)

    def _info(aid):
        if aid in ("codex", "agy"):
            return {"id": aid, "label": CLI_PRESETS[aid]["label"], "type": "cli", "preset": aid, "external": True}
        return find(cfg, aid)

    # 1. If the current turn's planner is ALREADY an external/non-local advisor and available, use it directly
    if cur_base not in local_ids and (av.get(cur_base) or {}).get("ok"):
        a = _info(cur_base) or {}
        sm = planner_model or cur_m or cfg.get("planner_model") or a.get("model") or ""
        ef = planner_effort or cur_e or cfg.get("planner_effort") or a.get("effort") or ""
        lbl = (a.get("label") or cur_base) + (" (" + " · ".join(x for x in (sm, ef) if x) + ")" if (sm or ef) else "")
        return cur_base, sm, ef, can_see_images(a), lbl

    # 2. Otherwise inspect configured default planner & advisors list (respecting `ask_external` privacy gate)
    allow_ext = (cfg.get("ask_external", True) is False) or bool(confirm_external)
    cands = []
    if cfg_base and cfg_base not in local_ids:
        cands.append((cfg_base, cfg.get("planner_model") or cfg_m, cfg.get("planner_effort") or cfg_e))
    for a in cfg.get("advisors") or []:
        aid = a.get("id") or ""
        if aid and aid not in local_ids and all(x[0] != aid for x in cands):
            cands.append((aid, a.get("model") or "", a.get("effort") or ""))
    for bid in ("agy", "codex"):
        if all(x[0] != bid for x in cands):
            cands.append((bid, "", ""))

    for cid, cm, ce in cands:
        if not (av.get(cid) or {}).get("ok"):
            continue
        if is_external(cfg, cid) and not allow_ext:
            continue
        a = _info(cid) or {}
        sm = cm or a.get("model") or ""
        ef = ce or a.get("effort") or ""
        lbl = (a.get("label") or cid) + (" (" + " · ".join(x for x in (sm, ef) if x) + ")" if (sm or ef) else "")
        return cid, sm, ef, can_see_images(a), lbl

    return "", "", "", False, ""


CLI_CHARS, CUSTOM_CLI_CHARS = 700_000, 180_000     # a custom command may take the prompt as an argument, which the system limits
API_CHARS, ANTHROPIC_CHARS = 240_000, 700_000
# characters of project documents in one request: (one file, all attached files, files read on their own, ceiling for both together)
DOC_BUDGET = {"large": (300_000, 450_000, 150_000, 600_000),     # Claude, Codex, Antigravity, Anthropic API
              "local": (150_000, 150_000, 48_000, 175_000),      # the internal Qwen (about 3.4 characters a token, 98k tokens of context) and OpenAI-style APIs
              "command": (60_000, 90_000, 48_000, 138_000)}      # a custom command line


def doc_budget(cfg, advisor_id):
    base = parse_model_spec(advisor_id, cfg)[0] if advisor_id else ""
    if base in ("qwen", "nothink", "think", "off"):
        return DOC_BUDGET["local"]
    if base in ("codex", "agy"):
        return DOC_BUDGET["large"]
    a = find(cfg, base) or {}
    if (a.get("type") == "cli" and a.get("preset") in CLI_PRESETS) or (a.get("type") == "api" and a.get("kind") == "anthropic"):
        return DOC_BUDGET["large"]
    return DOC_BUDGET["local" if a.get("type") == "api" else "command"]


def cli_chars(a):
    return int(os.environ.get("CADFABRIC_CLI_CHARS") or (CLI_CHARS if a.get("preset") in CLI_PRESETS else CUSTOM_CLI_CHARS))


def clip_prompt(prompt, limit):
    """Preserve head (TASK) and tail (ISSUES/WORKER REPORT/instructions) when a prompt exceeds `limit` chars."""
    if len(prompt) <= limit:
        return prompt
    head = max(200, int(limit * 0.35))
    tail = max(200, limit - head - 80)
    if head + tail >= len(prompt):
        return prompt
    omitted = len(prompt) - head - tail
    return prompt[:head] + ("\n...[middle truncated (%d chars) to fit advisor limit]...\n" % omitted) + prompt[-tail:]


def _run_agy(a, text, cfg=None, timeout=None, skills=False, images=None):
    """Run Antigravity CLI (`agy`) over NDJSON stream-json in an empty permission-locked tempdir. -> (text, error, usage)."""
    from . import tunables as _tn
    timeout = _tn.get("advisors.run_agy.timeout_s") if timeout is None else timeout
    try:
        with tempfile.TemporaryDirectory(prefix="cadfabric-agy-") as wd:
            argv, _ = cli_argv(a, cfg, wd, skills=skills)
            body = text
            if images:
                paths = []
                for i, im in enumerate(images):
                    ext_i = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}[im["mime"]]
                    pth = os.path.join(wd, "picture-%d.%s" % (i + 1, ext_i))
                    with open(pth, "wb") as f:
                        f.write(base64.b64decode(im["data"]))
                    paths.append(pth)
                wd_norm = re.sub(r"^[A-Za-z]:", "", wd.replace("\\", "/"))
                perms = {"allow": ["read_file(" + wd_norm + "/*)"], "deny": ["command(*)", "write_file(*)", "mcp(*)"]}
                if a.get("web"):
                    perms["allow"].extend(["read_url(*)", "search_web(*)"])
                if "--settings" in argv:
                    argv[argv.index("--settings") + 1] = json.dumps({"permissions": perms})
                argv += ["--add-dir", wd]
                body = "Look at these picture files first (view_file / read_file): " + ", ".join(paths) + "\n\n" + text
            stdin = json.dumps({"event": "user", "message": {"content": body}}) + "\n"
            try:
                r = proc.run(argv, input=stdin, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, cwd=wd, **NOWIN)
            except proc.Stopped:
                return "", "stopped by user", {}
            except subprocess.TimeoutExpired:
                return "", "timed out after %ds" % timeout, {}
        res = {}
        for ln in (r.stdout or "").splitlines():
            try:
                x = json.loads(ln)
            except ValueError:
                continue
            if isinstance(x, dict) and x.get("event") == "result":
                res = x.get("result") or {}
            elif isinstance(x, dict) and "response" in x and "status" in x:
                res = x
        u = res.get("usage") or {}
        resp = (res.get("response") or "").strip()
        status = str(res.get("status") or "")
        if r.returncode != 0 or (status and status != "SUCCESS") or not resp:
            err_msg = res.get("error") or resp or ((r.stderr or "").strip().splitlines() or ["no output"])[-1]
            return "", "exit %d: %s" % (r.returncode, str(err_msg)[:200]), {}
        cin = u.get("cache_read_tokens") or 0
        raw_in = u.get("input_tokens") or 0
        return resp, "", {"input": max(0, raw_in - cin), "cache_read": cin, "cache_write": 0,
                          "output": u.get("output_tokens") or 0, "usd": 0, "estimated": False}
    except Exception as e:                                                   # noqa: BLE001 - an advisor must never crash the agent
        return "", "%s: %s" % (type(e).__name__, str(e)[:160]), {}


def ask_metered(a, prompt, cfg=None, timeout=None, system=None, images=None, max_tokens=None, temperature=0.2):
    from . import tunables as _tn
    timeout = _tn.get("advisors.ask_metered.timeout_s") if timeout is None else timeout
    with _tracked(a, timeout) as act:
        res = _ask_metered(a, prompt, cfg, timeout, system, images, max_tokens, temperature, act=act)
        act.add_usage(a.get("model") or a.get("preset") or a.get("id") or "", res[2] if len(res) > 2 else None)
        return res


def _ask_metered(a, prompt, cfg, timeout, system, images, max_tokens, temperature, act=None):
    """Like ask(raw=True) but also returns token usage. -> (text, error, usage). Claude CLI, Agy CLI & API models return real token counts when available."""
    cli_lim = cli_chars(a)
    if a.get("type") == "api":
        return _ask_api_metered(a, prompt, timeout, _read_key(a), system=system, max_tokens=max_tokens, temperature=temperature, images=images, act=act)
    if a.get("type") == "cli" and a.get("preset") == "agy":
        clipped = clip_prompt(prompt, cli_lim)
        full = ((system + "\n\n") if system else "") + clipped
        return _run_agy(a, full, cfg, timeout, images=images)
    if a.get("type") == "cli" and a.get("preset") == "claude":
        try:
            with tempfile.TemporaryDirectory(prefix="cadfabric-adv-") as wd:
                argv, _ = cli_argv(a, cfg, wd)
                if "--output-format" in argv:
                    argv[argv.index("--output-format") + 1] = "json"
                else:
                    argv += ["--output-format", "json"]
                if system:
                    argv += ["--system-prompt", system]
                clipped = clip_prompt(prompt, cli_lim)
                stdin = clipped
                as_files = bool(images and (os.name == "nt" or os.environ.get("CADFABRIC_IMAGES_AS_FILES")))
                if as_files:
                    # the CLI exits silently on Windows when given base64 image blocks: save them in the throw-away folder and let the model read them with the Read tool only
                    paths = []
                    for i, im in enumerate(images):
                        pth = os.path.join(wd, "picture-%d.%s" % (i + 1, {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}[im["mime"]]))
                        with open(pth, "wb") as f:
                            f.write(base64.b64decode(im["data"]))
                        paths.append(pth)
                    i = argv.index("--tools"); argv[i:i + 2] = ["--tools", "Read", "--allowedTools", "Read"]
                    argv += ["--add-dir", wd]
                    stdin = "Look at these picture files with the Read tool first: " + ", ".join(paths) + "\n\n" + clipped
                    images = None
                elif images or a.get("stream"):                                 # stream-json keeps text separate from thinking and survives max_output_tokens
                    argv[argv.index("--output-format") + 1] = "stream-json"
                    if "--verbose" not in argv:
                        argv += ["--verbose"]
                    if images:                                                   # images go in as base64 content blocks over stream-json
                        argv += ["--input-format", "stream-json"]
                        blocks = [{"type": "image", "source": {"type": "base64", "media_type": im["mime"], "data": im["data"]}} for im in images]
                        stdin = json.dumps({"type": "user", "message": {"role": "user", "content": blocks + [{"type": "text", "text": clipped}]}}) + "\n"
                try:
                    r = proc.run(argv, input=stdin, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, cwd=wd, **NOWIN)
                except proc.Stopped:
                    return "", "stopped by user", {}
                except subprocess.TimeoutExpired:
                    return "", "timed out after %ds" % timeout, {}
            d, msg_order, msg_texts = {}, [], {}
            for ln in (r.stdout or "").strip().splitlines():
                try:
                    x = json.loads(ln)
                except ValueError:
                    continue
                if not isinstance(x, dict):
                    continue
                if x.get("type") == "assistant" and isinstance(x.get("message"), dict):
                    mid = str(x["message"].get("id") or len(msg_order))
                    parts = [b.get("text", "") for b in (x["message"].get("content") or []) if isinstance(b, dict) and b.get("type") == "text"]
                    if parts:
                        if mid not in msg_texts:
                            msg_order.append(mid)
                        msg_texts[mid] = "".join(parts)
                elif x.get("type") == "result" or "result" in x or "is_error" in x:
                    d = x
            streamed = "".join(msg_texts[k] for k in msg_order).strip()
            u = d.get("usage") or {}
            text = (d.get("result") or "").strip()
            hit_max = (d.get("error") == "max_output_tokens" or d.get("apiError") == "max_output_tokens" or "output token maximum" in text.lower())
            if r.returncode != 0 or d.get("is_error") or not text:
                if hit_max and streamed:
                    return streamed, "", {"input": u.get("input_tokens", 0), "cache_read": u.get("cache_read_input_tokens", 0),
                                          "cache_write": u.get("cache_creation_input_tokens", 0), "output": u.get("output_tokens", 0),
                                          "usd": d.get("total_cost_usd", 0) or 0, "estimated": False, "truncated": True}
                err_msg = text or ((r.stderr or "").strip().splitlines() or ["no output"])[-1]
                return "", "exit %d: %s" % (r.returncode, str(err_msg)[:200]), {"usd": d.get("total_cost_usd", 0) or 0}     # a failed call can still be billed
            return text, "", {"input": u.get("input_tokens", 0), "cache_read": u.get("cache_read_input_tokens", 0), "cache_write": u.get("cache_creation_input_tokens", 0),
                              "output": u.get("output_tokens", 0), "usd": d.get("total_cost_usd", 0) or 0, "estimated": False}
        except Exception as e:                                                   # noqa: BLE001 - an advisor must never crash the agent
            return "", "%s: %s" % (type(e).__name__, str(e)[:160]), {}
    text, err = ask(a, ((system + "\n\n") if system else "") + prompt, cfg, timeout, raw=True)
    est = {"input": (len(prompt) + len(system or "")) // 4, "output": len(text) // 4, "cache_read": 0, "cache_write": 0, "usd": 0, "estimated": True}
    return text, err, est


def valid_model_override(m):
    s = str(m or "").strip()
    return True if not s else bool(_MODEL.match(s))


def valid_effort_override(e, cfg=None):
    s = str(e or "").strip()
    if not s:
        return True
    if not _EFFORT.match(s):
        return False
    allowed = set(ALL_EFFORTS)
    for info in (presets_info(cfg) or {}).values():
        allowed.update(info.get("efforts") or ())
    return s in allowed


_EFF_RANK = ("minimal", "low", "medium", "high", "xhigh", "max")


def normalize_effort_for(adv, effort, cfg=None):
    """Normalize or clamp `effort` to a value supported by `adv` (and `adv.get('model')`). Returns '' when unsupported."""
    e = str(effort or "").strip().lower()
    if not e or not isinstance(adv, dict):
        return ""
    if adv.get("type") == "api":
        if adv.get("kind") == "openai":
            return "think" if e in ("think", "medium", "high", "xhigh", "max") else "nothink"
        return ""
    if adv.get("type") != "cli":
        return ""
    pr = str(adv.get("preset") or "").strip()
    if pr not in CLI_PRESETS:
        return ""
    if e == "think":
        e = "high"
    elif e == "nothink":
        e = "low"
    info = presets_info(cfg).get(pr) or {}
    cat = info.get("catalog") or []
    mid = str(adv.get("model") or "").strip()
    sup = None
    if mid:
        hit = next((c for c in cat if c.get("id") == mid), None)
        if hit:
            if hit.get("baked_effort"):
                base_id = _AGY_SUFFIX.sub(r"\1", mid)
                bhit = next((c for c in cat if c.get("id") == base_id), None)
                sup = list((bhit or {}).get("efforts") or info.get("efforts") or CLI_PRESETS[pr]["efforts"])
            elif hit.get("no_effort"):
                return ""
            elif hit.get("efforts"):
                sup = list(hit["efforts"])
    if sup is None:
        sup = list(info.get("efforts") or CLI_PRESETS[pr]["efforts"])
    if not sup:
        return ""
    if e in sup:
        return e
    if e in _EFF_RANK:
        idx = _EFF_RANK.index(e)
        ranked = [x for x in sup if x in _EFF_RANK]
        if ranked:
            return min(ranked, key=lambda x: (abs(_EFF_RANK.index(x) - idx), _EFF_RANK.index(x)))
    return sup[0]


def parse_model_spec(spec, cfg=None):
    """Parse 'base[:submodel][@effort]' -> (base_id, submodel, effort). Keeps plain IDs and Ollama tags like qwen:32b intact."""
    s = str(spec or "").strip()
    effort = ""
    if "@" in s:
        head, tail = s.rsplit("@", 1)
        if head and valid_effort_override(tail, cfg):
            s, effort = head, tail
    submodel = ""
    if ":" in s:
        head, tail = s.split(":", 1)
        if head:
            s, submodel = head, tail
    return s, submodel, effort


def can_search_web(cfg, model_id):
    """True when `model_id` supports built-in web search (Codex CLI, Claude CLI, Antigravity CLI)."""
    base_id, _sp_m, _sp_e = parse_model_spec(model_id, cfg) if isinstance(model_id, str) else (model_id, "", "")
    if base_id in ("codex", "agy"):
        return True
    adv = find(cfg, base_id)
    return bool(adv and adv.get("type") == "cli" and adv.get("preset") in ("codex", "claude", "agy"))


def chat_model(cfg, model_id, llm, system, user, timeout=None, max_tokens=4000, temperature=0.2, images=None, submodel=None, effort=None, web=None, vision=False):
    """Run any model from the unified pool (default Qwen gateway, custom API/CLI, Codex CLI) -> (text, usage)."""
    from . import tunables as _tn
    timeout = _tn.get("advisors.chat_model.timeout_s") if timeout is None else timeout
    base_id, sp_model, sp_eff = parse_model_spec(model_id, cfg) if isinstance(model_id, str) else (model_id, "", "")
    m_over = str((sp_model if submodel is None else submodel) or "").strip()
    e_over = str((sp_eff if effort is None else effort) or "").strip()
    if not valid_model_override(m_over):
        raise ValueError("invalid model name %r" % m_over)
    if not valid_effort_override(e_over, cfg):
        raise ValueError("invalid effort %r" % e_over)
    if base_id in ("off", "qwen", "nothink", "think", "", None):
        think = (e_over in ("medium", "high", "xhigh", "max", "think")) if e_over else (base_id == "think")
        kw = {"think": think, "max_tokens": max_tokens, "temperature": temperature}
        use_m = m_over if (m_over and not foreign_to_gateway(m_over)) else (cfg.get("model") or "")
        if use_m:
            kw["model"] = use_m
        content = user
        if vision and images:                                       # the Qwen server reads pictures (OpenAI image_url parts); only callers that ask for it send them
            content = [{"type": "image_url", "image_url": {"url": "data:%s;base64,%s" % (im["mime"], im["data"])}} for im in images] + [{"type": "text", "text": user}]
        m = llm.chat([{"role": "system", "content": system}, {"role": "user", "content": content}], **kw)
        u = m.get("_usage") or {}
        return m.get("content") or "", {"input": u.get("prompt_tokens", 0), "output": u.get("completion_tokens", 0),
                                        "cache_read": 0, "cache_write": 0, "usd": 0, "estimated": False}
    base = {"id": base_id, "type": "cli", "preset": base_id, "external": True} if base_id in ("codex", "agy") else find(cfg, base_id)
    if base is None:
        raise ValueError("unknown model %r" % model_id)
    adv = dict(base)
    if web is not None:
        if web:
            adv["web"] = True
        else:
            adv.pop("web", None)
    if m_over:
        adv["model"] = m_over
    if e_over:
        e_clean = normalize_effort_for(adv, e_over, cfg)
        if adv.get("type") == "cli" and adv.get("preset") in CLI_PRESETS:
            if e_clean:
                adv["effort"] = e_clean
            else:
                adv.pop("effort", None)
        elif adv.get("type") == "api" and adv.get("kind") == "openai":
            adv["think"] = (e_clean == "think")
    t, err, u = ask_metered(adv, user, cfg, timeout, system=system, images=images, max_tokens=max_tokens, temperature=temperature)
    if err:
        raise RuntimeError(err)
    return t, u


def _ask_api(a, prompt, timeout, key):
    t, err, _ = _ask_api_metered(a, prompt, timeout, key)
    return t, err


def _ask_api_metered(a, prompt, timeout, key, system=None, max_tokens=None, temperature=0.2, images=None, act=None):
    api_lim = int(os.environ.get("CADFABRIC_API_CHARS") or (ANTHROPIC_CHARS if a.get("kind") == "anthropic" else API_CHARS))
    clipped = clip_prompt(prompt, api_lim)
    user_text = clipped if system is not None else (PREFIX + clipped)
    hdr = {"Content-Type": "application/json", "User-Agent": "cadfabric"}
    use_stream = False
    if a["kind"] == "anthropic":
        if key:
            hdr["x-api-key"] = key
        hdr["anthropic-version"] = "2023-06-01"
        content = ([{"type": "image", "source": {"type": "base64", "media_type": im["mime"], "data": im["data"]}} for im in (images or [])]
                   + [{"type": "text", "text": user_text}]) if images else user_text
        body = {"model": a["model"], "max_tokens": max_tokens or int(os.environ.get("CADFABRIC_API_MAX_TOKENS", "16384")),
                "temperature": temperature, "messages": [{"role": "user", "content": content}]}
        if system:
            body["system"] = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
        retry_codes = (408, 429, 500, 502, 503, 504, 529)
    else:
        if key:
            hdr["Authorization"] = "Bearer " + key
        content = ([{"type": "text", "text": user_text}] + [{"type": "image_url", "image_url": {"url": "data:%s;base64,%s" % (im["mime"], im["data"])}} for im in images]
                   ) if images and a.get("vision") else user_text                      # only a model marked as able to look (the internal Qwen) gets pictures this way
        msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": content}]
        body = {"messages": msgs, "max_tokens": max_tokens or int(os.environ.get("CADFABRIC_OPENAI_MAX_TOKENS", "8192")), "temperature": temperature}
        if a.get("model"):
            body["model"] = a["model"]
        if "think" in a:
            body["chat_template_kwargs"] = {"enable_thinking": bool(a["think"])}
            budget = think_budget(body["max_tokens"]) if a["think"] else None
            if budget is not None:                                           # llama-server ends the thinking there and lets the answer follow
                body["thinking_budget_tokens"] = budget
        use_stream = bool(a.get("stream"))
        retry_codes = (408, 429, 500, 502, 503, 504, 529)
    host = (urllib.parse.urlparse(a["url"]).hostname or "").lower()
    is_loopback = host in ("127.0.0.1", "localhost", "::1")
    max_tries = 5 if is_loopback else 10
    fast_test = os.environ.get("CADFABRIC_FAST_AUTORESUME_TEST") == "1"
    d = None
    wasted = {"input": 0, "output": 0, "tries": 0}                           # answers thrown away (empty after thinking): still counted
    for attempt in range(max_tries):
        if a["kind"] != "anthropic":
            if use_stream:
                body["stream"] = True
                body["stream_options"] = {"include_usage": True}
            else:
                body.pop("stream", None)
                body.pop("stream_options", None)
        if act:
            act.waiting()
        try:
            with urllib.request.urlopen(urllib.request.Request(a["url"], json.dumps(body).encode(), hdr), timeout=timeout) as r:
                hdr_ct = ((getattr(r, "headers", None) or {}).get("Content-Type") or "").lower()
                if use_stream and "text/event-stream" in hdr_ct:
                    chunks, sse_usage, finish = [], {}, None
                    for raw in r:
                        if not raw.startswith(b"data:") or raw[5:].strip() == b"[DONE]":
                            if act:
                                act.data()
                            continue
                        chunk = json.loads(raw[5:])
                        if chunk.get("error"):
                            raise RuntimeError("stream error: %s" % str(chunk["error"])[:200])
                        sse_usage = chunk.get("usage") or sse_usage
                        for c in chunk.get("choices") or []:
                            delta = c.get("delta") or {}
                            chunks.append(delta.get("content") or "")
                            if act:
                                act.data(delta.get("content") or "", delta.get("reasoning_content") or "")
                            finish = c.get("finish_reason") or finish
                    if not finish:
                        raise ConnectionResetError("incomplete SSE stream (no finish_reason)")
                    d = {"choices": [{"message": {"content": "".join(chunks)}, "finish_reason": finish}], "usage": sse_usage}
                else:
                    d = json.loads(r.read())
            cand_txt = ("".join(b.get("text", "") for b in (d or {}).get("content", []) if b.get("type") == "text")
                        if a["kind"] == "anthropic" else ((((d or {}).get("choices") or [{}])[0].get("message") or {}).get("content") or ""))
            if not cand_txt.strip() and attempt < max_tries - 1:
                wu = (d or {}).get("usage") or {}
                wasted["input"] += int(wu.get("prompt_tokens") or wu.get("input_tokens") or 0)
                wasted["output"] += int(wu.get("completion_tokens") or wu.get("output_tokens") or 0)
                wasted["tries"] += 1
                if a["kind"] != "anthropic" and (body.get("chat_template_kwargs") or {}).get("enable_thinking"):
                    body["chat_template_kwargs"] = {"enable_thinking": False}
                    if act:
                        act.retry("suy luận hết giới hạn token chưa kịp xuất mã, tự thử lại ở chế độ trực tiếp (lần %d/%d)" % (attempt + 2, max_tries))
                    continue
                if attempt < min(3, max_tries - 1):
                    pause = 0.05 if fast_test else min(15, 2 * (attempt + 1))
                    if act:
                        act.retry("phản hồi rỗng tạm thời, tự thử lại sau %s s (lần %d/%d)" % (pause, attempt + 2, max_tries))
                    time.sleep(pause)
                    continue
            break
        except urllib.error.HTTPError as e:
            raw_err = e.read()[:160].decode("utf-8", "replace")
            if e.code == 400 and use_stream and "stream" in raw_err.lower():
                use_stream = False
                continue
            if e.code == 400 and body.pop("thinking_budget_tokens", None) is not None:
                continue                                                     # a server that does not know the thinking budget
            if e.code not in retry_codes or attempt == max_tries - 1:
                return "", "HTTP %d from %s: %s" % (e.code, urllib.parse.urlparse(a["url"]).netloc, raw_err), {}
            if e.code in (500, 502, 504) and a["kind"] != "anthropic" and int(body.get("max_tokens") or 0) > 4096:
                body["max_tokens"] = max(4096, int(body["max_tokens"]) // 2)
            pause = 0.05 if fast_test else (1 if is_loopback else min(45, 4 * (attempt + 1)))
            if act:
                act.retry("máy chủ bận/lỗi tạm (HTTP %d), tự thử lại sau %s s (lần %d/%d)" % (e.code, pause, attempt + 2, max_tries))
            time.sleep(pause)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if is_loopback or attempt == max_tries - 1:
                reason = getattr(e, "reason", None) or str(e)
                return "", "cannot reach %s (%s)" % (a["url"], reason), {}
            pause = 0.05 if fast_test else min(45, 4 * (attempt + 1))
            if act:
                act.retry("mất kết nối tạm thời, tự thử lại sau %s s (lần %d/%d)" % (pause, attempt + 2, max_tries))
            time.sleep(pause)
    if a["kind"] == "anthropic":
        out = "".join(b.get("text", "") for b in (d or {}).get("content", []) if b.get("type") == "text")
        u = (d or {}).get("usage")
        usage = {"input": u.get("input_tokens", 0), "output": u.get("output_tokens", 0),
                 "cache_read": u.get("cache_read_input_tokens", 0), "cache_write": u.get("cache_creation_input_tokens", 0),
                 "usd": 0, "estimated": False, "truncated": (d or {}).get("stop_reason") == "max_tokens"} if isinstance(u, dict) else {"input": (len(user_text) + len(system or "")) // 4, "output": len(out) // 4, "cache_read": 0, "cache_write": 0, "usd": 0, "estimated": True}
    else:
        out = (((d or {}).get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        u = (d or {}).get("usage")
        usage = {"input": u.get("prompt_tokens", 0), "output": u.get("completion_tokens", 0),
                 "cache_read": 0, "cache_write": 0, "usd": 0, "estimated": False,
                 "truncated": (((d or {}).get("choices") or [{}])[0].get("finish_reason") == "length")} if isinstance(u, dict) and ("prompt_tokens" in u or "completion_tokens" in u) else {"input": (len(user_text) + len(system or "")) // 4, "output": len(out) // 4, "cache_read": 0, "cache_write": 0, "usd": 0, "estimated": True}
    if wasted["tries"] and out.strip():
        usage["input"] = int(usage.get("input") or 0) + wasted["input"]
        usage["output"] = int(usage.get("output") or 0) + wasted["output"]
        usage["discarded_output"], usage["discarded_tries"] = wasted["output"], wasted["tries"]
    return (out.strip(), "", usage) if out.strip() else ("", "the advisor returned no text", {})


def think_budget(max_tokens):
    """Thinking budget for the internal model: CADFABRIC_THINK_BUDGET (tokens; -1 = none sent), default half of max_tokens. -> int or None."""
    raw = os.environ.get("CADFABRIC_THINK_BUDGET", "").strip()
    try:
        v = int(raw) if raw else max(1024, int(max_tokens or 0) // 2)
    except ValueError:
        v = max(1024, int(max_tokens or 0) // 2)
    if v < 0:
        return None
    return min(v, max(0, int(max_tokens or 0) - 1024)) if max_tokens else v


def cli_argv(a, cfg, cwd, skills=False):
    """-> (argv, prompt_in_args). Pure function (tested)."""
    if a["preset"] in CLI_PRESETS:
        p = CLI_PRESETS[a["preset"]]
        exe = find_exe(p["exe"], cfg)
        if not exe:
            raise RuntimeError("%s not found on this machine (install it and log in)" % p["label"])
        base = [x.replace("{cwd}", cwd) for x in p["args"]]
        if a["preset"] == "agy":
            perms = {"deny": ["command(*)", "read_file(*)", "write_file(*)", "mcp(*)"]}
            if a.get("web"):
                perms["allow"] = ["read_url(*)", "search_web(*)"]
            if skills:
                base = [x for x in base if x != "--disable-slash-commands"]
            m_use, e_use = _agy_model_effort(a.get("model") or "", a.get("effort") or "")
            extra = (["--settings", json.dumps({"permissions": perms})]
                     + (p["model_flag"] + [m_use] if m_use else [])
                     + (p["effort_flag"](e_use) if e_use else []))
            at = len(base) if p["at"] is None else p["at"]
            return [exe] + base[:at] + extra + base[at:], False
        if skills and "--tools" in base:                                            # claude only sees its skills through the Skill tool (and not with slash commands disabled): offer that one tool, nothing else
            base = [x for x in base if x != "--disable-slash-commands"]
            i = base.index("--tools"); base[i:i + 2] = ["--tools", "Skill"]
        pre = []
        if a.get("web"):
            if "web_tools" in p:                                                      # claude: swap the empty tool list for web tools only
                i = base.index("--tools"); base[i:i + 2] = p["web_tools"]
            else:                                                                     # codex: a top-level flag, before `exec`
                pre = p["web_args"]
        extra = ((p["model_flag"] + [a["model"]] if a.get("model") else [])
                 + (p["fallback_flag"] + [a["fallback_model"]] if a.get("fallback_model") and "fallback_flag" in p else [])
                 + (p["effort_flag"](a["effort"]) if a.get("effort") else []))
        at = len(base) if p["at"] is None else p["at"]
        return [exe] + pre + base[:at] + extra + base[at:], False
    parts = shlex.split(a["command"], posix=(os.name != "nt"))
    exe = shutil.which(parts[0]) or (parts[0] if os.path.isfile(parts[0]) else None)
    if not exe:
        raise RuntimeError("program %r not found" % parts[0])
    in_args = any("{prompt}" in x for x in parts)
    return [exe] + [x.replace("{cwd}", cwd) for x in parts[1:]], in_args


def _ask_cli(a, prompt, cfg, timeout, raw=False, skills=False):
    cli_lim = cli_chars(a)
    clipped = clip_prompt(prompt, cli_lim)
    text = clipped if raw else (WEB_PREFIX if a.get("web") else PREFIX) + clipped
    if a.get("preset") == "agy":
        out, err, _ = _run_agy(a, text, cfg, timeout, skills=skills)
        return out, err
    with tempfile.TemporaryDirectory(prefix="cadfabric-adv-") as wd:
        argv, in_args = cli_argv(a, cfg, wd, skills)
        if a.get("preset") == "codex" and not in_args and argv[-1] == "-":
            return _run_codex(argv, text, wd, timeout)
        if in_args:
            argv = [x.replace("{prompt}", text) for x in argv]
        try:
            r = proc.run(argv, input=None if in_args else text, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, cwd=wd,
                         **({"stdin": subprocess.DEVNULL} if in_args else {}), **NOWIN)
        except proc.Stopped:
            return "", "stopped by user"
        except subprocess.TimeoutExpired:
            return "", "timed out after %ds" % timeout
    out = (r.stdout or "").strip()
    if r.returncode != 0 or not out:
        why = ((r.stderr or "").strip().splitlines() or (r.stdout or "").strip().splitlines() or ["no output"])[-1]       # some CLIs explain on stdout
        return "", "exit %d: %s" % (r.returncode, why[:160])
    return out, ""


def self_test(a, cfg=None, key=None, timeout=None):
    """Ask the advisor a trivial question. -> {ok, detail, sec}."""
    from . import tunables as _tn
    timeout = _tn.get("advisors.self_test.timeout_s") if timeout is None else timeout
    t = time.time()
    text, err = ask(a, "Reply with the single word OK.", cfg, timeout, key)
    return {"ok": bool(text), "detail": ("answered: %r" % text[:40]) if text else err, "sec": round(time.time() - t, 1)}


def _strip_html(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", urllib.parse.unquote(s or ""))).strip()


def public_web_search(queries, max_results=4, timeout=None):
    """Fetch public engineering/patent/standard search snippets via urllib (no files/PII).

    Tries DuckDuckGo HTML results and falls back to English Wikipedia search API
    so callers always get clean `{query, title, url, snippet}` records without failing.
    """
    from . import tunables as _tn
    timeout = _tn.get("advisors.public_web_search.timeout_s") if timeout is None else timeout
    if isinstance(queries, str):
        queries = [queries]
    out, seen_urls = [], set()
    headers = {"User-Agent": "CadFabric-Engineering-Research/0.13 (+https://localhost)"}
    for raw_q in (queries or []):
        q = re.sub(r"\s+", " ", str(raw_q or "")).strip()[:220]
        if not q:
            continue
        hits = []
        # 1) DuckDuckGo lightweight HTML
        try:
            url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": q})
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                html = resp.read().decode("utf-8", errors="replace")
            links = re.findall(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', html, re.S)
            snips = re.findall(r'<(?:a|div)[^>]+class="result__snippet"[^>]*>(.*?)</(?:a|div)>', html, re.S)
            for idx, (href, title_html) in enumerate(links):
                m_ud = re.search(r"[?&]uddg=([^&]+)", href)
                real_url = urllib.parse.unquote(m_ud.group(1)) if m_ud else href
                title = _strip_html(title_html)
                snip = _strip_html(snips[idx]) if idx < len(snips) else ""
                if title and real_url.startswith("http") and real_url not in seen_urls:
                    seen_urls.add(real_url)
                    hits.append({"query": q, "title": title[:160], "url": real_url[:300], "snippet": snip[:320]})
                    if len(hits) >= max_results:
                        break
        except Exception:  # noqa: BLE001 - network errors must degrade cleanly
            hits = []
        # 2) Wikipedia public search API fallback when DDG yields nothing
        if not hits:
            try:
                api_url = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode({
                    "action": "query", "list": "search", "srsearch": q, "srlimit": str(max_results), "format": "json",
                })
                req = urllib.request.Request(api_url, headers=headers)
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8", errors="replace"))
                for item in ((data.get("query") or {}).get("search") or [])[:max_results]:
                    title = str(item.get("title") or "").strip()
                    wurl = "https://en.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))
                    if title and wurl not in seen_urls:
                        seen_urls.add(wurl)
                        hits.append({"query": q, "title": title[:160], "url": wurl[:300],
                                     "snippet": _strip_html(item.get("snippet") or "")[:320]})
            except Exception:  # noqa: BLE001
                pass
        out.extend(hits[:max_results])
    return out
