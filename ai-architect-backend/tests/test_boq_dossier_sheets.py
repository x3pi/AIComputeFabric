"""Tests for Phase 1 BOQ & Preliminary Estimate A3 Dossier (`DT-00..DT-N`)."""
from __future__ import annotations

import os
import re
import tempfile
import unittest

from pypdf import PdfReader

from ai_architect_backend.arch import aa_intake, cost_vn, engine, qto_engine, struct_detailing
from ai_architect_backend.arch.dossier.boq_sheets import generate_boq_dossier_pdf
from tests.test_dossier_quality_gates import assert_ledger_clean, assert_pdf_a3_landscape


class TestBoqDossierSheets(unittest.TestCase):
    def test_boq_dossier_full_coverage_null_not_zero_and_sources_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Biệt thự Dự toán A3 Chuẩn TCVN",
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
            rdir = engine.rev_dir(pdir, "rev1")
            cost_dir = os.path.join(rdir, "cost")
            draw_dir = os.path.join(rdir, "drawings")
            os.makedirs(cost_dir, exist_ok=True)
            os.makedirs(draw_dir, exist_ok=True)

            qto = qto_engine.compute_project_qto(spec, pricebook_path=engine.project_pricebook(pdir))
            est = cost_vn.estimate_project_cost(spec, qto, pricebook_path=engine.project_pricebook(pdir))

            est_pdf_path = os.path.join(cost_dir, "estimate.pdf")
            draw_copy_path = os.path.join(draw_dir, "Ho_So_Du_Toan_A3.pdf")
            res = generate_boq_dossier_pdf(
                qto, est, est_pdf_path, spec=spec, copy_to_drawings_path=draw_copy_path
            )

            # 1. A3 Landscape + DrawBoxLedger 0 errors
            assert_pdf_a3_landscape(self, est_pdf_path)
            assert_pdf_a3_landscape(self, draw_copy_path)
            assert_ledger_clean(self, res["ledger_audit"], "DT")
            self.assertGreaterEqual(res["sheet_count"], 5)
            self.assertEqual(res["sheet_codes"][0], "DT-00")
            self.assertEqual(res["sheet_codes"][1], "DT-01")

            reader = PdfReader(est_pdf_path)
            self.assertEqual(len(reader.pages), res["sheet_count"])
            pages_txt = [p.extract_text() or "" for p in reader.pages]
            full_txt = "\n".join(pages_txt)

            # 2. Exact 0 VND parity with estimate.json on DT-01
            expected_total = int(est["mode_2_detailed_boq_summary"]["known_combined_subtotal_vnd"])
            expected_str = f"{expected_total:,} đ"
            self.assertIn(expected_str, pages_txt[1])

            # 3. Mandatory Market Benchmark Subtitle & Null != 0 checks on DT-01
            self.assertIn("Ngưỡng tham khảo thông lệ thị trường nhà ở dân dụng", pages_txt[1])
            self.assertIn("Chờ duyệt KS (Null != 0)", pages_txt[1])
            self.assertNotRegex(full_txt, r"\b(AF|AB|AE|AK|BA|BB)\.\d{4,5}\b")
            self.assertIn("[DEMO / TT]", full_txt)

            # 4. 100% coverage of boq_lines, method_b_resources, and procurement_bom
            for ln in est["boq_lines"]:
                self.assertIn(str(ln["work_code"]), full_txt, f"Missing boq work_code {ln['work_code']}")
            for rl in est["method_b_resources"]["resource_lines"]:
                self.assertIn(str(rl["resource_code"]), full_txt, f"Missing method B resource {rl['resource_code']}")
            for b in est["procurement_bom"]:
                self.assertIn(str(b["sku"]), full_txt, f"Missing procurement BOM SKU {b['sku']}")

            # 5. Re-test after Engineer Rebar Approval unlocks steel KPI & total
            draft_bars = (spec.get("structural_detailing") or {}).get("draft_bbs_template_bars") or []
            struct_detailing.apply_engineer_rebar_approval(
                spec, approver_name="KS. Trần Minh", approval_id="CCHN-9911", bars=draft_bars
            )
            qto2 = qto_engine.compute_project_qto(spec, pricebook_path=engine.project_pricebook(pdir))
            est2 = cost_vn.estimate_project_cost(spec, qto2, pricebook_path=engine.project_pricebook(pdir))
            est2_pdf = os.path.join(tmp, "estimate_approved.pdf")
            res2 = generate_boq_dossier_pdf(qto2, est2, est2_pdf, spec=spec)
            assert_ledger_clean(self, res2["ledger_audit"], "DT-APPROVED")
            r2 = PdfReader(est2_pdf)
            dt01_app = r2.pages[1].extract_text() or ""
            self.assertIn("Đã duyệt KS", dt01_app)
            self.assertIn(f"{int(est2['mode_2_detailed_boq_summary']['known_combined_subtotal_vnd']):,} đ", dt01_app)


if __name__ == "__main__":
    unittest.main()
