"""Dual-lane (`fast` + `heavy`) isolated `aa_rpc_worker` subprocess pool."""
from __future__ import annotations

import collections
import json
import os
import queue
import subprocess
import sys
import threading
import time
from typing import Any, Callable

INTERACTIVE_CMDS = frozenset({
    "create_project",
    "ui_upsert_project",
    "ui_run_stage",
    "floorplan_sync",
    "bim_params",
    "sync_all_stages",
    "consult_2d_concept",
    "import_dxf_floorplan",
    "import_2d_drawing_to_bim",
    "apply_project_pricebook",
    "interior_rerender_shot",
    "render_blueprint_archviz",
})

BATCH_GPU_CMDS = frozenset({
    "run_step",
    "clash_check",
    "clash_resolve",
    "package_zip",
    "gauntlet_run_full_pipeline",
    "gauntlet_run_photoreal_pass",
    "gauntlet_build_blueprint_4panel",
    "audit_references",
    "audit_construction_readiness",
    "autofix_handover_blockers",
    "sovereign_targeted_refine",
    "export_showcase_video",
    "export_3d_turntable_video",
    "dossier_build_all",
    "dossier_run_parallel_agents",
    "dossier_grade_quality",
    "dossier_run_sovereign_studio",
    "dossier_targeted_refine",
    "dossier_visual_audit",
    "run_pipeline_qa_loop",
})

HEAVY_CMDS = INTERACTIVE_CMDS | BATCH_GPU_CMDS


class QueueFullError(RuntimeError):
    """Raised when the bounded task queue reaches capacity."""


class RpcTimeoutError(TimeoutError):
    """Raised when an RPC task exceeds its timeout."""


class _WorkerProcess:
    """Single isolated `aa_rpc_worker` subprocess handling one request at a time."""

    def __init__(self, kind: str, worker_id: str, python_exe: str, backend_dir: str, src_path: str):
        self.kind = kind
        self.worker_id = worker_id
        self.closed = False
        self._seq = 1
        self._lines: queue.Queue[dict[str, Any] | None] = queue.Queue()

        env = dict(os.environ)
        existing_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = f"{src_path}{os.pathsep}{existing_pp}" if existing_pp else src_path
        env["PYTHONUNBUFFERED"] = "1"
        env["CF_RPC_WORKER_KIND"] = kind

        self.proc = subprocess.Popen(
            [python_exe, "-m", "ai_architect_backend.arch.aa_rpc_worker"],
            cwd=backend_dir,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )

        self._stdout_thread = threading.Thread(target=self._read_stdout, daemon=True)
        self._stderr_thread = threading.Thread(target=self._drain_stderr, daemon=True)
        self._stdout_thread.start()
        self._stderr_thread.start()

    def _read_stdout(self) -> None:
        assert self.proc.stdout is not None
        try:
            for raw in self.proc.stdout:
                line = raw.strip()
                if not line:
                    continue
                try:
                    self._lines.put(json.loads(line))
                except ValueError:
                    continue
        finally:
            self._lines.put(None)

    def _drain_stderr(self) -> None:
        if self.proc.stderr is None:
            return
        try:
            for _ in self.proc.stderr:
                pass
        except OSError:
            pass

    def is_alive(self) -> bool:
        return (not self.closed) and (self.proc.poll() is None)

    def call(
        self,
        cmd: str,
        args: dict[str, Any],
        *,
        timeout_s: float = 120.0,
        on_progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> Any:
        if not self.is_alive() or self.proc.stdin is None:
            raise RuntimeError(f"Worker {self.worker_id} is not running")

        # Drain any stale queue items before issuing a new request
        while not self._lines.empty():
            try:
                if self._lines.get_nowait() is None:
                    raise RuntimeError(f"Worker {self.worker_id} closed stdout")
            except queue.Empty:
                break

        req_id = self._seq
        self._seq += 1
        payload = json.dumps({"id": req_id, "cmd": cmd, "args": args}, ensure_ascii=False) + "\n"
        try:
            self.proc.stdin.write(payload)
            self.proc.stdin.flush()
        except OSError as exc:
            self.close()
            raise RuntimeError(f"Worker {self.worker_id} write failed: {exc}") from exc

        deadline = time.monotonic() + max(0.5, float(timeout_s))
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self.close()
                raise RpcTimeoutError(f"AI Architect {self.kind} RPC timeout ({cmd}, {timeout_s:.1f}s)")
            try:
                msg = self._lines.get(timeout=remaining)
            except queue.Empty as exc:
                self.close()
                raise RpcTimeoutError(f"AI Architect {self.kind} RPC timeout ({cmd}, {timeout_s:.1f}s)") from exc

            if msg is None:
                self.close()
                raise RuntimeError(f"AI Architect {self.kind} worker exited unexpectedly (rc={self.proc.poll()})")

            if msg.get("event") == "progress":
                if on_progress is not None:
                    on_progress({
                        "event": "progress",
                        "step": str(msg.get("step") or ""),
                        "percent": int(msg.get("percent") or 0),
                        "message": str(msg.get("message") or ""),
                    })
                continue

            if msg.get("id") != req_id:
                continue

            if msg.get("ok"):
                return msg.get("result")
            raise RuntimeError(str(msg.get("error") or f"AI Architect {self.kind} RPC error"))

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
        except OSError:
            pass
        if self.proc.poll() is None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=2.0)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    self.proc.kill()
                    self.proc.wait(timeout=1.0)
                except (OSError, subprocess.TimeoutExpired):
                    pass
        for pipe in (self.proc.stdout, self.proc.stderr):
            try:
                if pipe:
                    pipe.close()
            except OSError:
                pass


class _LanePool:
    """Bounded FIFO queue + lazy subprocess pool for a single lane ('fast' or 'heavy')."""

    def __init__(
        self,
        kind: str,
        pool_size: int,
        max_queue_size: int,
        python_exe: str,
        backend_dir: str,
        src_path: str,
    ):
        self.kind = kind
        self.pool_size = max(1, int(pool_size))
        self.max_queue_size = max(1, int(max_queue_size))
        self.python_exe = python_exe
        self.backend_dir = backend_dir
        self.src_path = src_path

        self._cond = threading.Condition()
        self._idle: collections.deque[_WorkerProcess] = collections.deque()
        self._workers: set[_WorkerProcess] = set()
        self._creating = 0
        self._busy = 0
        self._queued = 0
        self._completed = 0
        self._failed = 0
        self._worker_seq = 0
        self._shutting_down = False
        self._waiters: collections.deque[int] = collections.deque()
        self._wait_seq = 0

    def _acquire_worker(
        self,
        queue_timeout_s: float,
        on_progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> _WorkerProcess:
        deadline = time.monotonic() + max(1.0, float(queue_timeout_s))
        wait_ticket: int | None = None
        enqueued = False

        with self._cond:
            while True:
                if self._shutting_down:
                    raise RuntimeError(f"Lane {self.kind} is shutting down")

                # Reclaim any idle dead workers first
                while self._idle:
                    cand = self._idle.popleft()
                    if cand.is_alive():
                        # If queued waiters exist ahead of us, wait our turn fairly
                        if wait_ticket is not None and self._waiters and self._waiters[0] != wait_ticket:
                            self._idle.appendleft(cand)
                            break
                        if wait_ticket is not None and self._waiters and self._waiters[0] == wait_ticket:
                            self._waiters.popleft()
                            wait_ticket = None
                        self._busy += 1
                        return cand
                    self._workers.discard(cand)
                    cand.close()

                # Spawn lazily if capacity permits and no earlier waiter is queued ahead
                head_ok = wait_ticket is None or (self._waiters and self._waiters[0] == wait_ticket)
                if head_ok and (len(self._workers) + self._creating) < self.pool_size:
                    if wait_ticket is not None and self._waiters and self._waiters[0] == wait_ticket:
                        self._waiters.popleft()
                        wait_ticket = None
                    self._creating += 1
                    self._worker_seq += 1
                    wid = f"{self.kind}-{self._worker_seq}"
                    spawn_now = True
                    break

                spawn_now = False
                if not enqueued:
                    if self._queued >= self.max_queue_size:
                        raise QueueFullError(
                            f"Hàng đợi {self.kind} đang đầy ({self._queued}/{self.max_queue_size}). Vui lòng thử lại sau."
                        )
                    self._wait_seq += 1
                    wait_ticket = self._wait_seq
                    self._waiters.append(wait_ticket)
                    self._queued += 1
                    enqueued = True
                    pos = self._queued
                    if on_progress is not None:
                        on_progress({
                            "event": "progress",
                            "step": "queued",
                            "percent": 2,
                            "message": f"Đang xếp hàng chờ worker {self.kind} (vị trí #{pos})...",
                        })

                rem = deadline - time.monotonic()
                if rem <= 0:
                    if wait_ticket is not None and wait_ticket in self._waiters:
                        self._waiters.remove(wait_ticket)
                    self._queued = max(0, self._queued - 1)
                    raise RpcTimeoutError(f"Queue wait timeout on lane {self.kind}")
                self._cond.wait(timeout=min(rem, 0.5))

            if enqueued:
                self._queued = max(0, self._queued - 1)

        if spawn_now:
            try:
                worker = _WorkerProcess(
                    self.kind, wid, self.python_exe, self.backend_dir, self.src_path
                )
            except Exception:
                with self._cond:
                    self._creating = max(0, self._creating - 1)
                    self._cond.notify_all()
                raise
            with self._cond:
                self._creating = max(0, self._creating - 1)
                if self._shutting_down:
                    worker.close()
                    self._cond.notify_all()
                    raise RuntimeError(f"Lane {self.kind} is shutting down")
                self._workers.add(worker)
                self._busy += 1
            return worker

        raise RuntimeError("Unreachable acquire state")

    def execute(
        self,
        cmd: str,
        args: dict[str, Any],
        *,
        timeout_s: float = 120.0,
        queue_timeout_s: float = 300.0,
        on_progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> Any:
        worker = self._acquire_worker(queue_timeout_s, on_progress=on_progress)
        ok = False
        try:
            res = worker.call(cmd, args, timeout_s=timeout_s, on_progress=on_progress)
            ok = True
            return res
        finally:
            with self._cond:
                self._busy = max(0, self._busy - 1)
                if ok:
                    self._completed += 1
                else:
                    self._failed += 1
                if ok and (not self._shutting_down) and worker.is_alive():
                    self._idle.append(worker)
                else:
                    self._workers.discard(worker)
                    worker.close()
                self._cond.notify_all()

    def stats(self) -> dict[str, int]:
        with self._cond:
            alive = sum(1 for w in self._workers if w.is_alive())
            return {
                "poolSize": self.pool_size,
                "activeWorkers": alive,
                "busyWorkers": self._busy,
                "queued": self._queued,
                "completed": self._completed,
                "failed": self._failed,
            }

    def restart_workers(self) -> int:
        with self._cond:
            workers = list(self._workers)
            self._idle.clear()
            self._workers.clear()
            self._cond.notify_all()
        closed = 0
        for w in workers:
            if w.is_alive():
                closed += 1
            w.close()
        return closed

    def shutdown(self) -> None:
        with self._cond:
            self._shutting_down = True
            workers = list(self._workers)
            self._idle.clear()
            self._workers.clear()
            self._cond.notify_all()
        for w in workers:
            w.close()


class SubprocessWorkerPool:
    """Three-lane (`fast` + `interactive` + `heavy` batch/GPU) isolated worker pool serving JSON-RPC commands."""

    def __init__(
        self,
        *,
        fast_workers: int = 2,
        interactive_workers: int = 2,
        heavy_workers: int = 2,
        max_queue_size: int = 64,
        python_exe: str | None = None,
        backend_dir: str | None = None,
    ):
        src_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        resolved_backend_dir = os.path.abspath(backend_dir or os.path.dirname(src_path))
        resolved_python = python_exe or sys.executable

        self.fast = _LanePool("fast", fast_workers, max_queue_size, resolved_python, resolved_backend_dir, src_path)
        self.interactive = _LanePool("interactive", interactive_workers, max_queue_size, resolved_python, resolved_backend_dir, src_path)
        self.heavy = _LanePool("heavy", heavy_workers, max_queue_size, resolved_python, resolved_backend_dir, src_path)

    def lane_for(self, cmd: str) -> _LanePool:
        if cmd in INTERACTIVE_CMDS:
            return self.interactive
        if cmd in BATCH_GPU_CMDS or cmd in HEAVY_CMDS:
            return self.heavy
        return self.fast

    def call(
        self,
        cmd: str,
        args: dict[str, Any] | None = None,
        *,
        timeout_s: float = 120.0,
        on_progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> Any:
        if not cmd:
            raise ValueError("Missing required field: cmd")
        lane = self.lane_for(cmd)
        return lane.execute(cmd, args or {}, timeout_s=timeout_s, on_progress=on_progress)

    def stats(self) -> dict[str, Any]:
        return {
            "fast": self.fast.stats(),
            "interactive": self.interactive.stats(),
            "heavy": self.heavy.stats(),
        }

    def restart_workers(self) -> int:
        return self.fast.restart_workers() + self.interactive.restart_workers() + self.heavy.restart_workers()

    def shutdown(self) -> None:
        self.fast.shutdown()
        self.interactive.shutdown()
        self.heavy.shutdown()
