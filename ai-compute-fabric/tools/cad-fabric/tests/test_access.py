"""Access to the app: no token on this computer by default, token when other computers can connect, one saved setting for both,
and the protections that stay either way (Host allow-list, X-Requested-With on POST, cross-site background fetches)."""
import http.client
import json
import os
import socket
import tempfile
import threading
import unittest
from unittest import mock

from cadfabric import config, web


class TestAccess(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self._env = {k: os.environ.get(k) for k in ("CADFABRIC_CONFIG", "XDG_DATA_HOME")}
        os.environ["CADFABRIC_CONFIG"] = os.path.join(self.td.name, "cfg.json")
        os.environ["XDG_DATA_HOME"] = self.td.name
        cfg = config.load()
        cfg["data_dir"] = self.td.name
        with socket.socket() as so:                       # the Host allow-list is built from the requested port, so ask for a real one
            so.bind(("127.0.0.1", 0))
            free = so.getsockname()[1]
        self.srv = web.serve(mock.Mock(), cfg, "127.0.0.1", free, token="tok123", quiet=True)
        self.port = self.srv.port
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.td.cleanup()

    def req(self, method="GET", path="/api/config", headers=None, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": "127.0.0.1:%d" % self.port}
        h.update(headers or {})
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data, r

    def test_local_default_opens_without_token(self):
        self.assertEqual(self.req(path="/")[0], 200)
        self.assertEqual(self.req(path="/api/config")[0], 200)
        self.assertEqual(self.req(path="/studio")[0], 200)

    def test_remote_default_needs_token(self):
        self.srv.sess.local = False                      # what --allow-remote on another interface means
        st, data, _ = self.req(path="/")
        self.assertEqual(st, 401)
        self.assertIn("Cài đặt", json.loads(data)["error"])                       # the message points to the settings, not only the console
        st, data, r = self.req(path="/", headers={"Accept": "text/html"})
        self.assertEqual((st, r.getheader("Content-Type").split(";")[0]), (401, "text/html"))   # a person in a browser gets a page, not JSON
        self.assertIn("Cần liên kết truy cập", data.decode())
        self.assertEqual(self.req(path="/?t=tok123")[0], 200)

    def test_saved_choice_wins_in_both_cases_and_applies_at_once(self):
        self.srv.sess.cfg["require_token"] = True
        self.assertEqual(self.req(path="/")[0], 401)
        st, _, r = self.req(path="/?t=tok123")
        self.assertEqual(st, 200)
        cookie = r.getheader("Set-Cookie").split(";")[0]
        self.assertEqual(self.req(path="/api/config", headers={"Cookie": cookie})[0], 200)
        self.assertEqual(self.req(path="/api/config", headers={"Cookie": "x=y"})[0], 401)
        self.srv.sess.cfg["require_token"] = False
        self.srv.sess.local = False                      # an explicit "off" is honoured even when other computers can connect
        self.assertEqual(self.req(path="/")[0], 200)

    def test_protections_that_stay_without_a_token(self):
        self.assertEqual(self.req(path="/", headers={"Host": "evil.example:80"})[0], 403)                      # DNS rebinding
        self.assertEqual(self.req("POST", "/api/stop", body={})[0], 403)                                        # no X-Requested-With
        self.assertEqual(self.req("POST", "/api/stop", headers={"X-Requested-With": "cadfabric", "Origin": "http://evil.example"}, body={})[0], 403)
        self.assertEqual(self.req(path="/api/config", headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "cors"})[0], 403)
        self.assertEqual(self.req(path="/", headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate"})[0], 200)   # a link to the app works

    def test_settings_expose_the_link_only_while_a_token_is_required(self):
        pub = web.public_settings(self.srv.sess.cfg)
        self.assertEqual((pub["require_token"], pub["access_url"]), (False, ""))
        self.srv.sess.cfg["require_token"] = True
        pub = web.public_settings(self.srv.sess.cfg)
        self.assertEqual(pub["access_url"], "http://127.0.0.1:%d/?t=tok123" % self.port)



if __name__ == "__main__":
    unittest.main()
