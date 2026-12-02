"""Tests for CadFabric v0.16 CAD upgrades: cadlib, PARAMS, BOM/SVG/DXF/3MF exporters, LocalBox, quick mode, multi-advisor agent, and lazy web Session."""
import io
import json
import os
import shutil
import tarfile
import tempfile
import unittest
import zipfile

from cadfabric import config, planners, web, web_files, web_mech
from cadfabric.mech import agent, cadlib, cli as mech_cli, exporters, params, quick, sandbox


class TestParams(unittest.TestCase):
    def test_extract_and_override(self):
        src = '''
PARAMS = {
    "width": {"value": 60, "min": 20, "max": 200, "unit": "mm"},
    "wall": 5.0,
}
'''
        got = params.extract_params(src)
        self.assertEqual(got["width"]["value"], 60)
        self.assertEqual(got["width"]["unit"], "mm")
        self.assertEqual(got["wall"]["value"], 5.0)
        parsed = params.parse_set_args(["width=95", "wall=6.5", "ok=true"])
        self.assertEqual(parsed, {"width": 95, "wall": 6.5, "ok": True})

        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "part.py"), "w") as f:
                f.write(src)
            params.save_overrides(td, {"width": 95})
            resolved = {p["name"]: p for p in params.resolve_params(td)}
            self.assertEqual(resolved["width"]["value"], 95)
            self.assertTrue(resolved["width"]["overridden"])

            ns = {}
            exec(src + params.override_prelude({"width": 95, "wall": 6.5}), ns)
            self.assertEqual(ns["PARAMS"]["width"]["value"], 95)
            self.assertEqual(ns["PARAMS"]["wall"], 6.5)


class TestLocalBox(unittest.TestCase):
    def test_local_box_lifecycle(self):
        box = sandbox.LocalBox("t1")
        try:
            box.put("hello.py", "import os; os.makedirs('out_f', exist_ok=True); open('out_f/a.txt','w').write('ok')")
            rc, out = box.run(["python", "hello.py"])
            self.assertEqual(rc, 0, out)
            blob = box.pull_tar("out_f")
            with tempfile.TemporaryDirectory() as dest:
                saved = box.save_folder("out_f", dest)
                self.assertEqual(saved, ["a.txt"])
                with open(os.path.join(dest, "a.txt"), encoding="utf-8") as af:
                    self.assertEqual(af.read(), "ok")
            box2 = sandbox.LocalBox("t2")
            try:
                box2.push_tar(blob)
                rc2, out2 = box2.run(["python", "-c", "print(open('out_f/a.txt').read())"])
                self.assertEqual(rc2, 0)
                self.assertIn("ok", out2)
            finally:
                box2.close()
        finally:
            box.close()


class TestExportersHost3MF(unittest.TestCase):
    def test_export_3mf_from_ascii_stl_tar(self):
        stl_txt = (
            b"solid box\n"
            b"facet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 10 0 0\nvertex 0 10 0\nendloop\nendfacet\n"
            b"endsolid box\n"
        )
        with tempfile.TemporaryDirectory() as td:
            tar_p = os.path.join(td, "stl.tar")
            with tarfile.open(tar_p, "w") as tf:
                ti = tarfile.TarInfo("stl/PART_A.stl")
                ti.size = len(stl_txt)
                tf.addfile(ti, io.BytesIO(stl_txt))
            out_3mf = os.path.join(td, "out.3mf")
            exporters.export_3mf_from_stl_tar(tar_p, out_3mf, meta={"COLORS": {"PART_*": "#FF5500"}})
            self.assertTrue(os.path.isfile(out_3mf))
            with zipfile.ZipFile(out_3mf) as zf:
                names = zf.namelist()
                self.assertIn("[Content_Types].xml", names)
                self.assertIn("3D/3dmodel.model", names)
                xml = zf.read("3D/3dmodel.model").decode("utf-8")
                self.assertIn("#FF5500FF", xml)
                self.assertIn("PART_A", xml)


class TestLazyBackendAndWebModular(unittest.TestCase):
    def test_session_backend_is_lazy(self):
        cfg = dict(config.DEFAULTS, workspace="")
        s = web.Session(None, cfg, local=True)
        self.assertFalse(s.has_backend)
        s.close()  # must not spawn CadQueryBackend just to close
        self.assertFalse(s.has_backend)
        self.assertIs(web._slugify_design, web_files._slugify_design)
        self.assertIs(web.spawn_window, web_files.spawn_window)

    def test_web_mech_params_and_bom(self):
        with tempfile.TemporaryDirectory() as td:
            quick.init_quick_part(td)
            os.makedirs(os.path.join(td, "out"), exist_ok=True)
            with open(os.path.join(td, "out", "bom.json"), "w") as f:
                json.dump({"summary": {"total_parts": 1, "total_mass_kg": 0.25}, "items": [{"label": "QUICK_BRACKET", "material": "aluminum", "mass_kg": 0.25}]}, f)
            code, body = web_mech.get_params(td)
            self.assertEqual(code, 200)
            self.assertTrue(any(p["name"] == "width" for p in body["params"]))
            code2, bom = web_mech.get_bom(td)
            self.assertEqual(code2, 200)
            self.assertEqual(bom["summary"]["total_mass_kg"], 0.25)

    def test_planners_reuses_advisors(self):
        self.assertIsNone(planners.extract_json("no json"))
        self.assertEqual(planners.extract_json('{"a": 1}'), {"a": 1})


class TestGenericAgentLoop(unittest.TestCase):
    def test_supported_advisor_and_loop(self):
        cfg = dict(config.DEFAULTS, planner="codex")
        self.assertIsNotNone(agent.supported_advisor(cfg, "codex"))
        self.assertIsNotNone(agent.supported_advisor(cfg, "agy"))
        self.assertIsNone(agent.supported_advisor(cfg, "nothink"))
        self.assertIsNone(agent.supported_advisor(cfg, "off"))

        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as dd:
            with open(os.path.join(td, "spec.md"), "w") as f:
                f.write("# Test spec\n")
            replies = iter([
                ('{"tool": "overview", "args": {}}', {"usd": 0.0}),
                ('{"final": "Kiểm tra xong: không sửa tệp nào."}', {"usd": 0.0}),
            ])
            r = agent.run_generic_loop(td, "xem tổng quan", lambda s, u: next(replies), dd, box_cls=sandbox.LocalBox)
            self.assertEqual(r["error"], "")
            self.assertIn("Kiểm tra xong", r["text"])
            self.assertEqual(r["changed"], [])


@unittest.skipUnless(sandbox.docker_available(), "Docker cadfabric-mech required for OCCT geometry tests")
class TestDockerCadlibAndExporters(unittest.TestCase):
    def test_cadlib_and_hlr_svg_dxf_in_docker(self):
        box = sandbox.Box("utcad")
        try:
            for mod in (cadlib, exporters):
                with open(mod.__file__, encoding="utf-8") as f:
                    box.put(os.path.basename(mod.__file__), f.read())
            script = """
import os, cadlib, exporters, build123d as bd
lofted = cadlib.loft_sections([((0,0,0), "z", "circle", 20), ((0,0,25), "z", "rect", 16, 12)])
shs = cadlib.shs_beam(40, 3, 120, at=(60, 0, 0), axis="z")
hbm = cadlib.h_beam(100, 80, 6, 8, 120, at=(140, 0, 0), axis="z")
flg = cadlib.flange(60, 20, 10, bolt_circle_d=42, bolt_count=4, bolt_d=6, at=(-60, 0, 0), axis="z")
flg = cadlib.counterbore_hole(flg, (0, 21, 10), "-z", 6, 11, 3)
brg = cadlib.bearing(15, 35, 11, at=(-60, 60, 0), axis="z")
ext = cadlib.extrusion_profile(20, 80, at=(0, 60, 0), axis="z")
blt = cadlib.iso_bolt("M8", 25, at=(60, 60, 0), axis="z")
arr = cadlib.polar_array(cadlib.box(6, 6, 10, at=(18, 0, 0)), 4, axis="z", fuse=False)
mir = cadlib.mirror_part(cadlib.box(10, 10, 10, at=(20, 0, 0)), plane="yz", offset=0)
shell = cadlib.shell_solid(cadlib.box(30, 30, 30, at=(0, 120, 0)), 3.0)
parts = [lofted, shs, hbm, flg, brg, ext, blt, mir, shell] + arr
for i, p in enumerate(parts):
    assert p.is_valid, f"part {i} invalid"
    p.label = f"P_{i:02d}"
comp = bd.Compound(label="asm", children=parts)
bom = exporters.compute_bom(comp, {"MATERIALS": {"P_03": "aluminum", "P_04": "bronze"}})
os.makedirs("out_u", exist_ok=True)
exporters.export_bom_files(bom, "out_u/bom.json", "out_u/bom.csv")
exporters.export_drawing_svg_dxf(comp, svg_path="out_u/drawing.svg", dxf_path="out_u/drawing.dxf", title="UnitTest", bom=bom)
assert bom["summary"]["total_parts"] == len(parts)
assert bom["summary"]["total_mass_kg"] > 0
print("DOCKER_UT_OK", bom["summary"]["total_parts"], bom["summary"]["total_mass_kg"])
"""
            box.put("t_cad.py", script)
            rc, out = box.run(["python", "t_cad.py"], 180)
            self.assertEqual(rc, 0, out)
            self.assertIn("DOCKER_UT_OK 13", out)
            with tempfile.TemporaryDirectory() as dest:
                saved = set(box.save_folder("out_u", dest))
                self.assertTrue({"bom.json", "bom.csv", "drawing.svg", "drawing.dxf"} <= saved)
                with open(os.path.join(dest, "drawing.svg"), encoding="utf-8") as sf:
                    svg_txt = sf.read()
                    self.assertIn("<svg", svg_txt)
                    self.assertIn("<polyline", svg_txt)
                self.assertTrue(os.path.getsize(os.path.join(dest, "drawing.dxf")) > 500)
        finally:
            box.close()


if __name__ == "__main__":
    unittest.main()
