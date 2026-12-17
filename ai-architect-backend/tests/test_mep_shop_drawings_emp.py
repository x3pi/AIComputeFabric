"""Integration test for Revit-grade MEP Shop-Drawing Package (`E100–E114`, `M100–M104`, `P100–P117`) & HVAC Router."""
from __future__ import annotations

import os
import tempfile
import unittest

from pypdf import PdfReader

from ai_architect_backend.arch import aa_intake, drawings_2d, engine, hvac_router
from ai_architect_backend.arch.cost_vn import estimate_project_cost
from ai_architect_backend.arch.mep_drawings import generate_mep_shop_drawing_pdf
from ai_architect_backend.arch.qto_engine import compute_project_qto


class TestMepShopDrawingsEmp(unittest.TestCase):
    def test_full_emp_shop_drawings_hvac_switch_groups_and_wc_details(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Chung cư mini / Nhà phố 4 tầng MEP",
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

            # 1. Verify switch-group bindings on F1..F4 electrical devices
            switches = [d for d in (spec.get("elec_devices") or []) if d.get("kind") == "SWITCH"]
            lights = [d for d in (spec.get("elec_devices") or []) if d.get("kind") == "LED_DOWNLIGHT"]
            self.assertGreater(len(switches), 0)
            self.assertTrue(any(isinstance(sw.get("controls_groups"), list) and len(sw["controls_groups"]) >= 1 for sw in switches))
            self.assertTrue(all(isinstance(ld.get("switch_group"), int) and ld["switch_group"] >= 1 for ld in lights))

            # 2. Verify HVAC synthesis (ID + OD + copper + condensate + exhaust)
            hv = spec.get("hvac_system") or hvac_router.route_building_hvac(spec).get("hvac_system") or {}
            self.assertGreater(len(hv.get("indoor_units") or []), 0)
            self.assertEqual(len(hv.get("indoor_units") or []), len(hv.get("outdoor_units") or []))
            self.assertGreater(len(hv.get("copper_runs") or []), 0)
            self.assertGreater(len(hv.get("condensate_runs") or []), 0)
            self.assertGreater(len(hv.get("exhaust_ducts") or []), 0)

            # 3. Generate full architectural + dedicated E/M/P MEP A3 PDFs
            out_dir = os.path.join(engine.rev_dir(pdir, "rev1"), "drawings")
            qto = compute_project_qto(spec, pricebook_path=engine.project_pricebook(pdir))
            est = estimate_project_cost(spec, qto, pricebook_path=engine.project_pricebook(pdir))
            check_data = {"passed": 6, "total": 6, "results": []}
            res = drawings_2d.generate_pdf_and_png_sheets(spec, qto, est, check_data, out_dir)

            self.assertTrue(os.path.isfile(res["pdf_path"]))
            mep_pdf = res["mep_pdf_path"]
            self.assertTrue(os.path.isfile(mep_pdf))
            self.assertGreaterEqual(res["mep_sheet_count"], 18)

            reader = PdfReader(mep_pdf)
            self.assertEqual(len(reader.pages), res["mep_sheet_count"])
            full_text = "\n".join(p.extract_text() or "" for p in reader.pages)

            for required_code in (
                "PHẦN ĐIỆN",
                "E100",
                "E101",
                "E102",
                "E103",
                "E106",
                "E109",
                "E110",
                "E111",
                "E113",
                "E114",
                "PHẦN ĐIỀU HÒA THÔNG GIÓ",
                "M100",
                "M101",
                "M104",
                "PHẦN CẤP THOÁT NƯỚC",
                "P100",
                "P101",
                "P102",
                "P106",
                "P107",
                "P111",
                "P116",
                "P117",
            ):
                self.assertIn(required_code, full_text, msg=f"Missing sheet marker {required_code} in MEP PDF")

            # Verify fallback works if generate_mep_shop_drawing_pdf called without pre-run hvac_system
            spec_no_hvac = dict(spec)
            spec_no_hvac.pop("hvac_system", None)
            with tempfile.TemporaryDirectory() as tmp2:
                res2 = generate_mep_shop_drawing_pdf(spec_no_hvac, qto, est, tmp2)
                self.assertTrue(os.path.isfile(res2["pdf_path"]))
                self.assertGreaterEqual(res2["sheet_count"], 18)


if __name__ == "__main__":
    unittest.main()
