"""Phase D (0.30): parametric scene kit (woven pendant, sign awning), street dressing from approved assets,
asset gap register for the handover, parent-revision BEFORE source."""
import ast
import json
import math
import os
import tempfile
import types
import unittest

from cadfabric.arch import lib_store, nl_planner
from cadfabric.arch.archviz import director, pipeline

_BA = os.path.join(os.path.dirname(__file__), "..", "src", "cadfabric", "arch", "blender_arch.py")


def _pure_from_blender_arch(*names):
    """blender_arch imports bpy/bmesh; lift only the pure top-level defs/constants we test."""
    tree = ast.parse(open(_BA, encoding="utf-8").read())
    keep = [n for n in tree.body if (isinstance(n, ast.FunctionDef) and n.name in names)
            or (isinstance(n, ast.Assign) and any(getattr(t, "id", None) in names for t in n.targets))]
    ns = {"math": math}
    exec(compile(ast.Module(body=keep, type_ignores=[]), _BA, "exec"), ns)
    return types.SimpleNamespace(**{k: ns[k] for k in names})


blender_arch = _pure_from_blender_arch("lathe_weave", "sign_awning_boxes", "_DEFAULT_PENDANT_SHAPE", "pack_planter_band",
                                      "group_names_by_regex", "preset_light_location", "sky_gradient_stops",
                                      "townhouse_kit_boxes", "lane_dash_boxes")

PROFILE = [[0.0, 0.05], [0.1, 0.2], [0.3, 0.1]]


def _reg(aid, category, dims=None):
    return {"asset_id": aid, "revision": 1, "provider": "polyhaven", "provider_id": aid, "kind": "model_3d",
            "category": category, "tags": [], "entry_file": f"/tmp/{aid}.gltf", "sha256": "c" * 64, "license_id": "CC0-1.0",
            "commercial_render": True, "redistribute_model": True, "review_status": "APPROVED",
            "meta": {"dimensions_mm": dims} if dims else {}}


def _shop_spec(**extra):
    prog = {"project_name": "Quán", "building_type": "fnb_shophouse", "width_mm": 5000, "depth_mm": 18000, "floors": 3}
    prog.update(extra)
    return nl_planner.compile_building_program_to_spec(prog)


class WovenPendant(unittest.TestCase):
    def test_solid_lathe_counts_and_profile(self):
        v, f = blender_arch.lathe_weave(PROFILE, segments=12, rings=6, solid=True)
        self.assertEqual(len(v), 7 * 12)
        self.assertEqual(len(f), 6 * 12)
        top = [p for p in v if abs(p[2]) < 1e-9]
        bot = [p for p in v if abs(p[2] + 0.3) < 1e-9]
        self.assertAlmostEqual(max((x * x + y * y) ** 0.5 for x, y, _ in top), 0.05, places=6)
        self.assertAlmostEqual(max((x * x + y * y) ** 0.5 for x, y, _ in bot), 0.10, places=6)
        mid = [p for p in v if abs(p[2] + 0.1) < 1e-9]           # ring 2 lands exactly on the 0.1 m profile knot
        self.assertAlmostEqual(max((x * x + y * y) ** 0.5 for x, y, _ in mid), 0.20, places=6)
        self.assertTrue(all(p[2] <= 0 for p in v))
        # every quad spans one ring and the next (columns wrap around the seam)
        for q in f:
            self.assertEqual(q[0] // 12, q[1] // 12)
            self.assertEqual(q[3] // 12, q[0] // 12 + 1)

    def test_open_weave_keeps_bands_and_ribs_only(self):
        v, f = blender_arch.lathe_weave(PROFILE, segments=12, rings=6, band_every=2, rib_every=3)
        # bands: rings 0,2,4 -> 3*12 quads; ribs on columns 0,3,6,9 in the other 3 rings -> 3*4
        self.assertEqual(len(f), 3 * 12 + 3 * 4)
        self.assertLess(len(f), 6 * 12)
        self.assertTrue(all(max(q) < len(v) for q in f))

    def test_scale_shrinks_liner(self):
        v, _ = blender_arch.lathe_weave(PROFILE, segments=8, rings=6, scale=0.5, solid=True)
        self.assertAlmostEqual(max((x * x + y * y) ** 0.5 for x, y, _ in v), 0.1, places=6)

    def test_shape_is_data(self):
        shape = lib_store.load_scene_build_rules(spec={"typology_id": "fnb_shophouse"})["pendants"]["shape"]
        self.assertEqual(shape["profile"], blender_arch._DEFAULT_PENDANT_SHAPE["profile"])


class SignAwning(unittest.TestCase):
    AW = {"depth_m": 0.6, "drop_m": 0.06, "slat_w_m": 0.05, "slat_gap_m": 0.05, "slat_t_m": 0.03, "tilt_deg": 0.0,
          "beam_h_m": 0.1, "beam_w_m": 0.06, "brackets": 3}

    def test_slats_inside_span_below_sign_and_out_from_facade(self):
        slats, frame = blender_arch.sign_awning_boxes(0.0, 5.0, -0.5, 3.0, self.AW)
        self.assertEqual(len(slats), int((5.0 - 0.1) // 0.1))
        for (a, b) in slats + frame:
            self.assertGreaterEqual(a[0], 0.0 - 1e-9)
            self.assertLessEqual(b[0], 5.0 + 1e-9)
            self.assertLessEqual(b[2], 3.0 - 0.06 + 1e-9)       # hangs under the sign by drop_m
            self.assertLessEqual(b[1], -0.5 + 1e-9)             # never pokes into the facade
            self.assertTrue(a[0] < b[0] and a[1] < b[1] and a[2] < b[2])
        self.assertAlmostEqual(min(a[1] for a, _ in slats), -1.1, places=6)
        self.assertEqual(len(frame), 2 + 3)

    def test_tilt_drops_outer_edge(self):
        flat, f0 = blender_arch.sign_awning_boxes(0.0, 5.0, 0.0, 3.0, self.AW)
        tilt, f1 = blender_arch.sign_awning_boxes(0.0, 5.0, 0.0, 3.0, dict(self.AW, tilt_deg=10.0))
        self.assertLess(f1[1][1][2], f0[1][1][2])               # fascia lower
        self.assertAlmostEqual(f1[0][1][2], f0[0][1][2])        # ledger at the wall unchanged

    def test_recipe_enables_only_for_shophouse(self):
        self.assertFalse(lib_store.load_scene_build_rules(spec={"typology_id": "office_x"})["sign_awning"]["enabled"])
        self.assertTrue(lib_store.load_scene_build_rules(spec={"typology_id": "fnb_shophouse"})["sign_awning"]["enabled"])


class StreetDressing(unittest.TestCase):
    def test_slots_outside_frontage(self):
        s = director.street_dressing_slots(5.0, {"from_facade_m": 5.0, "margin_m": 1.0, "pitch_m": 6.0, "per_side": 2})
        self.assertEqual(s, [(-1.0, -5.0), (-7.0, -5.0), (6.0, -5.0), (12.0, -5.0)])
        self.assertEqual(director.street_dressing_slots(5.0, {"sides": ["right"], "margin_m": 0.5}), [(5.5, -5.0)])

    def test_placed_from_approved_assets_only_and_height_from_data(self):
        spec = _shop_spec()
        reg = {"mod_lamp": _reg("mod_lamp", "context.street_lamp", [700, 400, 3870])}
        man = director.compose_archviz_scene_manifest(spec, reg, seed=2)
        ctx = [p for p in man["placements"] if p["object_id"].startswith("AVZ_CTX_")]
        self.assertTrue(ctx and all(p["asset_id"] == "mod_lamp" and p["role"] == "CONTEXT_ASSUMED" for p in ctx))
        self.assertTrue(all(p["location_m"][0] < 0 or p["location_m"][0] > 5.0 for p in ctx))
        self.assertFalse(any("Tree" in p["object_id"] for p in ctx))  # no approved tree -> nothing faked
        rules = director.load_archviz_rules(spec)
        items = [dict(it, height_m=3.5, height_jitter=[1.0, 1.0]) for it in rules["street_dressing"]["items"]]
        spec2 = dict(spec, archviz_overrides={"street_dressing": {"items": items}})
        man2 = director.compose_archviz_scene_manifest(spec2, reg, seed=2)
        self.assertTrue(all(p["target_height_m"] == 3.5 for p in man2["placements"] if p["object_id"].startswith("AVZ_CTX_")))

    def test_style_exclusion_and_gap(self):
        spec = _shop_spec()
        reg = {"mod_lamp": dict(_reg("mod_lamp", "context.street_lamp", [700, 400, 3870]), tags=["street", "classic_european"])}
        man = director.compose_archviz_scene_manifest(spec, reg, seed=2)
        self.assertFalse([p for p in man["placements"] if p["object_id"].startswith("AVZ_CTX_")])
        self.assertIn("context.street_lamp", director.asset_gap_register(reg, director.load_archviz_rules(spec))["blocked"])
        spec2 = dict(spec, archviz_overrides={"street_dressing": {"exclude_tags": []}})
        man2 = director.compose_archviz_scene_manifest(spec2, reg, seed=2)
        self.assertTrue([p for p in man2["placements"] if p["object_id"].startswith("AVZ_CTX_Lamp")])
        self.assertNotIn("context.street_lamp", director.asset_gap_register(reg, director.load_archviz_rules(spec2))["blocked"])

    def test_off_outside_recipe(self):
        spec = dict(_shop_spec(), typology_id="office_x")
        reg = {"mod_lamp": _reg("mod_lamp", "context.street_lamp", [700, 400, 3870])}
        man = director.compose_archviz_scene_manifest(spec, reg, seed=2)
        self.assertFalse([p for p in man["placements"] if p["object_id"].startswith("AVZ_CTX_")])


class PlanterBand(unittest.TestCase):
    VAR = [{"key": "a", "w": 0.9, "d": 1.14, "h": 0.5}, {"key": "b", "w": 0.76, "d": 0.57, "h": 0.47},
           {"key": "c", "w": 0.6, "d": 0.66, "h": 0.36}, {"key": "tiny", "w": 0.3, "d": 0.3, "h": 0.14}]
    RULE = {"min_h_m": 0.25, "max_overhang_ratio": 1.6, "overlap": 0.5, "max_rows": 3, "scale_jitter": [1.0, 1.0], "yaw_jitter_deg": 0}

    def test_eligibility_height_and_overhang(self):
        plan = blender_arch.pack_planter_band(5.0, 0.44, self.VAR, self.RULE)
        keys = {p["key"] for p in plan}
        self.assertNotIn("tiny", keys)                      # below min_h_m
        self.assertNotIn("a", keys)                         # short side 0.9 > 0.44 * 1.6
        self.assertTrue(keys <= {"b", "c"} and keys)
        self.assertEqual(blender_arch.pack_planter_band(5.0, 0.2, self.VAR, self.RULE), [])

    def test_tall_plants_capped_by_the_planter_height(self):
        var = self.VAR + [{"key": "tall", "w": 0.5, "d": 0.6, "h": 1.9}]
        rule = dict(self.RULE, max_height_ratio=1.4)
        self.assertIn("tall", {p["key"] for p in blender_arch.pack_planter_band(5.0, 0.44, var, rule, slot_h=1.67)})   # 1.9 <= 2.34
        self.assertNotIn("tall", {p["key"] for p in blender_arch.pack_planter_band(5.0, 0.44, var, rule, slot_h=0.81)})  # 1.9 > 1.13
        self.assertIn("tall", {p["key"] for p in blender_arch.pack_planter_band(5.0, 0.44, var, self.RULE, slot_h=0.81)})  # no rule: no cap

    def test_covers_band_without_gaps_and_inside(self):
        plan = blender_arch.pack_planter_band(5.0, 0.44, self.VAR, self.RULE)
        size = {"b": 0.76, "c": 0.66}
        iv = sorted((p["along"] - size[p["key"]] / 2, p["along"] + size[p["key"]] / 2) for p in plan)
        self.assertLessEqual(iv[0][0], -2.5 + 1e-6)
        self.assertGreaterEqual(iv[-1][1], 2.5 - 0.4)
        for (a0, a1), (b0, b1) in zip(iv, iv[1:]):
            self.assertLess(b0, a1)                          # overlap 0.5 -> neighbours overlap, no gap
        self.assertTrue(all(-2.5 <= p["along"] <= 2.5 for p in plan))
        # long side along the band: b (w 0.76 > d 0.57) keeps yaw 0/180, c (w < d) turns 90/270
        for p in plan:
            self.assertEqual(p["yaw_deg"] % 180, 0.0 if p["key"] == "b" else 90.0)

    def test_rows_and_determinism(self):
        deep = blender_arch.pack_planter_band(4.0, 1.67, self.VAR, self.RULE)
        self.assertEqual(len({p["across"] for p in deep}), 2)          # 1.67 / mean short side 0.69 -> 2 rows
        self.assertEqual(len({p["across"] for p in blender_arch.pack_planter_band(4.0, 2.2, self.VAR, self.RULE)}), 3)
        self.assertEqual(len({p["across"] for p in blender_arch.pack_planter_band(4.0, 9.0, self.VAR, self.RULE)}), 3)  # max_rows
        self.assertEqual(len({p["across"] for p in blender_arch.pack_planter_band(4.0, 0.44, self.VAR, self.RULE)}), 1)
        self.assertEqual(deep, blender_arch.pack_planter_band(4.0, 1.67, self.VAR, self.RULE))
        self.assertNotEqual(deep, blender_arch.pack_planter_band(4.0, 1.67, self.VAR, self.RULE, seed=99))

    def test_rule_is_data(self):
        r = director.load_archviz_rules({"typology_id": "fnb_shophouse"})["placeholders"]["by_category"]["vegetation"]
        self.assertEqual(r["slot_overrides"]["planter_band"]["fill"], "band")
        cats = director.placeholder_candidates({"p": dict(_reg("p", "vegetation.planter_band", [2806, 1801, 507]), meta={"dimensions_mm": [2806, 1801, 507], "variants": "objects"})}, {"placeholders": {"by_category": r and {"vegetation": r}}})
        self.assertEqual(cats["vegetation"][0]["variants"], "objects")


class PresetLightsAndSky(unittest.TestCase):
    def test_group_by_regex_prefix(self):
        g = blender_arch.group_names_by_regex(["AVZ_CTX_Lamp_0_0", "AVZ_CTX_Lamp_0_1", "AVZ_CTX_Lamp_1_0", "X_AVZ_CTX_Lamp_2"], r"AVZ_CTX_Lamp_\d+")
        self.assertEqual(g, {"AVZ_CTX_Lamp_0": ["AVZ_CTX_Lamp_0_0", "AVZ_CTX_Lamp_0_1"], "AVZ_CTX_Lamp_1": ["AVZ_CTX_Lamp_1_0"]})

    def test_anchor(self):
        bmin, bmax = (0.0, -1.0, 2.0), (4.0, 0.0, 3.0)
        self.assertEqual(blender_arch.preset_light_location(bmin, bmax, {"anchor": "top", "offset_m": [0, 0, -0.5]}), (2.0, -0.5, 2.5))
        self.assertEqual(blender_arch.preset_light_location(bmin, bmax, {"anchor": "front_bottom", "offset_m": [0, -0.4, 0]}), (2.0, -1.4, 2.0))
        self.assertEqual(blender_arch.preset_light_location(bmin, bmax, {"anchor": "centre"}), (2.0, -0.5, 2.5))

    def test_gradient_stops_sorted_and_mapped(self):
        st = blender_arch.sky_gradient_stops([[1.0, "#000001"], [-1.0, "#000000"], [0.0, "#000002"], [2.0, "#000003"]])
        self.assertEqual(st, [(0.0, "#000000"), (0.5, "#000002"), (1.0, "#000001"), (1.0, "#000003")])

    def test_blue_hour_preset_is_gradient_with_lights(self):
        bh = director.load_archviz_rules({})["lighting"]["presets"]["blue_hour"]
        self.assertEqual(bh["world"], "gradient")
        self.assertTrue(bh["sky_gradient"] and bh["preset_lights"])


class GapRegister(unittest.TestCase):
    RULES = {"mvp_coverage": {"required_categories": {"people.": 2, "hdri_sky": 1}},
             "street_dressing": {"enabled": True, "items": [{"category": "context.street_tree"}, {"category": "context.street_lamp"}]},
             "asset_gaps": {"by_category": {"context.street_tree": {"need": "cây glTF", "tried": "quá nặng"},
                                            "vehicle.motorbike": {"impact": "thiếu xe"}}}}

    def test_union_of_coverage_rules_and_notes(self):
        reg = {"sky": dict(_reg("sky", "hdri_sky"), kind="hdri_sky"), "lamp": _reg("lamp", "context.street_lamp")}
        g = director.asset_gap_register(reg, self.RULES)
        self.assertEqual(g["blocked"], ["people.", "context.street_tree", "vehicle.motorbike"])
        tree = [r for r in g["rows"] if r["category"] == "context.street_tree"][0]
        self.assertEqual((tree["source"], tree["need"], tree["tried"]), ("street_dressing", "cây glTF", "quá nặng"))
        md = director.asset_gap_markdown(g, "P", "rev1")
        self.assertIn("`context.street_tree`", md)
        self.assertIn("quá nặng", md)

    def test_present_asset_clears_gap(self):
        reg = {"t": _reg("t", "context.street_tree"), "m": _reg("m", "vehicle.motorbike"),
               "p1": _reg("p1", "people.adult"), "p2": _reg("p2", "people.child"), "lamp": _reg("lamp", "context.street_lamp"), "sky": dict(_reg("sky", "hdri_sky"), kind="hdri_sky")}
        g = director.asset_gap_register(reg, self.RULES)
        self.assertEqual(g["rows"], [])
        self.assertIn("Không thiếu", director.asset_gap_markdown(g))

    def test_partial_counts(self):
        reg = {"p1": _reg("p1", "people.adult")}
        g = director.asset_gap_register(reg, {"mvp_coverage": {"required_categories": {"people.": 2}}})
        self.assertEqual([(r["status"], r["approved"]) for r in g["rows"]], [("PARTIAL", 1)])
        self.assertEqual(g["blocked"], [])


class ParentRevision(unittest.TestCase):
    def test_from_revision_log(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(pipeline.parent_revision(d))
            with open(os.path.join(d, "revision_log.json"), "w", encoding="utf-8") as f:
                json.dump({"from_rev": "rev7", "to_rev": "rev8"}, f)
            self.assertEqual(pipeline.parent_revision(d), "rev7")
        self.assertIn("parent_run", director.load_archviz_rules({})["critic"]["ab_before"])




class StreetContextKit(unittest.TestCase):
    KIT = {"storey_h_m": 3.4, "slab_band_h_m": 0.22, "slab_proj_m": 0.25, "recess_m": 0.9, "side_wall_m": 0.25,
           "balcony_every": 2, "rail_heights_m": [0.35, 0.7, 1.05], "downlights": True}

    def test_townhouse_has_a_band_per_storey_recessed_glass_and_rails_on_alternate_floors(self):
        boxes = blender_arch.townhouse_kit_boxes(-5.0, 0.0, 0.6, 14.0, 13.6, self.KIT)   # 4 storeys of 3.4
        tags = [b[0] for b in boxes]
        self.assertEqual(sum(t.startswith("Band") for t in tags), 3)                     # no band on the roof line
        self.assertEqual(sum(t.startswith("Glass") for t in tags), 4)
        self.assertEqual(sorted({t.split("_")[0] for t in tags if t.startswith("Rail")}), ["Rail1", "Rail3"])
        body = next(b for b in boxes if b[0] == "Body")
        self.assertAlmostEqual(body[1][1], 0.6 + 0.9)                                      # body set back by recess
        band = next(b for b in boxes if b[0] == "Band0")
        self.assertAlmostEqual(band[1][1], 0.6 - 0.25)                                     # band projects in front
        for _t, lo, hi, _m in boxes:
            self.assertTrue(all(a < b for a, b in zip(lo, hi)), (_t, lo, hi))
            self.assertTrue(-5.0 - 1e-9 <= lo[0] and hi[0] <= 0.0 + 1e-9, _t)
        no_lights = blender_arch.townhouse_kit_boxes(-5.0, 0.0, 0.6, 14.0, 13.6, dict(self.KIT, downlights=False))
        self.assertFalse(any(b[3] == "light" for b in no_lights))

    def test_lane_dashes_follow_the_period_and_stay_on_the_road(self):
        rule = {"lines": [3.5], "dash_m": 3.0, "gap_m": 6.0, "width_m": 0.15}
        d = blender_arch.lane_dash_boxes(-16.0, 21.0, -6.65, -0.12, rule)
        xs = [lo[0] for lo, _hi in d]
        self.assertEqual(xs[1] - xs[0] if xs[0] > -16.0 else xs[2] - xs[1], 9.0)
        self.assertTrue(all(lo[0] >= -16.0 and hi[0] <= 21.0 for lo, hi in d))
        self.assertTrue(all(abs((lo[1] + hi[1]) / 2 - (-6.65 - 3.5)) < 1e-9 for lo, hi in d))
        same = blender_arch.lane_dash_boxes(-15.0, 21.0, -6.65, -0.12, rule)               # start does not slide dashes
        self.assertEqual({round(lo[0], 6) for lo, _ in same if lo[0] > -15.0}, {round(x, 6) for x in xs if x > -15.0})
        self.assertEqual(blender_arch.lane_dash_boxes(0, 10, 0, 0, dict(rule, dash_m=0)), [])
        self.assertEqual(len(blender_arch.lane_dash_boxes(0.0, 9.0, 0, 0, dict(rule, lines=[3.5, 7.0]))), 2)

    def test_fnb_recipe_turns_the_street_context_on(self):
        from cadfabric.arch import lib_store
        r = lib_store.load_scene_build_rules(spec={"typology_id": "fnb_shophouse"})
        self.assertTrue(r["context"]["adjacent_buildings"]["enabled"])
        self.assertTrue(r["context"]["adjacent_buildings"]["townhouse_kit"]["enabled"])
        self.assertEqual(r["context"]["adjacent_buildings"]["townhouse_kit"]["storey_h_m"], 3.4)   # base data kept
        self.assertTrue(r["context"]["road_markings"]["enabled"])
        self.assertFalse(r["pendants"]["second_row"]["enabled"])                               # project-level knob
        base = lib_store.load_scene_build_rules(spec={"typology_id": "townhouse"})
        self.assertFalse(base["context"]["road_markings"]["enabled"])


class DownloadCapIsData(unittest.TestCase):
    def test_cap_comes_from_rules_with_a_safe_default(self):
        from unittest import mock
        from cadfabric.arch.archviz import director, registry
        with mock.patch.object(director, "load_archviz_rules", return_value={"asset_policy": {"max_download_mb": 250}}):
            self.assertEqual(registry.max_asset_bytes(), 250 * 1024 * 1024)
        with mock.patch.object(director, "load_archviz_rules", return_value={}):
            self.assertEqual(registry.max_asset_bytes(), 80 * 1024 * 1024)
        with mock.patch.object(director, "load_archviz_rules", side_effect=OSError("no rules")):
            self.assertEqual(registry.max_asset_bytes(), 80 * 1024 * 1024)


class StreetAssetStaysUndistorted(unittest.TestCase):
    def test_height_clamped_to_scale_range(self):
        from cadfabric.arch.archviz.director import clamp_to_scale_range
        dims = [2921, 4293, 4650]
        self.assertAlmostEqual(clamp_to_scale_range(7.5, dims, [0.8, 1.25]), 5.812, places=3)
        self.assertAlmostEqual(clamp_to_scale_range(2.0, dims, [0.8, 1.25]), 3.72, places=3)
        self.assertAlmostEqual(clamp_to_scale_range(5.0, dims, [0.8, 1.25]), 5.0, places=3)
        self.assertIsNone(clamp_to_scale_range(None, dims))
        self.assertEqual(clamp_to_scale_range(7.5, None), 7.5)

    def test_rules_strip_trees_from_web_glb(self):
        from cadfabric.arch.archviz.director import load_archviz_rules
        self.assertIn("context.street_tree", load_archviz_rules({})["gates"]["glb_strip_categories"])


if __name__ == "__main__":
    unittest.main()
