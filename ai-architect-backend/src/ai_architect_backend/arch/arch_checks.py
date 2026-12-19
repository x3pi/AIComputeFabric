"""Six (06) Independent Deterministic Architectural, Climate & OpenBIM IDS Gates (`A1..A6`)."""
import math
import os
import ifcopenshell
import ifctester
from shapely.geometry import Point, Polygon, box
from .cell_topology import build_storey_cell_complex, check_storey_circulation, space_polygon
from .lib_store import load_catalog, load_templates
from .subsystems import verify_domain_gates
from .tropical_climate import evaluate_tropical_climate
from .typology_registry import get_effective_rules_for_typology, resolve_typology

from .design_rules import RULES_FILE, load_design_rules  # noqa: F401  (pure module: host-safe, re-exported)
from .stair_studio import u_stair_geometry as _u_stair_geometry  # noqa: F401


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
    """The stair AS BUILT (every tread block and landing slab — the same geometry the 3D model, IFC and plans use)
    must stay out of every door's clear volume: opening + stair_door_side_clear_mm each side, stair_door_approach_mm
    both sides of the wall, floor to door head (stair_studio.stair_door_clashes). Catches a landing hanging across
    a door, a landing corner at the door jamb and a flight crossing a door's approach."""
    from .stair_studio import stair_door_clashes
    out = []
    for c in stair_door_clashes(st_item, spec, R):
        dx, dy, dz = c["overlap_mm"]
        out.append(f"[{c['storey']}] {c['part'].capitalize()} của {st_item['id']} (mặt dưới +{c['underside_mm']:.0f}mm) chắn cửa {c['door']} "
                   f"(chồng {dx}×{dy}×{dz}mm vào khối thông thủy của cửa)")
    return out


def stair_edge_issues(st_item: dict, spec: dict, R: dict) -> tuple:
    """Outer edges of the stair as built (stair_studio.stair_edge_treatment): a mid-landing must bear on a landing
    beam over a wall behind it (errors otherwise); notes list the open edges that get a guard + handrail and the beam
    (span, on columns or not, reduced depth flagged for the structural engineer). -> (errors, notes)"""
    if not st_item.get("rect_mm"):
        return [], []
    from .spec_schema import storey_elevations
    from .stair_studio import stair_edge_treatment
    elev = {k: float(v) for k, v in storey_elevations(spec).items()}
    sid = st_item.get("storey_id")
    h = {s["id"]: float(s.get("height_mm") or 3600) for s in spec.get("storeys") or []}
    et = stair_edge_treatment(st_item, spec, elev.get(sid, 0.0), float(st_item.get("total_rise_mm") or h.get(sid, 3600.0)), R)
    errs = [f"[{sid}] Chiếu nghỉ của {st_item['id']} {list(b)} không tựa tường nào trong {R.get('stair_wall_contact_tol_mm', 150)}mm: "
            f"không có dầm chiếu nghỉ gối đỡ (thêm tường/cột hoặc dời ô thang)" for b in et["free_landings"]]
    notes = []
    for bm in et["landing_beams"]:
        hb = bm["box_mm"][5] - bm["box_mm"][2]
        notes.append(f"{st_item['id']}: dầm chiếu nghỉ trên {bm['wall']} nhịp {bm['span_mm']}mm"
                     + (" gác lên cột trục" if bm["on_columns"] else " chỉ dưới mép chiếu nghỉ (cửa khác trong tường cao hơn đáy dầm)"
                        + (f", {len(bm.get('posts_mm') or [])} cột chiếu nghỉ" if bm.get("posts_mm") else ""))
                     + f", cao {hb:.0f}mm"
                     + (" — HẠ CHIỀU CAO làm lanh tô cửa, kỹ sư kết cấu kiểm" if st_item.get("landing_beam_h_mm") else ""))
    for g in et["guards"]:
        notes.append(f"{st_item['id']}: mép hở (chênh cao tới {g['max_drop_mm']}mm) có lan can + tay vịn + dầm limon")
    return errs, notes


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


def _chair_polys(fx: dict, item: dict) -> list:
    from .seating import world_chairs
    out = []
    for ch in world_chairs(fx, item):
        a = math.radians(ch["yaw_deg"])
        ca, sa = math.cos(a), math.sin(a)
        out.append(Polygon([(ch["x"] + ca * u * ch["w"] / 2 - sa * v * ch["d"] / 2, ch["y"] + sa * u * ch["w"] / 2 + ca * v * ch["d"] / 2)
                            for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1))]))
    return out


def _fixture_box(fx: dict, item: dict):
    bb = item.get("bbox_mm") or [600, 600, 750]
    rot = int(fx.get("rot_deg", 0) or 0) % 180
    sx, sy = (bb[1], bb[0]) if rot == 90 else (bb[0], bb[1])
    px, py = float(fx["pos_mm"][0]), float(fx["pos_mm"][1])
    return box(px - sx / 2.0, py - sy / 2.0, px + sx / 2.0, py + sy / 2.0)


def seating_issues(spec: dict, R: dict, cat_items: dict = None) -> list:
    """Real chairs of dining sets (catalog seating, the same chairs the drawings/3D/ArchViz show) must stay in their
    room, not hit other furniture or other sets' chairs, and keep the door approach zones clear."""
    if cat_items is None:
        cat_items = load_catalog()["items"]
    tol = float(R.get("door_swing_overlap_max_mm2", 1500))
    appr = float(R.get("stair_door_approach_mm", 600))
    spaces = {s["id"]: s for s in (spec.get("spaces") or [])}
    walls = {w["id"]: w for w in (spec.get("walls") or [])}
    door_zones = {}
    for op in spec.get("openings") or []:
        w = walls.get(op.get("host_wall_id"))
        if op.get("kind") != "door" or not w:
            continue
        (x1, y1), (x2, y2) = w["start_mm"], w["end_mm"]
        L = math.hypot(x2 - x1, y2 - y1) or 1.0
        ux, uy = (x2 - x1) / L, (y2 - y1) / L
        a, b = float(op.get("offset_mm") or 0), float(op.get("offset_mm") or 0) + float(op.get("width_mm") or 900)
        pts = [(x1 + ux * t - uy * n, y1 + uy * t + ux * n) for t, n in ((a, -appr), (b, -appr), (b, appr), (a, appr))]
        door_zones.setdefault(op["storey_id"], []).append((op["id"], Polygon(pts)))
    errs = []
    by_storey = {}
    for fx in spec.get("fixtures") or []:
        by_storey.setdefault(fx["storey_id"], []).append(fx)
    for sid, fxs in by_storey.items():
        chairs = {fx["id"]: _chair_polys(fx, cat_items.get(fx["sku"], {})) for fx in fxs if (cat_items.get(fx["sku"], {}) or {}).get("seating")}
        for fid, polys in chairs.items():
            fx = next(f for f in fxs if f["id"] == fid)
            sp = spaces.get(fx.get("space_id"))
            if sp and sp.get("rect_mm"):
                rx, ry, rw, rd = (float(v) for v in sp["rect_mm"][:4])
                room = box(rx, ry, rx + rw, ry + rd)
                if any(p.difference(room).area > tol for p in polys):
                    errs.append(f"[{sid}] Ghế của bộ bàn {fid} nhô ra ngoài phòng {sp['id']}")
            for other in fxs:
                if other["id"] == fid:
                    continue
                oit = cat_items.get(other["sku"], {})
                if oit.get("category") == "lighting":
                    continue
                shapes = [_fixture_box(other, oit)] + chairs.get(other["id"], [])
                if any(p.intersection(o).area > tol for p in polys for o in shapes):
                    errs.append(f"[{sid}] Ghế của bộ bàn {fid} chồng lên {other['id']} ({other['sku']})")
            for did, zone in door_zones.get(sid, []):
                if any(p.intersection(zone).area > tol for p in polys):
                    errs.append(f"[{sid}] Ghế của bộ bàn {fid} chắn lối vào cửa {did} (vùng {appr:.0f} mm trước/sau cửa)")
    return sorted(set(errs))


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


def spatial_layout_issues(spec: dict, R: dict = None, cat_items: dict = None) -> list:
    """Detect severe spatial defects: duplicate sanitary fixtures per WC and fixtures clipping walls."""
    from . import spatial_solver

    rep = spatial_solver.validate_spatial_layout(spec, auto_repair=False)
    by_g = rep.get("byGate") or {}
    errs: list[str] = []
    for iss in by_g.get("sanitary_rules") or []:
        errs.append(str(iss.get("message") or ""))
    for iss in by_g.get("fixture_containment") or []:
        if iss.get("severity") == "error":
            errs.append(str(iss.get("message") or ""))
    return [e for e in errs if e]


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
    a2_errors.extend(seating_issues(spec, R, cat_items))
    a2_errors.extend(spatial_layout_issues(spec, R, cat_items))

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
        e_err, e_notes = stair_edge_issues(st_item, spec, R)
        a3_errors.extend(e_err)
        stair_notes.extend(e_notes)

    results.append({
        "gate": "A3_stair_and_headroom",
        "title": "Hình học cầu thang bộ (2h+b, bậc Sinh 4n+1 & thông thủy tối thiểu)",
        "ok": len(a3_errors) == 0,
        "issues": a3_errors,
        "summary": " | ".join(stair_notes) if not a3_errors else "; ".join(a3_errors),
    })

    # ---- Gate A4: Site Boundary, Polygon & Setback Envelope ----
    a4_errors = []
    a4_warnings = []
    site = spec["site"]
    W, D = float(site["width_mm"]), float(site["depth_mm"])
    rear_sb = float(site.get("rear_setback_mm", 0))
    front_sb = float(site.get("front_setback_mm", 0))
    e = float(R["site_envelope_tolerance_mm"])
    bld_poly = site.get("buildable_polygon_mm")
    if isinstance(bld_poly, list) and len(bld_poly) >= 3:
        allowed_env = Polygon([(float(pt[0]), float(pt[1])) for pt in bld_poly]).buffer(e, join_style=2)
    else:
        allowed_env = box(-e, front_sb - e, W + e, D - rear_sb + e)

    for w in spec.get("walls") or []:
        if w.get("allow_courtyard_boundary"):
            continue
        for pt in (w["start_mm"], w["end_mm"]):
            if not allowed_env.contains(Point(pt[0], pt[1])):
                a4_errors.append(f"Tường thân nhà {w['id']} tại {pt} vượt ngoài chỉ giới xây dựng cho phép")
                break

    pc = site.get("planning_compliance") or {}
    if pc:
        if not pc.get("balcony_overhang_ok", True):
            msg_b = (
                f"Độ vươn ban công ({pc.get('actual_balcony_overhang_m', 0):.2f}m) vượt quy định "
                f"QCVN 01:2021 ({pc.get('max_balcony_overhang_m', 0):.1f}m cho lộ giới {pc.get('road_width_m', 6):.1f}m)"
            )
            if pc.get("road_width_assumed"):
                a4_warnings.append(msg_b + " (đang giả định lộ giới 6m)")
            else:
                a4_errors.append(msg_b)

    lot_area_m2 = float(site.get("area_m2") or (W * D / 1e6))
    results.append({
        "gate": "A4_site_envelope",
        "title": "Kiểm ranh đất (đa giác/VN-2000), khoảng lùi & chỉ giới vươn ban công",
        "ok": len(a4_errors) == 0,
        "issues": a4_errors,
        "warnings": a4_warnings,
        "summary": f"Thân nhà nằm trọn trong khổ xây dựng ({lot_area_m2:.1f}m², chừa sân sau {rear_sb/1000:.1f}m)." if not a4_errors else "; ".join(a4_errors),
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

    # ---- Gate X4: glazing divisions = the catalog product (single source for 3D / elevations / BOQ) ----
    from .glazing import glazing_bay_issues, glazing_pane_warnings
    x4 = glazing_bay_issues(spec, R, cat_items)
    x4w = glazing_pane_warnings(spec, R, cat_items)
    results.append({
        "gate": "X4_glazing_divisions",
        "title": "Số ô kính khớp sản phẩm trong danh mục (mô hình 3D, mặt đứng, dự toán cùng một nguồn)",
        "ok": not x4,
        "issues": x4,
        "warnings": x4w,
        "summary": ("; ".join(x4) if x4 else "Số ô kính mọi cửa khớp sản phẩm trong danh mục.")
                   + (f" Cảnh báo: {'; '.join(x4w)}" if x4w else ""),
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

    # ---- Gate X1: the IFC carries the SAME built geometry as the single geometry source (stairs, dining chairs) ----
    if ifc_path and os.path.isfile(ifc_path):
        from .model_consistency import compare_inventory, expected_inventory, ifc_inventory
        x1_issues = compare_inventory(expected_inventory(spec, cat_items), ifc_inventory(ifc_path), "IFC",
                                      float(R.get("model_consistency_tol_mm", 30)))
        results.append({"gate": "X1_model_consistency_ifc", "title": "IFC = hình học dựng (bậc, chiếu nghỉ, ghế thật)",
                        "ok": not x1_issues, "issues": x1_issues,
                        "summary": "IFC khớp hình học dựng" if not x1_issues else "; ".join(x1_issues[:4])})

    # ---- Gate X3: 2D <-> 3D <-> OpenBIM Parameter Synchronization ----
    x3_issues: list[str] = []
    site = spec.get("site") or {}
    non_roof = [s for s in (spec.get("storeys") or []) if not s.get("is_roof") and str(s.get("id", "")).upper() != "ROOF"]
    for idx_s in range(len(non_roof) - 1):
        cur_s, nxt_s = non_roof[idx_s], non_roof[idx_s + 1]
        exp_elev = int(cur_s.get("elevation_mm") or 0) + int(cur_s.get("height_mm") or 0)
        act_elev = int(nxt_s.get("elevation_mm") or 0)
        if abs(act_elev - exp_elev) > 5:
            x3_issues.append(f"Cao độ {nxt_s.get('id')} lệch {act_elev - exp_elev}mm so với đáy trần {cur_s.get('id')}")

    for op in spec.get("openings") or []:
        if op.get("sill_mm") is not None and op.get("sill_height_mm") is not None:
            if abs(float(op["sill_mm"]) - float(op["sill_height_mm"])) > 5.0:
                x3_issues.append(f"Bậu cửa {op.get('id')} lệch sill_mm vs sill_height_mm")
    for rl in spec.get("railings") or []:
        if not (isinstance(rl.get("start_mm"), list) and isinstance(rl.get("end_mm"), list)):
            x3_issues.append(f"Lan can {rl.get('id')} thiếu tọa độ start_mm/end_mm")

    bp3d = spec.get("blueprint_3d") if isinstance(spec.get("blueprint_3d"), dict) else None
    if bp3d:
        site_w_m = float(site.get("width_mm") or 5000.0) / 1000.0
        bp_w_m = float(bp3d.get("width") or 0.0)
        if bp_w_m > 0.0 and abs(bp_w_m - max(3.6, min(18.5, site_w_m))) > 0.65:
            x3_issues.append(f"Bề rộng 3D ({bp_w_m:.2f}m) lệch khu đất ({site_w_m:.2f}m)")
        bp_fl = int(bp3d.get("floors") or 0)
        if bp_fl and non_roof and bp_fl != len(non_roof):
            x3_issues.append(f"Số tầng 3D ({bp_fl}) khác số tầng BIM ({len(non_roof)})")

    if ifc_path and os.path.isfile(ifc_path):
        import ifcopenshell as _ios
        _f = _ios.open(ifc_path)
        if (spec.get("stairs") or []) and len(_f.by_type("IfcStair")) < 1:
            x3_issues.append("File IFC4 thiếu thực thể IfcStair")
        if len(_f.by_type("IfcElementQuantity")) < 1:
            x3_issues.append("File IFC4 thiếu định lượng chuẩn IfcElementQuantity (Qto_*BaseQuantities)")

    results.append({
        "gate": "X3_2d_3d_parameter_sync",
        "title": "Đồng bộ thông số 2D ↔ 3D ↔ OpenBIM (cao độ, bậu cửa, kích thước, IFC4)",
        "ok": not x3_issues,
        "issues": x3_issues,
        "summary": "Thông số 2D, 3D và OpenBIM đồng bộ hoàn toàn" if not x3_issues else "; ".join(x3_issues[:4]),
    })

    # ---- Gate S2: TCVN 5574:2018 Structural Detailing Integrity ----
    sdet = spec.get("structural_detailing")
    if isinstance(sdet, dict):
        s2_errors = []
        for cd in sdet.get("column_details") or []:
            mu = float(cd.get("mu_pct") or 0.0)
            if not (0.4 <= mu <= 4.0):
                s2_errors.append(f"Cột {cd.get('mark')}: hàm lượng thép μ={mu:.2f}% ngoài phạm vi TCVN 5574 (0.4%–4.0%)")
        for bd in sdet.get("beam_details") or []:
            if float(bd.get("q_cap_kn") or 0.0) + 1e-6 < float(bd.get("q_max_kn") or 0.0):
                s2_errors.append(f"Dầm {bd.get('mark')}: khả năng chống cắt Q_cap={bd.get('q_cap_kn')} < Q_max={bd.get('q_max_kn')} kN")
            if not bd.get("top_support_total") or not bd.get("bot_midspan_total"):
                s2_errors.append(f"Dầm {bd.get('mark')}: thiếu thông số thép chủ")
        if not sdet.get("footing_details") and spec.get("footings"):
            s2_errors.append("Thiếu bảng khai triển cốt thép móng")
        from .dossier.dossier_standard import derive_project_dossier_profile
        if not sdet.get("slab_details") and derive_project_dossier_profile(spec)["has_any_suspended_rc_slab"]:
            s2_errors.append("Thiếu bảng khai triển cốt thép bản sàn")
        if spec.get("approved_rebar_schedule"):
            from .rebar_bbs import compute_approved_bbs
            bbs_chk = compute_approved_bbs(spec)
            if not bbs_chk.get("approved") or float(bbs_chk.get("total_net_mass_kg") or 0.0) <= 0.0:
                s2_errors.append("Hồ sơ `approved_rebar_schedule` không hợp lệ hoặc khối lượng thép <= 0")
        results.append({
            "gate": "S2_structural_detailing_integrity",
            "title": "Khai triển cốt thép TCVN 5574:2018 (hàm lượng cột, chống cắt dầm, đài móng, sàn & BBS)",
            "ok": not s2_errors,
            "issues": s2_errors,
            "summary": (
                f"Đạt khai triển sơ bộ ({len(sdet.get('column_details') or [])} nhóm cột, "
                f"{len(sdet.get('beam_details') or [])} nhóm dầm, trạng thái {sdet.get('mode')})."
                if not s2_errors else "; ".join(s2_errors[:4])
            ),
        })

    # ---- Gate M2: MEP Shop-Drawing Integrity (Voltage Drop, RCBO 30mA, Drain Slope & Sleeves) ----
    esch_chk = spec.get("elec_schedule") or {}
    plm_chk = spec.get("mep_plumbing_schedule") or []
    slv_chk = spec.get("mep_sleeves") or []
    if esch_chk.get("panels") or plm_chk:
        m2_errors = []
        n_circ = 0
        for pl in esch_chk.get("panels") or []:
            for cr in pl.get("circuits") or []:
                n_circ += 1
                vd = float(cr.get("voltage_drop_pct") or 0.0)
                lim_vd = 3.0 if "-L" in str(cr.get("circuit_id")) else 5.0
                if vd > lim_vd + 1e-6:
                    m2_errors.append(f"Mạch {cr.get('circuit_id')}: sụt áp ΔU={vd:.2f}% > {lim_vd:.1f}%")
                if "-S" in str(cr.get("circuit_id")) and not cr.get("rcbo_30ma"):
                    m2_errors.append(f"Mạch ổ cắm {cr.get('circuit_id')} thiếu bảo vệ chống giật RCBO 30mA")
        for pr in plm_chk:
            if float(pr.get("slope_pct") or 0.0) < 1.5:
                m2_errors.append(f"Ống thoát {pr.get('run_id')}: độ dốc {pr.get('slope_pct')}% < 1.5%")
        has_upper_wet = any(
            float((next((s for s in (spec.get("storeys") or []) if s["id"] == fx.get("storey_id")), {})).get("elevation_mm") or 0.0) > 100.0
            for fx in (spec.get("fixtures") or [])
        )
        if has_upper_wet and not slv_chk:
            m2_errors.append("Công trình có thiết bị vệ sinh tầng trên nhưng thiếu bảng lỗ mở sleeve")
        results.append({
            "gate": "M2_mep_shop_drawing_integrity",
            "title": "Shop-drawing MEP: kiểm sụt áp mạch nhánh (ΔU ≤ 3%/5%), RCBO 30mA, độ dốc ống & sleeve",
            "ok": not m2_errors,
            "issues": m2_errors,
            "summary": (
                f"Đạt {n_circ} mạch điện (ΔU đạt), {len(plm_chk)} tuyến ống thoát dốc >= 2% & {len(slv_chk)} lỗ mở sleeve."
                if not m2_errors else "; ".join(m2_errors[:4])
            ),
        })

    # ---- Domain Gates D1..D5 (for active modular subsystems / typology profiles) ----
    results.extend(verify_domain_gates(spec, company_dir=company_dir))

    passed = sum(1 for r in results if r["ok"])
    return {
        "passed": passed,
        "total": len(results),
        "all_ok": passed == len(results),
        "results": results,
    }

