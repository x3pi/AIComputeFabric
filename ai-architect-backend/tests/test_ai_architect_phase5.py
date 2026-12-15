"""Phase 5 tests: Stage 09 BOQ Tier Optimization, Stage 10 Human Approvals & Handover ZIP Packaging."""
import os
import tempfile
import unittest
import zipfile

from ai_architect_backend.arch import aa_intake, aa_steps, engine
from ai_architect_backend.arch.cost_vn import estimate_project_cost, export_cost_deliverables
from ai_architect_backend.arch.material_tiers import apply_material_tier
from ai_architect_backend.arch.qto_engine import compute_project_qto


class TestAiArchitectPhase5(unittest.TestCase):
    def test_boq_optimize_human_approvals_and_handover_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp, {"name": "Handover ZIP Test", "landWidth": 5.0, "landLength": 16.0, "floors": 2}
            )
            pdir = created["projectDir"]

            # 1) Stage 09 BOQ Optimize: saving/economy tier vs premium tier
            spec_std, _ = engine.load_spec(pdir, "rev1")
            qto_std = compute_project_qto(spec_std)
            est_std = estimate_project_cost(spec_std, qto_std)
            m2_std = est_std["mode_2_detailed_boq_summary"]["known_combined_subtotal_vnd"]

            spec_eco = apply_material_tier(spec_std, "economy")
            qto_eco = compute_project_qto(spec_eco)
            est_eco = estimate_project_cost(spec_eco, qto_eco)
            m2_eco = est_eco["mode_2_detailed_boq_summary"]["known_combined_subtotal_vnd"]
            self.assertLessEqual(m2_eco, m2_std)

            # Save economy BOQ Excel
            cost_dir = os.path.join(pdir, "revisions", "rev1", "cost")
            export_cost_deliverables(qto_eco, est_eco, cost_dir)
            self.assertTrue(os.path.isfile(os.path.join(cost_dir, "boq.xlsx")))

            # 2) Stage 10 Approvals: AI forbidden, humans required for release
            for bad_name in ("AI", "CadFabric", "ChatGPT Bot"):
                with self.assertRaises(ValueError):
                    engine.record_role_approval(pdir, "rev1", "architect", bad_name)

            for role, name, lic in (
                ("architect", "KTS. Trần Minh Hoàng", "KTS-00182"),
                ("structural", "KS. Nguyễn Văn Bình", "KC-00419"),
                ("mep", "KS. Phạm Quốc Dũng", "MEP-00711"),
                ("qs", "KS. Lê Thị Hương", "QS-00294"),
            ):
                ap = engine.record_role_approval(pdir, "rev1", role, name, license_id=lic)

            self.assertEqual(len(ap["valid_signed_roles"]), 4)
            self.assertTrue(ap.get("is_construction_released"))

            # 3) Stage 10 Handover ZIP archive contains IFC, BOQ Excel, DXF
            pkg = aa_steps.STEP_FUNCS["aa_10_handover"](pdir, "rev1", {}, lambda _m: None)
            zip_path = pkg.get("zip_path")
            self.assertTrue(zip_path and os.path.isfile(zip_path))
            with zipfile.ZipFile(zip_path, "r") as zf:
                names = zf.namelist()
            self.assertTrue(any(n.endswith("design.ifc") for n in names), f"Missing IFC in {names[:15]}")
            self.assertTrue(any(n.endswith("boq.xlsx") for n in names), f"Missing BOQ XLSX in {names[:15]}")
            self.assertTrue(any(n.endswith(".dxf") for n in names), f"Missing DXF in {names[:15]}")


if __name__ == "__main__":
    unittest.main()
