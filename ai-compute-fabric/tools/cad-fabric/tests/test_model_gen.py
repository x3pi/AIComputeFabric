"""Tests for AI Prompt & Open-Source Multi-View 3D Model Generation + Collection Persistence."""
import base64
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace


def _make_png_b64(color=(160, 90, 45), bg=(248, 248, 248), shape="chair", size=(128, 128)) -> str:
    from PIL import Image, ImageDraw

    im = Image.new("RGB", size, bg)
    dr = ImageDraw.Draw(im)
    w, h = size
    if shape == "chair":
        dr.rectangle([w * 0.25, h * 0.16, w * 0.75, h * 0.56], fill=color)
        dr.rectangle([w * 0.20, h * 0.52, w * 0.80, h * 0.64], fill=color)
        dr.rectangle([w * 0.22, h * 0.64, w * 0.30, h * 0.88], fill=color)
        dr.rectangle([w * 0.70, h * 0.64, w * 0.78, h * 0.88], fill=color)
    elif shape == "side":
        dr.rectangle([w * 0.64, h * 0.16, w * 0.76, h * 0.62], fill=color)
        dr.rectangle([w * 0.24, h * 0.52, w * 0.76, h * 0.64], fill=color)
        dr.rectangle([w * 0.26, h * 0.64, w * 0.34, h * 0.88], fill=color)
        dr.rectangle([w * 0.66, h * 0.64, w * 0.74, h * 0.88], fill=color)
    else:
        dr.ellipse([w * 0.24, h * 0.24, w * 0.76, h * 0.76], fill=color)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _parse_glb_json(path: Path) -> dict:
    raw = path.read_bytes()
    assert raw[:4] == b"glTF", "missing glTF header"
    jlen = int.from_bytes(raw[12:16], "little")
    return json.loads(raw[20 : 20 + jlen].decode("utf-8"))


class ModelGenTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="cf-mgen-")
        self.cfg = {"data_dir": self.tmp, "office_standards": os.path.join(self.tmp, "office"), "vault_dir": os.path.join(self.tmp, "vault")}
        self._old_env = {k: os.environ.get(k) for k in ("XDG_DATA_HOME", "XDG_CONFIG_HOME")}
        os.environ["XDG_DATA_HOME"] = self.tmp
        os.environ["XDG_CONFIG_HOME"] = self.tmp

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        for k, v in self._old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_list_engines_exposes_ai_and_opensource_options(self):
        from cadfabric.arch import model_gen

        res = model_gen.list_engines(self.cfg)
        self.assertGreaterEqual(len(model_gen.list_engines(None)["engines"]), 5)
        self.assertGreaterEqual(len(model_gen.list_engines({})["engines"]), 5)
        by_id = {e["id"]: e for e in res["engines"]}
        self.assertIn("ai_prompt", by_id)
        self.assertIn("multiview_hull", by_id)
        self.assertIn("hunyuan3d_2mv", by_id)
        self.assertIn("triposr", by_id)
        self.assertIn("instantmesh", by_id)
        self.assertTrue(by_id["ai_prompt"]["ready"])
        self.assertTrue(by_id["multiview_hull"]["ready"])
        self.assertEqual(by_id["triposr"]["license"], "MIT")
        self.assertFalse(by_id["hunyuan3d_2mv"]["supports_multiview"])   # the mini wrapper takes the front photo only

    def test_generate_ai_glb_prompts_and_reference_image(self):
        from cadfabric.arch import model_gen

        for idx, (prompt, dims, cat) in enumerate([
            ("Ghế armchair gỗ óc chó bọc da bò", [780, 820, 840], "seating"),
            ("Bàn trà mặt đá chân sắt đen", [900, 900, 420], "table"),
            ("Đèn cây đứng chụp vải kem", [420, 420, 1580], "lighting"),
            ("Chậu cây nội thất gốm trắng", [460, 460, 1200], "decor"),
        ]):
            out = Path(self.tmp) / f"ai_{idx}.glb"
            ref = _make_png_b64((24, 118, 175), shape="top") if idx == 0 else ""
            info = model_gen.generate_ai_glb(prompt, dims, cat, "floor", out, ref_image_b64=ref, cfg=self.cfg)
            self.assertTrue(out.is_file())
            doc = _parse_glb_json(out)
            prims = doc["meshes"][0]["primitives"]
            self.assertGreaterEqual(len(prims), 2)
            # Combined POSITION min/max matches target bounding box in metres
            pos_accs = [doc["accessors"][p["attributes"]["POSITION"]] for p in prims]
            span = [
                round(max(a["max"][k] for a in pos_accs) - min(a["min"][k] for a in pos_accs), 3)
                for k in range(3)
            ]
            self.assertAlmostEqual(span[0], dims[0] / 1000.0, places=2)
            self.assertAlmostEqual(span[1], dims[2] / 1000.0, places=2)
            self.assertAlmostEqual(span[2], dims[1] / 1000.0, places=2)
            if idx == 0:
                self.assertTrue(info["ref_rgb_used"])

    def test_generate_multiview_hull_four_angles_and_single_angle(self):
        from cadfabric.arch import model_gen

        mv_out = Path(self.tmp) / "mv4.glb"
        imgs = {
            "front": _make_png_b64((150, 95, 50), shape="chair"),
            "left": _make_png_b64((150, 95, 50), shape="side"),
            "back": _make_png_b64((135, 82, 42), shape="chair"),
            "top": _make_png_b64((165, 110, 62), shape="top"),
        }
        info = model_gen.generate_multiview_hull_glb(imgs, [620, 640, 880], mv_out)
        self.assertGreater(info["triangles"], 100)
        doc = _parse_glb_json(mv_out)
        self.assertEqual(len(doc["images"]), 1)
        self.assertIn("TEXCOORD_0", doc["meshes"][0]["primitives"][0]["attributes"])

        # Single-view photo fallback (front only -> distance-transform depth carving)
        sv_out = Path(self.tmp) / "sv1.glb"
        info1 = model_gen.generate_multiview_hull_glb({"front": imgs["front"]}, [500, 500, 750], sv_out)
        self.assertGreater(info1["triangles"], 40)
        doc1 = _parse_glb_json(sv_out)
        acc = doc1["accessors"][doc1["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]
        self.assertGreater(acc["max"][2] - acc["min"][2], 0.3)

    def test_generate_and_save_persists_to_vault_and_collection(self):
        from cadfabric.arch import custom_items, lib_store, model_gen
        from cadfabric.arch.archviz import registry

        res_ai = model_gen.generate_and_save(
            {"engine": "ai_prompt", "name": "Sofa gỗ sồi test", "prompt": "Sofa phòng khách gỗ sồi vải xám",
             "category": "seating", "mount_type": "floor", "size_mm": [1800, 880, 820]},
            by="Tester", cfg=self.cfg,
        )
        self.assertTrue(res_ai["ok"])
        self.assertTrue(res_ai["sku"].startswith("USR-"))
        self.assertTrue(os.path.isfile(res_ai["thumb_path"]))

        res_mv = model_gen.generate_and_save(
            {"engine": "multiview_hull", "name": "Ghế ảnh 4 góc",
             "images": {"front": _make_png_b64(shape="chair"), "left": _make_png_b64(shape="side")},
             "category": "seating", "mount_type": "floor", "size_mm": [600, 620, 860]},
            by="Tester", cfg=self.cfg,
        )
        self.assertTrue(res_mv["ok"])
        self.assertTrue(res_mv["sku"].startswith("USR-"))

        # Check Studio Vault approval + Office Collection registration + custom_items.find
        approved = registry.load_approved_registry(self.cfg)
        self.assertIn(res_ai["asset_id"], approved)
        self.assertIn(res_mv["asset_id"], approved)
        cat_items = lib_store.load_catalog().get("items") or {}
        self.assertIn(res_ai["sku"], cat_items)
        self.assertIn(res_mv["sku"], cat_items)
        found = {r["asset_id"]: r for r in custom_items.find("", self.cfg, online=False)}
        self.assertEqual(found[res_ai["asset_id"]]["sku"], res_ai["sku"])
        self.assertEqual(found[res_mv["asset_id"]]["sku"], res_mv["sku"])

    def test_validation_and_uninstalled_external_engine_errors(self):
        from cadfabric.arch import model_gen

        with self.assertRaises(ValueError):
            model_gen.generate_and_save({"engine": "ai_prompt", "name": "Test", "prompt": "   "}, "Tester", self.cfg)
        with self.assertRaises(ValueError):
            model_gen.generate_and_save({"engine": "multiview_hull", "name": "Test", "images": {}}, "Tester", self.cfg)
        with self.assertRaises(ValueError):
            model_gen.generate_and_save(
                {"engine": "ai_prompt", "name": "Too small", "prompt": "ghế", "size_mm": [10, 500, 500]},
                "Tester", self.cfg,
            )
        from unittest import mock
        with mock.patch.object(model_gen, "_engine_data_dirs", return_value=[]), self.assertRaises(ValueError) as ctx:   # whatever is installed on this machine
            model_gen.generate_and_save(
                {"engine": "triposr", "name": "TripoSR Test", "images": {"front": _make_png_b64()}},
                "Tester", self.cfg,
            )
        self.assertIn("TripoSR", str(ctx.exception))

    def test_web_arch_handlers_role_and_roundtrip(self):
        from cadfabric import web_arch

        staff = SimpleNamespace(cfg=self.cfg, local=True)
        guest = SimpleNamespace(cfg=self.cfg, local=False)

        c_unauth, _ = web_arch.furnish_gen_engines(guest, "", {})
        self.assertEqual(c_unauth, 403)

        web_arch._ctx.role = "guest"
        try:
            c0, d0 = web_arch.furnish_gen_engines(guest, "", {})
            self.assertEqual(c0, 200)
            self.assertFalse(d0["can_generate"])
        finally:
            web_arch._ctx.role = None

        c1, d1 = web_arch.furnish_gen_engines(staff, "", {})
        self.assertEqual(c1, 200)
        self.assertTrue(d1["can_generate"])
        self.assertGreaterEqual(len(d1["engines"]), 5)

        c2, d2 = web_arch.furnish_generate_model(
            staff, "",
            {"engine": "ai_prompt", "name": "Đèn sàn API", "prompt": "Đèn cây đứng phòng khách",
             "category": "lighting", "size_mm": [400, 400, 1550], "by": "KTS"},
        )
        self.assertEqual(c2, 200, d2)
        self.assertTrue(d2["sku"].startswith("USR-"))
        self.assertTrue(d2["glb_url"].startswith("/api/arch/furnish/model_glb?sku="))
        self.assertTrue(d2["thumb"].startswith("/api/arch/assets/thumb?u="))

        # Preview GLB endpoint (including staff-only preview=1 mode)
        c3, raw3, ct3 = web_arch.furnish_model_glb(staff, "", {"asset_id": [d2["asset_id"]], "preview": ["1"]})
        self.assertEqual((c3, ct3), (200, "model/gltf-binary"))
        self.assertEqual(raw3[:4], b"glTF")


if __name__ == "__main__":
    unittest.main()
