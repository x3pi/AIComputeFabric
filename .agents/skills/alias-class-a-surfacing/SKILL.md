---
name: alias-class-a-surfacing
description: >-
  Production automotive and motorcycle Class-A ("Strak") industrial surface design methodology
  distilled from Autodesk Alias Automotive Tutorials (Barry Kimball & Uwe Rossbacher, 5 Days /
  28 Modules, 10 Alias Golden Rules, and Theory Builders). Use whenever designing, reviewing,
  rebuilding, or evaluating exterior bodywork, fairings, enclosures, fenders, tanks, lamps, or
  ergonomic shells in CAD (build123d/OpenCASCADE, Alias, ICEM, Rhino, CATIA), or when auditing
  G0/G1/G2/G3 continuity, single-span Bézier patch topology, character crease washouts, reflection
  lines (Iso-Angle, Light Tunnel, Zebra), or manufacturing feasibility (hem flanges, die-pull draft,
  overslam, underflush, hidden parting lines).
---

# Autodesk Alias Automotive Class-A ("Strak") Surfacing Skill

Apply production OEM automotive/motorcycle Class-A surfacing rules so exterior CAD bodywork achieves genuine showroom surface tension, liquid uninterrupted reflections, clean single-span Bézier topology, and production-feasible panel gaps & flanges—never flat extruded "toy-like" blocks or multi-span rippled lofts.

---

## 1. Mandatory 6-Stage Class-A Workflow

Always execute exterior bodywork surfacing in this strict order—**never model isolated panels independently and try to stitch them afterward**:

1. **Set Construction Tolerances & Calibrate 2D/3D Silhouette First**:
   - Lock positional stitch tolerance `<= 0.001–0.01 mm` and trim curve fit `<= 0.001 mm` before creating geometry.
   - When matching a reference concept or scan over an existing chassis (`STEP`), overlay true orthographic (`Side`, `Top`, `Front`) + `85–100 mm` telephoto studio views first; use `Principal Max` curvature mapping to separate low-curvature **Primary Slabs** from high-curvature **Secondary Blend Corridors**.
2. **Build Primary "Theoretical" Slabs (`S1`) Across Centerline (`Y = 0`)**:
   - Construct 4-sided **single-span Bézier (`Spans = 1`, `Degree <= 7`)** primary surfaces starting at **Degree 2×2 or 3×3** (`3–4 CVs`, mathematically immune to accidental ogee inflections).
   - Span symmetric primary slabs (hood, roof, nose upper brow, fender crown, tank top) **continuously across `Y = 0`** rather than joining two half-splines with artificial centerline flatness.
   - Extend primary slabs past final panel cuts to crisp **`G0` Theoretical Intersection Edges** (verifying clean extrapolation for downstream shelling/thickening).
3. **Insert Secondary Transitions, Chordal Fillets & Character Folds (`S2`)**:
   - Build multi-radius transitions strictly **from largest chord/radius to smallest**.
   - Prefer **Chordal Fillets** (constant rail width) over constant-radius fillets whenever dihedral intersection angles vary along a styling crease.
   - Never build blends directly from heavy trimmed edges or Curves-on-Surface (`CoS`)—use clean 3D curves, negative-extended natural edges, or single-span refit curves with matched opposite parameterization.
4. **Resolve Multi-Corner Junctions & Crease Washouts (`S3`) as 4-Sided Patches**:
   - **Zero 3-sided degenerate triangles** (never stack CVs to collapse an edge; never make two adjacent `(U, V)` edges `180°` collinear).
   - Cap 3-, 4-, and 5-fillet junctions using 4-sided single-span Bézier topologies (dominant continuous bridge ribbons + 4-sided `Square` fill-in patches), and sculpt `G0 -> G2 -> G0` crease washouts with Degree-6 single-span patches (`7 CVs`: `3 + 1 free crown row + 3`).
5. **Split Master Surfaces into Panels & Add Engineering Feasibility Flanges (Day 5 DFM)**:
   - Cut panel split gaps (`1.5–2.5 mm`) **out of the unified Master Surface** so adjacent panels share `0.00 mm` flushness alignment across seams (or controlled `1.0–2.5 mm` aerodynamic underflush on stationary leading/lens edges).
   - Replace unmanufacturable `90°` edge walls with **`R 1.3–2.5 mm` rolled hem / outer corner radii** + **`+3°` to `+5°` die-pull / mold-release return flanges** (`10–15 mm` deep), `5.0 mm` dynamic closure overslam clearance where parts move, hidden optical lens parting lines (`10 mm` blackout border), and **100% blind B-side internal fasteners** (doghouse bosses, sliding bayonets, concealed under-lip push-rivets—**zero exposed bolt heads on painted Class-A skins**).
6. **Run Mandatory Optical, Curvature & B-Rep Diagnostics Gate**:
   - Unify all outward surface normals before running curvature/offset checks.
   - Certify every exterior assembly with **both**:
     - Mathematical B-rep audit via [audit_class_a_brep.py](./scripts/audit_class_a_brep.py)
     - Visual reflection & curvature audit (`Principal Max/Min` minimum radius + `Gaussian` ogee check + **`Light Tunnel`** linear showroom strips + view-independent **`Iso-Angle`** bands + `Horizontal/Vertical Zebra`).

---

## 2. Non-Negotiable Alias Golden Rules Cheat-Sheet

| Rule | Class-A Requirement | Fatal Anti-Pattern to Reject |
| :--- | :--- | :--- |
| **GR-1 & GR-2** | Monotonic, sympathetic CV/hull spacing with **minimum CVs** (`CVs = Degree + 1` for single-span; start Deg 2–3). | Zig-zag "fighting" CVs or Degree > 7 causing stiffness & invisible ogee ripples. |
| **GR-3** | **Single-span (`Spans = 1`, Bézier)** for primary & blend patches (`C∞` internal continuity). | Uncontrolled multi-span lofts (`20–60 spans`) with `G2`/`G3` internal knot breaks. |
| **GR-4** | Build symmetric primary slabs **across `Y = 0`**, or align rows 1–2 orthogonal to `Y = 0`. | Centerline `G1` peak/gullwing kink, OR `Implied Curvature` causing an artificial flat spine. |
| **GR-5 & GR-6** | **Strictly 4-sided natural patches**; achieve 3/5/N-sided silhouettes by **overbuilding a 4-sided slab & trimming**. | Collapsing a 4th edge to a point (degenerate 3-sided triangle) or `180°` collinear adjacent edges. |
| **GR-7** | Extend primaries to crisp **`G0` Theoretical Intersections**; verify surfaces extrapolate cleanly. | Short, non-extendable patches that fold or fail CAD offset/thickening (`shell`). |
| **GR-9 & GR-10** | Build from clean 3D curves with **matched Degree, Spans & Uniform knots** on opposite sides. | Lofting/skinning directly off trimmed edges (`CoS`) or mixing `Chord` vs `Uniform` knots. |

---

## 3. Progressive Reference Manuals (Read On Demand)

Load only the specific reference document needed for your current phase:

- **10 Golden Rules, Single-Span Bézier Math, `G0–G3` Minimum Degrees & CoS Elimination (`1.1–1.3`, `2.10–2.12`)**:
  Read [01-golden-rules-and-bezier-math.md](./references/01-golden-rules-and-bezier-math.md)
- **Patch Topology Planning, Wheelarch-to-Bodyside Ribbons, Chordal Fillets, 3/4/5-Corner Ball/Star Junctions, Crease Washouts & SubD-to-NURBS (`1.4–1.7`, `3.13–4.22`)**:
  Read [02-patch-architecture-and-corners.md](./references/02-patch-architecture-and-corners.md)
- **Diagnostic Physics (`Iso-Angle` vs `Light Tunnel` vs `Zebra`, `Principal Max` vs `Gaussian` Trap) & Day 5 Bodywork DFM (`Hem`, `Overslam`, `Underflush`, `Die-Pull Draft`, `Lamp Lenses`, `Offset G2 Repair`, `2.8–2.9`, `5.23–5.28`)**:
  Read [03-diagnostics-and-dfm-engineering.md](./references/03-diagnostics-and-dfm-engineering.md)
- **Programmatic Python CAD Translation (`build123d` / OpenCASCADE B-Rep Single-Span Surfacing, Master-Surface Panel Split, Drafted Return Flanges & Cycles `Light Tunnel` / `Iso-Angle` Shaders)**:
  Read [04-cad-build123d-occt-translation.md](./references/04-cad-build123d-occt-translation.md)
- **Complete 5-Day / 28-Module Autodesk Alias Curriculum Index & Official PDF/Video/Help Links (`1.1–5.28`)**:
  Read [05-curriculum-catalog-28-modules.md](./references/05-curriculum-catalog-28-modules.md)

---

## 4. Automated Class-A B-Rep Verification

Whenever generating or modifying STEP / `build123d` exterior panels, run the bundled OpenCASCADE Class-A surface auditor:

```bash
cad run ~/.gemini/config/skills/alias-class-a-surfacing/scripts/audit_class_a_brep.py path/to/panel_or_bodywork.step --min-radius 2.5
```

Confirm the JSON/CLI output reports:
- **`0` degenerate / collapsed-edge faces** (Golden Rule 6)
- **Single-span Bézier (`u_spans == 1, v_spans == 1`, `degree <= 7`)** on primary untrimmed Class-A slabs, or clean refit curves without `50+` knot explosions (Golden Rules 3, 9, 10)
- **Minimum principal radius $R_{\min} = 1/|\kappa_{\max}| \ge R_{\text{target}}$** (`1.3 mm` hems, `2.5 mm` stamped/molded outer corners) and zero unintended saddle/ogee inflections inside primary crown slabs.
