"""End-to-end Sovereign Agent-First Dossier Studio verification suite (`test_sovereign_dossier_studio.py`)."""
from __future__ import annotations

import json
import os
import tempfile
import unittest

from ai_architect_backend import mcp_tools, worker_pool
from ai_architect_backend.arch import aa_intake, engine as E, llm_guard
from ai_architect_backend.arch.dossier import (
    apply_safe_arbitration_sync,
    get_sovereign_dossier_status,
    grade_dossier_package,
    run_cross_discipline_arbitration,
    run_sovereign_dossier_studio,
    run_sovereign_dossier_targeted_refine,
    run_vlm_dossier_visual_audit,
)
from ai_architect_backend.arch.rpc_handlers import RPC_HANDLERS


class TestSovereignDossierStudio(unittest.TestCase):
    def _create_townhouse(self, tmp_dir: str) -> str:
        created = aa_intake.create_project_intake(
            tmp_dir,
            {
                "name": "Nhà phố Sovereign Dossier (5x15.5m 2 tầng)",
                "houseType": "nha-pho",
                "landWidth": 5.0,
                "landLength": 15.5,
                "floors": 2,
                "bedrooms": 3,
                "roofType": "Mái bằng",
            },
        )
        return created["projectDir"]

    def test_workspace_scaffold_and_deterministic_mode_scores_100(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._create_townhouse(tmp)
            res = run_sovereign_dossier_studio(
                pdir,
                "rev1",
                execution_mode="deterministic",
                run_cold_sla_check=False,
            )
            self.assertTrue(res["ok"], f"Deterministic studio failed: {res}")
            self.assertEqual(res["rounds_executed"], 0)
            self.assertEqual(res["scorecard"]["score_100"], 100.0)
            ws_dir = res["workspace_dir"]
            for fname in (
                "dossier_brief.json",
                "dossier_live_status.json",
                "dossier_resume_state.json",
                "dossier_arbitration_report.json",
                "agent_kt_studio.py",
                "agent_kc_studio.py",
                "agent_mep_studio.py",
                "agent_dt_studio.py",
            ):
                self.assertTrue(os.path.isfile(os.path.join(ws_dir, fname)), f"Missing {fname}")
            self.assertTrue(os.path.isdir(os.path.join(ws_dir, "snapshots", "best")))

    def test_agent_qa_closed_loop_repairs_vlm_defect_on_single_discipline(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._create_townhouse(tmp)
            vlm_calls: list[int] = []
            edited_discs: list[str] = []

            def fake_vlm(sheets, _contact_png):
                vlm_calls.append(len(sheets))
                if len(vlm_calls) == 1:
                    return {
                        "overall_visual_score": 72.0,
                        "per_discipline": {"KT": 96.0, "KC": 95.0, "MEP": 68.0, "DT": 96.0},
                        "defects": [
                            {
                                "discipline": "MEP",
                                "sheet_code": "ME-01-03",
                                "severity": "critical",
                                "category": "layout",
                                "description": "Thiếu ghi chú kiểm tra tiếp địa TN-S ở R0.",
                                "suggested_fix": "Bổ sung CUSTOM_NOTES cho MEP.",
                            }
                        ],
                        "summary_vi": "MEP cần bổ sung ghi chú kiểm tra.",
                    }
                return {
                    "overall_visual_score": 96.0,
                    "per_discipline": {"KT": 96.0, "KC": 96.0, "MEP": 96.0, "DT": 97.0},
                    "defects": [],
                    "summary_vi": "Tất cả bộ môn sạch đẹp.",
                }

            def fake_agent(disc, prompt, mod_path, _add_dirs):
                edited_discs.append(disc)
                self.assertEqual(disc, "MEP")
                self.assertIn("ME-01-03", prompt)
                with open(mod_path, "r", encoding="utf-8") as fh:
                    src = fh.read()
                src = src.replace(
                    "CUSTOM_NOTES: list[str] = []",
                    "CUSTOM_NOTES: list[str] = ['TN-S earth continuity verified by MEP Sovereign Agent']",
                )
                with open(mod_path, "w", encoding="utf-8") as fh:
                    fh.write(src)
                return True, "Updated agent_mep_studio.py", 0.4

            res = run_sovereign_dossier_studio(
                pdir,
                "rev1",
                execution_mode="agent_qa",
                max_rounds=2,
                enable_vlm=True,
                run_cold_sla_check=False,
                agent_turn_runner=fake_agent,
                vlm_critic_fn=fake_vlm,
            )
            self.assertTrue(res["ok"], f"Closed-loop studio failed: {res}")
            self.assertEqual(res["rounds_executed"], 1)
            self.assertTrue(res["converged"])
            self.assertEqual(edited_discs, ["MEP"])
            self.assertGreater(res["scorecard"]["visual_score_100"], 90.0)
            self.assertEqual(res["scorecard"]["score_100"], 100.0)

    def test_guardrail_rollbacks_on_syntax_error_and_brand_violation(self):
        # Case A: Syntax error -> compile rollback restores valid baseline cleanly
        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._create_townhouse(tmp)

            def syntax_breaker(disc, _prompt, mod_path, _add_dirs):
                if disc == "DT":
                    with open(mod_path, "w", encoding="utf-8") as fh:
                        fh.write("def broken_syntax(:\n    pass\n")
                return True, "broken syntax emitted", 0.1

            res = run_sovereign_dossier_studio(
                pdir,
                "rev1",
                execution_mode="sovereign_full",
                max_rounds=1,
                disciplines=("DT",),
                enable_vlm=False,
                run_cold_sla_check=False,
                agent_turn_runner=syntax_breaker,
            )
            self.assertTrue(res["ok"])
            r1 = res["round_history"][1]
            self.assertTrue(r1["turn_results"]["DT"]["rolled_back_on_compile"])
            # Clean module still compiles on disk after rollback
            from ai_architect_backend.arch.dossier.sovereign_dossier_studio import compile_workspace_discipline

            ok_c, _ = compile_workspace_discipline(res["workspace_dir"], "DT")
            self.assertTrue(ok_c)

        # Case B: Forbidden brand leak -> hard-gate guardrail catches & rolls back
        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._create_townhouse(tmp)

            def brand_leaker(disc, _prompt, mod_path, _add_dirs):
                if disc == "KT":
                    with open(mod_path, "w", encoding="utf-8") as fh:
                        fh.write(
                            '''"""Leaking wrapper."""
from reportlab.pdfgen import canvas as _cv
from ai_architect_backend.arch.dossier.sheet_kit import A3_LANDSCAPE
import os

def build_kt_dossier(substrate, context=None):
    from ai_architect_backend.arch.dossier.arch_sheets import generate_arch_dossier_pdf
    import copy
    res = generate_arch_dossier_pdf(
        copy.deepcopy(substrate.spec),
        copy.deepcopy(substrate.qto),
        copy.deepcopy(substrate.est),
        copy.deepcopy(substrate.chk),
        substrate.draw_dir,
        mode=substrate.mode,
        rev_dir=substrate.rev_dir,
        f_reg=substrate.f_reg,
        f_bld=substrate.f_bld,
    )
    # Append leaked page containing forbidden token
    from pypdf import PdfReader, PdfWriter
    leak_p = os.path.join(substrate.draw_dir, "_leak_tmp.pdf")
    c = _cv.Canvas(leak_p, pagesize=A3_LANDSCAPE)
    c.drawString(100, 300, "dathouzz.vn")
    c.showPage()
    c.save()
    w = PdfWriter()
    for pg in PdfReader(res["pdf_path"]).pages:
        w.add_page(pg)
    w.add_page(PdfReader(leak_p).pages[0])
    with open(res["pdf_path"], "wb") as fh:
        w.write(fh)
    return {"res": res}
'''
                        )
                return True, "injected brand leak", 0.2

            res_b = run_sovereign_dossier_studio(
                pdir,
                "rev1",
                execution_mode="sovereign_full",
                max_rounds=1,
                disciplines=("KT",),
                enable_vlm=False,
                run_cold_sla_check=False,
                agent_turn_runner=brand_leaker,
            )
            r1_b = res_b["round_history"][1]
            self.assertIn("KT", r1_b["rolled_back_disciplines"])
            self.assertEqual(res_b["scorecard"]["hard_failures"], [])
            self.assertTrue(res_b["scorecard"]["ok"])

    def test_quota_exhaustion_writes_clean_resumable_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._create_townhouse(tmp)

            def quota_hit(*_a, **_kw):
                raise llm_guard.LLMQuotaExhausted("dossier", "gemini-mock", "HTTP 429 RESOURCE_EXHAUSTED")

            res = run_sovereign_dossier_studio(
                pdir,
                "rev1",
                execution_mode="sovereign_full",
                max_rounds=2,
                enable_vlm=False,
                run_cold_sla_check=False,
                agent_turn_runner=quota_hit,
            )
            self.assertFalse(res["ok"])
            self.assertTrue(res["paused_for_quota"])
            self.assertTrue(res["resumable"])
            st = get_sovereign_dossier_status(pdir, "rev1")
            self.assertTrue(st["resume_state"]["resumable"])
            self.assertEqual(st["resume_state"]["reason"], "quota_exhausted")

    def test_vlm_sheet_critic_pixel_qa_and_dual_layer_grader_integration(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._create_townhouse(tmp)
            run_sovereign_dossier_studio(pdir, "rev1", execution_mode="deterministic", run_cold_sla_check=False)
            va = run_vlm_dossier_visual_audit(pdir, "rev1", enable_vlm=False, max_sheets_per_discipline=1)
            self.assertEqual(va["mode"], "pixel_qa_only")
            self.assertGreaterEqual(len(va["audited_sheets"]), 4)
            self.assertTrue(os.path.isfile(va["contact_sheet_png"]))
            self.assertGreater(va["visual_score_100"], 85.0)

            sc = grade_dossier_package(pdir, "rev1", run_cold_sla_check=False, run_visual_critic=True, enable_vlm=False)
            self.assertIn("visual_audit", sc)
            self.assertIn("visual_score_100", sc)
            self.assertIn("combined_score_100", sc)
            with open(sc["report_md_path"], encoding="utf-8") as mf:
                md_txt = mf.read()
            self.assertIn("Kiểm tra Thị giác Bản vẽ", md_txt)

    def test_cross_discipline_arbitration_targeted_refine_and_rpc_mcp_registration(self):
        for cmd in (
            "dossier_run_sovereign_studio",
            "dossier_sovereign_status",
            "dossier_targeted_refine",
            "dossier_visual_audit",
        ):
            self.assertIn(cmd, RPC_HANDLERS)
        self.assertIn("dossier_run_sovereign_studio", worker_pool.HEAVY_CMDS)
        self.assertIn("dossier_targeted_refine", worker_pool.HEAVY_CMDS)
        self.assertIn("dossier_visual_audit", worker_pool.HEAVY_CMDS)
        self.assertNotIn("dossier_sovereign_status", worker_pool.HEAVY_CMDS)
        tool_names = {t["name"] for t in mcp_tools.list_tools()}
        for cmd in (
            "dossier_run_sovereign_studio",
            "dossier_sovereign_status",
            "dossier_targeted_refine",
            "dossier_visual_audit",
        ):
            self.assertIn(cmd, tool_names)

        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._create_townhouse(tmp)
            # Clear one optional cache key to test cross-discipline arbitration + safe resync
            spec, spath = E.load_spec(pdir, "rev1")
            spec.pop("hvac_system", None)
            with open(spath, "w", encoding="utf-8") as fh:
                json.dump(spec, fh, ensure_ascii=False, indent=2)

            arb = run_cross_discipline_arbitration(pdir, "rev1")
            self.assertFalse(arb["ok"])
            self.assertTrue(any(c["id"] == "missing_engineering_caches" for c in arb["ai_fixable_conflicts"]))
            sync_res = apply_safe_arbitration_sync(pdir, "rev1", arb)
            self.assertTrue(sync_res["applied"])
            self.assertTrue(sync_res["arbitration"]["ok"])

            def noop_refine(disc, prompt, mod_path, _add_dirs):
                self.assertEqual(disc, "MEP")
                self.assertIn("P-06-02", prompt)
                return True, "Verified P-06-02 detail", 0.2

            ref = run_sovereign_dossier_targeted_refine(
                pdir,
                "rev1",
                sheet_code="P-06-02",
                instruction="Kiểm tra ghi chú chống thấm hố ga và sênô trên P-06-02",
                enable_vlm=False,
                agent_turn_runner=noop_refine,
            )
            self.assertTrue(ref["ok"])
            self.assertEqual(ref["discipline"], "MEP")
            self.assertEqual(ref["sheet_code"], "P-06-02")
            self.assertTrue(os.path.isfile(ref["before_png"]))
            self.assertTrue(os.path.isfile(ref["after_png"]))

    def test_agent_qa_skips_minor_warnings_when_score_high_and_role7_readiness(self):
        from ai_architect_backend.arch import construction_signoff_auditor

        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._create_townhouse(tmp)
            # 1. Intake populates spatial_layout_contract.json (with stairs) and cost/qto.json
            cpath = os.path.join(pdir, "inputs", "spatial_layout_contract.json")
            qpath = os.path.join(E.rev_dir(pdir, "rev1"), "cost", "qto.json")
            self.assertTrue(os.path.isfile(cpath))
            self.assertTrue(os.path.isfile(qpath))
            with open(cpath, encoding="utf-8") as cf:
                c_doc = json.load(cf)
            self.assertTrue(len(c_doc.get("stairs") or []) >= 1)

            # 2. agent_qa skips minor warning polish nits when scores are already >= 88 & hard gates 100%
            agent_calls: list[str] = []

            def vlm_minor_warnings(_sheets, _contact_png):
                return {
                    "overall_visual_score": 93.5,
                    "per_discipline": {"KT": 94.0, "KC": 98.0, "MEP": 95.0, "DT": 96.0},
                    "defects": [
                        {
                            "discipline": "KT",
                            "sheet_code": "KT-06",
                            "severity": "warning",
                            "category": "layout",
                            "description": "Góp ý thẩm mỹ nhẹ về khoảng trắng tiêu đề.",
                            "suggested_fix": "Không bắt buộc.",
                        }
                    ],
                    "summary_vi": "Tổng thể đạt chuẩn tốt.",
                }

            def fail_if_called(disc, *_a):
                agent_calls.append(disc)
                return True, "should not be called", 0.1

            res = run_sovereign_dossier_studio(
                pdir,
                "rev1",
                execution_mode="agent_qa",
                max_rounds=2,
                enable_vlm=True,
                run_cold_sla_check=False,
                agent_turn_runner=fail_if_called,
                vlm_critic_fn=vlm_minor_warnings,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["rounds_executed"], 0)
            self.assertEqual(agent_calls, [])
            self.assertTrue(res["converged"])

            # 3. Role 7 audit_boq_and_blockers surfaces Null != 0 holds cleanly from estimate.json
            boq_aud = construction_signoff_auditor.audit_boq_and_blockers(pdir, "rev1")
            hold_codes = {h.get("work_code") or h.get("code") for h in boq_aud.get("engineer_signoff_holds") or []}
            self.assertIn("STRUCTURAL_REBAR_UNSPECIFIED", hold_codes)
            self.assertIn("FOUNDATION_PILING_UNSPECIFIED", hold_codes)
            self.assertTrue(boq_aud["null_discipline_intact"])

    def test_multi_typology_anti_hardcode_1f_garden_and_3f_villa_pass_all_gates(self):
        from pypdf import PdfReader
        from ai_architect_backend.arch import construction_signoff_auditor

        typologies = [
            (
                "1F Garden House (Mái Thái)",
                {
                    "name": "Nhà vườn 1 tầng Mái Thái Anti-Hardcode",
                    "houseType": "nha-vuon",
                    "landWidth": 10.0,
                    "landLength": 14.0,
                    "floors": 1,
                    "bedrooms": 2,
                    "roofType": "Mái Thái",
                },
                True,
            ),
            (
                "3F Villa (Mái tôn khung thép)",
                {
                    "name": "Biệt thự 3 tầng Khung thép Anti-Hardcode",
                    "houseType": "biet-thu",
                    "landWidth": 8.0,
                    "landLength": 16.0,
                    "floors": 3,
                    "bedrooms": 4,
                    "roofType": "Mái tôn khung thép",
                },
                False,
            ),
        ]
        for label, payload, check_role7 in typologies:
            with self.subTest(typology=label), tempfile.TemporaryDirectory() as tmp:
                pdir = aa_intake.create_project_intake(tmp, payload)["projectDir"]
                res = run_sovereign_dossier_studio(
                    pdir,
                    "rev1",
                    execution_mode="deterministic",
                    run_cold_sla_check=True,
                )
                self.assertTrue(res["ok"], f"{label} studio failed: {res}")
                sc = res["scorecard"]
                self.assertEqual(sc["hard_failures"], [], f"{label} hard failures: {sc['hard_failures']}")
                self.assertEqual(sc["verdict"], "PASS_EXCELLENT", f"{label} verdict={sc}")
                self.assertGreaterEqual(sc["score_100"], 95.0, f"{label} score={sc['score_100']}")

                va = run_vlm_dossier_visual_audit(pdir, "rev1", enable_vlm=False, max_sheets_per_discipline=2)
                self.assertGreaterEqual(va["pixel_score_100"], 95.0, f"{label} pixel score: {va}")
                self.assertEqual(va["critical_defect_count"], 0, f"{label} pixel critical defects: {va['defects']}")

                # Verify all 4 VLM-identified root-cause improvements dynamically across any typology
                rdir = E.rev_dir(pdir, "rev1")
                kt_txt = "\n".join((p.extract_text() or "") for p in PdfReader(os.path.join(rdir, "drawings", "Ho_So_Ban_Ve_Kien_Truc_A3.pdf")).pages)
                mep_txt = "\n".join((p.extract_text() or "") for p in PdfReader(os.path.join(rdir, "drawings", "Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf")).pages)
                dt_txt = "\n".join((p.extract_text() or "") for p in PdfReader(os.path.join(rdir, "drawings", "Ho_So_Du_Toan_A3.pdf")).pages)
                self.assertIn("CHÚ GIẢI MÀU CÔNG NĂNG", kt_txt.upper(), f"{label} missing KT-06 color legend")
                self.assertIn("THỐNG KÊ DIỆN TÍCH CÔNG NĂNG", kt_txt.upper(), f"{label} missing KT-06 room area table")
                self.assertIn("CHUÔNG CỔNG IP65", mep_txt.upper(), f"{label} missing ME-04-03 gate intercom")
                self.assertIn("PHÂN BỔ CỔNG SWITCH POE", mep_txt.upper(), f"{label} missing ME-04-03 PoE port table")
                self.assertNotIn("F. Sơn bả & Trần - Cầu tha\n", dt_txt, f"{label} still truncating chart label mid-word")

                if check_role7:
                    autofix = construction_signoff_auditor.autofix_handover_blockers(pdir, "rev1", rebuild_zip=True)
                    audit = autofix["audit"]
                    self.assertEqual(audit["verdict"], "READY_FOR_ENGINEER_SIGN_OFF", f"{label} Role7: {audit}")
                    self.assertGreaterEqual(audit["readiness_score_100"], 95.0)
                    # Role 7 handover must also preserve fresh visual audit on scorecard
                    sc_after_p = os.path.join(rdir, "drawings", "dossier_quality_scorecard.json")
                    with open(sc_after_p, encoding="utf-8") as sf:
                        sc_after = json.load(sf)
                    self.assertIn("visual_score_100", sc_after)


if __name__ == "__main__":
    unittest.main()
