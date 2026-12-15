"""Every way a flow step runs (the chat, the CLI, run_auto_studio, the dashboard) shows up in the dashboard the same way.

The dashboard's own runner (`dashboard.run_flow`) writes <rev>/flow/state.json and a run trace itself. The other paths call the same
engine functions directly; `recorded(step_id)` wraps those functions so such a call becomes a one-step run in the same history:
status "running" (with the pid, so a killed process is seen as lost), result or error, output fingerprints, AI calls and cost.

Inside a dashboard run (a trace with a current step) the wrapper does nothing: that run already records the step.
Recording never breaks the real work: any error while recording is swallowed and the step runs as before."""
import functools, os, time


class StepRecorder:
    def __init__(self, project_dir, rev, step_id, by=""):
        self.pd, self.rev, self.sid, self.by = project_dir, rev, step_id, by
        self.on, self.owned, self.tr, self.ctx = False, False, None, None

    def __enter__(self):
        try:
            self._start()
        except Exception:                                   # noqa: BLE001 - recording must never stop the step
            self.on = False
        return self

    def _start(self):
        from .. import trace as T
        from . import dashboard as D, engine as E
        cur = T.current()
        if cur is not None and getattr(cur, "step", None):   # a dashboard run (or an outer recorded step) owns this call
            return
        if not self.pd or not os.path.isdir(os.path.join(self.pd, "revisions")):
            return
        rev = self.rev or E.latest_and_next_rev(self.pd)[0]
        flow, src = D.load_flow(self.pd, D.ARCH())
        if not any(s.get("id") == self.sid for s in flow.get("steps") or []):
            return
        self.rev, self.rdir = rev, os.path.abspath(E.rev_dir(self.pd, rev))
        if not os.path.isfile(os.path.join(self.rdir, "design_spec.json")):
            return
        self.flow, self.sp = flow, os.path.join(self.rdir, "flow", "state.json")
        if cur is not None and getattr(cur, "run_id", "") and getattr(cur, "rdir", "") == self.rdir:
            self.tr, self.run_id = cur, cur.run_id               # an outer external run on the same revision: add this step to it
        else:
            self.run_id = D._new_run_id(self.rdir)
            self.tr = T.Trace(os.path.join(self.rdir, "flow", "runs", self.run_id, "events.jsonl"), budget={})
            self.tr.run_id, self.tr.rdir = self.run_id, self.rdir
            self.tr.emit("run_start", run_id=self.run_id, pid=os.getpid(), rev=rev, by=self.by or caller(), start=None, stop_after=None,
                         only=[self.sid], params={}, budget={}, flow_source=src, rerun_of="", origin=caller(),
                         steps=[{"id": s["id"], "enabled": s.get("enabled", True), "pause_before": bool(s.get("pause_before"))} for s in flow["steps"]])
            self.ctx = T.active(self.tr)
            self.ctx.__enter__()
            self.owned = True
        state = D._read_json(self.sp, {}) or {}
        state.setdefault("steps", {})
        if self.owned:
            state["run"] = {"id": self.run_id, "pid": os.getpid(), "started": D._now(), "from": self.sid, "to": self.sid,
                            "status": "running", "origin": caller()}
        self.started = D._now()
        state["steps"][self.sid] = {"status": "running", "started": self.started, "params": {}, "run_id": self.run_id, "origin": caller()}
        D._write_json(self.sp, state)
        self.t0 = time.time()
        self.tr.step = self.sid
        self.tr.emit("step_start", params={})
        self.on = True

    def __exit__(self, et, ev, tb):
        if self.on:
            try:
                self._end(ev)
            except Exception:                               # noqa: BLE001
                pass
        return False

    def _end(self, err):
        from .. import trace as T
        from . import dashboard as D
        sec = round(time.time() - self.t0, 1)
        state = D._read_json(self.sp, {}) or {}
        state.setdefault("steps", {})
        base = {"started": self.started, "ended": D._now(), "ended_ts": time.time(), "seconds": sec, "params": {},
                "run_id": self.run_id, "origin": caller()}
        step = next(s for s in self.flow["steps"] if s["id"] == self.sid)
        if err is not None:
            state["steps"][self.sid] = dict(base, status="error", error=str(err)[:1500])
            self.tr.emit("step_end", status="error", seconds=sec, error=str(err)[:1500],
                         budget_stop=isinstance(err, T.BudgetExceeded), usage=self.tr.step_totals.get(self.sid))
        else:
            state["steps"][self.sid] = dict(base, status="ok")
            fp = D._step_fingerprint(self.pd, self.rdir, self.rev, step)
            self.tr.emit("step_end", status="ok", seconds=sec, outputs=fp,
                         outputs_diff=T.diff_outputs(D._prev_fingerprint(self.rdir, self.sid, self.run_id), fp),
                         usage=self.tr.step_totals.get(self.sid))
        self.tr.step = None
        outcome = "error" if err is not None else "done"
        if self.owned:
            state.setdefault("run", {}).update({"ended": D._now(), "status": outcome, "ran": [] if err is not None else [self.sid]})
        D._write_json(self.sp, state)
        if self.owned:
            self.ctx.__exit__(None, None, None)
            self.tr.emit("run_end", outcome=outcome, ran=[] if err is not None else [self.sid], paused_before=None, totals=dict(self.tr.totals))
            D._write_json(os.path.join(self.rdir, "flow", "runs", self.run_id, "summary.json"), D._summarize(D._read_events(self.rdir, self.run_id)))
            D._prune_runs(self.rdir, int((self.flow.get("budget") or {}).get("keep_runs") or 100))


_ORIGIN = {"who": ""}


def caller() -> str:
    """Who started work outside the dashboard: set by the chat ("khung chat") or the CLI; empty = unknown."""
    return _ORIGIN["who"] or "ngoài bảng điều khiển"


def set_origin(who: str):
    _ORIGIN["who"] = str(who or "")[:80]


def recorded(step_id: str, default_rev: str = ""):
    """Decorator for an engine function f(project_dir, rev=..., ...) that implements flow step `step_id`."""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*a, **k):
            pd = a[0] if a else k.get("project_dir")
            rev = k.get("rev") if "rev" in k else (a[1] if len(a) > 1 else default_rev)
            with StepRecorder(pd, rev, step_id):
                return fn(*a, **k)
        return wrapper
    return deco
