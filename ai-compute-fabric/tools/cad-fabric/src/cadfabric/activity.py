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
        self.model, self.usage = "", None

    def add_usage(self, model="", usage=None):
        """The caller learned the model and token usage of this call: it goes into the run trace (trace.py)."""
        if model:
            self.model = str(model)
        if isinstance(usage, dict) and usage:
            from .trace import norm_usage
            u, prev = norm_usage(usage), self.usage or {"input": 0, "output": 0, "usd": 0.0, "estimated": False}
            self.usage = {"input": prev["input"] + u["input"], "output": prev["output"] + u["output"],
                          "usd": prev["usd"] + u["usd"], "estimated": prev["estimated"] or u["estimated"]}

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
    from . import trace
    tr = trace.current()
    if tr is not None and kind in ("model", "cli"):
        tr.before_call(who, kind)                      # budget guard: may raise trace.BudgetExceeded
    c, i = Call(who, kind, limit), next(_ids)
    with _lock:
        _calls[i] = c
    _local.call = c
    err = ""
    try:
        yield c
    except BaseException as e:
        err = "%s: %s" % (type(e).__name__, str(e)[:300])
        raise
    finally:
        _local.call = None
        with _lock:
            _calls.pop(i, None)
        if tr is not None and kind in ("model", "cli"):
            try:
                tr.after_call(who, kind, time.time() - c.start, c.model, c.usage, err)
            except OSError:
                pass


def snapshot():
    """-> oldest first: [{who, kind, state, sec, quiet, written, thought, tail, note, limit}]."""
    now = time.time()
    with _lock:
        return [{"who": c.who, "kind": c.kind, "state": c.state, "sec": int(now - c.start), "quiet": int(now - c.last), "written": c.written,
                 "thought": c.thought, "tail": " ".join(c.tail.split()), "note": c.note, "limit": c.limit} for _, c in sorted(_calls.items())]
