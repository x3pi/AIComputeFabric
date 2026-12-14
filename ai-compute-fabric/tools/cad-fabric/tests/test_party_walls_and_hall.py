import copy, unittest
from cadfabric.arch import nl_planner as N
from cadfabric.arch.party_walls import drop_party_wall_openings
try:
    from cadfabric.arch import arch_checks as A
except ImportError:      # shapely missing
    A = None


def _spec():
    st = [{"id": "F1", "elevation_mm": 0, "height_mm": 3000}, {"id": "F2", "elevation_mm": 3000, "height_mm": 3000}]
    walls = [{"id": "W-E", "storey_id": "F1", "start_mm": [9900, 0], "end_mm": [9900, 20000], "thickness_mm": 200, "is_exterior": True},
             {"id": "W-E2", "storey_id": "F2", "start_mm": [9900, 0], "end_mm": [9900, 20000], "thickness_mm": 200, "is_exterior": True},
             {"id": "W-F", "storey_id": "F1", "start_mm": [0, 100], "end_mm": [10000, 100], "thickness_mm": 200, "is_exterior": True}]
    ops = [{"id": "A", "storey_id": "F1", "host_wall_id": "W-E", "kind": "window", "offset_mm": 1000, "width_mm": 900, "height_mm": 1200, "sill_height_mm": 900},
           {"id": "B", "storey_id": "F2", "host_wall_id": "W-E2", "kind": "window", "offset_mm": 1000, "width_mm": 900, "height_mm": 1200, "sill_height_mm": 900},
           {"id": "C", "storey_id": "F1", "host_wall_id": "W-F", "kind": "door", "offset_mm": 1000, "width_mm": 900, "height_mm": 2200, "sill_height_mm": 0}]
    return {"storeys": st, "walls": walls, "openings": ops}


class PartyWalls(unittest.TestCase):
    def test_removes_covered_windows_on_every_storey(self):
        s = _spec()
        rem = drop_party_wall_openings(s, [{"id": "N1", "rect_mm": [10000, 0, 18000, 20000], "height_mm": 4500}])
        self.assertEqual([r["id"] for r in rem], ["A", "B"])                                  # B sill 3.9 m is below the 4.5 m roof
        self.assertEqual([o["id"] for o in s["openings"]], ["C"])                              # the street-side door is untouched

    def test_window_above_neighbour_roof_stays(self):
        s = _spec()
        drop_party_wall_openings(s, [{"id": "N1", "rect_mm": [10000, 0, 18000, 20000], "height_mm": 3500}])
        self.assertEqual(sorted(o["id"] for o in s["openings"]), ["B", "C"])                 # B sill 3.9 m is above a 3.5 m roof
        self.assertEqual([r["id"] for r in s["party_wall_removed"]], ["A"])

    def test_gap_means_not_party(self):
        s = _spec()
        self.assertEqual(drop_party_wall_openings(s, [{"rect_mm": [12000, 0, 18000, 20000], "height_mm": 20000}]), [])
        self.assertEqual(len(s["openings"]), 3)

    def test_no_blocks_no_change(self):
        s = _spec()
        self.assertEqual(drop_party_wall_openings(s, []), [])

    def test_standard_build_pipeline_drops_party_wall_openings_from_site_context(self):
        import json, os, tempfile
        from cadfabric.arch import data_needs, engine
        with tempfile.TemporaryDirectory() as pd:
            r1 = os.path.join(pd, "revisions", "rev1")
            os.makedirs(r1, exist_ok=True)
            s = N.compile_building_program_to_spec({"building_type": "villa", "name": "v", "width_mm": 12000, "depth_mm": 20000, "floors": 3}, project_id="T")
            s.setdefault("source_id", "TEST")
            # Villa 12m has East & West side windows; put a 4.5m high neighbour flush against East boundary (x=12000)
            with open(os.path.join(r1, "spec.json"), "w", encoding="utf-8") as f:
                json.dump(s, f)
            cp = data_needs.context_path(pd)
            os.makedirs(os.path.dirname(cp), exist_ok=True)
            with open(cp, "w", encoding="utf-8") as f:
                json.dump({"nguon": "Khảo sát thực địa", "blocks": [{"id": "NH-E", "rect_mm": [12000, 0, 18000, 20000], "height_mm": 4500, "z0_mm": 0}]}, f)
            east_before = [o["id"] for o in s["openings"] if "EAST" in o.get("host_wall_id", "")]
            self.assertTrue(east_before)
            engine.build_full_bim_package(pd, rev="rev1", backend="local")
            saved = json.load(open(os.path.join(r1, "spec.json"), encoding="utf-8"))
            removed_ids = {r["id"] for r in (saved.get("party_wall_removed") or [])}
            self.assertTrue(removed_ids.intersection(east_before))
            remaining_east = [o for o in saved["openings"] if "EAST" in o.get("host_wall_id", "")]
            storey_elev = {st["id"]: st["elevation_mm"] for st in saved["storeys"]}
            for op in remaining_east:
                self.assertGreaterEqual(storey_elev[op["storey_id"]] + float(op.get("sill_height_mm") or 0), 4500)


@unittest.skipIf(A is None, 'needs shapely')
class HallPassage(unittest.TestCase):
    def test_hotel_widths_have_no_blocked_hall_doors(self):
        for w in (7000, 8000, 9000, 10000):
            s = N.compile_building_program_to_spec({"building_type": "mini_hotel", "name": "h", "width_mm": w, "depth_mm": 26000, "floors": 5}, project_id="T")
            self.assertEqual(A.stair_hall_passage_issues(s, {}), [], w)

    def test_nine_metres_records_the_atrium_decision(self):
        s = N.compile_building_program_to_spec({"building_type": "mini_hotel", "name": "h", "width_mm": 9000, "depth_mm": 26000, "floors": 5}, project_id="T")
        self.assertIn("atrium_dropped_for_hall_passage", s["vertical_circulation_summary"]["core_fit_decisions"])
        self.assertFalse([x for x in s["spaces"] if x["kind"] == "void"])


if __name__ == "__main__":
    unittest.main()
