"""Four elevations (front, right, rear, left) and transverse sections, drawn from the same DesignSpec as the plans and the IFC.

One neutral scene per view (primitives in view-plane millimetres: u across, z up), then three writers: SVG, DXF (layers) and an A3 PDF sheet.
A consistency check ties the drawings to the model: every opening of the spec is either drawn on exactly one elevation or listed as interior,
and the counts are written next to the drawings. Nothing here invents geometry: a wall that is not axis-parallel is reported, not guessed.
Sections include structural beams, slabs and stairs both at the cutting plane and beyond it, plus roof structure (parapet/coping or pitched truss rafters).
"""
import json
import math
import os
import textwrap

FACE_TOL_MM = 600.0          # a wall counts as "on the face" when it is within this distance of the storey's outermost wall
LOW_WALL_RATIO = 0.6         # walls lower than this share of the storey height (yard walls) do not define the building face
NEAR_FACE_MM = 2500.0        # facade elements closer than this to a face are shown on it
AXIS_EPS_MM = 50.0           # a wall is axis-parallel when its offset on the other axis is below this

SIDES = ("front", "right", "rear", "left")
SIDE_TITLE = {"front": "MẶT ĐỨNG TRƯỚC (TRỤC 1)", "right": "MẶT ĐỨNG PHẢI", "rear": "MẶT ĐỨNG SAU", "left": "MẶT ĐỨNG TRÁI"}
FILE_STEM = {"front": "Truoc", "right": "Phai", "rear": "Sau", "left": "Trai"}
COLOR = {"wall": "#EFE6D5", "glass_f1": "#BAE6FD", "glass_up": "#93C5FD", "door": "#C9A27A", "roof": "#9A3412", "wood": "#C28A52", "green": "#15803D",
         "cut": "#111827", "slab": "#64748B", "ground": "#334155"}


def _fmt_elev(mm) -> str:
    mm = int(round(mm))
    return "±0.000" if mm == 0 else "%s%.3f" % ("+" if mm > 0 else "-", abs(mm) / 1000.0)


def _hex(v, d):
    v = str(v or "")
    return v if v.startswith("#") and len(v) in (4, 7) else d


# ------------------------------------------------------------------ geometry helpers
def _wall_dir(w):
    (x0, y0), (x1, y1) = w["start_mm"], w["end_mm"]
    L = math.hypot(x1 - x0, y1 - y0)
    return (x1 - x0) / L, (y1 - y0) / L, L


def _wall_axis(w):
    """'x' for a wall running along x (constant y), 'y' for along y, None for a skew wall."""
    (x0, y0), (x1, y1) = w["start_mm"], w["end_mm"]
    if abs(y1 - y0) <= AXIS_EPS_MM:
        return "x"
    if abs(x1 - x0) <= AXIS_EPS_MM:
        return "y"
    return None


def _wall_poly(w):
    dx, dy, L = _wall_dir(w)
    t = float(w.get("thickness_mm") or 200.0) / 2.0
    nx, ny = -dy * t, dx * t
    (x0, y0), (x1, y1) = w["start_mm"], w["end_mm"]
    return [(x0 + nx, y0 + ny), (x1 + nx, y1 + ny), (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)]


def _poly_interval(poly, axis, c):
    """u-range where the line `axis == c` runs inside the (convex) polygon, in the other coordinate; None when it misses."""
    ai = 1 if axis == "y" else 0
    bi = 1 - ai
    us = []
    n = len(poly)
    for i in range(n):
        p, q = poly[i], poly[(i + 1) % n]
        ap, aq = p[ai], q[ai]
        if abs(ap - c) < 1e-6 and abs(aq - c) < 1e-6:
            us += [p[bi], q[bi]]
        elif min(ap, aq) - 1e-6 <= c <= max(ap, aq) + 1e-6 and abs(aq - ap) > 1e-9:
            t = (c - ap) / (aq - ap)
            us.append(p[bi] + t * (q[bi] - p[bi]))
    if len(us) < 2:
        return None
    lo, hi = min(us), max(us)
    return (lo, hi) if hi - lo > 1.0 else None


def _storey_maps(spec):
    st = {s["id"]: s for s in (spec.get("storeys") or [])}
    top = max((s["elevation_mm"] + s["height_mm"] for s in st.values()), default=0)
    return st, top


def _storey_extent(spec, sid):
    """(minx, miny, maxx, maxy) of the storey's mass: its slabs, else its walls. None when the storey has neither."""
    pts = []
    for sl in spec.get("slabs") or []:
        if sl.get("storey_id") == sid:
            x, y, w, h = sl["rect_mm"]
            pts += [(x, y), (x + w, y + h)]
    if not pts:
        for w in spec.get("walls") or []:
            if w.get("storey_id") == sid:
                pts += [tuple(w["start_mm"]), tuple(w["end_mm"])]
    if not pts:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _face_coord(spec, sid, side, storeys):
    """Coordinate of the storey's outermost tall wall on `side` (None if the storey has no wall parallel to that face)."""
    want_axis = "x" if side in ("front", "rear") else "y"
    h_st = float((storeys.get(sid) or {}).get("height_mm") or 0)
    cs = []
    for w in spec.get("walls") or []:
        if w.get("storey_id") != sid or _wall_axis(w) != want_axis:
            continue
        if float(w.get("height_mm") or h_st) < LOW_WALL_RATIO * h_st:
            continue
        cs.append(w["start_mm"][1] if want_axis == "x" else w["start_mm"][0])
    if not cs:
        return None
    return min(cs) if side in ("front", "left") else max(cs)


def classify_openings(spec) -> dict:
    """{opening id: side | 'inside' | 'skew'}; an opening is on a face when its host wall is axis-parallel, tall, and within FACE_TOL_MM of the
    storey's outermost wall on that side. Interior openings are 'inside'."""
    storeys, _ = _storey_maps(spec)
    walls = {w["id"]: w for w in (spec.get("walls") or [])}
    faces = {(sid, s): _face_coord(spec, sid, s, storeys) for sid in storeys for s in SIDES}
    out = {}
    for op in spec.get("openings") or []:
        w = walls.get(op.get("host_wall_id"))
        if not w:
            out[op["id"]] = "skew"
            continue
        ax = _wall_axis(w)
        if ax is None:
            out[op["id"]] = "skew"
            continue
        coord = w["start_mm"][1] if ax == "x" else w["start_mm"][0]
        sides = ("front", "rear") if ax == "x" else ("left", "right")
        res = "inside"
        for s in sides:
            f = faces.get((w.get("storey_id"), s))
            if f is not None and abs(coord - f) <= FACE_TOL_MM and (w.get("is_exterior") is not False):
                res = s
                break
        out[op["id"]] = res
    return out


# ------------------------------------------------------------------ scenes
def _prim_poly(pts, layer, fill=None, stroke="#0F172A", w=12.0, pid=None, dash=False, closed=True):
    return {"t": "poly", "closed": closed, "pts": [(round(a, 1), round(b, 1)) for a, b in pts], "layer": layer, "fill": fill, "stroke": stroke, "w": w, "id": pid, "dash": dash}


def _prim_line(a, b, layer, stroke="#475569", w=8.0, dash=False):
    return {"t": "line", "a": (round(a[0], 1), round(a[1], 1)), "b": (round(b[0], 1), round(b[1], 1)), "layer": layer, "stroke": stroke, "w": w, "dash": dash}


def _prim_text(p, s, size=180.0, anchor="m", layer="A-TEXT", bold=False, fill="#0F172A"):
    return {"t": "text", "p": (round(p[0], 1), round(p[1], 1)), "s": s, "size": size, "anchor": anchor, "layer": layer, "bold": bold, "fill": fill}


def _bounds(prims):
    xs, zs = [], []
    for p in prims:
        if p["t"] == "poly":
            xs += [q[0] for q in p["pts"]]
            zs += [q[1] for q in p["pts"]]
        elif p["t"] == "line":
            xs += [p["a"][0], p["b"][0]]
            zs += [p["a"][1], p["b"][1]]
        elif p["t"] == "text":
            half = len(p["s"]) * p["size"] * 0.3
            xs += [p["p"][0] - half, p["p"][0] + half]
            zs += [p["p"][1] - p["size"], p["p"][1] + p["size"]]
    return (min(xs), min(zs), max(xs), max(zs)) if xs else (0, 0, 1, 1)


def _u_of(side):
    """Map a plan point (x, y) to the horizontal view coordinate for that face (viewer outside, looking at it)."""
    return {"front": lambda x, y: x, "rear": lambda x, y: -x, "right": lambda x, y: y, "left": lambda x, y: -y}[side]


def elevation_scene(spec, side, cls=None) -> dict:
    from .glazing import opening_bays
    storeys, top = _storey_maps(spec)
    pal = spec.get("palette") or {}
    uf = _u_of(side)
    cls = cls if cls is not None else classify_openings(spec)
    walls = {w["id"]: w for w in (spec.get("walls") or [])}
    ext = {sid: _storey_extent(spec, sid) for sid in storeys}
    allx = [e for e in ext.values() if e]
    if not allx:
        return {"title": SIDE_TITLE[side], "prims": [], "bounds": (0, 0, 1, 1), "drawn_openings": []}
    gminx, gminy = min(e[0] for e in allx), min(e[1] for e in allx)
    gmaxx, gmaxy = max(e[2] for e in allx), max(e[3] for e in allx)
    us = [uf(x, y) for x in (gminx, gmaxx) for y in (gminy, gmaxy)]
    u0 = min(us)
    prims = []
    wall_fill = _hex(pal.get("wall_hex"), COLOR["wall"])
    frame = _hex(pal.get("frame_hex"), "#1E293B")
    wood = _hex(pal.get("wood_hex"), COLOR["wood"])
    roof_c = _hex(pal.get("roof_hex"), COLOR["roof"])
    span = max(us) - u0
    prims.append(_prim_line((-1500, 0), (span + 1500, 0), "A-GRND", COLOR["ground"], 22.0))
    # mass of each storey
    for sid, s in sorted(storeys.items(), key=lambda kv: kv[1]["elevation_mm"]):
        e = ext[sid]
        if not e:
            continue
        a, b = uf(e[0], e[1]) - u0, uf(e[2], e[3]) - u0
        lo, hi = min(a, b), max(a, b)
        z0, z1 = s["elevation_mm"], s["elevation_mm"] + s["height_mm"]
        prims.append(_prim_poly([(lo, z0), (hi, z0), (hi, z1), (lo, z1)], "A-WALL", wall_fill, "#0F172A", 14.0))
        prims.append(_prim_line((lo, z0), (hi, z0), "A-GRID", "#94A3B8", 6.0, True))
    # openings that sit on this face
    drawn = []
    for op in spec.get("openings") or []:
        if cls.get(op["id"]) != side:
            continue
        w, s = walls.get(op["host_wall_id"]), storeys.get(op["storey_id"])
        if not w or not s:
            continue
        dx, dy, L = _wall_dir(w)
        p0 = w["start_mm"]
        oa, ob = float(op["offset_mm"]), float(op["offset_mm"]) + float(op["width_mm"])
        ua = uf(p0[0] + dx * oa, p0[1] + dy * oa) - u0
        ub = uf(p0[0] + dx * ob, p0[1] + dy * ob) - u0
        lo, hi = min(ua, ub), max(ua, ub)
        z0 = s["elevation_mm"] + float(op.get("sill_height_mm") or 0)
        z1 = z0 + float(op["height_mm"])
        door = op.get("kind") == "door"
        fill = COLOR["door"] if (door and "WOOD" in str(op.get("sku", "")).upper()) else (COLOR["glass_f1"] if s["elevation_mm"] == 0 else COLOR["glass_up"])   # only wooden leaves are drawn solid
        prims.append(_prim_poly([(lo, z0), (hi, z0), (hi, z1), (lo, z1)], "A-DOOR" if door else "A-WIND", fill, frame, 14.0, op["id"]))
        n = max(1, int(opening_bays(op)))
        for i in range(1, n):
            x = lo + (hi - lo) * i / n
            prims.append(_prim_line((x, z0), (x, z1), "A-WIND", frame, 8.0))
        if op.get("arch_top"):
            r = (hi - lo) / 2.0
            arc = [((lo + hi) / 2 + r * math.cos(math.radians(a)), z1 + 0.25 * r * math.sin(math.radians(a))) for a in range(0, 181, 15)]
            prims.append(_prim_poly(arc, "A-WIND", None, frame, 10.0))
        drawn.append(op["id"])
    # facade elements near this face (roof always)
    for fe in spec.get("facade_elements") or []:
        mn, mx = fe["bbox_min_mm"], fe["bbox_max_mm"]
        k = str(fe.get("kind") or "")
        if side in ("front", "rear"):
            d = (mn[1] - gminy) if side == "front" else (gmaxy - mx[1])
            ua, ub = uf(mn[0], 0) - u0, uf(mx[0], 0) - u0
        else:
            d = (mn[0] - gminx) if side == "left" else (gmaxx - mx[0])
            ua, ub = uf(0, mn[1]) - u0, uf(0, mx[1]) - u0
        if k != "pitched_roof" and d > NEAR_FACE_MM:
            continue
        lo, hi = min(ua, ub), max(ua, ub)
        z0, z1 = mn[2], mx[2]
        if k == "pitched_roof":
            pts = [(lo, z0), ((lo + hi) / 2, z1), (hi, z0)] if side in ("front", "rear") else [(lo, z0), (hi, z0), (hi, z1), (lo, z1)]
            prims.append(_prim_poly(pts, "A-ROOF", roof_c, "#0F172A", 14.0))
        elif "planter" in k or "hedge" in k:
            prims.append(_prim_poly([(lo, z0), (hi, z0), (hi, max(z1, z0 + 150)), (lo, max(z1, z0 + 150))], "A-FACADE", COLOR["green"], "#0F172A", 10.0))
        else:
            prims.append(_prim_poly([(lo, z0), (hi, z0), (hi, max(z1, z0 + 60)), (lo, max(z1, z0 + 60))], "A-FACADE", wood, "#0F172A", 10.0))
            t = str(fe.get("text") or "").strip()
            if t and side == "front":
                prims.append(_prim_text(((lo + hi) / 2, (z0 + z1) / 2 - 60), t, 200.0, "m", "A-FACADE", True, "#FFFFFF"))
    # railings parallel to this face and near it (balconies, terraces)
    r_axis = "x" if side in ("front", "rear") else "y"
    for rl in spec.get("railings") or []:
        s_r = storeys.get(rl.get("storey_id"))
        (ax, ay), (bx, by) = rl["start_mm"], rl["end_mm"]
        if not s_r or abs((by - ay) if r_axis == "x" else (bx - ax)) > AXIS_EPS_MM or abs((bx - ax) if r_axis == "x" else (by - ay)) < 250:
            continue
        coord = ay if r_axis == "x" else ax
        d = {"front": coord - gminy, "rear": gmaxy - coord, "left": coord - gminx, "right": gmaxx - coord}[side]
        if d > NEAR_FACE_MM:
            continue
        ua, ub = uf(ax, ay) - u0, uf(bx, by) - u0
        lo, hi = min(ua, ub), max(ua, ub)
        z0, z1 = s_r["elevation_mm"], s_r["elevation_mm"] + float(rl.get("height_mm") or 1100)
        iron = rl.get("style") == "iron_baluster"
        prims.append(_prim_poly([(lo, z0), (hi, z0), (hi, z1), (lo, z1)], "A-RAIL", None if iron else "#E0F2FE", "#0284C7" if not iron else "#1E293B", 8.0))
        if iron:
            for i in range(1, 14):
                x = lo + (hi - lo) * i / 14.0
                prims.append(_prim_line((x, z0), (x, z1), "A-RAIL", "#1E293B", 5.0))
    if not drawn:
        prims.append(_prim_text((span / 2, top / 2), "Không có lỗ mở trên mặt này (tường giáp ranh / tường kín)", 200.0, "m", "A-TEXT", False, "#64748B"))
    # levels (left) and overall dimension (right)
    for sid, s in sorted(storeys.items(), key=lambda kv: kv[1]["elevation_mm"]):
        z = s["elevation_mm"]
        prims.append(_prim_line((-900, z), (-150, z), "A-DIMS", "#475569", 8.0))
        prims.append(_prim_text((-980, z + 40), _fmt_elev(z), 170.0, "r", "A-DIMS"))
    prims.append(_prim_text((-980, top + 40), _fmt_elev(top), 170.0, "r", "A-DIMS"))
    prims.append(_prim_line((-900, top), (-150, top), "A-DIMS", "#475569", 8.0))
    prims.append(_prim_text((span + 1100, top / 2), "H = %.2f m" % (top / 1000.0), 190.0, "l", "A-DIMS"))
    # grid bubbles
    axes = ((spec.get("grids") or {}).get("x_axes") or []) if side in ("front", "rear") else ((spec.get("grids") or {}).get("y_axes") or [])
    for g in axes:
        c = float(g["coord_mm"])
        u = (uf(c, 0) if side in ("front", "rear") else uf(0, c)) - u0
        if -200 <= u <= span + 200:
            prims.append(_prim_line((u, -300), (u, -650), "A-GRID", "#94A3B8", 6.0, True))
            prims.append(_prim_text((u, -980), str(g["label"]), 200.0, "m", "A-GRID", True))
    prims.append(_prim_text((span / 2, -1700), SIDE_TITLE[side], 300.0, "m", "A-TITL", True))
    return {"title": SIDE_TITLE[side], "prims": prims, "bounds": _bounds(prims), "drawn_openings": drawn, "side": side}


BEYOND_FILL = "#F1F5F9"
BEYOND_STROKE = "#94A3B8"


def _beyond_prims(spec, storeys, y_cut, ops_by_wall):
    """What is seen past the plane (looking toward +y): walls across the view as thin outlined faces with their openings, walls along the view as
    edge lines, columns as thin outlines. Painted far-to-near so a nearer face hides a farther one. A wall the plane crosses is NOT here (it is cut)."""
    items = []                                                    # (distance past the plane, [prims])
    for w in spec.get("walls") or []:
        s = storeys.get(w.get("storey_id"))
        if not s or _poly_interval(_wall_poly(w), "y", y_cut):
            continue
        poly = _wall_poly(w)
        ys = [p[1] for p in poly]
        if min(ys) <= y_cut:
            continue
        z0, wh = s["elevation_mm"], float(w.get("height_mm") or s["height_mm"])
        dx, dy, L = _wall_dir(w)
        xs = [p[0] for p in poly]
        near = min(ys) - y_cut
        if abs(dy) <= 1e-6:                                       # runs along x: a face across the view
            x0, x1 = min(xs), max(xs)
            ps = [_prim_poly([(x0, z0), (x1, z0), (x1, z0 + wh), (x0, z0 + wh)], "A-BEYOND", BEYOND_FILL, BEYOND_STROKE, 4.0)]
            p0 = w["start_mm"]
            for op in ops_by_wall.get(w["id"], []):
                a, b = float(op["offset_mm"]), float(op["offset_mm"]) + float(op["width_mm"])
                ua, ub = sorted([p0[0] + a * dx, p0[0] + b * dx])
                zs = z0 + float(op.get("sill_height_mm") or 0)
                ze = zs + float(op["height_mm"])
                ps.append(_prim_poly([(ua, zs), (ub, zs), (ub, ze), (ua, ze)], "A-BEYOND", "#DBEAFE" if op.get("kind") == "window" or "GLASS" in str(op.get("sku", "")).upper() else "#E7D8C4", BEYOND_STROKE, 4.0))
            items.append((near, ps))
        elif abs(dx) <= 1e-6:                                     # runs along y: only its edge is visible
            xm = (min(xs) + max(xs)) / 2.0
            items.append((near + 1.0, [_prim_line((xm, z0), (xm, z0 + wh), "A-BEYOND", BEYOND_STROKE, 4.0)]))
    for col in spec.get("columns") or []:
        s = storeys.get(col.get("storey_id"))
        if not s:
            continue
        cx, cy = col["center_mm"]
        sx, sy = col["size_mm"]
        if cy - sy / 2.0 > y_cut:
            z0, h = s["elevation_mm"], s["height_mm"]
            items.append((cy - y_cut, [_prim_poly([(cx - sx / 2, z0), (cx + sx / 2, z0), (cx + sx / 2, z0 + h), (cx - sx / 2, z0 + h)], "A-BEYOND", "#E2E8F0", BEYOND_STROKE, 4.0)]))
    for sl in spec.get("slabs") or []:
        s = storeys.get(sl.get("storey_id"))
        if not s:
            continue
        sx, sy, sw, sh = sl["rect_mm"]
        if sy > y_cut:
            z0 = s["elevation_mm"]
            t = float(sl.get("thickness_mm") or 120.0)
            items.append((sy - y_cut, [_prim_poly([(sx, z0 - t), (sx + sw, z0 - t), (sx + sw, z0), (sx, z0)], "A-BEYOND", BEYOND_FILL, BEYOND_STROKE, 4.0)]))
    for bm in spec.get("beams") or []:
        s = storeys.get(bm.get("storey_id"))
        if not s:
            continue
        (bx0, by0), (bx1, by1) = bm["start_mm"], bm["end_mm"]
        bw, bd = bm["size_mm"]
        if min(by0, by1) - bw * 0.5 > y_cut:
            z_top = s["elevation_mm"] + s["height_mm"]
            xa, xb = (bx0 - bw / 2.0, bx0 + bw / 2.0) if abs(bx1 - bx0) <= AXIS_EPS_MM else (min(bx0, bx1), max(bx0, bx1))
            items.append((min(by0, by1) - y_cut, [_prim_poly([(xa, z_top - bd), (xb, z_top - bd), (xb, z_top), (xa, z_top)], "A-BEYOND", "#E2E8F0", BEYOND_STROKE, 4.0)]))
    for st in spec.get("stairs") or []:
        s = storeys.get(st.get("storey_id"))
        if not s:
            continue
        sx, sy, sw, sh = st["rect_mm"]
        if sy > y_cut:
            z0, h = s["elevation_mm"], s["height_mm"]
            n = int(st.get("num_risers") or 0)
            rise = float(st.get("total_rise_mm") or h)
            if n >= 2:
                half = max(1, n // 2)
                rh = rise / n
                run = sw / half
                pts = [(sx, z0)]
                zc, xc = z0, sx
                for _i in range(half):
                    zc += rh
                    pts += [(xc, zc), (xc + run, zc)]
                    xc += run
                for _i in range(n - half):
                    zc += rh
                    pts += [(xc, zc), (xc - run, zc)]
                    xc -= run
                ps = [
                    _prim_poly(pts, "A-BEYOND", None, BEYOND_STROKE, 4.5, closed=False),
                    _prim_line((sx, z0 + 950.0), (sx + sw, z0 + rise * 0.5 + 950.0), "A-BEYOND", BEYOND_STROKE, 3.5, dash=True),
                    _prim_text((sx + sw * 0.5, z0 + rise + 140.0), f"Thang {n} bậc", 110.0, "m", "A-BEYOND", False, BEYOND_STROKE),
                ]
                items.append((sy - y_cut, ps))
    items.sort(key=lambda it: -it[0])
    return [p for _d, ps in items for p in ps]


def section_scene(spec, y_cut, label, note="") -> dict:
    """Transverse section: plane y = y_cut, looking toward +y, u = x. Cut elements are filled; what lies beyond the plane is drawn thin and light behind them (walls, openings, columns)."""
    storeys, top = _storey_maps(spec)
    walls = spec.get("walls") or []
    prims = []
    ext = [e for e in (_storey_extent(spec, sid) for sid in storeys) if e]
    if not ext:
        return {"title": "MẶT CẮT " + label, "prims": [], "bounds": (0, 0, 1, 1)}
    gminx, gmaxx = min(e[0] for e in ext), max(e[2] for e in ext)
    prims.append(_prim_line((gminx - 1500, 0), (gmaxx + 1500, 0), "A-GRND", COLOR["ground"], 22.0))
    cut = COLOR["cut"]
    ops_by_wall = {}
    for op in spec.get("openings") or []:
        ops_by_wall.setdefault(op.get("host_wall_id"), []).append(op)
    prims.extend(_beyond_prims(spec, storeys, y_cut, ops_by_wall))
    for sid, s in sorted(storeys.items(), key=lambda kv: kv[1]["elevation_mm"]):
        z0, h = s["elevation_mm"], s["height_mm"]
        for sl in spec.get("slabs") or []:
            if sl.get("storey_id") != sid:
                continue
            x, y, w, hh = sl["rect_mm"]
            if y - 1 <= y_cut <= y + hh + 1:
                t = float(sl.get("thickness_mm") or 120)
                prims.append(_prim_poly([(x, z0 - t), (x + w, z0 - t), (x + w, z0), (x, z0)], "A-SLAB-CUT", cut, cut, 6.0))
        for w in walls:
            if w.get("storey_id") != sid:
                continue
            iv = _poly_interval(_wall_poly(w), "y", y_cut)
            if not iv:
                continue
            wh = float(w.get("height_mm") or h)
            gaps = []
            dx, dy, L = _wall_dir(w)
            p0 = w["start_mm"]
            for op in ops_by_wall.get(w["id"], []):
                a, b = float(op["offset_mm"]), float(op["offset_mm"]) + float(op["width_mm"])
                if abs(dx) > 1e-6:
                    ua, ub = sorted([p0[0] + (a * dx) + ((y_cut - p0[1]) * 0), p0[0] + (b * dx)])
                    if abs(dy) > 1e-6:
                        continue
                    lo, hi = max(ua, iv[0]), min(ub, iv[1])
                    if hi - lo > 1.0:
                        gaps.append((lo, hi, op))
                else:
                    sc = (y_cut - p0[1]) * dy
                    if a <= sc <= b:
                        gaps.append((iv[0], iv[1], op))
            gaps.sort(key=lambda g: g[0])
            edges = [iv[0]] + [v for g in gaps for v in (g[0], g[1])] + [iv[1]]
            segs = list(zip(edges[0::2], edges[1::2]))
            for lo, hi in segs:
                if hi - lo > 1.0:
                    prims.append(_prim_poly([(lo, z0), (hi, z0), (hi, z0 + wh), (lo, z0 + wh)], "A-WALL-CUT", cut, cut, 6.0))
            for lo, hi, op in gaps:
                zs = z0 + float(op.get("sill_height_mm") or 0)
                ze = zs + float(op["height_mm"])
                prims.append(_prim_poly([(lo, z0), (hi, z0), (hi, zs), (lo, zs)], "A-WALL-CUT", cut, cut, 6.0)) if zs - z0 > 1 else None
                prims.append(_prim_poly([(lo, ze), (hi, ze), (hi, z0 + wh), (lo, z0 + wh)], "A-WALL-CUT", cut, cut, 6.0)) if z0 + wh - ze > 1 else None
                prims.append(_prim_poly([(lo, zs), (hi, zs), (hi, ze), (lo, ze)], "A-WIND", "#BAE6FD", "#1E293B", 8.0))
        for col in spec.get("columns") or []:
            if col.get("storey_id") != sid:
                continue
            cx, cy = col["center_mm"]
            sx, sy = col["size_mm"]
            if abs(cy - y_cut) <= sy / 2.0:
                prims.append(_prim_poly([(cx - sx / 2, z0), (cx + sx / 2, z0), (cx + sx / 2, z0 + h), (cx - sx / 2, z0 + h)], "A-COLS", "#9CA3AF", cut, 8.0))
        for bm in spec.get("beams") or []:
            if bm.get("storey_id") != sid:
                continue
            (bx0, by0), (bx1, by1) = bm["start_mm"], bm["end_mm"]
            bw, bd = bm["size_mm"]
            if abs(bx1 - bx0) <= AXIS_EPS_MM and min(by0, by1) <= y_cut <= max(by0, by1):       # runs along y: cut across
                prims.append(_prim_poly([(bx0 - bw / 2, z0 + h - bd), (bx0 + bw / 2, z0 + h - bd), (bx0 + bw / 2, z0 + h), (bx0 - bw / 2, z0 + h)], "A-BEAM", "#6B7280", cut, 8.0))
            elif abs(by1 - by0) <= AXIS_EPS_MM and abs(by0 - y_cut) <= bw / 2.0:                 # runs along x in the plane
                prims.append(_prim_poly([(min(bx0, bx1), z0 + h - bd), (max(bx0, bx1), z0 + h - bd), (max(bx0, bx1), z0 + h), (min(bx0, bx1), z0 + h)], "A-BEAM", "#6B7280", cut, 8.0))
        for sp in spec.get("spaces") or []:
            if sp.get("storey_id") != sid or sp.get("kind") in ("void", "wc", "corridor", "stair_hall", "courtyard", "balcony"):
                continue
            x, y, w, hh = sp["rect_mm"]
            if y <= y_cut <= y + hh:
                prims.append(_prim_text((x + w / 2, z0 + h * 0.42), str(sp.get("name") or sp["id"])[:34], 150.0, "m", "A-TEXT", False, "#475569"))
        for st in spec.get("stairs") or []:
            if st.get("storey_id") != sid:
                continue
            x, y, w, hh = st["rect_mm"]
            if not (y <= y_cut <= y + hh):
                continue
            n = int(st.get("num_risers") or 0)
            rise = float(st.get("total_rise_mm") or h)
            if n < 2:
                continue
            half = n // 2
            rh = rise / n
            run = w / max(1, half)
            pts = [(x, z0)]
            zc, xc = z0, x
            for i in range(half):                      # first flight goes right and up, second comes back (u-turn layout, schematic)
                zc += rh
                pts += [(xc, zc), (xc + run, zc)]
                xc += run
            for i in range(n - half):
                zc += rh
                pts += [(xc, zc), (xc - run, zc)]
                xc -= run
            prims.append(_prim_poly(pts, "A-STRS", None, "#B45309", 9.0, closed=False))
            # Waist soffit & handrail + stair specification callout
            prims.append(_prim_line((x + 120.0, z0), (x + w, z0 + rise * 0.5 - 140.0), "A-STRS", "#78350F", 6.0))
            prims.append(_prim_line((x, z0 + 950.0), (x + w, z0 + rise * 0.5 + 950.0), "A-RAIL", "#0284C7", 6.0))
            prims.append(_prim_line((x + w, z0 + rise * 0.5 + 950.0), (x, z0 + rise + 950.0), "A-RAIL", "#0284C7", 6.0))
            b_tread = float(st.get("tread_depth_mm") or run)
            prims.append(_prim_text((x + w / 2, z0 + rise + 180), f"Thang {n} bậc · h={rh:.0f} × b={b_tread:.0f}mm", 130.0, "m", "A-STRS", False, "#B45309"))
    # roof slab, waterproofing screed, parapets/coping or pitched roof structure over the top storey
    pitched = [fe for fe in (spec.get("facade_elements") or []) if fe.get("kind") == "pitched_roof"]
    if pitched:
        for fe in pitched:
            mn, mx = fe["bbox_min_mm"], fe["bbox_max_mm"]
            rx0, rx1 = float(mn[0]), float(mx[0])
            rz0, rz1 = float(mn[2]), max(float(mx[2]), float(top) + 1200.0)
            rmid = (rx0 + rx1) * 0.5
            prims.append(_prim_poly([(rx0, rz0), (rmid, rz1), (rx1, rz0)], "A-ROOF", None, "#9A3412", 12.0))
            prims.append(_prim_line((rx0 + 400.0, rz0), (rx1 - 400.0, rz0), "A-ROOF", "#7C2D12", 8.0))
            prims.append(_prim_line((rmid, rz0), (rmid, rz1), "A-ROOF", "#7C2D12", 8.0))
    for sid, s in storeys.items():
        if s["elevation_mm"] + s["height_mm"] == top:
            e = _storey_extent(spec, sid)
            if e and e[1] - 1 <= y_cut <= e[3] + 1:
                prims.append(_prim_poly([(e[0], top - 140), (e[2], top - 140), (e[2], top), (e[0], top)], "A-SLAB-CUT", cut, cut, 6.0))
                prims.append(_prim_poly([(e[0] + 200, top), (e[2] - 200, top), (e[2] - 200, top + 60), (e[0] + 200, top + 60)], "A-ROOF", "#CBD5E1", "#475569", 5.0))
                if not pitched:
                    # Left and right roof parapets with stone/RC coping caps
                    for px0, px1 in ((e[0], e[0] + 200.0), (e[2] - 200.0, e[2])):
                        prims.append(_prim_poly([(px0, top), (px1, top), (px1, top + 900.0), (px0, top + 900.0)], "A-ROOF", "#9CA3AF", cut, 7.0))
                        prims.append(_prim_poly([(px0 - 25.0, top + 900.0), (px1 + 25.0, top + 900.0), (px1 + 25.0, top + 980.0), (px0 - 25.0, top + 980.0)], "A-ROOF", "#475569", cut, 6.0))
    x_left = gminx - 900
    for sid, s in sorted(storeys.items(), key=lambda kv: kv[1]["elevation_mm"]):
        prims.append(_prim_line((x_left, s["elevation_mm"]), (x_left + 750, s["elevation_mm"]), "A-DIMS", "#475569", 8.0))
        prims.append(_prim_text((x_left - 80, s["elevation_mm"] + 40), _fmt_elev(s["elevation_mm"]), 170.0, "r", "A-DIMS"))
    prims.append(_prim_line((x_left, top), (x_left + 750, top), "A-DIMS", "#475569", 8.0))
    prims.append(_prim_text((x_left - 80, top + 40), _fmt_elev(top), 170.0, "r", "A-DIMS"))
    for g in ((spec.get("grids") or {}).get("x_axes") or []):
        u = float(g["coord_mm"])
        prims.append(_prim_line((u, -300), (u, -650), "A-GRID", "#94A3B8", 6.0, True))
        prims.append(_prim_text((u, -980), str(g["label"]), 200.0, "m", "A-GRID", True))
    title = "MẶT CẮT %s (cắt tại y = %.2f m, nhìn về phía sau)" % (label, y_cut / 1000.0)
    prims.append(_prim_text(((gminx + gmaxx) / 2, -1700), title, 280.0, "m", "A-TITL", True))
    if note:
        prims.append(_prim_text(((gminx + gmaxx) / 2, -2100), note, 170.0, "m", "A-TEXT", False, "#475569"))
    return {"title": title, "prims": prims, "bounds": _bounds(prims), "label": label, "y_cut_mm": y_cut}


def section_planes(spec) -> list:
    """[(label, y_mm, note)]: B-B through the stair, C-C through the largest habitable space (never the same line twice)."""
    out = []
    ys = set()
    for st in spec.get("stairs") or []:
        x, y, w, h = st["rect_mm"]
        out.append(("B-B", y + h / 2.0, "qua cầu thang"))
        ys.add(round(y + h / 2.0, -2))
        break
    best = None
    for sp in spec.get("spaces") or []:
        if sp.get("kind") in ("void", "wc", "corridor", "stair_hall", "courtyard", "balcony"):
            continue
        x, y, w, h = sp["rect_mm"]
        if best is None or w * h > best[0]:
            best = (w * h, y + h / 2.0, sp.get("name") or sp["id"])
    if best and round(best[1], -2) not in ys:
        out.append(("C-C" if out else "B-B", best[1], "qua " + str(best[2])))
    return out


# ------------------------------------------------------------------ consistency
def check_drawings(spec, scenes=None) -> dict:
    """Ties the elevations to the model: each opening is on one face, or interior, or skew (not drawn, reported)."""
    cls = classify_openings(spec)
    scenes = scenes or {s: elevation_scene(spec, s, cls) for s in SIDES}
    drawn = [i for s in SIDES for i in scenes[s]["drawn_openings"]]
    ext_ids = [i for i, v in cls.items() if v in SIDES]
    dup = sorted({i for i in drawn if drawn.count(i) > 1})
    missing = sorted(set(ext_ids) - set(drawn))
    per = {s: sum(1 for v in cls.values() if v == s) for s in SIDES}
    ok = not dup and not missing
    return {"status": "khop" if ok else "lech", "openings_total": len(cls), "per_side": per, "inside": sum(1 for v in cls.values() if v == "inside"),
            "skew_not_drawn": sorted(i for i, v in cls.items() if v == "skew"), "drawn_twice": dup, "exterior_not_drawn": missing}


# ------------------------------------------------------------------ writers
def to_svg(scene, width_px=1400) -> str:
    x0, z0, x1, z1 = scene["bounds"]
    pad = 500.0
    W, H = (x1 - x0) + 2 * pad, (z1 - z0) + 2 * pad

    def X(u):
        return u - x0 + pad

    def Y(z):
        return z1 - z + pad

    esc = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %.0f %.0f" width="%d" height="%d" font-family="\'Noto Sans\',\'DejaVu Sans\',Arial,sans-serif">'
           % (W, H, width_px, int(width_px * H / W)), '<rect width="100%" height="100%" fill="#fff"/>']
    for p in scene["prims"]:
        if p["t"] == "poly":
            pts = " ".join("%.1f,%.1f" % (X(a), Y(b)) for a, b in p["pts"])
            out.append('<%s points="%s" fill="%s" stroke="%s" stroke-width="%.1f"%s/>' % ("polygon" if p.get("closed", True) else "polyline", pts, p["fill"] or "none", p["stroke"], p["w"], ' data-id="%s"' % esc(p["id"]) if p.get("id") else ""))
        elif p["t"] == "line":
            out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="%.1f"%s/>' % (X(p["a"][0]), Y(p["a"][1]), X(p["b"][0]), Y(p["b"][1]), p["stroke"], p["w"], ' stroke-dasharray="40 30"' if p["dash"] else ""))
        else:
            anc = {"m": "middle", "l": "start", "r": "end"}[p["anchor"]]
            out.append('<text x="%.1f" y="%.1f" font-size="%.0f" text-anchor="%s" fill="%s"%s>%s</text>' % (X(p["p"][0]), Y(p["p"][1]), p["size"], anc, p["fill"], ' font-weight="700"' if p["bold"] else "", esc(p["s"])))
    return "\n".join(out) + "\n</svg>\n"


def to_dxf(scenes, path, gap=6000.0) -> str:
    import ezdxf
    doc = ezdxf.new("R2010", setup=True)
    doc.encoding = "utf-8"
    layers = {}
    for sc in scenes:
        for p in sc["prims"]:
            layers.setdefault(p["layer"], 7)
    pal = {"A-WALL": 7, "A-WALL-CUT": 7, "A-SLAB-CUT": 7, "A-BEYOND": 9, "A-WIND": 5, "A-DOOR": 30, "A-ROOF": 1, "A-FACADE": 40, "A-GRID": 8, "A-DIMS": 3, "A-TEXT": 7, "A-TITL": 7, "A-GRND": 8, "A-COLS": 8, "A-BEAM": 8, "A-STRS": 30, "A-RAIL": 4}
    for name in layers:
        doc.layers.add(name=name, color=pal.get(name, 7))
    msp = doc.modelspace()
    ox = 0.0
    for sc in scenes:
        x0, z0, x1, z1 = sc["bounds"]
        dx = ox - x0
        for p in sc["prims"]:
            at = {"layer": p["layer"]}
            if p["t"] == "poly":
                msp.add_lwpolyline([(a + dx, b) for a, b in p["pts"]], close=p.get("closed", True), dxfattribs=at)
            elif p["t"] == "line":
                msp.add_line((p["a"][0] + dx, p["a"][1]), (p["b"][0] + dx, p["b"][1]), dxfattribs=at)
            else:
                t = msp.add_text(p["s"], dxfattribs=dict(at, height=p["size"]))
                t.set_placement((p["p"][0] + dx, p["p"][1]), align={"m": ezdxf.enums.TextEntityAlignment.MIDDLE_CENTER, "l": ezdxf.enums.TextEntityAlignment.LEFT, "r": ezdxf.enums.TextEntityAlignment.RIGHT}[p["anchor"]])
        ox += (x1 - x0) + gap
    doc.saveas(path)
    return path


def to_pdf(scenes, path, title, code, spec, cols=2, note="") -> str:
    from reportlab.lib import colors
    from reportlab.pdfgen import canvas
    from .drawings_2d import _register_pdf_fonts
    f_reg, f_bld = _register_pdf_fonts()
    pw, ph = 1190.55, 841.89
    c = canvas.Canvas(path, pagesize=(pw, ph))
    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.6)
    c.rect(24, 24, pw - 48, ph - 48)
    tb = 200.0
    c.line(pw - 24 - tb, 24, pw - 24 - tb, ph - 24)
    rows = math.ceil(len(scenes) / cols)
    ax0, ay0, ax1, ay1 = 36, 36, pw - 24 - tb - 12, ph - 36
    cw, ch = (ax1 - ax0) / cols, (ay1 - ay0) / rows
    # one common scale for the sheet: the smallest standard denominator at which every view fits its cell
    need = max(max((s["bounds"][2] - s["bounds"][0]) / (cw - 20), (s["bounds"][3] - s["bounds"][1]) / (ch - 20)) for s in scenes) * 2.8346   # model mm per point -> scale denominator
    den = next((d for d in (50, 75, 100, 125, 150, 200, 250, 300, 400, 500, 750, 1000) if d >= need), 1000)
    k = 2.8346 / den                                  # points per model mm
    for i, sc in enumerate(scenes):
        col, row = i % cols, i // cols
        cx0 = ax0 + col * cw
        cy0 = ay1 - (row + 1) * ch
        x0, z0, x1, z1 = sc["bounds"]
        offx = cx0 + (cw - (x1 - x0) * k) / 2.0 - x0 * k
        offy = cy0 + (ch - (z1 - z0) * k) / 2.0 - z0 * k
        for p in sc["prims"]:
            if p["t"] == "poly":
                pth = c.beginPath()
                for j, (a, b) in enumerate(p["pts"]):
                    (pth.moveTo if j == 0 else pth.lineTo)(offx + a * k, offy + b * k)
                if p.get("closed", True):
                    pth.close()
                c.setLineWidth(max(0.25, p["w"] * k))
                c.setStrokeColor(colors.HexColor(p["stroke"]))
                if p["fill"]:
                    c.setFillColor(colors.HexColor(p["fill"]))
                c.drawPath(pth, fill=1 if p["fill"] else 0, stroke=1)
            elif p["t"] == "line":
                c.setLineWidth(max(0.2, p["w"] * k))
                c.setStrokeColor(colors.HexColor(p["stroke"]))
                c.setDash(*((3, 2) if p["dash"] else ()))
                c.line(offx + p["a"][0] * k, offy + p["a"][1] * k, offx + p["b"][0] * k, offy + p["b"][1] * k)
                c.setDash()
            else:
                c.setFillColor(colors.HexColor(p["fill"]))
                c.setFont(f_bld if p["bold"] else f_reg, max(4.0, p["size"] * k))
                fn = {"m": c.drawCentredString, "l": c.drawString, "r": c.drawRightString}[p["anchor"]]
                fn(offx + p["p"][0] * k, offy + p["p"][1] * k, p["s"])
    tx = pw - 24 - tb + 8
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 11)
    c.drawString(tx, ph - 52, code)
    c.setFont(f_bld, 9)
    for j, line in enumerate(title.split("\n")):
        c.drawString(tx, ph - 70 - j * 12, line)
    c.setFont(f_reg, 7.5)
    info = [str(spec.get("name") or spec.get("project_id") or ""), "Tỷ lệ 1:%d (mọi hình trên tờ)" % den, "Đơn vị: mm; cao độ: m", "BẢN NHÁP — chưa ký, chưa thẩm tra", "Sinh từ cùng DesignSpec với mặt bằng và IFC"] + (textwrap.wrap(note, 44) if note else [])
    for j, line in enumerate(info):
        c.drawString(tx, ph - 110 - j * 11, line[:44])
    c.showPage()
    c.save()
    return path


IFC_POS_TOL_MM = 50.0
IFC_SIZE_TOL_MM = 1.0


def check_ifc_openings(spec, ifc_path) -> dict:
    """Compare every door/window of the spec with the IFC that was built from it: present, same size, same storey, same position.
    Position = the element's local origin, expected at the wall start + offset along the wall (either end of the leaf accepted: the IFC
    origin follows the wall direction) at storey elevation + sill. Reads the IFC; never writes it. Needs ifcopenshell (status 'khong_kiem' without)."""
    out = {"status": "khong_kiem", "reason": None, "pos_tol_mm": IFC_POS_TOL_MM}
    try:
        import ifcopenshell
        import ifcopenshell.util.placement as PL
    except ImportError:
        out["reason"] = "thiếu ifcopenshell"
        return out
    if not ifc_path or not os.path.isfile(ifc_path):
        out["reason"] = "không có tệp IFC"
        return out
    f = ifcopenshell.open(ifc_path)
    ifc = {}
    for cls in ("IfcDoor", "IfcWindow"):
        for e in f.by_type(cls):
            st = [r.RelatingStructure.Name for r in (e.ContainedInStructure or [])]
            m = PL.get_local_placement(e.ObjectPlacement)
            ifc[e.Name] = {"cls": cls, "w": e.OverallWidth, "h": e.OverallHeight, "xyz": (float(m[0][3]), float(m[1][3]), float(m[2][3])), "storey": st[0] if st else None}
    storeys, _top = _storey_maps(spec)
    walls = {w["id"]: w for w in spec.get("walls") or []}
    problems, matched = [], 0
    for op in spec.get("openings") or []:
        oid = op["id"]
        e = ifc.pop(oid, None)
        if e is None:
            problems.append({"id": oid, "problem": "không có trong IFC"})
            continue
        w = walls.get(op.get("host_wall_id"))
        s = storeys.get(op.get("storey_id"))
        bad = []
        if abs((e["w"] or 0) - float(op["width_mm"])) > IFC_SIZE_TOL_MM or abs((e["h"] or 0) - float(op["height_mm"])) > IFC_SIZE_TOL_MM:
            bad.append("kích thước IFC %sx%s ≠ spec %sx%s" % (e["w"], e["h"], op["width_mm"], op["height_mm"]))
        if s is not None and e["storey"] != s.get("name"):
            bad.append("tầng IFC '%s' ≠ spec '%s'" % (e["storey"], s.get("name")))
        if w is not None and s is not None:
            dx, dy, _L = _wall_dir(w)
            p0 = w["start_mm"]
            z = float(s["elevation_mm"]) + float(op.get("sill_height_mm") or 0)
            best = min(math.hypot(e["xyz"][0] - (p0[0] + dx * a), e["xyz"][1] - (p0[1] + dy * a)) for a in (float(op["offset_mm"]), float(op["offset_mm"]) + float(op["width_mm"])))
            if best > IFC_POS_TOL_MM or abs(e["xyz"][2] - z) > IFC_POS_TOL_MM:
                bad.append("vị trí IFC lệch %.0f mm (mặt bằng) / %.0f mm (cao độ) so với spec" % (best, abs(e["xyz"][2] - z)))
        if bad:
            problems.append({"id": oid, "problem": "; ".join(bad)})
        else:
            matched += 1
    for oid in sorted(ifc):
        problems.append({"id": oid, "problem": "có trong IFC nhưng không có trong spec"})
    out.update({"status": "khop" if not problems else "lech", "matched": matched, "problems": problems, "spec_openings": len(spec.get("openings") or [])})
    return out


def generate_elevation_section_set(spec, out_dir, ifc_path=None) -> dict:
    """Write SVG per view, one DXF per group, an A3 PDF per group, and drawings/elevation_check.json. Returns the file list and the check."""
    os.makedirs(out_dir, exist_ok=True)
    files, skipped = [], []
    cls = classify_openings(spec)
    el = {s: elevation_scene(spec, s, cls) for s in SIDES}
    chk = check_drawings(spec, el)
    secs = [section_scene(spec, y, lab, note) for lab, y, note in section_planes(spec)]
    for i, s in enumerate(SIDES, 1):
        p = os.path.join(out_dir, "MD%02d_Mat_Dung_%s.svg" % (i, FILE_STEM[s]))
        open(p, "w", encoding="utf-8").write(to_svg(el[s]))
        files.append(p)
    for sc in secs:
        p = os.path.join(out_dir, "MC%02d_Mat_Cat_%s.svg" % (1 if sc["label"] == "B-B" else 2, sc["label"].replace("-", "")))
        open(p, "w", encoding="utf-8").write(to_svg(sc))
        files.append(p)
    groups = [("A03_Bon_Mat_Dung", "KT05_Mat_Dung_4_Huong", "KT-05", "MẶT ĐỨNG 4 HƯỚNG\n(trước, phải, sau, trái)", [el[s] for s in SIDES], "Mở: %d cửa; trong nhà: %d" % (chk["openings_total"] - chk["inside"], chk["inside"])),
              ("A04_Mat_Cat_Ngang", "KT06_Mat_Cat_Ngang", "KT-06", "MẶT CẮT NGANG\n" + ", ".join(s["label"] for s in secs), secs, "Nét mảnh nhạt = tường, cửa, cột nhìn thấy phía sau mặt cắt (không có dầm, mái, chi tiết thang)")]
    for dxf, pdf, code, title, scenes, note in groups:
        if not scenes:
            continue
        try:
            files.append(to_dxf(scenes, os.path.join(out_dir, dxf + ".dxf")))
        except ImportError:
            skipped.append(dxf + ".dxf (thiếu ezdxf)")
        try:
            files.append(to_pdf(scenes, os.path.join(out_dir, pdf + ".pdf"), title, code, spec, 2, note))
        except ImportError:
            skipped.append(pdf + ".pdf (thiếu reportlab)")
    chk["sections"] = [{"label": s["label"], "y_cut_mm": s["y_cut_mm"]} for s in secs]
    chk["not_drawn"] = ["dầm, sàn, cầu thang nhìn thấy phía sau mặt cắt", "kết cấu mái", "chi tiết cầu thang (chỉ có sơ đồ)", "cửa trên tường chéo"]
    chk["skipped_formats"] = skipped
    if ifc_path:
        chk["ifc"] = check_ifc_openings(spec, ifc_path)
    with open(os.path.join(out_dir, "elevation_check.json"), "w", encoding="utf-8") as f:
        json.dump(chk, f, ensure_ascii=False, indent=1)
    return {"files": files, "check": chk}
