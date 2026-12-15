"""Unit & HTTP server tests for SQLite User & Project administration (`admin_store.py`)."""
import json
import os
import sqlite3
import tempfile
import threading
import time
import unittest
import urllib.request
from unittest import mock

from ai_architect_backend import admin_store, http_server


def _seed_sqlite_and_disk(db_path: str, projects_root: str) -> None:
    data_dir = os.path.dirname(db_path)
    os.makedirs(projects_root, exist_ok=True)
    os.makedirs(os.path.join(data_dir, "workspaces"), exist_ok=True)

    con = sqlite3.connect(db_path)
    con.executescript(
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
        CREATE TABLE payment_orders (
          order_id TEXT PRIMARY KEY, owner_email TEXT NOT NULL, project_id TEXT NOT NULL DEFAULT '',
          kind TEXT NOT NULL, pack_id TEXT NOT NULL, amount_vnd INTEGER NOT NULL,
          credits_granted INTEGER NOT NULL, transfer_memo TEXT NOT NULL, status TEXT NOT NULL,
          applied INTEGER NOT NULL DEFAULT 0, payload_json TEXT NOT NULL, created_at TEXT NOT NULL, paid_at TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE claimed_bonuses (claim_key TEXT PRIMARY KEY, owner_email TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT '');
        CREATE TABLE auth_sessions (token TEXT PRIMARY KEY, email TEXT NOT NULL, expires_at INTEGER NOT NULL);
        CREATE TABLE otp_challenges (challenge_id TEXT PRIMARY KEY, target_email TEXT NOT NULL, expires_at INTEGER NOT NULL, payload_json TEXT NOT NULL);
        CREATE TABLE projects (
          project_code TEXT PRIMARY KEY, owner_email TEXT NOT NULL, project_title TEXT NOT NULL,
          house_type_id TEXT NOT NULL, current_stage INTEGER NOT NULL DEFAULT 1,
          cadfabric_project_id TEXT NOT NULL, active_rev TEXT NOT NULL DEFAULT 'rev1',
          meta_json TEXT NOT NULL, snapshot_json TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        """
    )
    now = "2026-12-15T00:00:00.000Z"
    acc1 = {"email": "alice@test.vn", "phone": "0911222333", "credits": 1000, "fullPackageActive": False, "ledgerHistory": []}
    acc2 = {"email": "bob@test.vn", "phone": "0988777666", "credits": 5000, "fullPackageActive": True, "ledgerHistory": []}
    con.execute("INSERT INTO accounts VALUES (?, ?, ?, 1, 0, ?, ?, ?)", ("alice@test.vn", "0911222333", 1000, json.dumps(acc1), now, now))
    con.execute("INSERT INTO accounts VALUES (?, ?, ?, 1, 1, ?, ?, ?)", ("bob@test.vn", "0988777666", 5000, json.dumps(acc2), now, now))
    con.execute("INSERT INTO auth_sessions VALUES (?, ?, ?)", ("tok-alice", "alice@test.vn", int(time.time() * 1000) + 600000))
    con.execute(
        "INSERT INTO projects VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("ARC-101", "alice@test.vn", "Nhà phố Alice", "nha-pho", 2, "aa-arc-101", "rev1", "{}", "{}", now, now),
    )
    con.execute(
        "INSERT INTO projects VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("ARC-102", "bob@test.vn", "Biệt thự Bob", "biet-thu", 4, "aa-arc-102", "rev2", "{}", "{}", now, now),
    )
    con.commit()
    con.close()

    os.makedirs(os.path.join(projects_root, "aa-arc-101"), exist_ok=True)
    os.makedirs(os.path.join(projects_root, "aa-arc-102"), exist_ok=True)
    with open(os.path.join(data_dir, "workspaces", "ARC-101.json"), "w", encoding="utf-8") as f:
        f.write("{}")
    with open(os.path.join(data_dir, "workspaces", "ARC-102.json"), "w", encoding="utf-8") as f:
        f.write("{}")
    with open(os.path.join(data_dir, "workspace-db.json"), "w", encoding="utf-8") as f:
        json.dump({"projects": {"ARC-101": {"projectCode": "ARC-101"}, "ARC-102": {"projectCode": "ARC-102"}}}, f)


class TestAdminUsersStoreAndHttp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "ai-architect.sqlite")
        self.proj_root = os.path.join(self.tmp.name, "projects")
        self.models_cfg = os.path.join(self.tmp.name, "models.json")
        _seed_sqlite_and_disk(self.db_path, self.proj_root)
        self.env_patch = mock.patch.dict(
            os.environ,
            {
                "AI_ARCHITECT_SQLITE_DB": self.db_path,
                "AI_ARCHITECT_PROJECTS_ROOT": self.proj_root,
                "AI_ARCHITECT_MODELS_CONFIG": self.models_cfg,
                "AI_ARCHITECT_HTTP_LOG": "0",
            },
        )
        self.env_patch.start()

    def tearDown(self):
        self.env_patch.stop()
        self.tmp.cleanup()

    def test_store_crud_and_purge_projects(self):
        ov = admin_store.get_users_overview()
        self.assertTrue(ov["available"])
        self.assertEqual(ov["summary"]["totalAccounts"], 2)
        self.assertEqual(ov["summary"]["totalProjects"], 2)
        self.assertEqual(ov["summary"]["totalCredits"], 6000)

        upd = admin_store.update_user_account("alice@test.vn", credit_delta=500, full_package_active=True, note="Bonus test")
        self.assertEqual(upd["credits"], 1500)
        self.assertTrue(upd["fullPackageActive"])

        rev = admin_store.revoke_user_sessions("alice@test.vn")
        self.assertEqual(rev["revoked"], 1)

        del_p = admin_store.delete_project("ARC-101")
        self.assertTrue(del_p["ok"])
        self.assertFalse(os.path.isdir(os.path.join(self.proj_root, "aa-arc-101")))
        self.assertFalse(os.path.isfile(os.path.join(self.tmp.name, "workspaces", "ARC-101.json")))

        purged = admin_store.purge_all_projects()
        self.assertEqual(purged["deletedRows"], 1)
        self.assertEqual(purged["deletedProjectDirs"], 1)
        self.assertEqual(admin_store.get_users_overview()["summary"]["totalProjects"], 0)
        self.assertEqual(admin_store.get_users_overview()["summary"]["totalAccounts"], 2)

        del_u = admin_store.delete_user_account("bob@test.vn")
        self.assertTrue(del_u["ok"])
        self.assertEqual(admin_store.get_users_overview()["summary"]["totalAccounts"], 1)

    def test_http_user_and_project_admin_endpoints(self):
        httpd, pool = http_server.make_http_server("127.0.0.1", 0, fast_workers=1, heavy_workers=1, auth_token="")
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        try:
            base = f"http://127.0.0.1:{port}"

            def api(method, path, body=None):
                data = json.dumps(body).encode() if body is not None else None
                req = urllib.request.Request(
                    f"{base}{path}",
                    data=data,
                    method=method,
                    headers={"Content-Type": "application/json"},
                )
                with urllib.request.urlopen(req, timeout=10) as r:
                    return r.status, json.loads(r.read().decode("utf-8"))

            st, ov = api("GET", "/admin/api/users?q=alice")
            self.assertEqual(st, 200)
            self.assertEqual(len(ov["users"]), 1)
            self.assertEqual(ov["users"][0]["email"], "alice@test.vn")

            st, up = api("POST", "/admin/api/users/update", {"email": "alice@test.vn", "setCredits": 2500, "fullPackageActive": True})
            self.assertEqual(st, 200)
            self.assertEqual(up["credits"], 2500)
            self.assertEqual(up["usersOverview"]["summary"]["vipAccounts"], 2)

            st, rv = api("POST", "/admin/api/users/revoke-sessions", {"email": "alice@test.vn"})
            self.assertEqual(st, 200)
            self.assertEqual(rv["revoked"], 1)

            st, pg = api("POST", "/admin/api/projects/purge", {})
            self.assertEqual(st, 200)
            self.assertEqual(pg["deletedRows"], 2)
            self.assertEqual(pg["usersOverview"]["summary"]["totalProjects"], 0)
        finally:
            httpd.shutdown()
            pool.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
