"""The standard of what can be changed on a detail (editable_attributes.json): two kinds of change - swap the OBJECT, or change an ATTRIBUTE of it."""
import copy
import json
import os
import tempfile
import shutil
import unittest
from unittest import mock

from cadfabric import web_arch
from cadfabric.arch import edit_schema as E, furnish
from tests.test_change_set import make_project


class TestStandard(unittest.TestCase):
    def test_the_standard_agrees_with_the_code_and_the_catalogue(self):
        self.assertEqual(E.validate(), [])

    def test_a_broken_standard_is_reported(self):
        bad = copy.deepcopy(E.load())
        bad["by_category"]["no_such_category"] = {"object": ["fly"], "attributes": ["spin"]}
        bad["by_category"]["door"]["object"].append("collection_v2")
        bad["attributes"]["pos_x"]["target"] = "pos_mm.7"
        e = " | ".join(E.validate(bad))
        for needle in ("no_such_category", "fly", "spin", "collection_v2", "pos_x"):
            self.assertIn(needle, e)

    def test_every_catalogue_category_used_in_the_editor_has_a_rule(self):
        from cadfabric.arch import chat_edit
        sch = E.load()
        cats = {v.get("category") for v in chat_edit._catalog().values()}
        for c in furnish.ADD_CATEGORIES + ("door", "window"):
            self.assertIn(c, sch["by_category"], c)
            self.assertIn(c, cats, c)


class TestDescribeAndPatch(unittest.TestCase):
    def setUp(self):
        self.pd = make_project()
        self.addCleanup(lambda: shutil.rmtree(self.pd, ignore_errors=True))
        self.spec = json.load(open(os.path.join(self.pd, "revisions/rev1/design_spec.json")))

    def test_a_fixture_offers_both_kinds_of_change_from_the_data(self):
        d = E.describe(self.spec["fixtures"][0], "furniture_loose")
        self.assertEqual([m["id"] for m in d["object"]], ["same_group", "price_step", "collection"])
        self.assertEqual([(a["id"], a["value"], a["unit"]) for a in d["attributes"]], [("pos_x", 100.0, "cm"), ("pos_y", 200.0, "cm"), ("rot_deg", -90, "°"), ("elev_cm", 0.0, "cm"), ("finish_hex", "", "")])

    def test_the_rule_depends_on_the_category_and_a_sku_override_wins(self):
        light = E.describe({"sku": "X", "pos_mm": [0, 0, 0], "rot_deg": 0}, "lighting")
        self.assertEqual([a["id"] for a in light["attributes"]], ["pos_x", "pos_y"])
        self.assertEqual(E.describe({"sku": "X", "pos_mm": [0, 0]}, "unknown_category"), {"object": [], "attributes": []})
        sch = copy.deepcopy(E.load())
        sch["by_sku"]["FURN-BED-DOUBLE-1800"] = {"object": [], "attributes": ["rot_deg"]}
        d = E.describe(self.spec["fixtures"][0], "furniture_loose", sch)
        self.assertEqual(([a["id"] for a in d["attributes"]], d["object"]), (["rot_deg"], []))

    def test_unfinished_modes_and_attributes_are_not_offered(self):
        sch = copy.deepcopy(E.load())
        sch["attributes"]["rot_deg"]["implemented"] = False
        sch["change_kinds"]["object"]["modes"]["collection"]["implemented"] = False
        d = E.describe(self.spec["fixtures"][0], "furniture_loose", sch)
        self.assertNotIn("rot_deg", [a["id"] for a in d["attributes"]])
        self.assertNotIn("collection", [m["id"] for m in d["object"]])

    def test_an_attribute_edit_becomes_the_same_move_operation_as_a_drag(self):
        p = E.attribute_patch(self.spec, "FX-BED", {"pos_x": 300, "rot_deg": 270})
        self.assertEqual(p["operations"], [{"op": "move_element", "target_id": "FX-BED", "rot_deg": -90, "pos_mm": [3000, 2000]}])
        p = E.attribute_patch(self.spec, "FX-BED", {"pos_y": 250.5})
        self.assertEqual(p["operations"][0]["pos_mm"], [1000, 2505])

    def test_an_attribute_the_standard_does_not_allow_for_this_detail_is_refused(self):
        with self.assertRaises(ValueError):
            E.attribute_patch(self.spec, "FX-BED", {"offset_mm": 10})
        with self.assertRaises(ValueError):
            E.attribute_patch(self.spec, "FX-BED", {"nonsense": 1})
        with self.assertRaises(ValueError):
            E.attribute_patch(self.spec, "FX-BED", {"pos_x": "abc"})
        with self.assertRaises(ValueError):
            E.attribute_patch(self.spec, "NOPE", {"pos_x": 1})
        with self.assertRaises(ValueError):
            E.attribute_patch(self.spec, "FX-BED", {})

    def test_a_value_outside_the_allowed_range_is_refused(self):
        sch = copy.deepcopy(E.load())
        sch["attributes"]["pos_x"]["max"] = 500
        with self.assertRaises(ValueError):
            E.attribute_patch(self.spec, "FX-BED", {"pos_x": 900}, sch)

    def test_the_editor_state_carries_the_panel_of_every_item_and_opening(self):
        spec = copy.deepcopy(self.spec)
        spec["openings"] = [{"id": "OP-D", "storey_id": "F1", "host_wall_id": "W-S", "kind": "door", "sku": "DOOR-SHOP-4PANEL-4200x3000", "width_mm": 4200, "height_mm": 3000, "offset_mm": 500}]
        st = furnish.state(spec)["storeys"][0]
        for r in st["rooms"]:
            for it in r["items"]:
                self.assertTrue(it["edit"]["attributes"], it["id"])
        self.assertEqual([a["id"] for a in st["openings"][0]["edit"]["attributes"]], ["offset_mm"])


class TestHeightAboveFloor(unittest.TestCase):
    """elev_cm: height of the item's foot above the floor of its storey (pos_mm[2] is absolute)."""

    def setUp(self):
        self.spec = {"project_id": "T", "storeys": [{"id": "F1", "elevation_mm": 0, "height_mm": 3300}, {"id": "F2", "elevation_mm": 3300, "height_mm": 3300}],
                     "spaces": [{"id": "S2", "storey_id": "F2", "kind": "bedroom", "rect_mm": [0, 0, 5000, 5000]}],
                     "fixtures": [{"id": "FX-1", "sku": "FURN-TV-55", "storey_id": "F2", "space_id": "S2", "pos_mm": [1000, 1000, 3300 + 900], "rot_deg": 0}]}

    def test_value_is_relative_to_the_storey_and_below_floor_is_flagged(self):
        d = E.describe(self.spec["fixtures"][0], "millwork_builtin", base_z_mm=3300)
        a = [x for x in d["attributes"] if x["id"] == "elev_cm"][0]
        self.assertEqual(a["value"], 90.0)
        self.assertNotIn("warn_vi", a)
        low = dict(self.spec["fixtures"][0], pos_mm=[1000, 1000, 0])                # z=0 on an upper storey: modelled under the floor
        self.assertIn("warn_vi", [x for x in E.describe(low, "millwork_builtin", base_z_mm=3300)["attributes"] if x["id"] == "elev_cm"][0])

    def test_patch_is_absolute_and_bounded_by_the_storey(self):
        from cadfabric.arch import chat_edit
        p = E.attribute_patch(self.spec, "FX-1", {"elev_cm": 120})
        self.assertEqual(p["operations"], [{"op": "move_element", "target_id": "FX-1", "z_mm": 3300 + 1200}])
        self.assertEqual(chat_edit.validate_patch(self.spec, p), [])
        after = chat_edit.apply_op(copy.deepcopy(self.spec), p["operations"][0])
        self.assertEqual(after["fixtures"][0]["pos_mm"], [1000, 1000, 4500])
        high = E.attribute_patch(self.spec, "FX-1", {"elev_cm": 330})                # item 500+ mm tall would pass the ceiling
        self.assertTrue(chat_edit.validate_patch(self.spec, high))
        with self.assertRaises(ValueError):
            E.attribute_patch(self.spec, "FX-1", {"elev_cm": -5})

    def test_move_keeps_height_unless_told(self):
        from cadfabric.arch import chat_edit
        after = chat_edit.apply_op(copy.deepcopy(self.spec), {"op": "move_element", "target_id": "FX-1", "dx_mm": 100, "dy_mm": 0})
        self.assertEqual(after["fixtures"][0]["pos_mm"][2], 4200)
        self.assertEqual(furnish_patch_z(), 5000)


def furnish_patch_z():
    from cadfabric.arch import furnish
    return furnish.move_patch("X", 0, 0, None, 5000)["operations"][0]["z_mm"]


class TestFinishColour(unittest.TestCase):
    """A colour of ONE fixture (finish_hex), not the project palette."""

    def setUp(self):
        self.pd = make_project()
        self.addCleanup(lambda: shutil.rmtree(self.pd, ignore_errors=True))
        self.spec = json.load(open(os.path.join(self.pd, "revisions/rev1/design_spec.json")))

    def test_the_colour_is_offered_for_furniture_with_the_default_when_unset(self):
        d = E.describe(self.spec["fixtures"][0], "furniture_loose")
        c = [a for a in d["attributes"] if a["id"] == "finish_hex"]
        self.assertEqual((len(c), c[0]["type"], c[0]["value"]), (1, "color", ""))
        self.assertNotIn("finish_hex", [a["id"] for a in E.describe({"sku": "X", "pos_mm": [0, 0]}, "lighting")["attributes"]])

    def test_a_colour_edit_is_its_own_operation_next_to_a_move(self):
        p = E.attribute_patch(self.spec, "FX-BED", {"finish_hex": "#aa3322", "pos_x": 150})
        self.assertEqual([o["op"] for o in p["operations"]], ["move_element", "set_finish"])
        self.assertEqual(p["operations"][1]["hex"], "#AA3322")
        self.assertEqual(E.attribute_patch(self.spec, "FX-BED", {"finish_hex": ""})["operations"], [{"op": "set_finish", "target_id": "FX-BED", "hex": ""}])
        with self.assertRaises(ValueError):
            E.attribute_patch(self.spec, "FX-BED", {"finish_hex": "red"})

    def test_the_operation_is_validated_applied_described_and_clearable(self):
        from cadfabric.arch import chat_edit
        ok = {"operations": [{"op": "set_finish", "target_id": "FX-BED", "hex": "#AA3322"}]}
        self.assertEqual(chat_edit.validate_patch(self.spec, ok), [])
        self.assertTrue(chat_edit.validate_patch(self.spec, {"operations": [{"op": "set_finish", "target_id": "FX-BED", "hex": "xyz"}]}))
        self.assertTrue(chat_edit.validate_patch(self.spec, {"operations": [{"op": "set_finish", "target_id": "NOPE", "hex": "#AA3322"}]}))
        self.assertIn("#AA3322", " ".join(chat_edit.describe_patch(self.spec, ok)))
        after = chat_edit.apply_op(copy.deepcopy(self.spec), {"op": "set_finish", "target_id": "FX-BED", "hex": "#aa3322"})
        self.assertEqual(next(f for f in after["fixtures"] if f["id"] == "FX-BED")["finish_hex"], "#AA3322")
        cleared = chat_edit.apply_op(after, {"op": "set_finish", "target_id": "FX-BED", "hex": ""})
        self.assertNotIn("finish_hex", next(f for f in cleared["fixtures"] if f["id"] == "FX-BED"))

    def test_the_colour_reaches_the_3d_file_materials(self):
        import inspect
        from pathlib import Path
        from cadfabric.arch import viewer_bridge
        src = inspect.getsource(viewer_bridge.export_glb_and_element_map)
        self.assertIn('"finish_hex": item.get("finish_hex")', src)
        self.assertIn("finish_mats", src)
        av_path = Path(__file__).resolve().parents[1] / "src" / "cadfabric" / "arch" / "archviz" / "blender_archviz.py"
        av_src = av_path.read_text(encoding="utf-8")
        self.assertIn("def _apply_fixture_finishes", av_src)
        self.assertIn("_apply_fixture_finishes(spec)", av_src)


class TestProposeAttr(unittest.TestCase):
    def setUp(self):
        self.pd = make_project()
        self.office = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(self.pd, ignore_errors=True))
        self.addCleanup(lambda: shutil.rmtree(self.office, ignore_errors=True))
        for p in (mock.patch.dict(os.environ, {"CADFABRIC_OFFICE_DIR": self.office}), mock.patch.object(web_arch, "_arch_project", lambda x: self.pd)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(lambda: web_arch.set_request_role(""))
        web_arch.set_request_role("staff")

    def _sess(self):
        from types import SimpleNamespace
        return SimpleNamespace(local=True, cfg={"workspace": self.pd})

    def test_propose_attr_previews_through_the_same_gates(self):
        code, d = web_arch.furnish_propose(self._sess(), self.pd, {"rev": "rev1", "kind": "attr", "target_id": "FX-BED", "changes": {"pos_x": 150}})
        self.assertEqual((code, d["ok"]), (200, True))
        self.assertEqual(d["patch"]["operations"][0]["pos_mm"], [1500, 2000])

    def test_propose_attr_refuses_what_the_standard_does_not_allow(self):
        code, d = web_arch.furnish_propose(self._sess(), self.pd, {"rev": "rev1", "kind": "attr", "target_id": "FX-BED", "changes": {"offset_mm": 5}})
        self.assertEqual(d["ok"], False)
        self.assertIn("không cho đổi", d["error"])

    def test_an_office_file_overrides_the_standard(self):
        json.dump({"by_sku": {"FURN-BED-DOUBLE-1800": {"object": [], "attributes": ["rot_deg"]}}}, open(os.path.join(self.office, E.FILE), "w"))
        code, d = web_arch.furnish_propose(self._sess(), self.pd, {"rev": "rev1", "kind": "attr", "target_id": "FX-BED", "changes": {"pos_x": 150}})
        self.assertEqual(d["ok"], False)


if __name__ == "__main__":
    unittest.main()
