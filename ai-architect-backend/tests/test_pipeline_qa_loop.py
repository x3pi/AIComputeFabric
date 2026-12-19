import copy
import json
import os
import tempfile
import unittest

from ai_architect_backend.arch import construction_signoff_auditor, engine as E, pipeline_qa_loop, spatial_solver, struct_presize
from ai_architect_backend.arch.nl_planner import compile_building_program_to_spec


class TestPipelineQaLoop(unittest.TestCase):
    def _seed_project(self, root: str, prog: dict) -> tuple[str, dict]:
        pdir = os.path.join(root, prog.get("id", "proj"))
        rdir = os.path.join(pdir, "revisions", "rev1")
        os.makedirs(rdir, exist_ok=True)
        spec = compile_building_program_to_spec(prog, project_id=prog.get("id", "P1"))
        spec = struct_presize.presize_structure(spec)
        spec = E.propagate_spec(spec)
        with open(os.path.join(rdir, "design_spec.json"), "w", encoding="utf-8") as f:
            json.dump(spec, f, ensure_ascii=False, indent=2)
        return pdir, spec

    def test_stage04_auto_repairs_injected_sanitary_and_containment_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir, spec = self._seed_project(
                tmp,
                {"id": "p_s04", "name": "Test S04", "width_m": 5.0, "depth_m": 15.5, "floors": 2, "roof_type": "flat", "bedrooms": 3},
            )
            wc = next(sp for sp in spec["spaces"] if str(sp.get("kind") or "").lower() == "wc")
            rx, ry, rw, rd = [float(v) for v in wc["rect_mm"][:4]]
            # Inject containment error + duplicate toilet inside the same WC
            spec["fixtures"].append({
                "id": "FX-INJECT-BAD-WC",
                "storey_id": wc["storey_id"],
                "space_id": wc["id"],
                "sku": "SAN-TOILET-1PC-305",
                "pos_mm": [rx - 150.0, ry + 0.5 * rd, 0.0],
                "rot_deg": 0,
                "label": "Injected Bad Toilet",
                "sanitary_role": "toilet",
                "size_mm": [390, 700, 730],
            })
            with open(os.path.join(pdir, "revisions", "rev1", "design_spec.json"), "w", encoding="utf-8") as f:
                json.dump(spec, f, ensure_ascii=False, indent=2)

            before = spatial_solver.validate_spatial_layout(spec, auto_repair=False)
            self.assertGreater(before["errorCount"], 0)

            res = pipeline_qa_loop.run_stage04_floorplan_qa_loop(pdir, "rev1", freeze=False, max_rounds=2)
            qa = res["qa_loop"]
            self.assertTrue(qa["ok"], f"Stage 04 failed to converge: {qa}")
            self.assertGreater(qa["auto_repaired_count"], 0)
            self.assertEqual(qa["final_spatial_errors"], 0)

    def test_stage07_upsizes_undersized_assumed_members_and_flags_policy_blocker(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir, spec = self._seed_project(
                tmp,
                {"id": "p_s07", "name": "Test S07", "width_m": 6.0, "depth_m": 16.0, "floors": 3, "roof_type": "flat", "bedrooms": 4},
            )
            # 1. Inject weak ASSUMED column & beam without override -> must auto-upsize and pass A8
            spec_weak = copy.deepcopy(spec)
            for c in spec_weak.get("columns") or []:
                c["size_mm"] = [100, 100]
                c["status"] = "ASSUMED"
            for b in spec_weak.get("beams") or []:
                b["size_mm"] = [150, 160]
                b["status"] = "ASSUMED"
            with open(os.path.join(pdir, "revisions", "rev1", "design_spec.json"), "w", encoding="utf-8") as f:
                json.dump(spec_weak, f, ensure_ascii=False, indent=2)

            res = pipeline_qa_loop.run_stage07_structure_qa_loop(pdir, "rev1", max_rounds=3)
            self.assertTrue(res["ok"], f"Stage 07 should pass A8 after presize/upsize: {res}")

            # 2. User forces shallow pad footing ('don') on a 3-storey house -> must be surfaced cleanly as policy_blocker
            spec_pol, spath = E.load_spec(pdir, "rev1")
            spec_pol.setdefault("engineering_overrides", {}).setdefault("structure", {})["foundation_type"] = "don"
            with open(spath, "w", encoding="utf-8") as f:
                json.dump(spec_pol, f, ensure_ascii=False, indent=2)

            res_pol = pipeline_qa_loop.run_stage07_structure_qa_loop(pdir, "rev1", max_rounds=2)
            self.assertFalse(res_pol["ok"])
            self.assertTrue(res_pol["policy_blockers"], "Expected foundation_type=don on 3F house to flag policy_blockers")

    def test_stage08_resolves_injected_beam_pipe_hard_clash(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir, spec = self._seed_project(
                tmp,
                {"id": "p_s08", "name": "Test S08", "width_m": 5.0, "depth_m": 15.5, "floors": 2, "roof_type": "flat", "bedrooms": 3},
            )
            beam = next((b for b in (spec.get("beams") or []) if b.get("storey_id") == "F1"), None)
            self.assertIsNotNone(beam)
            bx0, by0 = float(beam["start_mm"][0]), float(beam["start_mm"][1])
            bx1, by1 = float(beam["end_mm"][0]), float(beam["end_mm"][1])
            mx, my = 0.5 * (bx0 + bx1), 0.5 * (by0 + by1)
            f1_h = float(next(s for s in spec["storeys"] if s["id"] == "F1").get("height_mm") or 3600.0)
            # Route cold-water supply pipe directly through beam web center at Z = f1_h - 160mm
            spec.setdefault("mep_runs", []).append({
                "id": "MEP-INJECT-CLASH-CW",
                "storey_id": "F1",
                "system": "CW",
                "diameter_mm": 32,
                "start_mm": [mx - 600.0, my - 600.0, f1_h - 160.0],
                "end_mm": [mx + 600.0, my + 600.0, f1_h - 160.0],
            })
            with open(os.path.join(pdir, "revisions", "rev1", "design_spec.json"), "w", encoding="utf-8") as f:
                json.dump(spec, f, ensure_ascii=False, indent=2)

            res = pipeline_qa_loop.run_stage08_mep_qa_loop(pdir, "rev1", max_rounds=2)
            qa = res["qa_loop"]
            self.assertGreater(qa["before_hard"], 0)
            self.assertEqual(res["hard_count"], 0, f"Stage 08 did not clear hard clashes: {res}")
            self.assertTrue(qa["ok"])

    def test_stage10_handover_qa_loop_and_autofix_preserves_fresh_vlm_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir, _ = self._seed_project(
                tmp,
                {"id": "p_s10", "name": "Test S10", "width_m": 12.0, "depth_m": 10.0, "floors": 1, "roof_type": "nhat", "bedrooms": 3},
            )
            res = pipeline_qa_loop.run_stage10_handover_qa_loop(
                pdir,
                "rev1",
                execution_mode="deterministic",
                enable_vlm=False,
                run_cold_sla_check=True,
                max_rounds=1,
                run_role7=True,
            )
            self.assertTrue(res["release_ready"], f"Stage 10 not release ready: {res}")
            self.assertEqual(res["score_100"], 100.0)
            self.assertEqual(res["role7_score"], 100.0)
            self.assertTrue(os.path.isfile(str(res["zip_path"])))
            self.assertTrue(os.path.isfile(os.path.join(pdir, "revisions", "rev1", "build", "pipeline_qa_loop.json")))

            # Simulate an already-fresh VLM audit written after the PDFs -> autofix_handover_blockers MUST preserve it
            from ai_architect_backend.arch.dossier.vlm_sheet_critic import run_vlm_dossier_visual_audit
            run_vlm_dossier_visual_audit(pdir, "rev1", enable_vlm=False)
            vis_path = os.path.join(pdir, "revisions", "rev1", "drawings", "dossier_visual_audit.json")
            with open(vis_path, encoding="utf-8") as vf:
                vis_doc = json.load(vf)
            vis_doc["vlm_used"] = True
            vis_doc["vlm_score_100"] = 98.5
            vis_doc["visual_score_100"] = 99.03
            with open(vis_path, "w", encoding="utf-8") as vf:
                json.dump(vis_doc, vf, ensure_ascii=False, indent=2)

            fix_res = construction_signoff_auditor.autofix_handover_blockers(pdir, "rev1", rebuild_zip=True)
            self.assertTrue(fix_res["ok"])
            self.assertTrue((fix_res.get("sync") or {}).get("skipped_already_synced"))
            with open(vis_path, encoding="utf-8") as vf:
                vis_after = json.load(vf)
            self.assertTrue(vis_after.get("vlm_used"))
            self.assertEqual(vis_after.get("vlm_score_100"), 98.5)

    def test_stage06_activates_interior_studio_and_invalidates_render_hash(self):
        from ai_architect_backend.arch import aa_steps
        from ai_architect_backend.arch.dossier.render_bridge import spec_render_hash

        with tempfile.TemporaryDirectory() as tmp:
            pdir, spec_before = self._seed_project(
                tmp,
                {"id": "p_s06", "name": "Test S06", "width_m": 5.0, "depth_m": 15.5, "floors": 2, "roof_type": "flat", "bedrooms": 3},
            )
            h_before = spec_render_hash(spec_before)
            logs: list[str] = []
            res = aa_steps._step_06_interior_studio(pdir, "rev1", {}, logs.append)
            self.assertTrue((res.get("interior_studio") or {}).get("enabled"))
            self.assertTrue(res.get("a7_ok"))
            self.assertGreater((res.get("interior_studio") or {}).get("millwork_and_decor_count", 0), 0)

            spec_after, _ = E.load_spec(pdir, "rev1")
            h_after = spec_render_hash(spec_after)
            self.assertNotEqual(h_before, h_after)
            # WC 3-fixture parity must remain intact (toilet + basin + shower per WC)
            wc_ids = {sp["id"] for sp in spec_after["spaces"] if str(sp.get("kind") or "").lower() == "wc"}
            self.assertGreaterEqual(len(wc_ids), 1)
            for wid in wc_ids:
                skus = {str(fx.get("sku") or "").upper() for fx in spec_after["fixtures"] if fx.get("space_id") == wid}
                self.assertTrue(any("TOILET" in s for s in skus), f"Missing toilet in {wid}: {skus}")
                self.assertTrue(any("BASIN" in s for s in skus), f"Missing basin in {wid}: {skus}")
                self.assertTrue(any("SHOWER" in s for s in skus), f"Missing shower in {wid}: {skus}")


if __name__ == "__main__":
    unittest.main()
