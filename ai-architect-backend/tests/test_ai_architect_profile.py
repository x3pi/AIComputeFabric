"""Tests for the cloned `ai_architect` pipeline profile (Phương án B) and isolation from `arch` and `mech`."""
import json
import os
import tempfile
import unittest
from unittest import mock

from ai_architect_backend.arch import aa_steps, dashboard as D, flow_contract as FC, flow_files
from ai_architect_backend.pipelines import registry as PR


def _touch(root, rel, data="x"):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(data)


class TestAiArchitectProfile(unittest.TestCase):
    def setUp(self):
        self.prof = PR.get("ai_architect")

    def test_registry_has_three_profiles_and_unique_step_ids(self):
        PR._CACHE.clear()
        profs = PR.all_profiles()
        self.assertEqual(set(profs), {"arch", "ai_architect"})
        self.assertNotIn("mech", profs)
        ids = [sid for p in profs.values() for sid in p.funcs()]
        self.assertEqual(len(ids), len(set(ids)))

    def test_existing_arch_folder_still_defaults_to_arch_not_ai_architect(self):
        with tempfile.TemporaryDirectory() as pd:
            _touch(pd, "revisions/rev1/design_spec.json", "{}")
            self.assertEqual(PR.detected(pd), ["arch"])
            self.assertEqual(PR.for_project(pd).id, "arch")
            PR.select(pd, "ai_architect")
            self.assertEqual(PR.for_project(pd).id, "ai_architect")

    def test_steps_and_contract_are_valid_and_consistent(self):
        flow, src = D.load_flow(None, self.prof)
        self.assertEqual(src, "base")
        self.assertEqual(D.validate_flow(flow, self.prof), [])
        c = FC.load(self.prof.contract)
        ids = [s["id"] for s in flow["steps"]]
        self.assertEqual(ids, list(aa_steps.STEP_FUNCS))
        self.assertEqual(len(ids), 10)
        self.assertEqual(FC.validate(c, ids), [])
        for s in flow["steps"]:
            self.assertLessEqual(set(s["outputs"]), set(c[s["id"]]["produces"]), s["id"])

    def test_mocked_flow_run_executes_all_10_steps(self):
        with tempfile.TemporaryDirectory() as pd:
            PR.select(pd, "ai_architect")
            _touch(pd, "revisions/rev1/design_spec.json", "{}")
            flow, _ = D.load_flow(None, self.prof)
            outs = {s["id"]: s["outputs"] for s in flow["steps"]}
            calls = []

            def mk(sid):
                def fn(pdir, rev, params, log):
                    calls.append(sid)
                    for rel in outs[sid]:
                        if rel == "@package_zip":
                            _touch(pdir, f"Ho_So_Ban_Giao_{rev}_Full.zip", "zip")
                        else:
                            _touch(pdir, os.path.join("revisions", rev, rel), "{}")
                    return {"ok": sid}
                return fn

            with mock.patch.dict(aa_steps.STEP_FUNCS, {k: mk(k) for k in outs}):
                r = D.run_flow(pd, "rev1")
            self.assertEqual(r["outcome"], "done")
            self.assertEqual(calls, list(aa_steps.STEP_FUNCS))
            st = D.flow_status(pd, "rev1")
            self.assertEqual(st["profile"]["id"], "ai_architect")
            self.assertIsNotNone(st["info_state"])
            self.assertTrue(all(x["status"] == "XONG" for x in st["steps"]))


if __name__ == "__main__":
    unittest.main()
