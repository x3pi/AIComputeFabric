#!/usr/bin/env python3
"""Tests for Standard Materials & Standard Parts Library (storage, evaluation, web auto-save, API, UI, CAD integration)."""
import http.server
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from types import SimpleNamespace
from unittest import mock

from cadfabric import advisors, config, materials, materials_preview, web
from cadfabric.mech import engine as mech_engine, englib, exporters


class MaterialsLibraryUnitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="cf-mat-")
        self.addCleanup(self.tmp.cleanup)
        self.dd = os.path.join(self.tmp.name, "data")
        self.proj = os.path.join(self.tmp.name, "proj")
        os.makedirs(self.dd, exist_ok=True)
        os.makedirs(self.proj, exist_ok=True)

    def test_builtin_catalog_integrity(self):
        items = materials.list_items(self.dd, self.proj)
        self.assertGreaterEqual(len(items), 69)
        mats = [x for x in items if x["kind"] == "material"]
        parts = [x for x in items if x["kind"] == "standard_part"]
        self.assertGreaterEqual(len(mats), 24)
        self.assertGreaterEqual(len(parts), 45)
        for m in mats:
            self.assertIsNotNone(m.get("density_g_cm3"), m["id"])
            self.assertEqual(m.get("origin"), "builtin")
            self.assertEqual(m.get("status"), "verified")
        # Built-in steel, bolt, motion & electrical components accessible by slug
        for req_id in ("s355j2", "iso-4762-shcs", "hiwin-mgn12-rail", "nema17-stepper", "iso-15552-pneumatic-cyl", "din-rail-35mm"):
            self.assertIsNotNone(materials.get_item(self.dd, self.proj, req_id), req_id)

    def test_preview_svg_renders_valid_xml_for_all_builtin_and_escaped_items(self):
        for it in materials.BUILTIN_ITEMS:
            svg = materials_preview.render_preview_svg(it)
            self.assertIn("<svg", svg)
            root = ET.fromstring(svg)
            self.assertTrue(root.tag.endswith("svg"), it["id"])
        # Edge case with XML metacharacters & invalid color
        edge = {
            "id": "custom-edge",
            "kind": "standard_part",
            "name": 'Cảm biến <NPN> & "24V" \'M12\'',
            "standard": "IEC <60947> & Co",
            "category": "Điện, Cảm biến & Bo mạch",
            "sizes": ['Ø12×52', '<test>'],
            "color_hex": "not-a-color",
        }
        svg_edge = materials_preview.render_preview_svg(edge)
        root_edge = ET.fromstring(svg_edge)
        self.assertTrue(root_edge.tag.endswith("svg"))

    def test_crud_scopes_and_persistence(self):
        custom = {
            "id": "custom-bronze-c932",
            "kind": "material",
            "name": "Đồng hợp kim C93200 SAE 660",
            "grade": "C93200",
            "equivalents": ["SAE 660", "CuSn7Zn4Pb7"],
            "standard": "ASTM B505",
            "density_g_cm3": 8.85,
            "E_GPa": 100.0,
            "yield_MPa": 140.0,
            "uts_MPa": 240.0,
        }
        saved = materials.upsert_item(self.dd, self.proj, custom, scope="global")
        self.assertEqual(saved["scope"], "global")
        self.assertEqual(saved["origin"], "user")

        # Project override shadows global cleanly
        proj_override = dict(custom, yield_MPa=165.0)
        saved_p = materials.upsert_item(self.dd, self.proj, proj_override, scope="project")
        self.assertEqual(saved_p["scope"], "project")
        got = materials.get_item(self.dd, self.proj, "custom-bronze-c932")
        self.assertEqual(got["yield_MPa"], 165.0)

        # Draft -> verified status update + usage counter increment
        materials.set_status(self.dd, self.proj, "custom-bronze-c932", "draft")
        self.assertEqual(materials.get_item(self.dd, self.proj, "custom-bronze-c932")["status"], "draft")
        materials.set_status(self.dd, self.proj, "custom-bronze-c932", "verified")
        self.assertEqual(materials.get_item(self.dd, self.proj, "custom-bronze-c932")["status"], "verified")
        materials.mark_used(self.dd, self.proj, ["custom-bronze-c932"])
        self.assertGreaterEqual(materials.get_item(self.dd, self.proj, "custom-bronze-c932")["uses"], 1)

        # Built-in cannot be deleted; custom items can be deleted
        self.assertFalse(materials.delete_item(self.dd, self.proj, "s355j2"))
        self.assertTrue(materials.delete_item(self.dd, self.proj, "custom-bronze-c932"))
        self.assertIsNone(materials.get_item(self.dd, self.proj, "custom-bronze-c932"))

    def test_vietnamese_search_and_at_mat_tag(self):
        hits = materials.search_local(self.dd, self.proj, "Thiết kế khung thép hộp kết hợp inox 304 và nhôm 6061")
        ids = {x["id"] for x in hits}
        self.assertIn("en-10219-shs", ids)
        self.assertIn("sus304", ids)
        self.assertIn("al6061-t6", ids)

        comp_hits = materials.search_local(
            self.dd, self.proj,
            "Trục X dùng ray trượt, động cơ bước, xi-lanh khí nén, cảm biến tiệm cận và ốc cấy nhiệt",
            limit=12,
        )
        comp_ids = {x["id"] for x in comp_hits}
        self.assertTrue({"hiwin-mgn12-rail", "hiwin-hgr20-rail"} & comp_ids, comp_ids)
        self.assertTrue({"nema17-stepper", "nema23-stepper"} & comp_ids, comp_ids)
        self.assertTrue({"iso-15552-pneumatic-cyl", "sda-compact-cyl"} & comp_ids, comp_ids)
        self.assertIn("inductive-sensor-m12", comp_ids)
        self.assertIn("brass-heat-set-insert", comp_ids)

        pinned = materials.search_local(self.dd, self.proj, "Vẽ bản đế dùng @mat:hilti-has-u-m16 và @part:hiwin-mgn12-rail")
        pinned_ids = {x["id"] for x in pinned}
        self.assertIn("hilti-has-u-m16", pinned_ids)
        self.assertIn("hiwin-mgn12-rail", pinned_ids)

    def test_detect_missing_and_web_lookup_autosave(self):
        items = materials.list_items(self.dd, self.proj)
        missing = materials.detect_missing_terms("Thiết kế mặt bích Inconel 718 ghép bu-lông DIN 912 M12", items)
        self.assertTrue(any("inconel" in m.lower() for m in missing), missing)
        self.assertFalse(any("din 912" in m.lower() for m in missing), missing)

        calls = []

        def fake_search(queries, max_results=4, timeout=8):
            calls.append(queries)
            return [{
                "title": "Inconel 718 (UNS N07718) Datasheet - MatWeb",
                "url": "https://example.test/inconel-718",
                "snippet": "Inconel 718 AMS 5662 density 8.19 g/cm3, yield strength 1035 MPa, tensile strength 1240 MPa, modulus 200 GPa.",
            }]

        ev1 = materials.evaluate_for_request(
            self.dd, self.proj,
            "Thiết kế đĩa tua-bin bằng Inconel 718 và vòng bi SKF 6204",
            allow_web=True, scope="global", search_fn=fake_search,
        )
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(ev1["auto_saved"]), 1)
        saved = ev1["auto_saved"][0]
        self.assertEqual(saved["origin"], "web_auto")
        self.assertEqual(saved["status"], "verified")
        self.assertAlmostEqual(saved["density_g_cm3"], 8.19, places=2)
        self.assertAlmostEqual(saved["yield_MPa"], 1035.0, places=1)
        self.assertAlmostEqual(saved["uts_MPa"], 1240.0, places=1)
        self.assertAlmostEqual(saved["E_GPa"], 200.0, places=1)
        self.assertIn("STANDARD MATERIALS & STANDARD PARTS LIBRARY", ev1["prompt_block"])
        self.assertIn(saved["id"], ev1["prompt_block"])

        # Subsequent evaluation must hit local persisted library without repeating web lookup
        ev2 = materials.evaluate_for_request(
            self.dd, self.proj,
            "Chỉnh sửa bề dày đĩa Inconel 718",
            allow_web=True, scope="global", search_fn=fake_search,
        )
        self.assertEqual(len(calls), 1)
        self.assertEqual(ev2["auto_saved"], [])
        self.assertTrue(any(x["id"] == saved["id"] for x in ev2["matched"]))


class MaterialsIntegrationAndApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="cf-mat-int-")
        self.addCleanup(self.tmp.cleanup)
        self.dd = os.path.join(self.tmp.name, "data")
        self.proj = os.path.join(self.tmp.name, "proj")
        os.makedirs(self.dd, exist_ok=True)
        os.makedirs(self.proj, exist_ok=True)

    def test_config_defaults_preserve_domain_neutrality(self):
        self.assertTrue(config.DEFAULTS["mech_auto_library"])
        self.assertTrue(config.DEFAULTS["mech_library_web"])
        self.assertFalse(config.DEFAULTS["mech_auto_eng"])
        self.assertFalse(config.DEFAULTS["mech_web_search"])
        pub = web.public_settings(config.DEFAULTS)
        self.assertTrue(pub["mech_auto_library"])
        self.assertTrue(pub["mech_library_web"])

    def test_exporters_and_englib_material_lookup(self):
        # Built-in fallback from englib.get_material
        steel = englib.get_material("s355j2")
        self.assertIsNotNone(steel)
        self.assertEqual(steel["yield_MPa"], 355.0)

        # Sandbox materials_db.json override inside cwd
        old_cwd = os.getcwd()
        os.chdir(self.proj)
        try:
            with open("materials_db.json", "w", encoding="utf-8") as f:
                json.dump([{"id": "ti-6al-4v-custom", "name": "Titanium Grade 5", "density_g_cm3": 4.43, "yield_MPa": 880.0}], f)
            got = englib.get_material("Titanium Grade 5")
            self.assertIsNotNone(got)
            self.assertEqual(got["density_g_cm3"], 4.43)
        finally:
            os.chdir(old_cwd)

        # exporters.infer_material picks up density map
        name, rho = exporters.infer_material("khung_s355")
        self.assertAlmostEqual(rho, 7.85, places=2)
        name_ti, rho_ti = exporters.infer_material("bracket_ti-6al-4v")
        self.assertIn("4.43", f"{rho_ti:.2f}")
        self.assertTrue(name_ti)

    def test_engine_resolve_materials_emits_event(self):
        events = []
        p = mech_engine.Project(
            self.proj,
            worker=lambda s, u: "{}",
            strong=lambda s, u, **kw: "{}",
            box=lambda tag: None,
            on_event=lambda k, **kw: events.append((k, kw)),
            auto_library=True,
            library_web=False,
            data_dir=self.dd,
        )
        blk = p._resolve_materials("Thiết kế dầm hộp thép S355 với bu-lông ISO 4762 M12")
        self.assertIn("s355j2", blk)
        mat_evs = [kw for k, kw in events if k == "materials_used"]
        self.assertEqual(len(mat_evs), 1)
        self.assertTrue(any(x["id"] == "s355j2" for x in mat_evs[0]["matched"]))
        # Cached on instance; second call does not emit again
        p._resolve_materials("Thiết kế dầm hộp thép S355")
        self.assertEqual(len([k for k, _ in events if k == "materials_used"]), 1)

    def test_http_materials_api_and_ui_presence(self):
        hosts = set()
        token = "mat-test-token"
        sess = SimpleNamespace(
            cfg={"workspace": self.proj, "mech_auto_library": True, "mech_library_web": True},
            local=True,
            picker=False,
            reflecting=False,
            drops={},
            sync_skills=lambda **kw: {},
            state=lambda since=0: {},
            recent=lambda: [],
        )
        handler_cls = web.make_handler(sess, token, hosts, self.dd)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
        port = srv.server_port
        hosts.add(f"127.0.0.1:{port}")
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        self.addCleanup(srv.shutdown)
        self.addCleanup(srv.server_close)

        def req(method, path, body=None):
            url = f"http://127.0.0.1:{port}{path}" + ("&" if "?" in path else "?") + f"t={token}"
            data = json.dumps(body).encode() if body is not None else None
            r = urllib.request.Request(url, data=data, method=method)
            r.add_header("X-Requested-With", "cadfabric")
            r.add_header("Cookie", f"{web.cookie_name(port)}={token}")
            if data is not None:
                r.add_header("Content-Type", "application/json")
            with urllib.request.urlopen(r, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode())

        # GET list, categories & filter
        code, d = req("GET", "/api/materials")
        self.assertEqual(code, 200)
        self.assertGreaterEqual(d["counts"]["total"], 69)
        self.assertGreaterEqual(d["counts"]["standard_part"], 45)
        self.assertIn("Vòng bi & Dẫn hướng", d.get("categories") or [])

        cat_q = urllib.parse.quote("Động cơ & Truyền động")
        code, d_cat = req("GET", f"/api/materials?kind=standard_part&category={cat_q}")
        self.assertEqual(code, 200)
        self.assertTrue(any(x["id"] == "nema17-stepper" for x in d_cat["items"]))
        self.assertTrue(all(x["category"] == "Động cơ & Truyền động" for x in d_cat["items"]))

        code, d_q = req("GET", "/api/materials?kind=standard_part&q=Hilti")
        self.assertEqual(code, 200)
        self.assertEqual(len(d_q["items"]), 1)
        self.assertEqual(d_q["items"][0]["id"], "hilti-has-u-m16")

        # GET /api/materials/preview.svg (200 & 404)
        svg_url = f"http://127.0.0.1:{port}/api/materials/preview.svg?id=nema17-stepper&t={token}"
        with urllib.request.urlopen(svg_url, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("image/svg+xml", resp.headers.get("Content-Type", ""))
            svg_body = resp.read().decode("utf-8")
            self.assertIn("<svg", svg_body)
            ET.fromstring(svg_body)

        bad_svg_url = f"http://127.0.0.1:{port}/api/materials/preview.svg?id=does-not-exist-xyz&t={token}"
        with self.assertRaises(urllib.error.HTTPError) as ctx_404:
            urllib.request.urlopen(bad_svg_url, timeout=5)
        self.assertEqual(ctx_404.exception.code, 404)
        ctx_404.exception.close()

        # POST add with valid image_data & invalid image_data sanitization
        valid_img = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
        code, d_img_ok = req("POST", "/api/materials", {
            "op": "add",
            "scope": "global",
            "item": {"name": "Custom Bearing Pic", "kind": "standard_part", "image_data": valid_img},
        })
        self.assertEqual(code, 200)
        self.assertEqual(d_img_ok["item"]["image_data"], valid_img)

        code, d_img_bad = req("POST", "/api/materials", {
            "op": "add",
            "scope": "global",
            "item": {"name": "Bad Scheme Part", "kind": "standard_part", "image_data": "javascript:alert(1)"},
        })
        self.assertEqual(code, 200)
        self.assertEqual(d_img_bad["item"]["image_data"], "")
        req("POST", "/api/materials", {"op": "delete", "id": d_img_ok["item"]["id"]})
        req("POST", "/api/materials", {"op": "delete", "id": d_img_bad["item"]["id"]})

        # POST add -> edit -> scope -> status -> delete
        code, d_add = req("POST", "/api/materials", {
            "op": "add",
            "scope": "global",
            "item": {"name": "Thép SCM440", "grade": "SCM440", "kind": "material", "density_g_cm3": 7.85, "yield_MPa": 835},
        })
        self.assertEqual(code, 200)
        item_id = d_add["item"]["id"]

        code, d_st = req("POST", "/api/materials", {"op": "status", "id": item_id, "status": "draft"})
        self.assertEqual(code, 200)
        self.assertEqual(d_st["item"]["status"], "draft")
        code, d_st2 = req("POST", "/api/materials", {"op": "status", "id": item_id, "status": "verified"})
        self.assertEqual(code, 200)
        self.assertEqual(d_st2["item"]["status"], "verified")

        code, d_sc = req("POST", "/api/materials", {"op": "scope", "id": item_id, "scope": "project"})
        self.assertEqual(code, 200)
        self.assertEqual(d_sc["item"]["scope"], "project")

        # POST web_search with monkeypatched public_web_search
        fake_hits = [{
            "title": "POM Acetal Copolymer Datasheet",
            "url": "https://example.test/pom",
            "snippet": "Delrin POM density 1.41 g/cm3, tensile strength 65 MPa, modulus 2.8 GPa.",
        }]
        with mock.patch.object(advisors, "public_web_search", return_value=fake_hits):
            code, d_web = req("POST", "/api/materials", {"op": "web_search", "query": "Acetal Copolymer POM-C", "kind": "material"})
        self.assertEqual(code, 200)
        self.assertTrue(d_web["ok"])
        self.assertEqual(d_web["item"]["origin"], "web_auto")
        self.assertAlmostEqual(d_web["item"]["density_g_cm3"], 1.41, places=2)

        # Evaluate request over HTTP
        code, d_ev = req("POST", "/api/materials", {"op": "evaluate", "text": "Bánh răng nhựa POM và trục thép SCM440", "allow_web": False})
        self.assertEqual(code, 200)
        self.assertTrue(any(x["id"] == item_id for x in d_ev["matched"]))

        # Delete custom items
        code, d_del = req("POST", "/api/materials", {"op": "delete", "id": item_id})
        self.assertEqual(code, 200)
        self.assertTrue(d_del["ok"])

        # UI sanity check in web_page.html
        with open(web.PAGE, encoding="utf-8") as f:
            html = f.read()
        for token_ui in (
            'id="tabmaterials"', 'id="pane_materials"', 'id="matwebdlg"',
            'id="matdlg"', 'id="matview"', 'id="s_mautolib"', 'id="s_mlibweb"',
            'id="matcat"', 'id="mv_img"', 'id="mv_cadlib"', 'id="m_ptype"',
            'id="m_imgfile"', '/api/materials/preview.svg',
            'ev.kind==="materials_used"', 'loadMaterials', 'insertMatTag',
        ):
            self.assertIn(token_ui, html, token_ui)


if __name__ == "__main__":
    unittest.main()
