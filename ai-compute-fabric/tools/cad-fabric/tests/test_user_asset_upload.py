"""The user's own 3D model goes into the collection through the web API: validated, licensed, quarantined when the licence is unknown, never approved by the machine."""
import base64, os, shutil, tempfile, unittest

from cadfabric import web_arch

def _box_obj(x, y, z):
    v = [(0, 0, 0), (x, 0, 0), (x, y, 0), (0, y, 0), (0, 0, z), (x, 0, z), (x, y, z), (0, y, z)]
    f = ["1 2 3 4", "5 8 7 6", "1 5 6 2", "2 6 7 3", "3 7 8 4", "5 1 4 8"]
    return ("o box\n" + "".join("v %s %s %s\n" % p for p in v) + "".join("f %s\n" % q for q in f)).encode()


CUBE_OBJ = _box_obj(0.45, 0.52, 0.82)      # metres, same proportions as the declared 450x520x820 mm


class Sess:
    local = True

    def __init__(self, d):
        self.cfg = {"data_dir": d}


def _blender():
    try:
        from cadfabric.arch.engine import _resolve_blender
        return bool(_resolve_blender())
    except Exception:  # noqa: BLE001
        return False


def _body(**kw):
    b = {"filename": "hop.obj", "data_b64": base64.b64encode(CUBE_OBJ).decode(), "category": "furniture.storage", "license_id": "STUDIO_OWNED",
         "phys_size_mm": "450x520x820", "mount_type": "floor", "by": "Nguyễn A"}
    b.update(kw)
    return b


class Upload(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.s = Sess(self.d)

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_rejects_bad_input_before_any_work(self):
        self.assertEqual(web_arch.assets_upload(self.s, "", _body(filename="bad$name.obj"))[0], 400)
        self.assertEqual(web_arch.assets_upload(self.s, "", _body(filename="a.exe"))[0], 400)
        self.assertEqual(web_arch.assets_upload(self.s, "", _body(data_b64="!!!"))[0], 400)
        self.assertEqual(web_arch.assets_upload(self.s, "", _body(data_b64=""))[0], 400)
        self.assertEqual(web_arch.assets_upload(self.s, "", _body(phys_size_mm="450x520"))[0], 400)
        self.assertEqual(web_arch.assets_upload(self.s, "", _body(phys_size_mm="0x1x1"))[0], 400)
        big = base64.b64encode(b"0" * (web_arch.UPLOAD_MAX_BYTES + 1)).decode()
        self.assertEqual(web_arch.assets_upload(self.s, "", _body(data_b64=big))[0], 400)

    def test_remote_session_refused(self):
        s = Sess(self.d)
        s.local = False
        self.assertEqual(web_arch.assets_upload(s, "", _body())[0], 403)
        self.assertEqual(web_arch.assets_approve(s, "", {"asset_id": "x", "by": "A"})[0], 403)

    def test_attribution_licence_needs_a_source(self):
        code, r = web_arch.assets_upload(self.s, "", _body(license_id="CC-BY-4.0", source_note=""))
        self.assertEqual(code, 400)
        self.assertIn("ghi công", r["error"])

    @unittest.skipUnless(_blender(), "needs Blender")
    def test_upload_real_size_then_named_approval(self):
        code, r = web_arch.assets_upload(self.s, "", _body())
        self.assertEqual(code, 200, r)
        self.assertEqual(r["review_status"], "PENDING_REVIEW")                 # the machine never approves
        self.assertEqual([round(v) for v in r["dimensions_mm"]], [450, 520, 820])
        c2, r2 = web_arch.assets_approve(self.s, "", {"asset_id": r["asset_id"], "by": ""})
        self.assertEqual(c2, 400)                                              # a name is required
        c3, r3 = web_arch.assets_approve(self.s, "", {"asset_id": r["asset_id"], "by": "Nguyễn A"})
        self.assertEqual((c3, r3["review_status"]), (200, "APPROVED"))
        from cadfabric.arch.archviz import library
        row = [a for a in library.list_library(self.s.cfg)["assets"] if a["asset_id"] == r["asset_id"]][0]
        self.assertEqual((row["status"], row["provider"]), ("APPROVED", "local_studio_vault"))

    @unittest.skipUnless(_blender(), "needs Blender")
    def test_declared_size_that_would_distort_the_model_is_refused(self):
        code, r = web_arch.assets_upload(self.s, "", _body(phys_size_mm="2000x500x500"))
        self.assertEqual(code, 400)
        self.assertIn("không scale méo", r["error"])

    @unittest.skipUnless(_blender(), "needs Blender")
    def test_unknown_licence_is_quarantined_and_cannot_be_approved(self):
        code, r = web_arch.assets_upload(self.s, "", _body(license_id="WHATEVER"))
        self.assertEqual((code, r["review_status"]), (200, "QUARANTINED"))
        c2, r2 = web_arch.assets_approve(self.s, "", {"asset_id": r["asset_id"], "by": "Nguyễn A"})
        self.assertEqual(c2, 400)


@unittest.skipUnless(_blender(), "needs Blender")
class UsedInScene(unittest.TestCase):
    """The office's own model reaches the rendered scene only after a named person approves the licence AND a named person assigns it to a SKU."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.pd = tempfile.mkdtemp()
        self.s = Sess(self.d)

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)
        shutil.rmtree(self.pd, ignore_errors=True)

    def _manifest(self, spec, choices=None):
        from cadfabric.arch.archviz import director, registry
        reg = registry.load_approved_registry(self.s.cfg, allow_redistribution_only=False)
        return director.compose_archviz_scene_manifest(spec, reg, seed=1, choices=choices), reg

    def test_pending_is_ignored_approved_is_found_and_chosen_is_used(self):
        from cadfabric.arch import nl_planner as N
        from cadfabric.arch.archviz import asset_search
        spec = N.compile_building_program_to_spec({"building_type": "mini_hotel", "name": "h", "width_mm": 10000, "depth_mm": 26000, "floors": 4}, project_id="T")
        code, r = web_arch.assets_upload(self.s, "", _body(filename="giuong.obj", category="furniture.bed", phys_size_mm="1800x2000x600",
                                                           data_b64=base64.b64encode(_box_obj(1.8, 2.0, 0.6)).decode()))
        self.assertEqual(code, 200, r)
        aid = r["asset_id"]
        sku = "FURN-BED-DOUBLE-1800"
        with self.assertRaises(ValueError):                                             # not approved yet: cannot even be chosen
            asset_search.set_choice(self.pd, "sku:" + sku, "Nguyễn A", asset_id=aid, cfg=self.s.cfg)
        m, reg = self._manifest(spec)
        self.assertNotIn(aid, reg)
        self.assertNotIn(aid, m["used_asset_ids"])
        self.assertEqual(web_arch.assets_approve(self.s, "", {"asset_id": aid, "by": "Nguyễn A"})[0], 200)
        m, reg = self._manifest(spec)
        self.assertIn(aid, reg)
        self.assertNotIn(aid, m["used_asset_ids"])                                        # approved but nobody assigned it: not silently used
        found = asset_search.search("", kind="model_3d", category="furniture.bed", online=False, cfg=self.s.cfg)
        self.assertIn(aid, [x.get("asset_id") for x in (found.get("results") if isinstance(found, dict) else found)])
        asset_search.set_choice(self.pd, "sku:" + sku, "Nguyễn A", asset_id=aid, cfg=self.s.cfg)
        m, _ = self._manifest(spec, asset_search.load_choices(self.pd))
        self.assertIn(aid, m["used_asset_ids"])
        beds = [c for c in m["applied_choices"] if c["action"] == "stand_in" and c["asset_id"] == aid]
        self.assertEqual(len(beds), len([f for f in spec["fixtures"] if f["sku"] == sku]))
        self.assertTrue(all(c["by"] == "Nguyễn A" for c in beds))


if __name__ == "__main__":
    unittest.main()
