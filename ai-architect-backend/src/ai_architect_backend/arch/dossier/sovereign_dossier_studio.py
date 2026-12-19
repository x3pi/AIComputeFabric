"""Sovereign Agent-First Dossier Studio (`sovereign_dossier_studio.py`).

Implements a 2-layer Agent-First workflow for 2D construction dossiers:
  - Layer 1 (Immutable Truth Substrate): `design_spec.json`, `design.ifc`, `qto.json`,
    `estimate.json`, `SOURCES.lock.json`, `VN_DOSSIER_STANDARD_V1`, `Null != 0`, `Decimal VND`.
  - Layer 2 (Per-Project Sovereign Dossier Workspace): `revisions/<rev>/sovereign_dossier/`
    hosting 4 independent discipline modules (`agent_kt_studio.py`, `agent_kc_studio.py`,
    `agent_mep_studio.py`, `agent_dt_studio.py`) that Sovereign Agents edit concurrently,
    execute, visually inspect via Pixel QA + VLM Critic, cross-arbitrate, and iteratively
    refine with per-discipline `py_compile`, Hard-Gate guardrails, and `snapshots/best` rollback.
"""
from __future__ import annotations

import copy
import datetime
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable

from .. import llm_guard
from .dossier_arbitrator import apply_safe_arbitration_sync, run_cross_discipline_arbitration
from .dossier_benchmark_grader import grade_dossier_package
from .dossier_standard import DISCIPLINE_SPECS, FORBIDDEN_BRAND_TOKENS, VN_DOSSIER_STANDARD_V1
from .parallel_agents import prepare_shared_truth_substrate, run_parallel_dossier_agents

ProgressFn = Callable[[str, int | float, str], None]
AgentTurnFn = Callable[[str, str, str, list[str]], tuple[bool, str, float]]

ALLOWED_EXECUTION_MODES: tuple[str, ...] = ("deterministic", "agent_qa", "sovereign_full")

DISCIPLINE_STUDIO_FILES: dict[str, str] = {
    "KT": "agent_kt_studio.py",
    "KC": "agent_kc_studio.py",
    "MEP": "agent_mep_studio.py",
    "DT": "agent_dt_studio.py",
}

DISCIPLINE_BUILD_FNS: dict[str, str] = {
    "KT": "build_kt_dossier",
    "KC": "build_kc_dossier",
    "MEP": "build_mep_dossier",
    "DT": "build_dt_dossier",
}

_WORKSPACE_COMPILE_LOCK = threading.Lock()


def _studio_templates() -> dict[str, str]:
    return {
        "KT": '''"""Per-Project Sovereign KT (Architecture) Dossier Studio."""
from __future__ import annotations

import copy
from typing import Any

SHEET_OVERRIDES: dict[str, dict[str, Any]] = {}
CUSTOM_NOTES: list[str] = []


def build_kt_dossier(substrate: Any, context: dict[str, Any] | None = None) -> dict[str, Any]:
    from ai_architect_backend.arch.dossier.arch_sheets import generate_arch_dossier_pdf

    local_spec = copy.deepcopy(substrate.spec)
    res = generate_arch_dossier_pdf(
        local_spec,
        copy.deepcopy(substrate.qto),
        copy.deepcopy(substrate.est),
        copy.deepcopy(substrate.chk),
        substrate.draw_dir,
        mode=substrate.mode,
        company_dir=substrate.company_dir,
        rev_dir=substrate.rev_dir,
        f_reg=substrate.f_reg,
        f_bld=substrate.f_bld,
    )
    return {"res": res, "hydrated_spec": res.get("hydrated_spec") or local_spec}
''',
        "KC": '''"""Per-Project Sovereign KC (Structure) Dossier Studio."""
from __future__ import annotations

import copy
from typing import Any

SHEET_OVERRIDES: dict[str, dict[str, Any]] = {}
CUSTOM_NOTES: list[str] = []


def build_kc_dossier(substrate: Any, context: dict[str, Any] | None = None) -> dict[str, Any]:
    from ai_architect_backend.arch.dossier.struct_sheets import generate_struct_dossier_pdf

    local_spec = copy.deepcopy(substrate.spec)
    res = generate_struct_dossier_pdf(
        local_spec,
        copy.deepcopy(substrate.qto),
        copy.deepcopy(substrate.est),
        substrate.draw_dir,
        mode=substrate.mode,
        rev_dir=substrate.rev_dir,
        f_reg=substrate.f_reg,
        f_bld=substrate.f_bld,
    )
    return {"res": res, "hydrated_spec": local_spec}
''',
        "MEP": '''"""Per-Project Sovereign MEP (Electrical, HVAC, Plumbing) Dossier Studio."""
from __future__ import annotations

import copy
from typing import Any

SHEET_OVERRIDES: dict[str, dict[str, Any]] = {}
CUSTOM_NOTES: list[str] = []


def build_mep_dossier(substrate: Any, context: dict[str, Any] | None = None) -> dict[str, Any]:
    from ai_architect_backend.arch.dossier.mep_sheets import generate_mep_dossier_pdf

    local_spec = copy.deepcopy(substrate.spec)
    res = generate_mep_dossier_pdf(
        local_spec,
        copy.deepcopy(substrate.qto),
        copy.deepcopy(substrate.est),
        substrate.draw_dir,
        f_reg=substrate.f_reg,
        f_bld=substrate.f_bld,
    )
    return {"res": res, "hydrated_spec": local_spec}
''',
        "DT": '''"""Per-Project Sovereign DT (BOQ / Cost Estimate) Dossier Studio."""
from __future__ import annotations

import copy
import os
from typing import Any

SHEET_OVERRIDES: dict[str, dict[str, Any]] = {}
CUSTOM_NOTES: list[str] = []


def build_dt_dossier(substrate: Any, context: dict[str, Any] | None = None) -> dict[str, Any]:
    from ai_architect_backend.arch.dossier.boq_sheets import generate_boq_dossier_pdf

    local_spec = copy.deepcopy(substrate.spec)
    local_qto = copy.deepcopy(substrate.qto)
    local_est = copy.deepcopy(substrate.est)
    dt_pdf = os.path.join(substrate.cost_dir, "Ho_So_Du_Toan_A3.pdf")
    draw_copy = os.path.join(substrate.draw_dir, "Ho_So_Du_Toan_A3.pdf")
    res = generate_boq_dossier_pdf(
        local_qto,
        local_est,
        dt_pdf,
        spec=local_spec,
        copy_to_drawings_path=draw_copy,
        company_dir=substrate.company_dir,
    )
    return {"res": res, "local_spec": local_spec, "local_qto": local_qto, "local_est": local_est, "draw_copy": draw_copy}
''',
    }


def _now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_json(path: str, data: dict[str, Any]) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    return path


def _read_json_safe(path: str) -> dict[str, Any] | None:
    if not path or not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _distill_dossier_brief(substrate: Any, *, custom_instruction: str = "") -> dict[str, Any]:
    spec = substrate.spec or {}
    est = substrate.est or {}
    m2 = est.get("mode_2_detailed_boq_summary") or {}
    site = spec.get("site") or {}
    sdet = spec.get("structural_detailing") or {}
    bbs_app = bool((spec.get("approved_rebar_schedule") or {}).get("approved"))
    elec = spec.get("elec_calc_report") or {}
    plumb = spec.get("plumbing_hydraulic_report") or {}
    hvac = spec.get("hvac_system") or {}
    return {
        "schema": "ai_architect.sovereign_dossier_brief.v1",
        "generated_at": _now_iso(),
        "project_dir": substrate.project_dir,
        "rev": substrate.rev,
        "project_name": spec.get("name") or "",
        "site": {"width_mm": site.get("width_mm"), "depth_mm": site.get("depth_mm")},
        "roof": spec.get("exterior") or {},
        "storeys": [
            {"id": s.get("id"), "name": s.get("name"), "elevation_mm": s.get("elevation_mm"), "height_mm": s.get("height_mm"), "is_roof": bool(s.get("is_roof"))}
            for s in (spec.get("storeys") or [])
            if isinstance(s, dict)
        ],
        "space_count": len(spec.get("spaces") or []),
        "opening_count": len(spec.get("openings") or []),
        "structural": {
            "mode": sdet.get("mode"),
            "bbs_approved": bbs_app,
            "footing_count": len(sdet.get("footings") or []),
            "beam_count": len(sdet.get("beams") or []),
        },
        "mep": {
            "p_installed_kw": elec.get("total_installed_kw"),
            "p_demand_kw": elec.get("total_demand_kw"),
            "wc_clusters": len(plumb.get("wc_clusters") or []),
            "ac_units": len(hvac.get("units") or []),
        },
        "boq": {
            "known_combined_subtotal_vnd": m2.get("known_combined_subtotal_vnd"),
            "final_closed_total_vnd": m2.get("final_closed_total_vnd"),
            "missing_or_unapproved_items": list(m2.get("missing_or_unapproved_items") or []),
            "pricebook_status": est.get("pricebook_status"),
        },
        "standard": {
            "id": VN_DOSSIER_STANDARD_V1["schema"],
            "a3_landscape_pt": list(VN_DOSSIER_STANDARD_V1["page_size_pt"]),
            "forbidden_brand_tokens": list(FORBIDDEN_BRAND_TOKENS),
            "null_not_zero_enforced": True,
        },
        "custom_instruction": str(custom_instruction or ""),
    }


def prepare_sovereign_dossier_workspace(
    project_dir: str,
    rev: str = "rev1",
    *,
    substrate: Any | None = None,
    custom_instruction: str = "",
    overwrite_templates: bool = False,
) -> dict[str, Any]:
    """Create `revisions/<rev>/sovereign_dossier/` with 4 per-discipline studio scripts & brief."""
    from .. import engine as E

    pdir = os.path.abspath(project_dir)
    cpath = os.path.join(pdir, "inputs", "spatial_layout_contract.json")
    if not os.path.isfile(cpath):
        try:
            from .. import multimodal_bim_pipeline as mbp
            mbp.ensure_spatial_layout_contract(pdir, rev)
        except Exception:
            pass
    if substrate is None:
        substrate = prepare_shared_truth_substrate(pdir, rev)
    sdir = os.path.join(E.rev_dir(pdir, rev), "sovereign_dossier")
    snap_best = os.path.join(sdir, "snapshots", "best")
    os.makedirs(sdir, exist_ok=True)
    os.makedirs(snap_best, exist_ok=True)

    templates = _studio_templates()
    created_files: dict[str, str] = {}
    for disc, fname in DISCIPLINE_STUDIO_FILES.items():
        fp = os.path.join(sdir, fname)
        if overwrite_templates or not os.path.isfile(fp):
            with open(fp, "w", encoding="utf-8") as mf:
                mf.write(templates[disc])
        created_files[disc] = fp

    brief = _distill_dossier_brief(substrate, custom_instruction=custom_instruction)
    brief_path = _write_json(os.path.join(sdir, "dossier_brief.json"), brief)
    return {
        "ok": True,
        "workspace_dir": sdir,
        "snapshots_best_dir": snap_best,
        "brief_path": brief_path,
        "studio_files": created_files,
        "substrate": substrate,
    }


def compile_workspace_discipline(sdir: str, discipline: str) -> tuple[bool, str]:
    """Compile-check `agent_<disc>_studio.py` via `python -m py_compile` before execution."""
    disc = str(discipline).upper()
    mod_path = os.path.join(sdir, DISCIPLINE_STUDIO_FILES[disc])
    if not os.path.isfile(mod_path):
        return False, f"Missing studio module: {mod_path}"
    try:
        chk = subprocess.run(
            [sys.executable, "-m", "py_compile", mod_path],
            capture_output=True,
            text=True,
            timeout=20,
        )
        if chk.returncode != 0:
            err = ((chk.stderr or "") + "\n" + (chk.stdout or "")).strip()
            return False, err or "py_compile failed"
        return True, "ok"
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


def load_and_run_workspace_discipline(
    sdir: str,
    discipline: str,
    substrate: Any,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Safely py_compile, dynamically import under a unique thread-safe module name, and execute."""
    disc = str(discipline).upper()
    mod_path = os.path.join(sdir, DISCIPLINE_STUDIO_FILES[disc])
    fn_name = DISCIPLINE_BUILD_FNS[disc]

    ok_c, err_c = compile_workspace_discipline(sdir, disc)
    if not ok_c:
        raise SyntaxError(f"[{disc}] Workspace py_compile failed: {err_c}")

    uniq_name = f"_ai_arch_sov_{disc.lower()}_{uuid.uuid4().hex[:12]}"
    spec_obj = importlib.util.spec_from_file_location(uniq_name, mod_path)
    if spec_obj is None or spec_obj.loader is None:
        raise ImportError(f"Could not create import spec for {mod_path}")
    mod = importlib.util.module_from_spec(spec_obj)
    with _WORKSPACE_COMPILE_LOCK:
        sys.modules[uniq_name] = mod
    try:
        spec_obj.loader.exec_module(mod)
        fn = getattr(mod, fn_name, None)
        if not callable(fn):
            raise AttributeError(f"Studio module {mod_path} missing callable {fn_name}")
        out = fn(substrate, context or {})
        if not isinstance(out, dict) or not isinstance(out.get("res"), dict):
            raise ValueError(f"{fn_name} must return dict with 'res' key")
        return out
    finally:
        with _WORKSPACE_COMPILE_LOCK:
            sys.modules.pop(uniq_name, None)


def _discipline_pdf_paths(draw_dir: str, cost_dir: str, disc: str) -> list[tuple[str, str]]:
    rel_name = os.path.basename(DISCIPLINE_SPECS[disc]["pdf_rel_path"])
    if disc == "DT":
        return [
            (os.path.join(cost_dir, rel_name), f"cost_{rel_name}"),
            (os.path.join(draw_dir, rel_name), f"draw_{rel_name}"),
        ]
    return [(os.path.join(draw_dir, rel_name), f"draw_{rel_name}")]


def _snapshot_workspace(
    sdir: str,
    draw_dir: str,
    cost_dir: str,
    snap_dir: str,
    disciplines: tuple[str, ...] = ("KT", "KC", "MEP", "DT"),
) -> None:
    os.makedirs(snap_dir, exist_ok=True)
    for disc in disciplines:
        fname = DISCIPLINE_STUDIO_FILES[disc]
        src_py = os.path.join(sdir, fname)
        if os.path.isfile(src_py):
            shutil.copy2(src_py, os.path.join(snap_dir, fname))
        for pdf_p, snap_name in _discipline_pdf_paths(draw_dir, cost_dir, disc):
            if os.path.isfile(pdf_p):
                shutil.copy2(pdf_p, os.path.join(snap_dir, snap_name))
    master_pdf = os.path.join(draw_dir, "Ho_So_Tron_Bo_A3.pdf")
    if os.path.isfile(master_pdf):
        shutil.copy2(master_pdf, os.path.join(snap_dir, "Ho_So_Tron_Bo_A3.pdf"))


def _restore_discipline_from_snapshot(
    sdir: str,
    draw_dir: str,
    cost_dir: str,
    snap_dir: str,
    disc: str,
    *,
    restore_pdf: bool = True,
) -> bool:
    fname = DISCIPLINE_STUDIO_FILES[disc]
    snap_py = os.path.join(snap_dir, fname)
    restored = False
    if os.path.isfile(snap_py):
        shutil.copy2(snap_py, os.path.join(sdir, fname))
        restored = True
    if restore_pdf:
        for pdf_p, snap_name in _discipline_pdf_paths(draw_dir, cost_dir, disc):
            sp = os.path.join(snap_dir, snap_name)
            if os.path.isfile(sp):
                os.makedirs(os.path.dirname(pdf_p), exist_ok=True)
                shutil.copy2(sp, pdf_p)
                restored = True
    return restored


def _write_live_status(sdir: str, payload: dict[str, Any]) -> str:
    data = {"updated_at": _now_iso(), **payload}
    return _write_json(os.path.join(sdir, "dossier_live_status.json"), data)


def _write_resume_state(sdir: str, payload: dict[str, Any]) -> str:
    data = {"updated_at": _now_iso(), **payload}
    return _write_json(os.path.join(sdir, "dossier_resume_state.json"), data)


def get_sovereign_dossier_status(project_dir: str, rev: str = "rev1") -> dict[str, Any]:
    """Read current Sovereign Dossier live status, resume state, scorecard, visual audit & arbitration."""
    from .. import engine as E

    pdir = os.path.abspath(project_dir)
    rdir = E.rev_dir(pdir, rev)
    sdir = os.path.join(rdir, "sovereign_dossier")
    draw_dir = os.path.join(rdir, "drawings")
    return {
        "ok": True,
        "project_dir": pdir,
        "rev": rev,
        "workspace_exists": os.path.isdir(sdir),
        "live_status": _read_json_safe(os.path.join(sdir, "dossier_live_status.json")),
        "resume_state": _read_json_safe(os.path.join(sdir, "dossier_resume_state.json")),
        "arbitration": _read_json_safe(os.path.join(sdir, "dossier_arbitration_report.json")),
        "scorecard": _read_json_safe(os.path.join(draw_dir, "dossier_quality_scorecard.json")),
        "visual_audit": _read_json_safe(os.path.join(draw_dir, "dossier_visual_audit.json")),
    }


def _collect_discipline_defects(
    disc: str,
    scorecard: dict[str, Any],
    visual_audit: dict[str, Any] | None,
    arbitration: dict[str, Any] | None,
) -> list[str]:
    out: list[str] = []
    for hf in scorecard.get("hard_failures") or []:
        if f"[{disc}]" in str(hf):
            out.append(f"HARD_FAIL: {hf}")
    dim = ((scorecard.get("dimensions") or {}).get(disc) or {})
    bd = dim.get("breakdown") or {}
    sem = bd.get("semantics") or {}
    for v in sem.get("violations") or []:
        out.append(f"SEMANTIC: {v}")
    comp_det = (bd.get("completeness") or {}).get("detail") or {}
    for g in comp_det.get("entity_gaps") or []:
        out.append(f"COMPLETENESS: {g}")
    if isinstance(visual_audit, dict):
        for vd in visual_audit.get("defects") or []:
            if str(vd.get("discipline") or "").upper() == disc:
                out.append(
                    f"VISUAL [{vd.get('severity', 'warning')} | {vd.get('sheet_code', '')}]: "
                    f"{vd.get('description', '')} (Gợi ý: {vd.get('suggested_fix', '')})"
                )
    if isinstance(arbitration, dict):
        for c in arbitration.get("ai_fixable_conflicts") or []:
            if disc in (c.get("disciplines") or []):
                out.append(f"ARBITRATION: {c.get('message', '')}")
    return out


def _select_disciplines_for_round(
    execution_mode: str,
    r_idx: int,
    disciplines: tuple[str, ...],
    scorecard: dict[str, Any],
    visual_audit: dict[str, Any] | None,
    arbitration: dict[str, Any] | None,
    custom_instruction: str = "",
) -> list[str]:
    if execution_mode == "deterministic":
        return []
    if execution_mode == "sovereign_full" and r_idx == 1:
        return list(disciplines)

    targets: list[str] = []
    for disc in disciplines:
        dim = ((scorecard.get("dimensions") or {}).get(disc) or {})
        vis_disc = ((visual_audit or {}).get("per_discipline") or {}).get(disc, 100.0)
        has_hard = any(f"[{disc}]" in str(hf) for hf in (scorecard.get("hard_failures") or []))
        has_arb = any(disc in (c.get("disciplines") or []) for c in ((arbitration or {}).get("ai_fixable_conflicts") or []))
        vis_defs = [
            vd for vd in ((visual_audit or {}).get("defects") or [])
            if str(vd.get("discipline") or "").upper() == disc
        ]
        if execution_mode == "sovereign_full":
            if has_hard or not dim.get("ok") or has_arb or vis_defs or float(vis_disc) < 92.0:
                targets.append(disc)
        else:
            # agent_qa smart convergence: skip minor warning nits once discipline passes >= 88 visual & 100% hard gates
            has_critical_vis = any(str(vd.get("severity") or "").lower() == "critical" for vd in vis_defs)
            if has_hard or not dim.get("ok") or has_arb or has_critical_vis or float(vis_disc) < 88.0:
                targets.append(disc)

    if not targets and r_idx == 1 and str(custom_instruction or "").strip():
        targets = [infer_discipline_for_instruction("", custom_instruction)]
    return targets


def _build_discipline_agent_prompt(
    disc: str,
    *,
    r_idx: int,
    sdir: str,
    brief_path: str,
    mod_path: str,
    defects: list[str],
    png_paths: list[str],
    custom_instruction: str = "",
    target_sheet_code: str = "",
) -> str:
    dspec = DISCIPLINE_SPECS[disc]
    fn_name = DISCIPLINE_BUILD_FNS[disc]
    defects_txt = "\n".join(f"- {d}" for d in defects) if defects else "- Rà soát và tối ưu trình bày bản vẽ sạch đẹp hơn."
    imgs_txt = "\n".join(f"- `{p}`" for p in png_paths) if png_paths else "- (Chưa có ảnh PNG)"
    instr_line = f"\nYêu cầu tùy chỉnh từ người dùng:\n- {custom_instruction}\n" if custom_instruction else ""
    sheet_line = f"\nBản vẽ trọng tâm cần tinh chỉnh: `{target_sheet_code}`\n" if target_sheet_code else ""

    return (
        f"Bạn là Sovereign {disc} Lead Engineer ({dspec['name_vi']}) chịu trách nhiệm trực tiếp file `{mod_path}`.\n"
        f"Vòng cải tiến R{r_idx}. Đọc kỹ Truth Substrate tóm tắt tại `{brief_path}` và ảnh bản vẽ hiện tại:\n"
        f"{imgs_txt}\n"
        f"{sheet_line}{instr_line}\n"
        "CÁC LỖI / TỒN ĐỌNG CẦN XỬ LÝ TRONG BỘ MÔN:\n"
        f"{defects_txt}\n\n"
        "RÀNG BUỘC BẤT BIẾN (KHÔNG ĐƯỢC VI PHẠM):\n"
        "1. Chỉ được sửa file Python của riêng bộ môn bạn tại `" + mod_path + "`.\n"
        "2. Giữ file gọn (<= 150 dòng) bằng cách gọi lại hàm nền `generate_*_dossier_pdf` và chỉ áp patch/overlay cho tờ bị lỗi; KHÔNG viết lại toàn bộ bộ sinh PDF dài 30–50KB.\n"
        f"3. Giữ nguyên hàm `{fn_name}(substrate, context=None) -> dict` trả về `{{'res': res, ...}}`.\n"
        "4. Mọi trang phải giữ khổ A3 ngang (`A3_LANDSCAPE`), `DrawBoxLedger` 0 overlap/0 overflow.\n"
        "5. TUYỆT ĐỐI KHÔNG chèn thương hiệu cấm (`dathouzz`, `0937`).\n"
        "6. TUYỆT ĐỐI KHÔNG ép `Null -> 0`, không bỏ qua nhãn `Chờ duyệt KS (Null != 0)` khi BBS/Cọc chưa duyệt, "
        "không bịa mã BXD, và không sửa tổng tiền lệch `estimate.json` (`Decimal VND`).\n"
        "Sau khi sửa xong, hãy đảm bảo code sạch, chạy `python -m py_compile` hợp lệ."
    )


def _discipline_guardrail_status(
    disc: str,
    agent_res: dict[str, Any] | None,
    scorecard: dict[str, Any],
    visual_audit: dict[str, Any] | None,
) -> tuple[bool, float, list[str]]:
    reasons: list[str] = []
    if not isinstance(agent_res, dict) or not agent_res.get("ok"):
        reasons.append(f"[{disc}] Agent build/semantic failed.")
    if isinstance(agent_res, dict) and not agent_res.get("all_a3_landscape", True):
        reasons.append(f"[{disc}] Non-A3 landscape page detected.")
    led = (agent_res or {}).get("ledger_audit") or {}
    if int(led.get("overlap_count") or 0) > 0 or int(led.get("overflow_count") or 0) > 0:
        reasons.append(f"[{disc}] DrawBoxLedger overlap/overflow > 0.")
    for hf in scorecard.get("hard_failures") or []:
        if f"[{disc}]" in str(hf):
            reasons.append(str(hf))
    dim_score = float(((scorecard.get("dimensions") or {}).get(disc) or {}).get("score") or 0.0)
    vis_score = float(((visual_audit or {}).get("per_discipline") or {}).get(disc, 100.0))
    combined = round(dim_score + 0.15 * vis_score, 3)
    return len(reasons) == 0, combined, reasons


def _execute_discipline_agent_turns(
    prompts_by_disc: dict[str, str],
    *,
    sdir: str,
    pre_snap: str,
    provider: str,
    model: str,
    add_dirs: list[str],
    agent_turn_runner: AgentTurnFn | None = None,
    timeout_s: int = 420,
) -> tuple[dict[str, dict[str, Any]], bool]:
    from ..sovereign_agent_studio import _run_sovereign_agent_turn

    results: dict[str, dict[str, Any]] = {}

    def _run_one(disc: str) -> tuple[str, bool, str, float, bool, str, str]:
        mod_path = os.path.join(sdir, DISCIPLINE_STUDIO_FILES[disc])
        prompt = prompts_by_disc[disc]
        if agent_turn_runner is not None:
            try:
                ok_t, out_t, dt_t = agent_turn_runner(disc, prompt, mod_path, add_dirs)
                quota = llm_guard.is_quota_error(out_t)
                return disc, bool(ok_t and not quota), str(out_t or ""), float(dt_t), quota, "injected", "custom"
            except llm_guard.LLMQuotaExhausted as qexc:
                return disc, False, str(qexc), 0.0, True, "injected", "custom"
            except Exception as exc:  # noqa: BLE001
                return disc, False, str(exc), 0.0, llm_guard.is_quota_error(exc), "injected", "custom"

        ok_z, out_z, dt_z, quota, used_p, used_m = llm_guard.call_with_provider_failover(
            lambda p, m: _run_sovereign_agent_turn(prompt, provider=p, model=m, add_dirs=add_dirs, timeout_s=timeout_s),
            primary_provider=str(provider or "auto"),
            primary_model=str(model or "auto"),
            role=f"dossier_agent_{disc.lower()}",
            model_role="zone_fast",
        )
        return disc, ok_z, out_z, dt_z, quota, used_p, used_m

    discs = list(prompts_by_disc.keys())
    with ThreadPoolExecutor(max_workers=max(1, len(discs)), thread_name_prefix="sov_dossier_") as pool:
        futs = [pool.submit(_run_one, d) for d in discs]
        for fut in as_completed(futs):
            disc, ok_z, out_z, dt_z, quota, used_p, used_m = fut.result()
            ok_comp, err_comp = compile_workspace_discipline(sdir, disc)
            rolled_back = False
            if not ok_comp:
                snap_py = os.path.join(pre_snap, DISCIPLINE_STUDIO_FILES[disc])
                dst_py = os.path.join(sdir, DISCIPLINE_STUDIO_FILES[disc])
                if os.path.isfile(snap_py):
                    shutil.copy2(snap_py, dst_py)
                rolled_back = True
            results[disc] = {
                "ok": bool(ok_z and ok_comp),
                "compile_ok": ok_comp,
                "compile_error": "" if ok_comp else err_comp,
                "rolled_back_on_compile": rolled_back,
                "quota_exhausted": bool(quota),
                "used_provider": used_p,
                "used_model": used_m,
                "elapsed_s": round(dt_z, 3),
                "note": str(out_z or "")[-400:],
            }

    all_quota = bool(results) and all(v.get("quota_exhausted") for v in results.values())
    return results, all_quota


def infer_discipline_for_instruction(sheet_code: str = "", instruction: str = "") -> str:
    """Resolve target dossier discipline (`KT`, `KC`, `MEP`, `DT`) from sheet code or instruction text."""
    sc = str(sheet_code or "").strip().upper()
    if sc.startswith("KT"):
        return "KT"
    if sc.startswith("KC") or (sc.startswith("S") and not sc.startswith("SAN")):
        return "KC"
    if sc.startswith(("ME-", "E", "M-", "P-", "SAN-")):
        return "MEP"
    if sc.startswith("DT"):
        return "DT"

    low = str(instruction or "").lower()
    if any(k in low for k in ("kết cấu", "ket cau", "móng", "cột", "dầm", "thép", "bbs", "sàn btct")):
        return "KC"
    if any(k in low for k in ("điện", "nước", "mep", "hvac", "điều hòa", "chiếu sáng", "cấp nước", "thoát nước", "wc")):
        return "MEP"
    if any(k in low for k in ("dự toán", "boq", "đơn giá", "chi phí", "vật tư", "tiền")):
        return "DT"
    return "KT"


def run_sovereign_dossier_studio(
    project_dir: str,
    rev: str = "rev1",
    *,
    execution_mode: str = "agent_qa",
    max_rounds: int = 2,
    disciplines: tuple[str, ...] | list[str] = ("KT", "KC", "MEP", "DT"),
    custom_instruction: str = "",
    company_dir: str | None = None,
    enable_vlm: bool = True,
    provider: str = "auto",
    model: str = "auto",
    max_visual_sheets_per_discipline: int = 2,
    resume: bool = False,
    run_cold_sla_check: bool = True,
    progress_cb: ProgressFn | None = None,
    agent_turn_runner: AgentTurnFn | None = None,
    vlm_critic_fn: Callable[[list[dict[str, Any]], str], dict[str, Any]] | None = None,
    use_sovereign_workspace: bool = True,
) -> dict[str, Any]:
    """Run the 2-Layer Sovereign Dossier Closed-Loop Studio (`deterministic` | `agent_qa` | `sovereign_full`)."""
    from .master_assembler import assemble_master_dossier

    mode_in = str(execution_mode or "agent_qa").strip().lower()
    if mode_in not in ALLOWED_EXECUTION_MODES:
        raise ValueError(f"Unsupported execution_mode={execution_mode!r}; expected one of {ALLOWED_EXECUTION_MODES}")

    selected = tuple(d for d in [str(x).upper() for x in disciplines] if d in DISCIPLINE_STUDIO_FILES)
    if not selected:
        selected = ("KT", "KC", "MEP", "DT")

    if progress_cb:
        progress_cb("sovereign_dossier_init", 5, f"Khởi tạo Sovereign Dossier Workspace (mode={mode_in})...")

    substrate = prepare_shared_truth_substrate(project_dir, rev, mode="full", company_dir=company_dir)
    ws = prepare_sovereign_dossier_workspace(
        substrate.project_dir,
        rev,
        substrate=substrate,
        custom_instruction=custom_instruction,
        overwrite_templates=not resume,
    )
    sdir = ws["workspace_dir"]
    snap_best = ws["snapshots_best_dir"]
    brief_path = ws["brief_path"]

    _write_live_status(sdir, {
        "status": "running",
        "execution_mode": mode_in,
        "current_round": 0,
        "max_rounds": int(max_rounds),
        "phase": "round_0_baseline",
        "disciplines": {d: {"status": "running"} for d in selected},
    })

    # Round 0: Parallel 4-discipline baseline
    par_rep = run_parallel_dossier_agents(
        substrate.project_dir,
        rev=rev,
        mode="full",
        disciplines=selected,
        company_dir=company_dir,
        parallel=True,
        use_sovereign_workspace=use_sovereign_workspace,
        progress_cb=progress_cb,
    )
    master_res = assemble_master_dossier(
        substrate.project_dir,
        rev=rev,
        mode="full",
        company_dir=company_dir,
        rebuild_disciplines=False,
        parallel=True,
        run_grader=False,
    )
    scorecard = grade_dossier_package(
        substrate.project_dir,
        rev=rev,
        agent_results=par_rep.get("agents"),
        run_cold_sla_check=run_cold_sla_check,
        run_visual_critic=(mode_in != "deterministic"),
        enable_vlm=enable_vlm,
        vlm_provider=provider,
        vlm_model=model,
        max_visual_sheets_per_discipline=max_visual_sheets_per_discipline,
        vlm_critic_fn=vlm_critic_fn,
        write_reports=True,
    )
    arbitration = run_cross_discipline_arbitration(
        substrate.project_dir,
        rev=rev,
        agent_results=par_rep.get("agents"),
        substrate=substrate,
        write_report=True,
    )
    # Automatically sync AI-fixable cross-discipline substrate drift without surfacing raw conflicts
    if arbitration and arbitration.get("ai_fixable_conflicts"):
        try:
            sync_res = apply_safe_arbitration_sync(substrate.project_dir, rev=rev, arbitration_report=arbitration)
            if isinstance(sync_res, dict) and sync_res.get("applied"):
                substrate = prepare_shared_truth_substrate(substrate.project_dir, rev, mode="full", company_dir=company_dir)
                arbitration = run_cross_discipline_arbitration(
                    substrate.project_dir,
                    rev=rev,
                    agent_results=par_rep.get("agents"),
                    substrate=substrate,
                    write_report=True,
                )
                scorecard = grade_dossier_package(
                    substrate.project_dir,
                    rev=rev,
                    agent_results=par_rep.get("agents"),
                    run_cold_sla_check=run_cold_sla_check,
                    run_visual_critic=(mode_in != "deterministic"),
                    enable_vlm=enable_vlm,
                    vlm_provider=provider,
                    vlm_model=model,
                    max_visual_sheets_per_discipline=max_visual_sheets_per_discipline,
                    vlm_critic_fn=vlm_critic_fn,
                    write_reports=True,
                )
        except Exception:
            pass
    visual_audit = scorecard.get("visual_audit")

    best_disc_metrics: dict[str, float] = {}
    for d in selected:
        _ok_g, comb_sc, _ = _discipline_guardrail_status(d, (par_rep.get("agents") or {}).get(d), scorecard, visual_audit)
        best_disc_metrics[d] = comb_sc
    _snapshot_workspace(sdir, substrate.draw_dir, substrate.cost_dir, snap_best, selected)

    round_history: list[dict[str, Any]] = [{
        "round": 0,
        "phase": "baseline_round_0",
        "disciplines": list(selected),
        "score_100": scorecard.get("score_100"),
        "visual_score_100": scorecard.get("visual_score_100"),
        "combined_score_100": scorecard.get("combined_score_100"),
        "hard_failures": list(scorecard.get("hard_failures") or []),
    }]

    _write_live_status(sdir, {
        "status": "running" if mode_in != "deterministic" else "done",
        "execution_mode": mode_in,
        "current_round": 0,
        "max_rounds": int(max_rounds),
        "phase": "round_0_graded",
        "score_100": scorecard.get("score_100"),
        "visual_score_100": scorecard.get("visual_score_100"),
        "disciplines": {
            d: {
                "status": (par_rep.get("agents") or {}).get(d, {}).get("status", "UNKNOWN"),
                "sheet_count": (par_rep.get("agents") or {}).get(d, {}).get("sheet_count", 0),
                "score": ((scorecard.get("dimensions") or {}).get(d) or {}).get("score", 0.0),
                "max_score": ((scorecard.get("dimensions") or {}).get(d) or {}).get("max_score", 0.0),
            }
            for d in selected
        },
    })

    if mode_in == "deterministic" or int(max_rounds) <= 0:
        _write_resume_state(sdir, {"resumable": False, "paused_for_quota": False, "completed": True, "next_round": None})
        return {
            "ok": bool(par_rep.get("ok") and scorecard.get("ok")),
            "execution_mode": mode_in,
            "rounds_executed": 0,
            "converged": bool(scorecard.get("ok")),
            "paused_for_quota": False,
            "resumable": False,
            "workspace_dir": sdir,
            "parallel_agents": par_rep,
            "master": master_res,
            "scorecard": scorecard,
            "visual_audit": visual_audit,
            "arbitration": arbitration,
            "round_history": round_history,
            "live_status_path": os.path.join(sdir, "dossier_live_status.json"),
        }

    start_round = 1
    if resume:
        rs = _read_json_safe(os.path.join(sdir, "dossier_resume_state.json")) or {}
        if rs.get("resumable") and rs.get("next_round"):
            start_round = max(1, int(rs["next_round"]))

    rounds_executed = 0
    converged = False
    paused_for_quota = False
    resumable = False

    for r_idx in range(start_round, int(max_rounds) + 1):
        target_discs = _select_disciplines_for_round(
            mode_in,
            r_idx,
            selected,
            scorecard,
            visual_audit,
            arbitration,
            custom_instruction=custom_instruction if r_idx == 1 else "",
        )
        if not target_discs:
            converged = True
            break

        # Deterministic safe arbitration sync before agents run if AI-fixable substrate drift exists
        if arbitration and arbitration.get("ai_fixable_conflicts"):
            apply_safe_arbitration_sync(substrate.project_dir, rev=rev, arbitration_report=arbitration)
            substrate = prepare_shared_truth_substrate(substrate.project_dir, rev, mode="full", company_dir=company_dir)

        pre_snap = os.path.join(sdir, "snapshots", f"pre_round_R{r_idx}")
        _snapshot_workspace(sdir, substrate.draw_dir, substrate.cost_dir, pre_snap, selected)

        pngs_by_disc: dict[str, list[str]] = {}
        for sh in (visual_audit or {}).get("audited_sheets") or []:
            d_sh = str(sh.get("discipline") or "").upper()
            if sh.get("png_path"):
                pngs_by_disc.setdefault(d_sh, []).append(str(sh["png_path"]))

        prompts_by_disc = {
            d: _build_discipline_agent_prompt(
                d,
                r_idx=r_idx,
                sdir=sdir,
                brief_path=brief_path,
                mod_path=os.path.join(sdir, DISCIPLINE_STUDIO_FILES[d]),
                defects=_collect_discipline_defects(d, scorecard, visual_audit, arbitration),
                png_paths=pngs_by_disc.get(d) or [],
                custom_instruction=custom_instruction,
            )
            for d in target_discs
        }

        _write_live_status(sdir, {
            "status": "running",
            "execution_mode": mode_in,
            "current_round": r_idx,
            "max_rounds": int(max_rounds),
            "phase": f"round_{r_idx}_agents_editing",
            "active_disciplines": target_discs,
        })

        add_dirs = [sdir, substrate.draw_dir, substrate.cost_dir, substrate.rev_dir]
        turn_results, all_quota = _execute_discipline_agent_turns(
            prompts_by_disc,
            sdir=sdir,
            pre_snap=pre_snap,
            provider=provider,
            model=model,
            add_dirs=add_dirs,
            agent_turn_runner=agent_turn_runner,
        )
        if all_quota:
            paused_for_quota = True
            resumable = True
            _write_resume_state(sdir, {
                "resumable": True,
                "paused_for_quota": True,
                "completed": False,
                "next_round": r_idx,
                "reason": "quota_exhausted",
                "target_disciplines": target_discs,
            })
            _write_live_status(sdir, {
                "status": "paused_quota",
                "execution_mode": mode_in,
                "current_round": r_idx,
                "max_rounds": int(max_rounds),
                "phase": "quota_exhausted_resumable",
                "resumable": True,
                "turn_results": turn_results,
            })
            break

        rounds_executed += 1
        rebuild_discs = [d for d in target_discs if not turn_results[d].get("rolled_back_on_compile")]
        if rebuild_discs:
            sub_rep = run_parallel_dossier_agents(
                substrate.project_dir,
                rev=rev,
                mode="full",
                disciplines=rebuild_discs,
                company_dir=company_dir,
                parallel=True,
                use_sovereign_workspace=use_sovereign_workspace,
                progress_cb=progress_cb,
            )
            # Merge updated discipline entries into par_rep["agents"] while preserving full 4-discipline concurrency report
            merged_agents = dict(par_rep.get("agents") or {})
            merged_agents.update(sub_rep.get("agents") or {})
            par_rep["agents"] = merged_agents
            par_rep["ok"] = all(bool(v.get("ok")) for v in merged_agents.values())
            if par_rep.get("report_path"):
                _write_json(par_rep["report_path"], par_rep)
            master_res = assemble_master_dossier(
                substrate.project_dir,
                rev=rev,
                mode="full",
                company_dir=company_dir,
                rebuild_disciplines=False,
                parallel=True,
                run_grader=False,
            )
            scorecard = grade_dossier_package(
                substrate.project_dir,
                rev=rev,
                agent_results=par_rep.get("agents"),
                run_cold_sla_check=run_cold_sla_check,
                run_visual_critic=True,
                enable_vlm=enable_vlm,
                vlm_provider=provider,
                vlm_model=model,
                max_visual_sheets_per_discipline=max_visual_sheets_per_discipline,
                visual_target_disciplines=rebuild_discs,
                previous_visual_audit=visual_audit,
                vlm_critic_fn=vlm_critic_fn,
                write_reports=True,
            )
            visual_audit = scorecard.get("visual_audit")

        # Per-discipline guardrail + monotonic quality gate against best snapshot
        rolled_back_discs: list[str] = []
        guardrail_notes: dict[str, list[str]] = {}
        for d in rebuild_discs:
            ag_d = (par_rep.get("agents") or {}).get(d)
            ok_g, comb_sc, g_reasons = _discipline_guardrail_status(d, ag_d, scorecard, visual_audit)
            regressed = comb_sc < (best_disc_metrics.get(d, 0.0) - 0.25)
            if not ok_g or regressed:
                _restore_discipline_from_snapshot(sdir, substrate.draw_dir, substrate.cost_dir, snap_best, d, restore_pdf=True)
                rolled_back_discs.append(d)
                guardrail_notes[d] = g_reasons or [f"[{d}] Combined discipline score regressed ({comb_sc} < {best_disc_metrics.get(d)})."]
            else:
                best_disc_metrics[d] = max(best_disc_metrics.get(d, 0.0), comb_sc)

        if rolled_back_discs:
            rb_rep = run_parallel_dossier_agents(
                substrate.project_dir,
                rev=rev,
                mode="full",
                disciplines=rolled_back_discs,
                company_dir=company_dir,
                parallel=True,
                use_sovereign_workspace=use_sovereign_workspace,
            )
            merged_agents = dict(par_rep.get("agents") or {})
            merged_agents.update(rb_rep.get("agents") or {})
            par_rep["agents"] = merged_agents
            par_rep["ok"] = all(bool(v.get("ok")) for v in merged_agents.values())
            if par_rep.get("report_path"):
                _write_json(par_rep["report_path"], par_rep)
            master_res = assemble_master_dossier(
                substrate.project_dir,
                rev=rev,
                mode="full",
                company_dir=company_dir,
                rebuild_disciplines=False,
                parallel=True,
                run_grader=False,
            )
            scorecard = grade_dossier_package(
                substrate.project_dir,
                rev=rev,
                agent_results=par_rep.get("agents"),
                run_cold_sla_check=run_cold_sla_check,
                run_visual_critic=True,
                enable_vlm=enable_vlm,
                vlm_provider=provider,
                vlm_model=model,
                max_visual_sheets_per_discipline=max_visual_sheets_per_discipline,
                visual_target_disciplines=rolled_back_discs,
                previous_visual_audit=visual_audit,
                vlm_critic_fn=vlm_critic_fn,
                write_reports=True,
            )
            visual_audit = scorecard.get("visual_audit")

        arbitration = run_cross_discipline_arbitration(
            substrate.project_dir,
            rev=rev,
            agent_results=par_rep.get("agents"),
            substrate=substrate,
            write_report=True,
        )
        _snapshot_workspace(sdir, substrate.draw_dir, substrate.cost_dir, snap_best, selected)

        round_history.append({
            "round": r_idx,
            "phase": "sovereign_refinement",
            "disciplines": target_discs,
            "turn_results": turn_results,
            "rolled_back_disciplines": rolled_back_discs,
            "guardrail_notes": guardrail_notes,
            "score_100": scorecard.get("score_100"),
            "visual_score_100": scorecard.get("visual_score_100"),
            "combined_score_100": scorecard.get("combined_score_100"),
            "hard_failures": list(scorecard.get("hard_failures") or []),
        })

        rem_targets = _select_disciplines_for_round(mode_in, r_idx + 1, selected, scorecard, visual_audit, arbitration)
        if not rem_targets:
            converged = True
            break

    if not paused_for_quota:
        _write_resume_state(sdir, {"resumable": False, "paused_for_quota": False, "completed": True, "next_round": None})
        _write_live_status(sdir, {
            "status": "done",
            "execution_mode": mode_in,
            "current_round": rounds_executed,
            "max_rounds": int(max_rounds),
            "phase": "completed",
            "converged": converged,
            "score_100": scorecard.get("score_100"),
            "visual_score_100": scorecard.get("visual_score_100"),
            "combined_score_100": scorecard.get("combined_score_100"),
            "disciplines": {
                d: {
                    "status": (par_rep.get("agents") or {}).get(d, {}).get("status", "UNKNOWN"),
                    "sheet_count": (par_rep.get("agents") or {}).get(d, {}).get("sheet_count", 0),
                    "score": ((scorecard.get("dimensions") or {}).get(d) or {}).get("score", 0.0),
                    "max_score": ((scorecard.get("dimensions") or {}).get(d) or {}).get("max_score", 0.0),
                }
                for d in selected
            },
        })

    final_ok = bool(
        not paused_for_quota
        and par_rep.get("ok")
        and scorecard.get("ok")
        and not scorecard.get("hard_failures")
    )
    return {
        "ok": final_ok,
        "execution_mode": mode_in,
        "rounds_executed": rounds_executed,
        "converged": converged,
        "paused_for_quota": paused_for_quota,
        "resumable": resumable,
        "workspace_dir": sdir,
        "parallel_agents": par_rep,
        "master": master_res,
        "scorecard": scorecard,
        "visual_audit": visual_audit,
        "arbitration": arbitration,
        "round_history": round_history,
        "live_status_path": os.path.join(sdir, "dossier_live_status.json"),
    }


def run_sovereign_dossier_targeted_refine(
    project_dir: str,
    rev: str = "rev1",
    *,
    sheet_code: str = "",
    instruction: str = "",
    discipline: str | None = None,
    enable_vlm: bool = True,
    provider: str = "auto",
    model: str = "auto",
    agent_turn_runner: AgentTurnFn | None = None,
    vlm_critic_fn: Callable[[list[dict[str, Any]], str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Refine one specific sheet/discipline via its Sovereign Agent, verify, render Before/After PNG, and re-grade."""
    from .master_assembler import assemble_master_dossier, render_single_sheet
    from .vlm_sheet_critic import run_vlm_dossier_visual_audit

    instr = str(instruction or "").strip()
    if not instr:
        raise ValueError("Missing instruction for dossier_targeted_refine")

    disc = str(discipline or "").strip().upper()
    if disc not in DISCIPLINE_STUDIO_FILES:
        disc = infer_discipline_for_instruction(sheet_code, instr)
    sc_code = str(sheet_code or "").strip().upper() or {
        "KT": "KT-02",
        "KC": "KC-04",
        "MEP": "ME-01-03",
        "DT": "DT-01",
    }[disc]

    substrate = prepare_shared_truth_substrate(project_dir, rev, mode="full")
    ws = prepare_sovereign_dossier_workspace(substrate.project_dir, rev, substrate=substrate, custom_instruction=instr)
    sdir = ws["workspace_dir"]
    pre_snap = os.path.join(sdir, "snapshots", "pre_refine")
    _snapshot_workspace(sdir, substrate.draw_dir, substrate.cost_dir, pre_snap, (disc,))

    safe_sc = re.sub(r"[^A-Za-z0-9_-]+", "_", sc_code)
    before_png = os.path.join(sdir, f"refine_{safe_sc}_before.png")
    try:
        before_res = render_single_sheet(substrate.project_dir, rev, sc_code, render_png=True)
        if before_res.get("png_path") and os.path.isfile(before_res["png_path"]):
            shutil.copy2(before_res["png_path"], before_png)
    except Exception:
        before_png = ""

    mod_path = os.path.join(sdir, DISCIPLINE_STUDIO_FILES[disc])
    prompt = _build_discipline_agent_prompt(
        disc,
        r_idx=1,
        sdir=sdir,
        brief_path=ws["brief_path"],
        mod_path=mod_path,
        defects=[],
        png_paths=[before_png] if before_png and os.path.isfile(before_png) else [],
        custom_instruction=instr,
        target_sheet_code=sc_code,
    )

    turn_map, all_quota = _execute_discipline_agent_turns(
        {disc: prompt},
        sdir=sdir,
        pre_snap=pre_snap,
        provider=provider,
        model=model,
        add_dirs=[sdir, substrate.draw_dir, substrate.cost_dir, substrate.rev_dir],
        agent_turn_runner=agent_turn_runner,
    )
    if all_quota:
        return {
            "ok": False,
            "paused_for_quota": True,
            "resumable": True,
            "discipline": disc,
            "sheet_code": sc_code,
            "instruction": instr,
            "turn_result": turn_map.get(disc),
        }

    rolled_back = bool(turn_map[disc].get("rolled_back_on_compile"))
    if not rolled_back:
        par_one = run_parallel_dossier_agents(
            substrate.project_dir,
            rev=rev,
            mode="full",
            disciplines=(disc,),
            parallel=False,
            use_sovereign_workspace=True,
        )
        ag_one = (par_one.get("agents") or {}).get(disc) or {}
        if not ag_one.get("ok") or not ag_one.get("all_a3_landscape", True):
            _restore_discipline_from_snapshot(sdir, substrate.draw_dir, substrate.cost_dir, pre_snap, disc, restore_pdf=True)
            run_parallel_dossier_agents(
                substrate.project_dir,
                rev=rev,
                mode="full",
                disciplines=(disc,),
                parallel=False,
                use_sovereign_workspace=True,
            )
            rolled_back = True

    master_res = assemble_master_dossier(
        substrate.project_dir,
        rev=rev,
        mode="full",
        rebuild_disciplines=False,
        parallel=True,
        run_grader=False,
    )
    vis_aud = run_vlm_dossier_visual_audit(
        substrate.project_dir,
        rev=rev,
        enable_vlm=enable_vlm,
        provider=provider,
        model=model,
        target_sheets=[(disc, sc_code)],
        vlm_critic_fn=vlm_critic_fn,
    )
    after_png = ""
    if vis_aud.get("audited_sheets"):
        cand = str(vis_aud["audited_sheets"][0].get("png_path") or "")
        if cand and os.path.isfile(cand):
            after_png = os.path.join(sdir, f"refine_{safe_sc}_after.png")
            shutil.copy2(cand, after_png)

    scorecard = grade_dossier_package(
        substrate.project_dir,
        rev=rev,
        run_cold_sla_check=False,
        run_visual_critic=True,
        enable_vlm=enable_vlm,
        vlm_provider=provider,
        vlm_model=model,
        vlm_critic_fn=vlm_critic_fn,
        write_reports=True,
    )
    _write_live_status(sdir, {
        "status": "done",
        "phase": "targeted_refine_done",
        "refined_discipline": disc,
        "refined_sheet": sc_code,
        "rolled_back": rolled_back,
        "score_100": scorecard.get("score_100"),
        "visual_score_100": scorecard.get("visual_score_100"),
    })
    return {
        "ok": bool(not rolled_back and scorecard.get("ok")),
        "discipline": disc,
        "sheet_code": sc_code,
        "instruction": instr,
        "rolled_back": rolled_back,
        "before_png": before_png,
        "after_png": after_png,
        "agent_note": turn_map[disc].get("note", ""),
        "master": master_res,
        "visual_audit": vis_aud,
        "scorecard": scorecard,
    }


__all__ = [
    "ALLOWED_EXECUTION_MODES",
    "DISCIPLINE_BUILD_FNS",
    "DISCIPLINE_STUDIO_FILES",
    "compile_workspace_discipline",
    "get_sovereign_dossier_status",
    "infer_discipline_for_instruction",
    "load_and_run_workspace_discipline",
    "prepare_sovereign_dossier_workspace",
    "run_sovereign_dossier_studio",
    "run_sovereign_dossier_targeted_refine",
]
