"""Openings that face a neighbouring building built right up to the boundary cannot be real windows/doors.

Given the neighbour masses the user entered (`blocks`: rect_mm [x0,y0,x1,y1], height_mm, z0_mm), an opening on an exterior wall is removed when
a block stands within PARTY_GAP_MM of that wall, overlaps its span, and is tall enough to cover the opening's sill. Nothing is invented: removed
openings are listed in `spec['party_wall_removed']` with the block that covers them, and openings ABOVE the neighbour's roof are kept.
"""
import math

PARTY_GAP_MM = 300.0        # a neighbour closer than this to the wall counts as built against it


def _wall_span(w):
    (x0, y0), (x1, y1) = w["start_mm"][:2], w["end_mm"][:2]
    return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)


def _covering_block(w, blocks):
    x0, y0, x1, y1 = _wall_span(w)
    t = float(w.get("thickness_mm") or 200) / 2.0
    for b in blocks:
        bx0, by0, bx1, by1 = (float(v) for v in b["rect_mm"][:4])
        if x1 - x0 <= 50:                                   # wall runs along y: neighbour must sit on its x side
            gap = min(abs(bx0 - (x1 + t)), abs(bx1 - (x0 - t)), 0 if bx0 <= x1 + t and bx1 >= x0 - t else 1e9)
            if gap <= PARTY_GAP_MM and by0 < y1 and by1 > y0:
                return b
        elif y1 - y0 <= 50:                                 # wall runs along x
            gap = min(abs(by0 - (y1 + t)), abs(by1 - (y0 - t)), 0 if by0 <= y1 + t and by1 >= y0 - t else 1e9)
            if gap <= PARTY_GAP_MM and bx0 < x1 and bx1 > x0:
                return b
    return None


def drop_party_wall_openings(spec, blocks) -> list:
    blocks = [b for b in (blocks or []) if b.get("rect_mm") and float(b.get("height_mm") or 0) > 0]
    if not blocks:
        return []
    storeys = {s["id"]: s for s in spec.get("storeys") or []}
    walls = {w["id"]: w for w in spec.get("walls") or []}
    removed, keep = [], []
    for op in spec.get("openings") or []:
        w, s = walls.get(op.get("host_wall_id")), storeys.get(op.get("storey_id"))
        b = _covering_block(w, blocks) if (w and s and w.get("is_exterior") is not False) else None
        if b is not None:
            sill = float(s.get("elevation_mm") or 0) + float(op.get("sill_height_mm") or 0)
            if sill < float(b.get("z0_mm") or 0) + float(b["height_mm"]):
                removed.append({"id": op["id"], "host_wall_id": op["host_wall_id"], "neighbour": b.get("id") or b.get("name") or list(b["rect_mm"]), "sill_mm": sill,
                                "neighbour_top_mm": float(b.get("z0_mm") or 0) + float(b["height_mm"])})
                continue
        keep.append(op)
    if removed:
        spec["openings"] = keep
        spec.setdefault("party_wall_removed", []).extend(removed)
    return removed
