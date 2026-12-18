"""Automated PDF Quality Gates (`test_dossier_quality_gates.py`) for Construction Dossier Engine.

Includes:
- Mandatory mutation tests proving AABB overlap, frame/cell overflow, A3 page-size, and 0-value gates catch real bugs.
- End-to-end PDF verification across Architecture, Structural, MEP, Blueprint, Elevations, and Cost Deliverables.
"""
from __future__ import annotations

import os
import re
import tempfile
import unittest

from pypdf import PdfReader
from reportlab.pdfgen import canvas as pdf_canvas

from ai_architect_backend.arch import (
    aa_blueprint_drawings,
    aa_intake,
    aa_template_3d,
    cost_vn,
    drawings_2d,
    elevations_2d,
    engine,
    estimate_pdf,
    qto_engine,
)
from ai_architect_backend.arch.dossier import sheet_kit


A3_W_PT, A3_H_PT = sheet_kit.A3_LANDSCAPE
A3_TOL_PT = 2.0


def assert_pdf_a3_landscape(testcase: unittest.TestCase, pdf_path: str) -> PdfReader:
    testcase.assertTrue(os.path.isfile(pdf_path), f"Missing PDF: {pdf_path}")
    reader = PdfReader(pdf_path)
    testcase.assertGreater(len(reader.pages), 0, f"Empty PDF: {pdf_path}")
    for idx, page in enumerate(reader.pages):
        w = float(page.mediabox.width)
        h = float(page.mediabox.height)
        testcase.assertAlmostEqual(
            w, A3_W_PT, delta=A3_TOL_PT,
            msg=f"{os.path.basename(pdf_path)} page {idx + 1} width {w:.2f} != {A3_W_PT}",
        )
        testcase.assertAlmostEqual(
            h, A3_H_PT, delta=A3_TOL_PT,
            msg=f"{os.path.basename(pdf_path)} page {idx + 1} height {h:.2f} != {A3_H_PT}",
        )
    return reader


def assert_ledger_clean(testcase: unittest.TestCase, audit: dict, label: str = "") -> None:
    testcase.assertIsInstance(audit, dict, f"Missing ledger audit for {label}")
    testcase.assertGreaterEqual(
        audit.get("pages_audited", 0), 1,
        msg=f"[{label}] No pages audited in ledger (silent empty ledger)",
    )
    testcase.assertGreaterEqual(
        audit.get("total_entries", 0), 10,
        msg=f"[{label}] Too few ledger text entries ({audit.get('total_entries', 0)})",
    )
    testcase.assertEqual(
        audit.get("overlap_count", -1), 0,
        msg=f"[{label}] Text overlaps detected: {audit.get('overlaps', [])[:5]}",
    )
    testcase.assertEqual(
        audit.get("overflow_count", -1), 0,
        msg=f"[{label}] Frame/cell overflows detected: {audit.get('overflows', [])[:5]}",
    )


def assert_no_zero_electrical_bug(testcase: unittest.TestCase, mep_pdf_path: str) -> None:
    reader = PdfReader(mep_pdf_path)
    full_txt = "\n".join((p.extract_text() or "") for p in reader.pages)
    testcase.assertNotRegex(
        full_txt, r"P_đặt\s*=\s*0(?:\.0+)?\s*kW",
        msg="E101 placeholder bug: P_đặt=0 kW detected",
    )
    testcase.assertNotRegex(
        full_txt, r"P_tt\s*=\s*0(?:\.0+)?\s*kW",
        msg="E101 placeholder bug: P_tt=0 kW detected",
    )
    testcase.assertNotRegex(
        full_txt, r"Dòng tính toán tổng 3P:\s*0(?:\.0+)?\s*A",
        msg="E101 placeholder bug: Dòng tính toán tổng 3P: 0 A detected",
    )


class TestDossierQualityGates(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. Mutation Tests (prove QA gates catch injected defects)
    # ------------------------------------------------------------------
    def test_mutation_catches_text_overlap(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "mut_overlap.pdf")
            c = pdf_canvas.Canvas(p, pagesize=sheet_kit.A3_LANDSCAPE)
            led = sheet_kit.attach_ledger(c)
            led.set_page_code("MUT-01")
            sheet_kit.draw_text(c, 200.0, 400.0, "NHÃN ĐÈ NHAU SỐ 1", "Helvetica-Bold", 8.0)
            sheet_kit.draw_text(c, 210.0, 401.0, "NHÃN ĐÈ NHAU SỐ 2", "Helvetica-Bold", 8.0)
            c.showPage()
            c.save()
            aud = led.audit_all()
            self.assertFalse(aud["ok"])
            self.assertGreaterEqual(aud["overlap_count"], 1)

    def test_mutation_catches_frame_and_titleblock_overflow(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "mut_overflow.pdf")
            c = pdf_canvas.Canvas(p, pagesize=sheet_kit.A3_LANDSCAPE)
            led = sheet_kit.attach_ledger(c)
            led.set_page_code("MUT-02")
            # Overflow work area into title block (> TB_X0)
            sheet_kit.draw_text(c, sheet_kit.TB_X0 - 20.0, 300.0, "TEXT_OVERFLOWING_PAST_TB_X0", "Helvetica-Bold", 9.0, region="work")
            # Overflow title block cell
            sheet_kit.draw_text(
                c, sheet_kit.TB_X0 + 10.0, 200.0, "CELL_OVERFLOW_LONG_STRING", "Helvetica-Bold", 9.0,
                region="title_block", clip_rect=(sheet_kit.TB_X0, 190.0, sheet_kit.TB_X0 + 60.0, 220.0),
            )
            c.showPage()
            c.save()
            aud = led.audit_all()
            self.assertFalse(aud["ok"])
            self.assertGreaterEqual(aud["overflow_count"], 2)

    def test_mutation_catches_wrong_page_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "mut_wrong_size.pdf")
            c = pdf_canvas.Canvas(p, pagesize=(793.92, 561.60))
            c.drawString(50, 50, "Wrong size page")
            c.showPage()
            c.save()
            with self.assertRaises(AssertionError):
                assert_pdf_a3_landscape(self, p)

    def test_mutation_catches_zero_electrical_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "mut_zero_e101.pdf")
            c = pdf_canvas.Canvas(p, pagesize=sheet_kit.A3_LANDSCAPE)
            c.setFont("Helvetica", 10)
            c.drawString(100, 400, "P_đặt=0 kW | P_tt=0 kW")
            c.drawString(100, 380, "Dòng tính toán tổng 3P: 0 A")
            c.showPage()
            c.save()
            with self.assertRaises(AssertionError):
                assert_no_zero_electrical_bug(self, p)

    # ------------------------------------------------------------------
    # 2. Live Pipeline Quality Gates
    # ------------------------------------------------------------------
    def test_phase0a_a3_standardization_pure_kt_e101_and_zero_ledger_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Nha Pho QA Dossier Gate",
                    "houseType": "nha-pho",
                    "landWidth": 5.0,
                    "landLength": 15.5,
                    "floors": 3,
                    "bedrooms": 3,
                    "roofType": "Mái bằng",
                },
            )
            pdir = created["projectDir"]
            spec, _ = engine.load_spec(pdir, "rev1")
            aa_template_3d.refresh_spec_blueprint_3d(spec)
            flow_path = os.path.join(engine.rev_dir(pdir, "rev1"), "design_spec.json")
            with open(flow_path, "w", encoding="utf-8") as fh:
                import json
                json.dump(spec, fh, ensure_ascii=False, indent=2)

            rdir = engine.rev_dir(pdir, "rev1")
            draw_dir = os.path.join(rdir, "drawings")
            cost_dir = os.path.join(rdir, "cost")

            qto = qto_engine.compute_project_qto(spec, pricebook_path=engine.project_pricebook(pdir))
            est = cost_vn.estimate_project_cost(spec, qto, pricebook_path=engine.project_pricebook(pdir))
            cost_files = cost_vn.export_cost_deliverables(qto, est, cost_dir)
            self.assertTrue(os.path.isfile(cost_files["estimate_pdf"]))

            chk = {"passed": 6, "total": 6, "results": []}
            res = drawings_2d.generate_pdf_and_png_sheets(spec, qto, est, chk, draw_dir)
            bp_res = aa_blueprint_drawings.export_blueprint_technical_drawings(pdir, "rev1")
            self.assertTrue(bp_res.get("ok"))

            # Verify 100% of drawings/*.pdf & cost/estimate.pdf are true A3 Landscape (1190.55 x 841.89 pt)
            for fname in (
                "Ho_So_Ban_Ve_Kien_Truc_A3.pdf",
                "Ho_So_Ban_Ve_Ket_Cau_A3.pdf",
                "Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf",
                "Ho_So_Du_Toan_A3.pdf",
                "KT05_Mat_Dung_4_Huong.pdf",
                "KT06_Mat_Cat_Ngang.pdf",
                "Ho_So_Mat_Tien_Blueprint_A3.pdf",
            ):
                assert_pdf_a3_landscape(self, os.path.join(draw_dir, fname))
            assert_pdf_a3_landscape(self, os.path.join(cost_dir, "estimate.pdf"))

            # Verify pure Architecture PDF (no legacy KC/MEP sheets mixed in)
            kt_reader = PdfReader(res["pdf_path"])
            kt_text = "\n".join((p.extract_text() or "") for p in kt_reader.pages)
            self.assertNotIn("MẶT BẰNG TIẾP ĐẤT", kt_text)
            self.assertNotIn("SƠ ĐỒ NGUYÊN LÝ CẤP ĐIỆN", kt_text)

            # Verify E101 non-zero values & Phase 2 MEP Calculation/Detail sheets
            assert_no_zero_electrical_bug(self, res["mep_pdf_path"])
            mep_reader = PdfReader(res["mep_pdf_path"])
            mep_text = "\n".join((p.extract_text() or "") for p in mep_reader.pages)
            self.assertTrue(bool(re.search(r"P_đặt\s*=\s*[1-9]\d*(?:\.\d+)?\s*kW", mep_text)))
            self.assertTrue(bool(re.search(r"Dòng tính toán tổng 3P:\s*[1-9]\d*(?:\.\d+)?\s*A", mep_text)))
            for mep_code in ("ME-00-02", "ME-01-04", "ME-05-03", "ME-07-01", "P-00-03", "P-06-05", "P-06-07"):
                self.assertIn(mep_code, mep_text, f"Missing MEP dossier sheet {mep_code}")
            self.assertIn("BẢNG TÍNH SƠ BỘ TỰ ĐỘNG", mep_text)

            # Verify DrawBoxLedger clean across Arch, Struct, MEP
            assert_ledger_clean(self, res["ledger_audit"], "KT")
            assert_ledger_clean(self, res["struct_ledger_audit"], "KC")
            assert_ledger_clean(self, res["mep_ledger_audit"], "MEP")

    def test_phase6_master_assembler_single_sheet_qa_and_tools(self):
        from ai_architect_backend import mcp_tools
        from ai_architect_backend.arch import aa_intake
        from ai_architect_backend.arch.dossier.master_assembler import (
            assemble_master_dossier,
            inspect_dossier_sheets_qa,
            plan_full_dossier,
            render_single_sheet,
        )
        from ai_architect_backend.arch.rpc_handlers import RPC_HANDLERS

        # Verify all 5 new RPC & MCP tools are registered cleanly
        for cmd in (
            "dossier_plan_sheets",
            "dossier_render_sheet",
            "dossier_build_all",
            "dossier_inspect_sheet_qa",
            "family_register_custom",
        ):
            self.assertIn(cmd, RPC_HANDLERS, f"Missing RPC handler: {cmd}")
        tool_names = {t["name"] for t in mcp_tools.list_tools()}
        self.assertGreaterEqual(len(tool_names), 51)
        for cmd in (
            "dossier_plan_sheets",
            "dossier_render_sheet",
            "dossier_build_all",
            "dossier_inspect_sheet_qa",
            "family_register_custom",
        ):
            self.assertIn(cmd, tool_names, f"Missing MCP tool: {cmd}")

        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Biệt thự 3 tầng Phase 6 QA",
                    "houseType": "biet-thu",
                    "landWidth": 8.0,
                    "landLength": 16.0,
                    "floors": 3,
                    "bedrooms": 4,
                    "roofType": "Mái bằng",
                },
            )
            pdir = created["projectDir"]
            plan = plan_full_dossier(pdir, "rev1")
            self.assertTrue(plan["ok"])
            self.assertGreater(plan["total_estimated_sheets"], 25)

            # Cold-start single-sheet render SLA < 2.0s (no full build, no Blender)
            cold = render_single_sheet(pdir, "rev1", "KT-11", render_png=False)
            self.assertTrue(cold["ok"])
            self.assertLess(cold["elapsed_s"], 2.0, f"Cold single-sheet exceeded 2.0s SLA: {cold['elapsed_s']}s")
            assert_pdf_a3_landscape(self, cold["pdf_path"])

            # Master Dossier Assembly (KT-00 + KT + KC + MEP + DT -> Ho_So_Tron_Bo_A3.pdf)
            asm = assemble_master_dossier(pdir, "rev1", rebuild_disciplines=True)
            self.assertTrue(asm["ok"])
            assert_pdf_a3_landscape(self, asm["master_pdf"])
            assert_ledger_clean(self, asm["cover_ledger_audit"], "KT-00")
            self.assertEqual(asm["bookmarks_top_level"], 5)

            rdr = PdfReader(asm["master_pdf"])
            total_p = len(rdr.pages)
            self.assertEqual(total_p, asm["total_pages"])
            self.assertIn(f"1/{total_p}", rdr.pages[0].extract_text() or "")
            self.assertIn(f"{total_p}/{total_p}", rdr.pages[-1].extract_text() or "")
            top_bm = [x for x in (rdr.outline or []) if not isinstance(x, list)]
            child_bm = [x for x in (rdr.outline or []) if isinstance(x, list)]
            self.assertGreaterEqual(len(top_bm), 5)
            self.assertGreaterEqual(len(child_bm), 5)

            # Warm single-sheet cache extraction SLA < 2.0s
            warm = render_single_sheet(pdir, "rev1", "DT-01", render_png=False)
            self.assertTrue(warm["ok"])
            self.assertLess(warm["elapsed_s"], 2.0)
            assert_pdf_a3_landscape(self, warm["pdf_path"])

            # Multi-discipline QA inspector
            qa = inspect_dossier_sheets_qa(pdir, "rev1", max_raster_pages=4)
            self.assertTrue(qa["ok"], f"Dossier QA issues: {qa.get('issues')}")
            self.assertTrue(qa["pdfs"].get("boq_parity_vnd", {}).get("matched"))


if __name__ == "__main__":
    unittest.main()
