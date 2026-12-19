# 04 — Translating Alias Class-A ("Strak") Rules into Programmatic CAD (`build123d` / OpenCASCADE & Cycles QA)

When executing Class-A industrial design in Python CAD (`build123d` + OpenCASCADE `OCP`) rather than interactive Alias GUI tools, naive spline/loft calls easily violate Alias Golden Rules (producing 40-span interpolated B-splines, centerline kinks, flat extruded profiles, or 90° unmanufacturable walls). Use these exact `build123d` / OpenCASCADE patterns to enforce true Class-A geometry.

---

## 1. Constructing True Single-Span Bézier Curves & Surfaces (`Spans = 1`, Golden Rules 1–5)

### Why `Edge.make_spline(many_points)` Violates Golden Rule 3
Passing $N > 4$ points into `bd.Edge.make_spline(pts)` performs **cubic interpolation**, inserting $N - 3$ internal knots (`Spans = N - 3`, only `G2` at knots with `G3` torsion breaks and potential ogee overshoot!).

### Solution A — Direct Single-Span Bézier Curve from Control Polygon (Hulls)
Build curves directly from **`Degree + 1` monotonic Hull CVs** (`Degree 2` = 3 CVs, zero inflections possible; `Degree 3` = 4 CVs; `Degree 5` = 6 CVs):

```python
import build123d as bd
from OCP.Geom import Geom_BezierCurve
from OCP.TColgp import TColgp_Array1OfPnt
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
from OCP.gp import gp_Pnt


def make_bezier_edge(cv_pts: list[tuple[float, float, float]]) -> bd.Edge:
    """Single-span Bézier curve (Spans = 1, C-infinity internal continuity, Degree = len(cv_pts) - 1 <= 7)."""
    assert 2 <= len(cv_pts) <= 8, "Alias Golden Rule 3: Single-span Bézier must use 2..8 CVs (Degree 1..7)"
    arr = TColgp_Array1OfPnt(1, len(cv_pts))
    for i, (x, y, z) in enumerate(cv_pts, start=1):
        arr.SetValue(i, gp_Pnt(float(x), float(y), float(z)))
    bez = Geom_BezierCurve(arr)
    return bd.Edge(BRepBuilderAPI_MakeEdge(bez).Edge())
```

### Solution B — Direct 4-Sided Single-Span Bézier Surface Patch Across `Y = 0` (`1.5`, Golden Rules 4 & 5)
Instead of lofting two separate left/right half-surfaces (which risks centerline `G1` peaks or `Implied Curvature` flat bands), construct a **single `Geom_BezierSurface` CV grid spanning `y ∈ [-W, +W]`** with mirror-symmetric CVs:

```python
from OCP.Geom import Geom_BezierSurface
from OCP.TColgp import TColgp_Array2OfPnt
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace


def make_bezier_patch(cv_grid: list[list[tuple[float, float, float]]]) -> bd.Face:
    """Build an untrimmed 4-sided single-span Bézier Face from a (deg_u+1) x (deg_v+1) CV hull grid.
    For symmetric centerline slabs (roof, hood, upper nose, tank crown, fender), pass symmetric Y rows
    from -Y to +Y so Y=0 has mathematical C-infinity continuity with zero seam!"""
    nu = len(cv_grid)
    nv = len(cv_grid[0])
    assert 2 <= nu <= 8 and 2 <= nv <= 8, "Single-span Bézier grid must be 2..8 CVs in U and V (Degree <= 7)"
    poles = TColgp_Array2OfPnt(1, nu, 1, nv)
    for iu, row in enumerate(cv_grid, start=1):
        assert len(row) == nv
        for iv, (x, y, z) in enumerate(row, start=1):
            poles.SetValue(iu, iv, gp_Pnt(float(x), float(y), float(z)))
    surf = Geom_BezierSurface(poles)
    return bd.Face(BRepBuilderAPI_MakeFace(surf, 1e-6).Face())
```

---

## 2. Master Theoretical Slabs -> Chordal Blends -> Panel Split (`1.7`, `3.13`, `5.23–5.27`)

Never build adjacent bodywork panels (e.g., upper front cowl, `J20` side fairing, faux tank, matte-black waist bridge) as disconnected solids! Follow the exact 5-step Alias production pipeline:

1. **Calibrate Master Silhouette Against Reference Concept + Chassis Hardpoints**:
   - Project `P2.STEP` (or target chassis) and the CAD clay volume in matched orthographic `Side`/`Top`/`Front` + `85–100 mm` studio views overlaid directly on the concept artwork before cutting any panel seams.
   - Verify steering sweep (`±32°`) and suspension compression (`150 mm`) envelopes against the Master Volume first.
2. **Construct Overbuilt Primary Theoretical Slabs (`S1`)**:
   - Build clean single-span Bézier slabs (`Degree 2×3` or `3×3`) extended `15–30 mm` past their intersections so they cross along crisp **`G0` Theoretical Intersection Edges** (Golden Rule 7).
3. **Boolean / Shell Thicken & Apply Largest-to-Smallest Fillets (`S2`)**:
   - Fuse or trim the theoretical primary slabs cleanly, apply major secondary blends/fillets **largest radius first -> medium -> smallest** (`3.13`), and verify minimum radius $R_{\min} \ge 2.5\text{ mm}$.
4. **Split Master Shell into Interlocking Panels with Controlled Gaps & Underflush (`5.23`, `5.25`)**:
   - Slice the unified Master Shell with smooth single-span cutting ribbons (`1.5–2.5 mm` split gap) so neighboring panels automatically inherit **100% `G2` surface continuity and `0.00 mm` flushness** across every gap!
   - On stationary downstream trim, grilles, or optical lamp lenses, offset the stationary part **`1.0–2.5 mm` inward (underflush)** (`5.23`, `5.27`).
5. **Add Drafted Return Flanges (`+3°` to `+5°` to Mold Pull) & Blind B-Side Mounts (`5.24`, `5.26`)**:
   - Wrap panel perimeters inward via **`R 1.3–2.5 mm` outer edge radii** into **`10–15 mm` deep return flanges** drafted **`+3°` to `+5°`** along each panel's straight mold-ejection axis (`+X` for front cowl, `±Y` for side fairings, `+Z` for top covers).
   - Attach **100% blind internal B-side fasteners** (doghouse bosses clipped strictly inside `start_offset >= 1.5 mm` inner volume bands so zero bosses or bolt holes ever pierce the painted Class-A outer skin!).

---

## 3. Avoiding CoS Knot Explosions in OpenCASCADE (`2.10–2.12`)

In OpenCASCADE, intersecting two NURBS surfaces produces a high-degree multi-span intersection curve (`30–80` knots). Calling `bd.loft([trimmed_edge_1, trimmed_edge_2])` directly triggers the exact `58-span` explosion warned against in Module `2.12`!
- **Programmatic Fix (`Fit Curve` Equivalent)**: Sample `6–12` clean points/tangents along the intersection curve and refit a **single-span Bézier curve (`Degree 3–5`)** (or `GeomAPI_PointsToBSpline` with `DegMin=3, DegMax=5, Continuity=GeomAbs_C3` and high smoothing tolerance) *before* lofting any blend or draft flange!

---

## 4. Blender Cycles View-Independent `Iso-Angle` & `Light Tunnel` Shaders (`2.9`)

Zebra stripes alone bend misleadingly on spherical domes (`2.9`). Always include **both**:
1. **`Light Tunnel`**: Dark glossy clearcoat bodywork inside an arch of linear overhead/side strip emitters (`visible_camera = False` on foreground camera-side bars).
2. **`Iso-Angle` (View-Independent Normal-Angle Bands)**:
   In Blender Shader Nodes, take `Geometry.Normal` -> `Vector Math (Dot Product)` with fixed unit reference vector $\mathbf{L}$ (e.g., `(0.0, 0.35, 0.936)`) -> `Math (Arccosine)` -> `Wave Texture (Bands, Sine)` -> `ColorRamp (Constant B/W)` -> `Emission`. Because `Geometry.Normal` is in world space, tumbling the camera does **not** shift the bands—giving 100% reproducible Class-A seam & wobble inspection from every angle!
