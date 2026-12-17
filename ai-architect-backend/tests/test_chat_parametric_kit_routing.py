"""Tests for flexible AI Chat -> Auto Lam & VN Smart Roof parametric kit routing."""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch

from ai_architect_backend.arch import (
    aa_chat_nlp,
    aa_intake,
    bim_history,
    bim_tx_gate,
    engine,
    flow_locks,
)
from ai_architect_backend.arch.cost_vn import estimate_project_cost
from ai_architect_backend.arch.kit import chat_router
from ai_architect_backend.arch.qto_engine import compute_project_qto


class TestChatParametricKitRouting(unittest.TestCase):
    def _new_project(self, tmp: str, *, north_angle_deg: float = 0.0) -> str:
        created = aa_intake.create_project_intake(
            tmp,
            {
                "name": "Chat Parametric Kit Routing",
                "houseType": "nha-pho",
                "landWidth": 5.2,
                "landLength": 16.0,
                "floors": 3,
                "bedrooms": 3,
                "northAngleDeg": north_angle_deg,
                "roofType": "Mái bằng",
            },
        )
        return created["projectDir"]

    def test_01_flexible_natural_phrasings_matrix(self):
        spec = {
            "floors": 3,
            "site": {"width_mm": 5200, "depth_mm": 16000, "north_angle_deg": 0.0},
            "storeys": [
                {"id": "F1", "name": "Tầng 1", "elevation_mm": 0, "height_mm": 3600},
                {"id": "F2", "name": "Tầng 2", "elevation_mm": 3600, "height_mm": 3300},
                {"id": "F3", "name": "Tầng 3", "elevation_mm": 6900, "height_mm": 3300},
            ],
            "exterior": {"roofKind": "flat", "roofHex": "#334155"},
        }

        # 1) Indirect West-sun complaint WITHOUT saying "lam"
        c1 = chat_router.parse_parametric_kit_from_text(
            "mặt tiền hướng Tây buổi chiều nắng gắt quá, xử lý che nắng giúp anh", spec
        )
        self.assertEqual(len(c1), 1)
        self.assertEqual(c1[0]["tool"], "bim_add_louver_system")
        self.assertEqual(c1[0]["params"]["blade_angle_deg"], 30.0)

        # 2) Southern VN "lầu 1" + horizontal aluminum louvers + no diacritics
        c2 = chat_router.parse_parametric_kit_from_text(
            "lap nan nhom nam ngang mau champagne lau 1 mat tien cho do choi", spec
        )
        self.assertEqual(len(c2), 1)
        p2 = c2[0]["params"]
        self.assertEqual(p2["storey_id"], "F2")
        self.assertEqual(p2["orientation"], "horizontal")
        self.assertEqual(p2["material"], "champagne_alu")
        self.assertEqual(p2["facade"], "front")

        # 3) Multi-storey alternating teak louvers with angle & spacing
        c3 = chat_router.parse_parametric_kit_from_text(
            "làm lam gỗ teak so le xoay 35 độ bước 15cm tầng 2 và 3", spec
        )
        self.assertEqual([x["params"]["storey_id"] for x in c3], ["F2", "F3"])
        self.assertEqual(c3[0]["params"]["pattern"], "alternating")
        self.assertEqual(c3[0]["params"]["material"], "teak_wood")
        self.assertEqual(c3[0]["params"]["blade_angle_deg"], 35.0)
        self.assertEqual(c3[0]["params"]["spacing_mm"], 150.0)

        # 4) Roof synonyms + tile color + pitch + overhang without colliding blade_angle
        c4 = chat_router.parse_parametric_kit_from_text(
            "thêm lam gỗ mặt tiền, đổi sang mái tứ diện kiểu Nhật ngói xanh than dốc 28 độ vươn 90cm",
            spec,
        )
        self.assertEqual([x["tool"] for x in c4], ["bim_add_louver_system", "bim_build_vn_smart_roof"])
        self.assertNotIn("blade_angle_deg", c4[0]["params"])
        rp4 = c4[1]["params"]
        self.assertEqual(rp4["roof_style"], "mai_nhat")
        self.assertEqual(rp4["tile_color_hex"], "#1E3A5F")
        self.assertEqual(rp4["pitch_deg"], 28.0)
        self.assertEqual(rp4["overhang_mm"], 900.0)

        # 5) Edit only tile color while preserving existing VN Smart Roof style
        spec_with_thai = {
            **spec,
            "vn_smart_roof": {"metrics": {"roof_style": "mai_thai", "pitch_deg": 34.0}},
            "exterior": {"roofKind": "thai", "roofHex": "#334155"},
        }
        c5 = chat_router.parse_parametric_kit_from_text("đổi màu ngói sang đỏ gạch giúp em", spec_with_thai)
        self.assertEqual(len(c5), 1)
        self.assertEqual(c5[0]["tool"], "bim_build_vn_smart_roof")
        self.assertEqual(c5[0]["params"]["roof_style"], "mai_thai")
        self.assertEqual(c5[0]["params"]["tile_color_hex"], "#A8382B")

        # 6) Louver removal
        c6 = chat_router.parse_parametric_kit_from_text("bỏ hệ lam gỗ mặt tiền đi", spec)
        self.assertEqual(len(c6), 1)
        self.assertEqual(c6[0]["tool"], "bim_remove_louver_system")

        # 7) Pure consultative question must NOT mutate BIM
        q1 = chat_router.parse_parametric_kit_from_text("Hiện tại mái Nhật hết bao nhiêu viên ngói rồi?", spec_with_thai)
        self.assertEqual(q1, [])
        q2 = chat_router.parse_parametric_kit_from_text("So sánh mái Nhật và mái Thái cái nào rẻ hơn?", spec)
        self.assertEqual(q2, [])

    def test_02_llm_chat_fast_semantic_routing_and_sanitization(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._new_project(tmp, north_angle_deg=90.0)
            # Simulate colloquial indirect prompt where LLM `chat_fast` emits `parametric_kit_calls`
            mock_ai = (
                {
                    "intent": "edit",
                    "operations": [],
                    "plan_updates": {},
                    "space_ops": [],
                    "parametric_kit_calls": [
                        {
                            "tool": "auto_lam",
                            "params": {
                                "facade": "auto",
                                "storey_id": "2",
                                "material": "wood_plastic",
                                "pattern": "alternating",
                                "blade_angle_deg": 30,
                            },
                        },
                        {
                            "tool": "smart_roof",
                            "params": {
                                "roof_style": "Mái chữ A",
                                "tile_color_hex": "#A8382B",
                                "pitch_deg": 35,
                            },
                        },
                    ],
                    "reply_vi": "AI đã bố trí lam chống nắng Tây và chuyển sang Mái Thái ngói đỏ gạch.",
                },
                "mock-chat-fast",
                {},
            )
            with patch("ai_architect_backend.arch.aa_style_planner._invoke_role_model", return_value=mock_ai):
                res = aa_chat_nlp.apply_vietnamese_chat_command(
                    pdir,
                    "rev1",
                    "nhà này ở Sài Gòn buổi trưa xế chiều chói mắt lắm, thiết kế sao cho mát và lợp ngói chóp nhọn màu đỏ nhé",
                    stage_id=2,
                    use_ai=True,
                )

            self.assertTrue(res["ok"])
            tools = [c["tool"] for c in (res.get("parametricKitApplied") or [])]
            self.assertIn("bim_add_louver_system", tools)
            self.assertIn("bim_build_vn_smart_roof", tools)

            spec, _ = engine.load_spec(pdir, "rev1")
            self.assertEqual((spec.get("vn_smart_roof") or {}).get("metrics", {}).get("roof_style"), "mai_thai")
            self.assertGreater(len(spec.get("parametric_louvers") or []), 0)
            qto = compute_project_qto(spec, pricebook_path=engine.project_pricebook(pdir))
            work_codes = {r.get("work_code") for r in qto.get("qto_records") or []}
            self.assertIn("LOUVER_SLAT_LINEAR_M", work_codes)
            self.assertIn("ROOF_TILE_UNIT_PC", work_codes)
            self.assertIn("ROOF_TRUSS_STEEL_KG", work_codes)

    def test_03_live_tx_gate_auto_apply_preview_and_lock_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._new_project(tmp, north_angle_deg=0.0)

            # 1) Indirect West-sun complaint in Workspace `execution_mode="auto"` -> auto-applies minor Auto Lam + logs SQLite
            r_lam = aa_chat_nlp.apply_vietnamese_chat_command(
                pdir,
                "rev1",
                "hướng Tây chiều nắng quá lắp thanh che nắng giúp anh",
                stage_id=2,
                use_ai=False,
                execution_mode="auto",
            )
            self.assertTrue(r_lam["ok"])
            self.assertTrue(r_lam.get("autoApplied"))
            self.assertFalse(r_lam.get("requiresConfirm"))
            tx_lam = r_lam["txUid"]

            spec_lam, _ = engine.load_spec(pdir, "rev1")
            self.assertEqual(len(spec_lam.get("parametric_louvers") or []), 1)
            # Filter guard must prevent duplicate OCP `create_facade_louver_array`
            self.assertFalse(
                any(f.get("tool_name") == "create_facade_louver_array" for f in (spec_lam.get("bim_cad_features") or []))
            )

            # 2) VN Smart Roof in `execution_mode="auto"` -> stages MAJOR Preview, does not mutate disk yet
            r_roof_prev = aa_chat_nlp.apply_vietnamese_chat_command(
                pdir,
                "rev1",
                "đổi mái sang mái Nhật ngói xanh than",
                stage_id=2,
                use_ai=False,
                execution_mode="auto",
            )
            self.assertTrue(r_roof_prev["ok"])
            self.assertTrue(r_roof_prev.get("requiresConfirm"))
            self.assertEqual(r_roof_prev.get("severity"), "major")
            spec_before_apply, _ = engine.load_spec(pdir, "rev1")
            self.assertIsNone(spec_before_apply.get("vn_smart_roof"))

            # Apply staged roof -> 3D + QTO/BOQ synced without double-counting
            r_roof_app = bim_tx_gate.apply_staged_transaction(
                pdir, "rev1", r_roof_prev["txUid"], rebuild_ifc=False, rebuild_drawings=False
            )
            self.assertTrue(r_roof_app["ok"])
            self.assertTrue(r_roof_app.get("applied"))
            spec_roof, _ = engine.load_spec(pdir, "rev1")
            self.assertEqual((spec_roof.get("vn_smart_roof") or {}).get("metrics", {}).get("roof_style"), "mai_nhat")
            self.assertEqual((spec_roof.get("exterior") or {}).get("roofHex"), "#1E3A5F")
            qto = compute_project_qto(spec_roof, pricebook_path=engine.project_pricebook(pdir))
            est = estimate_project_cost(spec_roof, qto, pricebook_path=engine.project_pricebook(pdir))
            codes = [r.get("work_code") for r in qto.get("qto_records") or []]
            self.assertEqual(codes.count("ROOF_TILE_UNIT_PC"), 1)
            self.assertEqual(codes.count("LOUVER_SLAT_LINEAR_M"), 1)
            self.assertGreater(sum(ln["line_total_vnd"] for ln in est["boq_lines"] if ln.get("work_code") == "ROOF_TILE_UNIT_PC"), 0)

            # 3) Lock roof and verify chat rejects roof changes
            flow_locks.set_lock(pdir, "roof", by="KTS", note="Chốt mái Nhật")
            r_locked = aa_chat_nlp.apply_vietnamese_chat_command(
                pdir, "rev1", "đổi sang mái Thái", stage_id=2, use_ai=False, execution_mode="auto"
            )
            self.assertFalse(r_locked["ok"])
            self.assertTrue(r_locked.get("lockedConflicts"))
            flow_locks.set_lock(pdir, "roof", by="KTS", unlock=True)

            # 4) 1-Click Rollback back to before Smart Roof keeps Auto Lam and removes Smart Roof cleanly
            rb = bim_history.rollback_to_transaction(pdir, "rev1", tx_lam, rebuild_ifc=False)
            self.assertTrue(rb["ok"])
            spec_rb, _ = engine.load_spec(pdir, "rev1")
            self.assertIsNone(spec_rb.get("vn_smart_roof"))
            self.assertEqual(len(spec_rb.get("parametric_louvers") or []), 1)


if __name__ == "__main__":
    unittest.main()
