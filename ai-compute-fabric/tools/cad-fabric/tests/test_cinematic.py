"""Introduction film: the plan is data, and the cut is measured on a real ffmpeg encode of synthetic frames."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from PIL import Image

from cadfabric.arch.archviz import cinematic as C, director


def _frames(d, sid, n, color):
    for i in range(1, n + 1):
        Image.new("RGB", (320, 180), color).save(os.path.join(d, f"{sid}_{i:04d}.png"))


def _probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=width,height,nb_frames",
                          "-of", "json", path], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs ffmpeg")
class TestCut(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.td.cleanup()

    def test_crossfades_shorten_by_fade_and_incomplete_shot_left_out(self):
        d = self.td.name
        _frames(d, "a", 24, (200, 30, 30))
        _frames(d, "b", 24, (30, 200, 30))
        _frames(d, "c", 10, (30, 30, 200))                     # only 10 of 24 frames rendered
        out = os.path.join(d, "f.mp4")
        p = {"fps": 24, "crf": 23, "crossfade_s": 0.5, "title": {"enabled": True, "seconds": 1.0}}
        r = C.encode(d, [{"id": "a", "frames": 24}, {"id": "b", "frames": 24}, {"id": "c", "frames": 24}], out, p,
                     title="BÁNH CUỐN", subtitle="Nhà hàng")
        self.assertEqual(r["shots"], 2)
        self.assertAlmostEqual(r["seconds"], 2.0 - 0.333, places=2)   # fade capped at a third of a 1 s shot
        info = _probe(out)
        self.assertAlmostEqual(float(info["format"]["duration"]), r["seconds"], delta=0.1)
        self.assertEqual((info["streams"][0]["width"], info["streams"][0]["height"]), (320, 180))
        mid = os.path.join(d, "mid.png")                         # the crossfade really mixes: mid-fade frame is neither colour
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "0.83", "-i", out, "-frames:v", "1", mid], check=True)
        r_, g_, _b = Image.open(mid).convert("RGB").getpixel((5, 5))
        self.assertTrue(60 < r_ < 180 and 60 < g_ < 180, (r_, g_))

    def test_nothing_rendered_is_an_error(self):
        with self.assertRaises(RuntimeError):
            C.encode(self.td.name, [{"id": "a", "frames": 24}], os.path.join(self.td.name, "x.mp4"), {"fps": 24})


class TestPlan(unittest.TestCase):
    def test_shipped_plan_is_data_and_override_wins(self):
        rules = director.load_archviz_rules({})
        p = C.plan({"archviz_rules": rules}, {"samples": 16})
        self.assertEqual(p["samples"], 16)
        self.assertEqual(p["res"], [1920, 1080])
        for s in p["shots"]:
            self.assertTrue(s["id"] and s["from"] and s["seconds"] > 0)
            self.assertIn(s.get("look", "keep"), ("keep", "target"))
        with self.assertRaises(ValueError):
            C.plan({"archviz_rules": {"cinematic": {"shots": []}}})


if __name__ == "__main__":
    unittest.main()
