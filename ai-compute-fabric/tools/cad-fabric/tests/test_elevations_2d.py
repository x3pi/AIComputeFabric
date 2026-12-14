"""Elevations and sections come from the same spec as the plans; every opening is on exactly one face or interior; geometry checked in closed form."""
import json, os, tempfile, unittest
from cadfabric.arch import elevations_2d as E


def _spec():
    walls = [
        {"id": "WF", "storey_id": "F1", "start_mm": [0, 0], "end_mm": [10000, 0], "thickness_mm": 200, "height_mm": 3000, "is_exterior": True},
        {"id": "WR", "storey_id": "F1", "start_mm": [0, 8000], "end_mm": [10000, 8000], "thickness_mm": 200, "height_mm": 3000, "is_exterior": True},
        {"id": "WL", "storey_id": "F1", "start_mm": [0, 0], "end_mm": [0, 8000], "thickness_mm": 200, "height_mm": 3000, "is_exterior": True},
        {"id": "WRT", "storey_id": "F1", "start_mm": [10000, 0], "end_mm": [10000, 8000], "thickness_mm": 200, "height_mm": 3000, "is_exterior": True},
        {"id": "WI", "storey_id": "F1", "start_mm": [5000, 0], "end_mm": [5000, 8000], "thickness_mm": 100, "height_mm": 3000, "is_exterior": False},
    ]
    ops = [
        {"id": "DF", "storey_id": "F1", "host_wall_id": "WF", "kind": "door", "sku": "D", "offset_mm": 1000, "width_mm": 1000, "height_mm": 2100},
        {"id": "WIN-R", "storey_id": "F1", "host_wall_id": "WRT", "kind": "window", "sku": "W", "offset_mm": 2000, "width_mm": 1200, "height_mm": 1200, "sill_height_mm": 900},
        {"id": "WIN-I", "storey_id": "F1", "host_wall_id": "WI", "kind": "window", "sku": "W", "offset_mm": 3000, "width_mm": 1000, "height_mm": 1200, "sill_height_mm": 900},
    ]
    return {"name": "t", "storeys": [{"id": "F1", "name": "T1", "elevation_mm": 0, "height_mm": 3000}],
            "slabs": [{"id": "S", "storey_id": "F1", "rect_mm": [0, 0, 10000, 8000], "thickness_mm": 120}],
            "walls": walls, "openings": ops, "columns": [], "beams": [], "spaces": [], "stairs": [], "facade_elements": [], "palette": {}, "grids": {}}


class T(unittest.TestCase):
    def test_classification(self):
        c = E.classify_openings(_spec())
        self.assertEqual(c, {"DF": "front", "WIN-R": "right", "WIN-I": "inside"})

    def test_front_opening_position_is_exact(self):
        sc = E.elevation_scene(_spec(), "front")
        poly = [p for p in sc["prims"] if p["t"] == "poly" and p.get("id") == "DF"][0]
        us = sorted({q[0] for q in poly["pts"]}); zs = sorted({q[1] for q in poly["pts"]})
        self.assertEqual((us, zs), ([1000.0, 2000.0], [0.0, 2100.0]))

    def test_right_face_maps_y_to_u_and_sill(self):
        sc = E.elevation_scene(_spec(), "right")
        poly = [p for p in sc["prims"] if p["t"] == "poly" and p.get("id") == "WIN-R"][0]
        self.assertEqual(sorted({q[0] for q in poly["pts"]}), [2000.0, 3200.0])
        self.assertEqual(sorted({q[1] for q in poly["pts"]}), [900.0, 2100.0])

    def test_left_view_mirrors_horizontally(self):
        s = _spec()
        s["openings"].append({"id": "WIN-L", "storey_id": "F1", "host_wall_id": "WL", "kind": "window", "sku": "W", "offset_mm": 500, "width_mm": 1000, "height_mm": 1000, "sill_height_mm": 900})
        poly = [p for p in E.elevation_scene(s, "left")["prims"] if p["t"] == "poly" and p.get("id") == "WIN-L"][0]
        self.assertEqual(sorted({q[0] for q in poly["pts"]}), [6500.0, 7500.0])           # 8000 - (500..1500)

    def test_check_matches_and_detects_a_hidden_opening(self):
        s = _spec()
        chk = E.check_drawings(s)
        self.assertEqual((chk["status"], chk["per_side"]["front"], chk["per_side"]["right"], chk["inside"]), ("khop", 1, 1, 1))
        sc = {k: E.elevation_scene(s, k) for k in E.SIDES}
        sc["front"]["drawn_openings"] = []                                                  # simulate a drawing that lost the door
        self.assertEqual(E.check_drawings(s, sc)["exterior_not_drawn"], ["DF"])

    def test_skew_wall_is_reported_not_guessed(self):
        s = _spec()
        s["walls"].append({"id": "WS", "storey_id": "F1", "start_mm": [0, 0], "end_mm": [3000, 3000], "thickness_mm": 200, "height_mm": 3000})
        s["openings"].append({"id": "OS", "storey_id": "F1", "host_wall_id": "WS", "kind": "window", "sku": "W", "offset_mm": 100, "width_mm": 500, "height_mm": 500})
        self.assertEqual(E.check_drawings(s)["skew_not_drawn"], ["OS"])

    def test_section_cuts_wall_and_leaves_door_gap(self):
        s = _spec()
        sc = E.section_scene(s, 1.0, "B-B")                       # plane along the front wall (y=0..): wall WF is cut lengthwise
        cuts = [p for p in sc["prims"] if p["layer"] == "A-WALL-CUT"]
        spans = sorted((min(q[0] for q in p["pts"]), max(q[0] for q in p["pts"]), min(q[1] for q in p["pts"]), max(q[1] for q in p["pts"])) for p in cuts if p["pts"][0][1] == 0.0 or True)
        # the door (1000..2000, up to 2100) leaves a gap in the full-height cut: no cut polygon may cover x in (1000,2000) below z=2100
        for lo, hi, z0, z1 in spans:
            if lo < 1999 and hi > 1001:
                self.assertGreaterEqual(z0, 2100.0 - 1e-6, (lo, hi, z0, z1))
        glass = [p for p in sc["prims"] if p["layer"] == "A-WIND"]
        self.assertEqual(len(glass), 1)

    def test_section_planes_never_duplicate(self):
        s = _spec()
        s["stairs"] = [{"storey_id": "F1", "rect_mm": [1000, 3000, 2000, 2000], "num_risers": 20, "total_rise_mm": 3000}]
        s["spaces"] = [{"id": "SP", "storey_id": "F1", "name": "Khách", "kind": "living", "rect_mm": [0, 3500, 9000, 4000]}]
        pl = E.section_planes(s)
        self.assertEqual([p[0] for p in pl], ["B-B", "C-C"])
        self.assertEqual(len({round(p[1], -2) for p in pl}), 2)

    def test_section_includes_beyond_beams_slabs_stairs_and_roof_structure(self):
        s = _spec()
        s["beams"] = [{"id": "B-FAR", "storey_id": "F1", "start_mm": [0, 6000], "end_mm": [10000, 6000], "size_mm": [220, 450]}]
        s["slabs"].append({"id": "SL-FAR", "storey_id": "F1", "rect_mm": [0, 5000, 10000, 3000], "thickness_mm": 120})
        s["stairs"] = [{"id": "ST-1", "storey_id": "F1", "rect_mm": [2000, 3000, 2000, 2200], "num_risers": 21, "total_rise_mm": 3000, "tread_depth_mm": 280}]
        sc = E.section_scene(s, 1000.0, "A-A")
        layers = {p["layer"] for p in sc["prims"]}
        self.assertIn("A-BEYOND", layers)
        self.assertIn("A-ROOF", layers)
        beyond_texts = [p["s"] for p in sc["prims"] if p["layer"] == "A-BEYOND" and p["t"] == "text"]
        self.assertTrue(any("21 bậc" in t for t in beyond_texts), beyond_texts)
        sc_cut = E.section_scene(s, 3500.0, "B-B")
        strs_texts = [p["s"] for p in sc_cut["prims"] if p["layer"] == "A-STRS" and p["t"] == "text"]
        self.assertTrue(any("21 bậc" in t and "b=280" in t for t in strs_texts), strs_texts)

    def test_a02_dxf_has_openings_stairs_beams_and_roof(self):
        import ezdxf
        from cadfabric.arch import drawings_2d, nl_planner
        spec = nl_planner.compile_building_program_to_spec(
            {"building_type": "townhouse", "name": "dxf check", "width_mm": 5000, "depth_mm": 16000, "floors": 2},
            project_id="DXF-T",
        )
        with tempfile.TemporaryDirectory() as d:
            files = drawings_2d.generate_dxf_drawings(spec, d)
            a02 = next(p for p in files if os.path.basename(p) == "A02_Mat_Dung_Va_Mat_Cat_AA.dxf")
            doc = ezdxf.readfile(a02)
            layers_used = {e.dxf.layer for e in doc.modelspace()}
            self.assertTrue({"A-WIND", "A-DOOR", "A-ROOF", "A-WALL-CUT", "A-BEYOND"} <= layers_used, layers_used)

    def test_writers_produce_files(self):
        with tempfile.TemporaryDirectory() as d:
            r = E.generate_elevation_section_set(_spec(), d)
            names = {os.path.basename(f) for f in r["files"]}
            self.assertTrue({"MD01_Mat_Dung_Truoc.svg", "MD04_Mat_Dung_Trai.svg"} <= names)
            chk = json.load(open(os.path.join(d, "elevation_check.json")))
            self.assertEqual(chk["status"], "khop")
            self.assertIn("data-id=\"DF\"", open(os.path.join(d, "MD01_Mat_Dung_Truoc.svg"), encoding="utf-8").read())


if __name__ == "__main__":
    unittest.main()


class BeyondPlane(unittest.TestCase):
    def _spec(self):
        return {"storeys": [{"id": "F1", "elevation_mm": 0, "height_mm": 3000}],
                "walls": [{"id": "WA", "storey_id": "F1", "start_mm": [0, 2000], "end_mm": [6000, 2000], "thickness_mm": 200, "height_mm": 3000},
                          {"id": "WB", "storey_id": "F1", "start_mm": [0, 5000], "end_mm": [6000, 5000], "thickness_mm": 200, "height_mm": 3000},
                          {"id": "WC", "storey_id": "F1", "start_mm": [0, -1000], "end_mm": [6000, -1000], "thickness_mm": 200, "height_mm": 3000}],
                "openings": [{"id": "OB", "host_wall_id": "WB", "kind": "window", "offset_mm": 1000, "width_mm": 1200, "height_mm": 1200, "sill_height_mm": 900}],
                "slabs": [], "columns": [{"id": "C1", "storey_id": "F1", "center_mm": [3000, 4000], "size_mm": [300, 300]}], "spaces": [], "stairs": [], "beams": [], "grids": {}}

    def test_walls_past_plane_are_drawn_thin_with_openings_and_nearer_hides_farther(self):
        sc = E.section_scene(self._spec(), 0.0, "T")
        be = [p for p in sc["prims"] if p["layer"] == "A-BEYOND"]
        self.assertEqual(len(be), 4)                       # far wall, its window, column, near wall -- the wall behind the viewer (y=-1000) is absent
        w = lambda p: max(q[0] for q in p["pts"]) - min(q[0] for q in p["pts"])
        self.assertEqual([w(p) for p in be], [6000, 1200, 300, 6000])   # farthest wall, its window, then the column, then the nearest wall

    def test_wall_cut_by_the_plane_is_cut_not_beyond(self):
        sc = E.section_scene(self._spec(), 2000.0, "T")
        self.assertTrue([p for p in sc["prims"] if p["layer"] == "A-WALL-CUT"])
        self.assertEqual(len([p for p in sc["prims"] if p["layer"] == "A-BEYOND" and max(q[1] for q in p["pts"]) == 3000 and min(q[0] for q in p["pts"]) == 0]), 1)


try:
    import ifcopenshell  # noqa: F401
    HAVE_IFC = True
except ImportError:
    HAVE_IFC = False


@unittest.skipUnless(HAVE_IFC, "needs ifcopenshell")
class IfcOpeningCheck(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import copy
        from cadfabric.arch import nl_planner
        from cadfabric.arch.ifc_builder import compile_ifc4
        cls.tmp = tempfile.mkdtemp()
        cls.spec = nl_planner.compile_building_program_to_spec({"building_type": "mini_hotel", "name": "h", "width_mm": 9000, "depth_mm": 26000, "floors": 3}, project_id="T")
        cls.ifc = os.path.join(cls.tmp, "d.ifc")
        compile_ifc4(cls.spec, cls.ifc)
        cls.copy = copy

    def test_matching_ifc_passes(self):
        r = E.check_ifc_openings(self.spec, self.ifc)
        self.assertEqual(r["status"], "khop", r["problems"][:3])
        self.assertEqual(r["matched"], len(self.spec["openings"]))

    def test_moved_opening_is_caught(self):
        sp = self.copy.deepcopy(self.spec)
        sp["openings"][0]["offset_mm"] += 400
        r = E.check_ifc_openings(sp, self.ifc)
        self.assertEqual(r["status"], "lech")
        self.assertEqual([p["id"] for p in r["problems"]], [sp["openings"][0]["id"]])
        self.assertIn("vị trí", r["problems"][0]["problem"])

    def test_resized_missing_and_extra(self):
        sp = self.copy.deepcopy(self.spec)
        sp["openings"][1]["width_mm"] += 100
        gone = sp["openings"].pop(2)
        sp["openings"].append(dict(sp["openings"][0], id="GHOST"))
        ids = {p["id"]: p["problem"] for p in E.check_ifc_openings(sp, self.ifc)["problems"]}
        self.assertIn("kích thước", ids[sp["openings"][1]["id"]])
        self.assertIn("có trong IFC nhưng không có trong spec", ids[gone["id"]])
        self.assertEqual(ids["GHOST"], "không có trong IFC")

    def test_wrong_storey_is_caught(self):
        sp = self.copy.deepcopy(self.spec)
        op = next(o for o in sp["openings"] if o["storey_id"] == "F2")
        op["storey_id"] = "F3"
        ids = {p["id"]: p["problem"] for p in E.check_ifc_openings(sp, self.ifc)["problems"]}
        self.assertIn("tầng IFC", ids[op["id"]])

    def test_no_file_is_not_a_pass(self):
        self.assertEqual(E.check_ifc_openings(self.spec, "/nonexistent.ifc")["status"], "khong_kiem")
