"""Change basket, revision compare and "go back to that version" -- how an architect actually works: collect the comments of a meeting,
check them together, issue ONE new revision with a title and a reason, compare it with the old one, and return to an older one when the client changes their mind.

The basket (`<project>/drafts/current.json`) holds typed patches in order. Nothing is written to a revision until `commit`; every item is validated against the
design AS IT WOULD BE after the items before it, and the whole basket goes through the same gates, locks, who/why log and revision history as a single edit.
"""
import copy
import json
import os
import re
import time

from . import chat_edit

DRAFT_REL = os.path.join("drafts", "current.json")
COLLECTIONS = ("fixtures", "openings", "walls", "spaces", "stairs", "railings", "facade_elements", "slabs")
FIELDS = {"sku": "mẫu", "pos_mm": "vị trí", "rot_deg": "góc xoay", "offset_mm": "vị trí dọc tường", "width_mm": "rộng", "height_mm": "cao", "rect_mm": "khung", "name": "tên",
          "thickness_mm": "dày", "start_mm": "điểm đầu", "end_mm": "điểm cuối", "qty": "số lượng"}


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _path(pd):
    return os.path.join(pd, DRAFT_REL)


def load(pd: str) -> dict:
    try:
        with open(_path(pd), encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("items"), list):
            return d
    except (OSError, ValueError):
        pass
    return {"base_rev": "", "items": []}


class _basket_lock:
    """Short blocking lock so two people adding to the basket at the same moment do not overwrite each other."""

    def __init__(self, pd):
        self.path = os.path.join(pd, "drafts", ".basket.lock")

    def __enter__(self):
        import fcntl
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.fd = open(self.path, "a+")
        fcntl.flock(self.fd, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        self.fd.close()


def _save(pd, d):
    os.makedirs(os.path.dirname(_path(pd)), exist_ok=True)
    tmp = _path(pd) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, _path(pd))


def combined(draft: dict, upto: int = None) -> dict:
    items = draft["items"][:upto] if upto is not None else draft["items"]
    return {"operations": [op for it in items for op in it["patch"].get("operations") or []],
            "note": "; ".join(it.get("label", "") for it in items)[:400]}


def _spec(pd, rev):
    from . import engine
    return engine.load_spec(pd, rev)[0]


def _evolve(spec, patch):
    from . import engine
    return engine.apply_patch_with_geometry(spec, patch) if patch.get("operations") else copy.deepcopy(spec)


def working_spec(pd: str, rev: str) -> dict:
    """The design as it will be once the basket is applied (the basket's base must be `rev`): what the next proposal must be checked against."""
    draft = load(pd)
    spec = _spec(pd, rev)
    return _evolve(spec, combined(draft)) if draft["items"] and draft["base_rev"] == rev else spec


def _latest(pd):
    d = os.path.join(pd, "revisions")
    nums = [int(m.group(1)) for n in (os.listdir(d) if os.path.isdir(d) else []) for m in [re.fullmatch(r"rev(\d+)", n)] if m and os.path.isfile(os.path.join(d, n, "design_spec.json"))]
    return "rev%d" % max(nums) if nums else ""


def check_sequence(spec: dict, items: list) -> list:
    """Validate every item against the design after the items before it. -> [{item, errors}] (empty = all apply)."""
    out, cur = [], spec
    for i, it in enumerate(items):
        errs = chat_edit.validate_patch(cur, it["patch"])
        if errs:
            out.append({"item": i + 1, "label": it.get("label", ""), "errors": [e["error"] for e in errs]})
            continue
        cur = _evolve(cur, it["patch"])
    return out


def add(pd: str, base_rev: str, patch: dict, label: str, by: str = "", price_delta_vnd: int = 0, guest: bool = False) -> dict:
    with _basket_lock(pd):
        return _add_unlocked(pd, base_rev, patch, label, by, price_delta_vnd, guest)


def _add_unlocked(pd: str, base_rev: str, patch: dict, label: str, by: str = "", price_delta_vnd: int = 0, guest: bool = False) -> dict:
    """Put a previewed patch in the basket. Refused when it clashes with what is already in the basket or the basket belongs to another base revision."""
    draft = load(pd)
    if draft["items"] and draft["base_rev"] != base_rev:
        raise ValueError("giỏ đang dựa trên bản %s; hãy tạo revision từ giỏ hoặc xóa giỏ trước khi sửa trên bản %s" % (draft["base_rev"], base_rev))
    if base_rev != _latest(pd):
        raise ValueError("bản %s không phải bản mới nhất (%s): mở bản mới nhất rồi sửa" % (base_rev, _latest(pd)))
    spec = _spec(pd, base_rev)
    cur = _evolve(spec, combined(draft))
    errs = chat_edit.validate_patch(cur, patch)
    if errs:
        raise ValueError("; ".join(e["error"] for e in errs))
    draft["base_rev"] = base_rev
    draft["items"].append({"id": "c%d" % (max([int(x["id"][1:]) for x in draft["items"]] or [0]) + 1), "label": str(label or chat_edit.describe_patch(spec, patch)[0])[:300],
                           "patch": {k: v for k, v in patch.items() if k != "meta"}, "by": str(by or "")[:120], "ts": _now(), "price_delta_vnd": int(price_delta_vnd or 0), **({"guest": True} if guest else {})})
    _save(pd, draft)
    return draft


def pending_guest(draft: dict) -> list:
    """Changes proposed through a guest link that the architect has not accepted yet: they never become a revision by themselves."""
    return [x for x in draft.get("items") or [] if x.get("guest")]


def approve(pd: str, ids=None, by: str = "") -> dict:
    """The architect accepts guest proposals (all, or the given ids): they become ordinary changes and are saved with the next revision."""
    with _basket_lock(pd):
        draft = load(pd)
        n = 0
        for x in draft["items"]:
            if x.get("guest") and (ids is None or x["id"] in ids):
                x.pop("guest", None)
                x["approved_by"] = str(by or "")[:120]
                n += 1
        _save(pd, draft)
        return {"approved": n, "items": len(draft["items"])}


def remove_item(pd: str, item_id: str) -> dict:
    with _basket_lock(pd):
        return _remove_item_unlocked(pd, item_id)


def _remove_item_unlocked(pd: str, item_id: str) -> dict:
    draft = load(pd)
    rest = [x for x in draft["items"] if x["id"] != item_id]
    if len(rest) == len(draft["items"]):
        raise ValueError("không có mục '%s' trong giỏ" % item_id)
    bad = check_sequence(_spec(pd, draft["base_rev"]), rest)
    if bad:
        raise ValueError("không bỏ được: mục %d (%s) cần mục vừa bỏ — %s" % (bad[0]["item"], bad[0]["label"], "; ".join(bad[0]["errors"])))
    draft["items"] = rest
    if not rest:
        draft["base_rev"] = ""
    _save(pd, draft)
    return draft


def clear(pd: str) -> dict:
    with _basket_lock(pd):
        return _clear_unlocked(pd)


def _clear_unlocked(pd: str) -> dict:
    d = {"base_rev": "", "items": []}
    _save(pd, d)
    return d


def blockers(pd: str, draft: dict = None) -> list:
    """What would stop the basket from being saved as a revision (editing itself is free): items the user touched that are outside the lot."""
    draft = draft or load(pd)
    if not draft["items"]:
        return []
    try:
        spec = _spec(pd, draft["base_rev"])
        cur = _evolve(spec, combined(draft))
    except Exception:  # noqa: BLE001
        return []
    before = {f.get("id") for f in spec.get("fixtures") or []}
    touched = {op.get("target_id") for it in draft["items"] for op in it["patch"].get("operations") or [] if op.get("target_id")}
    touched |= {f.get("id") for f in cur.get("fixtures") or []} - before
    return chat_edit.save_problems(cur, touched)


def preview(pd: str) -> dict:
    """The whole basket together: gates on the final design, who-sees-what warnings, price total, and any item that no longer applies."""
    draft = load(pd)
    if not draft["items"]:
        return {"ok": False, "empty": True, "errors": [], "changes": []}
    spec = _spec(pd, draft["base_rev"])
    bad = check_sequence(spec, draft["items"])
    out = {"base_rev": draft["base_rev"], "latest": _latest(pd), "stale": draft["base_rev"] != _latest(pd), "items": len(draft["items"]),
           "price_delta_vnd": sum(int(x.get("price_delta_vnd") or 0) for x in draft["items"]), "conflicts": bad, "blockers": blockers(pd, draft)}
    cat = chat_edit._catalog()
    out["unpriced"] = sorted({(cat[sk].get("name") or sk) for x in draft["items"] for op in x["patch"].get("operations") or []
                              for sk in [op.get("sku") or op.get("new_sku")] if op.get("op") in ("add_fixture", "swap_sku") and sk in cat
                              and cat[sk].get("price_vnd_demo") is None})
    if bad:
        out.update({"ok": False, "errors": [{"error": "mục %d: %s" % (b["item"], "; ".join(b["errors"]))} for b in bad], "changes": []})
        return out
    pv = chat_edit.preview(spec, combined(draft), pd)
    out.update(pv)
    out["ok"] = bool(pv.get("ok")) and not pv.get("new_failures") and not out["stale"]
    return out


def _progress_path(pd: str) -> str:
    return os.path.join(pd, ".commit_progress.json")


def _write_progress(pd: str, active: bool, stage: str, pct: int, message: str, rev: str = "", error: str = ""):
    if not pd:
        return
    p = _progress_path(pd)
    try:
        os.makedirs(pd, exist_ok=True)
        tmp = p + ".tmp"
        doc = {"active": bool(active), "stage": str(stage), "pct": max(0, min(100, int(pct))),
               "message": str(message), "rev": str(rev or ""), "error": str(error or ""), "updated_at": round(time.time(), 2)}
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)
        os.replace(tmp, p)
    except OSError:
        pass


def commit_progress(pd: str) -> dict:
    if not pd:
        return {"active": False, "stage": "", "pct": 0, "message": "", "rev": "", "error": ""}
    p = _progress_path(pd)
    if not os.path.isfile(p):
        return {"active": False, "stage": "", "pct": 0, "message": "", "rev": "", "error": ""}
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict):
            return {"active": False, "stage": "", "pct": 0, "message": "", "rev": "", "error": ""}
        return d
    except (OSError, ValueError):
        return {"active": False, "stage": "", "pct": 0, "message": "", "rev": "", "error": ""}


def commit(pd: str, title: str, by: str, why: str = "", ack_warnings: bool = False, build: bool = True, progress_cb=None) -> dict:
    """One revision from the whole basket; the basket is emptied only when the revision was made."""
    draft = load(pd)
    if not draft["items"]:
        raise ValueError("không có thay đổi nào để lưu")
    if pending_guest(draft):
        raise ValueError("còn %d đề xuất của khách chưa được kiến trúc sư chấp nhận hoặc từ chối" % len(pending_guest(draft)))
    if not str(by or "").strip():
        raise ValueError("cần ghi tên người tạo revision")
    if not str(title or "").strip():
        raise ValueError("cần đặt tên cho đợt thay đổi (ví dụ: Họp chủ nhà 14/12)")
    if draft["base_rev"] != _latest(pd):
        raise ValueError("giỏ dựa trên bản %s nhưng bản mới nhất là %s" % (draft["base_rev"], _latest(pd)))
    stop = blockers(pd, draft)
    if stop:
        raise ValueError("chưa lưu được, hãy kéo vào trong lô đất hoặc xoá: " + "; ".join(b["message"] for b in stop[:5]))
    patch = combined(draft)
    reason = "%s — %s%s" % (title.strip(), "; ".join(x["label"] for x in draft["items"]), ("; " + why.strip()) if str(why or "").strip() else "")

    def _on_prog(stage: str, pct: int, message: str):
        _write_progress(pd, True, stage, pct, message)
        if callable(progress_cb):
            progress_cb(stage, pct, message)

    _on_prog("start", 5, "Đang chuẩn bị tạo phiên bản mới…")
    pf = _progress_path(pd)
    rev_done = ""
    err_msg = ""
    try:
        res = chat_edit.commit(pd, draft["base_rev"], patch, build=build, ack_warnings=ack_warnings, by=by, request=reason[:480], progress_cb=_on_prog, progress_file=pf)
        res["items"] = len(draft["items"])
        clear(pd)
        try:                                                    # the pipeline's 'edit' stage is done for this revision: record what the hands changed
            from . import edit_stage
            res["edit_summary"] = edit_stage.summarize(pd, res["rev"], by=by, title=title.strip())["counts"] if res.get("rev") else None
        except (OSError, ValueError, KeyError):
            pass
        rev_done = str(res.get("rev") or "")
        return res
    except Exception as exc:
        err_msg = str(exc)[:300]
        raise
    finally:
        _write_progress(
            pd,
            False,
            "error" if err_msg else "done",
            0 if err_msg else 100,
            err_msg or ("Đã hoàn tất " + rev_done if rev_done else "Hoàn tất"),
            rev=rev_done,
            error=err_msg,
        )


# ----------------------------------------------------------------------------------------------- compare and go back
def _fmt(v):
    if isinstance(v, list):
        return "(" + ", ".join(str(int(x)) if isinstance(x, (int, float)) and float(x).is_integer() else str(x) for x in v) + ")"
    return str(v)


def compare(pd: str, rev_a: str, rev_b: str) -> dict:
    """What changed from `rev_a` to `rev_b`: readable lines per element, palette, storey heights, gates passed, known cost."""
    a, b = _spec(pd, rev_a), _spec(pd, rev_b)
    cat = chat_edit._catalog()
    name = lambda sku: (cat.get(sku) or {}).get("name", sku)  # noqa: E731
    lines, counts = [], {"added": 0, "removed": 0, "changed": 0}
    for coll in COLLECTIONS:
        ia, ib = {x["id"]: x for x in a.get(coll) or []}, {x["id"]: x for x in b.get(coll) or []}
        for k in sorted(set(ib) - set(ia)):
            counts["added"] += 1
            lines.append({"kind": "added", "id": k, "text": "Thêm %s%s" % (k, " — " + name(ib[k]["sku"]) if ib[k].get("sku") else "")})
        for k in sorted(set(ia) - set(ib)):
            counts["removed"] += 1
            lines.append({"kind": "removed", "id": k, "text": "Bỏ %s%s" % (k, " — " + name(ia[k]["sku"]) if ia[k].get("sku") else "")})
        for k in sorted(set(ia) & set(ib)):
            ch = [f for f in FIELDS if ia[k].get(f) != ib[k].get(f)]
            if ch:
                counts["changed"] += 1
                lines.append({"kind": "changed", "id": k, "text": "Sửa %s: " % k + "; ".join(
                    "%s %s → %s" % (FIELDS[f], name(ia[k][f]) if f == "sku" else _fmt(ia[k].get(f)), name(ib[k][f]) if f == "sku" else _fmt(ib[k].get(f))) for f in ch)})
    for key in sorted(set(a.get("palette") or {}) | set(b.get("palette") or {})):
        va, vb = (a.get("palette") or {}).get(key), (b.get("palette") or {}).get(key)
        if va != vb:
            counts["changed"] += 1
            lines.append({"kind": "changed", "id": "palette." + key, "text": "Màu %s: %s → %s" % (chat_edit.PALETTE_KEYS.get(key, key), va or "chưa đặt", vb or "chưa đặt")})
    sa, sb = {s["id"]: s for s in a.get("storeys") or []}, {s["id"]: s for s in b.get("storeys") or []}
    for k in sorted(set(sa) & set(sb)):
        if sa[k].get("height_mm") != sb[k].get("height_mm"):
            counts["changed"] += 1
            lines.append({"kind": "changed", "id": k, "text": "Tầng %s: cao %s → %s mm" % (k, sa[k].get("height_mm"), sb[k].get("height_mm"))})

    def read(rev, rel):
        try:
            with open(os.path.join(pd, "revisions", rev, rel), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None
    out = {"a": rev_a, "b": rev_b, "counts": counts, "lines": lines, "impact": impact(a, b, lines)}
    ca, cb = read(rev_a, "build/check_report.json"), read(rev_b, "build/check_report.json")
    if ca and cb:
        ga = {r.get("gate"): r.get("ok") for r in ca.get("results") or []}
        gb = {r.get("gate"): r.get("ok") for r in cb.get("results") or []}
        out["gates"] = {"a": "%s/%s" % (ca.get("passed"), ca.get("total")), "b": "%s/%s" % (cb.get("passed"), cb.get("total")),
                        "now_failing": sorted(g for g in gb if gb[g] is False and ga.get(g) is True), "now_passing": sorted(g for g in gb if gb[g] and ga.get(g) is False),
                        "new_checks_failing": sorted(g for g in gb if gb[g] is False and g not in ga)}      # gates the older build never ran: not caused by this change
    ea, eb = read(rev_a, "cost/estimate.json"), read(rev_b, "cost/estimate.json")
    if ea and eb:
        k = "known_combined_subtotal_vnd"
        va, vb = (ea.get("mode_2_detailed_boq_summary") or {}).get(k), (eb.get("mode_2_detailed_boq_summary") or {}).get(k)
        if va is not None and vb is not None:
            out["cost"] = {"a": va, "b": vb, "delta": vb - va, "note": "chỉ gồm hạng mục đã có giá; bảng giá DEMO"}
    log = read(rev_b, "revision_log.json")
    if log and log.get("from_rev") == rev_a:
        out["log"] = {"by": log.get("requested_by"), "reason": log.get("reason"), "ts": log.get("ts")}
    return out


def impact(a: dict, b: dict, lines: list) -> dict:
    """Which deliverables an office has to re-issue after these changes: a rule of thumb read from what changed, not a guarantee (ĐỀ XUẤT)."""
    home, cats = {}, {}
    cat = chat_edit._catalog()
    for spec in (a, b):
        for coll in ("fixtures", "openings", "walls", "stairs"):
            for x in spec.get(coll) or []:
                home.setdefault(x["id"], x.get("storey_id"))
                cats.setdefault(x["id"], (cat.get(x.get("sku")) or {}).get("category") or coll)
        for st in spec.get("storeys") or []:
            home.setdefault(st["id"], st["id"])
    storeys = sorted({home[l["id"]] for l in lines if home.get(l["id"])})
    ids = [l["id"] for l in lines]
    needs = []
    if storeys:
        needs.append("Mặt bằng và mặt cắt các tầng: " + ", ".join(storeys))
    if any(i.startswith("palette.") for i in ids):
        needs.append("Phối cảnh, mặt đứng (đổi màu) — dựng lại ảnh")
    if any(cats.get(i) in ("door", "window") or i.startswith("O-") for i in ids) or any(cats.get(i) in ("door", "window") for i in ids):
        needs.append("Bảng thống kê cửa và mặt đứng")
    if any(cats.get(i) in ("mep_equipment", "sanitary", "kitchen") for i in ids):
        needs.append("Bản vẽ cơ điện, cấp thoát nước và tải điện")
    if lines:
        needs.append("Dự toán và bảng khối lượng")
    return {"storeys": storeys, "needs": needs, "note": "gợi ý theo loại thay đổi; người phụ trách vẫn phải xác nhận"}


def revisions(pd: str) -> list:
    d = os.path.join(pd, "revisions")
    out = []
    for n in sorted((x for x in os.listdir(d) if re.fullmatch(r"rev\d+", x)), key=lambda x: int(x[3:])) if os.path.isdir(d) else []:
        if not os.path.isfile(os.path.join(d, n, "design_spec.json")):
            continue
        try:
            with open(os.path.join(d, n, "revision_log.json"), encoding="utf-8") as f:
                log = json.load(f)
        except (OSError, ValueError):
            log = {}
        out.append({"rev": n, "from": log.get("from_rev"), "by": log.get("requested_by"), "reason": log.get("reason"), "ts": log.get("ts")})
    return out


def revert(pd: str, target_rev: str, by: str, why: str = "", build: bool = True) -> dict:
    """New revision with the design of `target_rev`. Refused when it would undo an element somebody locked."""
    from . import engine
    from .flow_locks import load_locks
    latest = _latest(pd)
    if not re.fullmatch(r"rev\d+", str(target_rev)) or not os.path.isfile(os.path.join(pd, "revisions", target_rev, "design_spec.json")):
        raise ValueError("không có bản '%s'" % target_rev)
    if target_rev == latest:
        raise ValueError("%s đã là bản mới nhất" % target_rev)
    if not str(by or "").strip():
        raise ValueError("cần ghi tên người quay lại bản cũ")
    locked = set((load_locks(pd).get("locks") or {}))
    hit = sorted(l["id"] for l in compare(pd, latest, target_rev)["lines"] if l["id"] in locked)
    if hit:
        raise ValueError("quay lại sẽ đổi phần tử đang bị khóa: " + ", ".join(hit[:5]))
    with chat_edit.project_lock(pd, "quay lại bản cũ"):
        return _revert_locked(pd, target_rev, by, why, build, latest)


def _revert_locked(pd, target_rev, by, why, build, latest):
    from . import engine
    to_rev = chat_edit.next_rev(pd)
    meta = {"requested_by": str(by).strip()[:120], "reason": ("Quay lại nội dung %s. %s" % (target_rev, why or "")).strip()[:500], "source": "other"}
    diff = engine.restore_revision(pd, latest, to_rev, target_rev, meta)
    res = {"rev": to_rev, "from": latest, "restored": target_rev, "diff_file": diff.get("diff_file")}
    if build:
        built = engine.build_full_bim_package(pd, rev=to_rev)
        res["build_ok"] = bool((built.get("checks") or {}).get("all_ok"))
    return res
