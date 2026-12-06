"""route="auto": a simple design is planned by the local model; the advisor only fixes what fails."""
import json, os, shutil, tempfile, unittest

from cadfabric.mech import engine
from tests.test_mech import FakeBox, GOOD, BAD, STEPS

REQS = {"requirements": [
    {"id": "R1", "text": "plate 10 mm", "check": "bbox", "part": "plate", "size": [10, 10, 2], "tol": 0.1},
    {"id": "R2", "text": "pin 4 mm", "check": "bbox", "part": "pin", "size": [4, 4, 8], "tol": 0.1},
]}


class Route(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.calls = []
        self.write("spec.md", "a plate and a pin")
        self.write("requirements.json", json.dumps(REQS))

    def tearDown(self):
        shutil.rmtree(self.dir)

    def write(self, name, text):
        with open(os.path.join(self.dir, name), "w", encoding="utf-8") as f:
            f.write(text)

    def project(self, worker=(), strong=(), local=(), **opt):
        queues = {"worker": list(worker), "strong": list(strong), "local": list(local)}

        def make(who, usd):
            def f(system, user, stage=None):
                if who == "worker":                                          # the local builder gets no stage: read the task from the prompt
                    stage = user.split("TASK `", 1)[1].split("`", 1)[0]
                self.calls.append((who, stage))
                return queues[who].pop(0), {"usd": usd, "output": 1}
            return f

        return engine.Project(self.dir, make("worker", 0), make("strong", 1.0), FakeBox, log=lambda m: None,
                              local=make("local", 0), **opt)

    def who(self, prefix):
        return [w for w, st in self.calls if str(st or "").startswith(prefix)]

    # ---- the judgement
    def test_few_parts_and_no_mechanism_is_simple(self):
        c = self.project().complexity()
        self.assertTrue(c["simple"], c)
        self.assertEqual((c["parts"], c["reqs"]), (2, 2))

    def test_a_mechanism_word_purchased_parts_or_no_checks_make_it_complex(self):
        self.write("spec.md", "a plate and a pin turning in a bearing")
        self.assertFalse(self.project().complexity()["simple"])
        self.write("spec.md", "một tấm và một chốt có khớp quay")
        self.assertFalse(self.project().complexity()["simple"])
        self.write("spec.md", "a plate and a pin")
        self.write("hw.py", "M3 = 1\n")
        self.assertFalse(self.project().complexity()["simple"])
        os.remove(os.path.join(self.dir, "hw.py"))
        os.remove(os.path.join(self.dir, "requirements.json"))
        self.assertFalse(self.project().complexity()["simple"])

    def test_an_engine_design_is_always_complex(self):
        for words in ("thiết kế động cơ 2 xi lanh", "a small engine with a piston and a crankshaft", "hộp số 3 cấp"):
            self.write("spec.md", words)
            self.assertFalse(self.project().complexity()["simple"], words)

    def test_settings_default_to_the_advisor_route_and_auto_is_opt_in(self):
        from cadfabric import config
        self.assertEqual(config.DEFAULTS["mech_route"], "advisor")
        ok = lambda v: config.validate_settings(dict(config.DEFAULTS, mech_route=v))[0]["mech_route"]
        self.assertEqual((ok(None), ok("bogus"), ok("auto"), ok("advisor")), ("advisor", "advisor", "auto", "advisor"))

    def test_more_parts_than_the_limit_is_complex(self):
        reqs = {"requirements": [{"id": "R%d" % i, "text": "t", "check": "bbox", "part": "p%d" % i, "size": [1, 1, 1], "tol": 0.1} for i in range(4)]}
        self.write("requirements.json", json.dumps(reqs))
        c = self.project().complexity()
        self.assertFalse(c["simple"]); self.assertIn("4 chi tiết", c["reasons"][0])

    # ---- planning
    def test_auto_and_simple_the_local_model_writes_the_checks_and_the_advisor_takes_over_when_it_cannot(self):
        self.write("spec.md", "a plate and a pin, wall thickness 2 mm")     # these words ask for check_auto.py
        events = []
        p = self.project(local=["not a checker", "still not a checker"] + STEPS,
                         strong=["advisor checker 1", "advisor checker 2"], route="auto", auto_check=True)
        p.on_event = lambda k, **kw: events.append(kw.get("text", ""))
        self.assertTrue(p._needs_auto_checks())
        p.plan()
        self.assertEqual(self.who("spec-autocheck"), ["local", "local", "strong", "strong"])
        self.assertEqual(self.who("plan-"), ["local", "local"])                  # the plan stays with the local model
        self.assertTrue(any("bộ kiểm riêng" in t and "cố vấn" in t for t in events))
        self.assertEqual(p.state["route"]["by"], "local")
        self.assertTrue(all(c["usd"] == 0 for c in p.state["calls"] if c["stage"].startswith("plan-")))   # Qwen planned for free
        self.assertFalse(p._local_plan)                                  # only for that plan

    def test_default_route_keeps_the_advisor_planning(self):
        p = self.project(strong=STEPS)
        p.plan()
        self.assertEqual(self.who("plan-"), ["strong", "strong"])
        self.assertEqual(p.state["route"]["by"], "advisor")

    def test_complex_design_under_auto_is_planned_by_the_advisor(self):
        self.write("spec.md", "a gearbox: a plate and a pin")
        p = self.project(strong=STEPS, route="auto")
        p.plan()
        self.assertEqual(self.who("plan-"), ["strong", "strong"])

    def test_a_local_plan_that_cannot_be_used_goes_to_the_advisor(self):
        p = self.project(local=["no code", "still no code"], strong=STEPS, route="auto")
        p.plan()
        self.assertEqual(self.who("plan-"), ["local", "local", "strong", "strong"])
        self.assertIn("fallback", p.state["route"])

    # ---- building
    def test_simple_ladder_two_identical_failures_then_teacher_hint_one_more_try_then_teacher_writes(self):
        p = self.project(local=STEPS, worker=[BAD % "plate", BAD % "plate", BAD % "plate", GOOD % "pin"],
                         strong=["use a fillet", GOOD % "plate"], route="auto")
        p.plan()
        os.remove(os.path.join(self.dir, "requirements.json"))       # the fake sandbox grades check lists only; the route chosen stays
        p.approve()
        FakeBox.grades = [3]
        r = p.run()
        self.assertEqual(r["grade"]["passed"], 3)
        builds = [(w, st) for w, st in self.calls if st in ("plate", "pin")]
        self.assertEqual(builds, [("worker", "plate"), ("worker", "plate"), ("worker", "plate"), ("strong", "plate"), ("worker", "pin")])
        stages = [st for _, st in self.calls]
        self.assertEqual(stages.count("advice-plate"), 1)
        self.assertLess(stages.index("advice-plate"), len(stages) - 1 - stages[::-1].index("plate") - 1)   # the hint comes before the last local try
        self.assertEqual(p.state["tasks"]["plate"]["by"], "strong")

    def test_simple_ladder_a_third_local_try_when_the_errors_differ(self):
        p = self.project(local=STEPS, worker=["no code here", BAD % "plate", GOOD % "plate", GOOD % "pin"], route="auto")
        p.plan()
        os.remove(os.path.join(self.dir, "requirements.json"))       # the fake sandbox grades check lists only; the route chosen stays
        p.approve()
        FakeBox.grades = [3]
        p.run()
        t = p.state["tasks"]["plate"]
        self.assertEqual((t["by"], t["tries"], t["advised"]), ("worker", 3, False))
        self.assertNotIn("strong", [w for w, st in self.calls if st == "plate"])


if __name__ == "__main__":
    unittest.main()
