"""Space-First 2D `CellComplex` Topology (`Shapely`), Space Syntax Circulation & `TileLayout2D`."""
from collections import deque
import math
from shapely.geometry import LineString, Polygon, box
from shapely.ops import unary_union


def space_polygon(sp: dict) -> Polygon:
    if "polygon_mm" in sp and sp["polygon_mm"]:
        return Polygon(sp["polygon_mm"])
    x, y, w, d = sp["rect_mm"]
    return box(x, y, x + w, y + d)


def wall_polygon(w: dict) -> Polygon:
    x1, y1 = w["start_mm"]
    x2, y2 = w["end_mm"]
    t = float(w.get("thickness_mm", 100))
    line = LineString([(x1, y1), (x2, y2)])
    return line.buffer(t / 2.0, cap_style=2, join_style=2)


def build_storey_cell_complex(spec: dict, storey_id: str) -> dict:
    """Construct planar `CellComplex` for a single storey:
      - Exact `Shapely` polygons for every `IfcSpace`, `Wall`, `MepShaft`, and `Slab`.
      - Pairwise room overlap check.
      - Shared boundary attribution (`left_space` <-> `right_space` or `EXTERIOR` / `VOID`).
      - Space Syntax topological circulation graph via doors and open boundaries.
    """
    spaces = [s for s in (spec.get("spaces") or []) if s.get("storey_id") == storey_id]
    walls = [w for w in (spec.get("walls") or []) if w.get("storey_id") == storey_id]
    slabs = [sl for sl in (spec.get("slabs") or []) if sl.get("storey_id") == storey_id]
    openings = [op for op in (spec.get("openings") or []) if op.get("storey_id") == storey_id]
    shafts = spec.get("mep_shafts") or []

    sp_polys = {s["id"]: space_polygon(s) for s in spaces}
    sp_meta = {s["id"]: s for s in spaces}
    wall_polys = {w["id"]: wall_polygon(w) for w in walls}

    overlaps = []
    sids = list(sp_polys.keys())
    for i in range(len(sids)):
        for j in range(i + 1, len(sids)):
            inter = sp_polys[sids[i]].intersection(sp_polys[sids[j]])
            if inter.area > 100.0:  # > 1 cm^2
                overlaps.append({
                    "space_a": sids[i],
                    "space_b": sids[j],
                    "overlap_m2": round(inter.area * 1e-6, 4),
                })

    # Attribute each wall to adjacent spaces (within half-thickness + 60mm tolerance)
    wall_boundaries = {}
    for w in walls:
        wp = wall_polys[w["id"]].buffer(60.0)
        touching = []
        for sid, poly in sp_polys.items():
            if wp.intersects(poly) and wp.intersection(poly).area > 500.0:
                touching.append(sid)
        is_ext = bool(w.get("is_exterior", False)) or len(touching) <= 1
        wall_boundaries[w["id"]] = {
            "adjacent_spaces": touching,
            "is_exterior_inferred": is_ext,
            "touches_wetroom": any(sp_meta[s].get("kind") in ("wc", "bathroom", "laundry") for s in touching),
        }

    # Build circulation graph: rooms connected if their boundaries touch WITHOUT a wall between them,
    # OR if a wall between them hosts a `door` opening!
    doors_by_wall = {}
    for op in openings:
        if op.get("kind") == "door":
            doors_by_wall.setdefault(op["host_wall_id"], []).append(op["id"])

    adj_graph = {sid: set() for sid in sids}
    # 1) Rooms connected via door on shared wall
    for wid, wb in wall_boundaries.items():
        if wid in doors_by_wall:
            adj = wb["adjacent_spaces"]
            for i in range(len(adj)):
                for j in range(i + 1, len(adj)):
                    adj_graph[adj[i]].add(adj[j])
                    adj_graph[adj[j]].add(adj[i])
            if len(adj) == 1:
                adj_graph[adj[0]].add("EXTERIOR")

    # 2) Open-plan spaces sharing an edge >= 750mm not blocked by a solid wall without door
    solid_walls_no_door = [wall_polys[w["id"]] for w in walls if w["id"] not in doors_by_wall]
    blocking_union = unary_union(solid_walls_no_door) if solid_walls_no_door else Polygon()
    for i in range(len(sids)):
        for j in range(i + 1, len(sids)):
            a_id, b_id = sids[i], sids[j]
            if sp_meta[a_id].get("kind") == "void" or sp_meta[b_id].get("kind") == "void":
                continue
            shared = sp_polys[a_id].buffer(120.0).intersection(sp_polys[b_id].buffer(120.0))
            if shared.area > 750.0 * 150.0:
                unblocked = shared.difference(blocking_union)
                if unblocked.area > 650.0 * 80.0:
                    adj_graph[a_id].add(b_id)
                    adj_graph[b_id].add(a_id)

    # Compute slab footprint vs accounted areas
    slab_gross_mm2 = sum(space_polygon(sl).area for sl in slabs) if slabs else 0.0
    net_spaces_mm2 = sum(p.area for sid, p in sp_polys.items() if sp_meta[sid].get("kind") not in ("void", "courtyard"))
    voids_mm2 = sum(p.area for sid, p in sp_polys.items() if sp_meta[sid].get("kind") == "void")
    walls_union_mm2 = unary_union(list(wall_polys.values())).area if wall_polys else 0.0
    shafts_mm2 = sum(box(sh["rect_mm"][0], sh["rect_mm"][1], sh["rect_mm"][0] + sh["rect_mm"][2], sh["rect_mm"][1] + sh["rect_mm"][3]).area for sh in shafts)

    return {
        "storey_id": storey_id,
        "space_polygons_m2": {sid: round(p.area * 1e-6, 3) for sid, p in sp_polys.items()},
        "overlaps": overlaps,
        "wall_boundaries": wall_boundaries,
        "circulation_graph": {k: sorted(v) for k, v in adj_graph.items()},
        "slab_gross_m2": round(slab_gross_mm2 * 1e-6, 3),
        "net_spaces_m2": round(net_spaces_mm2 * 1e-6, 3),
        "voids_m2": round(voids_mm2 * 1e-6, 3),
        "walls_footprint_m2": round(walls_union_mm2 * 1e-6, 3),
        "shafts_m2": round(shafts_mm2 * 1e-6, 3),
    }


def check_storey_circulation(cell_info: dict, spec: dict, storey_id: str) -> list:
    """Verify every habitable space on `storey_id` is reachable from `EXTERIOR` (ground) or `stair`/`hall` without traversing a WC."""
    spaces = {s["id"]: s for s in (spec.get("spaces") or []) if s.get("storey_id") == storey_id}
    graph = cell_info["circulation_graph"]
    anchors = [sid for sid, s in spaces.items() if s.get("kind") in ("stair_hall", "corridor", "dining_shop", "entry") or "EXTERIOR" in graph.get(sid, ())]
    if not anchors and spaces:
        anchors = [next(iter(spaces.keys()))]

    visited = set(anchors)
    q = deque(anchors)
    while q:
        cur = q.popleft()
        cur_kind = (spaces.get(cur) or {}).get("kind", "")
        # Do not route circulation THROUGH a WC to reach another room!
        if cur_kind in ("wc", "bathroom") and cur not in anchors:
            continue
        for nxt in graph.get(cur, ()):
            if nxt != "EXTERIOR" and nxt not in visited:
                visited.add(nxt)
                q.append(nxt)

    unreachable = []
    for sid, sp in spaces.items():
        if sp.get("kind") in ("void",):
            continue
        if sid not in visited:
            unreachable.append(sid)
    return unreachable


def compute_tile_layout_2d(poly: Polygon, tile_l_mm: int, tile_w_mm: int, grout_mm: int = 2, pieces_per_box: int = 4) -> dict:
    """2D `Shapely` tile grid layout for finish flooring / WC tiling:
    counts exact whole tiles, boundary cut tiles, reusable offcuts (>= 50% leftover), and commercial box count.
    """
    minx, miny, maxx, maxy = poly.bounds
    step_x = tile_l_mm + grout_mm
    step_y = tile_w_mm + grout_mm
    tile_area = float(tile_l_mm * tile_w_mm)

    whole_tiles = 0
    cut_pieces = 0
    reusable_halves = 0

    nx = int(math.ceil((maxx - minx) / step_x))
    ny = int(math.ceil((maxy - miny) / step_y))
    for ix in range(nx):
        x0 = minx + ix * step_x
        for iy in range(ny):
            y0 = miny + iy * step_y
            cell = box(x0, y0, x0 + tile_l_mm, y0 + tile_w_mm)
            if not poly.intersects(cell):
                continue
            inter_a = poly.intersection(cell).area
            if inter_a < 25.0:  # ignore < 25 mm^2 numerical grazing
                continue
            ratio = inter_a / tile_area
            if ratio >= 0.985:
                whole_tiles += 1
            else:
                cut_pieces += 1
                if ratio <= 0.46:  # offcut > 50% after 4% saw kerf can pair with another < 46% cut
                    reusable_halves += 1

    saved_by_reuse = reusable_halves // 2
    net_tiles_needed = whole_tiles + (cut_pieces - saved_by_reuse)
    purchase_tiles_with_spare = int(math.ceil(net_tiles_needed * 1.03))  # 3% breakage/attic stock
    boxes_to_buy = int(math.ceil(purchase_tiles_with_spare / max(1, pieces_per_box)))

    return {
        "net_area_m2": round(poly.area * 1e-6, 3),
        "whole_tiles": whole_tiles,
        "cut_pieces": cut_pieces,
        "reused_offcuts": saved_by_reuse,
        "net_tiles_needed": net_tiles_needed,
        "purchase_tiles_with_3pct_spare": purchase_tiles_with_spare,
        "boxes_to_buy": boxes_to_buy,
    }

