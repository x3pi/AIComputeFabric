"""Architecture-mode environment: what it needs, a real check (every module imported, Blender found), and a one-command install.

The installers only bring the mechanical stack (cadquery). Architecture / BIM runs in a separate Python (a venv, or the Docker sandbox)
that must hold the libraries below; before this module `arch setup` only tried three of them and `doctor` did not look at all.
"""
import json
import os
import subprocess
import sys

from .. import tunables as _tn

NOWIN = {"creationflags": 0x08000000} if os.name == "nt" else {}

# (import name, pip requirement, needed for, hard=True means the architecture pipeline cannot run without it)
REQUIRED = [
    ("ifcopenshell", "ifcopenshell>=0.8.0", "IFC model", True),
    ("ifctester", "ifctester>=0.8.0", "IDS/IFC checks", True),
    ("shapely", "shapely>=2.0", "geometry and regulation gates", True),
    ("ezdxf", "ezdxf>=1.3", "DXF/plan drawings", True),
    ("numpy", "numpy>=1.26", "geometry, clash, sun study", True),
    ("openpyxl", "openpyxl>=3.1", "cost workbook (xlsx)", True),
    ("reportlab", "reportlab>=4.0", "PDF drawings and reports", True),
    ("PIL", "pillow>=10.0", "image post-processing", True),
    ("pygltflib", "pygltflib>=1.16", "3D viewer (GLB)", True),
    ("ortools", "ortools>=9.10", "automatic space layout", False),
    ("build123d", "build123d>=0.13.0", "detail solids (STEP)", False),
]


def default_target() -> str:
    if os.name == "nt":
        return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "cadfabric-arch")
    return os.path.expanduser("~/.local/share/cadfabric-arch")


def _py_in(venv: str) -> str:
    return os.path.join(venv, "Scripts", "python.exe") if os.name == "nt" else os.path.join(venv, "bin", "python")


_PROBE = (
    "import importlib, json, sys\n"
    "out = {}\n"
    "for m in json.loads(sys.argv[1]):\n"
    "    try:\n"
    "        mod = importlib.import_module(m)\n"
    "        out[m] = {'ok': True, 'version': str(getattr(mod, '__version__', '') or '')}\n"
    "    except Exception as e:\n"
    "        out[m] = {'ok': False, 'error': type(e).__name__ + ': ' + str(e)[:160]}\n"
    "print(json.dumps(out))\n"
)


def probe(py: str, timeout: int = None) -> dict:
    """Import every required module in interpreter `py` -> {module: {ok, version|error}}."""
    r = subprocess.run([py, "-c", _PROBE, json.dumps([m for m, *_ in REQUIRED])], capture_output=True, text=True, timeout=timeout or _tn.get("arch.env_check.probe_timeout_s"), **NOWIN)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout or "probe failed")[-300:])
    return json.loads(r.stdout.strip().splitlines()[-1])


def find_blender() -> str:
    try:
        from .engine import _resolve_blender
        return _resolve_blender()
    except Exception:  # noqa: BLE001
        return ""


def check(py: str = None, blender: str = None) -> dict:
    """-> {python, modules: [{module, pip, needed_for, hard, ok, version|error}], blender, ok_hard, ok_all, missing_hard, missing_optional}.
    py=None looks for the same interpreter the pipeline will use (sandbox.local_arch_python): none found -> python None and every hard module missing."""
    if py is None:
        from . import sandbox
        py = sandbox.local_arch_python()
        if py is None:
            for cand in (os.environ.get("CADFABRIC_ARCH_PYTHON"), _py_in(default_target())):     # the one that exists but is incomplete, to report what is missing
                if cand and os.path.isfile(cand):
                    py = cand
                    break
    rows, res = [], {}
    if py:
        try:
            res = probe(py)
        except Exception as e:  # noqa: BLE001
            res = {m: {"ok": False, "error": "probe: " + str(e)[:120]} for m, *_ in REQUIRED}
    for mod, pip, why, hard in REQUIRED:
        r = res.get(mod) or {"ok": False, "error": "no arch Python found"}
        rows.append({"module": mod, "pip": pip, "needed_for": why, "hard": hard, **r})
    bl = blender if blender is not None else find_blender()
    miss_h = [r["module"] for r in rows if r["hard"] and not r["ok"]]
    miss_o = [r["module"] for r in rows if not r["hard"] and not r["ok"]]
    return {"python": py, "modules": rows, "blender": bl or None, "ok_hard": not miss_h, "ok_all": not miss_h and not miss_o,
            "missing_hard": miss_h, "missing_optional": miss_o}


def report(rep: dict, line=print) -> int:
    """Print the check; exit code 0 only when every hard module imports. Blender is advice (renders need it)."""
    line("arch Python: %s" % (rep["python"] or "NOT FOUND (run: cadfabric arch setup --install)"))
    for r in rep["modules"]:
        tag = "OK  " if r["ok"] else ("FAIL" if r["hard"] else "WARN")
        line("%s %-13s %-34s %s" % (tag, r["module"], r["needed_for"], r.get("version") or r.get("error") or ""))
    line("%s %-13s %s" % ("OK  " if rep["blender"] else "WARN", "blender", rep["blender"] or "not found: renders/video need Blender 4.x (set `blender` in config.json)"))
    if rep["missing_hard"]:
        line("-> missing: %s. Fix: cadfabric arch setup --install" % ", ".join(rep["missing_hard"]))
    return 0 if rep["ok_hard"] else 1


def install(target: str = None, wheelhouse: str = None, log=print, python: str = None) -> dict:
    """Create the architecture venv at `target` (default: the folder the app already looks in) and install REQUIRED into it.
    wheelhouse=<dir of .whl> installs offline (--no-index); otherwise pip downloads. Safe to re-run (adds what is missing)."""
    target = os.path.abspath(target or default_target())
    py = _py_in(target)
    if not os.path.isfile(py):
        log("creating %s ..." % target)
        r = subprocess.run([python or sys.executable, "-m", "venv", target], capture_output=True, text=True, timeout=_tn.get("arch.env_check.venv_timeout_s"), **NOWIN)
        if r.returncode != 0:
            raise RuntimeError("venv failed: " + (r.stderr or r.stdout)[-300:] + (" (an embeddable/bundled Python cannot create venvs: point --python at a full Python 3.10+ or use the Docker sandbox: cadfabric arch setup --backend docker)" if os.name == "nt" else ""))
    reqs = [pip for _m, pip, _w, _h in REQUIRED]
    cmd = [py, "-m", "pip", "install", "--disable-pip-version-check", "--quiet"]
    cmd += (["--no-index", "--find-links", os.path.abspath(wheelhouse)] if wheelhouse else []) + reqs
    log("installing %d packages%s ..." % (len(reqs), " from " + wheelhouse if wheelhouse else " (needs Internet)"))
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=_tn.get("arch.env_check.pip_timeout_s"), **NOWIN)
    if r.returncode != 0:
        raise RuntimeError("pip failed: " + (r.stderr or r.stdout)[-500:])
    rep = check(py=py)
    rep["target"] = target
    return rep
