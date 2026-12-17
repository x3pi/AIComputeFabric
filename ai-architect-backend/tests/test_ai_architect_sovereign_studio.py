import json
import os
import sys
import tempfile
import unittest

_SRC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from unittest import mock

from ai_architect_backend import mcp_tools, model_registry  # noqa: E402
from ai_architect_backend.arch import aa_house_types, sovereign_agent_studio  # noqa: E402


class TestSovereignAgentStudio(unittest.TestCase):
    def test_mcp_tool_registered_and_workspace_clean_slate_render(self):
        names = {t["name"] for t in mcp_tools.list_tools()}
        self.assertGreaterEqual(len(names), 59)
        self.assertIn("bim_run_sovereign_agent_studio", names)
        self.assertIn("bim_inspect_interior_collisions_3d", names)
        self.assertIn("bim_verify_camera_sightlines", names)
        self.assertIn("bim_audit_scene_materials_pbr", names)
        self.assertIn("bim_check_2d_ergonomic_clearances", names)
        self.assertIn("bim_export_showcase_video", names)
        self.assertIn("bim_apply_project_pricebook", names)

        with tempfile.TemporaryDirectory(prefix="aa_sovereign_") as tmp:
            created = aa_house_types.upsert_ui_design_project(
                tmp,
                {
                    "projectCode": "SOV-TEST-01",
                    "houseTypeId": "nha-pho",
                    "specs": {
                        "houseTypeId": "nha-pho",
                        "landWidth": 5.0,
                        "landLength": 16.0,
                        "floors": 3,
                        "bedrooms": 3,
                        "style": "Hiện đại",
                    },
                },
                build_3d=True,
            )
            pdir = created["projectDir"]
            ws = sovereign_agent_studio.prepare_sovereign_workspace(pdir, "rev1", overwrite_scaffolds=True, download_assets=False)
            self.assertTrue(ws["ok"])
            sdir = ws["sovereign_dir"]
            for fn in (
                "brief.json",
                "resources_manifest.json",
                "scene_core.py",
                "mod_01_structure_envelope.py",
                "mod_02_facade_joinery.py",
                "mod_03_materials_lighting.py",
                "mod_04a_interior.py",
                "mod_04b_landscape.py",
                "render_scene.py",
            ):
                self.assertTrue(os.path.isfile(os.path.join(sdir, fn)), f"Missing {fn}")

            with open(os.path.join(sdir, "brief.json"), "r", encoding="utf-8") as bf:
                brief = json.load(bf)
            self.assertEqual(brief["floors"], 3)
            self.assertAlmostEqual(brief["site_width_m"], 5.0, places=2)
            bim_core = brief.get("bim_core") or {}
            for req_key in ("columns", "beams", "interior_walls", "stairs", "fixtures", "mep_runs", "mep_equipment"):
                self.assertGreater(len(bim_core.get(req_key) or []), 0, f"Missing bim_core.{req_key}")

            rend = sovereign_agent_studio.render_sovereign_scene(
                sdir,
                cams="front,section_aa",
                samples=8,
                light="blue_hour",
                res_scale=0.5,
                save_blend="scene.blend",
                export_glb="sovereign_scene.glb",
            )
            self.assertTrue(rend["ok"])
            self.assertIn(rend["cycles_backend"], ("OPTIX", "CUDA", "CPU"))
            self.assertEqual(rend["mesh_qa"]["errors"], 0)
            self.assertGreater(rend["uv_metric_1m_count"], 10)
            mod_map = {m.get("module"): m for m in (rend.get("modules") or []) if isinstance(m, dict)}
            self.assertIn("mod_04a_interior", mod_map)
            self.assertIn("mod_04b_landscape", mod_map)
            self.assertIn("bim_openbim_core", mod_map)
            self.assertGreater(int(mod_map["bim_openbim_core"].get("added") or 0), 20)
            self.assertIn("self_inspection", rend)
            self.assertTrue(rend["glb_export"]["building_parity_ok"])

            from ai_architect_backend.arch import sovereign_3d_inspector
            insp = sovereign_3d_inspector.inspect_sovereign_blend(pdir, "rev1")
            self.assertIn("collisions", insp)
            self.assertIn("sightlines", insp)
            self.assertIn("materials", insp)
            glb_path = os.path.join(sdir, "sovereign_scene.glb")
            self.assertTrue(os.path.isfile(glb_path))
            self.assertGreater(os.path.getsize(glb_path), 10000)
            self.assertTrue(os.path.isfile(os.path.join(sdir, "scene.blend")))
            self.assertTrue(os.path.isfile(os.path.join(sdir, "renders", "01_hero_front.png")))
            self.assertTrue(os.path.isfile(os.path.join(sdir, "renders", "06_section_AA_cutaway.png")))

    def test_model_agnostic_sovereign_resolution(self):
        self.assertEqual(model_registry.resolve_sovereign_model("gemini-4-neon-high"), ("agy", "gemini-4-neon-high"))
        self.assertEqual(model_registry.resolve_sovereign_model("gemini-4-carbon-high"), ("agy", "gemini-4-carbon-high"))
        self.assertEqual(model_registry.resolve_sovereign_model("claude:opus"), ("claude", "opus"))
        self.assertEqual(model_registry.resolve_sovereign_model("codex:gpt-5"), ("codex", "gpt-5"))

        with (
            mock.patch.object(
                model_registry,
                "get_sovereign_models",
                return_value={"sovereignModel": "auto", "sovereignCriticModel": "auto"},
            ),
            mock.patch.object(
                model_registry,
                "_discover_agy_models",
                return_value=["gemini-4-neon-high", "gemini-4-carbon-high", "gemini-4-hydrogen-high"],
            ),
        ):
            self.assertEqual(
                model_registry.resolve_sovereign_model("auto", role="orchestrator"),
                ("agy", "gemini-4-neon-high"),
            )
            self.assertEqual(
                model_registry.resolve_sovereign_model("auto", role="critic"),
                ("agy", "gemini-4-hydrogen-high"),
            )

        with (
            mock.patch.object(
                model_registry,
                "get_sovereign_models",
                return_value={"sovereignModel": "auto", "sovereignCriticModel": "auto"},
            ),
            mock.patch.object(
                model_registry,
                "_discover_agy_models",
                return_value=[
                    "gemini-4-neon-high",
                    "gemini-4-hydrogen-high",
                    "gemini-4-hydrogen-medium",
                    "gemini-4-neon-medium",
                ],
            ),
        ):
            self.assertEqual(
                model_registry.resolve_sovereign_model("auto", role="orchestrator"),
                ("agy", "gemini-4-neon-high"),
            )
            self.assertEqual(
                model_registry.resolve_sovereign_model("auto", role="zone_fast"),
                ("agy", "gemini-4-hydrogen-medium"),
            )
            self.assertEqual(
                model_registry.resolve_sovereign_model("auto", role="critic"),
                ("agy", "gemini-4-hydrogen-medium"),
            )

        with (
            mock.patch.object(
                model_registry,
                "get_sovereign_models",
                return_value={"sovereignModel": "gemini-4-carbon-high", "sovereignCriticModel": "claude:sonnet"},
            ),
        ):
            self.assertEqual(
                model_registry.resolve_sovereign_model("auto", role="orchestrator"),
                ("agy", "gemini-4-carbon-high"),
            )
            self.assertEqual(
                model_registry.resolve_sovereign_model("auto", role="critic"),
                ("claude", "sonnet"),
            )

    def test_detect_lighting_and_1story_bungalow_scaffold(self):
        from PIL import Image
        from ai_architect_backend.arch import gauntlet_visual_pilot

        with tempfile.TemporaryDirectory(prefix="aa_sov_1story_") as tmp:
            day_img = os.path.join(tmp, "day.png")
            night_img = os.path.join(tmp, "night.png")
            Image.new("RGB", (64, 64), (210, 220, 228)).save(day_img)
            Image.new("RGB", (64, 64), (20, 28, 52)).save(night_img)

            self.assertEqual(sovereign_agent_studio._detect_reference_lighting_mode(day_img, {}), "daylight")
            self.assertEqual(sovereign_agent_studio._detect_reference_lighting_mode(night_img, {}), "blue_hour")
            self.assertEqual(
                sovereign_agent_studio._detect_reference_lighting_mode(day_img, {"lighting_and_atmosphere": {"sky_mood": "blue_hour"}}),
                "blue_hour",
            )

            created = aa_house_types.upsert_ui_design_project(
                tmp,
                {
                    "projectCode": "SOV-1F-8X8",
                    "houseTypeId": "nha-cap-4",
                    "specs": {
                        "houseTypeId": "nha-cap-4",
                        "landWidth": 8.0,
                        "landLength": 8.0,
                        "floors": 1,
                        "bedrooms": 2,
                        "style": "Hiện đại",
                    },
                },
                build_3d=True,
            )
            pdir = created["projectDir"]
            ws = sovereign_agent_studio.prepare_sovereign_workspace(pdir, "rev1", overwrite_scaffolds=True, download_assets=False)
            self.assertEqual(ws["brief"]["floors"], 1)
            self.assertAlmostEqual(ws["brief"]["site_width_m"], 8.0, places=2)
            self.assertAlmostEqual(ws["brief"]["site_depth_m"], 8.0, places=2)

            rend = sovereign_agent_studio.render_sovereign_scene(
                ws["sovereign_dir"],
                cams="front",
                samples=8,
                light="daylight",
                res_scale=0.5,
                save_blend="scene.blend",
                export_glb="sovereign_scene.glb",
            )
            self.assertTrue(rend["ok"])
            self.assertEqual(rend["mesh_qa"]["errors"], 0)
            glb_1f = os.path.join(ws["sovereign_dir"], "sovereign_scene.glb")
            self.assertTrue(os.path.isfile(glb_1f))

            # Verify procedural shaders were baked into non-white glTF baseColorTexture/baseColorFactor
            import struct
            with open(glb_1f, "rb") as gf:
                gf.read(12)
                clen, _ = struct.unpack("<I4s", gf.read(8))
                gltf_doc = json.loads(gf.read(clen))
            mats = gltf_doc.get("materials") or []
            self.assertGreater(len(mats), 5)
            uncolored = [
                m.get("name")
                for m in mats
                if not (m.get("pbrMetallicRoughness") or {}).get("baseColorTexture")
                and not (m.get("pbrMetallicRoughness") or {}).get("baseColorFactor")
            ]
            self.assertEqual(uncolored, [], f"Uncolored pure-white materials in GLB: {uncolored}")

            # Verify handover entry collector bundles Sovereign renders, blend, GLB, scripts, ortho/suggested images & inputs
            from ai_architect_backend.arch import engine as E, multimodal_bim_pipeline as mbp
            with open(os.path.join(pdir, "inputs", "ref_test.jpg"), "wb") as rf:
                rf.write(b"JFIF_TEST")
            with open(os.path.join(ws["sovereign_dir"], "renders", "09_plan_ortho_topdown.png"), "wb") as of:
                of.write(b"PNG_ORTHO")
            with open(os.path.join(ws["sovereign_dir"], "renders", "suggested_harmonized_alternative.png"), "wb") as sf:
                sf.write(b"PNG_SUGG")
            hov_entries = E.collect_sovereign_handover_entries(pdir, "rev1")
            arcs = {arc for _, arc in hov_entries}
            self.assertIn("05_Anh_Phoi_Canh_Render/01_hero_front.png", arcs)
            self.assertIn("05_Anh_Phoi_Canh_Render/09_plan_ortho_topdown.png", arcs)
            self.assertIn("07_Anh_Tham_Chieu_Chu_Dau_Tu/ref_test.jpg", arcs)
            self.assertFalse(any(a.endswith((".py", ".json")) for a in arcs))
            self.assertNotIn("05_Anh_Phoi_Canh_Render/suggested_harmonized_alternative.png", arcs)
            self.assertTrue(callable(sovereign_agent_studio.run_sovereign_interior_audit_loop))
            self.assertTrue(callable(gauntlet_visual_pilot.vlm_interior_cutaway_audit))
            self.assertTrue(callable(mbp.audit_reference_feasibility_and_contradictions))

            with mock.patch.object(
                gauntlet_visual_pilot,
                "_run_vlm_cli",
                return_value=(True, '{"visual_score_100": 82, "priority_zone": "zone_02", "summary": "ok", "critical_defects": [], "major_defects": [], "minor_defects": []}', 0.5),
            ) as mocked_vlm:
                res = gauntlet_visual_pilot.vlm_multi_angle_critique(
                    os.path.join(ws["sovereign_dir"], "renders", "01_hero_front.png"),
                    os.path.join(ws["sovereign_dir"], "renders", "01_hero_front.png"),
                    day_img,
                    night_img,
                    1,
                    provider="claude",
                    model="sonnet",
                    extra_refs=[{"role": "interior", "path": day_img}],
                )
                self.assertTrue(res["ok"])
                self.assertEqual(res["visual_score_100"], 82)
                self.assertEqual(mocked_vlm.call_args.kwargs.get("provider"), "claude")
                self.assertEqual(mocked_vlm.call_args.kwargs.get("model"), "sonnet")

    def test_spatial_circulation_graph_validator(self):
        from ai_architect_backend.arch import multimodal_bim_pipeline as mbp

        bad_contract = {
            "rooms": [
                {"id": "SP-F1-LK", "name": "Living Kitchen", "kind": "living_kitchen", "x_norm": 0.03, "y_norm": 0.03, "w_norm": 0.54, "h_norm": 0.75},
                {"id": "SP-F1-BED", "name": "Master Bedroom", "kind": "bedroom", "x_norm": 0.57, "y_norm": 0.44, "w_norm": 0.40, "h_norm": 0.52},
                {"id": "SP-F1-WC", "name": "Bathroom", "kind": "bathroom", "x_norm": 0.57, "y_norm": 0.03, "w_norm": 0.40, "h_norm": 0.41},
                {"id": "SP-F1-SHAFT", "name": "Rear Shaft Box", "kind": "shaft", "x_norm": 0.10, "y_norm": 0.01, "w_norm": 0.30, "h_norm": 0.05},
                {"id": "SP-F1-STAIR", "name": "Staircase", "kind": "stair", "x_norm": 0.45, "y_norm": 0.05, "w_norm": 0.10, "h_norm": 0.25},
            ],
            "wall_openings": [
                {"wall": "front", "kind": "arch_door", "is_walkthrough_door": True, "sill_m": 0.0, "width_m": 1.44, "height_m": 2.55, "u0_norm": 0.60, "u1_norm": 0.78, "room": "SP-F1-BED"},
                {"wall": "right", "kind": "exterior_sliding_door", "is_walkthrough_door": True, "sill_m": 0.0, "width_m": 1.80, "height_m": 2.35, "u0_norm": 0.10, "u1_norm": 0.32, "room": "SP-F1-WC"},
            ],
            "interior_doors": [
                {"id": "D1", "from_room": "SP-F1-LK", "to_room": "SP-F1-WC", "width_m": 0.80, "kind": "hinged"},
                {"id": "D2", "from_room": "SP-F1-BED", "to_room": "SP-F1-WC", "width_m": 0.80, "kind": "hinged"},
            ],
        }
        res_bad = mbp.validate_spatial_circulation_graph(bad_contract, floors=1, site_width_m=8.0, site_length_m=8.0)
        self.assertFalse(res_bad["ok"])
        codes = {e["code"] for e in res_bad["errors"]}
        self.assertIn("dead_box_error", codes)
        self.assertIn("invalid_stairs_error", codes)
        self.assertIn("bathroom_access_error", codes)
        self.assertIn("bathroom_exterior_door_error", codes)

        good_contract = {
            "rooms": [
                {"id": "SP-F1-PORCH", "name": "Front Porch", "kind": "porch", "x_norm": 0.02, "y_norm": 0.78, "w_norm": 0.55, "h_norm": 0.20},
                {"id": "SP-F1-LK", "name": "Open Living Dining Kitchen", "kind": "living_kitchen", "x_norm": 0.03, "y_norm": 0.03, "w_norm": 0.54, "h_norm": 0.75},
                {"id": "SP-F1-BED", "name": "Master Bedroom", "kind": "bedroom", "x_norm": 0.57, "y_norm": 0.44, "w_norm": 0.40, "h_norm": 0.52},
                {"id": "SP-F1-WC", "name": "Bathroom", "kind": "bathroom", "x_norm": 0.57, "y_norm": 0.03, "w_norm": 0.40, "h_norm": 0.41},
            ],
            "wall_openings": [
                {"wall": "front", "kind": "arch_door", "is_walkthrough_door": True, "sill_m": 0.0, "width_m": 1.44, "height_m": 2.55, "u0_norm": 0.60, "u1_norm": 0.78, "room": "SP-F1-BED"},
                {"wall": "left", "kind": "exterior_french_door", "is_walkthrough_door": True, "sill_m": 0.0, "width_m": 1.60, "height_m": 2.35, "u0_norm": 0.14, "u1_norm": 0.34, "room": "SP-F1-LK"},
                {"wall": "rear", "kind": "window", "is_walkthrough_door": False, "sill_m": 1.75, "width_m": 1.10, "height_m": 0.45, "u0_norm": 0.70, "u1_norm": 0.85, "room": "SP-F1-WC"},
            ],
            "interior_doors": [
                {"id": "ID-BED", "from_room": "SP-F1-LK", "to_room": "SP-F1-BED", "width_m": 0.90, "kind": "archway"},
                {"id": "ID-WC", "from_room": "SP-F1-LK", "to_room": "SP-F1-WC", "width_m": 0.80, "kind": "hinged"},
            ],
        }
        res_good = mbp.validate_spatial_circulation_graph(good_contract, floors=1, site_width_m=8.0, site_length_m=8.0)
        self.assertTrue(res_good["ok"], f"Unexpected errors: {res_good['errors']}")

    def test_consultant_2d_agent_render_and_multi_turn(self):
        from ai_architect_backend.arch import consultant_2d_agent, gauntlet_visual_pilot

        sample_contract = {
            "rooms": [
                {"id": "SP-F1-PORCH", "name": "Hiên trước", "kind": "porch", "x_norm": 0.02, "y_norm": 0.78, "w_norm": 0.55, "h_norm": 0.20},
                {"id": "SP-F1-LK", "name": "Khách - Bếp - Ăn", "kind": "living_kitchen", "x_norm": 0.03, "y_norm": 0.03, "w_norm": 0.54, "h_norm": 0.75},
                {"id": "SP-F1-BED", "name": "Phòng ngủ Master", "kind": "bedroom", "x_norm": 0.57, "y_norm": 0.44, "w_norm": 0.40, "h_norm": 0.52},
                {"id": "SP-F1-WC", "name": "Phòng tắm / WC", "kind": "wc", "x_norm": 0.57, "y_norm": 0.03, "w_norm": 0.40, "h_norm": 0.41},
            ],
            "wall_openings": [
                {"wall": "front", "kind": "arch_door", "is_walkthrough_door": True, "sill_m": 0.0, "width_m": 1.44, "height_m": 2.55, "u0_norm": 0.60, "u1_norm": 0.78, "leaf_count": 2, "room": "SP-F1-BED"},
                {"wall": "left", "kind": "exterior_french_door", "is_walkthrough_door": True, "sill_m": 0.0, "width_m": 1.60, "height_m": 2.35, "u0_norm": 0.14, "u1_norm": 0.34, "leaf_count": 2, "room": "SP-F1-LK"},
                {"wall": "rear", "kind": "clerestory_window", "is_walkthrough_door": False, "sill_m": 1.75, "width_m": 1.10, "height_m": 0.45, "u0_norm": 0.70, "u1_norm": 0.85, "room": "SP-F1-WC"},
            ],
            "interior_doors": [
                {"id": "ID-BED", "from_room": "SP-F1-LK", "to_room": "SP-F1-BED", "width_m": 0.90, "kind": "archway"},
                {"id": "ID-WC", "from_room": "SP-F1-LK", "to_room": "SP-F1-WC", "width_m": 0.80, "kind": "hinged_door"},
            ],
            "room_fixtures": [
                {"room_id": "SP-F1-LK", "name": "Kitchen Island", "category": "kitchen", "x_norm": 0.36, "y_norm": 0.36, "w_norm": 0.24, "d_norm": 0.10},
                {"room_id": "SP-F1-WC", "name": "Toilet WC", "category": "sanitary", "x_norm": 0.65, "y_norm": 0.10, "w_norm": 0.06, "d_norm": 0.08},
            ],
        }
        with tempfile.TemporaryDirectory(prefix="aa_consult2d_") as tmp:
            png_p = os.path.join(tmp, "plan.png")
            out_p = consultant_2d_agent.render_2d_concept_plan_png(sample_contract, 8.0, 8.0, png_p)
            self.assertTrue(os.path.isfile(out_p))
            self.assertGreater(os.path.getsize(out_p), 10000)

            mock_resp = json.dumps({
                "reply_vi": "Đã kiểm tra mặt bằng 2D: bố trí 1 cửa WC từ phòng ăn và đưa phòng ngủ ra mặt tiền phải.",
                "suggested_quick_replies": ["Mở cửa WC từ phòng ngủ", "Tăng bề rộng đảo bếp"],
                "feasibility_report": {"has_conflicts": True, "user_intent_preserved_pct": 94, "contradictions": []},
                "spatial_contract": sample_contract,
            }, ensure_ascii=False)
            with mock.patch.object(gauntlet_visual_pilot, "_run_vlm_cli", return_value=(True, mock_resp, 0.4)):
                res = consultant_2d_agent.consult_2d_concept(
                    land_width_m=8.0,
                    land_length_m=8.0,
                    floors=1,
                    user_prompt="Nhà vườn 8x8m 1 tầng",
                    project_dir=tmp,
                    round_idx=1,
                )
            self.assertTrue(res["ok"])
            self.assertTrue(res["circulationValidation"]["ok"])
            self.assertTrue(res["plan2dDataUrl"].startswith("data:image/png;base64,"))
            self.assertEqual(len(res["suggestedQuickReplies"]), 2)

    def test_hvac_work_codes_priced_in_base_norms(self):
        from ai_architect_backend.arch import lib_store

        norms = lib_store.load_norms_and_prices()
        rates = norms.get("work_rates_vnd") or {}
        expected_codes = (
            "HVAC_AC_WALL_9K_SET",
            "HVAC_AC_WALL_12K_SET",
            "HVAC_AC_CASSETTE_24K_SET",
            "HVAC_AC_CASSETTE_36K_SET",
            "HVAC_AC_CASSETTE_48K_SET",
            "HVAC_WC_EXHAUST_FAN_PC",
        )
        for wc in expected_codes:
            self.assertIn(wc, rates, f"Missing HVAC rate {wc}")
            self.assertEqual(rates[wc]["unit"], "bộ")
            self.assertGreater(int(rates[wc]["price_vnd"]), 0)

    def test_sync_contract_to_openbim_spec_and_signoff_audit(self):
        from ai_architect_backend.arch import construction_signoff_auditor, engine as E, multimodal_bim_pipeline as mbp

        names = {t["name"] for t in mcp_tools.list_tools()}
        self.assertIn("bim_sync_contract_to_openbim", names)
        self.assertIn("bim_audit_construction_readiness", names)
        self.assertIn("bim_autofix_handover_blockers", names)

        contract = {
            "rooms": [
                {"id": "SP-F1-PORCH", "name": "Hiên trước", "kind": "porch", "x": 0.16, "y": 6.24, "w": 4.56, "h": 1.60},
                {"id": "SP-F1-LIVING-KITCHEN", "name": "Khách - Bếp - Ăn", "kind": "living_kitchen", "x": 0.24, "y": 0.24, "w": 4.48, "h": 6.00},
                {"id": "SP-F1-WC", "name": "Phòng tắm / WC", "kind": "wc", "x": 4.72, "y": 0.24, "w": 3.04, "h": 2.40},
                {"id": "SP-F1-BEDROOM", "name": "Phòng ngủ Master", "kind": "bedroom", "x": 4.72, "y": 2.64, "w": 3.04, "h": 5.12},
            ],
            "wall_openings": [
                {"wall": "front", "kind": "arch_door", "is_walkthrough_door": True, "sill_m": 0.0, "width_m": 1.20, "height_m": 2.45, "u0_norm": 0.36, "u1_norm": 0.51, "room": "SP-F1-LIVING-KITCHEN"},
                {"wall": "front", "kind": "arch_door", "is_walkthrough_door": True, "sill_m": 0.0, "width_m": 1.68, "height_m": 2.55, "u0_norm": 0.67, "u1_norm": 0.88, "room": "SP-F1-BEDROOM"},
                {"wall": "left", "kind": "exterior_french_door", "is_walkthrough_door": True, "sill_m": 0.0, "width_m": 1.60, "height_m": 2.35, "u0_norm": 0.14, "u1_norm": 0.34, "room": "SP-F1-LIVING-KITCHEN"},
                {"wall": "rear", "kind": "clerestory_window", "is_walkthrough_door": False, "sill_m": 1.75, "width_m": 1.12, "height_m": 0.45, "u0_norm": 0.68, "u1_norm": 0.82, "room": "SP-F1-WC"},
                {"wall": "right", "kind": "window", "is_walkthrough_door": False, "sill_m": 0.85, "width_m": 1.60, "height_m": 1.45, "u0_norm": 0.54, "u1_norm": 0.74, "room": "SP-F1-BEDROOM"},
            ],
            "interior_doors": [
                {"id": "ID-WC-01", "from_room": "SP-F1-LIVING-KITCHEN", "to_room": "SP-F1-WC", "width_m": 0.80, "kind": "hinged_door"},
                {"id": "ID-BED-01", "from_room": "SP-F1-LIVING-KITCHEN", "to_room": "SP-F1-BEDROOM", "width_m": 0.90, "kind": "arched_interior_door"},
            ],
        }
        with tempfile.TemporaryDirectory(prefix="aa_signoff_") as tmp:
            created = aa_house_types.upsert_ui_design_project(
                tmp,
                {
                    "projectCode": "SIGNOFF-01",
                    "houseTypeId": "biet-thu-vuon",
                    "specs": {"houseTypeId": "biet-thu-vuon", "landWidth": 8.0, "landLength": 8.0, "floors": 1, "bedrooms": 1},
                },
                build_3d=False,
            )
            pdir = created["projectDir"]
            in_dir = os.path.join(pdir, "inputs")
            os.makedirs(in_dir, exist_ok=True)
            with open(os.path.join(in_dir, "spatial_layout_contract.json"), "w", encoding="utf-8") as cf:
                json.dump(contract, cf, ensure_ascii=False, indent=2)

            sync_res = mbp.sync_contract_to_openbim_spec(pdir, "rev1", rebuild_bim=True)
            self.assertTrue(sync_res["ok"])
            self.assertTrue(sync_res["rebuilt_bim"])
            spec, _ = E.load_spec(pdir, "rev1")
            self.assertTrue(spec.get("spatial_layout_contract_synced"))
            f1_ids = {s["id"] for s in spec.get("spaces") or [] if s.get("storey_id") == "F1"}
            self.assertEqual(f1_ids, {"SP-F1-PORCH", "SP-F1-LIVING-KITCHEN", "SP-F1-WC", "SP-F1-BEDROOM"})

            f1_ext_map = {w["id"]: bool(w.get("is_exterior")) for w in spec.get("walls") or [] if w.get("storey_id") == "F1"}
            int_doors = [o for o in spec.get("openings") or [] if o.get("storey_id") == "F1" and o.get("kind") == "door" and not f1_ext_map.get(o.get("host_wall_id"), False)]
            self.assertEqual(len(int_doors), 2)

            audit = construction_signoff_auditor.run_construction_readiness_audit(pdir, "rev1", write_reports=True)
            self.assertTrue(audit["ok"])
            self.assertTrue(audit["parity"]["ok"], f"Parity mismatches: {audit['parity']['mismatches']}")
            self.assertEqual(audit["boq_audit"]["ai_fixable_count"], 0, f"AI blockers: {audit['boq_audit']['ai_fixable_blockers']}")
            self.assertTrue(audit["boq_audit"]["null_discipline_intact"])
            self.assertTrue(os.path.isfile(audit["report_md_path"]))
            self.assertTrue(os.path.isfile(audit["report_pdf_path"]))

    def test_package_handover_zip_deduplicates_binaries(self):
        import zipfile
        from ai_architect_backend.arch import engine as E

        with tempfile.TemporaryDirectory(prefix="aa_zip_dedup_") as tmp:
            created = aa_house_types.upsert_ui_design_project(
                tmp,
                {
                    "projectCode": "DEDUP-01",
                    "houseTypeId": "biet-thu-vuon",
                    "specs": {"houseTypeId": "biet-thu-vuon", "landWidth": 8.0, "landLength": 8.0, "floors": 1, "bedrooms": 1},
                },
                build_3d=False,
            )
            pdir = created["projectDir"]
            E.build_full_bim_package(pdir, rev="rev1")
            sdir = os.path.join(pdir, "revisions", "rev1", "sovereign_studio")
            rdir = os.path.join(sdir, "renders")
            os.makedirs(rdir, exist_ok=True)
            with open(os.path.join(sdir, "scene.blend"), "wb") as bf:
                bf.write(b"BLENDER_TEST_PAYLOAD" * 64)
            with open(os.path.join(sdir, "sovereign_scene.glb"), "wb") as gf:
                gf.write(b"GLB_TEST_PAYLOAD" * 64)
            with open(os.path.join(rdir, "01_hero_front.png"), "wb") as pf:
                pf.write(b"PNG_HERO")

            pkg = E.package_handover_zip(pdir, rev="rev1")
            self.assertTrue(os.path.isfile(pkg["zip_path"]))
            with zipfile.ZipFile(pkg["zip_path"], "r") as zf:
                names = zf.namelist()
            blend_entries = [n for n in names if os.path.basename(n) == "scene.blend"]
            glb_entries = [n for n in names if os.path.basename(n) == "sovereign_scene.glb"]
            self.assertEqual(len(blend_entries), 1, f"Duplicate scene.blend in ZIP: {blend_entries}")
            self.assertEqual(len(glb_entries), 1, f"Duplicate sovereign_scene.glb in ZIP: {glb_entries}")
            self.assertFalse(any(n.lower().endswith((".py", ".json", ".md", ".txt")) for n in names), f"Dev/internal files leaked into ZIP: {names}")

    def test_export_web_glb_preserves_building_wall_pier(self):
        self.assertNotIn('"wallr"', sovereign_agent_studio._SCENE_CORE_SRC.split("def export_web_glb")[1][:1200])
        self.assertNotIn('"walll"', sovereign_agent_studio._SCENE_CORE_SRC.split("def export_web_glb")[1][:1200])
        self.assertIn("missing_building_meshes", sovereign_agent_studio._SCENE_CORE_SRC)
        self.assertIn("building_parity_ok", sovereign_agent_studio._SCENE_CORE_SRC)

    def test_check_2d_ergonomic_clearances(self):
        from ai_architect_backend.arch import consultant_2d_agent

        clean_contract = {
            "rooms": [
                {"id": "SP-F1-LK", "name": "Khách - Bếp - Ăn", "kind": "living_kitchen", "x_norm": 0.03, "y_norm": 0.03, "w_norm": 0.54, "h_norm": 0.75},
                {"id": "SP-F1-WC", "name": "Phòng tắm / WC", "kind": "wc", "x_norm": 0.57, "y_norm": 0.03, "w_norm": 0.40, "h_norm": 0.41},
            ],
            "wall_openings": [
                {"wall": "left", "kind": "exterior_french_door", "is_walkthrough_door": True, "sill_m": 0.0, "width_m": 1.60, "height_m": 2.35, "u0_norm": 0.14, "u1_norm": 0.34, "leaf_count": 2, "room": "SP-F1-LK"},
            ],
            "interior_doors": [
                {"id": "ID-WC", "from_room": "SP-F1-LK", "to_room": "SP-F1-WC", "width_m": 0.80, "kind": "hinged_door"},
            ],
            "room_fixtures": [
                {"room_id": "SP-F1-LK", "name": "Kitchen Island", "category": "kitchen", "x_norm": 0.30, "y_norm": 0.36, "w_norm": 0.22, "d_norm": 0.10},
                {"room_id": "SP-F1-WC", "name": "Toilet WC", "category": "sanitary", "x_norm": 0.88, "y_norm": 0.32, "w_norm": 0.08, "d_norm": 0.10},
            ],
        }
        res_clean = consultant_2d_agent.check_2d_ergonomic_clearances(clean_contract, 8.0, 8.0)
        self.assertTrue(res_clean["ok"], f"Unexpected ergonomic issues: {res_clean['issues']}")

        bad_contract = {
            **clean_contract,
            "room_fixtures": [
                {"room_id": "SP-F1-LK", "name": "Kitchen Island", "category": "kitchen", "x_norm": 0.30, "y_norm": 0.36, "w_norm": 0.22, "d_norm": 0.10},
                # Right inside the WC inward hinged door swing zone at x_norm ~ 0.60, y_norm ~ 0.22
                {"room_id": "SP-F1-WC", "name": "Toilet WC Blocking Door", "category": "sanitary", "x_norm": 0.61, "y_norm": 0.22, "w_norm": 0.12, "d_norm": 0.12},
            ],
        }
        res_bad = consultant_2d_agent.check_2d_ergonomic_clearances(bad_contract, 8.0, 8.0)
        self.assertFalse(res_bad["ok"])
        self.assertTrue(any(it["code"] == "DOOR_SWING_COLLISION" for it in res_bad["issues"]))

    def test_video_showcase_and_pricebook_manager(self):
        from PIL import Image
        from ai_architect_backend.arch import pricebook_manager, video_showcase

        with tempfile.TemporaryDirectory(prefix="aa_goid_test_") as tmp:
            created = aa_house_types.upsert_ui_design_project(
                tmp,
                {
                    "projectCode": "GOID-01",
                    "houseTypeId": "biet-thu-vuon",
                    "specs": {"houseTypeId": "biet-thu-vuon", "landWidth": 8.0, "landLength": 8.0, "floors": 1, "bedrooms": 1},
                },
                build_3d=False,
            )
            pdir = created["projectDir"]
            sov_r = os.path.join(pdir, "revisions", "rev1", "sovereign_studio", "renders")
            os.makedirs(sov_r, exist_ok=True)
            Image.new("RGB", (640, 360), (235, 224, 204)).save(os.path.join(sov_r, "01_hero_front.png"))
            Image.new("RGB", (640, 360), (195, 208, 218)).save(os.path.join(sov_r, "02_angle_34_hero.png"))

            vid = video_showcase.export_architectural_showcase_video(pdir, "rev1", seconds_per_slide=2.0, width=640, height=360)
            self.assertTrue(vid["ok"])
            self.assertTrue(os.path.isfile(vid["video_path"]))
            self.assertGreater(vid["size_bytes"], 4096)

            base_est = pricebook_manager.apply_project_pricebook(pdir, "rev1", preset_id="vn_base_demo")
            base_sub = int(base_est["estimate"]["mode_2_detailed_boq_summary"]["known_combined_subtotal_vnd"])
            self.assertEqual(base_est["pricebook_status"], "DEMO")

            hcm_est = pricebook_manager.apply_project_pricebook(pdir, "rev1", preset_id="vn_hcm_2026")
            hcm_sub = int(hcm_est["estimate"]["mode_2_detailed_boq_summary"]["known_combined_subtotal_vnd"])
            self.assertEqual(hcm_est["pricebook_status"], "REGIONAL_ESTIMATE")
            self.assertGreater(hcm_sub, int(base_sub * 1.05))
            # Null != 0 stays strictly preserved on rebar & piling
            self.assertIsNone(hcm_est["estimate"]["mode_2_detailed_boq_summary"]["final_closed_total_vnd"])
            self.assertTrue(os.path.isfile(os.path.join(pdir, "pricebook.json")))

            reset_est = pricebook_manager.apply_project_pricebook(pdir, "rev1", preset_id="vn_base_demo")
            self.assertEqual(reset_est["pricebook_status"], "DEMO")
            self.assertFalse(os.path.isfile(os.path.join(pdir, "pricebook.json")))

    def test_3d_turntable_video_and_mcp_registry(self):
        from ai_architect_backend.arch import video_showcase

        tools = mcp_tools.list_tools()
        names = {t["name"] for t in tools}
        self.assertIn("bim_export_3d_turntable_video", names)
        self.assertGreaterEqual(len(tools), 60)

        pdir = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "..", "ai-architect", ".data", "projects", "aa-arc-876751")
        )
        glb_p = os.path.join(pdir, "revisions", "rev1", "sovereign_studio", "sovereign_scene.glb")
        if os.path.isfile(glb_p):
            self.assertLess(os.path.getsize(glb_p), 12_500_000, "Compact web GLB must stay < 12.5 MB")
        blend_p = os.path.join(pdir, "revisions", "rev1", "sovereign_studio", "scene.blend")
        if os.path.isfile(blend_p):
            with tempfile.TemporaryDirectory(prefix="aa_tt_unit_") as td:
                out_mp4 = os.path.join(td, "turntable_smoke.mp4")
                res = video_showcase.export_architectural_3d_turntable_video(
                    pdir, "rev1", mode="hero_arc", frames=8, fps=24, samples=6, width=480, height=270, out_path=out_mp4
                )
                self.assertTrue(res["ok"])
                self.assertTrue(os.path.isfile(out_mp4))
                self.assertGreater(res["size_bytes"], 4096)
                self.assertEqual(res["mode"], "hero_arc")
                self.assertEqual(res["rendered_frames"], 8)

    def test_speed_optimizations_top3_zones_optix_and_defaults(self):
        import inspect

        selected = sovereign_agent_studio._select_zones_for_round(
            {
                "exterior_score_100": 68,
                "interior_score_100": 62,
                "cutaway_score_100": 70,
                "critical_defects": [
                    {"target_zone": "zone_02"},
                    {"target_zone": "zone_04a"},
                    {"target_zone": "zone_01"},
                ],
                "major_defects": [
                    {"target_zone": "zone_03"},
                    {"target_zone": "zone_04b"},
                ],
                "layout_mismatch_defects": [{"issue": "door"}],
            },
            has_interior_ref=True,
            has_cutaway_ref=True,
        )
        self.assertLessEqual(len(selected), 3)
        self.assertIn("zone_04a", selected)
        self.assertIn("zone_02", selected)

        self.assertIn("adaptive_threshold = 0.025", sovereign_agent_studio._SCENE_CORE_SRC)
        self.assertIn('denoiser = "OPTIX"', sovereign_agent_studio._SCENE_CORE_SRC)

        sig = inspect.signature(sovereign_agent_studio._run_sovereign_studio_impl)
        self.assertEqual(sig.parameters["draft_samples"].default, 16)
        self.assertEqual(sig.parameters["final_samples"].default, 128)

        # Verify column/beam defect keywords always route to zone_01 in Top-3
        col_zones = sovereign_agent_studio._select_zones_for_round(
            {
                "exterior_score_100": 62,
                "interior_score_100": 45,
                "cutaway_score_100": 42,
                "critical_defects": [
                    {
                        "target_zone": "zone_02",
                        "object_or_area": "Front Portico Columns & Ceiling Beams",
                        "issue": "Two unwanted concrete columns inside front porch and beams block cutaway",
                    },
                    {"target_zone": "zone_04a", "object_or_area": "Interior", "issue": "Sofa alignment"},
                ],
                "major_defects": [{"target_zone": "zone_04b", "issue": "Trees"}],
            },
            has_interior_ref=True,
            has_cutaway_ref=True,
        )
        self.assertIn("zone_01", col_zones)

        # Verify 1-story/SLC skip_legacy_frame & beam exclusion in cutaway
        self.assertIn("skip_legacy_frame = (floors_n == 1) or has_slc", sovereign_agent_studio._SCENE_CORE_SRC)
        self.assertIn('"bim_beam"', sovereign_agent_studio._SCENE_CORE_SRC)

        # Verify targeted refine entrypoint exists & 4 rounds default
        self.assertTrue(callable(getattr(sovereign_agent_studio, "run_sovereign_targeted_refine", None)))
        with mock.patch.object(model_registry, "load_model_config", return_value={"roles": {"render": {}}}):
            self.assertEqual(model_registry.get_gauntlet_max_rounds(), 4)


if __name__ == "__main__":
    unittest.main()
