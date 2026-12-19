"""End-to-End Multi-Typology Dossier Standardization & Anti-Hardcode Verification Suite.

Verifies that `ho-so-mau` is treated purely as a structural/graphic package standard while
every technical parameter, grid axis span, structural member, rebar schedule, and MEP subsystem
adapts dynamically to diverse building typologies without phantom drawings or hardcoded 1526 constants.
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest

from pypdf import PdfReader

from ai_architect_backend.arch import (
    aa_intake,
    cost_vn,
    elec_router,
    engine as E,
    mep_router,
    qto_engine,
    rebar_bbs,
    struct_detailing,
)
from ai_architect_backend.arch.dossier import (
    derive_project_dossier_profile,
    grade_dossier_package,
    resolve_expected_sheet_kinds,
    resolve_forbidden_phantom_sheet_kinds,
    run_parallel_dossier_agents,
)
from ai_architect_backend.arch.dossier.master_assembler import assemble_master_dossier


def _rebuild_project_engineering_and_cost(pdir: str, spec: dict, rev: str = "rev1") -> dict:
    """Re-run structural detailing, BBS, MEP routers, QTO, and Estimate after mutating `spec`."""
    rdir = E.rev_dir(pdir, rev)
    spath = os.path.join(rdir, "design_spec.json")
    spec.pop("structural_detailing", None)
    spec.pop("prelim_rebar_bbs", None)
    spec.pop("elec_calc_report", None)
    spec.pop("plumbing_hydraulic_report", None)
    spec.pop("hvac_system", None)

    elec_router.route_building_electrical(spec)
    mep_router.route_building_mep(spec)
    struct_detailing.compute_structural_detailing(spec)
    spec["prelim_rebar_bbs"] = rebar_bbs.compute_prelim_rebar_bbs(spec)

    with open(spath, "w", encoding="utf-8") as fh:
        json.dump(spec, fh, ensure_ascii=False, indent=2)

    cost_dir = os.path.join(rdir, "cost")
    os.makedirs(cost_dir, exist_ok=True)
    pb_path = E.project_pricebook(pdir)
    qto = qto_engine.compute_project_qto(spec, pricebook_path=pb_path)
    est = cost_vn.estimate_project_cost(spec, qto, pricebook_path=pb_path)
    with open(os.path.join(cost_dir, "qto.json"), "w", encoding="utf-8") as qf:
        json.dump(qto, qf, ensure_ascii=False, indent=2)
    with open(os.path.join(cost_dir, "estimate.json"), "w", encoding="utf-8") as ef:
        json.dump(est, ef, ensure_ascii=False, indent=2)
    return spec


class TestDossierMultiTypologyStandardization(unittest.TestCase):
    def _assert_zero_phantom_and_excellent_grade(self, pdir: str, spec: dict, label: str) -> dict:
        prof = derive_project_dossier_profile(spec)
        asm = assemble_master_dossier(pdir, "rev1", parallel=True, run_grader=True)
        self.assertTrue(asm["ok"], f"[{label}] assemble_master_dossier failed: {asm}")

        agents = asm["parallel_agents"]["agents"]
        for disc in ("KT", "KC", "MEP", "DT"):
            ag = agents[disc]
            self.assertTrue(ag["ok"], f"[{label}] {disc} agent failed: {ag}")
            self.assertEqual(ag["ledger_audit"]["overlap_count"], 0, f"[{label}] {disc} overlaps: {ag['ledger_audit']}")
            self.assertEqual(ag["ledger_audit"]["overflow_count"], 0, f"[{label}] {disc} overflows: {ag['ledger_audit']}")
            self.assertTrue(ag["semantic_audit"]["ok"], f"[{label}] {disc} semantic violations: {ag['semantic_audit']}")

            present_kinds = {str(p.get("kind") or "") for p in (ag.get("sheet_plan") or [])}
            forbidden = set(resolve_forbidden_phantom_sheet_kinds(prof, disc))
            self.assertEqual(
                present_kinds & forbidden,
                set(),
                f"[{label}] {disc} emitted forbidden phantom kinds: {present_kinds & forbidden}",
            )
            expected = set(resolve_expected_sheet_kinds(prof, disc))
            self.assertTrue(
                expected.issubset(present_kinds),
                f"[{label}] {disc} missing expected kinds: {expected - present_kinds}",
            )

        sc = grade_dossier_package(pdir, "rev1", run_cold_sla_check=False, write_reports=True)
        self.assertEqual(sc["hard_failures"], [], f"[{label}] Hard failures: {sc['hard_failures']}")
        self.assertEqual(sc["verdict"], "PASS_EXCELLENT", f"[{label}] Verdict={sc['verdict']}, findings={sc['findings']}")
        self.assertGreaterEqual(sc["score_100"], 90.0, f"[{label}] Score < 90: {sc['score_100']}")
        return asm

    def test_1_storey_nha_cap_4_pitched_roof_1phase_no_phantom_stairs_or_balcony(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Nhà cấp 4 Mái Thái 1 tầng (8x14m)",
                    "houseType": "nha-cap-4",
                    "landWidth": 8.0,
                    "landLength": 14.0,
                    "floors": 1,
                    "bedrooms": 2,
                    "roofType": "Mái Thái",
                },
            )
            pdir = created["projectDir"]
            spec, _ = E.load_spec(pdir, "rev1")
            spec = _rebuild_project_engineering_and_cost(pdir, spec)
            prof = derive_project_dossier_profile(spec)

            self.assertTrue(prof["is_single_storey"])
            self.assertFalse(prof["has_stairs"])
            self.assertFalse(prof["has_balcony"])
            self.assertTrue(prof["is_steel_roof"])
            self.assertFalse(prof["has_any_suspended_rc_slab"])
            self.assertEqual(prof["elec_phases"], 1)

            # Verify zero stair concrete & zero TH* stair rebar in BBS
            sdet = spec["structural_detailing"]
            self.assertNotIn("Cầu thang BTCT", sdet.get("concrete_volume_breakdown") or {})
            bbs_marks = {str(r.get("bar_mark")) for r in (spec["prelim_rebar_bbs"].get("rows") or [])}
            self.assertFalse(any(m.startswith("TH") for m in bbs_marks), f"Phantom stair rebar in 1F house: {bbs_marks}")
            self.assertNotIn("CX-TOP", bbs_marks)

            asm = self._assert_zero_phantom_and_excellent_grade(pdir, spec, "NHA_CAP_4_1F")
            mep_pdf = asm["discipline_pdfs"]["MEP"]
            mep_txt = "\n".join((p.extract_text() or "") for p in PdfReader(mep_pdf).pages)
            self.assertIn("ĐỒNG HỒ EVN 1P", mep_txt)
            self.assertNotIn("ĐỒNG HỒ EVN 3P", mep_txt)
            self.assertNotIn("(1500 - 3000L)", mep_txt)

    def test_1_storey_prefab_workshop_without_wc_hvac_septic_or_roof_tank(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Xưởng tiền chế kho sạch 1 tầng (12x20m)",
                    "houseType": "nha-tien-che",
                    "landWidth": 12.0,
                    "landLength": 20.0,
                    "floors": 1,
                    "bedrooms": 1,
                    "roofType": "Mái tôn",
                },
            )
            pdir = created["projectDir"]
            spec, _ = E.load_spec(pdir, "rev1")
            # Strip WC spaces & sanitary fixtures to represent a pure dry storage/workshop building
            spec["spaces"] = [sp for sp in (spec.get("spaces") or []) if str(sp.get("kind") or "").lower() != "wc"]
            spec["fixtures"] = [
                fx for fx in (spec.get("fixtures") or [])
                if not any(t in str(fx.get("sku") or "").upper() for t in ("WC", "TOILET", "LAVABO", "SHOWER", "URINAL"))
            ]
            spec["wastewater_mode"] = "none"
            spec["water_supply_mode"] = "direct_municipal"
            spec["has_roof_tank"] = False
            spec["hvac_mode"] = "none"
            spec["has_hvac"] = False
            spec["elec_phases"] = 3
            spec = _rebuild_project_engineering_and_cost(pdir, spec)
            prof = derive_project_dossier_profile(spec)

            self.assertFalse(prof["has_wc"])
            self.assertFalse(prof["has_rc_septic"])
            self.assertFalse(prof["has_any_septic"])
            self.assertFalse(prof["has_roof_tank"])
            self.assertFalse(prof["has_hvac"])
            self.assertNotEqual(prof["front_axis_span"], "A-B", f"Expected multi-bay X grid, got {prof['x_axis_labels']}")

            bbs_marks = {str(r.get("bar_mark")) for r in (spec["prelim_rebar_bbs"].get("rows") or [])}
            self.assertFalse(any(m.startswith("BPH") for m in bbs_marks), f"Phantom septic rebar: {bbs_marks}")
            self.assertFalse(any(m.startswith("TH") for m in bbs_marks), f"Phantom stair rebar: {bbs_marks}")

            asm = self._assert_zero_phantom_and_excellent_grade(pdir, spec, "PREFAB_DRY_WORKSHOP_1F")
            kt_txt = "\n".join((p.extract_text() or "") for p in PdfReader(asm["discipline_pdfs"]["KT"]).pages)
            self.assertIn(f"TRỤC {prof['front_axis_span']}", kt_txt.upper())
            self.assertNotIn("MẶT ĐỨNG CHÍNH (TRỤC A-B)", kt_txt.upper())

            mep_codes = [str(c) for c in asm["parallel_agents"]["agents"]["MEP"]["sheet_codes"]]
            self.assertFalse(any(c.startswith("ME-05-") for c in mep_codes), f"HVAC sheets should be omitted: {mep_codes}")
            self.assertFalse(any(c.startswith("P-04-") for c in mep_codes), f"WC sheets should be omitted: {mep_codes}")
            self.assertNotIn("P-06-05", mep_codes)
            self.assertNotIn("P-06-07", mep_codes)

    def test_3_storey_villa_pile_foundation_b30_concrete_and_precast_composite_septic(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Biệt thự Mái Nhật Móng Cọc B30 (10x16m 3 tầng)",
                    "houseType": "biet-thu",
                    "landWidth": 10.0,
                    "landLength": 16.0,
                    "floors": 3,
                    "bedrooms": 4,
                    "roofType": "Mái Nhật",
                },
            )
            pdir = created["projectDir"]
            spec, _ = E.load_spec(pdir, "rev1")
            spec.setdefault("engineering_overrides", {})["structure"] = {
                "foundation_type": "pile_cap",
                "concrete_grade": "B30",
            }
            spec["engineering_overrides"]["mep"] = {
                "wastewater_mode": "precast_composite",
            }
            spec = _rebuild_project_engineering_and_cost(pdir, spec)
            prof = derive_project_dossier_profile(spec)

            self.assertEqual(prof["foundation_type"], "pile")
            self.assertEqual(prof["concrete_code"], "B30")
            self.assertFalse(prof["has_rc_septic"])
            self.assertTrue(prof["has_any_septic"])

            asm = self._assert_zero_phantom_and_excellent_grade(pdir, spec, "VILLA_3F_PILE_B30")
            kc_txt = "\n".join((p.extract_text() or "") for p in PdfReader(asm["discipline_pdfs"]["KC"]).pages)
            self.assertIn("MÓNG CỌC", kc_txt.upper())
            self.assertIn("B30", kc_txt.upper())

            mep_txt = "\n".join((p.extract_text() or "") for p in PdfReader(asm["discipline_pdfs"]["MEP"]).pages)
            self.assertIn("COMPOSITE", mep_txt.upper())

    def test_5_storey_serviced_apartment_renders_all_5_floors_on_kt06_and_unique_mep_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Căn hộ dịch vụ 5 tầng (6.5x18m)",
                    "houseType": "can-ho-dich-vu",
                    "landWidth": 6.5,
                    "landLength": 18.0,
                    "floors": 5,
                    "bedrooms": 8,
                    "roofType": "Mái bằng",
                },
            )
            pdir = created["projectDir"]
            spec, _ = E.load_spec(pdir, "rev1")
            spec = _rebuild_project_engineering_and_cost(pdir, spec)
            prof = derive_project_dossier_profile(spec)
            self.assertEqual(prof["occupied_storey_count"], 5)

            asm = self._assert_zero_phantom_and_excellent_grade(pdir, spec, "CHDV_5F")
            kt_pages = PdfReader(asm["discipline_pdfs"]["KT"]).pages
            kt_plan = asm["parallel_agents"]["agents"]["KT"]["sheet_plan"]
            pcol_idx = next(i for i, p in enumerate(kt_plan) if p.get("kind") == "PLAN_COLOR")
            kt06_txt = (kt_pages[pcol_idx].extract_text() or "").upper()
            for fl_no in range(1, 6):
                self.assertTrue(
                    f"TẦNG {fl_no}" in kt06_txt or f"F{fl_no}" in kt06_txt,
                    f"KT-06 PLAN_COLOR dropped floor {fl_no}! Page text: {kt06_txt}",
                )

            mep_codes = [str(c) for c in asm["parallel_agents"]["agents"]["MEP"]["sheet_codes"]]
            self.assertEqual(len(mep_codes), len(set(mep_codes)), f"Duplicate MEP sheet codes on 5F: {mep_codes}")


if __name__ == "__main__":
    unittest.main()
