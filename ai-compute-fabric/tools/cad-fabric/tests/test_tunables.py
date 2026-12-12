import http.server
import json
import os
import tempfile
import threading
import time
import unittest

from cadfabric import tunables


class TestTunables(unittest.TestCase):
    def setUp(self):
        self._env = {k: v for k, v in os.environ.items() if k.startswith("CADFABRIC_TUNE_")}
        for k in self._env:
            del os.environ[k]
        self._cfg = os.environ.pop("CADFABRIC_CONFIG", None)

    def tearDown(self):
        for k in [k for k in os.environ if k.startswith("CADFABRIC_TUNE_")]:
            del os.environ[k]
        os.environ.update(self._env)
        if self._cfg is not None:
            os.environ["CADFABRIC_CONFIG"] = self._cfg

    def test_registry_is_complete(self):
        for k, s in tunables.registry().items():
            self.assertIn(s["type"], ("int", "float", "bool", "list", "str"), k)
            self.assertTrue(s.get("doc"), k + " needs a doc")
            self.assertEqual(tunables._coerce(k, s, s["value"]), s["value"], k)

    def test_layers_and_bounds(self):
        k = "archviz.blender_timeout_s"
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(tunables.get(k, t), 3600)
            json.dump({k: 5400}, open(os.path.join(t, "tunables.json"), "w"))
            self.assertEqual(tunables.get(k, t), 5400)                     # project layer
            os.environ[tunables.env_name(k)] = "7200"
            self.assertEqual(tunables.get(k, t), 7200)                     # env beats project
            os.environ[tunables.env_name(k)] = "5"
            self.assertEqual(tunables.get(k, t), 60)                       # clamped to min
            os.environ[tunables.env_name(k)] = "abc"
            self.assertEqual(tunables.get(k, t), 5400)                     # bad override keeps lower layer
            open(os.path.join(t, "tunables.json"), "w").write("{broken")
            del os.environ[tunables.env_name(k)]
            self.assertEqual(tunables.get(k, t), 3600)                     # corrupt file ignored

    def test_unknown_key_is_error(self):
        with self.assertRaises(KeyError):
            tunables.get("khong.dang.ky")


class _H(http.server.BaseHTTPRequestHandler):
    hits = 0
    body = b'{"error":{"code":503,"message":"no worker serves this model"}}'

    def do_POST(self):
        type(self).hits += 1
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.send_response(503); self.send_header("Content-Length", str(len(self.body))); self.end_headers(); self.wfile.write(self.body)

    def log_message(self, *a):
        pass


class TestLlmFailFast(unittest.TestCase):
    def _run(self, body):
        from cadfabric.llm import LLM
        _H.hits, _H.body = 0, body
        srv = http.server.HTTPServer(("127.0.0.1", 0), _H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        os.environ["CADFABRIC_TUNE_LLM__RETRY_BASE_PAUSE_S"] = "0"
        os.environ["CADFABRIC_TUNE_LLM__RETRY_STEP_PAUSE_S"] = "0"
        os.environ["CADFABRIC_TUNE_LLM__RETRY_MAX"] = "4"
        try:
            t0 = time.time()
            with self.assertRaises(RuntimeError) as c:
                LLM({"url": "http://127.0.0.1:%d/v1/chat/completions" % srv.server_port, "model": "m", "key_file": None}).chat([{"role": "user", "content": "hi"}])
            return str(c.exception), _H.hits, time.time() - t0
        finally:
            srv.shutdown()
            for k in [k for k in os.environ if k.startswith("CADFABRIC_TUNE_LLM")]:
                del os.environ[k]

    def test_no_worker_503_stops_at_once(self):
        msg, hits, dt = self._run(b'{"error":{"code":503,"message":"no worker serves this model"}}')
        self.assertEqual(hits, 1)
        self.assertIn("không thử lại", msg)

    def test_transient_503_still_retried_up_to_limit(self):
        msg, hits, dt = self._run(b'{"error":"busy"}')
        self.assertEqual(hits, 4)


class TestMigratedTimeouts(unittest.TestCase):
    """The 84 timeouts moved out of code on 2026-12-12 keep their old value by default and can be overridden."""

    def test_defaults_equal_old_values_and_env_overrides(self):
        import os
        from cadfabric import tunables as T
        reg = T.registry()
        mig = [k for k, v in reg.items() if "chuyển ngày 2026-12-12" in v.get("doc", "")]
        self.assertGreaterEqual(len(mig), 60)
        key = "proc.kill_tree.timeout_s"
        self.assertEqual(T.get(key), 15)                                     # was timeout=15 in proc.py
        os.environ[T.env_name(key)] = "40"
        try:
            self.assertEqual(T.get(key), 40)
            os.environ[T.env_name(key)] = "0"                                # below min -> clamped, never 0 (0 would mean "no wait")
            self.assertEqual(T.get(key), 1)
        finally:
            del os.environ[T.env_name(key)]

    def test_no_literal_timeout_left_in_calls(self):
        import ast
        import os
        root = os.path.join(os.path.dirname(__file__), "..", "src", "cadfabric")
        skip = {"tunables.py", "checklib.py", "reqcheck.py", "assembly_audit.py", "mutate.py", "export_parts.py", "cadlib.py", "dfm_audit.py", "exporters.py",
                "blender_anim.py", "blender_studio.py", "stepmesh.py"}
        left = []
        for d, _, fs in os.walk(root):
            for f in fs:
                if f.endswith(".py") and f not in skip:
                    t = ast.parse(open(os.path.join(d, f), encoding="utf-8").read())
                    for n in ast.walk(t):
                        if isinstance(n, ast.Call):
                            for kw in n.keywords:
                                if kw.arg == "timeout" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, (int, float)):
                                    left.append("%s:%d" % (f, n.lineno))
        self.assertEqual(left, [], "timeout viết cứng trong lời gọi: dùng tunables.get(...)")


if __name__ == "__main__":
    unittest.main()


class TestMechWorkerFailFast(unittest.TestCase):
    def test_no_worker_stops_at_once(self):
        from cadfabric.mech import models
        _H.hits, _H.body = 0, b'{"error":{"message":"no worker serves this model"}}'
        srv = http.server.HTTPServer(("127.0.0.1", 0), _H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            t0 = time.time()
            with self.assertRaises(RuntimeError) as c:
                models.worker({"url": "http://127.0.0.1:%d/v1/chat/completions" % srv.server_port, "model": "m", "worker": "qwen"}, "s", "u")
            self.assertEqual(_H.hits, 1)
            self.assertLess(time.time() - t0, 5)
            self.assertIn("không thử lại", str(c.exception))
        finally:
            srv.shutdown()


class TestDeadHostFailsInSeconds(unittest.TestCase):
    def test_unreachable_host_is_quick(self):
        from cadfabric.llm import LLM
        from cadfabric.mech import models
        os.environ["CADFABRIC_TUNE_LLM__CONNECT_TIMEOUT_S"] = "1"
        try:
            url = "http://192.0.2.1:18080/v1/chat/completions"          # TEST-NET-1: never answers
            t0 = time.time()
            with self.assertRaises(RuntimeError):
                LLM({"url": url, "model": "m", "key_file": None}).chat([{"role": "user", "content": "hi"}])
            self.assertLess(time.time() - t0, 6)
            os.environ["CADFABRIC_TUNE_MECH__WORKER_CONNECT_RETRY_MAX"] = "1"
            t0 = time.time()
            with self.assertRaises(RuntimeError):
                models.worker({"url": url, "model": "m", "worker": "qwen"}, "s", "u")
            self.assertLess(time.time() - t0, 6)
        finally:
            for k in [k for k in os.environ if k.startswith("CADFABRIC_TUNE_")]:
                del os.environ[k]


class TestMechGradeOk(unittest.TestCase):
    def test_empty_grade_is_not_a_pass(self):
        from cadfabric.pipelines.mech_steps import grade_ok
        for g in (None, {}, {"passed": None, "total": None}, {"passed": 0, "total": 0}, {"passed": 8, "total": 18}):
            self.assertFalse(grade_ok(g), g)
        self.assertTrue(grade_ok({"passed": 18, "total": 18}))


class TestLooseMatch(unittest.TestCase):
    def test_hyphen_case_insensitive_fallback(self):
        from cadfabric.mech import reqcheck
        parts = {"PLT01": 1, "BRK_02": 2}
        self.assertEqual(reqcheck._select(parts, "PLT-01"), ["PLT01"])
        self.assertEqual(reqcheck._select(parts, "brk-02"), ["BRK_02"])
        self.assertEqual(reqcheck._select(parts, "PLT*"), ["PLT01"])          # exact wildcard still wins
        self.assertEqual(reqcheck._select(parts, "XYZ-9"), [])


class TestSandboxModulesStandalone(unittest.TestCase):
    """The mech modules copied alone into the CAD sandbox must import with no package around them."""

    def test_no_relative_or_package_imports(self):
        import re
        import cadfabric.mech as M
        for name in ("reqcheck.py", "checklib.py", "assembly_audit.py", "check_generic.py", "cadlib.py", "exporters.py", "cad_diag.py"):
            p = os.path.join(os.path.dirname(M.__file__), name)
            if not os.path.isfile(p):
                continue
            src = open(p, encoding="utf-8").read()
            bad = [m.group(0).strip() for m in re.finditer(r"^\s*(?:from\s+\.+\s*\w*\s+import|from\s+cadfabric\b|import\s+cadfabric\b)[^\n]*", src, re.M)
                   if "except ImportError" not in src[m.end():m.end() + 220]]            # a guarded import (try/except ImportError) is fine
            self.assertEqual(bad, [], name + " is copied alone into the sandbox: " + str(bad))

    def test_reqcheck_runs_with_no_package(self):
        import importlib.util
        import cadfabric.mech as M
        p = os.path.join(os.path.dirname(M.__file__), "reqcheck.py")
        spec = importlib.util.spec_from_file_location("reqcheck_standalone", p)       # no parent package, like in the sandbox
        mod = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(mod)
        except ModuleNotFoundError as e:                       # build123d is only in the sandbox; anything else is a real error
            self.assertIn(e.name.split(".")[0], ("build123d", "OCP", "cadquery"))
        else:
            self.assertEqual(mod._select({"PLT01": 1}, "PLT-01"), ["PLT01"])
