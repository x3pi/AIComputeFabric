"""Phase C (0.30): data knobs (camera framing, material recolour), G12 badness, scene tuner, approval patch."""
import ast
import json
import os
import tempfile
import unittest

from cadfabric.arch import spec_schema
from cadfabric.arch.archviz import director, qa, tuner

SRC = os.path.join(os.path.dirname(__file__), "..", "src", "cadfabric", "arch")


def _load_fns(path, names, ns=None):
    tree = ast.parse(open(path, encoding="utf-8").read())
    body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    ns = dict(ns or {})
    exec(compile(ast.Module(body=body, type_ignores=[]), path, "exec"), ns)
    return ns


CAM = _load_fns(os.path.join(SRC, "blender_arch.py"), {"elevation_camera_distance", "baseline_ab_cameras"})
MAT = _load_fns(os.path.join(SRC, "archviz", "blender_archviz.py"), {"material_override_targets", "_base_mat_name"})


class Camera(unittest.TestCase):
    def test_legacy_rule_is_the_default(self):
        legacy = CAM["baseline_ab_cameras"](5.0, 17.0, 14.0, 0.0, 24.64)["01"]
        data = CAM["baseline_ab_cameras"](5.0, 17.0, 14.0, 0.0, 999.0, {"elevation_01": {"lens": 46.0}})["01"]
        self.assertAlmostEqual(legacy["loc"][1], -24.64)
        self.assertAlmostEqual(data["loc"][1], -24.64, places=2)  # same distance from the data defaults
        self.assertAlmostEqual(legacy["shift_y"], data["shift_y"], places=6)

    def test_fill_height_brings_the_camera_closer(self):
        far = CAM["elevation_camera_distance"](5.0, 14.0, {"lens": 46.0, "res": [1200, 1720], "fill_height": 0.6})
        near = CAM["elevation_camera_distance"](5.0, 14.0, {"lens": 46.0, "res": [1200, 1720], "fill_height": 0.85})
        self.assertAlmostEqual(near, 14.0 * 46.0 / (0.85 * 36.0), places=3)
        self.assertLess(near, far)
        # a wide building is limited by width, not height
        wide = CAM["elevation_camera_distance"](30.0, 14.0, {"lens": 46.0, "res": [1200, 1720], "fill_height": 0.85, "fill_width_max": 0.9})
        self.assertAlmostEqual(wide, 30.0 * 46.0 / (0.9 * 36.0 * 1200 / 1720), places=3)


class Recolour(unittest.TestCase):
    def test_exact_and_substring_keys(self):
        rules = {"material_color_overrides": {"SidewalkStone": {"saturation": 0.4}, "*chair*": {"value": 2.0}, "_note": "x"}}
        got = MAT["material_override_targets"](["SidewalkStone", "gallinera_chair", "Chair_Wood", "WallPrimary"], rules)
        self.assertEqual(sorted(got), ["Chair_Wood", "SidewalkStone", "gallinera_chair"])
        self.assertEqual(got["gallinera_chair"], {"value": 2.0})

    def test_blender_copies_follow_the_rule(self):
        rules = {"material_color_overrides": {"ClearArchGlass": {"value": 0.5}, "ClearArchGlass.002": {"value": 0.7}}}
        got = MAT["material_override_targets"](["ClearArchGlass.001", "ClearArchGlass.002", "ClearArchGlassX", "ClearArchGlass.01"], rules)
        self.assertEqual(got, {"ClearArchGlass.001": {"value": 0.5}, "ClearArchGlass.002": {"value": 0.7}})


class Badness(unittest.TestCase):
    def test_frame_and_colour(self):
        self.assertEqual(qa.g12_item_badness({"class": "sky", "share": 0.56, "limits": {"max_warn": 0.45}}), 11.0)
        self.assertEqual(qa.g12_item_badness({"class": "building", "share": 0.40, "limits": {"min_warn": 0.30}}), 0.0)
        self.assertEqual(qa.g12_item_badness({"zone_id": "Z", "delta_c": 9.0, "delta_c_warn": 6.0, "delta_l": 14.0,
                                              "lightness_max_warn": 8.0}), 9.0)
        self.assertEqual(qa.g12_item_badness({"zone_id": "Z", "delta_c": None}), 10.0)

    def test_washed_out_zone_warns(self):
        import PIL.Image as Image
        with tempfile.TemporaryDirectory() as d:
            Image.new("RGB", (10, 10), (240, 235, 228)).save(os.path.join(d, "01_f.png"))
            z = {"zone_id": "SW", "albedo_hex": "#BDB9B2", "points_uv": [[0.5, 0.5]] * 5, "lightness_max_warn": 8.0}
            r = qa.measure_paint_fidelity({"01_f.png": [z]}, d, {"min_samples": 4})[0]
        self.assertEqual(r["status"], "WARN")
        self.assertEqual(r["lightness_max_warn"], 8.0)


def _fake_result(sidewalk_dc, sky_share, curtain_dc=4.0):
    return {"scene_g12": {
        "frame": [{"shot": "01_f.png", "class": "sky", "share": sky_share, "limits": {"max_warn": 0.45}}],
        "scene_colors": [{"shot": "01_f.png", "zone_id": "SIDEWALK", "albedo_hex": "#BDB9B2", "delta_c": sidewalk_dc, "delta_c_warn": 6.0, "delta_l": 0.0},
                         {"shot": "01_f.png", "zone_id": "CURTAIN", "albedo_hex": "#EEEAE2", "delta_c": curtain_dc, "delta_c_warn": 6.0, "delta_l": 0.0}]}}


class Tuner(unittest.TestCase):
    def _project(self, d):
        os.makedirs(os.path.join(d, "revisions", "rev1"))
        with open(os.path.join(d, "revisions", "rev1", "design_spec.json"), "w", encoding="utf-8") as f:
            json.dump({"typology_id": "fnb_shophouse", "palette": {"wood_hex": "#C99B66"},
                       "archviz_overrides": {"scene_tuning": {"issues": {
                           "scene_color:SIDEWALK": {"candidates": [{"sw": "a"}, {"sw": "b", "c": "{albedo_hex}"}, {"sw": "c"}]},
                           "frame_sky": {"candidates": [{"sky": "s"}, {"sky": "t"}]}}, "max_candidates_per_issue": 5}}}, f)

    def test_picks_best_non_regressing_candidate(self):
        seen = []

        def runner(ovr):
            seen.append(ovr)
            sw = {"a": 9.0, "b": 6.5, "c": 7.0}.get(ovr.get("sw"), 12.0)
            sky = {"s": 0.50, "t": 0.40}.get(ovr.get("sky"), 0.56)
            # 'b' is best on the sidewalk but breaks the curtain; 't' fixes the sky but breaks the sidewalk
            cur = 9.0 if ovr.get("sw") == "b" else 4.0
            if ovr.get("sky") == "t":
                sw = 14.0
            return _fake_result(sw, sky, cur)
        with tempfile.TemporaryDirectory() as d:
            self._project(d)
            prop = tuner.tune_scene(d, "rev1", runner=runner, log=lambda m: None)
            self.assertTrue(os.path.isfile(os.path.join(d, "revisions", "rev1", "archviz", "tuning", "proposal.json")))
        self.assertEqual({k: prop["accepted_override"].get(k) for k in ("sw", "sky")}, {"sw": "c", "sky": "s"})
        self.assertTrue(prop["log"][0]["item"].startswith("frame_sky"))  # worst item (badness 11) is tuned first
        sky = next(r for r in prop["log"] if r["item"].startswith("frame_sky"))
        self.assertEqual(sky["accepted_candidate"], 0)  # 't' is better on sky but regresses the accepted sidewalk
        side = next(r for r in prop["log"] if r["item"].startswith("scene_color:SIDEWALK"))
        self.assertEqual(side["accepted_candidate"], 2)
        self.assertIn("scene_color:CURTAIN@01_f.png", next(t for t in side["trials"] if t["candidate"] == 1)["regressions"])
        self.assertTrue(any(o.get("c") == "#BDB9B2" for o in seen))  # {albedo_hex} substituted
        self.assertLess(prop["total_badness_after"], prop["total_badness_before"])
        self.assertEqual(prop["status"], "PENDING_APPROVAL")

    def test_no_improvement_means_no_change(self):
        with tempfile.TemporaryDirectory() as d:
            self._project(d)
            prop = tuner.tune_scene(d, "rev1", runner=lambda o: _fake_result(12.0, 0.56), log=lambda m: None)
        self.assertEqual(prop["accepted_override"], {})
        self.assertEqual(prop["status"], "NO_CHANGE")


class Approval(unittest.TestCase):
    def test_patch_splits_layers_and_spec_merges(self):
        prop = {"accepted_override": {"glass_overrides": {"V": {"alpha": 0.6}}, "scene_build_rules": {"cameras": {"elevation_01": {"fill_height": 0.8}}}},
                "total_badness_before": 30, "total_badness_after": 5}
        patch = tuner.approval_patch(prop)
        op = patch["operations"][0]
        self.assertEqual(op["op"], "merge_render_overrides")
        self.assertEqual(op["scene_overrides"], {"cameras": {"elevation_01": {"fill_height": 0.8}}})
        self.assertNotIn("scene_build_rules", op["archviz_overrides"])
        base = {"archviz_overrides": {"glass_overrides": {"V": {"base_hex": "#FFF"}}}}
        out = spec_schema.apply_spec_patch(base, {"operations": [op]}) if hasattr(spec_schema, "apply_spec_patch") else None
        if out is not None:
            self.assertEqual(out["archviz_overrides"]["glass_overrides"]["V"], {"base_hex": "#FFF", "alpha": 0.6})
            self.assertEqual(out["scene_overrides"]["cameras"]["elevation_01"]["fill_height"], 0.8)
            # the merged spec overrides reach both rule loaders
            self.assertEqual(director.load_archviz_rules(out)["glass_overrides"]["V"]["alpha"], 0.6)


if __name__ == "__main__":
    unittest.main()
