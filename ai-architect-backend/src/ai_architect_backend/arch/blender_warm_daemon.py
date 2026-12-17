"""Persistent Headless Blender 4.2 OPTIX Render Daemon (`blender_warm_daemon.py`).

Launched once by `warm_blender_client.py` via:
  blender -b --factory-startup --python blender_warm_daemon.py -- <sock_path> <parent_pid>

Keeps Blender + Cycles GPU (OPTIX/CUDA) + current project scene resident in memory,
accepting JSON-over-UNIX-socket render requests with instant `delta_ops` updates.
"""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
import traceback

import bpy

_ARCH_DIR = os.path.dirname(os.path.abspath(__file__))
if _ARCH_DIR not in sys.path:
    sys.path.insert(0, _ARCH_DIR)

import blender_blueprint_viz as bv  # noqa: E402


def _parent_alive(parent_pid: int) -> bool:
    if parent_pid <= 0:
        return True
    try:
        os.kill(parent_pid, 0)
        return True
    except OSError:
        return False


def _spec_signature(spec_path: str) -> tuple[str, int, int]:
    ap = os.path.abspath(spec_path)
    st = os.stat(ap)
    return (ap, int(st.st_mtime_ns), int(st.st_size))


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    if len(argv) < 2:
        raise RuntimeError("Usage: blender_warm_daemon.py -- <sock_path> <parent_pid>")
    sock_path = os.path.abspath(argv[0])
    parent_pid = int(argv[1])

    # Pre-warm GPU Cycles device discovery once on daemon startup
    bpy.ops.wm.read_factory_settings(use_empty=True)
    gpu_info = bv.enable_gpu_cycles(bpy.context.scene, prefer_optix=True)

    if os.path.exists(sock_path):
        try:
            os.unlink(sock_path)
        except OSError:
            pass

    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(sock_path)
    srv.listen(8)
    srv.settimeout(1.0)

    stop_ev = threading.Event()
    cached_sig: tuple[str, int, int] | None = None
    cached_state: dict | None = None

    def _watch_parent() -> None:
        while not stop_ev.is_set():
            if not _parent_alive(parent_pid):
                stop_ev.set()
                break
            time.sleep(1.5)

    threading.Thread(target=_watch_parent, daemon=True).start()

    sys.stdout.write(f"READY {json.dumps(gpu_info)}\n")
    sys.stdout.flush()

    try:
        while not stop_ev.is_set():
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            with conn:
                try:
                    chunks = []
                    while True:
                        buf = conn.recv(65536)
                        if not buf:
                            break
                        chunks.append(buf)
                        if b"\n" in buf:
                            break
                    raw = b"".join(chunks).decode("utf-8", "replace").strip()
                    if not raw:
                        continue
                    req = json.loads(raw.splitlines()[0])
                    cmd = str(req.get("cmd") or "").strip().lower()

                    if cmd == "ping":
                        resp = {
                            "ok": True,
                            "pid": os.getpid(),
                            "gpu_info": gpu_info,
                            "cached_spec": cached_sig[0] if cached_sig else None,
                        }
                    elif cmd == "shutdown":
                        resp = {"ok": True, "shutting_down": True}
                        conn.sendall((json.dumps(resp) + "\n").encode("utf-8"))
                        stop_ev.set()
                        break
                    elif cmd == "render":
                        t0 = time.perf_counter()
                        spec_path = str(req.get("spec_path") or "")
                        out_dir = str(req.get("out_dir") or "")
                        samples = max(12, int(req.get("samples") or 16))
                        shots = req.get("shots") or ["01_", "05_"]
                        mode = str(req.get("mode") or "fast_preview")
                        upscale_2x = bool(req.get("upscale_2x", False))
                        delta_ops = req.get("delta_ops") or []

                        sig = _spec_signature(spec_path)
                        scene_reused = False
                        if cached_state is not None and cached_sig == sig:
                            scene_reused = True
                        else:
                            with open(sig[0], "r", encoding="utf-8") as fh:
                                spec = json.load(fh)
                            cached_state = bv.build_blueprint_scene(spec, prefer_optix=True)
                            cached_sig = sig

                        applied_deltas = bv.apply_scene_delta_ops(cached_state, delta_ops)
                        res = bv.render_blueprint_shots(
                            cached_state,
                            out_dir,
                            samples=samples,
                            shots=shots,
                            mode=mode,
                            upscale_2x=upscale_2x,
                        )
                        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                        resp = {
                            "ok": True,
                            "renders": res["renders"],
                            "gpu_info": res["gpu_info"],
                            "mode": res["mode"],
                            "samples": res["samples"],
                            "upscale_2x": res["upscale_2x"],
                            "scene_reused": scene_reused,
                            "applied_deltas": applied_deltas,
                            "blender_ms": elapsed_ms,
                        }
                    else:
                        resp = {"ok": False, "error": f"Unknown command: {cmd}"}

                    conn.sendall((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
                except Exception as exc:
                    err_resp = {
                        "ok": False,
                        "error": f"{type(exc).__name__}: {exc}",
                        "traceback": traceback.format_exc()[-800:],
                    }
                    try:
                        conn.sendall((json.dumps(err_resp, ensure_ascii=False) + "\n").encode("utf-8"))
                    except OSError:
                        pass
    finally:
        try:
            srv.close()
        except OSError:
            pass
        if os.path.exists(sock_path):
            try:
                os.unlink(sock_path)
            except OSError:
                pass


if __name__ == "__main__":
    main()
