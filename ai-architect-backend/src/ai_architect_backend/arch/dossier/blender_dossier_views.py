"""Host-side batch orchestrator invoking Blender Cycles OPTIX for real 3D Dossier cutaway renders."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from typing import Any

from .arch_details import cluster_unique_stairs, cluster_unique_wcs
from .render_bridge import spec_render_hash

_WORKER_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_blender_dossier_worker.py")


def _all_wc_targets(spec: dict[str, Any]) -> list[dict[str, Any]]:
    from ..mep_drawings.plumbing_sheets import _collect_unique_wcs

    by_id: dict[str, dict[str, Any]] = {}
    for wc in cluster_unique_wcs(spec):
        wid = str(wc.get("wc_id") or "")
        if wid:
            by_id[wid] = wc
    for wi in _collect_unique_wcs(spec):
        sp = wi.get("space") or {}
        wid = str(sp.get("id") or "")
        if wid and wid not in by_id:
            by_id[wid] = {"wc_id": wid, "space": sp}
    return list(by_id.values())


def _occupied_storeys(spec: dict[str, Any]) -> list[str]:
    out = []
    for s in spec.get("storeys") or []:
        if not isinstance(s, dict):
            continue
        sid = str(s.get("id") or "")
        if s.get("is_roof") or sid.upper().startswith("R"):
            continue
        if sid:
            out.append(sid)
    return out or ["F1"]


def expected_view_names(spec: dict[str, Any]) -> list[str]:
    """Return every 3D view key required for Architectural & MEP dossiers."""
    views = ["persp_45_left", "persp_45_right", "exploded_storeys"]
    for sid in _occupied_storeys(spec):
        views.append(f"plan_color_{sid}")
        views.append(f"iso_3d_{sid}")
    for wc in _all_wc_targets(spec):
        wid = str(wc.get("wc_id") or "WC1")
        views.extend([f"wc_3d_{wid}", f"wc_mep_drain_{wid}", f"wc_mep_supply_{wid}"])
    for stc in cluster_unique_stairs(spec):
        tid = str(stc.get("stair_id") or "STAIR-F1-F2")
        views.extend([f"stair_3d_{tid}_cam1", f"stair_3d_{tid}_cam2"])
    views.extend(["mep_3d_drainage", "mep_3d_supply", "mep_3d_elec", "mep_3d_hvac"])
    return views


def ensure_dossier_3d_renders(
    spec: dict[str, Any],
    rev_dir: str | None,
    *,
    force: bool = False,
    samples: int = 24,
    views: list[str] | None = None,
    timeout_s: int = 360,
) -> dict[str, str]:
    """Ensure cached Cycles OPTIX PNGs exist in `<rev_dir>/dossier_renders/<sha256>/`; no-op when cached."""
    if not rev_dir or not os.path.isdir(rev_dir):
        return {}
    if os.environ.get("DOSSIER_FAST_VECTOR_3D", "0") == "1":
        return {}

    blend_path = os.path.join(rev_dir, "sovereign_studio", "scene.blend")
    brief_path = os.path.join(rev_dir, "sovereign_studio", "brief.json")
    blender_exe = shutil.which("blender") or ("/home/pi/.local/bin/blender" if os.path.isfile("/home/pi/.local/bin/blender") else None)
    if not (os.path.isfile(blend_path) and os.path.isfile(brief_path) and blender_exe and os.path.isfile(_WORKER_SCRIPT)):
        return {}

    h = spec_render_hash(spec)
    cache_dir = os.path.join(rev_dir, "dossier_renders", h)
    os.makedirs(cache_dir, exist_ok=True)

    target_views = views or expected_view_names(spec)
    out_map: dict[str, str] = {}
    missing: list[str] = []
    for vn in target_views:
        fp = os.path.join(cache_dir, f"{vn}.png")
        if (not force) and os.path.isfile(fp) and os.path.getsize(fp) > 1024:
            out_map[vn] = fp
        else:
            missing.append(vn)

    if not missing:
        return out_map

    wcs = _all_wc_targets(spec)
    stairs = cluster_unique_stairs(spec)
    with tempfile.NamedTemporaryFile("w", suffix="_dossier_spec.json", delete=False, encoding="utf-8") as tf:
        json.dump(spec, tf, ensure_ascii=False)
        spec_tmp = tf.name

    try:
        cmd = [
            blender_exe,
            "--background",
            blend_path,
            "--python",
            _WORKER_SCRIPT,
            "--",
            "--spec",
            spec_tmp,
            "--brief",
            brief_path,
            "--out",
            cache_dir,
            "--views",
            ",".join(missing),
            "--samples",
            str(int(samples)),
            "--wcs-json",
            json.dumps(wcs, ensure_ascii=False),
            "--stairs-json",
            json.dumps(stairs, ensure_ascii=False),
        ]
        subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
    except Exception:
        pass
    finally:
        try:
            os.remove(spec_tmp)
        except OSError:
            pass

    for vn in target_views:
        fp = os.path.join(cache_dir, f"{vn}.png")
        if os.path.isfile(fp) and os.path.getsize(fp) > 1024:
            out_map[vn] = fp
    return out_map


__all__ = ["ensure_dossier_3d_renders", "expected_view_names"]
