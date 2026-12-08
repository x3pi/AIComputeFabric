"""Multi-role design studio: pipeline is data (validated, layered, editable without code), rounds route findings to roles,
conflicting machine patches are arbitrated by role priority."""
import copy
import json
import os
import tempfile
import unittest
from unittest import mock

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
            "type": lambda p: next(x for x in p["steps"] if x["tool"] == "report_items")["params"].update(max_items="many"),
            "preset": lambda p: p["steps"][0]["params"].update(preset="no_such_check"),
            "preset_tool": lambda p: p["steps"][0].update(params={"preset": "office_review_items", "path": "build/check_report.json"}),
            "abs_path": lambda p: p["steps"][0]["params"].update(path="/etc/passwd"),
            "dotdot": lambda p: p["steps"][0]["params"].update(path="../../secret.json"),
            "op": lambda p: p["steps"][0]["params"].update(where=[{"field": "ok", "op": "exec"}]),
            "assignee": lambda p: p["steps"][0]["params"].update(assignee="GHOST"),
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
                s["params"] = {"preset": "gate_failures", "only": ["A8_structural_presize"], "severity": "MINOR"}
        runner.save_pipeline(p, "project", pd)
        r = runner.run_round(pd, "rev1")
        gates = {m["gate"]: m for m in r["markups"] if m.get("gate")}
        self.assertNotIn("D1_fire_safety_egress", gates)
        self.assertEqual((gates["A8_structural_presize"]["role"], gates["A8_structural_presize"]["severity"]), ("KTS_CT", "MINOR"))
        self.assertIn({"id": "pccc_gates", "role": "KS_PCCC", "tool": "report_items", "status": "TẮT"}, r["steps"])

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
        orig = T.REGISTRY["input_present"]
        T.REGISTRY["input_present"] = (lambda c, p: {}["missing_key"], orig[1], orig[2], orig[3])
        try:
            r = runner.run_round(pd, "rev1")
        finally:
            T.REGISTRY["input_present"] = orig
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


class TestHumanDecisions(_Env):
    OPS = [{"op": "update_element", "target_id": "SP-F1-WC", "fields": {"rect_mm": [0, 0, 3000, 2000]}}]

    def _round(self):
        pd = _project(self.td.name, TestRound.RES, {"de_xuat_mo_rong_wc_patch.json": {"operations": self.OPS}})
        r = runner.run_round(pd, "rev1")
        wc = next(m["id"] for m in r["markups"] if m["step_id"] == "pccc_wc")
        human = next(m["id"] for m in r["markups"] if m["status"] == "CHỜ_NGƯỜI")
        return pd, r, wc, human

    def test_decide_rules(self):
        pd, r, wc, human = self._round()
        with self.assertRaises(ValueError):
            runner.decide(pd, "rev1", 1, wc, "accept", "")            # nameless
        with self.assertRaises(ValueError):
            runner.decide(pd, "rev1", 1, human, "accept", "An")       # nothing to accept
        with self.assertRaises(ValueError):
            runner.decide(pd, "rev1", 1, wc, "approve_all", "An")     # unknown decision
        runner.decide(pd, "rev1", 1, human, "done", "An", "đã gửi khảo sát")
        rd = runner.load_round(pd, "rev1", 1)
        self.assertEqual(next(m for m in rd["markups"] if m["id"] == human)["human_decision"]["by"], "An")
        self.assertLess(sum(rd["summary"]["todo_by_assignee"].values()), sum(r["summary"]["todo_by_assignee"].values()))
        self.assertEqual(rd["approved_ops"], 0)

    def test_apply_only_what_a_person_accepted(self):
        pd, r, wc, _ = self._round()
        with mock.patch("cadfabric.arch.engine.patch_and_diff") as pad, mock.patch("cadfabric.arch.engine.build_full_bim_package"):
            with self.assertRaises(ValueError):
                runner.apply_round(pd, "rev1", 1)
            pad.assert_not_called()
            runner.decide(pd, "rev1", 1, wc, "accept", "KTS Bình")
            runner.decide(pd, "rev1", 1, wc, "reject", "KTS Bình", "đổi ý")      # last decision wins
            with self.assertRaises(ValueError):
                runner.apply_round(pd, "rev1", 1)
            runner.decide(pd, "rev1", 1, wc, "accept", "KTS Bình")
            rec = runner.apply_round(pd, "rev1", 1)
            pad.assert_called_once()
            patch = pad.call_args[0][3]
            self.assertEqual(patch["operations"], self.OPS)
            self.assertEqual((patch["meta"]["approved_by"], patch["meta"]["source"]), ("KTS Bình", "architect_review"))
            self.assertEqual(rec["to_rev"], "rev2")
            with self.assertRaises(ValueError):
                runner.apply_round(pd, "rev1", 1)                         # no double apply
            with self.assertRaises(ValueError):
                runner.decide(pd, "rev1", 1, wc, "reject", "X")


class TestToolsReadRealShapes(_Env):
    def test_archviz_coverage_file_fallback_and_all_open_process_states(self):
        pd = _project(self.td.name, [])
        rd = os.path.join(pd, "revisions", "rev1")
        os.makedirs(os.path.join(rd, "archviz", "reports"))
        with open(os.path.join(rd, "archviz", "reports", "qa_report.json"), "w") as f:
            json.dump({"gates": {"gates": [{"gate": "G01", "status": "PASS"}]}}, f)
        with open(os.path.join(rd, "archviz", "reports", "asset_coverage.json"), "w") as f:
            json.dump({"rows": [{"category": "people.", "required": 2, "approved": 0, "status": "BLOCKED"}], "blocked": ["people."]}, f)
        steps = [{"id": "S1", "name": "a", "status": "CỔNG_TRƯỢT", "R": "KTS_CT", "A": "KTS_CT", "note": "x"},
                 {"id": "S2", "name": "b", "status": "THIẾU_ĐẦU_RA", "R": "KS_ME", "A": "KTS_CT", "note": ""},
                 {"id": "S3", "name": "c", "status": "MÁY_XONG_CHỜ_KÝ", "R": "KS_KC", "A": "CDT", "note": ""},
                 {"id": "S4", "name": "d", "status": "ĐÃ_KÝ", "R": "KS_KC", "A": "CDT", "note": ""}]
        with open(os.path.join(rd, "build", "quy_trinh_thiet_ke.json"), "w") as f:
            json.dump({"steps": steps}, f)
        r = runner.run_round(pd, "rev1")
        self.assertTrue(any("people." in m["title_vi"] for m in r["markups"] if m["role"] == "AVZ"))
        ps = {m["title_vi"].split()[0]: m for m in r["markups"] if m["step_id"] == "kcs_signoff"}
        self.assertEqual(sorted(ps), ["S1", "S2", "S3"])
        self.assertEqual(ps["S3"]["assignee"], "CDT")
        self.assertEqual(r["summary"]["todo_by_assignee"].get("CDT"), 1)


class TestGenericNoHardcode(_Env):
    def test_new_report_and_discipline_by_data_only(self):
        """An energy consultant role + a report the code has never heard of, added purely as data."""
        pd = _project(self.td.name, [], {"energy.json": {"limit": 150, "rooms": [
            {"id": "R1", "name": "Sảnh", "eui": 210, "els": ["SP-1"]}, {"id": "R2", "name": "Kho", "eui": 90}]}})
        with open(os.path.join(self._mk_office(), "studio_checks.json"), "w") as f:
            json.dump({"checks": {"energy_eui": {"tool": "report_items", "description_vi": "EUI vượt", "params": {
                "path": "build/energy.json", "items": "rooms", "where": [{"field": "eui", "op": "gt", "value": 150}],
                "severity": "MAJOR", "title": "{name}: EUI {eui} > {$root.limit} kWh/m²", "targets_field": "els", "assignee": "KS_NL"}}}}, f)
        p = copy.deepcopy(self.base)
        p["roles"].append({"id": "KS_NL", "name_vi": "KS năng lượng", "kind": "agent"})
        p["steps"].append({"id": "nl_eui", "name_vi": "Năng lượng", "role": "KS_NL", "tool": "report_items", "params": {"preset": "energy_eui"}, "after": [], "enabled": True})
        runner.save_pipeline(p, "project", pd)
        r = runner.run_round(pd, "rev1")
        m = [m for m in r["markups"] if m["step_id"] == "nl_eui"]
        self.assertEqual(len(m), 1)
        self.assertEqual((m[0]["title_vi"], m[0]["targets"], m[0]["assignee"]), ("Sảnh: EUI 210 > 150 kWh/m²", ["SP-1"], "KS_NL"))
        # flexible: the step overrides any preset field without touching the library
        p["steps"][-1]["params"] = {"preset": "energy_eui", "where": [{"field": "eui", "op": "gt", "value": 50}], "title": "{id}"}
        runner.save_pipeline(p, "project", pd)
        self.assertEqual(sorted(m["title_vi"] for m in runner.run_round(pd, "rev1")["markups"] if m["step_id"] == "nl_eui"), ["R1", "R2"])

    def _mk_office(self):
        os.makedirs(os.environ["CADFABRIC_OFFICE_DIR"], exist_ok=True)
        return os.environ["CADFABRIC_OFFICE_DIR"]

    def test_input_present_and_null_removes_check(self):
        pd = _project(self.td.name, [])
        got = [m for m in runner.run_round(pd, "rev1")["markups"] if m["step_id"] == "kc_geotech"]
        self.assertEqual((len(got), got[0]["assignee"]), (1, "KHAO_SAT"))
        pd2 = _project(os.path.join(self.td.name, "b"), [], spec={"name": "T", "storeys": [], "geotech": {"boreholes": 3}})
        self.assertFalse([m for m in runner.run_round(pd2, "rev1")["markups"] if m["step_id"] == "kc_geotech"])
        with open(os.path.join(self._mk_office(), "studio_checks.json"), "w") as f:
            json.dump({"checks": {"archviz_critic": None}}, f)
        self.assertNotIn("archviz_critic", T.load_checks())

    def test_source_and_glob_do_not_double_count(self):
        pd = _project(self.td.name, [])
        b = os.path.join(pd, "revisions", "rev1", "build", "proposals")
        os.makedirs(b)
        with open(os.path.join(b, "a.json"), "w") as f:
            json.dump({"operations": [{"op": "x", "target_id": "E1"}], "title_vi": "A"}, f)
        ctx = {"rdir": os.path.join(pd, "revisions", "rev1"), "project_dir": pd}
        out = T.t_machine_proposals(ctx, {"sources": [{"path": "build/proposals/a.json"}], "glob": "build/proposals/*.json"})
        self.assertEqual(len(out), 1)

    def test_template_is_not_code(self):
        self.assertEqual(T.render("{__class__} {a.b} {$root.x}", {"a": {"b": 1}}, {"x": [1, 2]}), "? 1 1; 2")

    def test_proposal_envelopes_from_any_proposer(self):
        pd = _project(self.td.name, [])
        os.makedirs(os.path.join(pd, "revisions", "rev1", "build", "proposals"))
        env = {"operations": [{"op": "update_element", "target_id": "C1", "fields": {"section": "400x400"}}],
               "title_vi": "Tăng tiết diện cột C1", "gate": "A8_structural_presize", "severity": "MAJOR"}
        with open(os.path.join(pd, "revisions", "rev1", "build", "proposals", "kc.json"), "w") as f:
            json.dump(env, f)
        r = runner.run_round(pd, "rev1")
        m = next(m for m in r["markups"] if m["step_id"] == "bim_proposals")
        self.assertEqual((m["title_vi"], m["status"], m["targets"]), ("Tăng tiết diện cột C1", "ACCEPTED_FOR_PATCH", ["C1"]))
        self.assertEqual(r["consolidated_patch"]["operations"], env["operations"])

    def test_checks_layer_save_validates_and_rolls_back(self):
        pd = _project(self.td.name, [])
        with self.assertRaises(ValueError):
            runner.save_checks({"checks": {"x": {"tool": "report_items", "params": {"path": "../x.json"}}}}, "office")
        with self.assertRaises(ValueError):   # removing a preset the pipeline uses would break the studio
            runner.save_checks({"checks": {"gate_failures": None}}, "project", pd)
        self.assertFalse(os.path.exists(os.path.join(pd, "studio_checks.json")))
        self.assertIn("gate_failures", T.load_checks(pd))
        path = runner.save_checks({"checks": {"gate_failures": {"tool": "report_items", "params": dict(T.load_checks()["gate_failures"]["params"], title="KIỂM {gate}")}}}, "project", pd)
        self.assertTrue(os.path.isfile(path))
        with open(os.path.join(pd, "revisions", "rev1", "build", "check_report.json"), "w") as f:
            json.dump({"results": TestRound.RES}, f)
        titles = [m["title_vi"] for m in runner.run_round(pd, "rev1")["markups"] if m.get("gate")]
        self.assertIn("KIỂM D1_fire_safety_egress", titles)


class _Sess:
    def __init__(self, local=True):
        self.local = local


class TestWebHandlers(_Env):
    def test_state_save_validate_and_local_only(self):
        pd = _project(self.td.name, TestRound.RES)
        code, st = web_arch.studio_state(_Sess(), pd, {})
        self.assertEqual((code, st["source"], st["errors"]), (200, "base", []))
        self.assertIn("report_items", st["tools"])
        self.assertIn("gate_failures", st["checks"])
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
