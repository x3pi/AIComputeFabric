"""12-08 material fixes: drawn-open sheer curtain (data), wood zone measured with its own tolerance, wicker/teak assets."""
import ast
import json
import os
import tempfile
import unittest

from PIL import Image

from cadfabric.arch.archviz import qa, registry

SRC = os.path.join(os.path.dirname(__file__), "..", "src", "cadfabric")
LIB = os.path.join(SRC, "arch_libraries", "norms_materials")


def _json(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _load_fn(path, name):
    tree = ast.parse(open(path, encoding="utf-8").read())
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    ns = {}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), path, "exec"), ns)
    return ns[name]


runs = _load_fn(os.path.join(SRC, "arch", "blender_arch.py"), "curtain_pleat_runs")


class CurtainRuns(unittest.TestCase):
    def test_closed_covers_whole_span(self):
        self.assertEqual(runs(0.0, 4.0, {"open_fraction": 0}), [(0.0, 4.0, 0.08)])

    def test_drawn_open_leaves_centre_clear(self):
        r = runs(0.0, 4.0, {"open_fraction": 0.6, "stack": "both_sides", "stacked_pitch_m": 0.05})
        self.assertEqual(len(r), 2)
        (a0, b0, p0), (a1, b1, p1) = r
        self.assertAlmostEqual(b0 - a0, 0.8)
        self.assertAlmostEqual(b1 - a1, 0.8)
        self.assertEqual((a0, b1, p0), (0.0, 4.0, 0.05))
        self.assertGreater(a1 - b0, 2.3)  # 60 % of the glass is clear in the middle

    def test_one_side_and_min_stack(self):
        self.assertEqual(runs(0.0, 4.0, {"open_fraction": 0.75, "stack": "right"}), [(3.0, 4.0, 0.05)])
        (a, b, _), = runs(0.0, 1.0, {"open_fraction": 0.95, "stack": "left", "min_stack_m": 0.2})
        self.assertAlmostEqual(b - a, 0.2)

    def test_library_default_is_drawn_open(self):
        rules = _json(os.path.join(LIB, "scene_build_rules.json"))
        self.assertGreater(rules["sheer_curtain"]["open_fraction"], 0.0)


class WoodZone(unittest.TestCase):
    PC = {"min_samples": 4, "delta_c_warn": 6.0, "delta_c_fail": 12.0}

    def test_zone_tolerance_overrides_paint_default(self):
        with tempfile.TemporaryDirectory() as d:
            Image.new("RGB", (20, 20), (161, 111, 62)).save(os.path.join(d, "01_f.png"))  # rendered teak #A16F3E
            pts = [[0.5, 0.5]] * 5
            # design #C99B66: ΔC ≈ 4.0 -> PASS either way; push design hue so ΔC lands between 6 and 8
            z = {"zone_id": "W", "albedo_hex": "#C9A070", "points_uv": pts}
            plain = qa.measure_paint_fidelity({"01_f.png": [z]}, d, self.PC)[0]
            wide = qa.measure_paint_fidelity({"01_f.png": [dict(z, delta_c_warn=12.0, delta_c_fail=20.0)]}, d, self.PC)[0]
        self.assertGreater(plain["delta_c"], 6.0)
        self.assertLess(plain["delta_c"], 12.0)
        self.assertEqual(plain["status"], "WARN")
        self.assertEqual(wide["status"], "PASS")
        with tempfile.TemporaryDirectory() as d:
            Image.new("RGB", (20, 20), (161, 111, 62)).save(os.path.join(d, "01_f.png"))
            strict = qa.measure_paint_fidelity({"01_f.png": [dict(z, delta_c_fail=6.5)]}, d, self.PC)[0]
        self.assertEqual(strict["status"], "FAIL")

    def test_library_wood_zone_is_measured(self):
        rules = _json(os.path.join(LIB, "archviz_rules.json"))
        z = next(z for z in rules["cladding"]["default_zones"] if z["zone_id"] == "EXT_WOOD")
        self.assertTrue(z["measure_color"])
        self.assertEqual(z["albedo_from_palette"], "wood_hex")
        self.assertIn("AccentWood", rules["material_aliases"]["honey_oak"])
        self.assertIn("SheerWhiteVoile", rules["glass_overrides"])


class Assets(unittest.TestCase):
    def test_wicker_and_teak_mapped(self):
        by = {a["asset_id"]: a for a in registry.CURATED_CC0_CATALOG}
        self.assertEqual(by["pbr_acg_wicker_natural"]["target_materials"], ["cane_natural"])
        self.assertEqual(by["pbr_acg_wood_teak"]["target_materials"], ["honey_oak", "oak_timber"])
        owners = [a["asset_id"] for a in registry.CURATED_CC0_CATALOG for t in a.get("target_materials") or [] if t in ("cane_natural", "honey_oak", "oak_timber")]
        self.assertEqual(sorted(owners), ["pbr_acg_wicker_natural", "pbr_acg_wood_teak", "pbr_acg_wood_teak"])  # one owner per key


if __name__ == "__main__":
    unittest.main()
