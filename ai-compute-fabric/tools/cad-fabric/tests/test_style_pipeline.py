"""Unit tests for CadFabric `style` (Industrial Styling & Class-A Surface-to-B-Rep Engine)."""
import io
import contextlib
import unittest
import numpy as np

from cadfabric import cli as root_cli, config
from cadfabric.style import (
    SubDCage,
    eval_structured_subd_grid,
    fit_class_a_bspline_surface,
    gordon_surface_grid,
    make_bside_screw_boss,
    make_class_a_flanged_panel,
    surface_curvature_stats,
)
from cadfabric.style.flange_bside import brep_fuse, is_valid_shape, shape_volume_mm3
from cadfabric.style.metrology import audit_cagd_surface_fairness, audit_dts_master_seam
from cadfabric.style.zebra_qa import audit_seam_continuity


class StylePipelineTests(unittest.TestCase):
    def test_config_allows_style_design_mode(self):
        clean, err = config.validate_settings({
            "url": "http://127.0.0.1:18080/v1/chat/completions",
            "model": "qwen",
            "planner": "nothink",
            "worker": "qwen",
            "design_mode": "style",
        })
        self.assertEqual(err, "")
        self.assertEqual(clean["design_mode"], "style")

    def test_cli_style_packs_runs(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = root_cli.main(["style", "packs"])
        self.assertEqual(rc, 0)
        self.assertIn("sport_touring_nt1100", buf.getvalue())

    def test_semi_sharp_subd_mirror_y0_tangent_and_crease(self):
        ctrl = np.array([
            [(0,   0.0, 900), (150,   0.0, 920), (300,   0.0, 880)],
            [(0,  80.0, 890), (150,  90.0, 910), (300,  70.0, 872)],
            [(0, 160.0, 840), (150, 175.0, 855), (300, 145.0, 830)],
            [(0, 190.0, 750), (150, 205.0, 760), (300, 175.0, 745)],
        ], dtype=np.float64)
        grid = eval_structured_subd_grid(ctrl, u_creases={2: 1.9}, mirror_u0_y0=True, levels=2)
        self.assertEqual(grid.shape, (13, 9, 3))
        # Row 0 must remain strictly locked on Y = 0.0
        self.assertLess(float(np.max(np.abs(grid[0, :, 1]))), 1e-9)
        stats = surface_curvature_stats(grid)
        self.assertGreater(stats["mean_curvature_rms_inv_m"], 0.1)

    def test_subd_general_quad_cage(self):
        verts = np.array([
            [0, 0, 0], [100, 0, 10], [100, 100, 20], [0, 100, 10],
            [200, 0, 0], [200, 100, 10],
        ], dtype=np.float64)
        cage = SubDCage(vertices=verts, quads=[(0, 1, 2, 3), (1, 4, 5, 2)])
        cage.set_crease(1, 2, 1.8)
        sub = cage.subdivide(levels=2)
        self.assertEqual(len(sub.quads), 32)

    def test_gordon_curve_network_and_bspline_fit(self):
        g0 = [(0, 180, 240), (150, 200, 220), (300, 195, 250)]
        g1 = [(0, 195, 310), (150, 220, 315), (300, 212, 330)]
        g2 = [(0, 190, 380), (150, 215, 410), (300, 205, 415)]
        u_prof = [[g0[i], g1[i], g2[i]] for i in range(3)]
        G = gordon_surface_grid(u_prof, [g0, g1, g2], nu_out=15, nv_out=13)
        self.assertEqual(G.shape, (15, 13, 3))
        surf = fit_class_a_bspline_surface(G)
        self.assertGreaterEqual(surf.UDegree(), 3)

    def test_flanged_class_a_panel_and_bside_boss_watertight(self):
        u = np.linspace(0, 240, 15)[:, None]
        v = np.linspace(0, 160, 15)[None, :]
        G = np.zeros((15, 15, 3), dtype=np.float64)
        G[..., 0] = u
        G[..., 1] = 200.0 + 22.0 * np.sin(np.pi * u / 240.0) * np.sin(np.pi * v / 160.0)
        G[..., 2] = 500.0 + v
        panel = make_class_a_flanged_panel(G, wall=3.0, flange_depth=8.5, outward_hint=(0, 1, 0))
        self.assertTrue(is_valid_shape(panel))
        vol_panel = shape_volume_mm3(panel)
        self.assertGreater(vol_panel, 90_000.0)

        boss = make_bside_screw_boss((120.0, 222.0, 580.0), (0.0, 1.0, 0.0), wall=3.0, boss_height=14.0)
        fused = brep_fuse(panel, boss)
        self.assertTrue(is_valid_shape(fused))
        self.assertGreater(shape_volume_mm3(fused), vol_panel)

    def test_seam_continuity_auditor(self):
        u1 = np.linspace(0, 100, 11)[:, None]
        u2 = np.linspace(102, 202, 11)[:, None]  # 2.0 mm factory parting gap!
        v = np.linspace(0, 120, 11)[None, :]
        A = np.stack([np.broadcast_to(u1, (11, 11)), np.full((11, 11), 220.0), np.broadcast_to(v, (11, 11))], axis=-1)
        B = np.stack([np.broadcast_to(u2, (11, 11)), np.full((11, 11), 220.0), np.broadcast_to(v, (11, 11))], axis=-1)
        res = audit_seam_continuity(A, "u1", B, "u0", outward_hint=(0, 1, 0))
        self.assertAlmostEqual(res["mean_seam_gap_mm"], 2.0, places=1)
        self.assertAlmostEqual(res["mean_normal_dev_deg"], 0.0, places=2)
        self.assertTrue(res["g1_pass"])

        dts = audit_dts_master_seam(A, "u1", B, "u0", outward_hint=(0, 1, 0))
        self.assertTrue(dts["ok"])
        self.assertAlmostEqual(dts["gap_mean_mm"], 2.0, places=1)
        self.assertLessEqual(dts["flushness_p95_mm"], 0.05)

    def test_cagd_fairness_detects_flat_oil_canning_vs_taut_crown(self):
        u = np.linspace(0, 200, 15)[:, None]
        v = np.linspace(0, 150, 15)[None, :]
        flat_slab = np.stack([np.broadcast_to(u, (15, 15)), np.full((15, 15), 200.0), np.broadcast_to(v, (15, 15))], axis=-1)
        crowned   = np.stack([np.broadcast_to(u, (15, 15)), 200.0 + 18.0 * np.sin(np.pi * u / 200.0) * np.sin(np.pi * v / 150.0), np.broadcast_to(v, (15, 15))], axis=-1)
        res_bad = audit_cagd_surface_fairness({"FLAT": flat_slab})
        res_ok  = audit_cagd_surface_fairness({"CROWN": crowned})
        self.assertFalse(res_bad["ok"])
        self.assertGreater(res_bad["panels"]["FLAT"]["flat_oil_canning_pct"], 90.0)
        self.assertTrue(res_ok["ok"])


class StyleFitAndAsBuiltTests(unittest.TestCase):
    """The product-neutral fit stage and the as-built part audit (simple boxes and tubes, no motorcycle)."""

    def setUp(self):
        from cadfabric.style import fit
        from cadfabric.style.flange_bside import brep_box, brep_compound, brep_tube
        self.fit, self.box, self.compound, self.tube = fit, brep_box, brep_compound, brep_tube

    def _n(self, shape):
        return len(self.fit._solids(shape))

    def test_split_join_standoff(self):
        two = self.compound([self.box(10, 10, 10, center=(0, 0, 0)), self.box(10, 10, 10, center=(30, 0, 0))])
        target = self.box(10, 10, 10, center=(0, 0, 40))
        parts, acts = self.fit.apply({"PAIR": two, "LOOSE": two, "HANG": self.box(10, 10, 10)}, {"FRAME_1": target},
                                     {"split": ["PAIR"], "join": [{"part": "LOOSE", "d": 4}],
                                      "standoffs": [{"part": "HANG", "to": "FRAME_*", "d": 4}]}, log=lambda s: None)
        self.assertIn("PAIR_1", parts); self.assertIn("PAIR_2", parts); self.assertNotIn("PAIR", parts)
        self.assertEqual(self._n(parts["LOOSE"]), 1)
        d, _, _ = self.fit._nearest(parts["HANG"], target)
        self.assertLess(d, 0.05)                      # the rod reaches the support
        self.assertTrue(all(a["ok"] for a in acts))

    def test_clear_fills_the_bore_and_checks_the_volume(self):
        from cadfabric.style.flange_bside import shape_volume_mm3 as vol
        import math
        slab = self.box(100, 100, 60, center=(0, 0, 0))
        pipe = self.tube(30.0, 24.0, 200.0, at=(-100, 0, 0), axis=(1, 0, 0))
        parts, acts = self.fit.apply({"SLAB": slab}, {"P_1": pipe}, {"clear": [{"part": "SLAB", "of": "P_*"}]}, log=lambda s: None)
        out = parts["SLAB"]
        # the whole 30 mm cylinder goes, bore included (a plain cut of the open tube leaves a 24 mm core in the bore)
        self.assertAlmostEqual(vol(out), vol(slab) - math.pi * 15.0 ** 2 * 100.0, delta=0.01 * vol(slab))
        self.assertEqual(self._n(out), 1)
        from OCP.BRepClass3d import BRepClass3d_SolidClassifier
        from OCP.TopAbs import TopAbs_IN
        from OCP.gp import gp_Pnt
        c = BRepClass3d_SolidClassifier(out, gp_Pnt(0, 0, 0), 1e-6)
        self.assertNotEqual(c.State(), TopAbs_IN)     # nothing left inside the tube's bore
        self.assertTrue(any(a["step"] == "clear" and a["ok"] for a in acts))

    def test_part_problems_reports_every_multi_solid_part_including_mirrors(self):
        from cadfabric.style.asbuilt import part_problems
        two = self.compound([self.box(10, 10, 10), self.box(10, 10, 10, center=(30, 0, 0))])
        bad = part_problems({"ONE": self.box(5, 5, 5), "X_L": two, "X_R": two})
        self.assertEqual(sorted(bad), ["X_L", "X_R"])

    def test_cut_that_leaves_loose_pieces_is_recorded(self):
        from cadfabric.style.flange_bside import KERNEL_NOTES, brep_cut
        KERNEL_NOTES.clear()
        bar = self.box(100, 10, 10)
        brep_cut(bar, self.box(2, 20, 20, center=(30, 0, 0)))          # leaves a 19 mm end piece, dropped
        self.assertTrue(any("loose pieces" in n for n in KERNEL_NOTES), KERNEL_NOTES)

    def test_fit_rules_refuse_unknown_steps(self):
        import json, os, tempfile
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "style_fit.json"), "w") as f:
            json.dump({"glue": []}, f)
        with self.assertRaises(ValueError):
            self.fit.load(d)
        self.assertEqual(self.fit.load(tempfile.mkdtemp()), {})


if __name__ == "__main__":
    unittest.main()

