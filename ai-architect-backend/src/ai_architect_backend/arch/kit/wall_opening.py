"""Wall slab with real openings (L1 of OSS_GEOMETRY_STUDY_2026-12-16).

Learned from building_tools `window_types.py` (split the wall face, inset a frame, push the glass in) and
Infinigen 2 `wall_cutouts.py` (cut the mouth into the wall mesh, tag the sill faces). Rewritten here.

Instead of stacking boxes (segment + sill box + lintel box + glass box), the wall is ONE closed mesh on a
grid of every opening edge: solid cells get a front and a back quad, and every edge between a solid cell
and a hole gets a reveal quad through the wall thickness, so the opening has real depth and shadow.
Frame, mullions, glass panes, sill and casing are separate closed shells placed in the reveal.

Local frame (metres): x along the wall [0, length], y through the wall (exterior face at -t/2, interior
at +t/2), z up [0, height]. `blender_io.wall_to_world` places it.
"""
from __future__ import annotations

import math
from typing import Any

from .meshplan import MeshPlan
from . import profiles as P

_EPS = 1e-6


def _overlap(a: dict, b: dict) -> bool:
    return min(a["x1"], b["x1"]) - max(a["x0"], b["x0"]) > _EPS and min(a["z1"], b["z1"]) - max(a["z0"], b["z0"]) > _EPS


def normalize_openings(length: float, height: float, openings: list[dict]) -> tuple[list[dict], list[dict]]:
    """Clip openings to the wall and drop the ones that are too small or overlap an earlier one."""
    kept: list[dict] = []
    issues: list[dict] = []
    for op in sorted(openings, key=lambda o: (float(o["x0"]), float(o["z0"]))):
        o = dict(op)
        o["x0"], o["x1"] = max(0.0, float(o["x0"])), min(length, float(o["x1"]))
        o["z0"], o["z1"] = max(0.0, float(o["z0"])), min(height, float(o["z1"]))
        if o["x1"] - o["x0"] < 0.05 or o["z1"] - o["z0"] < 0.05:
            issues.append({"severity": "WARN", "opening": o.get("id"), "issue": "outside wall or smaller than 50 mm, skipped"})
            continue
        if any(_overlap(o, k) for k in kept):
            issues.append({"severity": "WARN", "opening": o.get("id"), "issue": "overlaps another opening on the same wall, skipped"})
            continue
        kept.append(o)
    return kept, issues


def _breaks(values: list[float]) -> list[float]:
    out: list[float] = []
    for v in sorted(values):
        if not out or v - out[-1] > _EPS:
            out.append(v)
    return out


def plan_wall_shell(plan: MeshPlan, length: float, height: float, thickness: float, holes: list[dict], shell: str = "wall") -> dict:
    """Closed wall solid with rectangular holes, on the grid of all opening edges."""
    yf, yb = -thickness / 2.0, thickness / 2.0
    xs = _breaks([0.0, length] + [h["x0"] for h in holes] + [h["x1"] for h in holes])
    zs = _breaks([0.0, height] + [h["z0"] for h in holes] + [h["z1"] for h in holes])
    nx, nz = len(xs) - 1, len(zs) - 1

    def hole_at(i: int, k: int) -> int:
        cx, cz = (xs[i] + xs[i + 1]) / 2.0, (zs[k] + zs[k + 1]) / 2.0
        for hi, h in enumerate(holes):
            if h["x0"] < cx < h["x1"] and h["z0"] < cz < h["z1"]:
                return hi
        return -1

    cell = [[hole_at(i, k) for k in range(nz)] for i in range(nx)]
    plan.begin_shell(shell)
    start = len(plan.faces)
    n_reveal = 0
    for i in range(nx):
        for k in range(nz):
            if cell[i][k] >= 0:
                continue
            x0, x1, z0, z1 = xs[i], xs[i + 1], zs[k], zs[k + 1]
            plan.face([(x0, yf, z0), (x1, yf, z0), (x1, yf, z1), (x0, yf, z1)], "wall", outward=(0.0, -1.0, 0.0))
            plan.face([(x0, yb, z0), (x1, yb, z0), (x1, yb, z1), (x0, yb, z1)], "wall", outward=(0.0, 1.0, 0.0))
            for di, dk in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                ii, kk = i + di, k + dk
                inside = 0 <= ii < nx and 0 <= kk < nz
                if inside and cell[ii][kk] < 0:
                    continue
                if not inside:
                    group = "wall_edge"
                elif di != 0:
                    group = "reveal_jamb"
                elif dk == 1:
                    group = "reveal_sill"      # the hole is above this cell: its bottom
                else:
                    group = "reveal_head"      # the hole is below this cell: its top
                if group != "wall_edge":
                    n_reveal += 1
                if di != 0:
                    x = x0 if di < 0 else x1
                    quad = [(x, yf, z0), (x, yb, z0), (x, yb, z1), (x, yf, z1)]
                else:
                    z = z0 if dk < 0 else z1
                    quad = [(x0, yf, z), (x1, yf, z), (x1, yb, z), (x0, yb, z)]
                plan.face(quad, group, outward=(float(di), 0.0, float(dk)))
    return {"faces": len(plan.faces) - start, "reveal_faces": n_reveal, "grid": [nx, nz]}


def _frame_ring(plan: MeshPlan, outer: tuple, inner: tuple, y0: float, y1: float, shell: str) -> None:
    """Closed rectangular ring (outer rect minus inner rect) between y0 and y1."""
    plan.begin_shell(shell)
    ox0, oz0, ox1, oz1 = outer
    ix0, iz0, ix1, iz1 = inner
    O = [(ox0, oz0), (ox1, oz0), (ox1, oz1), (ox0, oz1)]
    I = [(ix0, iz0), (ix1, iz0), (ix1, iz1), (ix0, iz1)]
    side_n = [(0.0, 0.0, -1.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (-1.0, 0.0, 0.0)]  # outward of outer edges
    for j in range(4):
        a, b = j, (j + 1) % 4
        for y, ny in ((y0, -1.0), (y1, 1.0)):
            plan.face([(O[a][0], y, O[a][1]), (O[b][0], y, O[b][1]), (I[b][0], y, I[b][1]), (I[a][0], y, I[a][1])], "frame", outward=(0.0, ny, 0.0))
        n = side_n[j]
        plan.face([(O[a][0], y0, O[a][1]), (O[b][0], y0, O[b][1]), (O[b][0], y1, O[b][1]), (O[a][0], y1, O[a][1])], "frame", outward=n)
        plan.face([(I[a][0], y0, I[a][1]), (I[b][0], y0, I[b][1]), (I[b][0], y1, I[b][1]), (I[a][0], y1, I[a][1])], "frame",
                  outward=(-n[0], -n[1], -n[2]))


def plan_opening_fill(plan: MeshPlan, op: dict, thickness: float, rules: dict) -> dict:
    """Frame, mullions, glass panes, sill and casing for one opening (local wall frame)."""
    R = rules.get("opening") or {}
    S = R.get("sill") or {}
    C = R.get("casing") or {}
    oid = str(op.get("id") or "op")
    g = float(R.get("fit_gap_m", 0.001))
    yf = -thickness / 2.0
    is_door = str(op.get("kind") or "window") in set(R.get("door_kinds") or [])
    has_sill = bool(S.get("enabled", True)) and not is_door and op["z0"] > 0.05
    rise = float(S.get("rise_m", 0.02)) if has_sill else 0.0

    fx0, fx1 = op["x0"] + g, op["x1"] - g
    fz0, fz1 = op["z0"] + (rise if has_sill else g), op["z1"] - g
    fw = min(float(R.get("frame_width_m", 0.05)), (fx1 - fx0) / 4.0, (fz1 - fz0) / 4.0)
    setback = min(float(R.get("frame_setback_m", 0.06)), max(0.0, thickness - 0.02))
    fy0 = yf + setback
    fy1 = min(fy0 + float(R.get("frame_depth_m", 0.07)), thickness / 2.0 - 0.005)
    if fy1 - fy0 < 0.01:
        fy1 = fy0 + 0.01
    ix0, ix1, iz0, iz1 = fx0 + fw, fx1 - fw, fz0 + fw, fz1 - fw
    _frame_ring(plan, (fx0, fz0, fx1, fz1), (ix0, iz0, ix1, iz1), fy0, fy1, f"{oid}_frame")

    max_pane = float(R.get("max_pane_width_m", 1.5))
    bays = int(op.get("bays") or 0) or max(1, math.ceil((ix1 - ix0) / max_pane - 1e-9))
    mw = float(R.get("mullion_width_m", 0.035))
    md = min(float(R.get("mullion_depth_m", 0.055)), fy1 - fy0)
    ymid = (fy0 + fy1) / 2.0
    edges = [ix0 + (ix1 - ix0) * b / bays for b in range(bays + 1)]
    for b in range(1, bays):
        plan.box((edges[b] - mw / 2, ymid - md / 2, iz0), (edges[b] + mw / 2, ymid + md / 2, iz1), "mullion", f"{oid}_mullion{b}")

    gt = float(R.get("glass_thickness_m", 0.012))
    panes = 0
    for b in range(bays):
        px0 = edges[b] + (mw / 2 if b > 0 else 0.0) + g
        px1 = edges[b + 1] - (mw / 2 if b < bays - 1 else 0.0) - g
        if px1 - px0 > 0.01:
            plan.box((px0, ymid - gt / 2, iz0 + g), (px1, ymid + gt / 2, iz1 - g), "glass", f"{oid}_glass{b}")
            panes += 1

    if has_sill:
        ext = float(S.get("side_extension_m", 0.03))
        proj = float(S.get("projection_m", 0.04))
        th = float(S.get("thickness_m", 0.035))
        plan.box((op["x0"] - ext, yf - proj, op["z0"] + rise - th), (op["x1"] + ext, fy0, op["z0"] + rise), "sill", f"{oid}_sill")

    casing = None
    prof_name = C.get("profile")
    if prof_name:
        prof = (rules.get("profiles") or {}).get(prof_name)
        if prof:
            sides = (C.get("sides_with_sill") or "no_bottom") if has_sill else "all"
            z_bottom = op["z0"] + rise if has_sill else op["z0"]
            casing = P.plan_casing(plan, (op["x0"], z_bottom, op["x1"], op["z1"]), yf, prof, sides=sides, shell=f"{oid}_casing")
    return {"id": oid, "door": is_door, "sill": has_sill, "bays": bays, "panes": panes, "casing": casing,
            "frame_y": [round(fy0, 4), round(fy1, 4)], "reveal_depth_to_glass_m": round(ymid - yf, 4)}


def plan_wall_with_openings(length: float, height: float, thickness: float, openings: list[dict], rules: dict) -> tuple[MeshPlan, dict[str, Any]]:
    """Whole wall: shell + every opening's fill. `openings` are in the local frame:
    {id, kind, x0, x1, z0, z1, bays?}."""
    holes, issues = normalize_openings(length, height, openings)
    plan = MeshPlan()
    wall = plan_wall_shell(plan, length, height, thickness, holes)
    fills = [plan_opening_fill(plan, h, thickness, rules) for h in holes]
    return plan, {"wall": wall, "openings": fills, "issues": issues, "groups": plan.group_counts()}


def spec_wall_openings(wall: dict, openings: list[dict]) -> list[dict]:
    """Spec openings (mm, offset along the wall from its start, sill height) -> local-frame openings (m)."""
    out = []
    for op in openings:
        if op.get("host_wall_id") != wall.get("id"):
            continue
        x0 = float(op.get("offset_mm") or 0.0) / 1000.0
        w = float(op.get("width_mm") or 0.0) / 1000.0
        sill = op.get("sill_height_mm") if op.get("sill_height_mm") is not None else op.get("sill_mm")
        z0 = float(sill or 0.0) / 1000.0
        h = float(op.get("height_mm") or 0.0) / 1000.0
        out.append({"id": op.get("id"), "kind": op.get("kind") or "window", "x0": x0, "x1": x0 + w, "z0": z0, "z1": z0 + h,
                    "bays": op.get("bays")})
    return out
