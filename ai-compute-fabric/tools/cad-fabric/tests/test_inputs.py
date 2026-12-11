"""Project inputs (brief and reference pictures): atomic writes, history/undo, picture checks, stale-matrix flag."""
import os
import tempfile
import time
import unittest

from cadfabric.arch import inputs

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
WEBP = b"RIFF\x00\x00\x00\x00WEBP" + b"\x00" * 32


class Brief(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.pd = self._t.name
        os.makedirs(os.path.join(self.pd, "revisions", "rev1", "reports"))

    def tearDown(self):
        self._t.cleanup()

    def test_save_keeps_the_previous_text_and_undo_restores_it(self):
        inputs.save_brief(self.pd, "bản một")
        self.assertFalse(inputs.state(self.pd)["can_undo"])
        s = inputs.save_brief(self.pd, "bản hai")
        self.assertEqual(s["brief"], "bản hai")
        self.assertTrue(s["can_undo"])
        s = inputs.undo_brief(self.pd)
        self.assertEqual(s["brief"], "bản một")
        s = inputs.undo_brief(self.pd)                       # the undo itself was kept: undoing it goes forward again
        self.assertEqual(s["brief"], "bản hai")

    def test_saving_the_same_text_makes_no_history(self):
        inputs.save_brief(self.pd, "giống nhau")
        inputs.save_brief(self.pd, "giống nhau\r\n".strip())
        self.assertFalse(inputs.state(self.pd)["can_undo"])

    def test_empty_or_huge_brief_is_refused_and_the_file_is_untouched(self):
        inputs.save_brief(self.pd, "giữ lại")
        for bad in ("", "   \n", "x" * (inputs.BRIEF_MAX_CHARS + 1)):
            with self.assertRaises(ValueError):
                inputs.save_brief(self.pd, bad)
        self.assertEqual(inputs.state(self.pd)["brief"], "giữ lại")

    def test_history_is_capped(self):
        for i in range(inputs.HISTORY_KEEP + 8):
            inputs.save_brief(self.pd, "v%d" % i)
        h = os.path.join(self.pd, "inputs", ".history")
        self.assertLessEqual(len([f for f in os.listdir(h) if f.endswith("__brief.txt")]), inputs.HISTORY_KEEP)

    def test_needs_recheck_only_when_the_brief_is_newer_than_the_matrix(self):
        inputs.save_brief(self.pd, "đề")
        self.assertFalse(inputs.state(self.pd)["needs_recheck"])              # no matrix yet: nothing to be stale
        mp = os.path.join(self.pd, "revisions", "rev1", inputs.MATRIX)
        open(mp, "w").write("{}")
        os.utime(mp, (time.time() + 100, time.time() + 100))
        self.assertFalse(inputs.state(self.pd)["needs_recheck"])
        os.utime(mp, (time.time() - 500, time.time() - 500))
        self.assertTrue(inputs.state(self.pd)["needs_recheck"])


    def test_undo_brings_back_the_old_text_and_its_old_time_so_no_recheck_is_asked(self):
        inputs.save_brief(self.pd, "đề cũ")
        bp = os.path.join(self.pd, "inputs", "brief.txt")
        os.utime(bp, (time.time() - 1000, time.time() - 1000))
        mp = os.path.join(self.pd, "revisions", "rev1", inputs.MATRIX)
        open(mp, "w").write("{}")                                              # matrix made after the old text
        os.utime(mp, (time.time() - 500, time.time() - 500))
        inputs.save_brief(self.pd, "đề mới")
        self.assertTrue(inputs.state(self.pd)["needs_recheck"])
        s = inputs.undo_brief(self.pd)
        self.assertEqual(s["brief"], "đề cũ")
        self.assertFalse(s["needs_recheck"])


class Images(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.pd = self._t.name

    def tearDown(self):
        self._t.cleanup()

    def test_accepts_real_images_and_names_them_by_content(self):
        for data, ext in ((PNG, ".png"), (JPG, ".jpg"), (WEBP, ".webp")):
            s = inputs.save_image(self.pd, "../../etc/mat tien.exe", data)
            self.assertTrue(any(i["name"].endswith(ext) for i in s["images"]), ext)
        names = [i["name"] for i in inputs.state(self.pd)["images"]]
        self.assertTrue(all("/" not in n and ".." not in n and " " not in n for n in names))

    def test_rejects_fake_or_large_images(self):
        with self.assertRaises(ValueError):
            inputs.save_image(self.pd, "x.jpg", b"<html>not an image</html>")
        with self.assertRaises(ValueError):
            inputs.save_image(self.pd, "big.png", PNG + b"\x00" * inputs.IMAGE_MAX_BYTES)

    def test_replacing_an_image_keeps_the_old_one(self):
        inputs.save_image(self.pd, "mau.png", PNG)
        inputs.save_image(self.pd, "mau.png", PNG + b"1")
        h = os.path.join(self.pd, "inputs", ".history")
        self.assertEqual(len([f for f in os.listdir(h) if f.endswith("__mau.png")]), 1)

    def test_image_bytes_only_serves_images_inside_inputs(self):
        inputs.save_image(self.pd, "mau.png", PNG)
        data, ct = inputs.image_bytes(self.pd, "mau.png")
        self.assertEqual(ct, "image/png")
        for bad in ("../x.png", "brief.txt", "nope.png", ""):
            with self.assertRaises(ValueError):
                inputs.image_bytes(self.pd, bad)


if __name__ == "__main__":
    unittest.main()
