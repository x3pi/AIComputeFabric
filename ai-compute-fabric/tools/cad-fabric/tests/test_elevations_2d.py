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
