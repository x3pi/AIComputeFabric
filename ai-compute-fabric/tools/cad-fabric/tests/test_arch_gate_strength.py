"""Gate strength by spec mutation (arch/spec_mutate.py): every rule broken by 1 mm must be caught by its gate, every change kept
1 mm inside must pass, on several generated houses; and the measurement itself must notice a weakened gate. Needs the arch kernel."""
import copy, importlib.util, json, os, tempfile, unittest

HAS_ARCH_KERNEL = all(importlib.util.find_spec(m) is not None for m in ("ifcopenshell", "ifctester", "shapely", "ortools", "ezdxf"))
if HAS_ARCH_KERNEL:
    from cadfabric.arch import arch_checks, nl_planner, spec_mutate

HOUSES = ({"width_mm": 5000, "depth_mm": 18000, "floors": 4}, {"width_mm": 4000, "depth_mm": 15000, "floors": 3},
          {"width_mm": 6000, "depth_mm": 20000, "floors": 5})


@unittest.skipUnless(HAS_ARCH_KERNEL, "needs the arch kernel (.venv-arch)")
class GateStrength(unittest.TestCase):
    def test_every_gate_catches_a_rule_broken_by_one_mm_and_no_false_alarm(self):
        for dims in HOUSES:
            m = spec_mutate.measure(nl_planner.synthesize_shophouse_spec(dims))
            self.assertTrue(m["baseline_ok"], dims)
            self.assertEqual(sorted(m["by_gate"]), ["A1", "A2", "A3", "A4", "A5", "A6"], dims)      # every gate is exercised
            self.assertEqual(m["survivors"], [], dims)
            self.assertEqual(m["false_alarms"], [], dims)
            self.assertGreater(m["inside"], 0)

    def test_the_measurement_notices_a_weakened_gate(self):
        spec = nl_planner.synthesize_shophouse_spec(HOUSES[0])
        R = arch_checks.load_design_rules()
        loose = copy.deepcopy(R); loose["stair_riser_mm"] = dict(R["stair_riser_mm"], max=R["stair_riser_mm"]["max"] + 5)
        m = spec_mutate.measure(spec, rules=R, gates=lambda s: arch_checks.run_all_arch_checks(s, rules=loose))
        self.assertTrue(m["survivors"]); self.assertTrue(all("riser" in x["mutant"] for x in m["survivors"]))
        strict = copy.deepcopy(R); strict["stair_headroom_min_mm"] = R["stair_headroom_min_mm"] + 5
        m = spec_mutate.measure(spec, rules=R, gates=lambda s: arch_checks.run_all_arch_checks(s, rules=strict))
        self.assertTrue(any("headroom just inside" in x["mutant"] for x in m["false_alarms"]))

    def test_company_rules_override_and_unknown_rule_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "design_rules.json"), "w", encoding="utf-8") as f:
                json.dump({"rules": {"stair_riser_mm": {"max": 170}, "stair_headroom_min_mm": 2200}}, f)
            R = arch_checks.load_design_rules(d)
            self.assertEqual(R["stair_riser_mm"], {"min": 140, "max": 170}); self.assertEqual(R["stair_headroom_min_mm"], 2200)
            with open(os.path.join(d, "design_rules.json"), "w", encoding="utf-8") as f:
                json.dump({"rules": {"stair_risr_mm": 1}}, f)
            with self.assertRaises(ValueError):
                arch_checks.load_design_rules(d)


if __name__ == "__main__":
    unittest.main()
