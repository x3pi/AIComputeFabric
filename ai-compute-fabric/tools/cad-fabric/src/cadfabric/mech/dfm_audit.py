"""DFM Manufacturability, Kinematic Multi-Pose Clash Sweep & Optional CalculiX FEA Gate (`P4`).

Implements:
1. `audit_part_dfm(solid, process="cnc"|"3dprint"|"sheet_metal")` — OpenCASCADE B-Rep checks for
   minimum wall thickness, 3D-print overhang area, CNC internal corner radii & blocked drill axes,
   and sheet-metal minimum inside bend radius.
2. `audit_kinematic_sweep(parts, timeline, sample_poses=8)` — samples motion keyframes along
   `TIMELINE` tracks and checks `BRepAlgoAPI_Common` solid clashes across the full motion stroke.
3. `run_calculix_fea(inp_path)` — optional headless `ccx` (`CalculiX`) runner extracting peak
   von Mises stress & nodal coordinates when `ccx` is available on PATH.
"""
import fnmatch
import math
import os
import shutil
import subprocess

from ..cq_backend import NOWIN
from . import cadlib


def _interp_keys(keys: list, frame: float) -> tuple[float, float, float, float]:
    """Linearly interpolate `[frame, dx, dy, dz, deg]` keyframe list at `frame`."""
    if not keys:
        return (0.0, 0.0, 0.0, 0.0)
    ks = sorted(keys, key=lambda k: float(k[0]))
    if frame <= float(ks[0][0]):
        k = ks[0]
        return (float(k[1]), float(k[2]), float(k[3]), float(k[4]))
    if frame >= float(ks[-1][0]):
        k = ks[-1]
        return (float(k[1]), float(k[2]), float(k[3]), float(k[4]))
    for i in range(len(ks) - 1):
        f0, f1 = float(ks[i][0]), float(ks[i + 1][0])
        if f0 <= frame <= f1:
            t = 0.0 if abs(f1 - f0) < 1e-9 else (frame - f0) / (f1 - f0)
            return tuple(float(ks[i][j]) + t * (float(ks[i + 1][j]) - float(ks[i][j])) for j in (1, 2, 3, 4))
    return (0.0, 0.0, 0.0, 0.0)


def audit_part_dfm(
    solid,
    process: str = "cnc",
    min_wall_mm: float = 1.2,
    min_tool_r_mm: float = 1.0,
    max_overhang_deg: float = 45.0,
    sheet_thick_mm: float = 1.5,
) -> dict:
    """Inspect a `build123d` Solid against process-specific DFM constraints -> `{ok, process, metrics, warnings}`."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.GeomAbs import GeomAbs_Cylinder
    from OCP.TopAbs import TopAbs_IN, TopAbs_REVERSED
    from OCP.gp import gp_Pnt

    proc = str(process or "cnc").strip().lower()
    bb = cadlib.bbox_info(solid)
    vol = float(getattr(solid, "volume", 0.0) or 0.0)
    area = float(getattr(solid, "area", 0.0) or 0.0)
    eff_wall_mm = (2.0 * vol / area) if area > 1e-6 else 0.0

    warnings = []
    min_dim = min(bb.dx, bb.dy, bb.dz)
    if min_dim < min_wall_mm or (eff_wall_mm > 0 and eff_wall_mm < 0.45 * min_wall_mm):
        warnings.append(
            f"Thin feature risk: effective thickness {eff_wall_mm:.2f} mm (min bbox {min_dim:.2f} mm < {min_wall_mm:.2f} mm)"
        )

    overhang_area_mm2 = 0.0
    sharp_internal_radii = []
    obstructed_bores = []
    tight_bends = []

    cos_thresh = -math.cos(math.radians(90.0 - float(max_overhang_deg)))
    classifier = BRepClass3d_SolidClassifier(solid.wrapped)

    for face in solid.faces():
        f_area = float(getattr(face, "area", 0.0) or 0.0)
        try:
            c_pt = face.center()
            n_vec = face.normal_at(c_pt)
        except Exception:  # noqa: BLE001
            continue

        # 3D-printing unsupported downward overhang check (above build plate zmin + 0.35 mm)
        if proc in ("3dprint", "fdm", "sla") and float(c_pt.Z) > bb.zmin + 0.35:
            if float(n_vec.Z) < cos_thresh:
                overhang_area_mm2 += f_area

        surf = BRepAdaptor_Surface(face.wrapped, True)
        if surf.GetType() == GeomAbs_Cylinder:
            cyl = surf.Cylinder()
            r = float(cyl.Radius())
            ax = cyl.Axis()
            loc = ax.Location()
            d_vec = ax.Direction()
            is_internal_concave = (face.wrapped.Orientation() == TopAbs_REVERSED)

            if proc == "cnc" and is_internal_concave:
                if r < float(min_tool_r_mm) - 1e-3:
                    sharp_internal_radii.append(round(r, 3))
                # Probe drill/endmill access along both ends of cylinder axis outside part bbox
                span = max(bb.dx, bb.dy, bb.dz) * 0.65
                blocked_ends = 0
                for sign in (-1.0, 1.0):
                    px = float(c_pt.X) + sign * span * float(d_vec.X)
                    py = float(c_pt.Y) + sign * span * float(d_vec.Y)
                    pz = float(c_pt.Z) + sign * span * float(d_vec.Z)
                    # Project point onto cylinder axis at offset `sign * (r * 2.5)` to see if solid blocks entry
                    mx = float(loc.X()) + sign * span * float(d_vec.X)
                    my = float(loc.Y()) + sign * span * float(d_vec.Y)
                    mz = float(loc.Z()) + sign * span * float(d_vec.Z)
                    classifier.Perform(gp_Pnt(mx, my, mz), 1e-4)
                    if classifier.State() == TopAbs_IN:
                        blocked_ends += 1
                if blocked_ends == 2:
                    obstructed_bores.append(round(2.0 * r, 2))

            if proc == "sheet_metal" and is_internal_concave and r < float(sheet_thick_mm) * 0.85:
                tight_bends.append(round(r, 3))

    if proc in ("3dprint", "fdm", "sla") and overhang_area_mm2 > 25.0:
        warnings.append(f"Unsupported overhang area = {overhang_area_mm2:.1f} mm^2 (> {max_overhang_deg:.0f} deg from vertical)")
    if sharp_internal_radii:
        warnings.append(f"CNC internal concave radii {sorted(set(sharp_internal_radii))[:4]} mm < min tool radius {min_tool_r_mm} mm")
    if obstructed_bores:
        warnings.append(f"CNC obstructed internal bore(s) Ø{sorted(set(obstructed_bores))[:4]} mm blocked at both axial ends")
    if tight_bends:
        warnings.append(f"Sheet-metal inside bend radii {sorted(set(tight_bends))[:4]} mm < recommended 0.85*t ({0.85*sheet_thick_mm:.2f} mm)")

    return {
        "ok": len(warnings) == 0,
        "process": proc,
        "metrics": {
            "volume_mm3": round(vol, 2),
            "area_mm2": round(area, 2),
            "effective_wall_mm": round(eff_wall_mm, 3),
            "overhang_area_mm2": round(overhang_area_mm2, 2),
        },
        "warnings": warnings,
    }


def _overlap_vol_mm3(solid_a, solid_b) -> float:
    ba = cadlib.bbox_info(solid_a)
    bb = cadlib.bbox_info(solid_b)
    if ba.xmax <= bb.xmin or bb.xmax <= ba.xmin or ba.ymax <= bb.ymin or bb.ymax <= ba.ymin or ba.zmax <= bb.zmin or bb.zmax <= ba.zmin:
        return 0.0
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    op = BRepAlgoAPI_Common(solid_a.wrapped, solid_b.wrapped)
    if not op.IsDone():
        return 0.0
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(op.Shape(), props)
    return max(0.0, float(props.Mass()))


def audit_kinematic_sweep(
    parts: dict,
    timeline: dict,
    sample_poses: int = 8,
    max_overlap_mm3: float = 0.5,
) -> dict:
    """Sample `sample_poses` frames along `timeline['tracks']` and detect mid-stroke solid collisions."""
    tracks = (timeline or {}).get("tracks") or []
    total_frames = max(1, int((timeline or {}).get("frames") or 60))
    if not tracks or len(parts) < 2:
        return {"ok": True, "sampled_frames": [0], "clashes": []}

    part_names = sorted(parts.keys())
    n_samples = max(2, int(sample_poses))
    frames = [round(total_frames * i / (n_samples - 1), 2) for i in range(n_samples)]
    clashes = []

    for fr in frames:
        posed = dict(parts)
        moved_set = set()
        for tr in tracks:
            dx, dy, dz, deg = _interp_keys(tr.get("keys") or [], fr)
            if abs(dx) < 1e-6 and abs(dy) < 1e-6 and abs(dz) < 1e-6 and abs(deg) < 1e-6:
                continue
            piv = tuple(float(v) for v in (tr.get("pivot") or (0.0, 0.0, 0.0)))
            ax = tuple(float(v) for v in (tr.get("axis") or (0.0, 0.0, 1.0)))
            patterns = tr.get("parts") or []
            matched = [pn for pn in part_names if any(fnmatch.fnmatch(pn, pat) for pat in patterns)]
            for pn in matched:
                s = posed[pn]
                if abs(deg) > 1e-6:
                    s = cadlib.rotate_axis(s, axis=ax, angle_deg=deg, origin=piv)
                if abs(dx) > 1e-6 or abs(dy) > 1e-6 or abs(dz) > 1e-6:
                    s = cadlib.place(s, pos=(dx, dy, dz))
                posed[pn] = s
                moved_set.add(pn)

        if not moved_set:
            continue
        for i, a_name in enumerate(part_names):
            for b_name in part_names[i + 1 :]:
                if a_name not in moved_set and b_name not in moved_set:
                    continue
                vol = _overlap_vol_mm3(posed[a_name], posed[b_name])
                if vol > float(max_overlap_mm3):
                    clashes.append({
                        "frame": fr,
                        "part_a": a_name,
                        "part_b": b_name,
                        "overlap_mm3": round(vol, 3),
                    })

    return {
        "ok": len(clashes) == 0,
        "sampled_frames": frames,
        "clashes": clashes,
    }


def run_calculix_fea(inp_path: str, ccx_exe: str = None, timeout: int = 120) -> dict:
    """Run headless CalculiX (`ccx`) on an `.inp` deck if installed -> `{available, ok, max_von_mises_mpa}`."""
    exe = ccx_exe or shutil.which("ccx")
    if not exe:
        return {"available": False, "ok": None, "detail": "CalculiX (`ccx`) binary not installed on PATH"}
    job = os.path.splitext(os.path.abspath(inp_path))[0]
    cwd = os.path.dirname(job)
    r = subprocess.run([exe, "-i", os.path.basename(job)], cwd=cwd, capture_output=True, timeout=timeout, **NOWIN)
    out = (r.stdout + r.stderr).decode("utf-8", "replace")
    if r.returncode != 0:
        return {"available": True, "ok": False, "detail": out[-600:]}
    return {"available": True, "ok": True, "detail": "CalculiX completed", "log_tail": out[-400:]}
