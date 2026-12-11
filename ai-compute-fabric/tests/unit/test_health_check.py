"""Answer canary + disk check: catches an engine that is 'healthy' but answers garbage (2026-12-07 corrupt RPC cache)."""
from __future__ import annotations

import http.client
import importlib.util
import json
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

DEMO = Path(__file__).resolve().parents[2] / "deploy" / "demo"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, DEMO / (name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def engine(good=True, unstable=False):
    calls = {"n": 0}

    def ask(path, body):
        calls["n"] += 1
        if path == "/completion":
            if not good:
                return {"content": " the value is the value"}
            return {"content": " Paris." + (" x%d" % calls["n"] if unstable else "")}
        return {"choices": [{"message": {"content": "4" if good else "Set reasoning."}}]}
    return ask


def setup(tmp_path, m):
    m.OUT, m.STATE = str(tmp_path / "health.json"), str(tmp_path / "state.json")


def test_good_engine_and_enough_disk_is_ok(tmp_path):
    m = _load("aicf_health_check")
    setup(tmp_path, m)
    r = m.run(now=1000, ask=engine(), reload=lambda: 1 / 0, sleep=lambda s: None, win_free=lambda: 52.0, local_free=lambda: 300.0)
    assert r["status"] == "ok" and r["action"] == "" and json.loads(Path(m.OUT).read_text())["status"] == "ok"


def test_garbage_answers_trigger_one_reload_then_throttle(tmp_path):
    m = _load("aicf_health_check")
    setup(tmp_path, m)
    state = {"good": False}
    reloads = []

    def ask(path, body):
        return engine(good=state["good"])(path, body)

    def reload():
        reloads.append(1)
        state["good"] = True  # a fresh load fixes it
        return "Qwen4.gguf"
    r = m.run(now=10_000, ask=ask, reload=reload, sleep=lambda s: None, win_free=lambda: 52.0, local_free=lambda: 300.0)
    assert reloads == [1] and r["answers_ok"] and r["action"] == "reloaded Qwen4.gguf" and r["last_bad"]
    state["good"] = False  # broken again 10 minutes later: no second reload within the hour
    r = m.run(now=10_600, ask=ask, reload=reload, sleep=lambda s: None, win_free=lambda: 52.0, local_free=lambda: 300.0)
    assert reloads == [1] and r["status"] == "answers_bad" and r["action"].startswith("reload skipped")


def test_temperature_zero_answer_that_changes_is_a_failure(tmp_path):
    m = _load("aicf_health_check")
    ok, problems = m.canary(engine(unstable=True))
    assert not ok and any("changed" in p for p in problems)


def test_engine_down_is_not_reported_as_wrong_answers(tmp_path):
    m = _load("aicf_health_check")

    def down(path, body):
        raise ConnectionRefusedError()
    ok, problems = m.canary(down)
    assert ok and "skipped" in problems[0]


def test_low_disk_on_the_windows_node_is_flagged(tmp_path):
    m = _load("aicf_health_check")
    setup(tmp_path, m)
    r = m.run(now=1000, ask=engine(), reload=lambda: 1 / 0, sleep=lambda s: None, win_free=lambda: 3.2, local_free=lambda: 300.0)
    assert r["status"] == "disk_low" and r["disk_low"] == ["windows"]


def test_proxy_serves_health_page_and_json_without_the_gateway(tmp_path):
    px_mod = _load("lan_chat_proxy")
    f = tmp_path / "health.json"
    f.write_text(json.dumps({"status": "ok"}))
    px_mod.HEALTH_FILE = str(f)
    px_mod.Handler.upstream = ("127.0.0.1", 1)  # nothing listens there: must not be needed
    px = ThreadingHTTPServer(("127.0.0.1", 0), px_mod.Handler)
    threading.Thread(target=px.serve_forever, daemon=True).start()

    def get(path):
        c = http.client.HTTPConnection("127.0.0.1", px.server_address[1], timeout=5)
        c.request("GET", path)
        r = c.getresponse()
        body = r.read()
        c.close()
        return r.status, body
    assert get("/health.json") == (200, b'{"status": "ok"}')
    st, body = get("/health.html")
    assert st == 200 and "Kiểm tra sức khỏe model".encode() in body
    px.shutdown()
