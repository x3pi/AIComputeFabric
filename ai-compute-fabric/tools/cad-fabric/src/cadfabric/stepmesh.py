"""Triangulate a STEP file (assembly or solid) for the interactive 3D view.
Run as a separate process (`python -I stepmesh.py FILE`):
prints JSON {size, faces:[{p:[x,y,z,...], i:[a,b,c,...], part:idx}], parts:[{id, color, size}]}.
The browser draws it with three.js; no CAD code runs in the page (CSP forbids eval)."""
import json, os, re, sys, zlib

_KW_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "arch_libraries", "tunables", "keyword_rules.json")
_KW_GROUPS = None


def _has_kw(text: str, group: str) -> bool:
    global _KW_GROUPS
    if _KW_GROUPS is None:
        with open(_KW_PATH, encoding="utf-8") as f:
            _KW_GROUPS = (json.load(f).get("groups") or {})
    return any(k in text for k in (_KW_GROUPS.get(group) or ()))

MAX_TRIANGLES = 280_000
LEVELS = ((1.0, 0.30), (1.6, 0.50), (2.5, 0.85), (4.5, 1.5))  # (factor on chord tolerance, angular deflection): coarsen only if triangle budget exceeded
PALETTE = ("#d97757", "#4f7cac", "#6b8f71", "#c98a3b", "#7b6d8d", "#3b8ea5", "#b56576", "#8c9a5b")


def _part_color(pid, xcaf_color):
    if xcaf_color is not None:
        r, g, b = xcaf_color.toTuple()[:3]
        return "#%02x%02x%02x" % (max(0, min(255, int(round(r * 255)))), max(0, min(255, int(round(g * 255)))), max(0, min(255, int(round(b * 255)))))
    base = re.sub(r"_[lr]\d+.*$|_\d+$", "", pid.lower())
    if _has_kw(base, "mech.part.servo"):
        return "#2f3542"
    if _has_kw(base, "mech.part.concrete"):
        return "#b9bec4"
    if "col_stage" in base:
        return "#3b5d80"
    if _has_kw(base, "mech.part.skylight"):
        return "#73b8e8"
    if _has_kw(base, "mech.part.cladding"):
        return "#dde2e8"
    if _has_kw(base, "mech.part.truss"):
        return "#c2c9d1"
    if _has_kw(base, "mech.part.bronze_pad"):
        return "#c78e38"
    if _has_kw(base, "mech.part.safety_flag"):
        return "#e27024"
    if _has_kw(base, "mech.part.hyd_short"):
        return "#274d66"
    if _has_kw(base, "mech.part.gunmetal_step"):
        return "#353c45"
    if _has_kw(base, "mech.part.alloy_step"):
        return "#b8c2cc"
    if _has_kw(base, "mech.part.pcb"):
        return "#216e4e"
    if "battery" in base:
        return "#2563eb"
    if _has_kw(base, "mech.part.sensor"):
        return "#0d9488"
    return PALETTE[zlib.crc32(base.encode("utf-8")) % len(PALETTE)]


def _collect_nodes(node, parent_loc, out):
    world_loc = parent_loc * node.loc
    if node.obj is not None:
        sh = node.obj.val() if hasattr(node.obj, "val") else node.obj
        sols = sh.Solids() if hasattr(sh, "Solids") else []
        if len(sols) > 1 and not node.children:
            base = (node.name or "part").strip() or "part"
            for idx, sol in enumerate(sols):
                out.append((base if len(sols) == 1 else "%s_%d" % (base, idx + 1), sol, world_loc, node.color))
        elif sh is not None:
            out.append(((node.name or "part").strip() or "part", sh, world_loc, node.color))
    for ch in node.children:
        _collect_nodes(ch, world_loc, out)


def _load_parts(path):
    import cadquery as cq
    entries = []
    try:
        assy = cq.Assembly.load(path)
        _collect_nodes(assy, cq.Location(), entries)
    except Exception:  # noqa: BLE001
        entries = []
    if len(entries) <= 1:
        shape = cq.importers.importStep(path).val()
        sols = shape.Solids() if hasattr(shape, "Solids") else []
        if len(sols) > 1 or not entries:
            entries = [((entries[0][0] + "_" + str(i + 1)) if len(entries) == 1 and entries[0][0] not in ("assembly", "Compound", "part") else "part_%d" % (i + 1), s, cq.Location(), entries[0][3] if len(entries) == 1 else None)
                       for i, s in enumerate(sols or [shape])]
    return entries


def _trsf_matrix(loc):
    tr = loc.wrapped.Transformation()
    m = tuple(tuple(tr.Value(r, c) for c in range(1, 5)) for r in range(1, 4))
    return m, bool(tr.IsNegative())


def _mesh(placed, tol, factor, angle, clean_first):
    """-> (faces, parts), or None when this fineness needs more than MAX_TRIANGLES."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.TopAbs import TopAbs_Orientation
    from OCP.TopLoc import TopLoc_Location
    if clean_first:
        from OCP.BRepTools import BRepTools
    cache, used_ids = {}, {}
    faces, parts, tris = [], [], 0
    lin_def = tol * factor
    for raw_name, sh, loc, col, bb in placed:
        clean = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw_name).strip("_") or "part"
        n = used_ids.get(clean, 0) + 1
        used_ids[clean] = n
        pid = clean if n == 1 else "%s_%d" % (clean, n)
        p_idx = len(parts)
        parts.append({"id": pid, "color": _part_color(pid, col), "size": [round(bb.xlen, 2), round(bb.ylen, 2), round(bb.zlen, 2)]})

        key = (sh.wrapped.TShape().__hash__(), int(sh.wrapped.Orientation()))
        if key not in cache:
            ft_list = []
            if clean_first:                                  # a finer mesh left on the shape would be used again
                BRepTools.Clean_s(sh.wrapped)
            # Tessellate the full shape once in parallel instead of invoking IncrementalMesh per face.
            BRepMesh_IncrementalMesh(sh.wrapped, lin_def, False, angle, True)
            for f in sh.Faces():
                loc_f = TopLoc_Location()
                poly = BRep_Tool.Triangulation_s(f.wrapped, loc_f)
                if poly is None:
                    continue
                nb_tri = poly.NbTriangles()
                if nb_tri <= 0:
                    continue
                if loc_f.IsIdentity():
                    lverts = [(v.X(), v.Y(), v.Z()) for v in (poly.Node(i) for i in range(1, poly.NbNodes() + 1))]
                else:
                    trsf = loc_f.Transformation()
                    lverts = [(v.X(), v.Y(), v.Z()) for v in (poly.Node(i).Transformed(trsf) for i in range(1, poly.NbNodes() + 1))]
                rev = f.wrapped.Orientation() == TopAbs_Orientation.TopAbs_REVERSED
                tri = [
                    (t.Value(1) - 1, t.Value(3) - 1, t.Value(2) - 1) if rev else (t.Value(1) - 1, t.Value(2) - 1, t.Value(3) - 1)
                    for t in poly.Triangles()
                ]
                ft_list.append((lverts, tri))
            cache[key] = ft_list
        (r0, r1, r2), neg = _trsf_matrix(loc)
        for lverts, tri in cache[key]:
            tris += len(tri)
            if tris > MAX_TRIANGLES:
                return None
            p_flat = []
            for vx, vy, vz in lverts:
                p_flat.append(round(r0[0] * vx + r0[1] * vy + r0[2] * vz + r0[3], 4))
                p_flat.append(round(r1[0] * vx + r1[1] * vy + r1[2] * vz + r1[3], 4))
                p_flat.append(round(r2[0] * vx + r2[1] * vy + r2[2] * vz + r2[3], 4))
            i_flat = [k for a, b, c in tri for k in ((a, c, b) if neg else (a, b, c))]
            faces.append({"p": p_flat, "i": i_flat, "part": p_idx})

    return faces, parts


def main(path):
    entries = _load_parts(path)
    min_x = min_y = min_z = float("inf")
    max_x = max_y = max_z = float("-inf")
    placed = []
    for raw_name, sh, loc, col in entries:
        bb = sh.moved(loc).BoundingBox()
        if bb.xlen == 0 and bb.ylen == 0 and bb.zlen == 0:
            continue
        min_x, min_y, min_z = min(min_x, bb.xmin), min(min_y, bb.ymin), min(min_z, bb.zmin)
        max_x, max_y, max_z = max(max_x, bb.xmax), max(max_y, bb.ymax), max(max_z, bb.zmax)
        placed.append((raw_name, sh, loc, col, bb))
    if not placed:
        raise SystemExit("empty STEP geometry")
    size = [max_x - min_x, max_y - min_y, max_z - min_z]
    tol = max(max(size) / 500.0, 1e-4)

    for level, (factor, angle) in enumerate(LEVELS):
        got = _mesh(placed, tol, factor, angle, level > 0)
        if got:
            break
    else:
        raise SystemExit("too many triangles")
    faces, parts = got
    sys.stdout.write(json.dumps({"size": [round(x, 4) for x in size], "faces": faces, "parts": parts}, separators=(",", ":")))


if __name__ == "__main__":
    main(sys.argv[1])
