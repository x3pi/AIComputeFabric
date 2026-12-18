"""Integration tests for Wave 2 Agent-First upgrades:
1. Structural Engineer BBS Round-Trip (`bim_export_structural_handoff` + `bim_apply_engineer_rebar_approval`, strict `Null != 0`).
2. Parametric Kit Wave 2 (`bim_build_vn_gate_fence` & `bim_build_vn_kitchen_cabinet`), BOQ pricing, 3D blueprint, 1-Click Rollback & AI Chat routing.
"""
from __future__ import annotations

import os
import tempfile
import unittest

from pypdf import PdfReader

from ai_architect_backend import mcp_tools
from ai_architect_backend.arch import aa_chat_nlp, aa_intake, bim_history, bim_tx_gate, engine
from ai_architect_backend.arch.cost_vn import estimate_project_cost
from ai_architect_backend.arch.kit import chat_router
from ai_architect_backend.arch.qto_engine import compute_project_qto


class TestWave2AgentFirstUpgrades(unittest.TestCase):
    def test_structural_handoff_engineer_approval_roundtrip_and_ai_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Nhà phố Thẩm tra BBS",
                    "houseType": "nha-pho",
                    "landWidth": 5.5,
                    "landLength": 15.0,
                    "floors": 4,
                    "bedrooms": 4,
                    "roofType": "Mái bằng",
                },
            )
            pdir = created["projectDir"]

            # 1. Export handoff CSV + template JSON
            ho = mcp_tools.call_tool("bim_export_structural_handoff", {"project_dir": pdir, "rev": "rev1"})
            self.assertTrue(ho["ok"])
            self.assertTrue(os.path.isfile(ho["csv_path"]))
            self.assertTrue(os.path.isfile(ho["json_path"]))
            self.assertGreater(ho["draft_bars_count"], 0)
            self.assertFalse(ho["bbs_approved"])

            # 2. Reject AI self-approval placeholder (`Null != 0`)
            with self.assertRaises(ValueError):
                mcp_tools.call_tool(
                    "bim_apply_engineer_rebar_approval",
                    {
                        "project_dir": pdir,
                        "rev": "rev1",
                        "approver_name": "AI Architect",
                        "approval_id": "AUTO",
                        "confirm_draft_bars": True,
                    },
                )

            # 3. Approve with licensed human engineer credentials
            app = mcp_tools.call_tool(
                "bim_apply_engineer_rebar_approval",
                {
                    "project_dir": pdir,
                    "rev": "rev1",
                    "approver_name": "KS. Trần Minh Quân",
                    "approval_id": "CCHN-009911",
                    "confirm_draft_bars": True,
                },
            )
            self.assertTrue(app["ok"])
            self.assertGreater(app["ifc_rebar_count"], 0)
            self.assertTrue(os.path.isfile(app["bbs_csv_path"]))
            self.assertTrue(os.path.isfile(app["struct_pdf_path"]))

            pdf_txt = "\n".join(p.extract_text() or "" for p in PdfReader(app["struct_pdf_path"]).pages)
            self.assertIn("KS. Trần Minh Quân", pdf_txt)
            self.assertIn("CCHN-009911", pdf_txt)
            self.assertIn("ĐÃ CÓ KỸ SƯ KẾT CẤU PHÊ DUYỆT BBS", pdf_txt)

    def test_gate_fence_and_kitchen_kits_boq_3d_rollback_and_chat_routing(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Biệt thự Kit Đợt 2",
                    "houseType": "biet-thu",
                    "landWidth": 8.0,
                    "landLength": 16.0,
                    "floors": 3,
                    "bedrooms": 4,
                    "roofType": "Mái Nhật",
                },
            )
            pdir = created["projectDir"]

            # 1. Direct MCP execution: Gate & Fence
            gf = mcp_tools.call_tool(
                "bim_build_vn_gate_fence",
                {
                    "project_dir": pdir,
                    "rev": "rev1",
                    "gate_style": "cnc_steel",
                    "leaves": 4,
                    "gate_width_mm": 3200,
                    "has_canopy": True,
                },
            )
            self.assertTrue(gf["ok"])
            self.assertEqual(gf["metrics"]["leaves"], 4)
            self.assertGreater(gf["metrics"]["gate_area_m2"], 5.0)
            self.assertGreater(gf["metrics"]["fence_linear_m"], 0.5)

            # 2. Direct MCP execution: Kitchen Cabinet + Island
            kc = mcp_tools.call_tool(
                "bim_build_vn_kitchen_cabinet",
                {
                    "project_dir": pdir,
                    "rev": "rev1",
                    "layout": "l_shape",
                    "has_island": True,
                    "island_length_mm": 1800,
                    "material": "mdf_acrylic",
                },
            )
            self.assertTrue(kc["ok"])
            self.assertEqual(kc["metrics"]["layout"], "l_shape")
            self.assertTrue(kc["metrics"]["has_island"])
            self.assertGreaterEqual(kc["metrics"]["aisle_clearance_mm"], 900)

            spec, _ = engine.load_spec(pdir, "rev1")
            tags = {str(e.get("tag") or "") for e in (spec.get("blueprint_3d") or {}).get("elements") or []}
            self.assertIn("vn_gate_fence_leaf", tags)
            self.assertIn("vn_kitchen_island", tags)

            # Verify zero unpriced BOQ items & no duplicate keys
            qto = compute_project_qto(spec, pricebook_path=engine.project_pricebook(pdir))
            qto_ids = [r["element_id"] for r in qto["qto_records"] if str(r.get("element_id", "")).startswith(("PARAM-GATE-", "PARAM-FENCE-", "PARAM-KITCHEN-"))]
            self.assertEqual(len(qto_ids), len(set(qto_ids)))
            est = estimate_project_cost(spec, qto, pricebook_path=engine.project_pricebook(pdir))
            unpriced = [li for li in (est.get("line_items") or []) if li.get("amount_vnd") is None and "UNSPECIFIED" not in str(li.get("work_code"))]
            self.assertEqual(unpriced, [], msg=f"Unexpected unpriced lines: {unpriced}")

            # 3. Natural-language Chat Routing + Safe Preview -> Apply -> Rollback
            parsed_gf = chat_router.parse_parametric_kit_from_text(
                "đổi sang cổng nhôm đúc 2 cánh rộng 3.5m có mái sảnh cổng giúp anh",
                spec,
            )
            self.assertEqual(len(parsed_gf), 1)
            self.assertEqual(parsed_gf[0]["tool"], "bim_build_vn_gate_fence")
            self.assertEqual(parsed_gf[0]["params"]["gate_style"], "alu_cast")
            self.assertEqual(parsed_gf[0]["params"]["leaves"], 2)
            self.assertTrue(parsed_gf[0]["params"]["has_canopy"])

            parsed_kc = chat_router.parse_parametric_kit_from_text(
                "bố trí tủ bếp chữ U gỗ sồi mặt đá đen không đảo bếp",
                spec,
            )
            self.assertEqual(len(parsed_kc), 1)
            self.assertEqual(parsed_kc[0]["tool"], "bim_build_vn_kitchen_cabinet")
            self.assertEqual(parsed_kc[0]["params"]["layout"], "u_shape")
            self.assertEqual(parsed_kc[0]["params"]["material"], "oak_wood")
            self.assertEqual(parsed_kc[0]["params"]["stone_type"], "black_granite")
            self.assertFalse(parsed_kc[0]["params"]["has_island"])

            prev = bim_tx_gate.preview_chat_transaction(
                pdir,
                "rev1",
                "đổi cổng nhôm đúc 2 cánh có mái sảnh cổng và tủ bếp chữ U gỗ sồi",
                use_ai=False,
            )
            self.assertTrue(prev["ok"])
            applied = bim_tx_gate.apply_staged_transaction(pdir, "rev1", prev["txUid"], rebuild_ifc=False, rebuild_drawings=False)
            self.assertTrue(applied["ok"])

            spec_after, _ = engine.load_spec(pdir, "rev1")
            self.assertEqual(spec_after["vn_gate_fence"]["metrics"]["gate_style"], "alu_cast")
            self.assertEqual(spec_after["vn_kitchen_cabinet"]["metrics"]["layout"], "u_shape")

            # Undo latest AI chat edit -> restores previous CNC 4-leaf gate & L-shape island
            undone = bim_history.undo_transaction(pdir, "rev1", rebuild_ifc=False)
            self.assertTrue(undone["ok"])
            spec_undo, _ = engine.load_spec(pdir, "rev1")
            self.assertEqual(spec_undo["vn_gate_fence"]["metrics"]["gate_style"], "cnc_steel")
            self.assertEqual(spec_undo["vn_kitchen_cabinet"]["metrics"]["layout"], "l_shape")


if __name__ == "__main__":
    unittest.main()
