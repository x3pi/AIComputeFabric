"""Standalone multi-worker HTTP + NDJSON streaming service for AI Architect Backend."""
from __future__ import annotations

import argparse
import collections
import hmac
import json
import os
import queue
import signal
import subprocess
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlparse

from . import __version__, admin_store, admin_telemetry, admin_ui, model_registry

HEAVY_CMDS = frozenset({
    "create_project",
    "ui_upsert_project",
    "floorplan_sync",
    "bim_params",
    "run_step",
    "sync_all_stages",
    "clash_check",
    "clash_resolve",
    "interior_rerender",
    "blender_render",
    "render_blueprint_archviz",
    "package_zip",
    "ai_intake_vision",
    "ui_run_stage",
    "gauntlet_run_full_pipeline",
    "gauntlet_render_6cam",
    "audit_references",
    "consult_2d_concept",
    "audit_construction_readiness",
    "autofix_handover_blockers",
    "sovereign_targeted_refine",
    "export_showcase_video",
    "export_3d_turntable_video",
    "apply_project_pricebook",
})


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
    """Dual-lane (`fast` + `heavy`) isolated worker pool serving JSON-RPC commands."""

    def __init__(
        self,
        *,
        fast_workers: int = 2,
        heavy_workers: int = 2,
        max_queue_size: int = 64,
        python_exe: str | None = None,
        backend_dir: str | None = None,
    ):
        src_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        resolved_backend_dir = os.path.abspath(backend_dir or os.path.dirname(src_path))
        resolved_python = python_exe or sys.executable

        self.fast = _LanePool("fast", fast_workers, max_queue_size, resolved_python, resolved_backend_dir, src_path)
        self.heavy = _LanePool("heavy", heavy_workers, max_queue_size, resolved_python, resolved_backend_dir, src_path)

    def lane_for(self, cmd: str) -> _LanePool:
        return self.heavy if cmd in HEAVY_CMDS else self.fast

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
            "heavy": self.heavy.stats(),
        }

    def restart_workers(self) -> int:
        return self.fast.restart_workers() + self.heavy.restart_workers()

    def shutdown(self) -> None:
        self.fast.shutdown()
        self.heavy.shutdown()


def make_http_server(
    host: str = "127.0.0.1",
    port: int = 8100,
    *,
    fast_workers: int = 2,
    heavy_workers: int = 2,
    max_queue_size: int = 64,
    auth_token: str = "",
) -> tuple[ThreadingHTTPServer, SubprocessWorkerPool]:
    """Create configured `ThreadingHTTPServer` bound to a `SubprocessWorkerPool`."""
    pool = SubprocessWorkerPool(
        fast_workers=fast_workers,
        heavy_workers=heavy_workers,
        max_queue_size=max_queue_size,
    )
    token = str(auth_token or "").strip()
    admin_token = str(os.environ.get("AI_ARCHITECT_ADMIN_TOKEN") or token or "").strip()

    class _Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            if os.environ.get("AI_ARCHITECT_HTTP_LOG", "1") != "0":
                sys.stderr.write(f"[ai-architect-http] {self.address_string()} - {format % args}\n")

        def _send_json(self, status: int, data: dict[str, Any]) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_html(self, status: int, html_text: str) -> None:
            body = html_text.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _check_admin_auth(self, *, allow_html_shell: bool = False) -> bool:
            if admin_token:
                if allow_html_shell:
                    return True
                hdr = str(self.headers.get("Authorization") or "").strip()
                xtok = str(self.headers.get("X-Admin-Token") or "").strip()
                if (
                    hmac.compare_digest(hdr.encode("utf-8"), f"Bearer {admin_token}".encode("utf-8"))
                    or hmac.compare_digest(xtok.encode("utf-8"), admin_token.encode("utf-8"))
                ):
                    return True
                self._send_json(401, {"ok": False, "error": "Unauthorized"})
                return False
            client_ip = str(self.client_address[0] or "")
            if client_ip in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
                return True
            self._send_json(403, {"ok": False, "error": "Admin dashboard chỉ mở cho localhost khi chưa đặt token."})
            return False

        def _check_auth(self) -> bool:
            if not token:
                return True
            hdr = str(self.headers.get("Authorization") or "").strip()
            if hmac.compare_digest(hdr.encode("utf-8"), f"Bearer {token}".encode("utf-8")):
                return True
            self._send_json(401, {"ok": False, "error": "Unauthorized"})
            return False

        def _read_json_body(self) -> dict[str, Any]:
            raw_len = self.headers.get("Content-Length") or "0"
            try:
                length = max(0, int(raw_len))
            except ValueError:
                raise ValueError("Invalid Content-Length header")
            if length > 20 * 1024 * 1024:
                raise ValueError("Request body too large (>20MB)")
            raw = self.rfile.read(length) if length > 0 else b"{}"
            obj = json.loads(raw.decode("utf-8"))
            if not isinstance(obj, dict):
                raise ValueError("JSON body must be an object")
            return obj

        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if path == "/favicon.ico":
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if path == "/":
                self.send_response(302)
                self.send_header("Location", "/admin")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if path == "/admin":
                if not self._check_admin_auth(allow_html_shell=True):
                    return
                self._send_html(200, admin_ui.render_admin_html())
                return
            if path == "/admin/api/overview":
                if not self._check_admin_auth():
                    return
                try:
                    data = model_registry.get_admin_overview()
                    data["workers"] = {"mode": "http-backend", **pool.stats()}
                    data["adminAuthMode"] = "token" if admin_token else "loopback"
                    self._send_json(200, data)
                except Exception as exc:  # noqa: BLE001
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return
            if path == "/admin/api/users":
                if not self._check_admin_auth():
                    return
                try:
                    qs = parse_qs(urlparse(self.path).query)
                    search = str((qs.get("q") or [""])[0] or "")
                    self._send_json(200, admin_store.get_users_overview(search))
                except Exception as exc:  # noqa: BLE001
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return
            if path == "/admin/api/trash":
                if not self._check_admin_auth():
                    return
                try:
                    self._send_json(200, admin_store.list_trash())
                except Exception as exc:  # noqa: BLE001
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return
            if path == "/admin/api/telemetry":
                if not self._check_admin_auth():
                    return
                try:
                    qs = parse_qs(urlparse(self.path).query)
                    self._send_json(
                        200,
                        admin_telemetry.get_telemetry(
                            project_id=str((qs.get("projectId") or [""])[0] or ""),
                            rev=str((qs.get("rev") or ["rev1"])[0] or "rev1"),
                            limit=int((qs.get("limit") or ["50"])[0] or 50),
                            window_h=float((qs.get("windowH") or ["0"])[0] or 0),
                        ),
                    )
                except Exception as exc:  # noqa: BLE001
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return
            if path == "/health":
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "service": "ai-architect-backend",
                        "version": __version__,
                        "pool": pool.stats(),
                    },
                )
                return
            self._send_json(404, {"ok": False, "error": f"Not found: {path}"})

        def do_PUT(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if path != "/admin/api/models":
                self._send_json(404, {"ok": False, "error": f"Not found: {path}"})
                return
            if not self._check_admin_auth():
                return
            try:
                body = self._read_json_body()
                updated = model_registry.save_model_config(body)
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "config": updated,
                        "catalog": model_registry.discover_runtime_catalog(),
                        "workers": {"mode": "http-backend", **pool.stats()},
                    },
                )
            except Exception as exc:  # noqa: BLE001
                self._send_json(400, {"ok": False, "error": str(exc)})

        def do_DELETE(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if path.startswith("/admin/api/providers/"):
                if not self._check_admin_auth():
                    return
                try:
                    _ = self._read_json_body()
                    pid = unquote(path[len("/admin/api/providers/") :]).strip()
                    updated = model_registry.delete_openai_provider(pid)
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "config": updated,
                            "catalog": model_registry.discover_runtime_catalog(),
                            "workers": {"mode": "http-backend", **pool.stats()},
                        },
                    )
                except Exception as exc:  # noqa: BLE001
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return
            if path.startswith("/admin/api/users/"):
                if not self._check_admin_auth():
                    return
                try:
                    _ = self._read_json_body()
                    email = unquote(path[len("/admin/api/users/") :]).strip()
                    res = admin_store.delete_user_account(email, delete_projects=True)
                    self._send_json(200, {**res, "usersOverview": admin_store.get_users_overview()})
                except Exception as exc:  # noqa: BLE001
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return
            if path.startswith("/admin/api/projects/"):
                if not self._check_admin_auth():
                    return
                try:
                    _ = self._read_json_body()
                    code = unquote(path[len("/admin/api/projects/") :]).strip()
                    res = admin_store.delete_project(code)
                    self._send_json(200, {**res, "usersOverview": admin_store.get_users_overview()})
                except Exception as exc:  # noqa: BLE001
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return
            self._send_json(404, {"ok": False, "error": f"Not found: {path}"})

        def do_POST(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if path == "/admin/api/providers":
                if not self._check_admin_auth():
                    return
                try:
                    body = self._read_json_body()
                    updated = model_registry.upsert_openai_provider(body)
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "config": updated,
                            "catalog": model_registry.discover_runtime_catalog(),
                            "workers": {"mode": "http-backend", **pool.stats()},
                        },
                    )
                except Exception as exc:  # noqa: BLE001
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return
            if path == "/admin/api/users/update":
                if not self._check_admin_auth():
                    return
                try:
                    body = self._read_json_body()
                    res = admin_store.update_user_account(
                        email=str(body.get("email") or ""),
                        credit_delta=int(body["creditDelta"]) if body.get("creditDelta") is not None else None,
                        set_credits=int(body["setCredits"]) if body.get("setCredits") is not None else None,
                        full_package_active=bool(body["fullPackageActive"]) if "fullPackageActive" in body and body["fullPackageActive"] is not None else None,
                        note=str(body.get("note") or ""),
                    )
                    self._send_json(200, {**res, "usersOverview": admin_store.get_users_overview()})
                except Exception as exc:  # noqa: BLE001
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return
            if path == "/admin/api/users/revoke-sessions":
                if not self._check_admin_auth():
                    return
                try:
                    body = self._read_json_body()
                    res = admin_store.revoke_user_sessions(str(body.get("email") or ""))
                    self._send_json(200, {**res, "usersOverview": admin_store.get_users_overview()})
                except Exception as exc:  # noqa: BLE001
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return
            if path == "/admin/api/projects/purge":
                if not self._check_admin_auth():
                    return
                try:
                    _ = self._read_json_body()
                    res = admin_store.purge_all_projects()
                    self._send_json(200, {**res, "usersOverview": admin_store.get_users_overview()})
                except Exception as exc:  # noqa: BLE001
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return
            if path == "/admin/api/trash/restore":
                if not self._check_admin_auth():
                    return
                try:
                    body = self._read_json_body()
                    res = admin_store.restore_trash(str(body.get("trashId") or ""))
                    self._send_json(
                        200,
                        {**res, "usersOverview": admin_store.get_users_overview(), "trash": admin_store.list_trash()},
                    )
                except Exception as exc:  # noqa: BLE001
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return
            if path == "/admin/api/models/test":
                if not self._check_admin_auth():
                    return
                try:
                    body = self._read_json_body()
                    res = model_registry.test_model_connection(
                        provider=str(body.get("provider") or "auto"),
                        model=str(body.get("model") or ""),
                        effort=str(body.get("effort") or ""),
                    )
                    self._send_json(200, res)
                except Exception as exc:  # noqa: BLE001
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return
            if path == "/admin/api/workers/restart":
                if not self._check_admin_auth():
                    return
                try:
                    # Drain request body so keep-alive sockets do not corrupt the next HTTP request
                    _ = self._read_json_body()
                    restarted = pool.restart_workers()
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "restarted": restarted,
                            "mode": "http-backend",
                            "workers": {"mode": "http-backend", **pool.stats()},
                        },
                    )
                except Exception as exc:  # noqa: BLE001
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return
            if path not in ("/rpc", "/rpc/stream"):
                self._send_json(404, {"ok": False, "error": f"Not found: {path}"})
                return
            if not self._check_auth():
                return

            try:
                body = self._read_json_body()
            except Exception as exc:  # noqa: BLE001
                self._send_json(400, {"ok": False, "error": f"Invalid JSON request: {exc}"})
                return

            cmd = str(body.get("cmd") or "").strip()
            args = body.get("args") if isinstance(body.get("args"), dict) else {}
            timeout_ms = body.get("timeout_ms")
            timeout_s = max(1.0, float(timeout_ms) / 1000.0) if timeout_ms is not None else 120.0
            if not cmd:
                self._send_json(400, {"ok": False, "error": "Missing field 'cmd'"})
                return

            if path == "/rpc":
                try:
                    result = pool.call(cmd, args, timeout_s=timeout_s)
                    self._send_json(200, {"ok": True, "result": result})
                except QueueFullError as exc:
                    self._send_json(429, {"ok": False, "error": str(exc)})
                except RpcTimeoutError as exc:
                    self._send_json(504, {"ok": False, "error": str(exc)})
                except Exception as exc:  # noqa: BLE001
                    self._send_json(500, {"ok": False, "error": str(exc), "traceback": traceback.format_exc()[-800:]})
                return

            # /rpc/stream -> chunked/closed NDJSON stream
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            write_lock = threading.Lock()

            def emit_ndjson(obj: dict[str, Any]) -> None:
                line = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
                with write_lock:
                    try:
                        self.wfile.write(line)
                        self.wfile.flush()
                    except OSError:
                        pass

            stop_ping = threading.Event()

            def _ping_loop() -> None:
                while not stop_ping.wait(15.0):
                    emit_ndjson({"event": "ping", "ts": time.time()})

            ping_thread = threading.Thread(target=_ping_loop, daemon=True)
            ping_thread.start()

            try:
                result = pool.call(cmd, args, timeout_s=timeout_s, on_progress=emit_ndjson)
                stop_ping.set()
                emit_ndjson({"event": "done", "ok": True, "result": result})
            except Exception as exc:  # noqa: BLE001
                stop_ping.set()
                emit_ndjson({"event": "done", "ok": False, "error": str(exc)})
            finally:
                stop_ping.set()

    ThreadingHTTPServer.daemon_threads = True
    ThreadingHTTPServer.allow_reuse_address = True
    httpd = ThreadingHTTPServer((host, int(port)), _Handler)
    return httpd, pool


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="AI Architect Backend Multi-Worker HTTP Server")
    parser.add_argument("--host", default=os.environ.get("AI_ARCHITECT_HTTP_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("AI_ARCHITECT_HTTP_PORT", "8100")))
    parser.add_argument("--fast-workers", type=int, default=int(os.environ.get("AI_ARCHITECT_FAST_WORKERS", "2")))
    parser.add_argument("--heavy-workers", type=int, default=int(os.environ.get("AI_ARCHITECT_HEAVY_WORKERS", "2")))
    parser.add_argument("--max-queue-size", type=int, default=int(os.environ.get("AI_ARCHITECT_MAX_QUEUE_SIZE", "64")))
    args = parser.parse_args(argv)

    token = os.environ.get("AI_ARCHITECT_BACKEND_TOKEN", "")
    httpd, pool = make_http_server(
        host=args.host,
        port=args.port,
        fast_workers=args.fast_workers,
        heavy_workers=args.heavy_workers,
        max_queue_size=args.max_queue_size,
        auth_token=token,
    )

    def _shutdown_handler(_signum: int, _frame: Any) -> None:
        threading.Thread(target=httpd.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _shutdown_handler)
    signal.signal(signal.SIGINT, _shutdown_handler)
    sys.stderr.write(
        f"[ai-architect-http] Listening on http://{args.host}:{httpd.server_address[1]} "
        f"(fast={args.fast_workers}, heavy={args.heavy_workers})\n"
        f"[ai-architect-http] Admin Dashboard: http://{args.host}:{httpd.server_address[1]}/admin\n"
    )
    try:
        httpd.serve_forever()
    finally:
        pool.shutdown()
        httpd.server_close()


if __name__ == "__main__":
    main()
