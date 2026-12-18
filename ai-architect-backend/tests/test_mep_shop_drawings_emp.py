"""Integration test for Revit-grade MEP Shop-Drawing Package (`E100–E114`, `M100–M104`, `P100–P117`) & HVAC Router."""
from __future__ import annotations

import copy
import os
import tempfile
import unittest

import ezdxf
from pypdf import PdfReader

from ai_architect_backend.arch import aa_intake, drawings_2d, engine, flow_io, hvac_router, ifc_builder, mep_clash_fix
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

            # 5. Verify Single Source of Truth: IFC4 + QTO/BOQ + Layered MEP AutoCAD DXF + Clash Resolution
            ifc_path = os.path.join(engine.rev_dir(pdir, "rev1"), "build", "design.ifc")
            ifc_res = ifc_builder.compile_ifc4(spec, ifc_path)
            cnts = ifc_res["counts"]
            self.assertGreater(cnts.get("duct_segments", 0), 0)
            self.assertGreater(cnts.get("air_terminals", 0), 0)
            self.assertGreater(cnts.get("hvac_outdoor_units", 0), 0)
            self.assertGreater(cnts.get("hvac_copper_runs", 0), 0)
            self.assertGreater(cnts.get("hvac_condensate_runs", 0), 0)

            qto_codes = {it.get("work_code") for it in (qto.get("qto_records") or [])}
            for req_wc in ("HVAC_COPPER_PIPE_PAIR_M", "HVAC_CONDENSATE_PIPE_M", "HVAC_EXHAUST_DUCT_M", "HVAC_GRILLE_EAG_PC"):
                self.assertIn(req_wc, qto_codes, msg=f"Missing QTO code {req_wc}")
            unpriced = [li for li in (est.get("line_items") or []) if li.get("amount_vnd") is None]
            self.assertEqual(unpriced, [], msg=f"Unexpected unpriced cost lines: {unpriced}")

            dxf_paths = drawings_2d.generate_dxf_drawings(spec, out_dir)
            mep_dxf = os.path.join(out_dir, "Ban_Ve_MEP_AutoCAD.dxf")
            self.assertIn(mep_dxf, dxf_paths)
            self.assertTrue(os.path.isfile(mep_dxf))
            doc = ezdxf.readfile(mep_dxf)
            aud = doc.audit()
            self.assertEqual(len(aud.errors), 0)
            for req_lyr in ("E-LIGHT", "E-SWITCH-ARC", "M-COPPER", "M-EXHAUST-DUCT", "P-SOIL", "P-CW"):
                self.assertIn(req_lyr, doc.layers)

            # Inject an HVAC exhaust-duct vs beam clash on F1 and verify auto-resolution clears hard clashes
            spec_clash = copy.deepcopy(spec)
            bm_f1 = next(b for b in spec_clash["beams"] if b["storey_id"] == "F1")
            st_f1 = next(s for s in spec_clash["storeys"] if s["id"] == "F1")
            z_hit = float(st_f1["elevation_mm"]) + float(st_f1["height_mm"]) - 120.0
            bx0, by0 = bm_f1["start_mm"]
            bx1, by1 = bm_f1["end_mm"]
            mx, my = 0.5 * (bx0 + bx1), 0.5 * (by0 + by1)
            spec_clash["hvac_system"]["exhaust_ducts"].append({
                "id": "HVACR-INJECT-CLASH-001",
                "storey_id": "F1",
                "kind": "EAD",
                "tag": "EAD-D100",
                "diameter_mm": 100.0,
                "start_mm": [mx - 600.0, my - 600.0, z_hit],
                "end_mm": [mx + 600.0, my + 600.0, z_hit],
                "length_mm": 1697.0,
                "ifc_guid": "3xINJECTCLASH000000001",
            })
            flow_io._write_json(os.path.join(engine.rev_dir(pdir, "rev1"), "design_spec.json"), spec_clash)
            before_c = mep_clash_fix.check_mep_clashes(pdir, "rev1", force_detect=True)
            self.assertTrue(any(c["elementA"] == "HVACR-INJECT-CLASH-001" for c in before_c["clashes"]))
            after_c = mep_clash_fix.resolve_mep_clashes(pdir, "rev1")
            self.assertTrue(after_c["resolved"])
            self.assertIn("HVACR-INJECT-CLASH-001", after_c["fixedRuns"])

            # Verify fallback works if generate_mep_shop_drawing_pdf called without pre-run hvac_system
            spec_no_hvac = dict(spec)
            spec_no_hvac.pop("hvac_system", None)
            with tempfile.TemporaryDirectory() as tmp2:
                res2 = generate_mep_shop_drawing_pdf(spec_no_hvac, qto, est, tmp2)
                self.assertTrue(os.path.isfile(res2["pdf_path"]))
                self.assertGreaterEqual(res2["sheet_count"], 18)


if __name__ == "__main__":
    unittest.main()
