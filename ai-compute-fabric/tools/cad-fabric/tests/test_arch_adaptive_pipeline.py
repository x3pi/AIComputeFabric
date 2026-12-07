"""Tests for Multi-Typology Adaptive OpenBIM Pipeline, Modular Subsystems & Agent Research/Critique Loops."""
import json
import os
import tempfile
import unittest

from cadfabric import choices as choices_mod
from cadfabric.arch import adaptive_advisor, engine as arch_engine, nl_planner, spec_schema, subsystems, typology_registry


class TestArchAdaptivePipeline(unittest.TestCase):
    def test_all_eight_typologies_and_vn_keyword_resolution(self):
        packs = typology_registry.load_all_typologies()
        expected = {"townhouse", "fnb_shophouse", "villa", "mini_hotel", "office", "clinic", "kindergarten", "light_industrial"}
        self.assertTrue(expected.issubset(set(packs.keys())))

        self.assertEqual(typology_registry.resolve_typology("", "Thiết kế nhà hàng bánh cuốn 4 tầng")["id"], "fnb_shophouse")
        self.assertEqual(typology_registry.resolve_typology("", "Biệt thự vườn mái nhật 12x20m")["id"], "villa")
        self.assertEqual(typology_registry.resolve_typology("", "Khách sạn mini 5 tầng cho thuê phòng")["id"], "mini_hotel")
        self.assertEqual(typology_registry.resolve_typology("", "Phòng khám nha khoa 3 tầng hiện đại")["id"], "clinic")
        self.assertEqual(typology_registry.resolve_typology("", "Trường mầm non tư thục 3 tầng")["id"], "kindergarten")
        self.assertEqual(typology_registry.resolve_typology("", "Tòa nhà văn phòng công ty 6 tầng")["id"], "office")
        self.assertEqual(typology_registry.resolve_typology("", "Nhà xưởng nhẹ và kho vận 14x24m")["id"], "light_industrial")
        self.assertEqual(typology_registry.resolve_typology("", "Nhà phố gia đình 3 tầng 5x16m")["id"], "townhouse")

    def test_phase05_research_and_multibay_villa_compilation(self):
        with tempfile.TemporaryDirectory() as tmp:
            brief = adaptive_advisor.run_pre_design_research(
                "Thiết kế biệt thự vườn 3 tầng kích thước 12x20m hướng Tây có sân trước 3m",
                ask_fn=None,
                save_dir=tmp,
            )
            self.assertEqual(brief["typology_id"], "villa")
            self.assertIn("lightning_earthing", brief["mandatory_subsystems"])
            self.assertTrue(os.path.isfile(os.path.join(tmp, "adaptive_brief.json")))

            spec = nl_planner.compile_building_program_to_spec(
                {"name": "Biệt thự vườn 3 tầng", "building_type": "villa", "width_mm": 12000, "depth_mm": 20000, "floors": 3, "front_setback_mm": 3000, "north_angle_deg": 90.0},
                adaptive_brief=brief,
            )
            # Wide 12m villa must automatically get multi-bay X grid (>= 3 axes)!
            self.assertGreaterEqual(len(spec["grids"]["x_axes"]), 3)
            self.assertEqual(spec["typology_id"], "villa")
            self.assertIn("lightning_earthing", subsystems.enabled_subsystem_ids(spec))

    def test_kindergarten_child_safe_electrical_and_subsystem_patch_roundtrip(self):
        brief = adaptive_advisor.run_pre_design_research("Trường mầm non 2 tầng 10x18m")
        self.assertEqual(brief["typology_id"], "kindergarten")
        spec = nl_planner.compile_building_program_to_spec(
            {"name": "Trường Mầm Non Ánh Dương", "building_type": "kindergarten", "width_mm": 10000, "depth_mm": 18000, "floors": 2},
            adaptive_brief=brief,
        )
        spec = arch_engine.ensure_structural_framing(spec)
        spec = arch_engine.route_building_mep(spec)
        spec = arch_engine.route_building_electrical(spec)
        spec = subsystems.synthesize_all_subsystems(spec)

        outlets = [d for d in spec["elec_devices"] if d["kind"] == "OUTLET_16A"]
        self.assertTrue(outlets)
        # Child-safe socket height >= 1500mm above floor elevation
        st_elev = {s["id"]: s["elevation_mm"] for s in spec["storeys"]}
        for o in outlets:
            self.assertGreaterEqual(o["pos_mm"][2] - st_elev[o["storey_id"]], 1490.0)

        # Toggle subsystem via SpecPatch (`enable_subsystem` & `disable_subsystem`)
        p1 = spec_schema.apply_spec_patch(spec, {"operations": [{"op": "enable_subsystem", "subsystem_id": "lightning_earthing"}]})
        self.assertIn("lightning_earthing", subsystems.enabled_subsystem_ids(p1))
        p2 = spec_schema.apply_spec_patch(p1, {"operations": [{"op": "disable_subsystem", "subsystem_id": "lightning_earthing"}]})
        self.assertNotIn("lightning_earthing", subsystems.enabled_subsystem_ids(p2))

    def test_phase45_gap_scanner_and_dynamic_choices_on_fnb_shophouse(self):
        # Legacy F&B spec without modular subsystems enabled yet
        spec = nl_planner.compile_building_program_to_spec(
            {"name": "Nhà hàng Bánh Cuốn 4 tầng", "building_type": "restaurant", "width_mm": 5000, "depth_mm": 18000, "floors": 4},
        )
        spec = arch_engine.ensure_structural_framing(spec)
        spec = arch_engine.route_building_mep(spec)
        spec = arch_engine.route_building_electrical(spec)
        spec = subsystems.synthesize_all_subsystems(spec)

        mock_checks = {"passed": 6, "total": 6, "all_ok": True, "results": []}
        mock_est = {"mode_2_known_subtotal_vnd": 2_450_000_000, "missing_gates_count": 2}
        review = adaptive_advisor.run_post_build_evaluation(spec, mock_checks, mock_est)

        gap_ids = [g["subsystem_id"] for g in review["subsystem_gaps"]]
        self.assertIn("fire_alarm_exit", gap_ids)
        self.assertIn("hvac_exhaust", gap_ids)
        self.assertIn("grease_trap_booster", gap_ids)
        for g in review["subsystem_gaps"]:
            self.assertGreater(g["est_delta_vnd"], 0)

        # Dynamic interactive choice cards must include multi-select subsystem group + 1-click mandatory bundle
        ch = choices_mod.build_arch_post_build_choices("rev2", mock_est, spec=spec, has_renders=True, adaptation_review=review)
        self.assertIsNotNone(ch)
        q_ids = [q["id"] for q in ch["questions"]]
        self.assertIn("arch_subsystems", q_ids)
        sub_q = next(q for q in ch["questions"] if q["id"] == "arch_subsystems")
        self.assertTrue(sub_q["multi"])
        self.assertTrue(any(o["id"] == "sub_all_mandatory" for o in sub_q["options"]))

    def test_full_sandbox_bim_build_with_modular_subsystems_and_domain_gates(self):
        # Verify full IFC4 + BOQ + Core Gates A1..A6 + Domain Gates D1..D4 + Null != 0 in arch sandbox
        with tempfile.TemporaryDirectory() as tmp:
            brief = adaptive_advisor.run_pre_design_research("Nhà hàng ẩm thực 4 tầng 5x18m", save_dir=os.path.join(tmp, "revisions", "rev1"))
            spec = nl_planner.compile_building_program_to_spec(
                {"name": "Nhà hàng Ẩm thực Thích Nghi", "building_type": "restaurant", "width_mm": 5000, "depth_mm": 18000, "floors": 4},
                adaptive_brief=brief,
            )
            # Also enable lightning & ELV so all 4 domain gates D1..D4 run and pass!
            spec = spec_schema.apply_spec_patch(spec, {"operations": [
                {"op": "enable_subsystem", "subsystem_id": "lightning_earthing"},
                {"op": "enable_subsystem", "subsystem_id": "elv_network_cctv"},
                {"op": "enable_subsystem", "subsystem_id": "backup_ats_ups"},
            ]})
            r1 = os.path.join(tmp, "revisions", "rev1")
            os.makedirs(r1, exist_ok=True)
            with open(os.path.join(r1, "design_spec.json"), "w", encoding="utf-8") as f:
                json.dump(spec, f, ensure_ascii=False, indent=2)

            built = arch_engine.build_full_bim_package(tmp, rev="rev1")
            chk = built["checks"]
            self.assertTrue(chk["all_ok"], msg=f"Gate failures: {[g for g in chk['results'] if not g['ok']]}")
            gate_ids = {g["gate"] for g in chk["results"]}
            for req_g in ("A1_topology_and_circulation", "A6_ifc_ids_and_mep_ports", "D1_fire_safety_egress", "D2_lightning_and_earthing", "D3_hvac_ventilation", "D4_plumbing_grease_pressure"):
                self.assertIn(req_g, gate_ids)
            self.assertGreater(built["ifc"]["counts"]["subsystem_devices"], 15)
            self.assertGreater(built["ifc"]["counts"]["subsystem_runs"], 10)
            self.assertEqual(built["estimate_summary"]["missing_gates_count"], 2)  # Null != 0 strictly preserved!


if __name__ == "__main__":
    unittest.main()
