"""Fast Headless Blender Self-Inspection Runner (`sovereign_3d_inspector.py`).

Executes lightweight quantitative checks on an existing `scene.blend` or Sovereign workspace
in ~2-4 seconds (zero Cycles rendering required):
  1. `inspect_interior_collisions_3d`: BVHTree furniture-vs-wall & furniture-vs-furniture overlap.
  2. `verify_window_sightlines`: Camera-ray & cone foliage obstruction audit.
  3. `audit_scene_materials_pbr`: Principled BSDF PBR / UV coverage / accidental flat-white audit.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from typing import Any

from ..process_env import NOWIN
from . import sovereign_agent_studio as SAS


_INSPECT_SCRIPT = '''import json, os, sys, bpy
sdir = os.path.dirname(os.path.abspath(sys.argv[-1]))
argv = sys.argv[sys.argv.index("--") + 1:]
out_json = argv[0]
checks = set(argv[1].split(",")) if len(argv) > 1 and argv[1] else {"collisions", "sightlines", "materials", "parity"}
blend_dir = os.path.dirname(bpy.data.filepath) if bpy.data.filepath else sdir
if blend_dir not in sys.path:
    sys.path.insert(0, blend_dir)
import scene_core as SC  # noqa: E402

brief_p = os.path.join(blend_dir, "brief.json")
spec_p = os.path.join(os.path.dirname(blend_dir), "design_spec.json")
spec = {}
if os.path.isfile(spec_p):
    with open(spec_p, encoding="utf-8") as sf:
        spec = json.load(sf) or {}
brief = {}
if os.path.isfile(brief_p):
    with open(brief_p, encoding="utf-8") as bf:
        brief = json.load(bf) or {}

col_struct = bpy.data.collections.get("Sov_Structure")
col_facade = bpy.data.collections.get("Sov_Facade")
col_light = bpy.data.collections.get("Sov_Lighting")
col_interior = bpy.data.collections.get("Sov_Interior")
col_land = bpy.data.collections.get("Sov_LandscapeInterior")
col_bim = bpy.data.collections.get("BIM_OpenBIM_Core")
all_geo = [c for c in (col_struct, col_facade, col_interior, col_land, col_bim) if c is not None]

result = {"ok": True, "blend_path": bpy.data.filepath}
if "collisions" in checks:
    result["collisions"] = SC.inspect_interior_collisions_3d(
        [c for c in (col_interior, col_land, col_bim) if c is not None],
        [c for c in (col_struct, col_bim) if c is not None],
    )
    if not result["collisions"].get("ok", True):
        result["ok"] = False

if "sightlines" in checks:
    pcore = brief.get("primary_core") or {"cx": 0.0, "cz": 0.0, "sx": 8.0, "sz": 8.0, "y0": 0.2}
    cx, cz, sx, sz, y0 = float(pcore["cx"]), float(pcore["cz"]), float(pcore["sx"]), float(pcore["sz"]), float(pcore["y0"])
    fh = float(brief.get("floor_height_m") or 3.4)
    floors = max(1, int(brief.get("floors") or 1))
    span_y = max(3.5, floors * fh + 0.9)
    front_z = cz + sz * 0.5
    hero_dist = max(11.5, span_y * 1.85, sx * 1.75)
    eye_y = 1.60 if floors == 1 else 2.10
    hero_tgt = (cx, y0 + span_y * (0.44 if floors == 1 else 0.48), cz + sz * (0.16 if floors == 1 else 0.12))
    front_x = cx if floors == 1 else (cx + max(1.1, sx * 0.20))
    cams = {
        "front": ((front_x, eye_y, front_z + hero_dist), hero_tgt),
        "angle34": ((cx + max(6.0, sx * 1.15, span_y * 0.62), eye_y + 0.6, front_z + hero_dist * 0.88), hero_tgt),
        "aerial": ((cx - max(7.5, sx * 1.35), y0 + max(5.8, span_y * 1.35), front_z + hero_dist * 0.95), (cx, y0 + span_y * 0.40, cz)),
    }
    result["sightlines"] = SC.verify_window_sightlines(cams, [c for c in (col_land,) if c is not None], pcore)

if "materials" in checks:
    result["materials"] = SC.audit_scene_materials_pbr(all_geo)

if "parity" in checks:
    result["parity_2d_3d"] = SC.verify_2d_3d_geometric_parity(
        [c for c in (col_struct,) if c is not None],
        [c for c in (col_facade,) if c is not None],
        [c for c in (col_interior,) if c is not None],
        [c for c in (col_light,) if c is not None],
        [c for c in (col_bim,) if c is not None],
        brief,
    )
    if not result["parity_2d_3d"].get("ok", True):
        result["ok"] = False

if "element_parity" in checks:
    result["element_parity"] = SC.audit_2d_3d_element_parity(
        [c for c in (col_struct,) if c is not None],
        [c for c in (col_facade,) if c is not None],
        [c for c in (col_interior,) if c is not None],
        [c for c in (col_bim,) if c is not None],
        brief,
        spec,
    )
    if not result["element_parity"].get("ok", True):
        result["ok"] = False

with open(out_json, "w", encoding="utf-8") as of:
    json.dump(result, of, ensure_ascii=False, indent=2)
print("SOVEREIGN_INSPECT_OK:" + json.dumps({"ok": result["ok"]}, ensure_ascii=False))
'''


def resolve_blend_path(project_dir: str, rev: str = "rev1", blend_path: str | None = None) -> str:
    if blend_path and os.path.isfile(blend_path):
        return os.path.abspath(blend_path)
    rdir = os.path.abspath(os.path.join(project_dir, "revisions", rev))
    for cand in (
        os.path.join(rdir, "sovereign_studio", "scene.blend"),
        os.path.join(rdir, "build", "architecture_studio.blend"),
    ):
        if os.path.isfile(cand):
            return os.path.abspath(cand)
    raise FileNotFoundError(f"Không tìm thấy file .blend trong {rdir}")


def inspect_sovereign_blend(
    project_dir: str,
    rev: str = "rev1",
    *,
    checks: tuple[str, ...] = ("collisions", "sightlines", "materials", "parity"),
    blend_path: str | None = None,
    timeout_s: int = 60,
) -> dict[str, Any]:
    """Run headless Blender inspection checks (`collisions`, `sightlines`, `materials`, `parity`) on a `.blend` scene."""
    bpath = resolve_blend_path(project_dir, rev, blend_path)
    sdir = os.path.dirname(bpath)
    sc_path = os.path.join(sdir, "scene_core.py")
    needs_sync = not os.path.isfile(sc_path)
    if not needs_sync:
        with open(sc_path, encoding="utf-8") as _sf:
            sc_txt = _sf.read()
            needs_sync = ("verify_2d_3d_geometric_parity" not in sc_txt) or ("audit_2d_3d_element_parity" not in sc_txt)
    if needs_sync:
        with open(sc_path, "w", encoding="utf-8") as f:
            f.write(SAS._SCENE_CORE_SRC)

    blender = shutil.which("blender") or "/home/pi/.local/bin/blender"
    if not blender or not os.path.isfile(blender):
        raise RuntimeError("Blender 4.2 executable not found")

    with tempfile.TemporaryDirectory(prefix="aa_3d_inspect_") as td:
        py_p = os.path.join(td, "inspect_blend.py")
        out_p = os.path.join(td, "inspect_out.json")
        with open(py_p, "w", encoding="utf-8") as f:
            f.write(_INSPECT_SCRIPT)
        cmd = [
            blender, "-b", "--factory-startup", bpath, "--python", py_p, "--",
            out_p, ",".join(checks),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=int(timeout_s), **NOWIN)
        if proc.returncode != 0 or not os.path.isfile(out_p):
            out = (proc.stdout or "") + "\n" + (proc.stderr or "")
            raise RuntimeError(f"Blender 3D self-inspection failed (rc={proc.returncode}): {out[-600:]}")
        with open(out_p, encoding="utf-8") as f:
            return json.load(f)
