"""Throw-away Docker sandbox OR optional LocalBox Python runner for mechanical CAD mode."""
from .. import tunables as _tn
import importlib.util, io, os, shutil, subprocess, sys, tarfile, tempfile, time, uuid
from .. import activity
from ..cq_backend import NOWIN

IMAGE = os.environ.get("CADFABRIC_MECH_IMAGE", "cadfabric-mech")
_READY_IMAGES = set()


def docker_available():
    """True when `docker` CLI exists and the daemon responds cleanly."""
    if not shutil.which("docker"):
        return False
    try:
        r = subprocess.run(["docker", "info"], capture_output=True, timeout=_tn.get("mech.sandbox.docker_available.timeout_s"), **NOWIN)
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def local_python_exe():
    """Python interpreter for `LocalBox`: `CADFABRIC_MECH_PYTHON` or current interpreter."""
    exe = os.environ.get("CADFABRIC_MECH_PYTHON") or sys.executable
    if os.name == "nt" and os.path.basename(exe).lower() == "pythonw.exe":
        exe = os.path.join(os.path.dirname(exe), "python.exe")
    return exe


def local_build123d_available(python_exe=None):
    exe = python_exe or local_python_exe()
    if exe == sys.executable:
        return bool(importlib.util.find_spec("build123d"))
    try:
        r = subprocess.run([exe, "-c", "import build123d"], capture_output=True, timeout=_tn.get("mech.sandbox.local_build123d_available.timeout_s"), **NOWIN)
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def get_box_cls(backend="auto", log=None):
    """Select sandbox backend class: `'docker'` -> `Box`, `'local'` -> `LocalBox`, `'auto'` -> Docker if up else LocalBox."""
    mode = str(backend or os.environ.get("CADFABRIC_MECH_BACKEND") or "auto").strip().lower()
    if mode == "docker":
        return Box
    if mode == "local":
        if not local_build123d_available():
            raise RuntimeError("LocalBox requires `build123d` in %s (set CADFABRIC_MECH_PYTHON or use --backend docker)." % local_python_exe())
        return LocalBox
    if mode == "auto":
        if docker_available():
            return Box
        if local_build123d_available():
            if log:
                log("Docker unavailable; using LocalBox (%s)" % local_python_exe())
            return LocalBox
        return Box
    raise ValueError("unknown sandbox backend %r (expected auto, docker, or local)" % backend)


def ensure_image(image=None, log=None):
    """Ensure the sandbox Docker image exists locally; auto-build from bundled Dockerfile if missing."""
    img = image or IMAGE
    if img in _READY_IMAGES:
        return img
    if not shutil.which("docker"):
        raise RuntimeError("Chưa cài Docker trên máy này. Chế độ Cơ khí (`mech`) cần Docker đang chạy (Ubuntu: cài docker.io; Windows: bật Docker Desktop Linux containers).")
    rc, out, _ = Box._sh(["docker", "image", "inspect", img], timeout=_tn.get("mech.sandbox.ensure_image_2.timeout_s"))
    if rc == 0:
        _READY_IMAGES.add(img)
        return img
    low = out.lower()
    if _tn.has_keyword(low, "mech.docker_conn_errors"):
        raise RuntimeError("Không kết nối được Docker daemon (hãy bật Docker hoặc kiểm tra quyền nhóm docker): " + out[-300:])
    if log:
        log("Đang khởi tạo ảnh sandbox Docker '%s' (chỉ chạy 1 lần đầu, mất ~1–2 phút)..." % img)
    df_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Dockerfile")
    with open(df_path, "rb") as f:
        df_bytes = f.read()
    with activity.track("Docker tạo sandbox (chỉ lần đầu, cần mạng)", "tool", 900):
        rc, out, _ = Box._sh(["docker", "build", "-t", img, "-"], data=df_bytes, timeout=_tn.get("mech.sandbox.ensure_image.timeout_s"))
    if rc != 0:
        raise RuntimeError("Không khởi tạo được ảnh sandbox Docker '%s' (cần mạng ở lần chạy đầu tiên): %s" % (img, out[-400:]))
    _READY_IMAGES.add(img)
    return img


def stop_note(rc, took, limit):
    """What to add to the output of a step that was stopped from outside, which otherwise ends without a word: the model that reads it, and the user, must know
    that it was the time or the memory and not an error in the code. One line, because the last line is what the chat shows."""
    if rc in (124, 137) and took >= limit:
        return ("\nQUÁ GIỜ (TIME LIMIT %d s): the step was stopped for taking too long; the same code will fail again. Make it cheaper: union the cutters and cut "
                "once, fewer fillets/chamfers/sweeps, do not rebuild solids in loops." % limit)
    if rc == 137:
        return "\nBỊ NGẮT (KILLED after %d s), most likely out of memory: make the geometry lighter (fewer repeated solids, fillets and sweeps)." % took
    return ""


class Box:
    def __init__(self, tag="work", image=None, cpus=None, memory="5g", log=None):
        img = ensure_image(image, log=log)
        self.name = "cfmech-%s-%s" % (tag, uuid.uuid4().hex[:8])
        cpus = cpus or min(6, os.cpu_count() or 4)
        rc, out, _ = self._sh(["docker", "run", "-d", "--rm", "--name", self.name, "--network", "none", "--memory", memory, "--cpus", str(cpus), "--pids-limit", "512",
                               "--cap-drop", "ALL", img, "sleep", "86400"])
        if rc:
            raise RuntimeError("cannot start the sandbox (is Docker running and the image built? `cadfabric mech setup`): " + out[-400:])

    @staticmethod
    def _sh(argv, data=None, timeout=None):
        timeout = _tn.get("mech.sandbox.sh.timeout_s") if timeout is None else timeout
        try:
            r = subprocess.run(argv, input=data, capture_output=True, timeout=timeout, **NOWIN)
        except subprocess.TimeoutExpired:
            return 124, "timed out after %ds" % timeout, b""
        return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace"), r.stdout

    def put(self, name, text):
        wd = _tn.get("mech.sandbox.workdir")
        rc, out, _ = self._sh(["docker", "exec", "-i", self.name, "sh", "-c", f'cat > "{wd}/$1"', "sh", name], text.encode("utf-8"))
        if rc:
            raise RuntimeError(out)

    def run(self, args, timeout=None):
        """args: argv list run in the work folder -> (returncode, combined output)."""
        timeout = _tn.get("mech.sandbox.run.timeout_s") if timeout is None else timeout
        wd = _tn.get("mech.sandbox.workdir")
        with activity.track("Sandbox đang dựng và kiểm tra", "tool", timeout):
            started = time.monotonic()
            rc, out, _ = self._sh(["docker", "exec", "-w", wd, self.name, "timeout", "-k", "5", str(timeout)] + list(args), timeout=timeout + 30)
        return rc, out + stop_note(rc, time.monotonic() - started, timeout)

    def pull_tar(self, folder):
        wd = _tn.get("mech.sandbox.workdir")
        rc, out, data = self._sh(["docker", "exec", self.name, "tar", "-C", wd, "-cf", "-", folder])
        if rc:
            raise RuntimeError(out[-400:])
        return data

    def push_tar(self, data):
        wd = _tn.get("mech.sandbox.workdir")
        rc, out, _ = self._sh(["docker", "exec", "-i", self.name, "tar", "-C", wd, "-xf", "-"], data)
        if rc:
            raise RuntimeError(out[-400:])

    def save_folder(self, folder, dest):
        """Copy the regular files of a sandbox folder into dest. Names are reduced to their base name: the sandbox is untrusted."""
        os.makedirs(dest, exist_ok=True); saved = []
        with tarfile.open(fileobj=io.BytesIO(self.pull_tar(folder))) as t:
            for m in t.getmembers():
                base = os.path.basename(m.name)
                if m.isfile() and base and not base.startswith("."):
                    with open(os.path.join(dest, base), "wb") as f:
                        f.write(t.extractfile(m).read())
                    saved.append(base)
        return saved

    def close(self):
        self._sh(["docker", "rm", "-f", self.name])


class LocalBox:
    """Host temp-directory sandbox implementing the exact `Box` interface (zero Docker overhead when build123d is local)."""

    def __init__(self, tag="local", image=None, cpus=None, memory=None, log=None, python=None):
        self.python = python or local_python_exe()
        self.workdir = tempfile.mkdtemp(prefix=f"cfmech-{tag}-")
        self.name = os.path.basename(self.workdir)

    def put(self, name, text):
        rel = os.path.normpath(str(name)).lstrip("/\\")
        dest = os.path.join(self.workdir, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w", encoding="utf-8") as f:
            f.write(text)

    def run(self, args, timeout=None):
        from .. import warm_kernel
        timeout = _tn.get("mech.sandbox.local_run.timeout_s") if timeout is None else timeout
        argv = list(args)
        is_py = bool(argv and argv[0] in ("python", "python3"))
        if is_py:
            argv[0] = self.python
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        started = time.monotonic()
        with activity.track("Local CAD sandbox", "tool", timeout):
            if is_py and warm_kernel.can_run_warm(argv[1:]):
                warm_res = warm_kernel.run_warm(
                    self.python, argv[1:], cwd=self.workdir, env=env, preload=("build123d",), timeout=timeout
                )
                if warm_res is not None:
                    rc, out = warm_res
                    return rc, out + stop_note(rc, time.monotonic() - started, timeout)
            try:
                r = subprocess.run(argv, cwd=self.workdir, env=env, capture_output=True, timeout=timeout, **NOWIN)
                out = (r.stdout + r.stderr).decode("utf-8", "replace")
                return r.returncode, out + stop_note(r.returncode, time.monotonic() - started, timeout)
            except subprocess.TimeoutExpired:
                return 124, "timed out after %ds" % timeout + stop_note(124, time.monotonic() - started, timeout)

    def pull_tar(self, folder):
        buf = io.BytesIO()
        src = os.path.join(self.workdir, folder)
        with tarfile.open(fileobj=buf, mode="w") as tf:
            if os.path.exists(src):
                tf.add(src, arcname=folder)
        return buf.getvalue()

    def push_tar(self, data):
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as tf:
            tf.extractall(self.workdir, filter="data")

    def save_folder(self, folder, dest):
        os.makedirs(dest, exist_ok=True)
        saved = []
        src = os.path.join(self.workdir, folder)
        if not os.path.isdir(src):
            return saved
        for root, _, files in os.walk(src):
            for fn in sorted(files):
                if fn.startswith("."):
                    continue
                shutil.copyfile(os.path.join(root, fn), os.path.join(dest, fn))
                saved.append(fn)
        return saved

    def close(self):
        shutil.rmtree(self.workdir, ignore_errors=True)
