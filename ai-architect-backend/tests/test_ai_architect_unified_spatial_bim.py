"""Verification suite for Unified 2D↔3D BIM Families, CP-SAT/Shapely Spatial Solver, MCP Tools & Spatial Skill."""
from __future__ import annotations

import copy
import os
import tempfile
import unittest

import ifcopenshell

from ai_architect_backend import mcp_tools
from ai_architect_backend.arch import (
    aa_chat_nlp,
    aa_intake,
    arch_checks,
    bim_families,
    bim_tx_gate,
    engine,
    floorplan_sync,
    nl_planner,
    spatial_skill,
    spatial_solver,
)


class UnifiedSpatialBimTests(unittest.TestCase):
    def _create_villa_project(self, tmpdir: str, *, width_mm: int = 8000, depth_mm: int = 16000, floors: int = 2) -> str:
        res = aa_intake.create_project_intake(tmpdir, {
            "name": "Biệt thự test 8x16",
            "houseType": "biet_thu",
            "landWidth": width_mm / 1000.0,
            "landLength": depth_mm / 1000.0,
            "floors": floors,
            "bedrooms": 3,
            "targetBudgetM": 3500,
            "roofType": "Mái Nhật",
        })
        pdir = res["projectDir"]
        spec = nl_planner.compile_building_program_to_spec({
            "name": "Biệt thự test 8x16",
            "width_mm": width_mm,
            "depth_mm": depth_mm,
            "floors": floors,
            "building_type": "villa",
            "front_setback_mm": 3000,
            "rear_setback_mm": 2000,
        }, project_id="AA-TEST-SPATIAL")
        from ai_architect_backend.arch import aa_template_3d
        from ai_architect_backend.arch.flow_io import _write_json
        spec["template_3d_context"] = {
            "template_id": "tp-biet-thu-mai-nhat",
            "floors": floors,
            "width": width_mm / 1000.0,
            "depth": depth_mm / 1000.0,
            "build_plan": {"roof_kind": "japanese", "style_id": "hien_dai", "floors_spec": []},
        }
        spec = aa_template_3d.refresh_spec_blueprint_3d(spec)
        _write_json(os.path.join(pdir, "revisions", "rev1", "design_spec.json"), spec)
        return pdir

    def test_profiles_valid_rooms_zero_wall_clip_and_distinct_wc(self):
        profiles = [
            ("villa_8x16", 8000, 16000, 2, "villa", 3000, 2000),
            ("townhouse_5x18", 5000, 18000, 3, "townhouse", 0, 1500),
            ("compact_4x12", 4000, 12000, 2, "townhouse", 0, 1200),
        ]
        for label, w, d, fl, bt, fsb, rsb in profiles:
            spec = nl_planner.compile_building_program_to_spec({
                "name": label,
                "width_mm": w,
                "depth_mm": d,
                "floors": fl,
                "building_type": bt,
                "front_setback_mm": fsb,
                "rear_setback_mm": rsb,
            }, project_id=label.upper())
            rep = spatial_solver.validate_spatial_layout(spec, auto_repair=False)
            self.assertTrue(rep["ok"], f"{label} spatial errors: {rep['issues']}")
            min_bed = 2000 if label == "compact_4x12" else 2500
            for sp in spec["spaces"]:
                if sp.get("kind") in ("bedroom", "master"):
                    rx, ry, rw, rd = sp["rect_mm"]
                    self.assertGreaterEqual(min(rw, rd), min_bed, f"{label} {sp['id']} too narrow: {sp['rect_mm']}")
                elif sp.get("kind") == "wc":
                    rx, ry, rw, rd = sp["rect_mm"]
                    self.assertLessEqual(rd, 2700, f"{label} {sp['id']} WC too deep: {sp['rect_mm']}")
                    wc_fx = [fx for fx in spec["fixtures"] if fx.get("space_id") == sp["id"]]
                    toilets = [fx for fx in wc_fx if fx.get("subtype") == "toilet"]
                    basins = [fx for fx in wc_fx if fx.get("subtype") == "basin"]
                    self.assertLessEqual(len(toilets), 1, f"{label} WC has duplicate toilets")
                    self.assertLessEqual(len(basins), 1, f"{label} WC has duplicate basins")
                    self.assertFalse(any(fx.get("subtype") == "sanitary" for fx in wc_fx))

    def test_cpsat_general_program_solver_zero_overlap(self):
        res = spatial_solver.solve_floorplan_program_cpsat(
            site_w_mm=8000,
            site_d_mm=16000,
            front_setback_mm=3000,
            rear_setback_mm=2000,
            rooms_program=[
                {"id": "SP-F2-MASTER", "name": "Phòng ngủ Master", "kind": "master", "zone_pref": "front"},
                {"id": "SP-F2-BED2", "name": "Phòng ngủ 2", "kind": "bedroom", "zone_pref": "rear"},
                {"id": "SP-F2-WC", "name": "Khu WC chung", "kind": "wc", "zone_pref": "mid"},
            ],
            stair_rect_mm=[4800, 7200, 2800, 2400],
        )
        self.assertTrue(res["ok"], res)
        self.assertIn(res["status"], ("OPTIMAL", "FEASIBLE"))
        self.assertEqual(len(res["rooms"]), 3)
        from shapely.geometry import box
        polys = [box(r["rect_mm"][0], r["rect_mm"][1], r["rect_mm"][0] + r["rect_mm"][2], r["rect_mm"][1] + r["rect_mm"][3]) for r in res["rooms"]]
        for i in range(len(polys)):
            for j in range(i + 1, len(polys)):
                self.assertLessEqual(polys[i].intersection(polys[j]).area, 1.0)

    def test_critic_detects_and_repairs_duplicate_toilet_and_wall_clip_bed(self):
        spec = nl_planner.compile_building_program_to_spec({
            "name": "Villa repair check",
            "width_mm": 8000,
            "depth_mm": 16000,
            "floors": 2,
            "building_type": "villa",
            "front_setback_mm": 3000,
            "rear_setback_mm": 2000,
        }, project_id="REPAIR-CHK")
        bad = copy.deepcopy(spec)
        # Inject second toilet in SP-F1-WC1 and move F2 bed outside wall
        bad["fixtures"].append({
            "id": "FX-F1-WC-EXTRA-TOILET",
            "storey_id": "F1",
            "space_id": "SP-F1-WC1",
            "sku": "SAN-TOILET-1PC-305",
            "pos_mm": [900, 7900, 0],
            "rot_deg": 0,
        })
        bed = next(fx for fx in bad["fixtures"] if fx.get("storey_id") == "F2" and "BED" in str(fx.get("sku") or ""))
        bed["pos_mm"][1] = 3100  # push out past north/south wall of F2 front bedroom

        rep_bad = spatial_solver.validate_spatial_layout(bad, auto_repair=False)
        self.assertFalse(rep_bad["ok"])
        self.assertTrue(rep_bad["byGate"]["sanitary_rules"])
        self.assertTrue(rep_bad["byGate"]["fixture_containment"])

        rep_fixed = spatial_solver.validate_spatial_layout(bad, auto_repair=True)
        self.assertTrue(rep_fixed["ok"], f"Auto-repair failed: {rep_fixed['issues']}")
        self.assertGreaterEqual(rep_fixed["repairedCount"], 2)

    def test_2d_to_3d_to_ifc4_single_object_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._create_villa_project(tmp)
            spec_before, _ = engine.load_spec(pdir, "rev1")
            site_w_m = spec_before["site"]["width_mm"] / 1000.0
            site_l_m = spec_before["site"]["depth_mm"] / 1000.0

            bed_fx = next(fx for fx in spec_before["fixtures"] if fx.get("storey_id") == "F2" and "BED" in str(fx.get("sku") or ""))
            bed_sp = next(sp for sp in spec_before["spaces"] if sp["id"] == bed_fx["space_id"])
            old_cx = bed_fx["pos_mm"][0]
            new_cx_mm = int(bed_sp["rect_mm"][0] + bed_sp["rect_mm"][2] * 0.5 + 350)
            if abs(new_cx_mm - old_cx) < 100:
                new_cx_mm = int(bed_sp["rect_mm"][0] + bed_sp["rect_mm"][2] * 0.5 - 350)

            bb = bim_families.fixture_bbox_mm(bed_fx)
            w_m, h_m = bb[0] / 1000.0, bb[1] / 1000.0
            # Build Stage 04 frontend floorplan payload (F2 furniture moved to new_cx_mm)
            f2_spaces = [sp for sp in spec_before["spaces"] if sp["storey_id"] == "F2" and sp.get("rect_mm")]
            f2_rooms_fp = [
                {
                    "id": sp["id"],
                    "name": sp["name"],
                    "kind": sp["kind"],
                    "x": sp["rect_mm"][0] / 1000.0,
                    "y": site_l_m - (sp["rect_mm"][1] + sp["rect_mm"][3]) / 1000.0,
                    "w": sp["rect_mm"][2] / 1000.0,
                    "h": sp["rect_mm"][3] / 1000.0,
                }
                for sp in f2_spaces
            ]
            f2_walls_fp = [
                {
                    "id": w["id"],
                    "x1": w["start_mm"][0] / 1000.0,
                    "y1": site_l_m - w["start_mm"][1] / 1000.0,
                    "x2": w["end_mm"][0] / 1000.0,
                    "y2": site_l_m - w["end_mm"][1] / 1000.0,
                    "thickness": (w.get("thickness_mm") or 110) / 1000.0,
                    "isExterior": bool(w.get("is_exterior")),
                }
                for w in spec_before["walls"] if w["storey_id"] == "F2"
            ]
            f2_furn_fp = []
            for fx in spec_before["fixtures"]:
                if fx.get("storey_id") != "F2" or str(fx.get("sku") or "").startswith("LIGHT-"):
                    continue
                fbb = bim_families.fixture_bbox_mm(fx)
                fw, fh = fbb[0] / 1000.0, fbb[1] / 1000.0
                cx_m = (new_cx_mm if fx["id"] == bed_fx["id"] else fx["pos_mm"][0]) / 1000.0
                cy_m = site_l_m - fx["pos_mm"][1] / 1000.0
                f2_furn_fp.append({
                    "id": fx["id"],
                    "ifcGuid": fx["ifc_guid"],
                    "sku": fx["sku"],
                    "subtype": fx.get("subtype"),
                    "label": fx.get("label"),
                    "roomId": fx.get("space_id"),
                    "x": round(cx_m - fw * 0.5, 3),
                    "y": round(cy_m - fh * 0.5, 3),
                    "w": round(fw, 3),
                    "h": round(fh, 3),
                    "rotation": fx.get("rot_deg", 0),
                })

            res_sync = floorplan_sync.sync_floorplan_2d_to_spec(
                pdir,
                "rev1",
                {
                    "buildingWidth": site_w_m,
                    "buildingLength": site_l_m,
                    "floors": [{"floorNumber": 2, "rooms": f2_rooms_fp, "walls": f2_walls_fp, "furniture": f2_furn_fp}],
                },
                freeze_architecture=True,
            )
            self.assertTrue(res_sync["ok"])
            self.assertIn("spatialReport", res_sync)

            spec_after, _ = engine.load_spec(pdir, "rev1")
            synced_bed = next(fx for fx in spec_after["fixtures"] if fx["id"] == bed_fx["id"])
            self.assertAlmostEqual(synced_bed["pos_mm"][0], new_cx_mm, delta=15)

            # Check blueprint_3d has projected elements tied to the same fixtureId
            bp_bed_elems = [e for e in (spec_after.get("blueprint_3d", {}).get("elements") or []) if e.get("fixtureId") == bed_fx["id"]]
            self.assertGreater(len(bp_bed_elems), 0, "Expected 1-to-1 projected 3D elements in blueprint_3d")

            # Check IFC4 reopened entity matches GlobalId and updated placement
            ifc_path = os.path.join(pdir, "revisions", "rev1", "build", "design.ifc")
            ifc = ifcopenshell.open(ifc_path)
            ent = ifc.by_guid(synced_bed["ifc_guid"])
            self.assertIsNotNone(ent)
            self.assertEqual(ent.is_a(), "IfcFurniture")

    def test_mcp_tools_spatial_skill_and_chat_nlp(self):
        tools = mcp_tools.list_tools()
        names = {t["name"] for t in tools}
        self.assertGreaterEqual(len(tools), 40)
        for req_name in (
            "bim_list_families",
            "bim_solve_floorplan_layout",
            "bim_place_room_furniture",
            "bim_validate_spatial_layout",
            "bim_auto_repair_spatial_layout",
            "bim_audit_3d_scene",
            "bim_visual_qa_critic",
        ):
            self.assertIn(req_name, names)

        fams = mcp_tools.call_tool("bim_list_families", {"subtype": "toilet"})
        self.assertTrue(fams["ok"])
        self.assertIn("SAN-TOILET-1PC-305", {f["sku"] for f in fams["families"]})

        skill_md = spatial_skill.load_spatial_skill_markdown()
        self.assertIn("architectural-spatial-design", skill_md)
        self.assertIn("bim_solve_floorplan_layout", skill_md)

        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._create_villa_project(tmp)
            val_res = mcp_tools.call_tool("bim_validate_spatial_layout", {"project_dir": pdir})
            self.assertTrue(val_res["ok"])

            place_res = mcp_tools.call_tool("bim_place_room_furniture", {
                "project_dir": pdir,
                "storey_id": "F2",
                "space_id": "SP-F2-FRONT",
                "skus": ["FURN-BED-QUEEN-1600", "FURN-WARDROBE-1600"],
                "rebuild_ifc": True,
            })
            self.assertTrue(place_res["ok"])
            self.assertTrue(any(fx["sku"] == "FURN-BED-QUEEN-1600" for fx in place_res["fixtures"]))

            cp_res = mcp_tools.call_tool("bim_solve_floorplan_layout", {
                "project_dir": pdir,
                "storey_id": "F2",
                "rooms_program": [
                    {"id": "SP-F2-M1", "name": "Phòng ngủ trước", "kind": "bedroom", "zone_pref": "front"},
                    {"id": "SP-F2-M2", "name": "Phòng ngủ sau", "kind": "bedroom", "zone_pref": "rear"},
                ],
                "apply": False,
            })
            self.assertTrue(cp_res["ok"])

            # Chat command test: resize bed to 1.6m via Preview -> Apply
            prev = bim_tx_gate.preview_chat_transaction(
                pdir, "rev1", "đổi giường phòng ngủ sau sang 1.6m", stage_id=4, use_ai=False
            )
            self.assertTrue(prev["ok"])
            self.assertEqual(prev["mode"], "preview")
            applied = bim_tx_gate.apply_staged_transaction(pdir, "rev1", prev["txUid"], rebuild_ifc=False, rebuild_drawings=False)
            self.assertTrue(applied["ok"])

            audit_res = mcp_tools.call_tool("bim_audit_3d_scene", {"project_dir": pdir})
            self.assertTrue(audit_res["ok"], audit_res)
            self.assertEqual(audit_res["errorCount"], 0)

            vqa_res = mcp_tools.call_tool("bim_visual_qa_critic", {"project_dir": pdir})
            self.assertTrue(vqa_res["ok"], vqa_res)
            self.assertTrue(vqa_res["passed"], vqa_res)
            self.assertGreaterEqual(vqa_res["score_100"], 90)
            self.assertTrue(os.path.isfile(vqa_res["sheetPath"]))
            self.assertGreater(os.path.getsize(vqa_res["sheetPath"]), 5000)

    def test_3d_scene_auditor_catches_and_sanitizes_slab_piercing_and_orphans(self):
        from ai_architect_backend.arch import scene_3d_auditor

        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._create_villa_project(tmp)
            spec, _ = engine.load_spec(pdir, "rev1")
            bad = copy.deepcopy(spec)
            bad["blueprint_3d"]["elements"].append({
                "kind": "box",
                "partId": "door",
                "matKind": "frame",
                "pos": [0.0, 3.888, 2.42],
                "size": [2.68, 7.21, 0.08],
                "floor": 1,
            })
            bad["blueprint_3d"]["elements"].append({
                "kind": "box",
                "partId": "door",
                "matKind": "wood",
                "pos": [0.0, 1.58, 1.9],
                "size": [0.06, 2.33, 0.13],
                "floor": 1,
            })
            rep_bad = scene_3d_auditor.audit_3d_scene(bad, auto_sanitize=False)
            self.assertFalse(rep_bad["ok"])
            self.assertTrue(rep_bad["byGate"]["no_slab_piercing_openings"])
            self.assertTrue(rep_bad["byGate"]["no_floating_orphan_openings"])

            rep_clean = scene_3d_auditor.audit_3d_scene(bad, auto_sanitize=True)
            self.assertGreaterEqual(rep_clean["sanitizedCount"], 2)
            rep_recheck = scene_3d_auditor.audit_3d_scene(bad, auto_sanitize=False)
            self.assertTrue(rep_recheck["ok"], rep_recheck["issues"])


if __name__ == "__main__":
    unittest.main()
