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

    def test_kc_geometry_coordinates_numbering_rebar_parity_and_cold_sla(self):
        from ai_architect_backend.arch.dossier.master_assembler import (
            audit_struct_dossier_semantics,
            plan_full_dossier,
            render_single_sheet,
        )

        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Nhà phố 3 tầng 5x15.5m Red-First KC",
                    "houseType": "nha-pho",
                    "landWidth": 5.0,
                    "landLength": 15.5,
                    "floors": 3,
                    "bedrooms": 3,
                    "roofType": "Mái bằng",
                },
            )
            pdir = created["projectDir"]
            spec, _ = E.load_spec(pdir, "rev1")
            struct_detailing.compute_structural_detailing(spec)

            failures: list[str] = []

            # 1. Verify plan_full_dossier KC matches dynamic plan_struct_sheets(spec)
            try:
                from ai_architect_backend.arch.dossier.struct_sheets import plan_struct_sheets
                kc_dyn = [p["code"] for p in plan_struct_sheets(spec, mode="full")]
            except Exception as exc:
                kc_dyn = []
                failures.append(f"plan_struct_sheets unavailable: {exc}")

            full_plan = plan_full_dossier(pdir, "rev1", mode="full")
            kc_master = [p["code"] for p in (full_plan.get("disciplines") or {}).get("KC", [])]
            if kc_dyn and kc_master != kc_dyn:
                failures.append(f"plan_full_dossier KC ({len(kc_master)}) != plan_struct_sheets ({len(kc_dyn)})")
            if not kc_dyn:
                failures.append(f"plan_full_dossier KC still using static/legacy list: {kc_master}")

            # 2. Cold-start single-sheet render SLA (< 2.0s) across representative S0..S6 sheets BEFORE full build
            rep_codes = ["KC-00", "KC-02", "KC-04", "KC-07", "KC-15", "KC-20", "KC-28", "KC-30", "KC-35"]
            if kc_dyn:
                plan_items = plan_struct_sheets(spec, mode="full")
                rep_codes = []
                for pred in (
                    lambda p: p.get("kind") == "COVER_TOC",
                    lambda p: p.get("kind") == "GUIDE_TABLES",
                    lambda p: p.get("kind") == "FOUND_PLAN",
                    lambda p: p.get("kind") == "FOOTING_DETAIL",
                    lambda p: p.get("kind") == "COL_ELEV",
                    lambda p: p.get("kind") == "FLOOR_SLAB_REBAR",
                    lambda p: p.get("kind") == "BEAM_DETAIL",
                    lambda p: p.get("kind") == "STAIR_SECTIONS",
                    lambda p: p.get("kind") == "BBS_PAGE",
                    lambda p: p.get("kind") == "SUMMARY_DASHBOARD",
                ):
                    hit = next((p["code"] for p in plan_items if pred(p)), None)
                    if hit and hit not in rep_codes:
                        rep_codes.append(hit)

            for sc in rep_codes:
                cold = render_single_sheet(pdir, "rev1", sc, render_png=True)
                self.assertTrue(cold["ok"], f"Cold render failed for {sc}")
                if cold["elapsed_s"] >= 2.0:
                    failures.append(f"Cold single-sheet {sc} exceeded 2.0s SLA: {cold['elapsed_s']}s")
                assert_pdf_a3_landscape(self, cold["pdf_path"])
                self.assertTrue(cold.get("png_path") and os.path.isfile(cold["png_path"]), f"Missing PNG for {sc}")
                txt_cold = (PdfReader(cold["pdf_path"]).pages[0].extract_text() or "").upper()
                if "CHẾ ĐỘ XEM NHANH" in txt_cold or "TRÍCH XUẤT NHANH TỪ DESIGN SPEC" in txt_cold:
                    failures.append(f"Cold single-sheet {sc} fell back to stub 'CHẾ ĐỘ XEM NHANH'")

            # 3. Full PRELIM Structural Dossier + 8-Gate Geometry/Coordinate/Semantic Audit + Null != 0 BOQ check
            qto_data = qto_engine.compute_project_qto(spec, pricebook_path=E.project_pricebook(pdir))
            est_data = cost_vn.estimate_project_cost(spec, qto_data, pricebook_path=E.project_pricebook(pdir))
            rebar_lines = [l for l in est_data["boq_lines"] if "REBAR" in l.get("item_code", "")]
            self.assertTrue(all(l.get("line_total_vnd") is None for l in rebar_lines))

            res = generate_struct_shop_drawing_pdf(spec, qto_data, est_data, os.path.join(tmp, "out_prelim"))
            assert_pdf_a3_landscape(self, res["pdf_path"])
            assert_ledger_clean(self, res["ledger_audit"], "KC-PRELIM-RED-FIRST")
            sem = audit_struct_dossier_semantics(spec, res)
            if not sem["ok"]:
                failures.append(
                    f"PRELIM 8-Gate violations ({sem['violation_count']}) in { {k: len(v) for k, v in sem['gates'].items() if v} }:\n  - "
                    + "\n  - ".join(sem["violations"][:20])
                )

            # 4. Full APPROVED Structural Dossier + 8-Gate Audit
            spec_app = copy.deepcopy(spec)
            struct_detailing.apply_engineer_rebar_approval(
                spec_app,
                approver_name="KS. Nguyễn Văn An",
                approval_id="CCHN-008812",
            )
            res_app = generate_struct_shop_drawing_pdf(spec_app, qto_data, est_data, os.path.join(tmp, "out_approved"))
            assert_pdf_a3_landscape(self, res_app["pdf_path"])
            assert_ledger_clean(self, res_app["ledger_audit"], "KC-APPROVED-RED-FIRST")
            sem_app = audit_struct_dossier_semantics(spec_app, res_app)
            if not sem_app["ok"]:
                failures.append(
                    f"APPROVED 8-Gate violations ({sem_app['violation_count']}):\n  - "
                    + "\n  - ".join(sem_app["violations"][:12])
                )

            self.assertEqual(failures, [], msg="\n".join(failures))

    def test_kc_adaptive_roof_eccentric_footings_and_json_rules(self):
        from ai_architect_backend.arch.dossier.master_assembler import audit_struct_dossier_semantics

        with tempfile.TemporaryDirectory() as tmp:
            # 1. Verify JSON rules catalog & per-spec overrides
            rules_default = struct_detailing.load_structural_design_rules()
            for req_key in (
                "meta",
                "layout_rules",
                "cover_mm_tcvn5574_table19",
                "anchorage_lap_multipliers_tcvn5574_10_3_5",
                "design_loads_tcvn2737_2023",
                "lintel_catalog",
                "masonry_stiffeners",
                "septic_rc_rules",
                "steel_roof_framing_rules",
                "market_sanity_reference",
            ):
                self.assertIn(req_key, rules_default)
            self.assertTrue(rules_default["meta"].get("rule_source"))
            self.assertTrue(rules_default["market_sanity_reference"].get("disclaimer_vi"))

            rules_ov = struct_detailing.load_structural_design_rules(
                {"structural_design_rules": {"layout_rules": {"beams_per_detail_sheet": 2}}}
            )
            self.assertEqual(rules_ov["layout_rules"]["beams_per_detail_sheet"], 2)

            # 2. Steel-framed pitched roof townhouse (5x15.5m -> eccentric boundary footings + strip wall footing + 2 steel roof sheets)
            c_steel = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Nhà phố Mái tôn Kèo thép",
                    "houseType": "nha-pho",
                    "landWidth": 5.0,
                    "landLength": 15.5,
                    "floors": 3,
                    "bedrooms": 3,
                    "roofType": "Mái tôn",
                },
            )
            spec_steel, _ = E.load_spec(c_steel["projectDir"], "rev1")
            spec_steel.setdefault("exterior", {})["roofType"] = "Mái tôn khung kèo thép"
            spec_steel["exterior"]["roofKind"] = "pitched"
            struct_detailing.compute_structural_detailing(spec_steel)
            res_steel = generate_struct_shop_drawing_pdf(spec_steel, {}, {}, os.path.join(tmp, "out_steel"))
            assert_pdf_a3_landscape(self, res_steel["pdf_path"])
            assert_ledger_clean(self, res_steel["ledger_audit"], "KC-STEEL-ROOF")
            sem_steel = audit_struct_dossier_semantics(spec_steel, res_steel)
            self.assertTrue(sem_steel["ok"], msg="\n".join(sem_steel["violations"][:12]))

            txt_steel = "\n".join((p.extract_text() or "") for p in PdfReader(res_steel["pdf_path"]).pages)
            self.assertIn("RANH ĐẤT", txt_steel)
            self.assertIn("KÈO", txt_steel)
            self.assertIn("XÀ GỒ", txt_steel)
            self.assertIn("TCVN 5575", txt_steel)
            self.assertIn("PL100", txt_steel)
            self.assertIn("M12", txt_steel)

            # 3. Wide Villa with Flat RC roof (interior concentric footings + 1 flat RC roof sheet)
            c_villa = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Biệt thự Mái bằng BTCT",
                    "houseType": "biet-thu",
                    "landWidth": 10.0,
                    "landLength": 16.0,
                    "floors": 2,
                    "bedrooms": 4,
                    "roofType": "Mái bằng",
                },
            )
            spec_villa, _ = E.load_spec(c_villa["projectDir"], "rev1")
            spec_villa.setdefault("exterior", {})["roofType"] = "Mái bằng BTCT"
            spec_villa["exterior"]["roofKind"] = "flat"
            struct_detailing.compute_structural_detailing(spec_villa)
            res_villa = generate_struct_shop_drawing_pdf(spec_villa, {}, {}, os.path.join(tmp, "out_villa"))
            assert_pdf_a3_landscape(self, res_villa["pdf_path"])
            assert_ledger_clean(self, res_villa["ledger_audit"], "KC-FLAT-VILLA")
            sem_villa = audit_struct_dossier_semantics(spec_villa, res_villa)
            self.assertTrue(sem_villa["ok"], msg="\n".join(sem_villa["violations"][:12]))

            txt_villa = "\n".join((p.extract_text() or "") for p in PdfReader(res_villa["pdf_path"]).pages)
            self.assertIn("SÊ NÔ", txt_villa)
            self.assertIn("BỒN NƯỚC", txt_villa)


if __name__ == "__main__":
    unittest.main()
