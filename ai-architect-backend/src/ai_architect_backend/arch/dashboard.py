"""Control dashboard back end (`/studio`): the build flow as steps a person can run, pause and re-run; element locks;
what stands for every planned element in the pictures (real asset or procedural mesh); and which AI model plays
which role.

Everything shown is derived from files on disk (outputs, manifests, reports), never asserted. The flow steps are data
(`arch_libraries/studio/flow_steps.json`, office/project layers like the studio pipeline). Steps only call the
machine functions listed in STEP_FUNCS: no arbitrary code.
"""
import datetime
import glob
import json
import os
import re
import shutil
import time

from . import engine as E
from .. import tunables
from . import flow_contract as FC
from .flow_io import (  # noqa: F401 - re-exported: callers and tests still use dashboard.<name>
    _now,
    _age_s,
    _read_json,
    _write_json)
from .flow_handover import (  # noqa: F401 - re-exported: callers and tests still use dashboard.<name>
    CLEAN_ITEMS,
    _gate_line,
    _COLL_VI,
    render_health,
    assumption_register,
    clean_package)
from .flow_runs import (  # noqa: F401 - re-exported: callers and tests still use dashboard.<name>
    _RUN_ID,
    _runs_dir,
    _new_run_id,
    _step_fingerprint,
    _read_events,
    _prev_fingerprint,
    _pid_alive,
    _run_pid,
    _summarize,
    list_runs,
    run_detail,
    rerun_request,
    _prune_runs)
from .flow_locks import (  # noqa: F401 - re-exported: callers and tests still use dashboard.<name>
    LOCKS_REL,
    _LOCK_KEYS,
    _ID,
    load_locks,
    set_lock,
    op_targets,
    locked_ops,
    drop_locked_ops)
from .. import trace as T
from .. import config as _cfg
from .lib_store import _base_dir, office_dir
from ..pipelines import registry as PR

FLOW_FILE = "flow_steps.json"
HERO_SHOTS = ["01_", "02_", "04_", "05_interior", "06_interior", "10_blue_hour"]



# ================================================================ flow definition (data, layered)
def ARCH():
    """The architecture profile: code that is architecture-only (chat auto-finish, ArchViz graph) names it instead of reading the project's choice."""
    return PR.get("arch")


def _default_rev(project_dir, prof):
    """The version shown when none is asked for: architecture = newest revision that has a design; others = their latest version."""
    return E.latest_and_next_rev(project_dir)[0] if prof.domain == "arch" else (prof.latest(project_dir) or "main")


def _prof(project_dir=None, profile=None):
    """The pipeline profile in force: the one given, else the project's own choice, else architecture (the original default)."""
    return profile or (PR.for_project(project_dir) if project_dir else PR.default())


def load_flow(project_dir: str = None, profile=None) -> tuple:
    """-> (flow, source): <project>/<profile flow file> > <office_dir>/<same> > the profile's shipped base."""
    prof = _prof(project_dir, profile)
    cands = []
    if project_dir:
        cands.append(("project", os.path.join(project_dir, prof.flow_file)))
    od = office_dir()
    if od:
        cands.append(("office", os.path.join(od, prof.flow_file)))
    cands.append(("base", prof.base_steps))
    base_doc = _read_json(cands[-1][1])
    for src, p in cands:
        if os.path.isfile(p):
            d = _read_json(p)
            if isinstance(d, dict):
                return (_inherit_labels(d, base_doc) if src != "base" else d), src
    raise FileNotFoundError(cands[-1][1])


_LABEL_KEYS = ("name_vi", "short_vi", "role", "outputs", "params_help", "ai", "open_url")
_TOP_LABEL_KEYS = ("budget_help", "param_labels", "param_choices", "chat_phases", "chat_auto_finish", "ai_note")


def _advisor_ids():
    """Known advisor ids, or None when the config cannot be read (then only the shape is checked)."""
    try:
        from .. import advisors, config as _c
        cfg = _c.load()
        return set(advisors.BUILTIN) | {a.get("id") for a in cfg.get("advisors") or []} | {""}
    except BaseException:  # noqa: BLE001 - SystemExit from a bad config included
        return None


def _inherit_labels(doc: dict, base: dict) -> dict:
    """A saved flow keeps the person's choices (enabled, pause_before, param values, budget); names, roles, outputs,
    help text and parameters it has never seen come from the base (the saved copy predates them)."""
    by = {s.get("id"): s for s in (base or {}).get("steps") or [] if isinstance(s, dict)}
    if isinstance(doc.get("steps"), list) and by:
        doc["steps"] = [s for s in doc["steps"] if isinstance(s, dict) and s.get("id") in by]
    for s in doc.get("steps") or []:
        b = by.get((s or {}).get("id")) or {}
        for k in _LABEL_KEYS:
            if k not in s and k in b:
                s[k] = b[k]
        if isinstance(b.get("params"), dict):              # a parameter added later (e.g. min_free_ram_gb) gets its default
            s["params"] = {**b["params"], **(s.get("params") or {})}
        if isinstance(b.get("params_help"), dict) and isinstance(s.get("params_help"), dict):
            s["params_help"] = {**b["params_help"], **s["params_help"]}
    for k in _TOP_LABEL_KEYS:
        if k not in doc and (base or {}).get(k):
            doc[k] = base[k]
    return doc


_PARAM_SPEC = {
    "samples": (int, lambda v: 1 <= v <= 4096),
    "mode": (str, lambda v: v in ("hero", "full")),
    "shots": (list, lambda v: all(isinstance(x, str) and re.match(r"^[0-9A-Za-z_]{1,40}$", x) for x in v)),
    "sync_assets": (bool, lambda v: True),
    "run_critic": (bool, lambda v: True),
    "style": (str, lambda v: re.match(r"^[a-z0-9_]{0,60}$", v) is not None),
    "min_free_ram_gb": (int, lambda v: 0 <= v <= 512),
    "apply": (bool, lambda v: True),
    # mechanical pipeline
    "request": (str, lambda v: len(v) <= 4000),
    "bon": (int, lambda v: 1 <= v <= 16),
    "mutation": (bool, lambda v: True),
    "strict": (bool, lambda v: True),
    "formats": (list, lambda v: "bom" in v and all(x in ("bom", "svg", "dxf", "3mf") for x in v)),
    "views": (list, lambda v: bool(v) and all(x in ("hero", "front", "top", "side", "wireframe") for x in v)),
    "res": (str, lambda v: re.match(r"^\d{3,4}x\d{3,4}$", v) is not None),
    "frames": (int, lambda v: 24 <= v <= 1440),
    # ai_architect pipeline
    "tier_id": (str, lambda v: v in ("economy", "saving", "standard", "premium")),
    "auto_fit": (bool, lambda v: True),
    "fast_glb": (bool, lambda v: True),
    "standalone_mode": (bool, lambda v: True),
}


def mem_available_gb():
    """MemAvailable from /proc/meminfo in GB, or None where it cannot be read (Windows)."""
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return round(int(line.split()[1]) / 1048576, 1)
    except (OSError, ValueError):
        return None
    return None


def _ram_guard(p: dict, log, what: str):
    """Refuse to start Blender when free RAM is below the step's min_free_ram_gb: a render that runs the
    machine out of memory gets the user's other programs killed by the OOM killer (seen 2026-12-09)."""
    need = int(p.get("min_free_ram_gb") or 0)
    if not need:
        return
    have = mem_available_gb()
    if have is None:
        log(f"⚠ không đọc được RAM trống trên máy này; bỏ qua kiểm tra trước {what}")
        return
    T.emit("ram_check", need_gb=need, available_gb=have, ok=have >= need)
    if have < need:
        raise RuntimeError(f"RAM trống {have} GB < {need} GB cần cho {what}: đóng bớt chương trình (trình duyệt, IDE) rồi chạy lại, "
                           f"hoặc hạ min_free_ram_gb của bước nếu chắc chắn đủ")
    log(f"RAM trống {have} GB ≥ {need} GB — bắt đầu {what}")


def _disk_guard(pd: str, log, what: str, free_gb=None):
    """Refuse to start a render that writes many large images when the project's disk is nearly full (a half-written run is worse than none)."""
    need = float(tunables.get("arch.archviz.min_free_disk_gb", pd))
    if need <= 0:
        return
    if free_gb is None:
        import shutil
        try:
            free_gb = shutil.disk_usage(pd).free / 1e9
        except OSError:
            log(f"⚠ không đọc được dung lượng đĩa; bỏ qua kiểm tra trước {what}")
            return
    free_gb = round(free_gb, 1)
    T.emit("disk_check", need_gb=need, free_gb=free_gb, ok=free_gb >= need)
    if free_gb < need:
        raise RuntimeError(f"đĩa chỉ còn {free_gb} GB trống < {need:g} GB cần cho {what}: dọn bớt (ảnh render cũ, gói bàn giao cũ) rồi chạy lại")
    log(f"đĩa trống {free_gb} GB ≥ {need:g} GB — bắt đầu {what}")


_BUDGET_SPEC = {"max_usd": 1000, "max_model_calls": 100000, "keep_runs": 1000}


# ---------------------------------------------------------------- the model each step uses (per-step AI settings)
LLM_EFFORTS = ("", "auto", "minimal", "low", "medium", "high", "xhigh", "max")
_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@\-]{0,79}$")


def _ai_roles_of(step_id: str, doc: dict = None) -> dict:
    """{role: {kind, label_vi, ...}} a step declares it uses a model for (flow_steps.json `ai`); the base file is the authority."""
    bases = [_read_json(p.base_steps, {}) or {} for p in PR.all_profiles().values()]           # step ids are unique across profiles
    for d in (*bases, doc or {}):
        for s in d.get("steps") or []:
            if isinstance(s, dict) and s.get("id") == step_id and isinstance(s.get("ai"), list):
                return {a["role"]: a for a in s["ai"] if isinstance(a, dict) and a.get("role")}
    return {}


def validate_llm(step: dict, advisor_ids=None) -> list:
    """A step's own model choice (`llm`: role -> {advisor, model, effort} or {model}). Unknown role / id / value is an error."""
    errs, sid = [], step.get("id")
    llm = step.get("llm")
    if llm in (None, {}):
        return errs
    roles = _ai_roles_of(sid)
    if not isinstance(llm, dict):
        return [f"{sid}: llm phải là object"]
    for role, v in llm.items():
        decl = roles.get(role)
        if not decl:
            errs.append(f"{sid}: bước này không dùng AI cho vai {role!r}")
            continue
        if not isinstance(v, dict):
            errs.append(f"{sid}.{role}: phải là object")
            continue
        allowed = {"advisor", "model", "effort"} if decl.get("kind") == "advisor" else {"model"}
        for k, x in v.items():
            if k not in allowed:
                errs.append(f"{sid}.{role}: khóa {k!r} không được phép")
            elif not isinstance(x, str):
                errs.append(f"{sid}.{role}.{k}: phải là chuỗi")
            elif k == "model" and x and not _MODEL_RE.match(x):
                errs.append(f"{sid}.{role}.model: {x!r} không hợp lệ")
            elif k == "effort" and x not in LLM_EFFORTS:
                errs.append(f"{sid}.{role}.effort: {x!r} không hợp lệ")
            elif k == "advisor" and x and advisor_ids is not None and x not in advisor_ids:
                errs.append(f"{sid}.{role}.advisor: {x!r} không có trong danh sách cố vấn")
    return errs


def llm_overrides(step: dict) -> dict:
    """Settings (for config.override) that make this step's model calls use the step's own choice. The privacy gate
    `ask_external` is never touched: choosing an outside advisor here does not allow it to be called."""
    out = {}
    roles = _ai_roles_of(step.get("id"))
    for role, v in (step.get("llm") or {}).items():
        decl, v = roles.get(role) or {}, (v if isinstance(v, dict) else {})
        if decl.get("kind") == "gateway":
            if v.get("model"):
                out["model"] = v["model"]
        elif decl.get("kind") == "advisor":
            for src, dst in (("advisor", "planner"), ("model", "planner_model"), ("effort", "planner_effort")):
                if v.get(src):
                    out[dst] = v[src]
    return out


def step_ai_options(cfg: dict) -> dict:
    """What the page offers for the per-step model choice, and what 'default' means right now."""
    from .. import advisors
    ids = [a for a in list(advisors.BUILTIN) if a not in ("", "off")] + [a.get("id") for a in cfg.get("advisors") or [] if a.get("id")]
    return {"advisors": ids, "efforts": list(LLM_EFFORTS), "default_planner": cfg.get("planner") or "",
            "default_model": cfg.get("model") or "", "ask_external": bool(cfg.get("ask_external", True))}


def _profile_of_doc(doc, profile=None):
    """The profile a step list belongs to: the one given, else the one that owns its first step id (architecture when none does)."""
    if profile:
        return profile
    for s in (doc or {}).get("steps") or []:
        sid = (s or {}).get("id")
        for p in PR.all_profiles().values():
            if sid in p.funcs():
                return p
    return PR.default()


def validate_flow(doc, profile=None) -> list:
    errs = []
    if not isinstance(doc, dict) or not isinstance(doc.get("steps"), list):
        return ["cần object có danh sách steps"]
    funcs = _profile_of_doc(doc, profile).funcs()
    seen = set()
    for i, s in enumerate(doc["steps"]):
        sid = (s or {}).get("id")
        if sid not in funcs:
            errs.append(f"bước {i}: id {sid!r} không có (chỉ: {', '.join(funcs)})")
            continue
        if sid in seen:
            errs.append(f"bước {sid} lặp lại")
        seen.add(sid)
        for k, v in (s.get("params") or {}).items():
            spec = _PARAM_SPEC.get(k)
            if not spec:
                errs.append(f"{sid}: tham số {k!r} không được phép")
            elif not isinstance(v, spec[0]) or (spec[0] is int and isinstance(v, bool)) or not spec[1](v):
                errs.append(f"{sid}: tham số {k}={v!r} không hợp lệ")
        for k in ("enabled", "pause_before"):
            if k in s and not isinstance(s[k], bool):
                errs.append(f"{sid}: {k} phải là true/false")
        errs += validate_llm(s, _advisor_ids())
    b = doc.get("budget")
    if b is not None:
        if not isinstance(b, dict):
            errs.append("budget phải là object")
        else:
            for k, v in b.items():
                lim = _BUDGET_SPEC.get(k)
                if not lim:
                    errs.append(f"budget: khóa {k!r} không được phép (chỉ: {', '.join(_BUDGET_SPEC)})")
                elif v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= lim):
                    errs.append(f"budget: {k}={v!r} phải trong 0..{lim} (0 hoặc null = không giới hạn)")
    if doc.get("contract") is not None and doc["contract"] not in FC.MODES:
        errs.append(f"contract phải là một trong: {', '.join(FC.MODES)}")
    order = [s["id"] for s in doc["steps"] if s.get("id") in funcs]
    canon = [k for k in funcs if k in order]
    if order != canon:
        errs.append("thứ tự bước phải giữ: " + " → ".join(funcs) + " (bước sau dùng đầu ra của bước trước)")
    return errs


def save_flow(doc: dict, scope: str, project_dir: str = None, profile=None) -> str:
    from .studio.runner import _scoped_path, _write_with_backup
    prof = _profile_of_doc(doc, profile or (PR.for_project(project_dir) if project_dir else None))
    errs = validate_flow(doc, prof)
    if errs:
        raise ValueError("; ".join(errs))
    return _write_with_backup(_scoped_path(scope, project_dir, prof.flow_file), _strip_labels(doc, prof))


def _strip_labels(doc: dict, profile=None) -> dict:
    """Save only what differs from the base for labels/help, so later base wording reaches saved flows."""
    import copy
    base = _read_json(_profile_of_doc(doc, profile).base_steps, {}) or {}
    by = {s.get("id"): s for s in base.get("steps") or [] if isinstance(s, dict)}
    out = copy.deepcopy(doc)
    for s in out.get("steps") or []:
        b = by.get(s.get("id")) or {}
        for k in _LABEL_KEYS:
            if k in s and s[k] == b.get(k):
                del s[k]
    for k in _TOP_LABEL_KEYS:
        if k in out and out[k] == base.get(k):
            out.pop(k, None)
    return out


def reset_flow(scope: str, project_dir: str = None, profile=None):
    ff = _prof(project_dir, profile).flow_file
    path = os.path.join(project_dir, ff) if scope == "project" and project_dir else (
        os.path.join(office_dir() or "", ff) if scope == "office" else "")
    if path and os.path.isfile(path):
        shutil.move(path, path + ".bak-" + datetime.datetime.now().strftime("%Y%m%d%H%M%S"))
        return path
    return None


# ================================================================ step implementations (whitelist)
def _step_interior(pd, rev, p, log):
    from . import interior_studio as ist
    spec, spath = E.load_spec(pd, rev)
    cur = spec.get("interior_studio") if isinstance(spec.get("interior_studio"), dict) else {}
    style = ist.resolve_interior_style(style_hint=p.get("style") or "", spec=spec, request_text=spec.get("name", ""))["id"]
    if cur.get("enabled") and (not p.get("style") or cur.get("style_id") == style):
        return {"style": cur.get("style_id"), "changed": False, "note": "đã áp dụng gói phong cách & nội thất, giữ nguyên"}
    raw = _read_json(spath)
    # Same path as the chat: where the host has no shapely (the app), the patch runs in the arch sandbox. In-process,
    # the stair upgrade skipped raising landings over doors and gate A3 failed (12-09, v036 rev2: 17/18).
    raw = E.apply_patch_with_geometry(raw, {"operations": [{"op": "enable_interior_studio", "style_id": style}]})
    _write_json(spath, raw)
    return {"style": style, "changed": True}


def _step_build(pd, rev, p, log):
    res = E.build_full_bim_package(pd, rev=rev)
    from . import practice_learning
    chk = res.get("checks") or {}
    return {"all_ok": chk.get("all_ok"), "failed": list(practice_learning.gate_failures(chk.get("results")))[:20],
            "estimate_summary": res.get("estimate_summary")}


def _step_render(pd, rev, p, log):
    _ram_guard(p, log, "render nhanh (Blender)")
    res = E.render_architectural_views(pd, rev=rev, samples=int(p.get("samples") or 48))
    return {"renders": len(res.get("renders") or [])}


def _step_archviz(pd, rev, p, log):
    from .archviz import pipeline as avz
    _ram_guard(p, log, "diễn họa (Blender)")
    _disk_guard(pd, log, "diễn họa (Blender)")
    shots = list(p.get("shots") or []) or (HERO_SHOTS if p.get("mode", "hero") == "hero" else None)
    res = avz.run_archviz_studio(project_dir=pd, rev=rev, samples=int(p.get("samples") or 48), sync_assets=bool(p.get("sync_assets", True)),
                                 run_critic=bool(p.get("run_critic", False)), update_viewer_glb=False, shots=shots)
    g = res.get("gates") or {}
    ac = res.get("auto_choices") or {}
    if ac.get("chosen") or ac.get("none"):
        log(f"🪑 mẫu thật: máy tự chọn {len(ac.get('chosen') or [])} loại đồ, {len(ac.get('none') or [])} loại không có mẫu vừa (giữ khối vẽ)"
            + (f", chọn lại {len(ac['redone'])} loại bị render loại" if ac.get("redone") else ""))
    hs = render_health(pd, rev) or {}
    if hs.get("score") is not None:
        log(f"📏 điểm đo ảnh {hs['score']}/100 (công thức cố định: {hs['formula']})")
    return {"auto_choices": {k: len(ac.get(k) or []) for k in ("chosen", "kept", "none", "errors", "redone")},
            "health_score": hs.get("score"),
            "gates": {k: g.get(k) for k in ("passed", "failed", "unknown", "total", "all_ok")},
            "failed": [x.get("gate") for x in (g.get("gates") or []) if x.get("status") == "FAIL"], "shots": shots}


def _step_scorecard(pd, rev, p, log):
    res = E.generate_project_scorecard(pd, rev=rev)
    sc = res.get("scorecard") or {}
    return {"overall_score_100": sc.get("overall_score_100"), "overall_status": sc.get("overall_status"), "current_stage": res.get("current_stage")}


def _step_studio(pd, rev, p, log):
    from .studio import runner
    apply = bool(p.get("apply", False))
    res = runner.run_studio(pd, rev=rev, apply=apply, max_rounds=1, build=apply)
    last = (res.get("rounds") or [{}])[-1]
    return {"round": last.get("round"), "summary": last.get("summary"), "applied_to_rev": res.get("applied_to_rev")}


def _step_requirements(pd, rev, p, log):
    from . import req_matrix
    doc = req_matrix.build(pd, rev)
    if doc.get("error"):
        log("⚠ đối chiếu đề bài: " + doc["error"])
        return {"error": doc["error"]}
    log("📋 đề bài: " + req_matrix.summary_line(doc) + (" (dùng lại bản tách đề đã lưu)" if doc.get("split_cached") else ""))
    for x in doc.get("rows") or []:
        if x["status"] in ("not_met", "conflict"):
            log(f"   ✗ {x['id']} {x['requirement'][:70]} — {x['evidence'][:110]}")
    return {"counts": doc.get("counts"), "rows": len(doc.get("rows") or []), "split_cached": doc.get("split_cached"),
            "not_met": [x["id"] for x in doc.get("rows") or [] if x["status"] in ("not_met", "conflict")]}


def _step_package(pd, rev, p, log):
    res = E.package_handover_zip(pd, rev=rev)
    clean = clean_package(pd, rev)
    log(f"📦 hồ sơ gọn: {os.path.basename(clean['zip'])} ({clean['files']} tệp, {clean['mb']} MB)")
    return {"zip": (res or {}).get("zip_path"), "files": (res or {}).get("files_count"), "clean_zip": clean["zip"], "clean_files": clean["files"]}


from . import flow_pro as _FP  # noqa: E402 - professional-grade steps (site, codecheck, documents, decisions)

# Canonical order (validate_flow keeps it): each step uses the outputs of the ones before it.
from . import edit_stage as _ES  # noqa: E402
from . import data_needs as _DN  # noqa: E402

STEP_FUNCS = {"interior": _step_interior, "site": _FP.step_site, "build": _step_build, "edit": _ES.step, "codecheck": _FP.step_codecheck, "coordination": _FP.step_coordination, "sun": _FP.step_sun, "structure": _FP.step_structure,
              "archviz": _step_archviz, "scorecard": _step_scorecard, "documents": _FP.step_documents, "permit": _FP.step_permit,
              "studio": _step_studio, "requirements": _step_requirements, "decisions": _FP.step_decisions, "package": _step_package}


# ================================================================ status from disk
def _output_info(pd: str, rdir: str, rev: str, rel: str, spec: dict) -> dict:
    if rel == "@studio_round":
        rounds = sorted(glob.glob(os.path.join(pd, "studio", rev, "round_*", "markups.json")))
        p = rounds[-1] if rounds else ""
    elif rel == "@package_zip":
        p = os.path.join(pd, f"Ho_So_Ban_Giao_{rev}_Full.zip")
    else:
        p = os.path.join(rdir, rel)
    if os.path.isdir(p):
        files = [f for f in glob.glob(os.path.join(p, "*")) if os.path.isfile(f)]
        return {"path": rel, "present": bool(files), "mtime": max((os.path.getmtime(f) for f in files), default=None), "count": len(files)}
    ok = bool(p) and os.path.isfile(p)
    return {"path": rel, "present": ok, "mtime": os.path.getmtime(p) if ok else None}


def flow_status(project_dir: str, rev: str = "", profile=None) -> dict:
    prof = _prof(project_dir, profile)
    flow, src = load_flow(project_dir, prof)
    if not rev:
        rev = _default_rev(project_dir, prof)
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))          # a project without revisions/<rev> keeps its files in the project folder itself
    anchor = os.path.join(rdir, prof.anchor) if prof.anchor else ""
    spec = (_read_json(anchor, {}) or {}) if anchor.endswith(".json") else {}
    state = _read_json(os.path.join(rdir, "flow", "state.json"), {}) or {}
    spec_m = os.path.getmtime(anchor) if anchor and os.path.isfile(anchor) else None
    steps, upstream, upstream_src = [], spec_m, prof.anchor
    contract = FC.load(prof.contract)
    proc = _read_json(os.path.join(rdir, "build", "quy_trinh_thiet_ke.json"), {}) or {}
    proc_status = {x.get("id"): x.get("status") for x in proc.get("steps") or []}
    for s in flow["steps"]:
        outs = [_output_info(project_dir, rdir, rev, o, spec) for o in s.get("outputs") or []]
        if s["id"] == "interior":
            ist = spec.get("interior_studio") if isinstance(spec.get("interior_studio"), dict) else {}
            files_ok = bool(ist.get("enabled"))
            newest = None
        else:
            files_ok = bool(outs) and all(o["present"] for o in outs)
            mts = [o["mtime"] for o in outs if o["mtime"]]
            newest = max(mts) if mts else None
        oldest = min((o["mtime"] for o in outs if o["mtime"]), default=None)
        last = (state.get("steps") or {}).get(s["id"]) or {}
        stale_because = None
        if not s.get("enabled", True):
            st = "TẮT"
        elif last.get("status") == "running" and _age_s(last.get("started")) < 6 * 3600 and _pid_alive(_run_pid(rdir, last.get("run_id"), state)):
            st = "ĐANG_CHẠY"
        elif last.get("status") == "running":
            st = "LỖI"                                   # started > 6 h ago and never finished: the process died
            last = dict(last, error="bước bắt đầu lúc %s nhưng tiến trình chạy nó đã mất (bị tắt, hoặc hết RAM bị hệ điều hành giết)" % last.get("started"))
        elif last.get("status") == "error" and (not oldest or (last.get("ended_ts") or 0) > oldest):
            st = "LỖI"
        elif not files_ok:
            st = "CHƯA_CHẠY"
        elif s["id"] != "interior" and upstream and oldest and oldest + 1 < upstream:
            st = "CŨ"
            stale_because = upstream_src
        elif oldest and _DN.step_input_mtime(project_dir, s["id"])[0] and oldest + 1 < _DN.step_input_mtime(project_dir, s["id"])[0]:
            st = "CŨ"                                    # a person changed this step's own input (planning, prices, signers…) after the output was made
            stale_because = _DN.step_input_mtime(project_dir, s["id"])[1]
        else:
            st = "XONG"
        io = FC.io_status(contract, s["id"], project_dir, rev)
        blocked = [{"path": x["path"], "made_by": [m for m in FC.producers_of(contract, x["path"]) if m != s["id"]]}
                   for x in io if x["kind"] == "requires" and not x["present"]]
        serves = [{"id": pid, "status": proc_status.get(pid)} for pid in (contract.get(s["id"]) or {}).get("serves") or []]
        steps.append({**s, "status": st, "outputs_info": outs, "last_run": last,
                      "newest_output": newest, "io": io, "blocked_by": blocked, "serves": serves, "stale_because": stale_because})
        if s.get("enabled", True) and newest and s["id"] not in prof.unchained:
            if newest > (upstream or 0):
                upstream_src = s["id"]
            upstream = max(upstream or 0, newest)
    revs = prof.versions(project_dir)
    return {"rev": rev, "revisions": revs, "flow": flow, "source": src, "steps": steps, "state": state, "profile": prof.brief(),
            "info_state": info_state(rdir, rev, revs) if prof.domain == "arch" else None,
            "errors": validate_flow(flow, prof), "param_spec": {k: v[0].__name__ for k, v in _PARAM_SPEC.items()}}


def info_state(rdir: str, rev: str, revs: list) -> dict:
    """Where this revision stands as information, in the four states of a common data environment (ISO 19650 style):
    WIP (machine work, not yet checked) -> SHARED (technical gates pass) -> PUBLISHED (all required people signed this spec)
    -> ARCHIVE (a newer revision exists). Derived from files only; it names the state, it does not certify compliance."""
    if revs and rev != revs[-1]:
        return {"state": "ARCHIVE", "label": "Lưu trữ", "why": f"đã có bản mới hơn ({revs[-1]}); bản này giữ để truy vết"}
    chk = _read_json(os.path.join(rdir, "build", "check_report.json"), None)
    ap = _read_json(os.path.join(rdir, "approvals.json"), {}) or {}
    if ap.get("is_construction_released") and ap.get("current_spec_sha256"):
        return {"state": "PUBLISHED", "label": "Đã phát hành", "why": "đủ chữ ký người có chứng chỉ cho đúng bản thiết kế hiện tại"}
    if isinstance(chk, dict) and (chk.get("all_ok") or (chk.get("summary") or {}).get("all_ok")):
        return {"state": "SHARED", "label": "Chia sẻ để phối hợp", "why": "các cổng kỹ thuật đều đạt; chờ người duyệt và ký"}
    return {"state": "WIP", "label": "Đang làm", "why": "chưa có báo cáo cổng đạt" if chk is None else "còn cổng kỹ thuật chưa đạt"}


# ================================================================ runner
class Stopped(Exception):
    pass


def run_flow(project_dir: str, rev: str = "", start: str = None, stop_after: str = None, params: dict = None,
             only: list = None, should_stop=None, log=None, by: str = "", rerun_of: str = "", contract: str = None, skip: list = None,
             profile=None) -> dict:
    """Run enabled steps in order from `start` (default: first step) through `stop_after` (default: last).
    A step with pause_before=true stops the run before it (unless it is the step the run starts at).
    `params` = {step_id: {param: value}} overrides for this run only. `only` = run just these step ids; `skip` = leave these
    out (breakpoints still apply, unlike `only`). `contract` overrides the flow's contract mode for this run.
    should_stop() is checked between steps (a running Blender job is not killed). State -> <rev>/flow/state.json."""
    log0 = log or (lambda *_a, **_k: None)
    should_stop = should_stop or (lambda: False)
    prof = _prof(project_dir, profile)
    flow, _src = load_flow(project_dir, prof)
    errs = validate_flow(flow, prof)
    if errs:
        raise ValueError("Luồng không hợp lệ: " + "; ".join(errs))
    if not rev:
        rev = _default_rev(project_dir, prof)
    if not prof.valid_version(rev):
        raise ValueError(f"phiên bản {rev!r} không hợp lệ cho đường ống {prof.id}")
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    if prof.id == "arch" and not os.path.isfile(os.path.join(rdir, "design_spec.json")):
        raise ValueError(f"{rev} chưa có design_spec.json")
    funcs = prof.funcs()
    sp = os.path.join(rdir, "flow", "state.json")
    state = _read_json(sp, {}) or {}
    state.setdefault("steps", {})
    ids = [s["id"] for s in flow["steps"]]
    contract, cmode = FC.load(prof.contract), (contract or flow.get("contract") or "enforce")
    if cmode not in FC.MODES:
        raise ValueError(f"contract phải là một trong: {', '.join(FC.MODES)}")
    if start and start not in ids:
        raise ValueError(f"không có bước {start}")
    if stop_after and stop_after not in ids:
        raise ValueError(f"không có bước {stop_after}")
    for _lab, _lst in (("only", only), ("skip", skip)):
        _bad = [x for x in (_lst or []) if x not in ids]
        if _bad:
            raise ValueError(f"không có bước {', '.join(map(str, _bad))} (--{_lab}); các bước hợp lệ: {', '.join(ids)}")
    i0 = ids.index(start) if start else 0
    i1 = ids.index(stop_after) if stop_after else len(ids) - 1
    ran, outcome, paused_at = [], "done", None
    budget = dict(flow.get("budget") or {})
    run_id = _new_run_id(rdir)
    tr = T.Trace(os.path.join(rdir, "flow", "runs", run_id, "events.jsonl"), budget=budget)
    tr.run_id, tr.rdir = run_id, rdir

    def log(msg):
        log0(msg)
        tr.emit("log", text=str(msg)[:600])

    state["run"] = {"id": run_id, "pid": os.getpid(), "started": _now(), "from": ids[i0], "to": ids[i1], "status": "running"}
    _write_json(sp, state)
    tr.emit("run_start", run_id=run_id, pid=os.getpid(), rev=rev, by=str(by or "")[:80], start=start, stop_after=stop_after, only=only,
            params=params or {}, budget=budget, flow_source=_src, rerun_of=rerun_of or "",
            steps=[{"id": s["id"], "enabled": s.get("enabled", True), "pause_before": bool(s.get("pause_before"))} for s in flow["steps"]])
    ctx = T.active(tr)
    ctx.__enter__()
    try:
        for i in range(i0, i1 + 1):
            s = flow["steps"][i]
            if only and s["id"] not in only:
                continue
            if skip and s["id"] in skip:
                log(f"⏭ bỏ qua {s['id']} (loại khỏi lần chạy này)")
                continue
            if not s.get("enabled", True):
                log(f"⏭ bỏ qua {s['id']} (tắt)")
                continue
            if s.get("pause_before") and ran and not only:
                paused_at, outcome = s["id"], "paused"
                log(f"⏸ dừng trước bước {s['id']} (điểm dừng) — bấm Chạy tiếp để làm tiếp")
                tr.emit("pause", step=s["id"])
                break
            if should_stop():
                outcome = "stopped"
                log("⏹ đã dừng theo yêu cầu")
                tr.emit("stop", step=s["id"])
                break
            p = dict(s.get("params") or {})
            p.update(((params or {}).get(s["id"])) or {})
            t0 = time.time()
            state["steps"][s["id"]] = {"status": "running", "started": _now(), "params": p, "run_id": run_id}
            _write_json(sp, state)
            tr.step = s["id"]
            tr.emit("step_start", params=p)
            log(f"▶ {s['id']}: {s.get('name_vi', '')}")
            try:
                pre = FC.preflight(contract, s["id"], project_dir, rev) if cmode != "off" else {"missing": [], "warnings": []}
                tr.emit("contract_check", phase_kind="pre", mode=cmode, **pre)
                for w in pre["warnings"]:
                    log(f"⚠ {s['id']}: không có {w['path']} (đọc nếu có) — kết quả kém tin hơn")
                if pre["missing"]:
                    msg = FC.describe_missing(s["id"], pre)
                    if cmode == "enforce":
                        raise FC.ContractError(msg)
                    log("⚠ " + msg)
                ov = llm_overrides(s)
                if ov:
                    log("🤖 " + s["id"] + ": dùng mô hình riêng của bước: " + ", ".join(f"{k}={v}" for k, v in ov.items()))
                    tr.emit("llm_override", **{"settings": ov})
                with _cfg.override(ov):
                    res = funcs[s["id"]](project_dir, rev, p, log)
                if not isinstance(res, dict):
                    raise FC.ContractError(f"bước {s['id']} phải trả về dict kết quả, nhận {type(res).__name__}")
                lost = FC.postcheck(contract, s["id"], project_dir, rev) if cmode != "off" else []
                tr.emit("contract_check", phase_kind="post", mode=cmode, missing_outputs=lost)
                if lost:
                    msg = f"bước {s['id']} báo xong nhưng không tạo ra: " + ", ".join(lost)
                    if cmode == "enforce":
                        raise FC.ContractError(msg)
                    log("⚠ " + msg)
            except Exception as e:  # noqa: BLE001
                state["steps"][s["id"]] = {"status": "error", "started": state["steps"][s["id"]]["started"], "ended": _now(), "run_id": run_id,
                                           "ended_ts": time.time(), "seconds": round(time.time() - t0, 1), "params": p, "error": str(e)[:1500]}
                _write_json(sp, state)
                log(f"✖ {s['id']} lỗi: {str(e)[:400]}")
                tr.emit("step_end", status="error", seconds=round(time.time() - t0, 1), error=str(e)[:1500],
                        budget_stop=isinstance(e, T.BudgetExceeded), usage=tr.step_totals.get(s["id"]))
                tr.step = None
                outcome = "error"
                break
            state["steps"][s["id"]] = {"status": "ok", "started": state["steps"][s["id"]]["started"], "ended": _now(), "ended_ts": time.time(),
                                       "seconds": round(time.time() - t0, 1), "params": p, "result": res, "run_id": run_id}
            _write_json(sp, state)
            fp = _step_fingerprint(project_dir, rdir, rev, s)
            tr.emit("step_end", status="ok", seconds=round(time.time() - t0, 1), result=res, outputs=fp,
                    outputs_diff=T.diff_outputs(_prev_fingerprint(rdir, s["id"], run_id), fp), usage=tr.step_totals.get(s["id"]))
            tr.step = None
            ran.append(s["id"])
            log(f"✔ {s['id']} xong ({round(time.time() - t0)} s)")
    finally:
        ctx.__exit__(None, None, None)
        state["run"].update({"ended": _now(), "status": outcome, "ran": ran, "paused_before": paused_at})
        _write_json(sp, state)
        tr.step = None
        tr.emit("run_end", outcome=outcome, ran=ran, paused_before=paused_at, totals=dict(tr.totals))
        _write_json(os.path.join(rdir, "flow", "runs", run_id, "summary.json"), _summarize(_read_events(rdir, run_id)))
        _prune_runs(rdir, int(budget.get("keep_runs") or 100))
    return {"rev": rev, "ran": ran, "outcome": outcome, "paused_before": paused_at, "run_id": run_id, "totals": dict(tr.totals)}


def element_index(project_dir: str, rev: str) -> list:
    """Lockable elements of a revision: id, kind (collection), storey, label."""
    spec = _read_json(os.path.join(E.rev_dir(project_dir, rev), "design_spec.json"), {}) or {}
    out = []
    for coll in ("storeys", "spaces", "walls", "openings", "stairs", "fixtures", "facade_elements", "interior_elements", "columns", "beams", "slabs", "railings", "landscape_elements"):
        for it in spec.get(coll) or []:
            if isinstance(it, dict) and it.get("id"):
                out.append({"id": it["id"], "kind": coll, "storey_id": it.get("storey_id") or (it["id"] if coll == "storeys" else ""),
                            "label": it.get("name") or it.get("sku") or it.get("kind") or ""})
    return out


# ================================================================ furniture / vegetation slots
def asset_slots(project_dir: str, rev: str = "", cfg: dict = None) -> dict:
    """What stands for every planned element in the pictures, from the last ArchViz scene manifest of this revision."""
    from .archviz import asset_search, registry
    from .lib_store import load_catalog
    if not rev:
        rev, _ = E.latest_and_next_rev(project_dir)
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    spec = _read_json(os.path.join(rdir, "design_spec.json"), {}) or {}
    man_p = os.path.join(rdir, "archviz", "scene", "scene_manifest.json")
    man = _read_json(man_p, None)
    rules = asset_search.load_rules()
    choices = asset_search.load_choices(project_dir)
    cat = load_catalog().get("items") or {}
    reg = registry.load_approved_registry(cfg, allow_redistribution_only=False)
    spaces = {s["id"]: s.get("name") or s["id"] for s in spec.get("spaces") or []}

    def _thumb(aid):
        r = reg.get(aid) or {}
        return (r.get("meta") or {}).get("thumbnail_url") or (asset_search._known_thumb(r) if r else "")

    by_parent = {}
    for r in ((man or {}).get("resolved_group_replacements") or []):
        by_parent.setdefault(r.get("parent_element_id"), []).append(r)
    fixtures = []
    for fx in spec.get("fixtures") or []:
        fid, sku = fx["id"], str(fx.get("sku") or "")
        item = cat.get(sku) or {}
        groups = by_parent.get(fid) or []
        whole = [g for g in groups if g.get("rule_id") == "user_choice"]
        parts = [g for g in groups if g.get("rule_id") != "user_choice"]
        n_rep = sum(1 for g in parts if g.get("status") == "REPLACED")
        if man is None:
            status = "CHƯA_DỰNG_CẢNH"
        elif whole and whole[0].get("status") == "REPLACED":
            status = "MẪU_THẬT"
        elif whole:
            status = "MẪU_KHÔNG_VỪA"
        elif n_rep:
            status = "MỘT_PHẦN"
        else:
            status = "KHỐI_VẼ"
        ck, ch = asset_search.choice_for(choices, element_id=fid, sku=sku)
        fixtures.append({
            "id": fid, "sku": sku, "name": item.get("name") or sku, "catalog_category": item.get("category"),
            "bbox_mm": item.get("bbox_mm"), "storey_id": fx.get("storey_id"), "space_id": fx.get("space_id"),
            "space_name": spaces.get(fx.get("space_id"), fx.get("space_id")), "rot_deg": fx.get("rot_deg"),
            "search_category": asset_search.category_for_sku(sku, rules), "status": status,
            "parts_replaced": n_rep, "parts_kept": sum(1 for g in parts if g.get("status") != "REPLACED"),
            "parts": [{"rule_id": g.get("rule_id"), "status": g.get("status"), "asset_id": g.get("asset_id"), "reason": g.get("reason")} for g in parts][:12],
            "stand_in": ({"status": whole[0].get("status"), "asset_id": whole[0].get("asset_id") or ((ch or {}).get("asset_id")),
                          "reason": whole[0].get("reason"), "footprint_ratio": whole[0].get("footprint_ratio")} if whole else None),
            "choice": ({"key": ck, **ch, "thumbnail_url": _thumb(ch.get("asset_id"))} if ch else None),
        })
    dressing = []
    for pl in (man or {}).get("placements") or []:
        ck, ch = asset_search.choice_for(choices, object_id=pl["object_id"])
        dressing.append({"object_id": pl["object_id"], "asset_id": pl.get("asset_id"), "category": (reg.get(pl.get("asset_id")) or {}).get("category"),
                         "role": pl.get("role"), "relation": pl.get("relation"), "parent_element_id": pl.get("parent_element_id"),
                         "space_id": pl.get("space_id"), "space_name": spaces.get(pl.get("space_id"), pl.get("space_id")),
                         "height_m": pl.get("target_height_m"), "thumbnail_url": _thumb(pl.get("asset_id")),
                         "choice": ({"key": ck, **ch} if ch else None)})
    removed = [c for c in ((man or {}).get("applied_choices") or []) if c.get("action") == "removed"]
    for c in removed:
        dressing.append({"object_id": c["object_id"], "asset_id": None, "status": "ĐÃ_GỠ", "choice": {"key": c["key"], "remove": True, "by": c.get("by")}})
    placeholders = [{"category": c.get("category"), "status": c.get("status"), "asset_id": c.get("asset_id"), "slot": c.get("slot"),
                     "reason": c.get("reason"), "count": c.get("count")} for c in ((man or {}).get("resolved_placeholders") or [])]
    gaps = _read_json(os.path.join(rdir, "archviz", "reports", "asset_gaps.json"), {}) or {}
    finals = sorted(os.path.basename(p) for p in glob.glob(os.path.join(rdir, "archviz", "renders", "final", "*.png")))
    summ = {}
    for f in fixtures:
        summ[f["status"]] = summ.get(f["status"], 0) + 1
    return {"rev": rev, "has_scene": man is not None, "scene_manifest_mtime": os.path.getmtime(man_p) if man is not None else None,
            "choices_mtime": os.path.getmtime(os.path.join(project_dir, asset_search.CHOICES_REL)) if os.path.isfile(os.path.join(project_dir, asset_search.CHOICES_REL)) else None,
            "fixtures": fixtures, "dressing": dressing, "placeholders": placeholders, "gaps": gaps.get("rows") or [],
            "summary": {"fixtures": summ, "dressing": len([d for d in dressing if d.get("asset_id")]), "placeholders": len(placeholders)},
            "shots": finals, "categories": sorted(k for k in (rules.get("category_terms") or {}) if not k.startswith("_")),
            "choices": (choices.get("choices") or {})}


# ================================================================ AI roles
ROLE_KEYS = {"planner": str, "planner_model": str, "planner_effort": str, "worker": str, "worker_model": str, "worker_effort": str,
             "mech_route": str, "mech_agent_edit": bool, "mech_edit_budget_usd": float, "mech_budget_usd": float, "ask_external": bool}


def ai_roles(cfg: dict, project_dir: str = "", rev: str = "") -> dict:
    from .. import advisors
    choices = list(advisors.BUILTIN) + [a.get("id") for a in cfg.get("advisors") or [] if a.get("id")]
    try:
        ext = advisors.resolve_external_reviewer(cfg, cfg.get("planner") or "", confirm_external=False)
    except Exception:  # noqa: BLE001
        ext = ("", "", "", False, "")
    usage = {}
    if project_dir:
        if not rev:
            try:
                rev, _ = E.latest_and_next_rev(project_dir)
            except Exception:  # noqa: BLE001
                rev = ""
        if rev:
            usage = _read_json(os.path.join(E.rev_dir(project_dir, rev), "archviz", "reports", "usage.json"), {}) or {}
    roles = [
        {"id": "advisor", "flow": "Cơ khí + kiến trúc", "name_vi": "Cố vấn: lập kế hoạch, viết phép kiểm, sửa lỗi, phản biện độc lập",
         "keys": ["planner", "planner_model", "planner_effort"], "llm": True},
        {"id": "worker", "flow": "Cơ khí + kiến trúc", "name_vi": "Thợ: viết code từng chi tiết (cơ khí), dịch đề bài → DesignSpec (kiến trúc)",
         "keys": ["worker", "worker_model", "worker_effort"], "llm": True},
        {"id": "route", "flow": "Cơ khí", "name_vi": "Đường đi: advisor = cố vấn lập kế hoạch mọi thiết kế; auto = thiết kế đơn giản để Qwen tự lập",
         "keys": ["mech_route", "mech_budget_usd"], "llm": False},
        {"id": "edit_agent", "flow": "Cơ khí", "name_vi": "Agent sửa tự do (Claude Code, chỉ công cụ CAD)", "keys": ["mech_agent_edit", "mech_edit_budget_usd"], "llm": True},
        {"id": "art_director", "flow": "Diễn họa", "name_vi": "A02 ArtDirector + A05 SlotCurator + A04 MaterialDesigner (Qwen cổng mặc định)",
         "keys": [], "fixed_model": cfg.get("model") or "(model mặc định của gateway)", "llm": True},
        {"id": "critic", "flow": "Diễn họa", "name_vi": "A10 VisualCritic: chấm ảnh 100 điểm (mô hình ngoài, theo cố vấn / danh sách cố vấn)",
         "keys": ["ask_external"], "resolved": ext[4] or "(chưa có cố vấn ngoài được phép — sẽ bỏ qua chấm ảnh)", "llm": True},
        {"id": "scene_rules", "flow": "Diễn họa", "name_vi": "A05 SceneComposer + A06 HumanLandscape (quy tắc, không gọi AI)", "keys": [], "llm": False},
        {"id": "studio_roles", "flow": "Họp bộ môn", "name_vi": "8 vai máy trong họp phối hợp (quy tắc + công cụ trắng, không gọi AI)", "keys": [], "llm": False},
    ]
    return {"roles": roles, "values": {k: cfg.get(k) for k in ROLE_KEYS}, "planner_choices": choices,
            "worker_choices": ["qwen", "nothink", "think", "codex", "agy"] + [a.get("id") for a in cfg.get("advisors") or [] if a.get("id")],
            "efforts": ["", "low", "medium", "high", "xhigh", "max", "think", "nothink"], "usage": usage, "rev": rev}


def save_ai_roles(values: dict, cfg: dict) -> dict:
    """Validate a subset of settings (the role → model choices) and merge them into the user config file."""
    from .. import advisors, config
    clean = {}
    planners = set(advisors.BUILTIN) | {a.get("id") for a in cfg.get("advisors") or []}
    workers = {"qwen", "nothink", "think", "codex", "agy"} | {a.get("id") for a in cfg.get("advisors") or []}
    for k, v in (values or {}).items():
        t = ROLE_KEYS.get(k)
        if t is None:
            raise ValueError(f"không sửa được khoá {k} ở đây")
        if t is bool:
            if not isinstance(v, bool):
                raise ValueError(f"{k} phải là true/false")
        elif t is float:
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise ValueError(f"{k} phải là số") from None
            if not 0 <= v <= 500:
                raise ValueError(f"{k} ngoài khoảng 0..500")
        else:
            v = str(v or "").strip()
            if k == "planner" and v not in planners:
                raise ValueError("cố vấn không có trong danh sách")
            if k == "worker" and v not in workers:
                raise ValueError("thợ không có trong danh sách")
            if k == "mech_route" and v not in ("advisor", "auto"):
                raise ValueError("mech_route phải là advisor hoặc auto")
            if k.endswith("_effort") and v not in ("", "auto", "minimal", "low", "medium", "high", "xhigh", "max", "think", "nothink"):
                raise ValueError(f"{k} không hợp lệ")
            if k.endswith("_model") and v and not re.match(r"^[A-Za-z0-9][A-Za-z0-9._:/@\-]{0,79}$", v):
                raise ValueError(f"{k} không hợp lệ")
        clean[k] = v
    path = config.user_config_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cur = _read_json(path, {}) or {}
    if os.path.isfile(path):
        shutil.copy2(path, path + ".bak-roles")
    cur.update(clean)
    _write_json(path, cur)
    return clean
