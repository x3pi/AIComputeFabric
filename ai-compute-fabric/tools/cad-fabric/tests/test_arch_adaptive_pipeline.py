"""Tests for Multi-Typology Adaptive OpenBIM Pipeline, Modular Subsystems & Agent Research/Critique Loops."""
import argparse
import json
import os
import tempfile
import unittest
from unittest import mock

from cadfabric import advisors as advisors_mod, choices as choices_mod
from cadfabric.arch import adaptive_advisor, cli as arch_cli, engine as arch_engine, nl_planner, spec_schema, subsystems, typology_registry
from cadfabric.style import cli as style_cli



def _missing_codes(project_dir):
    """Work codes left Null (never 0) in the BOQ: the 2 legacy gates + MEP codes still awaiting a company price."""
    import glob as _g
    for f in _g.glob(os.path.join(project_dir, "**", "estimate.json"), recursive=True):
        with open(f, encoding="utf-8") as fh:
            d = json.load(fh)
        return {it.get("work_code") for it in d["mode_2_detailed_boq_summary"]["missing_or_unapproved_items"]}
    return set()


UNPRICED_MEP_CODES = {"ELEC_LED_PANEL_600_PC", "HVAC_AC_CASSETTE_24K_SET", "HVAC_AC_CASSETTE_36K_SET", "HVAC_AC_CASSETTE_48K_SET",
                      "HVAC_AC_WALL_9K_SET", "HVAC_AC_WALL_12K_SET", "HVAC_WC_EXHAUST_FAN_PC"}
LEGACY_NULL_CODES = {"STRUCTURAL_REBAR_UNSPECIFIED", "FOUNDATION_PILING_UNSPECIFIED"}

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
        # Legacy F&B spec without modular subsystems enabled yet (v0.27 auto-enables mandatory ones,
        # so the legacy case is now declared explicitly with an empty subsystem list)
        spec = nl_planner.compile_building_program_to_spec(
            {"name": "Nhà hàng Bánh Cuốn 4 tầng", "building_type": "restaurant", "width_mm": 5000, "depth_mm": 18000, "floors": 4, "subsystems": []},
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
            miss = _missing_codes(tmp)  # Null != 0 strictly preserved!
            self.assertTrue(LEGACY_NULL_CODES <= miss, miss)
            self.assertTrue(miss <= LEGACY_NULL_CODES | UNPRICED_MEP_CODES, miss)
            self.assertGreaterEqual(built["estimate_summary"]["missing_gates_count"], len(miss))

    def test_external_reviewer_resolution_and_multimodal_auto_fix_review(self):
        cfg_blocked = {
            "planner": "claude",
            "planner_model": "sonnet",
            "planner_effort": "high",
            "ask_external": True,
            "advisors": [{"id": "claude", "label": "Claude", "type": "cli", "preset": "claude", "external": True}],
        }
        with mock.patch.object(advisors_mod, "availability", return_value={"claude": {"ok": True}}):
            # When current_planner is local Qwen ("nothink") and ask_external=True without confirm, must NOT auto-elevate
            rid, rm, reff, rvis, rlbl = advisors_mod.resolve_external_reviewer(cfg_blocked, current_planner="nothink", confirm_external=False)
            self.assertEqual(rid, "")
            self.assertFalse(rvis)

            # With confirm_external=True (or ask_external=False), resolves independent external advisor with vision
            rid2, rm2, reff2, rvis2, rlbl2 = advisors_mod.resolve_external_reviewer(cfg_blocked, current_planner="nothink", confirm_external=True)
            self.assertEqual(rid2, "claude")
            self.assertEqual(rm2, "sonnet")
            self.assertEqual(reff2, "high")
            self.assertTrue(rvis2)
            self.assertIn("Claude", rlbl2)

            cfg_auto = dict(cfg_blocked, ask_external=False)
            rid3, _, _, rvis3, _ = advisors_mod.resolve_external_reviewer(cfg_auto, current_planner="nothink", confirm_external=False)
            self.assertEqual(rid3, "claude")
            self.assertTrue(rvis3)

        spec = nl_planner.compile_building_program_to_spec(
            {"name": "Nhà hàng Bánh Cuốn Hiện Đại", "building_type": "restaurant", "width_mm": 5000, "depth_mm": 18000, "floors": 4},
        )
        spec = arch_engine.ensure_structural_framing(spec)
        spec = arch_engine.route_building_mep(spec)
        spec = arch_engine.route_building_electrical(spec)
        spec = subsystems.synthesize_all_subsystems(spec)

        captured_calls = []

        def fake_ext_ask(system_prompt, user_prompt, images=None):
            captured_calls.append({"system": system_prompt, "prompt": user_prompt, "images": images})
            payload = {
                "verdict": "AUTO_FIX",
                "score_100": 89,
                "case_summary_vi": "Mặt tiền hiện đại hài hòa, cần bật ngay hệ báo cháy PCCC tự động cho nhà hàng 4 tầng.",
                "visual_findings": [
                    "Phối cảnh mặt tiền kính và lam gỗ truyền thống cân đối với tỷ lệ 5x18m.",
                    "Không gian phòng ăn tầng 1-3 bố trí đúng bàn ăn thương mại, không lẫn nội thất nhà ở.",
                ],
                "auto_fix_patch": {
                    "operations": [{"op": "enable_subsystem", "subsystem_id": "fire_alarm_exit"}],
                },
                "strengths": ["Hệ M&E 3D và OpenBIM IFC4 đồng bộ 1:1."],
            }
            return json.dumps(payload, ensure_ascii=False), {"input": 120, "output": 80}

        dummy_imgs = [{"name": "01_facade_shift_lens.png", "mime": "image/png", "data": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="}]
        mock_checks = {"passed": 6, "total": 6, "all_ok": True, "results": []}
        mock_est = {"mode_2_known_subtotal_vnd": 2_600_000_000, "missing_gates_count": 2}
        rev = adaptive_advisor.run_post_build_evaluation(
            spec,
            mock_checks,
            mock_est,
            ask_fn=fake_ext_ask,
            render_images=dummy_imgs,
            reviewer_label="Claude (sonnet · high)",
            user_request="Thiết kế nhà hàng truyền thống không gian hiện đại 4 tầng",
        )
        self.assertEqual(len(captured_calls), 1)
        self.assertEqual(len(captured_calls[0]["images"]), 1)
        self.assertEqual(rev["review_source"], "external_advisor_multimodal_critique")
        self.assertEqual(rev["reviewer_model"], "Claude (sonnet · high)")
        self.assertEqual(rev["inspected_images_count"], 1)
        self.assertEqual(rev["verdict"], "AUTO_FIX")
        self.assertEqual(rev["score_100"], 89)
        self.assertEqual(rev["auto_fix_patch"]["operations"][0]["subsystem_id"], "fire_alarm_exit")

        md = adaptive_advisor.format_adaptation_review_markdown(rev)
        self.assertIn("Thẩm định Độc lập bởi Model Ngoài (`Claude (sonnet · high)`)", md)
        self.assertIn("89/100", md)
        self.assertIn("ĐÃ TỰ ĐỘNG HIỆU CHỈNH", md)

    def test_arch_and_style_cli_review_subparsers(self):
        with mock.patch.object(arch_cli, "cmd_review", return_value=0) as m_arch:
            rc_a = arch_cli.main(["review", "--project", "/tmp/demo", "--rev", "rev2", "--auto-fix"])
            self.assertEqual(rc_a, 0)
            m_arch.assert_called_once()
            ns_arch = m_arch.call_args[0][0]
            self.assertEqual(ns_arch.rev, "rev2")
            self.assertTrue(ns_arch.auto_fix)

        with mock.patch.object(style_cli, "cmd_review", return_value=0) as m_rev:
            rc = style_cli.main(["review", "--project", "/tmp/style_demo", "--advisor", "claude"])
            self.assertEqual(rc, 0)
            m_rev.assert_called_once()

    def test_2000m2_polygonal_elderly_resort_villa_masterplan_and_d5_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            brief = adaptive_advisor.run_pre_design_research(
                "Tôi có mảnh đất khoanh đỏ rộng 2000 mét vuông ở quê thiết kế biệt thự nghỉ dưỡng phù hợp người già hiện đại có sân vườn đẹp",
                save_dir=os.path.join(tmp, "revisions", "rev1"),
            )
            self.assertEqual(brief["typology_id"], "villa")
            self.assertAlmostEqual(brief["lot_area_m2"], 2000.0)
            self.assertTrue(brief["elderly_friendly"])
            self.assertIn("universal_elderly_access", brief["mandatory_subsystems"])

            spec = nl_planner.compile_building_program_to_spec(
                {
                    "name": "Biệt Thự Nghỉ Dưỡng An Viên 2000m2",
                    "building_type": "villa",
                    "width_mm": 15600,
                    "depth_mm": 17000,
                    "floors": 2,
                    "lot_area_m2": 2000.0,
                    "estate_aspect_wh": 0.92,
                    "estate_polygon_norm": [[0.14, 0.36], [0.50, 0.16], [0.79, 0.11], [0.86, 0.82], [0.39, 0.98]],
                    "elderly_friendly": True,
                },
                adaptive_brief=brief,
            )
            self.assertIsNotNone(spec.get("estate_site"))
            self.assertAlmostEqual(spec["estate_site"]["lot_area_m2"], 2000.0, places=0)
            self.assertLess(spec["estate_site"]["building_coverage_pct"], 20.0)
            self.assertGreater(spec["estate_site"]["green_ratio_pct"], 70.0)
            self.assertGreaterEqual(len(spec["landscape_elements"]), 8)
            self.assertTrue(any(sp["storey_id"] == "F1" and sp["kind"] == "bedroom" for sp in spec["spaces"]))

            r1 = os.path.join(tmp, "revisions", "rev1")
            os.makedirs(r1, exist_ok=True)
            with open(os.path.join(r1, "design_spec.json"), "w", encoding="utf-8") as f:
                json.dump(spec, f, ensure_ascii=False, indent=2)

            built = arch_engine.build_full_bim_package(tmp, rev="rev1")
            chk = built["checks"]
            self.assertTrue(chk["all_ok"], msg=f"Gate failures: {[g for g in chk['results'] if not g['ok']]}")
            gate_ids = {g["gate"] for g in chk["results"]}
            self.assertIn("D5_elderly_accessibility", gate_ids)
            miss = _missing_codes(tmp)  # Null != 0 strictly preserved!
            self.assertTrue(LEGACY_NULL_CODES <= miss, miss)
            self.assertTrue(miss <= LEGACY_NULL_CODES | UNPRICED_MEP_CODES, miss)
            self.assertGreaterEqual(built["estimate_summary"]["missing_gates_count"], len(miss))

    def test_bespoke_interior_studio_5layer_engine_and_a7_gate(self):
        from cadfabric.arch import interior_studio
        styles = interior_studio.load_all_interior_styles()
        self.assertTrue({"japandi_zen_resort", "indochine_contemporary", "modern_luxury", "tropical_heritage_fnb"}.issubset(set(styles.keys())))

        with tempfile.TemporaryDirectory() as tmp:
            spec = nl_planner.compile_building_program_to_spec({
                "name": "Biệt Thự Nghỉ Dưỡng Ông Bà 2000m2",
                "building_type": "villa",
                "width_mm": 15600,
                "depth_mm": 17000,
                "floors": 2,
                "lot_area_m2": 2000.0,
                "elderly_friendly": True,
                "storey_plans": [
                    {
                        "name": "Tầng 1 - Phòng khách, Bếp & Suite Ông Bà",
                        "height_mm": 3900,
                        "facade_zone": "recessed_loggia",
                        "front_room_name": "Phòng khách ngắm Hồ Koi",
                        "front_room_kind": "living",
                        "rear_room_name": "Bếp đảo & Phòng ăn gia đình",
                        "rear_room_kind": "kitchen_dining",
                        "wc_count": 2,
                    },
                    {
                        "name": "Tầng 2 - Phòng Thờ Thiền Trà & Suite Con Cháu",
                        "height_mm": 3600,
                        "facade_zone": "split_terrace_room",
                        "front_room_name": "Phòng thờ Gia tiên & Thiền trà",
                        "front_room_kind": "living",
                        "rear_room_name": "Phòng ngủ Con Cháu",
                        "rear_room_kind": "bedroom",
                        "wc_count": 2,
                    },
                ],
            })
            # Activate Interior Studio via SpecPatch
            spec = spec_schema.apply_spec_patch(spec, {"operations": [{"op": "enable_interior_studio", "style_id": "japandi_zen_resort"}]})
            self.assertTrue(spec["interior_studio"]["enabled"])
            self.assertEqual(spec["interior_studio"]["style_id"], "japandi_zen_resort")
            self.assertGreaterEqual(len(spec["interior_elements"]), 10)
            self.assertGreaterEqual(len(spec["interior_cameras"]), 3)
            skus = {fx["sku"] for fx in spec["fixtures"]}
            self.assertIn("FURN-TV-WALL-CONSOLE-2800", skus)
            self.assertIn("FURN-WARDROBE-GLASS-2400", skus)
            self.assertIn("KIT-ISLAND-WATERFALL-2200", skus)
            self.assertIn("FURN-ALTAR-HERITAGE-1750", skus)

            r1 = os.path.join(tmp, "revisions", "rev1")
            os.makedirs(r1, exist_ok=True)
            with open(os.path.join(r1, "design_spec.json"), "w", encoding="utf-8") as f:
                json.dump(spec, f, ensure_ascii=False, indent=2)

            built = arch_engine.build_full_bim_package(tmp, rev="rev1")
            chk = built["checks"]
            self.assertTrue(chk["all_ok"], msg=f"Gate failures: {[g for g in chk['results'] if not g['ok']]}")
            gate_ids = {g["gate"] for g in chk["results"]}
            self.assertIn("A7_interior_ergonomics", gate_ids)

            # Interactive choices must NOT repeat the already-active `japandi_zen_resort` option!
            ch = choices_mod.build_arch_post_build_choices("rev1", built["estimate_summary"], spec=spec, has_renders=True)
            ist_q = next(q for q in ch["questions"] if q["id"] == "arch_interior_studio")
            opt_ids = {o["id"] for o in ist_q["options"]}
            self.assertNotIn("ist_japandi_zen_resort", opt_ids)
            self.assertIn("ist_indochine_contemporary", opt_ids)


if __name__ == "__main__":
    unittest.main()
