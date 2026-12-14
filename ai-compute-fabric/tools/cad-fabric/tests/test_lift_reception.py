import unittest
from cadfabric.arch import nl_planner as N
from cadfabric.arch.lift_reception import _ov, _box, _clear_rect


def hotel(w, **kw):
    p = {"building_type": "mini_hotel", "name": "h", "width_mm": w, "depth_mm": 26000, "floors": 5}
    p.update(kw)
    return N.compile_building_program_to_spec(p, project_id="T")


class LiftReception(unittest.TestCase):
    def test_default_adds_nothing(self):
        s = hotel(9000)
        self.assertFalse([f for f in s["fixtures"] if "LIFT" in f["sku"] or "RECEPTION" in f["sku"]])
        self.assertNotIn("lift_provision", s)

    def test_lift_stacks_and_clears_stair(self):
        s = hotel(9000, has_lift=True)
        self.assertEqual(s["lift_provision"]["status"], "da_dat")
        lifts = [f for f in s["fixtures"] if f["sku"] == "LIFT-PASSENGER-1000KG"]
        self.assertEqual(len(lifts), 5)
        self.assertEqual(len({tuple(f["pos_mm"][:2]) for f in lifts}), 1)       # same plan position on every storey
        self.assertEqual([f["include_boq"] for f in lifts].count(True), 1)      # priced once
        r = s["lift_provision"]["shaft_rect_mm"]
        for st in s["stairs"]:
            self.assertFalse(_ov(r, st["rect_mm"]), st["id"])
        lf = lifts[0]
        w, d = (2200, 2300) if lf["rot_deg"] in (0, 180) else (2300, 2200)
        cl = _clear_rect(lf["pos_mm"][0], lf["pos_mm"][1], w, d, lf["rot_deg"], 1800)   # landing in front of the door must be free
        for st in s["stairs"]:
            self.assertFalse(_ov(cl, st["rect_mm"]), "landing blocked by " + st["id"])
        hall = [x for x in s["spaces"] if x["id"] == "SP-F2-HALL"][0]["rect_mm"]
        self.assertTrue(hall[0] <= cl[0] and hall[1] <= cl[1] and cl[0] + cl[2] <= hall[0] + hall[2] and cl[1] + cl[3] <= hall[1] + hall[3], "landing outside the hall")
        sl = [x for x in s["slabs"] if x["storey_id"] == "F3"][0]
        self.assertIn(r, sl["void_rects_mm"])                                   # slab opening punched under the shaft

    def test_too_narrow_says_so_and_adds_no_lift(self):
        s = hotel(8000, has_lift=True)
        self.assertEqual(s["lift_provision"]["status"], "khong_vua")
        self.assertIn("không có chỗ", s["lift_provision"]["why"])
        self.assertFalse([f for f in s["fixtures"] if "LIFT-PASSENGER" in f["sku"]])

    def test_reception_in_lobby_clear_of_fixtures_and_doors(self):
        s = hotel(9000, has_reception=True)
        rp = s["reception_provision"]
        self.assertEqual(rp["status"], "da_dat")
        fx = [f for f in s["fixtures"] if f["sku"] == "FURN-LOBBY-RECEPTION-3200"]
        self.assertEqual(len(fx), 1)
        sp = [x for x in s["spaces"] if x["id"] == rp["space_id"]][0]["rect_mm"]
        x, y = fx[0]["pos_mm"][:2]
        w, d = (3200, 900) if fx[0]["rot_deg"] in (0, 180) else (900, 3200)
        b = _box(x, y, w, d)
        self.assertTrue(sp[0] <= b[0] and sp[1] <= b[1] and b[0] + b[2] <= sp[0] + sp[2] and b[1] + b[3] <= sp[1] + sp[3])
        cl = _clear_rect(x, y, w, d, fx[0]["rot_deg"], 1200)
        for o in s["fixtures"]:
            if o is not fx[0] and o["storey_id"] == "F1" and not o["sku"].startswith("LIGHT"):
                self.assertFalse(_ov(cl, _box(o["pos_mm"][0], o["pos_mm"][1], 600, 600)), "service side blocked by " + o["id"])
        for o in s["fixtures"]:
            if o is fx[0] or o["storey_id"] != "F1" or o["sku"].startswith(("LIGHT", "FURN-LOBBY")):
                continue
            self.assertFalse(_ov(b, _box(o["pos_mm"][0], o["pos_mm"][1], 600, 600)), o["id"])


if __name__ == "__main__":
    unittest.main()


class Passage(unittest.TestCase):
    def test_lift_never_adds_a_walkability_failure(self):
        try:
            from cadfabric.arch.arch_checks import stair_hall_passage_issues
        except ImportError:
            self.skipTest('needs shapely')
        for w in (10000, 12000):
            a = len(stair_hall_passage_issues(hotel(w), {}))
            b = len(stair_hall_passage_issues(hotel(w, has_lift=True), {}))
            self.assertLessEqual(b, a, w)


class FromText(unittest.TestCase):
    def test_words(self):
        from cadfabric.arch.lift_reception import wants_from_text as w
        self.assertEqual(w("Khách sạn 5 tầng có thang máy và quầy lễ tân"), {"has_lift": True, "has_reception": True})
        self.assertEqual(w("nhà phố 4 tầng, không có thang máy"), {"has_lift": False, "has_reception": False})
        self.assertEqual(w("nhà phố 4 tầng"), {"has_lift": False, "has_reception": False})
        self.assertEqual(w("Hotel with elevator"), {"has_lift": True, "has_reception": False})

    def test_brief_drives_the_planner_but_params_win(self):
        p = {"building_type": "mini_hotel", "name": "h", "width_mm": 10000, "depth_mm": 26000, "floors": 5}
        s = N.compile_building_program_to_spec(dict(p), project_id="T", adaptive_brief={"has_lift": True})
        self.assertEqual(s["lift_provision"]["status"], "da_dat")
        s = N.compile_building_program_to_spec(dict(p, has_lift=False), project_id="T", adaptive_brief={"has_lift": True})
        self.assertNotIn("lift_provision", s)

    def test_bedroom_suite_places_bed_wardrobe_and_desk_without_clashes(self):
        from cadfabric.arch import arch_checks
        for w in (7000, 8000, 9000, 10000):
            s = hotel(w)
            chk = arch_checks.run_all_arch_checks(s)
            self.assertTrue(chk["all_ok"], w)
            f2_beds = [sp["id"] for sp in s["spaces"] if sp["storey_id"] == "F2" and sp["kind"] == "bedroom"]
            skus = {fx["sku"] for fx in s["fixtures"] if fx.get("space_id") in f2_beds}
            self.assertIn("FURN-BED-DOUBLE-1800", skus)
            self.assertTrue(any("WARDROBE" in k for k in skus), skus)
            self.assertIn("FURN-BEDROOM-DESK-1200", skus)

    def test_reception_counter_exports_multipart_glb(self):
        import os, tempfile, pygltflib
        from cadfabric.arch import cost_vn, ifc_builder, qto_engine, viewer_bridge
        s = N.compile_building_program_to_spec(
            {"building_type": "mini_hotel", "name": "h", "width_mm": 9000, "depth_mm": 20000, "floors": 2, "has_reception": True},
            project_id="T",
        )
        with tempfile.TemporaryDirectory() as td:
            ifc_p = os.path.join(td, "d.ifc")
            glb_p = os.path.join(td, "b.glb")
            map_p = os.path.join(td, "m.json")
            ifc_builder.compile_ifc4(s, ifc_p)
            qto = qto_engine.compute_project_qto(s)
            est = cost_vn.estimate_project_cost(s, qto)
            viewer_bridge.export_glb_and_element_map(ifc_p, s, est, glb_p, map_p)
            g = pygltflib.GLTF2().load_binary(glb_p)
        rec = [n for n in g.nodes if "RECEPTION" in (n.name or "")]
        self.assertTrue(rec)
        self.assertGreaterEqual(len(g.meshes[rec[0].mesh].primitives), 5)
