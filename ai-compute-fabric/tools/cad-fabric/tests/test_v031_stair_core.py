"""0.31: the stair must be buildable, not just declared — fit at the declared tread, landings never over a door,
a continuous corridor beside the stair, and a planner that sizes the core for it (rules are data)."""
import copy
import unittest

from cadfabric.arch import arch_checks, nl_planner, stair_studio

R = arch_checks.load_design_rules()


def _u(rect, risers=25, rise=4200, tread=290, landing=None, sid="F1"):
    st = {"id": "ST", "storey_id": sid, "rect_mm": list(rect), "layout": "u_turn_y", "num_risers": risers,
          "total_rise_mm": rise, "riser_height_mm": rise / risers, "tread_depth_mm": tread}
    if landing:
        st["landing_depth_mm"] = landing
    return st


class StairFit(unittest.TestCase):
    def test_required_length_is_treads_times_tread_plus_landing(self):
        # 4200 storey -> 25 risers, flight 1 = 13 risers = 12 treads x 290 + landing max(900, flight 780)
        self.assertEqual(stair_studio.required_u_stair_length_mm(4200, 780, 900), 12 * 290 + 900)
        self.assertGreater(stair_studio.required_u_stair_length_mm(4200, 780, 900),
                           stair_studio.required_u_stair_length_mm(3600, 780, 900))
        self.assertEqual(stair_studio.required_u_stair_length_mm(3600, 1000, 900) - stair_studio.required_u_stair_length_mm(3600, 780, 900), 100)  # landing = max(min, flight width)

    def test_the_rev8_restaurant_stair_is_caught_and_a_fitting_one_is_not(self):
        bad = _u([3120, 7800, 1680, 3000], landing=900)         # rev8: 3000 mm well, 12 treads declared 290
        issues = arch_checks.stair_fit_issues(bad, R)
        self.assertEqual(len(issues), 1)
        self.assertIn("4380mm", issues[0])
        ok = _u([3120, 7800, 1680, 12 * 290 + 900], landing=900)
        self.assertEqual(arch_checks.stair_fit_issues(ok, R), [])
        tol = int(R["stair_fit_tolerance_mm"])                     # per tread
        self.assertEqual(arch_checks.stair_fit_issues(_u([0, 0, 1680, 12 * (290 - tol) + 900], landing=900), R), [])
        self.assertTrue(arch_checks.stair_fit_issues(_u([0, 0, 1680, 12 * (290 - tol) + 900 - 12], landing=900), R))

    def test_declared_treads_become_what_3d_builds(self):
        spec = {"stairs": [_u([0, 0, 1680, 3000], landing=900), _u([0, 0, 1680, 6000], landing=900)]}
        log = stair_studio.declare_built_treads(spec)
        self.assertEqual([x["stair"] for x in log], ["ST"])
        self.assertEqual(spec["stairs"][0]["tread_depth_mm"], int((3000 - 900) / 12))
        self.assertEqual(spec["stairs"][1]["tread_depth_mm"], 290)


def _landing_case(door_offset, rise=3600, risers=21):
    """Hall 200..4800 x 0..6000, stair against the rear partition (y=6000) with its mid-landing there."""
    st = _u([3100, 1000, 1700, 4900], risers=risers, rise=rise, tread=280, landing=1180)
    spec = {
        "storeys": [{"id": "F1", "height_mm": rise}, {"id": "F2", "height_mm": rise}],
        "walls": [{"id": "W-DIV", "storey_id": "F1", "start_mm": [200, 6000], "end_mm": [4800, 6000], "thickness_mm": 100}],
        "openings": [{"id": "D-R", "storey_id": "F1", "host_wall_id": "W-DIV", "kind": "door", "offset_mm": door_offset, "width_mm": 900, "height_mm": 2200}],
        "stairs": [st],
        "spaces": [],
    }
    return spec, st


class LandingOverDoor(unittest.TestCase):
    def test_door_under_a_low_landing_is_flagged_and_a_side_door_is_not(self):
        spec, st = _landing_case(door_offset=3100)                # door x 3300..4200: under the landing
        bad = arch_checks.stair_landing_door_issues(st, spec, R)
        self.assertEqual(len(bad), 1)
        self.assertIn("chắn cửa D-R ", bad[0])
        spec, st = _landing_case(door_offset=1500)                # door x 1700..2600: in the side corridor
        self.assertEqual(arch_checks.stair_landing_door_issues(st, spec, R), [])

    def test_a_landing_high_enough_does_not_block(self):
        # landing underside = 11 * rise/21 - thickness; a 6 m storey puts it ~2.96 m up, above the 2.2 m door head
        spec, st = _landing_case(door_offset=3100, rise=6000, risers=33)
        self.assertEqual(arch_checks.stair_landing_door_issues(st, spec, R), [])

    def test_planner_slides_the_door_into_the_corridor(self):
        spec, st = _landing_case(door_offset=3100)
        log = stair_studio.clear_doors_from_landings(spec, R)
        self.assertTrue(log and log[0]["moved"])
        self.assertEqual(arch_checks.stair_landing_door_issues(st, spec, R), [])
        self.assertLessEqual(spec["openings"][0]["offset_mm"] + 900, 3100 - 200)  # clear of the stair x range


class SlideKeepsTheSameRooms(unittest.TestCase):
    def test_a_door_never_slides_into_the_wc(self):
        spec, st = _landing_case(door_offset=3100)
        spec["spaces"] = [{"id": "WC", "storey_id": "F1", "kind": "wc", "rect_mm": [200, 3000, 2500, 2950]},
                          {"id": "H", "storey_id": "F1", "kind": "stair_hall", "rect_mm": [2700, 0, 2100, 5950]},
                          {"id": "RR", "storey_id": "F1", "kind": "bedroom", "rect_mm": [200, 6050, 4600, 3000]}]
        log = stair_studio.clear_doors_from_landings(spec, R)
        self.assertEqual(log[0]["moved"], False)                 # corridor 400 mm: nowhere to go but the WC
        self.assertEqual(spec["openings"][0]["offset_mm"], 3100)


class FloorLanding(unittest.TestCase):
    def test_first_tread_against_the_partition_is_flagged(self):
        spec, st = _landing_case(door_offset=1500)
        spec["walls"].append({"id": "W-FD", "storey_id": "F1", "start_mm": [200, 0], "end_mm": [4800, 0], "thickness_mm": 100})
        need = max(int(R["stair_floor_landing_min_mm"]), (1700 - 120) // 2)
        st["flight_width_mm"] = (1700 - 120) // 2
        st["rect_mm"][1] = 50 + need                                # exactly enough
        self.assertEqual(arch_checks.stair_floor_landing_issues(st, spec, R), [])
        st["rect_mm"][1] = 50 + need - 10
        self.assertTrue(arch_checks.stair_floor_landing_issues(st, spec, R))
        # the arrival storey is checked too
        st["rect_mm"][1] = 50 + need
        spec["walls"].append({"id": "W-F2", "storey_id": "F2", "start_mm": [200, 400], "end_mm": [4800, 400], "thickness_mm": 100})
        self.assertTrue(any(i.startswith("[F2]") for i in arch_checks.stair_floor_landing_issues(st, spec, R)))


class WallThroughStair(unittest.TestCase):
    def test_a_partition_across_the_well_is_flagged(self):
        spec, st = _landing_case(door_offset=1500)                 # rear partition at y=6000, well ends 5900
        self.assertEqual(arch_checks.stair_wall_clash_issues(st, spec), [])
        st["rect_mm"][3] += 300                                     # well now runs through the partition
        self.assertTrue(arch_checks.stair_wall_clash_issues(st, spec))

    def test_gate_a3_reports_it(self):
        spec = nl_planner.compile_building_program_to_spec(copy.deepcopy(PlannerEndToEnd.PROGRAMS[1]))
        spec["stairs"][0]["rect_mm"][3] += 600
        a3 = next(g for g in arch_checks.run_all_arch_checks(spec)["results"] if g["gate"].startswith("A3"))
        self.assertTrue(any("cắt qua ô thang" in i for i in a3["issues"]), a3["issues"])


class CorridorBesideStair(unittest.TestCase):
    def _hall(self, void=None, door_x=(300, 300)):
        spaces = [{"id": "H", "storey_id": "F2", "kind": "stair_hall", "rect_mm": [200, 50, 4600, 5900]}]
        if void:
            spaces.append({"id": "V", "storey_id": "F2", "kind": "void", "rect_mm": void})
        return {
            "storeys": [{"id": "F1"}, {"id": "F2"}],
            "spaces": spaces,
            "stairs": [_u([3100, 1000, 1700, 4900], risers=21, rise=3600, tread=280, sid="F2")],
            "walls": [{"id": "W-F", "storey_id": "F2", "start_mm": [200, 0], "end_mm": [4800, 0], "thickness_mm": 100},
                      {"id": "W-R", "storey_id": "F2", "start_mm": [200, 6000], "end_mm": [4800, 6000], "thickness_mm": 100}],
            "openings": [{"id": "D-F", "storey_id": "F2", "host_wall_id": "W-F", "kind": "door", "offset_mm": door_x[0], "width_mm": 900},
                         {"id": "D-R", "storey_id": "F2", "host_wall_id": "W-R", "kind": "door", "offset_mm": door_x[1], "width_mm": 900}],
        }

    def test_open_corridor_passes_and_a_void_across_it_fails(self):
        self.assertEqual(arch_checks.stair_hall_passage_issues(self._hall(), R), [])
        cut = arch_checks.stair_hall_passage_issues(self._hall(void=[200, 2000, 2850, 2000]), R)
        self.assertEqual(len(cut), 1)
        # a void that leaves exactly the rule width open still passes; 50 mm less fails
        corr = int(R["stair_side_corridor_min_mm"])
        self.assertEqual(arch_checks.stair_hall_passage_issues(self._hall(void=[200, 2000, 3100 - 200 - corr, 2000]), R), [])
        self.assertTrue(arch_checks.stair_hall_passage_issues(self._hall(void=[200, 2000, 3100 - 200 - corr + 50, 2000]), R))

    def test_core_widths_shrink_wc_then_drop_atrium_then_move_wc(self):
        fit, behind = nl_planner._fit_core_widths(5000, True, 2100, R)
        self.assertEqual((fit["atrium"], behind), (False, False))
        self.assertIn("atrium_dropped_for_corridor", fit["decisions"])
        hall_w = (5000 - 200) - (fit["wc_x_end_mm"] + 50)
        self.assertGreaterEqual(hall_w - int(R["stair_u_min_width_mm"]), int(R["stair_side_corridor_min_mm"]))
        fit, behind = nl_planner._fit_core_widths(4500, False, 1900, R)
        self.assertFalse(behind)
        self.assertGreaterEqual(fit["wc_x_end_mm"] - 250, int(R["wc_min_clear_width_mm"]))
        fit, behind = nl_planner._fit_core_widths(4000, False, 1700, R)
        self.assertTrue(behind)
        self.assertIn("wc_moved_behind_stair", fit["decisions"])
        wide, behind = nl_planner._fit_core_widths(9000, True, 2200, R)  # room to spare: nothing changes
        self.assertEqual((wide["atrium"], wide["wc_x_end_mm"], wide["decisions"], behind), (True, 2200, [], False))


class PlannerEndToEnd(unittest.TestCase):
    PROGRAMS = [
        {"project_name": "fnb5", "building_type": "fnb_shophouse", "width_mm": 5000, "depth_mm": 18000, "floors": 4,
         "ground_height_mm": 4200, "upper_height_mm": 3600},
        {"project_name": "th45", "building_type": "townhouse", "width_mm": 4500, "depth_mm": 16000, "floors": 3},
        {"project_name": "th40", "width_mm": 4000, "depth_mm": 15000, "floors": 3},
    ]

    def test_every_lot_passes_all_gates_with_buildable_stairs(self):
        for prog in self.PROGRAMS:
            spec = nl_planner.compile_building_program_to_spec(copy.deepcopy(prog))
            res = arch_checks.run_all_arch_checks(spec)
            self.assertTrue(res["all_ok"], (prog["project_name"], [(g["gate"], g["issues"][:2]) for g in res["results"] if not g["ok"]]))
            for st in spec["stairs"]:
                geo = arch_checks._u_stair_geometry(st)
                self.assertGreaterEqual(int(geo["eff_tread_mm"]), int(st["tread_depth_mm"]), (prog["project_name"], st["id"]))
                self.assertTrue(595 <= 2 * st["riser_height_mm"] + st["tread_depth_mm"] <= 650, st)

    def test_narrow_lot_moves_the_wc_behind_the_stair_and_says_so(self):
        spec = nl_planner.compile_building_program_to_spec(copy.deepcopy(self.PROGRAMS[2]))
        self.assertIn("wc_moved_behind_stair", spec["vertical_circulation_summary"]["core_fit_decisions"])
        st_x = spec["stairs"][0]["rect_mm"][0]
        wcs = [sp for sp in spec["spaces"] if sp["kind"] == "wc"]
        self.assertTrue(wcs)
        self.assertTrue(all(sp["rect_mm"][0] >= st_x for sp in wcs))      # behind the stair, not beside it

    def test_the_old_fixed_core_is_caught_by_the_new_checks(self):
        spec = nl_planner.compile_building_program_to_spec(copy.deepcopy(self.PROGRAMS[0]))
        for st in spec["stairs"]:
            st["rect_mm"][3] = 3000                                         # rev8 well depth
            st["landing_depth_mm"] = 900
        a3 = next(g for g in arch_checks.run_all_arch_checks(spec)["results"] if g["gate"].startswith("A3"))
        self.assertTrue(any("không vừa ô thang" in i for i in a3["issues"]), a3["issues"])


if __name__ == "__main__":
    unittest.main()


class RearRoomFitsItsFurniture(unittest.TestCase):
    def _rear(self, rear_furniture):
        prog = {"project_name": "r", "building_type": "restaurant", "width_mm": 5000, "depth_mm": 18000, "rear_setback_mm": 1500,
                "storey_plans": [{"name": "T1", "height_mm": 4200, "rear_furniture": "commercial_kitchen"},
                                 {"name": "T2", "height_mm": 3600, "rear_furniture": rear_furniture}]}
        spec = nl_planner.compile_building_program_to_spec(prog)
        return {sp["storey_id"]: sp["rect_mm"][3] for sp in spec["spaces"] if sp["id"].endswith("-REAR")}, spec

    def test_vip_rear_room_gets_the_depth_of_its_full_set(self):
        need = int(R["room_min_depth_by_furniture_mm"]["vip_round"])
        depths, spec = self._rear("vip_round")
        self.assertTrue(all(d >= need for d in depths.values()), depths)
        self.assertTrue(any(f["sku"] == "KIT-PANTRY-SERVICE-1800" for f in spec["fixtures"] if f["storey_id"] == "F2"))
        plain, _ = self._rear("")
        self.assertTrue(all(d < need for d in plain.values()), plain)                 # only asked-for depth
        self.assertTrue(all(d >= int(R["rear_room_min_depth_mm"]) for d in plain.values()), plain)


class PlannerKeepsItsProgram(unittest.TestCase):
    def test_plan_from_nl_writes_building_program_next_to_rev1(self):
        import json
        import os
        import tempfile
        prog = {"name": "p", "building_type": "townhouse", "width_mm": 5000, "depth_mm": 16000, "floors": 2}
        with tempfile.TemporaryDirectory() as d:
            nl_planner.plan_from_nl("nhà phố 5x16 2 tầng", d, lambda system, user, **kw: (json.dumps(prog), {}))
            saved = json.load(open(os.path.join(d, "revisions", "rev1", "building_program.json"), encoding="utf-8"))
        self.assertEqual((saved["width_mm"], saved["depth_mm"], saved["floors"]), (5000, 16000, 2))


class HostAppWithoutBimStack(unittest.TestCase):
    """The installed app's host venv has no ifcopenshell/shapely: load_spec -> propagate_spec and the interior
    studio patch run there. They must not import the gates."""

    def test_propagate_and_interior_studio_run_without_ifcopenshell_and_shapely(self):
        import json
        import os
        import subprocess
        import sys
        import tempfile
        spec = nl_planner.compile_building_program_to_spec(copy.deepcopy(PlannerEndToEnd.PROGRAMS[0]))
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "spec.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(spec, f)
            code = (
                "import sys, json\n"
                "class _Block:\n"
                "    def find_spec(self, name, path=None, target=None):\n"
                "        if name.split('.')[0] in ('ifcopenshell', 'ifctester', 'shapely'):\n"
                "            raise ModuleNotFoundError(name)\n"
                "sys.meta_path.insert(0, _Block())\n"
                "import importlib.util\n"
                "_fs = importlib.util.find_spec\n"
                "importlib.util.find_spec = lambda n, *a: None if n.split('.')[0] in ('ifcopenshell', 'ifctester', 'shapely') else _fs(n, *a)\n"
                "from cadfabric.arch.spec_schema import propagate_spec, apply_spec_patch\n"
                "s = json.load(open(sys.argv[1], encoding='utf-8'))\n"
                "s = propagate_spec(s)\n"
                "s = apply_spec_patch(s, {'operations': [{'op': 'enable_interior_studio', 'style_id': ''}]})\n"
                "print(json.dumps(s['vertical_circulation_summary'].get('doors_adjust_skipped')))\n"
            )
            env = dict(os.environ, PYTHONPATH=os.pathsep.join(p_ for p_ in sys.path if p_.endswith("src")) or "src")
            r = subprocess.run([sys.executable, "-c", code, p], capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        self.assertIn("no shapely", r.stdout)


class SceneOverridesAreLearnable(unittest.TestCase):
    def test_revision_log_tracks_scene_overrides(self):
        import tempfile
        from cadfabric.arch import practice_learning
        with tempfile.TemporaryDirectory() as d:
            e = practice_learning.record_revision(d, "rev1", "rev2", {"operations": []}, {"scene_overrides": {}},
                                                  {"scene_overrides": {"pendants": {"second_row": {"enabled": True}}}})
        self.assertEqual(e["overrides_changed"], ["scene_overrides"])
        self.assertEqual(practice_learning.OVERRIDE_TARGETS["scene_overrides"], "scene_build_rules.json")
        self.assertEqual(practice_learning._current_value("scene_overrides", ("pendants", "second_row", "enabled")), False)

