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
- `cadlib.loft_sections(sections, ruled=False)` -> loft `[(origin, normal, kind, w, h), ...]` or `Face` list into one valid solid
- `cadlib.linear_array(shape, count, step=(0,0,0), fuse=False)` / `cadlib.polar_array(shape, count, axis="z", origin=(0,0,0), angle=360.0, fuse=False)` -> patterned solids
- `cadlib.mirror_part(shape, plane="yz", offset=0.0)` -> reflect across `"yz"|"xz"|"xy"` plane at `offset`
- `cadlib.shell_solid(shape, wall, open_faces=None)` -> hollow solid inward by `wall` mm (`open_faces` optional `Face` or list)
- `cadlib.counterbore_hole(base, at, axis, bore_d, cbore_d, cbore_depth, depth=None)` / `cadlib.countersink_hole(base, at, axis, bore_d, csink_d, depth=None, angle=90.0)` -> machined fastener holes
- `cadlib.shs_beam(b, t, length, ...)` / `cadlib.rhs_beam(w, h, t, length, ...)` / `cadlib.h_beam(h, b, tw, tf, length, ...)` -> structural hollow/rolled steel beams
- `cadlib.flange(od, id, thickness, bolt_circle_d=0, bolt_count=0, bolt_d=0, ...)` / `cadlib.bearing(id, od, width, ...)` / `cadlib.extrusion_profile(size=20, length=100, ...)` / `cadlib.iso_bolt(size="M8", length=25, ...)` -> standard mechanical parts
- `cadlib.Port(origin, normal=(0,0,1), x_dir=None)` & `cadlib.connect_ports(shape, moving_port, fixed_port, offset=0.0, roll_deg=0.0)` -> zero-gap face-to-face / port mate alignment
- `cadlib.ConnectorAssembly()` -> kinematic-tree multi-part port mate solver (`add_root`, `mate`, `parts()`, `mates()`, `joints()`, `to_timeline_track()`) propagating world ports across multi-hop assemblies with zero manual 3D trig
- `cadlib.bolted_joint_pair(part_a, part_b, bolt_pts, axis, bolt_size="M3", length=10.0, cbore_depth=3.2)` -> drills counterbore thru-holes in `part_a`, matching holes in `part_b`, and returns `(a, b, bolts)`
- `cadlib.bearing_seat_cut(housing, od, width, at, axis="z", radial_clear=0.1, bore_extra=0.0)` -> bores coaxial bearing pocket + thru-shaft hole in housing
- `cadlib.keyed_pad_pair(finger, pad_size, pocket_depth=1.5, at=(0,0,0), inward_axis="-y")` -> mills locator pocket into finger and returns `(finger_milled, stepped_pad)` flush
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
    loc = bd.Location(plane_at(ax.position, ax.direction))
    return shape.moved(loc * bd.Rot(Z=ang) * loc.inverse())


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


def loft_sections(sections, ruled=False):
    """Loft a list of Faces/Sketches or `(origin, normal, kind, w[, h])` tuples into one valid solid."""
    faces = []
    for sec in sections:
        if isinstance(sec, (tuple, list)):
            origin = sec[0]
            normal = sec[1]
            kind = sec[2] if len(sec) > 2 else "circle"
            w = sec[3] if len(sec) > 3 else 10.0
            h = sec[4] if len(sec) > 4 else None
            pl = plane_at(origin, normal)
            sketch_or_face = _make_section_face(pl, kind, w, h)
            f_list = sketch_or_face.faces() if hasattr(sketch_or_face, "faces") else [sketch_or_face]
            faces.append(f_list[0])
        elif hasattr(sec, "faces"):
            fl = list(sec.faces())
            if not fl:
                raise ValueError("loft section has no faces")
            faces.append(fl[0])
        else:
            faces.append(sec)
    if len(faces) < 2:
        raise ValueError("loft_sections requires at least 2 sections")
    return clean_solid(bd.loft(faces, ruled=bool(ruled)))


def linear_array(shape, count, step=(0.0, 0.0, 0.0), fuse=False):
    """Create `count` shifted copies of `shape` along `step=(dx, dy, dz)`."""
    n = int(count)
    if n < 1:
        raise ValueError("linear_array count must be >= 1")
    dx, dy, dz = (float(v) for v in step)
    items = [place(shape, pos=(i * dx, i * dy, i * dz)) for i in range(n)]
    return union(*items) if fuse else items


def polar_array(shape, count, axis="z", origin=(0.0, 0.0, 0.0), angle=360.0, fuse=False):
    """Create `count` rotated copies of `shape` around `axis` through `origin`."""
    n = int(count)
    if n < 1:
        raise ValueError("polar_array count must be >= 1")
    ang = float(angle)
    denom = n if abs(abs(ang) - 360.0) < 1e-6 else max(1, n - 1)
    step_deg = ang / float(denom)
    items = [rotate_axis(shape, axis=axis, angle_deg=i * step_deg, origin=origin) for i in range(n)]
    return union(*items) if fuse else items


def mirror_part(shape, plane="yz", offset=0.0):
    """Mirror `shape` across `"yz"` (X=offset), `"xz"` (Y=offset), or `"xy"` (Z=offset)."""
    p = str(plane or "yz").strip().lower().lstrip("+-")
    off = float(offset)
    if p in ("yz", "zy", "x"):
        pl = bd.Plane(origin=(off, 0.0, 0.0), x_dir=(0.0, 1.0, 0.0), z_dir=(1.0, 0.0, 0.0))
    elif p in ("xz", "zx", "y"):
        pl = bd.Plane(origin=(0.0, off, 0.0), x_dir=(1.0, 0.0, 0.0), z_dir=(0.0, 1.0, 0.0))
    elif p in ("xy", "yx", "z"):
        pl = bd.Plane(origin=(0.0, 0.0, off), x_dir=(1.0, 0.0, 0.0), z_dir=(0.0, 0.0, 1.0))
    else:
        raise ValueError("unknown mirror plane %r (expected yz, xz, or xy)" % plane)
    res = bd.mirror(shape, about=pl)
    solids = list(res.solids()) if hasattr(res, "solids") else [res]
    return clean_solid(solids[0]) if len(solids) == 1 else res


def shell_solid(shape, wall, open_faces=None):
    """Hollow `shape` inward by `wall` mm, optionally removing `open_faces`."""
    w = abs(float(wall))
    if w <= 0:
        raise ValueError("shell_solid requires wall > 0")
    openings = None
    if open_faces is not None:
        openings = list(open_faces) if isinstance(open_faces, (list, tuple)) else [open_faces]
    return clean_solid(bd.offset(shape, amount=-w, openings=openings))


def _auto_hole_depth(base):
    bb = bbox_info(base)
    return max(bb.dx, bb.dy, bb.dz) + 10.0


def counterbore_hole(base, at, axis, bore_d, cbore_d, cbore_depth, depth=None):
    """Cut a counterbored hole starting just outside `at` along `axis`."""
    vn = _axis_vec(axis).normalized()
    vx, vy, vz = float(vn.X), float(vn.Y), float(vn.Z)
    ax, ay, az = (float(v) for v in at)
    start = (ax - 0.3 * vx, ay - 0.3 * vy, az - 0.3 * vz)
    total_d = float(depth) if depth is not None else _auto_hole_depth(base)
    c1 = cyl(float(bore_d), total_d + 0.6, at=start, axis=vn, centered=False)
    c2 = cyl(float(cbore_d), float(cbore_depth) + 0.3, at=start, axis=vn, centered=False)
    return cut(base, c1, c2)


def countersink_hole(base, at, axis, bore_d, csink_d, depth=None, angle=90.0):
    """Cut a countersunk hole starting just outside `at` along `axis`."""
    vn = _axis_vec(axis).normalized()
    vx, vy, vz = float(vn.X), float(vn.Y), float(vn.Z)
    ax, ay, az = (float(v) for v in at)
    half_ang = math.radians(max(10.0, min(170.0, float(angle))) * 0.5)
    sink_h = max(0.5, 0.5 * (float(csink_d) - float(bore_d)) / math.tan(half_ang))
    start = (ax - 0.3 * vx, ay - 0.3 * vy, az - 0.3 * vz)
    total_d = float(depth) if depth is not None else _auto_hole_depth(base)
    c1 = cyl(float(bore_d), total_d + 0.6, at=start, axis=vn, centered=False)
    c2 = cone(float(csink_d) + 0.6 * math.tan(half_ang), float(bore_d), sink_h + 0.3, at=start, axis=vn, centered=False)
    return cut(base, c1, c2)


def _extrude_on_axis(face_or_sketch, length, at=(0.0, 0.0, 0.0), axis=(0.0, 0.0, 1.0), centered=False):
    if centered:
        vn = _axis_vec(axis).normalized()
        at = tuple(float(a) - 0.5 * float(length) * float(d) for a, d in zip(at, (vn.X, vn.Y, vn.Z)))
    pl = plane_at(at, axis)
    sol = bd.extrude(pl * face_or_sketch, amount=float(length))
    return clean_solid(sol)


def rhs_beam(w, h, t, length, at=(0.0, 0.0, 0.0), axis=(0.0, 0.0, 1.0), centered=False):
    """Hollow rectangular structural tube (`w x h`, wall `t`) along `axis`."""
    w, h, t, length = float(w), float(h), float(t), float(length)
    if 2.0 * t >= min(w, h):
        raise ValueError("rhs_beam wall 2*t must be < min(w, h)")
    outer_r = min(2.0 * t, 0.25 * min(w, h))
    inner_r = max(0.5, outer_r - t)
    with bd.BuildSketch() as sk:
        bd.RectangleRounded(w, h, radius=outer_r)
        bd.RectangleRounded(w - 2.0 * t, h - 2.0 * t, radius=inner_r, mode=bd.Mode.SUBTRACT)
    return _extrude_on_axis(sk.sketch, length, at=at, axis=axis, centered=centered)


def shs_beam(b, t, length, at=(0.0, 0.0, 0.0), axis=(0.0, 0.0, 1.0), centered=False):
    """Hollow square structural tube (`b x b`, wall `t`) along `axis`."""
    return rhs_beam(b, b, t, length, at=at, axis=axis, centered=centered)


def h_beam(h, b, tw, tf, length, at=(0.0, 0.0, 0.0), axis=(0.0, 0.0, 1.0), centered=False):
    """Rolled H/I structural beam (`h` height, `b` flange width, `tw` web, `tf` flange) along `axis`."""
    h, b, tw, tf, length = float(h), float(b), float(tw), float(tf), float(length)
    with bd.BuildSketch() as sk:
        bd.Rectangle(b, h)
        clear_x = (b - tw) * 0.5
        clear_y = h - 2.0 * tf
        if clear_x > 0 and clear_y > 0:
            for sx in (-1.0, 1.0):
                with bd.Locations((sx * (tw * 0.5 + clear_x * 0.5), 0.0)):
                    bd.Rectangle(clear_x + 0.5, clear_y, mode=bd.Mode.SUBTRACT)
    return _extrude_on_axis(sk.sketch, length, at=at, axis=axis, centered=centered)


def flange(od, id, thickness, bolt_circle_d=0.0, bolt_count=0, bolt_d=0.0, at=(0.0, 0.0, 0.0), axis=(0.0, 0.0, 1.0), centered=False):
    """Circular flange with optional central bore and bolt hole circle."""
    od, id_v, th = float(od), float(id), float(thickness)
    with bd.BuildSketch() as sk:
        bd.Circle(od * 0.5)
        if id_v > 0:
            bd.Circle(id_v * 0.5, mode=bd.Mode.SUBTRACT)
        if bolt_circle_d and bolt_count and bolt_d:
            with bd.PolarLocations(radius=float(bolt_circle_d) * 0.5, count=int(bolt_count)):
                bd.Circle(float(bolt_d) * 0.5, mode=bd.Mode.SUBTRACT)
    return _extrude_on_axis(sk.sketch, th, at=at, axis=axis, centered=centered)


def bearing(id, od, width, at=(0.0, 0.0, 0.0), axis=(0.0, 0.0, 1.0), centered=False):
    """Watertight single-solid radial ball bearing placeholder (`id`, `od`, `width`) with recessed seal groove."""
    id_v, od_v, w = float(id), float(od), float(width)
    if od_v <= id_v:
        raise ValueError("bearing od must be > id")
    body = tube(od_v, id_v, w, at=at, axis=axis, centered=centered)
    mid_d_out = id_v + 0.80 * (od_v - id_v)
    mid_d_in = id_v + 0.22 * (od_v - id_v)
    groove_d = max(0.4, min(1.5, 0.12 * w))
    if mid_d_out > mid_d_in + 0.5 and w > 2.4 * groove_d:
        vn = _axis_vec(axis).normalized()
        vx, vy, vz = float(vn.X), float(vn.Y), float(vn.Z)
        ax, ay, az = (float(v) for v in at)
        z0 = -0.5 * w if centered else 0.0
        g1 = tube(mid_d_out, mid_d_in, groove_d + 0.2,
                  at=(ax + (z0 - 0.2) * vx, ay + (z0 - 0.2) * vy, az + (z0 - 0.2) * vz), axis=vn, centered=False)
        g2 = tube(mid_d_out, mid_d_in, groove_d + 0.2,
                  at=(ax + (z0 + w - groove_d) * vx, ay + (z0 + w - groove_d) * vy, az + (z0 + w - groove_d) * vz), axis=vn, centered=False)
        body = cut(body, g1, g2)
    return clean_solid(body)


def extrusion_profile(size=20.0, length=100.0, at=(0.0, 0.0, 0.0), axis=(0.0, 0.0, 1.0), centered=False):
    """Generic T-slot aluminum extrusion (`size=20|30|40`, `length`) with center bore and 4 slots."""
    s, ln = float(size), float(length)
    slot_w = 0.28 * s
    lip_w = 0.42 * s
    bore_d = 0.25 * s
    with bd.BuildSketch() as sk:
        bd.RectangleRounded(s, s, radius=0.06 * s)
        bd.Circle(bore_d * 0.5, mode=bd.Mode.SUBTRACT)
        for ang in (0.0, 90.0, 180.0, 270.0):
            with bd.Locations(bd.Rot(Z=ang) * bd.Pos(s * 0.42, 0.0)):
                bd.Rectangle(0.22 * s, slot_w, mode=bd.Mode.SUBTRACT)
            with bd.Locations(bd.Rot(Z=ang) * bd.Pos(s * 0.33, 0.0)):
                bd.Rectangle(0.12 * s, lip_w, mode=bd.Mode.SUBTRACT)
    return _extrude_on_axis(sk.sketch, ln, at=at, axis=axis, centered=centered)


_ISO_NOMINAL_D = {
    "M3": 3.0, "M4": 4.0, "M5": 5.0, "M6": 6.0, "M8": 8.0, "M10": 10.0,
    "M12": 12.0, "M14": 14.0, "M16": 16.0, "M20": 20.0, "M24": 24.0, "M30": 30.0,
}


def iso_bolt(size="M8", length=25.0, standard="iso4014", at=(0.0, 0.0, 0.0), axis=(0.0, 0.0, 1.0), centered=False):
    """ISO hex-head bolt (`size="M8"` or float mm), head seated at `at` and shank extending along `+axis`."""
    if isinstance(size, (int, float)):
        d = float(size)
    else:
        key = str(size or "M8").strip().upper().split("-")[0]
        d = _ISO_NOMINAL_D.get(key, 8.0)
    ln = max(d, float(length))
    head_h = max(2.0, 0.65 * d)
    flat_w = max(d + 2.0, 1.62 * d)
    pl_head = plane_at(at, axis)
    vn = _axis_vec(axis).normalized()
    vx, vy, vz = float(vn.X), float(vn.Y), float(vn.Z)
    ax, ay, az = (float(v) for v in at)
    with bd.BuildSketch(pl_head) as sk:
        bd.RegularPolygon(radius=flat_w / math.sqrt(3.0), side_count=6)
    head = bd.extrude(sk.sketch, amount=-head_h)
    shank_start = (ax - 0.1 * vx, ay - 0.1 * vy, az - 0.1 * vz)
    shank = cyl(d, ln + 0.1, at=shank_start, axis=vn, centered=False)
    bolt = union(head, shank)
    if centered:
        bolt = place(bolt, pos=(-0.5 * ln * vx, -0.5 * ln * vy, -0.5 * ln * vz))
    return bolt


class Port:
    """Oriented 3D mating frame (`origin`, outward `normal`, optional `x_dir`) for deterministic zero-gap assembly.

    Works both inside OpenCASCADE (`build123d`) sandboxes and in pure-Python SE(3) host solvers.
    """

    def __init__(self, origin=(0.0, 0.0, 0.0), normal=(0.0, 0.0, 1.0), x_dir=None):
        ox, oy, oz = (float(v) for v in origin)
        nx, ny, nz = _vec3_norm(_parse_axis3(normal))
        ref = (1.0, 0.0, 0.0) if abs(nz) > 0.9 else (0.0, 0.0, 1.0)
        if x_dir is not None:
            rx, ry, rz = _parse_axis3(x_dir)
            dot = rx * nx + ry * ny + rz * nz
            px, py, pz = rx - dot * nx, ry - dot * ny, rz - dot * nz
            if math.hypot(math.hypot(px, py), pz) > 1e-6:
                xx, xy, xz = _vec3_norm((px, py, pz))
            else:
                xx, xy, xz = _vec3_norm(_vec3_cross(ref, (nx, ny, nz)))
        else:
            xx, xy, xz = _vec3_norm(_vec3_cross(ref, (nx, ny, nz)))
        yx, yy, yz = _vec3_norm(_vec3_cross((nx, ny, nz), (xx, xy, xz)))

        self.origin_xyz = (ox, oy, oz)
        self.normal_xyz = (nx, ny, nz)
        self.x_xyz = (xx, xy, xz)
        self.y_xyz = (yx, yy, yz)
        if bd is not None:
            self.origin = bd.Vector(ox, oy, oz)
            self.normal = bd.Vector(nx, ny, nz)
            self.plane = bd.Plane(origin=self.origin, x_dir=bd.Vector(xx, xy, xz), z_dir=self.normal)
        else:
            self.origin = self.origin_xyz
            self.normal = self.normal_xyz
            self.plane = None

    def to_matrix4(self):
        ox, oy, oz = self.origin_xyz
        xx, xy, xz = self.x_xyz
        yx, yy, yz = self.y_xyz
        zx, zy, zz = self.normal_xyz
        return (
            (xx, yx, zx, ox),
            (xy, yy, zy, oy),
            (xz, yz, zz, oz),
            (0.0, 0.0, 0.0, 1.0),
        )

    @classmethod
    def from_matrix4(cls, m):
        ox, oy, oz = m[0][3], m[1][3], m[2][3]
        xx, xy, xz = m[0][0], m[1][0], m[2][0]
        zx, zy, zz = m[0][2], m[1][2], m[2][2]
        return cls(origin=(ox, oy, oz), normal=(zx, zy, zz), x_dir=(xx, xy, xz))

    def transformed(self, mat4):
        return Port.from_matrix4(_mat4_mul(mat4, self.to_matrix4()))

    def location(self):
        _bd()
        if self.plane is None:
            self.origin = bd.Vector(*self.origin_xyz)
            self.normal = bd.Vector(*self.normal_xyz)
            self.plane = bd.Plane(origin=self.origin, x_dir=bd.Vector(*self.x_xyz), z_dir=self.normal)
        return self.plane.location


def _parse_axis3(axis):
    if isinstance(axis, str):
        key = axis.strip().lower()
        if key in _AXIS_MAP:
            return _AXIS_MAP[key]
        raise ValueError("unknown axis %r" % axis)
    if hasattr(axis, "X") and hasattr(axis, "Y") and hasattr(axis, "Z"):
        return (float(axis.X), float(axis.Y), float(axis.Z))
    if hasattr(axis, "direction"):
        d = axis.direction
        return (float(d.X), float(d.Y), float(d.Z))
    vals = tuple(float(v) for v in axis)
    if len(vals) != 3:
        raise ValueError("expected 3D vector, got %r" % (axis,))
    return vals


def _vec3_norm(v):
    ln = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if ln < 1e-12:
        raise ValueError("zero-length vector")
    return (v[0] / ln, v[1] / ln, v[2] / ln)


def _vec3_cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _mat4_mul(a, b):
    return tuple(
        tuple(sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4))
        for i in range(4)
    )


def _mat4_inv_rigid(m):
    # Inverse of SE(3) rigid matrix [R | t; 0 | 1] -> [R^T | -R^T t; 0 | 1]
    r00, r01, r02, tx = m[0]
    r10, r11, r12, ty = m[1]
    r20, r21, r22, tz = m[2]
    itx = -(r00 * tx + r10 * ty + r20 * tz)
    ity = -(r01 * tx + r11 * ty + r21 * tz)
    itz = -(r02 * tx + r12 * ty + r22 * tz)
    return (
        (r00, r10, r20, itx),
        (r01, r11, r21, ity),
        (r02, r12, r22, itz),
        (0.0, 0.0, 0.0, 1.0),
    )


def _mat4_rot_z(deg: float):
    rad = math.radians(float(deg))
    c, s = math.cos(rad), math.sin(rad)
    return (
        (c, -s, 0.0, 0.0),
        (s, c, 0.0, 0.0),
        (0.0, 0.0, 1.0, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    )


def _mat4_from_pos_rot(pos=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0)):
    rx, ry, rz = (math.radians(float(v)) for v in rot)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    mx = ((1, 0, 0, 0), (0, cx, -sx, 0), (0, sx, cx, 0), (0, 0, 0, 1))
    my = ((cy, 0, sy, 0), (0, 1, 0, 0), (-sy, 0, cy, 0), (0, 0, 0, 1))
    mz = ((cz, -sz, 0, 0), (sz, cz, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1))
    r = _mat4_mul(mz, _mat4_mul(my, mx))
    px, py, pz = (float(v) for v in pos)
    return (
        (r[0][0], r[0][1], r[0][2], px),
        (r[1][0], r[1][1], r[1][2], py),
        (r[2][0], r[2][1], r[2][2], pz),
        (0.0, 0.0, 0.0, 1.0),
    )


def solve_port_mate_matrix(moving_port: Port, fixed_port: Port, offset: float = 0.0, roll_deg: float = 0.0, opposed: bool = True):
    """Compute exact 4x4 SE(3) rigid transform aligning `moving_port` onto `fixed_port`."""
    fx, fy, fz = fixed_port.origin_xyz
    nx, ny, nz = fixed_port.normal_xyz
    tx, ty, tz = fx + nx * float(offset), fy + ny * float(offset), fz + nz * float(offset)
    target_z = (-nx, -ny, -nz) if opposed else (nx, ny, nz)
    target_p = Port(origin=(tx, ty, tz), normal=target_z, x_dir=fixed_port.x_xyz)
    m_target = target_p.to_matrix4()
    if abs(float(roll_deg)) > 1e-9:
        m_target = _mat4_mul(m_target, _mat4_rot_z(roll_deg))
    return _mat4_mul(m_target, _mat4_inv_rigid(moving_port.to_matrix4()))


def _apply_mat4_to_shape(shape, mat4):
    if shape is None:
        return None
    _bd()
    src_p = Port(origin=(0.0, 0.0, 0.0), normal=(0.0, 0.0, 1.0), x_dir=(1.0, 0.0, 0.0))
    dst_p = Port.from_matrix4(mat4)
    loc = dst_p.location() * src_p.location().inverse()
    return clean_solid(shape.moved(loc))


def with_connectors(shape, **ports):
    """Attach named `Port` connectors onto a solid (`shape.connectors = {...}`) for `ConnectorAssembly`."""
    conn = {k: (v if isinstance(v, Port) else Port(*v)) for k, v in ports.items()}
    try:
        shape.connectors = conn
        return shape
    except AttributeError:
        return (shape, conn)


class ConnectorAssembly:
    """ArtiCAD-style (`P1`) Kinematic-Tree Port-Frame Assembly Solver.

    Eliminates manual 3D Euler trigonometry in `assemble(P)`: parts declare local `Port` frames
    and mate onto parent ports (`asm.mate(...)`), automatically propagating world transforms
    to all downstream ports, emitting `MATES` for `assembly_audit.py`, and synthesizing exact
    world `pivot`/`axis` + descendant part groups for `TIMELINE` animations.
    """

    def __init__(self):
        self._solids = {}
        self._world_ports = {}
        self._transforms = {}
        self._children = {}
        self._mates = []
        self._joints = {}

    @staticmethod
    def _unpack_part(part_or_tuple, extra_ports=None):
        ports = {}
        shape = part_or_tuple
        if isinstance(part_or_tuple, tuple) and len(part_or_tuple) == 2 and isinstance(part_or_tuple[1], dict):
            shape, pdict = part_or_tuple
            ports.update(pdict)
        elif hasattr(part_or_tuple, "connectors") and isinstance(part_or_tuple.connectors, dict):
            ports.update(part_or_tuple.connectors)
        if extra_ports:
            ports.update(extra_ports)
        norm_ports = {k: (v if isinstance(v, Port) else Port(*v)) for k, v in ports.items()}
        return shape, norm_ports

    def add_root(self, name: str, part=None, ports: dict = None, pos=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0)):
        shape, local_ports = self._unpack_part(part, ports)
        mat = _mat4_from_pos_rot(pos=pos, rot=rot)
        self._transforms[name] = mat
        self._solids[name] = _apply_mat4_to_shape(shape, mat)
        self._world_ports[name] = {pn: p.transformed(mat) for pn, p in local_ports.items()}
        self._children.setdefault(name, [])
        return self._solids[name]

    def mate(
        self,
        child_name: str,
        child_part,
        child_port,
        parent_name: str,
        parent_port,
        ports: dict = None,
        kind: str = "rigid_flush",
        offset: float = 0.0,
        roll_deg: float = 0.0,
        opposed: bool = True,
        dof: str = None,
    ):
        """Place `child_name` by mating `child_port` onto `parent_name`'s world `parent_port`."""
        if parent_name not in self._transforms:
            raise KeyError("parent part %r has not been added to ConnectorAssembly" % parent_name)
        shape, local_ports = self._unpack_part(child_part, ports)
        cp = local_ports[child_port] if isinstance(child_port, str) else child_port
        pp = self._world_ports[parent_name][parent_port] if isinstance(parent_port, str) else parent_port
        if not isinstance(cp, Port) or not isinstance(pp, Port):
            raise TypeError("child_port and parent_port must resolve to cadlib.Port")

        mat = solve_port_mate_matrix(cp, pp, offset=offset, roll_deg=roll_deg, opposed=opposed)
        self._transforms[child_name] = mat
        self._solids[child_name] = _apply_mat4_to_shape(shape, mat)
        self._world_ports[child_name] = {pn: p.transformed(mat) for pn, p in local_ports.items()}
        self._children.setdefault(parent_name, []).append(child_name)
        self._children.setdefault(child_name, [])

        self._mates.append({"a": parent_name, "b": child_name, "kind": kind})
        inferred_dof = dof or ("revolute" if "revolute" in kind else ("prismatic" if "slide" in kind else "rigid"))
        mated_world = cp.transformed(mat)
        self._joints[child_name] = {
            "parent": parent_name,
            "child": child_name,
            "kind": kind,
            "dof": inferred_dof,
            "pivot": [round(v, 4) for v in mated_world.origin_xyz],
            "axis": [round(v, 6) for v in pp.normal_xyz],
        }
        return self._solids[child_name]

    def world_port(self, part_name: str, port_name: str) -> Port:
        return self._world_ports[part_name][port_name]

    def descendants(self, part_name: str, include_self: bool = True) -> list[str]:
        out = [part_name] if include_self else []
        queue = list(self._children.get(part_name) or [])
        while queue:
            cur = queue.pop(0)
            if cur not in out:
                out.append(cur)
                queue.extend(self._children.get(cur) or [])
        return out

    def to_timeline_track(self, joint_child: str, frame_angles_or_shifts: list, include_descendants: bool = True) -> dict:
        """Build an exact `meta['TIMELINE']['tracks']` entry from the solved joint pivot/axis & kinematic subtree."""
        j = self._joints[joint_child]
        parts = self.descendants(joint_child, include_self=True) if include_descendants else [joint_child]
        ax = j["axis"]
        keys = []
        for item in frame_angles_or_shifts:
            frame, val = int(item[0]), float(item[1])
            if j["dof"] == "prismatic":
                keys.append([frame, round(ax[0] * val, 4), round(ax[1] * val, 4), round(ax[2] * val, 4), 0.0])
            else:
                keys.append([frame, 0.0, 0.0, 0.0, round(val, 4)])
        return {
            "parts": parts,
            "pivot": j["pivot"],
            "axis": j["axis"],
            "keys": keys,
        }

    def parts(self) -> dict:
        return dict(self._solids)

    def mates(self) -> list[dict]:
        return list(self._mates)

    def joints(self) -> dict:
        return dict(self._joints)


def connect_ports(shape, moving_port, fixed_port, offset=0.0, roll_deg=0.0):
    """Transform `shape` so `moving_port` mates face-to-face (`normal` opposed) onto `fixed_port` (+ optional axial offset)."""
    mat = solve_port_mate_matrix(moving_port, fixed_port, offset=offset, roll_deg=roll_deg, opposed=True)
    return _apply_mat4_to_shape(shape, mat)


def bolted_joint_pair(part_a, part_b, bolt_pts, axis="x", bolt_size="M3", length=10.0, cbore_depth=None):
    """Drill counterbored clearance holes in `part_a`, matching holes in `part_b`, and return `(a, b, [bolts])` flush with head seated inside counterbore."""
    _bd()
    vn = _axis_vec(axis).normalized()
    vx, vy, vz = float(vn.X), float(vn.Y), float(vn.Z)
    d = float(bolt_size) if isinstance(bolt_size, (int, float)) else _ISO_NOMINAL_D.get(str(bolt_size or "M3").strip().upper().split("-")[0], 3.0)
    bore_d = round(d * 1.15, 2)
    tap_d = round(d * 1.08, 2)
    cb_d = round(max(d + 2.6, 1.85 * d), 2)
    cb_depth = float(cbore_depth if cbore_depth is not None else max(2.2, 0.75 * d + 0.6))
    bb_b = bbox_info(part_b)
    b_proj_max = max(cx * vx + cy * vy + cz * vz for cx in (bb_b.xmin, bb_b.xmax) for cy in (bb_b.ymin, bb_b.ymax) for cz in (bb_b.zmin, bb_b.zmax))
    a_cut, b_cut, bolts = part_a, part_b, []
    for pt in bolt_pts:
        hx, hy, hz = (float(v) for v in pt)
        pt_proj = hx * vx + hy * vy + hz * vz
        seat = (hx + cb_depth * vx, hy + cb_depth * vy, hz + cb_depth * vz)
        # Cut counterbore + clearance thru part_a and matching hole into part_b
        a_cut = counterbore_hole(a_cut, at=(hx - 0.1 * vx, hy - 0.1 * vy, hz - 0.1 * vz), axis=vn,
                                 bore_d=bore_d, cbore_d=cb_d, cbore_depth=cb_depth + 0.1, depth=float(length) + 1.0)
        shank_len = max(d + 2.0, float(length) - cb_depth)
        b_depth = min(shank_len + 0.8, max(3.0, b_proj_max - pt_proj - cb_depth + 0.8))
        b_cut = cut(b_cut, cyl(tap_d, b_depth, at=(seat[0] - 0.2 * vx, seat[1] - 0.2 * vy, seat[2] - 0.2 * vz), axis=vn))
        bolts.append(iso_bolt(bolt_size, length=min(shank_len, b_depth - 0.4), at=seat, axis=vn))
    return a_cut, b_cut, bolts


def bearing_seat_cut(housing, od, width, at, axis="z", radial_clear=0.1, bore_extra=0.0):
    """Cut stepped precision bearing housing seat (`od + 2*radial_clear`) + central thru-shaft aperture."""
    vn = _axis_vec(axis).normalized()
    vx, vy, vz = float(vn.X), float(vn.Y), float(vn.Z)
    ax, ay, az = (float(v) for v in at)
    seat = cyl(float(od) + 2.0 * float(radial_clear), float(width) + float(bore_extra),
               at=(ax - 0.2 * vx, ay - 0.2 * vy, az - 0.2 * vz), axis=vn)
    thru = cyl(0.72 * float(od), float(width) + float(bore_extra) + 40.0,
               at=(ax - 20.0 * vx, ay - 20.0 * vy, az - 20.0 * vz), axis=vn)
    return cut(housing, seat, thru)


def keyed_pad_pair(finger, pad_size, pocket_depth=1.5, at=(0.0, 0.0, 0.0), inward_axis="-y"):
    """Mill locating pocket of depth `pocket_depth` into `finger` and build stepped pad flush-seated inside it.

    `at` is the center of the contact plane between finger inner face and pad base; pad extends along `inward_axis`
    and its tenon engages `-inward_axis` by `pocket_depth`. Returns `(finger_milled, pad_solid)`.
    """
    vn = _axis_vec(inward_axis).normalized()
    vx, vy, vz = float(vn.X), float(vn.Y), float(vn.Z)
    lx, ly, lz = (float(v) for v in pad_size)
    ax, ay, az = (float(v) for v in at)
    d_in = abs(vx) * lx + abs(vy) * ly + abs(vz) * lz
    pk_depth = float(pocket_depth)
    # Pocket dimensions slightly larger (+0.2 mm) in transverse directions; tenon fits snugly
    pkt_dx = lx if abs(vx) > 0.5 else lx + 0.2
    pkt_dy = ly if abs(vy) > 0.5 else ly + 0.2
    pkt_dz = lz if abs(vz) > 0.5 else lz + 0.2
    # Shift pocket center outward (+1.0*vn) with depth (pk_depth + 2.0) so pocket bottom sits EXACTLY at (at - pk_depth*vn)
    pkt_c = (ax + (1.0 - 0.5 * pk_depth) * vx, ay + (1.0 - 0.5 * pk_depth) * vy, az + (1.0 - 0.5 * pk_depth) * vz)
    pkt_sizes = (pk_depth + 2.0 if abs(vx) > 0.5 else pkt_dx,
                 pk_depth + 2.0 if abs(vy) > 0.5 else pkt_dy,
                 pk_depth + 2.0 if abs(vz) > 0.5 else pkt_dz)
    finger_milled = cut(finger, box(pkt_sizes[0], pkt_sizes[1], pkt_sizes[2], at=pkt_c, center_xy=True, center_z=True))

    face_c = (ax + 0.5 * d_in * vx, ay + 0.5 * d_in * vy, az + 0.5 * d_in * vz)
    pad_face = box(lx, ly, lz, at=face_c, center_xy=True, center_z=True)
    tenon_c = (ax - 0.5 * pk_depth * vx, ay - 0.5 * pk_depth * vy, az - 0.5 * pk_depth * vz)
    tenon_sizes = (pk_depth if abs(vx) > 0.5 else max(2.0, lx - 0.4),
                   pk_depth if abs(vy) > 0.5 else max(2.0, ly - 0.4),
                   pk_depth if abs(vz) > 0.5 else max(2.0, lz - 0.4))
    tenon = box(tenon_sizes[0], tenon_sizes[1], tenon_sizes[2], at=tenon_c, center_xy=True, center_z=True)
    return finger_milled, union(pad_face, tenon)


def guide_rail_stage(body, rail_d=6.0, rail_span=80.0, rail_spacing_z=20.0, axis="y",
                     ear_x=326.5, z_center=395.0, radial_clear=0.15):
    """Bore captive `Ø(rail_d + 2*radial_clear)` thru-holes at `z_center +- rail_spacing_z/2` into `body` end-clamps and generate twin rails."""
    vn = _axis_vec(axis).normalized()
    vx, vy, vz = float(vn.X), float(vn.Y), float(vn.Z)
    half_s = 0.5 * float(rail_span)
    bore_d = float(rail_d) + 2.0 * float(radial_clear)
    b = body
    rails = []
    for dz in (0.5 * float(rail_spacing_z), -0.5 * float(rail_spacing_z)):
        cx = float(ear_x)
        cz = float(z_center) + dz
        start = (cx - half_s * vx, -half_s * vy, cz - half_s * vz)
        bore_start = (cx - (half_s + 2.0) * vx, -(half_s + 2.0) * vy, cz - (half_s + 2.0) * vz)
        b = cut(b, cyl(bore_d, float(rail_span) + 4.0, at=bore_start, axis=vn))
        rails.append(cyl(float(rail_d), float(rail_span), at=start, axis=vn))
    return b, rails[0], rails[1]


def hex_nut(size="M8", at=(0.0, 0.0, 0.0), axis=(0.0, 0.0, 1.0), centered=False):
    """ISO 4032 hex nut (`size='M8'` or float mm) seated at `at` along `+axis`."""
    bd = _bd()
    if isinstance(size, (int, float)):
        d = float(size)
    else:
        key = str(size or "M8").strip().upper().split("-")[0]
        d = _ISO_NOMINAL_D.get(key, 8.0)
    thick = max(2.2, 0.85 * d)
    flat_w = max(d + 2.0, 1.62 * d)
    pl = plane_at(at, axis)
    with bd.BuildSketch(pl) as sk:
        bd.RegularPolygon(radius=flat_w / math.sqrt(3.0), side_count=6)
        bd.Circle(0.5 * d, mode=bd.Mode.SUBTRACT)
    return _extrude_on_axis(sk.sketch, thick, at=at, axis=axis, centered=centered)


def nema_motor(frame=17, body_len=40.0, shaft_len=24.0, at=(0.0, 0.0, 0.0), axis=(0.0, 0.0, 1.0)):
    """Standard NEMA 17/23/34 (or frame 24) stepper motor envelope with pilot ring & output shaft along `+axis`."""
    bd = _bd()
    specs = {
        17: (42.3, 22.0, 2.0, 5.0),
        23: (57.2, 38.1, 1.6, 8.0),
        24: (60.0, 50.0, 3.0, 14.0),
        34: (86.0, 73.0, 2.0, 14.0),
    }
    w, pilot_d, pilot_h, shaft_d = specs.get(int(frame), specs[17])
    vn = _axis_vec(axis).normalized()
    vx, vy, vz = float(vn.X), float(vn.Y), float(vn.Z)
    ax, ay, az = (float(v) for v in at)
    with bd.BuildSketch(plane_at(at, axis)) as sk:
        bd.RectangleRounded(w, w, radius=0.08 * w)
    body = bd.extrude(sk.sketch, amount=-float(body_len))
    pilot = cyl(pilot_d, float(pilot_h), at=at, axis=vn, centered=False)
    shaft = cyl(shaft_d, float(shaft_len), at=(ax + pilot_h * vx, ay + pilot_h * vy, az + pilot_h * vz), axis=vn, centered=False)
    return clean_solid(union(body, pilot, shaft))


def linear_rail_block(series="MGN12", rail_len=200.0, block_pos=0.0, at=(0.0, 0.0, 0.0), axis=(1.0, 0.0, 0.0)):
    """HIWIN-style linear guide rail + carriage block envelope (`MGN12`, `MGN15`, `HGR20`) returning `(rail, block)`."""
    specs = {
        "MGN12": (12.0, 8.0, 27.0, 10.0, 45.4, 3.0),
        "MGN15": (15.0, 10.0, 32.0, 12.0, 58.8, 4.0),
        "HGR20": (20.0, 17.5, 44.0, 22.0, 77.5, 8.0),
    }
    rail_w, rail_h, bw, bh, bl, z_off = specs.get(str(series or "MGN12").strip().upper(), specs["MGN12"])
    vn = _axis_vec(axis).normalized()
    vx, vy, vz = float(vn.X), float(vn.Y), float(vn.Z)
    ax, ay, az = (float(v) for v in at)
    bd = _bd()
    with bd.BuildSketch(plane_at(at, axis)) as sk_r:
        bd.Rectangle(rail_w, rail_h)
    rail = bd.extrude(sk_r.sketch, amount=float(rail_len))
    b_start = (ax + float(block_pos) * vx, ay + float(block_pos) * vy, az + z_off + float(block_pos) * vz)
    with bd.BuildSketch(plane_at(b_start, axis)) as sk_b:
        bd.Rectangle(bw, bh)
    block = bd.extrude(sk_b.sketch, amount=float(bl))
    return clean_solid(rail), clean_solid(block)
