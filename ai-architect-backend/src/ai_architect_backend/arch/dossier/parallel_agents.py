"""Parallel 4-Discipline Dossier Agent Pipeline (`KT`, `KC`, `MEP`, `DT`).

Each of the 4 construction dossier parts is owned by an autonomous discipline agent
operating concurrently on a deep-copied snapshot of a single pre-hydrated OpenBIM
Truth Substrate (`design_spec.json`, `qto.json`, `estimate.json`, `check_report.json`).
"""
from __future__ import annotations

import copy
import datetime
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

from pypdf import PdfReader

from . import render_bridge as _rb
from . import sheet_kit as _sk
from .dossier_standard import DISCIPLINE_SPECS

ProgressFn = Callable[[str, int | float, str], None]


@dataclass
class SharedTruthSubstrate:
    project_dir: str
    rev: str
    rev_dir: str
    draw_dir: str
    cost_dir: str
    spec: dict[str, Any]
    qto: dict[str, Any]
    est: dict[str, Any]
    chk: dict[str, Any]
    f_reg: str
    f_bld: str
    company_dir: str | None = None
    mode: str = "full"
    use_sovereign_workspace: bool = True
    sovereign_dir: str = ""


@dataclass
class DisciplineAgentResult:
    agent_id: str
    discipline: str
    part_no: int
    name_vi: str
    ok: bool
    status: str
    pdf_path: str
    sheet_count: int = 0
    sheet_codes: list[str] = field(default_factory=list)
    sheet_plan: list[dict[str, Any]] = field(default_factory=list)
    all_a3_landscape: bool = False
    ledger_audit: dict[str, Any] = field(default_factory=dict)
    semantic_audit: dict[str, Any] = field(default_factory=dict)
    started_at_s: float = 0.0
    finished_at_s: float = 0.0
    elapsed_s: float = 0.0
    thread_name: str = ""
    thread_id: int = 0
    error: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _check_pdf_a3_landscape(pdf_path: str) -> tuple[bool, int, list[tuple[int, float, float]]]:
    if not pdf_path or not os.path.isfile(pdf_path):
        return False, 0, []
    rdr = PdfReader(pdf_path)
    bad: list[tuple[int, float, float]] = []
    w_exp, h_exp = _sk.A3_LANDSCAPE
    for idx, pg in enumerate(rdr.pages, 1):
        w = float(pg.mediabox.width)
        h = float(pg.mediabox.height)
        if abs(w - w_exp) > 2.5 or abs(h - h_exp) > 2.5:
            bad.append((idx, round(w, 1), round(h, 1)))
    return len(rdr.pages) > 0 and len(bad) == 0, len(rdr.pages), bad


def _sanitize_plan_items(plan: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for p in plan or []:
        if not isinstance(p, dict):
            continue
        out.append({
            "code": str(p.get("code") or ""),
            "title": str(p.get("title") or ""),
            "group": str(p.get("group") or ""),
            "kind": str(p.get("kind") or ""),
            "scale": str(p.get("scale") or ""),
            "legacy_alias": str(p.get("legacy_alias") or ""),
            "storey_id": p.get("storey_id"),
            "sheet_index": p.get("sheet_index"),
            "total_sheets": p.get("total_sheets"),
        })
    return out


def _sanitize_ledger_audit(audit: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(audit, dict):
        return {"ok": False, "pages_audited": 0, "overlap_count": -1, "overflow_count": -1}
    return {
        "ok": bool(audit.get("ok")),
        "pages_audited": int(audit.get("pages_audited") or 0),
        "total_entries": int(audit.get("total_entries") or 0),
        "total_geom_ops": int(audit.get("total_geom_ops") or 0),
        "overlap_count": int(audit.get("overlap_count") or 0),
        "overflow_count": int(audit.get("overflow_count") or 0),
        "overlaps": list(audit.get("overlaps") or [])[:10],
        "overflows": list(audit.get("overflows") or [])[:10],
    }


def prepare_shared_truth_substrate(
    project_dir: str,
    rev: str = "rev1",
    *,
    mode: str = "full",
    company_dir: str | None = None,
    allow_blender: bool | None = None,
    use_sovereign_workspace: bool = True,
) -> SharedTruthSubstrate:
    """Load and pre-hydrate unified OpenBIM Truth Substrate once before parallel agent fan-out."""
    from ..drawings_2d import _register_pdf_fonts
    from ..elec_router import build_elec_calc_report
    from ..hvac_router import route_building_hvac
    from ..mep_router import build_plumbing_hydraulic_report
    from ..rebar_bbs import compute_prelim_rebar_bbs
    from ..struct_detailing import compute_structural_detailing
    from .arch_sheets import hydrate_arch_finishes
    from .master_assembler import _ensure_spec_qto_est_chk

    pdir = os.path.abspath(project_dir)
    spec, qto, est, chk, rdir = _ensure_spec_qto_est_chk(pdir, rev)
    draw_dir = os.path.join(rdir, "drawings")
    cost_dir = os.path.join(rdir, "cost")
    os.makedirs(draw_dir, exist_ok=True)
    os.makedirs(cost_dir, exist_ok=True)

    # Pre-hydrate all discipline enrichments deterministically onto one shared snapshot
    work_spec = hydrate_arch_finishes(copy.deepcopy(spec))
    if not work_spec.get("structural_detailing"):
        compute_structural_detailing(work_spec)
    if not work_spec.get("prelim_rebar_bbs"):
        work_spec["prelim_rebar_bbs"] = compute_prelim_rebar_bbs(work_spec)
    if not work_spec.get("hvac_system"):
        work_spec = route_building_hvac(work_spec)
    if not work_spec.get("elec_calc_report"):
        work_spec["elec_calc_report"] = build_elec_calc_report(work_spec)
    if not work_spec.get("plumbing_hydraulic_report"):
        work_spec["plumbing_hydraulic_report"] = build_plumbing_hydraulic_report(work_spec)

    f_reg, f_bld = _register_pdf_fonts()
    _rb.ensure_project_3d_renders(work_spec, rdir, allow_blender=allow_blender)

    return SharedTruthSubstrate(
        project_dir=pdir,
        rev=rev,
        rev_dir=rdir,
        draw_dir=draw_dir,
        cost_dir=cost_dir,
        spec=work_spec,
        qto=copy.deepcopy(qto),
        est=copy.deepcopy(est),
        chk=copy.deepcopy(chk),
        f_reg=f_reg,
        f_bld=f_bld,
        company_dir=company_dir,
        mode=mode,
        use_sovereign_workspace=use_sovereign_workspace,
        sovereign_dir=os.path.join(rdir, "sovereign_dossier"),
    )


class BaseDossierAgent:
    """Base class for autonomous discipline dossier builder & semantic auditor agents."""

    discipline: str = ""

    def __init__(self) -> None:
        meta = DISCIPLINE_SPECS[self.discipline]
        self.agent_id = str(meta["agent_id"])
        self.part_no = int(meta["part_no"])
        self.name_vi = str(meta["name_vi"])

    def _build_and_audit(self, substrate: SharedTruthSubstrate) -> DisciplineAgentResult:
        raise NotImplementedError

    def run(self, substrate: SharedTruthSubstrate) -> DisciplineAgentResult:
        t0 = time.perf_counter()
        th = threading.current_thread()
        tid = int(getattr(th, "ident", None) or threading.get_ident())
        try:
            res = self._build_and_audit(substrate)
            t1 = time.perf_counter()
            res.started_at_s = round(t0, 6)
            res.finished_at_s = round(t1, 6)
            res.elapsed_s = round(t1 - t0, 3)
            res.thread_name = th.name
            res.thread_id = tid
            return res
        except Exception as exc:  # noqa: BLE001
            t1 = time.perf_counter()
            return DisciplineAgentResult(
                agent_id=self.agent_id,
                discipline=self.discipline,
                part_no=self.part_no,
                name_vi=self.name_vi,
                ok=False,
                status="FAILED",
                pdf_path="",
                started_at_s=round(t0, 6),
                finished_at_s=round(t1, 6),
                elapsed_s=round(t1 - t0, 3),
                thread_name=th.name,
                thread_id=tid,
                error=str(exc),
            )


class ArchDossierAgent(BaseDossierAgent):
    discipline = "KT"

    def _build_and_audit(self, substrate: SharedTruthSubstrate) -> DisciplineAgentResult:
        from .arch_sheets import generate_arch_dossier_pdf
        from .master_assembler import audit_arch_dossier_semantics

        local_spec = copy.deepcopy(substrate.spec)
        ws_py = os.path.join(substrate.sovereign_dir, "agent_kt_studio.py") if substrate.sovereign_dir else ""
        if substrate.use_sovereign_workspace and ws_py and os.path.isfile(ws_py):
            from .sovereign_dossier_studio import load_and_run_workspace_discipline

            ws_out = load_and_run_workspace_discipline(substrate.sovereign_dir, "KT", substrate)
            res = ws_out["res"]
            hydrated_spec = ws_out.get("hydrated_spec") or res.get("hydrated_spec") or local_spec
        else:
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
            hydrated_spec = res.get("hydrated_spec") or local_spec
        sem = audit_arch_dossier_semantics(hydrated_spec, res, ledger=res.get("ledger"))
        a3_ok, page_cnt, bad_pages = _check_pdf_a3_landscape(res["pdf_path"])
        led_aud = _sanitize_ledger_audit(res.get("ledger_audit"))
        ok = bool(a3_ok and led_aud["ok"] and sem.get("ok"))
        status = "PASSED" if ok else ("PASSED_WITH_WARNINGS" if (a3_ok and led_aud["ok"]) else "FAILED")
        return DisciplineAgentResult(
            agent_id=self.agent_id,
            discipline=self.discipline,
            part_no=self.part_no,
            name_vi=self.name_vi,
            ok=ok,
            status=status,
            pdf_path=res["pdf_path"],
            sheet_count=int(res.get("sheet_count") or page_cnt),
            sheet_codes=[str(x) for x in (res.get("sheet_codes") or [])],
            sheet_plan=_sanitize_plan_items(res.get("sheet_plan") or []),
            all_a3_landscape=a3_ok,
            ledger_audit=led_aud,
            semantic_audit=sem,
            extra={"bad_a3_pages": bad_pages},
        )


class StructDossierAgent(BaseDossierAgent):
    discipline = "KC"

    def _build_and_audit(self, substrate: SharedTruthSubstrate) -> DisciplineAgentResult:
        from .master_assembler import audit_struct_dossier_semantics
        from .struct_sheets import generate_struct_dossier_pdf

        local_spec = copy.deepcopy(substrate.spec)
        ws_py = os.path.join(substrate.sovereign_dir, "agent_kc_studio.py") if substrate.sovereign_dir else ""
        if substrate.use_sovereign_workspace and ws_py and os.path.isfile(ws_py):
            from .sovereign_dossier_studio import load_and_run_workspace_discipline

            ws_out = load_and_run_workspace_discipline(substrate.sovereign_dir, "KC", substrate)
            res = ws_out["res"]
            hydrated_spec = ws_out.get("hydrated_spec") or local_spec
        else:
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
            hydrated_spec = local_spec
        sem = audit_struct_dossier_semantics(hydrated_spec, res, ledger=res.get("ledger"))
        a3_ok, page_cnt, bad_pages = _check_pdf_a3_landscape(res["pdf_path"])
        led_aud = _sanitize_ledger_audit(res.get("ledger_audit"))
        ok = bool(a3_ok and led_aud["ok"] and sem.get("ok"))
        status = "PASSED" if ok else ("PASSED_WITH_WARNINGS" if (a3_ok and led_aud["ok"]) else "FAILED")
        return DisciplineAgentResult(
            agent_id=self.agent_id,
            discipline=self.discipline,
            part_no=self.part_no,
            name_vi=self.name_vi,
            ok=ok,
            status=status,
            pdf_path=res["pdf_path"],
            sheet_count=int(res.get("sheet_count") or page_cnt),
            sheet_codes=[str(x) for x in (res.get("sheet_codes") or [])],
            sheet_plan=_sanitize_plan_items(res.get("sheet_plan") or []),
            all_a3_landscape=a3_ok,
            ledger_audit=led_aud,
            semantic_audit=sem,
            extra={
                "bad_a3_pages": bad_pages,
                "bbs_approved": bool(res.get("bbs_approved")),
                "summary_matrix_total_kg": res.get("summary_matrix_total_kg"),
            },
        )


class MepDossierAgent(BaseDossierAgent):
    discipline = "MEP"

    def _build_and_audit(self, substrate: SharedTruthSubstrate) -> DisciplineAgentResult:
        from .master_assembler import audit_mep_dossier_semantics
        from .mep_sheets import generate_mep_dossier_pdf

        local_spec = copy.deepcopy(substrate.spec)
        ws_py = os.path.join(substrate.sovereign_dir, "agent_mep_studio.py") if substrate.sovereign_dir else ""
        if substrate.use_sovereign_workspace and ws_py and os.path.isfile(ws_py):
            from .sovereign_dossier_studio import load_and_run_workspace_discipline

            ws_out = load_and_run_workspace_discipline(substrate.sovereign_dir, "MEP", substrate)
            res = ws_out["res"]
            hydrated_spec = ws_out.get("hydrated_spec") or local_spec
        else:
            res = generate_mep_dossier_pdf(
                local_spec,
                copy.deepcopy(substrate.qto),
                copy.deepcopy(substrate.est),
                substrate.draw_dir,
                f_reg=substrate.f_reg,
                f_bld=substrate.f_bld,
            )
            hydrated_spec = local_spec
        sem = audit_mep_dossier_semantics(hydrated_spec, res, ledger=res.get("ledger"))
        a3_ok, page_cnt, bad_pages = _check_pdf_a3_landscape(res["pdf_path"])
        led_aud = _sanitize_ledger_audit(res.get("ledger_audit"))
        ok = bool(a3_ok and led_aud["ok"] and sem.get("ok"))
        status = "PASSED" if ok else ("PASSED_WITH_WARNINGS" if (a3_ok and led_aud["ok"]) else "FAILED")
        return DisciplineAgentResult(
            agent_id=self.agent_id,
            discipline=self.discipline,
            part_no=self.part_no,
            name_vi=self.name_vi,
            ok=ok,
            status=status,
            pdf_path=res["pdf_path"],
            sheet_count=int(res.get("sheet_count") or page_cnt),
            sheet_codes=[str(x) for x in (res.get("sheet_codes") or [])],
            sheet_plan=_sanitize_plan_items(res.get("sheet_plan") or []),
            all_a3_landscape=a3_ok,
            ledger_audit=led_aud,
            semantic_audit=sem,
            extra={
                "bad_a3_pages": bad_pages,
                "legacy_sheet_codes": list(res.get("legacy_sheet_codes") or []),
                "wc_detail_codes": list(res.get("wc_detail_codes") or []),
            },
        )


class BoqDossierAgent(BaseDossierAgent):
    discipline = "DT"

    def _build_and_audit(self, substrate: SharedTruthSubstrate) -> DisciplineAgentResult:
        from .boq_sheets import generate_boq_dossier_pdf
        from .master_assembler import audit_boq_dossier_semantics

        local_spec = copy.deepcopy(substrate.spec)
        local_qto = copy.deepcopy(substrate.qto)
        local_est = copy.deepcopy(substrate.est)
        dt_pdf = os.path.join(substrate.cost_dir, "Ho_So_Du_Toan_A3.pdf")
        draw_copy = os.path.join(substrate.draw_dir, "Ho_So_Du_Toan_A3.pdf")
        ws_py = os.path.join(substrate.sovereign_dir, "agent_dt_studio.py") if substrate.sovereign_dir else ""
        if substrate.use_sovereign_workspace and ws_py and os.path.isfile(ws_py):
            from .sovereign_dossier_studio import load_and_run_workspace_discipline

            ws_out = load_and_run_workspace_discipline(substrate.sovereign_dir, "DT", substrate)
            res = ws_out["res"]
            local_spec = ws_out.get("local_spec") or local_spec
            local_qto = ws_out.get("local_qto") or local_qto
            local_est = ws_out.get("local_est") or local_est
            draw_copy = ws_out.get("draw_copy") or draw_copy
        else:
            res = generate_boq_dossier_pdf(
                local_qto,
                local_est,
                dt_pdf,
                spec=local_spec,
                copy_to_drawings_path=draw_copy,
                company_dir=substrate.company_dir,
            )
        sem = audit_boq_dossier_semantics(local_spec, local_qto, local_est, res, ledger=res.get("ledger"))
        a3_ok, page_cnt, bad_pages = _check_pdf_a3_landscape(res["pdf_path"])
        led_aud = _sanitize_ledger_audit(res.get("ledger_audit"))
        ok = bool(a3_ok and led_aud["ok"] and sem.get("ok"))
        status = "PASSED" if ok else ("PASSED_WITH_WARNINGS" if (a3_ok and led_aud["ok"]) else "FAILED")
        return DisciplineAgentResult(
            agent_id=self.agent_id,
            discipline=self.discipline,
            part_no=self.part_no,
            name_vi=self.name_vi,
            ok=ok,
            status=status,
            pdf_path=res["pdf_path"],
            sheet_count=int(res.get("sheet_count") or page_cnt),
            sheet_codes=[str(x) for x in (res.get("sheet_codes") or [])],
            sheet_plan=_sanitize_plan_items(res.get("sheet_plan") or []),
            all_a3_landscape=a3_ok,
            ledger_audit=led_aud,
            semantic_audit=sem,
            extra={"bad_a3_pages": bad_pages, "copy_path": draw_copy},
        )


AGENT_REGISTRY: dict[str, type[BaseDossierAgent]] = {
    "KT": ArchDossierAgent,
    "KC": StructDossierAgent,
    "MEP": MepDossierAgent,
    "DT": BoqDossierAgent,
}


def run_parallel_dossier_agents(
    project_dir: str,
    rev: str = "rev1",
    *,
    mode: str = "full",
    disciplines: tuple[str, ...] | list[str] = ("KT", "KC", "MEP", "DT"),
    company_dir: str | None = None,
    max_workers: int = 4,
    parallel: bool = True,
    allow_blender: bool | None = None,
    use_sovereign_workspace: bool = True,
    progress_cb: ProgressFn | None = None,
) -> dict[str, Any]:
    """Execute independent KT, KC, MEP, and DT dossier agents concurrently on a shared truth substrate."""
    wall_t0 = time.perf_counter()
    selected = [str(d).upper() for d in disciplines if str(d).upper() in AGENT_REGISTRY]
    if not selected:
        selected = ["KT", "KC", "MEP", "DT"]

    if progress_cb:
        progress_cb("dossier_preflight", 10, "Đang nạp & đồng bộ Truth Substrate cho 4 luồng agent song song...")

    substrate = prepare_shared_truth_substrate(
        project_dir,
        rev,
        mode=mode,
        company_dir=company_dir,
        allow_blender=allow_blender,
        use_sovereign_workspace=use_sovereign_workspace,
    )

    agents = [AGENT_REGISTRY[d]() for d in selected]
    results_map: dict[str, DisciplineAgentResult] = {}

    if parallel and len(agents) > 1:
        with ThreadPoolExecutor(max_workers=min(max_workers, len(agents)), thread_name_prefix="dossier_agent_") as pool:
            fut_map = {pool.submit(ag.run, substrate): ag for ag in agents}
            done_cnt = 0
            for fut in as_completed(fut_map):
                ag = fut_map[fut]
                try:
                    res = fut.result()
                except Exception as exc:  # noqa: BLE001
                    res = DisciplineAgentResult(
                        agent_id=ag.agent_id,
                        discipline=ag.discipline,
                        part_no=ag.part_no,
                        name_vi=ag.name_vi,
                        ok=False,
                        status="FAILED",
                        pdf_path="",
                        error=str(exc),
                    )
                results_map[ag.discipline] = res
                done_cnt += 1
                if progress_cb:
                    pct = 15 + round((done_cnt / len(agents)) * 70)
                    progress_cb(
                        f"dossier_{ag.agent_id}",
                        pct,
                        f"[{ag.discipline}] {ag.name_vi}: {res.sheet_count} tờ ({res.elapsed_s:.2f}s, {res.status})",
                    )
    else:
        for idx_a, ag in enumerate(agents, 1):
            res = ag.run(substrate)
            results_map[ag.discipline] = res
            if progress_cb:
                pct = 15 + round((idx_a / len(agents)) * 70)
                progress_cb(
                    f"dossier_{ag.agent_id}",
                    pct,
                    f"[{ag.discipline}] {ag.name_vi}: {res.sheet_count} tờ ({res.elapsed_s:.2f}s, {res.status})",
                )

    wall_t1 = time.perf_counter()
    total_wall_s = round(wall_t1 - wall_t0, 3)

    ordered_results = [results_map[d] for d in selected if d in results_map]
    thread_ids = {r.thread_id for r in ordered_results if r.thread_id}
    overlap_detected = False
    for i, a in enumerate(ordered_results):
        for b in ordered_results[i + 1 :]:
            if max(a.started_at_s, b.started_at_s) < min(a.finished_at_s, b.finished_at_s):
                overlap_detected = True
                break
        if overlap_detected:
            break

    sum_agent_elapsed = round(sum(r.elapsed_s for r in ordered_results), 3)
    speedup_ratio = round(sum_agent_elapsed / max(0.001, total_wall_s), 2)
    all_ok = all(r.ok for r in ordered_results)

    agents_json = {d: results_map[d].to_dict() for d in selected if d in results_map}
    report = {
        "ok": all_ok,
        "schema": "ai_architect.parallel_dossier_agents.v1",
        "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "project_dir": substrate.project_dir,
        "rev": rev,
        "mode": mode,
        "parallel_requested": bool(parallel),
        "disciplines_run": selected,
        "concurrency": {
            "distinct_threads": len(thread_ids),
            "parallel_overlap_detected": overlap_detected,
            "sum_agent_elapsed_s": sum_agent_elapsed,
            "total_wall_s": total_wall_s,
            "speedup_ratio": speedup_ratio,
        },
        "agents": agents_json,
    }
    report_path = os.path.join(substrate.draw_dir, "dossier_parallel_agents_report.json")
    with open(report_path, "w", encoding="utf-8") as rf:
        json.dump(report, rf, ensure_ascii=False, indent=2)
    report["report_path"] = report_path
    return report


__all__ = [
    "AGENT_REGISTRY",
    "ArchDossierAgent",
    "BaseDossierAgent",
    "BoqDossierAgent",
    "DisciplineAgentResult",
    "MepDossierAgent",
    "SharedTruthSubstrate",
    "StructDossierAgent",
    "prepare_shared_truth_substrate",
    "run_parallel_dossier_agents",
]
