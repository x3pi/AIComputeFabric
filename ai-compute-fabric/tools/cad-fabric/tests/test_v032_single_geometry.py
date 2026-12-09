"""0.32: one geometry source for the stair (decompose_stair_3d) that the 3D model, IFC, 2D plans and the gates all
read; a clash gate on the BUILT geometry against every door's clear volume; unequal flights / longer well to lift a
landing over a door head; cross-output consistency (IFC, 3D model, plans) — each past failure is a case here:
  rev8  landing across the rear-room door + a flight in the F3 front-door approach (gate only saw declared numbers)
  rev11 landing corner flush with the door jamb, 1706-2004 mm above the floor (gate checked only the approach)
  rev10 chairs in the pictures 40% larger than the design (no output-vs-design check)"""
import copy
import os
import tempfile
import unittest

from cadfabric.arch import arch_checks, model_consistency as MC, stair_studio
from cadfabric.arch.cad_symbols_2d import door_hinge_frame

R = arch_checks.load_design_rules()


def _st(rect, risers=21, rise=3600.0, tread=280, landing=None, sid="F1", layout="u_turn_y", sid_id="ST"):
    st = {"id": sid_id, "storey_id": sid, "rect_mm": list(rect), "layout": layout, "num_risers": risers,
          "total_rise_mm": rise, "riser_height_mm": rise / risers, "tread_depth_mm": tread, "flight_width_mm": 790, "well_gap_mm": 120}
    if landing:
        st["landing_depth_mm"] = landing
    return st


def _restaurant(rev: str) -> dict:
    """The restaurant core (5 m lot, stair against the rear partition y=11650, rear-room door x 2200-3100 beside it)
    as rev8 / rev11 had it. F1 4200 mm (25 risers), F2/F3 3600 mm (21 risers)."""
    storeys = [{"id": "F1", "elevation_mm": 0, "height_mm": 4200}, {"id": "F2", "elevation_mm": 4200, "height_mm": 3600},
               {"id": "F3", "elevation_mm": 7800, "height_mm": 3600}, {"id": "F4", "elevation_mm": 11400, "height_mm": 3600}]
    if rev == "rev8":
        rect, door_off, wall_y, lands = [3120, 7800, 1680, 3000], 2250, 10950, (930, 930, 930)
    else:
        rect, door_off, wall_y, lands = [3100, 6750, 1700, 4800], 2000, 11650, (1320, 2000, 2000)
    walls, ops, stairs, slabs = [], [], [], []
    for i, sid in enumerate(("F1", "F2", "F3")):
        walls.append({"id": f"W-{sid}-REAR-DIV", "storey_id": sid, "start_mm": [200, wall_y], "end_mm": [4800, wall_y], "thickness_mm": 100})
        ops.append({"id": f"D-{sid}-REAR-RM", "storey_id": sid, "host_wall_id": f"W-{sid}-REAR-DIV", "kind": "door",
                    "offset_mm": door_off - 200 if rev == "rev8" else door_off, "width_mm": 900, "height_mm": 2200})
        h = 4200 if sid == "F1" else 3600
        n = 25 if sid == "F1" else 21
        stairs.append(_st(rect, risers=n, rise=h, tread=290 if sid == "F1" else 280, landing=lands[i], sid=sid, sid_id=f"STAIR-{sid}"))
        slabs.append({"id": f"SLAB-{storeys[i + 1]['id']}", "storey_id": storeys[i + 1]["id"], "void_rects_mm": [[rect[0], rect[1] + 290, rect[2], rect[3] - 290]]})
    return {"site": {"width_mm": 5000}, "storeys": storeys, "walls": walls, "openings": ops, "stairs": stairs, "slabs": slabs, "spaces": []}


class OneGeometrySource(unittest.TestCase):
    def test_plan_geometry_is_derived_from_the_3d_decomposition(self):
        st = _st([3100, 6750, 1700, 4800], risers=25, rise=4200, tread=290, landing=1320)
        dec = stair_studio.decompose_stair_3d(st, 0.0, 4200.0, 5000.0)
        g = stair_studio.u_stair_geometry(st, 5000)
        lb = dec["landing_box"]
        self.assertEqual(g["landing"], (lb[0] * 1000, lb[1] * 1000, lb[3] * 1000, lb[4] * 1000))
        self.assertAlmostEqual(g["landing_top_mm"], lb[5] * 1000, places=3)
        pp = stair_studio.stair_plan_parts(st, 5000)
        self.assertEqual(len(pp["treads"]), len(dec["f1_steps"]) + len(dec["f2_steps"]))

    def test_flight_two_keeps_the_declared_tread_and_arrives_at_the_floor_edge(self):
        # before 0.32 flight 2 was stretched over flight 1's run: 3480 / 11 = 316 mm treads declared 290
        for layout, rect, W in (("u_turn_y", [3100, 6750, 1700, 4800], 5000), ("u_turn_x", [1000, 1000, 4800, 1700], 16000),
                                ("u_turn_x", [1000, 1000, 4800, 1700], 2000)):
            st = _st(rect, risers=25, rise=4200, tread=290, landing=1320, layout=layout)
            dec = stair_studio.decompose_stair_3d(st, 0.0, 4200.0, W)
            ax = 1 if layout == "u_turn_y" else 0
            for t in dec["f2_steps"]:
                self.assertAlmostEqual((t[ax + 2] - t[ax]) * 1000, 290.0, places=3, msg=(layout, W))
            f1_start = min(dec["f1_steps"][0][ax], dec["f1_steps"][0][ax + 2]) if dec["f1_steps"][0][ax] < dec["f1_steps"][-1][ax] \
                else max(dec["f1_steps"][0][ax], dec["f1_steps"][0][ax + 2])
            last = dec["f2_steps"][-1]
            self.assertIn(round(f1_start * 1000), (round(last[ax] * 1000), round(last[ax + 2] * 1000)), (layout, W))  # arrives where flight 1 leaves
            self.assertIsNotNone(dec["landing_ext_box"], (layout, W))                                            # the gap is a landing, not a hole

    def test_unequal_flights_raise_the_landing(self):
        st = _st([3100, 6750, 1700, 4800], landing=1160)
        st["flight1_risers"] = 14
        dec = stair_studio.decompose_stair_3d(st, 0.0, 3600.0, 5000.0)
        self.assertEqual(len(dec["f1_steps"]), 13)
        self.assertEqual(len(dec["f2_steps"]), 6)
        self.assertAlmostEqual(dec["landing_box"][5] * 1000, 14 * 3600 / 21, places=3)
        st2 = dict(st, flight1_risers_of=21, num_risers=25, total_rise_mm=4200.0, riser_height_mm=168.0)
        self.assertEqual(stair_studio.decompose_stair_3d(st2, 0.0, 4200.0, 5000.0)["n_f1_risers"], 13)   # split for 21 risers is stale at 25
        st["flight1_risers"] = 99                                         # clamped: flight 2 keeps >= 4 risers
        self.assertEqual(stair_studio.decompose_stair_3d(st, 0.0, 3600.0, 5000.0)["n_f1_risers"], 17)


class ClashOnBuiltGeometry(unittest.TestCase):
    def test_rev8_landing_across_the_door_is_caught(self):
        spec = _restaurant("rev8")
        issues = sum((arch_checks.stair_landing_door_issues(st, spec, R) for st in spec["stairs"]), [])
        self.assertEqual(len(issues), 3, issues)
        self.assertTrue(all("chắn cửa D-F" in i for i in issues))

    def test_rev11_landing_corner_at_the_jamb_is_caught_only_with_a_side_clearance(self):
        spec = _restaurant("rev11")
        issues = sum((arch_checks.stair_landing_door_issues(st, spec, R) for st in spec["stairs"]), [])
        self.assertEqual(len(issues), 3, issues)                         # side clearance 150 (data)
        self.assertTrue(all("Chiếu nghỉ" in i for i in issues))
        R0 = dict(R, stair_door_side_clear_mm=0)
        self.assertEqual(sum((arch_checks.stair_landing_door_issues(st, spec, R0) for st in spec["stairs"]), []), [])  # the old blind spot

    def test_a_flight_through_another_storeys_door_volume_is_caught_in_3d(self):
        spec = _restaurant("rev11")
        st = spec["stairs"][1]                                            # F2 stair, flight 1 starts at y=6750 at F2 floor
        spec["walls"].append({"id": "W-F2-FRONT", "storey_id": "F2", "start_mm": [200, 6700], "end_mm": [4800, 6700], "thickness_mm": 100})
        spec["openings"].append({"id": "D-F2-FRONT", "storey_id": "F2", "host_wall_id": "W-F2-FRONT", "kind": "door", "offset_mm": 2900, "width_mm": 900, "height_mm": 2200})
        hits = [c["door"] for c in stair_studio.stair_door_clashes(st, spec, R)]
        self.assertIn("D-F2-FRONT", hits)
        spec["openings"][-1]["storey_id"] = "F3"                          # same plan position one storey up: no clash
        spec["walls"][-1]["storey_id"] = "F3"
        spec["openings"][-1]["host_wall_id"] = "W-F2-FRONT"
        self.assertNotIn("D-F2-FRONT", [c["door"] for c in stair_studio.stair_door_clashes(st, spec, R)])


class LiftTheLanding(unittest.TestCase):
    def test_rev11_gets_unequal_flights_and_a_longer_ground_floor_well(self):
        spec = _restaurant("rev11")
        log = {x["stair"]: x for x in stair_studio.raise_landings_over_doors(spec, R)}
        self.assertTrue(all(x["fixed"] for x in log.values()), log)
        # 12-09 (0.35): the landing beam (300 deep under the landing top) is part of the stair as built, so the F2
        # landing must clear the door head by the beam too: 15 risers in flight 1 (14 -> top 2400, beam 2100 < 2200)
        self.assertEqual(log["STAIR-F2"]["flight1_risers"], 15)
        self.assertEqual(log["STAIR-F2"]["well_extended_mm"], 20)
        self.assertEqual(log["STAIR-F1"]["flight1_risers"], 15)
        self.assertEqual(log["STAIR-F1"]["well_extended_mm"], 160)   # 14 x 290 + 900 landing = 4960 = 4800 + 160
        self.assertGreaterEqual(log["STAIR-F1"]["landing_underside_mm"], 2200)
        self.assertEqual(spec["stairs"][0]["rect_mm"], [3100, 6590, 1700, 4960])   # grown at flight-1 start, landing end fixed
        self.assertEqual(spec["slabs"][0]["void_rects_mm"][0][1], 6590 + 290)        # the void above follows the well
        self.assertEqual(sum((arch_checks.stair_landing_door_issues(st, spec, R) for st in spec["stairs"]), []), [])
        for st in spec["stairs"]:
            self.assertEqual(arch_checks.stair_fit_issues(st, R), [], st["id"])

    def test_no_room_to_grow_is_reported_not_faked(self):
        spec = _restaurant("rev11")
        log = {x["stair"]: x for x in stair_studio.raise_landings_over_doors(spec, dict(R, stair_well_extend_max_mm=0))}
        self.assertFalse(log["STAIR-F1"]["fixed"])
        self.assertTrue(log["STAIR-F1"]["clashes"])
        self.assertEqual(spec["stairs"][0]["rect_mm"], [3100, 6750, 1700, 4800])   # untouched
        spec = _restaurant("rev11")                                       # tries 10..100 mm (160 needed): all undone
        log = {x["stair"]: x for x in stair_studio.raise_landings_over_doors(spec, dict(R, stair_well_extend_max_mm=100))}
        self.assertFalse(log["STAIR-F1"]["fixed"])
        self.assertEqual(spec["stairs"][0]["rect_mm"], [3100, 6750, 1700, 4800])
        self.assertEqual(spec["slabs"][0]["void_rects_mm"][0], [3100, 6750 + 290, 1700, 4800 - 290])

    def test_hinge_goes_on_the_jamb_away_from_the_stair(self):
        # rev11: door x 2200-3100, stair from x 3100; wall drawn west->east, so the start jamb (x 2200) is the far one
        spec = _restaurant("rev11")
        log = {x["door"]: x for x in stair_studio.hinge_doors_away_from_stairs(spec, R)}
        self.assertEqual(log["D-F1-REAR-RM"]["hinge_side"], "start")
        # same door, wall drawn east->west: offset 1700 from x 4800 -> start jamb at x 3100 touches the stair
        spec = _restaurant("rev11")
        for w in spec["walls"]:
            w["start_mm"], w["end_mm"] = [4800, w["start_mm"][1]], [200, w["start_mm"][1]]
        for op in spec["openings"]:
            op["offset_mm"] = 1700
        log = {x["door"]: x for x in stair_studio.hinge_doors_away_from_stairs(spec, R)}
        self.assertEqual(log["D-F1-REAR-RM"]["hinge_side"], "end")
        # a door far from any stair is left alone
        spec["openings"][0]["offset_mm"] = 4300 - 200
        spec["openings"][0].pop("hinge_side")
        spec["walls"][0]["start_mm"], spec["walls"][0]["end_mm"] = [-9000, 11650], [-4000, 11650]
        self.assertNotIn("D-F1-REAR-RM", {x["door"] for x in stair_studio.hinge_doors_away_from_stairs(spec, R)})

    def test_hinge_frame_keeps_the_leaf_on_the_same_side(self):
        op = {"swing_dir": "in_pos", "hinge_side": "end"}
        hp, fp, ux, uy, sw = door_hinge_frame(op, (0.0, 0.0), (900.0, 0.0), 1.0, 0.0)
        self.assertEqual((hp, fp, ux, uy, sw), ((900.0, 0.0), (0.0, 0.0), -1.0, -0.0, "in_neg"))
        n_start = (-0.0, 1.0)                                              # in_pos normal from the start jamb
        n_end = (-uy, ux) if sw == "in_pos" else (uy, -ux)
        self.assertEqual((round(n_end[0], 6) + 0.0, n_end[1]), (n_start[0] + 0.0, n_start[1]))
        self.assertEqual(door_hinge_frame({"swing_dir": "in_neg"}, (0, 0), (9, 0), 1, 0), ((0, 0), (9, 0), 1, 0, "in_neg"))


class CrossOutputConsistency(unittest.TestCase):
    def _spec(self):
        spec = _restaurant("rev11")
        stair_studio.raise_landings_over_doors(spec, R)
        return spec

    def test_compare_flags_count_extent_and_chair_differences(self):
        exp = MC.expected_inventory(self._spec(), {})
        self.assertEqual(MC.compare_inventory(exp, copy.deepcopy(exp), "X"), [])
        bad = copy.deepcopy(exp)
        bad["stairs"]["STAIR-F2"]["treads"] -= 1
        bad["stairs"]["STAIR-F1"]["bbox_mm"][1] += 160                   # the old well
        del bad["stairs"]["STAIR-F3"]
        issues = MC.compare_inventory(exp, bad, "X")
        self.assertEqual(len(issues), 3, issues)
        exp_c = {"stairs": {}, "chairs": {"T1": 4}}
        self.assertEqual(len(MC.compare_inventory(exp_c, {"chairs": {"T1": 4}}, "X")), 0)
        self.assertEqual(len(MC.compare_inventory(exp_c, {"chairs": {"T1": 3, "T9": 2}}, "X")), 2)
        self.assertEqual(MC.compare_inventory(exp_c, {"stairs": {}}, "X"), [])   # an output without chairs is not judged on chairs

    def test_ifc_carries_the_built_stair(self):
        try:
            import ifcopenshell  # noqa: F401
        except ImportError:
            self.skipTest("no ifcopenshell")
        import ifcopenshell.api.context
        import ifcopenshell.api.geometry
        import ifcopenshell.api.pset
        import ifcopenshell.api.root
        import ifcopenshell.api.unit
        from cadfabric.arch.ifc_builder import _boxes_rep, _set_arch_pset
        spec = self._spec()
        st = spec["stairs"][0]
        f = ifcopenshell.file(schema="IFC4")
        ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="t")
        ifcopenshell.api.unit.assign_unit(f, length={"is_metric": True, "raw": "MILLIMETERS"})
        ctx = ifcopenshell.api.context.add_context(f, context_type="Model")
        body = ifcopenshell.api.context.add_context(f, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=ctx)
        sb = stair_studio.stair_solid_boxes_mm(st, 0.0, 4200.0, 5000.0)
        sf = ifcopenshell.api.root.create_entity(f, ifc_class="IfcStairFlight", name=st["id"])
        ifcopenshell.api.geometry.assign_representation(f, product=sf, representation=_boxes_rep(f, body, [b for _, b in sb["treads"]] + sb["landings"]))
        _set_arch_pset(f, sf, st["id"], "VERIFIED", "stair", "t", {"TreadBlocks": len(sb["treads"]), "LandingSlabs": len(sb["landings"])})
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "t.ifc")
            f.write(p)
            inv = MC.ifc_inventory(p)
        exp = MC.expected_inventory(spec, {})
        exp["stairs"] = {st["id"]: exp["stairs"][st["id"]]}
        self.assertEqual(MC.compare_inventory(exp, inv, "IFC"), [])
        inv["stairs"][st["id"]]["body_items"] -= 1                       # a body that lost a tread block is caught
        self.assertTrue(MC.compare_inventory(exp, inv, "IFC"))

    def test_plan_svg_tread_and_landing_tags_are_counted(self):
        svg = ('<g data-guid="g" data-element-id="STAIR-F1" data-ifc-class="IfcStairFlight"><rect class="stair-line"/>'
               + '<rect class="stair-line stair-landing"/>' * 2 + '<rect class="stair-line stair-tread"/>' * 23 + '</g>')
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "F1.svg")
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(svg)
            inv = MC.svg_inventory([p])
        self.assertEqual(inv["stairs"]["STAIR-F1"], {"treads": 23, "landings": 2})
        exp = MC.expected_inventory(self._spec(), {})
        issues = MC.svg_compare(exp, inv)
        self.assertEqual(len(issues), 2, issues)                          # F2, F3 not drawn in this fake set
        self.assertTrue(all("thiếu cầu thang" in i for i in issues))


class ArchKernelRunsTheHostCode(unittest.TestCase):
    """0.29.1 sat in the arch venv while 0.31.x was installed: builds ran old gates/drawings. The kernel must import
    the host's cadfabric, and only that package (not the host's whole site-packages)."""

    def test_installed_wheel_gets_a_shim_with_only_cadfabric(self):
        import subprocess
        import sys
        from cadfabric.warm_kernel import host_package_path
        with tempfile.TemporaryDirectory() as td:
            sp = os.path.join(td, "lib", "site-packages")
            os.makedirs(os.path.join(sp, "cadfabric"))
            os.makedirs(os.path.join(sp, "numpy"))
            with open(os.path.join(sp, "cadfabric", "__init__.py"), "w") as fh:
                fh.write("MARK = 'host'\n")
            old_home = os.environ.get("HOME")
            os.environ["HOME"] = td
            try:
                shim = host_package_path(sp)
            finally:
                if old_home is not None:
                    os.environ["HOME"] = old_home
            self.assertTrue(shim.startswith(td))
            self.assertEqual(sorted(os.listdir(shim)), ["cadfabric"])          # numpy of the host is not exposed
            out = subprocess.run([sys.executable, "-c", "import cadfabric; print(cadfabric.MARK)"], capture_output=True, text=True,
                                 env=dict(os.environ, PYTHONPATH=shim))
            self.assertEqual(out.stdout.strip(), "host")
        self.assertEqual(host_package_path("/x/src"), "/x/src")                # repo checkout: the src dir


if __name__ == "__main__":
    unittest.main()
