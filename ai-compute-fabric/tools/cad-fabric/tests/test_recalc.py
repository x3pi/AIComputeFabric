import json, os, shutil, subprocess, sys, tempfile, unittest

from cadfabric.mech import agent, agent_tools, engine


class PyBox:
    """Runs calc.py for real, with the host python, in a temp folder."""
    def __init__(self, tag):
        self.d = tempfile.mkdtemp()

    def put(self, name, text):
        with open(os.path.join(self.d, name), "w", encoding="utf-8") as f:
            f.write(text)

    def run(self, args, timeout=600):
        r = subprocess.run([sys.executable] + args[1:], cwd=self.d, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout + r.stderr

    def close(self):
        shutil.rmtree(self.d, ignore_errors=True)


def calc(checks):
    """A calc.py whose checks are {id: ok}."""
    rows = ", ".join('{"id": "%s", "text": "t %s", "ok": %s, "detail": "d"}' % (i, i, ok) for i, ok in checks.items())
    return ("import json\nR = [%s]\nprint('CALC ' + json.dumps({'passed': sum(r['ok'] for r in R), 'total': len(R), 'results': R}))\n" % rows)


class Recalc(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        old = calc({"a": True, "b": True})
        with open(os.path.join(self.dir, "calc.py"), "w") as f:
            f.write(old)
        os.makedirs(os.path.join(self.dir, "work"))
        with open(os.path.join(self.dir, "work", "calc.json"), "w") as f:
            json.dump({"passed": 2, "total": 2, "results": [{"id": "a", "ok": True}, {"id": "b", "ok": True}]}, f)
        with open(os.path.join(self.dir, "spec.md"), "w") as f:
            f.write("spec")

    def tearDown(self):
        shutil.rmtree(self.dir)

    def tools(self, mode):
        return agent_tools.Tools(self.dir, box_cls=PyBox, mode=mode)

    def read(self, rel):
        with open(os.path.join(self.dir, rel)) as f:
            return f.read()

    def test_only_while_carrying_out_a_plan_or_an_edit(self):
        with self.assertRaises(agent_tools.ToolError):
            self.tools("assess").recalc(calc({"a": True, "b": True}), "valve angle changed to 16 deg")
        self.assertNotIn("recalc", [t["name"] for t in agent_tools.tools_for("assess")])
        for mode in ("execute", "edit"):
            self.assertIn("recalc", [t["name"] for t in agent_tools.tools_for(mode)])

    def test_a_revision_that_drops_a_check_is_refused_and_nothing_is_written(self):
        before = self.read("calc.py")
        with self.assertRaises(agent_tools.ToolError) as e:
            self.tools("execute").recalc(calc({"a": True}), "valve angle changed to 16 deg")
        self.assertIn("b", str(e.exception))
        self.assertEqual(self.read("calc.py"), before)

    def test_a_revision_is_run_and_written_with_its_failures_shown(self):
        out = self.tools("execute").recalc(calc({"a": True, "b": False, "c": True}), "valve angle changed to 16 deg")
        self.assertIn("2/3", out)
        self.assertIn("FAIL b", out)
        self.assertEqual(json.loads(self.read("work/calc.json"))["passed"], 2)
        self.assertIn('"c"', self.read("calc.py"))
        report = self.read("calc_report.md")
        self.assertIn("valve angle changed", report)
        self.assertIn("[FAIL] b", report)

    def test_a_crashing_revision_is_not_written(self):
        before = self.read("calc.py")
        with self.assertRaises(agent_tools.ToolError):
            self.tools("execute").recalc("raise SystemExit(3)\n", "valve angle changed to 16 deg")
        self.assertEqual(self.read("calc.py"), before)
        with self.assertRaises(agent_tools.ToolError):                 # a report line printed before the crash does not count
            self.tools("execute").recalc(calc({"a": True, "b": True}) + "raise SystemExit(1)\n", "valve angle changed to 16 deg")
        self.assertEqual(self.read("calc.py"), before)

    def test_undo_gives_the_calculation_back(self):
        store = tempfile.mkdtemp()
        try:
            snap = agent.snapshot(self.dir, store)
            before = self.read("calc.py")
            self.tools("execute").recalc(calc({"a": True, "b": True, "c": True}), "valve angle changed to 16 deg")
            self.assertIn("calc.py", agent.restore(self.dir, snap))
            self.assertEqual(self.read("calc.py"), before)
        finally:
            shutil.rmtree(store)


class Coverage(unittest.TestCase):
    def test_failing_and_unconfirmed_calc_checks(self):
        c = {"results": [{"id": "valve_layout", "ok": False}, {"id": "spark_plug", "ok": True}, {"id": "hertz", "ok": True}]}
        bad, open_ = engine.calc_coverage(c, ["R3", "calc-Valve_Layout", "CALC-spark_plug"])
        self.assertEqual([r["id"] for r in bad], ["valve_layout"])
        self.assertEqual([r["id"] for r in open_], ["hertz"])
        self.assertEqual(engine.calc_coverage(None, ["x"]), ([], []))



class ReportShowsCalc(unittest.TestCase):
    def test_report_names_failing_and_unconfirmed_calc_checks(self):
        d = tempfile.mkdtemp()
        try:
            os.makedirs(os.path.join(d, "work"))
            with open(os.path.join(d, "spec.md"), "w") as f:
                f.write("spec")
            with open(os.path.join(d, "work", "calc.json"), "w") as f:
                json.dump({"results": [{"id": "valve_layout", "text": "seats fit", "ok": False, "detail": "bridge=2.33"},
                                       {"id": "hertz", "text": "contact stress", "ok": True}]}, f)
            p = engine.Project(d, worker=None, strong=None, box=None, log=lambda m: None, budget_usd=0)
            p.report(grade={"passed": 3, "total": 3, "results": []})
            with open(os.path.join(d, "out", "report.md")) as f:
                text = f.read()
            self.assertIn("1 calculation check(s) in calc.py FAIL", text.splitlines()[2])
            self.assertIn("valve_layout: seats fit — bridge=2.33", text)
            self.assertIn("not re-measured on the CAD (2)", text)
        finally:
            shutil.rmtree(d)


if __name__ == "__main__":
    unittest.main()
