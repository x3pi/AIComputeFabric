"""Tests for Universal Non-Hardcoded Image-to-3D/BIM (`FacadeGrammarIR`, GLB PBR/Slope, Critic & Skill)."""
import json
import os
import re
import struct
import tempfile
import unittest

import ifcopenshell
from PIL import Image, ImageDraw

from ai_architect_backend import mcp_tools
from ai_architect_backend.arch import facade_grammar, multimodal_skill


def _read_glb_json(glb_path: str) -> dict:
    with open(glb_path, "rb") as fh:
        data = fh.read()
    magic, _ver, _total = struct.unpack("<III", data[:12])
    assert magic == 0x46546C67
    j_len, j_type = struct.unpack("<II", data[12:20])
    assert j_type == 0x4E4F534A
    return json.loads(data[20 : 20 + j_len].decode("utf-8"))


class TestAiArchitectUniversalImageTo3d(unittest.TestCase):
    def test_mcp_43_tools_and_universal_skill_citations(self):
        tools = mcp_tools.list_tools()
        self.assertGreaterEqual(len(tools), 43)
        names = {t["name"] for t in tools}
        for name in (
            "bim_extract_facade_grammar",
            "bim_compile_facade_grammar",
            "bim_refine_3d_to_match_image",
        ):
            self.assertIn(name, names)

        md = multimodal_skill.load_universal_image_skill_markdown()
        self.assertIn("name: universal-image-to-3d-bim", md)
        cited = sorted(set(re.findall(r"`(bim_[a-z0-9_]+)`", md)))
        missing = [c for c in cited if c not in names]
        self.assertEqual(missing, [])

    def test_universal_twilight_modern_house_empty_prompt_zero_hardcode(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Synthesize a raw screenshot with dark UI frame + twilight 3-story house (left blade wall, right wood louvers, warm soffit glow, balcony vines)
            img_path = os.path.join(tmp, "twilight_ui_shot.png")
            im = Image.new("RGB", (640, 480), (104, 116, 134))  # twilight sky backdrop
            draw = ImageDraw.Draw(im)
            # Top/bottom dark UI bars that _auto_crop_building_roi should strip
            draw.rectangle([0, 0, 640, 42], fill=(38, 42, 48))
            draw.rectangle([0, 435, 640, 480], fill=(34, 38, 44))
            # Left vertical stone blade wall across all 3 stories
            draw.rectangle([206, 86, 232, 380], fill=(56, 60, 66))
            draw.ellipse([217, 150, 225, 162], fill=(255, 212, 130))
            draw.ellipse([217, 260, 225, 272], fill=(255, 212, 130))
            # Cantilevered sloped top roof with dark fascia & glowing wood soffit
            draw.polygon([(232, 86), (420, 68), (420, 82), (232, 98)], fill=(44, 48, 54))
            draw.polygon([(234, 98), (418, 82), (418, 108), (234, 120)], fill=(184, 126, 70))
            # Downlight hotspots
            for lx in (260, 310, 360, 400):
                draw.ellipse([lx - 4, 95, lx + 4, 103], fill=(255, 238, 185))
            # White plaster walls
            draw.rectangle([232, 118, 418, 380], fill=(242, 238, 231))
            # 3 glowing twilight glazing bays + F2 right wood louvers + F2 balcony vines
            for y0, y1 in ((125, 195), (208, 278), (292, 374)):
                draw.rectangle([244, y0, 396, y1], fill=(235, 178, 92))
                draw.rectangle([244, y0, 396, y1], outline=(38, 42, 46), width=4)
            for vx in range(365, 405, 7):
                draw.rectangle([vx, 208, vx + 3, 278], fill=(162, 104, 52))
            draw.rectangle([290, 272, 370, 304], fill=(56, 132, 52))
            draw.rectangle([160, 380, 480, 428], fill=(78, 120, 66))
            im.save(img_path)

            # Extract with EMPTY prompt ("") — proving zero reliance on prompt keywords!
            res = mcp_tools.call_tool("bim_facade_image_to_project", {
                "projects_root": tmp,
                "image_path": img_path,
                "prompt": "",
                "width_m": 5.0,
                "length_m": 18.0,
                "floors": 3,
                "project_code": "UNIV-TWILIGHT",
            })
            self.assertTrue(res["ok"])
            gram = res["facade_grammar"]
            self.assertEqual(gram["atmosphere"]["lighting_mode"], "twilight")
            self.assertEqual(gram["roof"]["kind"], "sloped_cantilever")
            self.assertTrue(gram["roof"]["has_wood_soffit"])
            ptypes = {p["type"] for p in gram["primitives"]}
            self.assertIn("blade_wall", ptypes)
            self.assertIn("louver_screen", ptypes)
            self.assertIn("glazing_bay", ptypes)

            # Verify GLB carries real glTF emissiveFactor materials & passes all 3 BIM QA gates
            gltf = _read_glb_json(res["outputs"]["glb_path"])
            emissive_mats = [m for m in gltf.get("materials") or [] if m.get("emissiveFactor")]
            self.assertGreaterEqual(len(emissive_mats), 1)
            self.assertTrue(os.path.isfile(res["outputs"]["ifc_path"]))
            self.assertGreater(len(ifcopenshell.open(res["outputs"]["ifc_path"]).by_type("IfcWall")), 4)
            self.assertTrue(res["qa"]["spatial_ok"])
            self.assertTrue(res["qa"]["audit_3d_ok"])
            self.assertTrue(res["qa"]["visual_qa_passed"])

    def test_universal_mediterranean_pitched_villa_empty_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            img_path = os.path.join(tmp, "mediterranean.png")
            im = Image.new("RGB", (480, 360), (168, 206, 238))  # bright sky
            draw = ImageDraw.Draw(im)
            # Clear pitched terracotta gable roof
            draw.polygon([(90, 125), (240, 42), (390, 125)], fill=(182, 92, 54))
            # Bright cream stucco body
            draw.rectangle([105, 125, 375, 305], fill=(246, 239, 224))
            for x0 in (135, 220, 305):
                draw.rectangle([x0, 145, x0 + 42, 205], fill=(48, 58, 66))
                draw.rectangle([x0, 230, x0 + 42, 295], fill=(56, 62, 68))
            draw.rectangle([0, 305, 480, 360], fill=(92, 134, 72))
            im.save(img_path)

            gram_res = mcp_tools.call_tool("bim_extract_facade_grammar", {
                "image_path": img_path,
                "floors": 2,
                "prompt": "",
            })
            gram = gram_res["facade_grammar"]
            self.assertIn(gram["roof"]["kind"], ("gable", "hip", "sloped_cantilever"))
            self.assertEqual(gram["atmosphere"]["lighting_mode"], "daylight")

    def test_explicit_compositional_grammar_industrial_loft_emissive_breeze_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            # First seed a base project, then compile an arbitrary LLM-authored industrial loft FacadeGrammarIR
            seed = mcp_tools.call_tool("bim_text_to_project", {
                "projects_root": tmp,
                "prompt": "Nhà phố 6x16m 3 tầng hiện đại 3 phòng ngủ",
                "project_code": "IND-LOFT",
                "auto_cad_features": False,
            })
            custom_grammar = {
                "envelope": {"floors": 3, "width_m": 6.0, "length_m": 16.0},
                "roof": {
                    "kind": "sloped_cantilever",
                    "pitch_deg": 9.0,
                    "overhang_front_m": 1.2,
                    "fascia_hex": "#2B3036",
                    "soffit_hex": "#9E6E42",
                    "has_wood_soffit": True,
                    "downlight_count": 4,
                },
                "atmosphere": {
                    "lighting_mode": "twilight",
                    "sky_hex": "#3B4654",
                    "interior_glow_intensity": 0.85,
                    "interior_glow_hex": "#FFCA7A",
                    "exterior_lights_on": True,
                },
                "palette": {"wall_hex": "#C8C6C2", "stone_hex": "#3D4249", "wood_hex": "#9E6E42", "frame_hex": "#22262B", "roof_hex": "#2B3036"},
                "primitives": [
                    {"type": "blade_wall", "floor": 1, "floor_to": 3, "side": "right", "u0": 0.92, "u1": 1.0, "material_hex": "#3D4249", "sconce_lights": True},
                    {"type": "glazing_bay", "floor": 1, "u0": 0.10, "u1": 0.86, "v0": 0.08, "v1": 0.88, "interior_glow_strength": 0.85},
                    {"type": "breeze_block_screen", "floor": 2, "u0": 0.55, "u1": 0.88, "v0": 0.06, "v1": 0.90, "cell_rows": 5, "cell_cols": 5, "material_hex": "#8D7F70"},
                    {"type": "planter_greenery", "floor": 2, "u0": 0.12, "u1": 0.45, "has_hanging_vines": True, "material_hex": "#3A7D3E"},
                ],
            }
            comp_res = mcp_tools.call_tool("bim_compile_facade_grammar", {
                "project_dir": seed["project_dir"],
                "rev": seed["rev"],
                "facade_grammar": custom_grammar,
                "rebuild_ifc": True,
            })
            self.assertTrue(comp_res["ok"])
            self.assertTrue(comp_res["qa"]["spatial_ok"])
            self.assertTrue(comp_res["qa"]["audit_3d_ok"])
            self.assertTrue(comp_res["qa"]["visual_qa_passed"])
            gltf = _read_glb_json(comp_res["glb"]["glb_path"])
            emissive_mats = [m for m in gltf.get("materials") or [] if m.get("emissiveFactor")]
            self.assertGreaterEqual(len(emissive_mats), 1)

    def test_narrow_townhouse_no_overlapping_wings_and_full_bim_preserves_fg(self) -> None:
        from PIL import Image, ImageDraw
        from ai_architect_backend.arch import (
            aa_glb_standalone,
            aa_template_3d,
            engine as E,
            multimodal_bim_pipeline,
        )

        with tempfile.TemporaryDirectory() as tmp:
            img_path = os.path.join(tmp, "sym_townhouse_screenshot.png")
            im = Image.new("RGB", (640, 480), (92, 102, 114))
            draw = ImageDraw.Draw(im)
            # Symmetric exterior framing + 3-story house core in center
            draw.rectangle([210, 80, 430, 410], fill=(242, 240, 236))
            draw.rectangle([206, 80, 222, 410], fill=(54, 60, 68))
            draw.polygon([(205, 80), (435, 65), (435, 92), (205, 98)], fill=(45, 50, 56))
            for fy in (110, 200, 300):
                draw.rectangle([240, fy, 400, fy + 64], fill=(252, 202, 128))
            im.save(img_path)

            res = multimodal_bim_pipeline.facade_image_to_bim_project(
                tmp,
                img_path,
                prompt="",
                width_m=5.0,
                length_m=18.0,
                floors=3,
                use_vlm=False,
                build_ifc=False,
                build_glb=True,
            )
            self.assertTrue(res["ok"])
            spec, spath = E.load_spec(res["project_dir"], res["rev"])
            bp = spec["blueprint_3d"]
            mass_pat = ((spec.get("template_3d_context") or {}).get("build_plan") or {}).get("massing", {}).get("pattern")
            self.assertNotEqual(mass_pat, "symmetric_tripartite")
            dst_w = float((bp.get("bimTransform") or {}).get("dstWidth") or 0.0)
            self.assertLessEqual(dst_w, 6.0)

            # Simulate Stage 05 FULL_BIM upgrade + refresh_spec_blueprint_3d
            spec["schema_stage"] = "FULL_BIM"
            spec = aa_template_3d.refresh_spec_blueprint_3d(spec)
            tags = {str(el.get("tag") or "") for el in (spec.get("blueprint_3d") or {}).get("elements") or []}
            self.assertIn("fg_roof_fascia", tags)
            self.assertTrue(any(t.startswith("fg_blade_") for t in tags))
            self.assertTrue(any(t.startswith("fg_interior_glow_") for t in tags))
            self.assertNotIn("left_blade_fin", tags)

            glb_out = os.path.join(os.path.dirname(spath), "ai_architect", "building_standalone_fullbim.glb")
            glb_rep = aa_glb_standalone.export_fast_standalone_glb(spec, glb_out)
            self.assertGreater(glb_rep["bytes"], 500)
            gltf = _read_glb_json(glb_out)
            emissive_mats = [m for m in gltf.get("materials") or [] if m.get("emissiveFactor")]
            self.assertGreaterEqual(len(emissive_mats), 1)

    def test_zero_coplanar_slab_wall_z_fighting_and_flush_storey_alignment(self) -> None:
        from PIL import Image, ImageDraw
        from ai_architect_backend.arch import engine as E, multimodal_bim_pipeline, scene_3d_auditor

        with tempfile.TemporaryDirectory() as tmp:
            img_path = os.path.join(tmp, "left_fin_with_right_tree.png")
            im = Image.new("RGB", (640, 480), (96, 108, 122))
            draw = ImageDraw.Draw(im)
            # Clean cream 3-story house with neutral charcoal blade fin ONLY on left edge & green trees on right edge
            draw.rectangle([210, 75, 430, 420], fill=(242, 240, 236))
            draw.rectangle([206, 75, 224, 420], fill=(56, 62, 68))
            draw.rectangle([430, 220, 520, 420], fill=(64, 108, 42))
            draw.polygon([(205, 75), (435, 62), (435, 88), (205, 92)], fill=(45, 50, 56))
            for fy in (110, 200, 305):
                draw.rectangle([240, fy, 400, fy + 64], fill=(248, 202, 126))
            im.save(img_path)

            res = multimodal_bim_pipeline.facade_image_to_bim_project(
                tmp,
                img_path,
                prompt="",
                width_m=5.0,
                length_m=18.0,
                floors=3,
                use_vlm=False,
                build_ifc=False,
                build_glb=True,
            )
            self.assertTrue(res["ok"])
            spec, _ = E.load_spec(res["project_dir"], res["rev"])
            elems = (spec.get("blueprint_3d") or {}).get("elements") or []
            tags = {str(el.get("tag") or "") for el in elems}
            self.assertIn("fg_blade_left", tags)
            self.assertNotIn("fg_blade_right", tags)

            # 1) All 3 storeys stack flush on left, right, and rear outer wall planes
            envs = {}
            for fl in (1, 2, 3):
                ew = [
                    e for e in elems
                    if int(e.get("floor") or 0) == fl
                    and e.get("partId") == "wall"
                    and e.get("tag") not in ("interior_partition", "left_blade_fin", "party_wall")
                ]
                self.assertTrue(ew)
                envs[fl] = (
                    min(e["pos"][0] - e["size"][0] * 0.5 for e in ew),
                    max(e["pos"][0] + e["size"][0] * 0.5 for e in ew),
                    min(e["pos"][2] - e["size"][2] * 0.5 for e in ew),
                )
            for fl in (2, 3):
                for idx_c in range(3):
                    self.assertAlmostEqual(envs[fl][idx_c], envs[1][idx_c], delta=0.01)

            # 2) Auditor Gate #6 detects ZERO coplanar slab/wall Z-fighting & ZERO stagger warnings
            aud = scene_3d_auditor.audit_3d_scene(spec, auto_sanitize=False)
            self.assertTrue(aud["ok"], aud)
            self.assertEqual(len(aud["byGate"].get("no_coplanar_z_fighting") or []), 0, aud["byGate"].get("no_coplanar_z_fighting"))


if __name__ == "__main__":
    unittest.main()
