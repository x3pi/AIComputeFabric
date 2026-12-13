"""Flow input/output contract: declared inputs are checked before a step, declared outputs after it, and the contract file
cannot drift from the flow definition. Pure disk checks, no Blender."""
import json
import os
import tempfile
import unittest
from unittest import mock

from cadfabric.arch import dashboard as D, flow_contract as FC
from tests.test_dashboard import _Tmp, _proj, _rj, _write_declared_outputs


class TestContractFile(unittest.TestCase):
    def test_covers_every_step_and_is_consistent_with_the_flow(self):
        c = FC.load()
        self.assertEqual(FC.validate(c, list(D.STEP_FUNCS)), [])
        base, _ = D.load_flow(None)
        for s in base["steps"]:                                   # what the flow tracks as outputs must be guaranteed by the contract
            self.assertLessEqual(set(s["outputs"]), set(c[s["id"]]["produces"]), s["id"])

    def test_validate_catches_an_input_nobody_makes(self):
        c = json.loads(json.dumps(FC.load()))
        c["render"]["requires"].append("build/never_made.json")
        self.assertTrue(any("never_made" in e for e in FC.validate(c, list(D.STEP_FUNCS))))
        c = json.loads(json.dumps(FC.load()))
        c["build"]["requires"].append("renders")                  # made only by a LATER step
        self.assertTrue(any("renders" in e for e in FC.validate(c, list(D.STEP_FUNCS))))

    def test_doc_table_matches_contract(self):
        names = {s["id"]: s["short_vi"] for s in D.load_flow(None)[0]["steps"]}
        doc = os.path.join(os.path.dirname(__file__), "..", "docs", "LUONG-XU-LY.md")
        with open(doc, encoding="utf-8") as f:
            self.assertIn(FC.render_markdown(FC.load(), names), f.read(), "chạy: python -m cadfabric.arch.flow_contract --write-doc")


class TestEnforcement(_Tmp):
    def _fakes(self, calls, skip_outputs=()):
        def mk(sid):
            def fn(pd, rev, p, log):
                calls.append(sid)
                if sid not in skip_outputs:
                    _write_declared_outputs(pd, rev, sid)
                return {"ok": sid}
            return fn
        return {k: mk(k) for k in D.STEP_FUNCS}

    def test_missing_required_input_stops_before_the_step_and_names_the_producer(self):
        pd = _proj(self.td.name)
        calls = []
        with mock.patch.dict(D.STEP_FUNCS, self._fakes(calls)):
            r = D.run_flow(pd, "rev1", only=["package"])           # build never ran: no ifc / boq / pdf
        self.assertEqual((r["outcome"], r["ran"], calls), ("error", [], []))
        err = _rj(os.path.join(pd, "revisions", "rev1", "flow", "state.json"))["steps"]["package"]["error"]
        self.assertIn("build/design.ifc", err)
        self.assertIn("do bước build", err)

    def test_step_that_reports_ok_without_its_outputs_is_an_error(self):
        pd = _proj(self.td.name)
        calls = []
        with mock.patch.dict(D.STEP_FUNCS, self._fakes(calls, skip_outputs=("build",))):
            r = D.run_flow(pd, "rev1", stop_after="render")
        self.assertEqual((r["outcome"], r["ran"], calls), ("error", ["interior", "edit", "site"], ["interior", "edit", "site", "build"]))
        err = _rj(os.path.join(pd, "revisions", "rev1", "flow", "state.json"))["steps"]["build"]["error"]
        self.assertIn("không tạo ra", err)
        self.assertIn("build/design.ifc", err)

    def test_non_dict_result_is_an_error(self):
        pd = _proj(self.td.name)
        fs = self._fakes([])
        fs["interior"] = lambda pd, rev, p, log: None
        with mock.patch.dict(D.STEP_FUNCS, fs):
            r = D.run_flow(pd, "rev1", only=["interior"])
        self.assertEqual(r["outcome"], "error")

    def test_warn_mode_reports_but_runs_and_off_mode_is_silent(self):
        pd = _proj(self.td.name)
        flow, _ = D.load_flow(pd)
        flow["contract"] = "warn"
        D.save_flow(flow, "project", pd)
        logs, calls = [], []
        with mock.patch.dict(D.STEP_FUNCS, self._fakes(calls, skip_outputs=("package",))):
            r = D.run_flow(pd, "rev1", only=["package"], log=logs.append)
        self.assertEqual((r["outcome"], r["ran"]), ("done", ["package"]))
        self.assertTrue(any("thiếu đầu vào" in x for x in logs) and any("không tạo ra" in x for x in logs))
        self.assertTrue(D.validate_flow({**flow, "contract": "maybe"}))

    def test_skip_leaves_steps_out_but_breakpoints_still_apply_and_contract_can_be_overridden(self):
        pd = _proj(self.td.name)
        flow, _ = D.load_flow(pd)
        for st in flow["steps"]:
            st["pause_before"] = st["id"] == "scorecard"
        D.save_flow(flow, "project", pd)
        calls = []
        with mock.patch.dict(D.STEP_FUNCS, self._fakes(calls)):
            r = D.run_flow(pd, "rev1", skip=["render", "archviz"])
            self.assertEqual((r["outcome"], r["paused_before"], calls), ("paused", "scorecard", ["interior", "edit", "site", "build", "codecheck", "coordination", "sun", "structure"]))
            with self.assertRaises(ValueError):
                D.run_flow(pd, "rev1", contract="nope")
            calls.clear()
            r = D.run_flow(pd, "rev1", only=["package"], contract="off")  # no inputs, but the contract is off for this run
            self.assertEqual((r["outcome"], calls), ("done", ["package"]))

    def test_status_explains_blocking_staleness_and_information_state(self):
        pd = _proj(self.td.name)
        rd = os.path.join(pd, "revisions", "rev1")
        st = {x["id"]: x for x in D.flow_status(pd, "rev1")["steps"]}
        self.assertEqual([b["path"] for b in st["package"]["blocked_by"]][:1], ["build/design.ifc"])
        self.assertEqual(st["package"]["blocked_by"][0]["made_by"], ["build"])
        self.assertEqual(st["build"]["blocked_by"], [])                      # design_spec.json is there
        self.assertEqual({x["kind"] for x in st["build"]["io"]}, {"requires", "produces"})
        self.assertEqual(st["build"]["serves"][0]["id"], "S0.3")
        self.assertEqual(D.flow_status(pd, "rev1")["info_state"]["state"], "WIP")
        with mock.patch.dict(D.STEP_FUNCS, self._fakes([])):
            D.run_flow(pd, "rev1", stop_after="build")
        self.assertEqual(D.flow_status(pd, "rev1")["info_state"]["state"], "WIP")          # outputs exist, no gate report says all_ok
        with open(os.path.join(rd, "build", "check_report.json"), "w") as f:
            json.dump({"all_ok": True}, f)
        self.assertEqual(D.flow_status(pd, "rev1")["info_state"]["state"], "SHARED")
        with open(os.path.join(rd, "approvals.json"), "w") as f:
            json.dump({"is_construction_released": True, "current_spec_sha256": "x"}, f)
        self.assertEqual(D.flow_status(pd, "rev1")["info_state"]["state"], "PUBLISHED")
        os.makedirs(os.path.join(pd, "revisions", "rev2"))
        self.assertEqual(D.flow_status(pd, "rev1")["info_state"]["state"], "ARCHIVE")
        # a later spec edit makes the build outputs stale and says which step caused it
        os.makedirs(os.path.join(pd, "revisions", "rev2"), exist_ok=True)
        os.rmdir(os.path.join(pd, "revisions", "rev2"))
        later = os.path.getmtime(os.path.join(rd, "build", "design.ifc")) + 50
        os.utime(os.path.join(rd, "design_spec.json"), (later, later))
        st = {x["id"]: x for x in D.flow_status(pd, "rev1")["steps"]}
        self.assertEqual((st["build"]["status"], st["build"]["stale_because"]), ("CŨ", "design_spec.json"))

    def test_optional_input_missing_only_warns(self):
        pd = _proj(self.td.name)
        logs = []
        with mock.patch.dict(D.STEP_FUNCS, self._fakes([])):
            r = D.run_flow(pd, "rev1", only=["archviz"], log=logs.append)   # no build outputs: archviz can still run
        self.assertEqual(r["outcome"], "done")
        self.assertTrue(any("build/design.ifc" in x and "kém tin" in x for x in logs))


if __name__ == "__main__":
    unittest.main()
