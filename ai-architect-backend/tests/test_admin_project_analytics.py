"""Unit & UI-syntax tests for Admin Per-Project Telemetry & Bottleneck Analytics."""
from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from ai_architect_backend import admin_telemetry, admin_ui  # noqa: E402
from ai_architect_backend.arch import bim_history  # noqa: E402


class TestAdminProjectAnalytics(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.data_dir = os.path.join(self.tmp.name, "data")
        self.projects_root = os.path.join(self.data_dir, "projects")
        os.makedirs(self.projects_root, exist_ok=True)
        os.makedirs(os.path.join(self.data_dir, "telemetry"), exist_ok=True)

        self.db_path = os.path.join(self.data_dir, "ai-architect.sqlite")
        conn = sqlite3.connect(self.db_path)
        conn.executescript(
            """
            CREATE TABLE accounts (
              email TEXT PRIMARY KEY,
              phone TEXT NOT NULL DEFAULT '',
              credits INTEGER NOT NULL DEFAULT 0,
              signup_bonus_granted INTEGER NOT NULL DEFAULT 0,
              full_package_active INTEGER NOT NULL DEFAULT 0,
              payload_json TEXT NOT NULL,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );
            CREATE TABLE auth_sessions (
              token TEXT PRIMARY KEY,
              email TEXT NOT NULL,
              expires_at INTEGER NOT NULL
            );
            CREATE TABLE payment_orders (
              order_id TEXT PRIMARY KEY
            );
            CREATE TABLE projects (
              project_code TEXT PRIMARY KEY,
              owner_email TEXT NOT NULL,
              project_title TEXT NOT NULL,
              house_type_id TEXT NOT NULL,
              current_stage INTEGER NOT NULL DEFAULT 1,
              cadfabric_project_id TEXT NOT NULL,
              active_rev TEXT NOT NULL DEFAULT 'rev1',
              meta_json TEXT NOT NULL,
              snapshot_json TEXT NOT NULL,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            "INSERT INTO accounts VALUES (?, ?, ?, 1, 0, ?, ?, ?)",
            ("qa@test.vn", "0900000000", 1000, "{}", "2026-12-17T00:00:00Z", "2026-12-17T00:00:00Z"),
        )
        conn.execute(
            "INSERT INTO projects VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "ARC-100001",
                "qa@test.vn",
                "Nhà phố 3 tầng Test",
                "nha-pho",
                10,
                "aa-arc-100001",
                "rev1",
                "{}",
                json.dumps(
                    {
                        "messages": [
                            {"id": "m1", "role": "user", "text": "thêm lam gỗ mặt tiền", "timeLabel": "08:00"},
                            {"id": "m2", "role": "assistant", "text": "Đã gắn 12 thanh lam.", "badge": "Auto Lam", "timeLabel": "08:01"},
                        ]
                    },
                    ensure_ascii=False,
                ),
                "2026-12-17T10:00:00Z",
                "2026-12-17T10:30:00Z",
            ),
        )
        conn.commit()
        conn.close()

        cf_proj_dir = os.path.join(self.projects_root, "aa-arc-100001")
        bim_history.commit_transaction(
            cf_proj_dir,
            "rev1",
            actor="ai_chat",
            source="chat",
            severity="minor",
            prompt="thêm lam gỗ mặt tiền",
            summary_vi=["Auto Lam mặt front: 12 thanh = 12.0 md"],
            tool_calls=[{"tool": "bim_add_louver_system", "params": {"side": "front"}}],
            before_spec={"id": "before"},
            after_spec={"id": "after"},
            metrics={"deltaCostVnd": 12500000},
        )

        rev_dir = os.path.join(self.projects_root, "aa-arc-100001", "revisions", "rev1")
        for sub in ("sovereign_studio/renders", "build", "cost", "drawings"):
            os.makedirs(os.path.join(rev_dir, sub), exist_ok=True)
        with open(os.path.join(rev_dir, "sovereign_studio", "sovereign_scene.glb"), "wb") as f:
            f.write(b"GLB")
        with open(os.path.join(rev_dir, "sovereign_studio", "renders", "01.png"), "wb") as f:
            f.write(b"PNG")
        with open(os.path.join(rev_dir, "build", "design.ifc"), "w", encoding="utf-8") as f:
            f.write("ISO-10303-21;")
        with open(os.path.join(rev_dir, "drawings", "Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf"), "wb") as f:
            f.write(b"%PDF")
        with open(os.path.join(rev_dir, "drawings", "Ban_Ve_MEP_AutoCAD.dxf"), "w", encoding="utf-8") as f:
            f.write("0\nEOF\n")
        with open(os.path.join(rev_dir, "drawings", "Ho_So_Ban_Ve_Ket_Cau_A3.pdf"), "wb") as f:
            f.write(b"%PDF")
        with open(os.path.join(self.projects_root, "aa-arc-100001", "Ho_So_Ban_Giao_rev1_Full.zip"), "wb") as f:
            f.write(b"PK")

        with open(os.path.join(rev_dir, "sovereign_studio", "sovereign_metrics.json"), "w", encoding="utf-8") as f:
            json.dump(
                {
                    "mode": "sovereign",
                    "total_wall_s": 900.0,
                    "final_render_s": 120.0,
                    "rounds_executed": 3,
                    "max_rounds_setting": 3,
                    "best_round": 2,
                    "best_score": 82,
                    "orchestrator_model": "auto",
                    "critic_model": "auto",
                    "rounds": [
                        {"round": 1, "label": "R1", "agent_s": 150.0, "render_s": 70.0, "critic_s": 30.0, "visual_score_100": 72},
                        {"round": 2, "label": "R2", "agent_s": 180.0, "render_s": 75.0, "critic_s": 35.0, "visual_score_100": 82},
                        {"round": 3, "label": "R3", "agent_s": 160.0, "render_s": 60.0, "critic_s": 20.0, "visual_score_100": 79},
                    ],
                },
                f,
            )
        with open(os.path.join(rev_dir, "build", "construction_readiness_audit.json"), "w", encoding="utf-8") as f:
            json.dump(
                {
                    "verdict": "READY_FOR_ENGINEER_SIGN_OFF",
                    "readiness_score_100": 95,
                    "blend_size_mb": 14.2,
                    "mesh_errors": 0,
                    "pdf_audit": {"page_count": 8},
                    "mep_pdf_audit": {"page_count": 32},
                    "struct_pdf_audit": {"page_count": 10},
                },
                f,
            )
        with open(os.path.join(rev_dir, "cost", "estimate.json"), "w", encoding="utf-8") as f:
            json.dump({"mode_2_detailed_boq_summary": {"known_combined_subtotal_vnd": 1850000000}}, f)
        with open(os.path.join(rev_dir, "design_spec.json"), "w", encoding="utf-8") as f:
            json.dump(
                {
                    "site": {"width_mm": 5000, "depth_mm": 16000},
                    "storeys": [{"id": "F1"}, {"id": "F2"}, {"id": "F3"}],
                    "spaces": [{"id": "R1"}, {"id": "R2"}],
                    "vn_smart_roof": {"metrics": {"label_vi": "Mái Nhật"}},
                    "parametric_louvers": [{"id": "L1"}],
                },
                f,
            )

        self.timing_log = os.path.join(self.data_dir, "telemetry", "backend_timings.jsonl")
        rows = [
            {"cmd": "ui_upsert_project", "lane": "heavy", "projectId": "aa-arc-100001", "status": "ok", "totalMs": 50000, "pythonMs": 49000, "queueWaitMs": 10, "completedAt": 1797500000000},
            {"cmd": "tx_apply", "lane": "fast", "projectId": "aa-arc-100001", "status": "ok", "totalMs": 3200, "pythonMs": 3100, "queueWaitMs": 5, "completedAt": 1797500010000},
            {"cmd": "sync_all_stages", "lane": "fast", "projectId": "aa-arc-100001", "status": "ok", "totalMs": 3500, "pythonMs": 3400, "queueWaitMs": 5, "completedAt": 1797500020000},
            {"cmd": "gauntlet_run_full_pipeline", "lane": "heavy", "projectId": "aa-arc-100001", "status": "ok", "totalMs": 910000, "pythonMs": 909000, "queueWaitMs": 15, "completedAt": 1797500930000},
            {"cmd": "audit_construction_readiness", "lane": "fast", "projectId": "aa-arc-100001", "status": "ok", "totalMs": 6000, "pythonMs": 5900, "queueWaitMs": 3, "completedAt": 1797500940000},
        ]
        with open(self.timing_log, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")

        self._orig_env = {k: os.environ.get(k) for k in ("AI_ARCHITECT_SQLITE_DB", "AI_ARCHITECT_PROJECTS_ROOT", "AI_ARCHITECT_TIMING_LOG")}
        os.environ["AI_ARCHITECT_SQLITE_DB"] = self.db_path
        os.environ["AI_ARCHITECT_PROJECTS_ROOT"] = self.projects_root
        os.environ["AI_ARCHITECT_TIMING_LOG"] = self.timing_log

    def tearDown(self) -> None:
        for k, v in self._orig_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def test_projects_analytics_and_csv(self) -> None:
        res = admin_telemetry.get_projects_analytics()
        self.assertTrue(res["ok"])
        self.assertEqual(res["summary"]["totalProjects"], 1)
        self.assertEqual(res["summary"]["with3dCount"], 1)
        self.assertEqual(res["summary"]["withSovereignCount"], 1)
        self.assertTrue(res["insights"])

        p = res["projects"][0]
        self.assertEqual(p["projectCode"], "ARC-100001")
        self.assertEqual(p["lotSize"], "5×16m")
        self.assertEqual(p["timings"]["openbim3dMs"], 50000.0)
        self.assertEqual(p["timings"]["sovereignMs"], 910000.0)
        self.assertEqual(p["topBottleneck"]["label"], "Sovereign AI Agent")
        self.assertEqual(p["qa"]["mepPdfPages"], 32)
        self.assertEqual(p["qa"]["structPdfPages"], 10)
        self.assertEqual(p["boq"]["knownVnd"], 1850000000.0)

        csv_text = admin_telemetry.render_projects_analytics_csv(res)
        self.assertTrue(csv_text.startswith("\ufeffprojectCode,cadfabricProjectId,"))
        self.assertIn("ARC-100001,aa-arc-100001,", csv_text)
        self.assertIn("50.00", csv_text)
        self.assertIn("910.00", csv_text)

    def test_project_detail_round_deltas_and_wasted_round_hint(self) -> None:
        det = admin_telemetry.get_project_detail_analytics(project_code="ARC-100001")
        self.assertTrue(det["ok"])
        rounds = det["sovereign"]["rounds"]
        self.assertEqual([r["deltaScore"] for r in rounds], [None, 10.0, -3.0])
        hints_joined = "\n".join(det["optimizationHints"])
        self.assertIn("Vòng R2/3", hints_joined)
        self.assertIn("early-stop", hints_joined)
        self.assertEqual(len(det["chatMessages"]), 2)
        self.assertEqual(det["chatMessages"][0]["role"], "user")
        self.assertEqual(det["chatMessages"][0]["text"], "thêm lam gỗ mặt tiền")
        self.assertEqual(len(det["bimTransactions"]), 1)
        self.assertEqual(det["bimTransactions"][0]["tools"], ["bim_add_louver_system"])
        self.assertEqual(det["bimTransactions"][0]["deltaCostVnd"], 12500000.0)

    def test_admin_html_inline_js_syntax(self) -> None:
        html = admin_ui.render_admin_html()
        m = re.search(r"<script>([\s\S]*)</script>", html)
        self.assertIsNotNone(m)
        js_code = m.group(1)
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as jf:
            jf.write(js_code)
            jpath = jf.name
        try:
            proc = subprocess.run(["node", "--check", jpath], capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, f"node --check failed:\n{proc.stderr}")
        finally:
            os.remove(jpath)


if __name__ == "__main__":
    unittest.main()
