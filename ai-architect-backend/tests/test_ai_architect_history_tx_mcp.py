"""Tests for single-file SQLite transaction history, unified Preview -> Apply gate, and MCP/CLI tools."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import ifcopenshell

from ai_architect_backend import mcp_server, mcp_tools
from ai_architect_backend.arch import (
    aa_chat_nlp,
    aa_intake,
    aa_rpc_worker,
    bim_cad_tools,
    bim_history,
    bim_tx_gate,
    engine,
    flow_locks,
)


class TestAiArchitectHistoryTxMcp(unittest.TestCase):
    def _new_project(self, tmp: str) -> str:
        created = aa_intake.create_project_intake(
            tmp,
            {
                "name": "Safe BIM History & MCP",
                "houseType": "nha_pho",
                "landWidth": 5.2,
                "landLength": 16.0,
                "floors": 3,
                "bedrooms": 3,
                "targetBudgetM": 2500,
                "roofType": "Mái bằng",
            },
        )
        return created["projectDir"]

    def test_sqlite_history_undo_redo_diff_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._new_project(tmp)
            db_path = bim_history.history_db_path(pdir)

            # 1. Staged preview MUST NOT touch design_spec.json yet
            prev1 = bim_tx_gate.preview_chat_transaction(
                pdir,
                "rev1",
                "tạo tường cong mặt tiền tầng 2",
                use_ai=False,
            )
            self.assertTrue(prev1["ok"])
            self.assertTrue(prev1["requiresConfirm"])
            self.assertTrue(os.path.isfile(db_path))

            spec_0, _ = engine.load_spec(pdir, "rev1")
            self.assertEqual(spec_0.get("bim_cad_features") or [], [])

            # 2. Apply tx1 -> IFC4 + SQLite committed
            app1 = bim_tx_gate.apply_staged_transaction(pdir, "rev1", prev1["txUid"], rebuild_ifc=True, rebuild_drawings=False)
            self.assertTrue(app1["ok"])
            self.assertTrue(app1["applied"])

            spec_1, spath = engine.load_spec(pdir, "rev1")
            self.assertEqual(len(spec_1.get("bim_cad_features") or []), 1)
            ifc_path = os.path.join(os.path.dirname(spath), "build", "design.ifc")
            self.assertTrue(os.path.isfile(ifc_path))
            self.assertGreaterEqual(len(ifcopenshell.open(ifc_path).by_type("IfcTriangulatedFaceSet")), 1)

            # 3. Minor auto-apply tx2 (material color change) via chat_nlp execution_mode='auto'
            r2 = aa_chat_nlp.apply_vietnamese_chat_command(
                pdir,
                "rev1",
                "đổi màu tường sang màu trắng kem",
                stage_id=2,
                use_ai=False,
                execution_mode="auto",
            )
            self.assertTrue(r2["ok"])
            self.assertTrue(r2.get("autoApplied"))
            self.assertFalse(r2.get("requiresConfirm"))
            tx2_uid = r2["txUid"]

            spec_2, _ = engine.load_spec(pdir, "rev1")
            self.assertEqual(((spec_2.get("exterior_config") or {}).get("part_materials") or {}).get("walls", {}).get("colorHex"), "#F4EFE6")

            # Diff tx1 -> tx2 shows walls material change
            diff = bim_history.diff_transactions(pdir, app1["txUid"], tx2_uid)
            self.assertTrue(diff["ok"])
            self.assertIn("walls", diff["materialChanges"])

            # 4. Undo tx2 -> reverts walls color while keeping tx1 curved wall
            u2 = bim_history.undo_transaction(pdir, "rev1", rebuild_ifc=True)
            self.assertTrue(u2["ok"])
            self.assertEqual(u2["undoneTxUid"], tx2_uid)
            self.assertTrue(u2["canUndo"])
            self.assertTrue(u2["canRedo"])
            spec_u2, _ = engine.load_spec(pdir, "rev1")
            self.assertNotEqual(((spec_u2.get("exterior_config") or {}).get("part_materials") or {}).get("walls", {}).get("colorHex"), "#F4EFE6")
            self.assertEqual(len(spec_u2.get("bim_cad_features") or []), 1)

            # 5. Undo tx1 -> removes curved wall from both spec & design.ifc
            u1 = bim_history.undo_transaction(pdir, "rev1", rebuild_ifc=True)
            self.assertTrue(u1["ok"])
            spec_u1, _ = engine.load_spec(pdir, "rev1")
            self.assertEqual(len(spec_u1.get("bim_cad_features") or []), 0)
            self.assertEqual(len(ifcopenshell.open(ifc_path).by_type("IfcTriangulatedFaceSet")), 0)

            # 6. Redo tx1 -> brings back curved wall in spec & IFC4
            rd1 = bim_history.redo_transaction(pdir, "rev1", rebuild_ifc=True)
            self.assertTrue(rd1["ok"])
            self.assertEqual(rd1["redoneTxUid"], app1["txUid"])
            spec_r1, _ = engine.load_spec(pdir, "rev1")
            self.assertEqual(len(spec_r1.get("bim_cad_features") or []), 1)
            self.assertGreaterEqual(len(ifcopenshell.open(ifc_path).by_type("IfcTriangulatedFaceSet")), 1)

            # 7. Time-travel rollback back to tx2_uid (or apply tx2 again via redo)
            rd2 = bim_history.redo_transaction(pdir, "rev1", rebuild_ifc=True)
            self.assertTrue(rd2["ok"])
            rb = bim_history.rollback_to_transaction(pdir, "rev1", app1["txUid"], rebuild_ifc=True)
            self.assertTrue(rb["ok"])
            spec_rb, _ = engine.load_spec(pdir, "rev1")
            self.assertNotEqual(((spec_rb.get("exterior_config") or {}).get("part_materials") or {}).get("walls", {}).get("colorHex"), "#F4EFE6")
            self.assertEqual(len(spec_rb.get("bim_cad_features") or []), 1)

    def test_tiered_gate_locks_and_atomic_rollback_on_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._new_project(tmp)

            # Verify floor-1 height phrasing & missing opening_void_guid resilience
            h_prev = bim_tx_gate.preview_chat_transaction(
                pdir, "rev1", "tăng chiều cao tầng 1 lên 3.9m", use_ai=False
            )
            self.assertTrue(h_prev["ok"])
            self.assertIn("3.9m", "; ".join(h_prev.get("diffSummary") or []))
            tx_row = bim_history.get_transaction(pdir, h_prev["txUid"], include_specs=True)
            if tx_row and tx_row.get("afterSpec", {}).get("openings"):
                tx_row["afterSpec"]["openings"][0].pop("opening_void_guid", None)
                from ai_architect_backend.arch import ifc_builder
                ifc_tmp = os.path.join(tmp, "void_resilient.ifc")
                ifc_builder.compile_ifc4(tx_row["afterSpec"], ifc_tmp)
                self.assertTrue(os.path.isfile(ifc_tmp))

            # Major edit (increase floors -> 4) MUST require Preview -> Apply in auto mode
            res_major = bim_tx_gate.execute_safe_chat_command(
                pdir,
                "rev1",
                "nâng lên 4 tầng",
                stage_id=2,
                use_ai=False,
                execution_mode="auto",
            )
            self.assertTrue(res_major["ok"])
            self.assertTrue(res_major.get("requiresConfirm"))
            self.assertEqual(res_major.get("severity"), "major")

            spec_untouched, _ = engine.load_spec(pdir, "rev1")
            non_roof = [s for s in spec_untouched["storeys"] if not s.get("is_roof")]
            self.assertEqual(len(non_roof), 3)

            # Lock walls and verify Preview rejects wall change
            flow_locks.set_lock(pdir, "walls", by="KTS", note="Chốt tường", unlock=False)
            locked_prev = bim_tx_gate.preview_chat_transaction(
                pdir, "rev1", "đổi màu tường sang màu trắng kem", use_ai=False
            )
            self.assertFalse(locked_prev["ok"])
            self.assertTrue(locked_prev.get("lockedConflicts"))
            flow_locks.set_lock(pdir, "walls", by="KTS", unlock=True)

            # Atomic Rollback: simulate compile_ifc4 failure during apply_staged_transaction
            with patch("ai_architect_backend.arch.ifc_builder.compile_ifc4", side_effect=RuntimeError("Simulated IFC error")):
                failed = bim_tx_gate.apply_staged_transaction(pdir, "rev1", res_major["txUid"], rebuild_ifc=True, rebuild_drawings=False)
            self.assertFalse(failed["ok"])
            self.assertTrue(failed.get("rolledBack"))

            spec_restored, _ = engine.load_spec(pdir, "rev1")
            non_roof_after = [s for s in spec_restored["storeys"] if not s.get("is_roof")]
            self.assertEqual(len(non_roof_after), 3)

    def test_mcp_server_tools_and_cli_subprocesses(self):
        tools = mcp_tools.list_tools()
        self.assertGreaterEqual(len(tools), 25)

        init_resp = mcp_server.handle_jsonrpc_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(init_resp["result"]["serverInfo"]["name"], "ai-architect-mcp")

        list_resp = mcp_server.handle_jsonrpc_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        self.assertGreaterEqual(len(list_resp["result"]["tools"]), 25)

        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._new_project(tmp)

            sum_resp = mcp_server.handle_jsonrpc_message(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "bim_get_project_summary", "arguments": {"project_dir": pdir}},
                }
            )
            self.assertFalse(sum_resp["result"]["isError"])
            self.assertEqual(sum_resp["result"]["structuredContent"]["floors"], 3)

            mat_res = mcp_tools.call_tool("bim_set_part_material", {"project_dir": pdir, "part_id": "walls", "color_hex": "#ECE7DF"})
            self.assertTrue(mat_res["ok"])
            self.assertTrue(mat_res.get("txUid"))

            # Real CLI & MCP stdio binaries in .venv/bin
            venv_bin = os.path.dirname(sys.executable)
            cli_bin = os.path.join(venv_bin, "ai-architect-cli")
            mcp_bin = os.path.join(venv_bin, "ai-architect-mcp")

            prev_cli = subprocess.run(
                [cli_bin, "preview", pdir, "thêm cửa vòm tân cổ điển tầng 1"],
                capture_output=True,
                text=True,
                check=True,
            )
            prev_data = json.loads(prev_cli.stdout)
            self.assertTrue(prev_data["ok"])
            tx_uid = prev_data["txUid"]

            app_cli = subprocess.run(
                [cli_bin, "apply", pdir, tx_uid],
                capture_output=True,
                text=True,
                check=True,
            )
            app_data = json.loads(app_cli.stdout)
            self.assertTrue(app_data["ok"])

            hist_cli = subprocess.run(
                [cli_bin, "history", pdir],
                capture_output=True,
                text=True,
                check=True,
            )
            hist_data = json.loads(hist_cli.stdout)
            self.assertTrue(hist_data["canUndo"])
            self.assertEqual(hist_data["currentTxUid"], tx_uid)

            # Real stdio JSON-RPC over pipe with ai-architect-mcp
            stdio_input = (
                json.dumps({"jsonrpc": "2.0", "id": 10, "method": "initialize", "params": {}}) + "\n"
                + json.dumps({"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {"name": "bim_history_undo", "arguments": {"project_dir": pdir}}}) + "\n"
            )
            mcp_proc = subprocess.run(
                [mcp_bin],
                input=stdio_input,
                capture_output=True,
                text=True,
                check=True,
            )
            lines = [json.loads(ln) for ln in mcp_proc.stdout.strip().splitlines() if ln.strip()]
            self.assertEqual(len(lines), 2)
            self.assertTrue(lines[1]["result"]["structuredContent"]["ok"])

            # Verify RPC worker parity for history_list
            rpc_hist = aa_rpc_worker._handle({"cmd": "history_list", "args": {"project_dir": pdir, "rev": "rev1"}})
            self.assertTrue(rpc_hist["ok"])
            self.assertTrue(rpc_hist["canRedo"])


if __name__ == "__main__":
    unittest.main()
