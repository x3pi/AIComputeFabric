"""Python orchestrator invoking headless Blender 4.2 Cycles for `blueprint_3d` renders."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from typing import Any

from . import engine as E


def render_blueprint_archviz(
    project_dir: str,
    rev: str = "rev1",
    *,
    samples: int = 20,
    shots: tuple[str, ...] | list[str] = ("00_", "01_", "02_", "10_", "05_", "06_"),
    progress_cb=None,
) -> dict[str, Any]:
    """Render Cycles + OIDN exterior & interior showcase PNGs inside `revisions/<rev>/ai_architect/`."""
    blender = shutil.which("blender") or "/home/pi/.local/bin/blender"
    if not blender or not os.path.isfile(blender):
        return {"ok": False, "error": "Blender executable not found", "renders": []}

    from .dashboard import _ram_guard
    try:
        _ram_guard({"min_free_ram_gb": 6}, lambda _m: None, "Blender 4.2 Cycles ArchViz")
    except RuntimeError as exc:
        return {"ok": False, "error": str(exc), "renders": []}

    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    spath = os.path.join(rdir, "design_spec.json")
    if not os.path.isfile(spath):
        return {"ok": False, "error": "Missing design_spec.json", "renders": []}

    aa_dir = os.path.join(rdir, "ai_architect")
    os.makedirs(aa_dir, exist_ok=True)
    script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "blender_blueprint_viz.py")
    shots_csv = ",".join(str(s) for s in (shots or ("01_", "05_")))

    if callable(progress_cb):
        progress_cb("blender_cycles", 30, f"Blender 4.2 Cycles đang kết xuất ảnh ngoại & nội thất ({len(shots)} góc)...")

    cmd = [
        blender,
        "-b",
        "--factory-startup",
        "--python",
        script_path,
        "--",
        spath,
        aa_dir,
        str(max(12, int(samples))),
        shots_csv,
    ]
    from ..process_env import NOWIN
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180, **NOWIN)
    out_txt = (proc.stdout or "") + "\n" + (proc.stderr or "")
    if proc.returncode != 0 or "BP3D_VIZ_OK:" not in out_txt:
        return {
            "ok": False,
            "error": out_txt[-800:],
            "renders": [],
        }
    marker = out_txt.split("BP3D_VIZ_OK:", 1)[1].strip().splitlines()[0].strip()
    files = json.loads(marker)
    if callable(progress_cb):
        progress_cb("finalize", 96, f"Hoàn tất kết xuất {len(files)} ảnh Photorealistic Cycles.")
    return {
        "ok": True,
        "rev": rev,
        "renders": files,
    }
