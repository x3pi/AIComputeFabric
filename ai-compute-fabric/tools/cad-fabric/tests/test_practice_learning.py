"""Office learning loop: history -> evidence-backed proposals -> approval -> office standard used by the pipeline."""
import json
import os
import tempfile
import unittest

from cadfabric.arch import lib_store, practice_learning as pl
from cadfabric.arch.stage_scorecard import render_scorecard_markdown


def _write_project(root, name, revs):
    """revs: {rev: spec-extra dict}"""
    pd = os.path.join(root, name)
    for r, extra in revs.items():
        os.makedirs(os.path.join(pd, "revisions", r), exist_ok=True)
        with open(os.path.join(pd, "revisions", r, "design_spec.json"), "w", encoding="utf-8") as f:
            json.dump({"project_id": name, **extra}, f)
    return pd


class _OfficeEnv(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.td.name, "work")
        self.office = os.path.join(self.td.name, "office")
        os.makedirs(self.root)
        self._old = os.environ.get("CADFABRIC_OFFICE_DIR")
        os.environ["CADFABRIC_OFFICE_DIR"] = self.office

    def tearDown(self):
        if self._old is None:
            os.environ.pop("CADFABRIC_OFFICE_DIR", None)
        else:
            os.environ["CADFABRIC_OFFICE_DIR"] = self._old
        self.td.cleanup()


class TestOfficeStandardsLayer(_OfficeEnv):
    def test_missing_office_dir_means_base_only(self):
        self.assertIsNone(lib_store.office_dir())
        base = lib_store.load_engineering_rules()["life_safety"]["people_per_wc"]
        self.assertEqual(base, 25)

    def test_office_file_changes_pipeline_rules(self):
        os.makedirs(self.office)
        with open(os.path.join(self.office, "engineering_presize.json"), "w") as f:
            json.dump({"life_safety": {"people_per_wc": 20}}, f)
        self.assertEqual(lib_store.load_engineering_rules()["life_safety"]["people_per_wc"], 20)
        # spec override still wins over the office standard
        self.assertEqual(lib_store.load_engineering_rules(spec={"engineering_overrides": {"life_safety": {"people_per_wc": 15}}})["life_safety"]["people_per_wc"], 15)


class TestMiningAndApproval(_OfficeEnv):
    def _three_projects(self, vals):
        for i, v in enumerate(vals):
            _write_project(self.root, f"p{i}", {"rev1": {}, "rev2": {"engineering_overrides": {"life_safety": {"people_per_wc": v}}}})

    def test_repeated_override_becomes_proposal_with_replay(self):
        self._three_projects([20, 20, 20])
        res = pl.scan(self.root)
        props = [p for p in res["proposals"] if p["kind"] == "office_default"]
        self.assertEqual(len(props), 1)
        p = props[0]
        self.assertEqual((p["path"], p["value"], p["current_value"]), (["life_safety", "people_per_wc"], 20, 25))
        self.assertEqual(p["replay"]["manual_overrides_made_redundant"], 3)
        self.assertEqual(len(p["evidence"]), 3)

    def test_disagreement_or_single_project_gives_no_proposal(self):
        self._three_projects([20, 20, 30])          # 2/3 < 0.75
        self.assertFalse([p for p in pl.scan(self.root)["proposals"] if p["kind"] == "office_default"])

    def test_single_project_is_not_a_standard(self):
        _write_project(self.root, "solo", {"rev1": {"engineering_overrides": {"life_safety": {"people_per_wc": 20}}}})
        self.assertFalse([p for p in pl.scan(self.root)["proposals"] if p["kind"] == "office_default"])

    def test_value_equal_to_current_standard_is_not_proposed(self):
        self._three_projects([25, 25, 25])
        self.assertFalse([p for p in pl.scan(self.root)["proposals"] if p["kind"] == "office_default"])

    def test_approve_needs_person_applies_and_is_not_reproposed(self):
        self._three_projects([20, 20, 20])
        pid = next(p["id"] for p in pl.scan(self.root)["proposals"] if p["kind"] == "office_default")
        with self.assertRaises(ValueError):
            pl.approve(pid, "")
        self.assertEqual(lib_store.load_engineering_rules()["life_safety"]["people_per_wc"], 25)
        pl.approve(pid, "KTS chủ trì")
        self.assertEqual(lib_store.load_engineering_rules()["life_safety"]["people_per_wc"], 20)
        doc = json.load(open(os.path.join(self.office, "engineering_presize.json")))
        self.assertEqual(doc["_learned"][0]["approved_by"], "KTS chủ trì")
        res2 = pl.scan(self.root)
        self.assertFalse([p for p in res2["proposals"] if p["kind"] == "office_default"])
        with self.assertRaises(ValueError):
            pl.approve(pid, "KTS chủ trì")

    def test_rejected_is_remembered(self):
        self._three_projects([20, 20, 20])
        pid = next(p["id"] for p in pl.scan(self.root)["proposals"] if p["kind"] == "office_default")
        pl.reject(pid, "chuẩn QCVN không cho phép")
        pl.scan(self.root)
        self.assertEqual(pl.load_ledger()["proposals"][pid]["status"], "rejected")
        self.assertEqual(lib_store.load_engineering_rules()["life_safety"]["people_per_wc"], 25)


class TestChecklistAndRevisionLog(_OfficeEnv):
    def test_gate_failing_on_two_projects_becomes_checklist_shown_in_report(self):
        for n in ("a", "b"):
            pd = _write_project(self.root, n, {"rev1": {}})
            pl.log_event(pd, "build", {"rev": "rev1", "failed_gates": ["A4_life_safety"]})
        pd = _write_project(self.root, "c", {"rev1": {}})
        pl.log_event(pd, "build", {"rev": "rev1", "failed_gates": ["A9_other"]})
        props = [p for p in pl.scan(self.root)["proposals"] if p["kind"] == "review_checklist"]
        self.assertEqual([p["topic"] for p in props], ["A4_life_safety"])
        pl.approve(props[0]["id"], "KCS")
        md = render_scorecard_markdown({"stages": [], "metrics": {}})
        self.assertIn("A4_life_safety", md)

    def test_revision_log_records_why_and_repeated_change_is_mined(self):
        patch = {"operations": [{"op": "update_element", "target_id": "D-F1-01", "fields": {"width_mm": 1000}}],
                 "meta": {"reason": "CĐT muốn cửa rộng hơn", "requested_by": "CDT", "source": "client_comment"}}
        for n in ("a", "b"):
            pd = _write_project(self.root, n, {"rev1": {}, "rev2": {}})
            e = pl.record_revision(pd, "rev1", "rev2", patch, {"a": 1}, {"a": 2})
            self.assertTrue(e["reason_recorded"])
            self.assertEqual(e["ops"], [{"op": "update_element", "target_prefix": "D", "fields": ["width_mm"]}])
            self.assertNotIn("1000", json.dumps(e["ops"]))
            self.assertTrue(os.path.isfile(os.path.join(pd, "revisions", "rev2", "revision_log.json")))
        props = pl.scan(self.root)["proposals"]
        chk = [p for p in props if p["kind"] == "review_checklist"]
        self.assertTrue(chk and "CĐT muốn cửa rộng hơn" in chk[0]["reasons"])
        self.assertFalse([p for p in props if p["kind"] == "process_note"])

    def test_change_without_reason_is_flagged(self):
        pd = _write_project(self.root, "x", {"rev1": {}, "rev2": {}})
        e = pl.record_revision(pd, "rev1", "rev2", {"operations": []}, {}, {})
        self.assertFalse(e["reason_recorded"])
        self.assertTrue([p for p in pl.scan(self.root)["proposals"] if p["kind"] == "process_note"])


if __name__ == "__main__":
    unittest.main()
