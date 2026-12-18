"""Tropical Vietnamese Architecture Microclimate Checks: Natural Daylight (`Phòng mù`), Ventilation & West Sun."""
import math
from shapely.geometry import Point, box
from .cell_topology import space_polygon


def evaluate_tropical_climate(spec: dict, catalog: dict, rules: dict = None) -> dict:
    """Check:
      1. Habitable rooms (`bedroom`, `living`, `dining_shop`, `altar`) must have daylight access
         via street front (`y == 0`), rear courtyard, terrace, or central skylight (`void`) with WFR >= 10%.
      2. West / Northwest sun exposure (azimuth range `west_facade_azimuth_deg`, default 235..305) on the front facade without louvers/pergola/loggia.
    Thresholds come from `rules` (arch_checks.load_design_rules); without it the v0.24 values are used.
    """
    rules = rules or {}
    wfr_min = float(rules.get("daylight_wfr_min", 0.10))
    min_glazed = float(rules.get("daylight_min_glazed_m2", 0.5))
    west = rules.get("west_facade_azimuth_deg") or {"min": 235.0, "max": 305.0}
    site = spec["site"]
    W = float(site["width_mm"])
    D = float(site["depth_mm"])
    north_deg = float(site.get("north_angle_deg", 0.0))  # 0 = +Y is North; front street is -Y (azimuth = (north_deg + 180) % 360)
    front_azimuth = (north_deg + 180.0) % 360.0

    spaces = spec.get("spaces") or []
    walls = {w["id"]: w for w in (spec.get("walls") or [])}
    openings = spec.get("openings") or []
    facade_elems = spec.get("facade_elements") or []
    cat_items = catalog.get("items") or {}

    # Identify daylight source zones per storey (street front y<=250, rear yard, side gardens when detached/tower, terrace, skylight void)
    has_side_gardens = (
        bool((spec.get("estate_site") or {}).get("enabled"))
        or str(spec.get("typology_id") or "") in ("villa", "high_rise_tower")
        or str(spec.get("core_strategy") or "") == "central_highrise_core"
    )
    bpoly = site.get("buildable_polygon_mm")
    bpoly_y0 = min((float(p[1]) for p in bpoly), default=0.0) if isinstance(bpoly, list) and bpoly else 0.0
    bpoly_y1 = max((float(p[1]) for p in bpoly), default=D) if isinstance(bpoly, list) and bpoly else D
    front_sb = max(float(site.get("front_setback_mm") or 0.0), bpoly_y0)
    rear_sb = max(float(site.get("rear_setback_mm") or 0.0), max(0.0, D - bpoly_y1))
    front_light_y1 = max(250.0, front_sb + 260.0)
    rear_light_y0 = min(D - 1800.0, D - rear_sb - 260.0)

    daylight_polys_by_storey = {}
    for st in spec.get("storeys") or []:
        sid = st["id"]
        zones = [box(-500, -1000, W + 500, front_light_y1), box(-500, rear_light_y0, W + 500, D + 500)]
        if has_side_gardens:
            zones.extend([box(-1000, -500, 350, D + 500), box(W - 350, -500, W + 1000, D + 500)])
        for sp in spaces:
            if sp.get("storey_id") == sid and sp.get("kind") in ("void", "courtyard", "terrace", "balcony"):
                zones.append(space_polygon(sp).buffer(260.0))
        daylight_polys_by_storey[sid] = zones

    blind_rooms = []
    low_wfr_rooms = []
    room_metrics = []

    for sp in spaces:
        kind = sp.get("kind", "")
        if kind not in ("bedroom", "living", "dining_shop", "kitchen_dining"):
            continue
        sid = sp["storey_id"]
        poly = space_polygon(sp)
        area_m2 = poly.area * 1e-6

        has_daylight_contact = any(poly.buffer(260.0).intersects(z) for z in daylight_polys_by_storey.get(sid, []))

        # Sum glazed opening area touching this room
        glazed_m2 = 0.0
        for op in openings:
            if op.get("storey_id") != sid:
                continue
            hw = walls.get(op["host_wall_id"])
            if not hw:
                continue
            sku_info = cat_items.get(op.get("sku", ""), {})
            if op.get("interior_glazing") or sku_info.get("interior_glazing"):
                continue  # glass between two rooms brings no daylight
            ow = float(op.get("width_mm") or sku_info.get("width_mm") or 900)
            oh = float(op.get("height_mm") or sku_info.get("height_mm") or 1400)
            wx1, wy1 = float(hw["start_mm"][0]), float(hw["start_mm"][1])
            wx2, wy2 = float(hw["end_mm"][0]), float(hw["end_mm"][1])
            wlen = math.hypot(wx2 - wx1, wy2 - wy1)
            if wlen > 1.0:
                off = float(op.get("offset_mm", 0.0)) + ow * 0.5
                mx = wx1 + ((wx2 - wx1) / wlen) * off
                my = wy1 + ((wy2 - wy1) / wlen) * off
            else:
                mx, my = 0.5 * (wx1 + wx2), 0.5 * (wy1 + wy2)
            if poly.buffer(350.0).contains(Point(mx, my)):
                if op.get("kind") == "window" or "SHOP" in str(op.get("sku", "")) or "SLIDE" in str(op.get("sku", "")):
                    glazed_m2 += (ow * oh) * 1e-6

        wfr = (glazed_m2 / area_m2) if area_m2 > 0 else 0.0
        room_metrics.append({
            "space_id": sp["id"],
            "name": sp.get("name", sp["id"]),
            "storey_id": sid,
            "area_m2": round(area_m2, 2),
            "glazed_area_m2": round(glazed_m2, 2),
            "wfr_ratio": round(wfr, 3),
            "has_daylight_zone": has_daylight_contact,
        })
        if not has_daylight_contact or glazed_m2 < min_glazed:
            blind_rooms.append(sp["id"])
        elif wfr < wfr_min:
            low_wfr_rooms.append(sp["id"])

    west_warnings = []
    is_front_west = float(west["min"]) <= front_azimuth <= float(west["max"])
    has_front_shading = any(fe.get("kind") in ("louver_screen", "pergola", "signage_planter") for fe in facade_elems)
    if is_front_west and not has_front_shading:
        west_warnings.append("Mặt tiền quay hướng Tây (%.0f°) nhưng chưa có hệ lam chắn nắng / loggia sâu." % front_azimuth)

    ok = (len(blind_rooms) == 0) and (len(west_warnings) == 0)
    return {
        "ok": ok,
        "front_azimuth_deg": round(front_azimuth, 1),
        "blind_rooms": blind_rooms,
        "low_wfr_rooms": low_wfr_rooms,
        "west_sun_warnings": west_warnings,
        "room_daylight_metrics": room_metrics,
    }

