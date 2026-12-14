"""TripoSR output is Z-up; the vault wants glTF Y-up. The quarter turn is baked into the vertices."""
import json
import struct
import tempfile
import unittest
from pathlib import Path

from cadfabric.arch import model_gen


def _glb(positions):
    bin_ = b"".join(struct.pack("<3f", *p) for p in positions)
    doc = {"asset": {"version": "2.0"}, "buffers": [{"byteLength": len(bin_)}], "bufferViews": [{"buffer": 0, "byteLength": len(bin_)}],
           "accessors": [{"bufferView": 0, "componentType": 5126, "count": len(positions), "type": "VEC3",
                          "min": [min(p[i] for p in positions) for i in range(3)], "max": [max(p[i] for p in positions) for i in range(3)]}],
           "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}], "nodes": [{"mesh": 0}], "scenes": [{"nodes": [0]}], "scene": 0}
    j = json.dumps(doc).encode()
    j += b" " * ((4 - len(j) % 4) % 4)
    b = bin_ + b"\x00" * ((4 - len(bin_) % 4) % 4)
    return struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(j) + 8 + len(b)) + struct.pack("<II", len(j), 0x4E4F534A) + j + struct.pack("<II", len(b), 0x004E4942) + b


def _read(path):
    raw = Path(path).read_bytes()
    jlen = struct.unpack_from("<I", raw, 12)[0]
    doc = json.loads(raw[20:20 + jlen])
    off = 20 + jlen + 8
    n = doc["accessors"][0]["count"]
    return doc, [struct.unpack_from("<3f", raw, off + 12 * i) for i in range(n)]


class TestZupToYup(unittest.TestCase):
    def test_height_moves_from_z_to_y_and_the_accessor_bounds_follow(self):
        pts = [(0, 0, 0), (0.6, 0, 0), (0, 0.5, 0), (0, 0, 1.0)]       # a chair 1.0 tall along Z
        with tempfile.TemporaryDirectory() as td:
            src, dst = Path(td) / "a.glb", Path(td) / "b.glb"
            src.write_bytes(_glb(pts))
            model_gen.zup_glb_to_yup(src, dst)
            doc, out = _read(dst)
        self.assertEqual(out[3], (0.0, 1.0, -0.0))                      # (0,0,1) -> (0,1,0)
        self.assertEqual(out[2], (0.0, 0.0, -0.5))                      # y becomes -z
        acc = doc["accessors"][0]
        self.assertAlmostEqual(acc["max"][1] - acc["min"][1], 1.0)      # the tall extent is now Y
        self.assertAlmostEqual(acc["max"][2] - acc["min"][2], 0.5)

    def test_a_file_that_is_not_a_glb_is_copied_unchanged(self):
        with tempfile.TemporaryDirectory() as td:
            src, dst = Path(td) / "a.obj", Path(td) / "b.obj"
            src.write_bytes(b"v 0 0 0\n")
            model_gen.zup_glb_to_yup(src, dst)
            self.assertEqual(dst.read_bytes(), b"v 0 0 0\n")


if __name__ == "__main__":
    unittest.main()


class TestEngineDiscovery(unittest.TestCase):
    def test_the_workspace_engines_folder_is_searched_and_the_env_var_wins(self):
        from unittest import mock
        import os
        spec = model_gen.ENGINE_SPECS["triposr"]
        dirs = model_gen._engine_data_dirs({"data_dir": tempfile.mkdtemp()}, spec)
        self.assertTrue(any(d.replace(os.sep, "/").endswith("/engines/TripoSR") for d in dirs), dirs)
        with mock.patch.dict(os.environ, {"CADFABRIC_TRIPOSR_DIR": "/opt/tsr"}):
            self.assertEqual(model_gen._engine_data_dirs({"data_dir": tempfile.mkdtemp()}, spec)[0], "/opt/tsr")


class TestHunyuanWiring(unittest.TestCase):
    def test_a_hunyuan_checkout_with_its_own_venv_is_driven_by_our_wrapper(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "Hunyuan3D-2"
            (d / "hy3dgen").mkdir(parents=True)
            (d / ".venv" / "bin").mkdir(parents=True)
            (d / ".venv" / "bin" / "python").write_text("")
            from unittest import mock
            with mock.patch.dict("os.environ", {"CADFABRIC_HUNYUAN3D_DIR": str(d)}):
                ext = model_gen._resolve_external_engine("hunyuan3d_2mv", {})
            self.assertEqual(ext["kind"], "repo_cli")
            self.assertTrue(ext["script"].endswith("engine_scripts/hunyuan_run.py") and Path(ext["script"]).is_file())
            self.assertEqual(ext["dir"], str(d))

    def test_without_a_venv_it_is_not_reported_ready(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "Hunyuan3D-2"
            (d / "hy3dgen").mkdir(parents=True)
            from unittest import mock
            with mock.patch.dict("os.environ", {"CADFABRIC_HUNYUAN3D_DIR": str(d)}):
                ext = model_gen._resolve_external_engine("hunyuan3d_2mv", {})
            self.assertTrue(ext is None or ext["kind"] == "repo_dir")


class TestPhotoColorProjection(unittest.TestCase):
    def test_projects_top_and_bottom_photo_colors_onto_untextured_glb(self):
        from PIL import Image
        im = Image.new("RGBA", (64, 64), (255, 255, 255, 0))
        for y in range(10, 54):
            for x in range(14, 50):
                im.putpixel((x, y), (220, 40, 30, 255) if y < 32 else (30, 90, 210, 255))
        pts = [(0.0, 0.9, 0.0), (0.5, 0.9, 0.2), (0.0, 0.1, 0.0), (0.5, 0.1, 0.2)]
        with tempfile.TemporaryDirectory() as td:
            src, dst = Path(td) / "clay.glb", Path(td) / "painted.glb"
            src.write_bytes(_glb(pts))
            changed = model_gen.project_photo_colors_to_glb(src, dst, im)
            self.assertTrue(changed)
            raw = dst.read_bytes()
            jlen = struct.unpack_from("<I", raw, 12)[0]
            doc = json.loads(raw[20:20 + jlen])
            prim = doc["meshes"][0]["primitives"][0]
            self.assertIn("COLOR_0", prim["attributes"])
            cacc = doc["accessors"][prim["attributes"]["COLOR_0"]]
            bv = doc["bufferViews"][cacc["bufferView"]]
            boff = 20 + jlen + 8 + bv["byteOffset"]
            top_c = struct.unpack_from("<3f", raw, boff)
            bot_c = struct.unpack_from("<3f", raw, boff + 2 * 12)
            self.assertGreater(top_c[0], top_c[2])
            self.assertGreater(bot_c[2], bot_c[0])

    def test_leaves_existing_color0_glb_untouched(self):
        from PIL import Image
        im = Image.new("RGBA", (32, 32), (10, 200, 10, 255))
        pts = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)]
        bin_ = b"".join(struct.pack("<3f", *p) for p in pts) + b"".join(struct.pack("<3f", 1.0, 1.0, 1.0) for _ in pts)
        doc = {
            "asset": {"version": "2.0"},
            "buffers": [{"byteLength": len(bin_)}],
            "bufferViews": [
                {"buffer": 0, "byteOffset": 0, "byteLength": 36},
                {"buffer": 0, "byteOffset": 36, "byteLength": 36},
            ],
            "accessors": [
                {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3", "min": [0, 0, 0], "max": [1, 1, 0]},
                {"bufferView": 1, "componentType": 5126, "count": 3, "type": "VEC3"},
            ],
            "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "COLOR_0": 1}}]}],
            "nodes": [{"mesh": 0}],
            "scenes": [{"nodes": [0]}],
            "scene": 0,
        }
        j = json.dumps(doc).encode()
        j += b" " * ((4 - len(j) % 4) % 4)
        b = bin_ + b"\x00" * ((4 - len(bin_) % 4) % 4)
        raw_colored = struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(j) + 8 + len(b)) + struct.pack("<II", len(j), 0x4E4F534A) + j + struct.pack("<II", len(b), 0x004E4942) + b
        with tempfile.TemporaryDirectory() as td:
            src, dst = Path(td) / "colored.glb", Path(td) / "out.glb"
            src.write_bytes(raw_colored)
            self.assertFalse(model_gen.project_photo_colors_to_glb(src, dst, im))
            self.assertEqual(dst.read_bytes(), raw_colored)
