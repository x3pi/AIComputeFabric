"""Host client managing the persistent Warm Blender OPTIX Render Daemon."""
from __future__ import annotations

import atexit
import json
import os
import select
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from typing import Any

from ..process_env import NOWIN

_LOCK = threading.Lock()
_HANDLE: _WarmBlenderHandle | None = None


def is_warm_blender_enabled() -> bool:
    return (
        os.name == "posix"
        and hasattr(socket, "AF_UNIX")
        and os.environ.get("AI_ARCHITECT_WARM_BLENDER", "1").strip().lower() not in ("0", "false", "no")
    )


def _resolve_blender_exe() -> str | None:
    cand = shutil.which("blender") or "/home/pi/.local/bin/blender"
    return cand if cand and os.path.isfile(cand) else None


def upscale_png_2x_local(path: str) -> bool:
    """Upscale rendered half-res PNG 2x locally using Lanczos + mild architectural sharpening."""
    try:
        from PIL import Image, ImageFilter

        with Image.open(path) as im:
            w, h = im.size
            if w <= 0 or h <= 0:
                return False
            up = im.resize((w * 2, h * 2), Image.Resampling.LANCZOS)
            up = up.filter(ImageFilter.UnsharpMask(radius=1.1, percent=65, threshold=2))
            up.save(path, format="PNG")
        return True
    except Exception:
        return False


class _WarmBlenderHandle:
    def __init__(self, blender_exe: str):
        self.blender_exe = blender_exe
        self.tmpdir = tempfile.mkdtemp(prefix="aa-blender-warm-", dir="/tmp" if os.path.isdir("/tmp") else None)
        self.sock_path = os.path.join(self.tmpdir, "blender.sock")
        script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "blender_warm_daemon.py")
        cmd = [
            self.blender_exe,
            "-b",
            "--factory-startup",
            "--python",
            script_path,
            "--",
            self.sock_path,
            str(os.getpid()),
        ]
        self.gpu_info: dict[str, Any] = {}
        self._ready_ev = threading.Event()
        self._tail_lines: list[str] = []
        self.proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            **NOWIN,
        )

        def _drain_stdout() -> None:
            assert self.proc.stdout is not None
            try:
                for raw_line in self.proc.stdout:
                    line = raw_line.decode("utf-8", "replace").strip()
                    if not line:
                        continue
                    self._tail_lines.append(line)
                    if len(self._tail_lines) > 30:
                        self._tail_lines.pop(0)
                    if not self._ready_ev.is_set() and line.startswith("READY"):
                        raw_info = line[5:].strip()
                        if raw_info:
                            try:
                                self.gpu_info = json.loads(raw_info)
                            except ValueError:
                                pass
                        self._ready_ev.set()
            except OSError:
                pass

        self._drain_thread = threading.Thread(target=_drain_stdout, daemon=True)
        self._drain_thread.start()

        deadline = time.monotonic() + 35.0
        while time.monotonic() < deadline:
            if self._ready_ev.is_set():
                break
            if self.proc.poll() is not None:
                break
            self._ready_ev.wait(timeout=0.2)

        if not self._ready_ev.is_set() or not os.path.exists(self.sock_path):
            self.close()
            raise RuntimeError(f"Warm Blender daemon failed to start: {' | '.join(self._tail_lines[-12:])}")

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None and os.path.exists(self.sock_path)

    def request(self, payload: dict[str, Any], timeout: float = 120.0) -> dict[str, Any]:
        raw = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect(self.sock_path)
            s.sendall(raw)
            chunks = []
            while True:
                buf = s.recv(65536)
                if not buf:
                    break
                chunks.append(buf)
                if b"\n" in buf:
                    break
        txt = b"".join(chunks).decode("utf-8", "replace").strip()
        if not txt:
            raise RuntimeError("Empty response from Warm Blender daemon")
        return json.loads(txt.splitlines()[-1])

    def close(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            try:
                if os.path.exists(self.sock_path):
                    self.request({"cmd": "shutdown"}, timeout=2.0)
            except Exception:
                pass
            try:
                self.proc.wait(timeout=4.0)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                try:
                    self.proc.wait(timeout=2.0)
                except Exception:
                    pass
        if self.proc is not None and self.proc.stdout is not None:
            try:
                self.proc.stdout.close()
            except OSError:
                pass
        shutil.rmtree(self.tmpdir, ignore_errors=True)


def _get_or_start_handle() -> _WarmBlenderHandle:
    global _HANDLE
    if _HANDLE is not None and _HANDLE.alive():
        return _HANDLE
    if _HANDLE is not None:
        _HANDLE.close()
        _HANDLE = None
    exe = _resolve_blender_exe()
    if not exe:
        raise FileNotFoundError("Blender executable not found")
    _HANDLE = _WarmBlenderHandle(exe)
    return _HANDLE


def get_warm_blender_status() -> dict[str, Any]:
    with _LOCK:
        alive = _HANDLE is not None and _HANDLE.alive()
        info = dict(_HANDLE.gpu_info) if alive and _HANDLE else {}
        pid = int(_HANDLE.proc.pid) if alive and _HANDLE and _HANDLE.proc else None
    return {
        "enabled": is_warm_blender_enabled(),
        "alive": alive,
        "pid": pid,
        "gpu_info": info,
        "blender_exe": _resolve_blender_exe(),
    }


def render_blueprint_warm(
    spec_path: str,
    out_dir: str,
    *,
    samples: int = 16,
    shots: list[str] | tuple[str, ...] = ("01_", "05_"),
    mode: str = "fast_preview",
    upscale_2x: bool = False,
    delta_ops: list[dict[str, Any]] | None = None,
    timeout: float = 120.0,
) -> dict[str, Any]:
    """Execute render inside the persistent Warm Blender OPTIX daemon."""
    if not is_warm_blender_enabled():
        raise RuntimeError("Warm Blender daemon is disabled")
    t0 = time.perf_counter()
    with _LOCK:
        h = _get_or_start_handle()
        res = h.request(
            {
                "cmd": "render",
                "spec_path": os.path.abspath(spec_path),
                "out_dir": os.path.abspath(out_dir),
                "samples": int(samples),
                "shots": list(shots),
                "mode": str(mode),
                "upscale_2x": bool(upscale_2x),
                "delta_ops": list(delta_ops or []),
            },
            timeout=timeout,
        )
    if not res.get("ok"):
        raise RuntimeError(str(res.get("error") or "Warm Blender render failed"))

    renders = list(res.get("renders") or [])
    upscaled = False
    if upscale_2x and str(mode).strip().lower() != "final":
        for p in renders:
            if os.path.isfile(p) and upscale_png_2x_local(p):
                upscaled = True

    res["warm_hit"] = True
    res["upscaled_2x"] = upscaled
    res["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
    return res


def shutdown_warm_blender() -> None:
    global _HANDLE
    with _LOCK:
        if _HANDLE is not None:
            try:
                _HANDLE.close()
            finally:
                _HANDLE = None


atexit.register(shutdown_warm_blender)
