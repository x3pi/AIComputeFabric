"""Unit & HTTP server tests for multi-OpenAI-compatible `model_registry.py`, Claude lightweight defaults, and standalone `/admin` APIs."""
import http.client
import json
import os
import stat
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

from ai_architect_backend import http_server, model_registry
from ai_architect_backend.arch import aa_house_types, aa_rpc_worker


class TestModelRegistry(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg_path = os.path.join(self.tmp.name, "models.json")
        self.env_patch = mock.patch.dict(os.environ, {"AI_ARCHITECT_MODELS_CONFIG": self.cfg_path})
        self.env_patch.start()

    def tearDown(self):
        self.env_patch.stop()
        self.tmp.cleanup()

    def test_claude_lightweight_defaults_and_legacy_qwen_migration(self):
        cfg = model_registry.load_model_config(include_secret=False)
        self.assertEqual(cfg["activePreset"], "balanced")
        self.assertEqual(cfg["openaiProviders"], [])
        self.assertEqual(cfg["roles"]["chat_fast"]["provider"], "claude")
        self.assertEqual(cfg["roles"]["chat_fast"]["model"], "haiku")
        self.assertNotIn("qwen", cfg["fallbackOrder"])
        self.assertNotIn("gateway", cfg["fallbackOrder"])

        # Legacy v1 config with qwen/gateway migrates transparently to claude/haiku
        with open(self.cfg_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "version": 1,
                    "roles": {
                        "planner": {"provider": "gateway", "model": "qwen3-32b"},
                        "chat_fast": {"provider": "qwen", "model": "qwen-old"},
                    },
                    "fallbackOrder": ["qwen", "agy", "nlp_rules"],
                },
                f,
            )
        migrated = model_registry.load_model_config(include_secret=False)
        self.assertEqual(migrated["roles"]["planner"]["provider"], "claude")
        self.assertEqual(migrated["roles"]["planner"]["model"], "haiku")
        self.assertEqual(migrated["roles"]["chat_fast"]["provider"], "claude")
        self.assertEqual(migrated["roles"]["chat_fast"]["model"], "haiku")
        self.assertEqual(migrated["fallbackOrder"], ["claude", "agy", "nlp_rules"])

    def test_multi_openai_provider_crud_and_secret_isolation(self):
        key1 = "sk-deepseek-1234567890abcd"
        key2 = "sk-openai-9988776655wxyz"

        c1 = model_registry.upsert_openai_provider(
            {
                "name": "DeepSeek V3",
                "url": "https://api.deepseek.com/v1",
                "model": "deepseek-chat",
                "apiKey": key1,
                "vision": False,
            }
        )
        c2 = model_registry.upsert_openai_provider(
            {
                "name": "OpenAI GPT-4o Mini",
                "url": "https://api.openai.com/v1",
                "model": "gpt-4o-mini",
                "apiKey": key2,
                "vision": True,
            }
        )
        self.assertEqual(len(c2["openaiProviders"]), 2)
        ids = [p["id"] for p in c2["openaiProviders"]]
        self.assertEqual(ids, ["deepseek-v3", "openai-gpt-4o-mini"])
        self.assertEqual(c2["openaiProviders"][0]["maskedKey"], "sk-d...abcd")
        self.assertEqual(c2["openaiProviders"][1]["maskedKey"], "sk-o...wxyz")

        with open(self.cfg_path, encoding="utf-8") as f:
            models_raw = f.read()
        self.assertNotIn(key1, models_raw)
        self.assertNotIn(key2, models_raw)

        sec_p = model_registry.secrets_path()
        self.assertTrue(os.path.isfile(sec_p))
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(os.stat(sec_p).st_mode), 0o600)

        # Assign openai:deepseek-v3 to planner, test connection, then delete provider
        saved = model_registry.save_model_config(
            {"roles": {"planner": {"provider": "openai:deepseek-v3", "model": "deepseek-chat"}}}
        )
        self.assertEqual(saved["roles"]["planner"]["provider"], "openai:deepseek-v3")

        with mock.patch("ai_architect_backend.llm.LLM.chat", return_value={"content": "OK", "_usage": {"prompt_tokens": 5}}):
            res = model_registry.test_model_connection("openai:deepseek-v3")
        self.assertTrue(res["ok"])
        self.assertEqual(res["replyPreview"], "OK")
        self.assertIn("DeepSeek V3", res["provider"])

        after_del = model_registry.delete_openai_provider("deepseek-v3")
        self.assertEqual([p["id"] for p in after_del["openaiProviders"]], ["openai-gpt-4o-mini"])
        # Dangling planner assignment safely resets to auto
        self.assertEqual(after_del["roles"]["planner"]["provider"], "auto")
        with_sec = model_registry.load_model_config(include_secret=True)
        self.assertEqual(len(with_sec["openaiProviders"]), 1)
        self.assertEqual(with_sec["openaiProviders"][0]["_apiKey"], key2)

    def test_presets_catalog_and_rpc_admin_handlers(self):
        fast = model_registry.save_model_config({"applyPreset": "fast"})
        self.assertEqual(fast["activePreset"], "fast")
        self.assertEqual(fast["roles"]["planner"]["provider"], "claude")
        self.assertEqual(fast["roles"]["planner"]["model"], "haiku")
        self.assertEqual(fast["roles"]["vision"]["provider"], "cv_only")
        self.assertFalse(fast["roles"]["vision"]["enabled"])
        self.assertEqual(fast["roles"]["render"]["engine"], "standalone_glb")

        model_registry.upsert_openai_provider(
            {"name": "Local Ollama", "url": "http://127.0.0.1:11434/v1", "model": "llama3.2"}
        )
        with mock.patch.object(
            model_registry,
            "_probe_openai_models",
            return_value={"ok": True, "url": "http://127.0.0.1:11434/v1/models", "models": ["llama3.2"], "error": ""},
        ):
            ov = aa_rpc_worker._handle({"cmd": "admin_get_overview"})
        self.assertTrue(ov["ok"])
        self.assertTrue(ov["catalog"]["openaiProviders"]["local-ollama"]["reachable"])

        sv = aa_rpc_worker._handle({"cmd": "admin_save_config", "args": {"patch": {"applyPreset": "balanced"}}})
        self.assertEqual(sv["config"]["activePreset"], "balanced")
        self.assertEqual(sv["config"]["roles"]["planner"]["provider"], "claude")
        self.assertEqual(sv["config"]["roles"]["chat_fast"]["provider"], "claude")
        self.assertEqual(sv["config"]["roles"]["chat_fast"]["model"], "haiku")

        qual = model_registry.save_model_config({"applyPreset": "quality"})
        self.assertEqual(qual["activePreset"], "quality")
        self.assertEqual(qual["roles"]["planner"]["provider"], "claude")
        self.assertEqual(qual["roles"]["planner"]["model"], "sonnet")
        self.assertEqual(qual["roles"]["planner"]["effort"], "high")
        self.assertEqual(qual["roles"]["vision"]["provider"], "claude")
        self.assertEqual(qual["fallbackOrder"][0], "claude")

        # Planner with nlp_rules skips external AI calls
        model_registry.save_model_config({"roles": {"planner": {"provider": "nlp_rules"}}})
        with mock.patch("ai_architect_backend.advisors.chat_model") as mocked_chat:
            res = aa_house_types._synthesize_with_ai_planner(
                {},
                "nha-pho",
                {"width_mm": 5000, "depth_mm": 20000, "floors": 3, "bedrooms": 3, "style_label": "Hiện đại", "purpose_label": "Ở", "target_budget_m": 2500, "name": "Test"},
                "test brief",
            )
        self.assertIsNone(res)
        mocked_chat.assert_not_called()


class TestHttpAdminServer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg_path = os.path.join(self.tmp.name, "models.json")
        self.env_patch = mock.patch.dict(os.environ, {"AI_ARCHITECT_MODELS_CONFIG": self.cfg_path, "AI_ARCHITECT_HTTP_LOG": "0"})
        self.env_patch.start()

    def tearDown(self):
        self.env_patch.stop()
        self.tmp.cleanup()

    def test_http_multi_provider_crud_and_token_auth(self):
        with mock.patch.object(
            model_registry,
            "_probe_openai_models",
            return_value={"ok": False, "url": "", "models": [], "error": "offline"},
        ):
            httpd, pool = http_server.make_http_server("127.0.0.1", 0, fast_workers=1, heavy_workers=1, auth_token="")
            port = httpd.server_address[1]
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            try:
                base = f"http://127.0.0.1:{port}"

                class NoRedirect(urllib.request.HTTPRedirectHandler):
                    def redirect_request(self, req, fp, code, msg, headers, newurl):
                        return None

                opener = urllib.request.build_opener(NoRedirect)
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    opener.open(f"{base}/")
                self.assertEqual(ctx.exception.code, 302)
                self.assertEqual(ctx.exception.headers.get("Location"), "/admin")

                with urllib.request.urlopen(f"{base}/admin", timeout=5) as r:
                    self.assertEqual(r.status, 200)
                    html = r.read().decode("utf-8")
                    self.assertIn("Danh sách LLM chuẩn OpenAI", html)
                    self.assertNotIn("Qwen", html)

                def api(method, path, body=None, headers=None):
                    hdrs = {"Content-Type": "application/json", **(headers or {})}
                    data = json.dumps(body).encode() if body is not None else None
                    req = urllib.request.Request(f"{base}{path}", data=data, method=method, headers=hdrs)
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        return resp.status, json.loads(resp.read().decode("utf-8"))

                st, ov = api("GET", "/admin/api/overview")
                self.assertEqual(st, 200)
                self.assertEqual(ov["config"]["roles"]["chat_fast"]["provider"], "claude")
                self.assertEqual(ov["config"]["roles"]["chat_fast"]["model"], "haiku")

                # Add 2 OpenAI-compatible providers via HTTP POST
                st, p1 = api(
                    "POST",
                    "/admin/api/providers",
                    {"name": "OpenAI Mini", "url": "https://api.openai.com/v1", "model": "gpt-4o-mini", "apiKey": "sk-oai-111122223333"},
                )
                self.assertEqual(st, 200)
                self.assertEqual(len(p1["config"]["openaiProviders"]), 1)

                st, p2 = api(
                    "POST",
                    "/admin/api/providers",
                    {"name": "DeepSeek V3", "url": "https://api.deepseek.com/v1", "model": "deepseek-chat", "apiKey": "sk-dsk-444455556666"},
                )
                self.assertEqual(st, 200)
                self.assertEqual([x["id"] for x in p2["config"]["openaiProviders"]], ["openai-mini", "deepseek-v3"])

                # Assign deepseek-v3 to planner
                st, sv = api("PUT", "/admin/api/models", {"roles": {"planner": {"provider": "openai:deepseek-v3"}}})
                self.assertEqual(st, 200)
                self.assertEqual(sv["config"]["roles"]["planner"]["provider"], "openai:deepseek-v3")

                # Delete deepseek-v3 via HTTP DELETE
                st, dl = api("DELETE", "/admin/api/providers/deepseek-v3", {})
                self.assertEqual(st, 200)
                self.assertEqual([x["id"] for x in dl["config"]["openaiProviders"]], ["openai-mini"])
                self.assertEqual(dl["config"]["roles"]["planner"]["provider"], "auto")

                # Keep-alive socket check after POST /admin/api/workers/restart + /favicon.ico
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                try:
                    conn.request("POST", "/admin/api/workers/restart", body="{}", headers={"Content-Type": "application/json"})
                    r1 = conn.getresponse()
                    r1.read()
                    self.assertEqual(r1.status, 200)
                    conn.request("GET", "/admin/api/overview")
                    r2 = conn.getresponse()
                    self.assertEqual(r2.status, 200)
                    r2.read()
                    conn.request("GET", "/favicon.ico")
                    r3 = conn.getresponse()
                    r3.read()
                    self.assertEqual(r3.status, 204)
                finally:
                    conn.close()
            finally:
                httpd.shutdown()
                pool.shutdown()
                httpd.server_close()


if __name__ == "__main__":
    unittest.main()
