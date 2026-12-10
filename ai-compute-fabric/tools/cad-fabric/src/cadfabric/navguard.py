"""The app window shows the app and nothing else. It has no address bar and no Back button, so a link that would replace the page (in a PDF,
for example) is stopped there and opened in the person's own browser or mail program instead."""
import sys, threading, urllib.parse, webbrowser


def outside(uri, home):
    """Does this address belong in the person's browser or mail program?"""
    u, h = urllib.parse.urlsplit(str(uri)), urllib.parse.urlsplit(str(home))
    if u.scheme in ("mailto", "tel"):
        return True
    return u.scheme in ("http", "https") and (u.scheme, u.netloc) != (h.scheme, h.netloc)


def is_app_page(uri, home, paths=("", "/")):
    """May the window itself show this address? Only the app's own page(s): `paths` (the main window: "/" only)."""
    u, h = urllib.parse.urlsplit(str(uri)), urllib.parse.urlsplit(str(home))
    return str(uri) == "about:blank" or (u.scheme, u.netloc) == (h.scheme, h.netloc) and u.path in paths


def _open_outside(uri):
    threading.Thread(target=webbrowser.open, args=(uri, 2, True), daemon=True).start()


def gtk_policy(view, decision, kind, home, kinds, opener):
    """WebKitGTK `decide-policy` -> True when the navigation was taken over. `kinds`: the two decision types that are navigations."""
    if kind not in kinds:
        return False
    action = decision.get_navigation_action()
    uri = action.get_request().get_uri()
    if not outside(uri, home) or action.get_frame_name() == "_blank":      # `_blank`: pywebview opens it in the browser itself
        return False
    decision.ignore()
    if action.is_user_gesture():                                           # a page moving on its own is stopped, nothing is opened
        opener(uri)
    return True


def webview2_starting(args, home, opener):
    """WebView2 `NavigationStarting` (the window's own page, not its frames)."""
    uri = str(args.Uri)
    if outside(uri, home):
        args.Cancel = True
        if args.IsUserInitiated:
            opener(uri)


def watch(win, home, opener=_open_outside, paths=("", "/")):
    """Guard a pywebview window that shows the app at `home` (a second window, e.g. the dashboard, passes its own `paths`)."""
    done = []

    def gtk_connect():
        try:
            from webview.platforms import gtk
            view = gtk.BrowserView.instances.get(win.uid)
            if view is not None and not done:
                types = gtk.webkit.PolicyDecisionType
                kinds = (types.NAVIGATION_ACTION, types.NEW_WINDOW_ACTION)
                view.webview.connect("decide-policy", lambda v, d, k: gtk_policy(v, d, k, home, kinds, opener)); done.append(True)
        except Exception as e:                                # noqa: BLE001 - another toolkit: the check after each load still applies
            print("link guard unavailable (%s)" % type(e).__name__, flush=True)
        return False

    def connect():
        if done:
            return
        if sys.platform.startswith("linux"):
            from gi.repository import GLib
            GLib.idle_add(gtk_connect)
        elif sys.platform.startswith("win"):
            win.native.browser.webview.NavigationStarting += lambda sender, args: webview2_starting(args, home, opener)
            done.append(True)

    def loaded(*_):
        try:
            connect()
        except Exception as e:                                # noqa: BLE001
            print("link guard unavailable (%s)" % type(e).__name__, flush=True)
        try:                                                  # whatever got through: the window goes back to the app
            now = win.get_current_url()
            if now and not is_app_page(now, home, paths):
                win.load_url(home)
        except Exception:                                     # noqa: BLE001 - the window is closing
            pass

    win.events.loaded += loaded
