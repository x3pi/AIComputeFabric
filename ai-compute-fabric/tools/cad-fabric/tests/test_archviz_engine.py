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
            issues = {"blocked_gates": ["STR-REBAR-ALL (BBS Null != 0)"]}
            base_glb = {"valid": True, "textures_count": 0, "images_count": 0, "meshes_count": 100, "nodes_count": 100, "size_mb": 5.0}
            avz_glb = {"valid": True, "textures_count": 12, "images_count": 12, "meshes_count": 140, "nodes_count": 140, "size_mb": 14.2}

            g_ok = qa.evaluate_g01_to_g10_gates(
                hashes, hashes, spec, spec, issues, man, fake_reg, base_glb, avz_glb, renders, [req_f]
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


if __name__ == "__main__":
    unittest.main()

