"""The internal model's thinking gets a budget (llama-server `thinking_budget_tokens`); answers thrown away after thinking are still counted."""
import http.server, json, os, threading, unittest
from unittest import mock

from cadfabric import advisors


class _Server:
    def __init__(self, handler_fn):
        seen = self.seen = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode())
                seen.append(body)
                code, events = handler_fn(body, len(seen))
                self.send_response(code)
                self.send_header("Content-Type", "text/event-stream" if code == 200 else "application/json")
                self.end_headers()
                if code != 200:
                    self.wfile.write(json.dumps({"error": events}).encode())
                    return
                for ev in events:
                    self.wfile.write(b"data: " + json.dumps(ev).encode() + b"\n\n")
                self.wfile.write(b"data: [DONE]\n\n")

            def log_message(self, *a):
                pass

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d/v1/chat/completions" % self.srv.server_address[1]

    def close(self):
        self.srv.shutdown(); self.srv.server_close()


def answer(text, out_tokens):
    return [{"choices": [{"delta": {"content": text}}]},
            {"choices": [{"delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 10, "completion_tokens": out_tokens}}]


def capped(out_tokens):
    return [{"choices": [{"delta": {"reasoning_content": "hmm..."}}]},
            {"choices": [{"delta": {}, "finish_reason": "length"}], "usage": {"prompt_tokens": 10, "completion_tokens": out_tokens}}]


class ThinkBudget(unittest.TestCase):
    def ask(self, srv, think=True, max_tokens=32768, env=None):
        adv = {"id": "gw", "type": "api", "kind": "openai", "url": srv.url, "model": "qwen", "think": think, "stream": True}
        with mock.patch.dict(os.environ, dict({"CADFABRIC_FAST_AUTORESUME_TEST": "1"}, **(env or {}))):
            return advisors.ask_metered(adv, "hello", timeout=10, max_tokens=max_tokens)

    def test_thinking_gets_half_the_limit_and_direct_answers_get_none(self):
        srv = _Server(lambda body, n: (200, answer("ok", 5)))
        try:
            self.ask(srv)
            self.ask(srv, think=False)
        finally:
            srv.close()
        self.assertEqual(srv.seen[0]["thinking_budget_tokens"], 16384)
        self.assertNotIn("thinking_budget_tokens", srv.seen[1])

    def test_budget_from_the_environment_and_minus_one_sends_none(self):
        srv = _Server(lambda body, n: (200, answer("ok", 5)))
        try:
            self.ask(srv, env={"CADFABRIC_THINK_BUDGET": "8000"})
            self.ask(srv, env={"CADFABRIC_THINK_BUDGET": "-1"})
            self.ask(srv, max_tokens=4000, env={"CADFABRIC_THINK_BUDGET": "8000"})
        finally:
            srv.close()
        self.assertEqual(srv.seen[0]["thinking_budget_tokens"], 8000)
        self.assertNotIn("thinking_budget_tokens", srv.seen[1])
        self.assertEqual(srv.seen[2]["thinking_budget_tokens"], 4000 - 1024)   # always room left for the answer

    def test_a_server_refusing_the_budget_is_asked_again_without_it(self):
        srv = _Server(lambda body, n: (400, "unknown field thinking_budget_tokens") if "thinking_budget_tokens" in body else (200, answer("ok", 5)))
        try:
            txt, err, _u = self.ask(srv)
        finally:
            srv.close()
        self.assertEqual((txt, err), ("ok", ""))
        self.assertIn("thinking_budget_tokens", srv.seen[0])
        self.assertNotIn("thinking_budget_tokens", srv.seen[1])

    def test_thinking_thrown_away_is_counted(self):
        srv = _Server(lambda body, n: (200, capped(32768) if body["chat_template_kwargs"]["enable_thinking"] else answer("```python\nX=1\n```", 3884)))
        try:
            txt, err, u = self.ask(srv)
        finally:
            srv.close()
        self.assertIn("X=1", txt)
        self.assertEqual(u["output"], 32768 + 3884)
        self.assertEqual((u["discarded_output"], u["discarded_tries"]), (32768, 1))
        self.assertEqual(u["input"], 20)

    def test_nothing_thrown_away_adds_nothing(self):
        srv = _Server(lambda body, n: (200, answer("ok", 7)))
        try:
            _t, _e, u = self.ask(srv)
        finally:
            srv.close()
        self.assertEqual(u["output"], 7)
        self.assertNotIn("discarded_output", u)


if __name__ == "__main__":
    unittest.main()
