"""Phase 3 QA Tests: Structural Dossier (`KC-00..KC-40`) + Preliminary Rebar BBS (`Null != 0`)."""
from __future__ import annotations

import copy
import os
import tempfile
import unittest

from pypdf import PdfReader

from ai_architect_backend.arch import aa_intake, cost_vn, engine as E, qto_engine, rebar_bbs, struct_detailing
from ai_architect_backend.arch.struct_drawings import generate_struct_shop_drawing_pdf
from tests.test_dossier_quality_gates import assert_ledger_clean, assert_pdf_a3_landscape


class TestStructDossierSheets(unittest.TestCase):
    def _make_spec(self, tmp_dir: str):
        created = aa_intake.create_project_intake(
            tmp_dir,
            {
                "name": "Nhà phố 3 tầng 5x16m QA KC",
                "houseType": "nha-pho",
                "landWidth": 5.0,
                "landLength": 16.0,
                "floors": 3,
                "bedrooms": 4,
                "roofType": "Mái bằng",
            },
        )
        pdir = created["projectDir"]
        spec, _ = E.load_spec(pdir, "rev1")
        struct_detailing.compute_structural_detailing(spec)
        return pdir, spec

    def test_prelim_bbs_and_kc_entity_coverage_and_null_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir, spec = self._make_spec(tmp)
            prelim = spec.get("prelim_rebar_bbs") or {}
            self.assertEqual(prelim.get("status"), "PRELIM_UNAPPROVED")
            self.assertFalse(prelim.get("approved"))
            self.assertGreater(prelim.get("total_mass_kg_prelim", 0.0), 500.0)
            bands = prelim.get("by_diameter_band") or {}
            self.assertGreater(bands.get("<=10", 0.0), 0.0)
            self.assertGreater(bands.get("10..18", 0.0), 0.0)

            # Contract Null != 0 invariant must hold untouched!
            app_bbs = rebar_bbs.compute_approved_bbs(spec)
            self.assertFalse(app_bbs.get("approved"))
            self.assertIsNone(app_bbs.get("total_net_mass_kg"))
            qto_data = qto_engine.compute_project_qto(spec, pricebook_path=E.project_pricebook(pdir))
            est_data = cost_vn.estimate_project_cost(spec, qto_data, pricebook_path=E.project_pricebook(pdir))
            rebar_lines = [l for l in est_data["boq_lines"] if "REBAR" in l.get("item_code", "")]
            self.assertTrue(all(l.get("line_total_vnd") is None for l in rebar_lines))

            res = generate_struct_shop_drawing_pdf(spec, qto_data, est_data, os.path.join(tmp, "out"))
            assert_pdf_a3_landscape(self, res["pdf_path"])
            assert_ledger_clean(self, res["ledger_audit"], "KC-PRELIM")

            txt = "\n".join((p.extract_text() or "") for p in PdfReader(res["pdf_path"]).pages)
            # Required sheets & legacy references
            for tok in ("PHẦN KẾT CẤU", "S100", "S101", "S102", "S106", "S107", "S108", "S109", "S110", "NULL != 0", "TCVN 5572"):
                self.assertIn(tok, txt, f"Missing structural token: {tok}")

            # 100% footing, column, beam marks present
            sdet = spec["structural_detailing"]
            for ft in sdet["footing_details"]:
                self.assertIn(ft["mark"], txt)
            for col in sdet["column_details"]:
                self.assertIn(col["mark"], txt)
            for bm in sdet["beam_details"]:
                self.assertIn(bm["mark"], txt)

    def test_status_flips_cleanly_after_engineer_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, spec = self._make_spec(tmp)
            spec_app = copy.deepcopy(spec)
            struct_detailing.apply_engineer_rebar_approval(
                spec_app,
                approver_name="KS. Nguyễn Văn An",
                approval_id="CCHN-008812",
            )
            res = generate_struct_shop_drawing_pdf(spec_app, {}, {}, os.path.join(tmp, "out"))
            assert_pdf_a3_landscape(self, res["pdf_path"])
            assert_ledger_clean(self, res["ledger_audit"], "KC-APPROVED")
            txt = "\n".join((p.extract_text() or "") for p in PdfReader(res["pdf_path"]).pages)
            self.assertIn("ĐÃ CÓ KỸ SƯ KẾT CẤU PHÊ DUYỆT BBS", txt)
            self.assertIn("KS. Nguyễn Văn An", txt)
            self.assertIn("CCHN-008812", txt)


if __name__ == "__main__":
    unittest.main()
