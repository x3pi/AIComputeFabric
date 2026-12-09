"""Dining chairs are a real product (catalog seating): planner, checks, 2D, 3D and ArchViz use the same chair."""
import json
import math
import unittest

from cadfabric.arch import nl_planner, seating
from cadfabric.arch.design_rules import load_design_rules
from cadfabric.arch.lib_store import load_catalog, render_spec_extras

CAT = load_catalog()["items"]


def _it(sku):
    return dict(CAT[sku], id=sku)


class ChairResolution(unittest.TestCase):
    def test_first_candidate_that_fits_the_table_is_the_design_chair(self):
        r = seating.resolve(_it("FURN-DINING-TABLE-4SEAT"))
        self.assertEqual(r["rejected"][0][0], "mod_gallinera_chair")          # 581 wide: 2 per 1200 side leave 19 mm
        self.assertEqual(r["chair_ref"], "mod_painted_wooden_chair_01")
        self.assertEqual(r["chair_bbox_mm"], seating.chair_dims_mm("mod_painted_wooden_chair_01"))
        self.assertEqual(r["count"], 4)

    def test_vip_has_ten_chairs_that_do_not_overlap(self):
        r = seating.resolve(_it("FURN-VIP-ROUND-10SEAT"))
        self.assertEqual(r["count"], 10)
        polys = seating.chair_polys({"pos_mm": [0, 0, 0], "rot_deg": 0}, _it("FURN-VIP-ROUND-10SEAT"))
        worst = max(seating.overlap_area(a, b) for i, a in enumerate(polys) for b in polys[i + 1:])
        self.assertLess(worst, 1.0)

    def test_envelope_includes_chairs(self):
        w, d = seating.envelope_mm(_it("FURN-DINING-TABLE-4SEAT"))
        cw, cd, _ = seating.chair_dims_mm("mod_painted_wooden_chair_01")
        self.assertEqual(d, round(750 + 2 * (cd - 100)))  # table depth + 2 chairs minus tuck
        self.assertEqual(w, 1200)

    def test_no_candidate_fits_raises(self):
        it = dict(_it("FURN-DINING-TABLE-4SEAT"), seating=dict(CAT["FURN-DINING-TABLE-4SEAT"]["seating"], chair_candidates=["mod_gallinera_chair"]))
        with self.assertRaises(ValueError):
            seating.resolve(it)

    def test_world_chairs_follow_rotation(self):
        fx = {"pos_mm": [1000, 2000, 0], "rot_deg": 90}
        ch = seating.world_chairs(fx, _it("FURN-DINING-TABLE-4SEAT"))
        self.assertTrue(all(abs(c["y"] - 2000) <= 300 + 1e-6 for c in ch))       # chairs now along x of the table
        self.assertTrue(all(abs(abs(c["x"] - 1000) - 545) < 1e-6 for c in ch))

    def test_render_extras_carry_seating_for_blender(self):
        ex = render_spec_extras({"typology_id": "fnb_shophouse"})["_seating"]
        self.assertEqual(ex["FURN-VIP-ROUND-10SEAT"]["count"], 10)
        self.assertEqual(ex["FURN-DINING-TABLE-4SEAT"]["bbox_mm"], CAT["FURN-DINING-TABLE-4SEAT"]["bbox_mm"])


class PlannerUsesEnvelopes(unittest.TestCase):
    def test_grid_keeps_gap_between_real_chairs(self):
        gap, wg = nl_planner._seat_gaps()
        env = nl_planner._set_env("FURN-DINING-TABLE-4SEAT")
        cells = nl_planner._seating_grid(0, 4400, 0, 6000, env, gap)
        ys = sorted({y for _x, y in cells})
        xs = sorted({x for x, _y in cells})
        self.assertGreaterEqual(min(b - a for a, b in zip(ys, ys[1:])), env[1] + gap)
        self.assertGreaterEqual(min(b - a for a, b in zip(xs, xs[1:])), env[0] + gap)
        self.assertTrue(all(y - env[1] / 2 >= 0 and y + env[1] / 2 <= 6000 for y in ys))

    def test_too_small_room_gets_no_set(self):
        env = nl_planner._set_env("FURN-DINING-TABLE-4SEAT")
        self.assertEqual(nl_planner._seating_grid(0, 1100, 0, 5000, env, 450), [])

    def test_vip_drops_bar_before_overlapping(self):
        fx = []
        nl_planner._place_room_furniture(fx, "F2", "SP-F2-REAR", [0, 0, 4200, 4800], 0, "vip_round")
        skus = [f["sku"] for f in fx]
        self.assertIn("FURN-VIP-ROUND-10SEAT", skus)
        self.assertNotIn("KIT-PANTRY-SERVICE-1800", skus)   # 4200 wide: bar + VIP set does not fit
        fx2 = []
        nl_planner._place_room_furniture(fx2, "F2", "SP-F2-REAR", [0, 0, 5200, 4800], 0, "vip_round")
        self.assertIn("KIT-PANTRY-SERVICE-1800", [f["sku"] for f in fx2])

    def test_min_depth_from_envelopes(self):
        gap, wg = nl_planner._seat_gaps()
        self.assertEqual(nl_planner.furniture_min_depth_mm("dining_hall"), 2 * nl_planner._set_env("FURN-DINING-TABLE-4SEAT")[1] + gap + 2 * wg)


def _mini_spec(sets, doors=()):
    spec = {"spaces": [{"id": "SP", "storey_id": "F1", "rect_mm": [0, 0, 5000, 6000]}],
            "walls": [{"id": "W", "storey_id": "F1", "start_mm": [0, 0], "end_mm": [5000, 0]}],
            "openings": [{"id": f"D{i}", "kind": "door", "storey_id": "F1", "host_wall_id": "W", "offset_mm": o, "width_mm": 900}
                         for i, o in enumerate(doors)],
            "fixtures": [{"id": f"T{i}", "storey_id": "F1", "space_id": "SP", "sku": s, "pos_mm": list(p) + [0], "rot_deg": 0}
                         for i, (s, p) in enumerate(sets)]}
    return spec


class SeatingClearance(unittest.TestCase):
    R = load_design_rules()

    def test_set_blocking_door_is_slid_clear(self):
        spec = _mini_spec([("FURN-DINING-TABLE-4SEAT", (1500, 900))], doors=[1000])
        dec = seating.clear_seating(spec, CAT, self.R)
        self.assertEqual(dec[0]["action"], "moved")
        self.assertEqual(seating.set_conflicts(spec, spec["fixtures"][0], CAT, seating.door_zones(spec, 600), 1500), [])

    def test_set_that_cannot_fit_is_removed(self):
        spec = _mini_spec([("FURN-DINING-TABLE-4SEAT", (2500, 3000)), ("FURN-VIP-ROUND-10SEAT", (2500, 3000))])
        spec["spaces"][0]["rect_mm"] = [0, 0, 3000, 3000]
        dec = seating.clear_seating(spec, CAT, self.R)
        gone = [d["fixture"] for d in dec if d["action"] == "removed"]
        self.assertTrue(gone)
        self.assertFalse(any(f["id"] in gone for f in spec["fixtures"]))

    def test_chair_alone_hitting_a_cabinet_counts(self):
        # table clear of the cabinet, one chair row overlaps it
        spec = _mini_spec([("FURN-DINING-TABLE-4SEAT", (2500, 3000)), ("KIT-PANTRY-SERVICE-1800", (2500, 3000 + 375 + 400))])
        z = seating.door_zones(spec, 600)
        self.assertTrue(any(w.startswith("hits:") for w in seating.set_conflicts(spec, spec["fixtures"][0], CAT, z, 1500)))

    def test_clean_layout_untouched(self):
        spec = _mini_spec([("FURN-DINING-TABLE-4SEAT", (1500, 3000))])
        self.assertEqual(seating.clear_seating(spec, CAT, self.R), [])
        self.assertEqual(spec["fixtures"][0]["pos_mm"][:2], [1500, 3000])

    def test_gate_and_planner_agree(self):
        from cadfabric.arch.arch_checks import seating_issues
        spec = _mini_spec([("FURN-DINING-TABLE-4SEAT", (1500, 900)), ("FURN-DINING-TABLE-4SEAT", (1500, 2000))], doors=[1000])
        self.assertTrue(any("chắn lối vào cửa" in i for i in seating_issues(spec, self.R)))
        self.assertTrue(any("chồng lên" in i for i in seating_issues(spec, self.R)))
        spec["spaces"][0]["rect_mm"] = [0, 0, 5000, 8000]
        seating.clear_seating(spec, CAT, self.R)
        self.assertEqual(seating_issues(spec, self.R), [])


class GateWiring(unittest.TestCase):
    def test_full_gate_run_reports_blocked_door(self):
        from cadfabric.arch import arch_checks
        spec = nl_planner.compile_building_program_to_spec({"project_name": "Quán", "building_type": "fnb_shophouse",
                                                            "width_mm": 5000, "depth_mm": 18000, "floors": 3})
        a2 = lambda sp: next(r for r in arch_checks.run_all_arch_checks(sp)["results"] if r["gate"].startswith("A2"))
        self.assertTrue(a2(spec)["ok"], a2(spec)["issues"])
        door = next(o for o in spec["openings"] if o["kind"] == "door" and o["storey_id"] == "F1")
        w = next(x for x in spec["walls"] if x["id"] == door["host_wall_id"])
        (x1, y1), (x2, y2) = w["start_mm"], w["end_mm"]
        L = math.hypot(x2 - x1, y2 - y1)
        t = door["offset_mm"] + door["width_mm"] / 2
        tbl = next(f for f in spec["fixtures"] if f["storey_id"] == "F1" and "DINING-TABLE" in f["sku"])
        tbl["pos_mm"][0] = int(x1 + (x2 - x1) * t / L)
        tbl["pos_mm"][1] = int(y1 + (y2 - y1) * t / L + 700)
        self.assertTrue(any(tbl["id"] in i for i in a2(spec)["issues"]))


class ArchvizRendersTheDesignChair(unittest.TestCase):
    def test_manifest_offers_only_the_design_chair(self):
        from cadfabric.arch.archviz import director
        spec = nl_planner.compile_building_program_to_spec({"project_name": "Quán", "building_type": "fnb_shophouse",
                                                            "width_mm": 5000, "depth_mm": 18000, "floors": 3})
        reg = {}
        for aid in ("mod_gallinera_chair", "mod_painted_wooden_chair_01"):
            reg[aid] = {"asset_id": aid, "revision": 1, "provider": "polyhaven", "provider_id": aid, "kind": "model_3d",
                        "category": "furniture.dining_chair", "tags": ["traditional"], "entry_file": f"/tmp/{aid}.gltf", "sha256": "c" * 64,
                        "license_id": "CC0-1.0", "commercial_render": True, "redistribute_model": True, "review_status": "APPROVED",
                        "meta": {"dimensions_mm": seating.chair_dims_mm(aid)}}
        man = director.compose_archviz_scene_manifest(spec, reg, seed=1)
        grs = [g for g in man["group_replacements"] if g["rule_id"] == "dining_chairs"]
        self.assertTrue(grs)
        self.assertTrue(all([c["asset_id"] for c in g["candidate_assets"]] == ["mod_painted_wooden_chair_01"] for g in grs))

    def test_group_rule_keeps_only_design_product(self):
        from cadfabric.arch.archviz import director
        self.assertEqual(director.design_product_for("FURN-DINING-TABLE-4SEAT"), "mod_painted_wooden_chair_01")
        self.assertIsNone(director.design_product_for("FURN-SOFA-LIVING-SET"))
        rules = director.load_archviz_rules({})["primitive_group_replacements"]["rules"]
        self.assertTrue(all(r.get("use_design_product") for r in rules if r["category"] == "furniture.dining_chair"))

    def test_vip_regex_matches_design_chair_parts(self):
        import re
        from cadfabric.arch.archviz import director
        rx = next(r for r in director.load_archviz_rules({})["primitive_group_replacements"]["rules"] if r["id"] == "vip_seats")["part_regex"]
        rx = re.compile(rx.replace("{fid}", "FX-1"))
        self.assertEqual(rx.match("FX-1_VipChSeat_7").group(1), "7")
        self.assertEqual(rx.match("FX-1_VipChLeg_7_2").group(1), "7")
        self.assertIsNone(rx.match("FX-1_Top"))


class Blender3DUsesSameChairs(unittest.TestCase):
    def test_design_chairs_world_matches_seating(self):
        import ast
        import os
        ba = os.path.join(os.path.dirname(seating.__file__), "blender_arch.py")
        tree = ast.parse(open(ba, encoding="utf-8").read())
        keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("design_chairs_world", "_tbl_rot")]
        ns = {"math": math}
        exec(compile(ast.Module(body=keep, type_ignores=[]), ba, "exec"), ns)
        ex = render_spec_extras({})["_seating"]
        for sku in ("FURN-DINING-TABLE-4SEAT", "FURN-VIP-ROUND-10SEAT"):
            for rot in (0, 90, 30):
                fx = {"pos_mm": [1234, 5678, 0], "rot_deg": rot}
                a = ns["design_chairs_world"](fx, ex[sku])
                b = seating.world_chairs(fx, CAT[sku])
                self.assertEqual(len(a), len(b))
                for p, q in zip(a, b):
                    self.assertAlmostEqual(p["x"] * 1000, q["x"], places=3)
                    self.assertAlmostEqual(p["y"] * 1000, q["y"], places=3)
                    self.assertAlmostEqual(math.degrees(p["yaw"]) % 360, q["yaw_deg"] % 360, places=3)
                    self.assertAlmostEqual(p["w"] * 1000, q["w"], places=3)
        self.assertEqual(ns["_tbl_rot"]([1200, 750, 750], {"rot_deg": 90}), [750, 1200, 750])


class Drawings2D(unittest.TestCase):
    def test_svg_draws_real_chairs(self):
        from cadfabric.arch.cad_symbols_2d import chair_polygons_mm, svg_fixture_symbol
        fx = {"pos_mm": [0, 0, 0], "rot_deg": 0}
        polys = chair_polygons_mm(fx, CAT["FURN-VIP-ROUND-10SEAT"])
        self.assertEqual(len(polys), 10)
        svg = svg_fixture_symbol("g", "e", "FURN-VIP-ROUND-10SEAT", CAT["FURN-VIP-ROUND-10SEAT"], 0, 0, 180, 180, chair_polys_px=polys)
        self.assertEqual(svg.count("<polygon"), 10)


if __name__ == "__main__":
    unittest.main()
