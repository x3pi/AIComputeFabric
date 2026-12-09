"""Sandbox runner for `cadfabric arch` (`cadfabric-arch` Docker container OR isolated `.venv-arch` `LocalBox`)."""
import os
import subprocess
import sys
from ..cq_backend import NOWIN
from ..mech import sandbox as mech_sandbox

ARCH_IMAGE = os.environ.get("CADFABRIC_ARCH_IMAGE", "cadfabric-arch")


def _pkg_root():
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def host_package_path(src_root: str) -> str:
    """The directory to put first on the arch kernel's PYTHONPATH so it imports THIS cadfabric (the host's).
    Repo checkout: the `src` dir. Installed wheel (src_root = site-packages): a shim dir holding only a link to the
    host's `cadfabric` package — the arch venv may carry its own older cadfabric (it did: 0.29.1 under 0.31.x),
    and the whole host site-packages must not shadow the arch venv's numpy / ifcopenshell. Copy when links fail."""
    if not src_root.endswith(("site-packages", "dist-packages")):
        return src_root
    import shutil
    from .. import __version__
    pkg = os.path.join(src_root, "cadfabric")
    shim = os.path.join(os.path.expanduser("~"), ".cache", "cadfabric", "arch-pkg-" + __version__ + "-" + str(abs(hash(pkg)) % 10 ** 8))
    target = os.path.join(shim, "cadfabric")
    if not os.path.exists(target):
        os.makedirs(shim, exist_ok=True)
        try:
            os.symlink(pkg, target, target_is_directory=True)
        except (OSError, NotImplementedError):
            shutil.copytree(pkg, target, ignore=shutil.ignore_patterns("__pycache__"))
    return shim


def local_arch_python():
    """Locate isolated Python interpreter containing `ifcopenshell` + `shapely` + `ezdxf`."""
    candidates = []
    if os.environ.get("CADFABRIC_ARCH_PYTHON"):
        candidates.append(os.environ["CADFABRIC_ARCH_PYTHON"])
    venv_name = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    candidates.append(os.path.join(_pkg_root(), ".venv-arch", venv_name))
    candidates.append(os.path.expanduser(os.path.join("~/.local/share/cadfabric-arch", venv_name)))
    candidates.append(sys.executable)
    for exe in candidates:
        if exe and os.path.isfile(exe):
            try:
                r = subprocess.run(
                    [exe, "-c", "import ifcopenshell, shapely, ezdxf"],
                    capture_output=True,
                    timeout=10,
                    **NOWIN,
                )
                if r.returncode == 0:
                    return exe
            except (OSError, subprocess.TimeoutExpired):
                continue
    return None


def ensure_arch_image(image=None, log=None):
    img = image or ARCH_IMAGE
    rc, _, _ = mech_sandbox.Box._sh(["docker", "image", "inspect", img], timeout=20)
    if rc == 0:
        return img
    df_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Dockerfile")
    with open(df_path, "rb") as f:
        df_bytes = f.read()
    if log:
        log("Building Docker sandbox '%s'..." % img)
    rc, out, _ = mech_sandbox.Box._sh(["docker", "build", "-t", img, "-"], data=df_bytes, timeout=1200)
    if rc != 0:
        raise RuntimeError("Failed to build Docker image %r: %s" % (img, out[-400:]))
    return img


class ArchDockerBox(mech_sandbox.Box):
    def __init__(self, tag="arch", image=None, cpus=None, memory="6g", log=None):
        img = ensure_arch_image(image or ARCH_IMAGE, log=log)
        super().__init__(tag=tag, image=img, cpus=cpus, memory=memory, log=log)


class ArchLocalBox(mech_sandbox.LocalBox):
    def __init__(self, tag="archlocal", image=None, cpus=None, memory=None, log=None, python=None):
        py = python or local_arch_python()
        if not py:
            raise RuntimeError(
                "No local Python with `ifcopenshell`, `shapely`, and `ezdxf` found. "
                "Set CADFABRIC_ARCH_PYTHON or run `cadfabric arch setup`."
            )
        super().__init__(tag=tag, python=py)
        # Works identically whether running from repo `src/cadfabric` or installed wheel `site-packages/cadfabric`
        self.src_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    def run(self, args, timeout=600):
        from .. import warm_kernel
        argv = list(args)
        is_py = bool(argv and argv[0] in ("python", "python3"))
        if is_py:
            argv[0] = self.python
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        # always the host's cadfabric (never the arch venv's own copy, which can be older)
        existing = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = host_package_path(self.src_root) + (os.pathsep + existing if existing else "")
        if is_py and warm_kernel.can_run_warm(argv[1:]):
            warm_res = warm_kernel.run_warm(
                self.python,
                argv[1:],
                cwd=self.workdir,
                env=env,
                preload=("ifcopenshell", "shapely", "ezdxf"),
                timeout=timeout,
            )
            if warm_res is not None and warm_res[0] <= 128:
                return warm_res
        try:
            r = subprocess.run(argv, cwd=self.workdir, env=env, capture_output=True, timeout=timeout, **NOWIN)
            return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace")
        except subprocess.TimeoutExpired:
            return 124, "timed out after %ds" % timeout


def get_arch_box_cls(backend="auto", log=None):
    mode = str(backend or os.environ.get("CADFABRIC_ARCH_BACKEND") or "auto").strip().lower()
    if mode == "local":
        return ArchLocalBox
    if mode == "docker":
        return ArchDockerBox
    if mode == "auto":
        if local_arch_python():
            return ArchLocalBox
        if mech_sandbox.docker_available():
            return ArchDockerBox
        raise RuntimeError("Neither `.venv-arch` nor Docker is available for `cadfabric arch`.")
    raise ValueError("Unknown arch sandbox backend %r" % backend)

