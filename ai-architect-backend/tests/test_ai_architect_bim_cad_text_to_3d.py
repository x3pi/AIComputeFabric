"""End-to-end tests for OpenCASCADE (OCP) B-Rep + Native IFC4 Text-to-3D BIM-CAD pipeline."""
import os
import tempfile
import unittest

import ifcopenshell

from ai_architect_backend.arch import (
    aa_chat_nlp,
    aa_intake,
    aa_rpc_worker,
    arch_checks,
    bim_cad_tools,
    engine,
    qto_engine,
)

ALL_GENERATIVE_PROMPTS = [
    ("create_curved_wall", "tạo tường cong mặt tiền tầng 2 nhô 0.7m"),
    ("create_arch_opening", "thêm cửa vòm tân cổ điển tầng 1"),
    ("create_facade_louver_array", "gắn hệ lam chắn nắng 3D xoay góc mặt tiền tầng 2"),
    ("create_cornice_molding", "chạy phào chỉ giật cấp mặt tiền tầng 2"),
    ("create_cantilever_canopy", "làm mái đón vát chéo sảnh tầng 1"),
    ("create_custom_roof_brep", "làm mái vòm uốn lượn tầng mái"),
    ("create_recessed_loggia", "tạo hốc loggia âm mặt tiền tầng 2"),
    ("create_parametric_column_pilaster", "thêm hàng cột tròn cổ điển sảnh tầng 1"),
    ("create_atrium_skylight_dome", "làm giếng trời kính vòm cong trên mái"),
    ("create_spiral_or_feature_stair", "thêm cầu thang xoắn ốc tầng 1"),
]


class TestAiArchitectBimCadTextTo3D(unittest.TestCase):
    def _new_project(self, tmp: str) -> str:
        created = aa_intake.create_project_intake(
            tmp,
            {
                "name": "Text-to-3D BIM-CAD OCP",
                "houseType": "nha_pho",
                "landWidth": 5.4,
                "landLength": 16.0,
                "floors": 3,
                "bedrooms": 3,
                "targetBudgetM": 2600,
                "roofType": "Mái bằng",
            },
        )
        return created["projectDir"]

    def test_all_10_ocp_brep_tools_and_vietnamese_parser(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._new_project(tmp)
            spec, _ = engine.load_spec(pdir, "rev1")

            for expected_tool, prompt in ALL_GENERATIVE_PROMPTS:
                parsed = bim_cad_tools.parse_text_to_bim_cad_tools(prompt, spec)
                self.assertTrue(parsed["matched"], msg=f"Prompt did not match: {prompt}")
                tool_names = [c["tool"] for c in parsed["tool_calls"]]
                self.assertIn(expected_tool, tool_names, msg=f"{expected_tool} not in {tool_names}")

            # Verify every generative tool builds valid positive-volume B-Rep mesh
            for meta in bim_cad_tools.list_bim_cad_tools():
                tname = meta["name"]
                if tname in ("modify_bim_feature", "remove_bim_feature"):
                    continue
                feat = {
                    "id": f"TEST-{tname}",
                    "tool_name": tname,
                    "label_vi": meta["label_vi"],
                    "ifc_class": meta["ifc_class"],
                    "part_id": meta["part_id"],
                    "storey_id": meta["parameters"].get("storey_id", "F2"),
                    "material_hex": meta["parameters"].get("material_hex", "#F3EFE8"),
                    "params": dict(meta["parameters"]),
                    "ifc_guid": f"GUID-{tname}",
                }
                metrics = bim_cad_tools.build_ocp_shape_and_metrics(feat, spec)
                self.assertGreater(len(metrics["vertices_m"]), 0, msg=f"{tname} vertices empty")
                self.assertGreater(len(metrics["triangles"]), 0, msg=f"{tname} triangles empty")
                self.assertGreater(metrics["net_volume_m3"], 0.0, msg=f"{tname} volume <= 0")
                self.assertGreater(metrics["gross_surface_area_m2"], 0.0, msg=f"{tname} area <= 0")

    def test_preview_apply_ifc4_ids_qto_glb_and_target_guid_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._new_project(tmp)
            spec_before, _ = engine.load_spec(pdir, "rev1")
            self.assertEqual(spec_before.get("bim_cad_features") or [], [])

            # 1. Preview MUST NOT mutate design_spec.json
            prev = bim_cad_tools.preview_bim_cad_command(
                pdir,
                "rev1",
                prompt="tạo tường cong mặt tiền tầng 2 và gắn hệ lam chắn nắng 3D xoay góc",
            )
            self.assertTrue(prev["ok"])
            self.assertTrue(prev["matched"])
            self.assertGreaterEqual(len(prev["featuresAdded"]), 2)
            spec_after_prev, _ = engine.load_spec(pdir, "rev1")
            self.assertEqual(spec_after_prev.get("bim_cad_features") or [], [])

            # 2. Apply preview -> design_spec.json + design.ifc + GLB + QTO
            applied = bim_cad_tools.apply_bim_cad_preview(
                pdir,
                "rev1",
                preview_id=prev["previewId"],
                rebuild_ifc=True,
            )
            self.assertTrue(applied["ok"])
            self.assertTrue(applied["ifcRebuilt"])
            self.assertTrue(applied["glbRebuilt"])
            self.assertGreaterEqual(applied["featuresCount"], 2)

            spec_applied, spath = engine.load_spec(pdir, "rev1")
            rdir = os.path.dirname(spath)
            feats = spec_applied.get("bim_cad_features") or []
            self.assertGreaterEqual(len(feats), 2)
            first_guid = feats[0]["ifc_guid"]

            # IFC4 contains IfcTriangulatedFaceSet & Qto_BimCadFeatureBaseQuantities & Gate A6 IDS passes
            ifc_path = os.path.join(rdir, "build", "design.ifc")
            self.assertTrue(os.path.isfile(ifc_path))
            model = ifcopenshell.open(ifc_path)
            self.assertGreaterEqual(len(model.by_type("IfcTriangulatedFaceSet")), 2)
            qtos = [q for q in model.by_type("IfcElementQuantity") if "BimCadFeature" in str(q.Name)]
            self.assertGreaterEqual(len(qtos), 2)

            chk = arch_checks.run_all_arch_checks(spec_applied, ifc_path=ifc_path)
            gates = {r["gate"]: r for r in (chk.get("results") or [])}
            self.assertIn("A6_ifc_ids_and_mep_ports", gates)
            self.assertTrue(gates["A6_ifc_ids_and_mep_ports"]["ok"], msg=str(gates["A6_ifc_ids_and_mep_ports"]))

            # QTO contains OCP_BRep_Exact verified records
            qto = qto_engine.compute_project_qto(spec_applied)
            bim_cad_qto = [rec for rec in (qto.get("qto_records") or []) if rec.get("work_code") == "ARCH_BIM_CAD_FEATURE"]
            self.assertGreaterEqual(len(bim_cad_qto), 2)
            self.assertTrue(all(rec.get("formula") == "OCP_BRep_Exact" for rec in bim_cad_qto))

            # Standalone GLB exists and is non-empty
            glb_path = os.path.join(rdir, "ai_architect", "building_standalone.glb")
            self.assertTrue(os.path.isfile(glb_path))
            self.assertGreater(os.path.getsize(glb_path), 1024)

            # 3. Chat NLP + target_guid modify & remove via RPC worker
            tools_res = aa_rpc_worker._handle({"cmd": "bim_cad_tools_list", "args": {}})
            self.assertTrue(tools_res["ok"])
            self.assertEqual(len(tools_res["tools"]), 12)

            rpc_prev = aa_rpc_worker._handle(
                {
                    "cmd": "bim_cad_preview",
                    "args": {
                        "project_dir": pdir,
                        "rev": "rev1",
                        "prompt": "chạy phào chỉ giật cấp mặt tiền tầng 2",
                    },
                }
            )
            self.assertTrue(rpc_prev["ok"])
            rpc_apply = aa_rpc_worker._handle(
                {
                    "cmd": "bim_cad_apply",
                    "args": {
                        "project_dir": pdir,
                        "rev": "rev1",
                        "previewId": rpc_prev["previewId"],
                    },
                }
            )
            self.assertTrue(rpc_apply["ok"])

            mod_res = aa_rpc_worker._handle(
                {
                    "cmd": "chat_edit",
                    "args": {
                        "project_dir": pdir,
                        "rev": "rev1",
                        "message": "đổi màu tường này sang màu trắng kem",
                        "targetGuid": first_guid,
                        "stageId": 5,
                    },
                }
            )
            self.assertTrue(mod_res["ok"])
            self.assertGreaterEqual(len(mod_res.get("bimCadApplied") or []), 1)

            rem_res = aa_chat_nlp.apply_vietnamese_chat_command(
                pdir,
                "rev1",
                "xóa khối này",
                stage_id=5,
                use_ai=False,
                target_guid=first_guid,
            )
            self.assertTrue(rem_res["ok"])
            spec_final, _ = engine.load_spec(pdir, "rev1")
            remaining_guids = {f["ifc_guid"] for f in (spec_final.get("bim_cad_features") or [])}
            self.assertNotIn(first_guid, remaining_guids)


if __name__ == "__main__":
    unittest.main()
