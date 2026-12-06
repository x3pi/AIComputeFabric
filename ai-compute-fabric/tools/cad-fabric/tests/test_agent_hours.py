"""A run of the design assistant is limited by its own setting (hours), not by a fixed hour; a run stopped by the time says
that its work is kept and that "tiếp tục" carries on."""
import os, shutil, tempfile, unittest
from unittest import mock

from cadfabric import config
from cadfabric.mech import agent


class AgentHours(unittest.TestCase):
    def test_the_setting_is_checked_and_defaults_to_six_hours(self):
        self.assertEqual(config.agent_seconds({}), 6 * 3600)
        self.assertEqual(config.agent_seconds({"agent_hours": 12}), 12 * 3600)
        self.assertEqual(config.agent_seconds({"agent_hours": 99}), 24 * 3600)
        self.assertEqual(config.agent_seconds({"agent_hours": "x"}), 6 * 3600)
        out, err = config.validate_settings(dict(config.DEFAULTS, agent_hours=8))
        self.assertEqual((err, out["agent_hours"]), ("", 8))
        self.assertEqual(config.validate_settings(dict(config.DEFAULTS, agent_hours="many"))[1], "invalid agent_hours")

    def test_the_app_hands_the_setting_to_the_assistant(self):
        from cadfabric import web
        d, data = tempfile.mkdtemp(), tempfile.mkdtemp()
        try:
            sess = web.Session(None, dict(config.DEFAULTS, workspace=d, design_mode="mech", data_dir=data, agent_hours=8))
            sess.cfg["advisors"] = [{"id": "claude-cli", "type": "cli", "preset": "claude", "label": "Claude", "external": True}]
            base = {"text": "ok", "error": "", "usd": 0.1, "changed": [], "check_changes": [], "build": None, "video": False, "mode": "edit",
                    "submitted": None, "plan": None, "results": {}, "note": "", "research_usd": 0.0}
            with mock.patch.object(web.mech_agent.advisors, "find_exe", return_value="claude"), \
                    mock.patch.object(web.mech_agent, "run", return_value=base) as run:
                sess._mech_agent_edit(d, "sửa", "claude-cli", "", "", "", None, 0.0)
            self.assertEqual(run.call_args[1]["timeout"], 8 * 3600)
        finally:
            shutil.rmtree(d); shutil.rmtree(data)

    def test_a_run_stopped_by_the_time_says_how_to_carry_on(self):
        msg = agent.summary({"text": "", "error": "timed out after 21600 s", "usd": 1.0, "changed": [("plan.py", 1, 1)], "check_changes": [],
                             "build": None, "video": False, "mode": "edit", "submitted": None, "plan": None, "results": {}, "note": "",
                             "research_usd": 0.0})
        self.assertIn("6 giờ", msg); self.assertIn("tiếp tục", msg)


if __name__ == "__main__":
    unittest.main()
