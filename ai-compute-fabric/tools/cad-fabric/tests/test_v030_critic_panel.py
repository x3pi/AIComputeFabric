"""Phase B (0.30): critic panel (median of N runs), significance vs previous panel, ASSUMED-gate exclusion, A/B label."""
import os
import tempfile
import unittest

from PIL import Image

from cadfabric.arch.archviz import qa


def _r(total, geo=10.0, txt="x"):
    return {"total_score_100": total, "rubric_breakdown": {"geometry_fidelity": geo, "material_pbr": total / 10},
            "remaining_limitations_vi": [txt], "score_meaningful": True}


class Panel(unittest.TestCase):
    def test_median_and_text_from_median_run(self):
        out = qa.aggregate_critic_panel([_r(55, txt="a"), _r(60, 14, txt="b"), _r(57, 12, txt="c")], 85)
        self.assertEqual(out["total_score_100"], 57)
        self.assertEqual(out["remaining_limitations_vi"], ["c"])
        self.assertEqual(out["panel"]["spread"], 5.0)
        self.assertEqual(out["panel"]["totals"], [55.0, 57.0, 60.0])
        self.assertEqual(out["rubric_breakdown"]["geometry_fidelity"], 12.0)
        self.assertFalse(out["meets_target"])

    def test_failed_runs_are_ignored(self):
        out = qa.aggregate_critic_panel([{"total_score_100": None}, _r(58), _r(62)], 60)
        self.assertEqual(out["panel"]["scored"], 2)
        self.assertEqual(out["total_score_100"], 60.0)
        self.assertTrue(out["meets_target"])
        self.assertEqual(qa.aggregate_critic_panel([{"total_score_100": None}])["panel"]["scored"], 0)

    def test_significance_needs_more_than_the_noise_band(self):
        prev = {"median": 57, "spread": 4}
        small = qa.aggregate_critic_panel([_r(59), _r(60), _r(61)], 85, prev)["panel"]
        self.assertEqual(small["delta_vs_previous"], 3.0)
        self.assertFalse(small["significant"])
        big = qa.aggregate_critic_panel([_r(63), _r(64), _r(65)], 85, prev)["panel"]
        self.assertTrue(big["significant"])


class Meaningful(unittest.TestCase):
    def test_assumed_gate_does_not_void_score(self):
        gates = {"gates": [{"gate": "G01_input_integrity", "status": "PASS", "ok": True},
                           {"gate": "G12_scene_composition", "status": "FAIL", "ok": False}]}
        r = qa.normalize_critic_result({"total_score_100": 50, "rubric_breakdown": {}}, gates, {})
        self.assertTrue(r["score_meaningful"])
        gates["gates"][0] = {"gate": "G01_input_integrity", "status": "FAIL", "ok": False}
        r = qa.normalize_critic_result({"total_score_100": 50, "rubric_breakdown": {}}, gates, {})
        self.assertFalse(r["score_meaningful"])
        self.assertEqual(r["failed_hard_gates"], ["G01_input_integrity"])


class ABSheet(unittest.TestCase):
    def test_previous_run_label(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = os.path.join(d, "a"), os.path.join(d, "b")
            os.makedirs(a)
            os.makedirs(b)
            for x in (a, b):
                Image.new("RGB", (40, 30), (120, 120, 120)).save(os.path.join(x, "01_facade_shift_lens.png"))
            out = qa.build_before_after_contact_sheet(a, b, os.path.join(d, "ab.png"), "LẦN ARCHVIZ TRƯỚC")
            self.assertTrue(out and os.path.isfile(out))


if __name__ == "__main__":
    unittest.main()
