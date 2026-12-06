"""Checks that keep failing are reviewed instead of being fixed round after round: when an independent re-measurement
finds the checker or the specification at fault, fixing stops; the model's own faults are still fixed, the others named
to the fixer; what still fails at the end is reviewed for the report."""
import json, os, shutil, tempfile, unittest

from cadfabric.mech import engine
from tests.test_mech import FakeBox, GOOD, STEPS

FIX = "```python\nTRY = %d\n```"


def verdicts(**v):
    return json.dumps({"items": [{"check": c, "verdict": k, "why": "measured %s" % c, "probe": "print(1)"} for c, k in v.items()]})


class Triage(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        with open(os.path.join(self.dir, "spec.md"), "w") as f:
            f.write("a plate and a pin")
        self.stages, self.users, self.events = [], [], []

    def tearDown(self):
        shutil.rmtree(self.dir)

    def run_with(self, grades, replies, **opt):
        FakeBox.grades = list(grades)
        q = list(STEPS) + list(replies)

        def strong(system, user, stage=None):
            self.stages.append(stage); self.users.append(user)
            return q.pop(0), {"usd": 0.5, "output": 1}

        w = [GOOD % "plate", GOOD % "pin"]
        p = engine.Project(self.dir, lambda s, u: (w.pop(0), {"usd": 0, "output": 1}), strong, FakeBox,
                           log=lambda m: None, on_event=lambda kind, **kw: self.events.append((kind, kw)), **opt)
        p.plan(); p.approve()
        r = p.run()
        return p, r, [s for s in self.stages if s not in ("plan-design", "plan-assembly")]

    def test_fixing_stops_when_the_failures_are_not_the_models(self):
        p, r, stages = self.run_with([2, 2, 2, 2, 2, 2], [FIX % 1, FIX % 2, verdicts(c2="checker"), verdicts(c2="checker")], fix_rounds=10)
        self.assertEqual(stages, ["fix", "fix", "triage", "triage"])           # not 10 fix rounds
        self.assertEqual(FakeBox.grades, [2, 2, 2])
        self.assertEqual(json.loads(p.read("work/triage-assembly.json"))["c2"]["verdict"], "checker")
        self.assertIn("the checker", p.read("out/report.md"))

    def test_the_models_faults_are_still_fixed_and_the_others_named(self):
        p, r, stages = self.run_with([1, 1, 1, 2, 2, 2, 2],
                                     [FIX % 1, FIX % 2, verdicts(c1="model", c2="spec"), verdicts(c1="model", c2="spec"), FIX % 3, FIX % 4, FIX % 5,
                                      verdicts(c2="spec"), verdicts(c2="spec")], fix_rounds=10)
        self.assertEqual(stages, ["fix", "fix", "triage", "triage", "fix", "fix", "fix", "triage", "triage"])   # c1 fixed, then only c2 (spec) left
        self.assertIn("NOT the model's fault", self.users[len(STEPS) + 4])
        self.assertIn("c2 (spec)", self.users[len(STEPS) + 4])
        self.assertNotIn("c1 (model)", self.users[len(STEPS) + 4])

    def test_a_model_fault_that_fixing_cannot_move_stops_after_one_review(self):
        p, r, stages = self.run_with([1] * 8, [FIX % 1, FIX % 2, verdicts(c1="model", c2="model"), verdicts(c1="model", c2="model"), FIX % 3, FIX % 4],
                                     fix_rounds=10)
        self.assertEqual(stages, ["fix", "fix", "triage", "triage", "fix", "fix"])     # reviewed once, then stopped: not 10 rounds
        self.assertTrue([kw for k, kw in self.events if k == "notice" and "Dừng sửa" in kw["text"]])

    def test_what_still_fails_at_the_end_is_reviewed_for_the_report(self):
        p, r, stages = self.run_with([1, 2], [FIX % 1, verdicts(c2="model"), verdicts(c2="model")], fix_rounds=1)
        self.assertEqual(stages, ["fix", "triage", "triage"])
        self.assertIn("Review of the still failing", p.read("out/report.md"))

    def test_a_build_without_an_advisor_reviews_nothing(self):
        p = engine.Project(self.dir, None, None, FakeBox, log=lambda m: None, budget_usd=0, fix_rounds=0)
        self.assertEqual(p.triage(None, {"total": 2, "passed": 1, "results": [{"check": "c2 x", "ok": False, "detail": "d"}]}), {})

    def test_triage_can_be_switched_off(self):
        p, r, stages = self.run_with([2, 2, 2, 2], [FIX % 1, FIX % 2, FIX % 3], fix_rounds=3, triage=False)
        self.assertEqual(stages, ["fix", "fix", "fix"])

    def test_a_check_the_review_leaves_out_or_garbles_counts_as_the_models(self):
        got = engine._verdicts({"items": [{"check": "a", "verdict": "Checker"}, {"check": "b", "verdict": "who knows"}, {"check": "zzz", "verdict": "spec"}]},
                               ["a", "b", "c"])
        self.assertEqual({k: v["verdict"] for k, v in got.items()}, {"a": "checker", "b": "model", "c": "model"})
        self.assertEqual(engine._json_object('text ```json\n{"items": []}\n``` more'), {"items": []})
        self.assertEqual(engine._json_object("no json"), {})


class OneBuildPerModel(unittest.TestCase):
    """The AI-written checks run on the model the work box has just built and graded, not on a second build of it."""

    def test_the_graded_model_is_not_built_again_for_the_ai_checks(self):
        d = tempfile.mkdtemp()
        try:
            with open(os.path.join(d, "check_auto.py"), "w") as f:
                f.write("print(1)")
            builds = []

            class Box(FakeBox):
                def run(self, args, timeout=600):
                    if "export_parts.py" in args:
                        builds.append(self.files.get("model.py", "")[:5])
                    if "check_auto.py" in args:
                        return 0, 'GRADE {"results": [{"check": "a", "ok": true}]}'
                    return super().run(args, timeout)
            p = engine.Project(d, None, None, Box, log=lambda m: None, triage=False)
            work, judge = Box("work"), Box("judge")
            FakeBox.grades = [3]
            p.grade(work, judge, "MODEL_A")
            self.assertEqual(p.advisory(work, "MODEL_A")["passed"], 1)
            self.assertEqual(builds, ["MODEL"])                                  # built once
            p.advisory(work, "MODEL_B")                                          # another model: built for the checks
            p.advisory(Box("work"), "MODEL_B")                                   # another box: it holds nothing yet
            self.assertEqual(len(builds), 3)
            self.assertIn("grade", p.read("work/timing.json"))
        finally:
            shutil.rmtree(d)


class SpecCrosscheck(unittest.TestCase):
    ISSUE = json.dumps({"issues": [{"what": "valve angle", "spec": "included angle 32°", "calc": "alpha_deg = 32.0  # tilt of each valve",
                                    "why": "32° between the valves is 16° each", "resolve": "keep the included angle, tilt 16°"}]})

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        for name, text in (("spec.md", "# Spec\nincluded angle 32°\n"), ("calc.py", "alpha_deg = 32.0  # tilt of each valve\n"), ("calc_report.md", "ok")):
            with open(os.path.join(self.dir, name), "w") as f:
                f.write(text)
        self.stages, self.users = [], []

    def tearDown(self):
        shutil.rmtree(self.dir)

    def project(self, replies, **opt):
        q = list(replies)

        def strong(system, user, stage=None):
            self.stages.append(stage); self.users.append(user)
            return q.pop(0), {"usd": 0.5, "output": 1}
        return engine.Project(self.dir, None, strong, FakeBox, log=lambda m: None, **opt)

    def test_a_contradiction_is_handed_back_to_the_spec_writer_and_shown_to_the_approver(self):
        p = self.project([self.ISSUE, "# Spec\nincluded angle 32°, each valve tilted 16°\n"])
        issues = p.crosscheck_spec("REQUEST")
        self.assertEqual(self.stages, ["spec-crosscheck", "spec"])
        self.assertIn("alpha_deg = 32.0", self.users[0])
        self.assertIn("CONTRADICTIONS FOUND", self.users[1]); self.assertIn("valve angle", self.users[1])
        spec = p.read("spec.md")
        self.assertIn("each valve tilted 16°", spec); self.assertIn("Mâu thuẫn spec – calc", spec)
        self.assertEqual([i["what"] for i in issues], ["valve angle"])
        self.assertEqual(json.loads(p.read("work/spec_crosscheck.json"))[0]["what"], "valve angle")

    def test_a_consistent_spec_is_left_alone_and_no_calc_means_no_call(self):
        p = self.project([json.dumps({"issues": []})])
        self.assertEqual(p.crosscheck_spec("REQUEST"), [])
        self.assertEqual(p.read("spec.md"), "# Spec\nincluded angle 32°\n")
        self.stages.clear()
        self.assertEqual(self.project([], spec_crosscheck=False).crosscheck_spec("REQUEST"), [])
        os.remove(os.path.join(self.dir, "calc.py"))
        self.assertEqual(self.project([]).crosscheck_spec("REQUEST"), [])
        self.assertEqual(self.stages, [])

    def test_planning_checks_a_new_spec_against_the_calculation(self):
        os.remove(os.path.join(self.dir, "spec.md"))
        p = self.project(["# Spec\nincluded angle 32°\n", json.dumps({"issues": []})] + list(STEPS))
        p.plan("an engine")
        self.assertEqual(self.stages[:2], ["spec", "spec-crosscheck"])


if __name__ == "__main__":
    unittest.main()
