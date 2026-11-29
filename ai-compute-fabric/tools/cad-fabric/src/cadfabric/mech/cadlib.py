"""Parametric build123d 0.13 helper library injected into mechanical CAD plans and tasks.

Keeps error-prone OCCT idioms (profile revolve closing, Frenet wire sweeps with `@` and `%`,
arbitrary-axis cylinders, boolean dust removal, safe transforms) in tested host-shipped Python
so models write clean parametric geometry instead of guessing build123d signatures.
"""
import math
try:
    import build123d as bd
except ImportError:  # host process only reads CADLIB_DOC / __file__ and copies cadlib.py into sandbox
    bd = None


def _bd():
    global bd
    if bd is None:
        import build123d as _mod
        bd = _mod
    return bd

CADLIB_DOC = """`cadlib` CAD helper API (already imported in scope as `cadlib`):
- `cadlib.bbox_info(shape)` -> `.xmin, .xmax, .ymin, .ymax, .zmin, .zmax, .dx, .dy, .dz, .center` (no `bb.xmax` crashes)
- `cadlib.place(shape, pos=(0,0,0), rot=(0,0,0))` -> moves by `pos` after Euler XYZ degree rotation `rot` (NEVER `.translate`/`.rotate`!)
- `cadlib.rotate_axis(shape, axis=(0,0,1), angle_deg=0.0, origin=(0,0,0))` -> rotates by `angle_deg` degrees about `axis` (`"x"|"y"|"z"` or vector)
- `cadlib.plane_at(origin=(0,0,0), normal=(0,0,1))` -> orthonormal `bd.Plane` along any 3D axis
- `cadlib.box(lx, ly, lz, at=(0,0,0), center_xy=True, center_z=False)` -> valid single Solid
- `cadlib.cyl(d, length, at=(0,0,0), axis=(0,0,1), centered=False)` -> cylinder (diameter `d`) along any axis; `centered=False` starts at `at`
- `cadlib.tube(od, id, length, at=(0,0,0), axis=(0,0,1), centered=False)` -> hollow cylinder along any axis
- `cadlib.cone(d1, d2, length, at=(0,0,0), axis=(0,0,1), centered=False)` -> tapered frustum (diameters `d1 -> d2`)
- `cadlib.sphere(d, at=(0,0,0))` -> sphere of diameter `d`
- `cadlib.union(*shapes)` / `cadlib.cut(base, *cutters)` / `cadlib.clean_solid(shape)` -> boolean ops returning one valid Solid
- `cadlib.saddle_trim(branch, target_outer_solid)` -> trims an extended pipe/handle/bracket against a curved solid outer wall for 100% flush fit with zero gap & zero overlap
- `cadlib.revolve_profile(rz_pts, angle=360.0, axis="z", smooth=False)` -> revolves `(r, z)` outer boundary (auto-closes onto axis `r=0`)
- `cadlib.revolve_shell(outer_rz, wall=None, inner_rz=None, open_top=True, open_bottom=False, angle=360.0, smooth=False)` -> hollow shell of revolution
- `cadlib.sweep_profile(path_pts, width, height=None, section="circle", end_width=None, end_height=None, smooth=True)` -> solid or tapered sweep (`"circle"|"ellipse"|"rect"|"round_rect"`)
- `cadlib.sweep_tube(path_pts, outer_d, inner_d=0.0, end_outer_d=None, end_inner_d=None, smooth=True)` -> curved hollow (optionally tapered) pipe/spout
- `cadlib.safe_fillet(shape, edges, radius)` / `cadlib.safe_chamfer(shape, edges, length)` -> retries reduced radii if OCCT rejects, never crashes"""

_AXIS_MAP = {
    "x": (1.0, 0.0, 0.0), "+x": (1.0, 0.0, 0.0), "-x": (-1.0, 0.0, 0.0),
    "y": (0.0, 1.0, 0.0), "+y": (0.0, 1.0, 0.0), "-y": (0.0, -1.0, 0.0),
    "z": (0.0, 0.0, 1.0), "+z": (0.0, 0.0, 1.0), "-z": (0.0, 0.0, -1.0),
}


class _BBoxInfo:
    """Ergonomic bounding-box view over a build123d Shape."""

    def __init__(self, bb):
        self.xmin = float(bb.min.X)
        self.xmax = float(bb.max.X)
        self.ymin = float(bb.min.Y)
        self.ymax = float(bb.max.Y)
        self.zmin = float(bb.min.Z)
        self.zmax = float(bb.max.Z)
        self.dx = float(bb.size.X)
        self.dy = float(bb.size.Y)
        self.dz = float(bb.size.Z)
        self.center = (
            0.5 * (self.xmin + self.xmax),
            0.5 * (self.ymin + self.ymax),
            0.5 * (self.zmin + self.zmax),
        )

    def __repr__(self):
        return (
            "BBoxInfo(x=%.2f..%.2f, y=%.2f..%.2f, z=%.2f..%.2f, size=(%.2f, %.2f, %.2f))"
            % (self.xmin, self.xmax, self.ymin, self.ymax, self.zmin, self.zmax, self.dx, self.dy, self.dz)
        )


def bbox_info(shape):
    """Return `_BBoxInfo` with `.xmin/.xmax/.dx/.center` from a build123d Shape."""
    return _BBoxInfo(shape.bounding_box())


def _axis_vec(axis):
    if isinstance(axis, str):
        key = axis.strip().lower()
        if key in _AXIS_MAP:
            return bd.Vector(*_AXIS_MAP[key])
        raise ValueError("unknown axis %r" % axis)
    if isinstance(axis, bd.Axis):
        return bd.Vector(axis.direction)
    return bd.Vector(*axis)


def _as_solid_or_part(shape):
    solids = shape.solids() if hasattr(shape, "solids") else [shape]
    if not solids:
        raise ValueError("shape contains no solid")
    return solids[0] if len(solids) == 1 else shape


def clean_solid(shape):
    """Extract a single valid solid, discarding microscopic OCCT boolean sliver dust."""
    solids = list(shape.solids()) if hasattr(shape, "solids") else [shape]
    if not solids:
        raise ValueError("CAD operation produced 0 solids")
    if len(solids) == 1:
        s = solids[0]
        if not s.is_valid:
            raise ValueError("produced solid is invalid")
        return s
    ranked = sorted(solids, key=lambda s: float(getattr(s, "volume", 0.0) or 0.0), reverse=True)
    main_vol = float(getattr(ranked[0], "volume", 0.0) or 0.0)
    second_vol = float(getattr(ranked[1], "volume", 0.0) or 0.0)
    # Discard sub-0.01 mm^3 boolean sliver fragments only when tiny relative to the main solid
    if second_vol < 1e-2 and (main_vol <= 0 or second_vol < 1e-4 * main_vol):
        if not ranked[0].is_valid:
            raise ValueError("main solid is invalid")
        return ranked[0]
    raise ValueError("expected 1 solid, got %d disconnected solids (top volumes: %.3f, %.3f)" % (len(ranked), main_vol, second_vol))


def place(shape, pos=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0)):
    """Rotate by `(rx, ry, rz)` degrees then translate to `pos` `(x, y, z)`."""
    rx, ry, rz = (float(v) for v in rot)
    px, py, pz = (float(v) for v in pos)
    out = bd.Rot(X=rx, Y=ry, Z=rz) * shape if (rx or ry or rz) else shape
    if px or py or pz:
        out = bd.Pos(px, py, pz) * out
    return out


def rotate_axis(shape, axis=(0.0, 0.0, 1.0), angle_deg=0.0, origin=(0.0, 0.0, 0.0)):
    """Rotate `shape` by `angle_deg` degrees around `bd.Axis(origin, direction)`."""
    ang = float(angle_deg)
    if not ang:
        return shape
    ax = axis if isinstance(axis, bd.Axis) else bd.Axis(bd.Vector(*origin), _axis_vec(axis).normalized())
    return shape.moved(bd.Location(ax) * bd.Rot(Z=ang) * bd.Location(ax).inverse())


def plane_at(origin=(0.0, 0.0, 0.0), normal=(0.0, 0.0, 1.0)):
    """Build an orthonormal `bd.Plane` centered at `origin` with local +Z along `normal`."""
    vn = _axis_vec(normal)
    if vn.length < 1e-9:
        raise ValueError("plane_at normal must be non-zero")
    vn = vn.normalized()
    ref = bd.Vector(1.0, 0.0, 0.0) if abs(vn.Z) > 0.9 else bd.Vector(0.0, 0.0, 1.0)
    x_dir = ref.cross(vn).normalized()
    return bd.Plane(origin=bd.Vector(*origin), x_dir=x_dir, z_dir=vn)


def _flatten_shapes(items):
    out = []
    for item in items:
        if item is None:
            continue
        if isinstance(item, (list, tuple)):
            out.extend(_flatten_shapes(item))
        else:
            out.append(item)
    return out


def union(*shapes):
    """Boolean union of one or more shapes returning a single clean solid."""
    flat = _flatten_shapes(shapes)
    if not flat:
        raise ValueError("union requires at least one shape")
    acc = flat[0]
    for nxt in flat[1:]:
        acc = acc + nxt
    return clean_solid(acc)


def cut(base, *cutters):
    """Boolean subtraction of one or more cutters from `base` returning a single clean solid."""
    acc = base
    for c in _flatten_shapes(cutters):
        acc = acc - c
    return clean_solid(acc)


def saddle_trim(branch, target_outer_solid):
    """Trim an extended pipe/handle/bracket against a curved solid outer surface for flush contact with zero gap and zero overlap."""
    return cut(branch, target_outer_solid)


def box(lx, ly, lz, at=(0.0, 0.0, 0.0), center_xy=True, center_z=False):
    """Solid rectangular prism placed at `at`."""
    ax = bd.Align.CENTER if center_xy else bd.Align.MIN
    az = bd.Align.CENTER if center_z else bd.Align.MIN
    b = bd.Box(float(lx), float(ly), float(lz), align=(ax, ax, az))
    return clean_solid(place(b, pos=at))


def cyl(d, length, at=(0.0, 0.0, 0.0), axis=(0.0, 0.0, 1.0), centered=False):
    """Solid circular cylinder of diameter `d` and `length` along `axis` starting at `at`."""
    az = bd.Align.CENTER if centered else bd.Align.MIN
    c = plane_at(at, axis) * bd.Cylinder(float(d) / 2.0, float(length), align=(bd.Align.CENTER, bd.Align.CENTER, az))
    return clean_solid(c)


def cone(d1, d2, length, at=(0.0, 0.0, 0.0), axis=(0.0, 0.0, 1.0), centered=False):
    """Solid tapered frustum (`d1 -> d2`) along `axis` starting at `at`."""
    d1, d2, length = float(d1), float(d2), float(length)
    if abs(d1 - d2) < 1e-6:
        return cyl(d1, length, at=at, axis=axis, centered=centered)
    az = bd.Align.CENTER if centered else bd.Align.MIN
    c = plane_at(at, axis) * bd.Cone(d1 / 2.0, d2 / 2.0, length, align=(bd.Align.CENTER, bd.Align.CENTER, az))
    return clean_solid(c)


def tube(od, id, length, at=(0.0, 0.0, 0.0), axis=(0.0, 0.0, 1.0), centered=False):
    """Hollow circular tube along `axis`; inner bore extends 0.2 mm past both ends for clean booleans."""
    outer = cyl(od, length, at=at, axis=axis, centered=centered)
    if not id or float(id) <= 0:
        return outer
    vn = _axis_vec(axis).normalized()
    bore_at = at if centered else tuple(float(a) - 0.2 * float(d) for a, d in zip(at, (vn.X, vn.Y, vn.Z)))
    bore = cyl(id, float(length) + 0.4, at=bore_at, axis=axis, centered=centered)
    return cut(outer, bore)


def sphere(d, at=(0.0, 0.0, 0.0)):
    """Solid sphere of diameter `d` centered at `at`."""
    return clean_solid(bd.Pos(*(float(v) for v in at)) * bd.Sphere(float(d) / 2.0))


def _norm_rz(pts):
    """Normalize `(r, z)` or `(r, y, z)` points and remove consecutive duplicates."""
    out = []
    for p in pts:
        if len(p) == 2:
            r, z = float(p[0]), float(p[1])
        elif len(p) == 3:
            r, z = float(p[0]), float(p[2])
        else:
            raise ValueError("profile point must be (r, z) or (r, y, z), got %r" % (p,))
        if r < -1e-6:
            raise ValueError("revolve radius must be >= 0, got %s" % r)
        r = max(0.0, r)
        if out and math.hypot(r - out[-1][0], z - out[-1][1]) < 1e-6:
            continue
        out.append((r, z))
    if len(out) < 2:
        raise ValueError("revolve_profile requires at least 2 distinct points")
    return out


def _close_rz_to_axis(pts):
    """Close an open `(r, z)` outer meridian onto `r = 0` so it forms a bounded XZ loop."""
    if math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-6:
        return list(pts)
    closed = list(pts)
    r_last, z_last = pts[-1]
    r_first, z_first = pts[0]
    if abs(r_last) > 1e-6:
        closed.append((0.0, z_last))
    if abs(z_last - z_first) > 1e-6 or (abs(r_last) <= 1e-6 and abs(r_first) > 1e-6):
        if math.hypot(closed[-1][0] - 0.0, closed[-1][1] - z_first) > 1e-6:
            closed.append((0.0, z_first))
    if abs(r_first) > 1e-6:
        closed.append((r_first, z_first))
    return closed


def _build_xz_face(open_pts, closed_pts, smooth=False):
    with bd.BuildSketch(bd.Plane.XZ) as sk:
        with bd.BuildLine():
            if smooth and len(open_pts) >= 3:
                bd.Spline(open_pts)
                # Append remaining axis-closing segments from end of open_pts back to start
                tail = closed_pts[len(open_pts) - 1:]
                if len(tail) >= 2:
                    bd.Polyline(tail)
            else:
                bd.Polyline(closed_pts, close=(math.hypot(closed_pts[0][0] - closed_pts[-1][0], closed_pts[0][1] - closed_pts[-1][1]) > 1e-6))
        bd.make_face()
    return sk.sketch


def revolve_profile(rz_points, angle=360.0, axis="z", smooth=False):
    """Revolve an `(r, z)` meridian curve (auto-closed onto `r = 0`) into one solid."""
    pts = _norm_rz(rz_points)
    already_closed = math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-6
    closed = list(pts) if already_closed else _close_rz_to_axis(pts)
    solid = None
    if smooth and not already_closed and len(pts) >= 3:
        try:
            sk = _build_xz_face(pts, closed, smooth=True)
            solid = clean_solid(bd.revolve(sk, axis=bd.Axis.Z, revolution_arc=float(angle)))
        except Exception:
            solid = None
    if solid is None:
        sk = _build_xz_face(pts, closed, smooth=False)
        solid = clean_solid(bd.revolve(sk, axis=bd.Axis.Z, revolution_arc=float(angle)))
    ax = axis.strip().lower() if isinstance(axis, str) else "z"
    if ax == "x":
        solid = bd.Rot(Y=90.0) * solid
    elif ax == "y":
        solid = bd.Rot(X=-90.0) * solid
    return clean_solid(solid)


def revolve_shell(outer_rz, wall=None, inner_rz=None, open_top=True, open_bottom=False, angle=360.0, smooth=False):
    """Build a hollow solid of revolution cleanly via `outer - inner` with end-cap overhang."""
    outer_pts = _norm_rz(outer_rz)
    outer = revolve_profile(outer_pts, angle=angle, smooth=smooth)
    if inner_rz is None:
        if wall is None or float(wall) <= 0:
            raise ValueError("revolve_shell needs positive `wall` or explicit `inner_rz`")
        w = float(wall)
        # Ensure ascending Z from bottom to top for predictable cap offsets
        ordered = list(outer_pts) if outer_pts[0][1] <= outer_pts[-1][1] else list(reversed(outer_pts))
        inner_pts = []
        n = len(ordered)
        for i, (r, z) in enumerate(ordered):
            ri = max(0.2, r - w)
            zi = z
            if i == 0:
                zi = (z - 0.5) if open_bottom else (z + w)
            elif i == n - 1:
                zi = (z + 0.5) if open_top else (z - w)
            inner_pts.append((ri, zi))
    else:
        inner_pts = _norm_rz(inner_rz)
        if inner_pts[0][1] > inner_pts[-1][1]:
            inner_pts = list(reversed(inner_pts))
        outer_sorted_z = sorted(z for _, z in outer_pts)
        z_bot, z_top = outer_sorted_z[0], outer_sorted_z[-1]
        if open_bottom and abs(inner_pts[0][1] - z_bot) < 1e-3:
            inner_pts[0] = (inner_pts[0][0], inner_pts[0][1] - 0.5)
        if open_top and abs(inner_pts[-1][1] - z_top) < 1e-3:
            inner_pts[-1] = (inner_pts[-1][0], inner_pts[-1][1] + 0.5)
    inner = revolve_profile(inner_pts, angle=angle, smooth=smooth)
    return cut(outer, inner)


def _wire_from_points(vecs, smooth=True):
    with bd.BuildLine() as bl:
        if smooth and len(vecs) >= 3:
            bd.Spline(vecs)
        else:
            bd.Polyline(vecs)
    return bl.wires()[0]


def _make_section_face(pl, kind, w, h):
    kind = str(kind or "circle").strip().lower()
    w = float(w)
    h = float(h if h is not None else w)
    if kind == "circle":
        return pl * bd.Circle(w / 2.0)
    if kind == "ellipse":
        return pl * bd.Ellipse(w / 2.0, h / 2.0)
    if kind in ("rect", "rectangle"):
        return pl * bd.Rectangle(w, h)
    if kind in ("round_rect", "rounded_rect", "slot"):
        return pl * bd.RectangleRounded(w, h, radius=min(w, h) * 0.25)
    raise ValueError("unknown sweep section %r" % kind)


def sweep_profile(path_pts, width, height=None, section="circle", end_width=None, end_height=None, smooth=True):
    """Sweep a circular, elliptical, or rectangular section (optionally tapered) along a 3D path."""
    vecs = [bd.Vector(*(float(c) for c in p)) for p in path_pts]
    if len(vecs) < 2:
        raise ValueError("sweep_profile requires at least 2 path points")
    try:
        wire = _wire_from_points(vecs, smooth=smooth)
    except Exception:
        wire = _wire_from_points(vecs, smooth=False)
    p0 = plane_at(wire @ 0.0, wire % 0.0)
    s0 = _make_section_face(p0, section, width, height)
    if end_width is not None or end_height is not None:
        ew = width if end_width is None else end_width
        eh = (height if end_height is None else end_height) if height is not None else ew
        p1 = plane_at(wire @ 1.0, wire % 1.0)
        s1 = _make_section_face(p1, section, ew, eh)
        swept = bd.sweep([s0, s1], path=wire, multisection=True, is_frenet=True)
    else:
        swept = bd.sweep(s0, path=wire, is_frenet=True)
    return clean_solid(swept)


def sweep_tube(path_pts, outer_d, inner_d=0.0, end_outer_d=None, end_inner_d=None, smooth=True):
    """Sweep a curved circular tube (optionally tapered) with a clean extended internal bore."""
    outer = sweep_profile(path_pts, outer_d, section="circle", end_width=end_outer_d, smooth=smooth)
    if not inner_d or float(inner_d) <= 0:
        return outer
    vecs = [bd.Vector(*(float(c) for c in p)) for p in path_pts]
    try:
        base_wire = _wire_from_points(vecs, smooth=smooth)
    except Exception:
        base_wire = _wire_from_points(vecs, smooth=False)
    t0 = (base_wire % 0.0).normalized()
    t1 = (base_wire % 1.0).normalized()
    with bd.BuildLine() as bl_ext:
        bd.Line(vecs[0] - t0 * 1.5, vecs[0])
        if smooth and len(vecs) >= 3:
            try:
                bd.Spline(vecs)
            except Exception:
                bd.Polyline(vecs)
        else:
            bd.Polyline(vecs)
        bd.Line(vecs[-1], vecs[-1] + t1 * 1.5)
    w_in = bl_ext.wires()[0]
    p0 = plane_at(w_in @ 0.0, w_in % 0.0)
    q0 = bd.Circle(float(inner_d) / 2.0)
    if end_inner_d is not None and abs(float(end_inner_d) - float(inner_d)) > 1e-6:
        p1 = plane_at(w_in @ 1.0, w_in % 1.0)
        bore = bd.sweep([p0 * q0, p1 * bd.Circle(float(end_inner_d) / 2.0)], path=w_in, multisection=True, is_frenet=True)
    else:
        bore = bd.sweep(p0 * q0, path=w_in, is_frenet=True)
    return cut(outer, clean_solid(bore))


def safe_fillet(shape, edges, radius):
    """Apply `bd.fillet` trying `[1.0, 0.7, 0.4]` scale factors; returns original shape if all fail."""
    edge_list = list(edges)
    if not edge_list or not radius or float(radius) <= 0:
        return shape
    for factor in (1.0, 0.7, 0.4):
        try:
            res = bd.fillet(edge_list, float(radius) * factor)
            return clean_solid(res)
        except Exception:
            continue
    return shape


def safe_chamfer(shape, edges, length):
    """Apply `bd.chamfer` trying `[1.0, 0.7, 0.4]` scale factors; returns original shape if all fail."""
    edge_list = list(edges)
    if not edge_list or not length or float(length) <= 0:
        return shape
    for factor in (1.0, 0.7, 0.4):
        try:
            res = bd.chamfer(edge_list, float(length) * factor)
            return clean_solid(res)
        except Exception:
            continue
    return shape
