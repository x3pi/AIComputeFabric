"""Phase 4 (v0.29): typology-driven open kitchen, 3-tier dimension chain with openings, door/window schedule."""
import copy
import csv
import os
import tempfile
import unittest

from cadfabric.arch import drawings_2d, nl_planner, spec_schema, tropical_climate
from cadfabric.arch.cad_symbols_2d import opening_chain_points
from cadfabric.arch.lib_store import load_catalog
from cadfabric.arch.typology_registry import resolve_typology

TYP = {"open_kitchen": {
    "enabled": True, "storey_id": "F1",
    "replace_display_skus": {"FURN-DISPLAY-HERITAGE-3200": "FURN-DISPLAY-OPENVIEW-3200"},
    "kitchen_space_kinds": ["kitchen_dining"],
    "view_window": {"sku": "WIN-INT-KITCHEN-VIEW-FIXED", "width_mm": 1300, "min_width_mm": 800, "height_mm": 1400, "sill_height_mm": 900,
                    "clear_from_openings_mm": 300, "clear_from_wall_ends_mm": 250, "prefer": "max_x", "blocked_depth_mm": 1500,
                    "blocked_by_space_kinds": ["wc"]},
    "fallback_door_swap": {"DOOR-WOOD-1PANEL-900x2200": "DOOR-KITCHEN-VIEW-GLASS-900x2200"}}}


def _plan():
    """5 m shophouse ground floor shaped like the restaurant: dining front, WC + stair hall, kitchen rear."""
    walls = [{"id": "W-F1-FRONT", "storey_id": "F1", "start_mm": [0, 100], "end_mm": [5000, 100]},
             {"id": "W-F1-REAR-DIV", "storey_id": "F1", "start_mm": [200, 10950], "end_mm": [4800, 10950]}]
    openings = [{"id": "D-F1-FRONT", "storey_id": "F1", "host_wall_id": "W-F1-FRONT", "kind": "door", "sku": "DOOR-SHOP-4PANEL-4200x3000",
                 "offset_mm": 400, "width_mm": 4200, "height_mm": 3000},
                {"id": "D-F1-REAR-RM", "storey_id": "F1", "host_wall_id": "W-F1-REAR-DIV", "kind": "door", "sku": "DOOR-WOOD-1PANEL-900x2200",
                 "offset_mm": 2250, "width_mm": 900, "height_mm": 2200}]
    fixtures = [{"id": "FX-F1-DISPLAY", "storey_id": "F1", "sku": "FURN-DISPLAY-HERITAGE-3200", "pos_mm": [2500, 7250, 0]}]
    spaces = [{"id": "SP-F1-FRONT", "storey_id": "F1", "kind": "dining_shop", "rect_mm": [200, 200, 4600, 7400]},
              {"id": "SP-F1-WC1", "storey_id": "F1", "kind": "wc", "rect_mm": [200, 7700, 1850, 2900]},
              {"id": "SP-F1-REAR", "storey_id": "F1", "kind": "kitchen_dining", "rect_mm": [200, 11000, 4600, 5300]}]
    stairs = [{"id": "STAIR-F1-F2", "storey_id": "F1", "rect_mm": [3120, 7800, 1680, 3000]}]
    return walls, openings, fixtures, spaces, stairs


class OpenKitchenTest(unittest.TestCase):
    def test_disabled_is_noop(self):
        w, o, f, s, st = _plan()
        r = nl_planner.apply_open_kitchen({"open_kitchen": {"enabled": False}}, w, o, f, s, st)
        self.assertFalse(r["applied"])
        self.assertEqual(f[0]["sku"], "FURN-DISPLAY-HERITAGE-3200")

    def test_display_swapped(self):
        w, o, f, s, st = _plan()
        r = nl_planner.apply_open_kitchen(TYP, w, o, f, s, st)
        self.assertEqual(f[0]["sku"], "FURN-DISPLAY-OPENVIEW-3200")
        self.assertEqual(r["swapped"][0]["from"], "FURN-DISPLAY-HERITAGE-3200")

    def test_window_never_behind_stair_or_wc(self):
        # the two real mistakes seen on the restaurant (rev4: behind the stair, rev5: between WC and kitchen)
        w, o, f, s, st = _plan()
        r = nl_planner.apply_open_kitchen(TYP, w, o, f, s, st)
        self.assertIsNone(r["view_window"])
        self.assertEqual(set(r["blocked_by"]), {"STAIR-F1-F2", "SP-F1-WC1"})
        self.assertEqual(o[1]["sku"], "DOOR-KITCHEN-VIEW-GLASS-900x2200")  # fallback: glaze the kitchen door
        self.assertIn("glazed", r["reason"])

    def test_window_placed_when_view_is_clear(self):
        w, o, f, s, st = _plan()
        r = nl_planner.apply_open_kitchen(TYP, w, o, f, s, [])  # no stair, WC kept
        vw = r["view_window"]
        self.assertIsNotNone(vw)
        x0, x1 = 200 + vw["offset_mm"], 200 + vw["offset_mm"] + vw["width_mm"]
        self.assertGreaterEqual(x0, 2050 + 0)   # right of the WC (rect ends at x=2050)
        self.assertGreaterEqual(x0, 200 + 2250 + 900 + 300)  # clear of the door + 300 mm
        self.assertLessEqual(x1, 4800 - 250)  # clear of the wall end
        self.assertEqual(o[-1]["sku"], "WIN-INT-KITCHEN-VIEW-FIXED")
        self.assertTrue(o[-1]["interior_glazing"])
        self.assertEqual(o[1]["sku"], "DOOR-WOOD-1PANEL-900x2200")  # no fallback needed

    def test_idempotent(self):
        w, o, f, s, _ = _plan()
        nl_planner.apply_open_kitchen(TYP, w, o, f, s, [])
        n = len(o)
        r2 = nl_planner.apply_open_kitchen(TYP, w, o, f, s, [])
        self.assertEqual(len(o), n)
        self.assertEqual(r2["reason"], "already present")

    def test_free_segments(self):
        self.assertEqual(nl_planner._free_segments(4600, [(2250, 3150)], 250, 300), [[250, 1950], [3450, 4350]])
        self.assertEqual(nl_planner._free_segments(1000, [(0, 1000)], 0, 0), [])

    def test_patch_op_uses_typology_data(self):
        w, o, f, s, st = _plan()
        spec = {"typology_id": "fnb_shophouse", "walls": w, "openings": o, "fixtures": f, "spaces": s, "stairs": st}
        out = spec_schema.apply_spec_patch(copy.deepcopy(spec), {"operations": [{"op": "apply_open_kitchen"}]})
        self.assertTrue(out["open_kitchen"]["applied"])
        self.assertEqual(out["fixtures"][0]["sku"], "FURN-DISPLAY-OPENVIEW-3200")
        self.assertIn("open_kitchen", resolve_typology("fnb_shophouse", ""))

    def test_catalog_items_exist(self):
        items = load_catalog()["items"]
        for sku in ("FURN-DISPLAY-OPENVIEW-3200", "WIN-INT-KITCHEN-VIEW-FIXED", "DOOR-KITCHEN-VIEW-GLASS-900x2200"):
            self.assertIn(sku, items)
        self.assertEqual(items["FURN-DISPLAY-OPENVIEW-3200"]["render_profile"]["kind"], "shelf_screen")


class RenderExtrasTest(unittest.TestCase):
    def test_both_render_paths_get_profiles(self):
        # ArchViz once built its own spec without catalog profiles -> the open display silently vanished
        from cadfabric.arch.lib_store import render_spec_extras
        ex = render_spec_extras({})
        self.assertEqual(ex["_render_profiles"]["FURN-DISPLAY-OPENVIEW-3200"]["bbox_mm"][0], 3200)
        self.assertIn("context", ex["_scene_rules"])
        for mod in ("engine.py", "archviz/pipeline.py"):
            src = open(os.path.join(os.path.dirname(nl_planner.__file__), mod), encoding="utf-8").read()
            self.assertIn("render_spec_extras(", src, mod)


class HandoverPackageTest(unittest.TestCase):
    def test_schedule_csv_in_both_handover_zips(self):
        # 0.29.0 E2E found the CSV generated but missing from the handover zip
        base = os.path.dirname(nl_planner.__file__)
        for mod in ("engine.py", "archviz/pipeline.py"):
            src = open(os.path.join(base, mod), encoding="utf-8").read()
            self.assertIn('"opening_schedule.csv"), "01_Ban_Ve_PDF_A3/Bang_Thong_Ke_Cua.csv"', src, mod)


class InteriorGlazingDaylightTest(unittest.TestCase):
    def test_interior_glass_brings_no_daylight(self):
        w, o, f, s, st = _plan()
        nl_planner.apply_open_kitchen(TYP, w, o, f, s, [])
        spec = {"storeys": [{"id": "F1", "elevation_mm": 0, "height_mm": 4200}], "walls": w, "openings": o, "spaces": s,
                "site": {"width_mm": 5000, "depth_mm": 18000}}
        cat = load_catalog()
        with_win = tropical_climate.evaluate_tropical_climate(spec, cat)
        kit = next(m for m in with_win["room_daylight_metrics"] if m["space_id"] == "SP-F1-REAR")
        self.assertEqual(kit["glazed_area_m2"], 0.0)


class DimensionChainTest(unittest.TestCase):
    def test_chain_points(self):
        self.assertEqual(opening_chain_points([(400, 4600)], 5000), [0.0, 400.0, 4600.0, 5000.0])
        self.assertEqual(opening_chain_points([(-100, 300), (4900, 5200)], 5000), [0.0, 300.0, 4900.0, 5000.0])
        self.assertEqual(opening_chain_points([], 5000), [0.0, 5000.0])

    def test_street_wall_openings(self):
        w, o, *_ = _plan()
        got = drawings_2d.street_wall_openings({"walls": w, "openings": o}, "F1")
        self.assertEqual(got, [(400.0, 4600.0)])  # the kitchen-wall door is not on the street

    def test_reversed_wall(self):
        spec = {"walls": [{"id": "W", "storey_id": "F1", "start_mm": [5000, 100], "end_mm": [0, 100]}],
                "openings": [{"id": "O", "storey_id": "F1", "host_wall_id": "W", "offset_mm": 400, "width_mm": 1000}]}
        self.assertEqual(drawings_2d.street_wall_openings(spec, "F1"), [(3600.0, 4600.0)])


class ScheduleTest(unittest.TestCase):
    def _spec(self):
        w, o, *_ = _plan()
        o.append({"id": "W-F2-A", "storey_id": "F2", "host_wall_id": "x", "kind": "window", "sku": "WIN-REAR-2PANEL-1800x1400",
                  "width_mm": 1800, "height_mm": 1400, "sill_height_mm": 900})
        o.append({"id": "W-F3-A", "storey_id": "F3", "host_wall_id": "x", "kind": "window", "sku": "WIN-REAR-2PANEL-1800x1400",
                  "width_mm": 1800, "height_mm": 1400, "sill_height_mm": 900})
        o.append({"id": "W-F3-B", "storey_id": "F3", "host_wall_id": "x", "kind": "window", "sku": "WIN-REAR-2PANEL-1800x1400",
                  "width_mm": 1800, "height_mm": 1400, "sill_height_mm": 600})  # different sill -> own type
        o.append({"id": "D-F1-BACK", "storey_id": "F1", "host_wall_id": "x", "kind": "door", "sku": "DOOR-REAR-ALU-900x2200",
                  "width_mm": 900, "height_mm": 2200})  # sorts before DOOR-SHOP by name, after it by size
        return {"storeys": [{"id": "F1"}, {"id": "F2"}, {"id": "F3"}], "openings": o}

    def test_grouping_and_marks(self):
        rows = drawings_2d.opening_schedule_rows(self._spec(), load_catalog()["items"])
        self.assertEqual([r["mark"] for r in rows], ["Đ1", "Đ2", "Đ3", "S1", "S2"])
        self.assertEqual(rows[0]["sku"], "DOOR-SHOP-4PANEL-4200x3000")  # largest door first
        win = [r for r in rows if r["kind"] == "window"]
        self.assertEqual(sorted(r["count"] for r in win), [1, 2])
        two = next(r for r in win if r["count"] == 2)
        self.assertEqual(two["storeys"], ["F2", "F3"])
        self.assertEqual(sum(r["count"] for r in rows), len(self._spec()["openings"]))  # nothing lost

    def test_csv(self):
        with tempfile.TemporaryDirectory() as d:
            p = drawings_2d.write_opening_schedule_csv(self._spec(), load_catalog()["items"], os.path.join(d, "s.csv"))
            with open(p, encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[0]["ky_hieu"], "Đ1")
        self.assertEqual(sum(int(r["so_luong"]) for r in rows), 6)


if __name__ == "__main__":
    unittest.main()
