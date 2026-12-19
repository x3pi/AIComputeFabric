"""Verification tests for 3-lane worker pool, Delta Sync, Live 3D Preview & Auto-Apply severity rules."""
from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
import urllib.request

from ai_architect_backend import http_server, worker_pool
from ai_architect_backend.arch import (
    aa_chat_nlp,
    aa_intake,
    bim_history,
    bim_tx_gate,
    engine,
)
from ai_architect_backend.arch.rpc_handlers import RPC_HANDLERS


class TestTieredWorkerAndFastEdit(unittest.TestCase):
    def _new_project(self, tmp: str) -> str:
        created = aa_intake.create_project_intake(
            tmp,
            {
                "name": "Fast Edit & Delta Sync",
                "houseType": "nha_pho",
                "landWidth": 5.0,
                "landLength": 16.0,
                "floors": 3,
                "bedrooms": 3,
                "targetBudgetM": 2300,
                "roofType": "Mái bằng",
            },
        )
        return created["projectDir"]

    def test_three_lane_worker_pool_routing_and_health(self) -> None:
        self.assertTrue(worker_pool.INTERACTIVE_CMDS.isdisjoint(worker_pool.BATCH_GPU_CMDS))
        self.assertEqual(
            worker_pool.HEAVY_CMDS,
            worker_pool.INTERACTIVE_CMDS | worker_pool.BATCH_GPU_CMDS,
        )

        httpd, pool = http_server.make_http_server(
            host="127.0.0.1",
            port=0,
            fast_workers=1,
            interactive_workers=1,
            heavy_workers=1,
        )
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        port = httpd.server_address[1]
        try:
            self.assertIs(pool.lane_for("ping"), pool.fast)
            self.assertIs(pool.lane_for("tx_preview"), pool.fast)
            self.assertIs(pool.lane_for("bim_params"), pool.interactive)
            self.assertIs(pool.lane_for("sync_all_stages"), pool.interactive)
            self.assertIs(pool.lane_for("gauntlet_run_full_pipeline"), pool.heavy)
            self.assertIs(pool.lane_for("dossier_run_sovereign_studio"), pool.heavy)

            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(data["ok"])
            self.assertIn("fast", data["pool"])
            self.assertIn("interactive", data["pool"])
            self.assertIn("heavy", data["pool"])
        finally:
            pool.shutdown()
            httpd.shutdown()
            httpd.server_close()

    def test_major_preview_returns_live_3d_blueprint_and_minor_auto_applies(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aa_fast_edit_") as tmp:
            pdir = self._new_project(tmp)

            # Minor: paint + pergola -> autoApplied=True without confirmation
            r_minor = aa_chat_nlp.apply_vietnamese_chat_command(
                pdir,
                "rev1",
                "đổi màu tường sang màu trắng kem",
                stage_id=2,
                use_ai=False,
                execution_mode="auto",
            )
            self.assertTrue(r_minor["ok"])
            self.assertTrue(r_minor.get("autoApplied"))
            self.assertFalse(r_minor.get("requiresConfirm"))

            # Major: smart roof / floor increase -> staged preview with previewBlueprint3d
            r_major = aa_chat_nlp.apply_vietnamese_chat_command(
                pdir,
                "rev1",
                "nâng lên 4 tầng",
                stage_id=2,
                use_ai=False,
                execution_mode="auto",
            )
            self.assertTrue(r_major["ok"])
            self.assertTrue(r_major.get("requiresConfirm"))
            self.assertEqual(r_major.get("severity"), "major")
            self.assertIsInstance(r_major.get("previewBlueprint3d"), dict)
            self.assertTrue(len(r_major["previewBlueprint3d"].get("elements") or []) > 0)

            # Disk spec remains untouched (still 3 storeys) until explicit apply
            spec_disk, _ = engine.load_spec(pdir, "rev1")
            non_roof = [s for s in spec_disk["storeys"] if not s.get("is_roof")]
            self.assertEqual(len(non_roof), 3)

            # Fast tx_apply without IFC/drawings rebuild commits cleanly
            app = bim_tx_gate.apply_staged_transaction(
                pdir, "rev1", r_major["txUid"], rebuild_ifc=False, rebuild_drawings=False
            )
            self.assertTrue(app["ok"])
            self.assertTrue(app["applied"])
            spec_after, _ = engine.load_spec(pdir, "rev1")
            non_roof_after = [s for s in spec_after["storeys"] if not s.get("is_roof")]
            self.assertEqual(len(non_roof_after), 4)

            # 1-click undo reverts cleanly
            u = bim_history.undo_transaction(pdir, "rev1", rebuild_ifc=False)
            self.assertTrue(u["ok"])
            spec_undo, _ = engine.load_spec(pdir, "rev1")
            non_roof_undo = [s for s in spec_undo["storeys"] if not s.get("is_roof")]
            self.assertEqual(len(non_roof_undo), 3)

    def test_sync_all_stages_uses_delta_fast_mode_for_interior_updates(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aa_delta_sync_") as tmp:
            pdir = self._new_project(tmp)
            sync_fn = RPC_HANDLERS["sync_all_stages"]
            res = sync_fn(
                {
                    "project_dir": pdir,
                    "rev": "rev1",
                    "staleStages": [9, 10],
                    "uiPayload": {
                        "projectCode": "DELTA-01",
                        "projectTitle": "Nhà phố Delta Sync",
                        "sourceStage": 6,
                        "resyncArchitecture": False,
                        "requirements": {"landWidth": 5.0, "landLength": 16.0, "floors": 3, "houseTypeId": "nha-pho"},
                        "interior": {"activeRoomId": "living", "toneId": "warm-oak", "lightingId": "warm"},
                    },
                },
                lambda _s, _p, _m: None,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["syncMode"], "delta_fast")
            self.assertTrue(res["structure"]["skipped"])
            self.assertTrue(res["mep"]["skipped"])
            self.assertIn("boq", res["synced"])
            self.assertNotIn("drawings", res["synced"])


if __name__ == "__main__":
    unittest.main()
