"""What is running right now (a model call, an outside advisor, Blender, Docker), so that the user can tell "working" from "stuck".
One process serves one window, so one registry is enough. A call made inside another one on the same thread is part of it, not a second entry."""
import contextlib, itertools, threading, time

TAIL = 160                      # characters of the newest answer text shown to the user
_lock = threading.Lock()
_calls = {}
_ids = itertools.count(1)
_local = threading.local()


class Call:
    """kind: 'model' (answers in pieces, so silence means something), 'cli' (an outside program that says nothing until it is done), 'tool' (Blender, Docker)."""

    def __init__(self, who, kind, limit):
        now = time.time()
        self.who, self.kind, self.limit = who, kind, limit
        self.start = self.last = now
        self.state = "wait" if kind == "model" else "run"
        self.written = self.thought = 0
        self.tail = self.note = ""

    def data(self, text="", thinking=""):
        """A piece of the answer arrived (empty strings: only a sign of life)."""
        with _lock:
            self.last = time.time()
            if thinking:
                self.thought += len(thinking); self.state, self.note = "think", ""
                self.tail = (self.tail + thinking)[-TAIL:] if not self.written else self.tail
            if text:
                if not self.written:
                    self.tail = ""
                self.written += len(text); self.state, self.note = "write", ""
                self.tail = (self.tail + text)[-TAIL:]

    def retry(self, why):
        """The call failed in a way that is tried again: say so, and start the next attempt from nothing."""
        with _lock:
            self.last = time.time()
            self.state, self.note, self.written, self.thought, self.tail = "retry", why, 0, 0, ""

    def step(self, note, text=""):
        """An outside program reported what it is doing."""
        with _lock:
            self.last = time.time()
            self.note = note or self.note
            if text:
                self.tail = text[-TAIL:]

    def waiting(self):
        with _lock:
            self.last = time.time(); self.state = "wait"


@contextlib.contextmanager
def track(who, kind="model", limit=0):
    outer = getattr(_local, "call", None)
    if outer is not None:
        yield outer
        return
    c, i = Call(who, kind, limit), next(_ids)
    with _lock:
        _calls[i] = c
    _local.call = c
    try:
        yield c
    finally:
        _local.call = None
        with _lock:
            _calls.pop(i, None)


def snapshot():
    """-> oldest first: [{who, kind, state, sec, quiet, written, thought, tail, note, limit}]."""
    now = time.time()
    with _lock:
        return [{"who": c.who, "kind": c.kind, "state": c.state, "sec": int(now - c.start), "quiet": int(now - c.last), "written": c.written,
                 "thought": c.thought, "tail": " ".join(c.tail.split()), "note": c.note, "limit": c.limit} for _, c in sorted(_calls.items())]
