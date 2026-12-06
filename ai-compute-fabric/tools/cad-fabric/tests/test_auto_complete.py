"""Automatic completion: after an approved plan is carried out, an independent read-only review measures the design again and either says it is
complete or proposes the next plan; cadfabric approves that plan on its own unless a decision belongs to the user, and stops on every limit."""
import json, os, shutil, tempfile, unittest
from unittest import mock

from cadfabric import config
from cadfabric.mech import agent, agent_tools, commands
from tests import test_mech
from tests.test_mech import EditBox


class ReviewSession(unittest.TestCase):
    CRITERIA, SCRIPT = test_mech.AgentPlan.CRITERIA, test_mech.AgentPlan.SCRIPT
    setUp, tearDown, put, get, tools = (test_mech.AgentPlan.setUp, test_mech.AgentPlan.tearDown, test_mech.AgentEdit.put, test_mech.AgentEdit.get,
                                        test_mech.AgentPlan.tools)

    def review(self, act, text="ok", error=""):
        self.put("out/assembly.step", "ISO-10303-21;")

        def converse(argv, prompt, cwd, env, on_event, should_stop, timeout):
            self.prompt, self.argv = prompt, argv
            with open(os.path.join(cwd, "mcp.json")) as f:
                self.env = json.load(f)["mcpServers"]["cad"]["env"]
            act(self.at.Tools(self.dir, box_cls=EditBox, mode=self.env["CADFABRIC_AGENT_MODE"], flags=cwd))
            return {"text": text, "usd": 0.4, "error": error}
        return self.agent.run(self.dir, "Rà soát độc lập", "claude", self.data, box_cls=EditBox, converse=converse, review=True)

    def test_a_review_reads_and_measures_but_changes_nothing(self):
        t = self.tools(mode="review")
        for write in (lambda: t.write("hw.py", "A = 1\n"), lambda: t.replace("work/tasks/pin.py", "GOOD", "BAD"), t.build, lambda: t.small_edit("x")):
            with self.assertRaises((self.at.ToolError, AttributeError)):
                write()
        names = {x["name"] for x in self.at.tools_for("review", research=True)}
        self.assertEqual(names, set(self.at.REVIEW_TOOLS) | {"research"})
        self.assertNotIn("recalc", names)

    def test_the_review_session_gets_its_own_rules_and_read_only_tools(self):
        r = self.review(lambda t: None, text="HOÀN THIỆN\nđo lại: thành 3,88 mm")
        self.assertIn("INDEPENDENT REVIEW", self.prompt)
        self.assertNotIn("THIS MESSAGE: first decide", self.prompt)
        self.assertEqual(self.env["CADFABRIC_AGENT_MODE"], "review")
        allowed = self.argv[self.argv.index("--allowedTools") + 1]
        self.assertNotIn("mcp__cad__write", allowed)
        self.assertTrue(r["complete"])
        self.assertEqual(r["changed"], [])

    def test_a_review_that_proposes_or_fails_is_not_complete(self):
        r = self.review(lambda t: t.submit_plan("fix it", self.CRITERIA, self.SCRIPT, decisions=["giữ D/B 0,42?"]))
        self.assertFalse(r["complete"])
        self.assertEqual(agent.needs_user(r["submitted"]), ["giữ D/B 0,42?"])
        self.assertIn("Cần bạn quyết định", agent.summary(r))
        self.assertFalse(self.review(lambda t: None, text="HOÀN THIỆN", error="hit your limit")["complete"])
        self.assertFalse(self.review(lambda t: None, text="Còn lỗi ở bugi")["complete"])
        both = self.review(lambda t: t.submit_plan("fix it", self.CRITERIA, self.SCRIPT), text="HOÀN THIỆN")   # a plan says there is work left
        self.assertFalse(both["complete"])

    def test_a_plan_without_decisions_needs_nobody(self):
        self.tools(mode="assess").submit_plan("fix", self.CRITERIA, self.SCRIPT)
        self.assertEqual(agent.needs_user(agent_tools.load_plan(self.dir)), [])


class Guards(unittest.TestCase):
    def test_removed_checks_stop_an_automatic_round(self):
        self.assertEqual(agent.weakened(["requirements.json sửa: R2", "check_auto.py đã bị sửa, thêm: CALC-x"]), [])
        self.assertEqual(len(agent.weakened(["requirements.json xoá: R7", "check_auto.py đã bị sửa, **bỏ phép kiểm: R9**"])), 2)

    def test_the_command(self):
        for s in ("tự hoàn thiện", "Rà soát nhé", "tự hoàn thiện giúp tôi"):
            self.assertEqual(commands.command(s), "review", s)
        self.assertEqual(commands.command("rà soát cửa nạp và đổi cò"), "")

    def test_settings(self):
        self.assertEqual((config.auto_rounds({}), config.auto_usd({})), (2, 10.0))
        self.assertEqual((config.auto_rounds({"auto_rounds": 0}), config.auto_rounds({"auto_rounds": 99}), config.auto_rounds({"auto_rounds": "x"})), (0, 10, 2))
        out, err = config.validate_settings(dict(config.DEFAULTS, auto_rounds=3, auto_review_usd=25))
        self.assertEqual((err, out["auto_rounds"], out["auto_review_usd"]), ("", 3, 25.0))
        self.assertIn("auto_rounds", config.validate_settings(dict(config.DEFAULTS, auto_rounds="many"))[1])


def report(**kw):
    r = {"usd": 1.0, "error": "", "complete": False, "submitted": None, "plan": None, "check_changes": [], "build": None, "message": "m"}
    r.update(kw)
    return r


class Loop(unittest.TestCase):
    """_mech_auto_complete with the sessions replaced by scripted reports."""
    def setUp(self):
        from cadfabric import web
        self.d, self.data = tempfile.mkdtemp(), tempfile.mkdtemp()
        self.sess = web.Session(None, dict(config.DEFAULTS, workspace=self.d, design_mode="mech", data_dir=self.data))
        self.events, self.calls = [], []
        self.sess.emit = lambda kind, **kw: self.events.append((kind, kw.get("text", "")))

    def tearDown(self):
        shutil.rmtree(self.d); shutil.rmtree(self.data)

    def loop(self, script, **kw):
        it = iter(script)

        def fake(mech_dir, text, *a, mode="assess", review=False, final=True, **k):
            self.calls.append("review" if review else mode)
            self.assertFalse(final)
            return next(it)
        with mock.patch.object(self.sess, "_mech_agent_edit", fake):
            why = self.sess._mech_auto_complete(self.d, "claude-cli", "", "", 0.0, **kw)
        self.assertEqual(self.events[-1][0], "final")
        return why

    def test_complete_after_one_fix(self):
        why = self.loop([report(submitted={"decisions": []}), report(plan={"status": "done"}), report(complete=True)], rounds=3)
        self.assertEqual(self.calls, ["review", "execute", "review"])
        self.assertIn("không còn thấy lỗi", why)
        self.assertTrue(any("Tự duyệt" in t for k, t in self.events))
        self.assertIn("3.00 USD", self.events[-1][1])

    def test_a_decision_for_the_user_stops_before_anything_is_changed(self):
        why = self.loop([report(submitted={"decisions": ["đổi giới hạn D/B"]})], rounds=3)
        self.assertEqual(self.calls, ["review"])
        self.assertIn("duyệt", why)

    def test_a_removed_check_stops(self):
        why = self.loop([report(submitted={"plan": "fix"}), report(plan={"status": "done"}, check_changes=["requirements.json xoá: R7"])], rounds=3)
        self.assertIn("R7", why)

    def test_a_plan_not_met_stops(self):
        why = self.loop([report(submitted={"plan": "fix"}), report(plan={"status": "partial"})], rounds=3)
        self.assertIn("tiếp tục", why)

    def test_no_conclusion_stops(self):
        self.assertIn("không kết luận", self.loop([report(error="hit your limit")], rounds=3))
        self.calls.clear()
        self.assertIn("không kết luận", self.loop([report()], rounds=3))

    def test_rounds_and_money_run_out(self):
        why = self.loop([report(submitted={"plan": "fix"}), report(plan={"status": "done"})] * 2, rounds=2)
        self.assertEqual(self.calls, ["review", "execute"] * 2)
        self.assertIn("đủ 2 vòng", why)
        self.calls.clear()
        self.sess.cfg["auto_review_usd"] = 2.5
        why = self.loop([report(submitted={"plan": "fix"}), report(plan={"status": "done"}, usd=2.0)], rounds=5, first={"usd": 1.0})
        self.assertEqual(self.calls, ["review", "execute"])
        self.assertIn("2.50 USD", why)

    def test_the_user_stops_it(self):
        self.sess.stop = True
        self.assertIn("dừng", self.loop([], rounds=3))
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
