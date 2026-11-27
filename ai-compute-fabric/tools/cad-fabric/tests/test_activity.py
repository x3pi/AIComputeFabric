"""The user must be able to tell "working" from "stuck": what is running, how much arrived, how long it has been silent."""
import json, os, shutil, sys, tempfile, threading, time, unittest, http.server

from cadfabric import activity, advisors, llm as llm_mod


def sse(*pieces, finish="stop", usage=True):
    out = [{"choices": [{"delta": p}]} for p in pieces]
    if finish:
        out.append({"choices": [{"delta": {}, "finish_reason": finish}]})
    if usage:
        out.append({"choices": [], "usage": {"prompt_tokens": 7, "completion_tokens": 3}})
    return ["data: %s\n\n" % json.dumps(x) for x in out] + ["data: [DONE]\n\n"]


class Server(unittest.TestCase):
    def serve(self, script):
        """script(handler, body) answers one request."""
        self.bodies = []
        test = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                test.bodies.append(body); script(self, body)

            def reply(self, code, ctype, data=b"", headers=()):
                self.send_response(code); self.send_header("Content-Type", ctype)
                for k, v in headers:
                    self.send_header(k, v)
                self.end_headers(); self.wfile.write(data); self.wfile.flush()
        s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=s.serve_forever, daemon=True).start(); self.addCleanup(lambda: (s.shutdown(), s.server_close()))
        return llm_mod.LLM({"url": "http://127.0.0.1:%d/v1/chat/completions" % s.server_address[1], "model": "", "key_file": None}, timeout=10)

    def test_progress_is_visible_while_the_answer_arrives(self):
        steps = [threading.Event() for _ in range(3)]
        chunks = sse({"reasoning_content": "nghĩ"}, {"content": "xin "}, {"content": "chào"})

        def script(h, body):
            h.reply(200, "text/event-stream")
            for i, part in enumerate(chunks):
                if i < 3:
                    steps[i].wait(5)
                h.wfile.write(part.encode()); h.wfile.flush()
        client = self.serve(script)
        out = {}
        t = threading.Thread(target=lambda: out.update(client.chat([{"role": "user", "content": "hi"}]))); t.start()

        def until(f):
            for _ in range(250):
                s = activity.snapshot()
                if s and f(s[0]):
                    return s[0]
                time.sleep(0.02)
            self.fail("state never seen: %r" % activity.snapshot())
        self.assertEqual(until(lambda a: a["state"] == "wait")["who"], "Qwen")
        steps[0].set(); self.assertEqual(until(lambda a: a["state"] == "think")["thought"], 4)
        steps[1].set(); until(lambda a: a["state"] == "write" and a["written"] == 4)
        steps[2].set(); t.join(5)
        self.assertEqual((out["content"], out["_usage"]["completion_tokens"]), ("xin chào", 3))
        self.assertEqual(activity.snapshot(), [])

    def test_cut_stream_is_an_error(self):
        client = self.serve(lambda h, b: h.reply(200, "text/event-stream", "".join(sse({"content": "nửa"}, finish=None, usage=False)).encode()))
        with self.assertRaisesRegex(RuntimeError, "finish reason"):
            client.chat([{"role": "user", "content": "hi"}])
        self.assertEqual(activity.snapshot(), [])

    def test_servers_without_streaming_still_work(self):
        plain = json.dumps({"choices": [{"message": {"content": "OK"}}], "usage": {}}).encode()
        client = self.serve(lambda h, b: h.reply(400, "application/json", b'{"error":"stream is not supported"}') if b.get("stream") else h.reply(200, "application/json", plain))
        self.assertEqual(client.chat([{"role": "user", "content": "hi"}])["content"], "OK")
        self.assertEqual([b.get("stream") for b in self.bodies], [True, None])

    def test_busy_server_is_shown(self):
        seen = []

        def script(h, b):
            if len(self.bodies) == 1:
                h.reply(503, "text/plain", b"busy", [("Retry-After", "1")])
            else:
                h.reply(200, "text/event-stream", "".join(sse({"content": "OK"})).encode())
        client = self.serve(script)
        t = threading.Thread(target=lambda: seen.append(client.chat([{"role": "user", "content": "hi"}])["content"])); t.start()
        notes = set()
        while t.is_alive():
            notes.update(a["note"] for a in activity.snapshot() if a["state"] == "retry"); time.sleep(0.02)
        self.assertEqual(seen, ["OK"]); self.assertTrue(any("HTTP 503" in n for n in notes), notes)


@unittest.skipIf(os.name == "nt", "uses a script as the fake program")
class Codex(unittest.TestCase):
    """The event lines are the ones a real `codex exec --json` printed."""
    def fake(self, body):
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, "codex")
        open(p, "w").write("#!%s\nimport sys, json, time\nargs = sys.argv[1:]\nprompt = sys.stdin.read()\n" % sys.executable + body); os.chmod(p, 0o755)
        return [p, "exec", "-"], d

    def test_steps_are_shown_and_the_answer_comes_from_the_output_file(self):
        argv, d = self.fake('''assert "--json" in args and args[-1] == "-" and prompt == "hỏi"
print(json.dumps({"type": "thread.started"}), flush=True)
print(json.dumps({"type": "turn.started"}), flush=True)
print(json.dumps({"type": "item.completed", "item": {"type": "reasoning", "text": "xem dung sai"}}), flush=True)
time.sleep(1.5)
open(args[args.index("-o") + 1], "w", encoding="utf-8").write("TRẢ LỜI")
''')
        out = []
        t = threading.Thread(target=lambda: out.append(advisors._run_codex(argv, "hỏi", d, 30))); t.start()
        seen = None
        for _ in range(200):
            s = activity.snapshot()
            if s and "suy luận" in s[0]["note"] and s[0]["tail"]:
                seen = s[0]; break
            time.sleep(0.02)
        t.join(10)
        self.assertEqual((seen["who"], seen["tail"], seen["limit"]), ("Cố vấn Codex", "xem dung sai", 30))
        self.assertEqual(out, [("TRẢ LỜI", "")]); self.assertEqual(activity.snapshot(), [])

    def test_failure_gives_codex_reason(self):
        argv, d = self.fake('print(json.dumps({"type": "turn.failed", "error": {"message": "model not supported"}})); sys.exit(1)\n')
        self.assertEqual(advisors._run_codex(argv, "q", d, 30), ("", "exit 1: model not supported"))

    def test_time_limit(self):
        argv, d = self.fake("time.sleep(30)\n")
        t0 = time.time()
        self.assertEqual(advisors._run_codex(argv, "q", d, 1), ("", "timed out after 1s"))
        self.assertLess(time.time() - t0, 15); self.assertEqual(activity.snapshot(), [])


class Tracking(unittest.TestCase):
    def test_outside_advisor_is_listed_once_while_it_runs(self):
        seen = []
        real = advisors._ask_cli
        advisors._ask_cli = lambda *a, **k: (seen.append(activity.snapshot()) or ("ok", ""))
        self.addCleanup(setattr, advisors, "_ask_cli", real)
        advisors.ask_metered({"id": "codex", "type": "cli", "preset": "codex"}, "q", {}, timeout=60)
        self.assertEqual([(a["who"], a["kind"], a["limit"]) for a in seen[0]], [("Cố vấn codex", "cli", 60)])
        self.assertEqual(activity.snapshot(), [])

    def test_parallel_calls_are_all_listed(self):
        gate, n = threading.Event(), []

        def job(i):
            with activity.track("Qwen %d" % i):
                n.append(i); gate.wait(5)
        ts = [threading.Thread(target=job, args=(i,)) for i in range(3)]
        for t in ts:
            t.start()
        while len(n) < 3:
            time.sleep(0.01)
        self.assertEqual(len(activity.snapshot()), 3); gate.set()
        for t in ts:
            t.join()
        self.assertEqual(activity.snapshot(), [])


if __name__ == "__main__":
    unittest.main()
