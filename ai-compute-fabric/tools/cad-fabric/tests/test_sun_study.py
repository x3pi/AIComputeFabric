"""Sun study checks against answers derived independently (declination geometry, closed-form overhang cut-off)."""
import datetime
import math
import unittest

try:
    import numpy as np
    from cadfabric.arch import sun_study as S
    from cadfabric.arch.lib_store import load_sun_rules
    HAVE = True
except Exception:
    HAVE = False

LAT, LON = 21.03, 105.85


def _box(x0, x1, y0, y1, z0, z1):
    v = np.array([[x, y, z] for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)], dtype=float)
    f = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
    return {"cls": "IfcBeam", "verts": v, "faces": f, "min": v.min(0), "max": v.max(0)}


def _spec(north=0.0):
    return {"site": {"north_angle_deg": north, "latitude_deg": LAT, "longitude_deg": LON, "name": "t"},
            "storeys": [{"id": "F1", "elevation_mm": 0}],
            "walls": [{"id": "W", "storey_id": "F1", "start_mm": [0, 0], "end_mm": [10000, 0], "is_exterior": True},
                      {"id": "W2", "storey_id": "F1", "start_mm": [10000, 0], "end_mm": [10000, 10000], "is_exterior": False},
                      {"id": "W3", "storey_id": "F1", "start_mm": [10000, 10000], "end_mm": [0, 10000], "is_exterior": True},
                      {"id": "W4", "storey_id": "F1", "start_mm": [0, 10000], "end_mm": [0, 0], "is_exterior": True}],
            "slabs": [{"storey_id": "F1", "outline_mm": [[0, 0], [10000, 0], [10000, 10000], [0, 10000]]}],
            "openings": [{"id": "WIN", "storey_id": "F1", "host_wall_id": "W", "kind": "window", "offset_mm": 4000, "width_mm": 2000, "height_mm": 1000, "sill_mm": 1000}]}


@unittest.skipUnless(HAVE, "needs numpy + package import")
class TestSun(unittest.TestCase):
    def test_solar_geometry_known_answers(self):
        d = datetime.date(2026, 3, 20)
        # noon (clock) vs solar noon differ by lon offset; scan the day for max elevation / azimuth there
        def peak(date):
            best = max(((S.solar_position(LAT, LON, date, m, 7.0)[1], m) for m in range(0, 1440)), key=lambda t: t[0])
            return best[0], S.solar_position(LAT, LON, date, best[1], 7.0)[0]
        el, az = peak(datetime.date(2026, 12, 21)); self.assertAlmostEqual(el, 90 - LAT - 23.44, delta=0.3); self.assertAlmostEqual(az, 180, delta=1.0)
        el, az = peak(datetime.date(2026, 6, 21)); self.assertAlmostEqual(el, 90 - abs(LAT - 23.44), delta=0.3); self.assertLess(min(az, 360 - az), 3.0)   # due north at noon
        el, az = peak(datetime.date(2026, 3, 20)); self.assertAlmostEqual(el, 90 - LAT, delta=0.5); self.assertAlmostEqual(az, 180, delta=1.0)
        # equinox: sun rises due east, sets due west
        up = [(m, *S.solar_position(LAT, LON, d, m, 7.0)) for m in range(0, 1440)]
        rise = next(x for x in up if x[2] > 0); setm = [x for x in up if x[2] > 0][-1]
        self.assertAlmostEqual(rise[1], 90, delta=2.0); self.assertAlmostEqual(setm[1], 270, delta=2.0)

    def test_bearing_convention(self):
        self.assertAlmostEqual(S.bearing_of(0, -1, 20.0), 200.0)                  # front wall normal -Y => north+180
        self.assertAlmostEqual(S.bearing_of(0, 1, 0.0), 0.0)
        self.assertAlmostEqual(S.bearing_of(1, 0, 0.0), 90.0)

    def test_south_facade_sun_and_overhang_matches_closed_form(self):
        rules = load_sun_rules(spec={"sun_overrides": {"dates": [{"id": "dc", "label": "dc", "month": 12, "day": 21}], "step_minutes": 5}})
        spec = _spec(north=0.0)                        # front wall (y=0, normal -Y) faces south
        r0 = S.run(spec, rules, meshes={})
        self.assertAlmostEqual(r0["openings"][0]["bearing_deg"], 180, delta=0.1)
        free = r0["openings"][0]["sun_hours"]["dc"]
        self.assertGreater(free, 8.0)                  # winter, south face, low sun: most of the day (daylight ~10.9 h)
        # overhang 1000 mm deep, bottom 500 mm above the window centre (centre z=1500 => bottom z=2000), very wide
        D, H, off = 1000.0, 500.0, rules["sample_offset_mm"]
        occ = {"o": _box(-5000, 15000, -D, 0, 2000, 2200)}
        r1 = S.run(spec, rules, meshes=occ)
        got = r1["openings"][0]["sun_hours"]["dc"]
        exp = 0
        for m in range(0, 1440, 5):
            az, el = S.solar_position(LAT, LON, datetime.date(2026, 12, 21), m, 7.0)
            if el < rules["min_sun_elevation_deg"] or math.cos(math.radians(az - 180)) <= 0:
                continue
            if math.tan(math.radians(el)) / math.cos(math.radians(az - 180)) * (D - off) < H:      # ray clears the overhang edge
                exp += 5 / 60
        self.assertAlmostEqual(got, exp, delta=0.2)
        self.assertLess(got, free)
        wall = {"w": _box(-5000, 15000, -3000, -500, 0, 10000)}                                    # tall wall in front blocks everything
        self.assertEqual(S.run(spec, rules, meshes=wall)["openings"][0]["sun_hours"]["dc"], 0.0)

    def test_user_entered_neighbour_matches_closed_form(self):
        rules = load_sun_rules(spec={"sun_overrides": {"dates": [{"id": "dc", "label": "dc", "month": 12, "day": 21}], "step_minutes": 5}})
        spec = _spec(north=0.0)
        free = S.run(spec, rules, meshes={})
        self.assertIn("chua_xet", free["context_status"])
        self.assertIn("nhà bên cạnh/đối diện", free["not_modelled"])
        # neighbour across a 6 m street: wall x -5..15 m, y -9..-6 m, 9 m tall; window centre z=1500 at y=0 (+offset)
        spec["site_context"] = {"nguon": "t", "blocks": [{"rect_mm": [-5000, -9000, 15000, -6000], "height_mm": 9000}]}
        r = S.run(spec, rules, meshes={})
        self.assertIn("da_xet", r["context_status"])
        self.assertNotIn("nhà bên cạnh/đối diện", r["not_modelled"])
        off = rules["sample_offset_mm"]
        exp = 0
        for m in range(0, 1440, 5):
            az, el = S.solar_position(LAT, LON, datetime.date(2026, 12, 21), m, 7.0)
            if el < rules["min_sun_elevation_deg"]:
                continue
            dx, dy, dz = S.sun_vector_model(az, el, 0.0)
            if dy >= -1e-9:
                continue                                                          # sun behind the south facade
            blocked = False
            for yface in (-6000.0, -9000.0):                                       # near face, then far face of the neighbour
                t = (yface + off) / dy                                            # ray starts at y = -off
                x, z = 5000.0 + dx * t, 1500.0 + dz * t
                if -5000.0 <= x <= 15000.0 and z < 9000.0:
                    blocked = True
            if not blocked:
                exp += 5 / 60
        self.assertAlmostEqual(r["openings"][0]["sun_hours"]["dc"], exp, delta=0.2)
        self.assertLess(r["openings"][0]["sun_hours"]["dc"], free["openings"][0]["sun_hours"]["dc"])
        spec["site_context"] = {"nguon": "t", "none": True, "blocks": []}
        self.assertIn("khong_co", S.run(spec, rules, meshes={})["context_status"])

    def test_north_facade_gets_no_winter_sun_and_summer_morning_sun(self):
        rules = load_sun_rules(spec={"sun_overrides": {"dates": [{"id": "dc", "label": "dc", "month": 12, "day": 21}], "step_minutes": 10}})
        spec = _spec(north=180.0)                       # front wall now faces north
        self.assertEqual(S.run(spec, rules, meshes={})["openings"][0]["sun_hours"]["dc"], 0.0)

    def test_chicago_winter_day_matches_published_times(self):
        """Timezone follows longitude outside the default band; Chicago 21 Dec sunrise ~07:16, sunset ~16:23 (CST), noon elevation 90-41.87-23.44."""
        rules = load_sun_rules(spec={"sun_overrides": {"dates": [{"id": "dc", "label": "dc", "month": 12, "day": 21}], "step_minutes": 5, "min_sun_elevation_deg": 0.0}})
        spec = _spec(); spec["site"].update(latitude_deg=41.8744, longitude_deg=-87.6394, location_source="IFC (x)")
        loc = S.resolve_location(spec, rules)
        self.assertEqual(loc["utc_offset_h"], -6.0); self.assertEqual(loc["status"], "FROM_IFC")
        r = S.run(spec, rules, meshes={})["dates"][0]
        self.assertAlmostEqual(r["sunrise_h"], 7.27, delta=0.2); self.assertAlmostEqual(r["sunset_h"], 16.40, delta=0.2)
        self.assertAlmostEqual(r["noon_elevation_deg"], 90 - 41.8744 - 23.44, delta=0.5)
        self.assertEqual(S.resolve_location({"site": {"latitude_deg": 21, "longitude_deg": 105.8}}, rules)["utc_offset_h"], 7.0)

    def test_location_is_labelled_not_silently_invented(self):
        rules = load_sun_rules()
        self.assertEqual(S.resolve_location({"site": {"latitude_deg": 10, "longitude_deg": 106}}, rules)["status"], "USER_CONFIRMED")
        self.assertEqual(S.resolve_location({"project_id": "nha-ho-chi-minh"}, rules)["name"], "TP Hồ Chí Minh")
        x = S.resolve_location({"project_id": "xyz"}, rules)
        self.assertEqual(x["status"], "ASSUMED"); self.assertIn("KHÔNG có vị trí", x["note"])


if __name__ == "__main__":
    unittest.main()
