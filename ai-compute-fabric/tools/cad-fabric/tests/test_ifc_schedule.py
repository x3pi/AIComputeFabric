"""W4.1: the quantity schedule must equal the model's own element counts, and doors/windows must equal what the design spec declares."""
import copy
import os
import tempfile
import unittest

try:
    import ifcopenshell  # noqa: F401
    from cadfabric.arch import ifc_builder, ifc_schedule, nl_planner
    HAVE = True
except Exception:
    HAVE = False


@unittest.skipUnless(HAVE, "needs ifcopenshell (architecture Python)")
class TestIfcSchedule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.TemporaryDirectory()
        cls.spec = nl_planner.synthesize_shophouse_spec({"width_mm": 5000, "depth_mm": 17000, "floors": 3})
        cls.ifc = os.path.join(cls.td.name, "m.ifc")
        ifc_builder.compile_ifc4(copy.deepcopy(cls.spec), cls.ifc)
        cls.rows = ifc_schedule.build_schedule(cls.ifc)

    @classmethod
    def tearDownClass(cls):
        cls.td.cleanup()

    def test_totals_equal_model_counts(self):
        r = ifc_schedule.reconcile(self.ifc, self.rows)
        self.assertTrue(r["match"], r["differences"])
        self.assertGreater(sum(r["model_counts"].values()), 20)

    def test_doors_and_windows_equal_design_spec(self):
        doors = sum(1 for o in self.spec["openings"] if o.get("kind") == "door")
        wins = sum(1 for o in self.spec["openings"] if o.get("kind") != "door")
        got = {}
        for r in self.rows:
            got[r["class"]] = got.get(r["class"], 0) + r["count"]
        self.assertEqual((got.get("IfcDoor", 0), got.get("IfcWindow", 0)), (doors, wins))

    def test_a_dropped_row_is_caught(self):
        r = ifc_schedule.reconcile(self.ifc, self.rows[1:])
        self.assertFalse(r["match"])

    def test_documents_step_writes_schedule_and_reports_match(self):
        import json
        import shutil
        from cadfabric.arch import flow_pro as FP
        pd = os.path.join(self.td.name, "proj")
        rd = os.path.join(pd, "revisions", "rev1")
        os.makedirs(os.path.join(rd, "build"))
        shutil.copy(self.ifc, os.path.join(rd, "build", "design.ifc"))
        json.dump(self.spec, open(os.path.join(rd, "design_spec.json"), "w"))
        r = FP.step_documents(pd, "rev1", {}, lambda m: None)
        self.assertEqual(r["ifc_schedule"]["status"], "khop")
        self.assertTrue(os.path.isfile(os.path.join(rd, "documents", "bang_thong_ke_ifc.csv")))

    def test_csv(self):
        p = ifc_schedule.write_csv(self.rows, os.path.join(self.td.name, "s.csv"))
        self.assertEqual(len(open(p, encoding="utf-8-sig").read().splitlines()), len(self.rows) + 1)


if __name__ == "__main__":
    unittest.main()
