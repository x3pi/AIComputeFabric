"""End-to-end tests for BVTC ~95% upgrades:
1. TCVN 5574:2018 preliminary structural detailing + Null != 0 safety + KC-04 / KC-05 + S01 DXF audit.
2. Structural engineer round-trip (CSV handoff + approved_rebar_template -> unlock BBS, bbs.csv, IfcReinforcingBar).
3. MEP shop-drawing depth (dynamic ME-01..ME-04, branch circuits voltage drop <= 3%/5%, drain IL/slope, sleeves).
4. Polygonal / VN-2000 site lots (trapezoid rear wide, corner chamfer, VN-2000 coords, A4 polygon + balcony check).
"""
import json
import os
import shutil
import tempfile
import unittest

import ifcopenshell

from ai_architect_backend.arch import (
    aa_intake,
    aa_template_3d,
    arch_checks,
    cost_vn,
    drawings_2d,
    engine,
    ifc_builder,
    qto_engine,
    rebar_bbs,
    struct_detailing,
    struct_import,
)
from ai_architect_backend.arch.lib_store import load_engineering_rules


class TestBvtcDetailingUpgrade(unittest.TestCase):
    def test_tcvn_5574_structural_detailing_preliminary_and_null_not_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Nha Pho Ket Cau TCVN",
                    "houseType": "nha_pho",
                    "landWidth": 5.0,
                    "landLength": 16.0,
                    "floors": 3,
                    "bedrooms": 3,
                    "soilAllowableKPa": 140,
                    "foundationType": "bang",
                    "concreteGrade": "M300",
                    "steelGrade": "CB400-V",
                },
            )
            pdir = created["projectDir"]
            spec, spath = engine.load_spec(pdir, "rev1")
            rdir = os.path.dirname(spath)
            build_dir = os.path.join(rdir, "build")
            draw_dir = os.path.join(rdir, "drawings")
            os.makedirs(build_dir, exist_ok=True)
            os.makedirs(draw_dir, exist_ok=True)

            sdet = spec.get("structural_detailing") or {}
            self.assertEqual(sdet.get("mode"), "PRELIMINARY_TCVN_5574")
            self.assertEqual(sdet.get("soil_allowable_kPa"), 140.0)
            self.assertGreaterEqual(len(sdet.get("footing_details") or []), 1)
            self.assertGreaterEqual(len(sdet.get("column_details") or []), 1)
            self.assertGreaterEqual(len(sdet.get("beam_details") or []), 1)
            self.assertGreaterEqual(len(sdet.get("slab_details") or []), 1)
            self.assertGreaterEqual(len(sdet.get("draft_bbs_template_bars") or []), 4)

            # Strict Null != 0 preservation before human sign-off
            bbs = rebar_bbs.compute_approved_bbs(spec)
            self.assertFalse(bbs["approved"])
            self.assertIsNone(bbs["total_mass_kg"])

            aa_template_3d.refresh_spec_blueprint_3d(spec)
            ifc_path = os.path.join(build_dir, "design.ifc")
            ifc_builder.compile_ifc4(spec, ifc_path)
            chk = arch_checks.run_all_arch_checks(spec, ifc_path=ifc_path)
            gates = {r["gate"]: r for r in chk["results"]}
            self.assertIn("S2_structural_detailing_integrity", gates)
            self.assertTrue(gates["S2_structural_detailing_integrity"]["ok"], msg=str(gates["S2_structural_detailing_integrity"]))

            qto = qto_engine.compute_project_qto(spec)
            est = cost_vn.estimate_project_cost(spec, qto)
            dxfs = drawings_2d.generate_dxf_drawings(spec, draw_dir)
            self.assertTrue(any(os.path.basename(d) == "S01_Ket_Cau_Mong_Cot_Dam.dxf" for d in dxfs))
            with open(os.path.join(draw_dir, "dxf_audit.json"), "r", encoding="utf-8") as af:
                self.assertEqual(json.load(af)["total_errors"], 0)

            pdf_res = drawings_2d.generate_pdf_and_png_sheets(spec, qto, est, chk, draw_dir)
            codes = [s["sheet"] for s in pdf_res["sheet_scale_log"]]
            self.assertIn("KC-04", codes)
            self.assertIn("KC-05", codes)

    def test_structural_engineer_roundtrip_unlocks_bbs_and_ifc_rebar(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Roundtrip Rebar House",
                    "houseType": "nha_pho",
                    "landWidth": 5.2,
                    "landLength": 16.0,
                    "floors": 3,
                },
            )
            pdir = created["projectDir"]
            spec, spath = engine.load_spec(pdir, "rev1")
            rdir = os.path.dirname(spath)
            handoff_dir = os.path.join(rdir, "build", "structure_handoff")
            h_res = struct_detailing.export_structural_handoff_package(spec, handoff_dir)
            self.assertTrue(os.path.isfile(h_res["csv_path"]))
            self.assertTrue(os.path.isfile(h_res["json_path"]))
            self.assertGreater(h_res["member_rows"], 5)
            self.assertGreater(h_res["bar_rows"], 4)

            # Verify `struct_import` parses the exported template CSV cleanly
            calc_dir = os.path.join(pdir, "inputs", "data", "structure_calc")
            os.makedirs(calc_dir, exist_ok=True)
            shutil.copyfile(h_res["csv_path"], os.path.join(calc_dir, "structure_results.csv"))
            imp_rep = struct_import.build_report(pdir, "rev1", spec, load_engineering_rules(spec=spec)["structure_import"])
            self.assertEqual(imp_rep["status"], "khop", msg=str(imp_rep))

            # Apply human structural engineer approval
            bbs_res = struct_detailing.apply_engineer_rebar_approval(
                spec,
                approver_name="KS. Nguyen Van A",
                approval_id="CCHN-KC-001234",
            )
            self.assertTrue(bbs_res["approved"])
            self.assertGreater(bbs_res["total_net_mass_kg"], 100.0)
            self.assertGreater(bbs_res["total_purchased_stock_mass_kg"], bbs_res["total_net_mass_kg"] * 0.9)

            qto = qto_engine.compute_project_qto(spec)
            est = cost_vn.estimate_project_cost(spec, qto)
            cost_dir = os.path.join(rdir, "cost")
            cost_files = cost_vn.export_cost_deliverables(qto, est, cost_dir)
            self.assertIsNotNone(cost_files.get("bbs_csv"))
            self.assertTrue(os.path.isfile(cost_files["bbs_csv"]))

            aa_template_3d.refresh_spec_blueprint_3d(spec)
            ifc_path = os.path.join(rdir, "build", "design.ifc")
            ifc_res = ifc_builder.compile_ifc4(spec, ifc_path)
            self.assertGreaterEqual(ifc_res["counts"]["reinforcing_bars"], 4)
            model = ifcopenshell.open(ifc_path)
            self.assertGreaterEqual(len(model.by_type("IfcReinforcingBar")), 4)

            chk = arch_checks.run_all_arch_checks(spec, ifc_path=ifc_path)
            draw_dir = os.path.join(rdir, "drawings")
            pdf_res = drawings_2d.generate_pdf_and_png_sheets(spec, qto, est, chk, draw_dir)
            codes = [s["sheet"] for s in pdf_res["sheet_scale_log"]]
            self.assertIn("KC-03", codes)
            self.assertIn("KC-04", codes)
            self.assertIn("KC-05", codes)

    def test_mep_shop_drawing_circuits_voltage_drop_sleeves_and_me04(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Nha O Gia Dinh MEP",
                    "houseType": "nha_pho",
                    "landWidth": 5.0,
                    "landLength": 16.0,
                    "floors": 3,
                    "bedrooms": 3,
                },
            )
            pdir = created["projectDir"]
            spec, spath = engine.load_spec(pdir, "rev1")
            rdir = os.path.dirname(spath)
            build_dir = os.path.join(rdir, "build")
            draw_dir = os.path.join(rdir, "drawings")
            os.makedirs(build_dir, exist_ok=True)
            os.makedirs(draw_dir, exist_ok=True)

            esch = spec.get("elec_schedule") or {}
            self.assertTrue(esch.get("panels"))
            for pl in esch["panels"]:
                circs = pl.get("circuits") or []
                self.assertGreaterEqual(len(circs), 2)
                for cr in circs:
                    lim = 3.0 if "-L" in cr["circuit_id"] else 5.0
                    self.assertLessEqual(cr["voltage_drop_pct"], lim)

            self.assertGreaterEqual(len(spec.get("mep_plumbing_schedule") or []), 1)
            self.assertGreaterEqual(len(spec.get("mep_sleeves") or []), 2)
            self.assertTrue(any(r.get("system") == "RAIN_STACK" for r in (spec.get("mep_runs") or [])))

            aa_template_3d.refresh_spec_blueprint_3d(spec)
            ifc_path = os.path.join(build_dir, "design.ifc")
            ifc_builder.compile_ifc4(spec, ifc_path)
            chk = arch_checks.run_all_arch_checks(spec, ifc_path=ifc_path)
            gates = {r["gate"]: r for r in chk["results"]}
            self.assertIn("M2_mep_shop_drawing_integrity", gates)
            self.assertTrue(gates["M2_mep_shop_drawing_integrity"]["ok"], msg=str(gates["M2_mep_shop_drawing_integrity"]))

            qto = qto_engine.compute_project_qto(spec)
            est = cost_vn.estimate_project_cost(spec, qto)
            drawings_2d.generate_dxf_drawings(spec, draw_dir)
            with open(os.path.join(draw_dir, "dxf_audit.json"), "r", encoding="utf-8") as af:
                self.assertEqual(json.load(af)["total_errors"], 0)
            pdf_res = drawings_2d.generate_pdf_and_png_sheets(spec, qto, est, chk, draw_dir)
            codes = [s["sheet"] for s in pdf_res["sheet_scale_log"]]
            self.assertIn("ME-04", codes)

    def test_polygonal_site_vn2000_setback_and_balcony_compliance(self):
        with tempfile.TemporaryDirectory() as tmp:
            # 1) Trapezoid rear-wide lot (nở hậu)
            c1 = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Lo Dat No Hau",
                    "houseType": "nha_pho",
                    "landWidth": 5.0,
                    "rearWidth": 6.2,
                    "landLength": 16.0,
                    "lotShape": "trapezoid_rear_wide",
                    "roadWidthM": 12.0,
                    "floors": 3,
                },
            )
            spec1, _ = engine.load_spec(c1["projectDir"], "rev1")
            site1 = spec1["site"]
            self.assertTrue(site1["is_irregular_lot"])
            self.assertAlmostEqual(site1["area_m2"], 89.6, places=1)
            self.assertEqual(site1["planning_compliance"]["max_balcony_overhang_m"], 1.2)
            self.assertGreater(len(site1["buildable_polygon_mm"]), 3)

            # 2) Corner-chamfered lot: valid wall check + breach detection when wall enters chamfered corner
            c2 = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Lo Dat Vat Goc",
                    "houseType": "nha_pho",
                    "landWidth": 6.0,
                    "landLength": 16.0,
                    "lotShape": "corner_chamfer",
                    "chamferM": 1.8,
                    "roadWidthM": 15.0,
                    "floors": 2,
                },
            )
            spec2, spath2 = engine.load_spec(c2["projectDir"], "rev1")
            self.assertTrue(spec2["site"]["is_irregular_lot"])
            self.assertEqual(len(spec2["site"]["polygon_mm"]), 5)
            # Push a dummy wall directly into the cut chamfer corner (5950, 50)
            spec2["walls"].append({
                "id": "W-CHAMFER-BREACH",
                "storey_id": "F1",
                "start_mm": [5950.0, 50.0],
                "end_mm": [5950.0, 400.0],
                "thickness_mm": 200,
                "height_mm": 3400,
            })
            chk2 = arch_checks.run_all_arch_checks(spec2)
            a4_g = next(g for g in chk2["results"] if g["gate"] == "A4_site_envelope")
            self.assertFalse(a4_g["ok"])

            # 3) Explicit VN-2000 coordinates (5.0m x 16.0m rotated cadastral parcel)
            c3 = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Lo Dat VN2000",
                    "houseType": "nha_pho",
                    "landWidth": 5.0,
                    "landLength": 16.0,
                    "floors": 2,
                    "vn2000CoordsM": [
                        [1190400.0, 608200.0],
                        [1190403.0, 608204.0],
                        [1190415.8, 608194.4],
                        [1190412.8, 608190.4],
                    ],
                },
            )
            spec3, spath3 = engine.load_spec(c3["projectDir"], "rev1")
            self.assertEqual((spec3["site"].get("cadastral") or {}).get("datum"), "VN-2000")
            self.assertAlmostEqual(spec3["site"]["area_m2"], 80.0, places=1)
            draw_dir3 = os.path.join(os.path.dirname(spath3), "drawings")
            drawings_2d.generate_dxf_drawings(spec3, draw_dir3)
            with open(os.path.join(draw_dir3, "dxf_audit.json"), "r", encoding="utf-8") as af:
                self.assertEqual(json.load(af)["total_errors"], 0)
            qto3 = qto_engine.compute_project_qto(spec3)
            est3 = cost_vn.estimate_project_cost(spec3, qto3)
            chk3 = arch_checks.run_all_arch_checks(spec3)
            pdf3 = drawings_2d.generate_pdf_and_png_sheets(spec3, qto3, est3, chk3, draw_dir3)
            self.assertGreaterEqual(len(pdf3["sheet_scale_log"]), 15)


if __name__ == "__main__":
    unittest.main()
