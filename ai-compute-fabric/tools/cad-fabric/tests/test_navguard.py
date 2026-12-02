"""A link never replaces the app in its window: it goes to the person's browser."""
import inspect, unittest
from types import SimpleNamespace as NS
from unittest import mock
from cadfabric import cli, navguard

HOME = "http://127.0.0.1:8765/?t=secret"


class Addresses(unittest.TestCase):
    def test_what_belongs_in_the_browser(self):
        for uri in ("https://example.org/a", "http://example.org", "http://127.0.0.1:9000/x", "http://localhost:8765/", "https://127.0.0.1:8765/", "mailto:a@example.org", "tel:+84123"):
            self.assertTrue(navguard.outside(uri, HOME), uri)
        for uri in ("http://127.0.0.1:8765/", "http://127.0.0.1:8765/api/download?path=a.step", "blob:http://127.0.0.1:8765/ab", "about:blank", "data:text/plain,x",
                    "webkit-pdfjs-viewer://pdfjs/web/viewer.html", "file:///etc/passwd", "javascript:alert(1)"):
            self.assertFalse(navguard.outside(uri, HOME), uri)

    def test_the_only_page_the_window_may_show(self):
        for uri in (HOME, "http://127.0.0.1:8765/", "http://127.0.0.1:8765/?view=a", "about:blank"):
            self.assertTrue(navguard.is_app_page(uri, HOME), uri)
        for uri in ("http://127.0.0.1:8765/api/rawpdf?path=a.pdf", "http://127.0.0.1:8765/khac.html", "http://127.0.0.1:9000/", "https://example.org/", "file:///tmp/a"):
            self.assertFalse(navguard.is_app_page(uri, HOME), uri)


def gtk(uri, kind="nav", frame=None, gesture=True):
    done, opened = [], []
    action = NS(get_request=lambda: NS(get_uri=lambda: uri), get_frame_name=lambda: frame, is_user_gesture=lambda: gesture)
    decision = NS(get_navigation_action=lambda: action, ignore=lambda: done.append(1))
    took = navguard.gtk_policy(None, decision, kind, HOME, ("nav", "new"), opened.append)
    return took, bool(done), opened


class Linux(unittest.TestCase):
    def test_a_clicked_link_is_stopped_and_opened_outside(self):
        for kind, frame in (("nav", None), ("new", "other")):
            self.assertEqual(gtk("https://example.org/", kind, frame), (True, True, ["https://example.org/"]))

    def test_a_page_moving_on_its_own_is_stopped_only(self):
        self.assertEqual(gtk("https://example.org/", gesture=False), (True, True, []))

    def test_everything_else_is_left_alone(self):
        self.assertEqual(gtk("http://127.0.0.1:8765/api/download?path=a"), (False, False, []))
        self.assertEqual(gtk("https://example.org/", kind="response"), (False, False, []))      # not a navigation: no action to ask
        self.assertEqual(gtk("https://example.org/", "new", "_blank"), (False, False, []))      # pywebview already opens these


class Windows(unittest.TestCase):
    def start(self, uri, user=True):
        args, opened = NS(Uri=uri, Cancel=False, IsUserInitiated=user), []
        navguard.webview2_starting(args, HOME, opened.append)
        return args.Cancel, opened

    def test_the_window_does_not_leave_the_app(self):
        self.assertEqual(self.start("https://example.org/"), (True, ["https://example.org/"]))
        self.assertEqual(self.start("https://example.org/", False), (True, []))
        self.assertEqual(self.start(HOME), (False, []))


class Event(list):
    def __iadd__(self, f):
        self.append(f)
        return self


class Window(unittest.TestCase):
    def window(self, at=HOME):
        self.loaded, self.went, self.starting = Event(), [], Event()
        view = NS(NavigationStarting=self.starting)
        return NS(uid="x", events=NS(loaded=self.loaded), get_current_url=lambda: at, load_url=self.went.append, native=NS(browser=NS(webview=view)))

    def test_windows_is_guarded_once_and_before_the_page_leaves(self):
        opened = []
        with mock.patch.object(navguard.sys, "platform", "win32"):
            navguard.watch(self.window(), HOME, opened.append)
            self.loaded[0](); self.loaded[0]()
        self.assertEqual(len(self.starting), 1)
        args = NS(Uri="https://example.org/", Cancel=False, IsUserInitiated=True); self.starting[0](None, args)
        self.assertEqual((args.Cancel, opened, self.went), (True, ["https://example.org/"], []))

    def test_whatever_got_through_is_taken_back(self):
        for at, want in (("https://example.org/", [HOME]), ("http://127.0.0.1:8765/khac.html", [HOME]), ("http://127.0.0.1:8765/", []), (None, [])):
            with mock.patch.object(navguard.sys, "platform", "darwin"):
                navguard.watch(self.window(at), HOME, lambda u: None)
                self.loaded[0]()
            self.assertEqual(self.went, want, at)

    def test_a_toolkit_without_the_guard_still_gets_the_way_back(self):
        win = self.window("https://example.org/"); win.native = None
        with mock.patch.object(navguard.sys, "platform", "win32"), mock.patch("builtins.print"):
            navguard.watch(win, HOME, lambda u: None)
            self.loaded[0]()
        self.assertEqual(self.went, [HOME])

    def test_the_app_window_uses_it(self):
        self.assertIn("navguard.watch(win, url)", inspect.getsource(cli._desktop_window))


if __name__ == "__main__":
    unittest.main()
