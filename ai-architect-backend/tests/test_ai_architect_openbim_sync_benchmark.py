"""Tests for benchmark parity upgrades & bidirectional 2D <-> 3D parameter synchronization:
- IfcStair + IfcElementQuantity (Qto_*BaseQuantities) in compile_ifc4
- COBie_Handover.xlsx (10 sheets) + QA_Issues.bcfzip (BCF 2.1) exporters
- TCVN 5671:2012 dedicated sheets (KT-02B roof plan, KT-05 1:20 stair, KT-06 1:20 WC) + ezdxf.audit()
- Bidirectional 2D <-> 3D parameter sync + Gate X3_2d_3d_parameter_sync
"""
import json
import os
import tempfile
import unittest
import zipfile

import ifcopenshell
import openpyxl

from ai_architect_backend.arch import (
    aa_intake,
    aa_style_planner,
    aa_template_3d,
    arch_checks,
    cost_vn,
    drawings_2d,
    engine,
    floorplan_sync,
    flow_handover,
    ifc_builder,
    openbim_handover,
    qto_engine,
)


class TestOpenBimSyncAndBenchmarks(unittest.TestCase):
    def test_ifc4_stair_qto_cobie_bcf_dxf_audit_and_tcvn_sheets(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "TCVN Benchmark House",
                    "houseType": "nha_pho",
                    "landWidth": 5.2,
                    "landLength": 16.0,
                    "floors": 3,
                    "bedrooms": 3,
                    "targetBudgetM": 2400,
                    "roofType": "Mái Nhật",
                },
            )
            pdir = created["projectDir"]
            spec, spath = engine.load_spec(pdir, "rev1")
            rdir = os.path.dirname(spath)
            build_dir = os.path.join(rdir, "build")
            draw_dir = os.path.join(rdir, "drawings")
            cost_dir = os.path.join(rdir, "cost")
            os.makedirs(build_dir, exist_ok=True)
            os.makedirs(draw_dir, exist_ok=True)
            os.makedirs(cost_dir, exist_ok=True)

            # Attach blueprint_3d & run IFC4 compile
            aa_template_3d.refresh_spec_blueprint_3d(spec)
            ifc_path = os.path.join(build_dir, "design.ifc")
            ifc_res = ifc_builder.compile_ifc4(spec, ifc_path)
            self.assertGreaterEqual(ifc_res["counts"]["stair_assemblies"], 1)
            self.assertGreaterEqual(ifc_res["counts"]["element_quantities"], 20)

            model = ifcopenshell.open(ifc_path)
            self.assertGreaterEqual(len(model.by_type("IfcStair")), 1)
            self.assertGreaterEqual(len(model.by_type("IfcStairFlight")), 1)
            self.assertGreaterEqual(len(model.by_type("IfcElementQuantity")), 20)

            # Quality checks including Gate X3
            chk = arch_checks.run_all_arch_checks(spec, ifc_path=ifc_path)
            gates = {r["gate"]: r for r in (chk.get("results") or [])}
            self.assertIn("X3_2d_3d_parameter_sync", gates)
            self.assertTrue(gates["X3_2d_3d_parameter_sync"]["ok"], msg=str(gates["X3_2d_3d_parameter_sync"]))

            # QTO + COBie + BCF
            qto = qto_engine.compute_project_qto(spec)
            est = cost_vn.estimate_project_cost(spec, qto)
            cobie_path = os.path.join(cost_dir, "COBie_Handover.xlsx")
            cobie_res = openbim_handover.export_cobie_xlsx(spec, qto, cobie_path)
            self.assertEqual(cobie_res["sheet_count"], 10)
            self.assertTrue(os.path.isfile(cobie_path))
            wb = openpyxl.load_workbook(cobie_path, read_only=True)
            self.assertEqual(len(wb.sheetnames), 10)
            self.assertIn("Component", wb.sheetnames)
            self.assertGreater(cobie_res["components_count"], 5)
            wb.close()

            bcf_path = os.path.join(build_dir, "QA_Issues.bcfzip")
            bcf_res = openbim_handover.export_bcfzip([], spec, bcf_path)
            self.assertEqual(bcf_res["topics"], 1)
            with zipfile.ZipFile(bcf_path, "r") as zf:
                names = zf.namelist()
                self.assertIn("bcf.version", names)
                self.assertTrue(any(n.endswith("markup.bcf") for n in names))
                self.assertTrue(any(n.endswith("viewpoint.bcfv") for n in names))

            # DXF audit & TCVN PDF sheets
            dxf_files = drawings_2d.generate_dxf_drawings(spec, draw_dir)
            self.assertGreaterEqual(len(dxf_files), 2)
            audit_json = os.path.join(draw_dir, "dxf_audit.json")
            self.assertTrue(os.path.isfile(audit_json))
            with open(audit_json, "r", encoding="utf-8") as af:
                aud = json.load(af)
            self.assertEqual(aud["total_errors"], 0)

            pdf_res = drawings_2d.generate_pdf_and_png_sheets(spec, qto, est, chk, draw_dir)
            sheet_codes = [s["sheet"] for s in (pdf_res.get("sheet_scale_log") or [])]
            self.assertIn("KT-02B", sheet_codes)
            self.assertIn("KT-05", sheet_codes)
            self.assertIn("KT-06", sheet_codes)
            self.assertIn("KC-01", sheet_codes)
            self.assertIn("KC-02", sheet_codes)
            self.assertIn("KC-03", sheet_codes)

            sub_path = os.path.join(cost_dir, "Thuyet_Minh_Ky_Thuat_va_Submittal.pdf")
            sub_res = openbim_handover.export_technical_submittal_pdf(spec, qto, chk, sub_path)
            self.assertTrue(os.path.isfile(sub_path))
            self.assertGreaterEqual(int(sub_res.get("pages", 0)), 2)
            self.assertGreaterEqual(int(sub_res.get("submittal_items", 0)), 1)
            with open(sub_path, "rb") as pf:
                self.assertEqual(pf.read(4), b"%PDF")

            clean_rels = [item[0] for item in flow_handover.CLEAN_ITEMS]
            self.assertIn("cost/COBie_Handover.xlsx", clean_rels)
            self.assertIn("build/QA_Issues.bcfzip", clean_rels)
            self.assertIn("cost/Thuyet_Minh_Ky_Thuat_va_Submittal.pdf", clean_rels)

    def test_bidirectional_2d_to_3d_opening_sync_preserves_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Sync 2D 3D Test",
                    "houseType": "nha_pho",
                    "landWidth": 5.4,
                    "landLength": 15.0,
                    "floors": 3,
                },
            )
            pdir = created["projectDir"]
            spec, spath = engine.load_spec(pdir, "rev1")

            bplan = {
                "has_explicit_floors_spec": True,
                "use_custom_facade": True,
                "roof": {"roof_kind": "flat", "slope_deg": 3},
                "facade_components": {"has_wood_louvers": True, "railing_style": "glass"},
                "floors_spec": [
                    {
                        "floor": 1,
                        "has_balcony": False,
                        "bays": [
                            {"x0": 0.0, "x1": 1.0, "kind": "door", "material": "glass", "has_canopy": True},
                        ],
                    },
                    {
                        "floor": 2,
                        "has_balcony": True,
                        "cantilever_m": 0.9,
                        "bays": [
                            {"x0": 0.0, "x1": 0.65, "kind": "window", "material": "glass"},
                            {"x0": 0.65, "x1": 1.0, "kind": "louver_screen", "material": "wood"},
                        ],
                    },
                    {
                        "floor": 3,
                        "has_balcony": True,
                        "cantilever_m": 0.6,
                        "bays": [
                            {"x0": 0.0, "x1": 1.0, "kind": "window", "material": "glass"},
                        ],
                    },
                ],
            }
            spec["architectural_plan"] = {"build_plan": bplan}
            spec["template_3d_context"] = {"house_type_id": "nha_pho", "build_plan": bplan}
            aa_template_3d.refresh_spec_blueprint_3d(spec)

            # Simulate user editing the F2 front window in 2D to become narrower on the left side (width 1600mm, offset 400mm)
            f2_front_win = next(
                o for o in spec["openings"]
                if o.get("storey_id") == "F2" and "-FACADE-" in str(o.get("id") or "")
            )
            f2_front_win["width_mm"] = 1600
            f2_front_win["offset_mm"] = 400
            with open(spath, "w", encoding="utf-8") as sf:
                json.dump(spec, sf, ensure_ascii=False, indent=2)

            res = floorplan_sync.sync_floorplan_2d_to_spec(pdir, "rev1", None, freeze_architecture=True)
            self.assertTrue(res["ok"])
            self.assertTrue(res["all_ok"], msg=str(res.get("checks")))

            spec_after, _ = engine.load_spec(pdir, "rev1")
            bays_f2 = spec_after["architectural_plan"]["build_plan"]["floors_spec"][1]["bays"]
            # Reverse sync updated Bay 0 width to ~0.31 instead of staying 0.65, while preserving louver bay
            self.assertLess(float(bays_f2[0]["x1"]), 0.55)
            self.assertTrue(any(b.get("kind") == "louver_screen" for b in bays_f2))
            self.assertTrue((spec_after.get("blueprint_3d") or {}).get("syncParams"))
            rdir = os.path.dirname(spath)
            self.assertTrue(os.path.isfile(os.path.join(rdir, "cost", "COBie_Handover.xlsx")))
            self.assertTrue(os.path.isfile(os.path.join(rdir, "build", "QA_Issues.bcfzip")))
            self.assertTrue(os.path.isfile(os.path.join(rdir, "cost", "Thuyet_Minh_Ky_Thuat_va_Submittal.pdf")))


if __name__ == "__main__":
    unittest.main()
