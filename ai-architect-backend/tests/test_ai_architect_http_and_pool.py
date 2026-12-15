"""Tests for standalone HTTP worker service, multi-worker pool, and pruned legacy cleanup."""
from concurrent.futures import ThreadPoolExecutor
import importlib
import json
import os
import threading
import unittest
import urllib.error
import urllib.request

from ai_architect_backend import http_server


class TestAiArchitectHttpAndPool(unittest.TestCase):
    def test_pruned_legacy_modules_are_gone_and_core_imports_clean(self):
        removed = (
            "ai_architect_backend.arch.cli",
            "ai_architect_backend.arch.model_gen",
            "ai_architect_backend.arch.adaptive_advisor",
            "ai_architect_backend.arch.bundled_models",
            "ai_architect_backend.arch.ifc_import",
            "ai_architect_backend.arch.spec_mutate",
            "ai_architect_backend.arch.compare_mode",
            "ai_architect_backend.arch.inputs",
            "ai_architect_backend.arch.custom_items",
            "ai_architect_backend.arch.blender_fastops",
            "ai_architect_backend.arch.access",
            "ai_architect_backend.arch.archviz.cinematic",
            "ai_architect_backend.arch.archviz.tuner",
            "ai_architect_backend.arch.archviz.library",
        )
        for mod in removed:
            with self.assertRaises(ModuleNotFoundError):
                importlib.import_module(mod)

        # Core modules used across Stages 1-10 remain cleanly importable
        for keep in (
            "ai_architect_backend.http_server",
            "ai_architect_backend.arch.aa_rpc_worker",
            "ai_architect_backend.arch.aa_house_types",
            "ai_architect_backend.arch.aa_steps",
            "ai_architect_backend.arch.engine",
        ):
            m = importlib.import_module(keep)
            self.assertIsNotNone(m)

    def test_http_server_health_rpc_stream_and_concurrent_pool(self):
        httpd, pool = http_server.make_http_server(
            host="127.0.0.1",
            port=0,
            fast_workers=2,
            heavy_workers=2,
        )
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        port = httpd.server_address[1]
        base = f"http://127.0.0.1:{port}"
        try:
            with urllib.request.urlopen(f"{base}/health", timeout=10) as resp:
                self.assertEqual(resp.status, 200)
                h = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(h["ok"])
            self.assertEqual(h["service"], "ai-architect-backend")
            self.assertEqual(h["pool"]["fast"]["poolSize"], 2)
            self.assertEqual(h["pool"]["heavy"]["poolSize"], 2)

            def call_rpc(cmd, args):
                req = urllib.request.Request(
                    f"{base}/rpc",
                    data=json.dumps({"cmd": cmd, "args": args}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=30) as resp:
                    return json.loads(resp.read().decode("utf-8"))

            res_ping = call_rpc("ping", {})
            self.assertTrue(res_ping["ok"])
            self.assertTrue(res_ping["result"]["ok"])

            # Parallel calls on 2-worker pool
            with ThreadPoolExecutor(max_workers=3) as ex:
                futs = [ex.submit(call_rpc, "ping", {}) for _ in range(3)]
                results = [f.result(timeout=30) for f in futs]
            self.assertEqual(len(results), 3)
            for r in results:
                self.assertTrue(r["ok"])
                self.assertTrue(r["result"]["ok"])

            # NDJSON streaming endpoint
            req_stream = urllib.request.Request(
                f"{base}/rpc/stream",
                data=json.dumps({"cmd": "ping", "args": {}}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req_stream, timeout=30) as resp:
                lines = [ln.strip() for ln in resp.read().decode("utf-8").splitlines() if ln.strip()]
            events = [json.loads(ln) for ln in lines]
            done_evs = [ev for ev in events if ev.get("event") == "done"]
            self.assertEqual(len(done_evs), 1)
            self.assertTrue(done_evs[0]["ok"])

            with urllib.request.urlopen(f"{base}/health", timeout=10) as resp:
                h2 = json.loads(resp.read().decode("utf-8"))
            self.assertGreaterEqual(h2["pool"]["fast"]["completed"], 5)
        finally:
            pool.shutdown()
            httpd.shutdown()
            httpd.server_close()

    def test_http_server_bearer_token_enforcement(self):
        httpd, pool = http_server.make_http_server(
            host="127.0.0.1",
            port=0,
            fast_workers=1,
            heavy_workers=1,
            auth_token="secret-token-123",
        )
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        try:
            # Missing auth -> 401
            req_unauth = urllib.request.Request(
                f"{base}/rpc",
                data=json.dumps({"cmd": "ping", "args": {}}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req_unauth, timeout=10)
            self.assertEqual(ctx.exception.code, 401)
            ctx.exception.close()

            # Valid Bearer token -> 200
            req_auth = urllib.request.Request(
                f"{base}/rpc",
                data=json.dumps({"cmd": "ping", "args": {}}).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": "Bearer secret-token-123",
                },
                method="POST",
            )
            with urllib.request.urlopen(req_auth, timeout=30) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(body["ok"])
            self.assertTrue(body["result"]["ok"])
        finally:
            pool.shutdown()
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
