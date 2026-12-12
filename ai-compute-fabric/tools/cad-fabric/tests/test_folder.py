"""A whole folder of the project is attached to a message, and the file list can be read again."""
import json, os, shutil, tempfile, threading, unittest, urllib.error, urllib.request
from unittest import mock
from cadfabric import config, docqa, web, workspace as ws_mod


def put(root, rel, text="x\n"):
    p = os.path.join(root, *rel.split("/")); os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(text.encode() if isinstance(text, str) else text)


class FolderDocs(unittest.TestCase):
    def setUp(self):
        self.top = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.top, True)
        self.root = os.path.join(self.top, "ws"); os.makedirs(self.root)

    def got(self, rel="docs", **kw):
        r, err = docqa.folder_docs(self.root, rel, **kw)
        self.assertEqual(err, "")
        return r

    def test_documents_of_the_folder_and_below_nearest_first(self):
        for rel in ("docs/sub/deep/c.md", "docs/sub/b.txt", "docs/z.md", "docs/A.csv", "outside.md"):
            put(self.root, rel)
        self.assertEqual(self.got()["files"], ["docs/A.csv", "docs/z.md", "docs/sub/b.txt", "docs/sub/deep/c.md"])
        self.assertEqual(len(self.got("")["files"]), 5)                                    # the project folder itself

    def test_a_shallow_file_comes_before_a_deeper_one_found_earlier(self):
        for rel in ("docs/a/deep/x.md", "docs/b/y.md"):
            put(self.root, rel)
        self.assertEqual(self.got()["files"], ["docs/b/y.md", "docs/a/deep/x.md"])
        self.assertEqual(self.got(limit=1)["files"], ["docs/b/y.md"])

    def test_secrets_hidden_entries_and_links_are_left_alone(self):
        put(self.top, "away/other.md"); put(self.root, "docs/ok.md")
        for rel in ("docs/key.txt", "docs/.env", "docs/my-password.md", "docs/.hidden/a.md", "docs/node_modules/a.md", "docs/venv/a.md", "docs/secrets/a.md"):
            put(self.root, rel)
        os.symlink(os.path.join(self.top, "away"), os.path.join(self.root, "docs", "linkdir"))
        os.symlink(os.path.join(self.top, "away", "other.md"), os.path.join(self.root, "docs", "link.md"))
        os.symlink(os.path.join(self.root, "docs", "ok.md"), os.path.join(self.root, "docs", "again.md"))
        self.assertEqual(self.got()["files"], ["docs/ok.md"])

    def test_only_readable_documents_are_returned_and_the_rest_is_named(self):
        put(self.root, "docs/ok.md"); put(self.root, "docs/bin.txt", b"\x00\x01"); put(self.root, "docs/broken.pdf", b"not a pdf")
        for rel in ("docs/m.step", "docs/m2.step", "docs/p.png", "docs/a.zip", "docs/Makefile"):
            put(self.root, rel)
        r = self.got()
        self.assertEqual(r["files"], ["docs/ok.md"]); self.assertEqual(sorted(p for p, _ in r["skipped"]), ["docs/bin.txt", "docs/broken.pdf"])
        self.assertEqual(r["other"], {".step": 2, ".png": 1, ".zip": 1, "(không đuôi)": 1})
        self.assertEqual(ws_mod.attachments(self.root, r["files"])[2], "")                    # what is returned can really be sent

    def test_more_than_fits_is_listed(self):
        for i in range(45):
            put(self.root, "docs/f%02d.md" % i)
        r = self.got()
        self.assertEqual((len(r["files"]), r["over"], ws_mod.MAX_ATTACH), (40, ["docs/f%02d.md" % i for i in range(40, 45)], 40))
        with mock.patch.object(docqa, "MAX_WALK", 10):
            self.assertTrue(self.got()["truncated"])

    def test_what_the_app_built_is_not_taken_with_the_project_unless_asked_for(self):
        put(self.root, "plan.py"); put(self.root, "spec.md"); put(self.root, "work/state.json"); put(self.root, "out/report.md"); put(self.root, "docs/out/note.md")
        files = self.got("")["files"]
        self.assertEqual(files, ["plan.py", "spec.md", "docs/out/note.md"])
        self.assertEqual(self.got("out")["files"], ["out/report.md"])

    def test_not_a_folder_or_outside(self):
        put(self.root, "docs/a.md")
        for bad in ("docs/a.md", "../", "..", "no", ".git", self.top):
            r, err = docqa.folder_docs(self.root, bad)
            self.assertTrue(err and r is None, bad)
        self.assertTrue(docqa.folder_docs("", "docs")[1])


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        for i in range(41):
            put(cls.dir, "docs/f%02d.md" % i, "line %d\n" % i)
        cls.srv = web.serve(None, dict(config.DEFAULTS, workspace=cls.dir, data_dir=os.path.join(cls.dir, ".data")), port=0, token="tok", quiet=True)
        cls.srv.sess.cfg["require_token"] = True          # these tests are about the access token: switch it on (the local default is off)
        cls.port = cls.srv.port; cls.srv.hosts.add("127.0.0.1:%d" % cls.port)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.sess.close(); shutil.rmtree(cls.dir, ignore_errors=True)

    def call(self, path, body=None, auth=True):
        headers = {"Cookie": web.cookie_name(self.port) + "=tok"} if auth else {}
        if body is not None:
            headers.update({"X-Requested-With": "cadfabric", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path), None if body is None else json.dumps(body).encode(), headers), timeout=60) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def test_the_folder_request(self):
        code, r = self.call("/api/folder?path=docs")
        self.assertEqual((code, len(r["files"]), r["over"]), (200, 40, ["docs/f40.md"]))
        self.assertEqual(self.call("/api/folder?path=..")[0], 400); self.assertEqual(self.call("/api/folder?path=docs", auth=False)[0], 401)

    def test_a_message_takes_forty_files_and_not_one_more(self):
        files = ["docs/f%02d.md" % i for i in range(41)]
        bodies = ({"text": "thiết kế theo tài liệu", "planner": "qwen", "docs": "off"},
                  {"text": "tài liệu nói gì", "planner": "qwen", "docs": "on"},
                  {"text": "tra cứu theo tài liệu", "planner": "qwen", "docs": "search"})
        for body in bodies:
            for n, extra, want in ((40, [], 200), (41, [], 400), (39, [{"name": "d.md", "text": "y"}], 200), (40, [{"name": "d.md", "text": "y"}], 400)):
                sent = []
                with mock.patch.object(self.srv.sess, "send", lambda *a, **kw: sent.append((a, kw)) or True):
                    code, r = self.call("/api/send", dict(body, files=files[:n], uploads=extra))
                self.assertEqual((code, len(sent)), (want, int(want == 200)), (body["docs"], n, r))
                if sent:
                    self.assertEqual(len(sent[0][0][2]), n)
        code, r = self.call("/api/docs_check", {"text": "tài liệu nói gì", "docs": "on", "files": files[:40]})
        self.assertEqual((code, r["n"]), (200, 40))


class Page(unittest.TestCase):
    def test_the_page_knows_the_same_limit_and_has_both_controls(self):
        page = open(web.PAGE, encoding="utf-8").read()
        self.assertIn("const MAXATT=%d;" % ws_mod.MAX_ATTACH, page)
        for word in ('id="sfreload"', "\n  r.draggable=true;r.title=e.dir?", '$("sfreload").onclick=sfReload', "attachFolder(f.rel)", "attachFolder(rel)", "/api/folder?path=", "dir:!!e.dir"):
            self.assertIn(word, page)
        self.assertNotIn("att.length<8", page); self.assertNotIn("att.length+ups.length>=8", page)


if __name__ == "__main__":
    unittest.main()
