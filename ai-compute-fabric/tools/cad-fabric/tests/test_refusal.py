"""An advisor refusal is not an answer: it is not retried, not graded as code, not reported "done".
Research already made for the same request is reused. Mechanical turns get no Blender-scene lessons and,
when the user names skills with $, no guessed ones."""
import os, shutil, tempfile, unittest

from cadfabric import lessons as L, skills as S
from cadfabric.mech import engine
from tests.test_mech import FakeBox

NO = "I can't continue with this request. My earlier response was stopped by a safety check, so I won't write the `calc.py` script for it."


class Refusal(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.calls, self.events = [], []

    def tearDown(self):
        shutil.rmtree(self.dir)

    def project(self, replies, **opt):
        q = list(replies)

        def strong(system, user, stage=None):
            self.calls.append(stage)
            return q.pop(0), {"usd": 1.0, "output": 1}

        return engine.Project(self.dir, lambda s, u: ("", {}), strong, FakeBox, log=lambda m: None,
                              on_event=lambda kind, **kw: self.events.append((kind, kw)), **opt)

    def test_the_text_of_a_refusal_is_told_from_an_answer(self):
        self.assertTrue(engine.is_refusal(NO))
        self.assertTrue(engine.is_refusal("API Error: Claude Code is unable to respond to this request, which appears to violate our Usage Policy."))
        self.assertFalse(engine.is_refusal("```python\n# can't continue with this request if r > L\nprint(1)\n```"))
        self.assertFalse(engine.is_refusal("Spec: piston 54 mm, rod 100 mm. " * 40 + "stopped by a safety check"))
        self.assertFalse(engine.is_refusal(""))

    def test_a_refusal_raises_is_counted_and_is_not_marked_done(self):
        p = self.project([NO])
        with self.assertRaises(engine.Refused):
            p.ask("strong", "spec", "sys", "user")
        call = p.state["calls"][-1]
        self.assertTrue(call["refused"])
        self.assertEqual(p.state["usd"], 1.0)
        self.assertFalse([kw for k, kw in self.events if k == "mark"])
        self.assertTrue([kw for k, kw in self.events if k == "notice" and not kw["ok"]])

    def test_a_refused_calc_is_asked_once_and_the_research_is_kept(self):
        p = self.project(["# Research\nbore 54 mm", NO, NO, NO], calc_tries=3)
        out = p.research_and_verify("an engine 125 cc")
        self.assertEqual(self.calls, ["spec-research", "spec-calc"])
        self.assertIn("refused", out["calc_md"])
        self.assertIn("bore 54", out["research"])
        self.assertEqual(p.state["usd"], 2.0)

    def test_the_same_request_reuses_its_research_and_a_new_one_does_not(self):
        p = self.project(["# Research\nbore 54 mm", NO, NO, "# Research\nbore 56 mm", NO])
        p.research_and_verify("an engine 125 cc")
        out = p.research_and_verify("an engine 125 cc")
        self.assertEqual(self.calls, ["spec-research", "spec-calc", "spec-calc"])
        self.assertIn("bore 54", out["research"])
        out = p.research_and_verify("an engine 150 cc")
        self.assertEqual(self.calls[-2:], ["spec-research", "spec-calc"])
        self.assertIn("bore 56", out["research"])


class MechInputs(unittest.TestCase):
    def setUp(self):
        self.d, self.P = tempfile.mkdtemp(), tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d); shutil.rmtree(self.P)

    def test_mechanical_turns_get_no_scene_lessons(self):
        L.add(self.d, self.P, [{"title": "Use mirror_of for left right pairs", "rule": "Declare mirror_of on the right part.", "audience": "director"},
                               {"title": "Measure fits on the assembly", "rule": "Check every shaft and hole fit after assembling.", "audience": "director"}],
              status="approved")
        scene = L.scene_blocks(self.d, self.P, request="left right pairs, shaft fit")
        mech = L.scene_blocks(self.d, self.P, request="left right pairs, shaft fit", mode="mech")
        self.assertIn("mirror_of", scene["director"])
        self.assertNotIn("mirror_of", mech["director"])
        self.assertIn("Measure fits", mech["director"])

    def test_named_skills_are_the_only_ones(self):
        S.ensure_builtin(self.d)
        q = "dung sai lắp ghép tolerance stackup chuỗi kích thước"
        guessed = S.select_for_turn(self.d, self.P, q, role="director", stage_hint="plan")["used"]
        named = S.select_for_turn(self.d, self.P, "$build123d-assembly-mates " + q, role="director", stage_hint="plan")["used"]
        self.assertIn("tolerance-stackup", guessed)
        self.assertEqual(named, ["build123d-assembly-mates"])


if __name__ == "__main__":
    unittest.main()
