"""Tests and latency benchmarks for Agent-First Auto Lam, VN Smart Roof, and SQLite 1-click Rollback."""
from __future__ import annotations

import os
import tempfile
import time
import unittest

from ai_architect_backend import mcp_tools
from ai_architect_backend.arch import aa_intake, aa_rpc_worker, bim_history, engine
from ai_architect_backend.arch.kit import louver_system, vn_smart_roof
from ai_architect_backend.arch.rpc_handlers import RPC_HANDLERS
from ai_architect_backend.arch_libraries.norms_materials import __file__ as _norms_pkg_file  # noqa: F401
from ai_architect_backend.arch.cost_vn import estimate_project_cost
from ai_architect_backend.arch.qto_engine import compute_project_qto


class TestAgentFirstParametricAndRollback(unittest.TestCase):
    def _create_sample_project(self, root: str) -> str:
        created = aa_intake.create_project_intake(
            root,
            {
                "name": "Agent-First Parametric Demo",
                "houseType": "nha_pho",
                "landWidth": 5.5,
                "landLength": 16.0,
                "floors": 3,
                "bedrooms": 3,
                "targetBudgetM": 2600,
                "roofType": "Mái bằng",
            },
        )
        return created["projectDir"]

    def test_01_auto_louver_solar_cutout_boq_and_timing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._create_sample_project(tmp)
            spec, spath = engine.load_spec(pdir, "rev1")
            spec.setdefault("site", {})["north_angle_deg"] = 90.0  # Front faces West (270 deg)
            from ai_architect_backend.arch.flow_io import _write_json
            _write_json(spath, spec)

            res = louver_system.apply_louver_system_to_project(
                pdir,
                "rev1",
                facade="auto",
                storey_id="F2",
                orientation="vertical",
                pattern="alternating",
                coverage_ratio=0.9,
                cutout_openings=True,
                rebuild_ifc=False,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["metrics"]["facade"], "front")
            self.assertTrue(res["metrics"]["west_exposed"])
            self.assertEqual(res["metrics"]["blade_angle_deg"], 30.0)
            self.assertGreater(res["metrics"]["slat_count"], 3)
            self.assertGreater(res["metrics"]["total_linear_m"], 5.0)
            self.assertEqual(res["qtoRecord"]["work_code"], "LOUVER_SLAT_LINEAR_M")
            self.assertEqual(res["qtoRecord"]["unit"], "md")

            spec_after, _ = engine.load_spec(pdir, "rev1")
            bp_slats = [
                e for e in (spec_after.get("blueprint_3d") or {}).get("elements", [])
                if e.get("tag") == "parametric_louver_slat"
            ]
            self.assertEqual(len(bp_slats), res["metrics"]["slat_count"])

            qto = compute_project_qto(spec_after)
            est = estimate_project_cost(spec_after, qto)
            louver_lines = [
                ln for ln in (est.get("boq_lines") or [])
                if ln.get("work_code") == "LOUVER_SLAT_LINEAR_M"
            ]
            self.assertEqual(len(louver_lines), 1)
            self.assertGreater(int(louver_lines[0]["line_total_vnd"] or 0), 0)
            print(
                f"BENCH_AUTO_LOUVER: slats={res['metrics']['slat_count']} "
                f"md={res['metrics']['total_linear_m']} elapsed_ms={res['elapsedMs']}"
            )

    def test_02_vn_smart_roof_all_styles_no_double_count_and_timing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._create_sample_project(tmp)
            for style, expected_kind in (
                ("mai_nhat", "japanese"),
                ("mai_thai", "thai"),
                ("mansard", "mansard"),
            ):
                res = vn_smart_roof.apply_vn_smart_roof_to_project(
                    pdir,
                    "rev1",
                    roof_style=style,
                    rebuild_ifc=False,
                )
                self.assertTrue(res["ok"])
                m = res["metrics"]
                self.assertEqual(m["ext_roof_kind"], expected_kind)
                self.assertGreater(m["sloped_area_m2"], 40.0)
                self.assertGreater(m["tile_count"], 400)
                self.assertGreater(m["steel_framing_kg"], 200.0)
                self.assertGreater(m["ridge_hip_linear_m"], 5.0)
                print(
                    f"BENCH_SMART_ROOF[{style}]: area={m['sloped_area_m2']}m2 "
                    f"tiles={m['tile_count']} steel={m['steel_framing_kg']}kg elapsed_ms={res['elapsedMs']}"
                )

            # Confirm zero double-counting with BP3D-ROOF-COVER in QTO/BOQ
            spec_after, _ = engine.load_spec(pdir, "rev1")
            qto = compute_project_qto(spec_after)
            work_codes = [r.get("work_code") for r in qto.get("qto_records") or []]
            self.assertIn("ROOF_TRUSS_STEEL_KG", work_codes)
            self.assertIn("ROOF_TILE_UNIT_PC", work_codes)
            self.assertIn("ROOF_RIDGE_TILE_M", work_codes)
            self.assertNotIn("PITCHED_ROOF_TILE_M2", work_codes)

            est = estimate_project_cost(spec_after, qto)
            for wc in ("ROOF_TRUSS_STEEL_KG", "ROOF_TILE_UNIT_PC", "ROOF_RIDGE_TILE_M"):
                lines = [ln for ln in (est.get("boq_lines") or []) if ln.get("work_code") == wc]
                self.assertEqual(len(lines), 1, f"Expected BOQ line for {wc}")
                self.assertGreater(int(lines[0]["line_total_vnd"] or 0), 0)

    def test_03_mcp_rpc_and_1click_rollback_sequence(self) -> None:
        tool_names = {t["name"] for t in mcp_tools.list_tools()}
        self.assertIn("bim_add_louver_system", tool_names)
        self.assertIn("bim_build_vn_smart_roof", tool_names)
        self.assertIn("add_louver_system", RPC_HANDLERS)
        self.assertIn("build_vn_smart_roof", RPC_HANDLERS)

        with tempfile.TemporaryDirectory() as tmp:
            pdir = self._create_sample_project(tmp)
            # tx1: AI adds Auto Lam via RPC handler
            r1 = aa_rpc_worker._handle({
                "cmd": "add_louver_system",
                "args": {"project_dir": pdir, "rev": "rev1", "facade": "auto", "storeyId": "F2"},
            })
            self.assertTrue(r1["ok"])
            tx1 = r1["txUid"]

            # tx2: AI builds VN Smart Roof via MCP tool
            r2 = mcp_tools.call_tool("bim_build_vn_smart_roof", {
                "project_dir": pdir,
                "rev": "rev1",
                "roof_style": "mai_thai",
            })
            self.assertTrue(r2["ok"])
            tx2 = r2["txUid"]

            # Diff between tx1 and tx2
            diff = bim_history.diff_transactions(pdir, tx1, tx2)
            self.assertTrue(diff["ok"])

            # 1-click Rollback back to tx1 (before Smart Roof)
            t0 = time.perf_counter()
            rb = bim_history.rollback_to_transaction(pdir, "rev1", target_tx_uid=tx1, rebuild_ifc=False)
            rb_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            self.assertTrue(rb["ok"])
            self.assertEqual(rb["restoredToTxUid"], tx1)

            spec_rb, _ = engine.load_spec(pdir, "rev1")
            self.assertTrue(bool(spec_rb.get("parametric_louvers")))
            self.assertFalse(bool(spec_rb.get("vn_smart_roof")))

            # Undo rollback + Smart Roof? Wait: rollback_to_transaction appended a rollback audit tx; undo reverts rollback, or undo_transaction from tx1
            # Test undo_transaction cleanly reverts the latest applied tx (rollback audit tx) and returns ok=True
            u1 = bim_history.undo_transaction(pdir, "rev1", rebuild_ifc=False)
            self.assertTrue(u1["ok"])
            print(f"BENCH_1CLICK_ROLLBACK: rollback_ms={rb_ms}")


if __name__ == "__main__":
    unittest.main()
