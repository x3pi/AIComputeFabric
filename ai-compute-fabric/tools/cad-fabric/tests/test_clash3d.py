"""Clash detection on a hand-built IFC with KNOWN answers (boxes in mm, everything axis-aligned so volumes are exact)."""
import csv
import os
import tempfile
import unittest
import zipfile

try:
    import ifcopenshell
    import ifcopenshell.api
    import numpy as np
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common  # noqa: F401
    HAVE = True
except Exception:   # the host python has none of these
    HAVE = False


def _box(f, body, cls, name, x0, x1, y0, y1, z0, z1, storey, container):
    api = ifcopenshell.api
    el = api.run("root.create_entity", f, ifc_class=cls, name=name)
    prof = f.create_entity("IfcRectangleProfileDef", ProfileType="AREA", XDim=float(x1 - x0), YDim=float(y1 - y0))
    rep = api.run("geometry.add_profile_representation", f, context=body, profile=prof, depth=float(z1 - z0) / 1000.0)   # depth is SI (metres)
    api.run("geometry.assign_representation", f, product=el, representation=rep)
    m = np.eye(4); m[:3, 3] = [(x0 + x1) / 2, (y0 + y1) / 2, z0]
    api.run("geometry.edit_object_placement", f, product=el, matrix=m, is_si=False)
    api.run("spatial.assign_container", f, products=[el], relating_structure=storey)
    return el


def build_golden(path):
    api = ifcopenshell.api
    f = ifcopenshell.file(schema="IFC4")
    api.run("root.create_entity", f, ifc_class="IfcProject", name="golden")
    api.run("unit.assign_unit", f, length={"is_metric": True, "raw": "MILLIMETERS"})
    ctx = api.run("context.add_context", f, context_type="Model")
    body = api.run("context.add_context", f, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=ctx)
    site = api.run("root.create_entity", f, ifc_class="IfcSite", name="s")
    bld = api.run("root.create_entity", f, ifc_class="IfcBuilding", name="b")
    st = api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name="L1")
    api.run("aggregate.assign_object", f, products=[site], relating_object=f.by_type("IfcProject")[0])
    api.run("aggregate.assign_object", f, products=[bld], relating_object=site)
    api.run("aggregate.assign_object", f, products=[st], relating_object=bld)
    B = lambda *a: _box(f, body, *a, st, None)
    B("IfcWall", "WALL", 0, 4000, 0, 200, 0, 3000)
    B("IfcPipeSegment", "DUCT_THROUGH_WALL", 1000, 1100, -500, 700, 1000, 1100)      # x100 * y200 (inside wall) * z100 = 2,000,000
    B("IfcPipeSegment", "DUCT_CLEAR", 3000, 3100, -500, -300, 1000, 1100)             # stops before the wall
    B("IfcColumn", "COLUMN_TOUCHING_WALL_END", 4000, 4300, -50, 250, 0, 3000)         # shares the face x=4000 -> 0 penetration
    B("IfcBeam", "BEAM", 0, 4000, 300, 500, 2500, 2800)
    B("IfcPipeSegment", "DUCT_THROUGH_BEAM", 2000, 2100, 200, 800, 2600, 2700)        # touches the wall face y=200, crosses the beam: 100*200*100
    B("IfcLightFixture", "LIGHT_RECESSED_IN_SLAB", 500, 700, 300, 500, -50, 100)     # recessed into the slab: 200*200*50 = 2,000,000, SOFT
    B("IfcSlab", "SLAB_VS_COLUMN", -100, 5000, -100, 600, -300, 0)                    # touches walls/columns from below; ignore pair anyway
    f.write(path)


@unittest.skipUnless(HAVE, "needs ifcopenshell + OCP (use .venv-arch)")
class TestClash3D(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.TemporaryDirectory()
        cls.ifc = os.path.join(cls.td.name, "golden.ifc")
        build_golden(cls.ifc)

    @classmethod
    def tearDownClass(cls):
        cls.td.cleanup()

    def test_exact_known_clashes(self):
        from cadfabric.arch import clash3d
        r = clash3d.detect(self.ifc)
        got = {frozenset((c["a_name"], c["b_name"])): c for c in r["clashes"] if c["severity"] == "hard"}
        soft = [c for c in r["clashes"] if c["severity"] == "soft"]
        self.assertEqual([frozenset((c["a_name"], c["b_name"])) for c in soft], [frozenset(("SLAB_VS_COLUMN", "LIGHT_RECESSED_IN_SLAB"))])
        self.assertAlmostEqual(soft[0]["volume_mm3"], 2_000_000, delta=2_000)
        self.assertEqual(set(got), {frozenset(("WALL", "DUCT_THROUGH_WALL")), frozenset(("BEAM", "DUCT_THROUGH_BEAM"))})
        for c in got.values():
            self.assertEqual(c["method"], "exact")
            self.assertAlmostEqual(c["volume_mm3"], 2_000_000, delta=2_000)           # 0.1 %
        self.assertEqual((r["counts"]["hard"], r["counts"]["soft"], r["counts"]["total"]), (2, 1, 3))

    def test_rules_are_data(self):
        from cadfabric.arch import clash3d
        from cadfabric.arch.lib_store import load_clash_rules
        rules = load_clash_rules(spec={"clash_overrides": {"ignore_ifc_pairs": [], "pairs": [["ARC", "MEP"]]}})
        names = {frozenset((c["a_name"], c["b_name"])) for c in clash3d.detect(self.ifc, rules)["clashes"] if c["severity"] == "hard"}
        self.assertEqual(names, {frozenset(("WALL", "DUCT_THROUGH_WALL"))})            # STR-MEP pair switched off by the override
        rules2 = load_clash_rules(spec={"clash_overrides": {"min_volume_mm3": 3_000_000}})
        self.assertEqual(clash3d.detect(self.ifc, rules2)["counts"]["total"], 0)

    def test_tolerance_ignores_touching(self):
        from cadfabric.arch import clash3d
        from cadfabric.arch.lib_store import load_clash_rules
        rules = load_clash_rules(spec={"clash_overrides": {"tolerance_mm": 150}})        # duct penetration is 100/200/100 mm: below 150 on two axes
        self.assertEqual(clash3d.detect(self.ifc, rules)["counts"]["total"], 0)

    def test_ignore_pairs_cover_the_standard_case_twin(self):
        """Revit exports IfcWallStandardCase; every intended-contact rule written for IfcWall must exist for it too."""
        from cadfabric.arch.lib_store import load_clash_rules
        pairs = {frozenset(p) for p in load_clash_rules()["ignore_ifc_pairs"]}
        for p in list(pairs):
            if "IfcWall" in p:
                twin = frozenset("IfcWallStandardCase" if x == "IfcWall" else x for x in p)
                self.assertIn(twin, pairs, sorted(p))

    def test_csv_and_bcf(self):
        from cadfabric.arch import clash3d
        r = clash3d.detect(self.ifc)
        p = clash3d.write_csv(r, os.path.join(self.td.name, "c.csv"))
        rows = list(csv.DictReader(open(p, encoding="utf-8-sig")))
        self.assertEqual(len(rows), 3)
        b = clash3d.write_bcf(r, os.path.join(self.td.name, "c.bcf"))
        z = zipfile.ZipFile(b)
        self.assertIn("bcf.version", z.namelist())
        self.assertEqual(len([n for n in z.namelist() if n.endswith("markup.bcf")]), 3)
        import xml.dom.minidom
        for n in z.namelist():
            xml.dom.minidom.parseString(z.read(n))                                       # well-formed


def _model_file(path, items):
    """items: [(cls, name, x0,x1,y0,y1,z0,z1)] -> small IFC4 file (mm)."""
    api = ifcopenshell.api
    f = ifcopenshell.file(schema="IFC4")
    api.run("root.create_entity", f, ifc_class="IfcProject", name="p")
    api.run("unit.assign_unit", f, length={"is_metric": True, "raw": "MILLIMETERS"})
    ctx = api.run("context.add_context", f, context_type="Model")
    body = api.run("context.add_context", f, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=ctx)
    site = api.run("root.create_entity", f, ifc_class="IfcSite", name="s"); bld = api.run("root.create_entity", f, ifc_class="IfcBuilding", name="b")
    st = api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name="L1")
    api.run("aggregate.assign_object", f, products=[site], relating_object=f.by_type("IfcProject")[0]); api.run("aggregate.assign_object", f, products=[bld], relating_object=site)
    api.run("aggregate.assign_object", f, products=[st], relating_object=bld)
    for it in items:
        _box(f, body, it[0], it[1], *it[2:], st, None)
    f.write(path)


@unittest.skipUnless(HAVE, "needs ifcopenshell + OCP (use .venv-arch)")
class TestFederated(unittest.TestCase):
    def test_three_files_cross_discipline_only(self):
        from cadfabric.arch import clash3d
        with tempfile.TemporaryDirectory() as td:
            a, s_, m = (os.path.join(td, n) for n in ("arc.ifc", "str.ifc", "mep.ifc"))
            _model_file(a, [("IfcWall", "WALL", 0, 4000, 0, 200, 0, 3000), ("IfcWall", "WALL2", 0, 4000, 5000, 5200, 0, 3000)])
            _model_file(s_, [("IfcBeam", "BEAM", 0, 4000, 1000, 1200, 2500, 2800), ("IfcColumn", "COL_IN_WALL2", 1000, 1300, 5000, 5200, 0, 3000)])
            _model_file(m, [("IfcPipeSegment", "PIPE_WALL", 1000, 1100, -500, 700, 1000, 1100), ("IfcPipeSegment", "PIPE_BEAM", 2000, 2100, 900, 1500, 2600, 2700),
                            ("IfcPipeSegment", "PIPE_CLEAR", 3000, 3100, 3000, 3500, 1000, 1100)])
            models = [{"label": "ARC", "path": a, "discipline": "ARC"}, {"label": "STR", "path": s_, "discipline": "STR"}, {"label": "MEP", "path": m, "discipline": "MEP"}]
            r = clash3d.detect_federated(models)
            got = {(c["a_model"], c["a_name"], c["b_model"], c["b_name"]) for c in r["clashes"]}
            pairs = {frozenset((x[1], x[3])) for x in got}
            self.assertEqual(pairs, {frozenset(("WALL", "PIPE_WALL")), frozenset(("BEAM", "PIPE_BEAM"))})      # column inside WALL2 is an intended wall-column contact: ignored by rule
            self.assertTrue(all(c["method"] == "exact" for c in r["clashes"]))
            vol = {frozenset((c["a_name"], c["b_name"])): c["volume_mm3"] for c in r["clashes"]}
            self.assertAlmostEqual(vol[frozenset(("WALL", "PIPE_WALL"))], 100 * 200 * 100, delta=20)
            self.assertAlmostEqual(vol[frozenset(("BEAM", "PIPE_BEAM"))], 100 * 200 * 100, delta=20)         # beam y 1000..1200 inside pipe y 900..1500 -> 200 deep
            self.assertEqual([m_["elements"] for m_ in r["models"]], [2, 2, 3])
            # files that do not share coordinates are flagged
            far = os.path.join(td, "far.ifc"); _model_file(far, [("IfcPipeSegment", "FAR", 900000, 900100, 900000, 900100, 0, 100)])
            r2 = clash3d.detect_federated([models[0], {"label": "FAR", "path": far, "discipline": "MEP"}])
            self.assertTrue(r2["coordinate_warnings"])

    def test_inside_out_mesh_still_gives_the_right_volume_and_failed_boolean_is_never_inflated(self):
        import numpy as np
        from cadfabric.arch import clash3d
        v = np.array([[x, y, z] for x in (0., 1000.) for y in (0., 1000.) for z in (0., 1000.)])
        f = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
        mk = lambda faces, off: {"cls": "IfcWall", "name": "x", "verts": v + off, "faces": faces, "min": (v + off).min(0), "max": (v + off).max(0), "model": None}
        sol_a, sol_b = clash3d._solid(mk(f, 0)), clash3d._solid(mk(f[:, ::-1], 0))          # b has flipped orientation
        self.assertIsNotNone(sol_a); self.assertIsNotNone(sol_b)
        self.assertAlmostEqual(clash3d._signed_volume(sol_b), 1e9, delta=1e6)
        sol_c = clash3d._solid(mk(f[:, ::-1], 500.0))
        self.assertAlmostEqual(clash3d._common_volume(sol_a, sol_c), 500.0 ** 3, delta=1e6)  # 500^3 overlap
        self.assertIsNone(clash3d._solid(mk(f[:6], 0)))                                      # open shell (half the faces): no trustworthy solid


if __name__ == "__main__":
    unittest.main()
