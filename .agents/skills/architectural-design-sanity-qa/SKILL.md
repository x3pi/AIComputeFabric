---
name: architectural-design-sanity-qa
description: Sovereign Agent-First Anti-Absurdity Architectural Design Sanity QA (`S1..S7`). Activate whenever auditing, designing, repairing, or reviewing WC layouts, fixture wall-anchoring/mirror orientation, door-to-fixture reachability, dead floorplan voids, or the 2D → AI 3D Concept Preview → 3D BIM pipeline via `bim_audit_design_sanity` and `bim_generate_concept_3d_from_2d`.
---

# Architectural Design Sanity QA (`S1..S7`) — Anti-Absurdity Playbook

Never allow an absurd spatial layout to pass into 3D renders or handover dossiers just because geometric CSG/BIM compilation succeeded. Always enforce **one canonical orientation contract** (`bim_families.fixture_back_local_vec` + `rot_deg_for_back_wall`), **dry-to-wet ergonomic sequencing**, **zero sealed dead voids**, and **2D ↔ AI 3D Concept ↔ 3D BIM parity**.

## 1. Seven Deterministic Sanity Gates (`S1..S7`)
Run `bim_audit_design_sanity(project_dir=..., rev=..., auto_repair=False)` (or `spatial_contract=...` during pre-design 2D chat) and confirm **`0` errors**:

1. **`S1_wall_anchor`**: Back-mounted fixtures (`SAN-TOILET*`, `SAN-BASIN*`, `FURN-WARDROBE*`, `FURN-BED*`, `KIT-HOME*`, `FURN-TV-WALL*`, `FURN-ALTAR*`, `FURN-DISPLAY*`) MUST have their back face flush (`<= 240mm`, ideally `10–25mm`) against a **solid masonry wall** — never floating mid-room (hanging mirrors!), never covering a door, and never placing tall wardrobes/mirrors across low windows (`sill < 1100mm`).
2. **`S2_front_approach_clearance`**: Every functional fixture MUST keep an unobstructed standing/legroom zone along its `front_unit_xy`:
   - Toilet: `>= 520 × 420mm` clear legroom (never behind a vanity or facing a wall!).
   - Basin/Mirror Vanity: `>= 500 × 460mm` clear standing space.
   - Wardrobe: `>= 500mm` door opening clearance.
   - Kitchen counter: `>= 720mm` working aisle.
   - Shower cabin (`solve_shower_enclosure`): `>= 520mm` clear threshold outside `door_side`.
3. **`S3_door_to_fixture_reachability`**: Free floor connected component starting at every room door MUST reach the front access zone of every functional fixture (`toilet`, `basin`, `shower`, `wardrobe`, `kitchen`).
4. **`S4_door_swing_clear`**: Hinged 90° door quarter-sectors MUST NOT collide with fixtures (`<= 0.03 m²`).
5. **`S5_no_dead_voids`**: Zero sealed unallocated gaps (`>= 0.35 m²`, `min(dx, dy) >= 240mm`) inside the building envelope between WC and bedrooms/kitchen/hall. Either snap the WC flush to the core rear divider wall OR convert the remainder (`>= 1100mm`) into a real functional room (`utility` / `closet`) with a real door!
6. **`S6_sanitary_and_privacy`**: Max 1 toilet, 1 basin, 1 shower per WC; minimum WC clear width `>= 1100mm`; no exterior floor-level doors opening straight out of a WC.
7. **`S7_fixture_overlap_containment`**: Zero pairwise fixture intersections (`<= 0.0025 m²`) and 100% containment inside host `space_id` (`rect_mm`).

## 2. Canonical Rotation Contract (Single Source of Truth)
Always resolve angles using `bim_families.rot_deg_for_back_wall(sku, wall_side)` (matching CCW `_local_to_world` in Blender 3D, `arch_iso3d.py`, and `cad_symbols_2d.py`):
- `SAN-TOILET*`, `SAN-BASIN*` / `LAVABO*`: local back/tank/mirror is `(0, +1)` (`rot=0`→North, `90`→West, `180`→South, `270`→East).
- `FURN-BED*`, `FURN-SOFA*`, `FURN-WARDROBE*`, `KIT-HOME*`, `FURN-TV-WALL*`, `FURN-ALTAR*`: local back/headboard is `(0, -1)` (`rot=0`→South, `90`→East, `180`→North, `270`→West).

## 3. Dry-to-Wet WC Layout Order
When synthesizing or repairing any bathroom (`solve_wc_sanitary_layout`):
1. **Basin + LED Mirror** closest to the entry door (dry zone), flush on a solid wall.
2. **Toilet** tucked beside/off direct entry line-of-sight with `>= 185mm` elbow clearance to perpendicular walls (`>= 380mm` centerline-to-wall TCVN).
3. **Frameless Shower Cabin** (`enclosure_solver.solve_shower_enclosure`) in the farthest corner from the entry door.

## 4. Pre-Design 2D → AI 3D Concept Preview → 3D BIM Workflow
During initial consultation (`consultant_2d_agent`):
1. Draft multi-storey 2D `spatial_layout_contract` and pass `validate_spatial_circulation_graph` + `check_2d_ergonomic_clearances` + `audit_contract_sanity_2d`.
2. Render deterministic 2D floorplan PNGs (`concept_2d_plan_v{round}.png`).
3. Generate a matching AI 3D isometric cutaway concept preview via `bim_generate_concept_3d_from_2d` (`concept_3d_preview_v{round}.png`) conditioned directly on the verified 2D floorplan so the homeowner sees both 2D layout and realistic 3D spatial intent before locking approval.
4. On approval, sync **all storeys (`F1..Fn`)** into `design_spec.json`, run `bim_audit_design_sanity(auto_repair=True)`, pass `approved_concept_3d_png` into Sovereign Blender Studio (`brief.json` + `resources_manifest.json`), and **visually inspect real rendered PNGs** via `read_file` before delivering.
