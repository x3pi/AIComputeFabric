"""Outside programs (advisor command lines) that the Stop button can end at once, together with the programs they started.
One process serves one window, so one registry is enough."""
from . import tunables as _tn
import contextlib, os, signal, subprocess, sys, threading, time
from .process_env import NOWIN

_lock = threading.Lock()
_running = {}                       # Popen -> {"stopped": bool}


class Stopped(Exception):
    def __init__(self):
        super().__init__("stopped by user")


def oom_first(argv):
    """Linux: run `argv` so that, if the machine runs out of memory, the kernel kills THIS program (Blender,
    a diffusion job) before the user's browser or desktop. Raises its own oom_score_adj to 1000 (allowed without
    privileges) and execs the program, so the pid and the exit code are unchanged. Other systems: argv as is.
    2026-12-09: a render ran the 30 GB machine out of RAM and the OOM killer took the user's Chrome instead."""
    argv = [str(a) for a in argv]
    if not sys.platform.startswith("linux") or not os.path.exists("/proc/self/oom_score_adj") or not os.path.exists("/bin/sh"):
        return argv
    return ["/bin/sh", "-c", 'echo 1000 > /proc/self/oom_score_adj 2>/dev/null; exec "$@"', "cadfabric-heavy"] + argv


def _descendants(pid):
    """Every process started by `pid`, directly or not, read from /proc (empty where there is none)."""
    kids = {}
    try:
        names = os.listdir("/proc")
    except OSError:
        return []
    for n in names:
        if n.isdigit():
            try:
                with open("/proc/%s/stat" % n, "rb") as f:
                    parent = int(f.read().rsplit(b")", 1)[1].split()[1])
            except (OSError, ValueError, IndexError):
                continue
            kids.setdefault(parent, []).append(int(n))
    found, todo = [], [pid]
    while todo:
        for c in kids.get(todo.pop(), []):
            found.append(c); todo.append(c)
    return found


def kill_tree(p):
    """End `p` and what it started. Does nothing once `p` itself has ended."""
    if p.poll() is not None:
        return
    if os.name == "nt":                                     # a .cmd launcher leaves its node child behind if only it is killed
        try:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, timeout=_tn.get("proc.kill_tree.timeout_s"), **NOWIN)
        except (OSError, subprocess.TimeoutExpired):
            pass
    else:
        for pid in _descendants(p.pid):                     # listed before the parent dies, afterwards they belong to someone else
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    try:
        p.kill()
    except OSError:
        pass


@contextlib.contextmanager
def stoppable(p):
    """Register a running program; the yielded dict says afterwards whether stop_all() ended it."""
    state = {"stopped": False}
    with _lock:
        _running[p] = state
    try:
        yield state
    finally:
        with _lock:
            _running.pop(p, None)


def stop_all():
    """-> how many programs were told to end."""
    with _lock:
        targets = list(_running.items())
    for p, state in targets:
        state["stopped"] = True
        kill_tree(p)
    return len(targets)


def run(argv, input=None, timeout=None, **kw):
    """subprocess.run(argv, input=..., capture_output=True, ...) that stop_all() can end: raises Stopped then. A time-out also ends the whole tree."""
    kw.pop("capture_output", None)
    if input is not None:
        kw["stdin"] = subprocess.PIPE
    kw.update(NOWIN)
    p = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw)
    got = {}

    def talk():
        try:
            got["out"] = p.communicate(input)
        except BaseException as e:                          # noqa: BLE001 - raised again in the caller
            got["error"] = e
    t = threading.Thread(target=talk, daemon=True)
    with stoppable(p) as state:
        try:
            t.start()
            end = None if timeout is None else time.monotonic() + timeout
            while t.is_alive() and not state["stopped"] and (end is None or time.monotonic() < end):
                t.join(0.2)
            late = t.is_alive()
            if late:
                kill_tree(p)
                t.join(3)                                   # a program that escaped the tree may keep the pipes open: do not wait for it
        except BaseException:
            kill_tree(p)
            raise
    if state["stopped"]:
        raise Stopped()
    if late:
        raise subprocess.TimeoutExpired(argv, timeout)
    if "error" in got:
        raise got["error"]
    out, err = got["out"]
    return subprocess.CompletedProcess(argv, p.returncode, out, err)
