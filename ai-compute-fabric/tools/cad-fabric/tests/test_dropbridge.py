import http.client, json, os, pathlib, shutil, tempfile, threading, unittest
from unittest import mock

from cadfabric import config, dropbridge, web, workspace as ws_mod


class Folder(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.dir, True)

    def file(self, name, data=b"DIAMETER 42"):
        p = os.path.join(self.dir, name)
        with open(p, "wb") as f:
            f.write(data)
        return p

    def uri(self, p):
        return pathlib.Path(p).as_uri()


class Noting(Folder):
    def test_a_dragged_file_is_collected_once_with_its_real_name(self):
        d = dropbridge.Drops(); d.noted([self.uri(self.file("ghi chú #1.txt"))])
        got = d.take(); self.assertEqual([(f["name"], f["size"], f["type"]) for f in got["files"]], [("ghi chú #1.txt", 11, "text/plain")]); self.assertEqual(got["skipped"], [])
        self.assertEqual(d.take(), {"files": [], "skipped": []})                    # a second drop without a new drag gets nothing
        i = got["files"][0]["id"]; self.assertEqual(d.get(i), b"DIAMETER 42"); self.assertIsNone(d.get(i)); self.assertIsNone(d.get("nope"))

    def test_only_local_files_that_may_be_opened_are_offered_and_the_rest_say_why(self):
        d = dropbridge.Drops(); os.mkdir(os.path.join(self.dir, "folder")); big = self.file("big.txt", b"x" * 20)
        uris = [self.uri(os.path.join(self.dir, "folder")), self.uri(self.file(".env")), self.uri(self.file("id_rsa")), self.uri(os.path.join(self.dir, "gone.txt")),
                "file://otherhost/etc/hostname", "https://example.com/a.txt", self.uri(big)]
        with mock.patch.object(ws_mod, "MAX_DROP_BYTES", 15):
            d.noted(uris); got = d.take()
        self.assertEqual(got["files"], [])
        self.assertEqual([x["name"] for x in got["skipped"]], ["folder", ".env", "id_rsa", "gone.txt", "big.txt"])
        self.assertIn("thư mục", got["skipped"][0]["why"]); self.assertIn("bí mật", got["skipped"][1]["why"])

    def test_a_later_drag_replaces_the_earlier_one_and_old_reports_expire(self):
        d = dropbridge.Drops(); a = self.uri(self.file("a.txt"))
        d.noted([a]); d.noted(["https://example.com/"]); self.assertEqual(d.take()["files"], [])       # a web address dragged afterwards: nothing left over
        d.noted([a])
        with mock.patch.object(dropbridge.time, "time", return_value=dropbridge.time.time() + dropbridge.KEEP + 1):
            self.assertEqual(d.take()["files"], [])
        d.noted([a]); i = d.take()["files"][0]["id"]
        with mock.patch.object(dropbridge.time, "time", return_value=dropbridge.time.time() + dropbridge.KEEP + 1):
            self.assertIsNone(d.get(i))

    def test_at_most_eight_files(self):
        d = dropbridge.Drops(); d.noted([self.uri(self.file("f%d.txt" % i)) for i in range(10)])
        got = d.take(); self.assertEqual((len(got["files"]), len(got["skipped"])), (8, 2))


class Endpoints(Folder):
    def setUp(self):
        super().setUp()
        self.srv = web.serve(None, dict(config.DEFAULTS, workspace=self.dir, data_dir=os.path.join(self.dir, "data")), port=0, token="tok", quiet=True)
        self.srv.sess.cfg["require_token"] = True          # these tests are about the access token: switch it on (the local default is off)
        self.srv.hosts.add("127.0.0.1:%d" % self.srv.port); threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.sess.close); self.addCleanup(self.srv.shutdown)
        self.auth = {"Cookie": web.cookie_name(self.srv.port) + "=tok", "X-Requested-With": "cadfabric", "Content-Type": "application/json"}

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.port, timeout=30)
        c.request(method, path, json.dumps(body) if body is not None else None, self.auth if headers is None else headers); r = c.getresponse()
        return r.status, r.read()

    def test_the_page_collects_what_the_window_saw_and_cannot_name_files_itself(self):
        sess = self.srv.sess; p = self.file("part.txt"); uri = self.uri(p)
        self.assertEqual(self.req("POST", "/api/native_drop", {"uris": [uri]})[0], 403)                                  # the page has no native key
        self.assertEqual(self.req("POST", "/api/native_drop", {"uris": [uri]}, dict(self.auth, **{"X-CadFabric-Native": "guess"}))[0], 403)
        self.assertEqual(json.loads(self.req("POST", "/api/take_drop", {"uris": [uri], "path": p})[1])["files"], [])
        seen = json.dumps([self.req("GET", u)[1].decode() for u in ("/api/config", "/api/state?since=0")])
        self.assertNotIn(sess.native_key, seen)
        self.assertEqual(self.req("POST", "/api/native_drop", {"uris": [uri]}, dict(self.auth, **{"X-CadFabric-Native": sess.native_key}))[0], 200)
        self.assertEqual(self.req("POST", "/api/take_drop", {}, {"Content-Type": "application/json"})[0], 401)
        f = json.loads(self.req("POST", "/api/take_drop", {})[1])["files"][0]
        self.assertEqual(self.req("GET", "/api/dropped?id=" + f["id"], headers={})[0], 401)
        self.assertEqual(self.req("GET", "/api/dropped?id=" + f["id"]), (200, b"DIAMETER 42")); self.assertEqual(self.req("GET", "/api/dropped?id=" + f["id"])[0], 404)

    def test_not_available_to_a_remote_page(self):
        sess = self.srv.sess; sess.drops.noted([self.uri(self.file("a.txt"))]); i = sess.drops.take()["files"][0]["id"]; sess.local = False
        self.assertEqual(self.req("POST", "/api/take_drop", {})[0], 403); self.assertEqual(self.req("GET", "/api/dropped?id=" + i)[0], 404)

    def test_a_second_window_reports_to_the_running_app(self):
        from cadfabric import cli
        report = cli._drop_reporter(self.srv.port, "tok", self.srv.sess.native_key)
        before = set(threading.enumerate()); report([self.uri(self.file("b.txt"))])
        for t in set(threading.enumerate()) - before:
            t.join(10)
        self.assertEqual([f["name"] for f in self.srv.sess.drops.take()["files"]], ["b.txt"])


if __name__ == "__main__":
    unittest.main()
