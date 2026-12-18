"""Integration test for Dedicated Structural A3 Shop-Drawing Package (`S100–S110`, `Null != 0` BBS safety gate)."""
from __future__ import annotations

import os
import tempfile
import unittest

from pypdf import PdfReader

from ai_architect_backend.arch import aa_intake, drawings_2d, engine, struct_detailing
from ai_architect_backend.arch.cost_vn import estimate_project_cost
from ai_architect_backend.arch.qto_engine import compute_project_qto
from ai_architect_backend.arch.struct_drawings import generate_struct_shop_drawing_pdf


class TestStructShopDrawingsS100(unittest.TestCase):
    def test_structural_a3_package_and_null_not_zero_bbs_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Nhà phố Kết cấu TCVN 5574",
                    "houseType": "nha-pho",
                    "landWidth": 6.5,
                    "landLength": 14.0,
                    "floors": 4,
                    "bedrooms": 4,
                    "roofType": "Mái bằng",
                },
            )
            pdir = created["projectDir"]
            spec, _ = engine.load_spec(pdir, "rev1")
            out_dir = os.path.join(engine.rev_dir(pdir, "rev1"), "drawings")
            qto = compute_project_qto(spec, pricebook_path=engine.project_pricebook(pdir))
            est = estimate_project_cost(spec, qto, pricebook_path=engine.project_pricebook(pdir))

            # 1. Generate via main pipeline helper (should create Arch, MEP & Struct PDFs)
            res = drawings_2d.generate_pdf_and_png_sheets(spec, qto, est, {"passed": 6, "total": 6, "results": []}, out_dir)
            struct_pdf = res["struct_pdf_path"]
            self.assertTrue(os.path.isfile(struct_pdf))
            self.assertGreaterEqual(res["struct_sheet_count"], 8)

            reader = PdfReader(struct_pdf)
            self.assertEqual(len(reader.pages), res["struct_sheet_count"])
            txt_prelim = "\n".join(p.extract_text() or "" for p in reader.pages)
            for code in ("PHẦN KẾT CẤU", "S100", "S101", "S102", "S103", "S106", "S107", "S108", "S109", "S110"):
                self.assertIn(code, txt_prelim, msg=f"Missing sheet marker {code}")
            # Strictly preserves Null != 0 notice when engineer BBS approval is absent
            self.assertIn("NULL != 0", txt_prelim)

            # 2. Apply engineer approval round-trip and re-generate Structural A3 PDF
            draft_bars = (spec.get("structural_detailing") or {}).get("draft_bbs_template_bars") or []
            self.assertGreater(len(draft_bars), 0)
            struct_detailing.apply_engineer_rebar_approval(
                spec,
                approver_name="KS. Nguyễn Văn An",
                approval_id="CCHN-008812",
                bars=draft_bars,
                approved_date="2026-12-17",
            )
            with tempfile.TemporaryDirectory() as tmp2:
                res2 = generate_struct_shop_drawing_pdf(spec, qto, est, tmp2)
                reader2 = PdfReader(res2["pdf_path"])
                txt_app = "\n".join(p.extract_text() or "" for p in reader2.pages)
                self.assertIn("KS. Nguyễn Văn An", txt_app)
                self.assertIn("CCHN-008812", txt_app)
                self.assertIn("ĐÃ CÓ KỸ SƯ KẾT CẤU PHÊ DUYỆT BBS", txt_app)


if __name__ == "__main__":
    unittest.main()
