"""Pipeline profiles: a project picks its pipeline (architecture or mechanical), the flow engine runs either, and switching touches nothing else."""
import json
import os
import tempfile
import unittest
from unittest import mock

from cadfabric.arch import dashboard as D, flow_contract as FC, flow_files
from cadfabric.pipelines import mech_steps, registry as PR


def _touch(root, rel, data="x"):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(data)


class TestRegistry(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.pd = self.td.name

    def tearDown(self):
        self.td.cleanup()

    def test_default_is_architecture_for_an_empty_or_ambiguous_folder(self):
        self.assertEqual(PR.for_project(self.pd).id, "arch")
        _touch(self.pd, "revisions/rev1/design_spec.json", "{}")
        _touch(self.pd, "spec.md")
        self.assertEqual(sorted(PR.detected(self.pd)), ["arch", "mech"])
        self.assertEqual(PR.for_project(self.pd).id, "arch")

    def test_detects_by_what_the_folder_holds(self):
        _touch(self.pd, "plan.py")
        self.assertEqual(PR.for_project(self.pd).id, "mech")

    def test_choice_wins_and_is_only_one_small_file(self):
        _touch(self.pd, "revisions/rev1/design_spec.json", "{}")
        before = sorted(os.listdir(self.pd))
        PR.select(self.pd, "mech")
        self.assertEqual(PR.for_project(self.pd).id, "mech")
        self.assertEqual(sorted(set(os.listdir(self.pd)) - set(before)), ["pipeline.json"])
        PR.select(self.pd, "arch")
        self.assertEqual(PR.for_project(self.pd).id, "arch")

    def test_unknown_pipeline_is_refused_and_a_bad_binding_is_ignored(self):
        with self.assertRaises(ValueError):
            PR.select(self.pd, "nope")
        _touch(self.pd, "pipeline.json", '{"active": "ghost"}')
        self.assertEqual(PR.bound(self.pd), "")
        _touch(self.pd, "pipeline.json", "not json")
        self.assertEqual(PR.for_project(self.pd).id, "arch")

    def test_step_ids_are_unique_across_profiles(self):
        ids = [i for p in PR.all_profiles().values() for i in p.funcs()]
        self.assertEqual(len(ids), len(set(ids)))


class TestMechData(unittest.TestCase):
    def setUp(self):
        self.prof = PR.get("mech")

    def test_every_step_has_a_function_a_contract_and_valid_params(self):
        flow, src = D.load_flow(None, self.prof)
        self.assertEqual(src, "base")
        self.assertEqual(D.validate_flow(flow, self.prof), [])
        c = FC.load(self.prof.contract)
        ids = [s["id"] for s in flow["steps"]]
        self.assertEqual(ids, list(mech_steps.FUNCS))
        self.assertEqual(FC.validate(c, ids), [])
        for s in flow["steps"]:
            self.assertLessEqual(set(s["outputs"]), set(c[s["id"]]["produces"]), s["id"])

    def test_the_human_gate_is_a_breakpoint(self):
        flow, _ = D.load_flow(None, self.prof)
        self.assertTrue(next(s for s in flow["steps"] if s["id"] == "mech_approve")["pause_before"])

    def test_params_of_the_other_pipeline_are_validated_too(self):
        bad = {"steps": [{"id": "mech_export", "params": {"formats": ["svg"]}}]}      # bom must stay: the step's declared output
        self.assertTrue(any("formats" in e for e in D.validate_flow(bad, self.prof)))
        bad = {"steps": [{"id": "mech_render", "params": {"res": "big"}}]}
        self.assertTrue(any("res" in e for e in D.validate_flow(bad, self.prof)))

    def test_order_is_enforced_per_pipeline(self):
        flow, _ = D.load_flow(None, self.prof)
        flow["steps"].reverse()
        self.assertTrue(any("thứ tự" in e for e in D.validate_flow(flow, self.prof)))
        arch_step_in_mech = {"steps": [{"id": "build"}]}
        self.assertTrue(any("không có" in e for e in D.validate_flow(arch_step_in_mech, self.prof)))

    def test_profile_is_inferred_from_the_step_ids(self):
        flow, _ = D.load_flow(None, self.prof)
        self.assertEqual(D._profile_of_doc(flow).id, "mech")
        self.assertEqual(D._profile_of_doc(D.load_flow(None)[0]).id, "arch")


class TestMechRun(unittest.TestCase):
    """The same engine runs the mechanical steps: state, contract, history and pause live in the project folder."""

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.pd = self.td.name
        PR.select(self.pd, "mech")
        self.calls = []

    def tearDown(self):
        self.td.cleanup()

    def fakes(self, skip=()):
        flow, _ = D.load_flow(None, PR.get("mech"))
        outs = {s["id"]: s["outputs"] for s in flow["steps"]}

        def mk(sid):
            def f(pd, rev, p, log):
                self.calls.append(sid)
                if sid not in skip:
                    for rel in outs[sid]:
                        _touch(pd, rel + ("/x.png" if rel in ("out/renders",) else ""), "x")
                return {"step": sid}
            return f
        return {k: mk(k) for k in outs}

    def test_runs_in_order_and_stops_at_the_approval_gate(self):
        _touch(self.pd, "spec.md", "s")
        with mock.patch.dict(mech_steps.FUNCS, self.fakes()):
            r = D.run_flow(self.pd)
        self.assertEqual(r["outcome"], "paused")
        self.assertEqual(r["paused_before"], "mech_approve")
        self.assertEqual(self.calls, ["mech_plan", "mech_requirements"])
        self.assertTrue(os.path.isfile(os.path.join(self.pd, "flow", "state.json")))                  # state lives in the project folder, no revisions/

    def test_continuing_from_the_gate_runs_the_rest(self):
        _touch(self.pd, "spec.md", "s")
        with mock.patch.dict(mech_steps.FUNCS, self.fakes()):
            D.run_flow(self.pd)
            r = D.run_flow(self.pd, start="mech_approve")
        self.assertEqual(r["outcome"], "done")
        self.assertEqual(self.calls[-1], "mech_animate")
        st = D.flow_status(self.pd)
        self.assertEqual(st["profile"]["id"], "mech")
        self.assertEqual(st["revisions"], ["main"])
        self.assertTrue(all(s["status"] == "XONG" for s in st["steps"]), [(s["id"], s["status"]) for s in st["steps"]])
        self.assertIsNone(st["info_state"])

    def test_contract_blocks_a_step_whose_input_is_missing(self):
        with mock.patch.dict(mech_steps.FUNCS, self.fakes()):
            r = D.run_flow(self.pd, start="mech_build", only=["mech_build"])
        self.assertEqual(r["outcome"], "error")
        self.assertEqual(self.calls, [])                                                                 # refused before the step ran
        err = D.flow_status(self.pd)["steps"][3]
        self.assertIn("spec.md", err["last_run"]["error"])
        self.assertTrue(err["blocked_by"])

    def test_architecture_runs_are_untouched_by_the_choice_of_another_project(self):
        arch = tempfile.TemporaryDirectory()
        try:
            _touch(arch.name, "revisions/rev1/design_spec.json", "{}")
            st = D.flow_status(arch.name)
            self.assertEqual((st["profile"]["id"], st["rev"]), ("arch", "rev1"))
            self.assertEqual(st["steps"][0]["id"], "interior")
        finally:
            arch.cleanup()

    def test_step_files_use_the_projects_pipeline(self):
        _touch(self.pd, "request.md", "may bom")
        _touch(self.pd, "spec.md")
        d = flow_files.step_files(self.pd, "main", "mech_plan")
        self.assertEqual([g["path"] for g in d["inputs"]][:1], ["request.md"])
        self.assertTrue(any(g["path"] == "spec.md" and g["present"] for g in d["outputs"]))


class TestMechStepFunctions(unittest.TestCase):
    def test_plan_needs_a_request_and_keeps_it_in_the_project(self):
        with tempfile.TemporaryDirectory() as pd:
            with self.assertRaises(RuntimeError):
                mech_steps.step_plan(pd, "main", {}, print)
            proj = mock.Mock()
            proj.plan.return_value = [("base", "x")]
            proj.state = {"usd": 0.5}
            with mock.patch.object(mech_steps, "_project", return_value=proj):
                res = mech_steps.step_plan(pd, "main", {"request": "bánh răng"}, print)
            self.assertEqual(res["tasks"], ["base"])
            with open(os.path.join(pd, "request.md"), encoding="utf-8") as f:
                self.assertIn("bánh răng", f.read())
            proj.plan.assert_called_once_with("bánh răng")

    def test_build_that_stopped_is_an_error_not_a_success(self):
        proj = mock.Mock()
        proj.run.return_value = {"stopped": "task base did not pass", "grade": None}
        with mock.patch.object(mech_steps, "_project", return_value=proj):
            with self.assertRaises(RuntimeError):
                mech_steps.step_build("/tmp", "main", {}, print)
        proj.run.return_value = {"stopped": None, "grade": {"passed": 3, "total": 4}}
        proj.state = {"usd": 0}
        with mock.patch.object(mech_steps, "_project", return_value=proj):
            r = mech_steps.step_build("/tmp", "main", {}, print)
        self.assertEqual((r["passed"], r["all_ok"]), (3, False))


if __name__ == "__main__":
    unittest.main()
