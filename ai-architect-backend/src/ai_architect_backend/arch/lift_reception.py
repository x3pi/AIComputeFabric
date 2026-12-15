"""Optional provisions the planner did not place by itself: a passenger lift stacked through the stair hall, and a lobby reception desk.

Both are SEARCHES for free space, not guesses: a candidate position is accepted only if the body (plus its shaft-wall allowance and, for the
lift, its landing clearance) lies inside the hall on EVERY served storey and overlaps no stair, atrium void or existing fixture. When nothing
fits, the spec records why (`lift_provision.status = khong_vua`, with the free and the needed width) and nothing is added: no lift is faked.
Whether a lift is REQUIRED is not decided here (that is a regulation threshold the fire/lead engineer supplies); the caller asks for it.
"""
import math

from .spec_schema import deterministic_ifc_guid

STEP_MM = 50                          # search grid
SHAFT_WALL_ALLOWANCE_MM = 150         # clear gap to neighbouring stair/void/hall wall for the shaft wall
RECEPTION_WALL_GAP_MM = 100
ROT_FRONT = {0: (0, 1), 90: (-1, 0), 180: (0, -1), 270: (1, 0)}      # direction the front (clearance side) faces for rot_deg


def _catalog():
    from .lib_store import load_catalog
    try:
        return load_catalog()
    except Exception:  # noqa: BLE001
        return {}


def _item(sku):
    cat = _catalog()
    items = cat.get("items") if isinstance(cat, dict) and "items" in cat else cat
    return (items or {}).get(sku) or {}


def _ov(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _inside(r, h):
    return r[0] >= h[0] and r[1] >= h[1] and r[0] + r[2] <= h[0] + h[2] and r[1] + r[3] <= h[1] + h[3]


def _grow(r, g):
    return [r[0] - g, r[1] - g, r[2] + 2 * g, r[3] + 2 * g]


def _box(cx, cy, w, d):
    return [cx - w / 2.0, cy - d / 2.0, w, d]


def _clear_rect(cx, cy, w, d, rot, clear):
    fx, fy = ROT_FRONT[rot]
    if fy:
        return [cx - w / 2.0, cy + (d / 2.0 if fy > 0 else -d / 2.0 - clear), w, clear]
    return [cx + (w / 2.0 if fx > 0 else -w / 2.0 - clear), cy - d / 2.0, clear, d]


def _dims(w, d, rot):
    return (d, w) if rot in (90, 270) else (w, d)


def _elev(spec, sid):
    """Storey elevation; falls back to the running sum of storey heights when the key is not filled in yet (planner calls this mid-compile)."""
    z = 0
    for st in spec.get("storeys") or []:
        e = st.get("elevation_mm")
        if st["id"] == sid:
            return int(e) if e is not None else int(z)
        z = int(e) + int(st.get("height_mm") or 0) if e is not None else z + int(st.get("height_mm") or 0)
    return 0


def _hall(spec, sid):
    h = [s for s in spec.get("spaces") or [] if s.get("storey_id") == sid and s.get("kind") == "stair_hall"]
    return [float(v) for v in h[0]["rect_mm"]] if h else None


def _passage_issues(spec, extra_blocks=()):
    """Door-to-door walkability of each stair hall (the planner's own gate A1 helper), optionally with extra rectangles treated as solid."""
    try:
        from .arch_checks import stair_hall_passage_issues
    except ImportError:                        # shapely missing: walkability cannot be judged
        return []
    import copy
    sp = copy.copy(spec)
    sp["spaces"] = list(spec.get("spaces") or []) + [{"id": "_LIFT_%d" % i, "storey_id": sid, "kind": "void", "rect_mm": r} for i, (sid, r) in enumerate(extra_blocks)]
    return stair_hall_passage_issues(sp, {})


def provide_lift(spec, sku="LIFT-PASSENGER-1000KG") -> dict:
    it = _item(sku)
    bw, bd, _bh = (it.get("bbox_mm") or [2200, 2300, 2800])
    clear = float(it.get("clearance_front_mm") or 1500)
    storeys = [s for s in spec.get("storeys") or [] if _hall(spec, s["id"])]
    rep = {"sku": sku, "storeys": [s["id"] for s in storeys]}
    if len(storeys) < 2:
        rep["status"] = "khong_can"
        spec["lift_provision"] = rep
        return rep
    halls = {s["id"]: _hall(spec, s["id"]) for s in storeys}
    common = [max(h[0] for h in halls.values()), max(h[1] for h in halls.values()),
              min(h[0] + h[2] for h in halls.values()) - max(h[0] for h in halls.values()),
              min(h[1] + h[3] for h in halls.values()) - max(h[1] for h in halls.values())]
    blockers = [[float(v) for v in st["rect_mm"]] for st in spec.get("stairs") or []]
    blockers += [[float(v) for v in sp["rect_mm"]] for sp in spec.get("spaces") or [] if sp.get("kind") == "void"]
    for fx in spec.get("fixtures") or []:
        if fx.get("storey_id") in halls and fx.get("space_id") == "SP-%s-HALL" % fx["storey_id"]:
            b = (_item(fx.get("sku")).get("bbox_mm") or [600, 600, 0])
            blockers.append(_box(fx["pos_mm"][0], fx["pos_mm"][1], b[0], b[1]))
    sc = [sum(b[0] + b[2] / 2 for b in blockers[:len(spec.get("stairs") or [])] or [common[0]]) / max(1, len(spec.get("stairs") or [])) or common[0],
          common[1] + common[3] / 2]
    cands = []
    need_w = bw + 2 * SHAFT_WALL_ALLOWANCE_MM
    rep["needed_hall_width_mm"] = need_w
    rep["free_hall_width_mm"] = common[2]
    for rot in (0, 180, 90, 270):
        w, d = _dims(bw, bd, rot)
        x = common[0] + SHAFT_WALL_ALLOWANCE_MM + w / 2.0
        while x <= common[0] + common[2] - SHAFT_WALL_ALLOWANCE_MM - w / 2.0 + 1e-6:
            y = common[1] + SHAFT_WALL_ALLOWANCE_MM + d / 2.0
            while y <= common[1] + common[3] - SHAFT_WALL_ALLOWANCE_MM - d / 2.0 + 1e-6:
                body = _box(x, y, w, d)
                cl = _clear_rect(x, y, w, d, rot, clear)
                ok = _inside(_grow(body, SHAFT_WALL_ALLOWANCE_MM), common) and _inside(cl, common) and not any(_ov(_grow(body, SHAFT_WALL_ALLOWANCE_MM), b) or _ov(cl, b) for b in blockers)
                if ok:
                    cands.append((math.hypot(x - sc[0], y - sc[1]), x, y, rot))
                y += STEP_MM
            x += STEP_MM
    cands.sort()
    best = None
    base = _passage_issues(spec)
    for c in cands[:400]:                      # nearest-to-stair first; first one that does not wall off a door of the hall
        w, d = _dims(bw, bd, c[3])
        if len(_passage_issues(spec, [(s_["id"], [c[1] - w / 2, c[2] - d / 2, w, d]) for s_ in storeys])) <= len(base):
            best = c
            break
    if not best:
        rep["status"] = "khong_vua"
        rep["why"] = "không có chỗ trống chung cho thân thang %dx%d mm (+%d mm mỗi bên cho vách, +%d mm khoảng trống trước cửa) trong sảnh thang ở mọi tầng" % (bw, bd, SHAFT_WALL_ALLOWANCE_MM, clear)
        spec["lift_provision"] = rep
        return rep
    _s, x, y, rot = best
    pid = spec.get("project_id") or "P"
    w, d = _dims(bw, bd, rot)
    first = storeys[0]["id"]
    fx_new, voids = [], {}
    for s in storeys:
        fid = "FX-%s-LIFT-PASS1" % s["id"]
        fx_new.append({"id": fid, "ifc_guid": deterministic_ifc_guid(pid, "FIX:" + fid), "storey_id": s["id"], "space_id": "SP-%s-HALL" % s["id"], "sku": sku,
                       "pos_mm": [int(x), int(y), _elev(spec, s["id"])], "rot_deg": rot, "include_boq": s["id"] == first})
        if s["id"] != first:
            voids[s["id"]] = [int(x - w / 2), int(y - d / 2), int(w), int(d)]
    spec.setdefault("fixtures", []).extend(fx_new)
    for sl in spec.get("slabs") or []:
        v = voids.get(sl.get("storey_id"))
        if v:
            sl["void_rects_mm"] = list(sl.get("void_rects_mm") or []) + [v]
    rep.update({"status": "da_dat", "pos_mm": [int(x), int(y)], "rot_deg": rot, "shaft_rect_mm": [int(x - w / 2), int(y - d / 2), int(w), int(d)],
                "note": "Thân thang là khối nội thất trong mô hình; vách giếng thang, hố pit, phòng máy do kỹ sư thang máy thiết kế."})
    spec["lift_provision"] = rep
    return rep


def provide_reception(spec, sku="FURN-LOBBY-RECEPTION-3200", space_id=None) -> dict:
    it = _item(sku)
    bw, bd, _bh = (it.get("bbox_mm") or [3200, 900, 1050])
    clear = float(it.get("clearance_front_mm") or 1200)
    sps = [s for s in spec.get("spaces") or [] if s.get("storey_id") == (spec.get("storeys") or [{}])[0].get("id") and s.get("kind") in ("dining_shop", "living", "lobby")]
    sp = next((s for s in sps if s["id"] == space_id), None) if space_id else (max(sps, key=lambda s: s["rect_mm"][2] * s["rect_mm"][3]) if sps else None)
    rep = {"sku": sku}
    if not sp:
        rep["status"] = "khong_co_sanh"
        spec["reception_provision"] = rep
        return rep
    room = [float(v) for v in sp["rect_mm"]]
    sid = sp["storey_id"]
    blockers = []
    for fx in spec.get("fixtures") or []:
        if fx.get("storey_id") == sid:
            b = _item(fx.get("sku")).get("bbox_mm") or [600, 600, 0]
            rr = int(fx.get("rot_deg") or 0) % 180
            ww, dd = (b[1], b[0]) if rr == 90 else (b[0], b[1])
            blockers.append(_box(fx["pos_mm"][0], fx["pos_mm"][1], ww, dd))
    walls = {w["id"]: w for w in spec.get("walls") or []}
    door_c = None
    for op in spec.get("openings") or []:
        if op.get("storey_id") != sid or op.get("kind") != "door":
            continue
        w = walls.get(op.get("host_wall_id"))
        if not w:
            continue
        (x0, y0), (x1, y1) = w["start_mm"], w["end_mm"]
        L = math.hypot(x1 - x0, y1 - y0) or 1.0
        m = (float(op["offset_mm"]) + float(op["width_mm"]) / 2.0) / L
        c = (x0 + (x1 - x0) * m, y0 + (y1 - y0) * m)
        if room[0] - 300 <= c[0] <= room[0] + room[2] + 300 and room[1] - 300 <= c[1] <= room[1] + room[3] + 300:
            blockers.append([c[0] - float(op["width_mm"]) / 2 - 200, c[1] - 200, float(op["width_mm"]) + 400, 1600] if abs(y1 - y0) < 50 else [c[0] - 200, c[1] - float(op["width_mm"]) / 2 - 200, 1600, float(op["width_mm"]) + 400])
            door_c = door_c or c
    tx, ty = (door_c[0], door_c[1] + 4500) if door_c else (room[0] + room[2] / 2, room[1] + room[3] / 2)
    best = None
    for rot in (0, 90, 180, 270):
        w, d = _dims(bw, bd, rot)
        x = room[0] + RECEPTION_WALL_GAP_MM + w / 2.0
        while x <= room[0] + room[2] - RECEPTION_WALL_GAP_MM - w / 2.0 + 1e-6:
            y = room[1] + RECEPTION_WALL_GAP_MM + d / 2.0
            while y <= room[1] + room[3] - RECEPTION_WALL_GAP_MM - d / 2.0 + 1e-6:
                body, cl = _box(x, y, w, d), _clear_rect(x, y, w, d, rot, clear)
                if _inside(body, room) and _inside(cl, room) and not any(_ov(body, b) or _ov(cl, b) for b in blockers):
                    sc = math.hypot(x - tx, y - ty)
                    if best is None or sc < best[0] - 1e-6:
                        best = (sc, x, y, rot)
                y += STEP_MM
            x += STEP_MM
    if not best:
        rep["status"] = "khong_vua"
        spec["reception_provision"] = rep
        return rep
    _s, x, y, rot = best
    fid = "FX-%s-RECEPTION" % sid
    zf = _elev(spec, sid)
    spec.setdefault("fixtures", []).append({"id": fid, "ifc_guid": deterministic_ifc_guid(spec.get("project_id") or "P", "FIX:" + fid), "storey_id": sid, "space_id": sp["id"],
                                            "sku": sku, "pos_mm": [int(x), int(y), zf], "rot_deg": rot, "include_boq": True})
    rep.update({"status": "da_dat", "space_id": sp["id"], "pos_mm": [int(x), int(y)], "rot_deg": rot})
    spec["reception_provision"] = rep
    return rep


def wants_from_text(text) -> dict:
    """Which optional provisions the request asks for in words. Negations ('không thang máy', 'không cần lễ tân') switch it off; absence asks for nothing."""
    import re
    t = str(text or "").lower()

    def asked(words):
        for m in re.finditer(words, t):
            before = t[max(0, m.start() - 14):m.start()]
            if re.search(r"(không|khong|chưa|ko|no|without)\s*(cần|can|có|co|dùng|dung)?\s*$", before):
                continue
            return True
        return False
    return {"has_lift": asked(r"thang\s*máy|thang\s*may|elevator|\blift\b"),
            "has_reception": asked(r"quầy\s*lễ\s*tân|quay\s*le\s*tan|lễ\s*tân|reception")}
