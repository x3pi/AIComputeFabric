"""DXF/DWG Wall-Pair Centerline Parser -> Lightweight Planar Graph JSON -> OpenBIM + IFC4 + 3D."""
from __future__ import annotations

import copy
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
import unicodedata
import uuid
from typing import Any

import ezdxf
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import polygonize, unary_union

from . import (
    aa_glb_standalone,
    aa_house_types,
    aa_template_3d,
    bim_history,
    engine as E,
    ifc_builder,
    spatial_solver,
)
from .spec_schema import deterministic_ifc_guid

_NOISE_LAYER_RE = re.compile(
    r"(DIM|TEXT|ANNO|HATCH|FURN|NOI[_-]?THAT|EQUIP|GRID|AXIS|TRUC|DEFPOINTS|TITLE|BORDER|KHUNG|MEP|ELEC|PLUMB|SAN|TREE|CAR|NOTE)",
    re.IGNORECASE,
)
_WINDOW_LAYER_RE = re.compile(r"(WIN|CUA[_-]?SO|GLAZ|KINH)", re.IGNORECASE)
_VN_WALL_THICKNESSES = (100, 110, 150, 200, 220, 300)

_UNIT_SCALE_TO_MM = {
    1: 25.4,     # inches
    2: 304.8,    # feet
    4: 1.0,      # mm
    5: 10.0,     # cm
    6: 1000.0,   # m
}


def _norm_txt(s: str) -> str:
    t = unicodedata.normalize("NFD", str(s or "")).replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower().strip()


def _clean_mtext(raw: str) -> str:
    s = str(raw or "")
    s = re.sub(r"\\[A-Za-z][^;]*;", " ", s)
    s = s.replace("\\P", " ").replace("{", "").replace("}", "")
    return re.sub(r"\s+", " ", s).strip()


def _classify_room_kind(label: str) -> str:
    n = _norm_txt(label)
    if any(k in n for k in ("khach", "living", "lounge")):
        return "living"
    if any(k in n for k in ("bep", "an", "kitchen", "dining")):
        return "kitchen_dining"
    if any(k in n for k in ("wc", "ve sinh", "tam", "toilet", "bath")):
        return "wc"
    if any(k in n for k in ("thang", "stair")):
        return "stair_hall"
    if any(k in n for k in ("ban cong", "balcony", "loggia", "san thuong", "terrace")):
        return "balcony"
    if any(k in n for k in ("gara", "garage", "de xe", "san truoc", "porch")):
        return "garage"
    if any(k in n for k in ("hanh lang", "corridor", "sanh")):
        return "corridor"
    if any(k in n for k in ("tho", "worship")):
        return "worship"
    if any(k in n for k in ("lam viec", "office", "study")):
        return "office"
    if any(k in n for k in ("ngu", "master", "bedroom", "pn")):
        return "bedroom"
    return "bedroom"


def _snap_vn_thickness(dist_mm: float) -> int:
    best = min(_VN_WALL_THICKNESSES, key=lambda t: abs(t - dist_mm))
    if abs(best - dist_mm) <= 18.0:
        return int(best)
    return int(round(dist_mm / 5.0) * 5)


def convert_dwg_to_dxf_local(dwg_path: str, out_dir: str) -> str:
    """Convert local `.dwg` to `.dxf` using LibreDWG (`dwg2dxf`) or ODAFileConverter when installed."""
    ap = os.path.abspath(dwg_path)
    if not os.path.isfile(ap):
        raise FileNotFoundError(f"Không tìm thấy file DWG: {ap}")
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(ap))[0]
    out_dxf = os.path.join(out_dir, f"{stem}.dxf")

    dwg2dxf = shutil.which("dwg2dxf")
    if dwg2dxf:
        proc = subprocess.run([dwg2dxf, "-o", out_dxf, ap], capture_output=True, text=True, timeout=60)
        if proc.returncode == 0 and os.path.isfile(out_dxf):
            return out_dxf

    oda = shutil.which("ODAFileConverter")
    if oda:
        in_dir = os.path.dirname(ap)
        proc = subprocess.run(
            [oda, in_dir, out_dir, "ACAD2018", "DXF", "0", "1", os.path.basename(ap)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if proc.returncode == 0 and os.path.isfile(out_dxf):
            return out_dxf

    raise RuntimeError(
        "Chưa có công cụ chuyển đổi DWG cục bộ (`dwg2dxf` / `ODAFileConverter`). "
        "Vui lòng lưu/Save As từ AutoCAD sang định dạng `.dxf` rồi tải lên lại."
    )


def _detect_scale_to_mm(doc, raw_pts: list[tuple[float, float]]) -> tuple[float, str]:
    insunits = int(doc.header.get("$INSUNITS", 0) or 0)
    if insunits in _UNIT_SCALE_TO_MM:
        names = {1: "in", 2: "ft", 4: "mm", 5: "cm", 6: "m"}
        return _UNIT_SCALE_TO_MM[insunits], names[insunits]

    if not raw_pts:
        return 1.0, "mm"
    xs = [p[0] for p in raw_pts]
    ys = [p[1] for p in raw_pts]
    span = max(max(xs) - min(xs), max(ys) - min(ys))
    if 1.0 <= span < 120.0:
        return 1000.0, "m(inferred)"
    if 120.0 <= span < 1800.0:
        return 10.0, "cm(inferred)"
    return 1.0, "mm(inferred)"


def _merge_collinear_walls(walls: list[dict[str, Any]], gap_tol: float = 180.0, perp_tol: float = 35.0) -> list[dict[str, Any]]:
    if not walls:
        return []
    used = [False] * len(walls)
    merged: list[dict[str, Any]] = []

    for i, w in enumerate(walls):
        if used[i]:
            continue
        used[i] = True
        x1, y1 = w["start_mm"]
        x2, y2 = w["end_mm"]
        dx, dy = x2 - x1, y2 - y1
        ln = math.hypot(dx, dy)
        if ln < 1e-3:
            continue
        ux, uy = dx / ln, dy / ln
        nx, ny = -uy, ux
        ang = math.atan2(dy, dx) % math.pi
        t_min = x1 * ux + y1 * uy
        t_max = x2 * ux + y2 * uy
        if t_min > t_max:
            t_min, t_max = t_max, t_min
        n_ref = x1 * nx + y1 * ny
        thick = w["thickness_mm"]

        changed = True
        while changed:
            changed = False
            for j, w2 in enumerate(walls):
                if used[j]:
                    continue
                ax1, ay1 = w2["start_mm"]
                ax2, ay2 = w2["end_mm"]
                ang2 = math.atan2(ay2 - ay1, ax2 - ax1) % math.pi
                adiff = min(abs(ang - ang2), math.pi - abs(ang - ang2))
                if adiff > math.radians(2.5):
                    continue
                n2 = ax1 * nx + ay1 * ny
                if abs(n2 - n_ref) > perp_tol:
                    continue
                s2a = ax1 * ux + ay1 * uy
                s2b = ax2 * ux + ay2 * uy
                if s2a > s2b:
                    s2a, s2b = s2b, s2a
                if s2b < t_min - gap_tol or s2a > t_max + gap_tol:
                    continue
                t_min = min(t_min, s2a)
                t_max = max(t_max, s2b)
                thick = max(thick, w2["thickness_mm"])
                used[j] = True
                changed = True

        merged.append({
            "start_mm": [round(ux * t_min + nx * n_ref, 1), round(uy * t_min + ny * n_ref, 1)],
            "end_mm": [round(ux * t_max + nx * n_ref, 1), round(uy * t_max + ny * n_ref, 1)],
            "thickness_mm": int(thick),
        })
    return merged


def _snap_and_split_junctions(walls: list[dict[str, Any]], snap_tol: float = 180.0) -> list[dict[str, Any]]:
    if not walls:
        return []
    # 1. Cluster nearby endpoints
    pts: list[list[float]] = []
    for w in walls:
        pts.append(w["start_mm"])
        pts.append(w["end_mm"])

    clusters: list[list[float]] = []
    counts: list[int] = []

    def _snap_pt(pt: list[float]) -> list[float]:
        best_i = -1
        best_d = snap_tol
        for idx, c in enumerate(clusters):
            d = math.hypot(pt[0] - c[0], pt[1] - c[1])
            if d <= best_d:
                best_d = d
                best_i = idx
        if best_i >= 0:
            n = counts[best_i]
            clusters[best_i] = [
                (clusters[best_i][0] * n + pt[0]) / (n + 1),
                (clusters[best_i][1] * n + pt[1]) / (n + 1),
            ]
            counts[best_i] = n + 1
            return clusters[best_i]
        clusters.append([float(pt[0]), float(pt[1])])
        counts.append(1)
        return clusters[-1]

    snapped_walls = []
    for w in walls:
        p1 = _snap_pt(w["start_mm"])
        p2 = _snap_pt(w["end_mm"])
        snapped_walls.append({
            "start_mm": [round(p1[0], 1), round(p1[1], 1)],
            "end_mm": [round(p2[0], 1), round(p2[1], 1)],
            "thickness_mm": w["thickness_mm"],
        })

    # Re-resolve cluster averages back onto wall endpoints
    for w in snapped_walls:
        for key in ("start_mm", "end_mm"):
            best_c = min(clusters, key=lambda c: math.hypot(w[key][0] - c[0], w[key][1] - c[1]))
            if math.hypot(w[key][0] - best_c[0], w[key][1] - best_c[1]) <= snap_tol:
                w[key] = [round(best_c[0], 1), round(best_c[1], 1)]

    # 2. Snap T-junction endpoints onto wall segments and split those segments
    all_endpoints = []
    for w in snapped_walls:
        all_endpoints.append(tuple(w["start_mm"]))
        all_endpoints.append(tuple(w["end_mm"]))

    split_walls: list[dict[str, Any]] = []
    for w in snapped_walls:
        x1, y1 = w["start_mm"]
        x2, y2 = w["end_mm"]
        dx, dy = x2 - x1, y2 - y1
        ln = math.hypot(dx, dy)
        if ln < 200.0:
            continue
        ux, uy = dx / ln, dy / ln
        splits: list[tuple[float, tuple[float, float]]] = [(0.0, (x1, y1)), (ln, (x2, y2))]
        for px, py in all_endpoints:
            t = (px - x1) * ux + (py - y1) * uy
            if 150.0 < t < ln - 150.0:
                proj_x = x1 + ux * t
                proj_y = y1 + uy * t
                if math.hypot(px - proj_x, py - proj_y) <= snap_tol:
                    splits.append((t, (px, py)))
        splits.sort(key=lambda item: item[0])
        dedup: list[tuple[float, tuple[float, float]]] = []
        for t, pt in splits:
            if not dedup or (t - dedup[-1][0]) >= 150.0:
                dedup.append((t, pt))
        for k in range(len(dedup) - 1):
            p_a = dedup[k][1]
            p_b = dedup[k + 1][1]
            if math.hypot(p_b[0] - p_a[0], p_b[1] - p_a[1]) >= 180.0:
                split_walls.append({
                    "start_mm": [round(p_a[0], 1), round(p_a[1], 1)],
                    "end_mm": [round(p_b[0], 1), round(p_b[1], 1)],
                    "thickness_mm": w["thickness_mm"],
                })
    return split_walls


def parse_dxf_to_planar_graph(
    dxf_path: str,
    *,
    default_wall_height_mm: int = 3400,
    min_wall_thick_mm: float = 70.0,
    max_wall_thick_mm: float = 360.0,
) -> dict[str, Any]:
    """Parse messy AutoCAD `.dxf` via Wall-Pair Centerline extraction into compact Planar Graph JSON."""
    t0 = time.perf_counter()
    ap = os.path.abspath(dxf_path)
    if not os.path.isfile(ap):
        raise FileNotFoundError(f"Không tìm thấy file DXF: {ap}")

    doc = ezdxf.readfile(ap)
    msp = doc.modelspace()

    raw_segs: list[tuple[float, float, float, float, str]] = []
    raw_arcs: list[dict[str, Any]] = []
    raw_texts: list[tuple[float, float, str]] = []
    raw_pts: list[tuple[float, float]] = []

    def _collect_entity(ent) -> None:
        etype = ent.dxftype()
        layer = str(getattr(ent.dxf, "layer", "0") or "0")
        if etype in ("TEXT", "MTEXT"):
            txt = ent.dxf.text if etype == "TEXT" else _clean_mtext(ent.text)
            ins = getattr(ent.dxf, "insert", None)
            if txt and ins is not None:
                raw_texts.append((float(ins.x), float(ins.y), txt.strip()))
                raw_pts.append((float(ins.x), float(ins.y)))
            return
        if _NOISE_LAYER_RE.search(layer):
            return
        if etype == "LINE":
            s = ent.dxf.start
            e = ent.dxf.end
            raw_segs.append((float(s.x), float(s.y), float(e.x), float(e.y), layer))
            raw_pts.extend([(float(s.x), float(s.y)), (float(e.x), float(e.y))])
        elif etype in ("LWPOLYLINE", "POLYLINE"):
            try:
                pts = [(float(p[0]), float(p[1])) for p in ent.get_points()] if etype == "LWPOLYLINE" else [
                    (float(v.dxf.location.x), float(v.dxf.location.y)) for v in ent.vertices
                ]
            except Exception:
                pts = []
            closed = bool(getattr(ent, "closed", False) or getattr(ent, "is_closed", False))
            if len(pts) >= 2:
                for idx in range(len(pts) - 1):
                    raw_segs.append((pts[idx][0], pts[idx][1], pts[idx + 1][0], pts[idx + 1][1], layer))
                if closed and len(pts) >= 3:
                    raw_segs.append((pts[-1][0], pts[-1][1], pts[0][0], pts[0][1], layer))
                raw_pts.extend(pts)
        elif etype == "ARC":
            c = ent.dxf.center
            r = float(ent.dxf.radius)
            sa = float(ent.dxf.start_angle)
            ea = float(ent.dxf.end_angle)
            sweep = (ea - sa) % 360.0
            raw_arcs.append({"cx": float(c.x), "cy": float(c.y), "r": r, "sa": sa, "ea": ea, "sweep": sweep, "layer": layer})
            raw_pts.append((float(c.x), float(c.y)))

    for ent in msp:
        _collect_entity(ent)

    scale_mm, unit_detected = _detect_scale_to_mm(doc, raw_pts)

    segs_mm: list[dict[str, Any]] = []
    window_segs_mm: list[dict[str, Any]] = []
    for x1, y1, x2, y2, layer in raw_segs:
        sx1, sy1, sx2, sy2 = x1 * scale_mm, y1 * scale_mm, x2 * scale_mm, y2 * scale_mm
        ln = math.hypot(sx2 - sx1, sy2 - sy1)
        if ln < 120.0:
            continue
        ang = math.atan2(sy2 - sy1, sx2 - sx1) % math.pi
        rec = {"x1": sx1, "y1": sy1, "x2": sx2, "y2": sy2, "len": ln, "ang": ang, "layer": layer}
        segs_mm.append(rec)
        if _WINDOW_LAYER_RE.search(layer):
            window_segs_mm.append(rec)

    # Parallel wall-pair matching
    centerlines: list[dict[str, Any]] = []
    paired_indices: set[int] = set()
    ang_tol = math.radians(2.5)

    for i in range(len(segs_mm)):
        s1 = segs_mm[i]
        if s1["len"] < 300.0:
            continue
        for j in range(i + 1, len(segs_mm)):
            s2 = segs_mm[j]
            if s2["len"] < 300.0:
                continue
            adiff = min(abs(s1["ang"] - s2["ang"]), math.pi - abs(s1["ang"] - s2["ang"]))
            if adiff > ang_tol:
                continue
            ux, uy = math.cos(s1["ang"]), math.sin(s1["ang"])
            nx, ny = -uy, ux
            n1 = s1["x1"] * nx + s1["y1"] * ny
            n2 = s2["x1"] * nx + s2["y1"] * ny
            perp_d = abs(n2 - n1)
            if not (min_wall_thick_mm <= perp_d <= max_wall_thick_mm):
                continue

            t1a, t1b = s1["x1"] * ux + s1["y1"] * uy, s1["x2"] * ux + s1["y2"] * uy
            if t1a > t1b:
                t1a, t1b = t1b, t1a
            t2a, t2b = s2["x1"] * ux + s2["y1"] * uy, s2["x2"] * ux + s2["y2"] * uy
            if t2a > t2b:
                t2a, t2b = t2b, t2a

            ov_a = max(t1a, t2a)
            ov_b = min(t1b, t2b)
            if ov_b - ov_a < 250.0:
                continue

            # Corner-aware extension: if one parallel face extends by ~thickness/2 at L-corner, hit exact centerline corner
            start_t = 0.5 * (t1a + t2a) if abs(t1a - t2a) <= perp_d * 1.35 else ov_a
            end_t = 0.5 * (t1b + t2b) if abs(t1b - t2b) <= perp_d * 1.35 else ov_b
            if end_t - start_t < 250.0:
                continue

            n_mid = 0.5 * (n1 + n2)
            centerlines.append({
                "start_mm": [ux * start_t + nx * n_mid, uy * start_t + ny * n_mid],
                "end_mm": [ux * end_t + nx * n_mid, uy * end_t + ny * n_mid],
                "thickness_mm": _snap_vn_thickness(perp_d),
            })
            paired_indices.add(i)
            paired_indices.add(j)

    wall_pairs_found = len(centerlines)
    if not centerlines:
        # Single-line CAD fallback
        for s in segs_mm:
            if s["len"] >= 600.0:
                centerlines.append({
                    "start_mm": [s["x1"], s["y1"]],
                    "end_mm": [s["x2"], s["y2"]],
                    "thickness_mm": 110,
                })

    merged_walls = _merge_collinear_walls(centerlines)
    clean_walls = _snap_and_split_junctions(merged_walls)

    # Normalize coordinates to (0, 0) origin
    all_wx = [p[0] for w in clean_walls for p in (w["start_mm"], w["end_mm"])]
    all_wy = [p[1] for w in clean_walls for p in (w["start_mm"], w["end_mm"])]
    min_x = min(all_wx) if all_wx else 0.0
    min_y = min(all_wy) if all_wy else 0.0
    max_x = max(all_wx) if all_wx else 5000.0
    max_y = max(all_wy) if all_wy else 15000.0
    site_w_mm = max(2000, int(round(max_x - min_x)))
    site_d_mm = max(2000, int(round(max_y - min_y)))

    norm_walls: list[dict[str, Any]] = []
    for idx, w in enumerate(clean_walls, start=1):
        sx = int(round(w["start_mm"][0] - min_x))
        sy = int(round(w["start_mm"][1] - min_y))
        ex = int(round(w["end_mm"][0] - min_x))
        ey = int(round(w["end_mm"][1] - min_y))
        is_ext = (
            min(sx, ex) <= 150
            or max(sx, ex) >= site_w_mm - 150
            or min(sy, ey) <= 150
            or max(sy, ey) >= site_d_mm - 150
            or w["thickness_mm"] >= 180
        )
        norm_walls.append({
            "id": f"W-DXF-{idx:03d}",
            "start_mm": [sx, sy],
            "end_mm": [ex, ey],
            "thickness_mm": int(w["thickness_mm"]),
            "height_mm": int(default_wall_height_mm),
            "is_exterior": bool(is_ext),
        })

    # Detect Doors (90-deg ARC swing) and Windows
    wall_lines = [LineString([w["start_mm"], w["end_mm"]]) for w in norm_walls]
    openings: list[dict[str, Any]] = []

    for arc in raw_arcs:
        r_mm = arc["r"] * scale_mm
        if not (550.0 <= r_mm <= 1400.0 and 65.0 <= arc["sweep"] <= 120.0):
            continue
        cx_mm = arc["cx"] * scale_mm - min_x
        cy_mm = arc["cy"] * scale_mm - min_y
        pt = Point(cx_mm, cy_mm)
        best_wi = -1
        best_dist = r_mm + 350.0
        for wi, wl in enumerate(wall_lines):
            d = wl.distance(pt)
            if d < best_dist:
                best_dist = d
                best_wi = wi
        if best_wi >= 0:
            hw = norm_walls[best_wi]
            wl = wall_lines[best_wi]
            proj_t = wl.project(pt)
            wlen = wl.length
            width_mm = int(max(650, min(1400, round(r_mm / 50.0) * 50)))
            offset_mm = int(max(80, min(max(80.0, wlen - width_mm - 80.0), round(proj_t))))
            openings.append({
                "id": f"OP-DXF-D{len(openings) + 1:02d}",
                "kind": "door",
                "host_wall_id": hw["id"],
                "offset_mm": offset_mm,
                "width_mm": width_mm,
                "height_mm": 2200,
                "sill_mm": 0,
            })

    # Detect windows from window-layer segments or thin multi-line strips along walls
    win_candidates = list(window_segs_mm)
    for idx, s in enumerate(segs_mm):
        if idx not in paired_indices and 500.0 <= s["len"] <= 3600.0:
            win_candidates.append(s)

    seen_win_keys: set[tuple[str, int]] = set()
    for ws in win_candidates:
        mx = 0.5 * (ws["x1"] + ws["x2"]) - min_x
        my = 0.5 * (ws["y1"] + ws["y2"]) - min_y
        pt = Point(mx, my)
        for wi, wl in enumerate(wall_lines):
            hw = norm_walls[wi]
            if wl.distance(pt) <= max(160.0, hw["thickness_mm"] * 0.9):
                w_ang = math.atan2(hw["end_mm"][1] - hw["start_mm"][1], hw["end_mm"][0] - hw["start_mm"][0]) % math.pi
                adiff = min(abs(ws["ang"] - w_ang), math.pi - abs(ws["ang"] - w_ang))
                if adiff > math.radians(4.0):
                    continue
                width_mm = int(max(600, min(3200, round(ws["len"] / 50.0) * 50)))
                proj_t = wl.project(pt)
                offset_mm = int(max(100, min(max(100.0, wl.length - width_mm - 100.0), round(proj_t - width_mm * 0.5))))
                bucket = (hw["id"], int(round(offset_mm / 200.0)))
                if bucket in seen_win_keys:
                    break
                # Avoid colliding with already detected door on same spot
                if any(
                    op["host_wall_id"] == hw["id"]
                    and abs((op["offset_mm"] + op["width_mm"] * 0.5) - (offset_mm + width_mm * 0.5)) < (op["width_mm"] + width_mm) * 0.45
                    for op in openings
                ):
                    break
                seen_win_keys.add(bucket)
                openings.append({
                    "id": f"OP-DXF-W{len(openings) + 1:02d}",
                    "kind": "window",
                    "host_wall_id": hw["id"],
                    "offset_mm": offset_mm,
                    "width_mm": width_mm,
                    "height_mm": 1400,
                    "sill_mm": 900,
                })
                break

    # Cycle extraction (Polygonize) for closed rooms
    texts_mm = [
        (tx * scale_mm - min_x, ty * scale_mm - min_y, label)
        for tx, ty, label in raw_texts
    ]
    rooms: list[dict[str, Any]] = []
    if wall_lines:
        noded = unary_union(wall_lines)
        polys = [p for p in polygonize(noded) if p.is_valid and p.area >= 1.2e6]
        # Drop outer-envelope union polygon if polygonize happened to emit one covering all sub-rooms
        if len(polys) > 1:
            total_other = sum(p.area for p in polys)
            polys = [p for p in polys if p.area < 0.96 * total_other or len(polys) == 1]
        polys.sort(key=lambda p: (p.bounds[1], p.bounds[0]))

        for idx, poly in enumerate(polys, start=1):
            bx0, by0, bx1, by1 = poly.bounds
            matched_label = ""
            for tx, ty, label in texts_mm:
                if poly.buffer(120.0).contains(Point(tx, ty)):
                    matched_label = label
                    break
            kind = _classify_room_kind(matched_label) if matched_label else ("wc" if poly.area < 4.5e6 else "bedroom")
            name = matched_label or f"Phòng {idx}"
            coords = [[int(round(px)), int(round(py))] for px, py in list(poly.exterior.coords)[:-1]]
            rooms.append({
                "id": f"SP-DXF-{idx:02d}",
                "name": name,
                "kind": kind,
                "area_m2": round(poly.area * 1e-6, 2),
                "rect_mm": [int(round(bx0)), int(round(by0)), int(round(bx1 - bx0)), int(round(by1 - by0))],
                "polygon_mm": coords,
            })

    out = {
        "ok": True,
        "source_dxf": ap,
        "unit_detected": unit_detected,
        "site_width_mm": site_w_mm,
        "site_depth_mm": site_d_mm,
        "walls": norm_walls,
        "openings": openings,
        "rooms": rooms,
    }
    payload_bytes = len(json.dumps(out, ensure_ascii=False).encode("utf-8"))
    out["stats"] = {
        "raw_segments": len(raw_segs),
        "raw_arcs": len(raw_arcs),
        "raw_texts": len(raw_texts),
        "wall_pairs_found": wall_pairs_found,
        "walls_count": len(norm_walls),
        "openings_count": len(openings),
        "rooms_count": len(rooms),
        "payload_bytes": payload_bytes,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }
    return out


def dxf_floorplan_to_bim(
    projects_root: str | None,
    cad_path: str,
    *,
    floors: int = 1,
    storey_id: str = "F1",
    project_code: str | None = None,
    build_ifc: bool = True,
    build_glb: bool = True,
) -> dict[str, Any]:
    """Import `.dxf` (or `.dwg` via local converter) -> Planar Graph -> OpenBIM `design_spec.json` + IFC4 + GLB."""
    from .multimodal_bim_pipeline import resolve_default_projects_root

    ap = os.path.abspath(os.path.expanduser(cad_path))
    if not os.path.isfile(ap):
        raise FileNotFoundError(f"Không tìm thấy file CAD: {ap}")

    tmp_dir: str | None = None
    dxf_path = ap
    if ap.lower().endswith(".dwg"):
        tmp_dir = tempfile.mkdtemp(prefix="cf-dwg-")
        dxf_path = convert_dwg_to_dxf_local(ap, tmp_dir)

    try:
        planar = parse_dxf_to_planar_graph(dxf_path)
    finally:
        if tmp_dir:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    root = os.path.abspath(projects_root) if projects_root else resolve_default_projects_root()
    w_m = round(max(3.5, planar["site_width_mm"] / 1000.0), 2)
    l_m = round(max(4.0, planar["site_depth_mm"] / 1000.0), 2)
    code = project_code or f"DXF-{uuid.uuid4().hex[:6].upper()}"
    inferred_br = max(1, sum(1 for r in planar["rooms"] if r["kind"] == "bedroom"))

    up = aa_house_types.upsert_ui_design_project(
        root,
        {
            "name": f"Mặt bằng CAD {w_m:g}×{l_m:g}m",
            "projectCode": code,
            "cadfabricProjectId": code.lower(),
            "houseType": "biet_thu" if w_m >= 7.5 else "nha_pho",
            "landWidth": w_m,
            "landLength": l_m,
            "floors": max(1, min(6, int(floors))),
            "bedrooms": inferred_br,
            "style": "Hiện đại",
            "roofType": "Mái bằng",
            "exterior": {"renderEngine": "standalone_glb", "autoCyclesOnBuild": False},
        },
        build_3d=True,
        use_ai=False,
    )
    pdir = up["projectDir"]
    rev = up["rev"]

    dst_cad = os.path.join(pdir, "inputs", os.path.basename(ap))
    os.makedirs(os.path.dirname(dst_cad), exist_ok=True)
    if os.path.abspath(ap) != os.path.abspath(dst_cad):
        shutil.copyfile(ap, dst_cad)

    spec, spath = E.load_spec(pdir, rev)
    sim = copy.deepcopy(spec)
    proj_id = str(sim.get("project_id") or code)
    sim.setdefault("site", {})["width_mm"] = int(planar["site_width_mm"])
    sim.setdefault("site", {})["depth_mm"] = int(planar["site_depth_mm"])

    kept_spaces = [sp for sp in (sim.get("spaces") or []) if sp.get("storey_id") != storey_id]
    for rm in planar["rooms"]:
        kept_spaces.append({
            "id": rm["id"],
            "ifc_guid": deterministic_ifc_guid(proj_id, f"SPACE:{rm['id']}"),
            "storey_id": storey_id,
            "name": rm["name"],
            "kind": rm["kind"],
            "rect_mm": list(rm["rect_mm"]),
            "polygon_mm": list(rm["polygon_mm"]),
            "status": "USER_CONFIRMED",
        })
    sim["spaces"] = kept_spaces

    kept_walls = [w for w in (sim.get("walls") or []) if w.get("storey_id") != storey_id]
    for w in planar["walls"]:
        kept_walls.append({
            "id": w["id"],
            "ifc_guid": deterministic_ifc_guid(proj_id, f"WALL:{w['id']}"),
            "storey_id": storey_id,
            "start_mm": list(w["start_mm"]),
            "end_mm": list(w["end_mm"]),
            "thickness_mm": int(w["thickness_mm"]),
            "height_mm": int(w["height_mm"]),
            "is_exterior": bool(w["is_exterior"]),
            "status": "USER_CONFIRMED",
        })
    sim["walls"] = kept_walls

    kept_ops = [op for op in (sim.get("openings") or []) if op.get("storey_id") != storey_id]
    for op in planar["openings"]:
        kept_ops.append({
            "id": op["id"],
            "ifc_guid": deterministic_ifc_guid(proj_id, f"OPEN:{op['id']}"),
            "storey_id": storey_id,
            "host_wall_id": op["host_wall_id"],
            "kind": op["kind"],
            "sku": "WIN-ALUM-SLIDE-1500" if op["kind"] == "window" else "DOOR-WOOD-1PANEL-900x2200",
            "offset_mm": int(op["offset_mm"]),
            "width_mm": int(op["width_mm"]),
            "height_mm": int(op["height_mm"]),
            "sill_mm": int(op.get("sill_mm") or 0),
            "status": "USER_CONFIRMED",
        })
    sim["openings"] = kept_ops

    kept_fx = [fx for fx in (sim.get("fixtures") or []) if fx.get("storey_id") != storey_id]
    for rm in planar["rooms"]:
        try:
            placed = spatial_solver.solve_room_furniture_layout(sim, storey_id, rm["id"])
            kept_fx.extend(placed.get("fixtures") or [])
        except Exception:
            pass
    sim["fixtures"] = kept_fx
    sim = E.propagate_spec(sim)
    sim = aa_template_3d.refresh_spec_blueprint_3d(sim)

    with open(spath, "w", encoding="utf-8") as fh:
        json.dump(sim, fh, ensure_ascii=False, indent=2)

    rdir = os.path.dirname(os.path.abspath(spath))
    ifc_path = os.path.join(rdir, "build", "design.ifc")
    if build_ifc:
        os.makedirs(os.path.dirname(ifc_path), exist_ok=True)
        ifc_builder.compile_ifc4(sim, ifc_path)

    glb_path = os.path.join(rdir, "ai_architect", "building_standalone.glb")
    if build_glb:
        os.makedirs(os.path.dirname(glb_path), exist_ok=True)
        aa_glb_standalone.export_fast_standalone_glb(sim, glb_path)

    bim_history.commit_transaction(
        pdir,
        rev,
        actor="ai_chat",
        source="dxf_floorplan_to_bim",
        severity="major",
        prompt=f"Import CAD floorplan into {len(planar['rooms'])} rooms on {storey_id}",
        summary_vi=[f"Nhập mặt bằng DXF: {len(planar['walls'])} tường, {len(planar['openings'])} cửa, {len(planar['rooms'])} phòng"],
        tool_calls=[{"tool": "bim_dxf_floorplan_to_bim", "params": {"storey_id": storey_id, "rooms": len(planar["rooms"])}}],
        before_spec=spec,
        after_spec=sim,
    )

    return {
        "ok": True,
        "mode": "dxf_floorplan_to_bim",
        "project_dir": pdir,
        "project_id": up["projectId"],
        "rev": rev,
        "planar_graph": planar,
        "outputs": {
            "source_cad": dst_cad,
            "spec_path": spath,
            "ifc_path": ifc_path if os.path.isfile(ifc_path) else None,
            "glb_path": glb_path if os.path.isfile(glb_path) else None,
        },
    }
