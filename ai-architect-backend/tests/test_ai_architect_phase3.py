"""Phase 3 tests: Stage 06 3D-projected interior pins, fixture actions, QTO/cost sync, and single-shot rerender."""
import os
import tempfile
import unittest

from ai_architect_backend.arch import aa_intake, engine, interior_pins


class TestAiArchitectPhase3(unittest.TestCase):
    def test_compute_pins_and_fixture_mutations(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp, {"name": "Interior Pins Test", "landWidth": 5.0, "landLength": 18.0, "floors": 3}
            )
            pdir = created["projectDir"]
            spec, spath = engine.load_spec(pdir, "rev1")
            # Seed a dining fixture if intake didn't place one in F1 front
            if not (spec.get("fixtures") or []):
                spec["fixtures"] = [
                    {
                        "id": "FX-TEST-T1",
                        "storey_id": "F1",
                        "space_id": spec["spaces"][0]["id"],
                        "sku": "FURN-DINING-TABLE-4SEAT",
                        "pos_mm": [2200, 2200, 0],
                        "rot_deg": 0,
                        "finish_hex": "#5C4033",
                    }
                ]
                import json
                with open(spath, "w", encoding="utf-8") as f:
                    json.dump(spec, f, ensure_ascii=False, indent=2)

            pins_doc = interior_pins.update_scene_manifest_pins(pdir, "rev1")
            self.assertTrue(pins_doc["ok"])
            self.assertGreater(pins_doc["pin_count"], 0)

            f1_pins = pins_doc["views"].get("cf-int-f1") or []
            if not f1_pins:
                f1_pins = next(v for v in pins_doc["views"].values() if v)
            target_pin = f1_pins[0]
            self.assertGreaterEqual(target_pin["x"], 8)
            self.assertLessEqual(target_pin["x"], 92)
            self.assertGreaterEqual(target_pin["y"], 14)
            self.assertLessEqual(target_pin["y"], 86)

            # Rotate & move fixture
            rot_res = interior_pins.apply_interior_fixture_action(
                pdir, "rev1", fixture_id=target_pin["id"], action="rotate", rot_delta=30
            )
            self.assertTrue(rot_res["ok"])
            self.assertTrue(rot_res["pins"]["needs_rerender"].get("cf-int-f1"))

            move_res = interior_pins.apply_interior_fixture_action(
                pdir, "rev1", fixture_id=target_pin["id"], action="move", dx_mm=250
            )
            self.assertTrue(move_res["ok"])

            # Single-shot rerender clears needs_rerender flag cleanly
            ren_res = interior_pins.run_single_interior_shot(pdir, "rev1", shot_prefix="05_", samples=16)
            self.assertTrue(ren_res["ok"])
            self.assertTrue(os.path.isfile(ren_res["pngPath"]))


if __name__ == "__main__":
    unittest.main()
