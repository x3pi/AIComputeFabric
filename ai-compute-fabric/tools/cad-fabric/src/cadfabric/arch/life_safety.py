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


def _add_wc_pans(spec: dict, rules: dict = None) -> int:
    """Fill the storey's WC room with cubicle pans (900 mm pitch along its long side) up to the required count."""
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
        slots = int((L - 200) // 950)
        existing = [f for f in spec["fixtures"] if f["storey_id"] == sid and f.get("space_id") == room["id"] and "TOILET" in f["sku"]]
        occupied = [(f["pos_mm"][1] if along_y else f["pos_mm"][0]) for f in existing]
        k = 0
        for i in range(slots):
            if have.get(sid, 0) >= req:
                break
            c = (y0 if along_y else x0) + 575 + i * 950
            if any(abs(c - o) < 900 for o in occupied):
                continue
            pos = [x0 + 520, c, elev.get(sid, 0.0)] if along_y else [c, y0 + 520, elev.get(sid, 0.0)]
            pan = (pos[0] - 450, pos[1] - 450, pos[0] + 450, pos[1] + 450)  # pan + front clearance
            if any(_overlap(pan, z) for z in swing_zones.get(sid, [])):
                continue  # never inside a door swing (gate A2)
            fid = f"FX-{sid}-WC-T{i + 2}"
            if fid in ids:
                continue
            spec["fixtures"].append({"id": fid, "storey_id": sid, "space_id": room["id"], "sku": proto["sku"],
                                     "pos_mm": pos, "rot_deg": 90 if along_y else 0, "status": "ASSUMED",
                                     "ifc_guid": deterministic_ifc_guid(str(spec.get("project_id", "")), fid)})
            ids.add(fid)
            occupied.append(c)
            have[sid] = have.get(sid, 0) + 1
            added += 1
            k += 1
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
                errs.append(f"[{sid}] {people} người (ước tính) cần ≥ {req} xí bệt, mới có {have.get(sid, 0)}")
    return {
        "gate": "H1_life_safety_occupancy",
        "title": "An toàn sinh mạng cao tầng & tiện nghi theo số người (QCVN 06:2022 — cần đối chiếu; quy tắc công ty)",
        "ok": not errs,
        "issues": errs[:40],
        "summary": (f"Chiều cao PCCC {h:.1f} m; thang chống khói, thang chữa cháy, sprinkler/họng nước đã khai báo; WC đủ theo số người"
                    if not errs else f"{len(errs)} lỗi an toàn sinh mạng / tiện nghi"),
    }
