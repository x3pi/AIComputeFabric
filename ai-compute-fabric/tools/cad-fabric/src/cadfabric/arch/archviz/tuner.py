"""Phase C scene tuner: G12 issues -> data knobs -> measured candidates -> proposal -> human approval -> revision.

Every knob and candidate value is data (archviz_rules.scene_tuning, typology recipe / office overridable). The tuner
only renders the shots that G12 measures, keeps a candidate only when it lowers the targeted item's badness without
pushing any other measured item up by more than `regress_tolerance`, and writes a proposal. Nothing reaches a
project until someone approves it (`arch tune --approve-to-rev`), which creates a normal traced revision."""
import copy
import json
import os
import shutil
import tempfile

from . import director, qa


def _code(key: str) -> str:
    """'frame_sky@01_x.png' -> 'frame_sky' ; 'scene_color:CURTAIN@01_x.png' -> 'scene_color:CURTAIN'."""
    return key.split("@", 1)[0]


def metrics_from_result(res: dict) -> dict:
    g = res.get("scene_g12") or {}
    out = {}
    for r in list(g.get("frame") or []) + list(g.get("scene_colors") or []):
        if r.get("class") or r.get("zone_id"):
            out[qa.g12_item_key(r)] = {"badness": qa.g12_item_badness(r), "row": r}
    return out


def substitute(obj, variables: dict):
    """Replace '{name}' string values (whole string) with variables[name] (e.g. '{albedo_hex}' -> the zone target)."""
    if isinstance(obj, dict):
        return {k: substitute(v, variables) for k, v in obj.items()}
    if isinstance(obj, list):
        return [substitute(v, variables) for v in obj]
    if isinstance(obj, str) and obj.startswith("{") and obj.endswith("}") and obj[1:-1] in variables:
        return variables[obj[1:-1]]
    return obj


def choose(current: dict, trials: list, key: str, tol: float, eps: float = 0.05):
    """Best trial for `key`: lowest badness on `key`, strictly better than now, and no other item worse by > tol."""
    best = None
    cur_b = current[key]["badness"]
    for t in trials:
        m = t["metrics"]
        if key not in m:
            continue
        tb = m[key]["badness"]
        worse = [k for k, v in current.items() if k != key and (m.get(k) or {"badness": 99.0})["badness"] > v["badness"] + tol]
        t["regressions"] = worse
        if tb < cur_b - eps and not worse and (best is None or tb < best["metrics"][key]["badness"]):
            best = t
    return best


def _shots_of(checks: dict) -> list:
    s = set((checks.get("frame") or {}).keys())
    for z in checks.get("color_zones") or []:
        s.update(z.get("shots") or ["01_"])
    return sorted(s)


def tune_scene(project_dir: str, rev: str, samples: int = 24, max_candidates: int = None, runner=None, log=print) -> dict:
    from . import pipeline
    with open(os.path.join(project_dir, "revisions", rev, "design_spec.json"), encoding="utf-8") as f:
        spec = json.load(f)
    av = director.load_archviz_rules(spec)
    checks, tun = av.get("scene_checks") or {}, av.get("scene_tuning") or {}
    shots = _shots_of(checks)
    tol = float(tun.get("regress_tolerance", 0.5))
    maxc = int(max_candidates or tun.get("max_candidates_per_issue", 4))
    out_dir = os.path.join(project_dir, "revisions", rev, "archviz", "tuning")
    os.makedirs(out_dir, exist_ok=True)
    final_dir = os.path.join(project_dir, "revisions", rev, "archviz", "renders", "final")

    def _run(ovr: dict) -> dict:
        if runner is not None:
            return runner(ovr)
        tmp_zip = os.path.join(tempfile.gettempdir(), f"cf-tune-{os.getpid()}.zip")
        try:
            return pipeline.run_archviz_studio(project_dir, rev=rev, samples=samples, sync_assets=False, run_critic=False,
                                               update_viewer_glb=False, out_zip=tmp_zip, shots=shots, photoreal=False,
                                               rules_override=dict(copy.deepcopy(ovr), auto_repair={"enabled": False}))
        finally:
            if os.path.isfile(tmp_zip):
                os.remove(tmp_zip)

    def _keep(tag: str):
        d = os.path.join(out_dir, tag)
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d, exist_ok=True)
        if os.path.isdir(final_dir):
            for fn in os.listdir(final_dir):
                if any(fn.startswith(s) for s in shots):
                    shutil.copy2(os.path.join(final_dir, fn), os.path.join(d, fn))
        return d

    base = metrics_from_result(_run({}))
    before_dir = _keep("before") if runner is None else None
    cur, accepted, log_rows = dict(base), {}, []
    issues = sorted((k for k, v in base.items() if v["badness"] > 0 and _code(k) in (tun.get("issues") or {})),
                    key=lambda k: -base[k]["badness"])
    untunable = sorted(k for k, v in base.items() if v["badness"] > 0 and _code(k) not in (tun.get("issues") or {}))
    log(f"[tune] {len(issues)} mục tự chỉnh được, {len(untunable)} mục không có núm: {untunable}")
    for key in issues:
        if cur[key]["badness"] <= 0:
            continue
        spec_i = tun["issues"][_code(key)]
        row = cur[key]["row"]
        vars_ = {"albedo_hex": row.get("albedo_hex") or ""}
        trials = []
        for ci, cand in enumerate((spec_i.get("candidates") or [])[:maxc]):
            ovr = director._deep_merge_rules(accepted, substitute(cand, vars_))
            m = metrics_from_result(_run(ovr))
            trials.append({"candidate": ci, "override": ovr, "metrics": m})
            log(f"[tune] {key} ứng viên {ci}: {m.get(key, {}).get('badness')} (trước {cur[key]['badness']})")
        best = choose(cur, trials, key, tol)
        log_rows.append({"item": key, "before": cur[key]["badness"],
                         "trials": [{"candidate": t["candidate"], "badness": (t["metrics"].get(key) or {}).get("badness"),
                                     "regressions": t.get("regressions")} for t in trials],
                         "accepted_candidate": best["candidate"] if best else None})
        if best:
            accepted, cur = best["override"], best["metrics"]
    after_dir = None
    if runner is None:
        cur = metrics_from_result(_run(accepted)) if accepted else cur
        after_dir = _keep("after")
    prop = {
        "project": os.path.basename(os.path.abspath(project_dir)), "rev": rev, "shots": shots,
        "baseline": {k: {"badness": v["badness"], "row": v["row"]} for k, v in base.items()},
        "final": {k: {"badness": v["badness"], "row": v["row"]} for k, v in cur.items()},
        "accepted_override": accepted, "log": log_rows, "untunable": untunable,
        "total_badness_before": round(sum(v["badness"] for v in base.values()), 3),
        "total_badness_after": round(sum(v["badness"] for v in cur.values()), 3),
        "status": "PENDING_APPROVAL" if accepted else "NO_CHANGE",
        "evidence": {"before_dir": before_dir, "after_dir": after_dir},
    }
    if runner is None and before_dir and after_dir:
        for s in shots:
            fn = next((x for x in sorted(os.listdir(after_dir)) if x.startswith(s)), None)
            if fn:
                prop["evidence"].setdefault("sheets", []).append(
                    qa.build_before_after_contact_sheet_pair(os.path.join(before_dir, fn), os.path.join(after_dir, fn),
                                                             os.path.join(out_dir, f"tune_ab_{os.path.splitext(fn)[0]}.jpg")))
    with open(os.path.join(out_dir, "proposal.json"), "w", encoding="utf-8") as f:
        json.dump(prop, f, ensure_ascii=False, indent=2)
    prop["proposal_path"] = os.path.join(out_dir, "proposal.json")
    return prop


def approval_patch(prop: dict) -> dict:
    """Spec patch for an approved proposal: archviz part -> spec.archviz_overrides, scene part -> spec.scene_overrides."""
    ovr = copy.deepcopy(prop.get("accepted_override") or {})
    scene = ovr.pop("scene_build_rules", None) or {}
    return {"operations": [{"op": "merge_render_overrides", "archviz_overrides": ovr, "scene_overrides": scene}],
            "meta": {"reason": f"Duyệt đề xuất chỉnh cảnh (G12): tổng lệch {prop.get('total_badness_before')} -> {prop.get('total_badness_after')}",
                     "source": "scene_tuner"}}
