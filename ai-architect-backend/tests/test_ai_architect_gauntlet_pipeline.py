"""Tests for Google DeepMind-style OpenBIM + CAD Hybrid + 5-Ch PBR + Blender Gauntlet Loop."""
from __future__ import annotations

import os
import re
import tempfile
import unittest
from unittest import mock

import ezdxf
import numpy as np
from PIL import Image

from ai_architect_backend import mcp_tools, model_registry
from ai_architect_backend.arch import aa_house_types, gauntlet_backend, gauntlet_pipeline, gauntlet_visual_pilot


class TestGauntletPipeline(unittest.TestCase):
    def test_mcp_48_tools_and_gauntlet_skill_citations(self):
        tools = mcp_tools.list_tools()
        self.assertGreaterEqual(len(tools), 48)
        names = {t["name"] for t in tools}
        self.assertIn("bim_build_cad_blueprint_4panel", names)
        self.assertIn("bim_run_photoreal_gauntlet_pass", names)

        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        skill_path = os.path.join(repo_root, ".agents", "skills", "architectural-environment-production", "SKILL.md")
        self.assertTrue(os.path.isfile(skill_path), f"Missing {skill_path}")
        with open(skill_path, "r", encoding="utf-8") as sf:
            txt = sf.read()
        cited = set(re.findall(r"`(bim_[a-z0-9_]+)`", txt))
        self.assertGreaterEqual(len(cited), 5)
        missing = sorted(cited - names)
        self.assertEqual(missing, [], f"SKILL.md cites unknown MCP tools: {missing}")

    def test_pbr_5channel_and_4tile_slicer(self):
        with tempfile.TemporaryDirectory(prefix="aa_gauntlet_pbr_") as tmp:
            pbr_res = gauntlet_pipeline.compile_5channel_pbr_pack(None, tmp, "warm_teak_wood", size=512)
            for ch in ("albedo", "height", "normal", "roughness", "ao"):
                p = pbr_res["maps"][ch]
                self.assertTrue(os.path.isfile(p), f"Missing PBR map {ch}")
                arr = np.asarray(Image.open(p))
                self.assertGreater(float(arr.std()), 1.0, f"PBR map {ch} looks blank")

            # Synthetic 16:9 2x2 contact sheet
            sheet = os.path.join(tmp, "sheet.png")
            Image.new("RGB", (1280, 720), (140, 150, 165)).save(sheet)
            sliced = gauntlet_pipeline.slice_4tile_contact_sheet(sheet, os.path.join(tmp, "tiles"))
            self.assertTrue(sliced["ok"])
            self.assertEqual(len(sliced["tiles"]), 4)
            for t in sliced["tiles"].values():
                self.assertTrue(os.path.isfile(t["path"]))

    def test_blueprint_4panel_csg_and_6camera_blender_gauntlet(self):
        with tempfile.TemporaryDirectory(prefix="aa_gauntlet_e2e_") as tmp:
            payload = {
                "projectCode": "GAUNTLET-TEST-01",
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

            # Stage 00 & 01: 4-Panel ANSI31 Blueprint + Manifold3D CSG
            bp_res = mcp_tools.call_tool("bim_build_cad_blueprint_4panel", {"project_dir": pdir, "rev": rev})
            self.assertTrue(bp_res["ok"])
            self.assertTrue(bp_res["csg"]["watertight"])
            self.assertGreater(bp_res["csg"]["csg_volume_m3"], 10.0)
            self.assertEqual(bp_res["dxf_errors"], 0)
            self.assertTrue(os.path.isfile(bp_res["png_path"]))
            self.assertTrue(os.path.isfile(bp_res["svg_path"]))

            doc = ezdxf.readfile(bp_res["dxf_path"])
            hatches = list(doc.modelspace().query("HATCH"))
            self.assertGreaterEqual(len(hatches), 4)
            self.assertTrue(any(h.dxf.pattern_name == "ANSI31" for h in hatches))

            # Round 00 Baseline (raw BIM without zones)
            r0 = mcp_tools.call_tool(
                "bim_run_photoreal_gauntlet_pass",
                {
                    "project_dir": pdir,
                    "rev": rev,
                    "pass_name": "round_00_base",
                    "apply_zones": False,
                    "samples": 8,
                    "res_scale": 0.5,
                },
            )
            self.assertTrue(r0["ok"])
            self.assertEqual(len(r0["renders"]), 6)

            # Round 01 Refined (4 parallel zones + 5-channel PBR + Before-vs-After matrix)
            r1 = mcp_tools.call_tool(
                "bim_run_photoreal_gauntlet_pass",
                {
                    "project_dir": pdir,
                    "rev": rev,
                    "pass_name": "round_01_refined",
                    "apply_zones": True,
                    "samples": 8,
                    "res_scale": 0.5,
                    "build_matrix": True,
                    "before_pass": "round_00_base",
                },
            )
            self.assertTrue(r1["ok"])
            self.assertEqual(len(r1["renders"]), 6)
            self.assertGreater(r1["uv_metric_1m_count"], 5)
            self.assertGreater(r1["z_bisect_count"], 0)
            self.assertTrue(os.path.isfile(r1["showcase_grid"]))
            self.assertTrue(os.path.isfile(r1["matrix"]["matrix_path"]))
            self.assertIsNotNone(r1["critic"])
            self.assertGreater(r1["critic"]["critic_score_100"], 0)
            self.assertGreater(r1["critic"]["provenance_summary"]["MEASURED_BIM"], 0)

            for rpath in r1["renders"] + [r1["showcase_grid"], r1["matrix"]["matrix_path"]]:
                arr = np.asarray(Image.open(rpath).convert("RGB"))
                self.assertGreater(float(arr.std()), 5.0, f"Render looks blank: {rpath}")

    def test_gauntlet_backend_ast_sandbox_agy_parser_and_cache(self):
        # 1. Tool count >= 50
        names = {t["name"] for t in mcp_tools.list_tools()}
        self.assertGreaterEqual(len(names), 50)
        self.assertIn("bim_run_full_gauntlet_backend", names)
        self.assertIn("bim_run_sovereign_agent_studio", names)

        # 2. AST Sandbox allows safe zone code and rejects dangerous imports/builtins
        safe_code = "import math\ndef apply_zone(ctx: dict) -> dict:\n    return {'ok': True}\n"
        self.assertTrue(gauntlet_backend.validate_zone_code_ast(safe_code)["ok"])

        for bad_code in (
            "import os\ndef apply_zone(ctx):\n    os.system('id')\n    return {'ok': True}\n",
            "import subprocess\ndef apply_zone(ctx):\n    return {'ok': True}\n",
            "def apply_zone(ctx):\n    open('/etc/passwd').read()\n    return {'ok': True}\n",
            "def apply_zone(ctx):\n    return eval('1+1')\n",
        ):
            chk = gauntlet_backend.validate_zone_code_ast(bad_code)
            self.assertFalse(chk["ok"], f"AST sandbox failed to block: {bad_code}")

        # 3. AGY CLI image output path extraction
        sample_out = (
            'Done.\n{"contact_sheet":"/tmp/demo_4tile_sheet.jpg","wood_pbr":"/tmp/pbr_wood.jpg","stone_pbr":"/tmp/pbr_basalt.jpg"}\n'
        )
        parsed = gauntlet_backend.parse_agy_generated_image_paths(sample_out)
        self.assertEqual(parsed.get("contact_sheet"), "/tmp/demo_4tile_sheet.jpg")
        self.assertEqual(parsed.get("wood_pbr"), "/tmp/pbr_wood.jpg")
        self.assertEqual(parsed.get("stone_pbr"), "/tmp/pbr_basalt.jpg")

        # 4. End-to-end backend run + cache hit verification
        with tempfile.TemporaryDirectory(prefix="aa_glt_bk_") as tmp:
            created = aa_house_types.upsert_ui_design_project(
                tmp,
                {
                    "projectCode": "GLT-BK-01",
                    "houseTypeId": "nha-pho",
                    "specs": {
                        "houseTypeId": "nha-pho",
                        "landWidth": 5.0,
                        "landLength": 15.0,
                        "floors": 2,
                        "bedrooms": 2,
                        "style": "Hiện đại",
                    },
                },
                build_3d=True,
            )
            pdir = created["projectDir"]
            res1 = mcp_tools.call_tool(
                "bim_run_full_gauntlet_backend",
                {
                    "project_dir": pdir,
                    "rev": "rev1",
                    "mode": "fast",
                    "image_provider": "reuse_or_procedural",
                    "samples": 6,
                    "res_scale": 0.5,
                },
            )
            self.assertTrue(res1["ok"])
            self.assertFalse(res1["cache_hit"])
            self.assertGreater(res1["critic_score_100"], 0)
            res2 = gauntlet_backend.run_full_gauntlet_backend(
                pdir,
                "rev1",
                mode="fast",
                image_provider="reuse_or_procedural",
                samples=6,
                res_scale=0.5,
            )
            self.assertTrue(res2["ok"])
            self.assertTrue(res2["cache_hit"])

    def test_admin_gauntlet_max_rounds_and_pilot_helpers_single_camera(self):
        with tempfile.TemporaryDirectory(prefix="aa_admin_glt_") as tmp:
            cfg_p = os.path.join(tmp, "models.json")
            with mock.patch.dict(os.environ, {"AI_ARCHITECT_MODELS_CONFIG": cfg_p}):
                self.assertEqual(model_registry.get_gauntlet_max_rounds(), 3)
                model_registry.save_model_config({"roles": {"render": {"gauntletMaxRounds": 7}}})
                self.assertEqual(model_registry.get_gauntlet_max_rounds(), 7)
                model_registry.save_model_config({"gauntletMaxRounds": 99})
                self.assertEqual(model_registry.get_gauntlet_max_rounds(), 25)
                model_registry.save_model_config({"gauntletMaxRounds": 0})
                self.assertEqual(model_registry.get_gauntlet_max_rounds(), 1)

            created = aa_house_types.upsert_ui_design_project(
                tmp,
                {
                    "projectCode": "PILOT-HELPERS-01",
                    "houseTypeId": "nha-pho",
                    "specs": {
                        "houseTypeId": "nha-pho",
                        "landWidth": 5.0,
                        "landLength": 15.0,
                        "floors": 2,
                        "bedrooms": 2,
                        "style": "Hiện đại",
                    },
                },
                build_3d=True,
            )
            pdir = created["projectDir"]
            z_res = gauntlet_pipeline.scaffold_gauntlet_zones(pdir, "rev1", overwrite=True)
            z02 = next(p for p in z_res["zone_paths"] if "zone_02_" in p)
            with open(z02, "w", encoding="utf-8") as f:
                f.write(
                    '''"""Sweep/Array/Bevel AST-safe helper test."""
def apply_zone(ctx: dict) -> dict:
    h = ctx["helpers"]
    col = ctx["collections"]["zones"]
    pcore = ctx["primary_core"]
    mat = h["get_mat"]("cornice", "#22262E")
    front_z = pcore["cz"] + pcore["sz"] * 0.5
    sw = h["add_sweep_profile"](col, "TestSweepCanopy", [(-0.08, -0.04), (0.08, -0.04), (0.08, 0.04), (-0.08, 0.04)], [(-1.8, pcore["y0"] + 3.5, front_z + 0.5), (1.8, pcore["y0"] + 3.5, front_z + 0.5)], mat)
    h["apply_bevel"](sw, width=0.012, segments=2)
    fin = h["add_box"](col, "TestFin", -1.5, pcore["y0"] + 5.0, front_z + 0.2, 0.05, 1.8, 0.14, h["get_mat"]("wood", "#A47A4E"))
    arr = h["add_array_instance"](col, "TestFinArr", fin, 4, offset_yup=(0.25, 0.0, 0.0))
    return {"ok": True, "zone": "zone_02_facade_openings", "added": 2 + len(arr)}
'''
                )
            self.assertTrue(gauntlet_backend.validate_zone_code_ast(z02)["ok"])
            out_png = os.path.join(pdir, "revisions", "rev1", "gauntlet", "pilot_single_test.png")
            sres = gauntlet_visual_pilot.render_single_pilot_camera(
                pdir,
                "rev1",
                out_png,
                camera_name="01_hero_front.png",
                light_mode="blue_hour",
                samples=6,
                res_scale=0.5,
            )
            self.assertTrue(sres["ok"])
            self.assertTrue(os.path.isfile(out_png))
            z02_rep = next(zr["report"] for zr in sres["zone_reports"] if "zone_02_" in zr["zone"])
            self.assertTrue(z02_rep["ok"])
            self.assertEqual(z02_rep["added"], 6)
            arr = np.asarray(Image.open(out_png).convert("RGB"))
            self.assertGreater(float(arr.std()), 5.0)


if __name__ == "__main__":
    unittest.main()
