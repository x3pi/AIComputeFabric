"""Files dragged into the app window on Linux. WebKitGTK tells the page only that "an address" is being dragged (type text/uri-list, no files),
and letting go would show the file in place of the app. So the window itself notes which files the desktop handed over (`noted`), and the page
may collect exactly those, once (`take`, then `get`). The page can never name a path itself."""
import mimetypes, os, secrets, stat, sys, threading, time, urllib.parse

from . import workspace as ws_mod

MAX_FILES = 8
KEEP = 600                                   # seconds a noted or taken file stays collectable


def _path(uri):
    u = urllib.parse.urlparse(str(uri).strip())
    if u.scheme != "file" or u.netloc not in ("", "localhost"):
        return ""
    return urllib.parse.unquote(u.path)


class Drops:
    def __init__(self):
        self._lock = threading.Lock()
        self._noted = (0.0, [])
        self._ready = {}                     # id -> (time, path)

    def noted(self, uris):
        """The window reports what is being dragged over it; every report replaces the one before (a dragged web address leaves nothing)."""
        paths = [p for p in (_path(u) for u in list(uris or ())[:50]) if p]
        with self._lock:
            self._noted = (time.time(), paths)

    def take(self):
        """The page saw the drop -> {files: [{id, name, size, type}], skipped: [{name, why}]}."""
        with self._lock:
            when, paths = self._noted
            self._noted = (0.0, [])
        out, skipped = [], []
        if time.time() - when > KEEP:
            paths = []
        for p in paths:
            name = os.path.basename(p.rstrip("/")) or p
            try:
                st = os.stat(p)
            except OSError:
                skipped.append({"name": name, "why": "không đọc được tệp"}); continue
            why = ("là thư mục: hãy thả từng tệp, hoặc chọn nó làm thư mục dự án" if stat.S_ISDIR(st.st_mode) else
                   "không phải tệp thường" if not stat.S_ISREG(st.st_mode) else
                   "tên tệp thuộc loại bí mật (khoá, mật khẩu): app cố ý không mở" if ws_mod._denied([name]) else
                   "lớn hơn %d MB" % (ws_mod.MAX_DROP_BYTES // 1_000_000) if st.st_size > ws_mod.MAX_DROP_BYTES else
                   "tối đa %d tệp mỗi lần thả" % MAX_FILES if len(out) >= MAX_FILES else "")
            if why:
                skipped.append({"name": name, "why": why}); continue
            i = secrets.token_urlsafe(12)
            with self._lock:
                self._ready[i] = (time.time(), p)
            out.append({"id": i, "name": name, "size": st.st_size, "type": mimetypes.guess_type(name)[0] or "application/octet-stream"})
        return {"files": out, "skipped": skipped}

    def get(self, i):
        """-> the bytes of a taken file, once; None when the id is unknown, used, old, or the file changed into something unreadable."""
        with self._lock:
            when, path = self._ready.pop(i, (0.0, ""))
        if not path or time.time() - when > KEEP:
            return None
        try:
            with open(path, "rb") as f:
                data = f.read(ws_mod.MAX_DROP_BYTES + 1)
        except OSError:
            return None
        return data if len(data) <= ws_mod.MAX_DROP_BYTES else None


def watch(win, report):
    """Linux/GTK window only: call report(uris) with the files the desktop hands to this pywebview window while they are dragged over it."""
    if not sys.platform.startswith("linux"):
        return
    done = []

    def received(widget, context, x, y, data, info, when):
        uris = list(data.get_uris() or [])
        if uris:
            report(uris)
        return False                                          # WebKit goes on with its own handling

    def connect():
        try:
            from webview.platforms import gtk
            view = gtk.BrowserView.instances.get(win.uid)
            if view is not None and not done:
                view.webview.connect("drag-data-received", received); done.append(True)
        except Exception as e:                                # noqa: BLE001 - another toolkit: dropping then works only in the browser
            print("drag and drop unavailable (%s)" % type(e).__name__, flush=True)
        return False

    def loaded(*_):
        try:
            from gi.repository import GLib
        except Exception:                                     # noqa: BLE001
            return
        GLib.idle_add(connect)

    win.events.loaded += loaded
