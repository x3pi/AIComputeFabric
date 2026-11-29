"""Long documents are sent whole or reported, pictures reach the CAD advisor, and the question before outside services can be switched off."""
import base64, json, os, shutil, tempfile, threading, unittest, urllib.error, urllib.request
from unittest import mock
from cadfabric import advisors, config, docqa, web, workspace as ws_mod
from cadfabric.mech import models as mech_models, sandbox as mech_sandbox
from tests.test_mech import FakeBox

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
PIC = {"name": "sketch.png", "mime": "image/png", "data": base64.b64encode(PNG).decode()}
CLAUDE = {"id": "cl", "type": "cli", "preset": "claude", "external": True}
LONG = "".join("line %06d of the requirement document\n" % i for i in range(6000))          # about 234,000 characters
END = "line 005999"


class Budgets(unittest.TestCase):
    def test_each_recipient_gets_what_it_can_take(self):
        cfg = {"advisors": [CLAUDE, {"id": "an", "type": "api", "kind": "anthropic"}, {"id": "oa", "type": "api", "kind": "openai"}, {"id": "cu", "type": "cli", "command": "x {prompt}"}]}
        large, local, command = (advisors.DOC_BUDGET[k] for k in ("large", "local", "command"))
        for who, want in (("agy", large), ("codex", large), ("cl", large), ("an", large), ("cl:opus@high", large), ("qwen", local), ("think", local), ("oa", local), ("cu", command), ("", command)):
            self.assertEqual(advisors.doc_budget(cfg, who), want, who)
        self.assertGreaterEqual(large[1], 400_000); self.assertLess(local[3], advisors.API_CHARS)

    def test_the_prompt_limit_follows_the_program(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("CADFABRIC_CLI_CHARS", None)
            self.assertEqual(advisors.cli_chars({"preset": "agy"}), 700_000); self.assertEqual(advisors.cli_chars({"command": "x"}), 180_000)
            self.assertGreater(advisors.cli_chars({"preset": "claude"}), advisors.DOC_BUDGET["large"][3])
            os.environ["CADFABRIC_CLI_CHARS"] = "5000"
            self.assertEqual(advisors.cli_chars({"preset": "agy"}), 5000)

    def api_call(self, a, **kw):
        seen = {}

        class Reply:
            def __enter__(s):
                return s

            def __exit__(s, *x):
                return False

            def read(s, *x):
                return json.dumps({"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}], "content": [{"type": "text", "text": "ok"}], "usage": {}}).encode()

        def opened(req, *x, **y):
            seen.update(json.loads(req.data))
            return Reply()
        with mock.patch("urllib.request.urlopen", opened), mock.patch("urllib.request.OpenerDirector.open", lambda s, req, *x, **y: opened(req)):
            advisors._ask_api_metered(dict(a, url="http://127.0.0.1:1/v1/chat/completions", model="m"), "hello", 5, "k", **kw)
        return seen["messages"][-1]["content"]

    def test_only_a_model_marked_as_seeing_gets_the_picture_over_the_openai_form(self):
        got = self.api_call({"kind": "openai", "vision": True}, images=[PIC])
        self.assertEqual([x["type"] for x in got], ["text", "image_url"]); self.assertTrue(got[1]["image_url"]["url"].startswith("data:image/png;base64,iVBOR"))
        plain = self.api_call({"kind": "openai"}, images=[PIC])
        self.assertIsInstance(plain, str); self.assertTrue(plain.endswith("hello")); self.assertNotIn(PIC["data"], plain)


class Attachments(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.d, True)
        for name, text in (("a.md", LONG), ("b.md", "short"), ("c.md", "third file")):
            with open(os.path.join(self.d, name), "w") as f:
                f.write(text)

    def test_a_large_budget_sends_everything(self):
        report = []
        block, used, err = ws_mod.attachments(self.d, ["a.md", "b.md"], per_file=300_000, total=450_000, report=report)
        self.assertEqual((used, err), (["a.md", "b.md"], "")); self.assertIn(END, block); self.assertNotIn("cut here", block)
        self.assertEqual([(r["sent"] == r["chars"], r["rest"]) for r in report], [(True, "")] * 2)

    def test_what_does_not_fit_is_returned_exactly(self):
        report = []
        block, used, _ = ws_mod.attachments(self.d, ["a.md", "b.md", "c.md"], per_file=1000, total=1005, report=report)
        self.assertEqual(used, ["a.md", "b.md"]); self.assertNotIn(END, block)
        a, b, c = report
        self.assertEqual((a["sent"], LONG[:a["sent"]] + a["rest"]), (1000, LONG))
        self.assertEqual((b["sent"], b["sent"] + len(b["rest"])), (5, 5))
        self.assertEqual((c["sent"], c["rest"]), (0, "third file"))                    # no room at all: still listed, with all of it left over

    def test_dropped_files_are_counted_the_same_way(self):
        report = []
        block, names, err = ws_mod.uploads([{"name": "x.md", "text": "A" * 900 + "B" * 900}, {"name": "y.md", "text": "C" * 50}], per_file=900, total=900, report=report)
        self.assertEqual(err, ""); self.assertEqual([(r["sent"], r["rest"]) for r in report], [(900, "B" * 900), (0, "C" * 50)])

    def test_every_leftover_piece_is_read(self):
        seen = []

        def model(system, user, n):
            seen.append(user)
            return "- note %d" % len(seen), False
        notes, noted, failed = docqa.design_notes([("a.md", LONG)], model)
        self.assertEqual((noted, failed), ({"a.md": len(LONG)}, {})); self.assertGreater(len(seen), 5)
        self.assertIn(END, seen[-1]); self.assertIn("line 000000", seen[0]); self.assertIn("- note %d" % len(seen), notes)

    def test_a_piece_that_cannot_be_read_is_named(self):
        calls = []

        def model(system, user, n):
            calls.append(1)
            if len(calls) == 2:
                raise RuntimeError("engine down")
            return "n", False
        _notes, noted, failed = docqa.design_notes([("a.md", LONG)], model)
        self.assertEqual(failed, {"a.md": "engine down"}); self.assertLess(noted["a.md"], len(LONG))
        calls.clear()
        _notes, noted, failed = docqa.design_notes([("a.md", LONG)], model, should_stop=lambda: True)
        self.assertEqual((calls, noted, list(failed)), ([], {}, ["a.md"]))
        _notes, noted, failed = docqa.design_notes([("a.md", LONG)], lambda *a: ("x" * 50_000, False))
        self.assertEqual((len(_notes), noted, failed), (docqa.DESIGN_NOTES_LIMIT + len("[a.md]\n"), {}, {"a.md": "ghi chú đã đầy"}))

    def test_notes_that_were_cut_off_are_made_again_from_smaller_pieces(self):
        pieces = []

        def model(system, user, n):
            body = user.split("-----\n", 1)[1].rsplit("\n----- END", 1)[0]
            if len(body) > 4000:
                return "HALF A LIST", True                                            # does not fit in one answer
            pieces.append(body)
            return "- %d" % len(pieces), False
        notes, noted, failed = docqa.design_notes([("a.md", LONG[:30_000])], model)
        self.assertEqual("".join(pieces).replace("\n", ""), LONG[:30_000].replace("\n", "")); self.assertEqual(failed, {})
        self.assertNotIn("HALF", notes); self.assertGreaterEqual(noted["a.md"], 29_990)
        notes, noted, failed = docqa.design_notes([("a.md", LONG[:2000])], lambda *a: ("HALF A LIST", True))      # nothing smaller to try: kept, and said
        self.assertEqual((notes, noted, failed), ("[a.md]\nHALF A LIST", {}, {"a.md": "ghi chú một đoạn bị cắt"}))


class CutNotes(unittest.TestCase):
    def test_the_app_tells_a_cut_answer_by_its_length(self):
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d, True)
        sess = web.Session(None, dict(config.DEFAULTS, workspace=d, data_dir=os.path.join(d, ".data")), local=True); self.addCleanup(sess.close)
        use = [{"name": "a.md", "chars": 3000, "sent": 0, "rest": "y" * 2000}]
        with mock.patch.object(advisors, "chat_model", lambda *a, **kw: ("- part", {"output": kw["max_tokens"]})):
            self.assertIn("- part", sess._read_the_rest(use))
        self.assertEqual((use[0]["noted"], use[0]["why"]), (0, "ghi chú một đoạn bị cắt"))


class DesignTurn(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.d, True)
        with open(os.path.join(self.d, "long.md"), "w") as f:
            f.write(LONG)
        self.asked, self.read = [], []

    def turn(self, text="thiết kế giá đỡ theo tài liệu", planner="cl", files=("long.md",), images=(PIC,), spec_reply="R1 plate"):
        cfg = dict(config.DEFAULTS, workspace=self.d, design_mode="mech", data_dir=os.path.join(self.d, ".data"),
                   advisors=[CLAUDE, {"id": "blind", "type": "cli", "command": "x", "external": False}])
        sess = web.Session(None, cfg, local=True); self.addCleanup(sess.close)

        def strong(cfg_, who, system, user, **kw):
            self.asked.append((kw.get("stage"), user, [i["name"] for i in kw.get("images") or []]))
            if kw.get("stage") == "spec" and spec_reply:
                return spec_reply, {"usd": 0, "output": 1}
            raise RuntimeError("enough for this test")

        def local_model(cfg_, who, llm, system, user, **kw):
            self.read.append(who)
            return "- NOTE-FROM-QWEN", {"output": 5}
        with mock.patch.object(mech_models, "strong", strong), mock.patch.object(mech_sandbox, "Box", lambda tag, log=None: FakeBox(tag)), \
                mock.patch.object(advisors, "chat_model", local_model):
            sess._work(text, planner, files=list(files), images=list(images), design_mode="mech", docs_flag="off")
        return sess

    def events(self, sess, kind):
        return [e for e in sess.events if e.get("kind") == kind]

    def test_the_advisor_gets_the_whole_document_and_the_picture(self):
        sess = self.turn()
        stage, user, pictures = self.asked[0]
        self.assertEqual((stage, pictures), ("spec", ["picture-1.png"])); self.assertIn(END, user); self.assertIn("ATTACHED PICTURES (1)", user)
        self.assertEqual(self.read, [])                                               # it all fitted: the local model had nothing to add
        use = self.events(sess, "doc_use")[0]
        self.assertEqual((use["to"], use["external"], use["pictures"]), ("cl", True, ["picture-1.png"]))
        self.assertEqual(use["files"][0]["sent"], use["files"][0]["chars"])
        self.assertEqual(open(os.path.join(self.d, "work", "pictures", "picture-1.png"), "rb").read(), PNG)

    def test_what_is_too_long_for_qwen_is_read_in_pieces(self):
        sess = self.turn(planner="qwen")
        user = self.asked[0][1]
        self.assertNotIn(END, user); self.assertIn("NOTE-FROM-QWEN", user); self.assertEqual(set(self.read), {"qwen"})
        f = self.events(sess, "doc_use")[0]["files"][0]
        self.assertEqual((f["sent"], f["noted"]), (150_000, f["chars"] - 150_000))

    def test_a_later_design_step_gets_the_picture_and_an_interrupted_start_keeps_it(self):
        self.turn(spec_reply="")                                                      # cut during the specification
        self.assertFalse(os.path.exists(os.path.join(self.d, "spec.md"))); self.asked.clear()
        self.turn(text="tiếp tục", files=(), images=())
        self.assertEqual([(s, p) for s, _u, p in self.asked][0], ("spec", ["picture-1.png"]))
        self.assertEqual(self.asked[0][1].count("ATTACHED PICTURES ("), 1)
        self.assertEqual({s: bool(p) for s, _u, p in self.asked}.get("spec-requirements"), False)   # the list of checks is written from the text alone

    def test_the_design_step_sees_the_picture(self):
        with open(os.path.join(self.d, "spec.md"), "w") as f:
            f.write("a plate")
        with open(os.path.join(self.d, "check.py"), "w") as f:
            f.write("def check(parts, meta): pass\n")
        sess = self.turn(files=("long.md",))
        self.assertEqual([(s, p) for s, _u, p in self.asked], [("plan-design", ["picture-1.png"])])
        self.assertTrue(any("KHÔNG được gửi" in e["text"] for e in self.events(sess, "notice")))
        self.assertEqual(self.events(sess, "doc_use")[0]["files"], [])                # nothing claimed as sent

    def test_an_advisor_that_cannot_look_says_so(self):
        sess = self.turn(planner="blind")
        self.assertEqual(self.asked, []); self.assertIn("không xem được ảnh", self.events(sess, "error")[0]["text"])

    def test_new_words_without_a_picture_drop_the_old_one_before_a_new_start(self):
        self.turn(spec_reply=""); self.asked.clear()
        self.turn(text="thiết kế cái khác", images=(), spec_reply="")
        self.assertEqual(self.asked[0][2], [])


class Confirmation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        with open(os.path.join(cls.dir, "doc.md"), "w") as f:
            f.write("x")
        cls.srv = web.serve(None, dict(config.DEFAULTS, workspace=cls.dir, data_dir=os.path.join(cls.dir, ".data")), port=0, token="tok", quiet=True)
        cls.port = cls.srv.port; cls.srv.hosts.add("127.0.0.1:%d" % cls.port)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.sess.close(); shutil.rmtree(cls.dir, ignore_errors=True)

    def send(self, ask, **body):
        self.sent = []
        req = urllib.request.Request("http://127.0.0.1:%d/api/send" % self.port, json.dumps(body).encode(),
                                     {"Cookie": web.cookie_name(self.port) + "=tok", "X-Requested-With": "cadfabric", "Content-Type": "application/json"})
        ok = {"codex": {"ok": True, "reason": ""}, "agy": {"ok": True, "reason": ""}}
        with mock.patch.dict(self.srv.sess.cfg, {"ask_external": ask}), mock.patch.object(self.srv.sess, "send", lambda *a, **kw: self.sent.append((a, kw)) or True), \
                mock.patch.object(advisors, "availability", lambda cfg: ok):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    return r.status
            except urllib.error.HTTPError as e:
                return e.code

    def test_all_three_ways_out_ask_unless_switched_off(self):
        for body in ({"text": "thiết kế tấm", "planner": "agy", "docs": "off", "design_mode": "mech"},
                     {"text": "tải trọng trong tài liệu là bao nhiêu", "planner": "agy", "docs": "on", "docs_model": "advisor"},
                     {"text": "tra cứu tiêu chuẩn bu lông", "planner": "agy", "docs": "search"}):
            self.assertEqual((self.send(True, **body), self.sent), (409, []), body)
            self.assertEqual(self.send(False, **body), 200, body); self.assertEqual(len(self.sent), 1)

    def test_documents_stay_with_qwen_unless_the_advisor_is_chosen(self):
        self.assertEqual(self.send(False, text="tài liệu nói gì về tải trọng", planner="agy", docs="on"), 200)
        self.assertEqual(self.sent[0][1]["docs"]["model"], "qwen")

    def test_cad_design_takes_a_picture_for_qwen_and_a_scene_does_not(self):
        body = {"text": "thiết kế tấm theo hình", "planner": "qwen", "docs": "off", "images": [PIC]}
        self.assertEqual(self.send(True, design_mode="mech", **body), 200)
        self.assertEqual(self.send(True, design_mode="scene", **dict(body, text="/scene dựng theo hình")), 400)

    def test_the_setting_is_kept_and_asking_is_the_default(self):
        base = {"url": "http://127.0.0.1:18080/v1/chat/completions", "model": "q", "planner": "nothink"}
        self.assertTrue(config.DEFAULTS["ask_external"])
        self.assertTrue(config.validate_settings(dict(base))[0]["ask_external"]); self.assertFalse(config.validate_settings(dict(base, ask_external=False))[0]["ask_external"])
        self.assertFalse(web.public_settings(dict(config.DEFAULTS, ask_external=False))["ask_external"])
        page = open(web.PAGE, encoding="utf-8").read()
        for word in ('id="s_askext"', "ask_external:$(", "s.ask_external!==false", 'ev.kind==="doc_use"', 'ev.kind==="notice"'):
            self.assertIn(word, page)
        self.assertEqual(page.count("ASKEXT&&"), 5)


if __name__ == "__main__":
    unittest.main()
