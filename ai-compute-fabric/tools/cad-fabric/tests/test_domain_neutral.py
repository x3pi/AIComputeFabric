"""Tests verifying CadFabric domain neutrality, optional structural-eurocode skill, and extensible MATES."""
import json
import os
import re
import tempfile
import unittest

from cadfabric import config, skills as skills_mod
from cadfabric.mech import assembly_audit, engine, englib, exporters, prompts

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src", "cadfabric")

try:
    import build123d as _bd  # noqa: F401
    from OCP.BRepTools import BRepTools
    from cadfabric.mech import cadlib
    HAS_BD = True
except ImportError:
    HAS_BD = False


def _dump_brep_dir(tmpdir, parts_dict, meta=None):
    for name, shp in parts_dict.items():
        BRepTools.Write_s(cadlib.clean_solid(shp).wrapped, os.path.join(tmpdir, f"{name}.brep"))
    if meta is not None:
        with open(os.path.join(tmpdir, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f)


class DomainNeutralityTests(unittest.TestCase):
    def test_no_product_or_eurocode_leaks_in_core(self):
        exp_src = open(os.path.join(SRC, "mech", "exporters.py"), encoding="utf-8").read()
        for bad in ('"AGV"', '"ROBOT"', '"PV_BANK"', '"WINCH"', '"HYD"'):
            self.assertNotIn(bad, exp_src)

        at_src = open(os.path.join(SRC, "mech", "agent_tools.py"), encoding="utf-8").read()
        self.assertNotIn("C08-02", at_src)

        audit_src = open(os.path.join(SRC, "mech", "assembly_audit.py"), encoding="utf-8").read()
        self.assertNotIn("GRIP_PAD_*", audit_src)

        html_src = open(os.path.join(SRC, "web_page.html"), encoding="utf-8").read()
        self.assertNotIn("nhện máy 8 chân", html_src)

        for neutral_text in (prompts.WEB_RESEARCH_SYSTEM, prompts.CALC_SYSTEM, englib.ENGLIB_DOC):
            self.assertNotIn("EN 1993-1-1", neutral_text)
            self.assertNotIn("EN 1992-4", neutral_text)
            self.assertNotIn("ec3_buckling", neutral_text)
            self.assertNotIn("concrete_cone_ec2", neutral_text)

    def test_builtin_structural_eurocode_skill_seeded_and_compat_preserved(self):
        expected_builtins = (
            "assembly-detail-standards",
            "bpy-bmesh-recipes",
            "build123d-assembly-mates",
            "design-review-package",
            "dfm-cnc-sheetmetal",
            "dfm-plastic-enclosure",
            "drawing-gdt-review",
            "electromechanical-packaging",
            "engineering-calc-report",
            "machine-element-sizing",
            "power-transmission-mechanisms",
            "printable-design-blender",
            "sealing-fluid-fittings",
            "structural-eurocode",
            "tolerance-stackup",
            "woodworking-joinery",
        )
        found_dirs = sorted(os.path.basename(d) for d in skills_mod.find_skills(skills_mod.BUILTIN_DIR))
        self.assertEqual(found_dirs, sorted(expected_builtins))
        for name in expected_builtins:
            sk_dir = os.path.join(SRC, "builtin_skills", name)
            notes = skills_mod.scan(sk_dir)
            self.assertEqual(notes, [], f"{name} has scan notes: {notes}")
            with open(os.path.join(sk_dir, "SKILL.md"), encoding="utf-8") as f:
                meta, body = skills_mod.parse_frontmatter(f.read())
            self.assertEqual(meta.get("name"), name)
            self.assertEqual(skills_mod.spec_notes(meta, sk_dir, body), [])
        with tempfile.TemporaryDirectory() as dd:
            added = skills_mod.ensure_builtin(dd)
            for name in expected_builtins:
                self.assertIn(name, added)
            listed = {m["name"]: m for m in skills_mod.list_for(dd, "")}
            for name in expected_builtins:
                self.assertEqual(listed[name]["status"], "approved")
            sk_path = os.path.join(dd, "skills", "structural-eurocode", "SKILL.md")
            with open(sk_path, encoding="utf-8") as f:
                body = f.read()
            self.assertIn("EN 1993-1-1", body)
            self.assertIn("ec3_buckling", body)

        sf = englib.safety_factor(150.0, 50.0)
        self.assertAlmostEqual(sf["sf"], 3.0)
        self.assertAlmostEqual(sf["utilization"], 1.0 / 3.0)
        self.assertEqual(englib.inspect_calc_script("import englib, englib_structural\ns=englib.CalcSuite()\ns.check('C1', True)\ns.emit()\n"), "")
        self.assertTrue(callable(englib.shs) and callable(englib.ec3_buckling))

    def test_auto_eng_and_web_search_default_off_everywhere(self):
        self.assertFalse(config.DEFAULTS["mech_auto_eng"])
        self.assertFalse(config.DEFAULTS["mech_web_search"])
        self.assertFalse(engine.DEFAULTS["auto_eng"])
        self.assertFalse(engine.DEFAULTS["web_search"])

        html = open(os.path.join(SRC, "web_page.html"), encoding="utf-8").read()
        self.assertIsNone(re.search(r'<input[^>]*id="autoeng"[^>]*\bchecked\b', html))
        self.assertIsNone(re.search(r'<input[^>]*id="s_mautoeng"[^>]*\bchecked\b', html))
        self.assertIsNone(re.search(r'<input[^>]*id="s_mweb"[^>]*\bchecked\b', html))
        self.assertIn("Boolean(s.mech_auto_eng)", html)
        self.assertIn("Boolean(s.mech_web_search)", html)

    def test_part_kind_uses_purchased_metadata_only(self):
        self.assertEqual(exporters._part_kind("ROBOT_ARM_1"), "fabricated")
        self.assertEqual(exporters._part_kind("AGV_CHASSIS"), "fabricated")
        self.assertEqual(exporters._part_kind("PV_BANK_01"), "fabricated")
        self.assertEqual(exporters._part_kind("BOLT_M6"), "fabricated")
        meta = {"PURCHASED": ["BOLT_*", "BEARING_608"]}
        self.assertEqual(exporters._part_kind("BOLT_M6", meta), "purchased")
        self.assertEqual(exporters._part_kind("BEARING_608", meta), "purchased")
        self.assertEqual(exporters._part_kind("HOUSING_TOP", meta), "fabricated")

    def test_resolve_mate_rule_extensibility(self):
        assembly_audit.register_mate_kind(
            "dovetail",
            rule={"max_gap": 0.2, "min_contact_span_mm": 2.0, "max_overlap_mm3": 3.0},
        )
        try:
            r = assembly_audit._resolve_mate_rule(
                "dovetail",
                {"a": "A", "b": "B", "kind": "dovetail", "max_gap": 0.12},
                {"dovetail": {"min_contact_span_mm": 4.0}},
            )
            self.assertAlmostEqual(r["max_gap"], 0.12)
            self.assertAlmostEqual(r["min_contact_span_mm"], 4.0)
            self.assertAlmostEqual(r["max_overlap_mm3"], 3.0)
        finally:
            assembly_audit.unregister_mate_kind("dovetail")


@unittest.skipUnless(HAS_BD, "build123d/OCP required for B-Rep extensible mate tests")
class ExtensibleMatesBRepTests(unittest.TestCase):
    def test_custom_and_domain_mate_kinds_with_empty_load_endpoints(self):
        def _check_snap(ctx):
            if float(ctx["spec"].get("undercut_mm", 0.0)) < 0.8:
                return ["snap_fit_undercut_too_small"]
            return []

        assembly_audit.register_mate_kind("custom_snap_check", validator=_check_snap, rule={"max_gap": 0.35, "min_contact_span_mm": 1.0})
        try:
            with tempfile.TemporaryDirectory() as tmp:
                base = cadlib.box(60.0, 40.0, 10.0, at=(0.0, 0.0, 0.0), center_xy=True, center_z=False)
                lid = cadlib.box(60.0, 40.0, 8.0, at=(0.0, 0.0, 10.0), center_xy=True, center_z=False)
                brace = cadlib.box(10.0, 40.0, 8.0, at=(35.0, 0.0, 0.0), center_xy=True, center_z=False)
                parts = {"SHELL_BASE": base, "SHELL_LID": lid, "SIDE_BRACKET": brace}

                # Passing case using built-in `snap_fit`, declarative `MATE_RULES` ("weld_seam"), and custom validator
                meta_ok = {
                    "GROUND": ["SHELL_BASE"],
                    "MATE_RULES": {"weld_seam": {"max_gap": 0.1, "min_contact_span_mm": 1.5}},
                    "MATES": [
                        {"a": "SHELL_BASE", "b": "SHELL_LID", "kind": "snap_fit"},
                        {"a": "SHELL_BASE", "b": "SHELL_LID", "kind": "custom_snap_check", "undercut_mm": 1.2},
                        {"a": "SHELL_BASE", "b": "SIDE_BRACKET", "kind": "weld_seam"},
                    ],
                }
                _dump_brep_dir(tmp, parts, meta_ok)
                res = assembly_audit.audit_brep_dir(tmp, strict_unannotated=True)
                cm = {r["check"]: r for r in res["results"]}
                self.assertEqual(cm["load_path_integrity"]["detail"], "ok (0 load endpoints)")
                for k, item in cm.items():
                    self.assertTrue(item["ok"], f"{k} failed: {item['detail']}")

                # Failing case when custom validator flags undercut < 0.8 mm
                meta_bad = dict(meta_ok)
                meta_bad["MATES"] = [
                    {"a": "SHELL_BASE", "b": "SHELL_LID", "kind": "custom_snap_check", "undercut_mm": 0.4},
                    {"a": "SHELL_BASE", "b": "SIDE_BRACKET", "kind": "weld_seam"},
                ]
                with open(os.path.join(tmp, "meta.json"), "w", encoding="utf-8") as f:
                    json.dump(meta_bad, f)
                res_bad = assembly_audit.audit_brep_dir(tmp, strict_unannotated=True)
                cm_bad = {r["check"]: r for r in res_bad["results"]}
                self.assertFalse(cm_bad["mates_contact_and_clearance"]["ok"])
                self.assertIn("snap_fit_undercut_too_small", cm_bad["mates_contact_and_clearance"]["detail"])
        finally:
            assembly_audit.unregister_mate_kind("custom_snap_check")


class HistoryPerfTests(unittest.TestCase):
    def test_load_history_skips_cadquery_backend_when_no_cells(self):
        from unittest import mock
        from cadfabric import history as history_mod, web

        with tempfile.TemporaryDirectory() as dd:
            cfg = dict(config.DEFAULTS)
            cfg["workspace"] = dd
            sid = history_mod.new_id()
            rec = {
                "id": sid,
                "title": "Mech session",
                "created": "2026-12-02T09:00:00",
                "events": [{"kind": "user", "text": "test"}],
                "messages": [],
                "cells": [],
                "measure": None,
                "workspace": history_mod.norm(dd),
            }
            with mock.patch("cadfabric.web.config.data_dir", return_value=dd):
                history_mod.save(dd, rec)
                sess = web.Session(mock.MagicMock(), cfg, local=True)
                self.assertFalse(sess.has_backend)
                code, body = sess.load_history(sid)
                self.assertEqual(code, 200)
                self.assertTrue(body["ok"])
                self.assertFalse(sess.has_backend)

    def test_stepmesh_precompressed_gz_etag_and_304(self):
        import gzip
        import hashlib
        import http.client
        import threading
        from unittest import mock
        from cadfabric import web

        with tempfile.TemporaryDirectory() as dd:
            ws = os.path.join(dd, "ws")
            out_dir = os.path.join(ws, "out")
            os.makedirs(out_dir, exist_ok=True)
            step_path = os.path.join(out_dir, "assembly.step")
            with open(step_path, "w", encoding="utf-8") as f:
                f.write("ISO-10303-21;\nEND-ISO-10303-21;\n")

            st = os.stat(step_path)
            key_h = hashlib.sha256(("%s:%s:%s" % (os.path.realpath(step_path), st.st_mtime_ns, st.st_size)).encode()).hexdigest()[:16]
            exp_dir = os.path.join(dd, "exports")
            os.makedirs(exp_dir, exist_ok=True)
            sample_json = json.dumps({"size": [10, 10, 10], "faces": [], "parts": [{"id": "P1", "color": "#aaa", "size": [10, 10, 10]}]}).encode()
            with open(os.path.join(exp_dir, f"stepmesh-{key_h}.json"), "wb") as f:
                f.write(sample_json)

            cfg = dict(config.DEFAULTS, workspace=ws)
            with mock.patch("cadfabric.web.config.data_dir", return_value=dd):
                srv = web.serve(mock.MagicMock(), cfg, "127.0.0.1", 0, token="tok-test", quiet=True)
                srv.hosts.add("127.0.0.1:%d" % srv.port)
                port = srv.port
                th = threading.Thread(target=srv.serve_forever, daemon=True)
                th.start()
                try:
                    ck = "%s=tok-test" % web.cookie_name(port)
                    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    c.request("GET", "/api/stepmesh?path=out/assembly.step", headers={"Accept-Encoding": "gzip", "Cookie": ck})
                    r1 = c.getresponse()
                    raw1 = r1.read()
                    c.close()
                    self.assertEqual(r1.status, 200)
                    self.assertEqual(r1.getheader("Content-Encoding"), "gzip")
                    etag = r1.getheader("ETag")
                    self.assertEqual(etag, f'"sm-{key_h}"')
                    self.assertIn("max-age=300", r1.getheader("Cache-Control") or "")
                    self.assertEqual(gzip.decompress(raw1), sample_json)
                    self.assertTrue(os.path.isfile(os.path.join(exp_dir, f"stepmesh-{key_h}.json.gz")))

                    c2 = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    c2.request("GET", "/api/stepmesh?path=out/assembly.step", headers={"Accept-Encoding": "gzip", "If-None-Match": etag, "Cookie": ck})
                    r2 = c2.getresponse()
                    r2.read()
                    c2.close()
                    self.assertEqual(r2.status, 304)
                    self.assertEqual(r2.getheader("ETag"), etag)
                finally:
                    srv.shutdown()
                    srv.server_close()


if __name__ == "__main__":
    unittest.main()

