"""The 'edit' stage of the pipeline: a step like any other, records what the hands changed, never edits the design; saving from the editor completes it."""
import json
import os
import shutil
import unittest

from cadfabric.arch import change_set as C, dashboard as D, edit_stage, furnish
from tests.test_change_set import add_tv, make_project


class TestEditStage(unittest.TestCase):
    def setUp(self):
        self.pd = make_project()

    def tearDown(self):
        shutil.rmtree(self.pd, ignore_errors=True)

    def _spec_bytes(self, rev):
        return open(os.path.join(self.pd, "revisions", rev, "design_spec.json"), "rb").read()

    def test_the_step_is_in_the_flow_right_after_archviz_and_has_a_function(self):
        ids = [s["id"] for s in D.load_flow(None)[0]["steps"]]
        self.assertEqual(ids[ids.index("archviz") + 1], "edit")
        self.assertLess(ids.index("build"), ids.index("archviz"))
        self.assertIn("edit", D.STEP_FUNCS)

    def test_first_revision_has_nothing_to_compare_and_the_step_does_not_touch_the_design(self):
        before, logs = self._spec_bytes("rev1"), []
        with self.assertRaises(RuntimeError):                      # no 3D model yet -> nothing to drag on
            edit_stage.step(self.pd, "rev1", {}, logs.append)
        self.assertFalse(edit_stage.model_ready(self.pd, "rev1"))
        os.makedirs(os.path.join(self.pd, "revisions", "rev1", "build"), exist_ok=True)
        open(os.path.join(self.pd, "revisions", "rev1", "build", "building.glb"), "wb").write(b"glTF")
        self.assertTrue(edit_stage.model_ready(self.pd, "rev1"))
        res = edit_stage.step(self.pd, "rev1", {}, logs.append)
        self.assertEqual((res["base_rev"], res["counts"]), (None, {"added": 0, "removed": 0, "changed": 0}))
        self.assertTrue(os.path.isfile(os.path.join(self.pd, "revisions", "rev1", edit_stage.REL)))
        self.assertEqual(self._spec_bytes("rev1"), before)

    def test_saving_from_the_basket_records_the_hand_edits_of_the_new_revision(self):
        spec = json.loads(self._spec_bytes("rev1"))
        C.add(self.pd, "rev1", add_tv(spec), "Thêm tivi", by="Lan")
        res = C.commit(self.pd, "Họp chủ nhà", "Lan", build=False)
        doc = json.load(open(os.path.join(self.pd, "revisions", res["rev"], edit_stage.REL), encoding="utf-8"))
        self.assertEqual((doc["base_rev"], doc["by"], doc["counts"]["added"]), ("rev1", "Lan", 1))
        self.assertTrue(any("FX-F1-ADD-1" in x for x in doc["lines"]))
        self.assertEqual(res["edit_summary"]["added"], 1)

    def test_items_still_waiting_in_the_basket_are_reported(self):
        spec = json.loads(self._spec_bytes("rev1"))
        C.add(self.pd, "rev1", add_tv(spec), "Thêm tivi", by="Lan")
        self.assertEqual(edit_stage.summarize(self.pd, "rev1")["basket_waiting"], 1)


    def test_the_studio_endpoint_reads_the_recorded_summary_and_says_when_there_is_none(self):
        from types import SimpleNamespace
        from cadfabric import web_arch
        sess = SimpleNamespace(local=True, cfg={"workspace": self.pd})
        code, d = web_arch.edit_summary_state(sess, self.pd, {"rev": ["rev1"]})
        self.assertEqual((code, d.get("missing")), (200, True))
        edit_stage.summarize(self.pd, "rev1", by="Lan")
        code, d = web_arch.edit_summary_state(sess, self.pd, {"rev": ["rev1"]})
        self.assertEqual((d["by"], d.get("missing")), ("Lan", None))
        self.assertEqual(web_arch.edit_summary_state(sess, self.pd, {"rev": ["../x"]})[0], 400)
        self.assertEqual(web_arch.edit_summary_state(SimpleNamespace(local=False), self.pd, {"rev": ["rev1"]})[0], 403)


if __name__ == "__main__":
    unittest.main()
