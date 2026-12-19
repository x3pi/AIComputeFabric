"""Deterministic Agent-First Architectural Design Sanity Auditor (`S1..S8`).

Pure Python + Shapely (zero Blender imports). Runs identically on:
  - Full OpenBIM `design_spec.json` (`audit_design_sanity`)
  - Pre-design 2D `spatial_layout_contract.json` (`audit_contract_sanity_2d`)

Catches common absurd architectural, ergonomic & multi-storey errors before rendering or handover
(aligned with TCVN/QCVN 04:2021, QCVN 10:2014, NKBA, Neufert, Solibri SOL/176 & SOL/208, ISO 21542):
  - `S1_wall_anchor`: floating mirrors/vanities/toilets/beds/wardrobes or backing into doors/low windows.
  - `S2_front_approach_clearance`: fixtures facing walls or blocked in front (e.g., toilet behind vanity).
  - `S3_door_to_fixture_reachability`: fixtures unreachable from the room door due to obstacle blocking.
  - `S4_door_swing_clear`: hinged door swings, door-to-door/stair clashes, and latch-side pinch zones.
  - `S5_no_dead_voids`: sealed unallocated dead spaces (`>= 0.35 m²`) wasted between WC and adjacent rooms.
  - `S6_sanitary_and_privacy`: WC fixture uniqueness, minimum size, no exterior floor-level doors.
  - `S7_fixture_overlap_containment`: TRUE 3D pairwise overlaps, room containment & cramped aisles.
  - `S8_habitability_and_stacking`: QCVN 04 bedroom area/daylight, WC-over-kitchen/altar stacking ban,
    living TV-sofa sightline & viewing distance, and barrier-free Ø1500mm wheelchair turning circle (`QCVN 10`).
"""
from __future__ import annotations

import math
from typing import Any

from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

from . import bim_families
from .enclosure_solver import solve_shower_enclosure
from .lib_store import load_catalog

_OUTDOOR_KINDS = frozenset({"courtyard", "balcony", "terrace", "frontyard", "yard", "porch"})
_EXEMPT_ANCHOR_SUBTYPES = frozenset({"sofa", "armchair", "dining", "shower", "elevator", "lighting"})
_EXEMPT_OBSTACLE_CATS = frozenset({"lighting"})


def _overlap_1d(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def _poly_parts(geom) -> list[Polygon]:
    if geom is None or geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom]
    if hasattr(geom, "geoms"):
        out: list[Polygon] = []
        for g in geom.geoms:
            out.extend(_poly_parts(g))
        return out
    return []


def _rect_poly(x0: float, y0: float, x1: float, y1: float) -> Polygon:
    return box(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


def _fixture_footprint_poly(fx: dict[str, Any], cat_items: dict[str, Any]) -> Polygon:
    """TRUE 3D mesh footprint polygon matching `blender_interior.py` (includes nightstands/chairs/stools/coffee tables)."""
    return Polygon(bim_families.fixture_world_footprint_pts_mm(fx, cat_items))


def _oriented_rect_poly(
    cx: float,
    cy: float,
    axis_ux: float,
    axis_uy: float,
    depth_mm: float,
    width_mm: float,
) -> Polygon:
    """Rectangle starting at `(cx, cy)` extending `depth_mm` along `(axis_ux, axis_uy)` and `±width_mm/2` perpendicular."""
    nx, ny = -axis_uy, axis_ux
    hw = width_mm * 0.5
    return Polygon([
        (cx - nx * hw, cy - ny * hw),
        (cx + nx * hw, cy + ny * hw),
        (cx + axis_ux * depth_mm + nx * hw, cy + axis_uy * depth_mm + ny * hw),
        (cx + axis_ux * depth_mm - nx * hw, cy + axis_uy * depth_mm - ny * hw),
    ])


def _door_sector_poly(
    hinge_x: float,
    hinge_y: float,
    dir_ux: float,
    dir_uy: float,
    normal_x: float,
    normal_y: float,
    radius_mm: float,
    steps: int = 12,
) -> Polygon:
    pts = [(hinge_x, hinge_y)]
    for i in range(steps + 1):
        ang = (math.pi * 0.5) * (i / float(steps))
        ca, sa = math.cos(ang), math.sin(ang)
        pts.append((
            hinge_x + (dir_ux * ca + normal_x * sa) * radius_mm,
            hinge_y + (dir_uy * ca + normal_y * sa) * radius_mm,
        ))
    return Polygon(pts)


def _resolve_inward_swing_dir(
    p1: tuple[float, float],
    p2: tuple[float, float],
    ux: float,
    uy: float,
    op: dict[str, Any],
    indoor_rects: list[Polygon],
) -> str:
    """Return explicit `swing_dir` ('in_pos'|'in_neg') pointing toward the indoor room when missing."""
    raw = str(op.get("swing_dir") or "").strip().lower()
    if raw in ("in_pos", "in_neg"):
        return raw
    mx, my = 0.5 * (p1[0] + p2[0]), 0.5 * (p1[1] + p2[1])
    pt_pos = Point(mx - uy * 450.0, my + ux * 450.0)
    pt_neg = Point(mx + uy * 450.0, my - ux * 450.0)
    in_pos = any(r.contains(pt_pos) for r in indoor_rects)
    in_neg = any(r.contains(pt_neg) for r in indoor_rects)
    if in_pos and not in_neg:
        return "in_pos"
    if in_neg and not in_pos:
        return "in_neg"
    return "in_pos"


def _openings_on_storey(spec: dict[str, Any], sid: str, cat_items: dict[str, Any]) -> list[dict[str, Any]]:
    walls = {str(w["id"]): w for w in (spec.get("walls") or []) if isinstance(w, dict) and w.get("id") and w.get("storey_id") == sid}
    indoor_rects = [
        box(float(s["rect_mm"][0]) - 20.0, float(s["rect_mm"][1]) - 20.0, float(s["rect_mm"][0]) + float(s["rect_mm"][2]) + 20.0, float(s["rect_mm"][1]) + float(s["rect_mm"][3]) + 20.0)
        for s in (spec.get("spaces") or [])
        if isinstance(s, dict) and s.get("storey_id") == sid and s.get("rect_mm") and str(s.get("kind") or "").lower() not in _OUTDOOR_KINDS
    ]
    out: list[dict[str, Any]] = []
    for op in spec.get("openings") or []:
        if not isinstance(op, dict) or op.get("storey_id") != sid:
            continue
        w = walls.get(str(op.get("host_wall_id") or ""))
        if not w:
            continue
        (ax, ay), (bx, by) = [float(v) for v in w["start_mm"][:2]], [float(v) for v in w["end_mm"][:2]]
        wlen = math.hypot(bx - ax, by - ay) or 1.0
        ux, uy = (bx - ax) / wlen, (by - ay) / wlen
        off = float(op.get("offset_mm") or 0.0)
        dw = float(op.get("width_mm") or 800.0)
        sill = float(op.get("sill_height_mm") if op.get("sill_height_mm") is not None else (op.get("sill_mm") if op.get("sill_mm") is not None else (0.0 if op.get("kind") == "door" else 900.0)))
        sku = str(op.get("sku") or "")
        sku_u = sku.upper()
        sku_d = cat_items.get(sku) or {}
        leaf_w = float(sku_d.get("swing_leaf_width_mm") if sku_d.get("swing_leaf_width_mm") is not None else dw)
        p1 = (ax + ux * off, ay + uy * off)
        p2 = (ax + ux * (off + dw), ay + uy * (off + dw))
        mid = (0.5 * (p1[0] + p2[0]), 0.5 * (p1[1] + p2[1]))
        sw_base = _resolve_inward_swing_dir(p1, p2, ux, uy, op, indoor_rects)
        # Inward normal shared across the full door width regardless of hinge_side
        nx_in, ny_in = (-uy, ux) if sw_base == "in_pos" else (uy, -ux)
        sw = sw_base
        if str(op.get("hinge_side") or "") == "end":
            hx, hy, dux, duy = p2[0], p2[1], -ux, -uy
            sw = "in_neg" if sw_base == "in_pos" else "in_pos"
        else:
            hx, hy, dux, duy = p1[0], p1[1], ux, uy
        nx, ny = (-duy, dux) if sw == "in_pos" else (duy, -dux)
        is_door = str(op.get("kind") or "").lower() == "door"
        sector = None
        hinged_sector = None
        if is_door:
            is_slide = (leaf_w <= 120.0) or ("SLIDE" in sku_u)
            if is_slide:
                sector = Polygon([
                    p1,
                    p2,
                    (p2[0] + nx_in * 550.0, p2[1] + ny_in * 550.0),
                    (p1[0] + nx_in * 550.0, p1[1] + ny_in * 550.0),
                ])
            elif dw > 1600.0:
                r_leaf = min(max(650.0, leaf_w), 1050.0)
                sec_l = _door_sector_poly(p1[0], p1[1], ux, uy, nx_in, ny_in, r_leaf)
                sec_r = _door_sector_poly(p2[0], p2[1], -ux, -uy, nx_in, ny_in, r_leaf)
                band = Polygon([
                    p1,
                    p2,
                    (p2[0] + nx_in * 650.0, p2[1] + ny_in * 650.0),
                    (p1[0] + nx_in * 650.0, p1[1] + ny_in * 650.0),
                ])
                sector = unary_union([sec_l, sec_r, band])
                hinged_sector = unary_union([sec_l, sec_r])
            else:
                hinged_sector = _door_sector_poly(hx, hy, dux, duy, nx, ny, leaf_w)
                sector = hinged_sector
        out.append({
            "id": str(op.get("id") or ""),
            "kind": str(op.get("kind") or "").lower(),
            "is_door": is_door,
            "is_exterior": bool(w.get("is_exterior")),
            "sill_mm": sill,
            "width_mm": dw,
            "leaf_w_mm": leaf_w,
            "p1": p1,
            "p2": p2,
            "hinge_pt": (hx, hy),
            "latch_pt": (p1 if str(op.get("hinge_side") or "") == "end" else p2),
            "latch_dir": ((-ux, -uy) if str(op.get("hinge_side") or "") == "end" else (ux, uy)),
            "mid": mid,
            "seg": LineString([p1, p2]),
            "in_normal": (nx_in, ny_in),
            "sector": sector,
            "hinged_sector": hinged_sector,
            "swing_dir": sw_base,
            "host_wall_id": str(op.get("host_wall_id") or ""),
        })
    return out


def _is_skipped_fixture(fx: dict[str, Any], cat_items: dict[str, Any]) -> bool:
    sku_u = str(fx.get("sku") or "").upper()
    if sku_u.startswith(("MEP-ROOF-", "LIGHT-", "LIFT-")):
        return True
    fam = bim_families.get_family(sku_u, cat_items)
    if fam.get("category") in _EXEMPT_OBSTACLE_CATS or fam.get("subtype") in ("lighting", "elevator"):
        return True
    return False


def _shower_door_access_zone(fx: dict[str, Any], spec: dict[str, Any], sp: dict[str, Any]) -> tuple[Polygon, tuple[float, float]]:
    sol = solve_shower_enclosure(fx, spec, sp)
    bx0, by0, bx1, by1 = [float(v) for v in sol["bounds_mm"]]
    dside = str(sol.get("door_side") or "south")
    depth = 520.0
    if dside == "south":
        p = box(bx0 + 40.0, by0 - depth, bx1 - 40.0, by0 - 5.0)
        return p, (0.5 * (bx0 + bx1), by0 - 260.0)
    if dside == "north":
        p = box(bx0 + 40.0, by1 + 5.0, bx1 - 40.0, by1 + depth)
        return p, (0.5 * (bx0 + bx1), by1 + 260.0)
    if dside == "west":
        p = box(bx0 - depth, by0 + 40.0, bx0 - 5.0, by1 - 40.0)
        return p, (bx0 - 260.0, 0.5 * (by0 + by1))
    p = box(bx1 + 5.0, by0 + 40.0, bx1 + depth, by1 - 40.0)
    return p, (bx1 + 260.0, 0.5 * (by0 + by1))


def audit_design_sanity(
    spec: dict[str, Any],
    *,
    auto_repair: bool = False,
) -> dict[str, Any]:
    """Run deterministic architectural design sanity gates `S1..S8` on an OpenBIM `design_spec.json`."""
    cat_items = load_catalog().get("items") or {}
    repaired_rooms: list[str] = []
    elderly_mode = bool(spec.get("elderly_friendly"))

    def _run_once(target: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
        gates: dict[str, list[dict[str, Any]]] = {
            "S1_wall_anchor": [],
            "S2_front_approach_clearance": [],
            "S3_door_to_fixture_reachability": [],
            "S4_door_swing_clear": [],
            "S5_no_dead_voids": [],
            "S6_sanitary_and_privacy": [],
            "S7_fixture_overlap_containment": [],
            "S8_habitability_and_stacking": [],
        }
        spaces_by_id = {str(s["id"]): s for s in (target.get("spaces") or []) if isinstance(s, dict) and s.get("id")}
        storeys = [s for s in (target.get("storeys") or []) if isinstance(s, dict) and not s.get("is_roof") and str(s.get("id") or "").upper() != "ROOF"]
        fx_by_space: dict[str, list[dict[str, Any]]] = {}
        fx_by_storey: dict[str, list[dict[str, Any]]] = {}
        for fx in target.get("fixtures") or []:
            if not isinstance(fx, dict) or not fx.get("pos_mm"):
                continue
            sid = str(fx.get("storey_id") or "")
            fx_by_storey.setdefault(sid, []).append(fx)
            if fx.get("space_id"):
                fx_by_space.setdefault(str(fx["space_id"]), []).append(fx)

        for st in storeys:
            sid = str(st.get("id") or "")
            st_spaces = [s for s in (target.get("spaces") or []) if isinstance(s, dict) and s.get("storey_id") == sid and s.get("rect_mm")]
            indoor_spaces = [s for s in st_spaces if str(s.get("kind") or "").lower() not in _OUTDOOR_KINDS]
            ops_st = _openings_on_storey(target, sid, cat_items)

            # S5: Unallocated dead voids inside building envelope on this storey
            if len(indoor_spaces) >= 2:
                bx0 = min(float(s["rect_mm"][0]) for s in indoor_spaces)
                by0 = min(float(s["rect_mm"][1]) for s in indoor_spaces)
                bx1 = max(float(s["rect_mm"][0]) + float(s["rect_mm"][2]) for s in indoor_spaces)
                by1 = max(float(s["rect_mm"][1]) + float(s["rect_mm"][3]) for s in indoor_spaces)
                env_poly = box(bx0, by0, bx1, by1)
                covered = [
                    box(
                        float(s["rect_mm"][0]) - 65.0,
                        float(s["rect_mm"][1]) - 65.0,
                        float(s["rect_mm"][0]) + float(s["rect_mm"][2]) + 65.0,
                        float(s["rect_mm"][1]) + float(s["rect_mm"][3]) + 65.0,
                    )
                    for s in st_spaces
                ]
                for stair in target.get("stairs") or []:
                    if stair.get("storey_id") == sid and stair.get("rect_mm"):
                        sx, sy, sw, sd = [float(v) for v in stair["rect_mm"][:4]]
                        covered.append(box(sx - 65.0, sy - 65.0, sx + sw + 65.0, sy + sd + 65.0))
                for sl in target.get("slabs") or []:
                    if sl.get("storey_id") == sid:
                        for vr in sl.get("void_rects_mm") or []:
                            if isinstance(vr, (list, tuple)) and len(vr) >= 4:
                                vx, vy, vw, vd = [float(v) for v in vr[:4]]
                                covered.append(box(vx - 65.0, vy - 65.0, vx + vw + 65.0, vy + vd + 65.0))
                for sh in target.get("mep_shafts") or []:
                    if isinstance(sh, dict) and sh.get("rect_mm"):
                        vx, vy, vw, vd = [float(v) for v in sh["rect_mm"][:4]]
                        covered.append(box(vx - 65.0, vy - 65.0, vx + vw + 65.0, vy + vd + 65.0))
                diff = env_poly.difference(unary_union(covered))
                for gp in _poly_parts(diff):
                    if gp.area < 350_000.0:
                        continue
                    gx0, gy0, gx1, gy1 = gp.bounds
                    if min(gx1 - gx0, gy1 - gy0) < 240.0:
                        continue
                    gates["S5_no_dead_voids"].append({
                        "code": "DEAD_VOID_WASTE",
                        "severity": "error",
                        "storeyId": sid,
                        "rectMm": [round(gx0), round(gy0), round(gx1 - gx0), round(gy1 - gy0)],
                        "areaM2": round(gp.area / 1e6, 2),
                        "message_vi": (
                            f"[{sid}] Khoảng trống chết lãng phí mặt bằng ({(gx1-gx0)/1000:.2f}×{(gy1-gy0)/1000:.2f}m = "
                            f"{gp.area/1e6:.2f} m²) tại x=[{gx0:.0f}..{gx1:.0f}], y=[{gy0:.0f}..{gy1:.0f}]."
                        ),
                    })

            # S4 (storey-level): Hinged door-to-door swing collisions & door-to-stair collisions
            hinged_doors = [op for op in ops_st if op["is_door"] and op["hinged_sector"] is not None]
            for i in range(len(hinged_doors)):
                oa = hinged_doors[i]
                for j in range(i + 1, len(hinged_doors)):
                    ob = hinged_doors[j]
                    inter_dd = oa["hinged_sector"].intersection(ob["hinged_sector"]).area
                    if inter_dd > 12_000.0:
                        gates["S4_door_swing_clear"].append({
                            "code": "DOOR_TO_DOOR_SWING_COLLISION",
                            "severity": "error",
                            "storeyId": sid,
                            "openingId": oa["id"],
                            "otherOpeningId": ob["id"],
                            "overlapM2": round(inter_dd / 1e6, 3),
                            "message_vi": f"[{sid}] Cánh cửa `{oa['id']}` mở va chạm cánh cửa `{ob['id']}` ({inter_dd/1e6:.2f} m²).",
                        })
            st_stairs = [sr for sr in (target.get("stairs") or []) if sr.get("storey_id") == sid and sr.get("rect_mm")]
            for op in hinged_doors:
                for sr in st_stairs:
                    sx, sy, sw_s, sd_s = [float(v) for v in sr["rect_mm"][:4]]
                    sr_box = box(sx, sy, sx + sw_s, sy + sd_s)
                    inter_st = op["hinged_sector"].intersection(sr_box).area
                    if inter_st > 10_000.0:
                        gates["S4_door_swing_clear"].append({
                            "code": "DOOR_SWING_STAIR_COLLISION",
                            "severity": "error",
                            "storeyId": sid,
                            "openingId": op["id"],
                            "stairId": str(sr.get("id") or "STAIR"),
                            "overlapM2": round(inter_st / 1e6, 3),
                            "message_vi": f"[{sid}] Cánh cửa `{op['id']}` mở vướng buồng thang `{sr.get('id') or 'STAIR'}` ({inter_st/1e6:.2f} m²).",
                        })

            # S7 (storey-level): Cross-room TRUE 3D fixture overlap check
            st_fxs = [f for f in fx_by_storey.get(sid, []) if not _is_skipped_fixture(f, cat_items)]
            st_fx_polys = {str(f["id"]): _fixture_footprint_poly(f, cat_items) for f in st_fxs}
            for i in range(len(st_fxs)):
                fa = st_fxs[i]
                fid_a = str(fa["id"])
                sa = str(fa.get("space_id") or "")
                pa = st_fx_polys[fid_a]
                for j in range(i + 1, len(st_fxs)):
                    fb = st_fxs[j]
                    fid_b = str(fb["id"])
                    sb = str(fb.get("space_id") or "")
                    if sa and sb and sa == sb:
                        continue  # checked per-room below with aisle diagnostics
                    pb = st_fx_polys[fid_b]
                    inter_x = pa.intersection(pb).area
                    if inter_x > 1_000.0:
                        gates["S7_fixture_overlap_containment"].append({
                            "code": "FIXTURE_OVERLAP",
                            "severity": "error",
                            "storeyId": sid,
                            "spaceId": sa or sb,
                            "fixtureId": fid_a,
                            "otherId": fid_b,
                            "message_vi": f"[{sid}] Thiết bị `{fid_a}` chồng lấn xuyên phòng với `{fid_b}` ({inter_x/1e6:.3f} m²).",
                        })

            # Per-room sanity checks (`S1`, `S2`, `S3`, `S4`, `S6`, `S7`)
            for sp in st_spaces:
                sp_id = str(sp["id"])
                kind = str(sp.get("kind") or "").lower()
                if kind in _OUTDOOR_KINDS or kind == "void":
                    continue
                rx, ry, rw, rd = [float(v) for v in sp["rect_mm"][:4]]
                rx1, ry1 = rx + rw, ry + rd
                room_box = box(rx, ry, rx1, ry1)
                room_box_tol = box(rx - 35.0, ry - 35.0, rx1 + 35.0, ry1 + 35.0)
                room_fxs = [f for f in fx_by_space.get(sp_id, []) if not _is_skipped_fixture(f, cat_items)]
                fx_polys: dict[str, Polygon] = {str(fx["id"]): st_fx_polys.get(str(fx["id"])) or _fixture_footprint_poly(fx, cat_items) for fx in room_fxs}

                # Room touching openings
                room_ops = [op for op in ops_st if op["seg"].distance(room_box) <= 220.0]
                room_doors = [op for op in room_ops if op["is_door"]]

                # S6: WC sanitary uniqueness, exterior floor-level door ban, min size
                if kind == "wc":
                    if min(rw, rd) < 1100.0:
                        gates["S6_sanitary_and_privacy"].append({
                            "code": "WC_TOO_NARROW",
                            "severity": "error",
                            "storeyId": sid,
                            "spaceId": sp_id,
                            "message_vi": f"[{sid}] WC `{sp_id}` quá hẹp ({rw:.0f}×{rd:.0f}mm < 1100mm).",
                        })
                    role_ids: dict[str, list[str]] = {}
                    for fx in room_fxs:
                        r = bim_families.get_family(str(fx.get("sku") or ""), cat_items).get("sanitary_role")
                        if r:
                            role_ids.setdefault(r, []).append(str(fx["id"]))
                    for r, ids in role_ids.items():
                        if len(ids) > 1:
                            rv = {"toilet": "bồn cầu", "basin": "lavabo", "shower": "sen tắm"}.get(r, r)
                            gates["S6_sanitary_and_privacy"].append({
                                "code": "DUPLICATE_SANITARY",
                                "severity": "error",
                                "storeyId": sid,
                                "spaceId": sp_id,
                                "message_vi": f"[{sid}] WC `{sp_id}` có {len(ids)} {rv} ({', '.join(ids)}).",
                            })
                    for op in room_doors:
                        if op["is_exterior"] and op["sill_mm"] < 150.0:
                            gates["S6_sanitary_and_privacy"].append({
                                "code": "WC_EXTERIOR_DOOR",
                                "severity": "error",
                                "storeyId": sid,
                                "spaceId": sp_id,
                                "openingId": op["id"],
                                "message_vi": f"[{sid}] WC `{sp_id}` không được có cửa đi trực tiếp ra ngoài trời ({op['id']}).",
                            })

                # S7: Containment + Pairwise TRUE 3D overlap + Habitable cramped aisle check
                def _aisle_pair_req_mm(fa_d: dict[str, Any], fb_d: dict[str, Any]) -> float:
                    sa_u, sb_u = str(fa_d.get("sku") or "").upper(), str(fb_d.get("sku") or "").upper()
                    sub_a = str(bim_families.get_family(sa_u, cat_items).get("subtype") or "")
                    sub_b = str(bim_families.get_family(sb_u, cat_items).get("subtype") or "")
                    pair = {sub_a, sub_b}
                    if kind == "wc":
                        return 0.0  # WC clearances audited via S2/S3
                    if pair == {"tv_console", "sofa"}:
                        return 0.0  # viewing pair across living area
                    is_isl_a, is_isl_b = "ISLAND" in sa_u, "ISLAND" in sb_u
                    is_cab_a, is_cab_b = "KIT-HOME-CABINET" in sa_u, "KIT-HOME-CABINET" in sb_u
                    if (is_cab_a and (is_isl_b or sub_b == "dining")) or (is_cab_b and (is_isl_a or sub_a == "dining")):
                        return 750.0
                    if (is_isl_a and sub_b == "dining") or (is_isl_b and sub_a == "dining"):
                        return 650.0
                    if pair == {"bed", "wardrobe"} or pair == {"bed_single", "wardrobe"}:
                        return 550.0
                    if (
                        "sofa" in pair and ("armchair" in pair or "dining" in pair or "TEA-LOWTABLE" in sa_u or "TEA-LOWTABLE" in sb_u)
                    ) or (("bed" in pair or "bed_single" in pair) and "armchair" in pair):
                        return 450.0
                    return 0.0

                for i in range(len(room_fxs)):
                    fa = room_fxs[i]
                    fid_a = str(fa["id"])
                    pa = fx_polys[fid_a]
                    out_area = pa.difference(room_box_tol).area
                    if out_area > 2_000.0:
                        gates["S7_fixture_overlap_containment"].append({
                            "code": "FIXTURE_OUTSIDE_ROOM",
                            "severity": "error",
                            "storeyId": sid,
                            "spaceId": sp_id,
                            "fixtureId": fid_a,
                            "message_vi": f"[{sid}] Thiết bị `{fid_a}` ({fa.get('sku')}) lấn ra ngoài phòng `{sp_id}` ({out_area/1e6:.2f} m²).",
                        })
                    for j in range(i + 1, len(room_fxs)):
                        fb = room_fxs[j]
                        fid_b = str(fb["id"])
                        pb = fx_polys[fid_b]
                        inter = pa.intersection(pb).area
                        if inter > 1_000.0:
                            gates["S7_fixture_overlap_containment"].append({
                                "code": "FIXTURE_OVERLAP",
                                "severity": "error",
                                "storeyId": sid,
                                "spaceId": sp_id,
                                "fixtureId": fid_a,
                                "otherId": fid_b,
                                "message_vi": f"[{sid}] Thiết bị `{fid_a}` chồng lấn `{fid_b}` ({inter/1e6:.3f} m²).",
                            })
                        else:
                            min_gap = _aisle_pair_req_mm(fa, fb)
                            if min_gap > 0.0:
                                gap_mm = pa.distance(pb)
                                if 0.0 < gap_mm < min_gap:
                                    gates["S7_fixture_overlap_containment"].append({
                                        "code": "FURNITURE_CRAMPED_AISLE",
                                        "severity": "error",
                                        "storeyId": sid,
                                        "spaceId": sp_id,
                                        "fixtureId": fid_a,
                                        "otherId": fid_b,
                                        "gapMm": round(gap_mm),
                                        "minGapMm": round(min_gap),
                                        "message_vi": (
                                            f"[{sid}] Lối đi giữa `{fid_a}` và `{fid_b}` quá hẹp "
                                            f"({gap_mm:.0f}mm < {min_gap:.0f}mm)."
                                        ),
                                    })

                # S4: Door swing clearance (strict TRUE 3D footprint check)
                for op in room_doors:
                    sec = op["sector"]
                    if sec is None or sec.is_empty:
                        continue
                    for fx in room_fxs:
                        fid = str(fx["id"])
                        inter_d = sec.intersection(fx_polys[fid]).area
                        if inter_d > 4_000.0:
                            gates["S4_door_swing_clear"].append({
                                "code": "DOOR_SWING_COLLISION",
                                "severity": "error",
                                "storeyId": sid,
                                "spaceId": sp_id,
                                "openingId": op["id"],
                                "fixtureId": fid,
                                "overlapM2": round(inter_d / 1e6, 3),
                                "message_vi": f"[{sid}] Cánh cửa `{op['id']}` va chạm `{fid}` ({inter_d/1e6:.3f} m²).",
                            })
                    # Solibri SOL/208 / ISO 21542 latch-side maneuvering clearance against tall solid fixtures (h >= 1600mm)
                    if op["width_mm"] <= 1600.0 and op.get("hinged_sector") is not None:
                        lx, ly = op["latch_pt"]
                        ldx, ldy = op["latch_dir"]
                        nx_i, ny_i = op["in_normal"]
                        latch_ext = 450.0 if elderly_mode else 220.0
                        latch_zone = Polygon([
                            (lx, ly),
                            (lx + ldx * latch_ext, ly + ldy * latch_ext),
                            (lx + ldx * latch_ext + nx_i * 450.0, ly + ldy * latch_ext + ny_i * 450.0),
                            (lx + nx_i * 450.0, ly + ny_i * 450.0),
                        ])
                        for fx in room_fxs:
                            fid = str(fx["id"])
                            fh_fx = float(bim_families.fixture_bbox_mm(fx, cat_items)[2])
                            if fh_fx < 1600.0:
                                continue
                            inter_l = latch_zone.intersection(fx_polys[fid]).area
                            if inter_l > 15_000.0:
                                gates["S4_door_swing_clear"].append({
                                    "code": "DOOR_LATCH_PINCH",
                                    "severity": "error" if elderly_mode else "warning",
                                    "storeyId": sid,
                                    "spaceId": sp_id,
                                    "openingId": op["id"],
                                    "fixtureId": fid,
                                    "overlapM2": round(inter_l / 1e6, 3),
                                    "message_vi": (
                                        f"[{sid}] Tủ/thiết bị cao `{fid}` ({fh_fx:.0f}mm) ép sát cạnh tay nắm cửa `{op['id']}` "
                                        f"({inter_l/1e6:.3f} m², vi phạm khoảng thao tác {'ISO 21542 / QCVN 10' if elderly_mode else 'Solibri SOL/208'})."
                                    ),
                                })

                # S1 & S2: Wall anchor + front approach clearance
                access_targets: list[tuple[str, tuple[float, float]]] = []
                for fx in room_fxs:
                    fid = str(fx["id"])
                    sku = str(fx.get("sku") or "")
                    sku_u = sku.upper()
                    fam = bim_families.get_family(sku, cat_items)
                    sub = str(fam.get("subtype") or "")
                    bb = bim_families.fixture_bbox_mm(fx, cat_items)
                    fw, fd, fh = float(bb[0]), float(bb[1]), float(bb[2])
                    px, py = float(fx["pos_mm"][0]), float(fx["pos_mm"][1])
                    rot = float(fx.get("rot_deg") or 0.0)
                    (bx, by), (fx_u, fy_u) = bim_families.fixture_world_back_front_vecs(sku, rot)
                    back_cx, back_cy = bim_families.fixture_world_back_center_mm(fx, cat_items)
                    lx0_m, ly0_m, lx1_m, ly1_m = bim_families.fixture_local_mesh_bounds_mm(fx, cat_items)
                    l_by_front = ly0_m if by > 0 else ly1_m
                    rad_f = math.radians(rot)
                    ca_f, sa_f = math.cos(rad_f), math.sin(rad_f)
                    l_cx_m = 0.5 * (lx0_m + lx1_m)
                    l_by_back = ly1_m if bim_families.fixture_back_local_vec(sku)[1] > 0 else ly0_m
                    l_by_fr = ly0_m if bim_families.fixture_back_local_vec(sku)[1] > 0 else ly1_m
                    front_cx = px + ca_f * l_cx_m - sa_f * l_by_fr
                    front_cy = py + sa_f * l_cx_m + ca_f * l_by_fr

                    # S1: Wall anchor for back-mounted items (skip freestanding sofas, islands, armchairs, showers)
                    need_anchor = (
                        fam.get("wall_mount") == "back"
                        and sub not in _EXEMPT_ANCHOR_SUBTYPES
                        and "ISLAND" not in sku_u
                        and "TEA-LOWTABLE" not in sku_u
                        and "ARMCHAIR" not in sku_u
                    )
                    if need_anchor:
                        if abs(bx) >= abs(by):
                            wall_gap = (rx1 - back_cx) if bx > 0 else (back_cx - rx)
                            w_side = "east" if bx > 0 else "west"
                            back_seg = LineString([(back_cx, back_cy - fw * 0.42), (back_cx, back_cy + fw * 0.42)])
                        else:
                            wall_gap = (ry1 - back_cy) if by > 0 else (back_cy - ry)
                            w_side = "north" if by > 0 else "south"
                            back_seg = LineString([(back_cx - fw * 0.42, back_cy), (back_cx + fw * 0.42, back_cy)])
                        if wall_gap > 240.0 or wall_gap < -120.0:
                            gates["S1_wall_anchor"].append({
                                "code": "FLOATING_BACK_FIXTURE",
                                "severity": "error",
                                "storeyId": sid,
                                "spaceId": sp_id,
                                "fixtureId": fid,
                                "wallSide": w_side,
                                "gapMm": round(wall_gap),
                                "message_vi": (
                                    f"[{sid}] {fam['label_vi']} (`{fid}`) quay lưng về tường {w_side.upper()} "
                                    f"nhưng bị hở/lơ lửng {wall_gap:.0f}mm (không áp sát tường)."
                                ),
                            })
                        else:
                            # Ensure back face doesn't cover a door or low window
                            for op in room_ops:
                                if op["seg"].buffer(140.0).intersects(back_seg):
                                    if op["is_door"]:
                                        gates["S1_wall_anchor"].append({
                                            "code": "BLOCKS_DOOR_OPENING",
                                            "severity": "error",
                                            "storeyId": sid,
                                            "spaceId": sp_id,
                                            "fixtureId": fid,
                                            "openingId": op["id"],
                                            "message_vi": f"[{sid}] {fam['label_vi']} (`{fid}`) đặt đè lên cửa `{op['id']}`.",
                                        })
                                    elif op["sill_mm"] < 1100.0 and (sub in ("wardrobe", "basin") or fh >= 1700.0):
                                        gates["S1_wall_anchor"].append({
                                            "code": "BLOCKS_LOW_WINDOW",
                                            "severity": "error" if sub == "wardrobe" else "warning",
                                            "storeyId": sid,
                                            "spaceId": sp_id,
                                            "fixtureId": fid,
                                            "openingId": op["id"],
                                            "message_vi": f"[{sid}] {fam['label_vi']} (`{fid}`) che ngang cửa sổ `{op['id']}` (bậu {op['sill_mm']:.0f}mm).",
                                        })

                    # S2: Front approach clearance
                    if sub == "shower":
                        acc_poly, acc_pt = _shower_door_access_zone(fx, target, sp)
                        access_targets.append((fid, acc_pt))
                        out_acc = acc_poly.difference(box(rx - 40, ry - 40, rx1 + 40, ry1 + 40)).area
                        if out_acc > 100_000.0:
                            gates["S2_front_approach_clearance"].append({
                                "code": "BLOCKED_FRONT_APPROACH",
                                "severity": "error",
                                "storeyId": sid,
                                "spaceId": sp_id,
                                "fixtureId": fid,
                                "message_vi": f"[{sid}] Cửa buồng tắm (`{fid}`) quay sát tường, thiếu khoảng bước vào.",
                            })
                        for ofx in room_fxs:
                            ofid = str(ofx["id"])
                            if ofid == fid:
                                continue
                            ov_a = acc_poly.intersection(fx_polys[ofid]).area
                            if ov_a > 25_000.0:
                                gates["S2_front_approach_clearance"].append({
                                    "code": "BLOCKED_FRONT_APPROACH",
                                    "severity": "error",
                                    "storeyId": sid,
                                    "spaceId": sp_id,
                                    "fixtureId": fid,
                                    "blockerId": ofid,
                                    "message_vi": f"[{sid}] Lối vào buồng tắm (`{fid}`) bị chặn bởi `{ofid}` ({ov_a/1e6:.2f} m²).",
                                })
                    elif sub in ("toilet", "basin", "wardrobe", "kitchen") and "ISLAND" not in sku_u:
                        depth_map = {"toilet": 520.0, "basin": 500.0, "wardrobe": 500.0, "kitchen": 720.0}
                        width_map = {"toilet": 420.0, "basin": 460.0, "wardrobe": min(fw, 1100.0), "kitchen": min(fw, 1400.0)}
                        d_req = depth_map[sub]
                        w_req = width_map[sub]
                        acc_poly = _oriented_rect_poly(front_cx, front_cy, fx_u, fy_u, d_req, w_req)
                        acc_pt = (front_cx + fx_u * min(280.0, d_req * 0.5), front_cy + fy_u * min(280.0, d_req * 0.5))
                        access_targets.append((fid, acc_pt))
                        out_acc = acc_poly.difference(box(rx - 30, ry - 30, rx1 + 30, ry1 + 30)).area
                        if out_acc > 60_000.0:
                            gates["S2_front_approach_clearance"].append({
                                "code": "FACING_WALL",
                                "severity": "error",
                                "storeyId": sid,
                                "spaceId": sp_id,
                                "fixtureId": fid,
                                "message_vi": f"[{sid}] {fam['label_vi']} (`{fid}`) quay mặt sát tường, không đủ chỗ đứng sử dụng.",
                            })
                        for ofx in room_fxs:
                            ofid = str(ofx["id"])
                            if ofid == fid:
                                continue
                            ov_a = acc_poly.intersection(fx_polys[ofid]).area
                            if ov_a > 25_000.0:
                                gates["S2_front_approach_clearance"].append({
                                    "code": "BLOCKED_FRONT_APPROACH",
                                    "severity": "error",
                                    "storeyId": sid,
                                    "spaceId": sp_id,
                                    "fixtureId": fid,
                                    "blockerId": ofid,
                                    "message_vi": (
                                        f"[{sid}] Trước mặt {fam['label_vi']} (`{fid}`) bị chặn bởi `{ofid}` "
                                        f"({ov_a/1e6:.2f} m²), người dùng không thể tiếp cận."
                                    ),
                                })

                # S3: Door-to-fixture reachability (BFS / connected free-floor polygon component)
                if room_doors and access_targets and len(room_fxs) >= 2:
                    obstacles = [fx_polys[str(fx["id"])] for fx in room_fxs]
                    free_raw = room_box.difference(unary_union(obstacles))
                    erode_r = 160.0 if kind == "wc" else 220.0
                    free_walk = free_raw.buffer(-erode_r)
                    # Find door entry probe points inside the room
                    door_pts: list[Point] = []
                    for op in room_doors:
                        mx, my = op["mid"]
                        for sgn in (1.0, -1.0):
                            px_d = mx + op["in_normal"][0] * sgn * 320.0
                            py_d = my + op["in_normal"][1] * sgn * 320.0
                            if room_box.contains(Point(px_d, py_d)):
                                door_pts.append(Point(px_d, py_d))
                                break
                        else:
                            door_pts.append(Point(max(rx + 60, min(rx1 - 60, mx)), max(ry + 60, min(ry1 - 60, my))))
                    comps = _poly_parts(free_walk)
                    if comps and door_pts:
                        reach_comps = [cp for cp in comps if any(cp.buffer(erode_r * 0.85).contains(dp) for dp in door_pts)]
                        if not reach_comps:
                            comps_fb = _poly_parts(free_raw)
                            reach_comps = [cp for cp in comps_fb if any(cp.buffer(120.0).contains(dp) for dp in door_pts)]
                            tol_t = 150.0
                        else:
                            tol_t = erode_r + 120.0
                        if reach_comps:
                            for fid, (tx, ty) in access_targets:
                                tp = Point(tx, ty)
                                if not any(cp.buffer(tol_t).contains(tp) for cp in reach_comps):
                                    gates["S3_door_to_fixture_reachability"].append({
                                        "code": "UNREACHABLE_FIXTURE",
                                        "severity": "error",
                                        "storeyId": sid,
                                        "spaceId": sp_id,
                                        "fixtureId": fid,
                                        "message_vi": f"[{sid}] Không có lối đi liên thông từ cửa phòng `{sp_id}` tới `{fid}`.",
                                    })

                # S8: Habitability, Daylight, TV Sightline & Barrier-Free Checks (QCVN 04/10, Neufert, ISO 21542)
                area_m2 = (rw * rd) / 1e6
                if kind in ("bedroom", "master"):
                    if area_m2 < 7.0:
                        gates["S8_habitability_and_stacking"].append({
                            "code": "BEDROOM_TOO_SMALL",
                            "severity": "error",
                            "storeyId": sid,
                            "spaceId": sp_id,
                            "areaM2": round(area_m2, 2),
                            "message_vi": f"[{sid}] Phòng ngủ `{sp_id}` quá nhỏ ({area_m2:.2f} m² < 7.0 m²).",
                        })
                    elif area_m2 < 9.0:
                        gates["S8_habitability_and_stacking"].append({
                            "code": "BEDROOM_BELOW_QCVN_9M2",
                            "severity": "warning",
                            "storeyId": sid,
                            "spaceId": sp_id,
                            "areaM2": round(area_m2, 2),
                            "message_vi": f"[{sid}] Phòng ngủ `{sp_id}` nhỏ hơn chuẩn QCVN 04:2021 ({area_m2:.2f} m² < 9.0 m²).",
                        })
                    has_ext_walls = any(bool(w.get("is_exterior")) for w in (target.get("walls") or []) if isinstance(w, dict) and w.get("storey_id") == sid)
                    has_daylight = any(op["is_exterior"] and (op["kind"] == "window" or op["is_door"]) for op in room_ops)
                    if has_ext_walls and not has_daylight:
                        gates["S8_habitability_and_stacking"].append({
                            "code": "BEDROOM_NO_DAYLIGHT",
                            "severity": "warning",
                            "storeyId": sid,
                            "spaceId": sp_id,
                            "message_vi": f"[{sid}] Phòng ngủ `{sp_id}` thiếu cửa sổ/cửa thông thoáng tự nhiên (QCVN 04:2021).",
                        })

                if kind == "living":
                    tv_fxs = [f for f in room_fxs if bim_families.get_family(str(f.get("sku") or ""), cat_items).get("subtype") == "tv_console"]
                    sf_fxs = [f for f in room_fxs if bim_families.get_family(str(f.get("sku") or ""), cat_items).get("subtype") == "sofa" and "TEA-LOWTABLE" not in str(f.get("sku") or "").upper()]
                    if tv_fxs and sf_fxs:
                        tv_f, sf_f = tv_fxs[0], sf_fxs[0]
                        tv_pt = (float(tv_f["pos_mm"][0]), float(tv_f["pos_mm"][1]))
                        sf_pt = (float(sf_f["pos_mm"][0]), float(sf_f["pos_mm"][1]))
                        dist_tv = math.hypot(tv_pt[0] - sf_pt[0], tv_pt[1] - sf_pt[1])
                        if dist_tv < 1500.0:
                            gates["S8_habitability_and_stacking"].append({
                                "code": "TV_VIEWING_TOO_CLOSE",
                                "severity": "warning",
                                "storeyId": sid,
                                "spaceId": sp_id,
                                "distanceMm": round(dist_tv),
                                "message_vi": f"[{sid}] Khoảng cách Sofa ↔ TV trong `{sp_id}` hơi gần ({dist_tv:.0f}mm < 1500mm, Neufert).",
                            })
                        sight = LineString([tv_pt, sf_pt])
                        for ofx in room_fxs:
                            ofid = str(ofx["id"])
                            if ofid in (str(tv_f["id"]), str(sf_f["id"])):
                                continue
                            if float(bim_families.fixture_bbox_mm(ofx, cat_items)[2]) >= 1100.0 and sight.intersects(fx_polys[ofid]):
                                gates["S8_habitability_and_stacking"].append({
                                    "code": "BLOCKED_TV_SIGHTLINE",
                                    "severity": "error",
                                    "storeyId": sid,
                                    "spaceId": sp_id,
                                    "fixtureId": ofid,
                                    "message_vi": f"[{sid}] Vật cao `{ofid}` chắn trực diện tầm nhìn giữa Sofa và TV trong `{sp_id}`.",
                                })

                if elderly_mode and sid == "F1":
                    if kind in ("bedroom", "master", "living"):
                        obs_el = [fx_polys[str(fx["id"])] for fx in room_fxs]
                        free_el = room_box.difference(unary_union(obs_el)) if obs_el else room_box
                        if free_el.buffer(-750.0).is_empty:
                            gates["S8_habitability_and_stacking"].append({
                                "code": "MISSING_WHEELCHAIR_TURN_1500",
                                "severity": "error",
                                "storeyId": sid,
                                "spaceId": sp_id,
                                "message_vi": f"[{sid}] Không đủ vùng xoay xe lăn Ø1500mm trong `{sp_id}` (ISO 21542 / QCVN 10).",
                            })
                    if kind == "wc":
                        for op in room_doors:
                            if op["width_mm"] < 800.0:
                                gates["S8_habitability_and_stacking"].append({
                                    "code": "WC_DOOR_TOO_NARROW_QCVN10",
                                    "severity": "error",
                                    "storeyId": sid,
                                    "spaceId": sp_id,
                                    "openingId": op["id"],
                                    "message_vi": f"[{sid}] Cửa WC `{op['id']}` hẹp hơn chuẩn tiếp cận QCVN 10 ({op['width_mm']:.0f}mm < 800mm).",
                                })

        # S8 (cross-storey): Multi-storey vertical wet-stack hygiene (never stack WC over kitchen stove or altar!)
        ordered_storeys = sorted(storeys, key=lambda s: float(s.get("elevation_mm") or 0.0))
        for k_st in range(1, len(ordered_storeys)):
            sid_up = str(ordered_storeys[k_st].get("id") or "")
            sid_lo = str(ordered_storeys[k_st - 1].get("id") or "")
            wcs_up = [s for s in (target.get("spaces") or []) if isinstance(s, dict) and s.get("storey_id") == sid_up and str(s.get("kind") or "").lower() == "wc" and s.get("rect_mm")]
            sensitive_lo = [
                f for f in fx_by_storey.get(sid_lo, [])
                if any(tok in str(f.get("sku") or "").upper() for tok in ("KIT-HOME-CABINET", "COOKTOP", "ALTAR"))
            ]
            for wc_u in wcs_up:
                ux, uy, uw, ud = [float(v) for v in wc_u["rect_mm"][:4]]
                wc_poly = box(ux, uy, ux + uw, uy + ud)
                for sf_l in sensitive_lo:
                    sf_poly = _fixture_footprint_poly(sf_l, cat_items)
                    ov_stack = wc_poly.intersection(sf_poly).area
                    if ov_stack > 200_000.0:
                        gates["S8_habitability_and_stacking"].append({
                            "code": "WC_STACKED_OVER_KITCHEN_OR_ALTAR",
                            "severity": "error",
                            "storeyId": sid_up,
                            "spaceId": str(wc_u.get("id") or ""),
                            "fixtureId": str(sf_l.get("id") or ""),
                            "overlapM2": round(ov_stack / 1e6, 2),
                            "message_vi": (
                                f"[{sid_up}] WC `{wc_u.get('id')}` đặt chồng trực tiếp lên khu bếp/thờ `{sf_l.get('id')}` "
                                f"của tầng {sid_lo} ({ov_stack/1e6:.2f} m²)."
                            ),
                        })

        return gates

    by_gate = _run_once(spec)

    if auto_repair:
        bad_spaces: set[str] = set()
        for gname in (
            "S1_wall_anchor",
            "S2_front_approach_clearance",
            "S3_door_to_fixture_reachability",
            "S4_door_swing_clear",
            "S6_sanitary_and_privacy",
            "S7_fixture_overlap_containment",
        ):
            for iss in by_gate[gname]:
                if iss.get("severity") == "error" and iss.get("spaceId"):
                    bad_spaces.add(str(iss["spaceId"]))
        if bad_spaces:
            from . import spatial_solver

            sp_map = {str(s["id"]): s for s in (spec.get("spaces") or []) if isinstance(s, dict) and s.get("id")}
            for sp_id in sorted(bad_spaces):
                sp = sp_map.get(sp_id)
                if not sp:
                    continue
                sid = str(sp.get("storey_id") or "")
                old_fxs = [f for f in (spec.get("fixtures") or []) if str(f.get("space_id") or "") == sp_id]
                req_skus = [str(f["sku"]) for f in old_fxs if f.get("sku") and not _is_skipped_fixture(f, cat_items)]
                res = spatial_solver.solve_room_furniture_layout(
                    spec,
                    sid,
                    sp_id,
                    requested_skus=req_skus or None,
                    id_prefix=f"FX-{sid}-WC" if str(sp.get("kind") or "").lower() == "wc" else None,
                )
                if res.get("fixtures"):
                    kept = [f for f in (spec.get("fixtures") or []) if str(f.get("space_id") or "") != sp_id or _is_skipped_fixture(f, cat_items)]
                    kept.extend(res["fixtures"])
                    spec["fixtures"] = kept
                    repaired_rooms.append(sp_id)
            if repaired_rooms:
                by_gate = _run_once(spec)

    issues = [iss for lst in by_gate.values() for iss in lst]
    errors = [iss for iss in issues if iss.get("severity") == "error"]
    return {
        "ok": len(errors) == 0,
        "errorCount": len(errors),
        "warningCount": len(issues) - len(errors),
        "issues": issues,
        "byGate": by_gate,
        "repairedRooms": repaired_rooms,
        "summary_vi": (
            f"✓ Kiểm định thiết kế S1..S8 đạt chuẩn (0 lỗi; {len(issues) - len(errors)} lưu ý)."
            if not errors
            else f"⚠ Phát hiện {len(errors)} lỗi thiết kế vô lý / lãng phí mặt bằng (S1..S8)."
        ),
    }


def audit_contract_sanity_2d(
    contract: dict[str, Any],
    site_width_m: float = 8.0,
    site_length_m: float = 8.0,
) -> dict[str, Any]:
    """Check dead voids (`S5`), WC privacy (`S6`), and fixture sanity directly on a 2D `spatial_layout_contract`."""
    w_m = max(3.5, float(site_width_m or 8.0))
    l_m = max(4.0, float(site_length_m or 8.0))
    issues: list[dict[str, Any]] = []

    storeys_map = contract.get("storeys") if isinstance(contract.get("storeys"), dict) else None
    slices: list[tuple[str, dict[str, Any]]] = []
    if storeys_map:
        for sid, sdata in sorted(storeys_map.items()):
            if isinstance(sdata, dict) and sdata.get("rooms"):
                slices.append((str(sid), sdata))
    if not slices:
        slices = [("F1", contract)]

    for sid, sdata in slices:
        rooms = [r for r in (sdata.get("rooms") or []) if isinstance(r, dict)]
        indoor = [r for r in rooms if str(r.get("kind") or "").lower() not in _OUTDOOR_KINDS]
        if len(indoor) >= 2:
            rboxes = []
            for rm in indoor:
                x0 = float(rm.get("x_norm") or 0.0) * w_m
                y0 = float(rm.get("y_norm") or 0.0) * l_m
                x1 = x0 + float(rm.get("w_norm") or 0.2) * w_m
                y1 = y0 + float(rm.get("h_norm") or 0.2) * l_m
                rboxes.append(box(x0 - 0.08, y0 - 0.08, x1 + 0.08, y1 + 0.08))
            all_boxes = list(rboxes)
            for st in (sdata.get("stairs") or contract.get("stairs") or []):
                if isinstance(st, dict) and st.get("x_norm") is not None:
                    sx0 = float(st.get("x_norm") or 0.0) * w_m
                    sy0 = float(st.get("y_norm") or 0.0) * l_m
                    sx1 = sx0 + float(st.get("w_norm") or 0.16) * w_m
                    sy1 = sy0 + float(st.get("h_norm") or 0.25) * l_m
                    all_boxes.append(box(sx0 - 0.08, sy0 - 0.08, sx1 + 0.08, sy1 + 0.08))
            env = box(
                min(b.bounds[0] for b in rboxes) + 0.08,
                min(b.bounds[1] for b in rboxes) + 0.08,
                max(b.bounds[2] for b in rboxes) - 0.08,
                max(b.bounds[3] for b in rboxes) - 0.08,
            )
            diff = env.difference(unary_union(all_boxes))
            for gp in _poly_parts(diff):
                if gp.area < 0.45:
                    continue
                gx0, gy0, gx1, gy1 = gp.bounds
                if min(gx1 - gx0, gy1 - gy0) < 0.35:
                    continue
                issues.append({
                    "code": "DEAD_VOID_WASTE",
                    "severity": "error",
                    "storeyId": sid,
                    "areaM2": round(gp.area, 2),
                    "message_vi": (
                        f"[{sid}] Phát hiện khoảng thừa trống lãng phí giữa các phòng ({gx1-gx0:.2f}×{gy1-gy0:.2f}m = {gp.area:.2f} m²). "
                        "Hãy mở rộng WC/phòng ngủ hoặc biến thành kho/giặt phơi/phòng thay đồ."
                    ),
                })

        # Ensure WC has no exterior door
        wc_ids = {str(r.get("id") or "") for r in rooms if str(r.get("kind") or "").lower() in ("wc", "bathroom")}
        for op in sdata.get("wall_openings") or []:
            if not isinstance(op, dict):
                continue
            if str(op.get("room") or "") in wc_ids and bool(op.get("is_walkthrough_door", False)):
                issues.append({
                    "code": "WC_EXTERIOR_DOOR",
                    "severity": "error",
                    "storeyId": sid,
                    "message_vi": f"[{sid}] WC `{op.get('room')}` không được mở cửa đi trực tiếp ra tường ngoài.",
                })

    errs = [i for i in issues if i.get("severity") == "error"]
    return {
        "ok": len(errs) == 0,
        "errorCount": len(errs),
        "issues": issues,
        "summary_vi": (
            "✓ Mặt bằng 2D sạch khoảng thừa chết & lỗi bố trí cơ bản."
            if not errs
            else f"⚠ Mặt bằng 2D còn {len(errs)} lỗi khoảng thừa trống / bố trí WC cần sửa."
        ),
    }


def autofix_design_sanity(spec: dict[str, Any]) -> dict[str, Any]:
    """Convenience wrapper that runs `audit_design_sanity(spec, auto_repair=True)`."""
    return audit_design_sanity(spec, auto_repair=True)


__all__ = [
    "audit_design_sanity",
    "audit_contract_sanity_2d",
    "autofix_design_sanity",
]
