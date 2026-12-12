import json, os, tempfile, unittest
from cadfabric.arch import egress_2d as G


def _spec():
    return {"name": "t", "storeys": [{"id": "F1", "name": "T1", "elevation_mm": 0, "height_mm": 3000}, {"id": "F2", "name": "T2", "elevation_mm": 3000, "height_mm": 3000}],
            "walls": [{"id": "WF", "storey_id": "F1", "start_mm": [0, 0], "end_mm": [10000, 0], "thickness_mm": 200, "height_mm": 3000, "is_exterior": True},
                      {"id": "WR", "storey_id": "F1", "start_mm": [0, 8000], "end_mm": [10000, 8000], "thickness_mm": 200, "height_mm": 3000, "is_exterior": True}],
            "openings": [{"id": "D1", "storey_id": "F1", "host_wall_id": "WF", "kind": "door", "sku": "D", "offset_mm": 1000, "width_mm": 1000, "height_mm": 2100}],
            "spaces": [{"id": "A", "storey_id": "F1", "name": "A", "kind": "living", "rect_mm": [0, 0, 4000, 4000]},
                       {"id": "B", "storey_id": "F2", "name": "B", "kind": "bedroom", "rect_mm": [0, 0, 4000, 4000]}],
            "stairs": [{"id": "ST", "storey_id": "F1", "rect_mm": [6000, 6000, 2000, 2000], "num_risers": 20, "total_rise_mm": 3000}], "slabs": [], "palette": {}, "grids": {}}


class T(unittest.TestCase):
    def test_distance_is_euclid_to_nearest_exit(self):
        sc = G.egress_scene(_spec(), "F1", None)
        a = [r for r in sc["rows"] if r["space"] == "A"][0]
        self.assertEqual(a["to"], "cửa ra D1")                       # door centre (1500,0), room centre (2000,2000)
        self.assertAlmostEqual(a["straight_m"], round(((500 ** 2 + 2000 ** 2) ** 0.5) / 1000, 1), 1)
        self.assertIsNone(a["over_limit"])                           # no limit entered -> no verdict

    def test_upper_storey_uses_stair(self):
        sc = G.egress_scene(_spec(), "F2", None)
        self.assertEqual(sc["rows"][0]["to"], "thang ST")

    def test_limit_gives_verdict_and_missing_limit_gives_none(self):
        sc = G.egress_scene(_spec(), "F1", 3.0)
        self.assertTrue([r for r in sc["rows"] if r["space"] == "A"][0]["over_limit"] is False)
        sc = G.egress_scene(_spec(), "F2", 5.0)
        self.assertTrue(sc["rows"][0]["over_limit"])

    def test_shipped_data_has_no_invented_limit(self):
        self.assertIsNone(G._limit_m(_spec()))

    def test_report(self):
        with tempfile.TemporaryDirectory() as d:
            r = G.generate_egress_sheet(_spec(), d)
            self.assertEqual(r["report"]["conclusion"], "chua_ket_luan")
            self.assertTrue(os.path.isfile(os.path.join(d, "egress_check.json")))


if __name__ == "__main__":
    unittest.main()
