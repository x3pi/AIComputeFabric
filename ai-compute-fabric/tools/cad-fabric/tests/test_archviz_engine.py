import json
import os
import struct
import tempfile
import unittest
from PIL import Image

from cadfabric.arch import nl_planner
from cadfabric.arch.archviz import director, qa, registry


class TestArchVizEngine(unittest.TestCase):
    def test_token_usage_ledger_qwen_vs_external_share(self):
        ledger = director.TokenUsageLedger()
        ledger.record("A02_ArtDirector_Qwen", "qwen", "Qwen4-35B", {"prompt_tokens": 1800, "completion_tokens": 700})
        ledger.record("A04_MaterialDesigner_Qwen", "qwen", "Qwen4-35B", {"prompt_tokens": 900, "completion_tokens": 600})
        ledger.record("A10_VisualCritic_External", "claude", "Claude Sonnet", {"input": 1400, "output": 600, "usd": 0.018})
        s = ledger.summary()
        self.assertEqual(s["qwen_local_tokens"], 4000)
        self.assertEqual(s["external_advisor_tokens"], 2000)
        self.assertAlmostEqual(s["qwen_token_share_pct"], 66.7, places=1)
        self.assertEqual(s["qwen_calls"], 2)
        self.assertEqual(s["external_calls"], 1)

    def test_glb_binary_inspector_counts_textures_and_images(self):
        g_json = json.dumps({
            "asset": {"version": "2.0"},
            "nodes": [{"name": "W-F1-WEST"}, {"name": "STAIR-F1-F2_Tread_0"}],
            "meshes": [{"name": "m1"}, {"name": "m2"}],
            "materials": [{"name": "WarmOakSoffit"}],
            "textures": [{"source": 0}, {"source": 1}],
            "images": [{"mimeType": "image/jpeg"}, {"mimeType": "image/jpeg"}],
        }).encode("utf-8")
        while len(g_json) % 4 != 0:
            g_json += b" "
        total_len = 12 + 8 + len(g_json)
        blob = struct.pack("<IIIII", 0x46546C67, 2, total_len, len(g_json), 0x4E4F534A) + g_json
        with tempfile.NamedTemporaryFile(suffix=".glb", delete=False) as tf:
            tf.write(blob)
            p = tf.name
        try:
            info = qa.inspect_glb_binary(p)
            self.assertTrue(info["valid"])
            self.assertEqual(info["nodes_count"], 2)
            self.assertEqual(info["textures_count"], 2)
            self.assertEqual(info["images_count"], 2)
        finally:
            os.unlink(p)

    def test_scene_composer_and_g01_to_g10_gates_enforce_license_and_boq_isolation(self):
        spec = nl_planner.compile_building_program_to_spec({
            "project_name": "Biệt thự kiểm thử ArchViz",
            "building_type": "villa",
            "elderly_friendly": True,
            "width_mm": 15000,
            "depth_mm": 16000,
            "floors": 2,
            "interior_studio": {"style_id": "japandi_zen_resort"},
        })
        fake_reg = {
            "mod_tea_set_01": {
                "asset_id": "mod_tea_set_01", "revision": 1, "provider": "polyhaven", "provider_id": "tea_set_01",
                "kind": "model_3d", "category": "prop.tableware_tea", "tags": ["tea"],
                "entry_file": "/tmp/fake_tea.gltf", "sha256": "a" * 64, "license_id": "CC0-1.0",
                "commercial_render": True, "redistribute_model": True, "review_status": "APPROVED",
            },
            "pbr_oak_fine_wood": {
                "asset_id": "pbr_oak_fine_wood", "revision": 1, "provider": "polyhaven", "provider_id": "fine_grained_wood",
                "kind": "pbr_texture", "category": "material.wood_oak", "tags": ["oak"],
                "local_dir": "/tmp", "entry_file": "/tmp/oak.jpg", "files": {}, "sha256": "b" * 64, "license_id": "CC0-1.0",
                "commercial_render": True, "redistribute_model": True, "review_status": "APPROVED",
            },
        }
        man = director.compose_archviz_scene_manifest(spec, fake_reg, seed=42)
        self.assertGreater(len(man["placements"]), 0)
        self.assertTrue(all(p["boq_impact_vnd"] == 0 for p in man["placements"] if p["role"] in ("VISUAL_ONLY", "CONTEXT_ASSUMED")))

        with tempfile.TemporaryDirectory() as td:
            renders = []
            for idx in range(5):
                rp = os.path.join(td, f"0{idx+1}_shot.png")
                Image.new("RGB", (960, 640), (128, 122, 114)).save(rp)
                renders.append(rp)
            req_f = os.path.join(td, "art_direction.json")
            with open(req_f, "w", encoding="utf-8") as f:
                f.write("{}")

            hashes = {"design.ifc": "h1", "boq.xlsx": "h2", "issues.json": "h3"}
            issues = {"issues": [{"code": "EPISTEMIC_ASSUMED", "field": "rebar", "severity": "BLOCKED"}]}
            base_glb = {"valid": True, "textures_count": 0, "images_count": 0, "meshes_count": 100, "nodes_count": 100, "size_mb": 5.0}
            avz_glb = {"valid": True, "textures_count": 12, "images_count": 12, "meshes_count": 140, "nodes_count": 140, "size_mb": 14.2}

            g_ok = qa.evaluate_g01_to_g10_gates(
                hashes, hashes, spec, spec, issues, man, fake_reg, base_glb, avz_glb, renders, [req_f], pre_issues_data=issues
            )
            self.assertTrue(g_ok["all_ok"], msg=json.dumps(g_ok, ensure_ascii=False))

            # Negative test 1: Unapproved license must fail G04!
            bad_reg = json.loads(json.dumps(fake_reg))
            bad_reg["mod_tea_set_01"]["redistribute_model"] = False
            g_bad_lic = qa.evaluate_g01_to_g10_gates(
                hashes, hashes, spec, spec, issues, man, bad_reg, base_glb, avz_glb, renders, [req_f]
            )
            g04 = next(g for g in g_bad_lic["gates"] if g["gate"] == "G04_asset_license")
            self.assertFalse(g04["ok"])

            # Negative test 2: Modified BOQ hash must fail G01 & G09!
            bad_post_hashes = dict(hashes, **{"boq.xlsx": "TAMPERED"})
            g_bad_boq = qa.evaluate_g01_to_g10_gates(
                hashes, bad_post_hashes, spec, spec, issues, man, fake_reg, base_glb, avz_glb, renders, [req_f]
            )
            self.assertFalse(next(g for g in g_bad_boq["gates"] if g["gate"] == "G01_input_integrity")["ok"])
            self.assertFalse(next(g for g in g_bad_boq["gates"] if g["gate"] == "G09_boq_isolation")["ok"])



def _villa_spec(**extra):
    prog = {"project_name": "Biệt thự kiểm thử ArchViz", "building_type": "villa", "elderly_friendly": True,
            "width_mm": 15000, "depth_mm": 16000, "floors": 2, "interior_studio": {"style_id": "japandi_zen_resort"}}
    prog.update(extra)
    return nl_planner.compile_building_program_to_spec(prog)


def _reg(aid, category, dims=None, kind="model_3d", provider_id=None):
    return {"asset_id": aid, "revision": 1, "provider": "polyhaven", "provider_id": provider_id or aid, "kind": kind,
            "category": category, "tags": [], "entry_file": f"/tmp/{aid}.gltf", "sha256": "c" * 64, "license_id": "CC0-1.0",
            "commercial_render": True, "redistribute_model": True, "review_status": "APPROVED",
            "meta": {"dimensions_mm": dims} if dims else {}}


class TestHonestGates(unittest.TestCase):
    """Gates must measure, and say UNKNOWN when evidence is missing (CLAUDE_ARCHVIZ_ENGINE §15)."""

    def setUp(self):
        self.spec = _villa_spec()
        self.reg = {"mod_tea_set_01": _reg("mod_tea_set_01", "prop.tableware_tea", [918, 484, 165])}
        self.man = director.compose_archviz_scene_manifest(self.spec, self.reg, seed=1)
        self.td = tempfile.TemporaryDirectory()
        self.renders = []
        for i in range(5):
            rp = os.path.join(self.td.name, f"0{i+1}.png")
            Image.new("RGB", (960, 640), (128, 122, 114)).save(rp)
            self.renders.append(rp)
        self.h = {"design.ifc": "1", "boq.xlsx": "2", "issues.json": "3"}
        self.iss = {"issues": [{"code": "A", "field": "x", "severity": "WARNING"}, {"code": "B", "field": "rebar", "severity": "BLOCKED"}]}
        self.glb = {"valid": True, "textures_count": 3, "images_count": 3, "meshes_count": 99, "size_mb": 3.0}

    def tearDown(self):
        self.td.cleanup()

    def _run(self, post_spec=None, man=None, post_iss=None, pre_iss="same"):
        return qa.evaluate_g01_to_g10_gates(
            self.h, self.h, self.spec, post_spec or self.spec, post_iss if post_iss is not None else self.iss, man or self.man, self.reg,
            self.glb, self.glb, self.renders, [], pre_issues_data=self.iss if pre_iss == "same" else pre_iss)

    @staticmethod
    def _g(res, gid):
        return next(g for g in res["gates"] if g["gate"].startswith(gid))

    def test_baseline_passes_all(self):
        r = self._run()
        self.assertTrue(r["all_ok"], msg=json.dumps([g for g in r["gates"] if not g["ok"]], ensure_ascii=False))

    def test_g02_measures_coordinates_with_tolerance(self):
        moved = json.loads(json.dumps(self.spec))
        moved["walls"][0]["start_mm"][0] += 2.0
        self.assertEqual(self._g(self._run(post_spec=moved), "G02")["status"], "FAIL")
        tiny = json.loads(json.dumps(self.spec))
        tiny["walls"][0]["start_mm"][0] += 0.5
        g = self._g(self._run(post_spec=tiny), "G02")
        self.assertEqual(g["status"], "PASS")
        self.assertAlmostEqual(g["measured_max_dev_mm"], 0.5, places=3)

    def test_g03_lost_issue_fails_and_missing_ledger_is_unknown(self):
        lost = {"issues": self.iss["issues"][:1]}
        self.assertEqual(self._g(self._run(post_iss=lost), "G03")["status"], "FAIL")
        self.assertEqual(self._g(self._run(pre_iss=None), "G03")["status"], "UNKNOWN")

    def test_g05_flags_distorted_scale(self):
        man = json.loads(json.dumps(self.man))
        man["placements"][0]["scale_factor"] = 3.0
        self.assertEqual(self._g(self._run(man=man), "G05")["status"], "FAIL")

    def test_g06_door_block_and_unknown_without_doors(self):
        man = json.loads(json.dumps(self.man))
        door = qa._door_points(self.spec)[0]
        sp = next(s for s in self.spec["spaces"] if s["storey_id"] == door[0])
        man["placements"].append({"object_id": "X", "asset_id": "mod_tea_set_01", "relation": "IN_CORNER", "role": "VISUAL_ONLY",
                                  "storey_id": door[0], "space_id": sp["id"], "location_m": [door[1], door[2], 0.0], "provenance": "t", "boq_impact_vnd": 0})
        self.assertEqual(self._g(self._run(man=man), "G06")["status"], "FAIL")
        nodoor = json.loads(json.dumps(self.spec))
        nodoor["openings"] = [o for o in nodoor["openings"] if o.get("kind") != "door"]
        r = qa.evaluate_g01_to_g10_gates(self.h, self.h, nodoor, nodoor, self.iss, self.man, self.reg, self.glb, self.glb, self.renders, [], pre_issues_data=self.iss)
        self.assertEqual(self._g(r, "G06")["status"], "UNKNOWN")

    def test_g09_unknown_without_boq_hash(self):
        h = {"design.ifc": "1", "issues.json": "3", "x.dxf": "4"}
        r = qa.evaluate_g01_to_g10_gates(h, h, self.spec, self.spec, self.iss, self.man, self.reg, self.glb, self.glb, self.renders, [], pre_issues_data=self.iss)
        self.assertEqual(self._g(r, "G09")["status"], "UNKNOWN")

    def test_g10_empty_path_is_missing(self):
        r = qa.evaluate_g01_to_g10_gates(self.h, self.h, self.spec, self.spec, self.iss, self.man, self.reg, self.glb, self.glb, self.renders, [""], pre_issues_data=self.iss)
        self.assertEqual(self._g(r, "G10")["status"], "FAIL")

    def test_critic_score_recomputed_clamped_and_void_on_failed_gate(self):
        gates = self._run()
        raw = {"total_score_100": 99, "rubric_breakdown": {"geometry_fidelity": 30, "material_pbr": 10, "lighting_atmosphere": 10, "furniture_props": 10,
                                                           "people_landscape": 5, "camera_composition": 5, "architectural_coherence": 5, "technical_cleanliness": 5}}
        c = qa.normalize_critic_result(json.loads(json.dumps(raw)), gates, self.spec)
        self.assertEqual(c["total_score_100"], 70.0)
        self.assertEqual(c["model_reported_total"], 99)
        self.assertFalse(c["meets_target"])
        self.assertTrue(c["score_meaningful"])
        failed = json.loads(json.dumps(gates))
        failed["gates"][0]["status"] = "FAIL"
        c2 = qa.normalize_critic_result(json.loads(json.dumps(raw)), failed, self.spec)
        self.assertFalse(c2["score_meaningful"])


class TestArchvizRulesAreData(unittest.TestCase):
    def test_surface_dressing_override_changes_props(self):
        spec = _villa_spec()
        reg = {"mod_tea_set_01": _reg("mod_tea_set_01", "prop.tableware_tea", [918, 484, 165]),
               "mod_wooden_bowl_01": _reg("mod_wooden_bowl_01", "prop.kitchen_dining", [313, 309, 94])}
        base = director.compose_archviz_scene_manifest(spec, reg, seed=3)
        sofa_tea = [p for p in base["placements"] if p["object_id"].endswith("_CoffeeTea")]
        self.assertTrue(sofa_tea, "villa sofa should be dressed by base rules")
        rules = director.load_archviz_rules(spec)
        for r in rules["surface_dressing"]["rules"]:
            if r["sku_contains"] == "SOFA-LIVING":
                r["props"] = [{"name": "CoffeeBowl", "assets": ["mod_wooden_bowl_01"], "local_m": [0, 0.9], "z_top_m": 0.37, "height_m": 0.09, "rot_deg": 0}]
        spec2 = dict(spec, archviz_overrides={"surface_dressing": rules["surface_dressing"]})
        man2 = director.compose_archviz_scene_manifest(spec2, reg, seed=3)
        self.assertFalse([p for p in man2["placements"] if p["object_id"].endswith("_CoffeeTea")])
        bowl = [p for p in man2["placements"] if p["object_id"].endswith("_CoffeeBowl")]
        self.assertTrue(bowl and bowl[0]["asset_id"] == "mod_wooden_bowl_01")

    def test_cycle_pick_is_deterministic(self):
        spec = nl_planner.compile_building_program_to_spec({"project_name": "Quán", "building_type": "fnb_shophouse", "width_mm": 5000, "depth_mm": 18000, "floors": 3})
        reg = {"mod_tea_set_01": _reg("mod_tea_set_01", "prop.tableware_tea", [918, 484, 165]),
               "mod_wooden_bowl_01": _reg("mod_wooden_bowl_01", "prop.kitchen_dining", [313, 309, 94])}
        a = director.compose_archviz_scene_manifest(spec, reg, seed=5)
        b = director.compose_archviz_scene_manifest(spec, reg, seed=5)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))

    def test_group_replacement_candidates_need_real_dimensions(self):
        spec = nl_planner.compile_building_program_to_spec({"project_name": "Quán", "building_type": "fnb_shophouse", "width_mm": 5000, "depth_mm": 18000, "floors": 3})
        if not any("DINING-TABLE" in str(f.get("sku")) for f in spec.get("fixtures") or []):
            self.skipTest("planner produced no dining tables")
        # 0.31.5: only the design chair (catalog seating) may stand in for the design chairs, and only with real dims
        design = director.design_product_for("FURN-DINING-TABLE-4SEAT")
        reg = {design: _reg(design, "furniture.dining_chair", [432, 540, 956]),
               "mod_chair_a": _reg("mod_chair_a", "furniture.dining_chair", [430, 570, 970]),
               "mod_chair_nodims": _reg("mod_chair_nodims", "furniture.dining_chair")}
        man = director.compose_archviz_scene_manifest(spec, reg, seed=1)
        grs = [g for g in man["group_replacements"] if g["rule_id"] == "dining_chairs"]
        self.assertTrue(grs)
        self.assertEqual([c["asset_id"] for c in grs[0]["candidate_assets"]], [design])
        self.assertTrue(all(g["boq_impact_vnd"] == 0 for g in grs))
        reg[design] = _reg(design, "furniture.dining_chair")  # design chair without real dimensions -> no stand-in
        man = director.compose_archviz_scene_manifest(spec, reg, seed=1)
        grs = [g for g in man["group_replacements"] if g["rule_id"] == "dining_chairs"]
        self.assertTrue(all(g["candidate_assets"] == [] for g in grs))

    def test_floor_pots_use_real_size_not_scaled_desk_plants(self):
        spec = _villa_spec()
        reg = {"small": _reg("small", "vegetation.indoor_pot", [170, 186, 268]), "big": _reg("big", "vegetation.indoor_pot", [589, 637, 1351])}
        man = director.compose_archviz_scene_manifest(spec, reg, seed=2)
        pots = [p for p in man["placements"] if p["asset_id"] in reg]
        self.assertTrue(pots)
        self.assertTrue(all(p["asset_id"] == "big" and p["scale_factor"] == 1.0 for p in pots))

    def test_coverage_reports_blocked_people(self):
        cov = director.asset_coverage({"mod_tea_set_01": _reg("mod_tea_set_01", "prop.tableware_tea")}, director.load_archviz_rules())
        self.assertIn("people.", cov["blocked"])

    def test_catalog_company_override_and_unknown_provider_quarantined(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "archviz_asset_catalog.json"), "w", encoding="utf-8") as f:
                json.dump({"assets": [{"asset_id": "co_chair", "provider": "acme", "provider_id": "c1", "kind": "model_3d", "category": "furniture.dining_chair", "tags": []}]}, f)
            doc = registry.load_asset_catalog_doc(td)
            self.assertIn("co_chair", {a["asset_id"] for a in doc["assets"]})
            self.assertGreater(len(doc["assets"]), 30)
        self.assertEqual(registry._license_record("acme", "c1")["review_status"], "QUARANTINED")
        self.assertEqual(registry._license_record("polyhaven", "x")["review_status"], "APPROVED")


if __name__ == "__main__":
    unittest.main()

