"""Phase 4 tests: Stage 07 Structural TCVN Overrides (A8) & Stage 08 MEP Clash Check/Auto-Resolve."""
import json
import os
import tempfile
import unittest

from ai_architect_backend.arch import aa_intake, aa_steps, engine, mep_clash_fix, struct_presize


class TestAiArchitectPhase4(unittest.TestCase):
    def test_structure_overrides_trigger_a8_warnings_on_unsafe_combo(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp, {"name": "Struct A8 Override", "landWidth": 5.0, "landLength": 18.0, "floors": 4}
            )
            pdir = created["projectDir"]
            spec, spath = engine.load_spec(pdir, "rev1")
            spec.setdefault("engineering_overrides", {})["structure"] = {
                "foundation_type": "don",
                "concrete_grade": "M200",
                "steel_grade": "CB300-V",
            }
            with open(spath, "w", encoding="utf-8") as f:
                json.dump(spec, f, ensure_ascii=False, indent=2)

            res_bad = aa_steps.STEP_FUNCS["aa_07_structure_sync"](pdir, "rev1", {}, lambda _m: None)
            self.assertFalse(res_bad["ok"])
            joined = " ".join(res_bad["issues"])
            self.assertIn("Móng đơn", joined)
            self.assertIn("M200", joined)

            # Switch to safe pile cap + M250
            spec2, spath2 = engine.load_spec(pdir, "rev1")
            spec2["engineering_overrides"]["structure"] = {
                "foundation_type": "coc",
                "concrete_grade": "M250",
                "steel_grade": "CB400-V",
            }
            with open(spath2, "w", encoding="utf-8") as f:
                json.dump(spec2, f, ensure_ascii=False, indent=2)

            res_ok = aa_steps.STEP_FUNCS["aa_07_structure_sync"](pdir, "rev1", {}, lambda _m: None)
            self.assertTrue(res_ok["ok"], f"Expected safe structure to pass A8, got issues: {res_ok['issues']}")
            self.assertTrue(os.path.isfile(os.path.join(pdir, "revisions", "rev1", "build", "structure_check.json")))

    def test_mep_clash_detection_and_auto_resolve(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp, {"name": "MEP Clash Test", "landWidth": 5.0, "landLength": 16.0, "floors": 2}
            )
            pdir = created["projectDir"]
            spec, spath = engine.load_spec(pdir, "rev1")
            # Inject a colliding horizontal pipe through beam F1 top/soffit zone
            f1_beam = next(b for b in spec["beams"] if b["storey_id"] == "F1")
            f1_h = float(spec["storeys"][0]["height_mm"])
            mid_x = (f1_beam["start_mm"][0] + f1_beam["end_mm"][0]) * 0.5
            by = f1_beam["start_mm"][1]
            spec.setdefault("mep_runs", []).append({
                "id": "PIPE-CLASH-TEST-01",
                "storey_id": "F1",
                "system": "DRAIN_BRANCH",
                "work_code": "PVC_DRAIN_D110_M",
                "diameter_mm": 110,
                "start_mm": [mid_x, max(200.0, by - 1200.0), f1_h - 150.0],
                "end_mm": [mid_x, by + 1200.0, f1_h - 150.0],
                "length_mm": 2400.0,
                "status": "ASSUMED",
            })
            with open(spath, "w", encoding="utf-8") as f:
                json.dump(spec, f, ensure_ascii=False, indent=2)

            chk = mep_clash_fix.check_mep_clashes(pdir, "rev1", force_detect=True)
            self.assertTrue(chk["ok"])
            self.assertGreaterEqual(chk["hard_count"], 1)
            self.assertTrue(any(c["elementA"] == "PIPE-CLASH-TEST-01" for c in chk["clashes"]))

            fixed = mep_clash_fix.resolve_mep_clashes(pdir, "rev1")
            self.assertTrue(fixed["ok"])
            self.assertEqual(fixed["hard_count"], 0)
            self.assertIn("PIPE-CLASH-TEST-01", fixed.get("fixedRuns") or [])


if __name__ == "__main__":
    unittest.main()
