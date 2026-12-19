# 03 — Surface Diagnostics Physics & Day 5 Automotive Bodywork DFM Engineering

Distilled from Autodesk Alias Automotive Tutorials **Day 2 (`2.8–2.9`)**, **Day 5 (`5.23–5.28`)**, and **Theory Builders: Evaluation 1–3**.

---

## 1. Surface Curvature & Reflection Diagnostics Matrix (`2.8` & `2.9`)

### Mandatory Pre-Check: Unify Surface Normals First (`5.26`, `Evaluation 3`)
Before running ANY curvature shader, normal offset, or draft-angle check, unify all outward exterior surface normals (`Set Visual / Geometric Surface Orientation`). A single flipped normal inverts curvature sign colors and reverses offset/draft directions! Also set diagnostic tessellation to **`Accurate`** so section combs do not display fake polygon-facet spikes.

| Diagnostic Mode | Optical / Mathematical Physics | Primary Use Case | Critical Trap / Misuse Warning |
| :--- | :--- | :--- | :--- |
| **`Principal Max` & `Principal Min` Curvature ($\kappa_1, \kappa_2$)** | Evaluates extreme sectional curvatures at every point ($R_{\min} = 1/|\kappa_{\max}|$). | **#1 Curvature Tool**: Patch planning (`1.4`), checking fillet/blend transitions (`2.8`), certifying minimum stamping/molding/pedestrian-safety radii (`3.14`), mapping crease washouts (`4.20`). | Calibrate scale range to the target radius (`e.g., R 2.5–500 mm`) so bands don't clip solid red/green. |
| **`Gaussian` Curvature ($K = \kappa_1 \times \kappa_2$)** | Product of principal curvatures: $K > 0$ dome/bowl, $K = 0$ cylindrical/flat, $K < 0$ saddle. | Exposing **unintended inflections (`ogees`), oil-canning hollows, and saddle reversals** inside primary crown panels. | **THE GAUSSIAN TRAP (`2.8`)**: Never use `Gaussian` to inspect linear fillets or transitions! Whenever one direction is straight ($\kappa_1 = 0$), $K = 0 \times \kappa_2 = 0$ everywhere—completely hiding severe radial `G1`/`G2` breaks! |
| **`Mean` Curvature ($H = \frac{\kappa_1 + \kappa_2}{2}$)** | Average of $\kappa_1$ and $\kappa_2$. | Spotting subtle crown lumps or hollows while sculpting interior CV rows on washout patches (`4.20`). | Minimal saddles ($\kappa_1 = -\kappa_2$) cancel toward zero. |
| **`Iso-Angle` Shader** | Bands surface normals by exact angle to a **fixed 3D reference vector $\mathbf{L}$** (**100% view-independent!**). | **Gold-Standard Production Class-A QA (`1.3`, `2.9`, `4.21`)**: Bands stay locked on the geometry as you tumble the camera, exposing micro-wobbles across wheelarch and fillet seams reproducibly. | Rotate reference vector $\mathbf{L}$ orthogonal to the feature corridor under inspection. |
| **`Light Tunnel`** | Reflects linear **cylindrical studio light strips** across glossy clearcoat bodywork. | **True Showroom Highlight Prediction (`2.9`)**: Simulates walking around a physical painted vehicle in an OEM design-studio light tunnel. | View-dependent (changes with camera angle). |
| **`Zebra` (`Horizontal / Vertical`)** | Reflects a **spherical** striped dome onto surface normals. | Fast seam continuity check: disconnected stripes = `G0` gap; sharp corner in stripe = `G1`; smooth crossing = `G2`. | **Misleading for overall highlight flow (`2.9`)**: Spherical pole mapping bends stripes unnaturally across long body panels—always confirm highlight paths in `Light Tunnel`! |
| **Dynamic Section Curvature Combs (`1/R`)** | Parallel planar (`100 mm` step) or radial (`Radial Group`) cross-sections with normal `1/R` teeth + envelope. | Reading **`G3` curvature acceleration** (smooth comb envelope vs. `G2` slope kink), centerline flatness, and ogee zero-crossings. | Requires fine/accurate evaluation sampling so combs reflect true NURBS derivatives rather than coarse mesh facets. |

---

## 2. Day 5 Production Bodywork & Lamp Engineering Specifications (`5.23–5.28`)

Nominal styling skins ("A-surfaces") are NOT manufacturable parts until converted into production-feasible panel edges, return flanges, clearances, and blind mounts:

### 2.1 Exterior Panel Gaps, Hems, Overslam & Underflush (`5.23` & `5.24`)

| Feature / Interface | OEM Production Standard | Engineering Rationale & Modeling Rule |
| :--- | :---: | :--- |
| **Sheet-Metal Hem / Rolled Edge Radius** | **`R 1.30 mm`** (hood hem) to **`R 2.50 mm`** (stamped aperture / molded return) | Prevents sheet-metal cracking or sharp plastic mold flash; wrap outer skin smoothly into return flange (`Rolled Edge / Fillet Flange`). |
| **Nominal Panel-to-Panel Split Gap** | **`1.50 – 2.50 mm`** uniform 3D clearance | Thermal expansion (`ABS` vs `Steel`), paint thickness, and assembly tolerance. Cut both panels from the **same Master Surface**! |
| **Stationary Leading-Edge Underflush** | **`1.00 – 2.50 mm`** inward step | Step stationary downstream/leading trim or grille/lens faces `1.0–2.5 mm` **inward (underflush)** behind overhanging hood/cowl edges (`5.23`: `2.5 mm` grille underflush; `5.25`: `1.0 mm` tail-lamp lens underflush) to prevent wind whistle and visual proudness defects. |
| **Dynamic Closure Overslam Clearance** | **`5.00 mm`** along slam vector (`-Z`) | Moving panels (hoods, hinged lids, seats, quick-release covers) deflect dynamically on slam/bump; drop underlying stationary draft ledges by `5.0 mm` (`5.23`). |
| **Return Flange Die-Pull / Mold Draft** | **`+3.0°` to `+5.0°`** relative to pull axis (`10–15 mm` deep) | **Never build `90°` return walls** relative to die/mold pull! Build `+5.0°` flanges on stamped/structural panels (`5.23`, `5.26`) and `+3.0°` on optical lenses/housings (`5.27`, `5.28`), verified with Draft-Angle shading (`>= +3°` everywhere, `0` undercuts). |
| **Single-Span Flange Optimization (`5.24`)** | **1-to-1 Bézier patch alignment** | Align return-flange patch splits strictly to the primary surface's natural/tangent splits; refit fragmented multi-piece trim curves into clean single-span curves before building draft flanges so no microscopic sliver faces are created (`5.27`). |

### 2.2 Optical Headlamp / Tail-Lamp Lens & Housing Integration (`5.25–5.28`)
1. **Lens Underflush & Gap**: Step outer clear/smoked PC/PMMA lens **`0.6–1.0 mm` underflush** inside surrounding bodywork aperture with **`0.3–1.0 mm` perimeter seal gap** (`2.5 mm` housing-to-sheet-metal clearance).
2. **Uniform Optical Wall & Corner**: `2.5–3.0 mm` uniform lens wall thickness, `R 2.5 mm` outer corner radius, `+3.0°` return draft along lamp ejection vector.
3. **Hidden Mold Parting Line**: Tuck the lens mold parting line **behind the `R 2.5 mm` outer radius inside the recessed return step**—never across the visible Class-A outer lens face!
4. **Perimeter Blackout Zone**: Model a **`10.0 mm` wide internal opaque blackout border** (`2.5 mm` inward offset) around the lens perimeter to conceal internal weld ribs, adhesive tracks, and B-side mounting bosses (`5.25`, `5.27`).

### 2.3 Restoring `G2` Continuity Across Multi-Patch Normal Offsets (`5.28` Master Rule)
Mathematically, offsetting two `G2`-continuous surfaces inward by wall thickness $t$ (`Normal Offset`) **breaks `G2` continuity** wherever curvature varies across their seam.
- **Repair Protocol**: Untrim the offset inner/stepped patches back to clean 4-sided Bézier slabs, enforce **`G0` positional edge match**, and gently adjust rows 2 and 3 (`NUV` / normal slide) until `G1 <= 0.05°` and `G2` curvature continuity are restored with minimal CV displacement—before building `+3°` drafted return walls.

### 2.4 Blind B-Side Fastening Law (OEM Automotive & Motorcycle Fairings)
- **Zero Exposed Screws on Painted Class-A Exterior Faces**: Never drill raw M5/M6 bolt heads straight through the middle of painted exterior fairings, tank shrouds, or cowls.
- Mount all exterior Class-A panels from the **B-side (interior)** using:
  - Internal **doghouse bosses** / drafted blind bosses (`wall <= 0.6 * nominal_wall` to prevent A-side sink marks),
  - Zero-strain **sliding bayonet hooks** engaging slotted rubber-grommet receivers,
  - **Cantilever snap-fits** (`strain <= 0.8–1.2%`) along concealed inner return flanges,
  - **Push-rivets** tucked strictly into dark recessed under-chin / wheel-arch undertrays, and
  - **RPS 3-2-1 datum scheme** (`1` 4-way round datum + `2-way` thermal-expansion slots).
