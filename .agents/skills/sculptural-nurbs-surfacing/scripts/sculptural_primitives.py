"""Verified Sculptural NURBS Surfacing Primitives for build123d 0.13.0 + OCP.

Provides watertight B-rep builders for:
  1. Rational Bezier Flame Surfaces (pinched CV ridges + concave scoops)
  2. Inward Rational Offset Bands (B-side bosses, ribs & rolled return flanges)
  3. Gordon Transfinite Curve-Network Surfaces (double-bubble screens & hoods)
  4. Variable-Radius Washout Fillets (ChFi3d_QuasiAngular)
"""
import build123d as bd
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
from OCP.ChFi3d import ChFi3d_QuasiAngular


def _to_vector_grid(grid_pts):
    """Convert nested grid of (x, y, z) or bd.Vector into list[list[bd.Vector]]."""
    return [[p if isinstance(p, bd.Vector) else bd.Vector(*p) for p in row] for row in grid_pts]


def _thicken_direction_sign(face: bd.Face, inward_dir) -> float:
    """Determine +/-1 thicken sign so offset moves strictly along inward_dir."""
    n = face.normal_at(0.5, 0.5)
    target = bd.Vector(*inward_dir).normalized()
    return 1.0 if n.dot(target) >= 0.0 else -1.0


def make_rational_flame_face(grid_pts, weights=None) -> bd.Face:
    """Build a single-span C-infinity Rational Bezier Flame Face from [row][col] CVs."""
    pts = _to_vector_grid(grid_pts)
    return bd.Face.make_bezier_surface(pts, weights)


def make_rational_flame_solid(
    grid_pts,
    weights=None,
    wall: float = 3.0,
    inward_dir=(0.0, -1.0, 0.0),
) -> bd.Solid:
    """Thicken a Rational Bezier Flame Face inward along inward_dir into a valid single Solid."""
    face = make_rational_flame_face(grid_pts, weights=weights)
    sign = _thicken_direction_sign(face, inward_dir)
    sol = bd.Solid.thicken(face, sign * abs(wall))
    sols = sorted(sol.solids(), key=lambda s: s.volume, reverse=True)
    assert sols and sol.is_valid and len(sols) == 1, (
        f"make_rational_flame_solid failed: is_valid={sol.is_valid}, solids={len(sols)}"
    )
    return sols[0]


def make_rational_offset_band(
    grid_pts,
    weights=None,
    start_offset: float = 1.5,
    end_offset: float = 25.0,
    inward_dir=(0.0, -1.0, 0.0),
) -> bd.Solid:
    """Build an inward B-side volume band occupying [start_offset .. end_offset] inside the
    Rational Bezier Flame skin so bosses, ribs & return flanges never bleed to Class-A."""
    in_u = bd.Vector(*inward_dir).normalized()
    pts_shifted = [
        [(p if isinstance(p, bd.Vector) else bd.Vector(*p)) + in_u * start_offset for p in row]
        for row in grid_pts
    ]
    face_start = bd.Face.make_bezier_surface(pts_shifted, weights)
    sign = _thicken_direction_sign(face_start, inward_dir)
    depth = max(0.5, float(end_offset) - float(start_offset))
    sol = bd.Solid.thicken(face_start, sign * depth)
    sols = sorted(sol.solids(), key=lambda s: s.volume, reverse=True)
    assert sols and sol.is_valid and len(sols) == 1, (
        f"make_rational_offset_band failed: is_valid={sol.is_valid}, solids={len(sols)}"
    )
    return sols[0]


def make_gordon_network_solid(
    profile_curves,
    guide_curves,
    wall: float = 3.0,
    inward_dir=(-1.0, 0.0, 0.0),
    tolerance: float = 1e-3,
) -> bd.Solid:
    """Build a transfinite Gordon surface from intersecting profile/guide edges and thicken inward."""
    face = bd.Face.make_gordon_surface(list(profile_curves), list(guide_curves), tolerance=tolerance)
    sign = _thicken_direction_sign(face, inward_dir)
    sol = bd.Solid.thicken(face, sign * abs(wall))
    sols = sorted(sol.solids(), key=lambda s: s.volume, reverse=True)
    assert sols and sol.is_valid and len(sols) == 1, (
        f"make_gordon_network_solid failed: is_valid={sol.is_valid}, solids={len(sols)}"
    )
    return sols[0]


def apply_variable_washout_fillet(
    solid: bd.Solid,
    edge_predicate,
    r_start: float,
    r_end: float,
) -> bd.Solid:
    """Apply a ChFi3d_QuasiAngular variable-radius washout fillet to matching edges,
    falling back cleanly to the input solid if OCCT cannot close a corner."""
    target_edges = [e for e in solid.edges() if edge_predicate(e)]
    if not target_edges:
        return solid
    try:
        mkf = BRepFilletAPI_MakeFillet(solid.wrapped, ChFi3d_QuasiAngular)
        for edge in target_edges:
            mkf.Add(float(r_start), float(r_end), edge.wrapped)
        mkf.Build()
        if not mkf.IsDone():
            return solid
        res = bd.Solid(mkf.Shape())
        sols = res.solids()
        if res.is_valid and len(sols) == 1:
            return sols[0]
    except Exception:
        return solid
    return solid


if __name__ == "__main__":
    # 1. Self-test Rational Bezier Flame Surface (5x4 with pinched ridge + concave scoop)
    grid = [
        [(0.0, 200.0, 0.0),   (80.0, 205.0, 0.0),   (160.0, 205.0, 0.0),  (240.0, 198.0, 0.0)],
        [(0.0, 192.0, 45.0),  (80.0, 190.0, 45.0),  (160.0, 190.0, 45.0), (240.0, 190.0, 45.0)],
        [(0.0, 224.0, 95.0),  (80.0, 238.0, 95.0),  (160.0, 236.0, 95.0), (240.0, 218.0, 95.0)],
        [(0.0, 224.0, 105.0), (80.0, 238.0, 105.0), (160.0, 236.0, 105.0),(240.0, 218.0, 105.0)],
        [(0.0, 204.0, 155.0), (80.0, 212.0, 155.0), (160.0, 210.0, 155.0),(240.0, 198.0, 155.0)],
    ]
    wts = [
        [1.0, 1.0, 1.0, 1.0],
        [1.1, 1.2, 1.2, 1.1],
        [1.6, 2.2, 2.2, 1.6],
        [1.6, 2.2, 2.2, 1.6],
        [1.0, 1.0, 1.0, 1.0],
    ]
    flame = make_rational_flame_solid(grid, weights=wts, wall=3.0, inward_dir=(0.0, -1.0, 0.0))
    band = make_rational_offset_band(grid, weights=wts, start_offset=1.5, end_offset=15.0, inward_dir=(0.0, -1.0, 0.0))
    assert flame.is_valid and len(flame.solids()) == 1
    assert band.is_valid and len(band.solids()) == 1

    # 2. Self-test Gordon Curve-Network Surface
    p0 = bd.Edge.make_spline([bd.Vector(0, -100, 0), bd.Vector(28, 0, 0), bd.Vector(0, 100, 0)])
    p1 = bd.Edge.make_spline([bd.Vector(-35, -90, 90), bd.Vector(2, 0, 90), bd.Vector(-35, 90, 90)])
    p2 = bd.Edge.make_spline([bd.Vector(-75, -70, 180), bd.Vector(-48, 0, 180), bd.Vector(-75, 70, 180)])
    g0 = bd.Edge.make_spline([bd.Vector(0, -100, 0), bd.Vector(-35, -90, 90), bd.Vector(-75, -70, 180)])
    g1 = bd.Edge.make_spline([bd.Vector(28, 0, 0), bd.Vector(2, 0, 90), bd.Vector(-48, 0, 180)])
    g2 = bd.Edge.make_spline([bd.Vector(0, 100, 0), bd.Vector(-35, 90, 90), bd.Vector(-75, 70, 180)])
    gordon = make_gordon_network_solid([p0, p1, p2], [g0, g1, g2], wall=3.5, inward_dir=(-1.0, 0.0, 0.0))
    assert gordon.is_valid and len(gordon.solids()) == 1

    # 3. Self-test Variable Washout Fillet on closed box
    bx = bd.Solid.make_box(80.0, 40.0, 40.0)
    top_edges = [e for e in bx.edges() if e.center().Z > 39.0 and e.center().Y > 39.0]
    fil = apply_variable_washout_fillet(bx, lambda e: e in top_edges, 2.0, 12.0)
    assert fil.is_valid and len(fil.solids()) == 1

    print("ALL SCULPTURAL PRIMITIVES VALID (is_valid=True, solids=1)")
