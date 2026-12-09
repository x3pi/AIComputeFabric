"""Glazing divisions have one source (glazing.py): catalog product panels > opening bays > width rule.
Every case here is a defect seen on the restaurant (rev12: 4 panes drawn while the client's reference shows 3, and a
'3 khoang' window product drawn with 4)."""
import unittest

from cadfabric.arch.glazing import bays_from_width, glazing_bay_issues, glazing_pane_warnings, opening_bays, pick_sku, product_bays
from cadfabric.arch.lib_store import load_catalog
from cadfabric.arch.design_rules import load_design_rules

ITEMS = load_catalog()["items"]
R = load_design_rules()


class GlazingTest(unittest.TestCase):
    def test_width_rule_is_data(self):
        self.assertEqual(R["glazing_max_pane_width_mm"], 1500)
        self.assertEqual(bays_from_width(4200, {"glazing_max_pane_width_mm": 1500}), 3)
        self.assertEqual(bays_from_width(4200, {"glazing_max_pane_width_mm": 1100}), 4)
        self.assertEqual(bays_from_width(1500, {"glazing_max_pane_width_mm": 1500}), 1)

    def test_product_panels_win_over_bays(self):
        op = {"id": "W", "sku": "WIN-SLIDE-3PANEL-4200x2100", "width_mm": 4200, "bays": 4}
        self.assertEqual(opening_bays(op, R, ITEMS), 3)
        iss = glazing_bay_issues({"openings": [op]}, R, ITEMS)
        self.assertTrue(any("4 ô kính" in i and "3 ô" in i for i in iss), iss)

    def test_stretched_product_keeps_its_pane_module(self):
        self.assertEqual(product_bays(ITEMS["DOOR-SHOP-4PANEL-4200x3000"], 8400), 8)
        self.assertEqual(product_bays(ITEMS["DOOR-SHOP-3PANEL-4200x3000"], 8400), 6)
        self.assertEqual(product_bays(ITEMS["DOOR-SHOP-3PANEL-4200x3000"], 4180), 3)

    def test_pick_sku_finds_family_variant(self):
        self.assertEqual(pick_sku("DOOR-SHOP-4PANEL-4200x3000", 3, ITEMS, 4200), ("DOOR-SHOP-3PANEL-4200x3000", None))
        self.assertEqual(pick_sku("DOOR-SLIDE-LOGGIA-4200x2500", 3, ITEMS, 4200), ("DOOR-SLIDE-LOGGIA-3P-4200x2500", None))
        self.assertEqual(pick_sku("DOOR-SHOP-4PANEL-4200x3000", 4, ITEMS, 4200), ("DOOR-SHOP-4PANEL-4200x3000", None))
        # no 5-panel product: keep the product, drop the override (its own panels decide)
        self.assertEqual(pick_sku("DOOR-SHOP-4PANEL-4200x3000", 5, ITEMS, 4200), ("DOOR-SHOP-4PANEL-4200x3000", None))

    def test_pane_too_wide_is_flagged(self):
        op = {"id": "D", "sku": "DOOR-WOOD-1PANEL-900x2200", "width_mm": 1800}
        # stretched 1-panel 900 product -> module 900 -> 2 panes, fine
        self.assertEqual(glazing_bay_issues({"openings": [op]}, R, ITEMS), [])
        op2 = {"id": "X", "sku": "NO-SUCH", "width_mm": 4200, "bays": 2}
        self.assertEqual(opening_bays(op2, R, ITEMS), 2)
        op3 = {"id": "Y", "sku": "WIN-REAR-2PANEL-1800x1400", "width_mm": 3200, "bays": 1}
        self.assertEqual(glazing_pane_warnings({"openings": [op3]}, R, ITEMS), [])  # product module 900 -> 4 panes
        op4 = {"id": "Z", "sku": "WIN-ARCHED-FRENCH-2400x2400", "width_mm": 3520, "bays": 1}
        w = glazing_pane_warnings({"openings": [op4]}, R, ITEMS)
        self.assertTrue(w and "3520 mm" in w[0], w)
        self.assertEqual(glazing_bay_issues({"openings": [op4]}, R, ITEMS), [])  # a warning, never a gate failure

    def test_restaurant_rev12_flags_the_mismatch(self):
        import json, os
        p = "/mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/nha-hang-banh-cuon-cao-bang-v029/revisions/rev12/design_spec.json"
        if not os.path.isfile(p):
            self.skipTest("restaurant copy not on this machine")
        iss = glazing_bay_issues(json.load(open(p, encoding="utf-8")), R, ITEMS)
        self.assertTrue(any(i.startswith("W-F2-FRONT") for i in iss), iss)

    def test_render_extras_carry_resolved_bays(self):
        from cadfabric.arch.lib_store import render_spec_extras
        ex = render_spec_extras({"openings": [{"id": "D1", "sku": "DOOR-SHOP-3PANEL-4200x3000", "width_mm": 4200, "bays": 4}]})
        self.assertEqual(ex["_glazing_bays"], {"D1": 3})


if __name__ == "__main__":
    unittest.main()
