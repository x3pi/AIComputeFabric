"""The user's asset collection (tools page): list, filter, take out / restore (never deleting files), and the web handlers
around search/download (local-only, validated, one download at a time). Temp data dir, no network."""
import json
import os
import tempfile
import threading
import unittest
from unittest import mock

from cadfabric import web_arch
from cadfabric.arch.archviz import library, registry


def _rec(cdir, aid, kind="model_3d", category="furniture.stool", status="APPROVED", dims=(400, 400, 450), provider="polyhaven"):
    d = os.path.join(cdir, aid)
    os.makedirs(d, exist_ok=True)
    entry = os.path.join(d, "model.glb")
    with open(entry, "wb") as f:
        f.write(b"x" * 2048)
    conn = registry.init_registry_db(cdir)
    registry.upsert_record(conn, {
        "asset_id": aid, "revision": 1, "provider": provider, "provider_id": aid + "_pid", "kind": kind, "category": category,
        "tags": ["stool", "wood"], "local_dir": d, "entry_file": entry, "files": {}, "sha256": "0" * 64,
        "license": {"id": "CC0-1.0", "commercial_render": True, "redistribute_model": True, "review_status": status},
        "retrieved_at": "2026-12-12T00:00:00Z", "meta": {"dimensions_mm": list(dims), "source_name": "Ghế đẩu gỗ " + aid}})
    conn.close()


class TestLibrary(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.cfg = {"data_dir": self.td.name}
        self.cdir = registry.archviz_cache_dir(self.cfg)

    def tearDown(self):
        self.td.cleanup()

    def test_empty_collection_is_not_an_error(self):
        r = library.list_library(self.cfg)
        self.assertEqual((r["assets"], r["bytes"]), ([], 0))

    def test_list_filters_by_kind_text_and_accents(self):
        _rec(self.cdir, "mod_stool_a")
        _rec(self.cdir, "pbr_wood_a", kind="pbr_texture", category="material", dims=(0, 0, 0))
        self.assertEqual({a["asset_id"] for a in library.list_library(self.cfg)["assets"]}, {"mod_stool_a", "pbr_wood_a"})
        self.assertEqual([a["asset_id"] for a in library.list_library(self.cfg, kind="pbr_texture")["assets"]], ["pbr_wood_a"])
        hit = library.list_library(self.cfg, q="ghe dau")["assets"]                       # no accents typed, accents stored
        self.assertTrue(hit and all("Ghế đẩu" in a["name"] for a in hit))
        self.assertEqual(library.list_library(self.cfg, q="khong co")["assets"], [])
        r = library.list_library(self.cfg)
        self.assertEqual(r["counts"], {"model_3d": 1, "pbr_texture": 1})
        self.assertGreaterEqual(r["bytes"], 4096)

    def test_remove_hides_from_designs_keeps_files_and_restore_brings_it_back(self):
        _rec(self.cdir, "mod_stool_a")
        entry = os.path.join(self.cdir, "mod_stool_a", "model.glb")
        res = library.set_status("mod_stool_a", "REMOVED", "An", self.cfg)
        self.assertEqual((res["was"], res["status"]), ("APPROVED", "REMOVED"))
        self.assertNotIn("mod_stool_a", registry.load_approved_registry(self.cfg, allow_redistribution_only=False))   # designs no longer see it
        self.assertTrue(os.path.isfile(entry))                                                                         # nothing deleted
        self.assertEqual(library.list_library(self.cfg, status="APPROVED")["assets"], [])
        self.assertEqual(len(library.list_library(self.cfg, status="REMOVED")["assets"]), 1)
        library.set_status("mod_stool_a", "APPROVED", "An", self.cfg)
        self.assertIn("mod_stool_a", registry.load_approved_registry(self.cfg, allow_redistribution_only=False))
        with open(os.path.join(self.cdir, "asset_events.jsonl"), encoding="utf-8") as fh:
            events = [json.loads(x) for x in fh]
        self.assertEqual([(e["from"], e["to"], e["by"]) for e in events], [("APPROVED", "REMOVED", "An"), ("REMOVED", "APPROVED", "An")])

    def test_status_change_is_validated(self):
        _rec(self.cdir, "mod_stool_a")
        _rec(self.cdir, "mod_pending", status="PENDING_LICENSE_REVIEW")
        for bad in (("mod_stool_a", "DELETED", "An"), ("mod_stool_a", "REMOVED", " "), ("../etc", "REMOVED", "An"), ("mod_missing", "REMOVED", "An"),
                    ("mod_pending", "APPROVED", "An")):                       # a licence still under review is not approved from here
            with self.assertRaises(ValueError, msg=str(bad)):
                library.set_status(*bad, cfg=self.cfg)
        self.assertEqual(library.list_library(self.cfg, status="APPROVED")["assets"][0]["asset_id"], "mod_stool_a")

    def test_categories_come_from_the_rules_data(self):
        cats = library.categories()
        self.assertIn("furniture.dining_table", cats)
        self.assertTrue(all(not c.startswith("_") for c in cats))


class TestHandlers(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.sess = mock.Mock(local=True, cfg={"data_dir": self.td.name})
        _rec(registry.archviz_cache_dir(self.sess.cfg), "mod_stool_a")

    def tearDown(self):
        self.td.cleanup()

    def test_local_only(self):
        s = mock.Mock(local=False, cfg=self.sess.cfg)
        self.assertEqual(web_arch.library_state(s, "", {})[0], 403)
        self.assertEqual(web_arch.library_set(s, "", {"asset_id": "mod_stool_a", "status": "REMOVED", "by": "An"})[0], 403)

    def test_state_returns_thumb_proxy_categories_and_validates_query(self):
        code, d = web_arch.library_state(self.sess, "", {})
        self.assertEqual(code, 200)
        self.assertEqual(d["assets"][0]["asset_id"], "mod_stool_a")
        self.assertIn("furniture.stool", d["categories"])
        self.assertEqual(web_arch.library_state(self.sess, "", {"kind": ["x"]})[0], 400)
        self.assertEqual(web_arch.library_state(self.sess, "", {"status": ["x"]})[0], 400)

    def test_set_status_roundtrip_and_errors(self):
        self.assertEqual(web_arch.library_set(self.sess, "", {"asset_id": "mod_stool_a", "status": "REMOVED", "by": "An"})[0], 200)
        self.assertEqual(web_arch.library_set(self.sess, "", {"asset_id": "mod_stool_a", "status": "REMOVED", "by": ""})[0], 400)

    def test_only_one_download_at_a_time(self):
        started, release = threading.Event(), threading.Event()

        def slow(*a, **k):
            started.set()
            release.wait(5)
            return {"asset_id": "x"}
        body = {"provider": "polyhaven", "provider_id": "x", "kind": "model_3d", "category": "furniture.stool", "by": "An"}
        with mock.patch("cadfabric.arch.archviz.asset_search.import_online", side_effect=slow):
            t = threading.Thread(target=lambda: web_arch.assets_import(self.sess, "", body))
            t.start()
            self.assertTrue(started.wait(5))
            self.assertEqual(web_arch.assets_import(self.sess, "", body)[0], 409)      # second request is refused, not queued silently
            release.set()
            t.join(5)
            self.assertEqual(web_arch.assets_import(self.sess, "", body)[0], 200)      # the lock was released

    def test_import_refuses_bad_input_without_touching_the_network(self):
        code, d = web_arch.assets_import(self.sess, "", {"provider": "polyhaven", "provider_id": "../x", "kind": "model_3d", "category": "furniture.stool", "by": "An"})
        self.assertEqual(code, 400)
        code, d = web_arch.assets_import(self.sess, "", {"provider": "polyhaven", "provider_id": "ok_id", "kind": "model_3d", "category": "furniture.stool", "by": ""})
        self.assertEqual(code, 400)


if __name__ == "__main__":
    unittest.main()
