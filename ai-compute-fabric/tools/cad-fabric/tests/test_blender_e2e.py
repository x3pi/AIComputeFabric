"""Headless Blender 4.x end-to-end smoke test (render + scorecard + handover ZIP)."""
import json
import os
import shutil
import tempfile
import unittest
import zipfile

from cadfabric.arch import dashboard, engine, flow_pro, nl_planner


def _find_blender():
    cand = os.path.expanduser("~/.local/bin/blender")
    if os.path.isfile(cand):
        return cand
    return shutil.which("blender")


class BlenderE2ETests(unittest.TestCase):
    def test_blender_render_scorecard_and_package(self):
        blender_exe = _find_blender()
        if not blender_exe:
            self.skipTest("Blender not installed")
        spec = nl_planner.compile_building_program_to_spec(
            {"building_type": "townhouse", "name": "blender smoke", "width_mm": 5000, "depth_mm": 15000, "floors": 2},
            project_id="BLD-TEST",
        )
        with tempfile.TemporaryDirectory() as td:
            pd = os.path.join(td, "proj")
            r1 = os.path.join(pd, "revisions", "rev1")
            os.makedirs(r1, exist_ok=True)
            for fname in ("spec.json", "design_spec.json"):
                with open(os.path.join(r1, fname), "w", encoding="utf-8") as f:
                    json.dump(spec, f, ensure_ascii=False)
            logs = []
            dashboard._step_interior(pd, "rev1", {"style": "modern_minimal"}, logs.append)
            bld = dashboard._step_build(pd, "rev1", {}, logs.append)
            self.assertTrue(bld["all_ok"], bld)
            flow_pro.step_site(pd, "rev1", {}, logs.append)
            rnd = engine.render_architectural_views(pd, rev="rev1", blender_exe=blender_exe, samples=6)
            self.assertGreaterEqual(len(rnd["renders"]), 4)
            self.assertEqual(rnd["model_consistency_issues"], [])
            for p in rnd["renders"]:
                self.assertTrue(os.path.isfile(p) and os.path.getsize(p) > 5000, p)
            sc = dashboard._step_scorecard(pd, "rev1", {}, logs.append)
            self.assertGreater(sc["overall_score_100"], 0)
            pkg = dashboard._step_package(pd, "rev1", {}, logs.append)
            self.assertTrue(os.path.isfile(pkg["zip"]))
            with zipfile.ZipFile(pkg["zip"]) as zf:
                names = set(zf.namelist())
                self.assertIn("02_Ban_Ve_AutoCAD_DXF/A02_Mat_Dung_Va_Mat_Cat_AA.dxf", names)
                self.assertIn("03_Mo_Hinh_3D_Day_Du/architecture_studio.blend", names)


if __name__ == "__main__":
    unittest.main()
