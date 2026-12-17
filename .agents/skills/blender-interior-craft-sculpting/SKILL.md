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
