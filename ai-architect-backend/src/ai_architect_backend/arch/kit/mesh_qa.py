"""Pre-render mesh checks (idea from Infinigen 2 `exporters/render_error_check/mesh_quality.py`).

Cheap checks that catch geometry that renders wrong before Cycles spends GPU time on it:
  - non_finite_verts   : NaN / inf coordinates
  - zero_area_faces    : faces with area below `min_face_area_m2`
  - zero_length_edges  : edges shorter than `min_edge_m`
  - nonmanifold_edges  : an edge used by more than two faces
  - flipped_edges      : an edge used by two faces in the same direction (inconsistent winding)
  - open_edges         : an edge used by one face (a hole in a solid; fine for planes)

`mesh_defects` works on plain arrays (host + Blender); `object_defects` reads a Blender object's
evaluated mesh. `gate_report` turns defects into ERROR / WARN issues using thresholds from the kit
rules (`mesh_qa` block), so what counts as an error is data, not code.
"""
from __future__ import annotations

import math
from typing import Any, Sequence

DEFAULT_QA = {
    "min_edge_m": 1e-6,
    "min_face_area_m2": 1e-10,
    "error_on": ["non_finite_verts", "zero_area_faces", "nonmanifold_edges", "flipped_edges"],
    "warn_on": ["zero_length_edges", "open_edges"],
    "open_edges_ok_for": ["glass_plane", "plane", "decal", "foliage"],
}


def _face_area(co: Sequence[Sequence[float]], face: Sequence[int]) -> float:
    nx = ny = nz = 0.0
    n = len(face)
    for i in range(n):
        x0, y0, z0 = co[face[i]]
        x1, y1, z1 = co[face[(i + 1) % n]]
        nx += (y0 - y1) * (z0 + z1)
        ny += (z0 - z1) * (x0 + x1)
        nz += (x0 - x1) * (y0 + y1)
    return 0.5 * math.sqrt(nx * nx + ny * ny + nz * nz)


def mesh_defects(co: Sequence[Sequence[float]], faces: Sequence[Sequence[int]], qa: dict | None = None) -> dict[str, int]:
    q = {**DEFAULT_QA, **(qa or {})}
    min_edge = float(q["min_edge_m"])
    min_area = float(q["min_face_area_m2"])

    non_finite = sum(1 for p in co if not all(math.isfinite(float(c)) for c in p))
    zero_area = 0
    uses: dict[tuple[int, int], list[int]] = {}   # undirected edge -> [+1 / -1 per use]
    for f in faces:
        if _face_area(co, f) < min_area:
            zero_area += 1
        n = len(f)
        for i in range(n):
            a, b = int(f[i]), int(f[(i + 1) % n])
            key = (a, b) if a < b else (b, a)
            uses.setdefault(key, []).append(1 if a < b else -1)

    zero_len = nonmanifold = flipped = open_e = 0
    for (a, b), dirs in uses.items():
        pa, pb = co[a], co[b]
        if math.dist(pa, pb) < min_edge:
            zero_len += 1
        k = len(dirs)
        if k == 1:
            open_e += 1
        elif k == 2:
            if dirs[0] == dirs[1]:
                flipped += 1
        else:
            nonmanifold += 1
    return {
        "verts": len(co),
        "faces": len(faces),
        "non_finite_verts": non_finite,
        "zero_area_faces": zero_area,
        "zero_length_edges": zero_len,
        "nonmanifold_edges": nonmanifold,
        "flipped_edges": flipped,
        "open_edges": open_e,
    }


def plan_defects(plan, qa: dict | None = None) -> dict[str, int]:
    """Defects of a `MeshPlan` (host side, before Blender)."""
    return mesh_defects(plan.verts, plan.faces, qa)


def object_defects(obj, depsgraph=None, qa: dict | None = None) -> dict[str, int]:
    """Defects of a Blender mesh object after modifiers (Blender only)."""
    import numpy as np

    ob = obj.evaluated_get(depsgraph) if depsgraph is not None else obj
    me = ob.to_mesh() if depsgraph is not None else ob.data
    try:
        co = np.empty(len(me.vertices) * 3, dtype=np.float64)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        loop_v = np.empty(len(me.loops), dtype=np.int64)
        me.loops.foreach_get("vertex_index", loop_v)
        starts = np.empty(len(me.polygons), dtype=np.int64)
        totals = np.empty(len(me.polygons), dtype=np.int64)
        me.polygons.foreach_get("loop_start", starts)
        me.polygons.foreach_get("loop_total", totals)
        faces = [loop_v[s:s + t].tolist() for s, t in zip(starts, totals)]
        return mesh_defects(co.tolist(), faces, qa)
    finally:
        if depsgraph is not None:
            ob.to_mesh_clear()


def gate_report(per_object: dict[str, dict[str, int]], qa: dict | None = None, kinds: dict[str, str] | None = None) -> dict[str, Any]:
    """ERROR / WARN issues from per-object defects. `kinds` maps object name -> kind (e.g. 'glass_plane')
    so open edges on planes are not reported."""
    q = {**DEFAULT_QA, **(qa or {})}
    kinds = kinds or {}
    issues: list[dict[str, Any]] = []
    for name, d in sorted(per_object.items()):
        for key in q["error_on"]:
            if int(d.get(key) or 0) > 0:
                issues.append({"severity": "ERROR", "object": name, "check": key, "count": int(d[key])})
        for key in q["warn_on"]:
            if key == "open_edges" and kinds.get(name) in set(q["open_edges_ok_for"]):
                continue
            if int(d.get(key) or 0) > 0:
                issues.append({"severity": "WARN", "object": name, "check": key, "count": int(d[key])})
    n_err = sum(1 for i in issues if i["severity"] == "ERROR")
    return {"ok": n_err == 0, "errors": n_err, "warnings": len(issues) - n_err, "objects": len(per_object), "issues": issues}
