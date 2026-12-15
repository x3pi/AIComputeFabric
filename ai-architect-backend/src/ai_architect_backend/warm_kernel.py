"""Copy-on-Write (`os.fork()`) Warm Python Kernel Daemon for CAD/BIM sandboxes.

Pre-loads heavy C++ extensions (`build123d`/`OCP`, `ifcopenshell`/`shapely`/`ezdxf`) once in a
single-threaded parent process and forks isolated child workers in <5ms per candidate check.
"""
from . import tunables as _tn
import hashlib
import atexit
import importlib
import io
import json
import os
import runpy
import select
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback

from .process_env import NOWIN

_DAEMONS = {}
_LOCK = threading.Lock()


def is_supported() -> bool:
    return (
        os.name == "posix"
        and hasattr(os, "fork")
        and hasattr(socket, "AF_UNIX")
        and os.environ.get("CADFABRIC_WARM_KERNEL", "1").strip() not in ("0", "false", "no")
    )


def can_run_warm(argv_tail: list) -> bool:
    """Return True when `python <argv_tail...>` can be executed safely via fork-worker."""
    if not is_supported() or not argv_tail:
        return False
    first = str(argv_tail[0])
    if first in ("-c", "-m"):
        return len(argv_tail) >= 2
    return not first.startswith("-")



def host_package_path(src_root: str) -> str:
    """The directory to put first on the arch kernel's PYTHONPATH so it imports THIS cadfabric (the host's).
    Repo checkout: the `src` dir. Installed wheel (src_root = site-packages): a shim dir holding only a link to the
    host's `cadfabric` package — the arch venv may carry its own older cadfabric (it did: 0.29.1 under 0.31.x),
    and the whole host site-packages must not shadow the arch venv's numpy / ifcopenshell. Copy when links fail."""
    if not src_root.endswith(("site-packages", "dist-packages")):
        return src_root
    import shutil
    from . import __version__
    pkg = os.path.join(src_root, "ai_architect_backend")
    shim = os.path.join(os.path.expanduser("~"), ".cache", "ai_architect_backend", "arch-pkg-" + __version__ + "-" + hashlib.sha1(pkg.encode("utf-8")).hexdigest()[:8])   # hash() changes every run
    target = os.path.join(shim, "ai_architect_backend")
    if not os.path.exists(target):
        os.makedirs(shim, exist_ok=True)
        try:
            os.symlink(pkg, target, target_is_directory=True)
        except (OSError, NotImplementedError):
            shutil.copytree(pkg, target, ignore=shutil.ignore_patterns("__pycache__"))
    return shim

class _WarmHandle:
    def __init__(self, python_exe: str, preload: tuple):
        self.python_exe = python_exe
        self.preload = tuple(preload)
        self.tmpdir = tempfile.mkdtemp(prefix="cfwarm-", dir="/tmp" if os.path.isdir("/tmp") else None)
        self.sock_path = os.path.join(self.tmpdir, "w.sock")
        env = dict(
            os.environ,
            PYTHONDONTWRITEBYTECODE="1",
            OMP_NUM_THREADS="1",
            OPENBLAS_NUM_THREADS="1",
            MKL_NUM_THREADS="1",
        )
        src_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        # the server itself (`-m cadfabric.warm_kernel`) and every job must run the HOST's cadfabric
        existing_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = host_package_path(src_root) + (os.pathsep + existing_pp if existing_pp else "")
        cmd = [
            self.python_exe,
            "-u",
            "-m",
            "ai_architect_backend.warm_kernel",
            self.sock_path,
            str(os.getpid()),
            ",".join(self.preload),
        ]
        self.proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            **NOWIN,
        )
        # Wait for READY handshake (heavy C++ imports happen once here)
        deadline = time.monotonic() + 30.0
        ready = False
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                break
            rlist, _, _ = select.select([self.proc.stdout], [], [], 0.2)
            if rlist:
                line = self.proc.stdout.readline().decode("utf-8", "replace").strip()
                if line == "READY":
                    ready = True
                    break
        if not ready:
            err = ""
            try:
                err = self.proc.stderr.read().decode("utf-8", "replace")[-400:]
            except OSError:
                pass
            self.close()
            raise RuntimeError(f"Warm kernel failed to start ({self.python_exe}): {err}")

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None and os.path.exists(self.sock_path)

    def execute(self, argv_tail: list, cwd: str, env: dict, timeout: float = 600.0) -> tuple[int, str]:
        payload = json.dumps(
            {"cmd": "run", "argv": list(argv_tail), "cwd": cwd, "env": dict(env), "timeout": float(timeout)},
            ensure_ascii=False,
        ).encode("utf-8") + b"\n"
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(float(timeout) + 15.0)
            s.connect(self.sock_path)
            s.sendall(payload)
            chunks = []
            while True:
                data = s.recv(65536)
                if not data:
                    break
                chunks.append(data)
        raw = b"".join(chunks).decode("utf-8", "replace").strip()
        if not raw:
            raise RuntimeError("Empty reply from warm kernel daemon")
        res = json.loads(raw.splitlines()[-1])
        return int(res["rc"]), str(res["out"])

    def close(self):
        if self.proc is not None and self.proc.poll() is None:
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                    s.settimeout(1.0)
                    s.connect(self.sock_path)
                    s.sendall(b'{"cmd":"shutdown"}\n')
            except OSError:
                pass
            try:
                self.proc.wait(timeout=_tn.get("warm_kernel.close.timeout_s"))
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None
        shutil.rmtree(self.tmpdir, ignore_errors=True)


def shutdown_all():
    with _LOCK:
        handles = list(_DAEMONS.values())
        _DAEMONS.clear()
    for h in handles:
        h.close()


atexit.register(shutdown_all)


def run_warm(python_exe: str, argv_tail: list, cwd: str, env: dict, preload: tuple = (), timeout: float = 600.0):
    """Execute `argv_tail` in a CoW forked child of the warm kernel daemon -> `(rc, out)` or `None` on fallback."""
    if not can_run_warm(argv_tail):
        return None
    key = (os.path.abspath(python_exe), tuple(preload))
    with _LOCK:
        handle = _DAEMONS.get(key)
        if handle is None or not handle.alive():
            try:
                handle = _WarmHandle(python_exe, preload)
                _DAEMONS[key] = handle
            except Exception:  # noqa: BLE001 — fall back transparently to cold subprocess
                return None
    try:
        return handle.execute(argv_tail, cwd=cwd, env=env, timeout=timeout)
    except Exception:  # noqa: BLE001
        with _LOCK:
            if _DAEMONS.get(key) is handle:
                _DAEMONS.pop(key, None)
        handle.close()
        return None


def _child_exec(req: dict) -> int:
    cwd = req["cwd"]
    env = req["env"]
    argv = req["argv"]
    os.chdir(cwd)
    os.environ.clear()
    os.environ.update(env)
    extra_paths = [cwd]
    if env.get("PYTHONPATH"):
        extra_paths.extend(p for p in env["PYTHONPATH"].split(os.pathsep) if p)
    for p in reversed(extra_paths):
        if p not in sys.path:
            sys.path.insert(0, p)

    mode = argv[0]
    try:
        if mode == "-c":
            code_str = argv[1]
            sys.argv = ["-c"] + argv[2:]
            ns = {"__name__": "__main__", "__package__": None}
            exec(compile(code_str, "<string>", "exec"), ns, ns)
        elif mode == "-m":
            mod_name = argv[1]
            sys.argv = [mod_name] + argv[2:]
            runpy.run_module(mod_name, run_name="__main__", alter_sys=True)
        else:
            script = argv[0] if os.path.isabs(argv[0]) else os.path.join(cwd, argv[0])
            sys.argv = [argv[0]] + argv[1:]
            runpy.run_path(script, run_name="__main__")
        return 0
    except SystemExit as e:
        if e.code is None:
            return 0
        if isinstance(e.code, int):
            return e.code
        print(e.code, file=sys.stderr)
        return 1
    except BaseException:  # noqa: BLE001
        traceback.print_exc()
        return 1


def _server_main(sock_path: str, creator_pid: int, preload_csv: str):
    for mod in [m.strip() for m in preload_csv.split(",") if m.strip()]:
        try:
            importlib.import_module(mod)
        except Exception:  # noqa: BLE001
            pass

    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    if os.path.exists(sock_path):
        os.unlink(sock_path)
    srv.bind(sock_path)
    os.chmod(sock_path, 0o600)
    srv.listen(32)
    srv.setblocking(False)

    sys.stdout.write("READY\n")
    sys.stdout.flush()

    children = {}  # pid -> {conn, r_fd, buf, deadline, timed_out}
    running = True

    try:
        while running or children:
            if os.getppid() != creator_pid and not children:
                break
            read_fds = [srv] if running else []
            fd_to_pid = {}
            for pid, info in children.items():
                if info["r_fd"] is not None:
                    read_fds.append(info["r_fd"])
                    fd_to_pid[info["r_fd"]] = pid

            rlist, _, _ = select.select(read_fds, [], [], 0.02)
            for fd in rlist:
                if fd is srv:
                    try:
                        conn, _ = srv.accept()
                    except OSError:
                        continue
                    conn.settimeout(5.0)
                    try:
                        buf = bytearray()
                        while b"\n" not in buf:
                            chunk = conn.recv(65536)
                            if not chunk:
                                break
                            buf.extend(chunk)
                        req = json.loads(buf.decode("utf-8", "replace").strip())
                    except Exception:  # noqa: BLE001
                        conn.close()
                        continue
                    if req.get("cmd") == "shutdown":
                        conn.close()
                        running = False
                        continue

                    r_fd, w_fd = os.pipe()
                    pid = os.fork()
                    if pid == 0:
                        # Isolated Copy-on-Write child worker
                        try:
                            srv.close()
                            conn.close()
                            os.close(r_fd)
                            for sib in children.values():
                                if sib["r_fd"] is not None:
                                    try:
                                        os.close(sib["r_fd"])
                                    except OSError:
                                        pass
                                try:
                                    sib["conn"].close()
                                except OSError:
                                    pass
                            os.dup2(w_fd, 1)
                            os.dup2(w_fd, 2)
                            os.close(w_fd)
                            sys.stdout = io.TextIOWrapper(os.fdopen(1, "wb", closefd=False), encoding="utf-8", errors="replace", write_through=True)
                            sys.stderr = io.TextIOWrapper(os.fdopen(2, "wb", closefd=False), encoding="utf-8", errors="replace", write_through=True)
                            rc = _child_exec(req)
                            sys.stdout.flush()
                            sys.stderr.flush()
                            os._exit(rc)
                        except BaseException:  # noqa: BLE001
                            os._exit(1)
                    else:
                        os.close(w_fd)
                        os.set_blocking(r_fd, False)
                        children[pid] = {
                            "conn": conn,
                            "r_fd": r_fd,
                            "buf": bytearray(),
                            "deadline": time.monotonic() + float(req.get("timeout", 600.0)),
                            "timed_out": False,
                        }
                else:
                    pid = fd_to_pid.get(fd)
                    info = children.get(pid)
                    if not info:
                        continue
                    try:
                        chunk = os.read(fd, 65536)
                    except BlockingIOError:
                        chunk = None
                    except OSError:
                        chunk = b""
                    if chunk == b"":
                        os.close(fd)
                        info["r_fd"] = None
                    elif chunk:
                        info["buf"].extend(chunk)

            # Enforce timeouts and reap completed children
            now = time.monotonic()
            for pid, info in list(children.items()):
                if now >= info["deadline"] and not info["timed_out"]:
                    info["timed_out"] = True
                    try:
                        os.kill(pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass

            while children:
                try:
                    wpid, status = os.waitpid(-1, os.WNOHANG)
                except ChildProcessError:
                    break
                if wpid == 0:
                    break
                info = children.pop(wpid, None)
                if not info:
                    continue
                if info["r_fd"] is not None:
                    while True:
                        try:
                            rem = os.read(info["r_fd"], 65536)
                            if not rem:
                                break
                            info["buf"].extend(rem)
                        except OSError:
                            break
                    try:
                        os.close(info["r_fd"])
                    except OSError:
                        pass
                if info["timed_out"]:
                    rc = 124
                    info["buf"].extend(f"\ntimed out after {int(round(now - info['deadline'] + 0.5))}s".encode("utf-8"))
                elif os.WIFEXITED(status):
                    rc = os.WEXITSTATUS(status)
                elif os.WIFSIGNALED(status):
                    rc = 128 + os.WTERMSIG(status)
                else:
                    rc = 1
                reply = json.dumps({"rc": rc, "out": info["buf"].decode("utf-8", "replace")}, ensure_ascii=False).encode("utf-8") + b"\n"
                try:
                    info["conn"].sendall(reply)
                except OSError:
                    pass
                finally:
                    info["conn"].close()
    finally:
        srv.close()
        try:
            if os.path.exists(sock_path):
                os.unlink(sock_path)
        except OSError:
            pass


if __name__ == "__main__":
    _server_main(sys.argv[1], int(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else "")
