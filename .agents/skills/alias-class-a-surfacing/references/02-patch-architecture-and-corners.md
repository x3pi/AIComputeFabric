# 02 — Patch Layout Architecture, Multi-Fillet Hierarchies, Ball/Star Corners, Crease Washouts & SubD-to-NURBS

Distilled from Autodesk Alias Automotive Tutorials **Day 1 (`1.4–1.7`)**, **Day 3 (`3.13–3.15`)**, **Day 4 (`4.16–4.22`)**, and **Alias 2025 Subdivision & Hybrid Modeling**.

---

## 1. Curvature-Based Patch Planning & Theoretical Construction (`1.4–1.7`)

### 1.1 Pre-Surfacing Curvature Segmentation (`1.4`)
Before placing a single patch over a concept mesh, clay scan, or SubD body:
1. View in true orthographic projections (`Top`, `Side`, `Front`) under **`Principal Max` Curvature Shading** calibrated so low-curvature slabs render **green** and high-curvature blend corridors render **yellow/red**.
2. Isolate each green zone as a **4-sided single-span Primary Slab** and each yellow/red corridor as a **Secondary Blend / Chordal Fillet**.

### 1.2 Two Production Paths from Primary Slabs to Secondary Blends (`1.6` vs. `1.7`)
- **Option 1 — Blend from Cutback Tangents (`1.6`)**:
  Retract primary slab edges back to the green/yellow transition boundary (`Negative Extend, Merge: ON`), connect them with a live-history **`G2/G3` Freeform Blend** (tuning `Shape / Form Factor`), and sculpt the **primary slab hulls** while watching the blend CVs and reflections update live. Best for wide, soft, flowing transitions.
- **Option 2 — Extend to Theoretical `G0` Intersection + Chordal Fillet (`1.7`)**:
  Match degrees on adjacent primary slabs, extend both out until they meet along a crisp **`G0` Theoretical Intersection Edge**, bias interior hulls (`NUV`) to control crown acceleration toward the crease, audit the `G1` dihedral intersection angle along the `G0` edge (preventing shallow grazing angles), and run a **`G2` Chordal Surface Fillet** (`Form Factor ~ 0.70`, `Edge Align`). Best for crisp automotive styling lines and extendable CATIA/B-rep engineering surfaces.

---

## 2. Wheelarch-to-Bodyside & Fairing Opening Patch Architecture (`4.21` & `4.22`)

Barry Kimball evaluates three patch layouts around curved wheelarches, headlight sockets, and fairing cutouts under high-contrast reflection bands:

1. **REJECT — Pinched Triangular Wedge Behind Arch**: Inserting a tapered 3-sided or narrow wedge patch to absorb arch curvature pinches isoparms and warps horizontal reflections.
2. **REJECT — Radial Arch Patches Dead-Ending into a Horizontal Bodyside Seam (T-Junction)**: Non-collinear T-junctions across high-visibility flanks guarantee continuity breaks and reflection kinks.
3. **ADOPT — Continuous Sweeping Transition Ribbon**: Wrap a **continuous 4-sided radial collar/ribbon** around the opening that **flares and sweeps tangentially into the main horizontal waist/feature corridor**, subdivided orthogonally into single-span Bézier quads with collinear hull flow across every seam (verified via radial cross-section combs every `100 mm`).

---

## 3. Multi-Radius Fillet Ordering & Skewed Primary Seam Repair (`3.13` & `3.14`)

1. **Largest-to-Smallest Ordering Rule (`3.13`)**:
   Whenever unequal fillets meet at a corner, **build the largest chord/radius fillet first**, run medium fillets into it, and build smallest detail fillets last.
2. **Extending a Short Fillet Correctly (`3.13`)**:
   Never extrapolate a fillet blindly if its base curves end early; extend the underlying CoS / boundary rails on the primary surfaces and bridge with a `Profile Blend` constrained to `Surface Normal`.
3. **Why Fillets Break Internal `G2` Across Acute/Obtuse Primary Seams (`3.14`)**:
   When a primary slab seam crosses a fillet corridor at an acute or obtuse angle (`< 75°` or `> 105°`), automatic fillet patches skew their CV hulls along the **linear seam** rather than **radially** perpendicular to the fillet—producing internal `G1` (`> 0.1°`) and `G2` breaks.
   - **Fix**: Switch to a **Chordal Fillet** (uniform chord width through angle changes); cut back the two primary slabs on parallel planes straddling the skewed seam; insert a radial-flow `G2 Freeform Blend` between the primaries; then rebuild the chordal fillet and certify regulatory/tooling **Minimum Radius** (`Principal Max` curvature).

---

## 4. Corner & Star Junction Topologies (`3.15`, `4.16`, `4.17`, `4.18`, `4.19`)

**Golden Law of Corners**: **NEVER fill a 3-, 4-, or 5-fillet intersection with a 3-sided patch or automatic `Round` / `N-Sided` fill.** Always decompose into clean 4-sided single-span Bézier patches:

| Corner Type | Production 4-Sided Decomposition Strategy |
| :--- | :--- |
| **3-Fillet Ball Corner — Equal/Unequal Radii (`3.15`)** | Place a **New 4th Edge** across the widest incoming fillet (or onto the base slab). Trim back the 3 incoming fillets with temporary cutting surfaces, `Trim Convert` all 4 perimeter boundaries into natural untrimmed edges (using hull-collinear `Blend Curves`), build a single-span `Square` (`Co-Linear` on opposite fillet edges `1 & 3`, `Boundary Blend`), and tune free edge `4` with `NUV`. |
| **3-Fillet Micro-Pocket (`r = 0.5–2.6 mm`) & Acute Corners (`4.16`)** | Small interior pocket radii (`0.5–2.6 mm`) are built to **`G1` Tangent** using **Degree-3** fillets (cleaner cornering than Degree 5). On tight acute corners where automated ball-corners fold, build a manual 4-sided `Square` and sculpt with **`Hulls ON, CVs OFF`**, aligning the first 2 hull rows collinearly with adjacent fillets. |
| **Two-into-One Fading Chamfer Blend (`4.17`)** | To fade a flat chamfer + 2 fillets around a corner into 1 large fillet without a 3-sided triangle: hold **constant chamfer draft angle** to the top slab AND land tangentially onto the large fillet along an exact **`One Touch Point`** curve (located by intersecting a `Multi-Surface Draft` reference surface at the chamfer angle), bridging with a 4-sided `Freeform Blend` + `Symmetric Fillet` Y-junction. |
| **4-Fillet Star Junction (`4.19`)** | **2-Patch Sequential Hierarchy**: Bridge the two dominant continuous lower fillets first (`Blend A`, continuous `Freeform Blend, Edge Align`); trim back the two intersecting upper fillets along hull-aligned `Blend Curves` (`Trim Convert`); cap the resulting 4-sided opening with `Blend B` (`Square + Blend Control + NUV`). |
| **5-Fillet Star Junction (`4.18`)** | Pair dominant opposing fillets into two continuous bridges (`1 -> 3` upper bridge, `5 -> 4` lower bridge); land the 5th vertical fillet (`2`) onto upper bridge `1–3` (`Align > Project`); fill the remaining 4-sided diamond/wedge between bridges `1–3` and `5–4` with an overbuilt 4-sided `Square` patch trimmed back cleanly. |

---

## 5. Sharp-to-Smooth Character Crease Washout (`G0 -> G2 -> G0`, `4.20`)

Automotive and motorcycle styling (e.g., Honda NT1100 tank/cowling creases and wheelarch flares) frequently requires a sharp origami character fold (`G0`) that fades smoothly into a crowned slab (`G2`) and sharpens again:
1. Map the washout transition corridor using `Principal Max` curvature shading.
2. Frame the washout corridor with **4-sided transition wedges** (never a 3-sided dart!).
3. Build **Degree-6 single-span Bézier** patches (`7 CVs` across the crease direction: `3` for Left `G2`, `1` unconstrained center crown CV row, `3` for Right `G2`).
4. Sculpt the free center CV row under foreshortened perspective + `Mean` curvature shading until crown blends seamlessly.
5. **Diagnostic Proof (`4.20` Master Trick)**: Place a **`G1` Tangent-Angle Continuity Comb directly along the `G0` sharp crease** to verify that the dihedral crease angle decays **monotonically and smoothly down to `0.00°`** at the washout point with zero angle waves!

---

## 6. SubD-to-NURBS Concept-to-Class-A Pipeline (`Alias Hybrid Workflow`)

1. **Concept Phase (SubD / Clay Proportioning)**: Rapidly sculpt overall 3D volume (` nose -> tank -> waist -> tail`) as a unified quad SubD or master lofted clay body, keeping star points (`valence != 4`) **out of high-reflection crown slabs** and preferring `Bevel` loops over infinitely sharp `Crease` flags.
2. **True-Up Feature Lines**: Align SubD feature loops to clean single-span guide curves/slabs (`Align to Curve / Surface`, `Planarize`).
3. **Final Class-A ("Strak") Rebuild**: Rather than shipping dense multi-patch SubD limit grids around star points directly to tooling, treat the approved SubD body as the **reference scan mesh** (`1.4–1.7`): extract `Principal Max` patch boundaries, fit single-span Bézier primary slabs across `Y = 0` to `G0` theoretical intersections within `0.05–0.10 mm` deviation, and finish with chordal `G2`/`G3` fillets and Day-5 engineering flanges.
