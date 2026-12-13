"""Customer links: a guest sees and proposes, the architect decides. Roles are enforced in the handlers and, for guests, before any handler runs."""
import json
import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

from cadfabric import web_arch
from cadfabric.arch import access, change_set as C, chat_edit, furnish
from tests.test_change_set import make_project


class TestLinks(unittest.TestCase):
    def setUp(self):
        self.pd = make_project()
        self.addCleanup(lambda: shutil.rmtree(self.pd, ignore_errors=True))

    def test_only_a_hash_is_stored_and_the_token_verifies(self):
        g = access.create(self.pd, "Anh Tuấn - chủ nhà", 7, "KTS Lan")
        raw = open(os.path.join(self.pd, access.REL), encoding="utf-8").read()
        self.assertNotIn(g["token"], raw)
        self.assertEqual(access.verify(self.pd, g["token"])["name"], "Anh Tuấn - chủ nhà")
        self.assertIsNone(access.verify(self.pd, g["token"] + "x"))
        self.assertIsNone(access.verify(self.pd, ""))
        self.assertIsNone(access.verify("", g["token"]))

    def test_expired_and_revoked_links_stop_working_and_listing_never_shows_the_token(self):
        g = access.create(self.pd, "Khách", 1)
        d = json.load(open(os.path.join(self.pd, access.REL)))
        d["links"][0]["expires"] = time.time() - 1
        json.dump(d, open(os.path.join(self.pd, access.REL), "w"))
        self.assertIsNone(access.verify(self.pd, g["token"]))
        g2 = access.create(self.pd, "Khách 2", 5)
        self.assertTrue(access.verify(self.pd, g2["token"]))
        access.revoke(self.pd, g2["id"])
        self.assertIsNone(access.verify(self.pd, g2["token"]))
        self.assertNotIn("token", json.dumps(access.listing(self.pd)))
        self.assertEqual([x["active"] for x in access.listing(self.pd)], [False, False])
        with self.assertRaises(ValueError):
            access.revoke(self.pd, "g99")

    def test_name_and_days_are_required_and_bounded(self):
        for bad in (("", 7), ("   ", 7), ("A", 9999)):
            with self.assertRaises(ValueError):
                access.create(self.pd, *bad)

    def test_a_guest_may_reach_only_the_furnishing_editor(self):
        ok = [("GET", "/choose"), ("GET", "/static/viewer3d.js"), ("GET", "/api/arch/furnish"), ("GET", "/api/arch/furnish/fit"), ("GET", "/api/arch/furnish/snap"), ("GET", "/api/arch/basket"), ("GET", "/api/arch/glb"),
              ("POST", "/api/arch/furnish/propose"), ("POST", "/api/arch/basket/add"), ("POST", "/api/arch/basket/remove")]
        no = [("GET", "/"), ("GET", "/studio"), ("GET", "/api/arch/revisions"), ("GET", "/api/arch/compare"), ("GET", "/api/arch/access"), ("GET", "/api/state"),
              ("POST", "/api/arch/basket/commit"), ("POST", "/api/arch/basket/clear"), ("POST", "/api/arch/revert"), ("POST", "/api/arch/edit/apply"), ("POST", "/api/send"),
              ("POST", "/api/arch/access/create"), ("POST", "/api/settings"), ("POST", "/static/x.js"), ("GET", "/api/arch/basket/add")]
        for m, p in ok:
            self.assertTrue(access.allowed(m, p), (m, p))
        for m, p in no:
            self.assertFalse(access.allowed(m, p), (m, p))


class TestRoles(unittest.TestCase):
    def setUp(self):
        self.pd = make_project()
        self.addCleanup(lambda: shutil.rmtree(self.pd, ignore_errors=True))
        p = mock.patch.object(web_arch, "_arch_project", lambda x: self.pd)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(lambda: web_arch.set_request_role(""))
        self.sess = mock.Mock(local=False)
        self.patch = furnish.palette_patch("wall_hex", "#D9D9D6")

    def as_(self, role, name=""):
        web_arch.set_request_role(role, name)

    def test_nobody_without_a_role_gets_anything_on_a_remote_server(self):
        self.as_("")
        self.assertEqual(web_arch.furnish_state(self.sess, "x", {})[0], 403)
        self.assertEqual(web_arch.basket_add(self.sess, "x", {"rev": "rev1", "patch": self.patch})[0], 403)
        self.assertEqual(web_arch.glb_file(self.sess, "x", {"rev": ["rev1"]})[0], 403)

    def test_guest_adds_under_the_name_of_the_link_even_if_the_page_claims_another(self):
        self.as_("guest", "Anh Tuấn")
        c, r = web_arch.basket_add(self.sess, "x", {"rev": "rev1", "patch": self.patch, "label": "Màu", "by": "KTS Lan"})
        self.assertEqual(c, 200)
        self.assertEqual(C.load(self.pd)["items"][0]["by"], "Anh Tuấn")

    def test_guest_sees_and_removes_only_their_own_items(self):
        self.as_("guest", "Anh Tuấn")
        web_arch.basket_add(self.sess, "x", {"rev": "rev1", "patch": self.patch, "label": "của Tuấn"})
        self.as_("guest", "Chị Hoa")
        web_arch.basket_add(self.sess, "x", {"rev": "rev1", "patch": furnish.palette_patch("trim_hex", "#FFFFFF"), "label": "của Hoa"})
        c, st = web_arch.basket_state(self.sess, "x", {})
        self.assertEqual([i["label"] for i in st["items"]], ["của Hoa"])
        self.assertEqual(st["total_items"], 2)
        tuan = [x["id"] for x in C.load(self.pd)["items"] if x["by"] == "Anh Tuấn"][0]
        self.assertEqual(web_arch.basket_remove(self.sess, "x", {"id": tuan})[0], 403)
        self.assertEqual(len(C.load(self.pd)["items"]), 2)
        self.as_("staff")
        c, st = web_arch.basket_state(self.sess, "x", {})
        self.assertEqual(len(st["items"]), 2)
        self.assertEqual(web_arch.basket_remove(self.sess, "x", {"id": tuan})[0], 200)

    def test_guest_basket_is_capped(self):
        self.as_("guest", "Khách")
        with mock.patch.object(web_arch._tn, "get", return_value=2):
            for i in range(2):
                self.assertEqual(web_arch.basket_add(self.sess, "x", {"rev": "rev1", "patch": furnish.palette_patch("wall_hex", "#D9D9D%d" % i), "label": "m"})[0], 200)
            c, r = web_arch.basket_add(self.sess, "x", {"rev": "rev1", "patch": furnish.palette_patch("wall_hex", "#D9D9D9"), "label": "m"})
        self.assertEqual(c, 400)
        self.assertIn("đầy", r["error"])

    def test_guest_cannot_make_revisions_clear_revert_compare_or_manage_links(self):
        self.as_("guest", "Khách")
        web_arch.basket_add(self.sess, "x", {"rev": "rev1", "patch": self.patch, "label": "m"})
        with mock.patch.object(chat_edit, "commit") as m:
            self.assertEqual(web_arch.basket_commit(self.sess, "x", {"title": "t", "by": "Khách"})[0], 403)
            self.assertEqual(web_arch.edit_apply(self.sess, "x", {"rev": "rev1", "patch": self.patch, "by": "Khách"})[0], 403)
            self.assertEqual(web_arch.revert_post(self.sess, "x", {"to": "rev1", "by": "Khách"})[0], 403)
        m.assert_not_called()
        self.assertEqual(len(C.load(self.pd)["items"]), 1)
        self.assertEqual(web_arch.basket_clear(self.sess, "x", {})[0], 403)
        self.assertEqual(web_arch.revisions_state(self.sess, "x", {})[0], 403)
        self.assertEqual(web_arch.compare_state(self.sess, "x", {"a": ["rev1"], "b": ["rev1"]})[0], 403)
        self.assertEqual(web_arch.access_create(self.sess, "x", {"name": "x"})[0], 403)
        self.assertEqual(web_arch.access_state(self.sess, "x", {})[0], 403)

    def test_staff_means_this_machine(self):
        self.assertEqual(web_arch.staff_or_remote(False, "127.0.0.1"), "staff")
        self.assertEqual(web_arch.staff_or_remote(False, "::1"), "staff")
        self.assertEqual(web_arch.staff_or_remote(True, "192.168.1.50"), "staff")
        self.assertEqual(web_arch.staff_or_remote(False, "192.168.1.50"), "remote")
        self.assertEqual(web_arch.staff_or_remote(False, ""), "remote")

    def test_remote_staff_token_may_propose_but_not_create_revisions(self):
        self.as_("remote")
        self.assertEqual(web_arch.basket_add(self.sess, "x", {"rev": "rev1", "patch": self.patch, "label": "m", "by": "A"})[0], 200)
        self.assertEqual(web_arch.basket_commit(self.sess, "x", {"title": "t", "by": "A"})[0], 403)
        self.assertEqual(web_arch.access_create(self.sess, "x", {"name": "x"})[0], 403)

    def test_staff_can_make_and_revoke_links_only_when_a_token_is_required(self):
        self.as_("staff")
        with mock.patch("cadfabric.web.token_required", return_value=False):
            self.assertEqual(web_arch.access_create(self.sess, "x", {"name": "Tuấn"})[0], 400)
        with mock.patch("cadfabric.web.token_required", return_value=True):
            c, r = web_arch.access_create(self.sess, "x", {"name": "Tuấn", "days": 7})
            self.assertEqual((c, r["name"]), (200, "Tuấn"))
            c, st = web_arch.access_state(self.sess, "x", {})
            self.assertEqual((st["can_share"], st["links"][0]["active"]), (True, True))
            self.assertEqual(web_arch.access_revoke(self.sess, "x", {"id": r["id"]})[0], 200)
            self.assertFalse(web_arch.access_state(self.sess, "x", {})[1]["links"][0]["active"])


class TestOverHttp(unittest.TestCase):
    """The real handler: a guest cookie reaches the editor and nothing else; the staff token (from this machine) reaches everything; a revoked link is refused."""

    def setUp(self):
        import http.server
        import threading
        import types
        import urllib.error
        import urllib.request
        from cadfabric import web
        self.pd = make_project()
        self.addCleanup(lambda: shutil.rmtree(self.pd, ignore_errors=True))
        p = mock.patch.object(web_arch, "_arch_project", lambda x: self.pd)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(lambda: web_arch.set_request_role(""))
        hosts = set()
        sess = types.SimpleNamespace(local=False, cfg={"workspace": self.pd, "require_token": True}, drops={}, quit=False)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), web.make_handler(sess, "stafftoken", hosts, self.pd))
        hosts.add("127.0.0.1:%d" % srv.server_port)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.port, self.ue, self.ur = srv.server_port, urllib.error, urllib.request

    def call(self, method, path, cookie, body=None):
        r = self.ur.Request("http://127.0.0.1:%d%s" % (self.port, path), data=json.dumps(body).encode() if body is not None else None, method=method,
                            headers={"Cookie": "cft%d=%s" % (self.port, cookie), "X-Requested-With": "cadfabric", "Content-Type": "application/json", "Accept": "application/json"})
        try:
            with self.ur.urlopen(r) as resp:
                return resp.status, resp.read()
        except self.ue.HTTPError as e:
            return e.code, e.read()

    def test_guest_cookie_reaches_only_the_editor_and_staff_makes_and_revokes_links(self):
        with mock.patch("cadfabric.web.token_required", return_value=True):
            c, b = self.call("POST", "/api/arch/access/create", "stafftoken", {"name": "Anh Tuấn", "days": 7})
            self.assertEqual(c, 200, b)
            g = json.loads(b)
            c, b = self.call("POST", "/api/arch/access/create", g["token"], {"name": "x"})
            self.assertEqual(c, 403)                                              # a guest cannot make links
            for path in ("/api/arch/furnish", "/api/arch/basket"):
                self.assertEqual(self.call("GET", path, g["token"])[0], 200, path)
            for path in ("/studio", "/api/arch/revisions", "/api/arch/access", "/api/state"):
                self.assertEqual(self.call("GET", path, g["token"])[0], 403, path)
            for path in ("/api/arch/basket/commit", "/api/arch/revert", "/api/arch/edit/apply", "/api/send"):
                self.assertEqual(self.call("POST", path, g["token"], {})[0], 403, path)
            c, b = self.call("POST", "/api/arch/basket/add", g["token"], {"rev": "rev1", "patch": furnish.palette_patch("wall_hex", "#D9D9D6"), "label": "m", "by": "Ai đó"})
            self.assertEqual(c, 200, b)
            self.assertEqual(C.load(self.pd)["items"][0]["by"], "Anh Tuấn")
            c, b = self.call("GET", "/api/arch/revisions", "stafftoken")
            self.assertEqual(c, 200)                                              # the staff token over loopback is staff
            self.assertEqual(self.call("POST", "/api/arch/access/revoke", "stafftoken", {"id": g["id"]})[0], 200)
            self.assertEqual(self.call("GET", "/api/arch/furnish", g["token"])[0], 401)
            self.assertEqual(self.call("GET", "/api/arch/furnish", "wrong")[0], 401)


if __name__ == "__main__":
    unittest.main()
