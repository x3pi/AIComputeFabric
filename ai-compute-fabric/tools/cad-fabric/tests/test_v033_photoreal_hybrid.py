"""Tests for Stage-2 Geometry-Locked Photoreal Hybrid Pipeline (`v0.33.0`)."""
import ast
import math
import os
import tempfile
import unittest
import numpy as np
from PIL import Image, ImageDraw

from cadfabric.arch.archviz import photoreal, qa

_BA = os.path.join(os.path.dirname(__file__), "..", "src", "cadfabric", "arch", "blender_arch.py")


def _load_townhouse_kit_boxes():
    src = open(_BA, encoding="utf-8").read()
    tree = ast.parse(src)
    lines = src.splitlines()
    sub = [ast.get_source_segment(src, n) for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "townhouse_kit_boxes"]
    ns = {"math": math}
    exec("\n\n".join(sub), ns)
    return ns["townhouse_kit_boxes"]


townhouse_kit_boxes = _load_townhouse_kit_boxes()


class TestPhotorealHybridPipeline(unittest.TestCase):
    def test_townhouse_kit_has_frames_mullions_and_interior_depth(self):
        boxes = townhouse_kit_boxes(
            -5.0, 0.0, 0.6, 12.0, 13.6,
            {"storey_h_m": 3.4, "balcony_every": 2, "downlights": True},
        )
        mkeys = {mk for _, _, _, mk in boxes}
        self.assertTrue({"body", "band", "glass", "frame", "interior", "rail", "light"}.issubset(mkeys))
        frame_tags = [tag for tag, *_ in boxes if tag.startswith("Mullion") or tag.startswith("FrameL")]
        self.assertGreater(len(frame_tags), 2)

    def test_build_photoreal_prompt_by_shot(self):
        spec = {"typology_id": "fnb_shophouse", "building_type": "restaurant", "interior_studio": {"style_id": "tropical_heritage_fnb"}}
        p01, neg = photoreal.build_photoreal_prompt(spec, "01_facade_shift_lens.png")
        p05, _ = photoreal.build_photoreal_prompt(spec, "05_interior_restaurant_hall.png")
        p10, _ = photoreal.build_photoreal_prompt(spec, "10_blue_hour_twilight_hero.png")
        self.assertIn("monstera", p01.lower())
        self.assertIn("interior", p05.lower())
        self.assertIn("blue hour", p10.lower())
        self.assertIn("misspelled", neg.lower())

    def test_composite_signage_mask_locks_masked_pixels(self):
        orig = Image.new("RGB", (128, 128), (200, 150, 90))
        d = ImageDraw.Draw(orig)
        d.rectangle((32, 48, 96, 80), fill=(255, 255, 255))
        enh = Image.new("RGB", (128, 128), (80, 120, 170))
        mask = Image.new("L", (128, 128), 0)
        ImageDraw.Draw(mask).rectangle((32, 48, 96, 80), fill=255)

        out = photoreal.composite_signage_mask(orig, enh, mask, feather_px=2)
        arr = np.asarray(out)
        # Masked interior keeps bright signboard region; unmasked corner keeps enhanced color.
        self.assertGreater(int(arr[64, 64].mean()), 210)
        self.assertLess(int(arr[5, 5, 0]), 110)

    def test_verify_edge_lock_passes_matching_and_fails_shifted(self):
        with tempfile.TemporaryDirectory() as td:
            p_orig = os.path.join(td, "orig.png")
            p_good = os.path.join(td, "good.png")
            p_bad = os.path.join(td, "bad.png")
            p_mask = os.path.join(td, "mask.png")

            im = Image.new("RGB", (160, 160), (220, 210, 195))
            dr = ImageDraw.Draw(im)
            dr.rectangle((20, 20, 140, 140), outline=(40, 40, 40), width=3)
            dr.rectangle((45, 55, 115, 110), fill=(70, 95, 115), outline=(25, 25, 25), width=2)
            im.save(p_orig)

            # Mild tonal micro-variation keeps high edge IoU & SSIM
            arr = np.clip(np.asarray(im, dtype=np.float32) * 0.96 + 4.0, 0, 255).astype(np.uint8)
            Image.fromarray(arr).save(p_good)

            # Completely drifted image fails lock
            Image.new("RGB", (160, 160), (40, 50, 60)).save(p_bad)

            m = Image.new("L", (160, 160), 0)
            ImageDraw.Draw(m).rectangle((45, 55, 115, 110), fill=255)
            m.save(p_mask)

            ok_res = photoreal.verify_edge_lock(p_orig, p_good, p_mask)
            self.assertTrue(ok_res["ok"], ok_res)
            self.assertGreater(ok_res["edge_iou"], 0.85)
            self.assertGreater(ok_res["signage_ssim"], 0.90)

            bad_res = photoreal.verify_edge_lock(p_orig, p_bad, p_mask)
            self.assertFalse(bad_res["ok"])
            self.assertTrue(bad_res["issues"])

    def test_evaluate_g15_gate_states(self):
        g_skip = qa.evaluate_g15_photoreal_edge_lock({"skipped": True, "reason": "disabled"})
        self.assertEqual(g_skip["status"], "PASS")
        with tempfile.TemporaryDirectory() as td:
            g_ok = qa.evaluate_g15_photoreal_edge_lock({
                "skipped": False,
                "cycles_truth_dir": td,
                "promoted_shots": ["01_facade_shift_lens.png"],
                "results": [{"shot": "01_facade_shift_lens.png", "ok": True, "edge_iou": 0.72, "ssim": 0.88, "signage_ssim": 0.95}],
            })
            self.assertEqual(g_ok["status"], "PASS")
            g_fail = qa.evaluate_g15_photoreal_edge_lock({
                "skipped": False,
                "cycles_truth_dir": td,
                "promoted_shots": [],
                "results": [{"shot": "01_facade_shift_lens.png", "ok": False, "fallback_to_cycles": False, "issues": ["edge_iou=0.12 < 0.48"]}],
            })
            self.assertEqual(g_fail["status"], "FAIL")


if __name__ == "__main__":
    unittest.main()
