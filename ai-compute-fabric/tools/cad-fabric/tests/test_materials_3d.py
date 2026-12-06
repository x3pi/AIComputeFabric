#!/usr/bin/env python3
"""3D view of standard parts: safe parsing of the cadlib helper text, real CadQuery build + mesh, HTTP route, UI hooks."""
import glob
import http.server
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from types import SimpleNamespace

from cadfabric import materials, materials_3d as m3, parts3d, web

PAGE = os.path.join(os.path.dirname(web.__file__), "web_page.html")


class ParseHelperTests(unittest.TestCase):
    def test_catalog_helpers_parse_except_base_operations(self):
        parts = [x for x in materials.BUILTIN_ITEMS if x.get("kind") == "standard_part"]
        bad = []
        for it in parts:
            try:
                m3.parse_helper(it["cadlib_helper"])
            except m3.HelperError:
                bad.append(it["id"])
        self.assertEqual(bad, ["iso-10642-csunk"])     # countersink_hole needs a base part: no shape of its own

    def test_every_builtin_part_has_a_detailed_model(self):
        ids = {x["id"] for x in materials.BUILTIN_ITEMS if x.get("kind") == "standard_part"}
        self.assertEqual(set(parts3d.PARTS), ids)
        for pid, (_fn, vs, default, note) in parts3d.PARTS.items():
            self.assertIn(default, vs, pid)
            self.assertTrue(note, pid)
            self.assertEqual(len(vs), len(set(vs)), pid)

    def test_detailed_spec_variants_and_fallback(self):
        it = materials.get_item(None, "", "nema17-stepper")
        self.assertEqual(m3.spec_for_item(it)["variant"], "L=40mm")
        self.assertEqual(m3.spec_for_item(it, "L=60mm")["variant"], "L=60mm")
        with self.assertRaises(m3.HelperError):
            m3.spec_for_item(it, "L=999mm")
        user = dict(it, origin="user")                       # a user's own copy: no detailed model, its helper text is used
        self.assertEqual(m3.spec_for_item(user)["fn"], "nema_motor")

    def test_at_placeholder_dropped_and_positional_mapped(self):
        s = m3.parse_helper("cadlib.nema_motor(17, body_len=40.0, shaft_len=24.0, at=..., axis='z')")
        self.assertEqual(s, {"fn": "nema_motor", "kwargs": {"frame": 17, "body_len": 40.0, "shaft_len": 24.0, "axis": "z"}})

    def test_rejects_code_and_unknown_calls(self):
        for txt in (
            "__import__('os').system('id')",
            "cadlib.box(1, 2, 3).__class__",
            "cadlib.box(__import__('os').getpid(), 2, 3)",
            "cadlib.box(1, 2, 3, **{'lx': 1})",
            "cadlib.box(*[1, 2, 3])",
            "os.box(1, 2, 3)",
            "cadlib.place(1)",
            "cadlib.box(1e9, 2, 3)",
            "cadlib.box(float('nan'), 2, 3)",
            "cadlib.box(1, 2, 3, evil=1)",
            "cadlib.cyl(d=..., length=3)",
            "cadlib.box([1]*10**8, 2, 3)",
            "",
            "cadlib.box(1, 2, 3); x",
        ):
            with self.assertRaises(m3.HelperError, msg=txt):
                m3.parse_helper(txt)

    def test_non_part_and_bad_color(self):
        with self.assertRaises(m3.HelperError):
            m3.spec_for_item({"kind": "material", "cadlib_helper": "cadlib.box(1,2,3)"})
        s = m3.spec_for_item({"kind": "standard_part", "id": "x/../y", "cadlib_helper": "cadlib.box(1,2,3)", "color_hex": "red;}"})
        self.assertEqual(s["color"], "#8a96a3")
        self.assertNotIn("/", s["name"])


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="cf-m3d-")
        self.addCleanup(self.tmp.cleanup)

    def test_real_build_mesh_and_cache(self):
        it = materials.get_item(self.tmp.name, "", "nema17-stepper")
        code, body = m3.mesh_for_item(self.tmp.name, it, variant="L=60mm")
        self.assertEqual(code, 200, body)
        j = json.loads(body)
        self.assertEqual(round(j["size"][2], 1), 86.4)        # 60 body + 2 pilot + 24 shaft + 0.4 screw heads
        self.assertEqual(round(j["size"][1], 1), 42.3)        # NEMA 17 frame
        self.assertTrue(j["detailed"])
        self.assertEqual(j["variant"], "L=60mm")
        self.assertIn("L=34mm", j["variants"])
        cols = {p["color"] for p in j["parts"]}
        self.assertIn("#262b31", cols)                         # catalog colour on the stator
        # every solid keeps its own colour: the two aluminium end caps are one part made of 2 solids, and a STEP node
        # holding several solids loses its colour (stepmesh then falls back to its palette)
        self.assertEqual(cols, {"#262b31", parts3d.ALU, parts3d.STAINLESS, parts3d.NYLON, parts3d.BLACK_OXIDE})
        cached = glob.glob(os.path.join(self.tmp.name, "exports", "matmesh-*.json"))
        self.assertEqual(len(cached), 1)
        self.assertEqual(glob.glob(os.path.join(self.tmp.name, "exports", "*.step")), [])
        with open(cached[0], "wb") as f:                      # second call is served from the cache
            f.write(b'{"cached": true}')
        self.assertEqual(m3.mesh_for_item(self.tmp.name, it, variant="L=60mm"), (200, b'{"cached": true}'))
        self.assertEqual(m3.mesh_for_item(self.tmp.name, it, variant="nope")[0], 422)

    def test_bad_dimensions_reported(self):
        code, body = m3.mesh_for_item(self.tmp.name, {"kind": "standard_part", "id": "t", "cadlib_helper": "cadlib.tube(5, 8, 10)"})
        self.assertEqual(code, 422)
        self.assertIn("đường kính trong", body["error"])

    def test_every_supported_function_builds(self):
        for txt, size in (
            ("cadlib.box(10, 20, 30)", [10, 20, 30]),
            ("cadlib.cyl(10, 30, axis='x')", [30, 10, 10]),
            ("cadlib.tube(10, 6, 30)", [10, 10, 30]),
            ("cadlib.cone(10, 4, 30)", [10, 10, 30]),
            ("cadlib.sphere(12)", [12, 12, 12]),
            ("cadlib.flange(60, 20, 8, 45, 4, 6)", [60, 60, 8]),
            ("cadlib.bearing(8, 22, 7)", [22, 22, 7]),
            ("cadlib.hex_nut('M6')", [11.2, 9.7, 5.1]),   # corners on X, as cadlib (checked against build123d)
            ("cadlib.iso_bolt('M6', 20)", [9.7, 11.2, 23.9]),
            ("cadlib.linear_rail_block('MGN12', rail_len=100)", [100, 27, 12]),   # block 27 wide (Y); rail z -4..4, block z -2..8
            ("cadlib.rhs_beam(60, 40, 3, 200)", [40, 60, 200]),        # cadlib.plane_at puts local x on -Y for axis z
            ("cadlib.shs_beam(40, 3, 200)", [40, 40, 200]),
            ("cadlib.h_beam(100, 100, 6, 8, 300)", [100, 100, 300]),
            ("cadlib.extrusion_profile(20, 100)", [20, 20, 100]),
        ):
            code, body = m3.mesh_for_item(self.tmp.name, {"kind": "standard_part", "id": "t", "cadlib_helper": txt})
            self.assertEqual(code, 200, (txt, body))
            self.assertEqual([round(v, 1) for v in json.loads(body)["size"]], size, txt)


class StandardDimensionTests(unittest.TestCase):
    """Built geometry against published numbers (section areas from EN tables, bounding sizes from ISO tables)."""

    def area(self, fn, v):
        s = getattr(parts3d, fn)(v, "#cccccc")[0][1].val()
        return s.Volume() / s.BoundingBox().zlen

    def test_section_areas_match_tables(self):
        for fn, v, a_ref, tol in (("b_ibeam", "HEA 200", 5383, 0.002), ("b_ibeam", "IPE 200", 2848, 0.002), ("b_ibeam", "HEB 200", 7808, 0.002),
                                  ("b_angle", "L50×50×5", 480, 0.003), ("b_shs", "250×250×8", 7634.2, 0.003), ("b_rhs", "160×80×6", 2670, 0.005),
                                  ("b_tslot", "4040", 1.92 / 0.0027, 0.03)):
            a = self.area(fn, v)
            self.assertLess(abs(a - a_ref) / a_ref, tol, (fn, v, a, a_ref))

    def test_fastener_and_bearing_sizes(self):
        def size(pid, v):
            shapes = [w.val() for _l, w, _c in parts3d.build(pid, v, "#cccccc")]
            import cadquery as cq
            bb = cq.Compound.makeCompound(shapes).BoundingBox()
            return [bb.xlen, bb.ylen, bb.zlen]

        def close(got, want):
            self.assertEqual(len(got), len(want))
            for g, w in zip(got, want):
                self.assertAlmostEqual(g, w, delta=0.06, msg=(got, want))
        close(size("iso-4762-shcs", "M8×25"), [13.0, 13.0, 33.0])        # dk 13, k 8 + L 25
        close(size("iso-4032-hex-nut", "M12"), [20.78, 18.0, 10.8])      # s 18, m 10.8
        close(size("iso-15-bearing-608", "6206"), [62.0, 62.0, 16.0])
        close(size("iso-spur-gear-m1-m2", "m2 Z20")[:1], [44.0])  # da = m (Z + 2)
        close(size("iso-3601-oring", "ID 30 × CS 3.55"), [37.1, 37.1, 3.55])
        close(size("hiwin-mgn12-rail", "MGN12H")[1:], [27.0, 13.0])     # block W 27, assembly H 13


class HttpAndUiTests(unittest.TestCase):
    def test_route_and_page_hooks(self):
        tmp = tempfile.TemporaryDirectory(prefix="cf-m3d-http-")
        self.addCleanup(tmp.cleanup)
        token, hosts = "m3d-token", set()
        sess = SimpleNamespace(cfg={"workspace": ""}, local=True, picker=False, reflecting=False, drops={},
                               sync_skills=lambda **kw: {}, state=lambda since=0: {}, recent=lambda: [])
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), web.make_handler(sess, token, hosts, tmp.name))
        port = srv.server_port
        hosts.add("127.0.0.1:%d" % port)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)

        def get(item_id):
            r = urllib.request.Request("http://127.0.0.1:%d/api/materials/mesh?id=%s&t=%s" % (port, item_id, token))
            r.add_header("Cookie", "%s=%s" % (web.cookie_name(port), token))
            try:
                with urllib.request.urlopen(r, timeout=120) as resp:
                    return resp.status, json.loads(resp.read())
            except urllib.error.HTTPError as e:
                with e:
                    return e.code, json.loads(e.read())

        code, d = get("iso-15-bearing-608")
        self.assertEqual(code, 200, d)
        self.assertEqual([round(v, 1) for v in d["size"]], [47.0, 47.0, 14.0])     # default 6204
        code, d = get("iso-15-bearing-608&v=608")
        self.assertEqual([round(v, 1) for v in d["size"]], [22.0, 22.0, 7.0])
        self.assertEqual(get("iso-15-bearing-608&v=9999")[0], 422)
        code, d = get("iso-10642-csunk")                                         # was helper-only; now a detailed DIN 7991 screw
        self.assertEqual(code, 200, d)
        self.assertEqual([round(v, 1) for v in d["size"]], [12.0, 12.0, 20.0])
        self.assertEqual(get("no-such-part")[0], 404)
        sess.local = False
        self.assertEqual(get("iso-15-bearing-608")[0], 403)

        with open(PAGE, encoding="utf-8") as f:
            page = f.read()
        for hook in ('id="mv_modes"', 'id="mv_3d"', "/api/materials/mesh?id=", "function showMat3d", 'addEventListener("close",disposeMat3d)', ".mvpic img[hidden]{display:none}", 'id="mv_variant"', "&v="):
            self.assertIn(hook, page)


if __name__ == "__main__":
    unittest.main()
