"""Structural and registry invariants for the modularized `ai_architect_backend` package."""
from __future__ import annotations

import ast
import unittest

from ai_architect_backend import http_server, worker_pool
from ai_architect_backend.arch import aa_rpc_worker, sovereign_agent_studio as sas
from ai_architect_backend.arch.rpc_handlers import RPC_HANDLERS


class TestAiArchitectStructureInvariants(unittest.TestCase):
    def test_rpc_registry_has_all_unique_commands(self) -> None:
        cmds = aa_rpc_worker.list_rpc_commands()
        self.assertGreaterEqual(len(cmds), 76)
        self.assertEqual(len(cmds), len(set(cmds)))
        self.assertEqual(set(cmds), set(RPC_HANDLERS.keys()))
        required = {
            "ping",
            "create_project",
            "ui_upsert_project",
            "import_dxf_floorplan",
            "parse_dxf_planar",
            "get_decoupled_scene_manifest",
            "apply_manifest_transform_patch",
            "render_blueprint_archviz",
            "warm_blender_status",
            "mep_design_plumbing",
            "tx_preview",
            "tx_apply",
            "sovereign_resume_info",
            "admin_get_overview",
            "audit_construction_readiness",
            "bim_audit_design_sanity",
        }
        self.assertTrue(required.issubset(set(cmds)))
        self.assertIn("interior_rerender_shot", worker_pool.HEAVY_CMDS)
        self.assertNotIn("interior_rerender", worker_pool.HEAVY_CMDS)
        self.assertTrue(worker_pool.HEAVY_CMDS.issubset(set(cmds)))

    def test_http_server_reexports_worker_pool_symbols(self) -> None:
        for name in (
            "HEAVY_CMDS",
            "QueueFullError",
            "RpcTimeoutError",
            "SubprocessWorkerPool",
            "_LanePool",
            "_WorkerProcess",
        ):
            self.assertIs(getattr(http_server, name), getattr(worker_pool, name))

    def test_sovereign_templates_are_valid_python(self) -> None:
        template_attrs = (
            "_SCENE_CORE_SRC",
            "_MOD_01_SRC",
            "_MOD_02_SRC",
            "_MOD_03_SRC",
            "_MOD_04_SRC",
            "_MOD_04A_INTERIOR_SRC",
            "_MOD_04B_LANDSCAPE_SRC",
            "_RENDER_SCENE_SRC",
        )
        for attr in template_attrs:
            src = getattr(sas, attr, None)
            self.assertIsInstance(src, str, f"Missing template {attr}")
            self.assertGreater(len(src), 200, f"Template {attr} unexpectedly small")
            ast.parse(src, filename=attr)


if __name__ == "__main__":
    unittest.main()
