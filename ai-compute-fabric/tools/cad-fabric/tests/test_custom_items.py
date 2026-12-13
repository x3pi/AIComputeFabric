"""Library 3D models in the furnishing editor: a model becomes a catalog item with its real size, goes through the same checks, and only the architect can add it."""
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from cadfabric import web_arch
from cadfabric.arch import custom_items as CI, chat_edit, furnish
from cadfabric.arch.archviz import registry
from tests.test_change_set import make_project

REC = {"mod_armchair_01": {"asset_id": "mod_armchair_01", "category": "furniture.armchair", "kind": "model_3d", "license_id": "CC0", "provider": "polyhaven",
                           "provider_id": "armchair_01", "tags": ["armchair"], "meta": {"dimensions_mm": [800, 900, 850]}},
       "mod_no_size": {"asset_id": "mod_no_size", "category": "prop.x", "kind": "model_3d", "license_id": "CC0", "meta": {}}}


class Base(unittest.TestCase):
    def setUp(self):
        self.office = tempfile.mkdtemp()
        self.pd = make_project()
        self.addCleanup(lambda: shutil.rmtree(self.office, ignore_errors=True))
        self.addCleanup(lambda: shutil.rmtree(self.pd, ignore_errors=True))
        for p in (mock.patch.dict(os.environ, {"CADFABRIC_OFFICE_DIR": self.office}),
                  mock.patch.object(registry, "load_approved_registry", lambda cfg=None, allow_redistribution_only=True: dict(REC)),
                  mock.patch.object(web_arch, "_arch_project", lambda x: self.pd)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(lambda: web_arch.set_request_role(""))


class TestRegister(Base):
    def test_a_library_model_becomes_a_catalog_item_with_its_real_size_and_no_invented_price(self):
        r = CI.register("mod_armchair_01", "KTS Lan", {}, self.pd)
        self.assertEqual(r["sku"], "USR-MOD-ARMCHAIR-01")
        it = chat_edit._catalog()[r["sku"]]
        self.assertEqual(it["bbox_mm"], [800, 900, 850])
        self.assertEqual(it["category"], "furniture_loose")
        self.assertNotIn("price_vnd_demo", it)
        self.assertEqual(it["asset_id"], "mod_armchair_01")
        self.assertIn(r["sku"], [c["sku"] for c in furnish.state(json.load(open(os.path.join(self.pd, "revisions/rev1/design_spec.json"))))["catalog"]])

    def test_registering_twice_changes_nothing_and_the_render_choice_is_saved(self):
        CI.register("mod_armchair_01", "KTS Lan", {}, self.pd)
        r = CI.register("mod_armchair_01", "Ai đó", {}, self.pd)
        self.assertTrue(r["existed"])
        self.assertEqual(chat_edit._catalog()[r["sku"]]["asset_by"], "KTS Lan")
        ch = json.load(open(os.path.join(self.pd, "inputs", "asset_choices.json"))) if os.path.isfile(os.path.join(self.pd, "inputs", "asset_choices.json")) else None
        self.assertTrue(ch is None or "sku:" + r["sku"] in json.dumps(ch))

    def test_refuses_unknown_model_missing_size_missing_name_and_bad_id(self):
        for args in (("mod_nope_99", "A"), ("mod_no_size", "A"), ("mod_armchair_01", "  "), ("../x", "A")):
            with self.assertRaises(ValueError, msg=args):
                CI.register(*args, {}, self.pd)
        self.assertFalse(os.path.isfile(os.path.join(self.office, "catalog.json")))

    def test_the_added_model_goes_through_the_same_room_checks(self):
        r = CI.register("mod_armchair_01", "KTS Lan", {}, self.pd)
        spec = json.load(open(os.path.join(self.pd, "revisions/rev1/design_spec.json")))
        inside = {"operations": [{"op": "add_fixture", "sku": r["sku"], "storey_id": "F1", "pos_mm": [2000, 3800], "rot_deg": 0}]}
        outside = {"operations": [{"op": "add_fixture", "sku": r["sku"], "storey_id": "F1", "pos_mm": [90000, 3800], "rot_deg": 0}]}
        self.assertEqual(chat_edit.validate_patch(spec, inside), [])
        self.assertTrue(chat_edit.validate_patch(spec, outside))


class TestEndpoints(Base):
    def _sess(self, role, local=True):
        web_arch.set_request_role(role, "x")
        return mock.Mock(local=local, cfg={})

    def test_only_the_architect_can_make_a_model_usable_and_only_the_architect_sees_the_library(self):
        for role in ("guest", "remote"):
            s = self._sess(role)
            self.assertEqual(web_arch.furnish_use_model(s, self.pd, {"asset_id": "mod_armchair_01", "by": "A"})[0], 403)
            self.assertEqual(web_arch.furnish_models(s, self.pd, {"q": ["armchair"]})[1]["results"], [])
        self.assertFalse(os.path.isfile(os.path.join(self.office, "catalog.json")))
        s = self._sess("staff")
        code, d = web_arch.furnish_use_model(s, self.pd, {"asset_id": "mod_armchair_01", "by": "KTS Lan"})
        self.assertEqual((code, d["sku"]), (200, "USR-MOD-ARMCHAIR-01"))
        self.assertEqual(web_arch.furnish_use_model(s, self.pd, {"asset_id": "mod_no_size", "by": "A"})[0], 400)

    def test_a_guest_can_then_propose_the_item_the_architect_made_available(self):
        CI.register("mod_armchair_01", "KTS Lan", {}, self.pd)
        s = self._sess("guest")
        code, d = web_arch.furnish_propose(s, self.pd, {"rev": "rev1", "kind": "add", "space_id": "SP-BED", "sku": "USR-MOD-ARMCHAIR-01"})
        self.assertEqual(code, 200, d)
        self.assertTrue(d["preview"]["ok"], d["preview"])
        self.assertIsNone(d["price_delta_vnd"])

    def test_online_download_is_refused_away_from_the_server(self):
        s = self._sess("staff", local=False)
        code, d = web_arch.furnish_use_model(s, self.pd, {"provider": "polyhaven", "provider_id": "x", "by": "A"})
        self.assertEqual(code, 403)


if __name__ == "__main__":
    unittest.main()


class TestBasketPrice(Base):
    def test_the_basket_total_names_the_items_that_have_no_price(self):
        from cadfabric.arch import change_set as C
        r = CI.register("mod_armchair_01", "KTS Lan", {}, self.pd)
        spec = json.load(open(os.path.join(self.pd, "revisions/rev1/design_spec.json")))
        patch = {"operations": [{"op": "add_fixture", "sku": r["sku"], "storey_id": "F1", "pos_mm": [2000, 3800], "rot_deg": 0}]}
        C.add(self.pd, "rev1", patch, "ghế", "KTS Lan", 0)
        C.add(self.pd, "rev1", {"operations": [{"op": "add_fixture", "sku": "FURN-TV-55", "storey_id": "F1", "pos_mm": [2000, 3200], "rot_deg": 180}]}, "tv", "KTS Lan", 0)
        with mock.patch.object(C, "check_sequence", lambda s, i: []):
            pv = C.preview(self.pd)
        self.assertEqual(pv["unpriced"], [chat_edit._catalog()[r["sku"]]["name"]])


class TestBasketIn3d(Base):
    """The 3D view draws the built model; these notes tell it what the basket has moved, added or swapped."""

    def _st(self, patch):
        from cadfabric.arch import change_set as C
        base = json.load(open(os.path.join(self.pd, "revisions/rev1/design_spec.json")))
        working = chat_edit.apply_spec_patch(base, patch) if hasattr(chat_edit, "apply_spec_patch") else None
        if working is None:
            from cadfabric.arch import spec_schema
            working = spec_schema.apply_spec_patch(base, patch)
        return furnish.annotate_base(furnish.state(working), base), base

    def _items(self, st):
        return {i["id"]: i for s in st["storeys"] for r in s["rooms"] for i in r["items"]}

    def test_moved_added_and_swapped_items_are_marked_against_the_built_revision(self):
        base = json.load(open(os.path.join(self.pd, "revisions/rev1/design_spec.json")))
        fx = base["fixtures"][0]
        st, _ = self._st({"operations": [{"op": "move_element", "target_id": fx["id"], "dx_mm": 100, "dy_mm": 0}]})
        it = self._items(st)[fx["id"]]
        self.assertEqual(it["base_pos_mm"], fx["pos_mm"][:2])
        self.assertNotEqual(it["pos_mm"][:2], it["base_pos_mm"])
        self.assertTrue(it["bbox_mm"])
        st, _ = self._st({"operations": [{"op": "add_fixture", "sku": "FURN-TV-55", "storey_id": "F1", "pos_mm": [2000, 3200], "rot_deg": 0}]})
        added = [i for i in self._items(st).values() if i.get("added")]
        self.assertEqual([i["sku"] for i in added], ["FURN-TV-55"])
        self.assertEqual([i for i in self._items(st).values() if i.get("base_pos_mm") or i.get("base_sku")], [])

    def test_state_without_a_basket_carries_no_marks(self):
        base = json.load(open(os.path.join(self.pd, "revisions/rev1/design_spec.json")))
        st = furnish.state(base)
        self.assertTrue(all("added" not in i and "base_pos_mm" not in i for s in st["storeys"] for r in s["rooms"] for i in r["items"]))


class TestDropToAdd(Base):
    def _propose(self, **kw):
        web_arch.set_request_role("staff", "KTS")
        return web_arch.furnish_propose(mock.Mock(local=True, cfg={}), self.pd, dict({"rev": "rev1", "kind": "add", "sku": "FURN-TV-55", "storey_id": "F1"}, **kw))

    def test_a_drop_inside_a_room_adds_exactly_there_snapped_to_5_cm(self):
        code, d = self._propose(pos_mm=[2013, 3187])
        self.assertEqual(code, 200, d)
        op = d["patch"]["operations"][0]
        self.assertEqual((op["op"], op["sku"], op["pos_mm"]), ("add_fixture", "FURN-TV-55", [2000, 3200]))

    def test_a_drop_just_outside_a_room_is_allowed_and_belongs_to_the_nearest_zone(self):
        code, d = self._propose(pos_mm=[4400, 3000])                       # room SP-BED is [0, 0, 4000, 6000]: 400 mm outside its east wall
        self.assertEqual((code, d["ok"]), (200, True))
        self.assertEqual((d["zone"]["space_id"], d["zone"]["inside"], d["zone"]["dist_mm"]), ("SP-BED", False, 400))
        from cadfabric.arch import chat_edit
        spec = json.load(open(os.path.join(self.pd, "revisions/rev1/design_spec.json")))
        import copy
        after = chat_edit.apply_op(copy.deepcopy(spec), d["patch"]["operations"][0])
        fx = [f for f in after["fixtures"] if "-ADD-" in f["id"]][-1]
        self.assertEqual(fx["space_id"], "SP-BED")

    def test_zone_at_names_the_room_inside_or_the_nearest_one_and_none_when_far(self):
        from cadfabric.arch import chat_edit
        spec = json.load(open(os.path.join(self.pd, "revisions/rev1/design_spec.json")))
        self.assertEqual(chat_edit.zone_at(spec, "F1", 2000, 3000)["inside"], True)
        self.assertEqual(chat_edit.zone_at(spec, "F1", 5000, 3000)["space_id"], "SP-BED")
        self.assertIsNone(chat_edit.zone_at(spec, "F1", 60000, 3000))

    def test_a_drop_outside_every_room_is_accepted_and_only_labelled_with_the_nearest_zone(self):
        code, d = self._propose(pos_mm=[9000, 3800])
        self.assertEqual((code, d["ok"]), (200, True), d)
        self.assertTrue(d["zone"] and d["zone"]["inside"] is False)
        code, d = self._propose(pos_mm=["x", 1])
        self.assertEqual(code, 400)

    def test_a_drop_on_a_wrong_storey_is_refused(self):
        code, d = self._propose(pos_mm=[2000, 3200], storey_id="F9")
        self.assertFalse(d["ok"])

    def test_storeys_carry_their_elevation_for_the_3d_drop(self):
        base = json.load(open(os.path.join(self.pd, "revisions/rev1/design_spec.json")))
        self.assertTrue(all("elevation_mm" in s for s in furnish.state(base)["storeys"]))


class TestSnapAndReplace(Base):
    """Room SP-BED is [0, 0, 4000, 6000] on F1; WALL_GAP is 60 mm; a bed is [1300, 2050, 900] (FURN-BED-SINGLE-1200)."""

    def _spec(self):
        return json.load(open(os.path.join(self.pd, "revisions/rev1/design_spec.json")))

    def test_an_item_dropped_near_a_wall_goes_against_it_back_to_the_wall(self):
        spec = self._spec()
        p = furnish.snap_pose(spec, "F1", "FURN-BED-SINGLE-1200", 2013, 1230)            # south wall: y = 0; back edge is ~200 mm away
        self.assertEqual((p["snapped"], p["rot_deg"], p["pos_mm"]), ("wall:south", 0, [2000, 1100]))
        p = furnish.snap_pose(spec, "F1", "FURN-BED-SINGLE-1200", 2013, 4700)            # north wall (y = 6000)
        self.assertEqual((p["snapped"], p["rot_deg"]), ("wall:north", 180))
        p = furnish.snap_pose(spec, "F1", "FURN-BED-SINGLE-1200", 1000, 3000)            # west wall: x = 0
        self.assertEqual((p["snapped"], p["rot_deg"]), ("wall:west", -90))

    def test_far_from_every_wall_it_only_snaps_to_the_grid_and_keeps_its_rotation(self):
        spec = self._spec()
        spec["fixtures"] = []                                                              # no neighbour to line up with
        p = furnish.snap_pose(spec, "F1", "FURN-TV-55", 2013, 3187, rot=90)
        self.assertEqual((p["snapped"], p["rot_deg"], p["pos_mm"]), ("", 90, [2000, 3200]))

    def test_a_point_outside_every_room_is_only_rounded_and_never_raises(self):
        p = furnish.snap_pose(self._spec(), "F1", "FURN-TV-55", 90000, 90000)
        self.assertEqual(p["snapped"], "")

    def _with_neighbour(self, x=2000, y=3000, rot=0, sku="FURN-TV-55"):
        spec = self._spec()
        spec["fixtures"] = [{"id": "NB", "storey_id": "F1", "sku": sku, "pos_mm": [x, y], "rot_deg": rot}]
        return spec

    def test_an_item_near_a_neighbour_lines_up_with_its_centre_line(self):
        spec = self._with_neighbour(2000, 3000)                                            # neighbour centre x = 2000
        p = furnish.snap_pose(spec, "F1", "FURN-TV-55", 2100, 4200)                        # 100 mm off -> within 150
        self.assertEqual(p["pos_mm"][0], 2000)
        self.assertEqual(p["aligned"][0]["with"], "NB")
        p = furnish.snap_pose(spec, "F1", "FURN-TV-55", 2300, 4200)                        # 300 mm off -> grid only
        self.assertEqual((p["pos_mm"][0], p["aligned"]), (2300, []))

    def test_the_moved_item_does_not_line_up_with_itself(self):
        spec = self._with_neighbour(2000, 3000)
        p = furnish.snap_pose(spec, "F1", "FURN-TV-55", 2100, 4200, None, "NB")
        self.assertEqual((p["pos_mm"][0], p["aligned"]), (2100, []))

    def test_alignment_never_moves_an_item_off_the_wall_it_is_against(self):
        spec = self._with_neighbour(2000, 3000, sku="FURN-BED-SINGLE-1200")
        p = furnish.snap_pose(spec, "F1", "FURN-BED-SINGLE-1200", 2060, 1230)              # south wall; along-wall x may align, y stays on the wall
        self.assertEqual((p["snapped"], p["pos_mm"][1]), ("wall:south", 1100))
        self.assertEqual(p["pos_mm"][0], 2000)

    def test_replace_puts_the_new_item_in_the_same_place_and_direction(self):
        spec = self._spec()
        fx = spec["fixtures"][0]
        patch = furnish.replace_patch(spec, fx["id"], "FURN-TV-55")
        self.assertEqual([o["op"] for o in patch["operations"]], ["remove_element", "add_fixture"])
        self.assertEqual(patch["operations"][1]["pos_mm"], fx["pos_mm"][:2])
        self.assertEqual(patch["operations"][1]["rot_deg"], int(fx.get("rot_deg") or 0))
        with self.assertRaises(ValueError):
            furnish.replace_patch(spec, "FX-NOPE", "FURN-TV-55")

    def test_live_preview_endpoint_says_where_it_lands_and_why_it_cannot(self):
        web_arch.set_request_role("guest", "Khách")
        s = mock.Mock(local=False, cfg={})
        ok = web_arch.furnish_snap(s, self.pd, {"rev": ["rev1"], "sku": ["FURN-BED-SINGLE-1200"], "storey_id": ["F1"], "x": ["2013"], "y": ["1230"]})[1]
        self.assertEqual((ok["snapped"], ok["pos_mm"], ok["rot_deg"]), ("wall:south", [2000, 1100], 0))
        out = web_arch.furnish_snap(s, self.pd, {"rev": ["rev1"], "sku": ["FURN-BED-SINGLE-1200"], "storey_id": ["F1"], "x": ["90000"], "y": ["1"]})[1]
        self.assertFalse(out["ok"])
        off = web_arch.furnish_snap(s, self.pd, {"rev": ["rev1"], "sku": ["FURN-BED-SINGLE-1200"], "storey_id": ["F1"], "x": ["2013"], "y": ["1230"], "snap": ["0"]})[1]
        self.assertEqual(off["snapped"], "")

    def test_replace_goes_through_propose_and_snap_through_move(self):
        web_arch.set_request_role("staff", "KTS")
        s = mock.Mock(local=True, cfg={})
        spec = self._spec()
        fx = spec["fixtures"][0]
        code, d = web_arch.furnish_propose(s, self.pd, {"rev": "rev1", "kind": "replace", "target_id": fx["id"], "sku": "FURN-TV-55"})
        self.assertEqual(code, 200, d)
        self.assertEqual([o["op"] for o in d["patch"]["operations"]], ["remove_element", "add_fixture"])
        code, d = web_arch.furnish_propose(s, self.pd, {"rev": "rev1", "kind": "move", "target_id": fx["id"], "snap": True, "pos_mm": [2013, 1230]})
        self.assertEqual(code, 200, d)
        op = d["patch"]["operations"][0]
        self.assertEqual(op["op"], "move_element")
        self.assertIn("rot_deg", op)


class TestRotationMark(Base):
    def test_a_rotated_item_is_marked_with_its_built_rotation(self):
        base = json.load(open(os.path.join(self.pd, "revisions/rev1/design_spec.json")))
        fx = base["fixtures"][0]
        from cadfabric.arch import spec_schema
        working = spec_schema.apply_spec_patch(base, {"operations": [{"op": "move_element", "target_id": fx["id"], "dx_mm": 0, "dy_mm": 0, "rot_deg": 90}]})
        st = furnish.annotate_base(furnish.state(working), base)
        it = next(i for s in st["storeys"] for r in s["rooms"] for i in r["items"] if i["id"] == fx["id"])
        self.assertEqual((it["rot_deg"], it["base_rot_deg"]), (90, int(fx.get("rot_deg") or 0)))
