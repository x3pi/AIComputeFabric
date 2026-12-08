"""v0.29.x: style-ranked asset choice (data), street-window head rule, measured signage fit rule."""
import json
import os
import unittest

from cadfabric.arch import nl_planner
from cadfabric.arch.archviz import director

RULES = {"style_asset_preferences": {
    "avoid_weight": 2,
    "default": {"prefer_tags": [], "avoid_tags": []},
    "by_typology": {"fnb_shophouse": {"prefer_tags": ["wooden"], "avoid_tags": ["plastic"]}},
    "by_style": {"tropical_heritage_fnb": {"prefer_tags": ["tropical", "traditional"], "avoid_tags": ["leather"]}}}}
LEATHER = {"tags": ["dining chair", "leather", "modern"]}
GALLINERA = {"tags": ["wooden", "traditional", "tropical"]}
PAINTED = {"tags": ["wood", "painted"]}


class StyleRankTest(unittest.TestCase):
    def test_layers_accumulate(self):
        spec = {"typology_id": "fnb_shophouse", "interior_studio": {"style_id": "tropical_heritage_fnb"}}
        pref, avoid, w = director.style_tag_prefs(spec, RULES)
        self.assertEqual(pref, {"wooden", "tropical", "traditional"})
        self.assertEqual(avoid, {"plastic", "leather"})
        self.assertEqual(w, 2)

    def test_scores_order(self):
        prefs = director.style_tag_prefs({"typology_id": "fnb_shophouse", "interior_studio": {"style_id": "tropical_heritage_fnb"}}, RULES)
        s = {k: director.style_score(v, prefs) for k, v in (("leather", LEATHER), ("gallinera", GALLINERA), ("painted", PAINTED))}
        self.assertEqual(s, {"leather": -2, "gallinera": 3, "painted": 0})

    def test_unknown_style_is_neutral(self):
        prefs = director.style_tag_prefs({"typology_id": "office"}, RULES)
        self.assertEqual(director.style_score(LEATHER, prefs), 0)

    def test_shipped_data_prefers_traditional_over_leather_for_restaurant(self):
        rules = director.load_archviz_rules({})
        spec = {"typology_id": "fnb_shophouse", "interior_studio": {"style_id": "tropical_heritage_fnb"}}
        prefs = director.style_tag_prefs(spec, rules)
        cat = json.load(open(os.path.join(os.path.dirname(director.__file__), "..", "..", "arch_libraries", "norms_materials",
                                          "archviz_asset_catalog.json"), encoding="utf-8"))
        items = cat.get("assets") or cat.get("items")
        items = items if isinstance(items, list) else list(items.values())
        by = {x["asset_id"]: x for x in items}
        self.assertIn("leather", by["mod_dining_chair_02"]["tags"])  # upstream tag truth (was wrongly "wood")
        self.assertGreater(director.style_score(by["mod_gallinera_chair"], prefs), director.style_score(by["mod_dining_chair_02"], prefs))


class FrontWindowRuleTest(unittest.TestCase):
    def test_heights(self):
        f = nl_planner._front_window_height
        self.assertEqual(f(3600, 550), 2600)   # 3600 - 550 - 450
        self.assertEqual(f(4200, 550), 2800)   # capped by max rule
        self.assertEqual(f(3000, 550), 2050)   # never below the previous rule (h - 950)
        for h in (3000, 3300, 3600, 4200):
            self.assertLessEqual(f(h, 550) + 550 + 400, h)  # always clears a 400 mm edge beam


class SignageRuleDataTest(unittest.TestCase):
    def test_signage_rule_present_and_used(self):
        from cadfabric.arch.lib_store import load_scene_build_rules
        sg = load_scene_build_rules(spec={})["signage"]
        self.assertGreater(sg["text_width_ratio"], 0.6)
        src = open(os.path.join(os.path.dirname(nl_planner.__file__), "blender_arch.py"), encoding="utf-8").read()
        self.assertIn('sg.get("text_width_ratio"', src)
        self.assertNotIn("len(sb_txt) * 0.72", src)  # the per-char guess that left text at ~57 % of the board


if __name__ == "__main__":
    unittest.main()
