"""Six (06) Independent Deterministic Architectural, Climate & OpenBIM IDS Gates (`A1..A6`)."""
import math
import os
import ifcopenshell
import ifctester
from shapely.geometry import Point, box
from .cell_topology import build_storey_cell_complex, check_storey_circulation, space_polygon
from .lib_store import load_catalog, load_templates
from .subsystems import verify_domain_gates
from .tropical_climate import evaluate_tropical_climate
from .typology_registry import get_effective_rules_for_typology, resolve_typology

RULES_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "arch_libraries", "norms_materials", "design_rules_vn.json")


def load_design_rules(company_dir=None):
    """Thresholds of the gates (data, not code): base `design_rules_vn.json`, then `<company_dir>/design_rules.json` key by key.
    -> {name: value or {"min", "max"}} plus "_sources" {name: (source, status)} for the report."""
    import json
    from .lib_store import office_dir
    company_dir = office_dir(company_dir)
    with open(RULES_FILE, encoding="utf-8") as f:
        rules = dict(json.load(f)["rules"])
    if company_dir and os.path.isfile(os.path.join(company_dir, "design_rules.json")):
        with open(os.path.join(company_dir, "design_rules.json"), encoding="utf-8") as f:
            over = json.load(f)
        for k, v in (over.get("rules") or {}).items():
            if k not in rules:
                raise ValueError("design_rules.json: không có quy tắc tên %r (có: %s)" % (k, ", ".join(sorted(rules))))
            rules[k] = dict(rules[k], **v) if isinstance(v, dict) else dict(rules[k], value=v)
    out = {k: (v["value"] if "value" in v else {"min": v.get("min"), "max": v.get("max")}) for k, v in rules.items()}
    out["_sources"] = {k: (v.get("source", ""), v.get("status", "")) for k, v in rules.items()}
    return out


def _u_stair_geometry(st_item: dict) -> dict:
    """Plan geometry of a 2-flight U stair as decompose_stair_3d builds it: flight-1 treads, available run,
    effective tread, landing rectangle (x0, y0, x1, y1) and the landing top above the storey floor (mm)."""
    sx, sy, sw, sd = (float(v) for v in st_item["rect_mm"][:4])
    layout = st_item.get("layout") or ("u_turn_x" if sw > sd * 1.15 else "u_turn_y")
    n_r = max(8, int(st_item.get("num_risers") or 21))
    n_f1 = (n_r + 1) // 2
    n_t1 = max(3, n_f1 - 1)
    hr = float(st_item.get("riser_height_mm") or (float(st_item.get("total_rise_mm") or 3600.0) / n_r))
    if layout == "u_turn_x":
        ld = float(st_item.get("landing_depth_mm") or min(1220.0, sw * 0.27))
        run = max(1200.0, sw - ld)
        east = (sx + sw * 0.5) >= 0.5 * float(st_item.get("_building_w_mm") or 1e9) if st_item.get("_building_w_mm") else True
        land = (sx + sw - ld, sy, sx + sw, sy + sd) if east else (sx, sy, sx + ld, sy + sd)
    else:
        ld = float(st_item.get("landing_depth_mm") or min(1050.0, sd * 0.30))
        run = max(1200.0, sd - ld)
        land = (sx, sy + sd - ld, sx + sw, sy + sd)
    return {"layout": layout, "n_t1": n_t1, "run_mm": run, "eff_tread_mm": run / n_t1, "landing": land, "landing_top_mm": n_f1 * hr}


def stair_hall_passage_issues(spec: dict, R: dict) -> list:
    """Every door into a stair hall must be reachable from the others on foot: the hall minus stair wells (departing
    and arriving flights) and void spaces, eroded by half of stair_side_corridor_min_mm, must keep the doors' approach
    points in ONE connected piece. Catches a corridor squeezed by the WC, an atrium void or a too-wide stair."""
    from shapely.ops import unary_union
    corr = float(R.get("stair_side_corridor_min_mm", 1000))
    occ_ids = [s["id"] for s in (spec.get("storeys") or []) if not s.get("is_roof")]
    prev = {occ_ids[i + 1]: occ_ids[i] for i in range(len(occ_ids) - 1)}
    walls = {w["id"]: w for w in (spec.get("walls") or [])}
    errs = []
    for hall in spec.get("spaces") or []:
        if hall.get("kind") != "stair_hall" or not hall.get("rect_mm"):
            continue
        sid = hall["storey_id"]
        hx, hy, hw, hd = (float(v) for v in hall["rect_mm"][:4])
        hall_poly = box(hx, hy, hx + hw, hy + hd)
        cuts = [box(*(lambda r: (r[0], r[1], r[0] + r[2], r[1] + r[3]))([float(v) for v in st["rect_mm"][:4]]))
                for st in (spec.get("stairs") or []) if st.get("rect_mm") and st.get("storey_id") in (sid, prev.get(sid))]
        cuts += [box(*(lambda r: (r[0], r[1], r[0] + r[2], r[1] + r[3]))([float(v) for v in sp["rect_mm"][:4]]))
                 for sp in (spec.get("spaces") or []) if sp.get("storey_id") == sid and sp.get("kind") == "void" and sp.get("rect_mm")]
        free = hall_poly.difference(unary_union(cuts)) if cuts else hall_poly
        core = free.buffer(-(corr * 0.5 - 1.0))
        parts = list(getattr(core, "geoms", [core])) if not core.is_empty else []
        doors = []
        for op in spec.get("openings") or []:
            w = walls.get(op.get("host_wall_id"))
            if op.get("kind") != "door" or op.get("storey_id") != sid or not w:
                continue
            (ax, ay), (bx, by) = w["start_mm"][:2], w["end_mm"][:2]
            L = math.hypot(bx - ax, by - ay) or 1.0
            t = float(op.get("offset_mm") or 0) + float(op.get("width_mm") or 900) * 0.5
            mid = Point(ax + (bx - ax) * t / L, ay + (by - ay) * t / L)
            if hall_poly.buffer(float(w.get("thickness_mm") or 100)).contains(mid) and hall_poly.distance(mid) <= float(w.get("thickness_mm") or 100):
                reach = [i for i, p in enumerate(parts) if p.distance(mid) <= corr * 0.5 + float(w.get("thickness_mm") or 100)]
                doors.append((op["id"], reach))
        if len(doors) < 2:
            continue
        lost = [d for d, reach in doors if not reach]
        comps = {r[0] for _, r in doors if r}
        if lost or len(comps) > 1:
            errs.append(f"[{sid}] Sảnh thang {hall['id']}: lối đi cạnh thang hẹp hơn {int(corr)}mm hoặc bị giếng trời/ô thang cắt — "
                        f"cửa {', '.join(lost) if lost else 'các cửa'} không đi tới được từ cửa khác")
    return errs


def stair_fit_issues(st_item: dict, R: dict) -> list:
    """The flights must fit the stair well at the DECLARED tread (3D builds treads = available run / count)."""
    if not st_item.get("rect_mm") or not st_item.get("tread_depth_mm"):
        return []
    g = _u_stair_geometry(st_item)
    b = float(st_item["tread_depth_mm"])
    if g["eff_tread_mm"] + float(R.get("stair_fit_tolerance_mm", 10)) < b:
        need = g["n_t1"] * b + (g["run_mm"] and (float(st_item["rect_mm"][3 if g["layout"] == "u_turn_y" else 2]) - g["run_mm"]))
        return [f"Cầu thang {st_item['id']} không vừa ô thang: {g['n_t1']} bậc × {b:.0f}mm cần dài {need:.0f}mm, ô thang chỉ có "
                f"{float(st_item['rect_mm'][3 if g['layout'] == 'u_turn_y' else 2]):.0f}mm (dựng ra mặt bậc thực {g['eff_tread_mm']:.0f}mm)"]
    return []


def stair_wall_clash_issues(st_item: dict, spec: dict, min_area_mm2: float = 2000.0) -> list:
    """No wall may cut through the stair well, on the storey it leaves or the one it arrives at."""
    from shapely.geometry import LineString
    if not st_item.get("rect_mm"):
        return []
    sx, sy, sw, sd = (float(v) for v in st_item["rect_mm"][:4])
    well = box(sx + 1.0, sy + 1.0, sx + sw - 1.0, sy + sd - 1.0)
    occ_ids = [s["id"] for s in (spec.get("storeys") or []) if not s.get("is_roof")]
    sid = st_item.get("storey_id")
    nxt = occ_ids[occ_ids.index(sid) + 1] if sid in occ_ids and occ_ids.index(sid) + 1 < len(occ_ids) else None
    errs = []
    for w in spec.get("walls") or []:
        if w.get("storey_id") not in (sid, nxt):
            continue
        seg = LineString([tuple(w["start_mm"][:2]), tuple(w["end_mm"][:2])]).buffer(float(w.get("thickness_mm") or 100) * 0.5, cap_style=2)
        a = seg.intersection(well).area
        if a > min_area_mm2:
            errs.append(f"[{w['storey_id']}] Tường {w['id']} cắt qua ô thang {st_item['id']} ({a / 1e6:.2f} m²)")
    return errs


def stair_floor_landing_issues(st_item: dict, spec: dict, R: dict) -> list:
    """u_turn_y: flight 1 leaves and flight 2 of the stair below arrives at the low-y end (sy) at floor level, so a
    floor landing at least max(stair_floor_landing_min_mm, flight width) deep must lie in front of it, up to the
    nearest wall face crossing the stair's x range (checked on the departure storey and on the arrival storey)."""
    if not st_item.get("rect_mm") or (st_item.get("layout") or "u_turn_y") != "u_turn_y":
        return []
    sx, sy, sw, sd = (float(v) for v in st_item["rect_mm"][:4])
    fw = float(st_item.get("flight_width_mm") or (sw - float(st_item.get("well_gap_mm") or 120)) * 0.5)
    need = max(float(R.get("stair_floor_landing_min_mm", 900)), fw)
    occ_ids = [s["id"] for s in (spec.get("storeys") or []) if not s.get("is_roof")]
    sid = st_item.get("storey_id")
    nxt = occ_ids[occ_ids.index(sid) + 1] if sid in occ_ids and occ_ids.index(sid) + 1 < len(occ_ids) else None
    errs = []
    for s_chk in [x for x in (sid, nxt) if x]:
        faces = []
        for w in spec.get("walls") or []:
            if w.get("storey_id") != s_chk:
                continue
            (ax, ay), (bx, by) = w["start_mm"][:2], w["end_mm"][:2]
            if abs(ay - by) > 1.0 or ay > sy or min(ax, bx) >= sx + sw or max(ax, bx) <= sx:
                continue
            faces.append(ay + float(w.get("thickness_mm") or 100) * 0.5)
        if faces:
            depth = sy - max(faces)
            if depth + 1.0 < need:
                errs.append(f"[{s_chk}] Thang {st_item['id']}: chiếu tới cao độ sàn trước bậc đầu chỉ sâu {depth:.0f}mm (cần ≥ {need:.0f}mm)")
    return errs


def stair_landing_door_issues(st_item: dict, spec: dict, R: dict) -> list:
    """A mid-landing (underside = landing top - slab) must not hang over a door's approach zone on the same
    storey lower than the door head (the landing cuts across the door)."""
    if not st_item.get("rect_mm"):
        return []
    g = _u_stair_geometry(st_item)
    x0, y0, x1, y1 = g["landing"]
    under = g["landing_top_mm"] - float(R.get("stair_landing_thickness_mm", 180))
    land = box(x0, y0, x1, y1)
    appr = float(R.get("stair_door_approach_mm", 600))
    walls = {w["id"]: w for w in (spec.get("walls") or [])}
    out = []
    for op in spec.get("openings") or []:
        if op.get("kind") != "door" or op.get("storey_id") != st_item.get("storey_id"):
            continue
        w = walls.get(op.get("host_wall_id"))
        if not w:
            continue
        (ax, ay), (bx, by) = w["start_mm"][:2], w["end_mm"][:2]
        L = math.hypot(bx - ax, by - ay)
        if L < 1.0:
            continue
        ux, uy = (bx - ax) / L, (by - ay) / L
        o0 = float(op.get("offset_mm") or 0.0)
        o1 = o0 + float(op.get("width_mm") or 900.0)
        p0 = (ax + ux * o0, ay + uy * o0)
        p1 = (ax + ux * o1, ay + uy * o1)
        nx, ny = -uy * appr, ux * appr
        zone = box(min(p0[0], p1[0]) - abs(nx), min(p0[1], p1[1]) - abs(ny), max(p0[0], p1[0]) + abs(nx), max(p0[1], p1[1]) + abs(ny))
        head = float(op.get("height_mm") or 2100.0) + float(op.get("sill_height_mm") or 0.0)
        ov = land.intersection(zone)
        if ov.area > 1.0 and under < head:
            out.append(f"[{op['storey_id']}] Chiếu nghỉ {st_item['id']} (mặt dưới +{under:.0f}mm) chắn cửa {op['id']} cao {head:.0f}mm "
                       f"(chồng {ov.bounds[2] - ov.bounds[0]:.0f}×{ov.bounds[3] - ov.bounds[1]:.0f}mm vùng tiếp cận)")
    return out


def _a2_context(spec: dict) -> dict:
    """Per-spec lookups for gate A2: walls, fixtures per storey, stair flight (tread) footprints per storey.
    Flights visible on a storey = the one leaving it and the one arriving from below; the landing strip on the max
    side (+x for u_turn_x, +y for u_turn_y) is excluded: a door may open onto a landing."""
    walls_by_id = {w["id"]: w for w in (spec.get("walls") or [])}
    fixtures_by_storey = {}
    for fx in spec.get("fixtures") or []:
        fixtures_by_storey.setdefault(fx["storey_id"], []).append(fx)
    occ_ids = [s["id"] for s in (spec.get("storeys") or []) if not s.get("is_roof")]
    next_storey = {occ_ids[i]: occ_ids[i + 1] for i in range(len(occ_ids) - 1)}
    flights_by_storey = {}
    for st_item in spec.get("stairs") or []:
        rect = st_item.get("rect_mm")
        if not rect or len(rect) < 4:
            continue
        sx, sy, sw, sd = (float(v) for v in rect[:4])
        layout = st_item.get("layout") or ("u_turn_x" if sw > sd * 1.15 else "u_turn_y")
        if layout == "u_turn_x":
            ld = float(st_item.get("landing_depth_mm") or 1200.0)
            tread_poly = box(sx, sy, sx + max(0.0, sw - ld), sy + sd)
        elif layout == "u_turn_y":
            ld = float(st_item.get("landing_depth_mm") or 1000.0)
            tread_poly = box(sx, sy, sx + sw, sy + max(0.0, sd - ld))
        else:
            continue
        for sid_f in {st_item["storey_id"], next_storey.get(st_item["storey_id"])} - {None}:
            flights_by_storey.setdefault(sid_f, []).append((st_item["id"], tread_poly))
    return {"walls": walls_by_id, "fixtures": fixtures_by_storey, "flights": flights_by_storey}


def door_swing_issues(spec: dict, op: dict, R: dict, ctx: dict = None, cat_items: dict = None) -> list:
    """Gate A2 for ONE door: its swing over a stair flight or a sanitary/kitchen fixture (used by the gate and by
    the planner when it slides a door, so a fix never trades one clash for another)."""
    if op.get("kind") != "door":
        return []
    ctx = ctx or _a2_context(spec)
    if cat_items is None:
        cat_items = load_catalog()["items"]
    errs = []
    sku_d = cat_items.get(op.get("sku"), {})
    leaf_w = float(op.get("swing_leaf_width_mm") if "swing_leaf_width_mm" in op else sku_d.get("swing_leaf_width_mm", 0))
    if leaf_w <= float(R["door_swing_leaf_min_mm"]):
        return []  # sliding door
    hw = ctx["walls"].get(op["host_wall_id"])
    if not hw:
        return []
    swing_poly = _door_swing_polygon(hw, op, leaf_w)
    for st_id, tread_poly in ctx["flights"].get(op["storey_id"], []):
        if swing_poly.intersection(tread_poly).area > float(R["door_swing_overlap_max_mm2"]):
            errs.append(f"[{op['storey_id']}] Cánh cửa {op['id']} mở quét lên vế bậc thang {st_id} (cần mở về phía phòng hoặc ra chiếu nghỉ)")
    for fx in ctx["fixtures"].get(op["storey_id"], []):
        fsku = cat_items.get(fx["sku"], {})
        if fsku.get("category") not in ("sanitary", "kitchen"):
            continue
        bb = fsku.get("bbox_mm", R["fixture_default_bbox_mm"])
        px, py, _ = fx["pos_mm"]
        rot = int(fx.get("rot_deg", 0)) % 180
        sx, sy = (bb[1], bb[0]) if rot == 90 else (bb[0], bb[1])
        f_poly = box(px - sx / 2.0, py - sy / 2.0, px + sx / 2.0, py + sy / 2.0)
        if swing_poly.intersection(f_poly).area > float(R["door_swing_overlap_max_mm2"]):
            errs.append(f"[{op['storey_id']}] Cánh cửa {op['id']} mở quẹt vào thiết bị {fx['id']} ({fx['sku']})")
    return errs


def _door_swing_polygon(wall: dict, op: dict, leaf_w_mm: float) -> Point:
    x1, y1 = wall["start_mm"]
    x2, y2 = wall["end_mm"]
    yaw = math.atan2(y2 - y1, x2 - x1)
    ux, uy = math.cos(yaw), math.sin(yaw)
    hx = x1 + ux * (op["offset_mm"] + leaf_w_mm * 0.5)
    hy = y1 + uy * (op["offset_mm"] + leaf_w_mm * 0.5)
    # Quarter-sweep clearance zone centered on door midpoint inside swing side
    nx, ny = (-uy, ux) if op.get("swing_dir", "in_pos") == "in_pos" else (uy, -ux)
    cx = hx + nx * (leaf_w_mm * 0.45)
    cy = hy + ny * (leaf_w_mm * 0.45)
    return Point(cx, cy).buffer(leaf_w_mm * 0.38)


def run_all_arch_checks(spec: dict, ifc_path: str = None, company_dir: str = None, rules: dict = None) -> dict:
    """Run all 6 core architectural gates (`A1..A6`) plus applicable domain gates (`D1..D4`); thresholds come from `load_design_rules`."""
    base_rules = rules or load_design_rules(company_dir)
    if spec.get("typology_id"):
        typ = resolve_typology(spec.get("typology_id"), spec.get("name", ""), company_dir)
        R = get_effective_rules_for_typology(base_rules, typ)
    else:
        R = base_rules
    cat = load_catalog(company_dir)
    cat_items = cat["items"]
    tpl = load_templates()

    results = []

    # ---- Gate A1: Space-First CellComplex Topology & Circulation ----
    a1_errors = []
    storey_cells = {}
    for st in spec.get("storeys") or []:
        if st.get("is_roof"):
            continue
        sid = st["id"]
        cinfo = build_storey_cell_complex(spec, sid)
        storey_cells[sid] = cinfo
        for ov in cinfo["overlaps"]:
            a1_errors.append(f"[{sid}] Chồng lấn phòng {ov['space_a']} & {ov['space_b']} ({ov['overlap_m2']} m²)")
        unreach = check_storey_circulation(cinfo, spec, sid)
        for ur in unreach:
            a1_errors.append(f"[{sid}] Phòng '{ur}' bị cô lập hoặc phải đi xuyên qua WC")

    a1_errors.extend(stair_hall_passage_issues(spec, R))
    results.append({
        "gate": "A1_topology_and_circulation",
        "title": "Bảo toàn diện tích phân hoạch CellComplex & Lưu thông không gian",
        "ok": len(a1_errors) == 0,
        "issues": a1_errors,
        "summary": f"Đã kiểm {len(storey_cells)} tầng sử dụng: 0 chồng lấn, lưu thông hợp lệ." if not a1_errors else "; ".join(a1_errors),
    })

    # ---- Gate A2: Door Swing Collision & Sanitary Clearance ----
    a2_ctx = _a2_context(spec)
    a2_errors = []
    for op in spec.get("openings") or []:
        a2_errors.extend(door_swing_issues(spec, op, R, a2_ctx, cat_items))

    results.append({
        "gate": "A2_clearance_and_door_swing",
        "title": "Quét cung mở cửa 2D & Vùng thao tác thiết bị WC/Bếp",
        "ok": len(a2_errors) == 0,
        "issues": a2_errors,
        "summary": "Toàn bộ cửa mở quay không va chạm thiết bị vệ sinh/bếp." if not a2_errors else "; ".join(a2_errors),
    })

    # ---- Gate A3: Stair Geometry (2h + b & Sinh 4n+1 & Headroom >= 2100mm) ----
    a3_errors = []
    stair_notes = []
    storeys_by_id = {s["id"]: s for s in (spec.get("storeys") or [])}
    for st_item in spec.get("stairs") or []:
        n_r = int(st_item["num_risers"])
        h_r = float(st_item["riser_height_mm"])
        b_t = float(st_item["tread_depth_mm"])
        stride = 2.0 * h_r + b_t
        headroom = float(st_item.get("clear_headroom_mm", storeys_by_id[st_item["storey_id"]]["height_mm"] - R["stair_headroom_default_deduction_mm"]))
        sinh_label = "Cung Sinh (4n+1)" if (n_r % 4 == 1) else ("Số lẻ" if n_r % 2 == 1 else "Số chẵn")
        stair_notes.append(f"{st_item['id']}: {n_r} bậc ({sinh_label}), h={h_r:.1f}mm, b={b_t:.0f}mm, 2h+b={stride:.1f}mm, thông thủy={headroom:.0f}mm")
        rh, rs, hmin = R["stair_riser_mm"], R["stair_stride_2h_plus_b_mm"], float(R["stair_headroom_min_mm"])
        if not (rh["min"] <= h_r <= rh["max"]):
            a3_errors.append(f"Cầu thang {st_item['id']} chiều cao bậc h={h_r:.1f}mm ngoài ngưỡng [{rh['min']:g}, {rh['max']:g}]mm")
        if not (rs["min"] <= stride <= rs["max"]):
            a3_errors.append(f"Cầu thang {st_item['id']} sai công thức bước chân 2h+b={stride:.1f}mm (cần {rs['min']:g}..{rs['max']:g}mm)")
        if headroom < hmin:
            a3_errors.append(f"Cầu thang {st_item['id']} hụt chiều cao thông thủy ({headroom:.0f}mm < {hmin:.0f}mm)")
        a3_errors.extend(stair_fit_issues(st_item, R))
        a3_errors.extend(stair_landing_door_issues(st_item, spec, R))
        a3_errors.extend(stair_floor_landing_issues(st_item, spec, R))
        a3_errors.extend(stair_wall_clash_issues(st_item, spec))

    results.append({
        "gate": "A3_stair_and_headroom",
        "title": "Hình học cầu thang bộ (2h+b, bậc Sinh 4n+1 & thông thủy tối thiểu)",
        "ok": len(a3_errors) == 0,
        "issues": a3_errors,
        "summary": " | ".join(stair_notes) if not a3_errors else "; ".join(a3_errors),
    })

    # ---- Gate A4: Site Boundary & Setback Envelope ----
    a4_errors = []
    site = spec["site"]
    W, D = float(site["width_mm"]), float(site["depth_mm"])
    rear_sb = float(site.get("rear_setback_mm", 0))
    front_sb = float(site.get("front_setback_mm", 0))
    e = float(R["site_envelope_tolerance_mm"])
    allowed_env = box(-e, front_sb - e, W + e, D - rear_sb + e)

    for w in spec.get("walls") or []:
        if w.get("allow_courtyard_boundary"):
            continue
        for pt in (w["start_mm"], w["end_mm"]):
            if not allowed_env.contains(Point(pt[0], pt[1])):
                a4_errors.append(f"Tường thân nhà {w['id']} tại {pt} vượt ngoài chỉ giới xây dựng cho phép")
                break

    results.append({
        "gate": "A4_site_envelope",
        "title": "Kiểm ranh đất & khoảng lùi xây dựng theo thông số đầu vào",
        "ok": len(a4_errors) == 0,
        "issues": a4_errors,
        "summary": f"Thân nhà nằm trọn trong khổ xây dựng ({W/1000:.1f}m x {(D-rear_sb)/1000:.1f}m, chừa sân sau {rear_sb/1000:.1f}m)." if not a4_errors else "; ".join(a4_errors),
    })

    # ---- Gate A5: Tropical Climate (Daylight, Blind Rooms & West Sun) ----
    clim = evaluate_tropical_climate(spec, cat, rules=R)
    a5_errors = [f"Phòng thiếu sáng tự nhiên (Phòng mù): {r}" for r in clim["blind_rooms"]] + clim["west_sun_warnings"]
    low = [f"Phòng có tỉ lệ kính/sàn dưới {float(R['daylight_wfr_min']):.0%}: {r}" for r in clim["low_wfr_rooms"]]
    a5_errors += low if R["daylight_wfr_below_min_fails"] else [x + " (cảnh báo, không tính trượt)" for x in low]
    results.append({
        "gate": "A5_tropical_climate",
        "title": "Vi khí hậu nhiệt đới Việt Nam (Không phòng mù, Thông gió giếng trời & Chắn nắng)",
        "ok": clim["ok"],
        "issues": a5_errors,
        "summary": f"0 phòng mù ({len(clim['room_daylight_metrics'])} phòng chính đều đủ sáng qua mặt tiền/giếng trời/sân sau)." if clim["ok"] else "; ".join(a5_errors),
    })

    # ---- Gate A6: IFC4 Reopen Round-trip, buildingSMART IDS (`ifctester`) & MEP Port Rough-in ----
    a6_errors = []
    ids_summary = "skipped (no ifc_path)"
    shafts = spec.get("mep_shafts") or []

    # Check sanitary rough-in & distance to vertical wet shaft
    for fx in spec.get("fixtures") or []:
        fsku = cat_items.get(fx["sku"], {})
        if fsku.get("category") == "sanitary":
            if "rough_in_mm" in fx and fx["rough_in_mm"] != fsku.get("rough_in_mm", fx["rough_in_mm"]):
                a6_errors.append(f"Thiết bị {fx['id']} ({fx['sku']}) sai tâm thoát sàn rough-in ({fx['rough_in_mm']}mm != catalog {fsku.get('rough_in_mm')}mm)")
            if fsku.get("drain_type") == "unknown" or fx.get("rough_in_mm") == "unknown":
                a6_errors.append(f"Thiết bị {fx['id']} chưa rõ chuẩn thoát nước rough-in")
            if shafts:
                px, py, _ = fx["pos_mm"]
                min_dist = min(
                    math.hypot(px - (sh["rect_mm"][0] + sh["rect_mm"][2] / 2.0), py - (sh["rect_mm"][1] + sh["rect_mm"][3] / 2.0))
                    for sh in shafts
                )
                far = float(R["wet_fixture_to_shaft_max_mm"])
                if min_dist > far:
                    a6_errors.append(f"Thiết bị {fx['id']} cách hộp kỹ thuật quá xa ({min_dist:.0f}mm > {far:.0f}mm, khó đảm bảo độ dốc ống thoát >= 2%)")

    if ifc_path and os.path.isfile(ifc_path):
        reopened = ifcopenshell.open(ifc_path)
        all_roots = reopened.by_type("IfcRoot")
        guids = [r.GlobalId for r in all_roots]
        if len(guids) != len(set(guids)):
            a6_errors.append("Phát hiện trùng lặp IFC GlobalId khi đọc lại tệp IFC4!")
        ids_obj = ifctester.open(tpl["ids_path"])
        ids_obj.validate(reopened)
        passed_specs = sum(1 for sp_rule in ids_obj.specifications if sp_rule.status)
        total_specs = len(ids_obj.specifications)
        ids_summary = f"IFC4 reopen OK ({len(all_roots)} IfcRoot, GUID duy nhất), IDS {passed_specs}/{total_specs} PASS"
        if passed_specs != total_specs:
            a6_errors.append(f"Trượt kiểm định buildingSMART IDS ({passed_specs}/{total_specs})")

    results.append({
        "gate": "A6_ifc_ids_and_mep_ports",
        "title": "Toàn vẹn chuẩn OpenBIM IFC4, Kiểm định IDS & Cổng thoát nước MEP",
        "ok": len(a6_errors) == 0,
        "issues": a6_errors,
        "summary": ids_summary if not a6_errors else "; ".join(a6_errors),
    })

    # ---- Gate A8: load-based preliminary structural sizing (re-derived independently of the sizing step) ----
    from .struct_presize import verify_structural_presize
    if spec.get("columns"):
        results.append(verify_structural_presize(spec))
        # ---- Gate C1: architecture <-> structure coordination (columns through glazing, clear height under beams)
        from .coordination import verify_coordination
        results.append(verify_coordination(spec, R))
    # ---- Gate H1: high-rise life safety & occupant-load sanitary provision (fire engineer / lead architect)
    from .life_safety import applies as _ls_applies, verify_life_safety
    if _ls_applies(spec):
        results.append(verify_life_safety(spec, R))

    # ---- Gates M1/P1: MEP design loads per space & space programme (data-driven, mep_design_loads_vn.json)
    from .mep_loads import verify_mep_loads, verify_space_program
    if spec.get("elec_devices"):
        results.append(verify_mep_loads(spec, company_dir))
    if spec.get("spaces"):
        results.append(verify_space_program(spec, company_dir))

    # ---- Gate A7: Bespoke Interior Studio Ergonomics & Wheelchair Clearance (when `interior_studio` is enabled) ----
    from .interior_studio import verify_interior_ergonomics_gate
    a7_res = verify_interior_ergonomics_gate(spec, company_dir=company_dir)
    if a7_res is not None:
        results.append(a7_res)

    # ---- Domain Gates D1..D5 (for active modular subsystems / typology profiles) ----
    results.extend(verify_domain_gates(spec, company_dir=company_dir))

    passed = sum(1 for r in results if r["ok"])
    return {
        "passed": passed,
        "total": len(results),
        "all_ok": passed == len(results),
        "results": results,
    }

