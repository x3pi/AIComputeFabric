"""12-09 (0.35) stair outer edges and landing support (stair_studio.stair_edge_treatment), wave-fold curtains.

A reviewer criticised the stair corner of the restaurant: flight 1 and the landing had a bare open edge over the
corridor (no guard, no stringer) and the landing stopped 50 mm short of the rear wall with nothing carrying it."""
import ast
import copy
import json
import os
import unittest

from cadfabric.arch import arch_checks, stair_studio
from cadfabric.arch.design_rules import load_design_rules

R = load_design_rules()
SRC = os.path.join(os.path.dirname(__file__), "..", "src", "cadfabric")


def _core(columns=True, door_h=2200, door_off=2150):
    """5 m lot, U stair x 3100..4800 against the east wall (x 4900) and the rear partition (y 11650), corridor
    on its west side, rear-room door in the partition beside the landing. One storey 4200 (25 risers)."""
    walls = [
        {"id": "W-E", "storey_id": "F1", "start_mm": [4900, 0], "end_mm": [4900, 16500], "thickness_mm": 200},
        {"id": "W-W", "storey_id": "F1", "start_mm": [100, 0], "end_mm": [100, 16500], "thickness_mm": 200},
        {"id": "W-R", "storey_id": "F1", "start_mm": [200, 11650], "end_mm": [4800, 11650], "thickness_mm": 100},
    ]
    st = {"id": "ST", "storey_id": "F1", "rect_mm": [3100, 6590, 1700, 4960], "layout": "u_turn_y", "tread_depth_mm": 290,
          "flight_width_mm": 790, "well_gap_mm": 120, "landing_depth_mm": 900, "num_risers": 25, "total_rise_mm": 4200,
          "riser_height_mm": 168.0, "flight1_risers": 15, "flight1_risers_of": 25}
    spec = {"site": {"width_mm": 5000}, "storeys": [{"id": "F1", "elevation_mm": 0, "height_mm": 4200}, {"id": "F2", "elevation_mm": 4200, "height_mm": 3600}],
            "walls": walls, "stairs": [st], "slabs": [], "spaces": [],
            "openings": [{"id": "D-R", "storey_id": "F1", "host_wall_id": "W-R", "kind": "door", "offset_mm": door_off, "width_mm": 900, "height_mm": door_h}],
            "columns": [{"id": c, "storey_id": "F1", "center_mm": xy} for c, xy in (("A3", [100, 11650]), ("B3", [4900, 11650]))] if columns else []}
    return spec, st


def _edges(spec, st):
    return stair_studio.stair_edge_treatment(st, spec, 0.0, float(st["total_rise_mm"]), R)


class OpenEdges(unittest.TestCase):
    def test_only_the_corridor_side_gets_a_guard(self):
        spec, st = _core()
        g = _edges(spec, st)["guards"]
        self.assertEqual(len(g), 1, g)
        xs = {round(p[0]) for p in g[0]["points"]}
        self.assertEqual(xs, {3135})                                    # 35 mm inside the west edge
        self.assertEqual(g[0]["max_drop_mm"], 2520)
        zs = [p[2] for p in g[0]["points"]]
        self.assertEqual(max(zs), 2520.0)                                # up to the landing top
        self.assertLess(min(zs), 200.0)                                  # from the first tread
        self.assertEqual(g[0]["outward"], (-1.0, 0.0))

    def test_a_wall_along_the_edge_removes_the_guard(self):
        spec, st = _core()
        spec["walls"].append({"id": "W-U", "storey_id": "F1", "start_mm": [3050, 6500], "end_mm": [3050, 11600], "thickness_mm": 100})
        self.assertEqual(_edges(spec, st)["guards"], [])

    def test_low_edge_needs_no_guard(self):
        spec, st = _core()
        R2 = dict(R, stair_guard_min_drop_mm=3000)                       # rule from data: nothing drops 3 m
        self.assertEqual(stair_studio.stair_edge_treatment(st, spec, 0.0, 4200.0, R2)["guards"], [])


class LandingSupport(unittest.TestCase):
    def test_beam_spans_column_to_column_on_the_wall_behind_the_landing(self):
        spec, st = _core()
        (bm,) = _edges(spec, st)["landing_beams"]
        self.assertEqual((bm["wall"], bm["kind"], bm["span_mm"]), ("W-R", "column_to_column", 4800))
        x0, y0, z0, x1, y1, z1 = bm["box_mm"]
        self.assertLessEqual(y0, 11550)                                  # closes the 50 mm gap to the landing slab
        self.assertEqual((z0, z1), (2520 - 300, 2520))
        self.assertEqual(stair_studio.stair_door_clashes(st, spec, R), [])   # door head 2200 < beam underside 2220

    def test_a_door_taller_than_the_beam_underside_is_a_clash(self):
        spec, st = _core(door_h=2300)
        parts = {c["part"] for c in stair_studio.stair_door_clashes(st, spec, R)}
        self.assertIn("dầm chiếu nghỉ", parts)

    def test_door_away_from_the_landing_shortens_the_beam_onto_a_post(self):
        spec, st = _core(door_h=2300, door_off=300)                     # door x 500..1400, far from the landing
        (bm,) = _edges(spec, st)["landing_beams"]
        self.assertEqual(bm["kind"], "landing_edge")
        self.assertEqual(round(bm["box_mm"][0]), 3100)
        self.assertEqual(len(bm["posts_mm"]), 1)                         # free west end on a stair post, east end on B3
        self.assertNotIn("dầm chiếu nghỉ", {c["part"] for c in stair_studio.stair_door_clashes(st, spec, R)})

    def test_without_a_frame_the_wall_carries_the_beam(self):
        spec, st = _core(columns=False, door_h=2300, door_off=300)
        (bm,) = _edges(spec, st)["landing_beams"]
        self.assertEqual((bm["kind"], bm["posts_mm"]), ("on_wall", []))

    def test_planner_raises_the_landing_then_falls_back_to_a_shallow_beam(self):
        spec, st = _core(door_h=2300)
        log = stair_studio.raise_landings_over_doors(spec, R)
        self.assertTrue(log and log[0]["fixed"], log)
        self.assertEqual(stair_studio.stair_door_clashes(st, spec, R), [])
        spec, st = _core(door_h=2300)
        log = stair_studio.raise_landings_over_doors(spec, dict(R, stair_well_extend_max_mm=0, stair_landing_beam_h_min_mm=200))
        if log[0]["fixed"] and st.get("landing_beam_h_mm"):
            self.assertGreaterEqual(st["landing_beam_h_mm"], 200)
            self.assertIn("kỹ sư kết cấu", log[0]["note"])

    def test_landing_with_no_wall_is_an_error(self):
        spec, st = _core()
        ok_err, notes = arch_checks.stair_edge_issues(st, spec, R)
        self.assertEqual(ok_err, [])
        self.assertTrue(any("lan can" in n for n in notes) and any("dầm chiếu nghỉ" in n for n in notes), notes)
        bad = copy.deepcopy(spec)
        bad["walls"] = [w for w in bad["walls"] if w["id"] not in ("W-R", "W-E")]
        err, _ = arch_checks.stair_edge_issues(bad["stairs"][0], bad, R)
        self.assertEqual(len(err), 1)
        self.assertIn("không có dầm chiếu nghỉ", err[0])

    def test_rules_are_data(self):
        with open(os.path.join(SRC, "arch_libraries", "norms_materials", "design_rules_vn.json"), encoding="utf-8") as f:
            rules = json.load(f)["rules"]
        for k in ("stair_guard_min_drop_mm", "stair_guard_height_mm", "stair_wall_contact_tol_mm", "stair_landing_beam_b_mm",
                  "stair_landing_beam_h_mm", "stair_landing_beam_h_min_mm", "stair_open_side_stringer"):
            self.assertIn(k, rules)
            self.assertTrue(rules[k]["source"])


def _load_fn(path, name):
    tree = ast.parse(open(path, encoding="utf-8").read())
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    ns = {"math": __import__("math")}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), path, "exec"), ns)
    return ns[name]


class WaveCurtain(unittest.TestCase):
    rows = staticmethod(_load_fn(os.path.join(SRC, "arch", "blender_arch.py"), "curtain_wave_rows"))
    RULE = {"folds": {"amplitude_m": 0.035, "amplitude_jitter": 0.35, "samples_per_fold": 10, "hem_flare": 0.35, "heading_pinch": 0.55,
                      "rows": [0.0, 0.5, 0.97, 1.0]}}

    def test_folds_are_a_continuous_wave_across_the_run(self):
        rows = self.rows(0.0, 1.2, 0.12, self.RULE)
        v, pts = rows[1]
        self.assertEqual(len(pts), 10 * 10 + 1)                         # 10 folds x 10 samples
        self.assertAlmostEqual(pts[0][0], 0.0)
        self.assertAlmostEqual(pts[-1][0], 1.2)
        signs = sum(1 for (_, a), (_, b) in zip(pts, pts[1:]) if a * b < 0)
        self.assertGreaterEqual(signs, 18)                               # it really undulates

    def test_folds_differ_hem_flares_heading_pinches(self):
        rows = {v: p for v, p in self.rows(0.0, 1.2, 0.12, self.RULE)}
        peaks = [max(abs(d) for _, d in rows[0.5][i * 10:(i + 1) * 10 + 1]) for i in range(10)]
        self.assertGreater(max(peaks) - min(peaks), 0.005)              # not identical slats
        amp = lambda v: max(abs(d) for _, d in rows[v])
        self.assertGreater(amp(0.0), amp(0.5))                           # deeper at the hem
        self.assertLess(amp(0.97), amp(0.5))                             # gathered at the heading tape

    def test_library_has_fold_data(self):
        with open(os.path.join(SRC, "arch_libraries", "norms_materials", "scene_build_rules.json"), encoding="utf-8") as f:
            sc = json.load(f)["sheer_curtain"]
        self.assertGreater(sc["folds"]["amplitude_m"], 0)


if __name__ == "__main__":
    unittest.main()


class PatchUsesGeometryStack(unittest.TestCase):
    """Regression: the app host has no shapely; an interior patch undid rev1's raised landings (gate A3 failed)."""

    def test_patch_goes_to_sandbox_without_shapely(self):
        import importlib.util
        from unittest import mock
        from cadfabric.arch import engine
        real = importlib.util.find_spec
        with mock.patch.object(importlib.util, "find_spec", side_effect=lambda m, *a: None if m == "shapely" else real(m, *a)), \
                mock.patch.object(engine, "_run_in_sandbox", return_value={"ok": 1}) as sb, \
                mock.patch.object(engine, "apply_spec_patch") as local:
            out = engine.apply_patch_with_geometry({"a": 1}, {"operations": []})
        sb.assert_called_once()
        local.assert_not_called()
        self.assertEqual(out, {"ok": 1})

    def test_patch_in_process_with_shapely(self):
        from unittest import mock
        from cadfabric.arch import engine
        with mock.patch.object(engine, "_run_in_sandbox") as sb, \
                mock.patch.object(engine, "apply_spec_patch", return_value={"x": 2}) as local:
            out = engine.apply_patch_with_geometry({"a": 1}, {"operations": []})
        sb.assert_not_called()
        self.assertEqual(out, {"x": 2})
