"""Profile sweeps with mitred corners (L2 of OSS_GEOMETRY_STUDY_2026-12-16).

Idea from Infinigen 2 `cutout_trim_rand` + `skirting_board_profile.py` (sweep a trim profile around an
opening outline); rewritten as a plain mitred sweep along a polyline in the wall plane.

A profile is a closed polygon [(u, v), ...]: u = distance from the opening edge outward along the wall,
v = distance out of the wall face. Profiles live in kit_rules.json ("profiles"), not in code.
"""
from __future__ import annotations

from typing import Sequence

from .meshplan import MeshPlan


def _ccw(profile: Sequence[Sequence[float]]) -> list[tuple[float, float]]:
    pts = [(float(u), float(v)) for u, v in profile]
    area = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))
    return pts if area > 0 else list(reversed(pts))


def _miter(n_prev, n_next) -> tuple[float, float]:
    if n_prev is None:
        return n_next
    if n_next is None:
        return n_prev
    d = 1.0 + n_prev[0] * n_next[0] + n_prev[1] * n_next[1]
    if d < 1e-6:          # 180-degree turn: no sensible mitre
        return n_next
    return ((n_prev[0] + n_next[0]) / d, (n_prev[1] + n_next[1]) / d)


def sweep_in_plane(plan: MeshPlan, path: Sequence[tuple[float, float]], normals: Sequence[tuple[float, float]], closed: bool,
                   profile: Sequence[Sequence[float]], face_y: float, group: str, shell: str) -> dict:
    """Sweep `profile` along `path` (points (x, z) in the wall plane y = face_y; v goes toward -y, out of the
    exterior face). `normals[j]` is the in-plane outward normal of segment j (path[j] -> path[j+1])."""
    prof = _ccw(profile)
    n_pts = len(path)
    n_seg = n_pts if closed else n_pts - 1
    rings = []
    for j in range(n_pts):
        n_prev = normals[(j - 1) % n_seg] if (closed or j > 0) else None
        n_next = normals[j % n_seg] if (closed or j < n_seg) else None
        mx, mz = _miter(n_prev, n_next)
        cx, cz = path[j]
        rings.append([(cx + u * mx, face_y - v, cz + u * mz) for u, v in prof])

    plan.begin_shell(shell)
    start = len(plan.faces)
    m = len(prof)
    for j in range(n_seg):
        a, b = rings[j], rings[(j + 1) % n_pts]
        for s in range(m):
            s1 = (s + 1) % m
            plan.face([a[s], a[s1], b[s1], b[s]], group)
    if not closed:
        plan.face(list(reversed(rings[0])), group)
        plan.face(list(rings[-1]), group)
    flipped = plan.orient_outward(start)
    return {"faces": len(plan.faces) - start, "flipped": flipped}


def plan_casing(plan: MeshPlan, rect: tuple[float, float, float, float], face_y: float, profile, sides: str = "all", shell: str = "casing") -> dict:
    """Casing around an opening rect (x0, z0, x1, z1) on the exterior face. sides: 'all' | 'no_bottom'."""
    x0, z0, x1, z1 = rect
    if sides == "no_bottom":
        path = [(x0, z0), (x0, z1), (x1, z1), (x1, z0)]
        normals = [(-1.0, 0.0), (0.0, 1.0), (1.0, 0.0)]
        res = sweep_in_plane(plan, path, normals, False, profile, face_y, "casing", shell)
    else:
        path = [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]
        normals = [(0.0, -1.0), (1.0, 0.0), (0.0, 1.0), (-1.0, 0.0)]
        res = sweep_in_plane(plan, path, normals, True, profile, face_y, "casing", shell)
    return {**res, "sides": sides}
