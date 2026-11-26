import json, os, shutil, tempfile, unittest

from cadfabric.mech import engine

PLAN = '''TASKS = [("plate", "make a plate"), ("pin", "make a pin")]
def check_plate(s): pass
'''
ASSEMBLE = '''def assemble(P):
    return P, {}
'''
STEPS = ["```python\n%s```" % PLAN, "```python\n%s```" % ASSEMBLE]
GOOD = "```python\ndef task_%s():\n    return 'GOOD'\n```"
BAD = "```python\ndef task_%s():\n    return 'BAD'\n```"


class FakeBox:
    grades = []                                  # results the fake checker returns, in order

    def __init__(self, tag):
        self.files = {}

    def put(self, name, text):
        self.files[name] = text

    def run(self, args, timeout=600):
        if "list_tasks.py" in args:
            return 0, "TASKS " + json.dumps([["plate", "make a plate"], ["pin", "make a pin"]])
        if "run_task.py" in args:
            code = self.files["module.py"].split("def task_%s(" % args[-1])[-1]
            return (0, "TASK OK") if "GOOD" in code else (1, "AssertionError: not good")
        if "check.py" in args:
            g = FakeBox.grades.pop(0)
            return 0, "GRADE " + json.dumps({"passed": g, "total": 3, "results": [{"check": "c%d" % i, "ok": i < g, "detail": "d"} for i in range(3)]})
        return 0, ""

    def pull_tar(self, folder):
        return b""

    def push_tar(self, data):
        pass

    def save_folder(self, folder, dest):
        return []

    def close(self):
        pass


class MechPipeline(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        with open(os.path.join(self.dir, "spec.md"), "w") as f:
            f.write("a plate and a pin")
        self.calls = []

    def tearDown(self):
        shutil.rmtree(self.dir)

    def project(self, worker=(), strong=(), **opt):
        worker, strong = list(worker), list(strong)

        def make(who, queue, usd):
            def f(system, user):
                self.calls.append((who, user))
                return queue.pop(0), {"usd": usd, "output": 1}
            return f

        return engine.Project(self.dir, make("worker", worker, 0), make("strong", strong, 1.0), FakeBox, log=lambda m: None, **opt)

    def planned(self, **kw):
        p = self.project(strong=STEPS + list(kw.pop("strong", [])), **kw)
        p.plan(); p.approve()
        return p

    def test_nothing_runs_before_approval_and_a_changed_plan_needs_it_again(self):
        p = self.project(strong=list(STEPS))
        p.plan()
        with self.assertRaisesRegex(RuntimeError, "not approved"):
            p.run()
        p.approve()
        with open(os.path.join(self.dir, "plan.py"), "a") as f:
            f.write("# edited\n")
        with self.assertRaisesRegex(RuntimeError, "not approved"):
            p.run()
        self.assertEqual([c[0] for c in self.calls], ["strong", "strong"])

    def test_local_model_passing_costs_no_advisor_call(self):
        FakeBox.grades = [3]
        p = self.planned(worker=[GOOD % "plate", GOOD % "pin"])
        r = p.run()
        self.assertEqual([c[0] for c in self.calls[2:]], ["worker", "worker"])
        self.assertEqual((r["stopped"], r["grade"]["passed"], r["usd"]), (None, 3, 2.0))

    def test_stuck_task_gets_advice_then_the_advisor_writes_it(self):
        FakeBox.grades = [3]
        p = self.planned(worker=[BAD % "plate"] * 3 + [GOOD % "pin"], strong=["use a bigger plate", GOOD % "plate"], worker_tries=2, worker_tries_after_advice=1)
        p.run()
        self.assertEqual([c[0] for c in self.calls[2:]], ["worker", "worker", "strong", "worker", "strong", "worker"])
        self.assertIn("use a bigger plate", self.calls[5][1])
        self.assertEqual(p.state["tasks"]["plate"]["by"], "strong")
        self.assertEqual(p.state["tasks"]["pin"]["by"], "worker")

    def test_advisor_budget_stops_the_run(self):
        p = self.planned(worker=[BAD % "plate"] * 3, budget_usd=2.0)
        r = p.run()
        self.assertIn("budget", r["stopped"])
        self.assertEqual(sum(c[0] == "strong" for c in self.calls), 2)

    def test_a_fix_that_makes_it_worse_is_discarded_and_resume_skips_done_tasks(self):
        FakeBox.grades = [2, 1, 3]
        p = self.planned(worker=[GOOD % "plate", GOOD % "pin"], strong=["```python\nWORSE = 1\n```", "```python\nBETTER = 1\n```"])
        p.run()
        self.assertIn("discarded", self.calls[-1][1])
        self.assertNotIn("WORSE", self.calls[-1][1])
        fixes = p.read("work/fixes.py")
        self.assertIn("BETTER", fixes); self.assertNotIn("WORSE", fixes)
        n = len(self.calls); FakeBox.grades = [3]; p.state["assembly"] = []
        p.run()
        self.assertEqual(len(self.calls), n)

    def test_a_failed_assembly_step_keeps_the_design_and_counts_the_cost(self):
        def broken(system, user):
            self.calls.append(("strong", user))
            if "STEP 2" not in system:
                return STEPS[0], {"usd": 1.0}
            e = RuntimeError("too long"); e.usd = 0.5
            raise e

        p = engine.Project(self.dir, None, broken, FakeBox, log=lambda m: None)
        with self.assertRaisesRegex(RuntimeError, "too long"):
            p.plan()
        self.assertEqual(p.state["usd"], 1.5)
        q = self.project(strong=[STEPS[1]])
        self.calls.clear(); q.plan()
        self.assertEqual(len(self.calls), 1)
        self.assertIn("YOUR MODULE FROM STEP 1", self.calls[0][1])

    def test_superseded_definitions_are_not_resent(self):
        text = engine.latest("def a():\n    return 1\n\nX = 2\n\ndef a():\n    return 3\n")
        self.assertNotIn("return 1", text); self.assertIn("return 3", text); self.assertIn("X = 2", text)


if __name__ == "__main__":
    unittest.main()
