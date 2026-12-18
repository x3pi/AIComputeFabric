"""End-to-end verification tests for Full BVTC MEP (Water Tanks, Pumps, Septic, Toilet Split, Detailed Panelboard, 3P Balance, ELV)."""
import json
import os
import tempfile
import unittest

import ezdxf
import ifcopenshell
import pypdf

from ai_architect_backend.arch import aa_house_types, engine as E, mep_clash_fix, qto_engine


class TestAiArchitectMaxMepBvtc(unittest.TestCase):
    def test_full_water_tanks_pumps_septic_toilets_and_detailed_elec_elv(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = {
                "projectCode": "MAX-BVTC-MEP",
                "houseTypeId": "nha-pho",
                "specs": {
                    "houseTypeId": "nha-pho",
                    "landWidth": 5.0,
                    "landLength": 18.0,
                    "floors": 3,
                    "bedrooms": 3,
                    "style": "Hiện đại",
                    "targetBudgetM": 2200,
                },
            }
            created = aa_house_types.upsert_ui_design_project(tmp, payload, build_3d=True)
            self.assertTrue(created["ok"])
            pdir = created["projectDir"]
            rev = created["rev"]

            for sid in (3, 4, 5, 6, 7, 8, 9, 10):
                out = aa_house_types.run_ui_workflow_stage(pdir, rev, sid, payload)
                self.assertTrue(out["ok"], f"Stage {sid} failed: {out}")

            rdir = os.path.join(pdir, "revisions", rev)
            spec, _ = E.load_spec(pdir, rev)

            # 1. Verify Water System (Tanks, Pumps, Solar, Septic, Manhole, Toilet vs Grey Separation)
            eq_kinds = {eq["kind"]: eq for eq in (spec.get("mep_equipment") or [])}
            for req_kind in ("UNDERGROUND_TANK", "TRANSFER_PUMP", "ROOF_TANK", "BOOSTER_PUMP", "SOLAR_HEATER", "SEPTIC_TANK", "MANHOLE", "WATER_HEATER_WC"):
                self.assertIn(req_kind, eq_kinds, f"Missing water equipment {req_kind}")

            wsys = spec.get("mep_water_system") or {}
            self.assertGreaterEqual(wsys.get("toilet_count", 0), 2)
            for tl in wsys.get("toilets") or []:
                self.assertEqual(tl["drain_dn_mm"], 110)
                self.assertEqual(tl["discharge_target"], "SEPTIC-3C-01")
            mep_systems = {r["system"] for r in (spec.get("mep_runs") or [])}
            for req_sys in ("CW_MAIN", "PUMP_RISER", "HW_MAIN", "SOIL_STACK", "GREY_STACK", "VENT_STACK", "SOIL_DRAIN", "GREY_DRAIN"):
                self.assertIn(req_sys, mep_systems, f"Missing separated pipe stack/branch {req_sys}")

            # 2. Verify Detailed Electrical Panelboards, Per-AC/WC/Pump Circuits, 3P Balancing & ELV
            esch = spec.get("elec_schedule") or {}
            p_loads = esch.get("panels") or []
            self.assertGreaterEqual(len(p_loads), 3)
            all_cids = {c["circuit_id"] for pl in p_loads for c in (pl.get("circuits") or [])}
            self.assertTrue(any(cid.endswith("-L1") for cid in all_cids))
            self.assertTrue(any(cid.endswith("-S1") for cid in all_cids))
            self.assertTrue(any(cid.endswith("-WC") for cid in all_cids))
            self.assertTrue(any("-AC" in cid for cid in all_cids))
            self.assertTrue(any(cid.endswith("-RSV") for cid in all_cids))
            pb = esch.get("phase_balance") or {}
            self.assertTrue(pb.get("balanced"), f"3P phase imbalance too high: {pb}")
            self.assertLessEqual(pb.get("imbalance_pct", 99.0), 15.0)
            elv = spec.get("elec_elv") or {}
            self.assertGreaterEqual(elv.get("wifi_count", 0), 3)
            self.assertGreaterEqual(elv.get("cctv_count", 0), 3)
            self.assertGreater(elv.get("total_cat6_m", 0.0), 30.0)

            # 3. Verify Stage 08 auto-resolve reaches 0 clashes in clash_report.json & 0 footing clashes on SEWER_OUT
            with open(os.path.join(rdir, "reports", "clash_report.json"), encoding="utf-8") as fh:
                raw_clash = json.load(fh)
            ftg_sewer_clashes = [
                c for c in (raw_clash.get("clashes") or [])
                if "FTG-" in str(c.get("elementA") or "") and "PIPE-SEWER_OUT" in str(c.get("elementB") or "")
            ]
            self.assertEqual(len(ftg_sewer_clashes), 0, f"SEWER_OUT hits footing: {ftg_sewer_clashes}")
            resolved = mep_clash_fix.resolve_mep_clashes(pdir, rev)
            self.assertTrue(resolved.get("ok"))
            self.assertEqual(resolved.get("total_count"), 0, f"Remaining MEP clashes after resolve: {resolved}")

            # 4. Verify QTO captures all new water & ELV work codes with verified pricing
            qto_res = qto_engine.compute_project_qto(spec)
            qto_wcs = {ln["work_code"] for ln in qto_res["qto_records"]}
            for wc in ("PLUMB_UNDERGROUND_TANK_SET", "PLUMB_ROOF_TANK_SET", "PLUMB_TRANSFER_PUMP_SET", "PLUMB_BOOSTER_PUMP_SET", "PLUMB_SEPTIC_3C_SET", "ELV_RACK_SWITCH_SET", "ELV_WIFI_AP_PC", "ELV_CCTV_POE_PC", "ELV_CAT6_CABLE_M"):
                self.assertIn(wc, qto_wcs, f"QTO missing work code {wc}")

            # 5. Verify IFC4 has IfcTank, IfcPump, IfcBoiler, IfcInterceptor & IfcCommunicationsAppliance
            ifc_f = ifcopenshell.open(os.path.join(rdir, "build", "design.ifc"))
            self.assertGreaterEqual(len(ifc_f.by_type("IfcTank")), 3)
            self.assertGreaterEqual(len(ifc_f.by_type("IfcPump")), 2)
            self.assertGreaterEqual(len(ifc_f.by_type("IfcBoiler")), 2)
            self.assertGreaterEqual(len(ifc_f.by_type("IfcInterceptor")), 1)
            self.assertGreaterEqual(len(ifc_f.by_type("IfcCommunicationsAppliance")), 5)

            # 6. Verify Pure Architectural A3 PDF + Dedicated MEP A3 PDF + 0-error DXFs
            pdf_path = os.path.join(rdir, "drawings", "Ho_So_Ban_Ve_Kien_Truc_A3.pdf")
            self.assertTrue(os.path.isfile(pdf_path), f"Missing A3 PDF at {pdf_path}")
            reader = pypdf.PdfReader(pdf_path)
            self.assertGreaterEqual(len(reader.pages), 6, f"Expected >= 6 pure Arch A3 sheets, got {len(reader.pages)}")
            arch_all_text = "\n".join(pg.extract_text() or "" for pg in reader.pages)
            self.assertNotIn("MẶT BẰNG TIẾP ĐẤT", arch_all_text)

            mep_pdf_path = os.path.join(rdir, "drawings", "Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf")
            self.assertTrue(os.path.isfile(mep_pdf_path), f"Missing dedicated MEP A3 PDF at {mep_pdf_path}")
            mep_reader = pypdf.PdfReader(mep_pdf_path)
            self.assertGreaterEqual(len(mep_reader.pages), 18, f"Expected >= 18 MEP A3 sheets, got {len(mep_reader.pages)}")
            mep_all_text = "\n".join(pg.extract_text() or "" for pg in mep_reader.pages)
            self.assertIn("PHẦN ĐIỆN", mep_all_text)
            self.assertIn("PHẦN CẤP THOÁT NƯỚC", mep_all_text)

            for dxf_name in ("M01_Cap_Thoat_Nuoc_Cac_Tang.dxf", "E01_Dien_Chieu_Sang_Dong_Luc_Tu_Dien.dxf"):
                doc = ezdxf.readfile(os.path.join(rdir, "drawings", dxf_name))
                aud = doc.audit()
                self.assertEqual(len(aud.errors), 0, f"{dxf_name} has DXF errors: {aud.errors}")


if __name__ == "__main__":
    unittest.main()
