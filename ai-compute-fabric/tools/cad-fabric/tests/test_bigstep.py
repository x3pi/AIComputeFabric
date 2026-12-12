"""Large STEP files: viewed in 3D, downloaded, and never handed to a text editor."""
import contextlib, io, json, os, shutil, tempfile, threading, unittest, urllib.error, urllib.request
from unittest import mock
from cadfabric import config, viewers, web, workspace as ws_mod


class Served(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(); cls.ws = os.path.join(cls.dir, "ws"); os.makedirs(os.path.join(cls.ws, "out"))
        cls.body = os.urandom(3_000_000)
        with open(os.path.join(cls.ws, "out", "lắp ráp.step"), "wb") as f:
            f.write(cls.body)
        for name, size in (("mid.step", 45_000_000), ("huge.step", ws_mod.MAX_STEP + 1)):
            with open(os.path.join(cls.ws, name), "wb") as f:
                f.truncate(size)                                           # sparse: no real disk space
        for name in ("notes.txt", ".env"):
            with open(os.path.join(cls.ws, name), "w") as f:
                f.write("x")
        with open(os.path.join(cls.dir, "outside.step"), "w") as f:
            f.write("outside")
        cfg = dict(config.DEFAULTS, workspace=cls.ws, data_dir=os.path.join(cls.dir, "data"))
        cls.srv = web.serve(None, cfg, port=0, token="tok", quiet=True); cls.port = cls.srv.port; cls.srv.hosts.add("127.0.0.1:%d" % cls.port)
        cls.srv.sess.cfg["require_token"] = True          # these tests are about the access token: switch it on (the local default is off)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.sess.close(); shutil.rmtree(cls.dir, ignore_errors=True)

    def get(self, path, auth=True):
        headers = {"Cookie": web.cookie_name(self.port) + "=tok"} if auth else {}
        try:
            with urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path), headers=headers), timeout=120) as r:
                return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)


class Server(Served):
    def test_the_download_is_the_file_itself_under_its_own_name(self):
        code, body, h = self.get("/api/download?path=out/l%E1%BA%AFp%20r%C3%A1p.step")
        self.assertEqual(code, 200); self.assertEqual(body, self.body)
        self.assertTrue(h["Content-Disposition"].startswith("attachment; ")); self.assertIn("filename*=UTF-8''l%E1%BA%AFp%20r%C3%A1p.step", h["Content-Disposition"])

    def test_only_model_files_of_the_project_can_be_downloaded(self):
        for bad in ("notes.txt", ".env", "../outside.step", os.path.join(self.dir, "outside.step"), "no.step", "out"):
            code, body, _ = self.get("/api/download?path=" + bad)
            self.assertEqual(code, 400, bad); self.assertNotIn(b"outside", body[:7])
        self.assertEqual(self.get("/api/download?path=mid.step", auth=False)[0], 401)

    def test_a_45_mb_file_goes_to_3d_but_not_to_the_line_drawing(self):
        self.assertEqual(ws_mod.binary_file(self.ws, "mid.step", "step")[2], "")
        code, body, _ = self.get("/api/preview?path=mid.step")
        self.assertEqual(code, 400); self.assertIn("tab 3D", json.loads(body)["error"])
        code, body, _ = self.get("/api/stepmesh?path=mid.step")                  # accepted for conversion; these zero bytes are not a model
        self.assertEqual(code, 422, body)

    def test_over_the_limit_the_sizes_are_named(self):
        code, body, _ = self.get("/api/stepmesh?path=huge.step")
        self.assertEqual(code, 400); self.assertIn("200.0 MB, tối đa 200 MB", json.loads(body)["error"])


class VideoPieces(Served):
    def piece(self, value, path="/api/raw?path=clip.mp4"):
        headers = {"Cookie": web.cookie_name(self.port) + "=tok"}
        if value is not None:
            headers["Range"] = value
        try:
            with urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path), headers=headers), timeout=30) as r:
                return r.status, r.read(), r.headers                        # not a dict: there are two policy headers
        except urllib.error.HTTPError as e:
            return e.code, e.read(), e.headers

    def setUp(self):
        self.clip = os.urandom(700_000)
        with open(os.path.join(self.ws, "clip.mp4"), "wb") as f:
            f.write(self.clip)

    def test_the_whole_video_says_that_pieces_can_be_asked_for(self):
        code, body, h = self.piece(None)
        self.assertEqual((code, body, h["Accept-Ranges"]), (200, self.clip, "bytes")); self.assertNotIn("Content-Range", h)
        for headers in (h, self.piece("bytes=0-9")[2]):                      # the locked-down policy goes with every piece
            self.assertIn("sandbox", str(headers))

    def test_each_kind_of_range_gets_exactly_that_piece(self):
        n = len(self.clip)
        for value, first, last in (("bytes=2628-", 2628, n - 1), ("bytes=0-1", 0, 1), ("bytes=100-299999", 100, 299999), ("bytes=-500", n - 500, n - 1),
                                   ("bytes=699999-", n - 1, n - 1), ("bytes=10-99999999", 10, n - 1), ("bytes=-99999999", 0, n - 1)):
            code, body, h = self.piece(value)
            self.assertEqual(code, 206, value); self.assertEqual(h["Content-Range"], "bytes %d-%d/%d" % (first, last, n), value)
            self.assertEqual((len(body), body == self.clip[first:last + 1], h["Content-Length"]), (last - first + 1, True, str(last - first + 1)), value)

    def test_beyond_the_end_is_refused_and_nonsense_gets_the_whole_file(self):
        for value in ("bytes=700000-", "bytes=-0"):
            code, _, h = self.piece(value)
            self.assertEqual((code, h["Content-Range"]), (416, "bytes */700000"), value)
        for value in ("bytes=-", "bytes=5-2", "bytes=0-1,5-9", "items=0-1", "bytes=a-b"):
            code, body, _ = self.piece(value)
            self.assertEqual((code, body == self.clip), (200, True), value)

    def test_a_range_does_not_open_the_file_to_strangers(self):
        self.assertEqual(self.get("/api/raw?path=clip.mp4", auth=False)[0], 401)
        self.assertEqual(self.piece("bytes=0-1", "/api/raw?path=../outside.step")[0], 400)

    def test_the_scene_video_is_served_the_same_way(self):
        wd = os.path.join(self.dir, "scene"); os.makedirs(wd, exist_ok=True)
        with open(os.path.join(wd, "preview.mp4"), "wb") as f:
            f.write(self.clip)
        with mock.patch.object(self.srv.sess, "scene_paths", lambda: (wd, "")):
            code, body, h = self.piece("bytes=1000-1999", "/api/scene_video")
        self.assertEqual((code, body, h["Content-Range"]), (206, self.clip[1000:2000], "bytes 1000-1999/700000"))


class MeshFineness(unittest.TestCase):
    def test_a_heavy_model_is_drawn_coarser_instead_of_refused(self):
        import cadquery as cq
        from cadfabric import stepmesh
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d, True)
        a = cq.Assembly(name="a")
        for i in range(6):
            a.add(cq.Workplane().sphere(10 + i), name="ball_%d" % i, loc=cq.Location(cq.Vector(40 * i, 0, 0)))
        path = os.path.join(d, "a.step"); a.export(path)

        def run(limit):
            out = io.StringIO()
            with mock.patch.object(stepmesh, "MAX_TRIANGLES", limit), contextlib.redirect_stdout(out):
                stepmesh.main(path)
            got = json.loads(out.getvalue())
            return sum(len(f["i"]) // 3 for f in got["faces"]), len(got["parts"])
        fine, parts = run(10_000_000)
        coarse, again = run(fine - 1)
        self.assertEqual((parts, again), (6, 6)); self.assertLess(coarse, fine)
        with self.assertRaisesRegex(SystemExit, "too many triangles"):
            run(10)


class NoCadProgram(unittest.TestCase):
    def desktop(self, kind, app, platform="linux"):
        def run(argv, **kw):
            out = kind if argv[2] == "filetype" else app
            return type("R", (), {"returncode": 0, "stdout": out + "\n"})()
        return [mock.patch.object(viewers.sys, "platform", platform), mock.patch.object(viewers.shutil, "which", lambda n: "/usr/bin/" + n),
                mock.patch.object(viewers.subprocess, "run", run)]

    def opened(self, kind, app, how):
        spawned = []
        with contextlib.ExitStack() as st:
            for p in self.desktop(kind, app) + [mock.patch.object(viewers, "_spawn", spawned.append), mock.patch.object(viewers.os, "name", "posix")]:
                st.enter_context(p)
            r = how("/p/a.step")
        return r, spawned

    def test_a_text_editor_or_nothing_is_not_given_the_file(self):
        for how in (lambda p: viewers.open_file(p, {"viewer": {"kind": "default"}}), viewers.open_default):
            for kind, app in (("text/plain", "org.gnome.TextEditor.desktop"), ("text/plain", "org.kde.kate.desktop"), ("model/step", "")):
                r, spawned = self.opened(kind, app, how)
                self.assertFalse(r["ok"], app); self.assertIn("chưa có chương trình CAD", r["detail"]); self.assertEqual(spawned, [])

    def test_a_cad_program_is(self):
        for how in (lambda p: viewers.open_file(p, {"viewer": {"kind": "default"}}), viewers.open_default):
            r, spawned = self.opened("model/step", "org.freecad.FreeCAD.desktop", how)
            self.assertTrue(r["ok"], r); self.assertEqual(spawned, [["xdg-open", "/p/a.step"]])

    def test_other_systems_and_other_files_are_left_to_the_desktop(self):
        for platform, path in (("darwin", "/p/a.step"), ("win32", "/p/a.step"), ("linux", "/p/a.txt")):
            patches = self.desktop("text/plain", "gedit.desktop", platform)
            with patches[0], patches[1], patches[2]:
                self.assertEqual(viewers.no_cad_program(path), "")


if __name__ == "__main__":
    unittest.main()
