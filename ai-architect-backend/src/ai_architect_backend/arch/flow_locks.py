"""Element locks: a person locks an element so no automatic patch may change it. Split out of dashboard.py."""
import os
import re

from .flow_io import _now, _read_json, _write_json

# ================================================================ element locks
LOCKS_REL = os.path.join("inputs", "locks.json")
_LOCK_KEYS = ("target_id", "id", "element_id", "part_id", "host_wall_id", "fixture_id", "space_id", "storey_id", "subsystem_id")
_ID = re.compile(r"^[A-Za-z0-9_.:\-]{1,120}$")


def load_locks(project_dir: str) -> dict:
    d = _read_json(os.path.join(project_dir or "", LOCKS_REL), {}) if project_dir else {}
    return d if isinstance(d, dict) else {}


def set_lock(project_dir: str, element_id: str, by: str, note: str = "", unlock: bool = False) -> dict:
    if not _ID.match(str(element_id or "")):
        raise ValueError("mã phần tử không hợp lệ")
    if not str(by or "").strip():
        raise ValueError("cần tên người khóa/mở khóa")
    doc = load_locks(project_dir)
    L = doc.setdefault("locks", {})
    hist = doc.setdefault("history", [])
    if unlock:
        old = L.pop(element_id, None)
        hist.append({"ts": _now(), "id": element_id, "action": "unlock", "by": by.strip(), "old": old})
    else:
        L[element_id] = {"by": by.strip(), "ts": _now(), "note": str(note or "")[:300]}
        hist.append({"ts": _now(), "id": element_id, "action": "lock", "by": by.strip(), "note": str(note or "")[:300]})
    doc["history"] = hist[-500:]
    _write_json(os.path.join(project_dir, LOCKS_REL), doc)
    return {"locked": element_id in L, "id": element_id}


def op_targets(op: dict) -> set:
    out = set()
    for k in _LOCK_KEYS:
        v = (op or {}).get(k)
        if isinstance(v, str) and v:
            out.add(v)
    for k in ("ids", "target_ids", "element_ids"):
        for v in (op or {}).get(k) or []:
            if isinstance(v, str):
                out.add(v)
    op_name = str((op or {}).get("op") or "").lower()
    if op_name in ("set_roof_type", "set_roof_material") or "roof_type" in (op or {}):
        out.add("roof")
    if op_name == "set_part_material":
        pid = (op or {}).get("partId") or (op or {}).get("part_id")
        if isinstance(pid, str) and pid:
            out.add(pid)
    if "facade" in op_name:
        out.add("facade")
    if "wall" in op_name:
        out.add("walls")
    if op_name in ("set_storey_height", "storey_height"):
        out.add(str((op or {}).get("storey_id") or "F1"))
    if "window" in op_name:
        out.add("windows")
    if "door" in op_name:
        out.add("mainDoor")
    return out


def locked_ops(project_dir: str, patch: dict) -> list:
    """-> [{index, op, ids}] for operations that touch a locked element (by id/GUID; a locked storey/space covers
    operations naming that storey/space)."""
    L = (load_locks(project_dir).get("locks") or {})
    if not L:
        return []
    out = []
    for i, op in enumerate((patch or {}).get("operations") or []):
        hit = sorted(op_targets(op) & set(L))
        if hit:
            out.append({"index": i, "op": op.get("op"), "ids": hit, "locked_by": [L[h].get("by") for h in hit]})
    return out


def drop_locked_ops(project_dir: str, ops: list) -> list:
    """Machine auto-fix operations minus those touching a locked element."""
    bad = {b["index"] for b in locked_ops(project_dir, {"operations": ops})}
    return [op for i, op in enumerate(ops or []) if i not in bad]
