"""One place for settings. Nothing machine specific is hard coded and no secret lives in a file this package writes.

Config file (first that exists): $CADFABRIC_CONFIG, ./cadfabric.json, <user config dir>/cadfabric/config.json
  Linux/Mac: ~/.config/cadfabric/config.json     Windows: %APPDATA%\\cadfabric\\config.json
Keys: url, model, key_file (path to a file holding the API key), planner, relay {host, codex}, codex_bin, data_dir
Environment overrides: CADFABRIC_URL, CADFABRIC_MODEL, CADFABRIC_KEY (the key itself), CADFABRIC_KEY_FILE, CADFABRIC_PLANNER, CADFABRIC_DATA_DIR."""
import json, os, sys

DEFAULTS = {"url": "http://127.0.0.1:18080/v1/chat/completions", "model": "", "key_file": None, "planner": "nothink", "worker": "qwen",
            "design_mode": "mech", "planner_model": "", "planner_effort": "", "followup_effort": "auto",
            "worker_model": "", "worker_effort": "", "mech_budget_usd": 10.0, "mech_auto_run": True, "mech_agent_edit": True, "mech_edit_budget_usd": 5.0,
            "mech_auto_eng": False, "mech_route": "advisor", "mech_web_search": False, "mech_auto_library": True, "mech_library_web": True, "advisor_hours": 2, "agent_hours": 6, "auto_rounds": 2, "auto_review_usd": 10.0, "ask_external": True,
            "relay": {"host": "", "workdir": "", "codex": "codex"}, "codex_bin": None, "data_dir": None, "advisors": [], "viewer": {"kind": "auto", "command": ""}, "workspace": "", "recent": [], "lessons_auto": True}
PLANNERS = ("off", "nothink", "think", "codex", "codex-relay")


def config_dir():
    if sys.platform == "win32":
        return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "cadfabric")
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "cadfabric")


def config_path():
    for p in (os.environ.get("CADFABRIC_CONFIG"), os.path.join(os.getcwd(), "cadfabric.json"), os.path.join(config_dir(), "config.json")):
        if p and os.path.isfile(p):
            return p
    return None


import contextlib
import contextvars

_OVERRIDE = contextvars.ContextVar("cadfabric_cfg_override", default=None)


@contextlib.contextmanager
def override(values: dict):
    """Settings that apply to every `load()` made inside the block (one flow step's own model choice). Nothing is written to disk."""
    tok = _OVERRIDE.set({k: v for k, v in (values or {}).items() if v not in (None, "")} or None)
    try:
        yield
    finally:
        _OVERRIDE.reset(tok)


def load():
    cfg = json.loads(json.dumps(DEFAULTS))
    path = config_path()
    if path:
        with open(path, encoding="utf-8-sig") as f:
            user = json.load(f)
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    for env, k in (("CADFABRIC_URL", "url"), ("CADFABRIC_MODEL", "model"), ("CADFABRIC_KEY_FILE", "key_file"), ("CADFABRIC_PLANNER", "planner"),
                   ("CADFABRIC_WORKER", "worker"), ("CADFABRIC_DATA_DIR", "data_dir")):
        if os.environ.get(env):
            cfg[k] = os.environ[env]
    cfg.update(_OVERRIDE.get() or {})
    if not cfg.get("worker"):
        cfg["worker"] = "qwen"
    if cfg.get("design_mode") not in ("scene", "mech", "arch", "style"):
        cfg["design_mode"] = DEFAULTS["design_mode"]
    cfg["_path"] = path
    from . import advisors
    if cfg["planner"] not in advisors.names(cfg):
        raise SystemExit("config: planner must be one of %s (got %r)" % (", ".join(advisors.names(cfg)), cfg["planner"]))
    if cfg["worker"] not in advisors.worker_names(cfg):
        raise SystemExit("config: worker must be one of %s (got %r)" % (", ".join(advisors.worker_names(cfg)), cfg["worker"]))
    return cfg


AGENT_HOURS = (2, 4, 6, 8, 12)


AUTO_ROUNDS = (0, 1, 2, 3, 5)


def auto_rounds(cfg):
    """After an approved plan is carried out: how many review → fix rounds run on their own (0 = off; setting `auto_rounds`)."""
    try:
        return max(0, min(10, int(cfg.get("auto_rounds", DEFAULTS["auto_rounds"]))))
    except (TypeError, ValueError):
        return DEFAULTS["auto_rounds"]


def auto_usd(cfg):
    """What one automatic completion (all its rounds together) may cost at most, in USD (setting `auto_review_usd`)."""
    try:
        return max(0.5, min(200.0, float(cfg.get("auto_review_usd") or DEFAULTS["auto_review_usd"])))
    except (TypeError, ValueError):
        return DEFAULTS["auto_review_usd"]


def agent_seconds(cfg):
    """How long one run of the design assistant (edit / carry out a plan) may take (setting `agent_hours`). Its cost is capped by
    `mech_edit_budget_usd`; a run stopped by the time keeps its work and "tiếp tục" carries on."""
    try:
        return int(max(1.0, min(24.0, float(cfg.get("agent_hours") or DEFAULTS["agent_hours"]))) * 3600)
    except (TypeError, ValueError):
        return DEFAULTS["agent_hours"] * 3600


def advisor_seconds(cfg):
    """How long one call of the CAD-mode advisor may take (setting `advisor_hours`, 1 to 4)."""
    try:
        return int(max(1.0, min(4.0, float(cfg.get("advisor_hours") or DEFAULTS["advisor_hours"]))) * 3600)
    except (TypeError, ValueError):
        return DEFAULTS["advisor_hours"] * 3600


def read_key(cfg):
    """The API key from $CADFABRIC_KEY or the key file. Empty string is allowed (a local gateway without auth)."""
    if os.environ.get("CADFABRIC_KEY"):
        return os.environ["CADFABRIC_KEY"].strip()
    p = cfg.get("key_file")
    if not p:
        return ""
    try:
        with open(os.path.expanduser(os.path.expandvars(p)), encoding="utf-8-sig") as f:
            return f.read().strip()
    except OSError as e:
        raise SystemExit("API key file not readable (%s): %s" % (p, e))


def data_dir(cfg):
    d = cfg.get("data_dir") or os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share") if sys.platform != "win32"
                                           else os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "cadfabric")
    os.makedirs(d, exist_ok=True)
    return d


# ---- settings written from the web UI (only these fields; every value is validated because some end up in a command line) ----
import re
_HOST = re.compile(r"^[A-Za-z0-9_.@:\-\[\]]{1,120}$")
_PATH = re.compile(r"^[A-Za-z0-9_ ./\\:~\-]{0,260}$")


def user_config_path():
    return os.environ.get("CADFABRIC_CONFIG") or os.path.join(config_dir(), "config.json")


def validate_settings(s):
    """-> (clean dict, error text). Raises nothing."""
    out = {}
    url = str(s.get("url", "")).strip()
    if not re.match(r"^https?://[^\s\"'<>]{1,300}$", url):
        return None, "URL must start with http:// or https://"
    out["url"] = url
    model = str(s.get("model", "")).strip()
    if len(model) > 120 or re.search(r"[\s\"'<>]", model):
        return None, "model name is not valid"
    out["model"] = model
    from . import advisors, viewers
    if "viewer" in s:
        vw, err = viewers.validate(s.get("viewer"))
        if err:
            return None, err
        out["viewer"] = vw
    if "lessons_auto" in s:
        out["lessons_auto"] = bool(s.get("lessons_auto"))
    if "workspace" in s:
        from . import workspace
        ws, err = workspace.check_folder(s.get("workspace"))
        if err:
            return None, err
        out["workspace"] = ws
    if "advisors" in s:
        lst, err = advisors.validate_list(s.get("advisors"))
        if err:
            return None, err
        out["advisors"] = lst
    planner = s.get("planner")
    known = list(advisors.BUILTIN) + [a["id"] for a in (out.get("advisors") if "advisors" in out else s.get("_current_advisors") or [])]
    if planner not in known:
        return None, "unknown planner"
    out["planner"] = planner
    worker = str(s.get("worker") or "qwen").strip()
    known_workers = ["qwen", "nothink", "think", "codex", "agy"] + [a["id"] for a in (out.get("advisors") if "advisors" in out else s.get("_current_advisors") or [])]
    if worker not in known_workers:
        return None, "unknown worker"
    out["worker"] = worker
    dm = str(s.get("design_mode") or DEFAULTS["design_mode"]).strip().lower()
    if dm not in ("scene", "mech", "arch", "style"):
        return None, "unknown design_mode"
    out["design_mode"] = dm
    eff_choices = ("", "auto", "low", "medium", "high", "xhigh", "max", "think", "nothink")
    for k in ("planner_model", "worker_model"):
        out[k] = str(s.get(k) or "").strip()
    pe = str(s.get("planner_effort") or "").strip().lower()
    if pe not in eff_choices or pe == "auto":
        return None, "invalid planner_effort"
    out["planner_effort"] = pe
    we = str(s.get("worker_effort") or "").strip().lower()
    if we not in eff_choices or we == "auto":
        return None, "invalid worker_effort"
    out["worker_effort"] = we
    fe = str(s.get("followup_effort") or "auto").strip().lower()
    if fe not in eff_choices:
        return None, "invalid followup_effort"
    out["followup_effort"] = fe or "auto"
    try:
        mb = float(s.get("mech_budget_usd") if s.get("mech_budget_usd") not in (None, "") else 10.0)
    except (TypeError, ValueError):
        return None, "invalid mech_budget_usd"
    out["mech_budget_usd"] = max(0.5, min(200.0, round(mb, 2)))
    out["mech_auto_run"] = bool(s.get("mech_auto_run", True))
    out["mech_agent_edit"] = s.get("mech_agent_edit", True) is not False
    try:
        eb = float(s.get("mech_edit_budget_usd") if s.get("mech_edit_budget_usd") not in (None, "") else 5.0)
    except (TypeError, ValueError):
        return None, "invalid mech_edit_budget_usd"
    if not eb == eb:
        return None, "invalid mech_edit_budget_usd"
    out["mech_edit_budget_usd"] = max(0.5, min(50.0, round(eb, 2)))
    out["mech_auto_eng"] = bool(s.get("mech_auto_eng", False))
    out["mech_route"] = "auto" if s.get("mech_route") == "auto" else "advisor"     # auto (simple designs planned by Qwen) is opt-in
    out["mech_web_search"] = bool(s.get("mech_web_search", False))
    out["mech_auto_library"] = s.get("mech_auto_library", True) is not False
    out["mech_library_web"] = s.get("mech_library_web", True) is not False
    out["ask_external"] = s.get("ask_external", True) is not False
    if isinstance(s.get("require_token"), bool):                          # unset = default: off on this computer, on when other computers can connect
        out["require_token"] = s["require_token"]
    try:
        ah = float(s.get("advisor_hours") if s.get("advisor_hours") not in (None, "") else DEFAULTS["advisor_hours"])
        out["advisor_hours"] = max(1, min(4, int(round(ah))))
    except (TypeError, ValueError, OverflowError):
        return None, "invalid advisor_hours"
    try:
        gh = float(s.get("agent_hours") if s.get("agent_hours") not in (None, "") else DEFAULTS["agent_hours"])
        out["agent_hours"] = max(1, min(24, int(round(gh))))
    except (TypeError, ValueError, OverflowError):
        return None, "invalid agent_hours"
    try:
        ar = s.get("auto_rounds")
        out["auto_rounds"] = max(0, min(10, int(DEFAULTS["auto_rounds"] if ar in (None, "") else ar)))
        au = s.get("auto_review_usd")
        out["auto_review_usd"] = max(0.5, min(200.0, float(DEFAULTS["auto_review_usd"] if au in (None, "") else au)))
    except (TypeError, ValueError, OverflowError):
        return None, "invalid auto_rounds / auto_review_usd"
    rel = s.get("relay") or {}
    host, workdir, codex = str(rel.get("host", "")).strip(), str(rel.get("workdir", "")).strip(), str(rel.get("codex", "") or "codex").strip()
    if host and (not _HOST.match(host) or host.startswith("-")):
        return None, "relay host is not valid (use name, user@name or an IP)"
    if not _PATH.match(workdir) or not _PATH.match(codex):
        return None, "relay folder / codex path contain characters that are not allowed"
    out["relay"] = {"host": host, "workdir": workdir, "codex": codex}
    return out, ""


def save_settings(clean, key=None, advisor_keys=None):
    """Merge `clean` into the user config file. `key` (if given) goes to <config dir>/key.txt, never into the JSON."""
    path = user_config_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cur = {}
    if os.path.isfile(path):
        with open(path, encoding="utf-8-sig") as f:
            cur = json.load(f)
    cur.update({k: v for k, v in clean.items() if k not in ("relay", "advisors")})              # viewer replaces the whole dict
    cur["relay"] = dict(cur.get("relay") or {}, **clean["relay"])
    if "advisors" in clean:
        cdir, old = os.path.dirname(path), {a["id"]: a for a in cur.get("advisors") or []}
        for a in clean["advisors"]:
            k = (advisor_keys or {}).get(a["id"])
            if k:
                a["key_file"] = _write_secret(os.path.join(cdir, "key-%s.txt" % a["id"]), k)
            elif a["type"] == "api":
                a["key_file"] = (old.get(a["id"]) or {}).get("key_file")           # no new key typed: keep the saved one
        for gone in set(old) - {a["id"] for a in clean["advisors"]}:                # a removed advisor leaves no key behind
            kf = old[gone].get("key_file")
            if kf and os.path.dirname(os.path.abspath(kf)) == os.path.abspath(cdir) and os.path.isfile(kf):
                os.unlink(kf)
        cur["advisors"] = clean["advisors"]
    if key:
        kp = os.path.join(os.path.dirname(path), "key.txt")
        fd = os.open(kp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(key.strip() + "\n")
        try:
            os.chmod(kp, 0o600)
        except OSError:
            pass
        cur["key_file"] = kp
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cur, f, indent=2); f.write("\n")
    os.replace(tmp, path)
    return path


def _write_secret(path, value):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(value.strip() + "\n")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path
