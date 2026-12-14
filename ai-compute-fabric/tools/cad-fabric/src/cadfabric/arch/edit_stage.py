"""The 'edit' stage of the pipeline: placed immediately after BIM build (`build`) so people refine the 3D model
& interior by hand (drag/drop, search the collection, replace, delete) before automated compliance/clash/sun/structure
checks and ArchViz rendering. Saving from the editor creates a new revision; the stage itself only records what the
hands changed (`edit/edit_summary.json`) so later steps can cite it."""
from __future__ import annotations

import json
import os
import re
import time

REL = os.path.join("edit", "edit_summary.json")


def _prev_rev(pd: str, rev: str):
    m = re.fullmatch(r"rev(\d+)", str(rev or ""))
    if not m:
        return None
    for n in range(int(m.group(1)) - 1, 0, -1):
        if os.path.isfile(os.path.join(pd, "revisions", "rev%d" % n, "design_spec.json")):
            return "rev%d" % n
    return None


def model_ready(pd: str, rev: str) -> bool:
    """The drag-and-drop editor works ON a 3D model: true when this revision has its built model (building.glb)."""
    return os.path.isfile(os.path.join(pd, "revisions", str(rev), "build", "building.glb"))


def summarize(pd: str, rev: str, by: str = "", title: str = "") -> dict:
    """What changed by hand from the previous revision to `rev` (empty counts for the first one) + the basket still waiting. Writes the file."""
    from . import change_set
    prev = _prev_rev(pd, rev)
    doc = {"schema": "cadfabric.edit_summary.v1", "rev": rev, "base_rev": prev, "by": by, "title": title,
           "at": time.strftime("%Y-%m-%d %H:%M:%S"), "counts": {"added": 0, "removed": 0, "changed": 0}, "lines": []}
    if prev:
        try:
            cmp_ = change_set.compare(pd, prev, rev)
            doc["counts"] = cmp_.get("counts") or doc["counts"]
            doc["lines"] = [x.get("text") for x in (cmp_.get("lines") or [])][:60]
        except (OSError, ValueError, KeyError):
            doc["note"] = "không so được với %s" % prev
    try:
        doc["basket_waiting"] = len(change_set.load(pd).get("items") or [])
    except (OSError, ValueError):
        doc["basket_waiting"] = 0
    out = os.path.join(pd, "revisions", rev, REL)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    return doc


def step(pd: str, rev: str, p: dict, log) -> dict:
    """Pipeline step: records the hand edits of this revision. It changes nothing in the design (no hidden edits)."""
    doc = summarize(pd, rev)
    if not model_ready(pd, rev):
        raise RuntimeError("chưa có mô hình 3D của %s - chạy bước Dựng BIM trước rồi mới chỉnh sửa kéo thả" % rev)
    c = doc["counts"]
    log("✎ chỉnh sửa tay so với %s: thêm %d · bỏ %d · sửa %d%s" % (doc["base_rev"] or "—", c["added"], c["removed"], c["changed"],
                                                                 (" · còn %d thay đổi trong giỏ chưa lưu" % doc["basket_waiting"]) if doc["basket_waiting"] else ""))
    return {"base_rev": doc["base_rev"], "counts": c, "basket_waiting": doc["basket_waiting"]}
