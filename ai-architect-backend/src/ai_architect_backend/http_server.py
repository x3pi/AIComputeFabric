"""Standalone multi-worker HTTP + NDJSON streaming service for AI Architect Backend."""
from __future__ import annotations

import argparse
import hmac
import json
import os
import queue
import signal
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from . import __version__, admin_store, admin_telemetry, admin_ui, model_registry
from .worker_pool import (
    BATCH_GPU_CMDS,
    HEAVY_CMDS,
    INTERACTIVE_CMDS,
    QueueFullError,
    RpcTimeoutError,
    SubprocessWorkerPool,
    _LanePool,
    _WorkerProcess,
)

__all__ = [
    "BATCH_GPU_CMDS",
    "HEAVY_CMDS",
    "INTERACTIVE_CMDS",
    "QueueFullError",
    "RpcTimeoutError",
    "SubprocessWorkerPool",
    "_LanePool",
    "_WorkerProcess",
    "make_http_server",
    "main",
]


def make_http_server(
    host: str = "127.0.0.1",
    port: int = 8100,
    *,
    fast_workers: int = 2,
    interactive_workers: int = 2,
    heavy_workers: int = 2,
    max_queue_size: int = 64,
    auth_token: str = "",
) -> tuple[ThreadingHTTPServer, SubprocessWorkerPool]:
    """Create configured `ThreadingHTTPServer` bound to a `SubprocessWorkerPool`."""
    pool = SubprocessWorkerPool(
        fast_workers=fast_workers,
        interactive_workers=interactive_workers,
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
            if length > 26 * 1024 * 1024:
                raise ValueError("Request body too large (>26MB)")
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
            if path == "/admin/api/projects/analytics":
                if not self._check_admin_auth():
                    return
                try:
                    qs = parse_qs(urlparse(self.path).query)
                    q = str((qs.get("q") or [""])[0] or "")
                    window_h = float((qs.get("windowH") or ["0"])[0] or 0)
                    self._send_json(200, admin_telemetry.get_projects_analytics(search=q, window_h=window_h))
                except Exception as exc:  # noqa: BLE001
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return
            if path == "/admin/api/projects/analytics.csv":
                if not self._check_admin_auth():
                    return
                try:
                    qs = parse_qs(urlparse(self.path).query)
                    q = str((qs.get("q") or [""])[0] or "")
                    window_h = float((qs.get("windowH") or ["0"])[0] or 0)
                    data = admin_telemetry.get_projects_analytics(search=q, window_h=window_h)
                    csv_bytes = admin_telemetry.render_projects_analytics_csv(data).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/csv; charset=utf-8")
                    self.send_header("Content-Disposition", 'attachment; filename="ai_architect_projects_telemetry.csv"')
                    self.send_header("Content-Length", str(len(csv_bytes)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(csv_bytes)
                except Exception as exc:  # noqa: BLE001
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return
            if path == "/admin/api/projects/detail":
                if not self._check_admin_auth():
                    return
                try:
                    qs = parse_qs(urlparse(self.path).query)
                    detail = admin_telemetry.get_project_detail_analytics(
                        project_code=str((qs.get("code") or [""])[0] or ""),
                        project_id=str((qs.get("projectId") or [""])[0] or ""),
                        rev=str((qs.get("rev") or [""])[0] or ""),
                    )
                    self._send_json(200 if detail.get("ok") else 404, detail)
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
    parser.add_argument("--interactive-workers", type=int, default=int(os.environ.get("AI_ARCHITECT_INTERACTIVE_WORKERS", "2")))
    parser.add_argument("--heavy-workers", type=int, default=int(os.environ.get("AI_ARCHITECT_HEAVY_WORKERS", "2")))
    parser.add_argument("--max-queue-size", type=int, default=int(os.environ.get("AI_ARCHITECT_MAX_QUEUE_SIZE", "64")))
    args = parser.parse_args(argv)

    token = os.environ.get("AI_ARCHITECT_BACKEND_TOKEN", "")
    httpd, pool = make_http_server(
        host=args.host,
        port=args.port,
        fast_workers=args.fast_workers,
        interactive_workers=args.interactive_workers,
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
        f"(fast={args.fast_workers}, interactive={args.interactive_workers}, heavy={args.heavy_workers})\n"
        f"[ai-architect-http] Admin Dashboard: http://{args.host}:{httpd.server_address[1]}/admin\n"
    )
    try:
        httpd.serve_forever()
    finally:
        pool.shutdown()
        httpd.server_close()


if __name__ == "__main__":
    main()
