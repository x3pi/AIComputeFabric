"""Look target: reference image -> per-zone colour targets on the SAME facade parts -> G12 zones + gate G16.
Synthetic references with known answers (sky, a facade of known proportions, known zone colours)."""
import json
import os
import tempfile
import unittest

from PIL import Image, ImageDraw

from cadfabric.arch.archviz import look_target as lt

CFG = {"min_samples": 5, "trim": 0.2, "sample_radius_px": 1, "lightness_tol": 6.0, "delta_e_warn": 8.0, "delta_e_fail": 15.0,
       "zones": [{"zone_id": "LOOK_WALL", "materials": ["WallPrimary"]}, {"zone_id": "LOOK_WOOD", "materials": ["AccentWood"]}]}


def _ref(path, box=(0.3, 0.1, 0.7, 0.9), wall=(235, 228, 214), wood=(196, 150, 100)):
    W, H = 400, 600
    im = Image.new("RGB", (W, H), (110, 160, 225))  # blue sky
    d = ImageDraw.Draw(im)
    x0, y0, x1, y1 = box[0] * W, box[1] * H, box[2] * W, box[3] * H
    d.rectangle((x0, y0, x1, y1), fill=wall)
    d.rectangle((x0, y0 + (y1 - y0) * 0.5, x1, y0 + (y1 - y0) * 0.6), fill=wood)  # a wood band at 50-60 % height
    d.rectangle((0, y1, W, H), fill=(90, 90, 92))  # street
    im.save(path)


def _project(tmp, box_uv=(0.2, 0.05, 0.8, 0.95), res=(400, 600)):
    rdir = os.path.join(tmp, "revisions", "rev1", "archviz", "reports")
    os.makedirs(rdir)
    u0, v0, u1, v1 = box_uv
    wall = [[u0 + (u1 - u0) * fx, v0 + (v1 - v0) * fy] for fx in (0.1, 0.3, 0.7, 0.9) for fy in (0.1, 0.2, 0.3, 0.8, 0.9)]
    wood = [[u0 + (u1 - u0) * fx, v0 + (v1 - v0) * fy] for fx in (0.1, 0.3, 0.5, 0.7, 0.9) for fy in (0.53, 0.57)]
    json.dump({"01_facade.png": {"box_uv": list(box_uv), "res": list(res), "zones": {"LOOK_WALL": wall, "LOOK_WOOD": wood}}},
              open(os.path.join(rdir, "look_probe.json"), "w"))


class LookTargetTest(unittest.TestCase):
    def test_detect_box_free_standing_neighbours_and_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "r.png")
            _ref(p)
            im = Image.open(p)
            b = lt.detect_ref_box(im)  # sky beside the facade reaches the street: bottom found without proportions
            for got, want in zip(b, (0.3, 0.1, 0.7, 0.9)):
                self.assertAlmostEqual(got, want, delta=0.02)
            # lower neighbours on both sides + a plain street band: sides from heights, bottom from the street band
            d = ImageDraw.Draw(im)
            d.rectangle((0, 0.4 * 600, 0.3 * 400 - 1, 0.9 * 600), fill=(225, 225, 225))
            d.rectangle((0.7 * 400 + 1, 0.5 * 600, 400, 0.9 * 600), fill=(225, 225, 225))
            d.rectangle((0.3 * 400, 0.3 * 600, 0.7 * 400, 0.31 * 600), fill=(60, 60, 60))  # facade detail rows
            d.rectangle((0.3 * 400, 0.85 * 600, 0.7 * 400, 0.9 * 600), fill=(40, 40, 40))
            for k in range(8):
                d.rectangle((0.3 * 400 + k * 20, 0.86 * 600, 0.3 * 400 + k * 20 + 8, 0.89 * 600), fill=(250, 250, 250))
            b2 = lt.detect_ref_box(im)
            self.assertIsNotNone(b2)
            for got, want in zip(b2, (0.3, 0.1, 0.7, 0.9)):
                self.assertAlmostEqual(got, want, delta=0.025)
            # no street band at all (facade runs off the image) and no proportion -> None (ask a reviewer)
            im3 = Image.new("RGB", (400, 600), (110, 160, 225))
            d3 = ImageDraw.Draw(im3)
            d3.rectangle((120, 60, 280, 600), fill=(235, 228, 214))
            for k in range(30):
                d3.rectangle((120, 80 + k * 18, 280, 84 + k * 18), fill=(60, 60, 60))
            self.assertIsNone(lt.detect_ref_box(im3))

    def test_extract_samples_the_same_parts(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "r.png")
            _ref(p)
            # our facade spans (0.2..0.8, 0.05..0.95) of a 400x600 frame -> h/w = 540/240 = 2.25, ref 480/160 = 3.0:
            # different proportions on purpose; the reviewer box path is exact
            _project(tmp)
            rec = lt.extract_look_target(tmp, "rev1", p, CFG, ref_box=[0.3, 0.1, 0.7, 0.9])
            self.assertEqual(rec["status"], "PROPOSED")
            self.assertEqual(rec["zones"]["LOOK_WALL"]["target_hex"], "#EBE4D6")
            self.assertEqual(rec["zones"]["LOOK_WOOD"]["target_hex"], "#C49664")
            self.assertTrue(os.path.isfile(rec["evidence"]))
            self.assertIsNone(lt.load_approved(tmp))  # proposed targets are never used
            rules = {"look_target": CFG, "scene_checks": {"color_zones": [{"zone_id": "X"}]}}
            self.assertEqual(lt.inject_look_zones(rules, tmp), rules)
            lt.approve_look_target(tmp, "KTS_TEST")
            inj = lt.inject_look_zones(rules, tmp)
            zs = {z["zone_id"]: z for z in inj["scene_checks"]["color_zones"]}
            self.assertEqual(zs["LOOK_WOOD"]["albedo_hex"], "#C49664")
            self.assertTrue(zs["LOOK_WOOD"]["look"])
            self.assertEqual((zs["LOOK_WOOD"]["lightness_min_warn"], zs["LOOK_WOOD"]["lightness_max_warn"]), (-6.0, 6.0))
            self.assertIn("X", zs)
            # injecting twice does not duplicate
            self.assertEqual(len(lt.inject_look_zones(inj, tmp)["scene_checks"]["color_zones"]), 3)

    def test_g16(self):
        appr = {"status": "APPROVED"}
        rows = [{"look": True, "zone_id": "LOOK_WALL", "delta_e76": 3.0, "mean_hex": "#EEEEEE", "albedo_hex": "#EBE4D6"},
                {"look": True, "zone_id": "LOOK_GLASS_SHOP", "delta_e76": 20.0, "mean_hex": "#777777", "albedo_hex": "#3A3020"},
                {"zone_id": "SIDEWALK", "delta_e76": 50.0}]
        g = lt.evaluate_g16_look(rows, dict(CFG, enforce="warn"), appr)
        self.assertEqual(g["status"], "PASS")
        self.assertEqual(len(g["rows"]), 2)
        self.assertTrue(any("LOOK_GLASS_SHOP" in w for w in g["warnings"]))
        self.assertEqual(lt.evaluate_g16_look(rows, dict(CFG, enforce="fail"), appr)["status"], "FAIL")
        self.assertIn("không áp dụng", lt.evaluate_g16_look(rows, CFG, None)["summary"])
        self.assertEqual(lt.evaluate_g16_look([], CFG, appr)["status"], "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
