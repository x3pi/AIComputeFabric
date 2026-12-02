"""Workspace file/folder helpers, version pinning, and window spawning extracted from `web.py`."""
import json
import os
import re
import sys
import threading
import time
import unicodedata

from . import viewers

_SKIP_BROWSE_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build"}
_DESIGN_STOP_WORDS = {
    "new", "mech", "scene", "3d", "autoeng", "fork", "chot", "hay", "giup", "toi", "minh",
    "vui", "long", "thiet", "ke", "dung", "ve", "tao", "lam", "mot", "chiec", "cai", "bo",
    "mo", "hinh", "file", "tep", "canh", "chi", "tiet", "moi", "cho", "cua", "va", "voi",
}


def _dir_has_skill(folder):
    """Fast bounded check (depth 0..2, <= 40 subdirs) for whether `folder` directly contains or wraps a SKILL.md."""
    seen = 0

    def scan(d, depth):
        nonlocal seen
        try:
            with os.scandir(d) as it:
                entries = list(it)
        except OSError:
            return False
        subs = []
        for ent in entries:
            name = ent.name
            if name.startswith("."):
                continue
            try:
                if ent.is_file(follow_symlinks=False):
                    if name.lower() == "skill.md":
                        return True
                elif depth < 2 and name not in _SKIP_BROWSE_DIRS and ent.is_dir(follow_symlinks=False):
                    subs.append(ent.path)
            except OSError:
                continue
        for sub in sorted(subs)[:40]:
            if seen >= 40:
                break
            seen += 1
            if scan(sub, depth + 1):
                return True
        return False

    return scan(folder, 0)


def _browse_shortcuts(workspace):
    """Deduplicated quick-jump folders shown when browsing for a Skill folder or .zip pack."""
    cands = [
        ("Dự án", workspace or ""),
        ("Tải xuống", os.path.expanduser("~/Downloads")),
        ("Tài liệu", os.path.expanduser("~/Documents")),
        ("Desktop", os.path.expanduser("~/Desktop")),
        ("Thư mục chính", os.path.expanduser("~")),
        (".agents/skills", os.path.expanduser("~/.agents/skills")),
        (".claude/skills", os.path.expanduser("~/.claude/skills")),
        (".codex/skills", os.path.expanduser("~/.codex/skills")),
    ]
    out, seen = [], set()
    for lbl, p in cands:
        if not p:
            continue
        ap = os.path.abspath(p)
        rp = os.path.realpath(ap)
        if rp in seen or not os.path.isdir(ap):
            continue
        seen.add(rp)
        out.append({"label": lbl, "path": ap})
    return out


def _slugify_design(text, default="thiet-ke"):
    """ASCII slug from a design prompt or title for per-design subfolders under `designs/`."""
    s = re.sub(r"^/(?:new|mech|scene|3d|autoeng|fork|chot)\b\s*", "", str(text or "").strip(), flags=re.I)
    asc = unicodedata.normalize("NFKD", s.replace("đ", "d").replace("Đ", "D")).encode("ascii", "ignore").decode()
    toks = re.findall(r"[a-z0-9]+", asc.lower())
    filtered = [t for t in toks if t not in _DESIGN_STOP_WORDS]
    pick = filtered or toks
    slug = "-".join(pick)[:36].strip("-")
    return slug or default


def _strip_ver_suffix(slug):
    """Strip `-vN` version suffix so forked names become `base-v2`, `base-v3`, etc."""
    s = re.sub(r"-v\d+$", "", str(slug or "").strip(), flags=re.I).strip("-")
    return s or (str(slug or "").strip() or "design")


def _is_pinned_dir(folder):
    """True when `folder/pinned.json` marks this design/scene folder as locked/pinned."""
    if not folder or not os.path.isdir(folder):
        return False
    p = os.path.join(folder, "pinned.json")
    if not os.path.isfile(p):
        return False
    try:
        with open(p, encoding="utf-8") as f:
            return bool((json.load(f) or {}).get("pinned"))
    except (OSError, ValueError, TypeError):
        return False


def _write_pin_dir(folder, pinned=True, **meta):
    """Atomically write `folder/pinned.json`."""
    os.makedirs(folder, exist_ok=True)
    p = os.path.join(folder, "pinned.json")
    tmp = "%s.%d.tmp" % (p, threading.get_ident())
    payload = {"pinned": bool(pinned), "updated": time.strftime("%Y-%m-%d %H:%M:%S")}
    payload.update({k: v for k, v in meta.items() if v is not None})
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)


def _file_pins(ws):
    """Read `<ws>/.cadfabric-pins.json` mapping standalone rel paths -> pin metadata."""
    if not ws or not os.path.isdir(ws):
        return {}
    p = os.path.join(ws, ".cadfabric-pins.json")
    if not os.path.isfile(p):
        return {}
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _set_file_pin(ws, rel, pinned=True):
    """Persist pinned state for a standalone workspace file inside `<ws>/.cadfabric-pins.json`."""
    pins = _file_pins(ws)
    norm_rel = str(rel or "").replace("\\", "/").strip("/")
    if pinned:
        pins[norm_rel] = {"pinned": True, "updated": time.strftime("%Y-%m-%d %H:%M:%S")}
    else:
        pins.pop(norm_rel, None)
    p = os.path.join(ws, ".cadfabric-pins.json")
    tmp = "%s.%d.tmp" % (p, threading.get_ident())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(pins, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)


def spawn_window(project, session=None):
    """Start another CadFabric window for `project` (optionally with a saved conversation open). -> {ok, detail}."""
    exe = sys.executable
    if os.name == "nt":
        w = os.path.join(os.path.dirname(exe), "pythonw.exe")
        exe = w if os.path.isfile(w) else exe
    argv = [exe, "-m", "cadfabric", "app", "--project", project] + (["--session", session] if session else [])
    try:
        viewers._spawn(argv)
    except OSError as e:
        return {"ok": False, "detail": "could not open a new window: %s" % str(e)[:100]}
    return {"ok": True, "detail": "opened a new window"}

