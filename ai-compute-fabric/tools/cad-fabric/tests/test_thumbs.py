"""Preview pictures for catalog items that have no model file (arch/thumbs.py + catalog/thumb_shapes.json)."""
import json
import os
import re
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from unittest import mock

from cadfabric.arch import furnish, lib_store, thumbs


class TestThumbs(unittest.TestCase):
    def test_product_code_wins_over_words_in_the_name(self):
        k = {"id": "KIT-STEAMER-COUNTER-2200", "name": "Quầy bếp Inox + Chậu rửa đôi (chậu, bàn)", "bbox_mm": [2200, 750, 850], "category": "kitchen"}
        self.assertEqual(thumbs.pick(k)["id"], "kitchen")
        self.assertEqual(thumbs.pick({"id": "TILE-WC-ANTISLIP-300x300", "name": "Gạch lát sàn WC", "category": "tile"})["id"], "tile")
        self.assertEqual(thumbs.pick({"id": "ZZ-UNKNOWN-1", "name": "gì đó"})["id"], "box")

    def test_every_catalog_item_gets_a_valid_svg_with_a_shape_of_its_kind(self):
        cat = furnish._items()
        for sku, it in cat.items():
            root = ET.fromstring(thumbs.svg(dict(it, id=sku)))                       # well-formed XML
            self.assertTrue(root.tag.endswith("svg"), sku)
            self.assertGreaterEqual(len(root.findall(".//{http://www.w3.org/2000/svg}polygon")), 3, sku)
        kinds = {sku: thumbs.pick(dict(it, id=sku))["id"] for sku, it in cat.items()}
        self.assertEqual(kinds["FURN-BED-DOUBLE-1800"], "bed")
        self.assertEqual(kinds["FURN-TV-55"], "tv")
        self.assertEqual(kinds["SAN-TOILET-1PC-305"], "toilet")
        self.assertNotIn("box", [v for k, v in kinds.items() if not k.startswith(("ZZ",))], "an item fell back to the plain box")

    def test_picture_keeps_the_real_proportions(self):
        def extent(item):
            pts = [tuple(map(float, m)) for m in re.findall(r"([\d.]+),([\d.]+)", thumbs.svg(item))]
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            return max(xs) - min(xs), max(ys) - min(ys)
        long_ = extent({"id": "FURN-OFFICE-DESK-X", "bbox_mm": [3000, 600, 750]})
        deep = extent({"id": "FURN-OFFICE-DESK-X", "bbox_mm": [600, 3000, 750]})
        self.assertAlmostEqual(long_[0], deep[0], delta=3)                 # mirrored view: same width on screen
        tall = extent({"id": "FURN-WARDROBE-X", "bbox_mm": [600, 600, 2700]})
        low = extent({"id": "FURN-WARDROBE-X", "bbox_mm": [600, 600, 700]})
        self.assertGreater(tall[1] / tall[0], low[1] / low[0] * 1.5)         # taller item -> taller picture

    def test_picture_always_fits_the_canvas(self):
        for bb in ([600, 600, 2700], [3000, 500, 400], [2200, 2300, 2800]):
            pts = [tuple(map(float, m)) for m in re.findall(r"([\d.]+),([\d.]+)", thumbs.svg({"id": "FURN-WARDROBE-X", "bbox_mm": bb}))]
            self.assertTrue(all(0 <= x <= thumbs.W and 0 <= y <= thumbs.H for x, y in pts), bb)

    def test_colours_from_data_are_checked_and_office_shapes_come_first(self):
        od = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(od, ignore_errors=True))
        json.dump({"shapes": [{"id": "mine", "id_match": ["furn-bed"], "parts": [[0, 0, 0, 1, 1, 1, "red\" onload=\"x"]]}]}, open(os.path.join(od, "thumb_shapes.json"), "w"))
        with mock.patch.object(lib_store, "office_dir", return_value=od):
            it = {"id": "FURN-BED-DOUBLE-1800", "bbox_mm": [1800, 2000, 900]}
            self.assertEqual(thumbs.pick(it)["id"], "mine")
            out = thumbs.svg(it)
        self.assertNotIn("onload", out)
        self.assertIn("#b8bfc7", out.replace("#b8", "#b8"))                  # bad colour replaced by the default grey (shaded variants differ)

    def test_cards_carry_the_picture_address(self):
        cat = furnish._items()
        c = furnish._card("FURN-BED-DOUBLE-1800", cat)
        self.assertEqual(c["thumb"], "/api/arch/furnish/thumb?sku=FURN-BED-DOUBLE-1800")


class TestThumbEndpoint(unittest.TestCase):
    def test_serves_svg_and_refuses_odd_or_unknown_codes(self):
        from cadfabric import web_arch
        code, body, ct = web_arch.furnish_thumb(None, "", {"sku": ["FURN-BED-DOUBLE-1800"]})
        self.assertEqual((code, ct), (200, "image/svg+xml"))
        self.assertTrue(body.startswith(b"<svg"))
        for bad in ("../../etc/passwd", "NO-SUCH-ITEM", "", "a b"):
            self.assertEqual(web_arch.furnish_thumb(None, "", {"sku": [bad]})[0], 404, bad)

    def test_guests_of_the_editor_may_load_it(self):
        from cadfabric.arch import access
        self.assertIn("/api/arch/furnish/thumb", access.GUEST_GET)


if __name__ == "__main__":
    unittest.main()


class TestParts3d(unittest.TestCase):
    def test_parts_for_the_3d_preview_follow_the_same_shape_as_the_picture(self):
        from cadfabric.arch import thumbs, furnish
        sofa = {"id": "FURN-SOFA-LIVING-SET", "sku": "FURN-SOFA-LIVING-SET", "name": "Bộ sofa", "category": "furniture_loose", "bbox_mm": [2600, 1650, 820]}
        parts = thumbs.parts3d(sofa)
        self.assertGreaterEqual(len(parts), 3)
        for p in parts:
            self.assertEqual(len(p), 7)
            self.assertTrue(all(0 <= v <= 1.0001 for v in p[:6]) and p[0] < p[3] and p[1] < p[4] and p[2] < p[5], p)
            self.assertRegex(p[6], r"^#[0-9a-fA-F]{6}$")
        self.assertEqual(furnish._shape3d(sofa), parts)                      # the catalog card carries them
