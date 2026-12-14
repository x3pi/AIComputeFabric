"""v0.28.0 Studio-Grade Tests: Curtain-Wall Massing, Grade-A Office Interior Studio,
2D Label Collision Avoidance, Design-Process rev1 Fallback, and Auto-Studio Orchestration.
"""
import copy
import json
import os
import tempfile
import unittest
from unittest import mock

from cadfabric.arch import cad_symbols_2d, cli as arch_cli, engine, interior_studio, lib_store, nl_planner
from cadfabric.arch.arch_checks import run_all_arch_checks
from cadfabric.arch.design_process import evaluate_design_process


TOWER_PARAMS = {
    "name": "Tòa nhà Văn phòng Quốc tế Hạng A 12 tầng",
    "typology_id": "high_rise_tower",
    "building_type": "office",
    "width_mm": 20000,
    "depth_mm": 28000,
    "floors": 12,
    "front_setback_mm": 0,
    "rear_setback_mm": 2000,
    "core_strategy": "central_highrise_core",
}


class TestBugFixesAndCadSymbols(unittest.TestCase):
    def test_design_process_options_comparison_rev1_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            rev1 = os.path.join(td, "revisions", "rev1")
            rev2 = os.path.join(td, "revisions", "rev2")
            os.makedirs(rev1, exist_ok=True)
            os.makedirs(rev2, exist_ok=True)
            with open(os.path.join(rev1, "options_comparison.json"), "w", encoding="utf-8") as f:
                json.dump({
                    "candidates": [
                        {"option_id": "O1", "gfa_m2": 5000, "nla_m2": 3600, "structure": {"columns_per_typical_floor": 12, "frame_concrete_m3": 900}},
                        {"option_id": "O2", "gfa_m2": 5000, "nla_m2": 3450, "structure": {"columns_per_typical_floor": 16, "frame_concrete_m3": 780}},
                    ]
                }, f)
            spec = {"project_id": "T-REV2", "name": "Test Tower", "storeys": [{"id": "F1"}]}
            proc = evaluate_design_process(rev2, spec, {"results": []}, approvals={})
            s12 = next(s for s in proc["steps"] if s["id"] == "S1.2")
            self.assertNotEqual(s12["status"], "THIẾU_ĐẦU_RA")
            self.assertIn("2/2 phương án khác nhau thực sự", s12["note"])

    def test_find_clear_label_pos_avoids_centered_vip_table_and_lift(self):
        # Room [0, 0, 100, 100] with centered fixture [30, 30, 70, 70]
        cx, cy, overlap = cad_symbols_2d.find_clear_label_pos_pdf(
            0.0, 0.0, 100.0, 100.0, [(30.0, 30.0, 70.0, 70.0)], 28.0, 14.0
        )
        self.assertFalse(overlap)
        self.assertFalse(30.0 <= cx <= 70.0 and 30.0 <= cy <= 70.0)


class TestCurtainWallAndGradeAOffice(unittest.TestCase):
    def test_facade_profiles_library_and_office_override(self):
        fp = lib_store.load_facade_profiles()
        self.assertIn("unitized_curtain_wall", fp["profiles"])
        self.assertEqual(fp["profiles"]["unitized_curtain_wall"]["mullion_spacing_mm"], 1500)
        custom = lib_store.load_facade_profiles(spec={"facade_overrides": {"profiles": {"unitized_curtain_wall": {"fin_spacing_mm": 4500}}}})
        self.assertEqual(custom["profiles"]["unitized_curtain_wall"]["fin_spacing_mm"], 4500)

    def test_highrise_curtain_wall_and_grade_a_office_pass_all_gates(self):
        spec = nl_planner.compile_building_program_to_spec(dict(TOWER_PARAMS))
        self.assertEqual(spec.get("facade_profile"), "unitized_curtain_wall")
        fe_kinds = {fe["kind"] for fe in (spec.get("facade_elements") or [])}
        self.assertTrue({"entry_canopy", "tower_crown"}.issubset(fe_kinds))

        packs = interior_studio.load_all_interior_styles()
        self.assertIn("grade_a_office", packs)
        resolved = interior_studio.resolve_interior_style(spec=spec, request_text="Thiết kế văn phòng 12 tầng")
        self.assertEqual(resolved["id"], "grade_a_office")

        styled = interior_studio.synthesize_interior_studio(copy.deepcopy(spec), style_id="grade_a_office")
        self.assertTrue(styled["interior_studio"]["enabled"])
        self.assertEqual(styled["interior_studio"]["style_id"], "grade_a_office")
        skus = {fx["sku"] for fx in styled["fixtures"]}
        self.assertIn("FURN-LOBBY-RECEPTION-3200", skus)
        self.assertIn("FURN-LOBBY-LOUNGE-SET", skus)
        self.assertIn("FURN-OFFICE-MEETING-8SEAT", skus)
        ie_kinds = {ie["kind"] for ie in styled["interior_elements"]}
        self.assertTrue({"linear_office_ceiling", "carpet_zone", "glass_partition"}.issubset(ie_kinds))
        cam_ids = [c["id"] for c in styled["interior_cameras"]]
        self.assertEqual(cam_ids, ["05_interior_office_floor.png", "06_interior_ground_lobby.png", "07_interior_executive_meeting.png"])

        chk = run_all_arch_checks(styled, ifc_path=None)
        failed = [g["gate"] for g in chk["results"] if not g["ok"]]
        self.assertEqual(failed, [], f"Failed gates: {failed}")
        a7 = next(g for g in chk["results"] if g["gate"] == "A7_interior_ergonomics")
        self.assertTrue(a7["ok"], a7["summary"])


class TestAutoStudioAutopilot(unittest.TestCase):
    def test_run_auto_studio_chains_stages_and_stops_at_human_signoff(self):
        with tempfile.TemporaryDirectory() as td:
            spec = nl_planner.compile_building_program_to_spec(dict(TOWER_PARAMS))
            rev1_dir = os.path.join(td, "revisions", "rev1")
            os.makedirs(rev1_dir, exist_ok=True)
            with open(os.path.join(rev1_dir, "design_spec.json"), "w", encoding="utf-8") as f:
                json.dump(spec, f, ensure_ascii=False, indent=2)

            from cadfabric.arch import dashboard as _D
            _flow, _ = _D.load_flow(td)
            _flow["contract"] = "warn"                      # every stage below is mocked, so no file is written
            _D.save_flow(_flow, "project", td)
            def _fake_diff(project_dir, from_rev, to_rev, patch, **_k):      # the real one writes the new revision
                os.makedirs(os.path.join(td, "revisions", to_rev), exist_ok=True)
                with open(os.path.join(td, "revisions", to_rev, "design_spec.json"), "w", encoding="utf-8") as fo:
                    json.dump(spec, fo)
                return {"to_rev": to_rev}

            _new = mock.patch.dict(_D.STEP_FUNCS, {k: (lambda pd, rev, p, log: {}) for k in ("site", "codecheck", "coordination", "sun", "structure", "edit", "documents", "permit", "decisions")})
            _new.start()                                   # the 12-12 steps read real files; this test mocks every file-writing stage
            self.addCleanup(_new.stop)
            fake_build = {
                "checks": {"all_ok": True, "passed": 16, "total": 16, "results": []},
                "estimate_summary": {"missing_gates_count": 2},
            }
            with mock.patch.object(engine, "patch_and_diff", side_effect=_fake_diff) as p_diff, \
                 mock.patch.object(engine, "build_full_bim_package", return_value=fake_build) as p_bld, \
                 mock.patch.object(engine, "render_architectural_views", return_value={"renders": ["01.png"]}) as p_rnd, \
                 mock.patch("cadfabric.arch.archviz.pipeline.run_archviz_studio", return_value={"gates": {"all_ok": True, "passed": 10, "total": 10}, "zip_path": "avz.zip"}) as p_avz, \
                 mock.patch.object(engine, "generate_project_scorecard", return_value={"scorecard": {"overall_score_100": 93.5, "overall_status": "TỐT"}, "current_stage": "G0", "markdown_path": "sc.md", "process_markdown_path": "proc.md"}) as p_sc, \
                 mock.patch("cadfabric.arch.studio.runner.run_studio", return_value={"rounds": [{"summary": {"waiting_for_people": 4}}]}) as p_st, \
                 mock.patch.object(engine, "package_handover_zip", return_value={"zip_path": "full.zip", "files_count": 12}) as p_zip:
                with mock.patch("cadfabric.arch.dashboard.mem_available_gb", return_value=64.0):
                    res = engine.run_auto_studio(project_dir=td, rev="rev1", to_rev="rev2", samples=32, archviz_mode="hero", offline=True)

            self.assertTrue(res["ok"])
            self.assertEqual(res["active_rev"], "rev2")
            self.assertEqual(res["interior_style"], "grade_a_office")
            self.assertTrue(res["human_signoff_required"])
            self.assertEqual(res["pending_approval_roles"], ["architect", "structural", "mep", "qs"])
            p_diff.assert_called_once()
            p_bld.assert_called_once()
            p_rnd.assert_called_once()
            p_avz.assert_called_once()
            p_sc.assert_called_once()
            p_st.assert_called_once()
            p_zip.assert_called_once()

    def test_brief_is_kept_in_inputs_before_planning_and_a_person_written_one_is_not_overwritten(self):
        class Stop(Exception):
            pass
        for existing in (None, "đề bài viết tay của người"):
            with tempfile.TemporaryDirectory() as td:
                bp = os.path.join(td, "inputs", "brief.txt")
                if existing:
                    os.makedirs(os.path.dirname(bp))
                    open(bp, "w", encoding="utf-8").write(existing)
                seen = {}

                def plan(brief, project_dir, profile):
                    seen["text"] = open(bp, encoding="utf-8").read().strip()
                    raise Stop()
                with self.assertRaises(Stop):
                    engine.run_auto_studio(project_dir=td, brief="Nhà hàng bánh cuốn 3 tầng", plan_fn=plan)
                self.assertEqual(seen["text"], existing or "Nhà hàng bánh cuốn 3 tầng")

    def test_cli_auto_studio_subcommand_parses_and_invokes(self):
        with mock.patch.object(engine, "run_auto_studio", return_value={"ok": True, "active_rev": "rev3"}) as m_run:
            rc = arch_cli.main(["auto-studio", "--project", "/tmp/demo_p", "--rev", "rev2", "--to-rev", "rev3", "--style", "grade_a_office", "--archviz", "hero", "--offline"])
            self.assertEqual(rc, 0)
            m_run.assert_called_once()
            kw = m_run.call_args.kwargs
            self.assertEqual(kw["rev"], "rev2")
            self.assertEqual(kw["to_rev"], "rev3")
            self.assertEqual(kw["style"], "grade_a_office")
            self.assertEqual(kw["archviz_mode"], "hero")
            self.assertTrue(kw["offline"])

    def test_typology_chieu_cao_tang_not_high_rise(self):
        from cadfabric.arch import typology_registry
        self.assertEqual(
            typology_registry.resolve_typology("", "Thiết kế nhà hàng bánh cuốn 4 tầng, chiều cao tầng 1 là 4.2m")["id"],
            "fnb_shophouse",
        )
        self.assertEqual(
            typology_registry.resolve_typology("", "Thiết kế tòa nhà cao tầng văn phòng 12 tầng")["id"],
            "high_rise_tower",
        )


if __name__ == "__main__":
    unittest.main()

