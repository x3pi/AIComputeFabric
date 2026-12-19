# 05 — Complete Autodesk Alias Automotive Class-A Curriculum Catalog (5 Days / 28 Modules + Official Links)

Source Hub: `https://www.autodesk.com/campaigns/alias-automotive-tutorials`
Authors: **Barry Kimball** (Days 1–5 & Align Masterclass) & **Uwe Rossbacher** (Module `2.10`).

---

## 1. Full 28-Module Curriculum & Official Autodesk DAM PDF / Dataset Index

### Day 1 — UI Setup, Primary Curves, Theoreticals vs. Overbuilding & Roof Scan Surfacing
- **1.1 UI Setup** (`14:59`): Precision CV/Hull display, Wireframe Anti-Alias, `Azimuth/Twist` viewing, live history, continuity presets.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A1.1b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A1.1c_User_Interface_Setup_WIRE.zip`
- **1.2 Fitting Primary Curves Onto Scan Lines** (`15:15`): Single-span Degree-2 curve fitting on scan sections, filtering scan noise, extending to theoretical intersections, diagnostic curve fillet.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A1.2b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A1.2c_Primary_Curves_WIRE.zip`
- **1.3 Theoreticals vs Overbuilding** (`12:05`): Natural theoretical edges vs. trimmed overbuilt slabs; `Trim Convert`, `Align`, `Planarize Hull`, `Iso-Angle` fillet comparison.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A1.3b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A1.3c_Theory_v_Overbuild_WIRE.zip`
- **1.4 Roof Scan: Patch Planning** (`1:46` video `https://autodesk.wistia.com/medias/j05nig7bvt`): Using `Principal Max` curvature shading in Top view to separate green primary slabs from yellow/red blend corridors.
- **1.5 Roof Scan: Fitting Primary Surfaces to a Mesh** (`24:48`): Direct single-span Degree `2×2 -> 3×3` `Square` slabs built **across `Y = 0`** (`Symmetric Modelling`), sculpted purely via Hulls.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A1.5b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A1.5c_Fitting_Primaries_WIRE.zip`
- **1.6 Roof Scan: Option 1 - Fitting Blend Surfaces to a Mesh** (`22:28` + `3:12` extra): Cutback tangents + live-history `G2 Freeform Blend` + `Deviation Map`.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A1.6b_Index.pdf`
- **1.7 Roof Scan: Option 2 - Building Primary Surfaces to Theoreticals** (`13:40`): Extending roof & windscreen to `G0` Theoretical Intersection + `G2 Chordal Surface Fillet` (`Form Factor 0.70`).
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A1.7b_Index.pdf`

### Day 2 — Curvature & Reflection Physics and Eliminating Curves-on-Surface (`CoS`)
- **2.8 Surface Curvature Shading Analysis** (`14:59`): Why `Gaussian` fails on linear transitions ($\kappa_1 = 0 \implies K = 0$) while `Principal Max/Min` reveal true transition radii; `Gaussian` for saddle/ogee detection.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A2.8b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A2.8c_Curvature_WIRE.zip`
- **2.9 Reflection Analysis** (`11:32`): Spherical `Zebra` limitations vs. cylindrical `Light Tunnel` showroom highlights vs. view-independent `Iso-Angle` QA.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A2.9b_Index.pdf`
- **2.10 CoS Negative Extend** (`10:47`, Uwe Rossbacher): Negative `Extend (Extrapolate, Merge: OFF)` + `Duplicate Curve` to build single-span blends without CoS across inline, skewed, and S-curved tangent lines.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A2.10b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A2.10c_Negative_Extend_WIRE.zip`
- **2.11 Edges: CoS or Curves** (`6:24`): `Project (Create: Curves)` vs. heavy CoS for sideglass surrounds.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A2.11b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A2.11c_Curves_v_CoS_WIRE.zip`
- **2.12 Wheel Opening** (`8:06`): Eliminating 58-span CoS surfaces via CV-layout-first live-history `Fit Curve` + single-span `Skin` + `Align > Project (G0 -> G2)`.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A2.12b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A2.12c_Wheel_Opening_WIRE.zip`

### Day 3 — Multi-Fillet Ordering, Chordal Fillets & Manual 4-Sided Ball Corners
- **3.13 Fascia Blends - Surface Fillet** (`28:34`): Largest-to-smallest fillet hierarchy, extending short fillets via `Profile Blend`, chordal fillets, `'Flat' (Dev=1.0)` interpretation, manual `Square` corner.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A3.13b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A3.13c_Fascia_Blend_WIRE.zip`
- **3.14 Chordal Fillets & Internal Continuity** (`17:39`): Repairing internal `G1`/`G2` fillet breaks across acute/obtuse primary seams using radial `Freeform Blend` inserts + `Principal Max` minimum-radius audit.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A3.14b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A3.14c_Chordal_Fillet_WIRE.zip`
- **3.15 Ball Corner - Square Tool** (`12:54`): Evaluating the 3 candidate 4-sided ball-corner topologies (placing the 4th edge), `Trim Convert`, hull-collinear `Blend Curves`, single-span `Square`.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A3.15b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A3.15c_Ball_Corner_Square_WIRE.zip`

### Day 4 — BallCorner Tool, Star Junctions, Feature Washout & Patch Architecture
- **4.16 Ball Corner - BallCorner Tool** (`21:56`): `G1` micro-radii (`0.5–2.6 mm`), Degree-3 fillets, `Ball Corner` workflow, and **`Hulls ON / CVs OFF`** manual `Square` sculpting for acute corners.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A4.16b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A4.16c_Ball_Corner_WIRE.zip`
- **4.17 Two into One Chamfer Blend** (`24:22`): Constant-angle chamfer fading tangentially onto a large corner fillet via `One Touch Point` `MS Draft` intersection + 2-into-1 `Symmetric Fillet`.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A4.17b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A4.17c_Chamfer_Blend_WIRE.zip`
- **4.18 Five Corner Blend** (`19:43`): Decomposing a 5-fillet star into two dominant continuous bridges + landed 5th fillet + overbuilt 4-sided `Square` fill-in patch.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A4.18b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A4.18c_Five_Corners_WIRE.zip`
- **4.19 Four and Three Corner Blends** (`16:35`): Sequential 2-patch 4-corner hierarchy (`Blend A` + `Trim Convert` + `Blend B`) and 3-corner untrim/re-project `Ball Corner`.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A4.19b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A4.19c_Four_Corners_WIRE.zip`
- **4.20 Feature Washout - Wheelarch** (`20:30`): `Sharp G0 -> Smooth G2 -> Sharp G0` crease washout using Degree-6 single-span Bézier (`7 CVs`, free center CV row) + `G1` comb audit on `G0` crease.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A4.20b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A4.20c_Feature_Washout_WIRE.zip`
- **4.21 Class A Modelling 'v' Design Modelling** (`10:20`): Multi-span trimmed Design layout vs. single-span radial Bézier Class-A layout (`Iso-Angle` + `100 mm` radial section combs).
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A4.21b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A4.21c_Class_A_v_Design_WIRE.zip`
- **4.22 Fixing a Surface Structure** (`10:36`): Eliminating pinched triangles and wheelarch T-junctions via a continuous sweeping transition ribbon into the bodyside waist.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A4.22b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A4.22c_Fixing_a_Structure_WIRE.zip`

### Day 5 — Production Bodywork Gaps, Hems, Overslam, Underflush & Lamp Tooling Drafts
- **5.23 Hood Edge** (`14:59`): `R 1.3 mm` hood hem flange, `5°` X-draft, `5.0 mm` Z dynamic overslam clearance, `2.5 mm` grille front-face underflush.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A5.23b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A5.23c_Hood_Edge_WIRE.zip`
- **5.24 Hood Edge Optimisation** (`13:01`): Aligning flange splits to primary tangent splits and refitting multi-piece draft CoS into single-span Bézier `MS Draft` surfaces.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A5.24b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A5.24c_Hood_Edge_Optimisation_WIRE.zip`
- **5.25 Light Housing 1 - Introduction** (`5:10`): Engineering spec (`R 2.5` quarter corner, `+5°` die-pull flange `15 mm`, `2.5 mm` lamp gap, `1.0 mm` lens underflush, `2.5 mm` wall, `3°` lens draft, `10 mm` blackout, hidden parting line).
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A5.25b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A5.25c_Light_Housing_Intro_WIRE.zip`
- **5.26 Light Housing 2** (`13:16`): Building & repairing `+5°` quarter-panel die-pull flanges (`MS Draft`), unifying blue normals, certifying release with `Draft Angle` shader.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A5.26b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A5.26c_Light_Housing_WIRE.zip`
- **5.27 Light Housing 3** (`9:13`): Outer lens underflush step, temporary `Attach > Connect` before `MS Draft (Bezier)` to prevent sliver faces, `10 mm` `Tubular Offset` blackout zone.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A5.27b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A5.27c_Tail_Lamp_Lens_Edge_WIRE.zip`
- **5.28 Light Housing 4** (`27:06`): Restoring `G2` continuity across normal-offset reflector cavities using `Align (G0 only + live G1/G2 Diagnostics)` + manual CV nudging + `3°` `MS Draft`.
  - PDF: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A5.28b_Index.pdf`
  - WIRE: `https://damassets.autodesk.net/content/dam/autodesk/files/alias-training/A5.28c_Tail_Lamp_Interior_WIRE.zip`

---

## 2. Linked Autodesk Alias 2025 Help References
- **Alias Golden Rules (1–10)**: `https://help.autodesk.com/view/ALIAS/2025/ENU/?guid=GUID-21501AEB-9E7A-4F9F-A0B3-0A4B3431B9BD`
- **Theory Builders (Class-A, Continuity, NURBS, CoS, Evaluation 1–3)**: `https://help.autodesk.com/view/ALIAS/2025/ENU/?guid=GUID-B0AAF7CA-FDBD-49FC-88BA-4F1609BC61CE`
- **Align Masterclass (Barry Kimball)**: `https://help.autodesk.com/view/ALIAS/2025/ENU/?guid=GUID-D430727C-44B3-42F7-A6D5-FAC390A18BDD`
- **Subdivision & Hybrid Modeling (`Surface from Subdiv`)**: `https://help.autodesk.com/view/ALIAS/2025/ENU/?guid=subdiv-modeling`
