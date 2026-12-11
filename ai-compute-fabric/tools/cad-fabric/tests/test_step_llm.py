"""Per-step model choice: which steps declare AI use, validation of a step's `llm`, how it becomes config overrides."""
import unittest

from cadfabric import advisors, config
from cadfabric.arch import dashboard as D


class Declarations(unittest.TestCase):
    def test_only_steps_that_call_a_model_declare_ai(self):
        flow, _ = D.load_flow(None)
        ai = {s["id"]: [a["role"] for a in s.get("ai") or []] for s in flow["steps"]}
        self.assertEqual(sorted(ai["archviz"]), ["art_director", "critic"])
        self.assertEqual(ai["requirements"], ["req_split"])
        for sid in ("build", "render", "scorecard", "studio", "package"):
            self.assertEqual(ai[sid], [], sid)
        for s in flow["steps"]:
            for a in s.get("ai") or []:
                self.assertIn(a["kind"], ("advisor", "gateway"))
                self.assertTrue(a.get("label_vi"))


class Validation(unittest.TestCase):
    def v(self, sid, llm, ids=None):
        return D.validate_llm({"id": sid, "llm": llm}, ids)

    def test_valid_choices_pass(self):
        self.assertEqual(self.v("archviz", {"critic": {"advisor": "codex", "model": "gpt-5", "effort": "high"}, "art_director": {"model": "qwen3-14b"}}, {"codex", ""}), [])
        self.assertEqual(self.v("archviz", {}), [])

    def test_wrong_role_key_value_is_refused(self):
        self.assertTrue(self.v("build", {"critic": {}}))                                   # a step that uses no AI
        self.assertTrue(self.v("archviz", {"nope": {}}))
        self.assertTrue(self.v("archviz", {"art_director": {"advisor": "codex"}}))         # a gateway role has no advisor
        self.assertTrue(self.v("archviz", {"critic": {"model": "bad model;rm -rf"}}))
        self.assertTrue(self.v("archviz", {"critic": {"effort": "turbo"}}))
        self.assertTrue(self.v("archviz", {"critic": {"advisor": "ghost"}}, {"codex", ""}))
        self.assertTrue(self.v("archviz", {"critic": "codex"}))

    def test_a_saved_flow_with_a_bad_llm_does_not_validate(self):
        flow, _ = D.load_flow(None)
        for s in flow["steps"]:
            if s["id"] == "archviz":
                s["llm"] = {"critic": {"effort": "turbo"}}
        self.assertTrue(any("effort" in e for e in D.validate_flow(flow)))


class Overrides(unittest.TestCase):
    def test_mapping_to_config_keys(self):
        self.assertEqual(D.llm_overrides({"id": "archviz", "llm": {"critic": {"advisor": "codex", "model": "gpt-5", "effort": "high"}}}),
                         {"planner": "codex", "planner_model": "gpt-5", "planner_effort": "high"})
        self.assertEqual(D.llm_overrides({"id": "archviz", "llm": {"art_director": {"model": "qwen3"}}}), {"model": "qwen3"})
        self.assertEqual(D.llm_overrides({"id": "archviz", "llm": {"critic": {}}}), {})
        self.assertEqual(D.llm_overrides({"id": "build"}), {})

    def test_the_privacy_gate_is_never_part_of_an_override(self):
        for llm in ({"critic": {"advisor": "codex"}}, {"req_split": {"advisor": "codex"}}):
            self.assertNotIn("ask_external", D.llm_overrides({"id": "archviz" if "critic" in llm else "requirements", "llm": llm}))

    def test_override_applies_only_inside_the_block(self):
        before = config.load().get("model")
        with config.override({"model": "model-for-this-step"}):
            self.assertEqual(config.load()["model"], "model-for-this-step")
        self.assertEqual(config.load().get("model"), before)
        with config.override({}):
            self.assertEqual(config.load().get("model"), before)

    def test_options_for_the_page(self):
        o = D.step_ai_options(config.load())
        self.assertIn("efforts", o)
        self.assertTrue(set(o["advisors"]) <= set(advisors.BUILTIN) | {a.get("id") for a in config.load().get("advisors") or []})
        self.assertNotIn("off", o["advisors"])


if __name__ == "__main__":
    unittest.main()
