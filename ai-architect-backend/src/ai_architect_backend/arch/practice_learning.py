"""Practice learning: how a design office gets better from its own projects, done as data + approval.

What a good architecture office does, and what this module mirrors:
  1. Revision log on every sheet set (bảng thống kê sửa đổi): WHAT changed, WHY, WHO asked.
     -> `record_revision()` writes `revisions/<rev>/revision_log.json` and appends to the project log.
  2. Keeps its QA findings instead of overwriting them (internal review / crit minutes).
     -> `log_event()` appends gate results of every build and ArchViz run to `<project>/learning_log.jsonl`.
  3. Post-project review: a decision taken again and again on different jobs becomes the office standard;
     a check that keeps failing becomes an early-stage checklist item.
     -> `propose()` mines all projects deterministically (no model, no invented values); every proposal carries
        its evidence (project, revision, value) and a replay count (how many past manual edits it would remove).
  4. Standards change only by decision of the accountable professional.
     -> nothing is applied until `approve()`; it writes the office standard file (backup kept); rejections are remembered.

Office standards live in `office_dir()` (`$CADFABRIC_OFFICE_DIR` or `<data dir>/office_standards`), the `company_dir`
layer every rule loader already merges between the base library and the per-project overrides.
"""
import copy
import datetime
import glob
import hashlib
import json
import os
import shutil

from .lib_store import _base_dir, _deep_merge, office_dir

# spec override key -> office standard file it would promote into (same shape as the base library)
OVERRIDE_TARGETS = {
    "engineering_overrides": "engineering_presize.json",
    "mep_design_overrides": "mep_design_loads.json",
    "archviz_overrides": "archviz_rules.json",
    "render_view_overrides": "render_views.json",
    "scene_overrides": "scene_build_rules.json",
}
SOURCES = ("client_comment", "engineer_markup", "architect_review", "gate_failure", "data_intake", "other")
LEDGER_NAME = "practice_ledger.json"


def learning_rules() -> dict:
    with open(os.path.join(_base_dir(), "norms_materials", "practice_learning.json"), encoding="utf-8") as f:
        rules = json.load(f)
    od = office_dir()
    if od and os.path.isfile(os.path.join(od, "practice_learning.json")):
        with open(os.path.join(od, "practice_learning.json"), encoding="utf-8") as f:
            rules = _deep_merge(rules, json.load(f))
    return rules


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------- 1-2. append-only history
def log_event(project_dir: str, kind: str, payload: dict) -> None:
    """Append one event to `<project>/learning_log.jsonl` (never rewritten)."""
    try:
        with open(os.path.join(project_dir, "learning_log.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": _now(), "kind": kind, **payload}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def read_events(project_dir: str) -> list:
    p = os.path.join(project_dir, "learning_log.jsonl")
    out = []
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        continue
    return out


def gate_failures(results: list) -> list:
    """Generic: names of failed gates from any gate list ({gate|name, ok|status})."""
    out = []
    for r in results or []:
        st = r.get("status") or ("PASS" if r.get("ok") else "FAIL")
        if st == "FAIL":
            out.append(str(r.get("gate") or r.get("name")))
    return out


def summarize_ops(patch: dict) -> list:
    """What a SpecPatch touched, without values: (op kind, element collection prefix, fields)."""
    out = []
    for op in (patch or {}).get("operations") or []:
        kind = op.get("op") or "?"
        tgt = str(op.get("target_id") or op.get("storey_id") or op.get("element_id") or op.get("id") or "")
        prefix = tgt.split("-")[0] if tgt else ""
        if isinstance(op.get("fields"), dict):
            fields = sorted(op["fields"])
        else:
            fields = sorted(k for k in op if k not in ("op", "target_id", "storey_id", "element_id", "id"))
        out.append({"op": kind, "target_prefix": prefix, "fields": fields})
    return out


def record_revision(project_dir: str, from_rev: str, to_rev: str, patch: dict, spec_a: dict, spec_b: dict) -> dict:
    """Revision log entry (WHAT/WHY/WHO). A patch without a reason is recorded as such: it teaches nothing."""
    from .engine import spec_sha256
    meta = (patch or {}).get("meta") or {}
    src = meta.get("source") if meta.get("source") in SOURCES else ("other" if meta.get("source") else None)
    entry = {
        "from_rev": from_rev, "to_rev": to_rev, "ts": _now(),
        "reason": meta.get("reason") or None,
        "requested_by": meta.get("requested_by") or None,
        "source": src,
        "reason_recorded": bool(meta.get("reason")),
        "ops": summarize_ops(patch),
        "spec_sha256_from": spec_sha256(spec_a), "spec_sha256_to": spec_sha256(spec_b),
        "overrides_changed": sorted(k for k in OVERRIDE_TARGETS if (spec_a.get(k) or {}) != (spec_b.get(k) or {})),
    }
    rdir = os.path.join(project_dir, "revisions", to_rev)
    os.makedirs(rdir, exist_ok=True)
    with open(os.path.join(rdir, "revision_log.json"), "w", encoding="utf-8") as f:
        json.dump(entry, f, ensure_ascii=False, indent=2)
    log_event(project_dir, "revision", entry)
    return entry


# ---------------------------------------------------------------- 3. mining
def _leaves(obj, prefix=()):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).startswith("_"):
                continue
            yield from _leaves(v, prefix + (str(k),))
    else:
        yield prefix, obj


def _get_path(d: dict, path: tuple):
    cur = d
    for k in path:
        if not isinstance(cur, dict) or k not in cur:
            return None
        cur = cur[k]
    return cur


def _rev_sort_key(r: str):
    digits = "".join(c for c in r if c.isdigit())
    return (int(digits) if digits else 0, r)


def find_projects(root: str) -> list:
    return sorted(os.path.dirname(p) for p in glob.glob(os.path.join(root, "*", "revisions")) if os.path.isdir(p))


def collect(project_dirs: list) -> dict:
    """Per project: overrides of its latest revision, all revision overrides, revision ops, failed gates seen."""
    projects = {}
    for pd in project_dirs:
        revs = sorted((os.path.basename(r) for r in glob.glob(os.path.join(pd, "revisions", "*")) if os.path.isfile(os.path.join(r, "design_spec.json"))), key=_rev_sort_key)
        if not revs:
            continue
        per_rev = {}
        for r in revs:
            try:
                with open(os.path.join(pd, "revisions", r, "design_spec.json"), encoding="utf-8") as f:
                    s = json.load(f)
            except (OSError, ValueError):
                continue
            per_rev[r] = {k: s.get(k) for k in OVERRIDE_TARGETS if isinstance(s.get(k), dict) and s.get(k)}
        events = read_events(pd)
        fails = {}
        for e in events:
            for g in e.get("failed_gates") or []:
                fails.setdefault(g, set()).add(e.get("rev") or "?")
        # failures still visible in the current reports (in case the log is new)
        for r in revs:
            cp = os.path.join(pd, "revisions", r, "build", "check_report.json")
            if os.path.isfile(cp):
                try:
                    for g in gate_failures(json.load(open(cp, encoding="utf-8")).get("results")):
                        fails.setdefault(g, set()).add(r)
                except (OSError, ValueError):
                    pass
        projects[os.path.basename(os.path.abspath(pd))] = {
            "dir": os.path.abspath(pd), "revisions": revs, "latest": revs[-1],
            "latest_overrides": per_rev.get(revs[-1], {}), "overrides_by_rev": per_rev,
            "revision_ops": [e for e in events if e.get("kind") == "revision"],
            "failed_gates": {g: sorted(v) for g, v in fails.items()},
        }
    return projects


def _fingerprint(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:12]


def _current_value(override_key: str, path: tuple):
    """Value the pipeline uses today (base library merged with the office standard), for 'already the standard' checks."""
    fname = OVERRIDE_TARGETS[override_key]
    base_files = {"engineering_presize.json": "engineering_presize_vn.json", "mep_design_loads.json": "mep_design_loads_vn.json",
                  "archviz_rules.json": "archviz_rules.json", "render_views.json": "render_views.json",
                  "scene_build_rules.json": "scene_build_rules.json"}
    with open(os.path.join(_base_dir(), "norms_materials", base_files[fname]), encoding="utf-8") as f:
        doc = json.load(f)
    od = office_dir()
    if od and os.path.isfile(os.path.join(od, fname)):
        with open(os.path.join(od, fname), encoding="utf-8") as f:
            doc = _deep_merge(doc, json.load(f))
    return _get_path(doc, path)


def propose(projects: dict, rules: dict = None) -> list:
    """Deterministic proposals with evidence. No value is invented: every proposed value was chosen by people on
    >= min_projects projects, and agreement among projects that touched the same setting must reach min_agreement."""
    R = (rules or learning_rules())["mining"]
    min_p, min_agree = int(R["min_projects"]), float(R["min_agreement"])
    out = []

    # (a) office default from repeated per-project overrides
    seen: dict = {}
    for pname, p in projects.items():
        for okey, ov in p["latest_overrides"].items():
            for path, val in _leaves(ov):
                seen.setdefault((okey, path), {}).setdefault(json.dumps(val, sort_keys=True, ensure_ascii=False), []).append(f"{pname}:{p['latest']}")
    for (okey, path), by_val in sorted(seen.items()):
        touched = sum(len(v) for v in by_val.values())
        val_s, ev = max(by_val.items(), key=lambda kv: (len(kv[1]), kv[0]))
        val = json.loads(val_s)
        if len(ev) < min_p or len(ev) / touched < min_agree:
            continue
        cur = _current_value(okey, path)
        if cur == val:
            continue
        # replay: across ALL revisions, how many manual overrides of this setting would the new default make redundant
        redundant = sum(1 for p in projects.values() for r, ovs in p["overrides_by_rev"].items() if _get_path(ovs.get(okey) or {}, path) == val)
        still = sum(1 for p in projects.values() for r, ovs in p["overrides_by_rev"].items()
                    if _get_path(ovs.get(okey) or {}, path) is not None and _get_path(ovs.get(okey) or {}, path) != val)
        out.append({
            "id": _fingerprint("office_default", okey, path, val), "kind": "office_default",
            "target_file": OVERRIDE_TARGETS[okey], "path": list(path), "value": val, "current_value": cur,
            "evidence": sorted(ev), "projects_touched": touched, "agreement": round(len(ev) / touched, 3),
            "replay": {"manual_overrides_made_redundant": redundant, "overrides_still_needed": still},
            "text_vi": f"Đặt chuẩn văn phòng {OVERRIDE_TARGETS[okey]}:{'.'.join(path)} = {val} (hiện {cur}); "
                       f"{len(ev)}/{touched} dự án đã tự sửa về giá trị này.",
        })

    # (b) checklist item from a gate failing on several projects
    gate_proj: dict = {}
    for pname, p in projects.items():
        for g, revs in p["failed_gates"].items():
            gate_proj.setdefault(g, []).append(f"{pname}:{','.join(revs)}")
    for g, ev in sorted(gate_proj.items()):
        if len(ev) >= min_p:
            out.append({"id": _fingerprint("checklist_gate", g), "kind": "review_checklist", "topic": g, "evidence": sorted(ev),
                        "text_vi": f"Rà sớm cổng {g} ngay ở thiết kế sơ bộ: đã trượt ở {len(ev)} dự án."})

    # (c) checklist item from the same kind of manual change repeated on several projects
    op_proj: dict = {}
    for pname, p in projects.items():
        for e in p["revision_ops"]:
            for op in e.get("ops") or []:
                key = (op.get("op"), op.get("target_prefix"), tuple(op.get("fields") or []))
                op_proj.setdefault(key, {}).setdefault(pname, []).append(e.get("reason") or "")
    for (opk, pref, fields), by_p in sorted(op_proj.items(), key=lambda kv: str(kv[0])):
        if len(by_p) >= min_p:
            reasons = sorted({r for rs in by_p.values() for r in rs if r})
            out.append({"id": _fingerprint("checklist_op", opk, pref, fields), "kind": "review_checklist",
                        "topic": f"{opk}:{pref}:{'/'.join(fields)}", "evidence": sorted(by_p), "reasons": reasons[:10],
                        "text_vi": f"Bản đầu thường phải sửa {pref or 'cấu kiện'} ({', '.join(fields) or opk}) ở {len(by_p)} dự án — kiểm tra trước khi phát hành."})

    # (d) process hygiene: revisions without a reason teach nothing
    no_reason = sorted(f"{pn}:{e.get('to_rev')}" for pn, p in projects.items() for e in p["revision_ops"] if not e.get("reason_recorded"))
    if no_reason:
        out.append({"id": _fingerprint("hygiene_reason", tuple(no_reason)), "kind": "process_note", "evidence": no_reason,
                    "text_vi": f"{len(no_reason)} lần sửa không ghi lý do/người yêu cầu — không học được từ các lần này."})
    return out


# ---------------------------------------------------------------- 4. decisions (ledger + apply)
def _ledger_path() -> str:
    od = office_dir(create=True)
    return os.path.join(od, LEDGER_NAME)


def load_ledger() -> dict:
    p = _ledger_path()
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return {"proposals": {}}


def _save_ledger(led: dict) -> None:
    p = _ledger_path()
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(led, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)


def scan(root_or_dirs, rules: dict = None) -> dict:
    """Mine projects, merge new proposals into the ledger as PENDING; rejected/approved ones are not re-proposed."""
    dirs = find_projects(root_or_dirs) if isinstance(root_or_dirs, str) else list(root_or_dirs)
    projects = collect(dirs)
    props = propose(projects, rules)
    led = load_ledger()
    new = []
    for pr in props:
        old = led["proposals"].get(pr["id"])
        if old and old.get("status") in ("approved", "rejected"):
            continue
        led["proposals"][pr["id"]] = {**pr, "status": "pending", "first_seen": (old or {}).get("first_seen") or _now(), "last_seen": _now()}
        if not old:
            new.append(pr["id"])
    _save_ledger(led)
    return {"projects_scanned": len(projects), "proposals": props, "new_ids": new,
            "history": {pn: {"revisions": len(p["revisions"]), "logged_revisions": len(p["revision_ops"]),
                             "override_keys": sorted(p["latest_overrides"]), "failed_gates": sorted(p["failed_gates"])} for pn, p in projects.items()}}


def _set_path(d: dict, path: list, value) -> None:
    cur = d
    for k in path[:-1]:
        cur = cur.setdefault(k, {})
    cur[path[-1]] = value


def approve(pid: str, approved_by: str) -> dict:
    """Apply one proposal to the office standards (backup of the previous file kept). Needs a named approver."""
    if not str(approved_by or "").strip():
        raise ValueError("Cần ghi người duyệt (approved_by): chuẩn văn phòng chỉ đổi khi có người chịu trách nhiệm.")
    led = load_ledger()
    pr = led["proposals"].get(pid)
    if not pr:
        raise KeyError(f"Không có đề xuất {pid}")
    if pr.get("status") != "pending":
        raise ValueError(f"Đề xuất {pid} đang ở trạng thái {pr.get('status')}")
    od = office_dir(create=True)
    applied = None
    if pr["kind"] == "office_default":
        fp = os.path.join(od, pr["target_file"])
        doc = {}
        if os.path.isfile(fp):
            with open(fp, encoding="utf-8") as f:
                doc = json.load(f)
            shutil.copy2(fp, fp + ".bak-" + datetime.datetime.now().strftime("%Y%m%d%H%M%S"))
        doc = copy.deepcopy(doc)
        _set_path(doc, pr["path"], pr["value"])
        doc.setdefault("_learned", []).append({"proposal": pid, "path": pr["path"], "value": pr["value"], "approved_by": approved_by, "ts": _now(), "evidence": pr["evidence"]})
        with open(fp, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=2)
        applied = fp
    elif pr["kind"] == "review_checklist":
        fp = os.path.join(od, "review_checklist.json")
        doc = {"items": []}
        if os.path.isfile(fp):
            with open(fp, encoding="utf-8") as f:
                doc = json.load(f)
        doc["items"].append({"id": pid, "topic": pr.get("topic"), "text_vi": pr["text_vi"], "evidence": pr["evidence"], "approved_by": approved_by, "ts": _now()})
        with open(fp, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=2)
        applied = fp
    pr.update({"status": "approved", "approved_by": approved_by, "decided_at": _now(), "applied_to": applied})
    _save_ledger(led)
    return pr


def reject(pid: str, reason: str = "") -> dict:
    led = load_ledger()
    pr = led["proposals"].get(pid)
    if not pr:
        raise KeyError(f"Không có đề xuất {pid}")
    pr.update({"status": "rejected", "reject_reason": reason, "decided_at": _now()})
    _save_ledger(led)
    return pr


def review_checklist() -> list:
    """Approved checklist items (shown in reports so the lesson is actually read at the next project)."""
    od = office_dir()
    fp = os.path.join(od, "review_checklist.json") if od else ""
    if fp and os.path.isfile(fp):
        with open(fp, encoding="utf-8") as f:
            return json.load(f).get("items") or []
    return []
