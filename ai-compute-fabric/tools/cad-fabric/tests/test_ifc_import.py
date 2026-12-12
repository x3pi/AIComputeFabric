"""IFC import: round trip on a hand-built IFC with known geometry (mm), plus rule/CLI behaviour."""
import json
import os
import tempfile
import unittest

try:
    import ifcopenshell  # noqa: F401
    from tests.test_clash3d import _box
    import ifcopenshell.api
    import numpy as np  # noqa: F401
    HAVE = True
except Exception:
    HAVE = False


def build(path):
    api = ifcopenshell.api
    f = ifcopenshell.file(schema="IFC4")
    api.run("root.create_entity", f, ifc_class="IfcProject", name="Nhà thử")
    api.run("unit.assign_unit", f, length={"is_metric": True, "raw": "MILLIMETERS"})
    ctx = api.run("context.add_context", f, context_type="Model")
    body = api.run("context.add_context", f, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=ctx)
    site = api.run("root.create_entity", f, ifc_class="IfcSite", name="s"); bld = api.run("root.create_entity", f, ifc_class="IfcBuilding", name="b")
    st1 = api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name="Tầng 1"); st2 = api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name="Mái")
    st1.Elevation = 0.0; st2.Elevation = 3000.0
    api.run("aggregate.assign_object", f, products=[site], relating_object=f.by_type("IfcProject")[0]); api.run("aggregate.assign_object", f, products=[bld], relating_object=site)
    api.run("aggregate.assign_object", f, products=[st1, st2], relating_object=bld)
    B = lambda *a: _box(f, body, *a, None, None)
    def box(cls, name, x0, x1, y0, y1, z0, z1, st):
        el = _box(f, body, cls, name, x0, x1, y0, y1, z0, z1, st, None); return el
    w = box("IfcWall", "WFRONT", 0, 6000, 0, 200, 0, 3000, st1)                 # exterior (on the perimeter)
    box("IfcWall", "WMID", 0, 6000, 3000, 3100, 0, 3000, st1)                    # interior-ish (not on the perimeter once the slab spans to y=6000)
    box("IfcWall", "WBACK", 0, 6000, 5800, 6000, 0, 3000, st1)
    box("IfcWall", "STUB", 100, 200, 4000, 4200, 0, 3000, st1)                    # 100 mm long piece: dropped, and the report must say so
    box("IfcColumn", "COL", 2000, 2300, 2000, 2400, 0, 3000, st1)
    box("IfcColumn", "COL_OUT", -300, -100, -500, -300, 0, 3000, st1)               # sticks out: model origin shifts by (-300, -500), x != y
    box("IfcBeam", "BEAM", 0, 6000, 1000, 1200, 2600, 3000, st1)
    box("IfcSlab", "SLAB", 0, 6000, 0, 6000, -150, 0, st1)
    box("IfcSlab", "ROOFSLAB", 0, 6000, 0, 6000, 3000, 3200, st2)
    f.write(path)


@unittest.skipUnless(HAVE, "needs ifcopenshell (use .venv-arch)")
class TestIfcImport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.TemporaryDirectory(); cls.ifc = os.path.join(cls.td.name, "m.ifc"); build(cls.ifc)

    @classmethod
    def tearDownClass(cls):
        cls.td.cleanup()

    def test_known_geometry(self):
        from cadfabric.arch import ifc_import as II
        from cadfabric.arch.lib_store import load_ifc_import_rules
        spec, rep = II.run(self.ifc, load_ifc_import_rules())
        self.assertEqual([s["elevation_mm"] for s in spec["storeys"]], [0, 3000])
        self.assertEqual(spec["storeys"][0]["height_mm"], 3000)
        self.assertTrue(spec["storeys"][1].get("is_roof"))                           # name "Mái"
        W = {w["ifc_guid"]: w for w in spec["walls"]}
        self.assertEqual(len(W), 3)
        front = [w for w in spec["walls"] if w["id"].endswith("WFRONT")][0]
        sx, sy = rep["origin_shift_mm"]
        self.assertEqual(front["thickness_mm"], 200)
        self.assertEqual(sorted([front["start_mm"][0], front["end_mm"][0]]), [0 - sx, 6000 - sx]); self.assertEqual(front["start_mm"][1], 100 - sy)
        self.assertTrue(front["is_exterior"])
        self.assertFalse([w for w in spec["walls"] if w["id"].endswith("WMID")][0]["is_exterior"])
        self.assertEqual((sx, sy), (-300, -500))
        c = [x for x in spec["columns"] if x["id"].endswith("COL")][0]; self.assertEqual(c["size_mm"], [300, 400]); self.assertEqual(c["center_mm"], [2150 - sx, 2200 - sy])
        b = spec["beams"][0]; self.assertEqual(b["size_mm"], [200, 400])
        self.assertEqual(sorted(x["thickness_mm"] for x in spec["slabs"]), [150, 200])
        self.assertTrue(all(x["status"] == "IMPORTED" for k in ("walls", "columns", "beams", "slabs") for x in spec[k]))     # nothing is verified
        self.assertEqual(spec["site"]["status"], "ASSUMED")
        self.assertIn("cầu thang", rep["not_recovered"])
        self.assertEqual(rep["in_file"]["wall"], 4)
        self.assertEqual(rep["not_imported"]["wall"]["missing"], 1); self.assertIn("ngắn hơn", rep["not_imported"]["wall"]["why"][0])
        self.assertTrue(any("wall 3/4" in w for w in rep["warnings"]))

    def test_import_to_project_and_no_overwrite(self):
        from cadfabric.arch import ifc_import as II
        pd = os.path.join(self.td.name, "p")
        r = II.import_to_project(self.ifc, pd, "rev1")
        self.assertEqual(r["validate_errors"], 0)
        for rel in ("design_spec.json", "build/design.ifc", "build/ifc_import_report.json"):
            self.assertTrue(os.path.isfile(os.path.join(pd, "revisions", "rev1", rel)), rel)
        rep = json.load(open(os.path.join(pd, "revisions", "rev1", "build", "ifc_import_report.json")))
        self.assertEqual(len(rep["source_sha256"]), 64)
        with self.assertRaises(FileExistsError):
            II.import_to_project(self.ifc, pd, "rev1")

    def test_ifc_without_storeys_is_refused(self):
        import ifcopenshell
        from cadfabric.arch import ifc_import as II
        from cadfabric.arch.lib_store import load_ifc_import_rules
        p = os.path.join(self.td.name, "e.ifc"); f = ifcopenshell.file(schema="IFC4"); f.create_entity("IfcProject", GlobalId=ifcopenshell.guid.new(), Name="x"); f.write(p)
        with self.assertRaises(ValueError):
            II.run(p, load_ifc_import_rules())


if __name__ == "__main__":
    unittest.main()
