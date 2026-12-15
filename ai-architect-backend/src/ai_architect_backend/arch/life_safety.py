"""Life-safety & occupancy pre-check (role: KS PCCC + KTS chủ trì), gate `H1_life_safety_occupancy`.

What a fire engineer / lead architect checks first on a tall building, and what the tower spec was missing:
  * fire height (floor level of the highest occupied storey) > 28 m  -> escape stairs must be smoke-protected
    (pressurised / smoke-free type), at least one fire-fighting lift serving every storey, automatic sprinklers
    and wet risers/hydrants declared in the fire strategy;
  * >= 2 independent escape stairs on every occupied storey once the building is a high-rise;
  * sanitary provision sized from occupant load (the tower had 1 WC per ~40-person office floor).

Thresholds (defaults 28 m / 50 m in engineering_presize_vn.json) follow a common reading of QCVN 06:2022/BXD, BUT they must be checked against the
original regulation text by the fire engineer; occupant densities and WC ratios are company rules (configurable
via rules["life_safety"]), not quoted standard clauses. `apply_life_safety_provisions` records the assumed
provisions with status ASSUMED/REQUIRES_FIRE_ENGINEER - it never marks anything as approved.
"""
import math

from .spec_schema import deterministic_ifc_guid

def _L(spec: dict = None) -> dict:
    """Thresholds from engineering_presize_vn.json["life_safety"] (+ company / spec["engineering_overrides"])."""
    from .lib_store import load_engineering_rules
    return load_engineering_rules(None, spec)["life_safety"]

_OCC_KINDS = {"living", "dining_shop", "kitchen_dining", "bedroom", "office", "meeting"}


def fire_height_m(spec: dict) -> float:
    occ = [s for s in spec.get("storeys") or [] if not s.get("is_roof")]
    return max((float(s.get("elevation_mm", 0)) for s in occ), default=0.0) / 1000.0


def _use(spec: dict) -> str:
    t = f"{spec.get('typology_id', '')} {spec.get('building_type', '')}".lower()
    if "office" in t or "tower" in t or "highrise" in t or "high_rise" in t:
        return "office"
    if "fnb" in t or "restaurant" in t or "cafe" in t:
        return "fnb"
    return "residential"


def applies(spec: dict) -> bool:
    return fire_height_m(spec) > float(_L(spec)["high_rise_fire_height_m"]) or "high_rise" in str(spec.get("typology_id", ""))


def occupant_load(spec: dict, rules: dict = None) -> dict:
    dens = dict(_L(spec)["density_m2_per_person"])
    d = float(dens.get(_use(spec), 10.0))
    out = {}
    for sp in spec.get("spaces") or []:
        if sp.get("kind") in _OCC_KINDS and sp.get("rect_mm"):
            a = sp["rect_mm"][2] * sp["rect_mm"][3] / 1e6
            out[sp["storey_id"]] = out.get(sp["storey_id"], 0.0) + a / d
    return {k: int(math.ceil(v)) for k, v in out.items()}


def wc_required(people: int, rules: dict = None, spec: dict = None) -> int:
    L = _L(spec)
    per = int(L["people_per_wc"])
    if people <= int(L["wc_single_max_people"]):
        return 1
    return max(2, int(math.ceil(people / per)))


def _toilets(spec: dict) -> dict:
    out = {}
    for f in spec.get("fixtures") or []:
        if "TOILET" in str(f.get("sku", "")):
            out[f["storey_id"]] = out.get(f["storey_id"], 0) + 1
    return out


def apply_life_safety_provisions(spec: dict, rules: dict = None) -> dict:
    """Pipeline step of the fire engineer / architect: record smoke-protected stairs, fire-fighting lift and the
    sprinkler/hydrant requirement for high-rises, and add WC pans to meet occupant load. Idempotent."""
    if not applies(spec):
        return spec
    h = fire_height_m(spec)
    for st in spec.get("stairs") or []:
        st.setdefault("smoke_protection", "PRESSURIZED_N2_ASSUMED")
    lifts_by_storey = {}
    for f in spec.get("fixtures") or []:
        if str(f.get("sku", "")).startswith("LIFT-"):
            lifts_by_storey.setdefault(f["storey_id"], []).append(f)
    for _sid, lifts in lifts_by_storey.items():
        if lifts and not any(x.get("fire_fighting_lift") for x in lifts):
            sorted(lifts, key=lambda x: x["id"])[0]["fire_fighting_lift"] = True
    added = _add_wc_pans(spec, rules)
    spec["life_safety_strategy"] = {
        "status": "REQUIRES_FIRE_ENGINEER",
        "fire_height_m": round(h, 2),
        "class": "SUPER_HIGH_RISE" if h > float(_L(spec)["super_high_rise_fire_height_m"]) else ("HIGH_RISE" if h > float(_L(spec)["high_rise_fire_height_m"]) else "STANDARD"),
        "escape_stairs": "2 buồng thang kín, tăng áp chống khói (giả định N2) — KS PCCC chọn loại N1/N2/N3",
        "fire_fighting_lift": "1 thang máy/khối được chỉ định làm thang chữa cháy (nguồn kép, giếng chịu lửa)",
        "sprinklers": "REQUIRED — sprinkler tự động toàn nhà (chưa thiết kế, Null != 0 trong BOQ)",
        "wet_risers_hydrants": "REQUIRED — họng nước chữa cháy vách tường mỗi tầng + trụ tiếp nước",
        "wc_pans_added": added,
        "wc_shortfall": _wc_shortfall(spec, rules),
        "basis": f"QCVN 06:2022/BXD (ngưỡng {_L(spec)['high_rise_fire_height_m']:g} m/{_L(spec)['super_high_rise_fire_height_m']:g} m — cần đối chiếu văn bản gốc) + quy tắc công ty về mật độ người/WC (engineering_presize_vn.json)",
    }
    return spec


def wc_rows(w_across: float, lay: dict) -> int:
    return min(int(lay["max_rows"]), 2 if w_across >= float(lay["double_row_min_width_mm"]) else 1)


def wc_capacity(rect: list, lay: dict) -> int:
    """Pans a rectangular WC room holds: cubicles along the long side, two facing rows when wide enough."""
    w, d = float(rect[2]), float(rect[3])
    L, across = max(w, d), min(w, d)
    return wc_rows(across, lay) * max(0, int((L - float(lay["end_clear_mm"])) // float(lay["pitch_mm"])))


def _add_wc_pans(spec: dict, rules: dict = None) -> int:
    """Fill the storey's WC room with cubicle pans (layout from `wc_layout` data) up to the required count."""
    lay = _L(spec)["wc_layout"]
    pitch, first, woff = float(lay["pitch_mm"]), float(lay["first_offset_mm"]), float(lay["wall_offset_mm"])
    half, gap = float(lay["pan_clear_half_mm"]), float(lay["min_gap_to_fixture_mm"])
    need = occupant_load(spec, rules)
    have = _toilets(spec)
    wc_rooms = {}
    for sp in spec.get("spaces") or []:
        if sp.get("kind") == "wc":
            wc_rooms.setdefault(sp["storey_id"], []).append(sp)
    proto = next((f for f in spec.get("fixtures") or [] if "TOILET" in str(f.get("sku", ""))), None)
    if proto is None:
        return 0
    elev = {s["id"]: float(s.get("elevation_mm", 0)) for s in spec.get("storeys") or []}
    ids = {f["id"] for f in spec.get("fixtures") or []}
    added = 0
    swing_zones = _door_swing_boxes(spec)
    for sid, people in need.items():
        req = wc_required(people, rules, spec)
        rooms = wc_rooms.get(sid) or []
        if not rooms or have.get(sid, 0) >= req:
            continue
        room = max(rooms, key=lambda r: r["rect_mm"][2] * r["rect_mm"][3])
        x0, y0, w, d = room["rect_mm"]
        along_y = d >= w
        L = d if along_y else w
        across = w if along_y else d
        slots = int((L - float(lay["end_clear_mm"])) // pitch)
        in_room = [f for f in spec["fixtures"] if f["storey_id"] == sid and f.get("space_id") == room["id"]]
        taken = [(f["pos_mm"][0], f["pos_mm"][1]) for f in in_room]
        for row in range(wc_rows(across, lay)):
            for i in range(slots):
                if have.get(sid, 0) >= req:
                    break
                c = (y0 if along_y else x0) + first + i * pitch
                a = ((x0 + woff) if row == 0 else (x0 + w - woff)) if along_y else ((y0 + woff) if row == 0 else (y0 + d - woff))
                pos = [a, c, elev.get(sid, 0.0)] if along_y else [c, a, elev.get(sid, 0.0)]
                if any(abs(pos[0] - tx) < gap and abs(pos[1] - ty) < gap for tx, ty in taken):
                    continue  # existing pan / basin there
                pan = (pos[0] - half, pos[1] - half, pos[0] + half, pos[1] + half)  # pan + front clearance
                if any(_overlap(pan, z) for z in swing_zones.get(sid, [])):
                    continue  # never inside a door swing (gate A2)
                fid = f"FX-{sid}-WC-T{i + 2}" if row == 0 else f"FX-{sid}-WC-R{row + 1}T{i + 1}"
                if fid in ids:
                    continue
                rot = (90 if along_y else 0) + (180 if row else 0)
                spec["fixtures"].append({"id": fid, "storey_id": sid, "space_id": room["id"], "sku": proto["sku"],
                                         "pos_mm": pos, "rot_deg": rot, "status": "ASSUMED",
                                         "ifc_guid": deterministic_ifc_guid(str(spec.get("project_id", "")), fid)})
                ids.add(fid)
                taken.append((pos[0], pos[1]))
                have[sid] = have.get(sid, 0) + 1
                added += 1
    return added


def _wc_shortfall(spec: dict, rules: dict = None) -> dict:
    """Storeys whose WC room cannot hold the required pans: the core must be enlarged by the architect."""
    have = _toilets(spec)
    out = {}
    for sid, people in occupant_load(spec, rules).items():
        req = wc_required(people, rules, spec)
        if have.get(sid, 0) < req:
            out[sid] = {"people": people, "required": req, "placed": have.get(sid, 0),
                        "action": "Mở rộng lõi WC / tách WC nam-nữ (KTS chủ trì)"}
    return out


def _overlap(a, b) -> bool:
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def _door_swing_boxes(spec: dict) -> dict:
    """Conservative door-swing boxes (leaf width deep, both sides of the wall), pure Python (no shapely)."""
    walls = {w["id"]: w for w in spec.get("walls") or []}
    out = {}
    for op in spec.get("openings") or []:
        if op.get("kind") != "door":
            continue
        w = walls.get(op.get("host_wall_id"))
        if not w:
            continue
        (x1, y1), (x2, y2) = w["start_mm"], w["end_mm"]
        L = math.hypot(x2 - x1, y2 - y1) or 1.0
        ux, uy = (x2 - x1) / L, (y2 - y1) / L
        off, wd = float(op.get("offset_mm") or 0), float(op.get("width_mm") or 900)
        # swing depth = one leaf, not the whole (multi-bay) opening width
        leaf = float(op.get("swing_leaf_width_mm") or (wd / max(1, int(op.get("bays") or 1))))
        leaf = min(leaf, 1200.0)
        pts = []
        for t in (off, off + wd):
            for n in (-leaf - 100, leaf + 100):
                pts.append((x1 + ux * t - uy * n, y1 + uy * t + ux * n))
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        out.setdefault(op["storey_id"], []).append((min(xs), min(ys), max(xs), max(ys)))
    return out


def verify_life_safety(spec: dict, rules: dict = None) -> dict:
    errs = []
    h = fire_height_m(spec)
    occ_storeys = [s["id"] for s in spec.get("storeys") or [] if not s.get("is_roof")]
    h_lim = float(_L(spec)["high_rise_fire_height_m"])
    if h > h_lim:
        stairs_by = {}
        for st in spec.get("stairs") or []:
            stairs_by.setdefault(st["storey_id"], []).append(st)
        for sid in occ_storeys[:-1]:  # the top storey has no stair flight going up
            sts = stairs_by.get(sid, [])
            if len(sts) < 2:
                errs.append(f"[{sid}] Nhà cao {h:.1f} m > {h_lim:g} m cần ≥ 2 buồng thang thoát nạn độc lập (có {len(sts)})")
            for st in sts:
                if not st.get("smoke_protection"):
                    errs.append(f"[{sid}] Thang {st['id']} chưa khai báo bảo vệ khói (N1/N2/N3) cho nhà > {h_lim:g} m")
        ff = {f["storey_id"] for f in spec.get("fixtures") or [] if f.get("fire_fighting_lift")}
        miss = [s for s in occ_storeys if s not in ff]
        if miss:
            errs.append(f"Thiếu thang máy chữa cháy phục vụ tầng: {', '.join(miss[:6])}{'…' if len(miss) > 6 else ''}")
        strat = spec.get("life_safety_strategy") or {}
        for key, lab in (("sprinklers", "sprinkler tự động"), ("wet_risers_hydrants", "họng nước chữa cháy vách tường")):
            if not strat.get(key):
                errs.append(f"Chiến lược PCCC chưa khai báo {lab} cho nhà > {h_lim:g} m")
    if applies(spec):
        have = _toilets(spec)
        for sid, people in sorted(occupant_load(spec, rules).items()):
            req = wc_required(people, rules, spec)
            if have.get(sid, 0) < req:
                errs.append(f"[{sid}] {people} người (ước tính) cần ≥ {req} xí bệt, mới có {have.get(sid, 0)} — xem đề xuất nới lõi WC build/de_xuat_mo_rong_wc.json")
    return {
        "gate": "H1_life_safety_occupancy",
        "title": "An toàn sinh mạng cao tầng & tiện nghi theo số người (QCVN 06:2022 — cần đối chiếu; quy tắc công ty)",
        "ok": not errs,
        "issues": errs[:40],
        "summary": (f"Chiều cao PCCC {h:.1f} m; thang chống khói, thang chữa cháy, sprinkler/họng nước đã khai báo; WC đủ theo số người"
                    if not errs else f"{len(errs)} lỗi an toàn sinh mạng / tiện nghi"),
    }


# ---------------------------------------------------------------------------------------------------------------
# WC core expansion proposal (role: KTS chủ trì decides; the machine only proposes a checked SpecPatch)
# ---------------------------------------------------------------------------------------------------------------
_DIRS = {"E": (0, +1), "W": (0, -1), "N": (1, +1), "S": (1, -1)}  # axis (0=x, 1=y), sign


def _edges(r):
    x0, y0, w, d = [float(v) for v in r]
    return {"E": x0 + w, "W": x0, "N": y0 + d, "S": y0}


def _span(r, axis):
    x0, y0, w, d = [float(v) for v in r]
    return (y0, y0 + d) if axis == 0 else (x0, x0 + w)


def _grow(r, dirn, delta):
    x0, y0, w, d = [float(v) for v in r]
    if dirn == "E":
        w += delta
    elif dirn == "W":
        x0, w = x0 - delta, w + delta
    elif dirn == "N":
        d += delta
    else:
        y0, d = y0 - delta, d + delta
    return [int(x0), int(y0), int(w), int(d)]


def _zone(spec, room, dirn, ex):
    """The WC room plus flush wc/corridor spaces stacked with it along the moving edge (e.g. its vestibule)."""
    axis, _sg = _DIRS[dirn]
    tol = float(ex["edge_tolerance_mm"])
    c = _edges(room["rect_mm"])[dirn]
    zone = [room]
    lo, hi = _span(room["rect_mm"], axis)
    grew = True
    while grew:
        grew = False
        for sp in spec.get("spaces") or []:
            if sp in zone or sp["storey_id"] != room["storey_id"] or sp.get("kind") not in set(ex["zone_kinds"]):
                continue
            if abs(_edges(sp["rect_mm"])[dirn] - c) > tol:
                continue
            a, b = _span(sp["rect_mm"], axis)
            if a <= hi + tol and b >= lo - tol:
                zone.append(sp)
                lo, hi = min(lo, a), max(hi, b)
                grew = True
    return zone, (lo, hi)


def _wall_ops(spec, sid, axis, c, span, delta_signed, tol):
    """Move the wall on the edge line; stretch perpendicular walls that end on it (keeping door offsets)."""
    ops = []
    lo, hi = span
    for w in spec.get("walls") or []:
        if w["storey_id"] != sid:
            continue
        (x1, y1), (x2, y2) = w["start_mm"], w["end_mm"]
        p1, p2 = (x1, y1), (x2, y2)
        on = lambda p: abs(p[axis] - c) <= tol
        along = lambda p: lo - tol <= p[1 - axis] <= hi + tol
        if on(p1) and on(p2) and along(p1) and along(p2):
            n1, n2 = list(p1), list(p2)
            n1[axis] += delta_signed
            n2[axis] += delta_signed
            ops.append({"op": "update_element", "target_id": w["id"], "fields": {"start_mm": [int(v) for v in n1], "end_mm": [int(v) for v in n2]}})
            continue
        for end_key, p, q in (("start_mm", p1, p2), ("end_mm", p2, p1)):
            if on(p) and along(p) and abs(p[axis] - q[axis]) > tol and abs(p[1 - axis] - q[1 - axis]) <= tol:
                # perpendicular wall ending on the edge: stretch only if it runs back into the zone
                if (q[axis] - p[axis]) * delta_signed < 0:
                    n = list(p)
                    n[axis] += delta_signed
                    fields = {end_key: [int(v) for v in n]}
                    ops.append({"op": "update_element", "target_id": w["id"], "fields": fields})
                    if end_key == "start_mm":  # wall grew at its start: hosted openings keep their place
                        for op in spec.get("openings") or []:
                            if op.get("host_wall_id") == w["id"]:
                                ops.append({"op": "update_element", "target_id": op["id"],
                                            "fields": {"offset_mm": int(float(op.get("offset_mm") or 0) + abs(delta_signed))}})
    return ops


def propose_wc_core_expansion(spec: dict, rules: dict = None) -> dict:
    """For each storey whose WC room cannot hold the required pans, find the smallest rectangle-preserving
    enlargement into one neighbouring space (never stairs/lifts), as a SpecPatch the lead architect can apply with
    `cadfabric arch diff --patch-json`. Each proposal is applied to a copy and re-checked before it is offered."""
    import copy
    from .spec_schema import apply_spec_patch
    L = _L(spec)
    lay, ex = L["wc_layout"], L["wc_expansion"]
    tol, step = float(ex["edge_tolerance_mm"]), int(ex["step_mm"])
    short = _wc_shortfall(spec, rules)
    out = {"status": "PROPOSAL_REQUIRES_LEAD_ARCHITECT", "storeys": {}, "operations": []}
    stairs = [s_ for s_ in spec.get("stairs") or []]
    for sid, info in sorted(short.items()):
        rooms = [sp for sp in spec.get("spaces") or [] if sp["storey_id"] == sid and sp.get("kind") == "wc"]
        if not rooms:
            out["storeys"][sid] = {**info, "result": "NO_WC_ROOM", "reasons": ["Tầng chưa có phòng WC: KTS bố trí lõi WC"]}
            continue
        room = max(rooms, key=lambda r: r["rect_mm"][2] * r["rect_mm"][3])
        req = int(info["required"])
        best, reasons = None, []
        for dirn, (axis, sg) in _DIRS.items():
            zone, span = _zone(spec, room, dirn, ex)
            c = _edges(room["rect_mm"])[dirn]
            nbs = [sp for sp in spec.get("spaces") or [] if sp["storey_id"] == sid and sp not in zone
                   and abs(_edges(sp["rect_mm"])[{"E": "W", "W": "E", "N": "S", "S": "N"}[dirn]] - c) <= tol
                   and _span(sp["rect_mm"], axis)[0] < span[1] - tol and _span(sp["rect_mm"], axis)[1] > span[0] + tol]
            if len(nbs) != 1:
                reasons.append(f"{dirn}: {'không có' if not nbs else str(len(nbs))} phòng kề")
                continue
            nb = nbs[0]
            a, b = _span(nb["rect_mm"], axis)
            if abs(a - span[0]) > tol or abs(b - span[1]) > tol:
                reasons.append(f"{dirn}: lấn {nb['id']} sẽ làm phòng đó không còn chữ nhật (cạnh chung {span[1] - span[0]:.0f} ≠ {b - a:.0f} mm)")
                continue
            # a stair shaft runs through every storey: protect the space if ANY storey's stair lies under it in plan
            # (the top storey has no stair element of its own but is still the escape stair enclosure)
            if any(_overlap(_rect_box(nb["rect_mm"]), _rect_box(st["rect_mm"])) for st in stairs):
                reasons.append(f"{dirn}: {nb['id']} chứa thang bộ / giếng thang")
                continue
            depth_nb = float(nb["rect_mm"][2] if axis == 0 else nb["rect_mm"][3])
            keep = [f for f in spec.get("fixtures") or [] if f["storey_id"] == sid and f.get("space_id") == nb["id"]
                    and any(str(f.get("sku", "")).startswith(p) for p in ex["keep_clear_fixture_prefixes"])]
            limit = min(float(ex["max_take_mm"]), depth_nb - float(ex["neighbor_min_remaining_mm"]))
            for f in keep:  # stop short of lifts / stairs in the neighbour
                limit = min(limit, abs(f["pos_mm"][axis] - c) - float(ex["keep_clear_margin_mm"]))
            delta = None
            for dlt in range(step, int(max(0, limit)) + 1, step):
                if wc_capacity(_grow(room["rect_mm"], dirn, dlt), lay) < req:
                    continue  # quick upper bound; the real test is placing pans around basins and door swings
                if _trial_pans(spec, sid, {z["id"]: _grow(z["rect_mm"], dirn, dlt) for z in zone}, rules) >= req:
                    delta = dlt
                    break
            if delta is None:
                reasons.append(f"{dirn}: lấn tối đa {max(0, limit):.0f} mm vào {nb['id']} vẫn chưa đủ {req} xí")
                continue
            if best is None or delta * (span[1] - span[0]) < best[0]:
                best = (delta * (span[1] - span[0]), dirn, delta, zone, nb, span, axis, sg, c)
        if best is None:
            out["storeys"][sid] = {**info, "result": "NO_RECTANGULAR_OPTION", "reasons": reasons}
            continue
        _area, dirn, delta, zone, nb, span, axis, sg, c = best
        ops = [{"op": "update_element", "target_id": z["id"], "fields": {"rect_mm": _grow(z["rect_mm"], dirn, delta)}} for z in zone]
        nr = [float(v) for v in nb["rect_mm"]]
        if dirn == "E":
            nr = [nr[0] + delta, nr[1], nr[2] - delta, nr[3]]
        elif dirn == "W":
            nr = [nr[0], nr[1], nr[2] - delta, nr[3]]
        elif dirn == "N":
            nr = [nr[0], nr[1] + delta, nr[2], nr[3] - delta]
        else:
            nr = [nr[0], nr[1], nr[2], nr[3] - delta]
        ops.append({"op": "update_element", "target_id": nb["id"], "fields": {"rect_mm": [int(v) for v in nr]}})
        ops += _wall_ops(spec, sid, axis, c, span, sg * delta, tol)
        trial = apply_spec_patch(copy.deepcopy(spec), {"operations": ops})
        _add_wc_pans(trial, rules)
        left = _wc_shortfall(trial, rules).get(sid)
        out["storeys"][sid] = {**info, "result": "PROPOSED" if not left else "PROPOSED_STILL_SHORT",
                               "direction": dirn, "take_mm": delta, "from_space": nb["id"],
                               "taken_m2": round(_area / 1e6, 2), "pans_after_trial": _toilets(trial).get(sid, 0),
                               "rejected_directions": reasons}
        out["operations"] += ops
    if out["operations"]:
        from .arch_checks import run_all_arch_checks
        trial = apply_spec_patch(copy.deepcopy(spec), {"operations": out["operations"]})
        apply_life_safety_provisions(trial, rules)
        res = run_all_arch_checks(trial, ifc_path=None)
        out["checks_after_trial"] = {g["gate"]: g["ok"] for g in res["results"]}
        out["checks_after_trial_failed"] = [{"gate": g["gate"], "issues": g["issues"][:3]} for g in res["results"] if not g["ok"]]
    return out


def _trial_pans(spec: dict, sid: str, new_rects: dict, rules: dict = None) -> int:
    """Pans actually placed on storey `sid` once the given spaces take their new rectangles (light copy)."""
    light = {k: v for k, v in spec.items() if k not in ("spaces", "fixtures")}
    light["spaces"] = [dict(sp, rect_mm=new_rects[sp["id"]]) if sp["id"] in new_rects else sp
                       for sp in spec.get("spaces") or [] if sp["storey_id"] == sid]
    light["fixtures"] = [dict(f) for f in spec.get("fixtures") or [] if f["storey_id"] == sid]
    _add_wc_pans(light, rules)
    return _toilets(light).get(sid, 0)


def _rect_box(r):
    x0, y0, w, d = [float(v) for v in r]
    return (x0, y0, x0 + w, y0 + d)
