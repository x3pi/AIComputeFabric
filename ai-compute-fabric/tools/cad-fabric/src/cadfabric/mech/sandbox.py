"""A throw-away Docker container without network. Files travel through `docker exec`, so no host folder is mounted."""
import io, os, shutil, subprocess, tarfile, time, uuid
from .. import activity
from ..cq_backend import NOWIN

IMAGE = os.environ.get("CADFABRIC_MECH_IMAGE", "cadfabric-mech")
_READY_IMAGES = set()


def ensure_image(image=None, log=None):
    """Ensure the sandbox Docker image exists locally; auto-build from bundled Dockerfile if missing."""
    img = image or IMAGE
    if img in _READY_IMAGES:
        return img
    if not shutil.which("docker"):
        raise RuntimeError("Chưa cài Docker trên máy này. Chế độ Cơ khí (`mech`) cần Docker đang chạy (Ubuntu: cài docker.io; Windows: bật Docker Desktop Linux containers).")
    rc, out, _ = Box._sh(["docker", "image", "inspect", img], timeout=30)
    if rc == 0:
        _READY_IMAGES.add(img)
        return img
    low = out.lower()
    if any(k in low for k in ("cannot connect to the docker daemon", "is the docker daemon running", "permission denied", "error during connect")):
        raise RuntimeError("Không kết nối được Docker daemon (hãy bật Docker hoặc kiểm tra quyền nhóm docker): " + out[-300:])
    if log:
        log("Đang khởi tạo ảnh sandbox Docker '%s' (chỉ chạy 1 lần đầu, mất ~1–2 phút)..." % img)
    df_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Dockerfile")
    with open(df_path, "rb") as f:
        df_bytes = f.read()
    with activity.track("Docker tạo sandbox (chỉ lần đầu, cần mạng)", "tool", 900):
        rc, out, _ = Box._sh(["docker", "build", "-t", img, "-"], data=df_bytes, timeout=900)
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
    def _sh(argv, data=None, timeout=600):
        try:
            r = subprocess.run(argv, input=data, capture_output=True, timeout=timeout, **NOWIN)
        except subprocess.TimeoutExpired:
            return 124, "timed out after %ds" % timeout, b""
        return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace"), r.stdout

    def put(self, name, text):
        rc, out, _ = self._sh(["docker", "exec", "-i", self.name, "sh", "-c", 'cat > "/home/cad/work/$1"', "sh", name], text.encode("utf-8"))
        if rc:
            raise RuntimeError(out)

    def run(self, args, timeout=600):
        """args: argv list run in the work folder -> (returncode, combined output)."""
        with activity.track("Sandbox đang dựng và kiểm tra", "tool", timeout):
            started = time.monotonic()
            rc, out, _ = self._sh(["docker", "exec", "-w", "/home/cad/work", self.name, "timeout", "-k", "5", str(timeout)] + list(args), timeout=timeout + 30)
        return rc, out + stop_note(rc, time.monotonic() - started, timeout)

    def pull_tar(self, folder):
        rc, out, data = self._sh(["docker", "exec", self.name, "tar", "-C", "/home/cad/work", "-cf", "-", folder])
        if rc:
            raise RuntimeError(out[-400:])
        return data

    def push_tar(self, data):
        rc, out, _ = self._sh(["docker", "exec", "-i", self.name, "tar", "-C", "/home/cad/work", "-xf", "-"], data)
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
