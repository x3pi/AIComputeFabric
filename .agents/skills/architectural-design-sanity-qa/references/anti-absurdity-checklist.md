# Anti-Absurdity Failure-Mode Checklist

Distilled from real `ai-architect` defects, **Solibri** soft-clash templates (`SOL/176`, `SOL/208`), and 3D scene-generation research (**Holodeck**, **I-Design**, **SceneCraft**, **Bonsai-MCP**). Check every category before passing a project to final rendering or Role 7 sign-off.

## 1. The Bare-Box Illusion (Most Common Root Cause)
- **Failure**: Checking collisions/containment with bare catalog `bbox_mm` (e.g., mattress `1800×2050` or dining tabletop `2200×950`) hides real 3D extensions (twin nightstands `±1520mm`, chairs, island barstools, coffee tables, armrests).
- **Guard**: Always use `bim_families.fixture_local_mesh_bounds_mm`, `fixture_world_footprint_pts_mm`, and `fixture_world_back_center_mm` — never raw `bbox_mm` for collisions, wall anchors, or room containment.

## 2. Door Swings, Corner V-Clashes & Latch Pinch Points
- **Failure**: Missing `swing_dir` (defaults outward into yards/hallways), doors hitting beds/sofas/island stools, two neighboring doors colliding in a corner V-clash, doors hitting stairwells, or tall wardrobes trapping the latch handle.
- **Guard**:
  - Run `nl_planner.optimize_door_swings(spec)` to assign explicit inward `swing_dir` and corner-hugging `hinge_side`.
  - Keep `find_clash_free_pose_in_room`'s `35mm` breathing buffer around every door zone (`max_door_fx_overlap_mm2 == 0.0`).
  - Audit `DOOR_SWING_COLLISION`, `DOOR_TO_DOOR_SWING_COLLISION`, `DOOR_SWING_STAIR_COLLISION`, and `DOOR_LATCH_PINCH` (`S4`).

## 3. Composite Asset Self-Collisions & Non-Parametric Scaling
- **Failure**: Nesting coffee tables intersecting the L-sofa chaise inside `blender_interior.py`; drawing a `2.75m` headboard on a `1.2m` single bed or `1.6m` queen bed; drawing a `2.4m` wardrobe when the solver stepped down to `1.6m`.
- **Guard**: Keep every composite 3D asset self-clash-free AND parametrically scaled inside `bim_families._SKU_LOCAL_MESH_BOUNDS_MM`.

## 4. Bathroom / WC Absurdities
- **Failure**: Toilet trapped behind vanity (`BLOCKED_FRONT_APPROACH`); mirror/vanity floating mid-room or backwards (`FLOATING_BACK_FIXTURE` or cutaway camera hiding the mirror's host wall); foreground corner wall pillar stubs blocking the shower glass; exterior floor-level WC doors (`WC_EXTERIOR_DOOR`); duplicate toilets/basins (`DUPLICATE_SANITARY`).
- **Guard**:
  - Consolidate fixtures onto ≤2 adjacent wet walls (`opposite_wall_penalty = -320.0`) using dry→wet order: basin+mirror → toilet → corner frameless glass shower (`enclosure_solver.solve_shower_enclosure`).
  - In `_blender_dossier_worker.py`, import from `ai_architect_backend.arch` (never bare top-level relative imports), prioritize keeping the mirror wall (`-250`) and shower plumbing wall (`-120`), and hide full-span camera walls plus corner fragments (`__w-`, `__col-`, `hit_corner`).

## 5. Dead Floorplan Voids & Multi-Storey Hygiene Traps
- **Failure**: Wasted empty gap (`>= 0.35 m²`) trapped behind a single WC between bedroom and hall (`DEAD_VOID_WASTE`); WC stacked directly above ground-floor kitchen stove/cabinet or ancestral altar (`WC_STACKED_OVER_KITCHEN_OR_ALTAR`); windowless bedrooms (`BEDROOM_NO_DAYLIGHT`); cramped island-to-dining aisle (`FURNITURE_CRAMPED_AISLE`).
- **Guard**:
  - Snap WC flush to core rear divider OR carve a real functional room (`utility`/`closet`) with its own door (`SP-F*-AUX`).
  - Drop the kitchen island gracefully whenever island + dining cannot both fit with `>= 750mm` aisles and `0` door clashes.

## 6. Mandatory Visual Cutaway Audit Protocol (Final Gate)
Quantitative `0` errors alone is **NOT** enough. Always open real rendered **Blender 4.2 OPTIX** PNGs via `read_file` for **every floor**:
- [ ] `iso_3d_F1..Fn.png`: no door leaf touching bed/nightstand/sofa/island/stool/chair/stair; no sofa coffee-table self-clipping; no furniture outside walls; no sealed dead voids; clear aisles.
- [ ] `wc_3d_*.png`: mirror reflective face visible & flush on solid masonry wall; zero foreground pillar stub; unobstructed toilet legroom; crisp 3-panel corner glass shower.
- [ ] `wc_mep_drain_*.png` & `wc_mep_supply_*.png`: pipes aligned cleanly against real visible masonry walls.
