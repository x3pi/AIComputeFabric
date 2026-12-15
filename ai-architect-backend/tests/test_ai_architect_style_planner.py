import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from ai_architect_backend.arch import (
    aa_glb_standalone,
    aa_house_types,
    aa_style_planner,
    aa_template_3d,
)


class TestAiArchitectStylePlanner(unittest.TestCase):
    def test_two_phase_neoclassical_mansard_pipeline_and_glb_export(self):
        payload = {
            "projectCode": "ARC-NEO-01",
            "projectTitle": "Biệt thự Tân cổ điển 3 tầng",
            "houseTypeId": "biet-thu",
            "specs": {
                "houseTypeId": "biet-thu",
                "landWidth": 10.0,
                "landLength": 18.0,
                "floors": 3,
                "bedrooms": 4,
                "style": "Tân cổ điển",
            },
            "customPrompt": "Biệt thự Tân cổ điển 3 tầng mái Mansard, hệ cột tròn và lan can con tiện",
        }
        flat = aa_house_types._flatten_payload(payload)
        hid, program = aa_house_types.build_program_params_for_house_type(flat)

        vision_out = {
            "style_id": "tan_co_dien",
            "style_label_vi": "Tân cổ điển (Neoclassical)",
            "observed_floors": 3,
            "bay_count": 3,
            "symmetry": True,
            "massing_pattern": "standard_box",
            "roof": {"roof_kind": "mansard", "slope_deg": 38, "multi_tier": True, "overhang_m": 0.45},
            "facade_details": {
                "portico_columns": "round_classical",
                "has_arches": True,
                "has_cornices": True,
                "has_pilasters": True,
                "french_grid": True,
                "has_wood_louvers": False,
                "railing_style": "balustrade",
                "has_ground_stone": True,
            },
            "palette": {
                "wall_hex": "#F4EFE4",
                "cornice_hex": "#FAF6EC",
                "roof_hex": "#353E49",
                "stone_hex": "#A9A192",
                "frame_hex": "#2A2F36",
            },
            "landscape": {"has_pool": False, "greenery_density": "moderate"},
            "detected_elements_vi": [
                "Hệ thức cột tròn Tân cổ điển",
                "Mái Mansard vương miện",
                "Phào chỉ phân tầng & cửa vòm",
                "Lan can con tiện cổ điển",
            ],
        }
        planner_out = {
            "design_title_vi": "Biệt thự Tân cổ điển 3 tầng mái Mansard",
            "style_id": "tan_co_dien",
            "style_label_vi": "Tân cổ điển (Neoclassical)",
            "rationale_vi": "Thiết kế đối xứng 3 nhịp chuẩn Tân cổ điển với hệ cột tròn, phào chỉ và mái Mansard.",
            "selected_archetype": "custom_uploaded_facade",
            "massing": {"pattern": "standard_box", "bay_count": 3, "symmetry": True},
            "roof": {"roof_kind": "mansard", "slope_deg": 38, "multi_tier": True, "overhang_m": 0.45},
            "facade_components": vision_out["facade_details"],
            "palette": vision_out["palette"],
            "landscape": {"has_pool": False, "greenery_density": "moderate"},
            "build_steps_vi": [
                "Dựng khối 3 tầng đối xứng 3 nhịp",
                "Gắn cột tròn sảnh, phào chỉ phân tầng và cửa vòm",
                "Hoàn thiện lan can con tiện và mái Mansard",
            ],
        }

        def fake_invoke(role_name, sys_prompt, user_prompt, **kwargs):
            if role_name == "vision":
                self.assertTrue(bool(kwargs.get("images")))
                return vision_out, "claude:sonnet", {"input_tokens": 100}
            return planner_out, "claude:sonnet@high", {"input_tokens": 200}

        fake_img = {"mime": "image/jpeg", "data": "AA=="}
        with patch.object(aa_style_planner, "_invoke_role_model", side_effect=fake_invoke):
            ai_syn = aa_style_planner.run_two_phase_style_and_build_plan(
                flat,
                hid,
                program,
                payload["customPrompt"],
                vlm_image=fake_img,
                cv_info={"wall_hint_hex": "#F2ECE0"},
            )

        self.assertEqual(ai_syn["pipeline_version"], 2)
        self.assertEqual(ai_syn["style_id"], "tan_co_dien")
        self.assertEqual(ai_syn["roof_kind"], "mansard")
        self.assertEqual(ai_syn["vision_model_used"], "claude:sonnet")
        self.assertEqual(ai_syn["planner_model_used"], "claude:sonnet@high")

        enriched_flat = aa_house_types._apply_ai_synthesis_to_program_and_flat(ai_syn, program, flat, hid)
        enriched_flat["_ai_synthesis"] = ai_syn
        spec = aa_house_types.compile_building_program_to_spec(program, project_id="AA-NEO")
        spec = aa_house_types.apply_template_architecture_to_spec(spec, enriched_flat, hid)

        bp = spec["blueprint_3d"]
        elems = bp["elements"]
        tags = {str(e.get("tag") or "") for e in elems}
        self.assertEqual(bp["styleId"], "tan_co_dien")
        self.assertEqual(bp["roofKind"], "mansard")
        self.assertIn("portico_column", tags)
        self.assertIn("floor_cornice", tags)
        self.assertIn("arch_trim", tags)
        self.assertIn("mansard_roof", tags)
        self.assertIn("balustrade_railing", tags)

        # Verify exterior-only trees (no trees inside primary footprint)
        core = bp["primaryCore"]
        c_min_x = core["cx"] - core["sx"] * 0.5
        c_max_x = core["cx"] + core["sx"] * 0.5
        c_min_z = core["cz"] - core["sz"] * 0.5
        c_max_z = core["cz"] + core["sz"] * 0.5
        for el in elems:
            if el.get("partId") == "greenery" and el.get("matKind") == "wood":
                tx, _, tz = el["pos"]
                inside = c_min_x <= tx <= c_max_x and c_min_z <= tz <= c_max_z
                self.assertFalse(inside, f"Exterior tree trunk placed inside building core: {el}")

        # Verify standalone GLB export succeeds
        with tempfile.TemporaryDirectory() as tmpdir:
            glb_path = os.path.join(tmpdir, "building_standalone.glb")
            glb_res = aa_glb_standalone.export_fast_standalone_glb(spec, glb_path)
            self.assertTrue(os.path.isfile(glb_res["glb_path"]))
            self.assertGreater(glb_res["bytes"], 512)

    def test_indochine_tropical_wood_louvers_and_palette(self):
        payload = {
            "projectCode": "ARC-INDO-01",
            "houseTypeId": "nha-pho",
            "specs": {
                "houseTypeId": "nha-pho",
                "landWidth": 5.5,
                "landLength": 16.0,
                "floors": 3,
                "bedrooms": 3,
                "style": "Đông Dương (Indochine)",
            },
            "selectedDesignTemplate": {
                "templateId": "custom-tpl-indo",
                "customFacadeSpec": {
                    "styleId": "indochine",
                    "observedFloors": 3,
                    "roofKind": "gable",
                    "bayCount": 2,
                    "hasSymmetry": True,
                    "hasWoodLouvers": True,
                    "louverSide": "both",
                    "hasArches": True,
                    "hasCornices": True,
                    "railingStyle": "iron",
                    "hasPlanterBoxes": True,
                    "wallHex": "#EFE6D0",
                    "woodHex": "#8B542F",
                    "roofHex": "#453E38",
                },
            },
            "customPrompt": "Nhà phố Indochine có lam gỗ, cửa vòm và lan can sắt",
        }
        flat = aa_house_types._flatten_payload(payload)
        hid, program = aa_house_types.build_program_params_for_house_type(flat)

        with patch.object(aa_style_planner, "_invoke_role_model", return_value=(None, "", {})):
            ai_syn = aa_style_planner.run_two_phase_style_and_build_plan(
                flat,
                hid,
                program,
                payload["customPrompt"],
                custom_facade_spec=payload["selectedDesignTemplate"]["customFacadeSpec"],
            )

        self.assertEqual(ai_syn["style_id"], "indochine")
        self.assertEqual(ai_syn["facade_composition"]["railing_type"], "iron")
        self.assertTrue(ai_syn["facade_composition"]["has_wood_louvers"])

        enriched_flat = aa_house_types._apply_ai_synthesis_to_program_and_flat(ai_syn, program, flat, hid)
        enriched_flat["_ai_synthesis"] = ai_syn
        spec = aa_house_types.compile_building_program_to_spec(program, project_id="AA-INDO")
        spec = aa_house_types.apply_template_architecture_to_spec(spec, enriched_flat, hid)

        bp = spec["blueprint_3d"]
        pids = {e.get("partId") for e in bp["elements"]}
        self.assertEqual(bp["palette"]["wall"], "#EFE6D0")
        self.assertEqual(bp["palette"]["wood"], "#8B542F")
        self.assertIn("louvers", pids)
        self.assertIn("cornice", pids)

    def test_explicit_user_overrides_beat_image_defaults(self):
        payload = {
            "projectCode": "ARC-OVR-01",
            "houseTypeId": "nha-pho",
            "specs": {
                "houseTypeId": "nha-pho",
                "landWidth": 6.0,
                "landLength": 18.0,
                "floors": 3,
                "bedrooms": 4,
                "style": "Hiện đại",
            },
            "selectedDesignTemplate": {
                "templateId": "custom-tpl-flat",
                "customFacadeSpec": {
                    "observedFloors": 2,
                    "roofKind": "flat",
                    "hasPool": False,
                    "wallHex": "#F5F2EB",
                },
            },
            "customPrompt": "Đổi sang mái Nhật, thêm hồ bơi ngoài trời, giữ 3 tầng",
        }
        flat = aa_house_types._flatten_payload(payload)
        hid, program = aa_house_types.build_program_params_for_house_type(flat)

        with patch.object(aa_style_planner, "_invoke_role_model", return_value=(None, "", {})):
            ai_syn = aa_style_planner.run_two_phase_style_and_build_plan(
                flat,
                hid,
                program,
                payload["customPrompt"],
                custom_facade_spec=payload["selectedDesignTemplate"]["customFacadeSpec"],
            )

        self.assertEqual(ai_syn["roof_kind"], "japanese")
        self.assertTrue(ai_syn["has_pool"])

        enriched_flat = aa_house_types._apply_ai_synthesis_to_program_and_flat(ai_syn, program, flat, hid)
        enriched_flat["_ai_synthesis"] = ai_syn
        spec = aa_house_types.compile_building_program_to_spec(program, project_id="AA-OVR")
        spec = aa_house_types.apply_template_architecture_to_spec(spec, enriched_flat, hid)

        bp = spec["blueprint_3d"]
        self.assertEqual(bp["floors"], 3)
        self.assertEqual(bp["roofKind"], "japanese")
        self.assertIn("water", {e.get("partId") for e in bp["elements"]})

    def test_graceful_fallback_when_llm_unavailable(self):
        path = aa_template_3d.resolve_builtin_web_asset_path("/assets/houses/biet_thu.png")
        self.assertIsNotNone(path)
        cv = aa_template_3d.analyze_reference_image_cv(path)
        self.assertIn("symmetry_score", cv)
        self.assertIn("roof_drop_ratio", cv)

        payload = {
            "projectCode": "ARC-FB-01",
            "houseTypeId": "biet-thu",
            "specs": {"houseTypeId": "biet-thu", "landWidth": 10.0, "landLength": 18.0, "floors": 2, "style": "Hiện đại"},
        }
        flat = aa_house_types._flatten_payload(payload)
        hid, program = aa_house_types.build_program_params_for_house_type(flat)

        with patch.object(aa_style_planner, "_invoke_role_model", return_value=(None, "", {})):
            ai_syn = aa_style_planner.run_two_phase_style_and_build_plan(
                flat,
                hid,
                program,
                "Biệt thự hiện đại thoáng mát",
                vlm_image={"mime": "image/jpeg", "data": "AA=="},
                cv_info=cv,
            )

        self.assertEqual(ai_syn["pipeline_version"], 2)
        self.assertTrue(bool(ai_syn["detected_elements_vi"]))
        self.assertTrue(len(ai_syn["build_steps_vi"]) >= 3)
        self.assertTrue(bool(ai_syn["rationale_vi"]))

    def test_zero_upload_privacy_and_local_custom_spec(self):
        # Never resolve user local data:/blob: URLs on server
        self.assertIsNone(aa_template_3d.resolve_builtin_web_asset_path("data:image/png;base64,iVBORw0KGgo="))
        self.assertIsNone(aa_template_3d.resolve_builtin_web_asset_path("blob:http://localhost:3000/abc-123"))

        # Local Web Worker customFacadeSpec still drives full planning & 3D generation cleanly
        with tempfile.TemporaryDirectory() as tmpdir:
            res = aa_house_types.upsert_ui_design_project(
                tmpdir,
                {
                    "projectCode": "ARC-PRIV-01",
                    "houseTypeId": "nha-pho",
                    "specs": {"houseTypeId": "nha-pho", "landWidth": 5.0, "landLength": 16.0, "floors": 3, "style": "Tân cổ điển"},
                    "exterior": {"previewImageUrl": "blob:http://localhost:3000/secret-user-photo"},
                    "selectedDesignTemplate": {
                        "templateId": "custom-tpl-user-01",
                        "customFacadeSpec": {
                            "styleId": "tan_co_dien",
                            "observedFloors": 3,
                            "roofKind": "mansard",
                            "porticoColumns": "round_classical",
                            "hasCornices": True,
                            "hasArches": True,
                            "railingStyle": "balustrade",
                            "wallHex": "#F4EFE4",
                        },
                    },
                },
                build_3d=True,
                use_ai=False,
            )
            self.assertTrue(res["ok"])
            rev_dir = os.path.join(res["projectDir"], "revisions", res["rev"])
            with open(os.path.join(rev_dir, "design_spec.json"), encoding="utf-8") as f:
                saved_spec = __import__("json").load(f)
            self.assertEqual(saved_spec["blueprint_3d"]["styleId"], "tan_co_dien")
            self.assertEqual(saved_spec["blueprint_3d"]["roofKind"], "mansard")
            self.assertTrue(os.path.isfile(os.path.join(rev_dir, "ai_synthesis.json")))


if __name__ == "__main__":
    unittest.main()
