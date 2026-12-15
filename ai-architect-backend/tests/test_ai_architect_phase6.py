"""Phase 6 tests: Vietnamese Chat NLP commands, element lock enforcement, and BIM slider NLP."""
import tempfile
import unittest

from ai_architect_backend.arch import aa_chat_nlp, aa_intake, engine, flow_locks


class TestAiArchitectPhase6(unittest.TestCase):
    def test_vietnamese_chat_nlp_and_locks(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp, {"name": "Chat NLP Test", "landWidth": 5.0, "landLength": 16.0, "floors": 3}
            )
            pdir = created["projectDir"]

            # 1. Exterior command: roof + stone facade
            r1 = aa_chat_nlp.apply_vietnamese_chat_command(pdir, "rev1", "đổi mái Nhật và ốp đá mặt tiền", stage_id=2)
            self.assertTrue(r1["ok"])
            spec1, _ = engine.load_spec(pdir, "rev1")
            self.assertEqual((spec1.get("exterior_config") or {}).get("roof_type"), "Mái Nhật")
            self.assertEqual((spec1.get("exterior_config") or {}).get("part_materials", {}).get("facade", {}).get("materialId"), "stone-marble-white")

            # 2. Height NLP command: F1 height -> 4.2m
            r2 = aa_chat_nlp.apply_vietnamese_chat_command(pdir, "rev1", "tầng 1 cao 4.2m", stage_id=5)
            self.assertTrue(r2["ok"])
            spec2, _ = engine.load_spec(pdir, "rev1")
            st_map = {s["id"]: s for s in spec2["storeys"]}
            self.assertEqual(st_map["F1"]["height_mm"], 4200)
            self.assertEqual(st_map["F2"]["elevation_mm"], 4200)

            # 3. Lock facade and verify AI chat respects lock
            flow_locks.set_lock(pdir, "facade", by="KTS. Hùng", note="Chốt vật liệu")
            r3 = aa_chat_nlp.apply_vietnamese_chat_command(pdir, "rev1", "sơn lại mặt tiền màu xám", stage_id=2)
            self.assertFalse(r3["ok"])
            self.assertTrue(r3.get("lockedConflicts"))
            self.assertIn("bị khóa", r3["replyVi"])


if __name__ == "__main__":
    unittest.main()
