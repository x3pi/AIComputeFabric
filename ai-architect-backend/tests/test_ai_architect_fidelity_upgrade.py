"""Tests for Architectural Fidelity Upgrade (Directions 1, 2, and 3):
- Per-floor / per-bay floors_spec compilation & zero-gap continuity
- Facade-to-OpenBIM spec synchronization (openings, portico columns, balcony/railing, roof, QTO)
- Visual self-check (Pillow CV comparison + 1-pass VLM refinement loop with zero leaked provider/brand names)
"""
import copy
import os
import re
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from ai_architect_backend import visual_judge
from ai_architect_backend.arch import (
    aa_intake,
    aa_style_planner,
    aa_template_3d,
    engine,
    qto_engine,
    spec_schema,
)


def _write_test_png(path: str, top_rgb: tuple[int, int, int], mid_rgb: tuple[int, int, int]) -> None:
    img = Image.new("RGB", (240, 160), (220, 226, 232))
    draw = ImageDraw.Draw(img)
    # Sky strip
    draw.rectangle([0, 0, 240, 32], fill=(170, 200, 230))
    # Roof zone
    draw.rectangle([48, 32, 192, 62], fill=top_rgb)
    # Facade / wall zone
    draw.rectangle([48, 62, 192, 136], fill=mid_rgb)
    # Window accent
    draw.rectangle([82, 74, 158, 122], fill=(95, 130, 155))
    # Ground / street apron
    draw.rectangle([0, 136, 240, 160], fill=(110, 114, 120))
    img.save(path, format="PNG")


class TestAiArchitectFidelityUpgrade(unittest.TestCase):
    def test_floors_spec_per_bay_compilation_and_zero_gap(self):
        custom_facade = {
            "source": "local_cv",
            "floors": 3,
            "floorsSpec": [
                {
                    "floor": 1,
                    "setback_m": 0.0,
                    "cantilever_m": 0.0,
                    "has_balcony": False,
                    "curved_left": False,
                    "curved_right": False,
                    "bays": [
                        {
                            "x0": 0.0,
                            "x1": 0.44,
                            "kind": "solid_wall",
                            "material": "stone",
                            "has_arch": False,
                            "has_canopy": False,
                            "has_planter": True,
                        },
                        {
                            "x0": 0.44,
                            "x1": 1.0,
                            "kind": "door",
                            "material": "glass",
                            "has_arch": False,
                            "has_canopy": True,
                            "has_planter": False,
                        },
                    ],
                },
                {
                    "floor": 2,
                    "setback_m": 0.0,
                    "cantilever_m": 0.9,
                    "has_balcony": True,
                    "curved_left": True,
                    "curved_right": False,
                    "bays": [
                        {
                            "x0": 0.0,
                            "x1": 0.56,
                            "kind": "arch_window",
                            "material": "glass",
                            "has_arch": True,
                            "has_canopy": False,
                            "has_planter": True,
                        },
                        {
                            "x0": 0.56,
                            "x1": 1.0,
                            "kind": "louver_screen",
                            "material": "wood_louver",
                            "has_arch": False,
                            "has_canopy": False,
                            "has_planter": False,
                        },
                    ],
                },
                {
                    "floor": 3,
                    "setback_m": 0.3,
                    "cantilever_m": 0.6,
                    "has_balcony": True,
                    "curved_left": False,
                    "curved_right": False,
                    "bays": [
                        {
                            "x0": 0.0,
                            "x1": 0.6,
                            "kind": "window",
                            "material": "glass",
                            "has_arch": False,
                            "has_canopy": False,
                            "has_planter": False,
                        },
                        {
                            "x0": 0.6,
                            "x1": 1.0,
                            "kind": "louver_screen",
                            "material": "wood_louver",
                            "has_arch": False,
                            "has_canopy": False,
                            "has_planter": False,
                        },
                    ],
                },
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Custom Facade Test",
                    "houseType": "nha_pho",
                    "landWidth": 5.4,
                    "landLength": 16.0,
                    "floors": 3,
                    "customFacadeSpec": custom_facade,
                },
            )
            pdir = created["projectDir"]
            spec, _ = engine.load_spec(pdir, "rev1")

            flat = {
                "style_id": "custom_analyzed",
                "style_label_vi": "Nhà phố Phân nhịp Tùy chỉnh",
                "roof_kind": "flat",
                "roof_slope_deg": 4,
            }
            program = {
                "width_mm": 5400,
                "depth_mm": 14000,
                "floors": 3,
                "bedrooms": 3,
                "style_label": "Hiện đại",
                "target_budget_m": 2400,
            }
            with patch.object(aa_style_planner, "_invoke_role_model", return_value=(None, "", {})):
                synthesis = aa_style_planner.run_two_phase_style_and_build_plan(
                    flat,
                    "tp-custom-upload",
                    program,
                    "Nhà phố 3 tầng phân nhịp mặt tiền theo ảnh mẫu",
                    custom_facade_spec=custom_facade,
                )

            bplan = synthesis.get("build_plan") or {}
            self.assertTrue(bplan.get("has_explicit_floors_spec"))
            self.assertEqual(len(bplan.get("floors_spec") or []), 3)

            spec["ai_synthesis"] = synthesis
            spec["architectural_plan"] = {"build_plan": bplan}
            spec["template_3d_context"] = {"house_type_id": "nha_pho", "build_plan": bplan}
            ext_cfg = dict(spec.get("exterior_config") or {})
            ext_cfg["custom_facade_spec"] = custom_facade
            spec["exterior_config"] = ext_cfg

            aa_template_3d.refresh_spec_blueprint_3d(spec)
            bp3d = spec.get("blueprint_3d") or {}
            self.assertEqual(bp3d.get("archetypeId"), "custom_uploaded_facade")
            elems = bp3d.get("elements") or []
            part_ids = {str(e.get("partId") or "") for e in elems}
            kinds = {str(e.get("kind") or "") for e in elems}
            tags = {str(e.get("tag") or "") for e in elems}
            self.assertIn("louvers", part_ids)
            self.assertIn("facade", part_ids)
            self.assertIn("facade_accent_panel", tags)
            self.assertIn("cantilever_slab", tags)
            self.assertIn("curved_corner_slab", kinds)
            self.assertIn("arch_trim", tags)
            self.assertIn("door", part_ids)
            self.assertIn("window", part_ids)
            self.assertIn("window_drip_cap", tags)

            # Verify zero unintended vertical gap between storey F1/F2/F3 structural masses
            storeys = {s["id"]: s for s in (spec.get("storeys") or []) if s["id"] != "ROOF"}
            s1, s2, s3 = storeys["F1"], storeys["F2"], storeys["F3"]
            self.assertEqual(s2["elevation_mm"], s1["elevation_mm"] + s1["height_mm"])
            self.assertEqual(s3["elevation_mm"], s2["elevation_mm"] + s2["height_mm"])
            f2_wall_mins = [
                float(e["pos"][1])
                for e in elems
                if e.get("partId") == "wall" and int(e.get("floor") or 0) == 2
            ]
            f1_slab_tops = [
                float(e["pos"][1]) + float(e["size"][1])
                for e in elems
                if e.get("partId") == "slab" and int(e.get("floor") or 0) == 1
            ]
            if f2_wall_mins and f1_slab_tops:
                self.assertLessEqual(min(f2_wall_mins) - max(f1_slab_tops), 0.16)

    def test_sync_facade_plan_to_bim_spec_and_qto_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "BIM Sync Villa",
                    "houseType": "biet_thu",
                    "landWidth": 10.0,
                    "landLength": 18.0,
                    "floors": 2,
                },
            )
            pdir = created["projectDir"]
            spec, _ = engine.load_spec(pdir, "rev1")

            default_spec = copy.deepcopy(spec)
            default_openings_count = len(default_spec.get("openings") or [])
            # Without explicit custom facade, sync_facade_plan_to_bim_spec leaves default openings untouched
            aa_template_3d.sync_facade_plan_to_bim_spec(default_spec)
            self.assertEqual(len(default_spec.get("openings") or []), default_openings_count)

            # With explicit custom facade + portico, sync updates openings, portico columns, balcony depth & QTO
            spec["exterior_config"] = {
                **(spec.get("exterior_config") or {}),
                "roof_type": "Mái Nhật",
                "custom_facade_spec": {"source": "local_cv", "floors": 2},
            }
            bplan_sync = {
                "has_explicit_floors_spec": True,
                "roof": {"roof_kind": "hip", "slope_deg": 28},
                "facade_components": {
                    "has_portico": True,
                    "portico_columns": "double_classical",
                    "balcony_depth_m": 1.35,
                    "railing_style": "balustrade",
                },
                "floors_spec": [
                    {
                        "floor": 1,
                        "has_balcony": False,
                        "bays": [
                            {"x0": 0.0, "x1": 0.35, "kind": "window", "material": "glass"},
                            {"x0": 0.35, "x1": 0.68, "kind": "door", "material": "glass", "has_canopy": True},
                            {"x0": 0.68, "x1": 1.0, "kind": "arch_window", "material": "glass", "has_arch": True},
                        ],
                    },
                    {
                        "floor": 2,
                        "has_balcony": True,
                        "cantilever_m": 1.35,
                        "bays": [
                            {"x0": 0.0, "x1": 0.5, "kind": "arch_window", "material": "glass", "has_arch": True},
                            {"x0": 0.5, "x1": 1.0, "kind": "window", "material": "glass"},
                        ],
                    },
                ],
            }
            spec["architectural_plan"] = {"build_plan": bplan_sync}
            spec["template_3d_context"] = {"house_type_id": "biet_thu", "build_plan": bplan_sync}

            aa_template_3d.refresh_spec_blueprint_3d(spec)
            spec_schema.propagate_spec(spec)
            qto = qto_engine.compute_project_qto(spec)

            synced_openings = [
                o for o in (spec.get("openings") or []) if "-FACADE-" in str(o.get("id") or "")
            ]
            self.assertGreaterEqual(len(synced_openings), 4)
            self.assertTrue(any(o.get("kind") == "door" and o.get("storey_id") == "F1" for o in synced_openings))
            self.assertTrue(any(o.get("kind") == "window" and o.get("storey_id") == "F2" for o in synced_openings))

            col_ids = {c.get("id") for c in (spec.get("columns") or [])}
            self.assertIn("COL-PORTICO-L", col_ids)
            self.assertIn("COL-PORTICO-R", col_ids)

            railings = [r for r in (spec.get("railings") or []) if "STAIR" not in str(r.get("id") or "").upper()]
            self.assertTrue(railings)
            self.assertEqual(railings[0].get("style"), "balustrade")
            self.assertAlmostEqual(float(spec["exterior_config"]["balcony_depth_m"]), 1.35, places=2)
            self.assertEqual(spec["exterior_config"].get("roof_type"), "Mái Nhật")
            self.assertGreater(float(((qto or {}).get("areas") or {}).get("gross_floor_area_m2") or 0.0), 40.0)
            self.assertTrue((qto or {}).get("qto_records"))

    def test_visual_judge_and_one_pass_fidelity_refinement(self):
        with tempfile.TemporaryDirectory() as tmp:
            render_png = os.path.join(tmp, "render.png")
            ref_png = os.path.join(tmp, "ref.png")
            # Current render: cool blue-grey walls & flat slate top
            _write_test_png(render_png, top_rgb=(70, 80, 95), mid_rgb=(120, 145, 175))
            # Reference profile: warm ivory cream walls
            _write_test_png(ref_png, top_rgb=(45, 42, 48), mid_rgb=(242, 232, 214))

            import base64
            with open(ref_png, "rb") as rf:
                ref_b64 = base64.b64encode(rf.read()).decode("ascii")

            cv_res = visual_judge.compare_render_to_reference_profile(
                render_png,
                reference_image_b64=ref_b64,
                target_palette={"wall_hex": "#F2E8D6", "roof_hex": "#2D2A30"},
                target_roof_kind="hip",
                target_floors=2,
            )
            self.assertIn("score", cv_res)
            self.assertLess(int(cv_res["score"]), 85)
            self.assertTrue(cv_res.get("mismatches_vi"))
            self.assertIsInstance(cv_res.get("suggested_refinements"), dict)

            build_plan = {
                "style_id": "modern_minimal",
                "planner_model_used": "internal-planner",
                "roof": {"roof_kind": "flat", "slope_deg": 3},
                "massing": {"floors": 2},
                "palette": {"wall_hex": "#7891AF", "roof_hex": "#46505F"},
                "facade_components": {"has_arches": False, "has_wood_louvers": False},
            }
            mock_vlm = {
                "similarity_score": 72,
                "mismatches_vi": ["Mái chưa dốc kiểu mái Nhật và tông tường Claude gợi ý chưa ấm"],
                "refinements": {
                    "roof": {"roof_kind": "hip", "slope_deg": 28},
                    "palette": {"wall_hex": "#EFE7DC", "roof_hex": "#2E353E"},
                    "facade_components": {"has_arches": True, "railing_style": "balustrade"},
                },
            }
            with patch.object(aa_style_planner, "_invoke_role_model", return_value=(mock_vlm, "mock-vlm", {})):
                out_plan, report, refined = aa_style_planner.evaluate_and_refine_render_fidelity(
                    tmp,
                    "rev1",
                    build_plan,
                    render_png_path=render_png,
                    vlm_image={"mime": "image/png", "data": ref_b64},
                )

            self.assertTrue(refined)
            self.assertGreaterEqual(int(report["score"]), 82)
            self.assertIn((out_plan.get("roof") or {}).get("roof_kind"), ("hip", "japanese"))
            self.assertEqual((out_plan.get("palette") or {}).get("wall_hex"), "#EFE7DC")
            self.assertTrue((out_plan.get("facade_components") or {}).get("has_arches"))

            # Never leak internal brand/model names into user-visible fidelity report
            joined_text = " ".join([report.get("summary_vi", ""), *report.get("mismatches_vi", [])])
            self.assertNotRegex(
                joined_text,
                re.compile(r"(?:cadfabric|claude|haiku|sonnet|opus|qwen|gemini|gpt)", re.IGNORECASE),
            )


if __name__ == "__main__":
    unittest.main()
