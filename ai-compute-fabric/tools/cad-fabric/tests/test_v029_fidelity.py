"""v0.29: scene rules as data, G11 fidelity gate (paint chroma + placeholder leak), critic reference photos,
asset vault (licence policy, PBR slots, render-only), ambientCG adapter, loggia door rule."""
import io
import json
import os
import tempfile
import unittest
import zipfile
from unittest import mock

from PIL import Image

from cadfabric.arch import lib_store
from cadfabric.arch.archviz import director, qa, registry, vault


class SceneRulesTest(unittest.TestCase):
    def test_layers_office_then_spec(self):
        with tempfile.TemporaryDirectory() as od:
            with open(os.path.join(od, "scene_build_rules.json"), "w") as f:
                json.dump({"glass": {"by_storey": {"upper": "reflective_upper"}}}, f)
            r = lib_store.load_scene_build_rules(company_dir=od, spec={"scene_overrides": {"context": {"reflection_trees": {"enabled": True}}}})
        self.assertEqual(r["glass"]["by_storey"]["upper"], "reflective_upper")
        self.assertEqual(r["glass"]["by_storey"]["ground"], "clear")  # untouched base key survives the merge
        self.assertTrue(r["context"]["reflection_trees"]["enabled"])
        self.assertFalse(r["context"]["adjacent_buildings"]["enabled"])  # base default off (2026-12-08 decision)
        self.assertGreaterEqual(r["context"]["ground_extent_m"], 30)  # street runs past the camera frustum

    def test_base_defaults_no_fake_trees(self):
        r = lib_store.load_scene_build_rules(company_dir=tempfile.mkdtemp())
        self.assertFalse(r["context"]["reflection_trees"]["enabled"])
        self.assertEqual(r["indoor_planters"]["mode"], "pot_only")
        self.assertIn("vegetation", set(r["placeholders"]["material_categories"].values()))


class LightingRulesDataTest(unittest.TestCase):
    KNOWN = {"world", "hdri_str", "sun_e", "sun_rot", "sun_col", "int_mult", "exp", "view_transform", "look", "sky_sun_elevation_deg",
             "sky_sun_rotation_deg", "sky_tint_hex", "hdri_rotation_deg", "emission_mult", "sky_gradient", "preset_lights", "_decision", "camera_background"}

    def test_presets_use_known_keys_and_values(self):
        r = director.load_archviz_rules({})
        pres = r["lighting"]["presets"]
        for name, p in pres.items():
            if name.startswith("_"):
                continue
            self.assertLessEqual({k for k in p if not k.startswith("_")} - self.KNOWN - {"base"}, set(), name)
            if p.get("base"):
                self.assertIn(p["base"], pres, name)
            self.assertIn(p.get("world", "hdri"), ("hdri", "sky", "gradient"), name)
            if p.get("world") == "gradient":
                self.assertTrue(p.get("sky_gradient"), name)
        self.assertEqual(pres["daylight"]["view_transform"], "Khronos PBR Neutral")

    def test_spec_override_reaches_lighting(self):
        r = director.load_archviz_rules({"archviz_overrides": {"lighting": {"presets": {"daylight": {"exp": 1.0}}}}})
        self.assertEqual(r["lighting"]["presets"]["daylight"]["exp"], 1.0)
        self.assertEqual(r["lighting"]["presets"]["daylight"]["view_transform"], "Khronos PBR Neutral")


class LoggiaDoorRuleTest(unittest.TestCase):
    def test_height_from_rules_and_office_override(self):
        from cadfabric.arch import nl_planner
        with mock.patch.dict(os.environ, {"CADFABRIC_OFFICE_DIR": tempfile.mkdtemp()}):
            self.assertEqual(nl_planner._loggia_door_height(3600), 3240)
            self.assertEqual(nl_planner._loggia_door_height(4500), 3400)   # capped by max height rule
            self.assertEqual(nl_planner._loggia_door_height(2300), 2100)   # never below a usable door
            od = os.environ["CADFABRIC_OFFICE_DIR"]
            with open(os.path.join(od, "design_rules.json"), "w") as f:
                json.dump({"rules": {"loggia_door_head_gap_mm": 600}}, f)
            self.assertEqual(nl_planner._loggia_door_height(3600), 3000)


def _img(path, color, size=(100, 50)):
    Image.new("RGB", size, color).save(path)


class PaintFidelityTest(unittest.TestCase):
    PC = {"min_samples": 4, "delta_c_warn": 6.0, "delta_c_fail": 12.0}

    def test_lab_reference_values(self):
        L, a, b = qa._srgb_to_lab((255, 255, 255))
        self.assertAlmostEqual(L, 100.0, delta=0.05)
        self.assertAlmostEqual(a, 0.0, delta=0.05)
        L, a, b = qa._srgb_to_lab((255, 0, 0))
        self.assertAlmostEqual(L, 53.24, delta=0.1)
        self.assertAlmostEqual(a, 80.09, delta=0.2)
        self.assertAlmostEqual(b, 67.20, delta=0.2)

    def test_mask_points_only_and_status(self):
        with tempfile.TemporaryDirectory() as d:
            im = Image.new("RGB", (100, 50), (40, 90, 200))      # blue everywhere ...
            for x in range(0, 50):
                for y in range(50):
                    im.putpixel((x, y), (247, 236, 214))      # ... except the painted left half (#F7ECD6)
            im.save(os.path.join(d, "01_facade.png"))
            left = [[0.1, 0.5], [0.2, 0.2], [0.3, 0.8], [0.45, 0.5]]
            right = [[0.6, 0.5], [0.7, 0.2], [0.8, 0.8], [0.9, 0.5]]
            ok = qa.measure_paint_fidelity({"01_facade.png": [{"zone_id": "Z", "albedo_hex": "#F7ECD6", "points_uv": left}]}, d, self.PC)[0]
            self.assertEqual(ok["status"], "PASS")
            self.assertLess(ok["delta_c"], 0.5)
            bad = qa.measure_paint_fidelity({"01_facade.png": [{"zone_id": "Z", "albedo_hex": "#F7ECD6", "points_uv": right}]}, d, self.PC)[0]
            self.assertEqual(bad["status"], "FAIL")
            few = qa.measure_paint_fidelity({"01_facade.png": [{"zone_id": "Z", "albedo_hex": "#F7ECD6", "points_uv": left[:3]}]}, d, self.PC)[0]
            self.assertEqual(few["status"], "UNKNOWN")

    def test_lighting_only_change_is_not_a_colour_error(self):
        # Same hue/chroma family, darker (shade): ΔC small, ΔL large -> not FAIL (L* depends on light).
        with tempfile.TemporaryDirectory() as d:
            _img(os.path.join(d, "01_f.png"), (200, 191, 173))
            r = qa.measure_paint_fidelity({"01_f.png": [{"zone_id": "Z", "albedo_hex": "#F7ECD6", "points_uv": [[0.5, 0.5]] * 5}]}, d, self.PC)[0]
            self.assertNotEqual(r["status"], "FAIL")
            self.assertLess(r["delta_l"], -10)

    def test_default_thresholds_when_rules_omit_them(self):
        with tempfile.TemporaryDirectory() as d:
            _img(os.path.join(d, "01_f.png"), (200, 220, 255))  # bluish vs cream: far beyond the default fail threshold
            r = qa.measure_paint_fidelity({"01_f.png": [{"zone_id": "Z", "albedo_hex": "#F7ECD6", "points_uv": [[0.5, 0.5]] * 50}]}, d, {})[0]
            self.assertEqual(r["status"], "FAIL", r)
            self.assertLess(r["delta_c"], 60)

    def test_evidence_overlay_written(self):
        with tempfile.TemporaryDirectory() as d:
            _img(os.path.join(d, "01_f.png"), (247, 236, 214))
            ev = os.path.join(d, "ev")
            r = qa.measure_paint_fidelity({"01_f.png": [{"zone_id": "Z", "albedo_hex": "#F7ECD6", "points_uv": [[0.5, 0.5]] * 5}]}, d,
                                          dict(self.PC, evidence_dir=ev))[0]
            self.assertTrue(os.path.isfile(r["evidence_png"]))
            px = Image.open(r["evidence_png"]).convert("RGB").getpixel((50 + 3, 25))
            self.assertGreater(px[0], 200)
            self.assertLess(px[1], 120)  # magenta ring drawn on the sampled point

    def test_warn_band(self):
        with tempfile.TemporaryDirectory() as d:
            _img(os.path.join(d, "01_f.png"), (247, 230, 196))  # noticeably yellower than #F7ECD6
            r = qa.measure_paint_fidelity({"01_f.png": [{"zone_id": "Z", "albedo_hex": "#F7ECD6", "points_uv": [[0.5, 0.5]] * 5}]}, d, self.PC)[0]
            self.assertEqual(r["status"], "WARN", r)


class G11GateTest(unittest.TestCase):
    RULES = {"fidelity": {"leak_fail_categories": ["vegetation", "people"]}}
    PASS_ROW = [{"status": "PASS", "delta_c": 2.0, "zone_id": "Z", "shot": "01"}]

    def test_pass(self):
        g = qa.evaluate_g11_fidelity({"placeholders": {"leak_by_category": {}}}, self.PASS_ROW, self.RULES)
        self.assertEqual(g["status"], "PASS")

    def test_leak_fails_even_with_good_paint(self):
        g = qa.evaluate_g11_fidelity({"placeholders": {"leak_by_category": {"vegetation": 3}}}, self.PASS_ROW, self.RULES)
        self.assertEqual(g["status"], "FAIL")
        self.assertTrue(any(i.startswith("placeholder_leak:vegetation") for i in g["issues"]))

    def test_leak_of_non_fail_category_ignored(self):
        g = qa.evaluate_g11_fidelity({"placeholders": {"leak_by_category": {"decor": 2}}}, self.PASS_ROW, self.RULES)
        self.assertEqual(g["status"], "PASS")

    def test_paint_fail(self):
        rows = [{"status": "FAIL", "delta_c": 20.0, "zone_id": "Z", "shot": "01", "mean_hex": "#888888", "albedo_hex": "#F7ECD6"}]
        g = qa.evaluate_g11_fidelity({"placeholders": {"leak_by_category": {}}}, rows, self.RULES)
        self.assertEqual(g["status"], "FAIL")
        self.assertTrue(g["issues"][0].startswith("paint_chroma:"))

    def test_missing_evidence_is_unknown_not_pass(self):
        self.assertEqual(qa.evaluate_g11_fidelity({}, self.PASS_ROW, self.RULES)["status"], "UNKNOWN")
        self.assertEqual(qa.evaluate_g11_fidelity({"placeholders": {"leak_by_category": {}}}, [], self.RULES)["status"], "UNKNOWN")
        self.assertEqual(qa.evaluate_g11_fidelity({"placeholders": {"leak_by_category": {}}}, [{"status": "UNKNOWN"}], self.RULES)["status"], "UNKNOWN")

    def test_append_gate_counts(self):
        base = {"gates": [{"gate": "G01", "status": "PASS"}, {"gate": "G02", "status": "UNKNOWN"}]}
        out = qa.append_gate(base, {"gate": "G11", "status": "FAIL"})
        self.assertEqual((out["passed"], out["failed"], out["unknown"], out["total"], out["all_ok"]), (1, 1, 1, 3, False))


class DirectorDataTest(unittest.TestCase):
    REG = {
        "big_shrub": {"kind": "model_3d", "category": "vegetation.shrub", "entry_file": "/x/a.glb", "revision": 1, "provider": "p", "meta": {"dimensions_mm": [2500, 300, 400]}},
        "pot": {"kind": "model_3d", "category": "vegetation.indoor_pot", "entry_file": "/x/b.glb", "revision": 1, "provider": "p", "meta": {"dimensions_mm": [600, 600, 1300]}},
        "no_dims": {"kind": "model_3d", "category": "vegetation.tree", "entry_file": "/x/c.glb", "meta": {}},
        "chair": {"kind": "model_3d", "category": "furniture.dining_chair", "entry_file": "/x/d.glb", "meta": {"dimensions_mm": [500, 500, 900]}},
    }

    def test_placeholder_candidates_by_rule_category_largest_first(self):
        c = director.placeholder_candidates(self.REG, {"placeholders": {"by_category": {"vegetation": {"asset_category_prefix": "vegetation."}}}})
        self.assertEqual([x["asset_id"] for x in c["vegetation"]], ["big_shrub", "pot"])

    def test_material_mapping_category_entries(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "t_Color.jpg"), "wb") as f:
                f.write(b"x")
            reg = {"acg_tile": {"kind": "pbr_texture", "category": "material.facade_tile", "local_dir": d, "provider_id": "Tiles143",
                                "files": {"base_color": {"file": "t_Color.jpg"}}, "license_id": "CC0-1.0", "meta": {"physical_scale_m": [2.0, 2.0]}}}
            m = director.build_material_mapping(reg)
        self.assertEqual(m["cat:material.facade_tile"]["asset_id"], "acg_tile")
        self.assertEqual(m["cat:material.facade_tile"]["physical_scale_m"], [2.0, 2.0])


class G04RenderOnlyTest(unittest.TestCase):
    def _g04(self, reg, used, stripped):
        res = qa.evaluate_g01_to_g10_gates(
            pre_hashes={}, post_hashes={}, base_spec={}, post_spec={}, issues_data={},
            scene_manifest={"used_asset_ids": used}, approved_reg=reg, baseline_glb_info={}, archviz_glb_info={},
            render_files=[], required_delivery_files=[], rules={"gates": {}}, render_only_stripped=stripped)
        return next(g for g in res["gates"] if g["gate"] == "G04_asset_license")

    def test_render_only_model_needs_confirmed_strip(self):
        reg = {"m": {"kind": "model_3d", "review_status": "APPROVED", "redistribute_model": False}}
        self.assertEqual(self._g04(reg, ["m"], True)["status"], "PASS")
        self.assertEqual(self._g04(reg, ["m"], False)["status"], "FAIL")

    def test_render_only_texture_always_fails(self):
        reg = {"t": {"kind": "pbr_texture", "review_status": "APPROVED", "redistribute_model": False}}
        self.assertEqual(self._g04(reg, ["t"], True)["status"], "FAIL")

    def test_pending_review_fails(self):
        reg = {"m": {"kind": "model_3d", "review_status": "PENDING_REVIEW", "redistribute_model": True}}
        self.assertEqual(self._g04(reg, ["m"], True)["status"], "FAIL")


class VaultTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.office = os.path.join(self.tmp.name, "office")
        os.makedirs(self.office)
        self.env = mock.patch.dict(os.environ, {"CADFABRIC_OFFICE_DIR": self.office})
        self.env.start()
        self.cfg = {"data_dir": os.path.join(self.tmp.name, "data")}

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def _maps(self, names):
        d = os.path.join(self.tmp.name, "maps")
        os.makedirs(d, exist_ok=True)
        for n in names:
            Image.new("RGB", (8, 8), (200, 180, 150)).save(os.path.join(d, n))
        return d

    def test_slot_matching(self):
        s = vault._match_pbr_slots(["Tile_BaseColor.jpg", "Tile_Normal.png", "Tile_Roughness.jpg", "Tile_AO.jpg", "readme.png"])
        self.assertEqual(s["base_color"], "Tile_BaseColor.jpg")
        self.assertEqual(s["normal_gl"], "Tile_Normal.png")
        self.assertEqual(s["ambient_occlusion"], "Tile_AO.jpg")
        self.assertNotIn("readme.png", s.values())

    def test_pbr_import_pending_then_approved(self):
        d = self._maps(["Gach_Color.jpg", "Gach_Roughness.jpg"])
        r = vault.import_asset(d, "pbr_texture", "material.facade_tile", "STUDIO_OWNED", cfg=self.cfg)
        self.assertEqual(r["review_status"], "PENDING_REVIEW")
        self.assertTrue(r["vault_dir"].startswith(os.path.join(self.office, "asset_vault")))
        self.assertNotIn(r["asset_id"], registry.load_approved_registry(self.cfg, allow_redistribution_only=False))
        vault.approve_asset(r["asset_id"], "KTS A", cfg=self.cfg)
        reg = registry.load_approved_registry(self.cfg, allow_redistribution_only=True)
        self.assertEqual(reg[r["asset_id"]]["meta"]["license"]["approved_by"], "KTS A")

    def test_unknown_license_quarantined_and_not_approvable(self):
        d = self._maps(["X_Color.jpg"])
        r = vault.import_asset(d, "pbr_texture", "material.x", "WHATEVER-LICENSE", approved_by="KTS A", cfg=self.cfg)
        self.assertEqual(r["review_status"], "QUARANTINED")
        with self.assertRaises(ValueError):
            vault.approve_asset(r["asset_id"], "KTS A", cfg=self.cfg)

    def test_render_only_license_not_redistributable(self):
        d = self._maps(["Y_Albedo.png"])
        r = vault.import_asset(d, "pbr_texture", "material.y", "STUDIO_PROPRIETARY", approved_by="KTS A", cfg=self.cfg)
        self.assertEqual(r["review_status"], "APPROVED")
        self.assertNotIn(r["asset_id"], registry.load_approved_registry(self.cfg, allow_redistribution_only=True))

    def test_cc_by_requires_attribution(self):
        d = self._maps(["Z_Color.jpg"])
        with self.assertRaises(ValueError):
            vault.import_asset(d, "pbr_texture", "material.z", "CC-BY-4.0", cfg=self.cfg)

    def test_rejects_bad_inputs(self):
        d = self._maps(["W_Normal.png"])
        with self.assertRaises(ValueError):  # no colour map
            vault.import_asset(d, "pbr_texture", "material.w", "CC0-1.0", cfg=self.cfg)
        with self.assertRaises(ValueError):
            vault.import_asset(d, "pbr_texture", "Bad Category!", "CC0-1.0", cfg=self.cfg)
        with self.assertRaises(ValueError):
            vault.import_asset(d, "model_3d", "people.standing", "CC0-1.0", mount_type="sky", cfg=self.cfg)

    def test_rejected_import_leaves_no_files(self):
        d = self._maps(["W_Normal.png"])
        with self.assertRaises(ValueError):
            vault.import_asset(d, "pbr_texture", "material.w", "CC0-1.0", asset_id="rej", cfg=self.cfg)
        self.assertFalse(os.path.exists(os.path.join(self.office, "asset_vault", "pbr_texture", "rej")))

    def test_office_can_add_license_policy(self):
        with open(os.path.join(self.office, "archviz_asset_catalog.json"), "w") as f:
            json.dump({"assets": [], "license_policies": {"VENDOR-X": {"commercial_render": True, "redistribute_model": True}}}, f)
        self.assertTrue(vault.license_policy("VENDOR-X")["known"])


class AmbientCgAdapterTest(unittest.TestCase):
    def test_parses_zip_maps_only(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for n in ("../evil_Color.jpg", "sub/dir_Color.jpg", "Plaster001_1K-JPG_Color.jpg", "Plaster001_1K-JPG_NormalGL.jpg",
                      "Plaster001_1K-JPG_NormalDX.jpg", "Plaster001_1K-JPG_Roughness.jpg", "Plaster001.usdc"):
                zf.writestr(n, b"img:" + n.encode())
        api = {"foundAssets": [{"assetId": "Plaster001", "downloadFolders": {"default": {"downloadFiletypeCategories": {"zip": {"downloads": [
            {"attribute": "1K-JPG", "downloadLink": "https://ambientcg.com/get?file=Plaster001_1K-JPG.zip"}]}}}}}]}

        def fake_dl(url, dst, expected_md5="", timeout=25):
            with open(dst, "wb") as f:
                f.write(buf.getvalue())
            return "sha", len(buf.getvalue())
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(registry, "_http_get_json", return_value=api), \
                mock.patch.object(registry, "_safe_download_file", side_effect=fake_dl):
            rec = registry._sync_one_ambientcg_item({"asset_id": "pbr_x", "provider_id": "Plaster001", "kind": "pbr_texture",
                                                     "category": "material.plaster_stucco"}, d)
            self.assertEqual(set(rec["files"]), {"base_color", "normal_gl", "roughness"})
            self.assertEqual(rec["license"]["id"], "CC0-1.0")
            self.assertTrue(rec["license"]["redistribute_model"])
            self.assertEqual(rec["files"]["base_color"]["file"], "Plaster001_1K-JPG_Color.jpg")  # entries with paths never used
            self.assertFalse(os.path.exists(os.path.join(d, "pbr_texture", "evil_Color.jpg")))
            self.assertFalse(any(f.endswith(".zip") for f in os.listdir(os.path.join(d, "pbr_texture", "pbr_x"))))

    def test_rejects_foreign_download_host(self):
        api = {"foundAssets": [{"assetId": "P", "downloadFolders": {"default": {"downloadFiletypeCategories": {"zip": {"downloads": [
            {"attribute": "1K-JPG", "downloadLink": "https://evil.example/P.zip"}]}}}}}]}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(registry, "_http_get_json", return_value=api):
            with self.assertRaises(ValueError):
                registry._sync_one_ambientcg_item({"asset_id": "a", "provider_id": "P", "kind": "pbr_texture", "category": "c"}, d)

    def test_catalog_providers_all_have_downloaders_or_are_vault(self):
        for a in registry.load_asset_catalog_doc()["assets"]:
            self.assertIn(a.get("provider", "polyhaven"), registry.PROVIDER_SYNCERS, a["asset_id"])


class CriticReferenceTest(unittest.TestCase):
    def test_reference_photo_sent_first_and_audit_requested(self):
        seen = {}

        def fake_chat(cfg, model_id, llm, system, user, **kw):
            seen["system"], seen["user"], seen["images"] = system, json.loads(user), kw.get("images") or []
            return json.dumps({"total_score_100": 50, "rubric_breakdown": {}}), {}
        with tempfile.TemporaryDirectory() as d:
            ref, fac = os.path.join(d, "mat_tien.jpg"), os.path.join(d, "01_facade.png")
            _img(ref, (240, 230, 210))
            _img(fac, (230, 220, 200))
            with mock.patch.object(qa.advisors, "resolve_external_reviewer", return_value=("claude", None, None, True, "Claude")), \
                    mock.patch.object(qa.advisors, "chat_model", side_effect=fake_chat), mock.patch.object(qa, "LLM"):
                qa.run_visual_critic_100pt({"name": "x"}, "", "", "", {"gates": []}, cfg={}, reference_paths=[ref], facade_path=fac,
                                           cladding=[{"zone_id": "EXT_WALL_PAINT", "material_family": "stucco_paint"}], audit=True)
        self.assertEqual(seen["images"][0]["name"], "REFERENCE_mat_tien.jpg")
        self.assertEqual(seen["images"][1]["name"], "01_facade.jpg")
        self.assertIn("facade_material_audit", seen["system"])
        self.assertEqual(seen["user"]["cladding_zones"][0]["zone_id"], "EXT_WALL_PAINT")

    def test_no_audit_without_reference(self):
        seen = {}

        def fake_chat(cfg, model_id, llm, system, user, **kw):
            seen["system"] = system
            return "{}", {}
        with mock.patch.object(qa.advisors, "resolve_external_reviewer", return_value=("claude", None, None, True, "Claude")), \
                mock.patch.object(qa.advisors, "chat_model", side_effect=fake_chat), mock.patch.object(qa, "LLM"):
            qa.run_visual_critic_100pt({"name": "x"}, "", "", "", {"gates": []}, cfg={}, reference_paths=[], audit=True)
        self.assertNotIn("facade_material_audit", seen["system"])


if __name__ == "__main__":
    unittest.main()
