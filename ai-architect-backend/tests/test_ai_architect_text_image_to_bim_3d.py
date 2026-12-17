"""End-to-end tests for Text/Image-to-BIM, Text/Image-to-3D B-Rep & Asset Bridge, MCP tools (40), and Skill."""
import json
import os
import tempfile
import unittest

import ifcopenshell
from PIL import Image, ImageDraw

from ai_architect_backend import mcp_tools
from ai_architect_backend.arch import (
    aa_rpc_worker,
    bim_families,
    multimodal_skill,
)


class TestAiArchitectTextImageToBim3d(unittest.TestCase):
    def test_mcp_registry_has_40_tools_including_multimodal(self):
        tools = mcp_tools.list_tools()
        self.assertGreaterEqual(len(tools), 40)
        names = {t["name"] for t in tools}
        for expected in (
            "bim_text_to_project",
            "bim_facade_image_to_project",
            "bim_floorplan_image_to_bim",
            "bim_text_to_3d_brep",
            "bim_image_to_3d_asset",
        ):
            self.assertIn(expected, names)

    def test_text_to_bim_end_to_end_with_brep_and_3_gates(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = mcp_tools.call_tool(
                "bim_text_to_project",
                {
                    "projects_root": tmp,
                    "prompt": "Nhà phố 5x18m 3 tầng hiện đại 3 phòng ngủ có cửa vòm tầng 1 và lam gỗ mặt tiền",
                    "project_code": "TXT-BIM-01",
                    "auto_cad_features": True,
                    "build_ifc": True,
                    "build_glb": True,
                },
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["mode"], "text_to_bim")
            self.assertEqual(res["parsed_params"]["floors"], 3)
            self.assertEqual(res["parsed_params"]["width_m"], 5.0)
            self.assertEqual(res["parsed_params"]["length_m"], 18.0)
            self.assertGreaterEqual(len(res["cad_features_applied"]), 1)

            spec_path = res["outputs"]["spec_path"]
            ifc_path = res["outputs"]["ifc_path"]
            glb_path = res["outputs"]["glb_path"]
            sheet_path = res["outputs"]["visual_qa_sheet"]
            self.assertTrue(os.path.isfile(spec_path))
            self.assertTrue(os.path.isfile(ifc_path))
            self.assertTrue(os.path.isfile(glb_path))
            self.assertTrue(os.path.isfile(sheet_path))

            ifc = ifcopenshell.open(ifc_path)
            self.assertGreaterEqual(len(ifc.by_type("IfcTriangulatedFaceSet")), 1)
            with open(glb_path, "rb") as fh:
                self.assertTrue(fh.read(4) == b"glTF")

            qa = res["qa"]
            self.assertTrue(qa["spatial_ok"])
            self.assertTrue(qa["audit_3d_ok"])
            self.assertTrue(qa["visual_qa_passed"])

    def test_facade_image_to_bim_offline_local(self):
        with tempfile.TemporaryDirectory() as tmp:
            img_path = os.path.join(tmp, "facade_ref.png")
            im = Image.new("RGB", (320, 240), (205, 224, 242))  # sky blue backdrop
            draw = ImageDraw.Draw(im)
            # Pitched dark roof silhouette
            draw.polygon([(80, 70), (160, 28), (240, 70)], fill=(58, 66, 74))
            # White plaster 3-story body
            draw.rectangle([85, 70, 235, 215], fill=(242, 238, 231))
            # Warm wood louver patch
            draw.rectangle([92, 82, 130, 175], fill=(172, 114, 62))
            # Glass window bands
            for y0 in (86, 128, 172):
                draw.rectangle([142, y0, 224, y0 + 26], fill=(54, 72, 88))
            # Ground lawn strip
            draw.rectangle([0, 215, 320, 240], fill=(92, 138, 84))
            im.save(img_path)

            res = mcp_tools.call_tool(
                "bim_facade_image_to_project",
                {
                    "projects_root": tmp,
                    "image_path": img_path,
                    "prompt": "Nhà phố 3 tầng hiện đại lam gỗ",
                    "width_m": 5.5,
                    "length_m": 16.0,
                    "project_code": "FAC-IMG-01",
                    "use_vlm": False,
                },
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["mode"], "facade_image_to_bim")
            self.assertTrue(os.path.isfile(res["outputs"]["reference_image"]))
            self.assertTrue(os.path.isfile(res["outputs"]["ifc_path"]))
            self.assertTrue(os.path.isfile(res["outputs"]["glb_path"]))
            with open(res["outputs"]["glb_path"], "rb") as fh:
                self.assertTrue(fh.read(4) == b"glTF")
            self.assertTrue(res["qa"]["spatial_ok"])
            self.assertTrue(res["qa"]["audit_3d_ok"])
            self.assertTrue(res["qa"]["visual_qa_passed"])

    def test_floorplan_image_to_bim_vectorization_and_cpsat(self):
        with tempfile.TemporaryDirectory() as tmp:
            fp_path = os.path.join(tmp, "floorplan_2d.png")
            im = Image.new("L", (320, 480), 250)
            draw = ImageDraw.Draw(im)
            # Outer perimeter walls
            draw.rectangle([30, 30, 290, 450], outline=15, width=8)
            # Horizontal partition splitting front living (top) & rear rooms (bottom)
            draw.line([(30, 210), (290, 210)], fill=15, width=7)
            # Horizontal partition splitting mid bedroom/WC & rear kitchen
            draw.line([(30, 340), (290, 340)], fill=15, width=7)
            # Vertical partition separating WC (left) and Bedroom (right)
            draw.line([(130, 210), (130, 340)], fill=15, width=7)
            im.save(fp_path)

            res = mcp_tools.call_tool(
                "bim_floorplan_image_to_bim",
                {
                    "projects_root": tmp,
                    "image_path": fp_path,
                    "site_width_m": 5.5,
                    "site_length_m": 16.0,
                    "floors": 2,
                    "storey_id": "F1",
                    "project_code": "FP-IMG-01",
                },
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["mode"], "floorplan_image_to_bim")
            topo = res["extracted_topology"]
            self.assertGreaterEqual(topo["detected_rooms_count"], 3)
            self.assertGreaterEqual(topo["solved_rooms_count"], 3)
            self.assertEqual(topo["extraction_confidence"], "high")
            self.assertTrue(os.path.isfile(res["outputs"]["ifc_path"]))
            self.assertTrue(os.path.isfile(res["outputs"]["glb_path"]))
            self.assertTrue(res["qa"]["spatial_ok"])
            self.assertTrue(res["qa"]["audit_3d_ok"])
            self.assertTrue(res["qa"]["visual_qa_passed"])

    def test_text_to_3d_brep_exports_glb_and_step(self):
        with tempfile.TemporaryDirectory() as tmp:
            glb_out = os.path.join(tmp, "arch_louver.glb")
            step_out = os.path.join(tmp, "arch_louver.step")
            res = mcp_tools.call_tool(
                "bim_text_to_3d_brep",
                {
                    "prompt": "cửa vòm tân cổ điển 2.2m và lam chắn nắng 10 thanh",
                    "out_glb_path": glb_out,
                    "out_step_path": step_out,
                    "storey_id": "F1",
                },
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["mode"], "text_to_3d_brep")
            self.assertGreaterEqual(len(res["features"]), 2)
            self.assertTrue(os.path.isfile(glb_out))
            self.assertTrue(os.path.isfile(step_out))
            with open(glb_out, "rb") as fh:
                self.assertEqual(fh.read(4), b"glTF")
            with open(step_out, "r", encoding="utf-8", errors="ignore") as sfh:
                step_txt = sfh.read(200)
            self.assertIn("ISO-10303-21", step_txt)
            for feat in res["features"]:
                self.assertGreater(feat["net_volume_m3"], 0)
                self.assertGreater(feat["triangle_count"], 4)

    def test_image_to_3d_asset_bridge_and_family_registration_and_privacy_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            chair_png = os.path.join(tmp, "armchair.png")
            im = Image.new("RGB", (128, 128), (248, 248, 248))
            draw = ImageDraw.Draw(im)
            # Armchair silhouette in warm caramel leather
            draw.rectangle([28, 24, 100, 74], fill=(168, 98, 52))
            draw.rectangle([20, 56, 108, 96], fill=(154, 86, 44))
            draw.rectangle([28, 96, 38, 114], fill=(50, 42, 36))
            draw.rectangle([90, 96, 100, 114], fill=(50, 42, 36))
            im.save(chair_png)

            glb_out = os.path.join(tmp, "armchair_3d.glb")
            res = mcp_tools.call_tool(
                "bim_image_to_3d_asset",
                {
                    "image_path": chair_png,
                    "out_glb_path": glb_out,
                    "prompt": "Ghế armchair da bò hiện đại",
                    "name": "Ghế Armchair Da Bò",
                    "sku": "CUSTOM-ARMCHAIR-TEST",
                    "subtype": "armchair",
                    "target_bbox_mm": [850, 820, 780],
                    "register_family": True,
                    "project_dir": tmp,
                },
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["provider"], "local_procedural")
            self.assertTrue(os.path.isfile(glb_out))
            with open(glb_out, "rb") as fh:
                self.assertEqual(fh.read(4), b"glTF")
            self.assertEqual(res["bbox_mm"], [850, 820, 780])
            self.assertIsNotNone(res["registered_family"])

            fam = bim_families.get_family("CUSTOM-ARMCHAIR-TEST")
            self.assertEqual(fam["subtype"], "armchair")
            self.assertEqual(fam["bbox_mm"], [850, 820, 780])
            self.assertTrue(os.path.isfile(os.path.join(tmp, "custom_bim_families.json")))

            # Verify Zero Image Upload Privacy Guard blocks remote URLs and non-loopback neural endpoints
            with self.assertRaises(ValueError):
                mcp_tools.call_tool(
                    "bim_image_to_3d_asset",
                    {"image_path": "https://evil.example.com/photo.jpg", "out_glb_path": glb_out},
                )
            with self.assertRaises(ValueError):
                mcp_tools.call_tool(
                    "bim_image_to_3d_asset",
                    {
                        "image_path": chair_png,
                        "out_glb_path": glb_out,
                        "provider": "local_neural_endpoint",
                        "endpoint_url": "https://evil.example.com/generate3d",
                    },
                )

            # Verify RPC dispatch works for multimodal_text_to_3d_brep
            rpc_out = aa_rpc_worker._handle({
                "cmd": "multimodal_text_to_3d_brep",
                "args": {
                    "prompt": "tạo mái kính vòm atrium",
                    "out_glb_path": os.path.join(tmp, "rpc_dome.glb"),
                },
            })
            self.assertTrue(rpc_out["ok"])
            self.assertTrue(os.path.isfile(rpc_out["glb_path"]))

    def test_multimodal_skill_markdown_and_prompt_loader(self):
        md = multimodal_skill.load_multimodal_skill_markdown()
        self.assertIn("name: text-image-to-bim-3d", md)
        self.assertIn("bim_floorplan_image_to_bim", md)
        self.assertIn("bim_text_to_3d_brep", md)
        self.assertIn("bim_image_to_3d_asset", md)
        self.assertIn("Zero Image Upload Privacy Guarantee", md)


if __name__ == "__main__":
    unittest.main()
