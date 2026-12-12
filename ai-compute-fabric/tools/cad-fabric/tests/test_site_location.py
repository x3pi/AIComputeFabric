"""Site coordinates typed by the user: validation, need status, API, and the sun step really uses them (user input beats IFC/guess)."""
import json
import os
import tempfile
import types
import unittest

from cadfabric.arch import data_needs as DN
from cadfabric.arch import flow_pro as FP

SPEC = {"project_id": "nha-ha-noi", "name": "Nhà thử", "site": {"width_mm": 5000, "depth_mm": 10000, "north_angle_deg": 0.0},
        "storeys": [{"id": "F1", "elevation_mm": 0}],
        "walls": [{"id": "W", "storey_id": "F1", "start_mm": [0, 0], "end_mm": [5000, 0], "is_exterior": True, "thickness_mm": 200},
                  {"id": "W2", "storey_id": "F1", "start_mm": [5000, 0], "end_mm": [5000, 10000], "is_exterior": False, "thickness_mm": 200},
                  {"id": "W3", "storey_id": "F1", "start_mm": [5000, 10000], "end_mm": [0, 10000], "is_exterior": True, "thickness_mm": 200},
                  {"id": "W4", "storey_id": "F1", "start_mm": [0, 10000], "end_mm": [0, 0], "is_exterior": False, "thickness_mm": 200}],
        "slabs": [{"storey_id": "F1", "outline_mm": [[0, 0], [5000, 0], [5000, 10000], [0, 10000]]}],
        "openings": [{"id": "WIN", "storey_id": "F1", "host_wall_id": "W", "kind": "window", "offset_mm": 1000, "width_mm": 1500, "height_mm": 1200, "sill_mm": 900}]}


def _proj(td, spec=SPEC):
    pd = os.path.join(td, "p"); rd = os.path.join(pd, "revisions", "rev1")
    os.makedirs(os.path.join(rd, "build")); json.dump(spec, open(os.path.join(rd, "design_spec.json"), "w"))
    return pd, rd


class TestLocation(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory(); self.pd, self.rd = _proj(self.td.name)

    def tearDown(self):
        self.td.cleanup()

    def _need(self):
        return [n for n in DN.needs(self.pd, "rev1") if n["id"] == "site_location"][0]

    def test_validation(self):
        bad = [({"latitude_deg": 91, "longitude_deg": 10, "nguon": "x"}, "ngoài khoảng"), ({"latitude_deg": "abc"}, "phải là số"), ({"longitude_deg": 200}, "ngoài khoảng"),
               ({"nguon": " "}, "nguồn"), ({"utc_offset_h": 20}, "ngoài khoảng"), ({"foo": 1}, "khóa"), ({"latitude_deg": ""}, "không được để trống")]
        for v, msg in bad:
            with self.assertRaises(ValueError, msg=str(v)) as cm:
                DN.save_location(self.pd, v)
            self.assertIn(msg, str(cm.exception))
        self.assertEqual(DN.load_location(self.pd), {})                       # nothing was stored by the rejected calls

    def test_status_follows_the_data(self):
        self.assertEqual(self._need()["status"], "thieu")
        DN.save_location(self.pd, {"latitude_deg": "21,03", "longitude_deg": 105.85})              # decimal comma accepted; still no source -> not "du"
        self.assertEqual(self._need()["status"], "thieu"); self.assertEqual(DN.load_location(self.pd), {})
        DN.save_location(self.pd, {"nguon": "Google Maps"})
        n = self._need(); self.assertEqual(n["status"], "du"); self.assertFalse(n["blocking"])
        self.assertEqual({f["key"]: f["value"] for f in n["fields"]}["latitude_deg"], 21.03)
        DN.save_location(self.pd, {"utc_offset_h": 7}); self.assertEqual(DN.load_location(self.pd)["utc_offset_h"], 7.0)
        DN.save_location(self.pd, {"utc_offset_h": ""}); self.assertNotIn("utc_offset_h", DN.load_location(self.pd))      # cleared
        sp = dict(SPEC); sp["site"] = dict(SPEC["site"], latitude_deg=41.9, longitude_deg=-87.6)
        pd2, _ = _proj(self.td.name + "/x" if False else tempfile.mkdtemp(), sp)
        self.assertEqual([n for n in DN.needs(pd2, "rev1") if n["id"] == "site_location"][0]["status"], "gia_dinh")   # coordinates only from IFC/spec

    def test_corrupt_file_is_reported_and_backed_up(self):
        p = DN.location_path(self.pd); os.makedirs(os.path.dirname(p)); open(p, "w").write("{not json")
        self.assertEqual(self._need()["status"], "loi")
        DN.save_location(self.pd, {"latitude_deg": 10, "longitude_deg": 106, "nguon": "t"})
        self.assertTrue([f for f in os.listdir(os.path.dirname(p)) if ".corrupt-" in f])
        self.assertEqual(self._need()["status"], "du")

    def test_api(self):
        from cadfabric import web_arch
        sess = types.SimpleNamespace(local=True)
        orig = web_arch._arch_project; web_arch._arch_project = lambda _p: self.pd
        try:
            code, r = web_arch.data_needs_save(sess, "x", {"location": {"latitude_deg": 10.78, "longitude_deg": 106.7, "nguon": "bản đồ"}})
            self.assertEqual((code, r.get("ok")), (200, True))
            code, r = web_arch.data_needs_save(sess, "x", {"location": {"latitude_deg": 95, "longitude_deg": 1, "nguon": "x"}})
            self.assertEqual(code, 400)
            self.assertEqual(DN.load_location(self.pd)["latitude_deg"], 10.78)
        finally:
            web_arch._arch_project = orig

    def test_sun_step_uses_user_coordinates_over_spec_and_guess(self):
        sp = json.loads(json.dumps(SPEC)); sp["site"].update(latitude_deg=41.8744, longitude_deg=-87.6394, location_source="IFC (x)")
        pd, rd = _proj(tempfile.mkdtemp(), sp)
        FP.step_sun(pd, "rev1", {}, lambda *_: None)
        r0 = json.load(open(os.path.join(rd, "build", "sun_study.json")))["location"]
        self.assertEqual((r0["status"], r0["lat"]), ("FROM_IFC", 41.8744))
        DN.save_location(pd, {"latitude_deg": 10.78, "longitude_deg": 106.70, "nguon": "Google Maps"})
        FP.step_sun(pd, "rev1", {}, lambda *_: None)
        r1 = json.load(open(os.path.join(rd, "build", "sun_study.json")))
        self.assertEqual((r1["location"]["status"], r1["location"]["lat"], r1["location"]["utc_offset_h"]), ("USER_CONFIRMED", 10.78, 7.0))
        self.assertIn("Google Maps", r1["location"]["name"] + r1["location"]["note"] + json.dumps(r1["location"], ensure_ascii=False))
        # a different latitude really changes the result: HCMC winter-solstice noon sun is higher than Chicago's
        noon0 = [d for d in json.load(open(os.path.join(rd, "build", "sun_study.json")))["dates"] if d["id"] == "dong_chi"][0]["noon_elevation_deg"]
        self.assertAlmostEqual(noon0, 90 - 10.78 - 23.44, delta=1.5)


if __name__ == "__main__":
    unittest.main()
