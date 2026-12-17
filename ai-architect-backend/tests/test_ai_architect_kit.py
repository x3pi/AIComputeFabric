"""Kit of parts (arch/kit): wall openings, casing sweep, mesh QA, rules layering. Pure Python, no Blender."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from ai_architect_backend.arch.kit import mesh_qa, wall_opening as W  # noqa: E402
from ai_architect_backend.arch.kit.meshplan import MeshPlan  # noqa: E402
from ai_architect_backend.arch.kit.rules import load_kit_rules  # noqa: E402


def _shell_volumes(plan: MeshPlan) -> dict:
    vols: dict = {}
    for f, sh in zip(plan.faces, plan.shells):
        p0 = plan.verts[f[0]]
        for i in range(1, len(f) - 1):
            p1, p2 = plan.verts[f[i]], plan.verts[f[i + 1]]
            cx = (p1[1] * p2[2] - p1[2] * p2[1], p1[2] * p2[0] - p1[0] * p2[2], p1[0] * p2[1] - p1[1] * p2[0])
            vols[sh] = vols.get(sh, 0.0) + (p0[0] * cx[0] + p0[1] * cx[1] + p0[2] * cx[2]) / 6.0
    return vols


WIN = {"id": "W1", "kind": "window", "x0": 0.6, "x1": 2.4, "z0": 0.9, "z1": 2.3}
DOOR = {"id": "D1", "kind": "door", "x0": 3.0, "x1": 3.9, "z0": 0.0, "z1": 2.2}
CLEAN_KEYS = ("non_finite_verts", "zero_area_faces", "nonmanifold_edges", "flipped_edges", "open_edges")


def _cube() -> MeshPlan:
    p = MeshPlan()
    p.box((0, 0, 0), (1, 1, 1), "x", "c")
    return p


class TestKitWallOpening(unittest.TestCase):
    def setUp(self):
        self.rules = load_kit_rules({})

    def test_wall_with_window_and_door_is_closed_and_manifold(self):
        plan, rep = W.plan_wall_with_openings(4.5, 3.3, 0.22, [WIN, DOOR], self.rules)
        d = mesh_qa.plan_defects(plan, self.rules["mesh_qa"])
        for k in CLEAN_KEYS:                       # every shell (wall, frames, panes, sill) is closed + oriented
            self.assertEqual(d[k], 0, k)
        self.assertTrue(mesh_qa.gate_report({"wall": d}, self.rules["mesh_qa"])["ok"])
        for key in ("reveal_jamb", "reveal_head", "reveal_sill", "frame", "glass", "sill", "mullion"):
            self.assertGreater(rep["groups"].get(key, 0), 0, key)
        self.assertEqual(rep["issues"], [])

    def test_wall_volume_is_slab_minus_holes(self):
        L, H, T = 4.5, 3.3, 0.22
        plan, _ = W.plan_wall_with_openings(L, H, T, [WIN, DOOR], self.rules)
        vols = _shell_volumes(plan)
        holes = sum((o["x1"] - o["x0"]) * (o["z1"] - o["z0"]) for o in (WIN, DOOR))
        self.assertAlmostEqual(vols["wall"], (L * H - holes) * T, places=9)
        self.assertEqual([k for k, v in vols.items() if v <= 0], [])

    def test_door_has_no_sill_window_has_sill_and_recessed_glass(self):
        _, rep = W.plan_wall_with_openings(4.5, 3.3, 0.22, [WIN, DOOR], self.rules)
        by_id = {o["id"]: o for o in rep["openings"]}
        self.assertTrue(by_id["W1"]["sill"])
        self.assertFalse(by_id["D1"]["sill"])
        R = self.rules["opening"]
        self.assertAlmostEqual(by_id["W1"]["reveal_depth_to_glass_m"], R["frame_setback_m"] + R["frame_depth_m"] / 2, places=6)
        self.assertEqual((by_id["W1"]["bays"], by_id["W1"]["panes"]), (2, 2))   # 1.8 m wide, 1.5 m max pane

    def test_overlapping_and_tiny_openings_are_skipped_with_issue(self):
        bad = dict(WIN, id="W2", x0=1.0, x1=1.8)
        tiny = {"id": "T", "kind": "window", "x0": 4.0, "x1": 4.02, "z0": 1.0, "z1": 1.5}
        _, rep = W.plan_wall_with_openings(4.5, 3.3, 0.22, [WIN, bad, tiny], self.rules)
        self.assertEqual({i["opening"] for i in rep["issues"]}, {"W2", "T"})
        self.assertEqual([o["id"] for o in rep["openings"]], ["W1"])

    def test_casing_from_style_is_closed_and_outward(self):
        r = load_kit_rules({"architectural_plan": {"style_id": "tan_co_dien"}})
        self.assertEqual(r["opening"]["casing"]["profile"], "casing_bead_100")   # concave profile
        plan, rep = W.plan_wall_with_openings(4.5, 3.3, 0.22, [WIN, DOOR], r)
        d = mesh_qa.plan_defects(plan, r["mesh_qa"])
        for k in CLEAN_KEYS:
            self.assertEqual(d[k], 0, k)
        cas = {o["id"]: o["casing"] for o in rep["openings"]}
        self.assertEqual((cas["W1"]["sides"], cas["D1"]["sides"]), ("no_bottom", "all"))
        vols = _shell_volumes(plan)
        self.assertGreater(vols["W1_casing"], 0)
        self.assertGreater(vols["D1_casing"], 0)

    def test_modern_style_has_no_casing(self):
        _, rep = W.plan_wall_with_openings(4.5, 3.3, 0.22, [WIN], self.rules)
        self.assertIsNone(rep["openings"][0]["casing"])

    def test_kit_overrides_from_spec_win(self):
        r = load_kit_rules({"kit_overrides": {"opening": {"frame_setback_m": 0.1}}})
        self.assertEqual(r["opening"]["frame_setback_m"], 0.1)
        self.assertEqual(r["opening"]["frame_width_m"], self.rules["opening"]["frame_width_m"])

    def test_spec_openings_conversion(self):
        ops = [{"id": "O1", "host_wall_id": "WA", "offset_mm": 500, "width_mm": 1200, "height_mm": 1400, "sill_height_mm": 900},
               {"id": "O2", "host_wall_id": "WB", "offset_mm": 0, "width_mm": 900, "height_mm": 2100}]
        out = W.spec_wall_openings({"id": "WA"}, ops)
        self.assertEqual(len(out), 1)
        self.assertAlmostEqual(out[0]["x0"], 0.5)
        self.assertAlmostEqual(out[0]["x1"], 1.7)
        self.assertAlmostEqual(out[0]["z0"], 0.9)
        self.assertAlmostEqual(out[0]["z1"], 2.3)


class TestKitMeshQA(unittest.TestCase):
    """Break a good mesh and expect the check to fire (mutation-style)."""

    def test_clean_cube(self):
        d = mesh_qa.plan_defects(_cube())
        for k in CLEAN_KEYS:
            self.assertEqual(d[k], 0, k)

    def test_detects_flipped_face(self):
        p = _cube()
        p.faces[0] = tuple(reversed(p.faces[0]))
        self.assertEqual(mesh_qa.plan_defects(p)["flipped_edges"], 4)

    def test_detects_open_and_nonmanifold(self):
        p = _cube()
        del p.faces[0]
        self.assertEqual(mesh_qa.plan_defects(p)["open_edges"], 4)
        p = _cube()
        p.faces.append(p.faces[0])
        self.assertEqual(mesh_qa.plan_defects(p)["nonmanifold_edges"], 4)

    def test_detects_zero_area_and_nan(self):
        p = _cube()
        a, b = p.vert((5, 5, 5)), p.vert((6, 5, 5))
        p.faces.append((a, b, a))
        self.assertEqual(mesh_qa.plan_defects(p)["zero_area_faces"], 1)
        p = _cube()
        p.verts[0] = (math.nan, 0.0, 0.0)
        self.assertEqual(mesh_qa.plan_defects(p)["non_finite_verts"], 1)
        rep = mesh_qa.gate_report({"c": mesh_qa.plan_defects(p)})
        self.assertFalse(rep["ok"])

    def test_open_edges_ok_for_planes(self):
        d = {"open_edges": 4}
        self.assertEqual(mesh_qa.gate_report({"g": d}, kinds={"g": "glass_plane"})["warnings"], 0)
        self.assertEqual(mesh_qa.gate_report({"g": d})["warnings"], 1)


if __name__ == "__main__":
    unittest.main()
