"""A large design is written in subsystems so that no answer runs past the advisor's output limit;
finished subsystems survive a stopped run; an answer lost at the output limit is asked again, shorter."""
import hashlib, json, os, runpy, shutil, tempfile, unittest

from cadfabric.mech import engine

CAP = "API Error: Claude's response exceeded the 128000 output token maximum. To configure this behavior, set the CLAUDE_CODE_MAX_OUTPUT_TOKENS environment variable."
OUTLINE = json.dumps({"groups": [{"name": "crank train", "parts": ["crankshaft", "piston"]}, {"name": "valve train", "parts": ["valve"]}]})
G1 = "```python\nBORE = 54.0\ndef pose(a):\n    return a / 2\nTASKS_G1 = [('crank', 'make the crank'), ('piston', 'make the piston')]\ndef check_crank(s):\n    assert s\n```"
G2 = "```python\nTASKS_G2 = [('valve', 'make the valve, stem %d' % 5)]\ndef check_valve(s):\n    assert s\n```"


class ExecBox:
    """Runs the module for real (without CAD imports), as list_tasks.py would, to read TASKS."""

    def __init__(self, tag):
        self.files = {}

    def put(self, name, text):
        self.files[name] = text

    def run(self, args, timeout=600):
        if "list_tasks.py" not in args:
            return 0, ""
        d = tempfile.mkdtemp()
        try:
            src = "\n".join(x for x in self.files["module.py"].splitlines() if not x.startswith(("import build123d", "import cadlib")))
            with open(os.path.join(d, "m.py"), "w") as f:
                f.write(src)
            g = runpy.run_path(os.path.join(d, "m.py"))
            return 0, "TASKS " + json.dumps([[n, s] for n, s in g["TASKS"]])
        except Exception as e:  # noqa: BLE001
            return 1, "%s: %s" % (type(e).__name__, e)
        finally:
            shutil.rmtree(d)

    def close(self):
        pass


class DesignGroups(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "work"), exist_ok=True)
        self.calls = []

    def tearDown(self):
        shutil.rmtree(self.dir)

    def project(self, replies, **opt):
        q = list(replies)

        def strong(system, user, stage=None):
            self.calls.append(stage)
            return q.pop(0), {"usd": 1.0, "output": 1}

        return engine.Project(self.dir, lambda s, u: ("", {}), strong, ExecBox, log=lambda m: None, **opt)

    def test_the_design_is_written_group_by_group_into_one_literal_task_list(self):
        p = self.project([OUTLINE, G1, G2])
        module = p.design_in_groups(ExecBox("plan"), "SPEC", "k1")
        self.assertEqual(self.calls, ["plan-outline", "plan-design", "plan-design"])
        self.assertEqual([n for n, _ in engine._extract_tasks_ast(module)], ["crank", "piston", "valve"])
        self.assertIn("stem 5", dict(engine._extract_tasks_ast(module))["valve"])
        g = {}
        exec(module, g)
        self.assertEqual(g["pose"](720), 360)

    def test_finished_groups_and_the_outline_are_kept_for_the_next_run(self):
        p = self.project([OUTLINE, G1, CAP, CAP, CAP])
        with self.assertRaises(RuntimeError):
            p.design_in_groups(ExecBox("plan"), "SPEC", "k1", tries=3)
        self.calls.clear()
        module = self.project([G2]).design_in_groups(ExecBox("plan"), "SPEC", "k1")
        self.assertEqual(self.calls, ["plan-design"])
        self.assertEqual([n for n, _ in engine._extract_tasks_ast(module)], ["crank", "piston", "valve"])

    def test_an_answer_lost_at_the_output_limit_is_asked_again_shorter(self):
        p = self.project([OUTLINE, CAP, G1, G2])
        p.design_in_groups(ExecBox("plan"), "SPEC", "k2")
        self.assertEqual(self.calls, ["plan-outline", "plan-design", "plan-design", "plan-design"])
        self.assertTrue(p.state["calls"][1]["output_cap"])
        self.assertTrue(engine.is_output_cap(CAP))
        self.assertFalse(engine.is_output_cap(G1))

    def test_only_a_large_design_is_split(self):
        p = self.project([])
        self.assertFalse(p._group_design("short spec", ["A", "B"]))
        self.assertTrue(p._group_design("x" * 13000, ["A"]))
        self.assertTrue(p._group_design("short", ["P%d" % i for i in range(14)]))
        self.assertFalse(self.project([], design_groups="off")._group_design("x" * 13000, ["A"]))
        self.assertTrue(self.project([], design_groups="on")._group_design("short", []))


    def test_a_kept_answer_is_corrected_after_a_stop_not_asked_anew(self):
        broken = "```python\nKEPT_FROM_BEFORE = 1\n```"                         # no TASKS yet: does not load
        fixed = "```python\nTASKS = [('crank', 'c')]\n```"
        p = self.project([broken, CAP, CAP, CAP])
        with self.assertRaises(RuntimeError):
            p.draft(ExecBox("plan"), "assembly", "SYS", "USER", "", True, 2, keep="a.json")
        self.calls.clear()
        module, tasks = self.project([fixed]).draft(ExecBox("plan"), "assembly", "SYS", "USER", "", True, 2, keep="a.json")
        self.assertEqual(self.calls, ["plan-assembly"])
        self.assertIn("KEPT_FROM_BEFORE", module)
        self.assertEqual([t[0] for t in tasks], ["crank"])
        self.assertFalse(os.path.exists(os.path.join(self.dir, "work", "a.json")))          # used: a later "replan" asks anew
        with open(os.path.join(self.dir, "work", "a.json"), "w") as f:                      # stopped after the answer came, before it was used
            json.dump({"base": hashlib.sha256(("" + "\0" + "USER").encode()).hexdigest(), "added": "TASKS = [('crank', 'c')]"}, f)
        self.calls.clear()
        self.project([]).draft(ExecBox("plan"), "assembly", "SYS", "USER", "", True, 2, keep="a.json")   # loads now: no call at all
        self.assertEqual(self.calls, [])
        self.assertFalse(os.path.exists(os.path.join(self.dir, "work", "a.json")))
        q = self.project(["```python\nTASKS = [('other', 'o')]\n```"])
        q.draft(ExecBox("plan"), "assembly", "SYS", "ANOTHER REQUEST", "", True, 2, keep="a.json")      # a different question: the kept answer is not used
        self.assertEqual(self.calls, ["plan-assembly"])


if __name__ == "__main__":
    unittest.main()
