"""Which pipeline profiles exist, which one a project uses, and how a person switches it.

A project names its pipeline in `<project>/pipeline.json` ({"active": "mech"}). Without that file the folder is recognised by what it holds
(`revisions/` -> architecture; `spec.md`/`plan.py`/`part.py` -> mechanical); a folder that looks like both or neither keeps the original
default, architecture. Switching changes only which flow is shown and run: each profile keeps its own step file, state and run history, so
nothing of the other one is touched and switching back finds everything as it was.
"""
import json
import os

from . import ai_architect_profile, arch_profile, mech_profile
from .base import Profile

BINDING = "pipeline.json"
DEFAULT = "arch"
_CACHE: dict = {}


def all_profiles() -> dict:
    if not _CACHE:
        for mk in (arch_profile.make, mech_profile.make, ai_architect_profile.make):
            p = mk()
            _CACHE[p.id] = p
    return _CACHE


def get(pid: str) -> Profile:
    p = all_profiles().get(pid)
    if p is None:
        raise ValueError(f"không có đường ống {pid!r} (có: {', '.join(all_profiles())})")
    return p


def default() -> Profile:
    return get(DEFAULT)


def bound(project_dir: str) -> str:
    """The id the project chose, '' when it has not chosen (or the file is unreadable / names an unknown pipeline)."""
    try:
        with open(os.path.join(project_dir, BINDING), encoding="utf-8") as f:
            pid = (json.load(f) or {}).get("active")
    except (OSError, ValueError, AttributeError):
        return ""
    return pid if pid in all_profiles() else ""


def detected(project_dir: str) -> list:
    return [p.id for p in all_profiles().values() if p.detect(project_dir)] if project_dir and os.path.isdir(project_dir) else []


def for_project(project_dir: str) -> Profile:
    if not project_dir:
        return default()
    pid = bound(project_dir)
    if pid:
        return get(pid)
    found = detected(project_dir)
    return get(found[0]) if len(found) == 1 else default()


def select(project_dir: str, pid: str) -> str:
    """Make `pid` the project's pipeline. Returns the file written. Nothing else in the project changes."""
    get(pid)
    if not project_dir or not os.path.isdir(project_dir):
        raise ValueError("chưa mở thư mục dự án")
    path = os.path.join(project_dir, BINDING)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"schema": "cadfabric.pipeline.v1", "active": pid}, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return path


def describe(project_dir: str) -> dict:
    act = for_project(project_dir)
    det = detected(project_dir)
    return {"active": act.id, "chosen": bound(project_dir) or None, "detected": det,
            "profiles": [dict(p.brief(), detected=p.id in det) for p in all_profiles().values()]}
