"""Targeted regression suite covering 10-stage AI Architect fixes & contracts."""
import json
import os
import tempfile
import unittest
import zipfile

from ai_architect_backend.arch import (
    aa_house_types,
    aa_intake,
    aa_steps,
    aa_template_3d,
    bim_params,
    cost_vn,
    engine,
    floorplan_sync,
    flow_locks,
    interior_pins,
    mep_clash_fix,
    qto_engine,
)


class TestAiArchitectWorkflowE2E(unittest.TestCase):
    def test_hyphen_underscore_id_normalization(self):
        h1 = aa_house_types.resolve_house_type_id({"houseTypeId": "biet-thu-hien-dai"})
        h2 = aa_house_types.resolve_house_type_id({"houseTypeId": "biet_thu_hien_dai"})
        self.assertEqual(h1, h2)
        a1 = aa_template_3d.resolve_archetype_id("townhouse-3f", None)
        a2 = aa_template_3d.resolve_archetype_id("townhouse_3f", None)
        self.assertEqual(a1, a2)

    def test_floorplan_zero_rooms_add_floor_and_codecheck_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp, {"name": "FP Sync Regression", "landWidth": 5.0, "landLength": 16.0, "floors": 2}
            )
            pdir = created["projectDir"]
            res = floorplan_sync.sync_floorplan_2d_to_spec(
                pdir,
                "rev1",
                {
                    "buildingWidth": 5.0,
                    "buildingLength": 16.0,
                    "floors": [
                        {"floorNumber": 1, "rooms": [], "walls": [], "openings": []},
                        {"floorNumber": 4, "rooms": [], "walls": [], "openings": []},
                    ],
                },
                freeze_architecture=False,
            )
            self.assertTrue(res["ok"])
            spec, _ = engine.load_spec(pdir, "rev1")
            non_roof = [s for s in spec["storeys"] if not s.get("is_roof") and s.get("id") != "ROOF"]
            self.assertEqual(len(non_roof), 4)
            self.assertTrue(os.path.isfile(os.path.join(pdir, "revisions", "rev1", "build", "codecheck.json")))
            self.assertTrue(os.path.isfile(os.path.join(pdir, "revisions", "rev1", "build", "check_report.json")))

    def test_bim_params_sill_balcony_skylight_and_locks(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp, {"name": "BIM Params & Locks", "landWidth": 5.0, "landLength": 16.0, "floors": 2}
            )
            pdir = created["projectDir"]
            res = bim_params.apply_bim_parametric_sliders(
                pdir,
                "rev1",
                {"windowSillHeight": 1050, "balconyDepth": 1.6, "skylightArea": 3.2},
                rebuild_ifc=False,
            )
            self.assertTrue(res["ok"])
            spec, _ = engine.load_spec(pdir, "rev1")
            wins = [op for op in spec.get("openings") or [] if op.get("kind") == "window"]
            self.assertTrue(wins)
            for w in wins:
                self.assertEqual(w.get("sill_mm"), 1050)
                self.assertEqual(w.get("sill_height_mm"), 1050)
            roof_slabs = [sb for sb in spec.get("slabs") or [] if sb.get("storey_id") == "ROOF"]
            if roof_slabs:
                self.assertTrue(roof_slabs[0].get("void_rects_mm"))

            flow_locks.set_lock(pdir, "roof", by="KTS", note="Chốt hệ mái")
            with self.assertRaises(ValueError):
                bim_params.apply_bim_parametric_sliders(pdir, "rev1", {"parapetHeight": 1500})

    def test_mep_deliverables_qto_concrete_grade_and_snapshot_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp, {"name": "MEP & QTO Regression", "landWidth": 6.0, "landLength": 18.0, "floors": 3, "houseTypeId": "biet-thu"}
            )
            pdir = created["projectDir"]
            rdir = os.path.join(pdir, "revisions", "rev1")

            # Stage 6 manifest & Stage 8 clash deliverables
            man_res = interior_pins.update_scene_manifest_pins(pdir, "rev1")
            self.assertTrue(man_res["syncedManifest"])
            self.assertTrue(os.path.isfile(os.path.join(rdir, "archviz", "scene", "scene_manifest.json")))

            chk = mep_clash_fix.check_mep_clashes(pdir, "rev1", force_detect=True)
            self.assertTrue(chk["ok"])
            self.assertTrue(os.path.isfile(os.path.join(rdir, "build", "clash_report.json")))
            self.assertTrue(os.path.isfile(os.path.join(rdir, "build", "clash_report.csv")))
            self.assertTrue(os.path.isfile(os.path.join(rdir, "build", "clash.bcf")))

            # Concrete grade propagation & Null != 0
            spec, spath = engine.load_spec(pdir, "rev1")
            qto_base = qto_engine.compute_project_qto(spec)
            est_base = cost_vn.estimate_project_cost(spec, qto_base)

            spec.setdefault("engineering_overrides", {})["structure"] = {
                "foundation_type": "coc",
                "concrete_grade": "M350",
                "steel_grade": "CB500-V",
            }
            with open(spath, "w", encoding="utf-8") as f:
                json.dump(spec, f, ensure_ascii=False, indent=2)
            qto_350 = qto_engine.compute_project_qto(spec)
            est_350 = cost_vn.estimate_project_cost(spec, qto_350)
            self.assertGreater(
                est_350["mode_2_detailed_boq_summary"]["by_wbs_known_vnd"]["02_STRUCTURE"],
                est_base["mode_2_detailed_boq_summary"]["by_wbs_known_vnd"]["02_STRUCTURE"],
            )
            missing_rebar = next(r for r in qto_350["qto_records"] if r["work_code"] == "STRUCTURAL_REBAR_UNSPECIFIED")
            self.assertIsNone(missing_rebar["qty"])
            for fe in spec.get("facade_elements") or []:
                if "STONE_PILASTER" in str(fe.get("id")):
                    self.assertEqual(fe["work_code"], "FACADE_STONE_CLADDING_M2")

            # Approvals + revision snapshot excludes approvals & flow/
            engine.record_role_approval(pdir, "rev1", "architect", "KTS. Test", license_id="KTS-01")
            os.makedirs(os.path.join(rdir, "flow"), exist_ok=True)
            with open(os.path.join(rdir, "flow", "state.json"), "w", encoding="utf-8") as f:
                json.dump({"steps": {}}, f)
            snap = aa_house_types.create_project_revision_snapshot(pdir, "rev1", label="Pa 2")
            rev2_dir = os.path.join(pdir, "revisions", snap["rev"])
            self.assertFalse(os.path.exists(os.path.join(rev2_dir, "approvals.json")))
            self.assertFalse(os.path.exists(os.path.join(rev2_dir, "flow")))

            # Freeze floorplan (Stage 4 -> codecheck.json) + Handover zip name & contents
            aa_steps.STEP_FUNCS["aa_04_floorplan_freeze"](pdir, "rev1", {}, lambda _m: None)
            pkg = aa_steps.STEP_FUNCS["aa_10_handover"](pdir, "rev1", {}, lambda _m: None)
            self.assertTrue(pkg["zip_path"].endswith("Ho_So_Ban_Giao_rev1_Full.zip"))
            self.assertTrue(os.path.isfile(pkg["zip_path"]))
            with zipfile.ZipFile(pkg["zip_path"], "r") as zf:
                names = set(zf.namelist())
            self.assertTrue(any(n.endswith("clash.bcf") for n in names))
            self.assertTrue(any(n.endswith("codecheck.json") for n in names))


if __name__ == "__main__":
    unittest.main()
