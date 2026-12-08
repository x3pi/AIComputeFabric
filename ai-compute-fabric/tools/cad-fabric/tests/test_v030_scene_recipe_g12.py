"""Phase A (0.30): typology scene recipes (data layer) + G12 scene composition / scene colour gate."""
import json
import os
import tempfile
import unittest

from PIL import Image

from cadfabric.arch import lib_store
from cadfabric.arch.archviz import director, qa

CHECKS = {"enforce": "fail", "frame": {"01_": {"building": {"min_warn": 0.30, "min_fail": 0.20},
                                                "road": {"max_warn": 0.15, "max_fail": 0.25}}}}


def _frame(building, road, sky):
    return {"fractions": {"sky": sky, "road": road, "building": building}, "classes": ["sky", "road", "building"],
            "grid_rows": ["000", "222", "111"]}


class RecipeLayer(unittest.TestCase):
    def test_typology_recipe_reaches_both_rule_sets(self):
        av = director.load_archviz_rules({"typology_id": "fnb_shophouse"})
        ids = [z["zone_id"] for z in av["scene_checks"]["color_zones"]]
        self.assertIn("CURTAIN", ids)
        self.assertEqual(director.load_archviz_rules({"typology_id": "office_tower_x"})["scene_checks"]["color_zones"], [])
        self.assertIn("sheer_curtain", lib_store.load_scene_build_rules(spec={"typology_id": "fnb_shophouse"}))

    def test_order_base_recipe_office_spec(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "scene_recipes.json"), "w", encoding="utf-8") as f:
                json.dump({"by_typology": {"fnb_shophouse": {"archviz_rules": {"scene_checks": {"enforce": "warn"}},
                                                             "scene_build_rules": {"sheer_curtain": {"open_fraction": 0.3}}}}}, f)
            spec = {"typology_id": "fnb_shophouse"}
            self.assertEqual(director.load_archviz_rules(spec, company_dir=d)["scene_checks"]["enforce"], "warn")
            self.assertEqual(lib_store.load_scene_build_rules(d, spec)["sheer_curtain"]["open_fraction"], 0.3)
            # office archviz_rules beats the recipe, the project spec beats everything
            with open(os.path.join(d, "archviz_rules.json"), "w", encoding="utf-8") as f:
                json.dump({"scene_checks": {"enforce": "fail"}}, f)
            self.assertEqual(director.load_archviz_rules(spec, company_dir=d)["scene_checks"]["enforce"], "fail")
            spec2 = dict(spec, archviz_overrides={"scene_checks": {"enforce": "warn"}},
                         scene_overrides={"sheer_curtain": {"open_fraction": 0.9}})
            self.assertEqual(director.load_archviz_rules(spec2, company_dir=d)["scene_checks"]["enforce"], "warn")
            self.assertEqual(lib_store.load_scene_build_rules(d, spec2)["sheer_curtain"]["open_fraction"], 0.9)


class G12(unittest.TestCase):
    def test_frame_limits(self):
        g = qa.evaluate_g12_scene({"01_f.png": _frame(0.40, 0.10, 0.50)}, [], CHECKS)
        self.assertEqual(g["status"], "PASS")
        g = qa.evaluate_g12_scene({"01_f.png": _frame(0.25, 0.10, 0.65)}, [], CHECKS)
        self.assertEqual(g["status"], "PASS")
        self.assertTrue(any("frame_building" in w for w in g["warnings"]))
        g = qa.evaluate_g12_scene({"01_f.png": _frame(0.15, 0.30, 0.55)}, [], CHECKS)
        self.assertEqual(g["status"], "FAIL")
        self.assertEqual(sorted(i.split(":")[0] for i in g["issues"]), ["frame_building", "frame_road"])

    def test_only_matching_shot_is_judged(self):
        g = qa.evaluate_g12_scene({"05_in.png": _frame(0.0, 0.9, 0.1)}, [], CHECKS)
        self.assertEqual(g["status"], "UNKNOWN")

    def test_scene_colour_fail_and_enforce_warn(self):
        rows = [{"zone_id": "CHAIRS", "shot": "05_in.png", "status": "FAIL", "delta_c": 27.2}]
        self.assertEqual(qa.evaluate_g12_scene({}, rows, CHECKS)["status"], "FAIL")
        g = qa.evaluate_g12_scene({}, rows, dict(CHECKS, enforce="warn"))
        self.assertEqual(g["status"], "PASS")
        self.assertIn("enforce=warn", g["summary"])

    def test_evidence_class_map(self):
        with tempfile.TemporaryDirectory() as d:
            Image.new("RGB", (30, 30), (200, 200, 200)).save(os.path.join(d, "01_f.png"))
            g = qa.evaluate_g12_scene({"01_f.png": _frame(0.4, 0.1, 0.5)}, [], CHECKS, d, d)
            ev = [r["evidence_png"] for r in g["frame"] if r.get("evidence_png")]
            self.assertTrue(ev and os.path.isfile(ev[0]))

    def test_dark_but_right_hue_warns(self):
        with tempfile.TemporaryDirectory() as d:
            Image.new("RGB", (20, 20), (60, 40, 20)).save(os.path.join(d, "05_in.png"))
            z = {"zone_id": "CH", "albedo_hex": "#3C2814", "points_uv": [[0.5, 0.5]] * 5, "source": "scene"}
            pc = {"min_samples": 4}
            self.assertEqual(qa.measure_paint_fidelity({"05_in.png": [z]}, d, pc)[0]["status"], "PASS")
            r = qa.measure_paint_fidelity({"05_in.png": [dict(z, albedo_hex="#C99B66", delta_c_warn=40, delta_c_fail=50,
                                                               lightness_min_warn=-25)]}, d, pc)[0]
            self.assertEqual(r["status"], "WARN")
            self.assertEqual(r["source"], "scene")


if __name__ == "__main__":
    unittest.main()
