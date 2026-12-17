"""Python orchestrator invoking Warm Blender OPTIX Daemon (with cold fallback) for `blueprint_3d` renders."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from typing import Any

from . import engine as E
from . import warm_blender_client


def render_blueprint_archviz(
    project_dir: str,
    rev: str = "rev1",
    *,
    samples: int = 20,
    shots: tuple[str, ...] | list[str] = ("00_", "01_", "02_", "10_", "05_", "06_"),
    mode: str = "fast_preview",
    upscale_2x: bool = False,
    use_warm: bool = True,
    delta_ops: list[dict[str, Any]] | None = None,
    progress_cb=None,
) -> dict[str, Any]:
    """Render Cycles OPTIX + OIDN exterior & interior showcase PNGs inside `revisions/<rev>/ai_architect/`."""
    blender = shutil.which("blender") or "/home/pi/.local/bin/blender"
    if not blender or not os.path.isfile(blender):
        return {"ok": False, "error": "Blender executable not found", "renders": []}

    from .dashboard import _ram_guard
    try:
        _ram_guard({"min_free_ram_gb": 4}, lambda _m: None, "Blender 4.2 Cycles ArchViz")
    except RuntimeError as exc:
        return {"ok": False, "error": str(exc), "renders": []}

    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    spath = os.path.join(rdir, "design_spec.json")
    if not os.path.isfile(spath):
        return {"ok": False, "error": "Missing design_spec.json", "renders": []}

    aa_dir = os.path.join(rdir, "ai_architect")
    os.makedirs(aa_dir, exist_ok=True)
    req_shots = [str(s) for s in (shots or ("01_", "05_"))]

    if use_warm and warm_blender_client.is_warm_blender_enabled():
        if callable(progress_cb):
            progress_cb("blender_cycles", 30, f"Warm Blender OPTIX đang kết xuất ({len(req_shots)} góc, {mode})...")
        try:
            warm_res = warm_blender_client.render_blueprint_warm(
                spath,
                aa_dir,
                samples=samples,
                shots=req_shots,
                mode=mode,
                upscale_2x=upscale_2x,
                delta_ops=delta_ops,
            )
            if callable(progress_cb):
                progress_cb("finalize", 96, f"Hoàn tất kết xuất Warm OPTIX {len(warm_res['renders'])} ảnh.")
            gpu_info = warm_res.get("gpu_info") or {}
            return {
                "ok": True,
                "rev": rev,
                "renders": warm_res["renders"],
                "warm_hit": True,
                "scene_reused": bool(warm_res.get("scene_reused", False)),
                "applied_deltas": int(warm_res.get("applied_deltas", 0)),
                "device": gpu_info.get("device", "GPU"),
                "backend": gpu_info.get("backend", "OPTIX"),
                "gpu_names": gpu_info.get("gpu_names", []),
                "mode": warm_res.get("mode", mode),
                "samples": warm_res.get("samples", samples),
                "upscale_2x": bool(upscale_2x),
                "elapsed_ms": warm_res.get("elapsed_ms", 0.0),
                "blender_ms": warm_res.get("blender_ms", 0.0),
            }
        except Exception:
            # Fall back to cold subprocess safely if warm daemon is unavailable
            pass

    t0 = time.perf_counter()
    script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "blender_blueprint_viz.py")
    shots_csv = ",".join(req_shots)

    if callable(progress_cb):
        progress_cb("blender_cycles", 30, f"Blender 4.2 Cycles đang kết xuất ảnh ngoại & nội thất ({len(req_shots)} góc)...")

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
        str(mode),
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
    if upscale_2x and str(mode).strip().lower() != "final":
        for p in files:
            if os.path.isfile(p):
                warm_blender_client.upscale_png_2x_local(p)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    if callable(progress_cb):
        progress_cb("finalize", 96, f"Hoàn tất kết xuất {len(files)} ảnh Photorealistic Cycles.")
    return {
        "ok": True,
        "rev": rev,
        "renders": files,
        "warm_hit": False,
        "scene_reused": False,
        "device": "GPU",
        "backend": "COLD_OPTIX",
        "mode": mode,
        "samples": samples,
        "upscale_2x": bool(upscale_2x),
        "elapsed_ms": elapsed_ms,
    }
