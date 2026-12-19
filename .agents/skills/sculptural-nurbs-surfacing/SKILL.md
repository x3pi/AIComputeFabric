---
name: sculptural-nurbs-surfacing
description: Modern industrial flame-surfacing and layered convex-concave NURBS modeling workflow for vehicles, fairings, and sculpted enclosures in build123d / OpenCASCADE (OCP). Activate when turning flat lofts into multi-planar sculpted bodywork with protruding bone ridges, deep concave air scoops, variable-radius washout creases, rational Bézier weight pinching, and Gordon curve-network surfaces.
---

# Sculptural NURBS Surfacing (Modern Flame & Layered Relief)

Industrial surfacing methodology distilled from modern automotive/motorcycle Strak practice and open-source GitHub CAD surfacing projects (`ocp_gordon` / `occ_gordon`, `Serpentine3D`, `agentcad-skill`, `awesome-cad-agent`, `rhino-grasshopper-expert`, `daniel-locatelli/skills`, `blender-hard-surface-modeling`, `NURBS-Python`). Designed specifically to work reliably on **`build123d == 0.13.0` + OpenCASCADE (`OCP`)**.

---

## 1. The 4-Stage Sculptural Relief Grammar

Monotonous, toy-like CAD shells happen when panels rely on sparse 3–4 point spline ribbons without negative-volume relief. Break every major exterior panel into four sculptural layers:

1. **Primary Convex Muscle (Positive Tension)**
   - Crown primary panels asymmetrically toward the dominant direction of travel or airflow (forward-loaded shoulder on fairings and faux tanks), maintaining clean monotonic inflection.
2. **Pinched-CV / Creased Protruding Character Bone Ridge**
   - Drive a razor-crisp **character bone line** across the panel by either:
     - Pinched double CV rows (`ΔZ ≈ 8–12 mm`) elevated in rational weight (`w = 1.6–2.4`) on a single-face Rational Bézier surface (produces a razor-tight yet $C^\infty$ specular highlight break that thickens cleanly!), OR
     - Explicit `G0` multi-patch closed sections (`make_creased_ribbon_yz`) lofted into a closed watertight solid when an actual hard fold edge is needed.
3. **Deep Concave Negative-Volume Scoop / Scallop (`-14..-22 mm` Valley)**
   - Directly below or behind the proud bone ridge, pull CV stations inward (`-14` to `-22 mm`) to carve a recessed air channel, knee-grip scallop, or intake trough. Negative volume creates strong ambient occlusion and high-contrast specular/shadow separation under studio and daylight lighting.
4. **Variable-Radius Washout & Multi-Layer Overhang Shadow Gaps (`12..24 mm`)**
   - Fade crisp character creases smoothly into flatter adjacent boundaries via `ChFi3d_QuasiAngular` variable-radius washout fillets (`r_start = 2.5 mm → r_end = 14 mm`) or diverging CV spacing.
   - Frame painted outer shells over recessed VDI-27 matte-black sub-layers with explicit `2.2–2.5 mm` automotive shadow seams and deep aerodynamic overhangs.

---

## 2. Verified `build123d 0.13.0` + `OCP` Kernel Patterns

Use ONLY these tested watertight B-rep constructions:

### A. Single-Face Rational Bézier Flame Surface + Thicken
- **API**: `bd.Face.make_bezier_surface(grid_pts, weights)` → check `face.normal_at(0.5, 0.5)` → `bd.Solid.thicken(face, sign * wall)`
- **Why**: Guarantees $C^\infty$ smoothness without internal knot ripples, allows local **rational weight pinching** (`w = 1.6..2.4`) to sharpen bone ridges and deepen scoops, and produces **`is_valid=True, solids==1`** cleanly when thickened.
- **Offset Band Pattern**: Shift CVs inward along `inward_dir` by `start_offset`, build the offset Bézier face, and thicken by `(end_offset - start_offset)` so internal B-side bosses, ribs, and rolled return flanges clip safely inside the outer skin with zero Class-A bleed-through.

### B. Gordon Transfinite Curve-Network Surface + Thicken
- **API**: `bd.Face.make_gordon_surface(profiles, guides, tolerance=1e-3)` → check `face.normal_at(0.5, 0.5)` → `bd.Solid.thicken(face, sign * wall)`
- **Why**: Ideal for double-bubble windscreens, helmets, canopies, and hoods where exact silhouette/centerline/boundary guide curves must be interpolated across transverse section profiles (powered natively by DLR TiGL / `occ_gordon` transfinite interpolation inside `build123d`).

### C. Closed Multi-Patch Creased Loft + Variable-Radius Washout Fillet
- **API**: Closed 4-edge faces via `make_creased_ribbon_yz` → `bd.loft(..., ruled=False)` → `OCP.BRepFilletAPI.BRepFilletAPI_MakeFillet(solid.wrapped, ChFi3d_QuasiAngular)` with `mkf.Add(r_start, r_end, edge.wrapped)`
- **Guard**: Always validate `res.is_valid and len(res.solids()) == 1` and fall back gracefully to the unfilleted closed solid if an extreme crease washout hits an OCCT spine corner.

---

## 3. Critical Kernel Anti-Patterns (Avoid!)

- **NEVER call `bd.Solid.thicken()` on a `G0`-creased multi-face `bd.Shell`**: In OCCT/build123d 0.13.0, thickening an open multi-face `Shell` joined at a sharp `G0` angle produces unsewn self-intersecting offset corners (`is_valid=False`) and subsequent fillet crashes. Use either a **single-face Rational Bézier** (pinched CVs + rational weights for sharpness) or a **closed pre-thickened ribbon loft**.
- **NEVER hardcode positive/negative `thicken` depth without probing `normal_at(0.5, 0.5)`**: Face normal orientation flips depending on CV `[row][col]` traversal order; always compute the dot product against your desired `inward_dir` and set sign dynamically.
- **NEVER float decals/emblems at fixed planar `Y`**: Trim all graphics, stripes, and emblems conformally from the exact same sculpted slab offset (`+0.35..0.55 mm` standoff) so convex ridges and concave scoops never swallow or detach lettering.

---

## 4. Closed-Loop Sculptural Audit Protocol (Inspired by `agentcad-skill`)

1. **Inspect & Compare**: Check P2 chassis envelope, stay hardpoints, and visual target proportions.
2. **Sculpt with Relief**: Define rational CV grids (`grid_pts`, `weights`) or Gordon networks (`profiles`, `guides`) with explicit convex crowns, pinched bone ridges, and concave scoops.
3. **Conformal Trim & Fastening**: Apply rolled perimeter return flanges (`+2.5°` draft) and blind B-side bosses clipped inside the offset band; trim livery conformally.
4. **Visual Light-Break Verification**: Render quick Cycles studio images (`Iso-Angle`, `Light Tunnel`, `Zebra`, `Side + Front 3/4`) and visually inspect side-by-side against concept before running long full-bike audits.
5. **Unfiltered Zero-Collision & Dynamic Gates**: Run full B-rep overlap/connectivity audit (`0` invalid/multi, `0` P2/internal/fastener overlaps) and kinematic sweep checks (`±32°` steer, `150 mm` suspension) before release export.

See [references/github-surfacing-ecosystem.md](references/github-surfacing-ecosystem.md) and [scripts/sculptural_primitives.py](scripts/sculptural_primitives.py).
