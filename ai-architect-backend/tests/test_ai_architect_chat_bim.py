"""Tests for live AI Architect chat-to-BIM pipeline (`chat_fast` AI + deterministic rules + 2D/3D BIM ops)."""
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from ai_architect_backend.arch import aa_chat_nlp, aa_intake, engine, flow_locks


class TestAiArchitectChatBim(unittest.TestCase):
    def _new_project(self, tmp: str) -> str:
        created = aa_intake.create_project_intake(
            tmp,
            {
                "name": "Chat BIM Upgrade",
                "houseType": "nha-pho",
                "landWidth": 5.0,
                "landLength": 16.0,
                "floors": 3,
                "bedrooms": 3,
            },
        )
        return created["projectDir"]

    def test_deterministic_architectural_details_and_2d_room_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._new_project(tmp)

            # 1. Style + facade architectural details
            r1 = aa_chat_nlp.apply_vietnamese_chat_command(
                pdir,
                "rev1",
                "đổi sang phong cách tân cổ điển, thêm cửa vòm và phào chỉ",
                stage_id=2,
                use_ai=False,
            )
            self.assertTrue(r1["ok"])
            self.assertFalse(r1.get("isQuestion"))
            spec1, _ = engine.load_spec(pdir, "rev1")
            bplan = (spec1.get("architectural_plan") or {}).get("build_plan") or {}
            self.assertEqual(bplan.get("style_id"), "tan_co_dien")
            fc = bplan.get("facade_components") or {}
            self.assertTrue(fc.get("has_arches"))
            self.assertTrue(fc.get("has_cornices"))
            tags1 = {str(e.get("tag") or "") for e in (spec1.get("blueprint_3d") or {}).get("elements") or []}
            self.assertIn("arch_trim", tags1)
            self.assertIn("floor_cornice", tags1)

            # Remove arches explicitly and verify 3D tags update cleanly
            r1b = aa_chat_nlp.apply_vietnamese_chat_command(pdir, "rev1", "bỏ vòm", stage_id=2, use_ai=False)
            self.assertTrue(r1b["ok"])
            spec1b, _ = engine.load_spec(pdir, "rev1")
            tags1b = {str(e.get("tag") or "") for e in (spec1b.get("blueprint_3d") or {}).get("elements") or []}
            self.assertNotIn("arch_trim", tags1b)

            # 2. 2D floorplan edits: open kitchen + resize room + rename room + add/remove room
            living_before = next(
                sp for sp in (spec1b.get("spaces") or [])
                if sp.get("storey_id") == "F1" and ("khach" in aa_chat_nlp._norm(sp.get("name")) or sp.get("kind") == "living")
            )
            before_d = float(living_before["rect_mm"][3])

            r2 = aa_chat_nlp.apply_vietnamese_chat_command(
                pdir,
                "rev1",
                "mở rộng phòng khách thêm 0.8m và làm bếp liên thông",
                stage_id=4,
                use_ai=False,
            )
            self.assertTrue(r2["ok"])
            spec2, _ = engine.load_spec(pdir, "rev1")
            living_after = next(sp for sp in (spec2.get("spaces") or []) if sp["id"] == living_before["id"])
            self.assertGreater(float(living_after["rect_mm"][3]), before_d)
            self.assertTrue(spec2.get("open_kitchen"))

            r3 = aa_chat_nlp.apply_vietnamese_chat_command(
                pdir,
                "rev1",
                "thêm phòng thờ ở tầng 3",
                stage_id=4,
                use_ai=False,
            )
            self.assertTrue(r3["ok"])
            spec3, _ = engine.load_spec(pdir, "rev1")
            worship = next((sp for sp in (spec3.get("spaces") or []) if sp.get("kind") == "worship"), None)
            self.assertIsNotNone(worship)
            self.assertEqual(worship["storey_id"], "F3")

            r4 = aa_chat_nlp.apply_vietnamese_chat_command(
                pdir,
                "rev1",
                "đổi tên phòng thờ thành Phòng Thờ Gia Tiên",
                stage_id=4,
                use_ai=False,
            )
            self.assertTrue(r4["ok"])
            spec4, _ = engine.load_spec(pdir, "rev1")
            self.assertTrue(any(sp.get("name") == "Phòng Thờ Gia Tiên" for sp in (spec4.get("spaces") or [])))

            r5 = aa_chat_nlp.apply_vietnamese_chat_command(
                pdir,
                "rev1",
                "bỏ phòng thờ ở tầng 3",
                stage_id=4,
                use_ai=False,
            )
            self.assertTrue(r5["ok"])
            spec5, _ = engine.load_spec(pdir, "rev1")
            self.assertFalse(any("gia tien" in aa_chat_nlp._norm(sp.get("name")) for sp in (spec5.get("spaces") or [])))
            self.assertTrue(os.path.isfile(os.path.join(engine.rev_dir(pdir, "rev1"), "cost", "estimate.json")))

    def test_chat_fast_ai_natural_edit_sanitization_and_locks(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._new_project(tmp)
            mock_payload = {
                "intent": "edit",
                "operations": [
                    {"op": "set_part_material", "part_id": "invalid_part", "hex": "#FF0000"},
                    {"op": "set_part_material", "part_id": "walls", "hex": "#F4EFE6"},
                    {"op": "set_balcony_railing", "railing_type": "iron-bars", "balcony_depth_m": 1.6},
                ],
                "plan_updates": {
                    "has_canopy": True,
                    "has_cornices": True,
                    "portico_columns": "round_classical",
                    "greenery_density": "lush",
                },
                "space_ops": [
                    {"op": "open_kitchen"},
                ],
                "has_pool": True,
                "reply_vi": "CadFabric đã nhờ Claude Haiku thêm mái che, cột tròn cổ điển và hồ bơi cho bạn.",
            }
            with patch(
                "ai_architect_backend.arch.aa_style_planner._invoke_role_model",
                return_value=(mock_payload, "claude:haiku@low", {"input": 100, "output": 50}),
            ) as m_invoke:
                res = aa_chat_nlp.apply_vietnamese_chat_command(
                    pdir,
                    "rev1",
                    "Em bố trí lại mặt tiền có mái che, cột tròn cổ điển, lan can sắt, thêm hồ bơi và làm bếp liên thông giúp anh nhé",
                    stage_id=2,
                )
            self.assertTrue(m_invoke.called)
            self.assertTrue(res["ok"])
            self.assertEqual(len(res["appliedOps"]), 2)  # invalid_part dropped cleanly
            self.assertNotIn("CadFabric", res["replyVi"])
            self.assertNotIn("Claude", res["replyVi"])
            self.assertNotIn("Haiku", res["replyVi"])

            spec, _ = engine.load_spec(pdir, "rev1")
            self.assertEqual((spec.get("exterior_config") or {}).get("railing_type"), "iron-bars")
            self.assertEqual((spec.get("exterior_config") or {}).get("balcony_depth_m"), 1.6)
            self.assertTrue((spec.get("exterior") or {}).get("hasPool"))
            tags = {str(e.get("tag") or "") for e in (spec.get("blueprint_3d") or {}).get("elements") or []}
            self.assertIn("portico_column", tags)
            self.assertIn("floor_cornice", tags)

            # Locking facade blocks AI edits that attempt facade/plan mutations
            flow_locks.set_lock(pdir, "facade", by="KTS", note="Chốt mặt tiền")
            with patch(
                "ai_architect_backend.arch.aa_style_planner._invoke_role_model",
                return_value=({"intent": "edit", "operations": [], "plan_updates": {"has_arches": True}, "reply_vi": "ok"}, "claude:haiku", {}),
            ):
                blocked = aa_chat_nlp.apply_vietnamese_chat_command(
                    pdir,
                    "rev1",
                    "Nhờ AI thiết kế lại mặt tiền thêm hệ vòm cong giúp mình",
                    stage_id=2,
                )
            self.assertFalse(blocked["ok"])
            self.assertIn("bị khóa", blocked["replyVi"])

    def test_chat_fast_ai_read_only_question_leaves_bim_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._new_project(tmp)
            _, spath = engine.load_spec(pdir, "rev1")
            with open(spath, "rb") as f:
                before_bytes = f.read()

            with patch(
                "ai_architect_backend.arch.aa_style_planner._invoke_role_model",
                return_value=(
                    {
                        "intent": "question",
                        "operations": [],
                        "plan_updates": {},
                        "space_ops": [],
                        "reply_vi": "Công trình hiện tại gồm 3 tầng trên lô đất 5×16m theo dữ liệu OpenBIM CadFabric (Sonnet).",
                    },
                    "claude:haiku@low",
                    {},
                ),
            ) as m_invoke:
                res = aa_chat_nlp.apply_vietnamese_chat_command(
                    pdir,
                    "rev1",
                    "Nhà này hiện có bao nhiêu tầng và tổng diện tích sàn khoảng bao nhiêu?",
                    stage_id=3,
                )
            self.assertTrue(m_invoke.called)
            self.assertTrue(res["ok"])
            self.assertTrue(res.get("isQuestion"))
            self.assertEqual(res["diffSummary"], [])
            self.assertNotIn("CadFabric", res["replyVi"])
            self.assertNotIn("Sonnet", res["replyVi"])
            with open(spath, "rb") as f:
                self.assertEqual(f.read(), before_bytes)

    def test_vietnamese_true_red_and_pour_accent_disambiguation(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._new_project(tmp)

            # "đổ màu đỏ cho tường" -> true red (#D62828), not maroon/grey
            r_red = aa_chat_nlp.apply_vietnamese_chat_command(
                pdir, "rev1", "đổ màu đỏ cho tường", stage_id=2, use_ai=False
            )
            self.assertTrue(r_red["ok"])
            spec_red, _ = engine.load_spec(pdir, "rev1")
            pm_red = (spec_red.get("exterior_config") or {}).get("part_materials") or {}
            self.assertEqual((pm_red.get("walls") or {}).get("colorHex"), "#D62828")
            self.assertEqual(((spec_red.get("blueprint_3d") or {}).get("palette") or {}).get("wall"), "#D62828")

            # "đổ màu xám" -> "đổ" must NOT false-trigger "đỏ"
            r_grey = aa_chat_nlp.apply_vietnamese_chat_command(
                pdir, "rev1", "đổ màu xám cho tường", stage_id=2, use_ai=False
            )
            self.assertTrue(r_grey["ok"])
            spec_grey, _ = engine.load_spec(pdir, "rev1")
            pm_grey = (spec_grey.get("exterior_config") or {}).get("part_materials") or {}
            self.assertEqual((pm_grey.get("walls") or {}).get("colorHex"), "#9EA6B0")
            self.assertEqual(((spec_grey.get("blueprint_3d") or {}).get("palette") or {}).get("wall"), "#9EA6B0")


if __name__ == "__main__":
    unittest.main()
