"""Chairs of a dining set: ONE source for the planner, the design 3D model, 2D symbols, checks and ArchViz.

A catalog set item (base_catalog.json) carries `seating`:
    {"count": 4, "arrangement": "long_sides" | "round", "chair_candidates": ["mod_...", ...],
     "tuck_mm": 100, "min_gap_between_chairs_mm": 30, "seat_height_mm": 450}
The chair is a REAL product model (archviz_asset_catalog.json dimensions_mm = [width, depth, height]); the first
candidate that fits the table (chairs do not overlap each other) is the design chair, so the drawings, the 3D
design model and the ArchViz still all show the same chair size. Pure stdlib (host app safe).
"""
import json
import math
import os

_ASSET_CATALOG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "arch_libraries",
                              "norms_materials", "archviz_asset_catalog.json")
_dims_cache: dict = {}


def chair_dims_mm(asset_id: str) -> list | None:
    """[width, depth, height] mm of a chair product from the asset catalog (office catalog may add its own)."""
    if not _dims_cache:
        with open(_ASSET_CATALOG, encoding="utf-8") as f:
            for a in json.load(f).get("assets") or []:
                if a.get("dimensions_mm"):
                    _dims_cache[a["asset_id"]] = [float(v) for v in a["dimensions_mm"]]
    return _dims_cache.get(asset_id)


def _slots_for(item: dict, se: dict, cw: float, cd: float) -> list:
    bb = [float(v) for v in item.get("bbox_mm") or [1200, 750, 750]]
    n = int(se.get("count") or 0)
    tuck = float(se.get("tuck_mm", 100))
    out = []
    if se.get("arrangement") == "round":
        r = bb[0] * 0.5 - tuck + cd * 0.5
        for i in range(n):
            a = 2.0 * math.pi * i / max(1, n)
            out.append({"x": r * math.cos(a), "y": r * math.sin(a), "back": [math.cos(a), math.sin(a)]})
    else:  # long_sides: half the chairs on each long side (table length along local x)
        per = max(1, n // 2)
        pitch = bb[0] / per
        yc = bb[1] * 0.5 - tuck + cd * 0.5
        for side in (-1.0, 1.0):
            for i in range(per):
                out.append({"x": -bb[0] * 0.5 + pitch * (i + 0.5), "y": side * yc, "back": [0.0, side]})
    return out


def _chair_corners(s: dict, cw: float, cd: float) -> list:
    bx, by = s["back"]
    px, py = -by, bx  # chair width direction
    return [(s["x"] + px * u * cw * 0.5 + bx * v * cd * 0.5, s["y"] + py * u * cw * 0.5 + by * v * cd * 0.5)
            for u in (-1, 1) for v in (-1, 1)]


def fit_issues(item: dict, se: dict, cw: float, cd: float) -> list:
    """Chairs of one set must not overlap each other (gap >= min_gap_between_chairs_mm)."""
    gap = float(se.get("min_gap_between_chairs_mm", 30))
    sl = _slots_for(item, se, cw, cd)
    if len(sl) < 2:
        return []
    if se.get("arrangement") == "round":
        r = math.hypot(sl[0]["x"], sl[0]["y"])
        chord = 2.0 * r * math.sin(math.pi / len(sl))
        # chairs touch first at their front-inner corners (radius r - cd/2)
        inner = 2.0 * (r - cd * 0.5) * math.sin(math.pi / len(sl))
        free = min(chord, inner) - cw
    else:
        per = max(1, len(sl) // 2)
        free = float((item.get("bbox_mm") or [1200])[0]) / per - cw
    return [] if free >= gap else [f"ghế rộng {cw:.0f} mm không đủ chỗ: khe giữa hai ghế {free:.0f} mm < {gap:.0f} mm"]


def resolve(item: dict) -> dict | None:
    """Design chair of a set item: first candidate product that fits. None when the item has no seating.
    -> {"chair_ref", "chair_bbox_mm", "seat_height_mm", "slots": [{x, y, back}], "envelope_mm": [w, d],
        "count", "rejected": [(asset, reason)]}"""
    se = item.get("seating") if isinstance(item, dict) else None
    if not isinstance(se, dict):
        return None
    rejected = []
    for aid in se.get("chair_candidates") or []:
        dims = chair_dims_mm(aid)
        if not dims:
            rejected.append((aid, "không có trong danh mục mẫu"))
            continue
        cw, cd, ch = dims
        iss = fit_issues(item, se, cw, cd)
        if iss:
            rejected.append((aid, iss[0]))
            continue
        sl = _slots_for(item, se, cw, cd)
        bb = [float(v) for v in item.get("bbox_mm") or [1200, 750, 750]]
        xs = [bb[0] * 0.5] + [abs(x) for s in sl for x, _y in _chair_corners(s, cw, cd)]
        ys = [bb[1] * 0.5] + [abs(y) for s in sl for _x, y in _chair_corners(s, cw, cd)]
        return {"chair_ref": aid, "chair_bbox_mm": [cw, cd, ch], "seat_height_mm": float(se.get("seat_height_mm", 450)),
                "slots": [dict(s, x=round(s["x"], 1), y=round(s["y"], 1)) for s in sl], "count": len(sl),
                "envelope_mm": [round(2 * max(xs)), round(2 * max(ys))], "rejected": rejected}
    raise ValueError(f"{item.get('id')}: không ghế nào trong chair_candidates vừa bộ bàn ({rejected})")


def envelope_mm(item: dict) -> list:
    """Footprint [w, d] of the set INCLUDING its chairs (table bbox when there is no seating)."""
    r = resolve(item)
    return r["envelope_mm"] if r else [float(v) for v in (item.get("bbox_mm") or [600, 600])[:2]]


def world_chairs(fx: dict, item: dict) -> list:
    """Chair rectangles of a placed fixture in plan (mm): [{"x", "y", "yaw_deg", "w", "d", "h", "seat_h"}].
    yaw_deg turns the chair's local back direction (+y) to its back vector in the world."""
    r = resolve(item)
    if not r:
        return []
    rot = math.radians(float(fx.get("rot_deg", 0) or 0))
    c, s = math.cos(rot), math.sin(rot)
    px, py = float(fx["pos_mm"][0]), float(fx["pos_mm"][1])
    cw, cd, ch = r["chair_bbox_mm"]
    out = []
    for sl in r["slots"]:
        bx, by = sl["back"]
        wbx, wby = c * bx - s * by, s * bx + c * by
        out.append({"x": px + c * sl["x"] - s * sl["y"], "y": py + s * sl["x"] + c * sl["y"],
                    "yaw_deg": math.degrees(math.atan2(wby, wbx)) - 90.0, "w": cw, "d": cd, "h": ch, "seat_h": r["seat_height_mm"]})
    return out


def seating_extras(items: dict) -> dict:
    """Per SKU resolved seating, handed to Blender (which cannot import this package)."""
    out = {}
    for k, v in (items or {}).items():
        if isinstance(v, dict) and isinstance(v.get("seating"), dict):
            r = resolve(v)
            out[k] = dict({kk: r[kk] for kk in ("chair_ref", "chair_bbox_mm", "seat_height_mm", "slots", "count", "envelope_mm")},
                          bbox_mm=v.get("bbox_mm"))
    return out


# ---- planner pass: keep real chairs inside the room, off other furniture and out of door approach zones ----
def _area(poly: list) -> float:
    return 0.5 * abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1])))


def _clip(subject: list, clipper: list) -> list:
    """Sutherland-Hodgman: subject polygon clipped by a convex counter-clockwise clipper."""
    out = subject
    for (ax, ay), (bx, by) in zip(clipper, clipper[1:] + clipper[:1]):
        inp, out = out, []
        if not inp:
            break
        inside = lambda p: (bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax) >= 0
        for i, p in enumerate(inp):
            q = inp[i - 1]
            if inside(p):
                if not inside(q):
                    out.append(_isect(q, p, (ax, ay), (bx, by)))
                out.append(p)
            elif inside(q):
                out.append(_isect(q, p, (ax, ay), (bx, by)))
    return out


def _isect(p, q, a, b):
    (x1, y1), (x2, y2), (x3, y3), (x4, y4) = p, q, a, b
    den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(den) < 1e-12:
        return q
    t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / den
    return (x1 + t * (x2 - x1), y1 + t * (y2 - y1))


def _ccw(poly: list) -> list:
    s = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]))
    return poly if s >= 0 else poly[::-1]


def overlap_area(a: list, b: list) -> float:
    """Overlap area of two convex polygons (mm^2)."""
    c = _clip(_ccw(a), _ccw(b))
    return _area(c) if len(c) >= 3 else 0.0


def _rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def chair_polys(fx: dict, item: dict) -> list:
    out = []
    for ch in world_chairs(fx, item):
        a = math.radians(ch["yaw_deg"])
        ca, sa = math.cos(a), math.sin(a)
        out.append([(ch["x"] + ca * u * ch["w"] / 2 - sa * v * ch["d"] / 2, ch["y"] + sa * u * ch["w"] / 2 + ca * v * ch["d"] / 2)
                    for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
    return out


def fixture_rect(fx: dict, item: dict) -> list:
    bb = item.get("bbox_mm") or [600, 600, 750]
    sx, sy = (bb[1], bb[0]) if int(fx.get("rot_deg", 0) or 0) % 180 == 90 else (bb[0], bb[1])
    px, py = float(fx["pos_mm"][0]), float(fx["pos_mm"][1])
    return _rect(px - sx / 2.0, py - sy / 2.0, px + sx / 2.0, py + sy / 2.0)


def door_zones(spec: dict, approach_mm: float) -> dict:
    """storey -> [(door id, polygon)]: door width x approach depth on both sides of its wall."""
    walls = {w["id"]: w for w in (spec.get("walls") or [])}
    out = {}
    for op in spec.get("openings") or []:
        w = walls.get(op.get("host_wall_id"))
        if op.get("kind") != "door" or not w:
            continue
        (x1, y1), (x2, y2) = w["start_mm"], w["end_mm"]
        L = math.hypot(x2 - x1, y2 - y1) or 1.0
        ux, uy = (x2 - x1) / L, (y2 - y1) / L
        a = float(op.get("offset_mm") or 0)
        b = a + float(op.get("width_mm") or 900)
        out.setdefault(op["storey_id"], []).append(
            (op["id"], [(x1 + ux * t - uy * n, y1 + uy * t + ux * n) for t, n in ((a, -approach_mm), (b, -approach_mm), (b, approach_mm), (a, approach_mm))]))
    return out


def set_conflicts(spec: dict, fx: dict, cat_items: dict, zones: dict, tol: float) -> list:
    """Why this set's real chairs do not fit where it stands ([] = fits)."""
    item = cat_items.get(fx["sku"], {})
    polys = chair_polys(fx, item)
    if not polys:
        return []
    out = []
    sp = next((s for s in spec.get("spaces") or [] if s["id"] == fx.get("space_id")), None)
    if sp and sp.get("rect_mm"):
        rx, ry, rw, rd = (float(v) for v in sp["rect_mm"][:4])
        room = _rect(rx, ry, rx + rw, ry + rd)
        if any(_area(p) - overlap_area(p, room) > tol for p in polys):
            out.append("outside_room")
    for other in spec.get("fixtures") or []:
        if other is fx or other["id"] == fx["id"] or other["storey_id"] != fx["storey_id"]:
            continue
        oit = cat_items.get(other["sku"], {})
        if oit.get("category") == "lighting":
            continue
        shapes = [fixture_rect(other, oit)] + chair_polys(other, oit)
        if any(overlap_area(p, o) > tol for p in polys + [fixture_rect(fx, item)] for o in shapes):
            out.append("hits:" + other["id"])
    for did, z in zones.get(fx["storey_id"], []):
        if any(overlap_area(p, z) > tol for p in polys):
            out.append("door:" + did)
    return out


def clear_seating(spec: dict, cat_items: dict, rules: dict) -> list:
    """Planner pass after doors exist: a set whose real chairs leave the room, hit furniture or block a door
    approach is slid inside its room (nearest free spot, 50 mm steps); if none, it is removed. Decisions returned."""
    tol = float(rules.get("door_swing_overlap_max_mm2", 1500))
    zones = door_zones(spec, float(rules.get("stair_door_approach_mm", 600)))
    step, reach = 50, 1500
    offs = sorted(((dx, dy) for dx in range(-reach, reach + 1, step) for dy in range(-reach, reach + 1, step)),
                  key=lambda o: (abs(o[0]) + abs(o[1]), o))
    decisions = []
    for fx in list(spec.get("fixtures") or []):
        if not (cat_items.get(fx["sku"], {}) or {}).get("seating"):
            continue
        why = set_conflicts(spec, fx, cat_items, zones, tol)
        if not why:
            continue
        x0, y0 = float(fx["pos_mm"][0]), float(fx["pos_mm"][1])
        moved = False
        for dx, dy in offs[1:]:
            fx["pos_mm"][0], fx["pos_mm"][1] = int(x0 + dx), int(y0 + dy)
            if not set_conflicts(spec, fx, cat_items, zones, tol):
                decisions.append({"fixture": fx["id"], "action": "moved", "by_mm": [dx, dy], "reason": why})
                moved = True
                break
        if not moved:
            fx["pos_mm"][0], fx["pos_mm"][1] = int(x0), int(y0)
            spec["fixtures"] = [f for f in spec["fixtures"] if f is not fx]
            decisions.append({"fixture": fx["id"], "action": "removed", "sku": fx["sku"], "reason": why})
    return decisions
