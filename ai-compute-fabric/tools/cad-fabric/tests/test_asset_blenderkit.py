"""BlenderKit as a third model source (2026-12-10): free models only, render-only licence, cached searches,
name exclusions from data, safe download, fallback to the next fitting model."""
import json
import os
import tempfile
import unittest
from unittest import mock

from cadfabric.arch import dashboard as D
from cadfabric.arch.archviz import asset_search as A, registry as R


def _bk(name, base="b1", lic="royalty_free", free=True, style="realistic", level="finished", faces=5000,
        dims=(1.2, 0.8, 0.75), gltf=True, tags=("table", "dining")):
    return {"name": name, "assetBaseId": base, "id": "v-" + base, "license": lic, "isFree": free, "canDownload": True,
            "tags": list(tags), "category": "table", "thumbnailMiddleUrl": "https://public.blenderkit.com/t.png",
            "dictParameters": {"modelStyle": style, "productionLevel": level, "faceCount": faces,
                               "dimensionX": dims[0], "dimensionY": dims[1], "dimensionZ": dims[2]},
            "files": ([{"fileType": "gltf", "downloadUrl": "https://www.blenderkit.com/api/v1/downloads/x/"}] if gltf else [])}


class _Cache(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.p = mock.patch.object(A, "_index_dir", return_value=self.td.name)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.td.cleanup()


class TestSearchFilters(_Cache):
    def test_only_free_licensed_realistic_light_models_with_gltf(self):
        raw = [_bk("Dining Table Good", "ok"), _bk("Dining Table Paid", "p", free=False), _bk("Dining Table GPL", "g", lic="gpl"),
               _bk("Dining Table Cartoon", "c", style="stylized"), _bk("Dining Table WIP", "w", level="wip"),
               _bk("Dining Table Heavy", "h", faces=2_000_000), _bk("Dining Table NoGltf", "n", gltf=False)]
        with mock.patch.object(A, "_http_json", return_value={"results": raw}):
            rows = A._search_blenderkit(["dining table", "table"], "model_3d", "furniture.dining_table", A.load_rules(), None, False, 40)
        self.assertEqual([r["provider_id"] for r in rows], ["ok"])
        self.assertEqual(rows[0]["dimensions_mm"], [1200, 800, 750])            # metres -> mm
        self.assertEqual(rows[0]["provider"], "blenderkit")

    def test_search_is_cached_one_request_per_term(self):
        calls = []
        with mock.patch.object(A, "_http_json", side_effect=lambda u, **k: calls.append(u) or {"results": [_bk("Dining Table")]}):
            A._search_blenderkit(["dining table"], "model_3d", "", A.load_rules(), None, False, 40)
            A._search_blenderkit(["dining table"], "model_3d", "", A.load_rules(), None, False, 40)
        self.assertEqual(len(calls), 1)
        self.assertIn("is_free%3Atrue", calls[0])

    def test_offline_without_cache_never_calls(self):
        with mock.patch.object(A, "_http_json", side_effect=AssertionError("offline")):
            self.assertEqual(A._search_blenderkit(["sofa"], "model_3d", "", A.load_rules(), None, True, 40), [])

    def test_textures_not_searched(self):
        with mock.patch.object(A, "_http_json", side_effect=AssertionError("no texture search")):
            self.assertEqual(A._search_blenderkit(["wood"], "pbr_texture", "", A.load_rules(), None, False, 40), [])


class TestNameExclusions(unittest.TestCase):
    def test_data_driven_exclusions(self):
        self.assertEqual(A.excluded_by_name("Dirty Toilet", "sanitary.toilet"), "dirty")
        self.assertTrue(A.excluded_by_name("Round Table Set", "furniture.round_table"))
        self.assertTrue(A.excluded_by_name("Dining table with chairs", "furniture.dining_table"))
        self.assertEqual(A.excluded_by_name("One Piece Toilet", "sanitary.toilet"), "")
        self.assertEqual(A.excluded_by_name("Golden Chandelier", "lighting.chandelier"), "")   # 'old' is a word, not a substring
        self.assertEqual(A.excluded_by_name("Chair set", "lighting.chandelier"), "")           # 'set' only excluded for tables

    def test_search_drops_excluded_online_rows_but_keeps_local(self):
        rows = [{"source": "blenderkit", "provider": "blenderkit", "provider_id": "d", "name": "Dirty Toilet", "dimensions_mm": [400, 700, 730],
                 "match": 9, "head": True},
                {"source": "local", "asset_id": "mod_dirty", "name": "Dirty Toilet", "dimensions_mm": [400, 700, 730]}]
        with mock.patch.object(A, "_search_local", return_value=[rows[1]]), \
             mock.patch.object(A, "_search_blenderkit", return_value=[rows[0]]), \
             mock.patch.object(A, "_search_polyhaven", return_value=[]), \
             mock.patch.object(R, "load_approved_registry", return_value={}):
            out = A.search("", category="sanitary.toilet", target_mm=[390, 700, 730])
        self.assertEqual([r["source"] for r in out["results"]], ["local"])


class TestDownloadAndLicence(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.td.cleanup()

    def _item(self, url="https://www.blenderkit.com/api/v1/downloads/x/"):
        return {"asset_id": "mod_bk_t", "provider_id": "b1", "kind": "model_3d", "category": "sanitary.toilet", "bk_gltf_download": url}

    def test_rejects_foreign_hosts_and_non_glb(self):
        with self.assertRaises(ValueError):
            R._sync_one_blenderkit_item(self._item("https://evil.example/x"), self.td.name)
        with mock.patch.object(R, "_http_get_json", return_value={"filePath": "https://evil.example/a.glb"}), self.assertRaises(ValueError):
            R._sync_one_blenderkit_item(self._item(), self.td.name)
        with mock.patch.object(R, "_http_get_json", return_value={"filePath": "https://assets.blendkit.com/a.blend"}), self.assertRaises(ValueError):
            R._sync_one_blenderkit_item(self._item(), self.td.name)

    def test_glb_magic_checked_and_licence_render_only(self):
        def fake_dl(url, dst, **k):
            with open(dst, "wb") as f:
                f.write(self.payload)
            return "sha", len(self.payload)
        with mock.patch.object(R, "_http_get_json", return_value={"filePath": "https://assets.blendkit.com/a/x.glb?verify=1"}), \
             mock.patch.object(R, "_safe_download_file", side_effect=fake_dl):
            self.payload = b"<html>"
            with self.assertRaises(ValueError):
                R._sync_one_blenderkit_item(self._item(), self.td.name)
            self.payload = b"glTF\x02\x00\x00\x00"
            rec = R._sync_one_blenderkit_item(self._item(), self.td.name)
        self.assertTrue(rec["entry_file"].endswith(".glb"))
        self.assertEqual(rec["license"]["review_status"], "APPROVED")
        self.assertTrue(rec["license"]["commercial_render"])
        self.assertFalse(rec["license"]["redistribute_model"])                # terms 5.4: never shipped as a file
        self.assertNotIn("verify", rec["files"]["glb"]["url"])                   # signed query not stored


class TestAutoChooseFallsBack(unittest.TestCase):
    def test_next_fitting_model_when_download_fails(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        res = [{"source": "blenderkit", "provider": "blenderkit", "provider_id": p, "name": p, "importable": True, "match": 9, "head": True,
                "fit": {"fits": True}} for p in ("big", "good")]
        imports, chosen = [], []

        def imp(prov, pid, *a, **k):
            imports.append(pid)
            if pid == "big":
                raise ValueError("Asset exceeds safety limit")
            return {"asset_id": "mod_good"}
        slots = {"fixtures": [{"id": "F1", "sku": "WC", "search_category": "sanitary.toilet", "bbox_mm": [390, 700, 730]}]}
        with mock.patch.object(D, "asset_slots", return_value=slots), \
             mock.patch.object(A, "search", return_value={"results": res, "suggestion": res[0]}), \
             mock.patch.object(A, "import_online", side_effect=imp), \
             mock.patch.object(A, "set_choice", side_effect=lambda pd_, key, by, **k: chosen.append((key, k.get("asset_id")))):
            out = A.auto_choose(td.name, "rev1")
        self.assertEqual(imports, ["big", "good"])
        self.assertEqual(chosen, [("sku:WC", "mod_good")])
        self.assertEqual(out["chosen"][0]["source"], "blenderkit")


class TestShippedConfig(unittest.TestCase):
    def test_blenderkit_after_cc0_and_licence_record(self):
        prov = A.load_rules()["providers"]
        self.assertLess(prov["order"].index("polyhaven"), prov["order"].index("blenderkit"))   # CC0 first
        lic = R.load_asset_catalog_doc()["license_by_provider"]["blenderkit"]
        self.assertFalse(lic["redistribute_model"])
        self.assertIn("public.blenderkit.com", prov["thumbnail_hosts"])


if __name__ == "__main__":
    unittest.main()


class TestCriticDriftFloor(unittest.TestCase):
    def test_same_images_drift_not_significant(self):
        from cadfabric.arch.archviz import qa
        runs = [{"total_score_100": t, "rubric_breakdown": {}} for t in (63.0, 65.0, 69.0)]
        prev = {"median": 72.0, "spread": 6.0}
        with mock.patch.object(qa, "aggregate_critic_panel", wraps=qa.aggregate_critic_panel):
            loose = qa.aggregate_critic_panel(runs, 85.0, prev)
            floor = qa.aggregate_critic_panel(runs, 85.0, prev, min_delta=8)
        self.assertTrue(loose["panel"]["significant"])      # the old rule: measured 12-10 on identical images
        self.assertFalse(floor["panel"]["significant"])

    def test_shipped_floor(self):
        from cadfabric.arch.archviz import director
        self.assertGreaterEqual(director.load_archviz_rules({})["critic"]["min_significant_delta"], 7)


class TestChooseAgainstMeasuredSlot(unittest.TestCase):
    def _proj(self, reps):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        d = os.path.join(td.name, "revisions", "rev1", "archviz", "reports")
        os.makedirs(d)
        with open(os.path.join(d, "qa_report.json"), "w", encoding="utf-8") as f:
            json.dump({"instancing_stats": {"group_replacements": reps}}, f)
        return td.name

    def test_refused_machine_pick_is_redone_against_the_measured_block(self):
        pd = self._proj([{"stands_in_for_sku": "WC", "slot_m": [0.38, 0.6, 0.78], "status": "KEPT_PLACEHOLDER",
                          "reason": "mod_x: footprint 1.21 x slot > 1.1"}])
        os.makedirs(os.path.join(pd, "inputs"))
        with open(os.path.join(pd, "inputs", "asset_choices.json"), "w", encoding="utf-8") as f:
            json.dump({"choices": {"sku:WC": {"by": A.AUTO_BY, "asset_id": "mod_x"}}}, f)
        slots = {"fixtures": [{"id": "F1", "sku": "WC", "search_category": "sanitary.toilet", "bbox_mm": [390, 700, 730]}]}
        targets, calls = [], []
        ok = {"source": "local", "asset_id": "mod_y", "name": "y", "fit": {"fits": True}, "match": 9, "head": True}
        with mock.patch.object(D, "asset_slots", return_value=slots), \
             mock.patch.object(A, "search", side_effect=lambda q, **k: targets.append(k["target_mm"]) or {"results": [ok]}), \
             mock.patch.object(A, "set_choice", side_effect=lambda pd_, key, by, **k: calls.append((key, k.get("clear"), k.get("asset_id")))):
            out = A.auto_choose(pd, "rev1")
        self.assertEqual(targets, [[380, 600, 780]])                     # measured block, not the catalog box
        self.assertEqual(calls, [("sku:WC", True, None), ("sku:WC", None, "mod_y")])
        self.assertEqual(out["redone"][0]["old"], "mod_x")

    def test_person_pick_never_redone(self):
        pd = self._proj([{"stands_in_for_sku": "WC", "slot_m": [0.38, 0.6, 0.78], "status": "KEPT_PLACEHOLDER", "reason": "too big"}])
        os.makedirs(os.path.join(pd, "inputs"))
        with open(os.path.join(pd, "inputs", "asset_choices.json"), "w", encoding="utf-8") as f:
            json.dump({"choices": {"sku:WC": {"by": "KTS An", "asset_id": "mod_x"}}}, f)
        slots = {"fixtures": [{"id": "F1", "sku": "WC", "search_category": "sanitary.toilet", "bbox_mm": [390, 700, 730]}]}
        with mock.patch.object(D, "asset_slots", return_value=slots), \
             mock.patch.object(A, "search", side_effect=AssertionError("kept")), \
             mock.patch.object(A, "set_choice", side_effect=AssertionError("never touched")):
            out = A.auto_choose(pd, "rev1")
        self.assertEqual(out["kept"][0]["by"], "KTS An")


class TestHealthScore(unittest.TestCase):
    QA = {"gates": {"gates": [{"gate": "G01", "status": "PASS"}, {"gate": "G13", "status": "FAIL", "summary": "x"}]},
          "paint_fidelity": [{"zone_id": "WALL", "shot": "01", "status": "WARN"}, {"zone_id": "WOOD", "shot": "01", "status": "PASS"}],
          "scene_g12": {"frame": [{"shot": "01", "class": "road", "share": 0.3, "status": "FAIL"}], "scene_colors": []},
          "photoreal": {"results": [{"shot": "04b", "fallback_to_cycles": True, "issues": ["sig"]}]},
          "asset_gaps": ["people."]}

    def test_fixed_formula_same_input_same_score(self):
        from cadfabric.arch.archviz import health
        fx = [{"id": "W1", "sku": "WC", "name": "WC", "status": "KHỐI_VẼ"}, {"id": "W2", "sku": "WC", "status": "KHỐI_VẼ"},
              {"id": "T1", "sku": "T", "status": "MẪU_THẬT"}]
        a = health.score(self.QA, fx, {})
        self.assertEqual(a, health.score(self.QA, fx, {}))
        self.assertEqual(a["counts"], {"high": 1, "medium": 1, "low": 4})    # gate | road FAIL | wall warn, 04b, gap, WC (one per SKU)
        self.assertEqual(a["score"], 100 - 10 - 4 - 4)
        self.assertIn("= 82", a["formula"])
        self.assertEqual(a["not_checked"], [])

    def test_not_checked_is_listed_not_passed_and_weights_are_data(self):
        from cadfabric.arch.archviz import health
        a = health.score({}, None, {"health_score": {"weights": {"high": 20}}})
        self.assertEqual(a["score"], 100)
        self.assertEqual(len(a["not_checked"]), 5)
        b = health.score(self.QA, [], {"health_score": {"weights": {"high": 20}}})
        self.assertEqual(b["score"], 100 - 20 - 4 - 3)
        c = health.score({"gates": {"gates": [{"gate": "G", "status": "FAIL"}] * 20}}, [], {})
        self.assertEqual(c["score"], 0)                                       # floor
