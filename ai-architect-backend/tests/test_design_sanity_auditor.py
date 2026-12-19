from __future__ import annotations

import base64
import io
import json
import math
import os
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from ai_architect_backend.arch import (
    bim_families,
    consultant_2d_agent,
    design_sanity_auditor,
    interior_studio,
    nl_planner,
)
from ai_architect_backend.arch.rpc_handlers import gauntlet_handover


def _local_to_world_ccw(lx: float, ly: float, rot_deg: float) -> tuple[float, float]:
    r = math.radians(rot_deg)
    return (lx * math.cos(r) - ly * math.sin(r), lx * math.sin(r) + ly * math.cos(r))


def _broken_wc_spec(*, with_dead_void: bool = False) -> dict:
    spaces = [
        {"id": "SP-F1-FRONT", "storey_id": "F1", "name": "Living", "kind": "living", "rect_mm": [200, 200, 4600, 3800]},
        {"id": "SP-F1-WC1", "storey_id": "F1", "name": "WC1", "kind": "wc", "rect_mm": [200, 4100, 1800, 2300]},
        {"id": "SP-F1-HALL", "storey_id": "F1", "name": "Hall", "kind": "stair_hall", "rect_mm": [2100, 4100, 2700, 3400 if with_dead_void else 2300]},
        {"id": "SP-F1-REAR", "storey_id": "F1", "name": "Bedroom", "kind": "bedroom", "rect_mm": [200, 7600 if with_dead_void else 6500, 4600, 3200]},
    ]
    walls = [
        {"id": "W-F1-WEST", "storey_id": "F1", "start_mm": [100, 200], "end_mm": [100, 10800], "thickness_mm": 200, "is_exterior": True},
        {"id": "W-F1-WC-SIDE", "storey_id": "F1", "start_mm": [2050, 4050], "end_mm": [2050, 6450], "thickness_mm": 100},
        {"id": "W-F1-FRONT-DIV", "storey_id": "F1", "start_mm": [200, 4050], "end_mm": [4800, 4050], "thickness_mm": 100},
        {"id": "W-F1-WC-BACK", "storey_id": "F1", "start_mm": [200, 6450], "end_mm": [2050, 6450], "thickness_mm": 100},
    ]
    openings = [
        {"id": "D-F1-WC1", "storey_id": "F1", "host_wall_id": "W-F1-WC-SIDE", "kind": "door", "sku": "DOOR-WC-ALU-750x2100", "offset_mm": 200, "width_mm": 750, "height_mm": 2100, "swing_dir": "in_pos"},
    ]
    # Deliberately absurd WC: vanity mirror floating mid-room with rot=0 right in front of the toilet!
    fixtures = [
        {"id": "FX-F1-WC-T", "storey_id": "F1", "space_id": "SP-F1-WC1", "sku": "SAN-TOILET-1PC-305", "pos_mm": [680, 5880, 0], "size_mm": [390, 700, 730], "rot_deg": 0},
        {"id": "FX-F1-WC-B", "storey_id": "F1", "space_id": "SP-F1-WC1", "sku": "SAN-BASIN-CABINET-600", "pos_mm": [680, 5050, 0], "size_mm": [600, 460, 820], "rot_deg": 0},
    ]
    return {
        "project_id": "TEST-SANITY",
        "storeys": [{"id": "F1", "name": "T1", "elevation_mm": 0, "height_mm": 3600}],
        "spaces": spaces,
        "walls": walls,
        "openings": openings,
        "fixtures": fixtures,
        "stairs": [],
    }


class TestDesignSanityAuditor(unittest.TestCase):
    def test_orientation_contract_matches_blender_ccw(self):
        targets = {"east": (1.0, 0.0), "west": (-1.0, 0.0), "north": (0.0, 1.0), "south": (0.0, -1.0)}
        skus = (
            "SAN-TOILET-1PC-305",
            "SAN-BASIN-CABINET-600",
            "FURN-BED-DOUBLE-1800",
            "FURN-SOFA-LIVING-SET",
            "FURN-WARDROBE-GLASS-2400",
            "KIT-HOME-CABINET-2800",
            "FURN-TV-WALL-CONSOLE-2800",
            "FURN-ALTAR-HERITAGE-1750",
        )
        for sku in skus:
            bx0, by0 = bim_families.fixture_back_local_vec(sku)
            for side, (tx, ty) in targets.items():
                rot = bim_families.rot_deg_for_back_wall(sku, side)
                wx, wy = _local_to_world_ccw(bx0, by0, rot)
                self.assertAlmostEqual(wx, tx, places=4, msg=f"{sku} -> {side} rot={rot}")
                self.assertAlmostEqual(wy, ty, places=4, msg=f"{sku} -> {side} rot={rot}")
                (bvec, fvec) = bim_families.fixture_world_back_front_vecs(sku, rot)
                self.assertAlmostEqual(bvec[0], tx, places=4)
                self.assertAlmostEqual(bvec[1], ty, places=4)
                self.assertAlmostEqual(fvec[0], -tx, places=4)
                self.assertAlmostEqual(fvec[1], -ty, places=4)

    def test_detects_floating_mirror_blocked_toilet_and_dead_void(self):
        spec = _broken_wc_spec(with_dead_void=True)
        res = design_sanity_auditor.audit_design_sanity(spec, auto_repair=False)
        self.assertFalse(res["ok"])
        codes = {i["code"] for i in res["issues"] if i["severity"] == "error"}
        self.assertIn("FLOATING_BACK_FIXTURE", codes)
        self.assertIn("BLOCKED_FRONT_APPROACH", codes)
        self.assertIn("DEAD_VOID_WASTE", codes)

    def test_autofix_repairs_broken_wc_to_zero_errors(self):
        spec = _broken_wc_spec(with_dead_void=False)
        res = design_sanity_auditor.autofix_design_sanity(spec)
        self.assertTrue(res["ok"], f"Expected 0 errors after autofix, got: {res['issues']}")
        self.assertIn("SP-F1-WC1", res["repairedRooms"])
        self.assertEqual(res["errorCount"], 0)

    def test_fresh_nl_planner_1f_2f_3f_zero_dead_voids_zero_sanity_errors(self):
        cases = [
            ("V1F", {"name": "Nha Vuon 1F", "site_width_mm": 12000, "site_depth_mm": 10000, "floors": 1, "front_setback_mm": 0, "rear_setback_mm": 1000, "building_type": "residential"}),
            ("T2F", {"name": "Nha Pho 2F", "site_width_mm": 5000, "site_depth_mm": 15500, "floors": 2, "front_setback_mm": 1200, "rear_setback_mm": 1000, "building_type": "residential"}),
            ("V3F", {"name": "Biet Thu 3F", "site_width_mm": 9000, "site_depth_mm": 16000, "floors": 3, "front_setback_mm": 2000, "rear_setback_mm": 1500, "building_type": "residential"}),
        ]
        for pid, params in cases:
            spec = nl_planner.compile_building_program_to_spec(params, project_id=pid)
            spec = interior_studio.synthesize_interior_studio(spec)
            ds = design_sanity_auditor.audit_design_sanity(spec)
            self.assertTrue(ds["ok"], f"{pid} failed S1..S7: {ds['issues']}")
            self.assertEqual(ds["byGate"]["S5_no_dead_voids"], [], f"{pid} has dead voids!")

    def test_contract_2d_sanity_detects_dead_void_and_exterior_wc_door(self):
        contract = {
            "rooms": [
                {"id": "SP-F1-LIV", "name": "Living", "kind": "living", "x_norm": 0.05, "y_norm": 0.55, "w_norm": 0.90, "h_norm": 0.40},
                {"id": "SP-F1-WC", "name": "WC", "kind": "wc", "x_norm": 0.05, "y_norm": 0.30, "w_norm": 0.35, "h_norm": 0.25},
                {"id": "SP-F1-BED", "name": "Bed", "kind": "bedroom", "x_norm": 0.05, "y_norm": 0.05, "w_norm": 0.90, "h_norm": 0.20},
            ],
            "wall_openings": [
                {"room": "SP-F1-WC", "wall": "left", "kind": "exterior_solid_door", "is_walkthrough_door": True},
            ],
        }
        res = design_sanity_auditor.audit_contract_sanity_2d(contract, 8.0, 10.0)
        self.assertFalse(res["ok"])
        codes = {i["code"] for i in res["issues"]}
        self.assertIn("DEAD_VOID_WASTE", codes)
        self.assertIn("WC_EXTERIOR_DOOR", codes)

    def test_consult_2d_returns_ai_3d_preview_and_saves_approved_artifact(self):
        with tempfile.TemporaryDirectory() as td:
            in_dir = os.path.join(td, "inputs")
            os.makedirs(in_dir, exist_ok=True)
            fake_img = os.path.join(td, "fake_3d.png")
            Image.new("RGB", (64, 48), (210, 225, 240)).save(fake_img, "PNG")
            mock_reply = json.dumps({
                "reply_vi": "Đề xuất mặt bằng 2D gọn gàng.",
                "suggested_quick_replies": ["Giữ nguyên"],
                "feasibility_report": {"has_conflicts": False, "contradictions": []},
                "spatial_contract": {
                    "rooms": [
                        {"id": "SP-F1-LIV", "storey_id": "F1", "name": "Phòng khách", "kind": "living", "x_norm": 0.04, "y_norm": 0.50, "w_norm": 0.92, "h_norm": 0.46, "x": 0.32, "y": 4.0, "w": 7.36, "h": 3.68},
                        {"id": "SP-F1-BED", "storey_id": "F1", "name": "Phòng ngủ", "kind": "bedroom", "x_norm": 0.04, "y_norm": 0.04, "w_norm": 0.92, "h_norm": 0.46, "x": 0.32, "y": 0.32, "w": 7.36, "h": 3.68},
                    ],
                    "wall_openings": [
                        {"storey_id": "F1", "wall": "front", "kind": "arch_door", "is_walkthrough_door": True, "sill_m": 0.0, "width_m": 1.6, "height_m": 2.4, "u0_norm": 0.4, "u1_norm": 0.6, "room": "SP-F1-LIV"},
                    ],
                    "interior_doors": [
                        {"storey_id": "F1", "id": "D1", "from_room": "SP-F1-LIV", "to_room": "SP-F1-BED", "width_m": 0.9, "kind": "hinged_door"},
                    ],
                    "room_fixtures": [],
                },
            })
            with (
                patch("ai_architect_backend.arch.gauntlet_visual_pilot._run_vlm_cli", return_value=(True, mock_reply, 0.1)),
                patch("ai_architect_backend.arch.gauntlet_backend._run_agy_prompt", return_value=(True, json.dumps({"concept_3d": fake_img}))),
            ):
                res = consultant_2d_agent.consult_2d_concept(
                    land_width_m=8.0,
                    land_length_m=8.0,
                    floors=1,
                    project_dir=td,
                    generate_3d_preview=True,
                )
            self.assertTrue(res["ok"])
            self.assertTrue((res.get("concept3dDataUrl") or "").startswith("data:image/png;base64,"))
            self.assertTrue(res.get("concept3dPath") and os.path.isfile(res["concept3dPath"]))
            self.assertIn("designSanity", res)

            dec = gauntlet_handover._save_feasibility_decision(
                {
                    "project_dir": td,
                    "rev": "rev1",
                    "mode": "approve_harmonized",
                    "approved_spatial_contract": res["spatialContract"],
                    "plan2d_data_url": res["plan2dDataUrl"],
                    "concept3d_data_url": res["concept3dDataUrl"],
                },
                lambda *_a, **_kw: None,
            )
            self.assertTrue(dec["ok"])
            self.assertTrue(os.path.isfile(os.path.join(in_dir, "concept_3d_preview_approved.png")))
            self.assertTrue(os.path.isfile(os.path.join(in_dir, "concept_2d_plan_approved.png")))


if __name__ == "__main__":
    unittest.main()
