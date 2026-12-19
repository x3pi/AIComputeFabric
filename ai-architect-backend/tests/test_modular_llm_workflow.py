"""Tests for modular 3-track LLM workflow: Concept Consultation (Exterior -> Interior), Technical Section A-A, and Independent 2D Drawing -> 3D BIM."""
from __future__ import annotations

import os
import tempfile
import unittest

import ezdxf
from PIL import Image

from ai_architect_backend.arch import concept_consultant_agent
from ai_architect_backend.arch.rpc_handlers import RPC_HANDLERS


class TestModularLlmWorkflow(unittest.TestCase):
    def setUp(self) -> None:
        self._prev_skip = os.environ.get("CONCEPT_CONSULT_SKIP_LLM")
        os.environ["CONCEPT_CONSULT_SKIP_LLM"] = "1"

    def tearDown(self) -> None:
        if self._prev_skip is None:
            os.environ.pop("CONCEPT_CONSULT_SKIP_LLM", None)
        else:
            os.environ["CONCEPT_CONSULT_SKIP_LLM"] = self._prev_skip

    def test_rpc_handlers_register_new_commands(self) -> None:
        self.assertIn("concept_consult", RPC_HANDLERS)
        self.assertIn("import_2d_drawing_to_bim", RPC_HANDLERS)

    def test_exterior_to_interior_concept_consult_material_and_style_edits(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aa_concept_test_") as pdir:
            # Turn 1: Exterior material, roof, and style customization by prompt
            res_ext = concept_consultant_agent.consult_concept_with_llm(
                user_message="Đổi mặt tiền ốp đá travertine, mái Nhật ngói xanh than, phong cách nhiệt đới, ngang 6m dài 18m 2 tầng 3 phòng ngủ",
                phase="exterior",
                requirements={"landWidth": 5, "landLength": 16, "floors": 3, "style": "Hiện đại"},
                exterior={},
                interior={},
                project_dir=pdir,
            )
            self.assertTrue(res_ext["ok"])
            self.assertEqual(res_ext["phase"], "exterior")
            self.assertEqual(res_ext["conceptPatch"]["requirements"]["landWidth"], 6.0)
            self.assertEqual(res_ext["conceptPatch"]["requirements"]["landLength"], 18.0)
            self.assertEqual(res_ext["conceptPatch"]["requirements"]["floors"], 2)
            self.assertEqual(res_ext["conceptPatch"]["requirements"]["bedrooms"], 3)
            self.assertEqual(res_ext["conceptPatch"]["exterior"]["facadeMaterial"], "Đá")
            self.assertIn("Mái Nhật", res_ext["conceptPatch"]["exterior"]["roofType"])
            self.assertEqual(res_ext["conceptPatch"]["exterior"]["roofColorHex"], "#1E3A5F")
            self.assertTrue(len(res_ext["materialBoard"]["exterior"]) >= 4)
            self.assertTrue(os.path.isfile(os.path.join(pdir, "inputs", "concept_consultation.json")))

            # Turn 2: Auto-detect transition to Interior consultation
            res_int = concept_consultant_agent.consult_concept_with_llm(
                user_message="Nội thất phòng khách phong cách Japandi gỗ sồi sáng, sofa vải linen, đảo bếp và ánh sáng ấm 3000K",
                phase="auto",
                current_phase="exterior",
                requirements=res_ext["mergedConcept"]["requirements"],
                exterior=res_ext["mergedConcept"]["exterior"],
                interior={},
                project_dir=pdir,
            )
            self.assertTrue(res_int["ok"])
            self.assertEqual(res_int["phase"], "interior")
            self.assertEqual(res_int["conceptPatch"]["interior"]["toneId"], "warm-oak")
            self.assertEqual(res_int["conceptPatch"]["interior"]["lightingId"], "warm")
            self.assertIn("Đảo bếp", res_int["conceptPatch"]["interior"]["kitchenLayout"])
            self.assertTrue(len(res_int["materialBoard"]["interior"]) >= 3)
            self.assertEqual(res_int["roomId"], "kitchen")

            # Turn 3: Visual concept material edit on an uploaded base image generates a real preview + version
            import base64 as _b64
            import io as _io

            base_img = Image.new("RGB", (320, 200), (220, 215, 205))
            buf = _io.BytesIO()
            base_img.save(buf, format="JPEG")
            base_durl = f"data:image/jpeg;base64,{_b64.b64encode(buf.getvalue()).decode('ascii')}"
            res_vis = concept_consultant_agent.consult_concept_with_llm(
                user_message="Đổi mặt tiền sang đá Travertine tự nhiên và lam gỗ ấm",
                phase="exterior",
                requirements=res_ext["mergedConcept"]["requirements"],
                exterior=res_ext["mergedConcept"]["exterior"],
                interior=res_int["mergedConcept"]["interior"],
                base_image_data_url=base_durl,
                project_dir=pdir,
                generate_visual=True,
            )
            self.assertTrue(res_vis["ok"])
            self.assertTrue(str(res_vis.get("previewImageDataUrl") or "").startswith("data:image/jpeg;base64,"))
            self.assertTrue(res_vis.get("previewImageRelPath"))
            self.assertTrue(os.path.isfile(os.path.join(pdir, res_vis["previewImageRelPath"])))
            self.assertEqual(res_vis["conceptVersion"]["phase"], "exterior")

    def test_render_2d_technical_section_png(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aa_sec2d_") as tmpd:
            out_png = os.path.join(tmpd, "section_aa.png")
            contract = {
                "rooms": [
                    {"storey_id": "F1", "name": "Bếp & Ăn", "y_norm": 0.05, "h_norm": 0.35},
                    {"storey_id": "F1", "name": "Phòng khách", "y_norm": 0.55, "h_norm": 0.40},
                    {"storey_id": "F2", "name": "Phòng ngủ Master", "y_norm": 0.50, "h_norm": 0.45},
                ]
            }
            path_out = concept_consultant_agent.render_2d_technical_section_png(
                contract, 5.5, 16.0, 2, out_png, roof_type="Mái Nhật dốc nhẹ"
            )
            self.assertTrue(os.path.isfile(path_out))
            with Image.open(path_out) as im:
                self.assertEqual(im.size, (1200, 760))

    def test_independent_2d_dxf_import_to_3d_bim(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aa_dxf_import_") as tmpd:
            # Build a clean valid 2-room rectangular DXF (wall-pair lines in mm, 5000 x 12000mm)
            doc = ezdxf.new("R2010")
            doc.header["$INSUNITS"] = 4  # mm
            msp = doc.modelspace()
            # Outer rectangle (wall thickness 200mm)
            for off in (0, 200):
                x0, y0, x1, y1 = off, off, 5000 - off, 12000 - off
                msp.add_line((x0, y0), (x1, y0), dxfattribs={"layer": "A-WALL"})
                msp.add_line((x1, y0), (x1, y1), dxfattribs={"layer": "A-WALL"})
                msp.add_line((x1, y1), (x0, y1), dxfattribs={"layer": "A-WALL"})
                msp.add_line((x0, y1), (x0, y0), dxfattribs={"layer": "A-WALL"})
            # Interior dividing wall at y=6000
            msp.add_line((200, 5950), (4800, 5950), dxfattribs={"layer": "A-WALL"})
            msp.add_line((200, 6050), (4800, 6050), dxfattribs={"layer": "A-WALL"})
            msp.add_text("PHONG KHACH", dxfattribs={"layer": "A-TEXT"}).set_placement((2500, 3000))
            msp.add_text("BEP AN", dxfattribs={"layer": "A-TEXT"}).set_placement((2500, 9000))

            dxf_path = os.path.join(tmpd, "plan_2d.dxf")
            doc.saveas(dxf_path)
            with open(dxf_path, "r", encoding="utf-8") as df:
                dxf_text = df.read()

            proj_root = os.path.join(tmpd, "projects")
            os.makedirs(proj_root, exist_ok=True)
            res = RPC_HANDLERS["import_2d_drawing_to_bim"](
                {
                    "projects_root": proj_root,
                    "file_name": "mat_bang_ky_thuat.dxf",
                    "dxf_text": dxf_text,
                    "floors": 2,
                    "build_full_docs": False,
                },
                lambda *_a: None,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["entryTrack"], "drawing_2d")
            self.assertEqual(res["sourceKind"], "cad_dxf")
            self.assertTrue(res["projectId"])
            self.assertTrue(str(res.get("section2dDataUrl") or "").startswith("data:image/png;base64,"))
            self.assertTrue(os.path.isfile(os.path.join(res["projectDir"], "inputs", "workflow_entry_track.json")))
            self.assertTrue(os.path.isfile(os.path.join(res["projectDir"], "revisions", res["rev"], "design_spec.json")))

    def test_concept_consultation_persists_into_ui_upsert_project_spec(self) -> None:
        import json
        from ai_architect_backend.arch import aa_house_types

        with tempfile.TemporaryDirectory(prefix="aa_concept_to_spec_") as tmpd:
            res = aa_house_types.upsert_ui_design_project(
                tmpd,
                {
                    "projectCode": "ARC-CONCEPT1",
                    "projectTitle": "Nhà phố Nhiệt đới LLM",
                    "specs": {"landWidth": 6, "landLength": 18, "floors": 2, "bedrooms": 3, "style": "Nhiệt đới"},
                    "exterior": {
                        "paintColorHex": "#EDE0CE",
                        "facadeAccentHex": "#D8CAB6",
                        "roofColorHex": "#1E3A5F",
                        "roofType": "Mái Nhật dốc nhẹ",
                        "facadeMaterial": "Đá",
                    },
                    "interior": {
                        "toneId": "warm-oak",
                        "toneLabel": "Gỗ sồi sáng · Japandi",
                        "primaryMaterial": "Gỗ sồi tự nhiên",
                        "lightingLabel": "Ánh sáng ấm 3000K",
                    },
                    "conceptConsultation": {
                        "entryTrack": "concept",
                        "conceptPhase": "interior",
                        "lastAppliedChanges": ["Chất liệu mặt tiền: Đá Travertine tự nhiên", "Kiểu mái: Mái Nhật ngói xanh than"],
                    },
                },
                build_3d=False,
                use_ai=False,
            )
            pdir = res["projectDir"]
            self.assertTrue(os.path.isfile(os.path.join(pdir, "inputs", "concept_consultation.json")))
            with open(os.path.join(pdir, "inputs", "brief.txt"), encoding="utf-8") as bf:
                brief_txt = bf.read()
            self.assertIn("Đá Travertine", brief_txt)
            self.assertIn("Gỗ sồi sáng · Japandi", brief_txt)
            with open(os.path.join(pdir, "revisions", res["rev"], "design_spec.json"), encoding="utf-8") as sf:
                spec = json.load(sf)
            self.assertEqual(spec["palette"]["wall_hex"], "#EDE0CE")
            self.assertEqual(spec["palette"]["wood_hex"], "#D8CAB6")
            self.assertEqual(spec["palette"]["roof_hex"], "#1E3A5F")
            self.assertEqual(spec["ui_interior"]["toneId"], "warm-oak")


if __name__ == "__main__":
    unittest.main()
