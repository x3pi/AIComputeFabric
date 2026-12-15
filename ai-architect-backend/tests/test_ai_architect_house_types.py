"""Unit tests for the 10-house-type AI Architect UI -> CadFabric backend compiler & stage runner."""
import json
import os
import tempfile
import unittest

from ai_architect_backend.arch import aa_house_types


def _sample_ui_architecture(wood_enabled: bool = True, stone_enabled: bool = True, pitched_roof: str = "Mái Nhật dốc nhẹ"):
    return {
        "massing": {"curvedCorners": False, "hasSideGarage": True},
        "floorsAndFacade": {"observedFloors": 2},
        "wallsAndPaint": {"colorHex": "#F7F3EB", "materialId": "paint-pearl"},
        "stoneAndBrick": {"hasGroundStone": stone_enabled, "materialId": "stone-travertine", "colorHex": "#8C8984"},
        "woodLouvers": {"enabled": wood_enabled, "materialId": "wood-oak", "colorHex": "#B28352"},
        "doorsAndWindows": {"doorStyle": "glass-4-panel", "frameColorHex": "#2C3137", "glassTintHex": "#B6CAD6"},
        "balconyAndRailing": {"railingType": "glass", "balconyFloors": [2], "hasWoodCeiling": True},
        "roofAndTerrace": {"roofKind": "japanese", "roofTypeLabel": pitched_roof, "colorHex": "#47525E", "hasPergola": True},
        "gateAndFence": {"hasGate": True, "style": "slatted-iron", "colorHex": "#2C3137"},
        "greeneryLandscape": {"density": "lush", "hasHangingVines": True},
    }


class TestAiArchitectHouseTypes(unittest.TestCase):
    def test_all_10_house_types_compile_and_export_glb(self):
        cases = [
            ("nha-pho", 5.0, 18.0, 3, "Mái bằng hiện đại"),
            ("nha-pho-lien-ke", 5.0, 16.0, 3, "Mái bằng hiện đại"),
            ("shophouse", 5.5, 20.0, 4, "Mái bằng hiện đại"),
            ("biet-thu", 10.0, 20.0, 2, "Mái Nhật dốc nhẹ"),
            ("nha-cap-4", 7.0, 18.0, 1, "Mái Thái"),
            ("nha-vuon", 10.0, 22.0, 1, "Mái Nhật dốc nhẹ"),
            ("nha-tien-che", 6.0, 16.0, 1, "Mái Thái"),
            ("nha-container", 6.0, 14.0, 1, "Mái bằng hiện đại"),
            ("nha-tro", 5.5, 20.0, 2, "Mái bằng hiện đại"),
            ("can-ho-dich-vu", 7.0, 20.0, 5, "Mái bằng hiện đại"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for hid, w, l, floors, roof_lbl in cases:
                payload = {
                    "projectCode": f"TEST-{hid.upper()}",
                    "houseTypeId": hid,
                    "specs": {
                        "houseTypeId": hid,
                        "landWidth": w,
                        "landLength": l,
                        "floors": floors,
                        "bedrooms": 2 if floors == 1 else 3,
                        "style": "Hiện đại",
                        "targetBudgetM": 2200,
                    },
                    "selectedDesignTemplate": {
                        "templateId": f"tp-{hid}",
                        "houseType": hid,
                        "name": f"Mẫu {hid}",
                        "architecture": _sample_ui_architecture(wood_enabled=True, stone_enabled=True, pitched_roof=roof_lbl),
                    },
                }
                res = aa_house_types.upsert_ui_design_project(tmp, payload, build_3d=True)
                self.assertTrue(res["ok"], f"Failed house type {hid}")
                self.assertEqual(res["houseTypeId"], hid)
                self.assertIsNotNone(res["glb"])
                self.assertGreater(res["glb"]["nodes"], 0)
                self.assertTrue(os.path.isfile(res["glb"]["glb_path"]))

                spec_path = os.path.join(res["projectDir"], "revisions", res["rev"], "design_spec.json")
                with open(spec_path, encoding="utf-8") as f:
                    spec = json.load(f)
                self.assertEqual(spec["house_type_id"], hid)
                non_roof = [s for s in spec["storeys"] if not s.get("is_roof")]
                self.assertEqual(len(non_roof), floors)
                louver_ids = [fe["id"] for fe in (spec.get("facade_elements") or []) if fe["id"].startswith("AA_LOUVER_")]
                self.assertGreater(len(louver_ids), 0)

                if hid == "shophouse":
                    self.assertEqual(non_roof[0]["height_mm"], 4000)
                if hid == "nha-cap-4":
                    self.assertEqual(len(non_roof), 1)
                    self.assertEqual(spec["palette"]["roof_style"], "pitched_tile")

    def test_villa_end_to_end_stage3_to_stage10(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = {
                "projectCode": "ARC-VILLA-E2E",
                "houseTypeId": "biet-thu",
                "specs": {
                    "houseTypeId": "biet-thu",
                    "landWidth": 10,
                    "landLength": 20,
                    "floors": 2,
                    "bedrooms": 4,
                    "style": "Mái Nhật",
                    "targetBudgetM": 3500,
                },
                "selectedDesignTemplate": {
                    "templateId": "tp-biet-thu-mai-nhat",
                    "houseType": "biet-thu",
                    "architecture": _sample_ui_architecture(wood_enabled=True, stone_enabled=True, pitched_roof="Mái Nhật dốc nhẹ"),
                },
            }
            created = aa_house_types.upsert_ui_design_project(tmp, payload, build_3d=True)
            pdir = created["projectDir"]
            rev = created["rev"]

            for stage_id in (3, 4, 5, 6, 7, 8, 9, 10):
                out = aa_house_types.run_ui_workflow_stage(pdir, rev, stage_id, payload)
                self.assertTrue(out["ok"], f"Stage {stage_id} failed")

            rdir = os.path.join(pdir, "revisions", rev)
            self.assertTrue(os.path.isfile(os.path.join(rdir, "build", "design.ifc")))
            self.assertTrue(os.path.isfile(os.path.join(rdir, "build", "structure_check.json")))
            self.assertTrue(os.path.isfile(os.path.join(rdir, "reports", "clash_report.json")))
            self.assertTrue(os.path.isfile(os.path.join(rdir, "cost", "boq.xlsx")))
            drw_files = os.listdir(os.path.join(rdir, "drawings"))
            self.assertTrue(any(f.endswith(".svg") for f in drw_files))
            self.assertTrue(any(f.endswith(".dxf") for f in drw_files))
            zip_files = [f for f in os.listdir(pdir) if f.endswith(".zip")]
            self.assertGreater(len(zip_files), 0)

    def test_create_project_revision_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = {
                "projectCode": "ARC-REV-TEST",
                "houseTypeId": "nha-pho",
                "specs": {
                    "houseTypeId": "nha-pho",
                    "landWidth": 5,
                    "landLength": 18,
                    "floors": 3,
                    "bedrooms": 3,
                    "style": "Hiện đại",
                    "targetBudgetM": 2100,
                },
                "selectedDesignTemplate": {
                    "templateId": "tp-nha-pho-1",
                    "houseType": "nha-pho",
                    "architecture": _sample_ui_architecture(wood_enabled=True, stone_enabled=False, pitched_roof="Mái bằng hiện đại"),
                },
            }
            created = aa_house_types.upsert_ui_design_project(tmp, payload, build_3d=False)
            self.assertTrue(created["ok"])
            pdir = created["projectDir"]

            snap = aa_house_types.create_project_revision_snapshot(
                pdir,
                source_rev="rev1",
                label="Phương án v2.0",
                by="vip@aiarchitect.vn",
            )
            self.assertTrue(snap["ok"])
            self.assertEqual(snap["sourceRev"], "rev1")
            self.assertEqual(snap["rev"], "rev2")

            rev2_dir = os.path.join(pdir, "revisions", "rev2")
            self.assertTrue(os.path.isfile(os.path.join(rev2_dir, "design_spec.json")))
            self.assertTrue(os.path.isfile(os.path.join(rev2_dir, "revision_meta.json")))
            with open(os.path.join(rev2_dir, "design_spec.json"), encoding="utf-8") as f:
                spec2 = json.load(f)
            with open(os.path.join(rev2_dir, "revision_meta.json"), encoding="utf-8") as f:
                meta2 = json.load(f)
            self.assertEqual(spec2.get("revision"), "rev2")
            self.assertEqual(meta2.get("rev"), "rev2")
            self.assertEqual(meta2.get("label"), "Phương án v2.0")


if __name__ == "__main__":
    unittest.main()
