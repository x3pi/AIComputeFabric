# 01 — The 10 Alias Golden Rules, Single-Span Bézier Math, `G0–G3` Degrees & CoS Elimination

Distilled from Autodesk Alias Automotive Tutorials **Day 1 (`1.1–1.3`)**, **Day 2 (`2.10–2.12`)**, **Alias Golden Rules (`1–10`)**, **Theory Builders**, and **Barry Kimball's Align Masterclass**.

---

## 1. Fundamental NURBS vs. Single-Span Bézier Equation

In each parametric direction (`U` and `V` independently):

$$\text{Number of CVs} = \text{Degree} + \text{Spans}$$

- **Single-Span (`Spans = 1` = Bézier)**: $\text{CVs} = \text{Degree} + 1$, **zero internal knots**, and **`C∞` internal continuity** everywhere inside the patch. Moving one CV influences the entire curve/patch smoothly without localized kinks. Maximum production Class-A degree is **Degree 7 (`8 CVs`)**.
- **Multi-Span (`Spans > 1`)**: Contains internal edit points / knots where polynomial segments meet. Across a simple internal knot (multiplicity = 1), internal continuity drops to **`G(Degree - 1)`**:
  - **Degree 1 multi-span**: `G0` (positional corner kink)
  - **Degree 2 multi-span**: `G1` (tangent, curvature step jump!)
  - **Degree 3 multi-span**: `G2` (curvature continuous, **`G3` torsion break at every internal knot**—causes subtle highlight hesitation across large painted body panels!)
  - **Multi-Knot (`Attach > Connect`, multiplicity = Degree)**: Drops continuity all the way to **`G0`**—strictly forbidden on final Class-A curves or surfaces.

> **Why Degree 2 Single-Span (`3 CVs`) Is the Ultimate Starting Curve/Slab (`1.2`, `1.5`)**:
> A 3-CV single-span quadratic Bézier curve **mathematically cannot inflect (zero `'0' 'G'` ogee reversals possible!)**. Always fit primary scan sections and primary slabs (`Square` / `Loft`) at **Degree 2** first to establish pure crown tension, then elevate incrementally to **Degree 3, 4, or 5** only where crown acceleration or boundary `G2`/`G3` continuity requires extra CVs.

---

## 2. Continuity Levels (`G0`, `G1`, `G2`, `G3`) & Minimum CV / Degree Budget

| Continuity | Physical & Optical Meaning | CV Rows Consumed *Per Matched Boundary* | Min Single-Span Degree (1 Edge Matched) | Min Single-Span Degree (Both Opposite Edges Matched) | Production Tolerance |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **`G0` (Position)** | Shared watertight boundary; sharp reflection jump. | **1 row** (`Row 1`) | Degree **1** (`2 CVs`) | Degree **1** (`2 CVs`) | `<= 0.001–0.01 mm` |
| **`G1` (Tangent)** | Shared normal; Zebra stripes touch with sharp angle kink. Standard for micro-radii (`r = 0.5–2.6 mm`, `4.16`). | **2 rows** (`Rows 1–2`) | Degree **2** (`3 CVs`) | Degree **3** (`4 CVs`) | `<= 0.05°–0.10°` |
| **`G2` (Curvature)** | Equal radius $R_1 = R_2$; curvature comb teeth match height (`1/R`) with a slope corner in comb envelope. | **3 rows** (`Rows 1–3`) | Degree **3** (`4 CVs`) | Degree **5** (`6 CVs`) | $\frac{|R_1 - R_2|}{R_1 + R_2} \le 0.05$ *(Note: curve-to-true-flat reports `Dev = 1.0` `'Flat'`, expected)* |
| **`G3` (Torsion / Acceleration)** | Equal rate of curvature change ($d\kappa/ds$); comb envelope crosses seam with **zero slope corner**; liquid highlight roll. | **4 rows** (`Rows 1–4`) | Degree **4** (`5 CVs`) | Degree **7** (`8 CVs`) | Smooth comb envelope + zero `Iso-Angle` / `Light Tunnel` hesitation |

### The "Free Interior CV Row" Rule (`4.20`)
If a single-span transition patch must hold **`G2` on both opposite boundaries** (`3 CVs + 3 CVs = 6 CVs` = Degree 5) **AND** still allow independent sculpting of its interior crown or crease-washout peak without disturbing either `G2` boundary, elevate that direction to **Degree 6 (`7 CVs`)**:
- `CVs 1–3`: Locked to Side A `G2`
- `CV 4`: **Unconstrained interior `'free'` CV row** for crown/washout sculpting
- `CVs 5–7`: Locked to Side B `G2`

---

## 3. The 10 Alias Golden Rules — Detailed Engineering Specification

1. **Rule 1 — Create a Good "Flow" of CVs (`Sympathetic Hull Flow`)**:
   Chord lengths between adjacent CVs and normal distances from the surface must increase, decrease, or stay constant **monotonically**. Never permit zig-zag "fighting" CVs. Sculpt entire **Hulls** (`Slide`, `NUV`, `Parallel`, `Proportional Mod`) in orthographic or foreshortened views while sighting down hulls with `Azimuth/Elevation` twist.
2. **Rule 2 — Use the Minimum Number of CVs**:
   Every CV must have a clear geometric job. Too many CVs create wavy stiffness where moving one CV requires endless counter-adjustments.
3. **Rule 3 — Use Single-Span (`Bézier`) for Smooth Curves & Patches**:
   Eliminate internal knots (`Spans = 1`, `Degree <= 7`) on all primary slabs, blend ribbons, and corner patches. For revolved arcs/circles, either trim a clean 4-sided slab or split rational multi-span NURBS into Bézier segments (`NURBS to Bézier`).
4. **Rule 4 — Ensure True Continuity Across the Vehicle Centerline (`Y = 0`)**:
   - **Best Practice (`1.5`)**: Build **one single-span primary slab directly across `Y = 0`** (`y ∈ [-W, +W]`) with symmetric control points (`P(x, -y, z) == P(x, +y, z)`). Centerline `C∞` continuity is guaranteed by polynomial symmetry with zero seam!
   - **Half-Patch Rule**: If modeling `Y >= 0` only, rows 1 and 2 at `Y = 0` must lie at exact equal `Z` height (`dz/dy = 0`, orthogonal to `Y = 0`). **Never enforce symmetric `Implied Curvature` clamping across `Y = 0`** when it flattens natural crown into a flat stripe along the spine.
5. **Rule 5 — Aim to Use Four-Sided Surfaces**:
   Every NURBS patch is a 4-boundary `(U, V)` tensor grid. Never rely on automatic `N-Sided` fill patches for Class-A exterior bodywork.
6. **Rule 6 — Overbuild 4-Sided Slabs & Trim to Achieve N-Sided Silhouettes (Zero Degeneracies)**:
   - When a panel silhouette has 3, 5, or 6 edges, either subdivide into clean 4-sided Bézier quads OR **overbuild a larger 4-sided slab with healthy orthogonal `(U, V)` isoparms and trim the perimeter**.
   - **STRICTLY FORBIDDEN**: Collapsing one side of a 4-sided NURBS patch to a single point (stacked CVs = 3-sided triangle patch) or bending two adjacent `(U, V)` edges to `180°` collinearity. Both create undefined surface normals (singularities) that pinch highlights and crash `Fillet`, `Offset`, and `Shell` operations.
7. **Rule 7 — Build Primary Surfaces Out to Crisp Theoretical Intersections**:
   Extend primary slabs past blends until adjacent primaries intersect along sharp **`G0` Theoretical Edges**. This locks 3D proportions independently of fillet radii and guarantees **extendable surfaces** required by CATIA/SolidWorks/OpenCASCADE solid thickening (`Extend` with `Merge: OFF` test).
8. **Rule 8 — Set Construction Tolerances at the Start of Modeling**:
   Set `Max Gap = 0.001–0.01 mm` and `Trim Curve Fit = 0.001 mm` upfront; tolerances cannot be tightened retroactively on poorly built intersections.
9. **Rule 9 — Never Build Directly from Trimmed Edges or Curves-on-Surface (`CoS`)**:
   Trimmed edges / CoS live in 2D `(U, V)` parameter space as dense multi-span cubic approximations. Skinning or lofting directly from a trimmed edge causes massive knot explosions (`e.g., Degree 5×6 with 58 spans` in `2.12`).
10. **Rule 10 — Match Degree, Spans & Uniform Parameterization on Opposite Boundaries**:
    Opposite rails/profiles (`Side 1 & 3`, `Side 2 & 4`) must have identical degree, span count, and **Uniform** (`0, 1, 2...`) knot vectors—never mix `Chord-length` and `Uniform` knots, which triggers cross-knot insertion.

---

## 4. The 4 Production Techniques to Eliminate Curves-on-Surface (`1.3`, `2.10`, `2.11`, `2.12`)

1. **Project as 3D `Curves` Instead of `CoS` (`2.11`)**:
   Project styling cut lines onto primary slabs as **3D NURBS Curves** (not 2D UV CoS), build single-span `Skin`/`Loft` ribbons between the 3D curves, and project Normal CoS *only at the final trimming step*.
2. **CV-Layout-First Single-Span Refit + `Align > Project` (`2.12`)**:
   Fit clean single-span curves (`Degree 5–7`) onto trimmed/offset boundaries, slide CVs so opposite curves have radially aligned, evenly spaced hulls, build a `1×1` single-span surface, align to the interior of the primary slab (`G0` first to verify CV count -> then `G2`), and trim last.
3. **Uwe Rossbacher's `Negative Extend (Merge: OFF)` + `Duplicate Curve` (`2.10`)**:
   To build a `G2` blend from an interior tangent line on a primary slab without CoS: extrapolate/retract the primary's natural boundary *negatively inward* (`Merge: OFF`) until its natural edge lands on the tangent line (elevating the temporary ribbon to Degree 5 + sliding edge CVs if the line is S-curved, staying 100% inside the primary's exact polynomial!). Duplicate that clean natural edge curve, delete the temporary ribbon & CoS, and skin a pure single-span blend.
4. **`Trim Convert (3D Trimming)` + `Planarize Hull` (`1.3`, `3.15`)**:
   Convert trimmed 4-sided sub-regions into natural untrimmed 4-sided Bézier patches, refine boundary alignment (`G0`/`G2` with explicit degree control & hull blending), and true-up interior hulls (`Parallel`, `Slide`, `Planarize Hull`).
