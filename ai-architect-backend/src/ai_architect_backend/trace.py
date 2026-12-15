"""Run trace: ideas borrowed from Google ADK, without the dependency.

- Events (ADK `Event` stream): every flow run appends one JSON line per thing that happened (run/step start and end,
  each model or outside-advisor call with who, model, tokens, USD, seconds, error; log lines; pauses; budget stops).
- Callbacks (ADK before_model / after_model): `activity.track`, the one place every model call already passes,
  calls `before_call` (may refuse: budget guard) and `after_call` (records usage). Code that calls a model does
  nothing new beyond telling its tracker the usage (`Call.add_usage`).
- Artifacts with versions (ADK ArtifactService): a step's outputs are fingerprinted (size + sha256) when it ends, so
  a run shows which files it really changed compared with the previous run of that step.

The active trace lives in a context variable: a model call made by another window's chat in the same process is not
counted against this run. Threads started inside a step must use `in_context(fn)` to stay in the run.
"""
import contextlib
import contextvars
import datetime
import hashlib
import json
import os
import threading
import time

_cur = contextvars.ContextVar("cadfabric_trace", default=None)


class BudgetExceeded(RuntimeError):
    """A run's budget (USD or number of model calls) is used up: the next call is refused."""


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def norm_usage(u: dict) -> dict:
    """OpenAI {prompt_tokens, completion_tokens} or cadfabric {input, output, usd} -> {input, output, usd, estimated}."""
    u = u if isinstance(u, dict) else {}
    tin = u.get("input", u.get("prompt_tokens", u.get("input_tokens", 0)))
    tout = u.get("output", u.get("completion_tokens", u.get("output_tokens", 0)))
    try:
        return {"input": int(tin or 0), "output": int(tout or 0), "usd": float(u.get("usd") or 0.0), "estimated": bool(u.get("estimated"))}
    except (TypeError, ValueError):
        return {"input": 0, "output": 0, "usd": 0.0, "estimated": True}


class Trace:
    def __init__(self, path: str, budget: dict = None):
        self.path = path
        self.budget = {k: v for k, v in (budget or {}).items() if v not in (None, "", 0)}
        self.lock = threading.Lock()
        self.seq = 0
        self.step = None
        self.totals = {"calls": 0, "input": 0, "output": 0, "usd": 0.0, "errors": 0, "refused": 0}
        self.step_totals = {}
        os.makedirs(os.path.dirname(path), exist_ok=True)

    # ---------------------------------------------------------------- events
    def emit(self, type_: str, **data) -> dict:
        with self.lock:
            self.seq += 1
            ev = {"seq": self.seq, "t": _now(), "ts": round(time.time(), 3), "type": type_}
            if self.step and "step" not in data:
                ev["step"] = self.step
            ev.update(data)
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(ev, ensure_ascii=False, default=str) + "\n")
            return ev

    # ---------------------------------------------------------------- callbacks
    def before_call(self, who: str, kind: str):
        """Refuse a model call once the budget is spent (ADK before_model_callback returning a response)."""
        mu, mc = self.budget.get("max_usd"), self.budget.get("max_model_calls")
        why = ""
        with self.lock:
            if mu is not None and self.totals["usd"] >= float(mu):
                why = "đã tiêu %.2f USD ≥ trần %.2f USD của lần chạy" % (self.totals["usd"], float(mu))
            elif mc is not None and self.totals["calls"] >= int(mc):
                why = "đã gọi AI %d lần ≥ trần %d lần của lần chạy" % (self.totals["calls"], int(mc))
            if why:
                self.totals["refused"] += 1
        if why:
            self.emit("budget_stop", who=who, kind=kind, reason=why)
            raise BudgetExceeded("Vượt ngân sách lần chạy: " + why + " (sửa ở /studio → Luồng xử lý → Ngân sách)")

    def after_call(self, who: str, kind: str, seconds: float, model: str = "", usage: dict = None, error: str = ""):
        u = norm_usage(usage)
        with self.lock:
            for tot in (self.totals, self.step_totals.setdefault(self.step or "-", {"calls": 0, "input": 0, "output": 0, "usd": 0.0, "errors": 0})):
                tot["calls"] += 1
                tot["input"] += u["input"]
                tot["output"] += u["output"]
                tot["usd"] = round(tot["usd"] + u["usd"], 6)
                tot["errors"] += 1 if error else 0
        self.emit("model_call", who=who, kind=kind, model=model or "", seconds=round(seconds, 2), input=u["input"], output=u["output"],
                  usd=round(u["usd"], 6), usage_known=bool(usage), estimated=u["estimated"], error=(error or "")[:400])


def current():
    return _cur.get()


def emit(type_: str, **data):
    t = _cur.get()
    return t.emit(type_, **data) if t else None


@contextlib.contextmanager
def active(trace: Trace):
    tok = _cur.set(trace)
    try:
        yield trace
    finally:
        _cur.reset(tok)


def in_context(fn):
    """Wrap a function so a thread running it still reports to the current run."""
    ctx = contextvars.copy_context()
    return lambda *a, **k: ctx.run(fn, *a, **k)


# ---------------------------------------------------------------- artifact fingerprints
def fingerprint(path: str, max_files: int = 400, max_hash_mb: int = 256) -> list:
    """-> [{path, size, mtime, sha256}] for a file or every file of a folder (not recursive into huge trees)."""
    files = []
    if os.path.isdir(path):
        for root, _dirs, names in os.walk(path):
            for n in sorted(names):
                files.append(os.path.join(root, n))
                if len(files) >= max_files:
                    break
            if len(files) >= max_files:
                break
    elif os.path.isfile(path):
        files = [path]
    out = []
    for f in files:
        try:
            st = os.stat(f)
            h = ""
            if st.st_size <= max_hash_mb * 1024 * 1024:
                d = hashlib.sha256()
                with open(f, "rb") as fh:
                    for chunk in iter(lambda: fh.read(1 << 20), b""):
                        d.update(chunk)
                h = d.hexdigest()
            out.append({"path": f, "size": st.st_size, "mtime": round(st.st_mtime, 3), "sha256": h})
        except OSError:
            continue
    return out


def diff_outputs(prev: list, cur: list) -> dict:
    """Compare two fingerprints of the same step -> {changed, added, removed, same} (file paths)."""
    p = {x["path"]: x.get("sha256") or (x.get("size"), x.get("mtime")) for x in prev or []}
    c = {x["path"]: x.get("sha256") or (x.get("size"), x.get("mtime")) for x in cur or []}
    return {"changed": sorted(k for k in c if k in p and p[k] != c[k]), "added": sorted(k for k in c if k not in p),
            "removed": sorted(k for k in p if k not in c), "same": sum(1 for k in c if k in p and p[k] == c[k])}
