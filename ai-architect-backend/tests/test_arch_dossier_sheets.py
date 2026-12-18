"""Phase 4 QA Tests: Core Architectural Dossier (`KT-01..KT-N`, Groups 0-3)."""
from __future__ import annotations

import os
import tempfile
import unittest

from pypdf import PdfReader

from ai_architect_backend.arch import aa_intake, engine as E
from ai_architect_backend.arch.dossier.arch_sheets import (
    generate_arch_dossier_pdf,
    hydrate_arch_finishes,
    plan_arch_sheets,
)
from tests.test_dossier_quality_gates import assert_ledger_clean, assert_pdf_a3_landscape


class TestArchDossierSheets(unittest.TestCase):
    def _make_spec(self, tmp_dir: str, floors: int = 3):
        created = aa_intake.create_project_intake(
            tmp_dir,
            {
                "name": f"Nhà phố {floors} tầng QA KT",
                "houseType": "nha-pho",
                "landWidth": 5.0,
                "landLength": 16.0,
                "floors": floors,
                "bedrooms": 3,
                "roofType": "Mái bằng",
            },
        )
        spec, _ = E.load_spec(created["projectDir"], "rev1")
        return spec

    def test_dynamic_sheet_planner_and_auto_hydration(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec3 = self._make_spec(tmp, floors=3)
            spec1 = self._make_spec(tmp, floors=1)
            hyd = hydrate_arch_finishes(spec3)
            self.assertTrue(len(hyd.get("floor_finishes") or []) >= 4)
            self.assertTrue(len(hyd.get("ceiling_zones") or []) >= 3)

            plan_full = plan_arch_sheets(hyd, mode="full")
            plan_compact = plan_arch_sheets(hyd, mode="compact")
            plan_permit = plan_arch_sheets(hyd, mode="permit")
            plan_1fl = plan_arch_sheets(spec1, mode="full")

            # Entity-driven dynamic scaling: 3 storeys produces more Group 2 sheets than 1 storey
            g2_3 = [p for p in plan_full if p.get("group") == "G2"]
            g2_1 = [p for p in plan_1fl if p.get("group") == "G2"]
            self.assertGreater(len(g2_3), len(g2_1))
            self.assertGreater(len(plan_full), len(plan_permit))
            self.assertGreaterEqual(len(plan_full), len(plan_compact))

    def test_arch_dossier_100pct_coverage_pure_kt_and_zero_ledger_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = self._make_spec(tmp, floors=3)
            res = generate_arch_dossier_pdf(spec, {}, {}, {}, os.path.join(tmp, "out"))
            assert_pdf_a3_landscape(self, res["pdf_path"])
            assert_ledger_clean(self, res["ledger_audit"], "KT-CORE")

            txt = "\n".join((p.extract_text() or "") for p in PdfReader(res["pdf_path"]).pages)
            for tok in (
                "KT-01", "KT-02", "KT-07", "KT-02B",
                "MẶT ĐỨNG CHÍNH", "MẶT ĐỨNG BÊN PHẢI", "MẶT ĐỨNG SAU", "MẶT ĐỨNG BÊN TRÁI",
                "KHAI TRIỂN MẶT CẮT TƯỜNG",
                "MẶT BẰNG KIẾN TRÚC", "MẶT BẰNG ĐỊNH VỊ TƯỜNG XÂY", "MẶT BẰNG LÁT SÀN",
                "MẶT BẰNG ĐỊNH VỊ CỬA", "MẶT BẰNG TRẦN THẠCH CAO",
                "BẢNG THỐNG KÊ NỘI THẤT",
            ):
                self.assertIn(tok, txt, f"Missing arch sheet section: {tok}")

            # Pure Architecture invariant (no Struct/MEP pages mixed inside KT PDF)
            for forbidden in ("PHẦN KẾT CẤU", "SƠ ĐỒ ĐƠN TUYẾN", "P-00-03"):
                self.assertNotIn(forbidden, txt)

            # 100% occupied storeys covered in thematic Group 2
            occ = [s for s in spec["storeys"] if not str(s["id"]).upper().startswith("R")]
            g2_arch = [s for s in res["sheet_plan"] if s.get("kind") == "ARCH"]
            self.assertEqual({s["storey_id"] for s in g2_arch}, {s["id"] for s in occ})

            # Group 4 & Group 5 coverage (Phase 5)
            from ai_architect_backend.arch.dossier.arch_details import cluster_unique_stairs, cluster_unique_wcs
            from ai_architect_backend.arch.drawings_2d import opening_schedule_rows
            from ai_architect_backend.arch.lib_store import load_catalog

            plan = res["sheet_plan"]
            n_wc = len(cluster_unique_wcs(spec))
            n_st = len(cluster_unique_stairs(spec))
            self.assertGreaterEqual(len([p for p in plan if str(p.get("kind") or "").startswith("WC_")]), 2 * n_wc)
            self.assertGreaterEqual(len([p for p in plan if str(p.get("kind") or "").startswith("STAIR_")]), 4 * n_st)
            self.assertEqual(len([p for p in plan if str(p.get("kind") or "").startswith("WP_")]), 4)
            self.assertTrue(any(p.get("kind") == "CEIL_DETAIL" for p in plan))
            self.assertTrue(any(p.get("kind") == "RAILING_STEPS" for p in plan))

            cat_items = (load_catalog() or {}).get("items") or {}
            op_marks = {r["mark"] for r in opening_schedule_rows(spec, cat_items)}
            g5_detail_marks = {p["row"]["mark"] for p in plan if p.get("kind") == "OPENING_DETAIL"}
            self.assertEqual(g5_detail_marks, op_marks)
            self.assertIn("BẢNG THỐNG KÊ HỆ THỐNG CỬA ĐI", txt)
            for mk in op_marks:
                self.assertIn(f"CHI TIẾT CỬA {mk}", txt)


if __name__ == "__main__":
    unittest.main()
