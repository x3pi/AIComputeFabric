"""Automated Parallel 4-Discipline Agent & 100-Point Benchmark Grading Suite."""
from __future__ import annotations

import json
import os
import tempfile
import unittest

from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas as pdf_canvas

from ai_architect_backend import mcp_tools, worker_pool
from ai_architect_backend.arch import (
    aa_intake,
    construction_signoff_auditor,
    cost_vn,
    engine as E,
    qto_engine,
    struct_detailing,
)
from ai_architect_backend.arch.dossier import (
    VN_DOSSIER_STANDARD_V1,
    grade_dossier_package,
    run_parallel_dossier_agents,
)
from ai_architect_backend.arch.dossier.master_assembler import (
    assemble_master_dossier,
    audit_mep_dossier_semantics,
    plan_full_dossier,
    render_single_sheet,
)
from ai_architect_backend.arch.dossier.mep_sheets import generate_mep_dossier_pdf, plan_mep_sheets
from ai_architect_backend.arch.dossier.sheet_kit import A3_LANDSCAPE
from ai_architect_backend.arch.rpc_handlers import RPC_HANDLERS


class TestDossierParallelAndGrading(unittest.TestCase):
    def _create_1526_townhouse(self, tmp_dir: str) -> tuple[str, dict]:
        created = aa_intake.create_project_intake(
            tmp_dir,
            {
                "name": "Nhà phố Chuẩn 1526 (5x15.5m 2 tầng)",
                "houseType": "nha-pho",
                "landWidth": 5.0,
                "landLength": 15.5,
                "floors": 2,
                "bedrooms": 3,
                "roofType": "Mái bằng",
            },
        )
        pdir = created["projectDir"]
        spec, _ = E.load_spec(pdir, "rev1")
        return pdir, spec

    def test_parallel_4_discipline_agents_concurrent_execution_and_thread_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir, _ = self._create_1526_townhouse(tmp)
            rep = run_parallel_dossier_agents(pdir, "rev1", parallel=True)
            self.assertTrue(rep["ok"], f"Parallel agents failed: {rep}")
            conc = rep["concurrency"]
            self.assertGreaterEqual(conc["distinct_threads"], 2, f"Expected >=2 threads: {conc}")
            self.assertTrue(conc["parallel_overlap_detected"], f"Expected real concurrent overlap: {conc}")

            for disc in ("KT", "KC", "MEP", "DT"):
                ag = rep["agents"][disc]
                self.assertTrue(ag["ok"], f"Agent {disc} failed: {ag}")
                self.assertTrue(os.path.isfile(ag["pdf_path"]))
                self.assertTrue(ag["all_a3_landscape"])
                self.assertTrue(ag["ledger_audit"]["ok"], f"{disc} ledger issues: {ag['ledger_audit']}")
                self.assertEqual(ag["ledger_audit"]["overlap_count"], 0)
                self.assertEqual(ag["ledger_audit"]["overflow_count"], 0)
                self.assertTrue(ag["semantic_audit"]["ok"], f"{disc} semantic issues: {ag['semantic_audit']}")

    def test_benchmark_grading_1526_townhouse_prelim_scores_excellent(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir, _ = self._create_1526_townhouse(tmp)
            asm = assemble_master_dossier(pdir, "rev1", parallel=True, run_grader=True)
            self.assertTrue(asm["ok"])
            self.assertIsNotNone(asm.get("parallel_agents"))
            self.assertIsNotNone(asm.get("quality_scorecard"))

            sc = grade_dossier_package(pdir, "rev1", run_cold_sla_check=True, write_reports=True)
            print(
                f"\n[BENCHMARK 1526 TOWNHOUSE PRELIM] Score={sc['score_100']}/100 ({sc['verdict']}) | "
                + ", ".join(f"{k}={v['score']}/{v['max_score']}" for k, v in sc["dimensions"].items())
            )
            self.assertEqual(sc["hard_failures"], [], f"Unexpected hard failures: {sc['hard_failures']}")
            self.assertEqual(sc["verdict"], "PASS_EXCELLENT", f"Findings: {sc['findings']}")
            self.assertGreaterEqual(sc["score_100"], 90.0)
            for disc in ("KT", "KC", "MEP", "DT"):
                dim = sc["dimensions"][disc]
                self.assertGreaterEqual(dim["score"], 0.85 * dim["max_score"], f"{disc} below 85%: {dim}")
            self.assertTrue(os.path.isfile(sc["report_json_path"]))
            self.assertTrue(os.path.isfile(sc["report_md_path"]))
            self.assertGreater(os.path.getsize(sc["report_md_path"]), 200)

    def test_benchmark_grading_villa_steel_roof_and_approved_bbs(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Biệt thự 3 tầng Mái tôn Kèo thép",
                    "houseType": "biet-thu",
                    "landWidth": 8.0,
                    "landLength": 16.0,
                    "floors": 3,
                    "bedrooms": 4,
                    "roofType": "Mái tôn",
                },
            )
            pdir = created["projectDir"]
            spec, spath = E.load_spec(pdir, "rev1")
            spec.setdefault("exterior", {})["roofType"] = "Mái tôn khung kèo thép"
            spec["exterior"]["roofKind"] = "pitched"
            struct_detailing.compute_structural_detailing(spec)
            draft_bars = (spec.get("structural_detailing") or {}).get("draft_bbs_template_bars") or []
            struct_detailing.apply_engineer_rebar_approval(
                spec, approver_name="KS. Trần Minh", approval_id="CCHN-9911", bars=draft_bars
            )
            with open(spath, "w", encoding="utf-8") as fh:
                json.dump(spec, fh, ensure_ascii=False, indent=2)

            rdir = E.rev_dir(pdir, "rev1")
            cost_dir = os.path.join(rdir, "cost")
            os.makedirs(cost_dir, exist_ok=True)
            qto = qto_engine.compute_project_qto(spec, pricebook_path=E.project_pricebook(pdir))
            est = cost_vn.estimate_project_cost(spec, qto, pricebook_path=E.project_pricebook(pdir))
            with open(os.path.join(cost_dir, "qto.json"), "w", encoding="utf-8") as qf:
                json.dump(qto, qf, ensure_ascii=False, indent=2)
            with open(os.path.join(cost_dir, "estimate.json"), "w", encoding="utf-8") as ef:
                json.dump(est, ef, ensure_ascii=False, indent=2)

            asm = assemble_master_dossier(pdir, "rev1", parallel=True, run_grader=True)
            self.assertTrue(asm["ok"])
            sc = grade_dossier_package(pdir, "rev1", run_cold_sla_check=True, write_reports=True)
            print(
                f"\n[BENCHMARK VILLA 3F STEEL ROOF APPROVED] Score={sc['score_100']}/100 ({sc['verdict']}) | "
                + ", ".join(f"{k}={v['score']}/{v['max_score']}" for k, v in sc["dimensions"].items())
            )
            self.assertEqual(sc["hard_failures"], [], f"Unexpected hard failures: {sc['hard_failures']}")
            self.assertEqual(sc["verdict"], "PASS_EXCELLENT", f"Findings: {sc['findings']}")
            self.assertGreaterEqual(sc["score_100"], 90.0)

            kc_txt = "\n".join((p.extract_text() or "") for p in PdfReader(asm["discipline_pdfs"]["KC"]).pages)
            dt_txt = "\n".join((p.extract_text() or "") for p in PdfReader(asm["discipline_pdfs"]["DT"]).pages)
            self.assertIn("ĐÃ CÓ KỸ SƯ KẾT CẤU PHÊ DUYỆT BBS", kc_txt.upper())
            self.assertIn("Đã duyệt KS", dt_txt)

    def test_mep_standardization_new_sheets_exact_numbering_and_cold_sla(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir, spec = self._create_1526_townhouse(tmp)

            # 1. Cold-start single-sheet SLA (< 2.0s, zero stub) BEFORE any full dossier build
            for sc_code in ("KT-02", "KC-04", "ME-01-03", "ME-04-03", "P-06-02", "E101", "P116", "DT-01"):
                cold = render_single_sheet(pdir, "rev1", sc_code, render_png=False)
                self.assertTrue(cold["ok"], f"Cold render failed for {sc_code}")
                self.assertEqual(cold["source"], "direct_render")
                self.assertLess(cold["elapsed_s"], 2.0, f"Cold SLA exceeded for {sc_code}: {cold['elapsed_s']}s")
                txt = (PdfReader(cold["pdf_path"]).pages[0].extract_text() or "").upper()
                self.assertNotIn("CHẾ ĐỘ XEM NHANH", txt, f"{sc_code} hit stub fallback")

            # 2. Full plan_full_dossier matches dynamic plan_mep_sheets 1:1
            full_plan = plan_full_dossier(pdir, "rev1", mode="full")
            mep_plan = plan_mep_sheets(spec, mode="full")
            self.assertEqual(
                [p["code"] for p in full_plan["disciplines"]["MEP"]],
                [p["code"] for p in mep_plan],
            )
            self.assertGreater(len(full_plan["disciplines"]["DT"]), 4)

            # 3. Verify all 7 new reference sheets, exact 1/N..N/N page numbers & 7-gate semantic audit
            mep_res = generate_mep_dossier_pdf(spec, {}, {}, os.path.join(tmp, "mep_out"))
            self.assertTrue(mep_res["ledger_audit"]["ok"], mep_res["ledger_audit"])
            rdr = PdfReader(mep_res["pdf_path"])
            self.assertEqual(len(rdr.pages), mep_res["sheet_count"])
            full_txt = "\n".join((p.extract_text() or "") for p in rdr.pages)
            for req_code in ("ME-01-03", "ME-03-06", "ME-04-03", "ME-06-03", "P-00-02", "P-06-02", "P-06-03"):
                self.assertIn(req_code, mep_res["sheet_codes"], f"Missing planned MEP sheet {req_code}")
                self.assertIn(req_code, full_txt, f"Missing MEP sheet text {req_code}")
            sem = audit_mep_dossier_semantics(spec, mep_res, ledger=mep_res["ledger"])
            self.assertTrue(sem["ok"], f"MEP semantic violations: {sem['violations']}")

    def test_grader_mutation_catches_injected_defects(self):
        # Mutation A: Missing discipline PDF -> FAIL
        with tempfile.TemporaryDirectory() as tmp:
            pdir, _ = self._create_1526_townhouse(tmp)
            asm = assemble_master_dossier(pdir, "rev1", parallel=True, run_grader=False)
            os.remove(asm["discipline_pdfs"]["KC"])
            sc = grade_dossier_package(pdir, "rev1", run_cold_sla_check=False, write_reports=False)
            self.assertEqual(sc["verdict"], "FAIL")
            self.assertTrue(any("KC" in hf for hf in sc["hard_failures"]))

        # Mutation B: Corrupted estimate.json total (mismatch vs DT-01) -> FAIL
        with tempfile.TemporaryDirectory() as tmp:
            pdir, _ = self._create_1526_townhouse(tmp)
            assemble_master_dossier(pdir, "rev1", parallel=True, run_grader=False)
            est_path = os.path.join(E.rev_dir(pdir, "rev1"), "cost", "estimate.json")
            with open(est_path, encoding="utf-8") as fh:
                est_doc = json.load(fh)
            est_doc["mode_2_detailed_boq_summary"]["known_combined_subtotal_vnd"] = 999999123
            with open(est_path, "w", encoding="utf-8") as fh:
                json.dump(est_doc, fh, ensure_ascii=False, indent=2)
            sc = grade_dossier_package(pdir, "rev1", run_cold_sla_check=False, write_reports=False)
            self.assertEqual(sc["verdict"], "FAIL")
            self.assertTrue(any("DT" in hf for hf in sc["hard_failures"]))

        # Mutation C: Injected P_đặt=0 kW in MEP PDF -> FAIL
        with tempfile.TemporaryDirectory() as tmp:
            pdir, _ = self._create_1526_townhouse(tmp)
            asm = assemble_master_dossier(pdir, "rev1", parallel=True, run_grader=False)
            from ai_architect_backend.arch.drawings_2d import _register_pdf_fonts

            f_reg, _ = _register_pdf_fonts()
            bad_page = os.path.join(tmp, "bad_e0.pdf")
            cv = pdf_canvas.Canvas(bad_page, pagesize=A3_LANDSCAPE)
            cv.setFont(f_reg, 10)
            cv.drawString(100, 400, "P_đặt=0 kW | Dòng tính toán tổng 3P: 0 A")
            cv.showPage()
            cv.save()
            w = PdfWriter()
            for pg in PdfReader(asm["discipline_pdfs"]["MEP"]).pages:
                w.add_page(pg)
            w.add_page(PdfReader(bad_page).pages[0])
            with open(asm["discipline_pdfs"]["MEP"], "wb") as fh:
                w.write(fh)
            sc = grade_dossier_package(pdir, "rev1", run_cold_sla_check=False, write_reports=False)
            self.assertEqual(sc["verdict"], "FAIL")
            self.assertTrue(any("MEP" in hf for hf in sc["hard_failures"]))

        # Mutation D: Forbidden brand leak -> FAIL
        with tempfile.TemporaryDirectory() as tmp:
            pdir, _ = self._create_1526_townhouse(tmp)
            asm = assemble_master_dossier(pdir, "rev1", parallel=True, run_grader=False)
            leak_page = os.path.join(tmp, "leak.pdf")
            cv = pdf_canvas.Canvas(leak_page, pagesize=A3_LANDSCAPE)
            cv.setFont("Helvetica", 10)
            cv.drawString(100, 400, "Sample Brand: dathouzz.vn")
            cv.showPage()
            cv.save()
            w = PdfWriter()
            for pg in PdfReader(asm["discipline_pdfs"]["KT"]).pages:
                w.add_page(pg)
            w.add_page(PdfReader(leak_page).pages[0])
            with open(asm["discipline_pdfs"]["KT"], "wb") as fh:
                w.write(fh)
            sc = grade_dossier_package(pdir, "rev1", run_cold_sla_check=False, write_reports=False)
            self.assertEqual(sc["verdict"], "FAIL")
            self.assertTrue(any("thương hiệu" in hf.lower() for hf in sc["hard_failures"]))

        # Mutation E: Non-A3 page injected into KT PDF -> FAIL
        with tempfile.TemporaryDirectory() as tmp:
            pdir, _ = self._create_1526_townhouse(tmp)
            asm = assemble_master_dossier(pdir, "rev1", parallel=True, run_grader=False)
            a4_page = os.path.join(tmp, "a4.pdf")
            cv = pdf_canvas.Canvas(a4_page, pagesize=(595.28, 841.89))
            cv.setFont("Helvetica", 10)
            cv.drawString(100, 400, "Wrong A4 Portrait Page")
            cv.showPage()
            cv.save()
            w = PdfWriter()
            for pg in PdfReader(asm["discipline_pdfs"]["KT"]).pages:
                w.add_page(pg)
            w.add_page(PdfReader(a4_page).pages[0])
            with open(asm["discipline_pdfs"]["KT"], "wb") as fh:
                w.write(fh)
            sc = grade_dossier_package(pdir, "rev1", run_cold_sla_check=False, write_reports=False)
            self.assertEqual(sc["verdict"], "FAIL")
            self.assertTrue(any("A3" in hf for hf in sc["hard_failures"]))

    def test_rpc_mcp_heavy_cmds_and_stage10_signoff_integration(self):
        self.assertEqual(VN_DOSSIER_STANDARD_V1["total_max_score"], 100.0)
        for cmd in ("dossier_run_parallel_agents", "dossier_grade_quality"):
            self.assertIn(cmd, RPC_HANDLERS)
            self.assertIn(cmd, worker_pool.HEAVY_CMDS)
        tool_names = {t["name"] for t in mcp_tools.list_tools()}
        self.assertIn("dossier_run_parallel_agents", tool_names)
        self.assertIn("dossier_grade_quality", tool_names)
        self.assertIn("dossier_build_all", worker_pool.HEAVY_CMDS)

        with tempfile.TemporaryDirectory() as tmp:
            pdir, _ = self._create_1526_townhouse(tmp)
            rpc_res = RPC_HANDLERS["dossier_run_parallel_agents"](
                {"project_dir": pdir, "rev": "rev1", "run_cold_sla_check": False},
                lambda *_a: None,
            )
            self.assertTrue(rpc_res["ok"])
            self.assertEqual(rpc_res["scorecard"]["verdict"], "PASS_EXCELLENT")

            role7 = construction_signoff_auditor.run_construction_readiness_audit(pdir, "rev1", write_reports=True)
            self.assertIsNotNone(role7.get("dossier_quality_scorecard"))
            self.assertGreaterEqual(role7["dossier_quality_scorecard"]["score_100"], 90.0)


if __name__ == "__main__":
    unittest.main()
