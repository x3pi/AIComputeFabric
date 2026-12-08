"""Multi-role design studio: pipeline is data (validated, layered, editable without code), rounds route findings to roles,
conflicting machine patches are arbitrated by role priority."""
import copy
import json
import os
import tempfile
import unittest

from cadfabric import web_arch
from cadfabric.arch.studio import runner, tools as T


def _project(root, results, extra_build=None, spec=None):
    pd = os.path.join(root, "proj")
    b = os.path.join(pd, "revisions", "rev1", "build")
    os.makedirs(b, exist_ok=True)
    with open(os.path.join(pd, "revisions", "rev1", "design_spec.json"), "w") as f:
        json.dump(spec or {"name": "T", "project_id": "T", "storeys": [{"id": "F1"}]}, f)
    with open(os.path.join(b, "check_report.json"), "w") as f:
        json.dump({"results": results}, f)
    for name, data in (extra_build or {}).items():
        with open(os.path.join(b, name), "w") as f:
            json.dump(data, f)
    return pd


class _Env(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self._old = os.environ.get("CADFABRIC_OFFICE_DIR")
        os.environ["CADFABRIC_OFFICE_DIR"] = os.path.join(self.td.name, "office")
        self.base, _ = runner.load_pipeline()

    def tearDown(self):
        if self._old is None:
            os.environ.pop("CADFABRIC_OFFICE_DIR", None)
        else:
            os.environ["CADFABRIC_OFFICE_DIR"] = self._old
        self.td.cleanup()


class TestPipelineIsValidatedData(_Env):
    def test_base_pipeline_valid(self):
        self.assertEqual(runner.validate_pipeline(self.base), [])

    def test_validation_rejects_bad_edits(self):
        cases = {
            "tool": lambda p: p["steps"][0].update(tool="os.system"),
            "role": lambda p: p["steps"][0].update(role="NOBODY"),
            "param": lambda p: p["steps"][0]["params"].update(evil=1),
            "type": lambda p: p["steps"][7]["params"].update(max_items="many"),
            "sev": lambda p: p["steps"][0]["params"].update(severity="HUGE"),
            "after": lambda p: p["steps"][0].update(after=["ghost"]),
            "cycle": lambda p: (p["steps"][0].update(after=[p["steps"][1]["id"]]), p["steps"][1].update(after=[p["steps"][0]["id"]])),
            "chair": lambda p: p["arbitration"].update(chair="X"),
            "dup": lambda p: p["steps"].append(copy.deepcopy(p["steps"][0])),
            "rounds": lambda p: p["loop"].update(max_rounds=99),
        }
        for name, mut in cases.items():
            p = copy.deepcopy(self.base)
            mut(p)
            self.assertTrue(runner.validate_pipeline(p), f"{name} should be rejected")

    def test_layering_project_over_office_over_base_and_reset(self):
        pd = _project(self.td.name, [])
        off = copy.deepcopy(self.base); off["name"] = "office"
        runner.save_pipeline(off, "office")
        self.assertEqual(runner.load_pipeline(pd), (off, "office"))
        prj = copy.deepcopy(self.base); prj["name"] = "project"
        runner.save_pipeline(prj, "project", pd)
        self.assertEqual(runner.load_pipeline(pd)[1], "project")
        runner.reset_pipeline("project", pd)
        self.assertEqual(runner.load_pipeline(pd)[1], "office")
        bad = copy.deepcopy(self.base); bad["steps"][0]["tool"] = "rm_rf"
        with self.assertRaises(ValueError):
            runner.save_pipeline(bad, "office")
        self.assertEqual(runner.load_pipeline(pd)[0]["name"], "office")


class TestRound(_Env):
    RES = [{"gate": "D1_fire_safety_egress", "ok": False, "summary": "thiếu thang", "issues": ["F3"]},
           {"gate": "A8_structural_presize", "ok": False, "summary": "cột nhỏ", "issues": []},
           {"gate": "P1_space_program", "ok": False, "summary": "thiếu phòng", "issues": []},
           {"gate": "A1_topology_and_circulation", "ok": True}]

    def test_failed_gates_go_to_owner_roles_and_unowned_to_chair(self):
        pd = _project(self.td.name, self.RES)
        r = runner.run_round(pd, "rev1")
        by_gate = {m["gate"]: m for m in r["markups"] if m.get("gate")}
        self.assertEqual(by_gate["D1_fire_safety_egress"]["role"], "KS_PCCC")
        self.assertEqual(by_gate["D1_fire_safety_egress"]["severity"], "BLOCKER")
        self.assertEqual(by_gate["A8_structural_presize"]["role"], "KS_KC")
        self.assertEqual(by_gate["P1_space_program"]["role"], "KTS_CT")
        self.assertNotIn("A1_topology_and_circulation", by_gate)
        for f in ("markups.json", "bien_ban.md", "consolidated_patch.json"):
            self.assertTrue(os.path.isfile(os.path.join(r["dir"], f)))
        self.assertEqual(runner.run_round(pd, "rev1")["round"], 2)

    def test_disabled_step_and_role_reassignment_change_result_without_code(self):
        pd = _project(self.td.name, self.RES)
        p = copy.deepcopy(self.base)
        for s in p["steps"]:
            if s["id"] == "pccc_gates":
                s["enabled"] = False
            if s["id"] == "kc_gates":
                s["role"] = "KTS_CT"
                s["params"] = {"gates": ["A8_structural_presize"], "severity": "MINOR"}
        runner.save_pipeline(p, "project", pd)
        r = runner.run_round(pd, "rev1")
        gates = {m["gate"]: m for m in r["markups"] if m.get("gate")}
        self.assertNotIn("D1_fire_safety_egress", gates)
        self.assertEqual((gates["A8_structural_presize"]["role"], gates["A8_structural_presize"]["severity"]), ("KTS_CT", "MINOR"))
        self.assertIn({"id": "pccc_gates", "role": "KS_PCCC", "tool": "gate_review", "status": "TẮT"}, r["steps"])

    def test_wc_proposal_becomes_machine_patch(self):
        ops = [{"op": "update_element", "target_id": "SP-F1-WC", "fields": {"rect_mm": [0, 0, 3000, 2000]}}]
        pd = _project(self.td.name, [], {"de_xuat_mo_rong_wc_patch.json": {"operations": ops}})
        r = runner.run_round(pd, "rev1")
        self.assertEqual(r["consolidated_patch"]["operations"], ops)
        m = next(m for m in r["markups"] if m["step_id"] == "pccc_wc")
        self.assertEqual(m["status"], "ACCEPTED_FOR_PATCH")

    def test_arbitration_priority_defers_lower_role(self):
        mk = [{"id": "a", "role": "AVZ", "status": "OPEN", "targets": ["W1"], "proposed_patch": {"operations": [{"op": "x", "target_id": "W1"}]}},
              {"id": "b", "role": "KS_PCCC", "status": "OPEN", "targets": ["W1"], "proposed_patch": {"operations": [{"op": "y", "target_id": "W1"}]}},
              {"id": "c", "role": "QS", "status": "OPEN", "targets": [], "needs": "human"}]
        res = runner.arbitrate(mk, self.base)
        self.assertEqual(res["conflicts"][0]["winner"], "KS_PCCC")
        self.assertEqual(mk[0]["status"], "DEFERRED")
        self.assertEqual(res["patch"]["operations"], [{"op": "y", "target_id": "W1"}])
        self.assertEqual(mk[2]["status"], "CHỜ_NGƯỜI")
        p = copy.deepcopy(self.base)
        p["arbitration"]["priority"] = ["AVZ"] + [r for r in p["arbitration"]["priority"] if r != "AVZ"]
        mk2 = [dict(m, status="OPEN") for m in mk]
        self.assertEqual(runner.arbitrate(mk2, p)["conflicts"][0]["winner"], "AVZ")

    def test_broken_tool_does_not_hide_other_roles(self):
        pd = _project(self.td.name, self.RES)
        orig = T.REGISTRY["null_cost_items"]
        T.REGISTRY["null_cost_items"] = (lambda c, p: {}["missing_key"], orig[1], orig[2])
        try:
            r = runner.run_round(pd, "rev1")
        finally:
            T.REGISTRY["null_cost_items"] = orig
        self.assertTrue(any(s["status"] == "LỖI" for s in r["steps"]))
        self.assertTrue(any(m.get("gate") == "D1_fire_safety_egress" for m in r["markups"]))


class TestDedup(_Env):
    def test_unbuilt_revision_reported_once(self):
        pd = _project(self.td.name, [])
        os.remove(os.path.join(pd, "revisions", "rev1", "build", "check_report.json"))
        r = runner.run_round(pd, "rev1")
        nb = [m for m in r["markups"] if "check_report" in m["title_vi"]]
        self.assertEqual(len(nb), 1)
        self.assertTrue(nb[0]["also_raised_by"])


class _Sess:
    def __init__(self, local=True):
        self.local = local


class TestWebHandlers(_Env):
    def test_state_save_validate_and_local_only(self):
        pd = _project(self.td.name, TestRound.RES)
        code, st = web_arch.studio_state(_Sess(), pd, {})
        self.assertEqual((code, st["source"], st["errors"]), (200, "base", []))
        self.assertIn("gate_review", st["tools"])
        bad = copy.deepcopy(st["pipeline"]); bad["steps"][0]["tool"] = "nope"
        code, r = web_arch.studio_save(_Sess(), pd, {"pipeline": bad, "validate_only": True})
        self.assertFalse(r["ok"])
        code, _ = web_arch.studio_save(_Sess(), pd, {"pipeline": bad, "scope": "project"})
        self.assertEqual(code, 400)
        code, r = web_arch.studio_save(_Sess(), pd, {"pipeline": st["pipeline"], "scope": "project"})
        self.assertEqual(code, 200)
        self.assertEqual(web_arch.studio_state(_Sess(), pd, {})[1]["source"], "project")
        self.assertEqual(web_arch.studio_state(_Sess(False), pd, {})[0], 403)
        self.assertEqual(web_arch.studio_run(_Sess(False), pd, {})[0], 403)
        code, r = web_arch.studio_run(_Sess(), pd, {"rev": "rev1"})
        self.assertEqual(code, 200, r)
        st2 = web_arch.studio_state(_Sess(), pd, {})[1]
        self.assertEqual(st2["round_detail"]["round"], 1)


if __name__ == "__main__":
    unittest.main()
