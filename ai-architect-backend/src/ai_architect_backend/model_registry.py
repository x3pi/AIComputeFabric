"""Central AI Model & Backend Registry for AI Architect.

Manages role-based model routing (planner, vision, chat_fast, render),
multiple user-managed OpenAI-compatible LLM endpoints (API keys isolated in
secrets.json with chmod 0600), lightweight Claude defaults, runtime discovery
of CLI tools / OpenAI-compatible endpoints / Blender & BIM engines, and live
connection diagnostics.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from . import advisors, config, llm

ALLOWED_PLANNERS = ("auto", "agy", "claude", "codex", "nlp_rules", "off")
ALLOWED_VISIONS = ("auto", "agy", "claude", "codex", "cv_only")
ALLOWED_CHAT_FAST = ("claude", "nlp_rules", "agy", "codex")
ALLOWED_RENDER_ENGINES = ("blender_cycles", "standalone_glb")
ALLOWED_EFFORTS = ("", "low", "medium", "high", "xhigh", "max", "think", "nothink")

_PROVIDER_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")

DEFAULT_MODEL_CONFIG: dict[str, Any] = {
    "version": 2,
    "activePreset": "balanced",
    "openaiProviders": [],
    "roles": {
        "planner": {"provider": "claude", "model": "sonnet", "effort": "medium"},
        "vision": {"provider": "claude", "model": "sonnet", "effort": "", "enabled": True},
        "chat_fast": {"provider": "claude", "model": "haiku", "effort": "low"},
        "render": {
            "engine": "blender_cycles",
            "previewSamples": 16,
            "autoCyclesOnBuild": True,
            "gauntletMaxRounds": 4,
            "sovereignModel": "auto",
            "sovereignCriticModel": "auto",
            "crossProviderFallback": True,
        },
    },
    "fallbackOrder": ["claude", "agy", "codex", "nlp_rules"],
}

PRESETS: dict[str, dict[str, Any]] = {
    "fast": {
        "id": "fast",
        "label": "Nhanh & Tiết kiệm",
        "description": "Claude nhẹ (haiku) cho Planner + OpenCV cục bộ + Standalone GLB tức thì (<2s).",
        "roles": {
            "planner": {"provider": "claude", "model": "haiku", "effort": "low"},
            "vision": {"provider": "cv_only", "model": "", "effort": "", "enabled": False},
            "chat_fast": {"provider": "nlp_rules", "model": "", "effort": "low"},
            "render": {
                "engine": "standalone_glb",
                "previewSamples": 8,
                "autoCyclesOnBuild": False,
                "gauntletMaxRounds": 1,
                "sovereignModel": "auto",
                "sovereignCriticModel": "auto",
                "crossProviderFallback": True,
            },
        },
        "fallbackOrder": ["claude", "nlp_rules"],
    },
    "balanced": {
        "id": "balanced",
        "label": "Cân bằng khuyên dùng",
        "description": "Claude Sonnet (medium) cho Planner/Vision + Claude Haiku cho Chat nhanh + Cycles 16 samples.",
        "roles": {
            "planner": {"provider": "claude", "model": "sonnet", "effort": "medium"},
            "vision": {"provider": "claude", "model": "sonnet", "effort": "", "enabled": True},
            "chat_fast": {"provider": "claude", "model": "haiku", "effort": "low"},
            "render": {
                "engine": "blender_cycles",
                "previewSamples": 16,
                "autoCyclesOnBuild": True,
                "gauntletMaxRounds": 4,
                "sovereignModel": "auto",
                "sovereignCriticModel": "auto",
                "crossProviderFallback": True,
            },
        },
        "fallbackOrder": ["claude", "agy", "codex", "nlp_rules"],
    },
    "quality": {
        "id": "quality",
        "label": "Chất lượng cao",
        "description": "Claude Sonnet suy luận sâu (high) + Vision Claude + Claude Haiku chat + Cycles 32 samples.",
        "roles": {
            "planner": {"provider": "claude", "model": "sonnet", "effort": "high"},
            "vision": {"provider": "claude", "model": "sonnet", "effort": "", "enabled": True},
            "chat_fast": {"provider": "claude", "model": "haiku", "effort": "medium"},
            "render": {
                "engine": "blender_cycles",
                "previewSamples": 32,
                "autoCyclesOnBuild": True,
                "gauntletMaxRounds": 8,
                "sovereignModel": "auto",
                "sovereignCriticModel": "auto",
                "crossProviderFallback": True,
            },
        },
        "fallbackOrder": ["claude", "agy", "codex", "nlp_rules"],
    },
}


def config_dir() -> str:
    env_cfg = os.environ.get("AI_ARCHITECT_MODELS_CONFIG", "").strip()
    if env_cfg:
        return os.path.dirname(os.path.abspath(env_cfg)) or os.getcwd()
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "ai-architect")
    xdg = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(xdg, "ai-architect")


def config_path() -> str:
    env_cfg = os.environ.get("AI_ARCHITECT_MODELS_CONFIG", "").strip()
    if env_cfg:
        return os.path.abspath(env_cfg)
    return os.path.join(config_dir(), "models.json")


def secrets_path() -> str:
    return os.path.join(os.path.dirname(config_path()), "secrets.json")


def _mask_key(key: str) -> str:
    s = str(key or "").strip()
    if not s:
        return ""
    if len(s) <= 8:
        return "*" * len(s)
    return f"{s[:4]}...{s[-4:]}"


def _read_secrets_map() -> dict[str, str]:
    sp = secrets_path()
    if not os.path.isfile(sp):
        return {}
    try:
        with open(sp, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {}
        raw_map = data.get("openaiKeys")
        if isinstance(raw_map, dict):
            return {str(k): str(v or "").strip() for k, v in raw_map.items() if str(k).strip() and str(v or "").strip()}
        return {}
    except (OSError, ValueError, TypeError):
        return {}


def _write_secrets_map(keys: dict[str, str]) -> None:
    sp = secrets_path()
    os.makedirs(os.path.dirname(sp), exist_ok=True)
    clean = {str(k): str(v or "").strip() for k, v in (keys or {}).items() if str(k).strip() and str(v or "").strip()}
    payload = {"openaiKeys": clean}
    tmp = sp + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.chmod(tmp, 0o600)
        os.replace(tmp, sp)
        os.chmod(sp, 0o600)
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def _sanitize_url(url: str) -> str:
    s = str(url or "").strip()
    if re.match(r"^https?://[^\s\"'<>]{1,400}$", s):
        return s
    return ""


def _slugify_provider_id(raw: str) -> str:
    s = re.sub(r"[^a-z0-9_-]+", "-", str(raw or "").strip().lower()).strip("-_")
    if not s:
        s = f"llm-{int(time.time()) % 100000}"
    s = s[:40]
    if not _PROVIDER_ID_RE.match(s):
        return f"llm-{abs(hash(raw)) % 100000}"
    return s


def _openai_chat_url(url: str) -> str:
    s = _sanitize_url(url).rstrip("/")
    if not s:
        return ""
    if s.endswith("/chat/completions"):
        return s
    if s.endswith("/v1") or re.search(r"/v\d+$", s):
        return f"{s}/chat/completions"
    u = urllib.parse.urlparse(s)
    if u.path in ("", "/"):
        return f"{s}/v1/chat/completions"
    return s


def _openai_models_url(url: str) -> str:
    s = _sanitize_url(url).rstrip("/")
    if not s:
        return ""
    if s.endswith("/chat/completions"):
        return s[: -len("/chat/completions")] + "/models"
    if s.endswith("/models"):
        return s
    if s.endswith("/v1") or re.search(r"/v\d+$", s):
        return f"{s}/models"
    u = urllib.parse.urlparse(s)
    if u.path in ("", "/"):
        return f"{s}/v1/models"
    return f"{s}/models"


def _sanitize_provider_entry(raw: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    url = _sanitize_url(raw.get("url") or "")
    if not url:
        return None
    name = str(raw.get("name") or raw.get("label") or "").strip()[:80]
    pid_src = str(raw.get("id") or "").strip() or name
    pid = _slugify_provider_id(pid_src)
    model = str(raw.get("model") or "").strip()[:120]
    return {
        "id": pid,
        "name": name or pid,
        "url": url,
        "model": model,
        "vision": bool(raw.get("vision", False)),
        "enabled": bool(raw.get("enabled", True)),
        "hasKey": False,
        "maskedKey": "",
    }


def _is_valid_role_provider(val: str, allowed_builtin: tuple[str, ...], provider_ids: set[str]) -> bool:
    if val in allowed_builtin:
        return True
    if val.startswith("openai:") and val[7:] in provider_ids:
        return True
    return False


def _migrate_legacy_provider(val: str, role: str) -> tuple[str, str | None]:
    """Migrate removed 'gateway'/'qwen' values from v1 configs to lightweight Claude."""
    s = str(val or "").strip()
    if s in ("gateway", "qwen"):
        return "claude", "haiku"
    return s, None


def _deep_merge_config(raw: dict[str, Any] | None) -> dict[str, Any]:
    cfg = copy.deepcopy(DEFAULT_MODEL_CONFIG)
    if not isinstance(raw, dict):
        return cfg
    if raw.get("activePreset") in PRESETS or raw.get("activePreset") == "custom":
        cfg["activePreset"] = str(raw["activePreset"])

    providers: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for item in raw.get("openaiProviders") or []:
        clean = _sanitize_provider_entry(item)
        if clean and clean["id"] not in seen_ids:
            seen_ids.add(clean["id"])
            providers.append(clean)
    cfg["openaiProviders"] = providers

    roles = raw.get("roles")
    if isinstance(roles, dict):
        pl = roles.get("planner")
        if isinstance(pl, dict):
            p, mig_m = _migrate_legacy_provider(pl.get("provider") or "auto", "planner")
            cfg["roles"]["planner"]["provider"] = p if _is_valid_role_provider(p, ALLOWED_PLANNERS, seen_ids) else "auto"
            cfg["roles"]["planner"]["model"] = str(mig_m if mig_m is not None else (pl.get("model") or "")).strip()[:120]
            e = str(pl.get("effort") or "").strip().lower()
            cfg["roles"]["planner"]["effort"] = e if e in ALLOWED_EFFORTS else "medium"
        vi = roles.get("vision")
        if isinstance(vi, dict):
            p, _ = _migrate_legacy_provider(vi.get("provider") or "auto", "vision")
            cfg["roles"]["vision"]["provider"] = p if _is_valid_role_provider(p, ALLOWED_VISIONS, seen_ids) else "auto"
            cfg["roles"]["vision"]["model"] = str(vi.get("model") or "").strip()[:120]
            e = str(vi.get("effort") or "").strip().lower()
            cfg["roles"]["vision"]["effort"] = e if e in ALLOWED_EFFORTS else ""
            if "enabled" in vi:
                cfg["roles"]["vision"]["enabled"] = bool(vi.get("enabled"))
            if cfg["roles"]["vision"]["provider"] == "cv_only":
                cfg["roles"]["vision"]["enabled"] = False
        cf = roles.get("chat_fast")
        if isinstance(cf, dict):
            p, mig_m = _migrate_legacy_provider(cf.get("provider") or "claude", "chat_fast")
            cfg["roles"]["chat_fast"]["provider"] = p if _is_valid_role_provider(p, ALLOWED_CHAT_FAST, seen_ids) else "claude"
            default_m = "haiku" if cfg["roles"]["chat_fast"]["provider"] == "claude" and "model" not in cf else ""
            raw_m = mig_m if mig_m is not None else cf.get("model", default_m)
            cfg["roles"]["chat_fast"]["model"] = str(raw_m or "").strip()[:120]
            e = str(cf.get("effort") or "").strip().lower()
            cfg["roles"]["chat_fast"]["effort"] = e if e in ALLOWED_EFFORTS else "low"
        rd = roles.get("render")
        if isinstance(rd, dict):
            eng = str(rd.get("engine") or "blender_cycles").strip()
            cfg["roles"]["render"]["engine"] = eng if eng in ALLOWED_RENDER_ENGINES else "blender_cycles"
            try:
                smp = int(rd.get("previewSamples") or 16)
            except (TypeError, ValueError):
                smp = 16
            cfg["roles"]["render"]["previewSamples"] = max(4, min(128, smp))
            try:
                gmr = int(rd.get("gauntletMaxRounds") if rd.get("gauntletMaxRounds") is not None else 4)
            except (TypeError, ValueError):
                gmr = 4
            cfg["roles"]["render"]["gauntletMaxRounds"] = max(1, min(25, gmr))
            for sm_key in ("sovereignModel", "sovereignCriticModel"):
                if sm_key in rd:
                    raw_sm = str(rd.get(sm_key) or "auto").strip()[:120]
                    cfg["roles"]["render"][sm_key] = raw_sm or "auto"
            if "autoCyclesOnBuild" in rd:
                cfg["roles"]["render"]["autoCyclesOnBuild"] = bool(rd.get("autoCyclesOnBuild"))
            if "crossProviderFallback" in rd:
                cfg["roles"]["render"]["crossProviderFallback"] = bool(rd.get("crossProviderFallback"))
            if cfg["roles"]["render"]["engine"] == "standalone_glb" and "autoCyclesOnBuild" not in rd:
                cfg["roles"]["render"]["autoCyclesOnBuild"] = False

    fb = raw.get("fallbackOrder")
    if isinstance(fb, list):
        clean_fb: list[str] = []
        for item in fb:
            s = str(item or "").strip()
            if s in ("gateway", "qwen"):
                s = "claude"
            if (s in ALLOWED_PLANNERS and s not in ("auto", "off")) or (s.startswith("openai:") and s[7:] in seen_ids):
                if s not in clean_fb:
                    clean_fb.append(s)
        if clean_fb:
            cfg["fallbackOrder"] = clean_fb
    return cfg


def load_model_config(include_secret: bool = False) -> dict[str, Any]:
    """Load persisted model registry config (never exposes raw secrets unless `include_secret=True`)."""
    raw: dict[str, Any] = {}
    cp = config_path()
    if os.path.isfile(cp):
        try:
            with open(cp, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                raw = data
        except (OSError, ValueError, TypeError):
            raw = {}

    cfg = _deep_merge_config(raw)
    sec_map = _read_secrets_map()
    for p in cfg["openaiProviders"]:
        key = sec_map.get(p["id"], "")
        p["hasKey"] = bool(key)
        p["maskedKey"] = _mask_key(key)
        if include_secret:
            p["_apiKey"] = key
    cfg["_configPath"] = cp
    return cfg


def _persist_config(cleaned: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(cleaned)
    out.pop("_configPath", None)
    for p in out.get("openaiProviders") or []:
        p.pop("_apiKey", None)
    cp = config_path()
    os.makedirs(os.path.dirname(cp), exist_ok=True)
    tmp = cp + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    os.replace(tmp, cp)
    return load_model_config(include_secret=False)


def save_model_config(patch: dict[str, Any]) -> dict[str, Any]:
    """Apply a preset or role/provider-order patch, persist to models.json, and return masked config."""
    current = load_model_config(include_secret=False)
    current.pop("_configPath", None)

    data = copy.deepcopy(patch) if isinstance(patch, dict) else {}
    preset_id = str(data.get("applyPreset") or "").strip()
    if preset_id and preset_id in PRESETS:
        p = PRESETS[preset_id]
        current["activePreset"] = preset_id
        current["roles"] = copy.deepcopy(p["roles"])
        current["fallbackOrder"] = list(p["fallbackOrder"])
    else:
        if "activePreset" in data:
            current["activePreset"] = str(data["activePreset"])
        elif any(k in data for k in ("roles", "fallbackOrder")):
            current["activePreset"] = "custom"

        if isinstance(data.get("roles"), dict):
            for rk in ("planner", "vision", "chat_fast", "render"):
                if isinstance(data["roles"].get(rk), dict):
                    current["roles"][rk].update(data["roles"][rk])
        if isinstance(data.get("fallbackOrder"), list):
            current["fallbackOrder"] = data["fallbackOrder"]

    if isinstance(data.get("openaiProviders"), list):
        current["openaiProviders"] = data["openaiProviders"]

    if "gauntletMaxRounds" in data:
        current.setdefault("roles", {}).setdefault("render", {})["gauntletMaxRounds"] = data["gauntletMaxRounds"]
    for sm_key in ("sovereignModel", "sovereignCriticModel"):
        if sm_key in data:
            current.setdefault("roles", {}).setdefault("render", {})[sm_key] = data[sm_key]
    if "crossProviderFallback" in data:
        current.setdefault("roles", {}).setdefault("render", {})["crossProviderFallback"] = bool(
            data["crossProviderFallback"]
        )

    cleaned = _deep_merge_config(current)
    return _persist_config(cleaned)


def get_cross_provider_fallback() -> bool:
    """Return admin-configured toggle for automatic cross-provider failover on quota errors."""
    cfg = load_model_config(include_secret=False)
    raw = ((cfg.get("roles") or {}).get("render") or {}).get("crossProviderFallback", True)
    return True if raw is None else bool(raw)


def get_gauntlet_max_rounds() -> int:
    """Return admin-configured maximum visual Gauntlet iteration rounds (clamped `1..25`, default `4`)."""
    cfg = load_model_config(include_secret=False)
    raw = ((cfg.get("roles") or {}).get("render") or {}).get("gauntletMaxRounds", 4)
    try:
        return max(1, min(25, int(raw)))
    except (TypeError, ValueError):
        return 4


_AGY_MODELS_CACHE: dict[str, Any] = {"ts": 0.0, "models": []}


def _discover_agy_models(ttl_s: float = 600.0) -> list[str]:
    """Query `agy models` dynamically with in-memory TTL cache."""
    now = time.monotonic()
    if _AGY_MODELS_CACHE["models"] and (now - float(_AGY_MODELS_CACHE["ts"])) < ttl_s:
        return list(_AGY_MODELS_CACHE["models"])
    agy_exe = advisors.find_exe("agy")
    if not agy_exe:
        return list(_AGY_MODELS_CACHE["models"])
    try:
        from .process_env import NOWIN

        proc = subprocess.run([agy_exe, "models"], capture_output=True, text=True, timeout=15, **NOWIN)
        txt = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", (proc.stdout or "") + "\n" + (proc.stderr or ""))
        found: list[str] = []
        for ln in txt.splitlines():
            m = re.match(r"^\s*([a-z0-9][a-z0-9\-_.]{3,})(?:\t+|\s{2,})", ln.strip(), flags=re.IGNORECASE)
            if m:
                mid = m.group(1).strip()
                if mid not in found:
                    found.append(mid)
        if found:
            _AGY_MODELS_CACHE["ts"] = now
            _AGY_MODELS_CACHE["models"] = found
        return list(found)
    except Exception:
        return list(_AGY_MODELS_CACHE["models"])


def get_sovereign_models() -> dict[str, str]:
    """Return admin-configured model IDs (or `'auto'`) for Sovereign Studio Orchestrator & Critic."""
    cfg = load_model_config(include_secret=False)
    rd = (cfg.get("roles") or {}).get("render") or {}
    return {
        "sovereignModel": str(rd.get("sovereignModel") or "auto").strip() or "auto",
        "sovereignCriticModel": str(rd.get("sovereignCriticModel") or "auto").strip() or "auto",
    }


def list_available_sovereign_models() -> list[str]:
    """List `'auto'`, live discovered AGY flagship models, and Claude/Codex options."""
    opts = ["auto"]
    for mid in _discover_agy_models():
        if mid not in opts:
            opts.append(mid)
    for fallback in ("claude:opus", "claude:sonnet"):
        if fallback not in opts:
            opts.append(fallback)
    return opts


def resolve_sovereign_model(requested: str | None = None, *, role: str = "orchestrator") -> tuple[str, str]:
    """Resolve `(provider, model_id)` for Sovereign Orchestrator or Critic without hardcoding one model.

    Supports explicit `'provider:model'` (`claude:opus`, `codex:gpt-5`, `agy:gemini-4-neon-high`),
    bare AGY IDs (`gemini-4-neon-high`, `gemini-4-carbon-high`, `gemini-4-hydrogen-high`), or `'auto'`
    which checks Admin settings first and then picks the strongest live available flagship model.
    """
    raw = str(requested or "").strip()
    if not raw or raw.lower() == "auto":
        adm = get_sovereign_models()
        cfg_val = adm["sovereignCriticModel"] if role == "critic" else adm["sovereignModel"]
        raw = str(cfg_val or "auto").strip()

    if raw and raw.lower() != "auto":
        if ":" in raw:
            prov, mid = raw.split(":", 1)
            return prov.strip().lower() or "agy", mid.strip()
        if raw.lower() in ("opus", "sonnet", "haiku"):
            return "claude", raw.lower()
        return "agy", raw

    avail = _discover_agy_models()
    if role in ("critic", "zone_fast"):
        prefs = [
            "gemini-4-hydrogen-medium",
            "gemini-4-neon-medium",
            "gemini-4-carbon-medium",
            "gemini-4-hydrogen-high",
            "gemini-4-neon-high",
            "gemini-4-carbon-high",
        ]
        for cand in prefs:
            if cand in avail:
                return "agy", cand
        if avail:
            return "agy", avail[0]
        if advisors.find_exe("claude"):
            return "claude", "sonnet"
        return "agy", "gemini-4-hydrogen-medium"

    prefs = [
        "gemini-4-neon-high",
        "gemini-4-neon-xhigh",
        "gemini-pro-orchestrator-neon",
        "gemini-4-carbon-high",
        "gemini-pro-orchestrator",
        "gemini-4-hydrogen-high",
        "gemini-4-neon-medium",
        "gemini-4-carbon-medium",
        "gemini-pro-orchestrator-argon",
    ]
    for cand in prefs:
        if cand in avail:
            return "agy", cand
    if avail:
        return "agy", avail[0]
    if advisors.find_exe("claude"):
        return "claude", "opus"
    if advisors.find_exe("codex"):
        return "codex", "default"
    return "agy", "gemini-4-neon-high"


def upsert_openai_provider(item: dict[str, Any]) -> dict[str, Any]:
    """Add or update an OpenAI-compatible LLM provider and isolate its API key in secrets.json."""
    if not isinstance(item, dict):
        raise ValueError("Payload LLM không hợp lệ.")
    url = _sanitize_url(item.get("url") or "")
    if not url:
        raise ValueError("Endpoint URL phải bắt đầu bằng http:// hoặc https://")
    name = str(item.get("name") or item.get("label") or "").strip()[:80]
    if not name and not str(item.get("id") or "").strip():
        raise ValueError("Vui lòng nhập tên LLM (vd: DeepSeek V3, OpenAI GPT-4o Mini).")

    current = load_model_config(include_secret=False)
    current.pop("_configPath", None)
    providers = list(current.get("openaiProviders") or [])

    explicit_id = str(item.get("id") or "").strip()
    pid = _slugify_provider_id(explicit_id or name)
    idx = next((i for i, p in enumerate(providers) if p["id"] == pid), -1)

    # Avoid unintended collision when adding a brand new entry without explicit id
    if idx != -1 and not explicit_id:
        base_pid = pid[:34]
        n = 2
        while any(p["id"] == f"{base_pid}-{n}" for p in providers):
            n += 1
        pid = f"{base_pid}-{n}"
        idx = -1

    entry = {
        "id": pid,
        "name": name or pid,
        "url": url,
        "model": str(item.get("model") or "").strip()[:120],
        "vision": bool(item.get("vision", False)),
        "enabled": bool(item.get("enabled", True)),
        "hasKey": False,
        "maskedKey": "",
    }
    if idx >= 0:
        providers[idx] = entry
    else:
        providers.append(entry)
    current["openaiProviders"] = providers

    sec_map = _read_secrets_map()
    existing_key = sec_map.get(pid, "")
    if item.get("clearKey"):
        sec_map.pop(pid, None)
        _write_secrets_map(sec_map)
    elif isinstance(item.get("apiKey"), str):
        raw_key = item["apiKey"].strip()
        if raw_key and raw_key != _mask_key(existing_key):
            sec_map[pid] = raw_key
            _write_secrets_map(sec_map)

    cleaned = _deep_merge_config(current)
    return _persist_config(cleaned)


def delete_openai_provider(provider_id: str) -> dict[str, Any]:
    """Delete an OpenAI-compatible LLM provider, wipe its key from secrets.json, and reset dangling roles."""
    pid = str(provider_id or "").strip()
    if pid.startswith("openai:"):
        pid = pid[7:]
    if not pid:
        raise ValueError("Thiếu ID provider cần xóa.")

    current = load_model_config(include_secret=False)
    current.pop("_configPath", None)
    before = len(current.get("openaiProviders") or [])
    current["openaiProviders"] = [p for p in (current.get("openaiProviders") or []) if p["id"] != pid]
    if len(current["openaiProviders"]) == before:
        raise ValueError(f"Không tìm thấy LLM '{pid}'.")

    spec = f"openai:{pid}"
    roles = current.get("roles") or {}
    if (roles.get("planner") or {}).get("provider") == spec:
        roles["planner"]["provider"] = "auto"
        roles["planner"]["model"] = ""
    if (roles.get("vision") or {}).get("provider") == spec:
        roles["vision"]["provider"] = "auto"
        roles["vision"]["model"] = ""
    if (roles.get("chat_fast") or {}).get("provider") == spec:
        roles["chat_fast"]["provider"] = "claude"
        roles["chat_fast"]["model"] = "haiku"
    current["fallbackOrder"] = [x for x in (current.get("fallbackOrder") or []) if x != spec]

    sec_map = _read_secrets_map()
    if pid in sec_map:
        sec_map.pop(pid, None)
        _write_secrets_map(sec_map)

    cleaned = _deep_merge_config(current)
    return _persist_config(cleaned)


def _probe_openai_models(url: str, api_key: str = "", timeout: float = 1.6) -> dict[str, Any]:
    models_url = _openai_models_url(url)
    if not models_url:
        return {"ok": False, "url": url, "models": [], "error": "URL OpenAI-compatible không hợp lệ"}
    try:
        llm.tcp_probe(models_url, timeout=min(1.2, timeout))
        req = urllib.request.Request(models_url, headers={"Accept": "application/json"})
        if api_key:
            req.add_header("Authorization", f"Bearer {api_key}")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = json.loads(r.read().decode("utf-8", errors="replace"))
        items = body.get("data") if isinstance(body, dict) else (body if isinstance(body, list) else [])
        ids: list[str] = []
        for it in items or []:
            mid = str(it.get("id") if isinstance(it, dict) else it or "").strip()
            if mid and mid not in ids:
                ids.append(mid)
        return {"ok": True, "url": models_url, "models": ids, "error": ""}
    except Exception as exc:
        return {"ok": False, "url": models_url, "models": [], "error": str(exc)[:180]}


def _probe_blender() -> dict[str, Any]:
    exe = shutil.which("blender")
    if not exe:
        return {"installed": False, "exe": "", "version": ""}
    ver = ""
    try:
        out = subprocess.check_output([exe, "--version"], text=True, timeout=2.0, stderr=subprocess.STDOUT)
        first = (out or "").strip().splitlines()[0] if out else ""
        ver = first[:80]
    except Exception:
        ver = "installed"
    return {"installed": True, "exe": exe, "version": ver}


def _probe_python_engines() -> dict[str, bool]:
    mods = ("ifcopenshell", "shapely", "ezdxf", "ortools", "build123d", "PIL")
    return {m: (importlib.util.find_spec(m) is not None) for m in mods}


def _ensure_cli_advisors(cfg: dict[str, Any]) -> dict[str, Any]:
    out = dict(cfg or {})
    advs = list(out.get("advisors") or [])
    seen = {str(a.get("id") or "") for a in advs if isinstance(a, dict)}
    if "claude" not in seen:
        advs.append({"id": "claude", "type": "cli", "preset": "claude", "external": True})
    out["advisors"] = advs
    return out


def discover_runtime_catalog() -> dict[str, Any]:
    """Inspect installed CLIs, user OpenAI-compatible endpoints, Blender & BIM libraries."""
    base_cfg = _ensure_cli_advisors(config.load())
    mc = load_model_config(include_secret=True)

    claude_disc = advisors.discover_claude_models()
    codex_disc = advisors.discover_codex_models(base_cfg, probe_rpc=False)
    agy_disc = advisors.discover_agy_models(base_cfg, probe_cli=False)
    disc_map = {"agy": agy_disc, "claude": claude_disc, "codex": codex_disc}

    cli_tools: dict[str, Any] = {}
    for pid in ("agy", "claude", "codex"):
        preset = advisors.CLI_PRESETS.get(pid, {})
        exe = advisors.find_exe(preset.get("exe", pid), base_cfg) or ""
        auth_ok = advisors.cli_auth_status(pid) if exe else False
        disc = disc_map.get(pid) or {"models": [], "efforts": [], "catalog": []}
        cli_tools[pid] = {
            "id": pid,
            "label": preset.get("label", pid.upper()),
            "installed": bool(exe),
            "exe": exe,
            "authOk": bool(auth_ok),
            "vision": pid in ("agy", "claude", "codex"),
            "models": list(disc.get("models") or []),
            "efforts": list(disc.get("efforts") or []),
        }

    openai_catalog: dict[str, Any] = {}
    for p in mc.get("openaiProviders") or []:
        probe = (
            _probe_openai_models(p["url"], api_key=p.get("_apiKey", ""), timeout=1.5)
            if p.get("enabled", True)
            else {"ok": False, "url": p["url"], "models": [], "error": "Đang tắt"}
        )
        models = list(probe.get("models") or [])
        if p.get("model") and p["model"] not in models:
            models.insert(0, p["model"])
        openai_catalog[p["id"]] = {
            "id": p["id"],
            "name": p["name"],
            "url": p["url"],
            "model": p.get("model", ""),
            "vision": bool(p.get("vision", False)),
            "enabled": bool(p.get("enabled", True)),
            "hasKey": bool(p.get("hasKey", False)),
            "reachable": bool(probe.get("ok")),
            "models": models,
            "error": probe.get("error", ""),
        }

    blender_info = _probe_blender()
    py_engines = _probe_python_engines()

    return {
        "cliTools": cli_tools,
        "openaiProviders": openai_catalog,
        "engines": {
            "blender": blender_info,
            "python": py_engines,
        },
        "presets": list(PRESETS.values()),
        "allowed": {
            "planner": list(ALLOWED_PLANNERS),
            "vision": list(ALLOWED_VISIONS),
            "chat_fast": list(ALLOWED_CHAT_FAST),
            "render": list(ALLOWED_RENDER_ENGINES),
            "efforts": list(ALLOWED_EFFORTS),
        },
    }


def _get_openai_provider(mc: dict[str, Any], provider_id: str) -> dict[str, Any] | None:
    pid = provider_id[7:] if provider_id.startswith("openai:") else provider_id
    for p in mc.get("openaiProviders") or []:
        if p.get("id") == pid:
            return p
    return None


def chat_openai_provider(
    provider_id: str,
    system: str,
    user: str,
    *,
    model: str = "",
    images: list[dict[str, str]] | None = None,
    vision: bool = False,
    timeout: float = 35.0,
    max_tokens: int = 1200,
    temperature: float = 0.2,
) -> tuple[str, dict[str, Any]]:
    """Send a chat completion to any configured OpenAI-compatible LLM provider."""
    base_cfg, mc = build_runtime_cfg_with_models()
    prov = _get_openai_provider(mc, provider_id)
    if not prov:
        raise ValueError(f"Không tìm thấy LLM chuẩn OpenAI '{provider_id}'.")
    if not prov.get("enabled", True):
        raise RuntimeError(f"LLM '{prov['name']}' đang bị tắt.")

    chat_url = _openai_chat_url(prov["url"])
    use_model = str(model or prov.get("model") or "").strip()
    run_cfg = dict(base_cfg)
    run_cfg["url"] = chat_url
    run_cfg["model"] = use_model

    client = llm.LLM(run_cfg, timeout=timeout)
    client.url = chat_url
    client.model = use_model
    client.key = prov.get("_apiKey") or ""

    content: Any = user
    if vision and prov.get("vision") and images:
        content = [
            {"type": "image_url", "image_url": {"url": f"data:{im['mime']};base64,{im['data']}"}}
            for im in images
        ] + [{"type": "text", "text": user}]

    msg = client.chat(
        [{"role": "system", "content": system}, {"role": "user", "content": content}],
        think=False,
        max_tokens=max_tokens,
        temperature=temperature,
        model=use_model or None,
    )
    usage = msg.get("_usage") or {}
    return msg.get("content") or "", {
        "input": usage.get("prompt_tokens", 0),
        "output": usage.get("completion_tokens", 0),
        "cache_read": 0,
        "cache_write": 0,
        "usd": 0,
        "estimated": False,
    }


def _resolve_auto_provider(base_cfg: dict[str, Any], mc: dict[str, Any]) -> str:
    fb = mc.get("fallbackOrder") or DEFAULT_MODEL_CONFIG["fallbackOrder"]
    for cand in fb:
        if cand in ("agy", "claude", "codex") and advisors.find_exe(cand, base_cfg):
            return cand
        if cand.startswith("openai:"):
            prov = _get_openai_provider(mc, cand)
            if prov and prov.get("enabled", True):
                try:
                    llm.tcp_probe(_openai_chat_url(prov["url"]), timeout=1.0)
                    return cand
                except Exception:
                    continue
        if cand == "nlp_rules":
            return "nlp_rules"
    for prov in mc.get("openaiProviders") or []:
        if prov.get("enabled", True):
            try:
                llm.tcp_probe(_openai_chat_url(prov["url"]), timeout=1.0)
                return f"openai:{prov['id']}"
            except Exception:
                continue
    return "nlp_rules"


def build_runtime_cfg_with_models() -> tuple[dict[str, Any], dict[str, Any]]:
    """Build cadfabric `cfg` merged with AI Architect's `models.json` + `secrets.json`."""
    base_cfg = _ensure_cli_advisors(config.load())
    mc = load_model_config(include_secret=True)
    return base_cfg, mc


def test_model_connection(provider: str, model: str = "", effort: str = "") -> dict[str, Any]:
    """Run a lightweight connectivity & response test against a CLI, OpenAI-compatible LLM, or offline engine."""
    t0 = time.time()
    prov = str(provider or "").strip() or "auto"
    m_name = str(model or "").strip()
    eff = str(effort or "").strip()

    if prov in ("nlp_rules", "cv_only", "off"):
        ms = round((time.time() - t0) * 1000, 1)
        desc = {
            "nlp_rules": "Engine NLP nội bộ sẵn sàng (0 ms, offline).",
            "cv_only": "OpenCV phân tích ảnh tham chiếu sẵn sàng (offline).",
            "off": "Chế độ tắt AI Planner — sử dụng tham số BIM mặc định.",
        }[prov]
        return {"ok": True, "provider": prov, "model": m_name, "latencyMs": ms, "replyPreview": desc, "error": ""}

    base_cfg, mc = build_runtime_cfg_with_models()

    if prov == "auto":
        resolved = _resolve_auto_provider(base_cfg, mc)
        if resolved == "nlp_rules":
            ms = round((time.time() - t0) * 1000, 1)
            return {
                "ok": True,
                "provider": "auto -> nlp_rules",
                "model": "",
                "latencyMs": ms,
                "replyPreview": "Tự động chọn NLP nội bộ vì chưa phát hiện CLI/LLM OpenAI khả dụng.",
                "error": "",
            }
        res = test_model_connection(resolved, model=m_name, effort=eff)
        res["provider"] = f"auto -> {res.get('provider', resolved)}"
        return res

    if prov.startswith("openai:"):
        p_entry = _get_openai_provider(mc, prov)
        if not p_entry:
            return {
                "ok": False,
                "provider": prov,
                "model": m_name,
                "latencyMs": round((time.time() - t0) * 1000, 1),
                "replyPreview": "",
                "error": f"Không tìm thấy LLM chuẩn OpenAI '{prov}'.",
            }
        use_model = m_name or p_entry.get("model") or ""
        try:
            reply, _ = chat_openai_provider(
                prov,
                "You are a concise health-check responder.",
                "Reply with only OK.",
                model=use_model,
                timeout=10.0,
                max_tokens=16,
                temperature=0.0,
            )
            ms = round((time.time() - t0) * 1000, 1)
            return {
                "ok": True,
                "provider": f"{p_entry['name']} ({prov})",
                "model": use_model or "(server default)",
                "latencyMs": ms,
                "replyPreview": str(reply or "").strip()[:120] or "OK",
                "error": "",
            }
        except Exception as exc:
            return {
                "ok": False,
                "provider": f"{p_entry['name']} ({prov})",
                "model": use_model,
                "latencyMs": round((time.time() - t0) * 1000, 1),
                "replyPreview": "",
                "error": str(exc)[:220],
            }

    if prov in ("agy", "claude", "codex"):
        exe = advisors.find_exe(prov, base_cfg)
        if not exe:
            return {
                "ok": False,
                "provider": prov,
                "model": m_name,
                "latencyMs": round((time.time() - t0) * 1000, 1),
                "replyPreview": "",
                "error": f"Không tìm thấy lệnh '{prov}' trong PATH.",
            }
        spec = prov
        if m_name:
            spec += f":{m_name}"
        if eff:
            spec += f"@{eff}"
        llm_client = llm.LLM(base_cfg, timeout=20)
        try:
            reply, _ = advisors.chat_model(
                base_cfg,
                spec,
                llm_client,
                "Return only OK.",
                "Reply OK.",
                timeout=20,
                max_tokens=32,
                temperature=0.0,
            )
            ms = round((time.time() - t0) * 1000, 1)
            return {
                "ok": True,
                "provider": prov,
                "model": m_name or "(CLI default)",
                "latencyMs": ms,
                "replyPreview": str(reply or "").strip()[:120] or "OK",
                "error": "",
            }
        except Exception as exc:
            return {
                "ok": False,
                "provider": prov,
                "model": m_name,
                "latencyMs": round((time.time() - t0) * 1000, 1),
                "replyPreview": "",
                "error": str(exc)[:220],
            }

    return {
        "ok": False,
        "provider": prov,
        "model": m_name,
        "latencyMs": round((time.time() - t0) * 1000, 1),
        "replyPreview": "",
        "error": f"Provider không được hỗ trợ: {prov}",
    }


def get_admin_overview() -> dict[str, Any]:
    """Return complete masked config + live runtime catalog + worker metadata for the Admin Dashboard."""
    mc = load_model_config(include_secret=False)
    cat = discover_runtime_catalog()
    return {
        "ok": True,
        "config": mc,
        "catalog": cat,
        "sovereign_models": list_available_sovereign_models(),
        "runtime": {
            "python": sys.version.split()[0],
            "pid": os.getpid(),
            "platform": sys.platform,
        },
    }
