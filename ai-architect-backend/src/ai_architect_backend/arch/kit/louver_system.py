"""Parametric Agent-First Sun-Shading Louver System (`Auto Lam` -> 3D + QTO/BOQ + SQLite History)."""
from __future__ import annotations

import copy
import json
import math
import os
import random
import time
from typing import Any

from ..spec_schema import deterministic_ifc_guid


_MATERIAL_PALETTE: dict[str, tuple[str, str]] = {
    "wood_plastic": ("wood", "#B86E38"),
    "aluminum": ("frame", "#262E3A"),
    "teak_wood": ("wood", "#9E5D30"),
    "champagne_alu": ("frame", "#B89B72"),
}


def _facade_bearings(north_angle_deg: float) -> dict[str, float]:
    """Return outward compass bearing (0=North, 90=East, 180=South, 270=West) per facade."""
    n = float(north_angle_deg or 0.0) % 360.0
    # Model coordinates: +Z is front (south=180 when north=0), -Z is rear (0), +X is right (90), -X is left (270)
    return {
        "front": (180.0 + n) % 360.0,
        "right": (90.0 + n) % 360.0,
        "rear": (0.0 + n) % 360.0,
        "left": (270.0 + n) % 360.0,
    }


def _west_sun_score(bearing_deg: float) -> float:
    """Score closeness to peak afternoon West/Southwest solar exposure (~265°)."""
    diff = abs(((bearing_deg - 265.0 + 180.0) % 360.0) - 180.0)
    return max(0.0, 180.0 - diff)


def recommend_louver_facade_from_sun(spec: dict[str, Any]) -> dict[str, Any]:
    """Recommend best facade and blade angle using site north orientation & West-sun rules."""
    site = spec.get("site") or {}
    north_deg = float(site.get("north_angle_deg") or 0.0)
    bearings = _facade_bearings(north_deg)

    # Prefer front/left/right over rear for street-facing townhouse lots unless rear is strictly West
    best_facade = max(
        ("front", "left", "right", "rear"),
        key=lambda f: (_west_sun_score(bearings[f]), 1 if f == "front" else 0),
    )
    bearing = bearings[best_facade]
    west_exposed = 215.0 <= bearing <= 315.0
    blade_angle = 30.0 if west_exposed else 0.0
    reason_vi = (
        f"Mặt {best_facade} (hướng {bearing:.0f}°) hứng nắng chiều Tây/Tây Nam: xoay lam {blade_angle:.0f}° giảm bức xạ trực tiếp."
        if west_exposed
        else f"Mặt {best_facade} (hướng {bearing:.0f}°) được chọn làm lam kiến trúc tạo nhịp mặt tiền."
    )
    return {
        "facade": best_facade,
        "bearing_deg": round(bearing, 1),
        "west_exposed": west_exposed,
        "blade_angle_deg": blade_angle,
        "reason_vi": reason_vi,
    }


def _storey_bounds_m(spec: dict[str, Any], storey_id: str) -> tuple[float, float, str]:
    """Return `(y0_m, height_m, resolved_storey_id)` for target storey."""
    storeys = [s for s in (spec.get("storeys") or []) if not s.get("is_roof") and str(s.get("id", "")).upper() != "ROOF"]
    if not storeys:
        return (3.45 if storey_id != "F1" else 0.0, 3.3, storey_id or "F2")

    target = next((s for s in storeys if str(s.get("id")) == storey_id), None)
    if target is None:
        target = storeys[1] if len(storeys) > 1 else storeys[0]
    y0_m = float(target.get("elevation_mm") or 0.0) / 1000.0
    h_m = max(2.4, float(target.get("height_mm") or 3300.0) / 1000.0)
    return (y0_m, h_m, str(target.get("id") or storey_id))


def _building_footprint_m(spec: dict[str, Any]) -> tuple[float, float]:
    site = spec.get("site") or {}
    bp = spec.get("blueprint_3d") or {}
    w_m = float(bp.get("width") or (float(site.get("width_mm") or 5200.0) / 1000.0))
    if bp.get("depth"):
        d_m = float(bp["depth"])
    elif site.get("depth_mm"):
        d_m = max(5.5, (float(site["depth_mm"]) - float(site.get("front_setback_mm") or 0) - float(site.get("rear_setback_mm") or 0)) / 1000.0)
    else:
        d_m = 12.0
    return (max(3.6, min(24.0, w_m)), max(5.0, min(28.0, d_m)))


def _opening_intervals_u(spec: dict[str, Any], facade: str, storey_id: str, span_m: float) -> list[tuple[float, float]]:
    """Return normalized [u0, u1] intervals along the facade occupied by doors/windows on `storey_id`."""
    walls_by_id = {str(w.get("id")): w for w in (spec.get("walls") or []) if isinstance(w, dict)}
    site = spec.get("site") or {}
    site_w = float(site.get("width_mm") or (span_m * 1000.0))
    site_d = float(site.get("depth_mm") or (span_m * 1000.0))

    intervals: list[tuple[float, float]] = []
    for op in spec.get("openings") or []:
        if not isinstance(op, dict) or str(op.get("storey_id") or "") != storey_id:
            continue
        w = walls_by_id.get(str(op.get("host_wall_id") or ""))
        if not w or not w.get("is_exterior"):
            continue
        x0, y0 = float(w["start_mm"][0]), float(w["start_mm"][1])
        x1, y1 = float(w["end_mm"][0]), float(w["end_mm"][1])
        is_horiz = abs(y1 - y0) < 150.0
        is_vert = abs(x1 - x0) < 150.0
        ym = 0.5 * (y0 + y1)
        xm = 0.5 * (x0 + x1)

        matches = False
        if facade == "front" and is_horiz and ym <= site_d * 0.45:
            matches = True
        elif facade == "rear" and is_horiz and ym >= site_d * 0.55:
            matches = True
        elif facade == "left" and is_vert and xm <= site_w * 0.45:
            matches = True
        elif facade == "right" and is_vert and xm >= site_w * 0.55:
            matches = True
        if not matches:
            continue

        w_len = max(1000.0, math.hypot(x1 - x0, y1 - y0))
        off = max(0.0, float(op.get("offset_mm") or 0.0))
        ow = max(600.0, float(op.get("width_mm") or 900.0))
        u0 = max(0.0, min(1.0, off / w_len))
        u1 = max(u0, min(1.0, (off + ow) / w_len))
        intervals.append((u0, u1))
    return intervals


def compile_louver_system(
    spec: dict[str, Any],
    *,
    facade: str = "auto",
    storey_id: str = "F2",
    orientation: str = "vertical",
    pattern: str = "uniform",
    material: str = "wood_plastic",
    slat_width_mm: float = 60.0,
    slat_depth_mm: float = 120.0,
    spacing_mm: float = 120.0,
    blade_angle_deg: float | None = None,
    coverage_ratio: float = 0.45,
    cutout_openings: bool = True,
) -> dict[str, Any]:
    """Compile a deterministic parametric sun-shading louver array + QTO record."""
    solar_rec = recommend_louver_facade_from_sun(spec)
    resolved_facade = str(facade or "auto").strip().lower()
    if resolved_facade in ("auto", ""):
        resolved_facade = solar_rec["facade"]
    if resolved_facade not in ("front", "rear", "left", "right"):
        resolved_facade = "front"

    bearings = _facade_bearings(float((spec.get("site") or {}).get("north_angle_deg") or 0.0))
    bearing_deg = bearings[resolved_facade]
    west_exposed = 215.0 <= bearing_deg <= 315.0

    y0_m, storey_h_m, resolved_sid = _storey_bounds_m(spec, storey_id)
    w_m, d_m = _building_footprint_m(spec)
    span_m = w_m if resolved_facade in ("front", "rear") else d_m

    orient = "horizontal" if str(orientation or "").lower().startswith("horiz") else "vertical"
    pat = str(pattern or "uniform").strip().lower()
    if pat not in ("uniform", "rhythmic", "alternating"):
        pat = "uniform"

    mat_key = str(material or "wood_plastic").strip().lower()
    mat_kind, color_hex = _MATERIAL_PALETTE.get(mat_key, _MATERIAL_PALETTE["wood_plastic"])

    slat_w_m = max(0.03, min(0.25, float(slat_width_mm) / 1000.0))
    slat_d_m = max(0.04, min(0.45, float(slat_depth_mm) / 1000.0))
    gap_m = max(0.05, min(0.60, float(spacing_mm) / 1000.0))
    cov = max(0.20, min(1.0, float(coverage_ratio)))

    angle_deg = float(blade_angle_deg) if blade_angle_deg is not None else (30.0 if west_exposed else 0.0)
    angle_rad = math.radians(angle_deg)

    # Position panel on right half (front/rear) or middle segment (left/right) unless full coverage
    margin_m = 0.20
    zone_len_m = max(1.0, (span_m - 2.0 * margin_m) * cov)
    u_start = 0.5 - (zone_len_m / span_m) * 0.5 if cov >= 0.85 else (1.0 - (margin_m + zone_len_m) / span_m)
    u_end = min(0.98, u_start + zone_len_m / span_m)

    opening_zones = _opening_intervals_u(spec, resolved_facade, resolved_sid, span_m) if cutout_openings else []
    cutout_openings_count = 0

    panel_y0 = y0_m + 0.18
    panel_h = max(1.8, storey_h_m - 0.36)
    slats: list[dict[str, Any]] = []
    total_linear_m = 0.0
    rng = random.Random(f"{resolved_facade}:{resolved_sid}:{pat}")

    # Facade mounting plane (just proud of exterior wall)
    offset_out = slat_d_m * 0.5 + 0.06
    if orient == "vertical":
        step = slat_w_m + gap_m
        cursor = u_start * span_m
        limit = u_end * span_m
        idx = 0
        while cursor <= limit + 1e-6:
            u = cursor / span_m
            blocked = any((oz0 - 0.02) <= u <= (oz1 + 0.02) for oz0, oz1 in opening_zones)
            if blocked:
                cutout_openings_count += 1
            else:
                local_depth = slat_d_m * (1.25 if (pat == "alternating" and idx % 2 == 1) else (0.85 + 0.35 * rng.random() if pat == "rhythmic" else 1.0))
                coord = -span_m * 0.5 + cursor
                if resolved_facade == "front":
                    px, pz, rot_y = coord, d_m * 0.5 + offset_out, angle_rad
                    sx, sy, sz = slat_w_m, panel_h, local_depth
                elif resolved_facade == "rear":
                    px, pz, rot_y = coord, -d_m * 0.5 - offset_out, angle_rad
                    sx, sy, sz = slat_w_m, panel_h, local_depth
                elif resolved_facade == "right":
                    px, pz, rot_y = w_m * 0.5 + offset_out, coord, angle_rad
                    sx, sy, sz = local_depth, panel_h, slat_w_m
                else:
                    px, pz, rot_y = -w_m * 0.5 - offset_out, coord, angle_rad
                    sx, sy, sz = local_depth, panel_h, slat_w_m
                slats.append({
                    "kind": "box",
                    "partId": "louvers",
                    "matKind": mat_kind,
                    "colorHex": color_hex,
                    "pos": [round(px, 4), round(panel_y0 + panel_h * 0.5, 4), round(pz, 4)],
                    "size": [round(sx, 4), round(sy, 4), round(sz, 4)],
                    "rotY": round(rot_y, 4),
                    "floor": 99 if resolved_sid == "ROOF" else 2,
                    "storey_id": resolved_sid,
                    "tag": "parametric_louver_slat",
                })
                total_linear_m += panel_h
            idx += 1
            step_delta = step * (0.75 + 0.55 * rng.random()) if pat == "rhythmic" else step
            cursor += max(0.06, step_delta)

        # If wide balcony/loggia doors left < 3 full-height slats, add upper-transom sun-breaker blades above door lintel
        if len(slats) < 3 and opening_zones:
            transom_h = min(0.85, max(0.55, storey_h_m * 0.24))
            transom_y0 = y0_m + storey_h_m - transom_h - 0.12
            t_cursor = u_start * span_m
            t_idx = 0
            while t_cursor <= limit + 1e-6:
                u = t_cursor / span_m
                in_opening = any((oz0 - 0.01) <= u <= (oz1 + 0.01) for oz0, oz1 in opening_zones)
                if in_opening:
                    local_depth = slat_d_m * (1.2 if (pat == "alternating" and t_idx % 2 == 1) else 1.0)
                    coord = -span_m * 0.5 + t_cursor
                    if resolved_facade == "front":
                        px, pz, rot_y = coord, d_m * 0.5 + offset_out, angle_rad
                        sx, sy, sz = slat_w_m, transom_h, local_depth
                    elif resolved_facade == "rear":
                        px, pz, rot_y = coord, -d_m * 0.5 - offset_out, angle_rad
                        sx, sy, sz = slat_w_m, transom_h, local_depth
                    elif resolved_facade == "right":
                        px, pz, rot_y = w_m * 0.5 + offset_out, coord, angle_rad
                        sx, sy, sz = local_depth, transom_h, slat_w_m
                    else:
                        px, pz, rot_y = -w_m * 0.5 - offset_out, coord, angle_rad
                        sx, sy, sz = local_depth, transom_h, slat_w_m
                    slats.append({
                        "kind": "box",
                        "partId": "louvers",
                        "matKind": mat_kind,
                        "colorHex": color_hex,
                        "pos": [round(px, 4), round(transom_y0 + transom_h * 0.5, 4), round(pz, 4)],
                        "size": [round(sx, 4), round(sy, 4), round(sz, 4)],
                        "rotY": round(rot_y, 4),
                        "floor": 99 if resolved_sid == "ROOF" else 2,
                        "storey_id": resolved_sid,
                        "tag": "parametric_louver_slat",
                    })
                    total_linear_m += transom_h
                t_idx += 1
                t_cursor += step
    else:
        step = slat_w_m + gap_m
        y_cur = panel_y0 + 0.12
        y_lim = panel_y0 + panel_h - 0.10
        idx = 0
        bar_len = max(0.8, (u_end - u_start) * span_m)
        center_along = -span_m * 0.5 + (u_start + u_end) * 0.5 * span_m
        while y_cur <= y_lim + 1e-6:
            local_depth = slat_d_m * (1.25 if (pat == "alternating" and idx % 2 == 1) else 1.0)
            if resolved_facade in ("front", "rear"):
                pz = (d_m * 0.5 + offset_out) if resolved_facade == "front" else (-d_m * 0.5 - offset_out)
                px, sx, sy, sz = center_along, bar_len, slat_w_m, local_depth
            else:
                px = (w_m * 0.5 + offset_out) if resolved_facade == "right" else (-w_m * 0.5 - offset_out)
                pz, sx, sy, sz = center_along, local_depth, slat_w_m, bar_len
            slats.append({
                "kind": "box",
                "partId": "louvers",
                "matKind": mat_kind,
                "colorHex": color_hex,
                "pos": [round(px, 4), round(y_cur, 4), round(pz, 4)],
                "size": [round(sx, 4), round(sy, 4), round(sz, 4)],
                "rotY": 0.0,
                "floor": 2,
                "storey_id": resolved_sid,
                "tag": "parametric_louver_slat",
            })
            total_linear_m += bar_len
            idx += 1
            y_cur += step

    louver_id = f"LOUVER-{resolved_facade.upper()}-{resolved_sid}"
    qto_id = f"PARAM-{louver_id}"
    projected_area_m2 = round(zone_len_m * panel_h, 2)
    total_linear_m = round(total_linear_m, 2)

    qto_record = {
        "element_id": qto_id,
        "ifc_guid": deterministic_ifc_guid("LOUVER", qto_id),
        "storey_id": resolved_sid,
        "wbs": "04_ARCHITECTURAL_FINISHES",
        "work_code": "LOUVER_SLAT_LINEAR_M",
        "description": (
            f"Hệ lam chắn nắng {orient} mặt {resolved_facade} ({resolved_sid}, {len(slats)} thanh "
            f"{int(round(slat_w_m*1000))}×{int(round(slat_d_m*1000))}mm, bước {int(round(gap_m*1000))}mm, "
            f"góc {angle_deg:.0f}°)"
        ),
        "qty": total_linear_m,
        "unit": "md",
        "formula": f"{len(slats)} thanh × chiều dài thực tế (trừ {cutout_openings_count} thanh giao cửa)",
        "status": "VERIFIED",
    }

    metrics = {
        "id": louver_id,
        "facade": resolved_facade,
        "storey_id": resolved_sid,
        "bearing_deg": round(bearing_deg, 1),
        "west_exposed": west_exposed,
        "orientation": orient,
        "pattern": pat,
        "material": mat_key,
        "slat_count": len(slats),
        "slat_width_mm": round(slat_w_m * 1000.0, 1),
        "slat_depth_mm": round(slat_d_m * 1000.0, 1),
        "spacing_mm": round(gap_m * 1000.0, 1),
        "blade_angle_deg": round(angle_deg, 1),
        "total_linear_m": total_linear_m,
        "projected_area_m2": projected_area_m2,
        "cutout_openings_count": cutout_openings_count,
    }

    return {
        "id": louver_id,
        "solar_recommendation": solar_rec,
        "metrics": metrics,
        "qto_record": qto_record,
        "blueprint_elements": slats,
    }


def apply_louver_system_to_project(
    project_dir: str,
    rev: str = "rev1",
    *,
    facade: str = "auto",
    storey_id: str = "F2",
    orientation: str = "vertical",
    pattern: str = "uniform",
    material: str = "wood_plastic",
    slat_width_mm: float = 60.0,
    slat_depth_mm: float = 120.0,
    spacing_mm: float = 120.0,
    blade_angle_deg: float | None = None,
    coverage_ratio: float = 0.45,
    cutout_openings: bool = True,
    rebuild_ifc: bool = False,
) -> dict[str, Any]:
    """Compile Auto Lam, update `design_spec.json` + BOQ, and record undoable SQLite tx."""
    from .. import aa_template_3d, bim_history, engine as E
    from ..cost_vn import estimate_project_cost, export_cost_deliverables
    from ..flow_io import _write_json
    from ..ifc_builder import compile_ifc4
    from ..qto_engine import compute_project_qto

    t0 = time.perf_counter()
    spec, spath = E.load_spec(project_dir, rev)
    before_spec = copy.deepcopy(spec)

    compiled = compile_louver_system(
        spec,
        facade=facade,
        storey_id=storey_id,
        orientation=orientation,
        pattern=pattern,
        material=material,
        slat_width_mm=slat_width_mm,
        slat_depth_mm=slat_depth_mm,
        spacing_mm=spacing_mm,
        blade_angle_deg=blade_angle_deg,
        coverage_ratio=coverage_ratio,
        cutout_openings=cutout_openings,
    )

    existing_louvers = [
        item for item in (spec.get("parametric_louvers") or [])
        if isinstance(item, dict) and item.get("id") != compiled["id"]
    ]
    existing_louvers.append({
        "id": compiled["id"],
        "metrics": compiled["metrics"],
        "blueprint_elements": compiled["blueprint_elements"],
    })
    spec["parametric_louvers"] = existing_louvers

    qto_rec = compiled["qto_record"]
    existing_qto = [
        it for it in (spec.get("parametric_qto_elements") or [])
        if isinstance(it, dict) and it.get("element_id") != qto_rec["element_id"]
    ]
    existing_qto.append(qto_rec)
    spec["parametric_qto_elements"] = existing_qto

    spec = aa_template_3d.refresh_spec_blueprint_3d(spec)
    _write_json(spath, spec)

    rdir = os.path.dirname(os.path.abspath(spath))
    pb_path = E.project_pricebook(project_dir)
    qto = compute_project_qto(spec, pricebook_path=pb_path)
    est = estimate_project_cost(spec, qto, pricebook_path=pb_path)
    export_cost_deliverables(qto, est, os.path.join(rdir, "cost"))

    if rebuild_ifc:
        compile_ifc4(spec, os.path.join(rdir, "build", "design.ifc"))

    m = compiled["metrics"]
    summary_vi = [
        f"Auto Lam mặt {m['facade']} ({m['storey_id']}): {m['slat_count']} thanh = {m['total_linear_m']} md",
        compiled["solar_recommendation"]["reason_vi"],
    ]
    tx = bim_history.commit_transaction(
        project_dir,
        rev,
        actor="ai_agent",
        source="parametric_louver",
        severity="minor",
        prompt=f"Bố trí hệ lam chắn nắng tự động mặt {m['facade']} ({m['storey_id']})",
        summary_vi=summary_vi,
        tool_calls=[{"tool": "bim_add_louver_system", "args": m}],
        before_spec=before_spec,
        after_spec=spec,
        metrics={"louver_linear_m": m["total_linear_m"], "slat_count": m["slat_count"]},
    )

    return {
        "ok": True,
        "rev": rev,
        "txUid": tx.get("txUid"),
        "louver": compiled["id"],
        "metrics": m,
        "solarRecommendation": compiled["solar_recommendation"],
        "qtoRecord": qto_rec,
        "boqSummary": est.get("mode_2_detailed_boq_summary") or {},
        "summaryVi": summary_vi,
        "elapsedMs": round((time.perf_counter() - t0) * 1000.0, 2),
    }
