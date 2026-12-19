import json
import os
import sys
import tempfile
import unittest
from unittest import mock

_SRC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from ai_architect_backend import advisors, model_registry  # noqa: E402
from ai_architect_backend.arch import (  # noqa: E402
    aa_house_types,
    consultant_2d_agent,
    construction_signoff_auditor,
    engine as E,
    gauntlet_backend,
    gauntlet_visual_pilot,
    multimodal_bim_pipeline as mbp,
    sovereign_agent_studio as sas,
)


class TestArchitectural2D3DParity(unittest.TestCase):
    def _create_villa_2f(self, tmp: str) -> str:
        created = aa_house_types.upsert_ui_design_project(
            tmp,
            {
                "projectCode": "ARC-VILLA2F-TEST",
                "houseTypeId": "biet-thu",
                "prompt": "Thiết kế biệt thự hiện đại 2 tầng 8x12m, phòng khách bếp mở, 3 phòng ngủ, 2 WC, cầu thang chữ U.",
                "specs": {
                    "houseTypeId": "biet-thu",
                    "landWidth": 8.0,
                    "landLength": 12.0,
                    "floors": 2,
                    "bedrooms": 3,
                    "style": "Hiện đại",
                },
            },
            build_3d=True,
        )
        return created["projectDir"]

    def test_text_prompt_villa2f_contract_brief_ortho_and_critic_guardrail(self):
        with tempfile.TemporaryDirectory(prefix="aa_parity_2f_") as tmp:
            pdir = self._create_villa_2f(tmp)
            cpath = os.path.join(pdir, "inputs", "spatial_layout_contract.json")
            self.assertTrue(os.path.isfile(cpath), "Text-prompt 2F villa must generate spatial_layout_contract.json")
            with open(cpath, encoding="utf-8") as cf:
                contract = json.load(cf)
            self.assertEqual(contract.get("source"), "openbim_spec_deterministic")
            self.assertIn("F1", contract.get("storeys") or {})
            self.assertIn("F2", contract.get("storeys") or {})
            self.assertTrue(contract.get("stairs"), "Multi-storey contract must include stairs")
            self.assertIn("F2", contract.get("z_datums_m") or {})

            spec, _ = E.load_spec(pdir, "rev1")
            self.assertTrue(spec.get("spatial_layout_contract_synced"))

            # Sovereign workspace must inject non-null areas, 1:1 footprint, layout_2d, and 2D plan PNGs
            ws = sas.prepare_sovereign_workspace(pdir, "rev1", overwrite_scaffolds=True, download_assets=False)
            brief = ws["brief"]
            self.assertEqual(brief["floors"], 2)
            self.assertAlmostEqual(brief["primary_core"]["sx"], 8.0, places=2)
            self.assertAlmostEqual(brief["primary_core"]["sz"], 10.5, places=2)
            self.assertAlmostEqual(brief["primary_core"]["cx"], 0.0, places=2)
            self.assertTrue(brief["spaces_summary"], "spaces_summary must be non-empty")
            for sp in brief["spaces_summary"]:
                self.assertIsNotNone(sp.get("area_m2"), f"Missing area_m2 for {sp}")
            l2d = brief.get("layout_2d") or {}
            self.assertIn("F1", l2d.get("storeys") or {})
            self.assertIn("F2", l2d.get("storeys") or {})
            self.assertGreater(len(l2d["storeys"]["F2"]["walls"]), 0)
            self.assertGreater(len(l2d["storeys"]["F2"]["openings"]), 0)

            p2d = brief.get("plan_2d_pngs") or {}
            self.assertTrue(os.path.isfile(p2d.get("F1", "")), "Missing plan_2d_F1.png")
            self.assertTrue(os.path.isfile(p2d.get("F2", "")), "Missing plan_2d_F2.png")

            zbrief_path = sas._write_compact_zone_brief(
                brief, ws["manifest"], os.path.join(ws["sovereign_dir"], "zone_brief.json")
            )
            with open(zbrief_path, encoding="utf-8") as zf:
                zbrief = json.load(zf)
            self.assertIn("layout_2d", zbrief)
            self.assertIn("plan_2d_pngs", zbrief)
            self.assertIn("F2", (zbrief.get("spatial_layout_contract") or {}).get("storeys") or {})

            # Headless Blender plan_cutaway must produce per-storey ortho renders + passing parity_2d_3d
            sdir = ws["sovereign_dir"]
            rend = sas.render_sovereign_scene(
                sdir,
                cams="plan_cutaway",
                samples=4,
                light="daylight",
                res_scale=0.5,
            )
            self.assertTrue(rend["ok"])
            ortho_map = rend.get("plan_ortho_by_storey") or {}
            self.assertTrue(os.path.isfile(ortho_map.get("F1", "")), "Missing 09_plan_ortho_F1.png")
            self.assertTrue(os.path.isfile(ortho_map.get("F2", "")), "Missing 09_plan_ortho_F2.png")
            parity = rend.get("parity_2d_3d") or {}
            self.assertTrue(parity.get("ok"), f"Clean-slate 2F parity should pass, got: {parity}")
            self.assertEqual(parity.get("outside_envelope_count"), 0)

            # Inject floating balcony outside X+ wall & floating ceiling light behind Z- rear wall
            mod02_p = os.path.join(sdir, "mod_02_facade_joinery.py")
            with open(mod02_p, encoding="utf-8") as mf:
                m2_src = mf.read()
            m2_bad = m2_src.replace(
                'return {"ok": True, "module": "mod_02_facade_joinery", "added": added}',
                'SC.add_box(col, "Fac_BalconyFloater_Test", cx + W * 0.5 + 2.2, y0 + fh, cz, 1.2, 0.25, 2.0, stucco_mat)\n'
                '    return {"ok": True, "module": "mod_02_facade_joinery", "added": added + 1}',
            )
            with open(mod02_p, "w", encoding="utf-8") as mf:
                mf.write(m2_bad)

            mod03_p = os.path.join(sdir, "mod_03_materials_lighting.py")
            with open(mod03_p, encoding="utf-8") as mf:
                m3_src = mf.read()
            m3_bad = m3_src.replace(
                'return {"ok": True, "module": "mod_03_materials_lighting", "pbr_upgraded": upgraded}',
                'SC.add_area_light(col, "Light_RoomFloater_Test", (cx, y0 + fh - 0.3, cz - D * 0.5 - 2.0), size_x=1.0, size_y=1.0, energy=50.0)\n'
                '    return {"ok": True, "module": "mod_03_materials_lighting", "pbr_upgraded": upgraded}',
            )
            with open(mod03_p, "w", encoding="utf-8") as mf:
                mf.write(m3_bad)

            rend_bad = sas.render_sovereign_scene(
                sdir,
                cams="front",
                samples=4,
                light="daylight",
                res_scale=0.5,
            )
            bad_parity = rend_bad.get("parity_2d_3d") or {}
            self.assertFalse(bad_parity.get("ok"), "Floating balcony + rear light must fail parity_2d_3d")
            viol_codes = {v.get("code") for v in (bad_parity.get("violations") or [])}
            self.assertIn("FLOATING_BALCONY_OR_FACADE", viol_codes)
            self.assertIn("OUTSIDE_ENVELOPE_LIGHTING", viol_codes)

            # VLM Critic guardrail must cap score <= 68 and inject critical defects when parity_2d_3d fails
            fake_vlm_json = json.dumps({
                "visual_score_100": 95,
                "exterior_score_100": 95,
                "priority_zone": "zone_02",
                "summary": "Looks great superficially.",
                "layout_mismatch_defects": [],
                "critical_defects": [],
                "major_defects": [],
                "minor_defects": [],
            })
            with mock.patch.object(gauntlet_visual_pilot, "_run_vlm_cli", return_value=(True, fake_vlm_json, 0.5)):
                crit = gauntlet_visual_pilot.vlm_multi_angle_critique(
                    os.path.join(sdir, "renders", "01_hero_front.png"),
                    os.path.join(sdir, "renders", "01_hero_front.png"),
                    "",
                    "",
                    1,
                    plan_2d_pngs=p2d,
                    plan_ortho_by_storey=ortho_map,
                    parity_2d_3d=bad_parity,
                )
            self.assertLessEqual(crit["visual_score_100"], 68)
            self.assertGreaterEqual(len(crit["critical_defects"]), 2)

    def test_role7_auditor_blocks_missing_contract_missing_f2_and_failed_3d_parity(self):
        with tempfile.TemporaryDirectory(prefix="aa_role7_2f_") as tmp:
            pdir = self._create_villa_2f(tmp)
            E.build_full_bim_package(pdir, rev="rev1")
            cpath = os.path.join(pdir, "inputs", "spatial_layout_contract.json")

            # Clean multi-storey OpenBIM package passes parity
            audit_ok = construction_signoff_auditor.run_construction_readiness_audit(pdir, "rev1", write_reports=False)
            self.assertTrue(audit_ok["parity"]["ok"], f"Expected clean parity, got: {audit_ok['parity']['mismatches']}")

            # (a) Failed 3D parity in sovereign_metrics.json must force NOT_FOR_CONSTRUCTION
            sdir = os.path.join(pdir, "revisions", "rev1", "sovereign_studio")
            os.makedirs(sdir, exist_ok=True)
            with open(os.path.join(sdir, "sovereign_metrics.json"), "w", encoding="utf-8") as mf:
                json.dump({
                    "mesh_qa": {"errors": 0, "objects": 10},
                    "parity_2d_3d": {
                        "ok": False,
                        "outside_envelope_count": 2,
                        "footprint_match_ok": True,
                        "exterior_envelope_closed_ok": True,
                        "stair_alignment_ok": True,
                        "violations": [{"code": "OUTSIDE_ENVELOPE_LIGHTING", "issue": "Light floating outside rear wall"}],
                    },
                }, mf)
            audit_bad3d = construction_signoff_auditor.run_construction_readiness_audit(pdir, "rev1", write_reports=False)
            self.assertFalse(audit_bad3d["parity"]["ok"])
            self.assertEqual(audit_bad3d["verdict"], "NOT_FOR_CONSTRUCTION")
            os.remove(os.path.join(sdir, "sovereign_metrics.json"))

            # (b) Stripping F2 from spatial_layout_contract.json must fail PARITY_CONTRACT_ROOMS
            with open(cpath, encoding="utf-8") as cf:
                orig_c = json.load(cf)
            no_f2 = dict(orig_c)
            no_f2["storeys"] = {"F1": orig_c["storeys"]["F1"]}
            with open(cpath, "w", encoding="utf-8") as cf:
                json.dump(no_f2, cf)
            audit_nof2 = construction_signoff_auditor.run_construction_readiness_audit(pdir, "rev1", write_reports=False)
            self.assertFalse(audit_nof2["parity"]["ok"])
            self.assertEqual(audit_nof2["verdict"], "NOT_FOR_CONSTRUCTION")

            # (c) Deleting spatial_layout_contract.json must fail PARITY_CONTRACT_ROOMS
            os.remove(cpath)
            audit_noc = construction_signoff_auditor.run_construction_readiness_audit(pdir, "rev1", write_reports=False)
            self.assertFalse(audit_noc["parity"]["ok"])
            self.assertEqual(audit_noc["verdict"], "NOT_FOR_CONSTRUCTION")

            # autofix_handover_blockers restores contract cleanly
            fix_res = construction_signoff_auditor.autofix_handover_blockers(pdir, "rev1", rebuild_zip=False)
            self.assertTrue(fix_res["ok"])
            self.assertTrue(os.path.isfile(cpath))
            self.assertTrue(fix_res["audit"]["parity"]["ok"])

    def test_model_agnostic_defaults_and_auto_resolution(self):
        import inspect

        self.assertEqual(inspect.signature(gauntlet_backend._run_agy_prompt).parameters["model"].default, "auto")
        self.assertEqual(inspect.signature(gauntlet_backend.generate_stage02_references).parameters["agy_model"].default, "auto")
        self.assertEqual(inspect.signature(gauntlet_backend.refine_4_zones_parallel).parameters["agy_model"].default, "auto")
        self.assertEqual(inspect.signature(gauntlet_visual_pilot._run_vlm_cli).parameters["model"].default, "auto")
        self.assertEqual(inspect.signature(gauntlet_visual_pilot.vlm_multi_angle_critique).parameters["model"].default, "auto")
        self.assertEqual(inspect.signature(gauntlet_visual_pilot.vlm_interior_cutaway_audit).parameters["model"].default, "auto")
        self.assertEqual(inspect.signature(sas._run_sovereign_agent_turn).parameters["model"].default, "auto")

        # agy_direct_model must not return hardcoded transient argon string
        with tempfile.TemporaryDirectory() as home_tmp:
            sdir = os.path.join(home_tmp, ".gemini", "antigravity-cli")
            os.makedirs(sdir, exist_ok=True)
            with open(os.path.join(sdir, "settings.json"), "w", encoding="utf-8") as sf:
                json.dump({"model": "gemini-pro-orchestrator-argon"}, sf)
            self.assertEqual(advisors.agy_direct_model(home_tmp), "")

        with mock.patch.object(model_registry, "resolve_sovereign_model", return_value=("claude", "sonnet")) as rsm:
            with mock.patch.object(gauntlet_visual_pilot, "_run_vlm_cli_once", return_value=(True, "ok", 0.1)) as once:
                ok, out, _ = gauntlet_visual_pilot._run_vlm_cli("hi", provider="auto", model="auto", add_dirs=[])
            self.assertTrue(ok)
            self.assertEqual(out, "ok")
            rsm.assert_called_once()
            self.assertEqual(once.call_args.kwargs["provider"], "claude")
            self.assertEqual(once.call_args.kwargs["model"], "sonnet")

    def test_consult_2d_concept_text_only_and_multi_storey(self):
        fake_resp = {
            "reply_vi": "Đã phân bổ mặt bằng 2 tầng hợp lý.",
            "suggested_quick_replies": ["Đổi hướng cầu thang"],
            "feasibility_report": {"has_conflicts": False, "user_intent_preserved_pct": 98, "summary_vi": "OK", "contradictions": []},
            "spatial_contract": {
                "stairs": [{"id": "STAIR-MAIN", "from_storey": "F1", "to_storey": "F2", "x_norm": 0.62, "y_norm": 0.2, "w_norm": 0.18, "h_norm": 0.35}],
                "storeys": {
                    "F1": {
                        "rooms": [
                            {"id": "SP-F1-LIV", "storey_id": "F1", "name": "Phòng khách bếp", "kind": "living_kitchen", "x_norm": 0.0, "y_norm": 0.0, "w_norm": 0.62, "h_norm": 1.0, "x": 0.0, "y": 0.0, "w": 4.96, "h": 12.0},
                            {"id": "SP-F1-WC", "storey_id": "F1", "name": "WC T1", "kind": "wc", "x_norm": 0.62, "y_norm": 0.55, "w_norm": 0.38, "h_norm": 0.45, "x": 4.96, "y": 6.6, "w": 3.04, "h": 5.4},
                        ],
                        "wall_openings": [{"wall": "front", "kind": "arch_door", "is_walkthrough_door": True, "sill_m": 0.0, "width_m": 1.6, "height_m": 2.4, "u0_norm": 0.2, "u1_norm": 0.4, "leaf_count": 2, "room": "SP-F1-LIV"}],
                        "interior_doors": [{"id": "ID-1", "from_room": "SP-F1-LIV", "to_room": "SP-F1-WC", "wall": "interior_partition", "width_m": 0.8, "kind": "hinged_door"}],
                        "stairs": [{"id": "STAIR-F1", "x_norm": 0.62, "y_norm": 0.2, "w_norm": 0.18, "h_norm": 0.35}],
                    },
                    "F2": {
                        "rooms": [
                            {"id": "SP-F2-BR1", "storey_id": "F2", "name": "Phòng ngủ Master", "kind": "bedroom", "x_norm": 0.0, "y_norm": 0.0, "w_norm": 0.62, "h_norm": 1.0, "x": 0.0, "y": 0.0, "w": 4.96, "h": 12.0},
                            {"id": "SP-F2-WC", "storey_id": "F2", "name": "WC T2", "kind": "wc", "x_norm": 0.62, "y_norm": 0.55, "w_norm": 0.38, "h_norm": 0.45, "x": 4.96, "y": 6.6, "w": 3.04, "h": 5.4},
                        ],
                        "wall_openings": [{"wall": "front", "kind": "balcony_door", "is_walkthrough_door": True, "sill_m": 0.0, "width_m": 1.4, "height_m": 2.3, "u0_norm": 0.2, "u1_norm": 0.38, "leaf_count": 2, "room": "SP-F2-BR1"}],
                        "interior_doors": [{"id": "ID-2", "from_room": "SP-F2-BR1", "to_room": "SP-F2-WC", "wall": "interior_partition", "width_m": 0.8, "kind": "hinged_door"}],
                        "stairs": [{"id": "STAIR-F2", "x_norm": 0.62, "y_norm": 0.2, "w_norm": 0.18, "h_norm": 0.35}],
                    },
                },
            },
        }
        with mock.patch.object(gauntlet_visual_pilot, "_run_vlm_cli", return_value=(True, json.dumps(fake_resp), 0.2)):
            res = consultant_2d_agent.consult_2d_concept(
                reference_images=[],
                land_width_m=8.0,
                land_length_m=12.0,
                floors=2,
                user_prompt="Biệt thự 2 tầng 8x12m, 2 phòng ngủ",
                generate_3d_preview=False,
            )
        self.assertTrue(res["ok"], res.get("error"))
        self.assertIn("F1", res.get("plan2dByStoreyDataUrls") or {})
        self.assertIn("F2", res.get("plan2dByStoreyDataUrls") or {})
        self.assertTrue(res["plan2dByStoreyDataUrls"]["F1"].startswith("data:image/png;base64,"))
        self.assertTrue(res["plan2dByStoreyDataUrls"]["F2"].startswith("data:image/png;base64,"))


if __name__ == "__main__":
    unittest.main()
