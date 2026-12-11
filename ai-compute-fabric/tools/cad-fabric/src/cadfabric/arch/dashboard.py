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
from .. import trace as T
from .. import config as _cfg
from .lib_store import _base_dir, office_dir

FLOW_FILE = "flow_steps.json"
HERO_SHOTS = ["01_", "02_", "04_", "05_interior", "06_interior", "10_blue_hour"]


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _age_s(iso: str) -> float:
    try:
        return (datetime.datetime.now(datetime.timezone.utc) - datetime.datetime.fromisoformat(str(iso))).total_seconds()
    except (TypeError, ValueError):
        return 1e9


def _read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write_json(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


# ================================================================ flow definition (data, layered)
def load_flow(project_dir: str = None) -> tuple:
    """-> (flow, source): <project>/flow_steps.json > <office_dir>/flow_steps.json > base."""
    cands = []
    if project_dir:
        cands.append(("project", os.path.join(project_dir, FLOW_FILE)))
    od = office_dir()
    if od:
        cands.append(("office", os.path.join(od, FLOW_FILE)))
    cands.append(("base", os.path.join(_base_dir(), "studio", FLOW_FILE)))
    base_doc = _read_json(cands[-1][1])
    for src, p in cands:
        if os.path.isfile(p):
            d = _read_json(p)
            if isinstance(d, dict):
                return (_inherit_labels(d, base_doc) if src != "base" else d), src
    raise FileNotFoundError(cands[-1][1])


_LABEL_KEYS = ("name_vi", "short_vi", "role", "outputs", "params_help", "ai")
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


_BUDGET_SPEC = {"max_usd": 1000, "max_model_calls": 100000, "keep_runs": 1000}


# ---------------------------------------------------------------- the model each step uses (per-step AI settings)
LLM_EFFORTS = ("", "auto", "minimal", "low", "medium", "high", "xhigh", "max")
_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@\-]{0,79}$")


def _ai_roles_of(step_id: str, doc: dict = None) -> dict:
    """{role: {kind, label_vi, ...}} a step declares it uses a model for (flow_steps.json `ai`); the base file is the authority."""
    base = _read_json(os.path.join(_base_dir(), "studio", FLOW_FILE), {}) or {}
    for d in (base, doc or {}):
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


def validate_flow(doc) -> list:
    errs = []
    if not isinstance(doc, dict) or not isinstance(doc.get("steps"), list):
        return ["cần object có danh sách steps"]
    seen = set()
    for i, s in enumerate(doc["steps"]):
        sid = (s or {}).get("id")
        if sid not in STEP_FUNCS:
            errs.append(f"bước {i}: id {sid!r} không có (chỉ: {', '.join(STEP_FUNCS)})")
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
    order = [s["id"] for s in doc["steps"] if s.get("id") in STEP_FUNCS]
    canon = [k for k in STEP_FUNCS if k in order]
    if order != canon:
        errs.append("thứ tự bước phải giữ: " + " → ".join(STEP_FUNCS) + " (bước sau dùng đầu ra của bước trước)")
    return errs


def save_flow(doc: dict, scope: str, project_dir: str = None) -> str:
    from .studio.runner import _scoped_path, _write_with_backup
    errs = validate_flow(doc)
    if errs:
        raise ValueError("; ".join(errs))
    return _write_with_backup(_scoped_path(scope, project_dir, FLOW_FILE), _strip_labels(doc))


def _strip_labels(doc: dict) -> dict:
    """Save only what differs from the base for labels/help, so later base wording reaches saved flows."""
    import copy
    base = _read_json(os.path.join(_base_dir(), "studio", FLOW_FILE), {}) or {}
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


def reset_flow(scope: str, project_dir: str = None):
    path = os.path.join(project_dir, FLOW_FILE) if scope == "project" and project_dir else (
        os.path.join(office_dir() or "", FLOW_FILE) if scope == "office" else "")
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
        return {"style": cur.get("style_id"), "changed": False, "note": "gói nội thất đã bật, giữ nguyên"}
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
    res = runner.run_studio(pd, rev=rev, apply=False, max_rounds=1, build=False)
    last = (res.get("rounds") or [{}])[-1]
    return {"round": last.get("round"), "summary": last.get("summary")}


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


# What a reader of the design gets: the newest drawings, cost, BIM model and FINAL renders only. No quick check renders,
# no intermediate passes, no Blender/web working files. (12-09: the full zips mixed in 8 old block renders and 360 MB of
# working files.) Sources are files of this revision; missing ones are skipped and listed in the readme.
CLEAN_ITEMS = [
    ("drawings/Ho_So_Ban_Ve_Kien_Truc_A3.pdf", "01_Ban_Ve/Ban_Ve_Kien_Truc_A3.pdf"),
    ("drawings/*.dxf", "02_Ban_Ve_AutoCAD_DXF/"),
    ("cost/boq.xlsx", "03_Du_Toan/Du_Toan_BOQ.xlsx"),
    ("cost/estimate.pdf", "03_Du_Toan/Du_Toan_Tom_Tat.pdf"),
    ("cost/bom_procurement.csv", "03_Du_Toan/Danh_Muc_Vat_Tu_Mua_Sam.csv"),
    ("archviz/renders/final/*.png", "04_Anh_Phoi_Canh/"),
    ("archviz/panorama/*", "04_Anh_Phoi_Canh/360/"),
    ("archviz/video/*.mp4", "04_Anh_Phoi_Canh/Video/"),
    ("build/design.ifc", "05_Mo_Hinh_BIM/Mo_Hinh_BIM.ifc"),
    ("build/Bao_Cao_Tham_Dinh_8_Buoc_Kien_Truc.md", "06_Bao_Cao/Bao_Cao_Tham_Dinh_8_Buoc.md"),
    ("archviz/reports/qa_report.md", "06_Bao_Cao/Kiem_Tra_Chat_Luong_Anh.md"),
    ("archviz/reports/So_Thieu_Mau_3D.md", "06_Bao_Cao/Danh_Sach_Mon_Con_Thieu_Mau_3D.md"),
    ("archviz/assets/THIRD_PARTY_LICENSES.md", "06_Bao_Cao/Giay_Phep_Mau_3D.md"),
]


def _gate_line(path: str, label: str) -> str:
    d = _read_json(path, None)
    if not isinstance(d, dict):
        return f"  - {label}: chưa chạy"
    g = d.get("gates") if isinstance(d.get("gates"), dict) else d
    passed, total = g.get("passed"), g.get("total")
    bad = [x.get("gate") for x in (g.get("results") or g.get("gates") or []) if isinstance(x, dict)
           and (x.get("ok") is False or x.get("status") == "FAIL")]
    return f"  - {label}: {passed}/{total} cổng đạt" + (f" — KHÔNG ĐẠT: {', '.join(map(str, bad))}" if bad else "")


_COLL_VI = {"columns": "cột", "beams": "dầm", "footings": "móng", "slabs": "sàn", "spaces": "phòng/sân", "walls": "tường",
            "openings": "cửa", "stairs": "cầu thang", "mep_runs": "ống nước", "mep_fittings": "phụ kiện ống", "elec_runs": "tuyến điện",
            "elec_devices": "thiết bị điện", "elec_panels": "tủ điện", "subsystem_devices": "thiết bị hệ phụ", "subsystem_runs": "tuyến hệ phụ",
            "facade_elements": "chi tiết mặt tiền", "interior_elements": "chi tiết nội thất", "mep_shafts": "hộp kỹ thuật"}


def render_health(project_dir: str, rev: str) -> dict | None:
    """The fixed-formula render score of this revision: the one in its QA report, else computed now from that report."""
    from .archviz import director, health
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    qa = _read_json(os.path.join(rdir, "archviz", "reports", "qa_report.json"), None)
    if not qa:
        return None
    if (qa.get("health_score") or {}).get("score") is not None:
        return qa["health_score"]
    try:
        return health.score(qa, asset_slots(project_dir, rev).get("fixtures"), director.load_archviz_rules({}))
    except Exception:  # noqa: BLE001
        return None


def assumption_register(project_dir: str, rev: str) -> str:
    """'Giả định & chưa kiểm' page: what came from the brief, what the machine laid out or assumed, what is missing,
    estimates and what was not checked. Everything is read from this revision's own files."""
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    spec = _read_json(os.path.join(rdir, "design_spec.json"), {}) or {}
    reg = [r for r in spec.get("epistemic_registry") or [] if isinstance(r, dict)]
    by = lambda st: [r for r in reg if r.get("status") == st]  # noqa: E731
    counts = {}
    for k, v in spec.items():
        if k != "epistemic_registry" and isinstance(v, list) and v and isinstance(v[0], dict) and "status" in v[0]:
            for x in v:
                counts.setdefault(k, {}).setdefault(str(x.get("status")), 0)
                counts[k][str(x.get("status"))] += 1
    L = [f"GIẢ ĐỊNH & CHƯA KIỂM — {spec.get('name') or os.path.basename(os.path.abspath(project_dir))} (bản {rev})",
         "Đọc trang này trước khi dùng bất kỳ con số nào trong hồ sơ. Mọi dòng dưới đây đọc từ dữ liệu của chính bản này.", "",
         "A. LẤY TỪ ĐỀ BÀI"]
    L += [f"  - {r.get('note')}" for r in by("USER_CONFIRMED")] or ["  - (không có mục nào ghi là lấy từ đề bài)"]
    rm = _read_json(os.path.join(rdir, "reports", "requirement_matrix.json"), {}) or {}
    if rm.get("site_assumed"):
        L += ["", "A2. DỮ KIỆN KHU ĐẤT ĐỀ BÀI KHÔNG NÓI — MÁY TỰ ĐẶT, CẦN XÁC NHẬN"]
        L += [f"  - {a['label']}: {a['evidence']}" for a in rm["site_assumed"]]
        if spec.get("site", {}).get("status") == "USER_CONFIRMED":
            L.append("  - Nhãn 'USER_CONFIRMED' của khu đất trong mô hình chỉ đúng với các số đề bài có ghi, không đúng với các mục trên.")
    if rm.get("conflicts"):
        L += ["", "A3. XUNG ĐỘT YÊU CẦU — KHÔNG TỰ GIẢI QUYẾT, CẦN NGƯỜI QUYẾT"]
        L += [f"  - {', '.join(c['rows'])}: {c['why']} ({c['by']})" for c in rm["conflicts"]]
    n_sp = len(spec.get("spaces") or [])
    st_style = ((spec.get("interior_studio") or {}).get("style_id"))
    L += ["", "B. MÁY TỰ XẾP — CHƯA CÓ NGƯỜI DUYỆT",
          f"  - Chia phòng: {n_sp} phòng/sân do máy xếp từ đề bài. Nhãn 'USER_CONFIRMED' trên sàn/phòng chỉ có nghĩa kích thước"
          " khu đất lấy từ đề bài; cách chia phòng chưa ai duyệt."]
    if st_style:
        L.append(f"  - Phong cách nội thất: {st_style} (máy chọn theo loại công trình và tên dự án).")
    L += ["", "C. GIẢ ĐỊNH — CẦN KỸ SƯ KIỂM"]
    L += [f"  - {r.get('note')}" for r in by("ASSUMED")] or ["  - (không có)"]
    assumed = [f"{_COLL_VI.get(k, k)} {c['ASSUMED']}" for k, c in sorted(counts.items()) if c.get("ASSUMED")]
    if assumed:
        L.append("  - Số phần tử mang nhãn giả định: " + ", ".join(assumed) + ".")
    L += ["", "D. CÒN THIẾU"]
    L += [f"  - {r.get('note')}" for r in by("MISSING")] or ["  - (không có mục nào ghi là thiếu)"]
    miss = [f"{_COLL_VI.get(k, k)} {c['MISSING']}" for k, c in sorted(counts.items()) if c.get("MISSING")]
    if miss:
        L.append("  - Phần tử ghi là thiếu: " + ", ".join(miss) + ".")
    L += ["", "E. ƯỚC LƯỢNG", "  - Dự toán là sơ bộ: đơn giá lấy từ thư viện giá, chưa được duyệt chính thức."]
    h = render_health(project_dir, rev)
    qa = _read_json(os.path.join(rdir, "archviz", "reports", "qa_report.json"), {}) or {}
    panel = (qa.get("visual_critic_100pt") or {}).get("panel") or {}
    L += ["", "F. ẢNH DIỄN HỌA"]
    if h and h.get("score") is not None:
        L.append(f"  - Điểm đo (công thức cố định, cùng ảnh -> cùng điểm): {h['score']}/100 = {h['formula']}")
        L += [f"      {f['points']:+d}  {f['what']}" for f in (h.get("findings") or [])]
    else:
        L.append("  - Điểm đo: chưa có (chưa chạy diễn họa)")
    if panel.get("median") is not None:
        L.append(f"  - Nhận xét AI (tham khảo, không dùng để so phiên bản): trung vị {panel.get('median')}/100 từ {panel.get('totals')};"
                 " cùng một bộ ảnh từng lệch 7 điểm giữa hai lượt chấm.")
    chk = _read_json(os.path.join(rdir, "build", "check_report.json"), {}) or {}
    unk = [g.get("gate") for g in chk.get("results") or [] if g.get("ok") is None]
    nc = list((h or {}).get("not_checked") or []) + ([f"cổng kỹ thuật không đo được: {', '.join(unk)}"] if unk else [])
    unc = [x for x in rm.get("rows") or [] if x.get("status") == "unchecked"]
    if unc:
        nc.append(f"{len(unc)} yêu cầu đề bài máy chưa có cách đo (xem 00_YEU_CAU_DE_BAI.txt): "
                  + "; ".join(str(x.get("requirement"))[:50] for x in unc[:6]))
    elif not rm:
        nc.append("chưa chạy bước đối chiếu đề bài (ma trận yêu cầu)")
    L += ["", "G. CHƯA KIỂM"] + ([f"  - {x}" for x in nc] or ["  - (mọi phép kiểm tự động của bản này đã chạy)"])
    L += ["  - Ngoài phạm vi kiểm tự động: bản vẽ riêng PCCC/chống sét/thông gió/ELV, thuyết minh tính toán, cốt thép, địa chất."]
    return "\n".join(L) + "\n"


def clean_package(project_dir: str, rev: str) -> dict:
    """<project>/Ho_So_Phuong_An_<project>_<rev>.zip: the clean set a person outside the studio reads (CLEAN_ITEMS),
    with a readme whose gate counts are read from this revision's own reports (never typed by hand)."""
    import zipfile
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    spec = _read_json(os.path.join(rdir, "design_spec.json"), {}) or {}
    name = os.path.basename(os.path.abspath(project_dir))
    out = os.path.join(project_dir, f"Ho_So_Phuong_An_{name}_{rev}.zip")
    files, missing = [], []
    for src, arc in CLEAN_ITEMS:
        hits = sorted(glob.glob(os.path.join(rdir, src)))
        hits = [h for h in hits if os.path.isfile(h)]
        if not hits:
            missing.append(src)
        for h in hits:
            files.append((h, arc + os.path.basename(h) if arc.endswith("/") else arc))
    site = spec.get("site") or {}
    n_st = sum(1 for s in spec.get("storeys") or [] if not s.get("is_roof"))
    from . import req_matrix
    rm = _read_json(os.path.join(rdir, "reports", "requirement_matrix.json"), {}) or {}
    readme = "\n".join([
        f"HỒ SƠ PHƯƠNG ÁN — {spec.get('name') or name} (bản {rev})",
        f"Lô {site.get('width_mm', 0) / 1000:.1f} x {site.get('depth_mm', 0) / 1000:.1f} m · {n_st} tầng · Xuất ngày {datetime.date.today():%d/%m/%Y}",
        "", "TRẠNG THÁI: BẢN PHƯƠNG ÁN — dùng để duyệt hướng thiết kế, chưa phải hồ sơ thi công hay xin phép.", "",
        "Kiểm tra (đọc từ báo cáo của chính bản này):",
        _gate_line(os.path.join(rdir, "build", "check_report.json"), "Kỹ thuật (kiến trúc, kết cấu sơ bộ, cơ điện)"),
        _gate_line(os.path.join(rdir, "archviz", "reports", "qa_report.json"), "Ảnh diễn họa"),
    ] + ([f"  - Điểm đo ảnh (công thức cố định): {hs['score']}/100"] if (hs := render_health(project_dir, rev)) and hs.get("score") is not None else [])
      + ([f"  - Đề bài: {req_matrix.summary_line(rm)} — từng dòng trong 00_YEU_CAU_DE_BAI.txt"] if rm.get("rows") else []) + [
        "", "Giả định, phần máy tự xếp, ước lượng và mục chưa kiểm: xem 00_GIA_DINH_VA_CHUA_KIEM.txt", "",
        "Nội dung:",
        "  01_Ban_Ve              Bản vẽ A3 (PDF)",
        "  02_Ban_Ve_AutoCAD_DXF  Kiến trúc, kết cấu, điện, cấp thoát nước (AutoCAD)",
        "  03_Du_Toan             Dự toán BOQ (Excel), tóm tắt (PDF), danh mục vật tư",
        "  04_Anh_Phoi_Canh       Ảnh diễn họa cuối cùng (và 360°/video nếu có)",
        "  05_Mo_Hinh_BIM         Mô hình IFC4",
        "  06_Bao_Cao             Thẩm định, kiểm tra ảnh, món chưa có mẫu 3D, giấy phép mẫu",
        "", "Chưa gồm: bản vẽ riêng PCCC/chống sét/thông gió/ELV, thuyết minh tính toán, kết cấu cốt thép, khảo sát địa chất.",
        "Dự toán là sơ bộ: đơn giá chưa được duyệt chính thức.",
    ] + (["", "Không có trong bản này: " + ", ".join(missing)] if missing else [])) + "\n"
    tmp = out + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("00_DOC_TRUOC.txt", readme)
        z.writestr("00_GIA_DINH_VA_CHUA_KIEM.txt", assumption_register(project_dir, rev))
        extra = 2
        if rm.get("rows") or rm.get("error"):
            z.writestr("00_YEU_CAU_DE_BAI.txt", req_matrix.as_text(rm))
            extra = 3
        seen = set()
        for src, arc in files:
            if arc not in seen:
                seen.add(arc)
                z.write(src, arc)
    os.replace(tmp, out)
    return {"zip": out, "files": len(seen) + extra, "mb": round(os.path.getsize(out) / 1e6, 1), "missing": missing}


STEP_FUNCS = {"interior": _step_interior, "build": _step_build, "render": _step_render, "archviz": _step_archviz,
              "scorecard": _step_scorecard, "studio": _step_studio, "requirements": _step_requirements, "package": _step_package}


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


def flow_status(project_dir: str, rev: str = "") -> dict:
    flow, src = load_flow(project_dir)
    if not rev:
        rev, _ = E.latest_and_next_rev(project_dir)
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    spec = _read_json(os.path.join(rdir, "design_spec.json"), {}) or {}
    state = _read_json(os.path.join(rdir, "flow", "state.json"), {}) or {}
    spec_m = os.path.getmtime(os.path.join(rdir, "design_spec.json")) if os.path.isfile(os.path.join(rdir, "design_spec.json")) else None
    steps, upstream = [], spec_m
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
        else:
            st = "XONG"
        steps.append({**s, "status": st, "outputs_info": outs, "last_run": last,
                      "newest_output": newest})
        if s.get("enabled", True) and newest and s["id"] not in ("studio", "package"):
            upstream = max(upstream or 0, newest)
    revs = sorted((d for d in os.listdir(os.path.join(project_dir, "revisions")) if os.path.isdir(os.path.join(project_dir, "revisions", d))),
                  key=lambda x: int(re.sub(r"\D", "", x) or 0))
    return {"rev": rev, "revisions": revs, "flow": flow, "source": src, "steps": steps, "state": state,
            "errors": validate_flow(flow), "param_spec": {k: v[0].__name__ for k, v in _PARAM_SPEC.items()}}


# ================================================================ runner
class Stopped(Exception):
    pass


def run_flow(project_dir: str, rev: str = "", start: str = None, stop_after: str = None, params: dict = None,
             only: list = None, should_stop=None, log=None, by: str = "", rerun_of: str = "") -> dict:
    """Run enabled steps in order from `start` (default: first step) through `stop_after` (default: last).
    A step with pause_before=true stops the run before it (unless it is the step the run starts at).
    `params` = {step_id: {param: value}} overrides for this run only. `only` = run just these step ids.
    should_stop() is checked between steps (a running Blender job is not killed). State -> <rev>/flow/state.json."""
    log0 = log or (lambda *_a, **_k: None)
    should_stop = should_stop or (lambda: False)
    flow, _src = load_flow(project_dir)
    errs = validate_flow(flow)
    if errs:
        raise ValueError("Luồng không hợp lệ: " + "; ".join(errs))
    if not rev:
        rev, _ = E.latest_and_next_rev(project_dir)
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    if not os.path.isfile(os.path.join(rdir, "design_spec.json")):
        raise ValueError(f"{rev} chưa có design_spec.json")
    sp = os.path.join(rdir, "flow", "state.json")
    state = _read_json(sp, {}) or {}
    state.setdefault("steps", {})
    ids = [s["id"] for s in flow["steps"]]
    if start and start not in ids:
        raise ValueError(f"không có bước {start}")
    if stop_after and stop_after not in ids:
        raise ValueError(f"không có bước {stop_after}")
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
                ov = llm_overrides(s)
                if ov:
                    log("🤖 " + s["id"] + ": dùng mô hình riêng của bước: " + ", ".join(f"{k}={v}" for k, v in ov.items()))
                    tr.emit("llm_override", **{"settings": ov})
                with _cfg.override(ov):
                    res = STEP_FUNCS[s["id"]](project_dir, rev, p, log)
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


# ================================================================ run history (ADK-style events, artifacts, rewind)
_RUN_ID = re.compile(r"^\d{8}T\d{6}Z(?:-\d+)?$")


def _runs_dir(rdir: str) -> str:
    return os.path.join(rdir, "flow", "runs")


def _new_run_id(rdir: str) -> str:
    base = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    rid, n = base, 1
    while os.path.exists(os.path.join(_runs_dir(rdir), rid)):
        n += 1
        rid = f"{base}-{n}"
    os.makedirs(os.path.join(_runs_dir(rdir), rid), exist_ok=True)
    return rid


def _step_fingerprint(pd: str, rdir: str, rev: str, step: dict) -> list:
    out = []
    for rel in step.get("outputs") or []:
        if rel == "@studio_round":
            rounds = sorted(glob.glob(os.path.join(pd, "studio", rev, "round_*")))
            p = rounds[-1] if rounds else ""
        elif rel == "@package_zip":
            p = os.path.join(pd, f"Ho_So_Ban_Giao_{rev}_Full.zip")
        else:
            p = os.path.join(rdir, rel)
        if step["id"] == "interior":
            p = os.path.join(rdir, "design_spec.json")
        for x in T.fingerprint(p) if p else []:
            x["path"] = os.path.relpath(x["path"], pd)
            out.append(x)
    return out


def _read_events(rdir: str, run_id: str) -> list:
    if not _RUN_ID.match(str(run_id or "")):
        raise ValueError("mã lần chạy không hợp lệ")
    evs = []
    try:
        with open(os.path.join(_runs_dir(rdir), run_id, "events.jsonl"), encoding="utf-8") as f:
            for line in f:
                try:
                    evs.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        pass
    return evs


def _prev_fingerprint(rdir: str, step_id: str, run_id: str) -> list:
    """Outputs of the newest earlier run where this step ended ok."""
    for rid in sorted((d for d in os.listdir(_runs_dir(rdir)) if _RUN_ID.match(d) and d < run_id), reverse=True):
        for ev in reversed(_read_events(rdir, rid)):
            if ev.get("type") == "step_end" and ev.get("step") == step_id and ev.get("status") == "ok":
                return ev.get("outputs") or []
    return []


def _pid_alive(pid) -> bool:
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return True                                   # old run without a pid: cannot tell, fall back to the age rule
    if pid == os.getpid():
        return True
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except (PermissionError, OSError):
        return True


def _run_pid(rdir: str, run_id, state: dict):
    """pid of the process that ran `run_id` (from its run_start event), else of the run recorded in state.json."""
    if run_id and _RUN_ID.match(str(run_id)):
        try:
            with open(os.path.join(_runs_dir(rdir), run_id, "events.jsonl"), encoding="utf-8") as f:
                first = json.loads(f.readline() or "{}")
            if first.get("type") == "run_start":
                return first.get("pid")
        except (OSError, ValueError):
            pass
    run = (state or {}).get("run") or {}
    return run.get("pid") if (not run_id or run.get("id") == run_id) else None


def _summarize(evs: list) -> dict:
    start = next((e for e in evs if e.get("type") == "run_start"), {})
    end = next((e for e in reversed(evs) if e.get("type") == "run_end"), {})
    steps = []
    for e in evs:
        if e.get("type") == "step_end":
            d = e.get("outputs_diff") or {}
            steps.append({"step": e.get("step"), "status": e.get("status"), "seconds": e.get("seconds"), "usage": e.get("usage"),
                          "changed": len(d.get("changed") or []) + len(d.get("added") or []) + len(d.get("removed") or []),
                          "error": (e.get("error") or "")[:300], "budget_stop": e.get("budget_stop")})
    calls = [e for e in evs if e.get("type") == "model_call"]
    t0, t1 = start.get("ts"), (end or (evs[-1] if evs else {})).get("ts")
    return {"run_id": start.get("run_id"), "started": start.get("t"), "by": start.get("by"), "rerun_of": start.get("rerun_of"),
            "request": {k: start.get(k) for k in ("start", "stop_after", "only", "params")}, "budget": start.get("budget") or {},
            "outcome": end.get("outcome") or "running", "paused_before": end.get("paused_before"),
            "seconds": round(t1 - t0, 1) if t0 and t1 else None, "steps": steps,
            "model_calls": len(calls), "tokens_in": sum(int(c.get("input") or 0) for c in calls),
            "tokens_out": sum(int(c.get("output") or 0) for c in calls), "usd": round(sum(float(c.get("usd") or 0) for c in calls), 4),
            "usage_unknown_calls": sum(1 for c in calls if not c.get("usage_known")),
            "call_errors": sum(1 for c in calls if c.get("error")), "budget_stops": sum(1 for e in evs if e.get("type") == "budget_stop")}


def list_runs(project_dir: str, rev: str = "", limit: int = 50) -> dict:
    if not rev:
        rev, _ = E.latest_and_next_rev(project_dir)
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    rd = _runs_dir(rdir)
    ids = sorted((d for d in os.listdir(rd) if _RUN_ID.match(d)), reverse=True)[:max(1, min(int(limit), 500))] if os.path.isdir(rd) else []
    runs = []
    for rid in ids:
        s = _read_json(os.path.join(rd, rid, "summary.json"))
        if not isinstance(s, dict):
            s = _summarize(_read_events(rdir, rid))          # still running, or the process died before run_end
            st = next((e for e in _read_events(rdir, rid) if e.get("type") == "run_start"), {})
            if s["outcome"] == "running" and (not _pid_alive(st.get("pid")) or _age_s(s.get("started")) > 6 * 3600):
                s["outcome"] = "interrupted"
        runs.append(s)
    return {"rev": rev, "runs": runs}


def run_detail(project_dir: str, rev: str, run_id: str) -> dict:
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    evs = _read_events(rdir, run_id)
    if not evs:
        raise ValueError("không có lần chạy này")
    return {"rev": rev, "run_id": run_id, "summary": _summarize(evs), "events": evs}


def rerun_request(project_dir: str, rev: str, run_id: str) -> dict:
    """Rewind: the exact request (start, stop_after, only, params) of an earlier run, to run it again with today's flow."""
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    st = next((e for e in _read_events(rdir, run_id) if e.get("type") == "run_start"), None)
    if not st:
        raise ValueError("không có lần chạy này")
    return {"start": st.get("start"), "stop_after": st.get("stop_after"), "only": st.get("only"), "params": st.get("params") or None}


def _prune_runs(rdir: str, keep: int):
    rd = _runs_dir(rdir)
    ids = sorted(d for d in os.listdir(rd) if _RUN_ID.match(d)) if os.path.isdir(rd) else []
    for rid in ids[:-max(1, keep)]:
        shutil.rmtree(os.path.join(rd, rid), ignore_errors=True)


# ================================================================ element locks
LOCKS_REL = os.path.join("inputs", "locks.json")
_LOCK_KEYS = ("target_id", "id", "element_id", "host_wall_id", "fixture_id", "space_id", "storey_id", "subsystem_id")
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
