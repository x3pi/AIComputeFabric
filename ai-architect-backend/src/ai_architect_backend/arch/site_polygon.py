"""Polygonal Site Lot (VN-2000 / Irregular Lots) & QCVN 01:2021/BXD Planning Compliance.

Supports:
- Converting Vietnamese cadastral coordinates (`vn2000_coords_m`: `[[X_north_m, Y_east_m], ...]`)
  into local millimeter building-axis coordinates aligned to the front boundary edge `(P0 -> P1)`.
- Preset irregular lot shapes (`rect`, `trapezoid_rear_wide`, `trapezoid_rear_narrow`, `corner_chamfer`).
- Exact Shapely polygon area, edge lengths, buildable setback polygon (`buildable_polygon_mm`),
  QCVN 01:2021/BXD maximum building density interpolation, and balcony overhang limits by road width.
"""
from __future__ import annotations

import math
from typing import Any

from shapely.geometry import Polygon


def _signed_area_2d(pts: list[list[float]]) -> float:
    n = len(pts)
    if n < 3:
        return 0.0
    return 0.5 * sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))


def _ensure_ccw(pts: list[list[float]]) -> list[list[float]]:
    if _signed_area_2d(pts) < 0:
        return list(reversed(pts))
    return list(pts)


def vn2000_to_local_polygon_mm(vn2000_coords_m: list[list[float]]) -> tuple[list[list[float]], dict[str, Any]]:
    """Convert VN-2000 cadastral `[X_north_m, Y_east_m]` corners into local CCW millimeter `[x_mm, y_mm]`.

    In Vietnamese VN-2000 surveying, X is North and Y is East. We map East -> +x_raw, North -> +y_raw,
    translate P0 to origin, and rotate so front edge (P0 -> P1) aligns with local +X.
    """
    if not vn2000_coords_m or len(vn2000_coords_m) < 3:
        raise ValueError("`vn2000_coords_m` requires at least 3 corner coordinates.")

    raw_pts_m = [[float(p[0]), float(p[1])] for p in vn2000_coords_m]
    # Remove closing duplicate vertex if supplied
    if len(raw_pts_m) > 3 and math.hypot(raw_pts_m[0][0] - raw_pts_m[-1][0], raw_pts_m[0][1] - raw_pts_m[-1][1]) < 1e-4:
        raw_pts_m = raw_pts_m[:-1]

    # Surveying (North=X, East=Y) -> Cartesian plan (x=East, y=North)
    cart_m = [(p[1], p[0]) for p in raw_pts_m]
    x0, y0 = cart_m[0]
    x1, y1 = cart_m[1]
    dx, dy = x1 - x0, y1 - y0
    theta = math.atan2(dy, dx)
    cos_t, sin_t = math.cos(-theta), math.sin(-theta)

    local_mm: list[list[float]] = []
    for cx, cy in cart_m:
        rx = (cx - x0) * cos_t - (cy - y0) * sin_t
        ry = (cx - x0) * sin_t + (cy - y0) * cos_t
        local_mm.append([rx * 1000.0, ry * 1000.0])

    # Ensure positive Y into the lot (flip Y if polygon sits in -Y)
    avg_y = sum(p[1] for p in local_mm) / max(1, len(local_mm))
    if avg_y < 0:
        local_mm = [[p[0], -p[1]] for p in local_mm]

    min_x = min(p[0] for p in local_mm)
    min_y = min(p[1] for p in local_mm)
    shifted_mm = [[round(p[0] - min_x, 1), round(p[1] - min_y, 1)] for p in local_mm]
    shifted_mm = _ensure_ccw(shifted_mm)

    edge_lengths_m = [
        round(
            math.hypot(
                raw_pts_m[(i + 1) % len(raw_pts_m)][0] - raw_pts_m[i][0],
                raw_pts_m[(i + 1) % len(raw_pts_m)][1] - raw_pts_m[i][1],
            ),
            3,
        )
        for i in range(len(raw_pts_m))
    ]
    cadastral = {
        "datum": "VN-2000",
        "origin_vn2000_m": raw_pts_m[0],
        "azimuth_deg": round(math.degrees(theta) % 360.0, 2),
        "raw_corners_vn2000_m": raw_pts_m,
        "edge_lengths_m": edge_lengths_m,
    }
    return shifted_mm, cadastral


def build_preset_site_polygon_mm(
    width_mm: float,
    depth_mm: float,
    lot_shape: str = "rect",
    rear_width_mm: float | None = None,
    chamfer_mm: float = 0.0,
) -> list[list[float]]:
    """Construct canonical local CCW millimeter vertices for rectangular, trapezoid, or corner-chamfered lots."""
    W = max(1000.0, float(width_mm))
    D = max(1000.0, float(depth_mm))
    shape = str(lot_shape or "rect").strip().lower()

    if shape in ("trapezoid_rear_wide", "trapezoid_rear_narrow", "no_hau", "top_hau"):
        rw = float(rear_width_mm) if rear_width_mm is not None else (W * 1.2 if "wide" in shape or "no_hau" in shape else W * 0.8)
        rw = max(1000.0, rw)
        max_w = max(W, rw)
        fx0 = (max_w - W) * 0.5
        rx0 = (max_w - rw) * 0.5
        return [
            [round(fx0, 1), 0.0],
            [round(fx0 + W, 1), 0.0],
            [round(rx0 + rw, 1), round(D, 1)],
            [round(rx0, 1), round(D, 1)],
        ]

    if shape in ("corner_chamfer", "vat_goc"):
        ch = float(chamfer_mm) if chamfer_mm and chamfer_mm > 0 else min(W, D) * 0.18
        ch = max(300.0, min(ch, min(W, D) * 0.45))
        return [
            [0.0, 0.0],
            [round(W - ch, 1), 0.0],
            [round(W, 1), round(ch, 1)],
            [round(W, 1), round(D, 1)],
            [0.0, round(D, 1)],
        ]

    return [[0.0, 0.0], [round(W, 1), 0.0], [round(W, 1), round(D, 1)], [0.0, round(D, 1)]]


def max_building_density_qcvn_01(area_m2: float) -> float:
    """QCVN 01:2021/BXD Table 2.8 residential lot maximum building density (%)."""
    a = max(0.0, float(area_m2))
    breakpoints = [
        (50.0, 100.0),
        (75.0, 90.0),
        (100.0, 80.0),
        (200.0, 70.0),
        (300.0, 60.0),
        (500.0, 50.0),
        (1000.0, 40.0),
    ]
    if a <= breakpoints[0][0]:
        return breakpoints[0][1]
    if a >= breakpoints[-1][0]:
        return breakpoints[-1][1]
    for (a0, d0), (a1, d1) in zip(breakpoints, breakpoints[1:]):
        if a0 <= a <= a1:
            t = (a - a0) / (a1 - a0)
            return round(d0 + t * (d1 - d0), 1)
    return 40.0


def max_balcony_overhang_m(road_width_m: float) -> float:
    """Vietnamese urban planning regulation for front balcony projection beyond red-line (`chỉ giới đường đỏ`)."""
    rw = float(road_width_m)
    if rw < 7.0:
        return 0.0
    if rw < 12.0:
        return 0.9
    if rw < 15.0:
        return 1.2
    return 1.4


def _compute_buildable_polygon_mm(
    poly: Polygon,
    front_sb: float,
    rear_sb: float,
    left_sb: float,
    right_sb: float,
) -> list[list[float]]:
    minx, miny, maxx, maxy = poly.bounds
    sb_box = Polygon([
        (minx + left_sb, miny + front_sb),
        (maxx - right_sb, miny + front_sb),
        (maxx - right_sb, maxy - rear_sb),
        (minx + left_sb, maxy - rear_sb),
    ])
    clipped = poly.intersection(sb_box)
    side_sb = min(left_sb, right_sb)
    if side_sb > 0:
        inward = poly.buffer(-side_sb, join_style=2)
        if not inward.is_empty:
            clipped = clipped.intersection(inward)
    if clipped.is_empty or clipped.area < 1.0:
        coords = list(poly.exterior.coords)[:-1]
        return [[round(float(x), 1), round(float(y), 1)] for x, y in coords]
    if clipped.geom_type == "MultiPolygon":
        clipped = max(clipped.geoms, key=lambda g: g.area)
    coords = list(clipped.exterior.coords)[:-1]
    return _ensure_ccw([[round(float(x), 1), round(float(y), 1)] for x, y in coords])


def normalize_site_polygon(spec: dict) -> dict:
    """Normalize `spec['site']` polygonal geometry, buildable setback envelope, and QCVN 01:2021 planning metrics."""
    site = spec.setdefault("site", {})
    W = float(site.get("width_mm") or 5000.0)
    D = float(site.get("depth_mm") or 16000.0)
    site.setdefault("front_width_mm", int(round(W)))
    front_w = float(site["front_width_mm"])

    irregular_shapes = ("trapezoid_rear_wide", "trapezoid_rear_narrow", "no_hau", "top_hau", "corner_chamfer", "vat_goc")
    lot_shape_lc = str(site.get("lot_shape") or "").strip().lower()

    if isinstance(site.get("vn2000_coords_m"), list) and len(site["vn2000_coords_m"]) >= 3:
        poly_mm, cadastral = vn2000_to_local_polygon_mm(site["vn2000_coords_m"])
        site["polygon_mm"] = poly_mm
        site["cadastral"] = cadastral
        site["polygon_source"] = "vn2000"
    elif lot_shape_lc in irregular_shapes and site.get("polygon_source") != "explicit":
        site["polygon_mm"] = build_preset_site_polygon_mm(
            front_w,
            D,
            lot_shape=lot_shape_lc,
            rear_width_mm=site.get("rear_width_mm"),
            chamfer_mm=float(site.get("chamfer_mm") or 0.0),
        )
        site["polygon_source"] = "preset"
    elif isinstance(site.get("polygon_mm"), list) and len(site["polygon_mm"]) >= 3:
        pts = [[float(p[0]), float(p[1])] for p in site["polygon_mm"]]
        if len(pts) > 3 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-3:
            pts = pts[:-1]
        min_x = min(p[0] for p in pts)
        min_y = min(p[1] for p in pts)
        if min_x < 0.0 or min_y < 0.0:
            pts = [[p[0] - min_x, p[1] - min_y] for p in pts]
        site["polygon_mm"] = _ensure_ccw([[round(p[0], 1), round(p[1], 1)] for p in pts])
        if site.get("polygon_source") not in ("preset", "vn2000", "rect"):
            site["polygon_source"] = "explicit"
    else:
        site["polygon_mm"] = [[0.0, 0.0], [round(W, 1), 0.0], [round(W, 1), round(D, 1)], [0.0, round(D, 1)]]
        site["polygon_source"] = "rect"

    pts = site["polygon_mm"]
    poly = Polygon(pts)
    if not poly.is_valid:
        poly = poly.buffer(0)
        if poly.geom_type == "MultiPolygon":
            poly = max(poly.geoms, key=lambda g: g.area)
        pts = _ensure_ccw([[round(float(x), 1), round(float(y), 1)] for x, y in list(poly.exterior.coords)[:-1]])
        site["polygon_mm"] = pts

    minx, miny, maxx, maxy = poly.bounds
    bbox_w = round(maxx - minx, 1)
    bbox_d = round(maxy - miny, 1)
    if not site.get("width_mm") or bbox_w > W + 1.0 or site.get("vn2000_coords_m"):
        site["width_mm"] = int(round(bbox_w))
    if not site.get("depth_mm") or bbox_d > D + 1.0 or site.get("vn2000_coords_m"):
        site["depth_mm"] = int(round(bbox_d))

    area_m2 = round(poly.area / 1e6, 2)
    site["area_m2"] = area_m2
    rect_area_m2 = (float(site["width_mm"]) * float(site["depth_mm"])) / 1e6
    site["is_irregular_lot"] = bool(
        len(pts) != 4
        or abs(area_m2 - rect_area_m2) > max(0.05, rect_area_m2 * 0.005)
        or bool(site.get("vn2000_coords_m"))
    )
    site["edge_lengths_m"] = [
        round(math.hypot(pts[(i + 1) % len(pts)][0] - pts[i][0], pts[(i + 1) % len(pts)][1] - pts[i][1]) / 1000.0, 3)
        for i in range(len(pts))
    ]

    front_sb = float(site.get("front_setback_mm") or 0.0)
    rear_sb = float(site.get("rear_setback_mm") or 0.0)
    left_sb = float(site.get("left_setback_mm") or 0.0)
    right_sb = float(site.get("right_setback_mm") or 0.0)
    site["buildable_polygon_mm"] = _compute_buildable_polygon_mm(poly, front_sb, rear_sb, left_sb, right_sb)

    road_w_explicit = site.get("road_width_m") is not None
    road_w_m = float(site["road_width_m"]) if road_w_explicit else 6.0
    max_balc_m = max_balcony_overhang_m(road_w_m)
    max_dens_pct = max_building_density_qcvn_01(area_m2)

    # Check actual balcony overhang past front lot boundary (y < 0 when front_sb == 0)
    balc_overhang_m = 0.0
    for sp in spec.get("spaces") or []:
        if sp.get("kind") == "balcony" and sp.get("rect_mm"):
            ry = float(sp["rect_mm"][1])
            if ry < 0.0:
                balc_overhang_m = max(balc_overhang_m, abs(ry) / 1000.0)
    for sl in spec.get("slabs") or []:
        if sl.get("rect_mm") and float(sl["rect_mm"][1]) < 0.0:
            balc_overhang_m = max(balc_overhang_m, abs(float(sl["rect_mm"][1])) / 1000.0)

    site["planning_compliance"] = {
        "standard": "QCVN 01:2021/BXD",
        "road_width_m": round(road_w_m, 2),
        "road_width_assumed": not road_w_explicit,
        "max_balcony_overhang_m": max_balc_m,
        "actual_balcony_overhang_m": round(balc_overhang_m, 2),
        "balcony_overhang_ok": (balc_overhang_m <= max_balc_m + 0.02) if front_sb <= 10.0 else True,
        "max_density_pct": max_dens_pct,
    }
    return spec
