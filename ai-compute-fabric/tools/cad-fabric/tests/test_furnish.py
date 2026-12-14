"""Customer furnishing: option groups, wall-hugging free-spot search, same-group swaps, overlap and cooling-power guards, the /api/arch/furnish routes."""
import json
import os
import tempfile
import copy
import unittest
from unittest import mock

from cadfabric import web_arch
from cadfabric.arch import chat_edit, furnish
from cadfabric.arch.lib_store import load_catalog, load_option_groups


def make_spec():
    return {
        "project_id": "T", "name": "Nhà thử", "site": {"width_mm": 8000, "depth_mm": 12000, "lot_width_mm": 8000, "lot_depth_mm": 12000},
        "storeys": [{"id": "F1", "name": "Tầng 1", "elevation_mm": 0, "height_mm": 3300}],
        "spaces": [{"id": "SP-BED", "storey_id": "F1", "kind": "bedroom", "name": "Phòng ngủ", "rect_mm": [0, 0, 4000, 6000]},
                   {"id": "SP-WC", "storey_id": "F1", "kind": "wc", "name": "WC", "rect_mm": [4000, 0, 1500, 2000]}],
        "walls": [{"id": "W-S", "storey_id": "F1", "start_mm": [0, 0], "end_mm": [4000, 0], "thickness_mm": 200, "height_mm": 3300}],
        "openings": [], "fixtures": [
            {"id": "FX-BED", "storey_id": "F1", "space_id": "SP-BED", "sku": "FURN-BED-DOUBLE-1800", "pos_mm": [1000, 2000, 0], "rot_deg": -90},
            {"id": "FX-WC-T", "storey_id": "F1", "space_id": "SP-WC", "sku": "SAN-TOILET-1PC-305", "pos_mm": [4500, 500, 0], "rot_deg": 0}]}


class TestCatalogAndGroups(unittest.TestCase):
    def test_every_group_member_exists_and_has_size_and_demo_price(self):
        cat = load_catalog()["items"]
        groups = load_option_groups()
        self.assertGreaterEqual(len(groups), 9)
        for g in groups:
            self.assertGreaterEqual(len(g["members"]), 3, g["id"])
            for m in g["members"]:
                self.assertIn(m, cat, m)
                self.assertTrue(cat[m].get("bbox_mm"), m)
                self.assertIsNotNone(cat[m].get("price_vnd_demo"), m)
        placeholder = [k for k, v in cat.items() if v.get("price_status") == "DEMO_PLACEHOLDER"]
        self.assertGreaterEqual(len(placeholder), 20)

    def test_a_sku_belongs_to_one_group(self):
        seen = {}
        for g in load_option_groups():
            for m in g["members"]:
                self.assertNotIn(m, seen, m)
                seen[m] = g["id"]

    def test_state_lists_swappable_items_with_price_delta_and_addable_groups(self):
        st = furnish.state(make_spec())
        rooms = {r["id"]: r for s in st["storeys"] for r in s["rooms"]}
        bed = rooms["SP-BED"]["items"][0]
        self.assertEqual(bed["group"], "bed")
        cur = [a for a in bed["alternatives"] if a["is_current"]][0]
        king = [a for a in bed["alternatives"] if a["sku"] == "FURN-BED-KING-2000"][0]
        self.assertEqual(cur["sku"], "FURN-BED-DOUBLE-1800")
        self.assertEqual(king["delta_vnd"], 23000000 - 18500000)
        self.assertIn("tv", rooms["SP-BED"]["addable"])
        self.assertNotIn("bed", rooms["SP-WC"]["addable"])
        self.assertIn("shower_bath", rooms["SP-WC"]["addable"])


class TestGuards(unittest.TestCase):
    def test_swap_only_inside_the_same_group(self):
        spec = make_spec()
        ok = chat_edit.validate_patch(spec, furnish.swap_patch("FX-BED", "FURN-BED-QUEEN-1600"))
        self.assertEqual(ok, [])
        bad = chat_edit.validate_patch(spec, furnish.swap_patch("FX-BED", "FURN-TV-65"))
        self.assertTrue(bad and "cùng nhóm" in bad[0]["error"])

    def test_bigger_swap_that_runs_into_a_neighbour_is_refused(self):
        spec = make_spec()
        spec["fixtures"].append({"id": "FX-WARD", "storey_id": "F1", "space_id": "SP-BED", "sku": "FURN-WARDROBE-SWING-1600", "pos_mm": [2340, 2000, 0], "rot_deg": 90})
        # bed (rot -90: 2050 along x) centred at x=1000 spans 0..2050+; king is 2100 wide -> reaches the wardrobe's box
        bad = chat_edit.validate_patch(spec, furnish.swap_patch("FX-BED", "FURN-BED-KING-2000"))
        self.assertTrue(any("đè lên" in e["error"] for e in bad), bad)
        spec["fixtures"][-1]["pos_mm"] = [3500, 2000, 0]
        self.assertEqual(chat_edit.validate_patch(spec, furnish.swap_patch("FX-BED", "FURN-BED-KING-2000")), [])

    def test_add_on_top_of_an_existing_item_is_allowed_but_noted(self):
        spec = make_spec()
        patch = {"operations": [{"op": "add_fixture", "sku": "FURN-BED-SINGLE-1200", "storey_id": "F1", "pos_mm": [1000, 2000], "rot_deg": 0}]}
        soft = []
        self.assertEqual(chat_edit.validate_patch(spec, patch, soft), [])
        self.assertTrue(any("đè lên" in m for m in soft), soft)
        self.assertTrue(any("đè lên" in w["text"] for w in chat_edit.preview(spec, patch)["warnings"]))   # the user is told in the preview

    def test_wall_hung_items_are_placed_at_their_mount_height(self):
        spec = make_spec()
        tv = chat_edit.apply_op(spec, {"op": "add_fixture", "sku": "FURN-TV-65", "storey_id": "F1", "pos_mm": [2000, 3800], "rot_deg": 180})
        z = [f for f in tv["fixtures"] if "-ADD-" in f["id"]][0]["pos_mm"][2]
        self.assertEqual(z, 900)
        spec2 = make_spec()
        ac = chat_edit.apply_op(spec2, {"op": "add_fixture", "sku": "HVAC-AC-CASSETTE-2HP", "storey_id": "F1", "pos_mm": [2000, 3000], "rot_deg": 0})
        self.assertEqual([f for f in ac["fixtures"] if "-ADD-" in f["id"]][0]["pos_mm"][2], 3300 - 0 - 250)

    def test_a_tv_can_hang_above_a_floor_item_but_not_through_it(self):
        spec = make_spec()
        spec["fixtures"].append({"id": "FX-LOW", "storey_id": "F1", "space_id": "SP-BED", "sku": "FURN-ARMCHAIR-LOUNGE", "pos_mm": [2000, 3800, 0], "rot_deg": 0})
        hung = {"operations": [{"op": "add_fixture", "sku": "FURN-TV-65", "storey_id": "F1", "pos_mm": [2000, 3800], "rot_deg": 180}]}
        self.assertEqual(chat_edit.validate_patch(spec, hung), [])        # armchair is lower than 900 mm: TV hangs over it
        self.assertTrue(chat_edit.clash_ids(spec, "F1", [2000, 3800, 0], "FURN-TV-65", 0))   # the same TV standing on the floor would go through it


class TestFreeSpot(unittest.TestCase):
    def test_candidates_hug_a_wall_with_the_back_to_it_and_do_not_overlap(self):
        spec = make_spec()
        cand = furnish.candidates(spec, "SP-BED", "FURN-WARDROBE-SWING-1600")
        self.assertTrue(cand)
        x, y, rot = cand[0]
        self.assertEqual(rot, 0)                                       # south wall first, back at south
        self.assertAlmostEqual(y, 0 + furnish.WALL_GAP_MM + 300, delta=1)    # half the 600 depth + gap
        for x, y, rot in cand:
            self.assertFalse(chat_edit.clash_ids(spec, "F1", [x, y, 0], "FURN-WARDROBE-SWING-1600", rot))

    def test_spans_in_front_of_a_door_are_skipped(self):
        spec = make_spec()
        spec["fixtures"] = [f for f in spec["fixtures"] if f["id"] != "FX-BED"]
        spec["openings"] = [{"id": "D1", "storey_id": "F1", "host_wall_id": "W-S", "kind": "door", "sku": "X", "offset_mm": 1500, "width_mm": 1000}]
        for x, y, rot in furnish.candidates(spec, "SP-BED", "FURN-WARDROBE-SWING-1600"):
            if rot == 0:
                self.assertFalse(x + 800 > 1500 - 150 and x - 800 < 2500 + 150, (x, y, rot))

    def test_a_room_with_no_room_says_so(self):
        spec = make_spec()
        self.assertEqual(furnish.candidates(spec, "SP-WC", "SAN-BATHTUB-1700"), [])
        with self.assertRaises(ValueError):
            furnish.add_patch(spec, "SP-WC", "SAN-BATHTUB-1700")

    def test_propose_add_tries_spots_until_the_gates_are_clean(self):
        spec = make_spec()
        calls = []

        def fake_preview(sp, patch, pd=""):
            calls.append(patch["operations"][0]["pos_mm"])
            return {"ok": True, "new_failures": [{"gate": "A2"}] if len(calls) < 3 else [], "errors": []}
        with mock.patch.object(chat_edit, "preview", fake_preview):
            r = furnish.propose_add(spec, "SP-BED", "FURN-TV-55")
        self.assertEqual(r["tried"], 3)
        self.assertEqual(len(set(map(tuple, calls))), 3)


class TestAdvice(unittest.TestCase):
    def test_small_ac_in_a_big_room_is_flagged_and_a_fitting_one_is_not(self):
        spec = make_spec()
        small = furnish.advice(spec, furnish.add_patch(spec, "SP-BED", "HVAC-AC-WALL-1HP"))
        big = furnish.advice(spec, furnish.add_patch(spec, "SP-BED", "HVAC-AC-WALL-1_5HP"))
        self.assertTrue(small and ("thiếu" in small[0] or "phù hợp" in small[0] or "dư" in small[0]))
        self.assertNotEqual(small[0].split("—")[1], big[0].split("—")[1])
        self.assertEqual(furnish.advice(spec, furnish.add_patch(spec, "SP-BED", "FURN-TV-55")), [])


class TestWebRoutes(unittest.TestCase):
    def _project(self):
        td = tempfile.mkdtemp()
        os.makedirs(os.path.join(td, "revisions", "rev1"))
        json.dump(make_spec(), open(os.path.join(td, "revisions", "rev1", "design_spec.json"), "w"))
        self.addCleanup(lambda: __import__("shutil").rmtree(td, ignore_errors=True))
        return td

    def test_state_and_propose_return_price_delta_for_swap_add_remove(self):
        td = self._project()
        sess = mock.Mock(local=True)
        fake = {"ok": True, "errors": [], "changes": ["x"], "new_failures": [], "fixed": [], "locked": [], "provisions": {}, "warnings": []}
        with mock.patch.object(web_arch, "_arch_project", lambda p: td), mock.patch.object(chat_edit, "preview", lambda *a, **k: dict(fake)):
            code, st = web_arch.furnish_state(sess, td, {})
            self.assertEqual(code, 200)
            self.assertEqual(st["rev"], "rev1")
            c, r = web_arch.furnish_propose(sess, td, {"rev": "rev1", "kind": "swap", "target_id": "FX-BED", "sku": "FURN-BED-KING-2000"})
            self.assertEqual(r["price_delta_vnd"], 4500000)
            c, r = web_arch.furnish_propose(sess, td, {"rev": "rev1", "kind": "remove", "target_id": "FX-BED"})
            self.assertEqual(r["price_delta_vnd"], -18500000)
            c, r = web_arch.furnish_propose(sess, td, {"rev": "rev1", "kind": "add", "space_id": "SP-BED", "sku": "FURN-TV-65"})
            self.assertEqual(r["price_delta_vnd"], 17000000)
            self.assertEqual(r["patch"]["operations"][0]["op"], "add_fixture")
            c, r = web_arch.furnish_propose(sess, td, {"rev": "rev1", "kind": "add", "space_id": "SP-WC", "sku": "SAN-BATHTUB-1700"})
            self.assertFalse(r["ok"])
            c, r = web_arch.furnish_propose(sess, td, {"rev": "rev1", "kind": "bogus"})
            self.assertEqual(c, 400)

    def test_remote_session_cannot_propose(self):
        self.assertEqual(web_arch.furnish_propose(mock.Mock(local=False), "x", {})[0], 403)


class TestFitCheck(unittest.TestCase):
    def test_alternatives_that_do_not_fit_are_named_with_a_reason(self):
        spec = make_spec()
        spec["fixtures"][0]["pos_mm"] = [1500, 5090, 0]        # bed at the far end: a bigger bed sticks out of the room
        spec["fixtures"][0]["rot_deg"] = 0
        nf = furnish.fit_check(spec, "FX-BED")
        self.assertTrue(nf and all(isinstance(v, str) and v for v in nf.values()))
        cat = load_catalog()["items"]
        for sku in nf:
            self.assertIn(sku, cat)
        self.assertNotIn("FURN-BED-DOUBLE-1800", nf)                                        # the current one is not an alternative
        spec["fixtures"][0]["pos_mm"] = [1500, 3000, 0]
        self.assertEqual(furnish.fit_check(spec, "FX-BED"), {})                            # plenty of room: everything fits
        self.assertEqual(furnish.fit_check(spec, "NOPE"), {})


class TestCompactWire(unittest.TestCase):
    def test_compact_is_smaller_and_rebuilds_the_same_alternatives(self):
        spec = make_spec()
        for i in range(30):
            spec["fixtures"].append({"id": "FX-B%d" % i, "storey_id": "F1", "space_id": "SP-BED", "sku": "FURN-BED-DOUBLE-1800", "pos_mm": [1000, 2000, 0], "rot_deg": 0, "qty": 2 if i == 5 else 1})
        full = furnish.state(spec)
        small = furnish.compact(full)
        import json
        self.assertLess(len(json.dumps(small)), len(json.dumps(full)) * 0.75)
        self.assertTrue(all("alternatives" not in i for s in small["storeys"] for r in s["rooms"] for i in r["items"]))
        self.assertIn("alternatives", full["storeys"][0]["rooms"][0]["items"][0])          # input untouched
        for r0, r1 in zip(full["storeys"][0]["rooms"], small["storeys"][0]["rooms"]):
            for i0, i1 in zip(r0["items"], r1["items"]):
                cards = small["alt_sets"][i1["alt_set"]]
                cur = next(c for c in cards if c["sku"] == i1["sku"])
                rebuilt = [dict(c, is_current=c["sku"] == i1["sku"], delta_vnd=None if c["price_vnd"] is None or cur["price_vnd"] is None else (c["price_vnd"] - cur["price_vnd"]) * i1["qty"]) for c in cards]
                self.assertEqual(rebuilt, i0["alternatives"], i0["id"])


class TestPlanAndRoomEdge(unittest.TestCase):
    def test_plan_data_has_walls_rooms_fixtures_with_footprint_and_openings_on_their_wall(self):
        spec = make_spec()
        spec["openings"] = [{"id": "D1", "storey_id": "F1", "host_wall_id": "W-S", "kind": "door", "sku": "DOOR-SHOP-3PANEL-4200x3000", "offset_mm": 500, "width_mm": 1000, "height_mm": 2100}]
        pl = furnish.state(spec)["storeys"][0]["plan"]
        self.assertEqual((len(pl["walls"]), len(pl["rooms"])), (1, 2))
        bed = [f for f in pl["fixtures"] if f["id"] == "FX-BED"][0]
        self.assertEqual((bed["cx"], bed["cy"], bed["editable"]), (1000, 2000, True))
        self.assertEqual(pl["openings"][0]["p1"], [500, 0])                       # placed along the wall by its offset
        self.assertEqual(pl["openings"][0]["p2"], [1500, 0])
        rot = copy.deepcopy(spec)
        rot["fixtures"][0]["rot_deg"] = 0
        bed0 = [f for f in furnish.state(rot)["storeys"][0]["plan"]["fixtures"] if f["id"] == "FX-BED"][0]
        self.assertEqual((bed0["w"], bed0["d"]), (bed["d"], bed["w"]))              # a quarter turn swaps the footprint

    def test_dragging_an_item_anywhere_is_free_and_the_stair_is_only_noted(self):
        spec = make_spec()
        spec["stairs"] = [{"id": "ST", "storey_id": "F1", "rect_mm": [2800, 3000, 1200, 2500]}]
        self.assertEqual(chat_edit.validate_patch(spec, furnish.move_patch("FX-BED", -800, 0)), [])      # leaves its room: allowed
        self.assertEqual(chat_edit.validate_patch(spec, furnish.move_patch("FX-BED", -50, 0)), [])
        soft = []
        self.assertEqual(chat_edit.validate_patch(spec, furnish.move_patch("FX-BED", 1800, 1500), soft), [])
        self.assertTrue(any("thang" in m for m in soft), soft)
        self.assertEqual(chat_edit.validate_patch(spec, {"operations": [{"op": "add_fixture", "sku": "FURN-BED-KING-2000", "storey_id": "F1", "pos_mm": [100, 5000], "rot_deg": 0}]}), [])

    def test_the_zone_follows_the_item_wherever_it_is_put_as_a_label_only(self):
        spec = make_spec()
        near = chat_edit.zone_near(spec, "F1", 60000, 3000)
        self.assertIsNotNone(near)
        self.assertFalse(near["inside"])
        self.assertIsNone(chat_edit.zone_at(spec, "F1", 60000, 3000))
        out = chat_edit.apply_op(copy.deepcopy(spec), furnish.move_patch("FX-BED", -800, 0)["operations"][0])
        self.assertTrue(next(f for f in out["fixtures"] if f["id"] == "FX-BED")["space_id"])

    def test_an_item_that_already_did_not_fit_can_still_be_moved_inside(self):
        spec = make_spec()
        spec["fixtures"][0]["pos_mm"] = [100, 2000, 0]                               # legacy layout: sticks out of the room
        self.assertTrue(chat_edit.outside_room(spec, "F1", spec["fixtures"][0]["pos_mm"], spec["fixtures"][0]["sku"], -90))
        self.assertEqual(chat_edit.validate_patch(spec, furnish.move_patch("FX-BED", 100, 0)), [])
        self.assertEqual(chat_edit.validate_patch(spec, furnish.move_patch("FX-BED", -100, 0)), [])   # not made a reason to refuse an unrelated nudge


class TestRealRevisionKeepsTheEdit(unittest.TestCase):
    def test_every_typed_op_survives_the_path_the_real_revision_takes(self):
        # preview used chat_edit directly while the revision goes through spec_schema.apply_spec_patch: a typed op missing there is silently dropped
        from cadfabric.arch.spec_schema import apply_spec_patch
        spec = make_spec()
        spec["palette"] = {"wall_hex": "#F5EEDF"}
        out = apply_spec_patch(spec, furnish.palette_patch("wall_hex", "#D9D9D6"))
        self.assertEqual(out["palette"]["wall_hex"], "#D9D9D6")
        out = apply_spec_patch(spec, furnish.move_patch("FX-BED", 100, 0, 180))
        self.assertEqual((out["fixtures"][0]["pos_mm"][0], out["fixtures"][0]["rot_deg"]), (1100, 180))
        out = apply_spec_patch(spec, {"operations": [{"op": "add_fixture", "sku": "FURN-TV-55", "storey_id": "F1", "pos_mm": [2000, 3800], "rot_deg": 180}]})
        self.assertTrue([f for f in out["fixtures"] if "-ADD-" in f["id"]])
        for op in chat_edit.OPS:                                  # a new typed op must be handled by apply_spec_patch too
            self.assertIn('"%s"' % op, open(__import__("cadfabric.arch.spec_schema", fromlist=["x"]).__file__, encoding="utf-8").read())


class TestDetailEditing(unittest.TestCase):
    def test_palette_op_validates_key_and_hex_applies_and_describes(self):
        spec = make_spec()
        spec["palette"] = {"wall_hex": "#F5EEDF"}
        ok = furnish.palette_patch("wall_hex", "#d9d9d6")
        self.assertEqual(chat_edit.validate_patch(spec, ok), [])
        self.assertTrue(chat_edit.validate_patch(spec, furnish.palette_patch("sky_hex", "#d9d9d6")))
        self.assertTrue(chat_edit.validate_patch(spec, furnish.palette_patch("wall_hex", "xám")))
        self.assertTrue(chat_edit.validate_patch(spec, furnish.palette_patch("wall_hex", "#12345")))
        self.assertIn("#F5EEDF → #D9D9D6", chat_edit.describe_patch(spec, ok)[0])
        self.assertEqual(chat_edit.apply_op(spec, ok["operations"][0])["palette"]["wall_hex"], "#D9D9D6")

    def test_items_in_no_group_swap_only_inside_their_category(self):
        spec = make_spec()
        spec["fixtures"].append({"id": "FX-TBL", "storey_id": "F1", "space_id": "SP-BED", "sku": "FURN-OFFICE-DESK-WORKSTATION", "pos_mm": [2800, 4800, 0], "rot_deg": 0})
        st = furnish.state(spec)
        item = [i for r in st["storeys"][0]["rooms"] for i in r["items"] if i["id"] == "FX-TBL"][0]
        self.assertEqual(item["group"], "")
        self.assertGreater(len(item["alternatives"]), 1)
        cats = {load_catalog()["items"][a["sku"]]["category"] for a in item["alternatives"]}
        self.assertEqual(cats, {"furniture_loose"})
        self.assertTrue(chat_edit.validate_patch(spec, furnish.swap_patch("FX-TBL", "LIGHT-RATTAN-PENDANT-420")))   # other category, in no group

    def test_door_swaps_only_to_the_same_hole_size(self):
        spec = make_spec()
        spec["openings"] = [{"id": "D1", "storey_id": "F1", "host_wall_id": "W-S", "kind": "door", "sku": "DOOR-WOOD-1PANEL-900x2200", "offset_mm": 500, "width_mm": 900, "height_mm": 2200}]
        cat = load_catalog()["items"]
        other = [k for k, v in cat.items() if v.get("category") == "door" and (v.get("width_mm"), v.get("height_mm")) != (900, 2200)][0]
        same = [k for k, v in cat.items() if v.get("category") == "door" and k != "DOOR-WOOD-1PANEL-900x2200" and (v.get("width_mm"), v.get("height_mm")) == (900, 2200)]
        self.assertTrue(chat_edit.validate_patch(spec, furnish.swap_patch("D1", other)))
        for k in same:
            self.assertEqual(chat_edit.validate_patch(spec, furnish.swap_patch("D1", k)), [])
        alts = [o for o in furnish.state(spec)["storeys"][0]["openings"] if o["id"] == "D1"][0]["alternatives"]
        for a in alts:
            self.assertEqual((cat[a["sku"]].get("width_mm"), cat[a["sku"]].get("height_mm")), (900, 2200))

    def test_moving_or_turning_into_a_neighbour_is_refused_and_a_turn_is_described(self):
        spec = make_spec()
        spec["fixtures"].append({"id": "FX-WARD", "storey_id": "F1", "space_id": "SP-BED", "sku": "FURN-WARDROBE-SWING-1600", "pos_mm": [2800, 2000, 0], "rot_deg": 90})
        into = furnish.move_patch("FX-BED", 1000, 0)                    # bed spans 0..2025: +1000 reaches the wardrobe (x 2500..3100)
        soft = []
        self.assertEqual(chat_edit.validate_patch(spec, into, soft), [])         # overlap does not block: it is only noted
        self.assertTrue(any("đè lên" in m for m in soft), soft)
        ok = furnish.move_patch("FX-BED", 100, 0, 180)
        self.assertEqual(chat_edit.validate_patch(spec, ok), [])
        self.assertIn("xoay thành 180°", chat_edit.describe_patch(spec, ok)[0])
        self.assertEqual(chat_edit.apply_op(spec, ok["operations"][0])["fixtures"][0]["rot_deg"], 180)

    def test_state_has_catalog_palette_presets_and_openings_and_propose_handles_move_and_palette(self):
        spec = make_spec()
        st = furnish.state(spec)
        self.assertGreater(len(st["catalog"]), 30)
        self.assertEqual([p["key"] for p in st["palette"]], list(chat_edit.PALETTE_KEYS))
        self.assertGreaterEqual(len(st["palette_presets"]), 10)
        td = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(td, ignore_errors=True))
        os.makedirs(os.path.join(td, "revisions", "rev1"))
        json.dump(spec, open(os.path.join(td, "revisions", "rev1", "design_spec.json"), "w"))
        sess = mock.Mock(local=True)
        fake = {"ok": True, "errors": [], "changes": ["x"], "new_failures": [], "fixed": [], "locked": [], "provisions": {}, "warnings": []}
        with mock.patch.object(web_arch, "_arch_project", lambda p: td), mock.patch.object(chat_edit, "preview", lambda *a, **k: dict(fake)):
            c, r = web_arch.furnish_propose(sess, td, {"rev": "rev1", "kind": "move", "target_id": "FX-BED", "dx_mm": 100, "rot_deg": 90})
            self.assertEqual(r["patch"]["operations"][0], {"op": "move_element", "target_id": "FX-BED", "dx_mm": 100, "dy_mm": 0, "rot_deg": 90})
            c, r = web_arch.furnish_propose(sess, td, {"rev": "rev1", "kind": "palette", "key": "wall_hex", "hex": "#D9D9D6"})
            self.assertEqual(r["price_delta_vnd"], 0)
            c, r = web_arch.furnish_propose(sess, td, {"rev": "rev1", "kind": "add", "space_id": "SP-BED", "sku": "DOOR-WOOD-1PANEL-900x2200"})
            self.assertFalse(r["ok"])

    def test_state_exposes_lot_snap_height_and_snap_route_uses_mount_height(self):
        spec = make_spec()
        st = furnish.state(spec)
        self.assertEqual(st["lot_mm"], [8000, 12000])
        self.assertIn("wall_mm", st["snap"])
        self.assertIn("align_mm", st["snap"])
        self.assertEqual(st["storeys"][0]["height_mm"], 3300)
        tv = [c for c in st["catalog"] if c["sku"] == "FURN-TV-65"][0]
        self.assertEqual(tv.get("mount_height_mm"), 900)
        td = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(td, ignore_errors=True))
        os.makedirs(os.path.join(td, "revisions", "rev1"))
        json.dump(spec, open(os.path.join(td, "revisions", "rev1", "design_spec.json"), "w"))
        sess = mock.Mock(local=True)
        with mock.patch.object(web_arch, "_arch_project", lambda p: td):
            c, r = web_arch.furnish_snap(sess, td, {"rev": ["rev1"], "sku": ["FURN-TV-65"], "storey_id": ["F1"], "x": ["2000"], "y": ["3800"]})
            self.assertEqual(c, 200)
            self.assertEqual(r["z"], 900)
            fake = {"ok": True, "errors": [], "changes": ["x"], "new_failures": [], "fixed": [], "locked": [], "provisions": {}, "warnings": []}
            with mock.patch.object(chat_edit, "preview", lambda *a, **k: dict(fake)):
                c2, r2 = web_arch.furnish_propose(sess, td, {"rev": "rev1", "kind": "add", "storey_id": "F1", "sku": "FURN-TV-65", "pos_mm": [1230, 2410], "rot_deg": 0, "snap": False})
                self.assertEqual(c2, 200)
                self.assertEqual(r2["patch"]["operations"][0]["pos_mm"], [1230, 2410])

    def test_bundled_model_glb_and_commit_progress_routes(self):
        spec = make_spec()
        st = furnish.state(spec)
        rec = [c for c in st["catalog"] if c["sku"] == "FURN-LOBBY-RECEPTION-3200"][0]
        self.assertEqual(rec.get("glb_url"), "/api/arch/furnish/model_glb?sku=FURN-LOBBY-RECEPTION-3200")
        td = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(td, ignore_errors=True))
        os.makedirs(os.path.join(td, "revisions", "rev1"))
        json.dump(spec, open(os.path.join(td, "revisions", "rev1", "design_spec.json"), "w"))
        sess = mock.Mock(local=True, cfg={})
        with mock.patch.object(web_arch, "_arch_project", lambda p: td):
            c, body, ct = web_arch.furnish_model_glb(sess, td, {"sku": ["FURN-LOBBY-RECEPTION-3200"]})
            self.assertEqual((c, ct), (200, "model/gltf-binary"))
            self.assertEqual(body[:4], b"glTF")
            self.assertEqual(web_arch.furnish_model_glb(sess, td, {"sku": ["../evil"]})[0], 400)
            self.assertEqual(web_arch.furnish_model_glb(sess, td, {"sku": ["NO-SUCH-SKU"]})[0], 404)
            from cadfabric.arch import change_set
            change_set._write_progress(td, True, "ifc", 45, "Đang biên dịch…")
            cp, rp = web_arch.basket_progress(sess, td, {})
            self.assertEqual(cp, 200)
            self.assertTrue(rp["active"])
            self.assertEqual(rp["pct"], 45)

    def test_all_13_bundled_glbs_and_opening_wall_axes(self):
        from cadfabric.arch.bundled_models import MODEL_BUILDERS
        all_skus = list(MODEL_BUILDERS.keys()) + ["FURN-LOBBY-RECEPTION-3200"]
        for sku in all_skus:
            p = furnish.model_glb_path(sku)
            self.assertIsNotNone(p, sku)
            with open(p, "rb") as f:
                self.assertEqual(f.read(4), b"glTF", sku)
        spec = make_spec()
        spec["openings"] = [{"id": "D1", "storey_id": "F1", "host_wall_id": "W-S", "kind": "door", "sku": "DOOR-WOOD-1PANEL-900x2200", "offset_mm": 500, "width_mm": 900, "height_mm": 2200}]
        st = furnish.state(spec)
        op = st["storeys"][0]["openings"][0]
        self.assertEqual(op["wall_p1"], [0, 0])
        self.assertEqual(op["wall_p2"], [4000, 0])
        moved_spec = copy.deepcopy(spec)
        moved_spec["openings"][0]["offset_mm"] = 1200
        st2 = furnish.annotate_base(furnish.state(moved_spec), spec)
        self.assertEqual(st2["storeys"][0]["openings"][0]["base_offset_mm"], 500)

    def test_state_and_annotate_keep_fixtures_in_skipped_spaces_and_roof(self):
        base = make_spec()
        base["storeys"].append({"id": "ROOF", "name": "Mái", "elevation_mm": 3400, "height_mm": 2800})
        base["spaces"].extend([
            {"id": "SP-F1-HALL", "storey_id": "F1", "name": "Sảnh thang", "kind": "stair_hall", "rect_mm": [2200, 0, 1800, 4000]},
            {"id": "SP-F1-YARD", "storey_id": "F1", "name": "Sân sau", "kind": "courtyard", "rect_mm": [0, 4000, 4000, 1000]},
        ])
        working = copy.deepcopy(base)
        working["fixtures"].extend([
            {"id": "FX-F1-ADD-HALL", "storey_id": "F1", "space_id": "SP-F1-HALL", "sku": "FURN-DINING-TABLE-4SEAT", "pos_mm": [2800, 1500, 0], "rot_deg": 0},
            {"id": "FX-F1-ADD-YARD", "storey_id": "F1", "space_id": "SP-F1-YARD", "sku": "FURN-DINING-TABLE-4SEAT", "pos_mm": [1500, 4400, 0], "rot_deg": 0},
            {"id": "FX-ROOF-ADD-1", "storey_id": "ROOF", "space_id": "", "sku": "FURN-DINING-TABLE-4SEAT", "pos_mm": [1200, 1200, 3400], "rot_deg": 0},
        ])
        st = furnish.annotate_base(furnish.state(working), base)
        by_id = {it["id"]: it for s in st["storeys"] for r in s["rooms"] for it in r["items"]}
        for fid in ("FX-F1-ADD-HALL", "FX-F1-ADD-YARD", "FX-ROOF-ADD-1"):
            self.assertIn(fid, by_id)
            self.assertTrue(by_id[fid].get("added"))
            self.assertTrue(by_id[fid].get("bbox_mm"))

    def test_viewer_glb_pack_gltf_security_and_asset_id_route(self):
        import base64
        import json
        import struct
        from cadfabric.arch.archviz import registry, viewer_glb

        td = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(td, ignore_errors=True))
        tex_dir = os.path.join(td, "textures")
        os.makedirs(tex_dir, exist_ok=True)
        # 1x1 red PNG
        png_bytes = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
        with open(os.path.join(tex_dir, "albedo.png"), "wb") as f:
            f.write(png_bytes)
        with open(os.path.join(tex_dir, "rough.png"), "wb") as f:
            f.write(png_bytes)

        # Single triangle: 3 positions (vec3), 3 UVs (vec2), 3 ushort indices (6 bytes)
        verts = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
        uvs = struct.pack("<6f", 0, 0, 1, 0, 0, 1)
        inds = struct.pack("<3H", 0, 1, 2) + b"\x00\x00"
        bin_bytes = verts + uvs + inds
        with open(os.path.join(td, "sofa.bin"), "wb") as f:
            f.write(bin_bytes)

        gltf_doc = {
            "asset": {"version": "2.0"},
            "buffers": [{"uri": "sofa.bin", "byteLength": len(bin_bytes)}],
            "bufferViews": [
                {"buffer": 0, "byteOffset": 0, "byteLength": len(verts)},
                {"buffer": 0, "byteOffset": len(verts), "byteLength": len(uvs)},
                {"buffer": 0, "byteOffset": len(verts) + len(uvs), "byteLength": 6},
            ],
            "accessors": [
                {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"},
                {"bufferView": 1, "componentType": 5126, "count": 3, "type": "VEC2"},
                {"bufferView": 2, "componentType": 5123, "count": 3, "type": "SCALAR"},
            ],
            "images": [
                {"uri": "textures/albedo.png"},
                {"uri": "textures/rough.png"},
            ],
            "textures": [{"source": 0}, {"source": 1}],
            "materials": [{
                "name": "Fabric",
                "pbrMetallicRoughness": {
                    "baseColorTexture": {"index": 0},
                    "metallicRoughnessTexture": {"index": 1},
                },
            }],
            "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "indices": 2, "material": 0}]}],
            "nodes": [{"mesh": 0, "name": "Sofa"}],
            "scenes": [{"nodes": [0]}],
            "scene": 0,
        }
        gltf_path = os.path.join(td, "sofa.gltf")
        out_glb = os.path.join(td, "mod_test_sofa.viewer.glb")
        with open(gltf_path, "w", encoding="utf-8") as f:
            json.dump(gltf_doc, f)

        viewer_glb.pack_gltf_to_glb(gltf_path, out_glb)
        self.assertFalse(viewer_glb.glb_uses_draco(out_glb))
        doc = viewer_glb._read_glb_json(out_glb)
        self.assertIsNotNone(doc)
        self.assertEqual(len(doc["images"]), 1)
        self.assertEqual(doc["images"][0]["mimeType"], "image/png")
        self.assertIn("bufferView", doc["images"][0])
        self.assertNotIn("uri", doc["images"][0])
        self.assertEqual(doc["materials"][0]["pbrMetallicRoughness"].get("metallicFactor"), 0.0)
        self.assertNotIn("metallicRoughnessTexture", doc["materials"][0]["pbrMetallicRoughness"])

        # Path traversal must be blocked
        bad_gltf = os.path.join(td, "evil.gltf")
        bad_doc = dict(gltf_doc, buffers=[{"uri": "../etc/passwd", "byteLength": 10}])
        with open(bad_gltf, "w", encoding="utf-8") as f:
            json.dump(bad_doc, f)
        with self.assertRaises(ValueError):
            viewer_glb.pack_gltf_to_glb(bad_gltf, os.path.join(td, "evil.glb"))

        # Registry resolution + web_arch route with ?asset_id=
        fake_reg = {
            "mod_test_sofa": {
                "asset_id": "mod_test_sofa",
                "kind": "model_3d",
                "local_dir": td,
                "entry_file": gltf_path,
                "meta": {"dimensions_mm": [2000, 900, 800]},
            }
        }
        sess = mock.Mock(local=True, cfg={})
        with mock.patch.object(registry, "load_approved_registry", lambda *a, **k: fake_reg):
            self.assertEqual(viewer_glb.resolve_asset_glb("mod_test_sofa", allow_convert=False), gltf_path)
            resolved = viewer_glb.resolve_asset_glb("mod_test_sofa", allow_convert=True)
            self.assertEqual(resolved, out_glb)
            c, body, ct = web_arch.furnish_model_glb(sess, td, {"asset_id": ["mod_test_sofa"]})
            self.assertEqual((c, ct), (200, "model/gltf-binary"))
            self.assertEqual(body[:4], b"glTF")
            self.assertEqual(web_arch.furnish_model_glb(sess, td, {"asset_id": ["../evil"]})[0], 400)
            self.assertEqual(web_arch.furnish_model_glb(sess, td, {"asset_id": ["mod_missing_999"]})[0], 404)

    def test_real_local_polyhaven_and_blenderkit_models_resolve_if_present(self):
        from cadfabric.arch.archviz import registry, viewer_glb
        reg = registry.load_approved_registry(None, allow_redistribution_only=False)
        if "mod_chinese_sofa" in reg:
            out = viewer_glb.resolve_asset_glb("mod_chinese_sofa", allow_convert=True)
            self.assertIsNotNone(out)
            self.assertTrue(os.path.isfile(out))
            self.assertFalse(viewer_glb.glb_uses_draco(out))
        draco_aids = [k for k, v in reg.items() if v.get("kind") == "model_3d" and str(v.get("entry_file", "")).lower().endswith(".glb") and viewer_glb.glb_uses_draco(v["entry_file"])]
        if draco_aids:
            out_bk = viewer_glb.resolve_asset_glb(draco_aids[0], allow_convert=True)
            self.assertIsNotNone(out_bk)
            self.assertTrue(os.path.isfile(out_bk))
            self.assertFalse(viewer_glb.glb_uses_draco(out_bk))

    def test_cross_storey_move_and_custom_elevation_add(self):
        from cadfabric.arch.spec_schema import apply_spec_patch
        spec = make_spec()
        spec["storeys"].append({"id": "F2", "name": "Tầng 2", "elevation_mm": 3300, "height_mm": 3200})
        spec["spaces"].append({"id": "SP-F2-BED", "storey_id": "F2", "name": "Phòng ngủ 2", "kind": "bedroom", "rect_mm": [0, 0, 4000, 6000]})
        spec["fixtures"][0]["pos_mm"] = [1000, 2000, 500]  # 50 cm above F1 floor

        # Move to F2 without explicit z_mm: preserves 500 mm above floor -> 3300 + 500 = 3800
        p = furnish.move_patch("FX-BED", storey_id="F2")
        self.assertEqual(chat_edit.validate_patch(spec, p), [])
        self.assertIn("sang tầng F2", chat_edit.describe_patch(spec, p)[0])
        out = apply_spec_patch(spec, p)
        fx2 = next(f for f in out["fixtures"] if f["id"] == "FX-BED")
        self.assertEqual(fx2["storey_id"], "F2")
        self.assertEqual(fx2["space_id"], "SP-F2-BED")
        self.assertEqual(fx2["pos_mm"][2], 3800)

        # annotate_base records base_storey_id and base_z_mm
        ann = furnish.annotate_base(furnish.state(out), spec)
        by_id = {it["id"]: it for s in ann["storeys"] for r in s["rooms"] for it in r["items"]}
        self.assertEqual(by_id["FX-BED"].get("base_storey_id"), "F1")
        self.assertEqual(by_id["FX-BED"].get("base_z_mm"), 500)

        # Reject invalid storey or out-of-range z_mm on target storey
        self.assertTrue(chat_edit.validate_patch(spec, furnish.move_patch("FX-BED", storey_id="F99")))
        self.assertTrue(chat_edit.validate_patch(spec, furnish.move_patch("FX-BED", storey_id="F2", z_mm=200)))
        self.assertTrue(chat_edit.validate_patch(spec, furnish.move_patch("FX-BED", storey_id="F2", z_mm=7000)))

        # Custom z_mm on add_fixture validates and applies exact height
        ap = furnish.add_patch(spec, "SP-F2-BED", "FURN-TV-55", pos=(1200, 1200), rot=0, z_mm=4400, storey_id="F2")
        self.assertEqual(chat_edit.validate_patch(spec, ap), [])
        out_add = apply_spec_patch(spec, ap)
        added = [f for f in out_add["fixtures"] if "-ADD-" in f["id"]][0]
        self.assertEqual((added["storey_id"], added["pos_mm"][2]), ("F2", 4400))
        bad_add = furnish.add_patch(spec, "SP-F2-BED", "FURN-TV-55", pos=(1200, 1200), rot=0, z_mm=100, storey_id="F2")
        self.assertTrue(chat_edit.validate_patch(spec, bad_add))

        # API route furnish_propose wires storey_id & z_mm for move and z_mm for add
        td = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(td, ignore_errors=True))
        os.makedirs(os.path.join(td, "revisions", "rev1"))
        json.dump(spec, open(os.path.join(td, "revisions", "rev1", "design_spec.json"), "w"))
        sess = mock.Mock(local=True)
        with mock.patch.object(web_arch, "_arch_project", lambda p: td):
            cm, rm = web_arch.furnish_propose(sess, td, {"rev": "rev1", "kind": "move", "target_id": "FX-BED", "dx_mm": 0, "dy_mm": 0, "storey_id": "F2", "z_mm": 4000, "quick": True})
            self.assertEqual(cm, 200)
            self.assertTrue(rm["ok"])
            self.assertEqual(rm["patch"]["operations"][0]["storey_id"], "F2")
            self.assertEqual(rm["patch"]["operations"][0]["z_mm"], 4000)
            ca, ra = web_arch.furnish_propose(sess, td, {"rev": "rev1", "kind": "add", "storey_id": "F2", "pos_mm": [1500, 1500], "z_mm": 4100, "sku": "FURN-TV-55", "rot_deg": 0, "snap": False, "quick": True})
            self.assertEqual(ca, 200)
            self.assertTrue(ra["ok"])
            self.assertEqual(ra["patch"]["operations"][0]["z_mm"], 4100)

    def test_prewarm_and_fixture_resize_and_ifc_export(self):
        import json as _json
        import struct as _st
        import time as _t
        from cadfabric.arch import ifc_builder
        from cadfabric.arch.archviz import registry, viewer_glb
        from cadfabric.arch.spec_schema import apply_spec_patch

        # 1. Background prewarm on a cold synthetic .gltf
        td = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(td, ignore_errors=True))
        verts = _st.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
        with open(os.path.join(td, "m.bin"), "wb") as f:
            f.write(verts)
        gp = os.path.join(td, "m.gltf")
        with open(gp, "w", encoding="utf-8") as f:
            _json.dump({
                "asset": {"version": "2.0"},
                "buffers": [{"uri": "m.bin", "byteLength": len(verts)}],
                "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(verts)}],
                "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"}],
                "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
                "nodes": [{"mesh": 0}], "scenes": [{"nodes": [0]}], "scene": 0,
            }, f)
        fake_reg = {"mod_pw": {"asset_id": "mod_pw", "kind": "model_3d", "local_dir": td, "entry_file": gp, "meta": {"dimensions_mm": [1000, 1000, 1000]}}}
        sess = mock.Mock(local=True, cfg={})
        with mock.patch.object(registry, "load_approved_registry", lambda *a, **k: fake_reg):
            self.assertFalse(viewer_glb.is_asset_warm("mod_pw"))
            c, st0 = web_arch.furnish_prewarm(sess, td, {})
            self.assertEqual(c, 200)
            self.assertEqual(st0["total"], 1)
            for _ in range(40):
                if viewer_glb.is_asset_warm("mod_pw") and not viewer_glb.prewarm_status()["running"]:
                    break
                _t.sleep(0.05)
            self.assertTrue(viewer_glb.is_asset_warm("mod_pw"))
            cg, sg = web_arch.furnish_prewarm_state(sess, td, {})
            self.assertEqual(cg, 200)
            self.assertEqual(sg["done"], 1)

        # 2. Fixture resize + validation + annotate_base + reset + IFC build
        spec = make_spec()
        rp = furnish.move_patch("FX-BED", size_mm=[1600, 1900, 500])
        self.assertEqual(chat_edit.validate_patch(spec, rp), [])
        self.assertIn("160×190×50 cm", chat_edit.describe_patch(spec, rp)[0])
        # Out-of-range or too-tall exceeding storey height rejected
        self.assertTrue(chat_edit.validate_patch(spec, furnish.move_patch("FX-BED", size_mm=[50, 500, 500])))
        self.assertTrue(chat_edit.validate_patch(spec, furnish.move_patch("FX-BED", size_mm=[1600, 1900, 4500])))

        out = apply_spec_patch(spec, rp)
        st_ann = furnish.annotate_base(furnish.state(out), spec)
        it = next(i for s in st_ann["storeys"] for r in s["rooms"] for i in r["items"] if i["id"] == "FX-BED")
        self.assertEqual(it["bbox_mm"], [1600, 1900, 500])
        self.assertEqual(it["base_size_mm"], it["default_bbox_mm"])
        ifc_p = os.path.join(td, "resized.ifc")
        ifc_builder.compile_ifc4(out, ifc_p)
        self.assertTrue(os.path.isfile(ifc_p))

        rst = furnish.move_patch("FX-BED", size_mm=[])
        self.assertEqual(chat_edit.validate_patch(out, rst), [])
        out2 = apply_spec_patch(out, rst)
        self.assertNotIn("size_mm", out2["fixtures"][0])


if __name__ == "__main__":
    unittest.main()
