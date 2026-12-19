---
name: occt-master-surface-class-a
description: Master-Surface-First automotive Class-A B-Rep methodology for OpenCASCADE (OCP) and build123d. Distilled from benmfzen/inanimatus, alivirgo/Major-AI-Skills (CATIA GSD), cekuhnen/blender-nurbs, and iliaal/ai-skills. Activate when eliminating "pasted/assembled panel" seams across multi-panel vehicle bodywork via shared Master Surface splitting, Imprint-and-Recess flush inlays, BRepOffsetAPI_MakeFilling GeomAbs_C2 transition patches, and headless cross-shutline normal continuity verification.
---

# OCCT Master-Surface Class-A Methodology

Solves the primary visual failure mode of multi-panel vehicle CAD: **panels built from independent loft tables look like separate pieces slapped onto a frame**, even when gaps are tight, because surface tangents and curvature break across every seam.

---

## 1. Core Architectural Guardrails (From `inanimatus`, `catia`, `iliaal/ai-skills`)

1. **Master-Surface-First → 3D Shutline Split (CATIA GSD)**:
   - Never author mating adjacent exterior panels (`front_cowl` ↔ `side_wing` ↔ `tank_flank`) from disconnected section tables.
   - Loft **one unbroken Master Body-in-White slab** (`C^\infty` longitudinal B-spline stations spanning the full flow length), then slice individual removable panels out of that **exact same master slab** using clean 3D shutline cutters with explicit reveal gaps (`2.0–2.5 mm`).
   - Result: specular highlights, Zebra stripes, and Light Tunnel bands flow seamlessly across physical panel seams because opposing sides of each shutline share the identical mathematical carrier surface.

2. **Imprint-and-Recess Flush Inlays (No Floating Stickers / Overlays)**:
   - Never stick accent stripes, badge plates, or secondary trim outside a shell at an arbitrary planar offset.
   - Instead, **imprint** the inlay profile onto the master carrier, **carve a recessed pocket** inside the primary outer panel (`-1.5` to `-2.0 mm` using concentric offset shells + local thickened backing so residual structural wall `>= 1.8 mm`), and trim the mating trim/inlay inside that pocket with `0.35 mm` radial perimeter reveal and `-0.20 mm` flush step (`0.00 mm³` overlap).

3. **Three-Phase Surface Method for Diagonal/Complex Transitions (`benmfzen/inanimatus`)**:
   - **Phase A (Overshoot Edge Faces)**: Construct neighboring primary & chamfer faces explicitly overlapping beyond corner boundaries; locate exact intersections with `BRepAlgoAPI_Section`.
   - **Phase B (N-Sided `G1`/`G2` Vertex Transition Patches)**: Close 3–4-edge corner junctions via `OCP.BRepOffsetAPI.BRepOffsetAPI_MakeFilling` (`GeomAbs_C1` / `GeomAbs_C2`) or `GeomFill_ConstrainedFilling`.
   - **Phase C (Closed Solid Sewing)**: Sew trimmed exterior faces + return flanges + inner wall into a single watertight closed shell with `BRepBuilderAPI_Sewing` and extract `solids[0]`.

4. **One Declarative Run — Strict Headless Verification (`inanimatus` + `iliaal/ai-skills`)**:
   - Never mutate geometry interactively through blind step-by-step viewport state. Regenerate all bodies deterministically from code.
   - Gate every build on headless quantitative verification:
     - **Single-Solid & Zero-Collision (`0/0/0/0/0`)**: Every solid passes `is_valid`, `0.00 mm³` unintended overlap against chassis and siblings, full fastener dual-engagement, and chassis-rooted BFS connectivity.
     - **Cross-Shutline G1/G2 Normal Continuity Gate**: Probe opposing points across every Master-split shutline via `BRepGProp_Face` / nearest-point surface normals and verify cross-gap normal angle deviation `< 0.5 deg` (or explicit `G0` step where designed).
     - **Light Tunnel & Zebra Audit**: Render multi-panel closeups and verify unbroken stripe flow across shutlines.

---

## 2. Verified `OCP` / `build123d == 0.13.0` Patterns

### A. Cross-Shutline Surface Normal Audit
```python
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepGProp import BRepGProp_Face
from OCP.BRepAdaptor import BRepAdaptor_Surface

def probe_face_normal(face, xyz):
    # Project xyz onto face -> UV -> BRepGProp_Face(face.wrapped).Normal(u, v, pnt, vec)
    ...
```

### B. Multi-Wall Concentric Recess Construction
Instead of risky boolean offset shells on complex trimmed NURBS:
1. Build master slab family parameterized by scalar offset `d` (normal or radial station inset):
   - `outer_skin = master_shell(d_out=0.0, d_in=wall)`
   - `pocket_cut = master_shell(d_out=-0.5, d_in=1.6)` intersected with `inlay_footprint`
   - `pocket_back_patch = master_shell(d_out=1.6, d_in=wall + 1.8)` intersected with dilated `inlay_footprint (+4.5 mm)`
   - `primary_panel = (trimmed_outer + pocket_back_patch) - pocket_cut` (guarantees `>= 1.8 mm` solid backing everywhere behind the carved recess!)
   - `inlay_part = master_shell(d_out=0.25, d_in=1.25)` intersected with shrunk `inlay_footprint (-0.45 mm)` (`0.00 mm³` overlap, recessed `-0.25 mm` flush inside the pocket!)

### C. `BRepOffsetAPI_MakeFilling` (`GeomAbs_C2`) Transition Patch
```python
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeFilling
from OCP.GeomAbs import GeomAbs_C0, GeomAbs_C1, GeomAbs_C2

filler = BRepOffsetAPI_MakeFilling()
for edge, face_opt, order in edges_with_order:
    if face_opt is not None:
        filler.Add(edge.wrapped, face_opt.wrapped, order)
    else:
        filler.Add(edge.wrapped, order)
filler.Build()
patch_face = bd.Face(filler.Shape())
```
