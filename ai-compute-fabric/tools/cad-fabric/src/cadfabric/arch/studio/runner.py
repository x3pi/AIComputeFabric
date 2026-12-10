"""Design studio round (họp phối hợp bộ môn) driven by a data pipeline.

Layers (highest wins, whole document): <project>/studio_pipeline.json  >  <office_dir>/studio_pipeline.json  >  base.
Each enabled step = one role agent calling one whitelisted tool; markups are collected, conflicting machine patches on the
same element are arbitrated by role priority (chair = lead architect), accepted machine patches are merged into one SpecPatch,
and minutes are written to <project>/studio/<rev>/round_<n>/. Applying the patch is opt-in (creates a new revision through
the normal patch_and_diff path, so it lands in the revision log and the learning loop).
"""
import copy
import datetime
import json
import os
import shutil

from ..lib_store import _base_dir, office_dir
from . import tools as T
from ..flow_record import recorded

PIPELINE_FILE = "studio_pipeline.json"


def _base_path():
    return os.path.join(_base_dir(), "studio", PIPELINE_FILE)


def load_pipeline(project_dir: str = None) -> tuple:
    """-> (pipeline, source) where source is 'project' | 'office' | 'base'."""
    cands = []
    if project_dir:
        cands.append(("project", os.path.join(project_dir, PIPELINE_FILE)))
    od = office_dir()
    if od:
        cands.append(("office", os.path.join(od, PIPELINE_FILE)))
    cands.append(("base", _base_path()))
    for src, p in cands:
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                return json.load(f), src
    raise FileNotFoundError(_base_path())


def validate_pipeline(pl: dict, project_dir: str = None) -> list:
    """All problems found (empty list = valid). Only registered primitives, known roles, presets that exist, params
    that type-check and pass the primitive's own validator, acyclic order."""
    errs = []
    if not isinstance(pl, dict):
        return ["pipeline phải là object JSON"]
    if pl.get("schema") != "cadfabric.studio_pipeline.v1":
        errs.append("schema phải là cadfabric.studio_pipeline.v1")
    roles = pl.get("roles") or []
    rids = [r.get("id") for r in roles if isinstance(r, dict)]
    if len(rids) != len(set(rids)) or not all(rids):
        errs.append("roles: id trống hoặc trùng")
    rset = set(rids)
    arb = pl.get("arbitration") or {}
    if arb.get("chair") not in rset:
        errs.append(f"arbitration.chair '{arb.get('chair')}' không phải vai đã khai báo")
    for r in arb.get("priority") or []:
        if r not in rset:
            errs.append(f"arbitration.priority có vai lạ '{r}'")
    loop = pl.get("loop") or {}
    if not isinstance(loop.get("max_rounds", 1), int) or not (1 <= loop.get("max_rounds", 1) <= 10):
        errs.append("loop.max_rounds phải là số nguyên 1..10")
    steps = pl.get("steps") or []
    sids = [s.get("id") for s in steps if isinstance(s, dict)]
    if not steps:
        errs.append("steps trống")
    if len(sids) != len(set(sids)) or not all(sids):
        errs.append("steps: id trống hoặc trùng")
    sset = set(sids)
    checks = T.load_checks(project_dir)
    for s in steps:
        sid = s.get("id")
        if s.get("tool") not in T.REGISTRY:
            errs.append(f"bước {sid}: công cụ '{s.get('tool')}' không có trong danh sách trắng ({', '.join(sorted(T.REGISTRY))})")
            continue
        if s.get("role") not in rset:
            errs.append(f"bước {sid}: vai '{s.get('role')}' chưa khai báo")
        if not isinstance(s.get("params") or {}, dict):
            errs.append(f"bước {sid}: params phải là object")
            continue
        merged, perr = T.resolve_params(s["tool"], s.get("params") or {}, checks)
        errs += [f"bước {sid}: {e}" for e in perr]
        if isinstance(merged.get("assignee"), str) and merged["assignee"] not in rset:
            errs.append(f"bước {sid}: assignee '{merged['assignee']}' chưa khai báo trong roles")
        for a in s.get("after") or []:
            if a not in sset:
                errs.append(f"bước {sid}: 'after' trỏ tới bước không tồn tại '{a}'")
    if not errs:
        try:
            order_steps(pl)
        except ValueError as e:
            errs.append(str(e))
    return errs


def order_steps(pl: dict) -> list:
    steps = {s["id"]: s for s in pl["steps"]}
    done, out, temp = set(), [], set()

    def visit(sid):
        if sid in done:
            return
        if sid in temp:
            raise ValueError(f"vòng lặp phụ thuộc tại bước {sid}")
        temp.add(sid)
        for a in steps[sid].get("after") or []:
            visit(a)
        temp.discard(sid)
        done.add(sid)
        out.append(steps[sid])

    for s in pl["steps"]:
        visit(s["id"])
    return out


def _scoped_path(scope, project_dir, name):
    if scope == "project":
        if not project_dir or not os.path.isdir(project_dir):
            raise ValueError("cần thư mục dự án")
        return os.path.join(project_dir, name)
    if scope == "office":
        return os.path.join(office_dir(create=True), name)
    raise ValueError("scope phải là 'project' hoặc 'office'")


def _write_with_backup(path, doc):
    if os.path.isfile(path):
        shutil.copy2(path, path + ".bak-" + datetime.datetime.now().strftime("%Y%m%d%H%M%S"))
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return path


def save_checks(doc: dict, scope: str, project_dir: str = None) -> str:
    """Office/project layer of the checks library ({"checks": {name: {...} | null}}). The pipeline that is in force
    must still validate with the new library, so a preset in use cannot be broken or removed by accident."""
    if not isinstance(doc, dict) or not isinstance(doc.get("checks"), dict):
        raise ValueError("cần object {\"checks\": {...}}")
    errs = T.validate_checks({k: v for k, v in doc["checks"].items() if v is not None})
    if errs:
        raise ValueError("; ".join(errs))
    path = _scoped_path(scope, project_dir, T.CHECKS_FILE)
    old = T._load(path)
    _write_with_backup(path, dict(doc, schema="cadfabric.studio_checks.v1"))
    pl, _src = load_pipeline(project_dir)
    perr = validate_pipeline(pl, project_dir)
    if perr:   # roll back: never leave the studio unusable
        if old is None:
            os.remove(path)
        else:
            _write_with_backup(path, old)
        raise ValueError("Thư viện mới làm quy trình đang dùng không hợp lệ: " + "; ".join(perr))
    return path


def save_pipeline(pl: dict, scope: str, project_dir: str = None) -> str:
    errs = validate_pipeline(pl, project_dir)
    if errs:
        raise ValueError("; ".join(errs))
    return _write_with_backup(_scoped_path(scope, project_dir, PIPELINE_FILE), pl)


def reset_pipeline(scope: str, project_dir: str = None) -> str | None:
    """Remove an override (backup kept) so the next layer applies again."""
    path = os.path.join(project_dir, PIPELINE_FILE) if scope == "project" and project_dir else (
        os.path.join(office_dir() or "", PIPELINE_FILE) if scope == "office" else "")
    if path and os.path.isfile(path):
        shutil.move(path, path + ".bak-" + datetime.datetime.now().strftime("%Y%m%d%H%M%S"))
        return path
    return None


def arbitrate(markups: list, pl: dict) -> dict:
    """Machine patches touching the same element from different roles: higher-priority role wins, others DEFERRED."""
    prio = {r: i for i, r in enumerate((pl.get("arbitration") or {}).get("priority") or [])}
    claims = {}
    for m in markups:
        if m.get("proposed_patch"):
            for t in m.get("targets") or []:
                claims.setdefault(t, []).append(m)
    conflicts = []
    for t, ms in sorted(claims.items()):
        roles = {m["role"] for m in ms}
        if len(roles) < 2:
            continue
        win = min(ms, key=lambda m: (prio.get(m["role"], 999), m["id"]))
        for m in ms:
            if m["role"] != win["role"] and m["status"] != "DEFERRED":
                m["status"] = "DEFERRED"
                m["decision_vi"] = f"Hoãn: {win['role']} ưu tiên hơn trên cấu kiện {t} (phiếu {win['id']})"
        conflicts.append({"target": t, "roles": sorted(roles), "winner": win["role"], "winner_markup": win["id"]})
    ops, src = [], []
    for m in markups:
        if m.get("proposed_patch") and m["status"] == "OPEN":
            m["status"] = "ACCEPTED_FOR_PATCH"
            ops += m["proposed_patch"].get("operations") or []
            src.append(m["id"])
    for m in markups:
        if m["status"] == "OPEN":
            m["status"] = "CHỜ_NGƯỜI" if m.get("needs") == "human" else "MÁY_CHƯA_CÓ_CÁCH_SỬA"
    return {"conflicts": conflicts, "patch": {"operations": ops}, "patch_from": src}


def run_round(project_dir: str, rev: str = None, round_no: int = None, pipeline: dict = None) -> dict:
    from .. import engine as E
    if not rev:
        rev, _ = E.latest_and_next_rev(project_dir)
    pl, src = (pipeline, "given") if pipeline else load_pipeline(project_dir)
    errs = validate_pipeline(pl, project_dir)
    if errs:
        raise ValueError("Quy trình studio không hợp lệ: " + "; ".join(errs))
    checks = T.load_checks(project_dir)
    rdir = E.rev_dir(project_dir, rev)
    with open(os.path.join(rdir, "design_spec.json"), encoding="utf-8") as f:   # review reads, never re-derives
        spec = json.load(f)
    sroot = os.path.join(project_dir, "studio", rev)
    if round_no is None:
        round_no = 1 + max([int(d.split("_")[1]) for d in (os.listdir(sroot) if os.path.isdir(sroot) else []) if d.startswith("round_") and d.split("_")[1].isdigit()] or [0])
    roles = {r["id"]: r for r in pl["roles"]}
    markups, step_log = [], []
    for s in order_steps(pl):
        if not s.get("enabled", True):
            step_log.append({"id": s["id"], "role": s["role"], "tool": s["tool"], "status": "TẮT"})
            continue
        fn = T.REGISTRY[s["tool"]][0]
        params, _e = T.resolve_params(s["tool"], s.get("params") or {}, checks)
        ctx = {"project_dir": project_dir, "rev": rev, "rdir": rdir, "spec": spec, "pipeline": pl, "role": s["role"]}
        try:
            got = fn(ctx, params) or []
            st = "XONG"
        except Exception as e:  # noqa: BLE001 - one broken tool must not hide the other roles' findings
            got = [{"severity": "MAJOR", "title_vi": f"Công cụ {s['tool']} lỗi: {str(e)[:200]}", "needs": "machine", "evidence": "", "gate": None, "targets": []}]
            st = "LỖI"
        for i, m in enumerate(got):
            m.update({"id": f"R{round_no}-{s['id']}-{i + 1}", "role": s["role"], "role_vi": roles[s["role"]].get("name_vi"), "step_id": s["id"], "status": "OPEN"})
            m.setdefault("proposed_patch", None)
            if not m.get("assignee"):
                m.pop("assignee", None)
            markups.append(m)
        step_log.append({"id": s["id"], "role": s["role"], "tool": s["tool"], "status": st, "markups": len(got)})
    # the same machine-side finding from several roles (e.g. revision not built yet) is one markup, not N
    seen, uniq = {}, []
    for m in markups:
        key = (m["title_vi"], m.get("gate")) if m.get("needs") == "machine" and not m.get("proposed_patch") else None
        if key and key in seen:
            seen[key].setdefault("also_raised_by", []).append(m["role"])
            continue
        if key:
            seen[key] = m
        uniq.append(m)
    markups = uniq
    arb = arbitrate(markups, pl)
    sev_rank = {s: i for i, s in enumerate(T.SEVERITIES)}
    markups.sort(key=lambda m: (sev_rank.get(m.get("severity"), 9), m["id"]))
    summary = {
        "by_severity": {s: sum(1 for m in markups if m.get("severity") == s) for s in T.SEVERITIES},
        "by_role": {r: sum(1 for m in markups if m["role"] == r) for r in roles if any(m["role"] == r for m in markups)},
        "waiting_for_people": sum(1 for m in markups if m["status"] == "CHỜ_NGƯỜI"),
        "machine_ops": len(arb["patch"]["operations"]),
        "todo_by_assignee": _todo(markups),
    }
    out_dir = os.path.join(sroot, f"round_{round_no}")
    os.makedirs(out_dir, exist_ok=True)
    res = {"project": os.path.basename(os.path.abspath(project_dir)), "rev": rev, "round": round_no, "pipeline_source": src,
           "pipeline_name": pl.get("name"), "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
           "steps": step_log, "markups": markups, "conflicts": arb["conflicts"], "consolidated_patch": arb["patch"],
           "patch_from": arb["patch_from"], "summary": summary, "dir": out_dir}
    with open(os.path.join(out_dir, "markups.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "consolidated_patch.json"), "w", encoding="utf-8") as f:
        json.dump(arb["patch"], f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "bien_ban.md"), "w", encoding="utf-8") as f:
        f.write(minutes_markdown(res, pl))
    from .. import practice_learning
    practice_learning.log_event(project_dir, "studio_round", {"rev": rev, "round": round_no, "summary": summary,
                                                             "failed_gates": sorted({m["gate"] for m in markups if m.get("gate") and m["severity"] in ("BLOCKER", "MAJOR")})})
    return res


def _todo(markups: list) -> dict:
    """Open items per responsible role (a sign-off goes to its approver, a finding to the role that raised it)."""
    out = {}
    for m in markups:
        if m["status"] in ("CHỜ_NGƯỜI", "MÁY_CHƯA_CÓ_CÁCH_SỬA", "ACCEPTED_FOR_PATCH") and (m.get("human_decision") or {}).get("decision") not in ("done", "reject"):
            out[m.get("assignee") or m["role"]] = out.get(m.get("assignee") or m["role"], 0) + 1
    return out


def minutes_markdown(res: dict, pl: dict) -> str:
    chair = (pl.get("arbitration") or {}).get("chair")
    L = [f"# Biên bản họp phối hợp bộ môn — {res['project']} `{res['rev']}` · vòng {res['round']}", "",
         f"- Quy trình: **{res.get('pipeline_name')}** (nguồn: {res['pipeline_source']}) · chủ trì: {chair} · {res['ts']}",
         f"- Phiếu: " + ", ".join(f"{k} {v}" for k, v in res["summary"]["by_severity"].items()) +
         f" · chờ người: {res['summary']['waiting_for_people']} · thao tác máy đề xuất: {res['summary']['machine_ops']}",
         "- Máy chỉ lập biên bản & đề xuất; mọi quyết định thiết kế/ký là của người có trách nhiệm.", "",
         "## Phiếu góp ý", "", "| Phiếu | Vai | Mức | Nội dung | Bằng chứng | Trạng thái |", "|---|---|---|---|---|---|"]
    for m in res["markups"]:
        L.append(f"| {m['id']} | {m.get('role_vi') or m['role']} | {m['severity']} | {m['title_vi']} | {str(m.get('evidence', ''))[:160]} | {m['status']}{(' — ' + m['decision_vi']) if m.get('decision_vi') else ''}{_hd(m)} |")
    todo = res["summary"].get("todo_by_assignee") or {}
    if todo:
        L += ["", "## Việc còn mở theo vai", ""] + [f"- {k}: {v}" for k, v in sorted(todo.items(), key=lambda kv: -kv[1])]
    if res["conflicts"]:
        L += ["", "## Xung đột & phân xử", ""] + [f"- {c['target']}: {', '.join(c['roles'])} → {c['winner']} ({c['winner_markup']})" for c in res["conflicts"]]
    L += ["", "## Patch hợp nhất (máy đề xuất)", "", f"{res['summary']['machine_ops']} thao tác từ phiếu {', '.join(res['patch_from']) or '—'} → `consolidated_patch.json`.",
          "", "## Các bước đã chạy", ""] + [f"- {s['id']} ({s['role']} · {s['tool']}): {s['status']}" for s in res["steps"]]
    return "\n".join(L) + "\n"


def _hd(m):
    d = m.get("human_decision")
    return f" · NGƯỜI: {DECISIONS.get(d['decision'], d['decision'])} ({d['by']}{': ' + d['note'] if d.get('note') else ''})" if d else ""


DECISIONS = {"accept": "duyệt patch", "reject": "bác", "done": "đã xử lý", "defer": "hoãn"}


def _round_dir(project_dir, rev, rnd):
    return os.path.join(project_dir, "studio", os.path.basename(str(rev)), f"round_{int(rnd)}")


def load_round(project_dir: str, rev: str, rnd: int) -> dict:
    """markups.json + human decisions (append-only decisions.jsonl, last one per markup wins) + applied record."""
    d = _round_dir(project_dir, rev, rnd)
    with open(os.path.join(d, "markups.json"), encoding="utf-8") as f:
        res = json.load(f)
    last = {}
    p = os.path.join(d, "decisions.jsonl")
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            for line in f:
                try:
                    e = json.loads(line)
                    last[e["markup_id"]] = e
                except (ValueError, KeyError):
                    continue
    for m in res["markups"]:
        if m["id"] in last:
            m["human_decision"] = last[m["id"]]
    res["summary"]["todo_by_assignee"] = _todo(res["markups"])
    ap = os.path.join(d, "applied.json")
    if os.path.isfile(ap):
        with open(ap, encoding="utf-8") as f:
            res["applied"] = json.load(f)
    res["approved_ops"] = len(_approved_ops(res)[0])
    return res


def decide(project_dir: str, rev: str, rnd: int, markup_id: str, decision: str, by: str, note: str = "") -> dict:
    """A named person decides on one markup. 'accept' is only for machine patches; nothing is applied here."""
    if decision not in DECISIONS:
        raise ValueError(f"decision phải là {'/'.join(DECISIONS)}")
    by = (by or "").strip()
    if not by:
        raise ValueError("cần tên người quyết định (by)")
    res = load_round(project_dir, rev, rnd)
    m = next((x for x in res["markups"] if x["id"] == markup_id), None)
    if not m:
        raise ValueError(f"không có phiếu {markup_id}")
    if decision == "accept" and not (m.get("proposed_patch") and m["status"] == "ACCEPTED_FOR_PATCH"):
        raise ValueError("chỉ duyệt được phiếu có patch máy chưa bị hoãn; phiếu cần người xử lý thì đánh dấu 'done'")
    if res.get("applied"):
        raise ValueError("vòng này đã áp dụng patch — quyết định mới hãy ghi ở vòng sau")
    e = {"ts": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "markup_id": markup_id,
         "decision": decision, "by": by[:80], "note": (note or "").strip()[:400], "role": m["role"], "gate": m.get("gate")}
    with open(os.path.join(_round_dir(project_dir, rev, rnd), "decisions.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(e, ensure_ascii=False) + "\n")
    from .. import practice_learning
    practice_learning.log_event(project_dir, "studio_decision", dict(e, rev=rev, round=int(rnd), title_vi=m["title_vi"]))
    return e


def _approved_ops(res):
    ms = [m for m in res["markups"] if m.get("proposed_patch") and m["status"] == "ACCEPTED_FOR_PATCH"
          and (m.get("human_decision") or {}).get("decision") == "accept"]
    return [op for m in ms for op in m["proposed_patch"].get("operations") or []], ms


def _apply(project_dir, rev, rnd, ms, ops, approved_by, build):
    from .. import dashboard, engine as E
    blocked = dashboard.locked_ops(project_dir, {"operations": ops})
    if blocked:
        bad = {b["index"] for b in blocked}
        ops = [op for i, op in enumerate(ops) if i not in bad]
        if not ops:
            raise ValueError("mọi thao tác đã duyệt đều chạm phần tử đang bị khóa: " + "; ".join(", ".join(b["ids"]) for b in blocked))
    _, nxt = E.latest_and_next_rev(project_dir)
    patch = {"operations": copy.deepcopy(ops), "meta": {
        "reason": f"Họp phối hợp {rev} vòng {rnd}: " + "; ".join(f"{m['id']} {m['title_vi']}" for m in ms)[:600],
        "requested_by": ",".join(sorted({m["role"] for m in ms})), "approved_by": approved_by, "source": "architect_review"}}
    E.patch_and_diff(project_dir, rev, nxt, patch)
    built = False
    if build:
        E.build_full_bim_package(project_dir, rev=nxt)
        built = True
    rec = {"ts": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "to_rev": nxt, "markups": [m["id"] for m in ms],
           "operations": len(ops), "approved_by": approved_by, "built": built,
           "skipped_locked": [{"op": b["op"], "ids": b["ids"]} for b in blocked]}
    with open(os.path.join(_round_dir(project_dir, rev, rnd), "applied.json"), "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=2)
    return rec


def apply_round(project_dir: str, rev: str, rnd: int, build: bool = True) -> dict:
    """Apply only the machine patches a person accepted in this round -> new revision (revision log + learning log)."""
    res = load_round(project_dir, rev, rnd)
    if res.get("applied"):
        raise ValueError(f"vòng này đã áp dụng → {res['applied']['to_rev']}")
    ops, ms = _approved_ops(res)
    if not ops:
        raise ValueError("chưa có patch nào được người duyệt (decision=accept) trong vòng này")
    by = ",".join(sorted({m["human_decision"]["by"] for m in ms}))
    return _apply(project_dir, rev, rnd, ms, ops, by, build)


@recorded("studio", "")
def run_studio(project_dir: str, rev: str = None, apply: bool = None, max_rounds: int = None, build: bool = True) -> dict:
    """One or more rounds. apply=True is the explicit AUTO mode: machine patches are applied without a person's
    accept (recorded as such). The normal path is run -> decide(accept) -> apply_round."""
    from .. import engine as E
    pl, _src = load_pipeline(project_dir)
    loop = pl.get("loop") or {}
    apply = bool(loop.get("auto_apply_machine_patches")) if apply is None else apply
    n_max = int(max_rounds or loop.get("max_rounds") or 1)
    if not rev:
        rev, _ = E.latest_and_next_rev(project_dir)
    rounds = []
    for _ in range(n_max):
        res = run_round(project_dir, rev)
        rounds.append({k: res[k] for k in ("rev", "round", "summary", "dir")})
        ops = res["consolidated_patch"]["operations"]
        if not (apply and ops):
            break
        ms = [m for m in res["markups"] if m["id"] in res["patch_from"]]
        rev = _apply(project_dir, rev, res["round"], ms, ops, "auto (máy, không qua người duyệt)", build)["to_rev"]
    return {"rounds": rounds, "final_rev": rev, "applied": apply}


def list_rounds(project_dir: str) -> list:
    out = []
    root = os.path.join(project_dir, "studio")
    if not os.path.isdir(root):
        return out
    for rev in sorted(os.listdir(root)):
        for d in sorted(os.listdir(os.path.join(root, rev))):
            p = os.path.join(root, rev, d, "markups.json")
            if os.path.isfile(p):
                try:
                    with open(p, encoding="utf-8") as f:
                        r = json.load(f)
                    out.append({"rev": rev, "round": r["round"], "ts": r["ts"], "summary": r["summary"]})
                except (OSError, ValueError, KeyError):
                    continue
    return out
