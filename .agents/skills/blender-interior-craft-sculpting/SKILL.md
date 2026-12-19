---
name: blender-interior-craft-sculpting
description: Sovereign Blender 4.2 bespoke architectural interior & furniture sculpting guide (Zone 04a). Activate whenever crafting interior rooms, sofas, oak kitchen islands, cabinets, beds, walk-in closets, or frameless glass bathrooms in `mod_04a_interior.py` / `sovereign_studio`.
---

# Blender Bespoke Interior Craft & Sculpting (`Zone 04a`)

You own **`ctx["collections"]["interior"]`** (`mod_04a_interior.py`) with full Blender 4.2 authority.

## 1. Bespoke Sculpting Over Mismatched Stock Models
- Use custom `bmesh` + `Bevel` + `Subdivision` + `SC.add_cushion` + `SC.add_cabinet_unit` whenever matching exact architectural reference silhouettes (e.g., curved Scandinavian armchairs, fluted oak kitchen islands, draped linen bedding, frameless clear glass showers, cantilevered vanities).
- Reserve `ctx["helpers"]["place_photoreal_asset"]` for indoor greenery (`potted_a/b/c`, `indoor_anthurium`, `indoor_calathea`) and matching neutral accents — **never** drop clashing rustic/baroque stock furniture, and **never** use raw sharp un-bevelled `add_box` primitives for seating, beds, or counters.

## 2. Ergonomics & Collision Hygiene
- Follow `zone_brief.json` (`spatial_layout_contract.rooms`, `interior_doors`, `room_fixtures`) as the single source of truth.
- Keep `>= 0.85m` circulation aisles around kitchen islands/sofas and `>= 0.55m` front clearance on WCs/vanities.
- Run `SC.inspect_interior_collisions_3d` (or `bim_inspect_interior_collisions_3d`) and resolve every furniture-vs-wall and furniture-vs-furniture intersection before handing off to Cycles OPTIX.
- **Zero Self-Collision & Footprint-Contract Rule**: Every sculpted composite asset in `blender_interior.py` (e.g., L-sofa + nesting coffee tables, bed + twin nightstands, waterfall island + barstools, dining table + chairs) MUST be free of internal sub-mesh overlap (e.g., coffee tables strictly clear of sofa chaise!) AND fit 100% inside `bim_families._SKU_LOCAL_MESH_BOUNDS_MM` so deterministic Shapely collision checks match Blender 3D geometry 1:1. Always scale beds (`KING/DOUBLE/QUEEN/SINGLE`) and wardrobes (`2400/1600`) parametrically — never draw a `2.75m` headboard for a `1.2m`/`1.6m` bed! (See `.agents/skills/architectural-design-sanity-qa/references/anti-absurdity-checklist.md` & `scripts/audit_project_sanity.py`.)

## 3. Single-Owner Door Swing & 2D↔3D Parity Rules (`Zone 04a`)
- **`Zone 04a` is the SOLE owner** of interior partitions (`IntPart_*`), interior doors (`IntDoor*`), finished staircases (`Int_Stair_*`), and WC/interior fixtures. (`Zone 02` must NOT emit `Fac_IntDoor*`; `Zone 01` must NOT emit `Env_IntWc*` or duplicate stair steps).
- Every interior door leaf (`IntDoorLeaf_<id>`) MUST orient its hinge side and opening angle strictly to `swing_dir` (`"in_pos"` / `"in_neg"`) and `hinge_side` (`"start"` / `"end"`) from `design_spec.json` — **never** hardcode `+28°` regardless of room direction.
- Verify `0` 90° swept-arc overlaps between neighboring doors (`WC` door vs bedroom door vs staircase railing) and run `bim_audit_3d_element_parity` before handing off to Cycles OPTIX.
