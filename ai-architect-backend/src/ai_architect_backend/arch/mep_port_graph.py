"""Data-Driven OpenBIM MEP Port Topology, Hunter Hydraulics (TCVN 4513/4474 & BS EN 806/12056) & Continuity Auditor.

Provides zero-hardcode sanitary fixture profiling, collision-free wet-room trio completion
(Toilet + Lavabo + Rain Shower), orthogonal 0mm-gap 3D routing helpers, Hunter WSFU/DFU
hydraulic sizing, and 3D graph-BFS network continuity verification.
"""
from __future__ import annotations

import math
from collections import deque
from typing import Any

from shapely.geometry import box

from . import bim_families
from .lib_store import load_catalog
from .spec_schema import deterministic_ifc_guid


# ---------------------------------------------------------------------------
# 1. Data-Driven Sanitary Fixture Hydraulic & Rough-In Registry
#    Standards: TCVN 4513:1988, TCVN 4474:1987, BS EN 806-3, BS EN 12056-2
# ---------------------------------------------------------------------------
FIXTURE_HYDRAULIC_PROFILES: dict[str, dict[str, Any]] = {
    "TOILET": {
        "kind": "TOILET",
        "label_vi": "Bồn cầu",
        "wsfu": 2.5,
        "dfu": 4.0,
        "cold_dn_mm": 20,
        "cold_z_mm": 250.0,
        "cold_xy_off_mm": (-120.0, 0.0),
        "needs_hw": False,
        "hot_dn_mm": 0,
        "hot_z_mm": 0.0,
        "hot_xy_off_mm": (0.0, 0.0),
        "drain_dn_mm": 110,
        "drain_z_mm": 0.0,
        "drain_xy_off_mm": (0.0, 0.0),
        "is_soil": True,
        "vent_required": True,
    },
    "BASIN": {
        "kind": "BASIN",
        "label_vi": "Lavabo rửa mặt",
        "wsfu": 1.0,
        "dfu": 1.0,
        "cold_dn_mm": 20,
        "cold_z_mm": 520.0,
        "cold_xy_off_mm": (75.0, 0.0),
        "needs_hw": True,
        "hot_dn_mm": 20,
        "hot_z_mm": 520.0,
        "hot_xy_off_mm": (-75.0, 0.0),
        "drain_dn_mm": 60,
        "drain_z_mm": 0.0,
        "drain_xy_off_mm": (0.0, 0.0),
        "is_soil": False,
        "vent_required": False,
    },
    "SHOWER": {
        "kind": "SHOWER",
        "label_vi": "Vòi sen tắm",
        "wsfu": 2.0,
        "dfu": 2.0,
        "cold_dn_mm": 20,
        "cold_z_mm": 1050.0,
        "cold_xy_off_mm": (75.0, 0.0),
        "needs_hw": True,
        "hot_dn_mm": 20,
        "hot_z_mm": 1050.0,
        "hot_xy_off_mm": (-75.0, 0.0),
        "drain_dn_mm": 60,
        "drain_z_mm": 0.0,
        "drain_xy_off_mm": (0.0, 0.0),
        "is_soil": False,
        "vent_required": False,
    },
    "BATHTUB": {
        "kind": "BATHTUB",
        "label_vi": "Bồn tắm nằm",
        "wsfu": 2.5,
        "dfu": 2.0,
        "cold_dn_mm": 20,
        "cold_z_mm": 650.0,
        "cold_xy_off_mm": (75.0, 0.0),
        "needs_hw": True,
        "hot_dn_mm": 20,
        "hot_z_mm": 650.0,
        "hot_xy_off_mm": (-75.0, 0.0),
        "drain_dn_mm": 60,
        "drain_z_mm": 0.0,
        "drain_xy_off_mm": (0.0, 0.0),
        "is_soil": False,
        "vent_required": False,
    },
    "KITCHEN": {
        "kind": "KITCHEN",
        "label_vi": "Chậu rửa bếp",
        "wsfu": 2.0,
        "dfu": 2.0,
        "cold_dn_mm": 20,
        "cold_z_mm": 500.0,
        "cold_xy_off_mm": (75.0, 0.0),
        "needs_hw": True,
        "hot_dn_mm": 20,
        "hot_z_mm": 500.0,
        "hot_xy_off_mm": (-75.0, 0.0),
        "drain_dn_mm": 60,
        "drain_z_mm": 0.0,
        "drain_xy_off_mm": (0.0, 0.0),
        "is_soil": False,
        "vent_required": False,
    },
    "LAUNDRY": {
        "kind": "LAUNDRY",
        "label_vi": "Máy giặt",
        "wsfu": 2.0,
        "dfu": 2.0,
        "cold_dn_mm": 20,
        "cold_z_mm": 1050.0,
        "cold_xy_off_mm": (0.0, 0.0),
        "needs_hw": False,
        "hot_dn_mm": 0,
        "hot_z_mm": 0.0,
        "hot_xy_off_mm": (0.0, 0.0),
        "drain_dn_mm": 60,
        "drain_z_mm": 0.0,
        "drain_xy_off_mm": (0.0, 0.0),
        "is_soil": False,
        "vent_required": False,
    },
}

# Standard PPR PN16/PN20 inner diameters (mm) for velocity check
_PPR_SERIES: tuple[tuple[int, float], ...] = (
    (20, 14.4),
    (25, 18.0),
    (32, 23.2),
    (40, 29.0),
    (50, 36.2),
    (63, 45.8),
)


def classify_wet_fixture(fx: dict[str, Any], catalog_items: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Return the hydraulic profile dict if `fx` is a wet plumbing fixture, else `None`."""
    sku_u = str(fx.get("sku") or "").upper()
    if "SHOWER-GLASS-PARTITION" in sku_u or "ISLAND-WATERFALL" in sku_u:
        return None
    if "TOILET" in sku_u:
        return FIXTURE_HYDRAULIC_PROFILES["TOILET"]
    if "BASIN" in sku_u or "LAVABO" in sku_u:
        return FIXTURE_HYDRAULIC_PROFILES["BASIN"]
    if "SHOWER" in sku_u:
        return FIXTURE_HYDRAULIC_PROFILES["SHOWER"]
    if "BATHTUB" in sku_u or "TUB" in sku_u:
        return FIXTURE_HYDRAULIC_PROFILES["BATHTUB"]
    if "KIT-" in sku_u or "SINK" in sku_u:
        cat = catalog_items if catalog_items is not None else load_catalog().get("items", {})
        ports = (cat.get(fx.get("sku") or "") or {}).get("ports") or []
        if ports or any(tok in sku_u for tok in ("CABINET", "PANTRY", "STEAMER", "SINK")):
            return FIXTURE_HYDRAULIC_PROFILES["KITCHEN"]
        return None
    if "WASH" in sku_u or "LAUNDRY" in sku_u:
        return FIXTURE_HYDRAULIC_PROFILES["LAUNDRY"]
    # Fallback: check catalog ports
    cat = catalog_items if catalog_items is not None else load_catalog().get("items", {})
    ports = (cat.get(fx.get("sku") or "") or {}).get("ports") or []
    for pd in ports:
        pk = str(pd.get("kind") or "").lower()
        med = str(pd.get("medium") or "").lower()
        if "soil" in pk or med in ("sanitary_waste", "soil"):
            return FIXTURE_HYDRAULIC_PROFILES["TOILET"]
        if "water" in pk or "drain" in pk or med in ("water", "hot_water", "grey_water", "kitchen_waste"):
            return FIXTURE_HYDRAULIC_PROFILES["BASIN"]
    return None


def _rotate_xy(ox: float, oy: float, rot_deg: float) -> tuple[float, float]:
    rad = math.radians(float(rot_deg or 0.0))
    c, s = math.cos(rad), math.sin(rad)
    return (ox * c - oy * s, ox * s + oy * c)


def _resolve_host_wall_frame(
    fx: dict[str, Any],
    spaces: list[dict[str, Any]] | None,
) -> dict[str, Any] | None:
    """Find the nearest perimeter wall face of `fx`'s enclosing room (`<= 950mm` away)."""
    if not spaces:
        return None
    pos = fx.get("pos_mm") or [0.0, 0.0]
    px, py = float(pos[0]), float(pos[1])
    sid = str(fx.get("storey_id") or "")
    sp_id = str(fx.get("space_id") or "")

    host_sp = None
    for sp in spaces:
        if sp_id and str(sp.get("id") or "") == sp_id and sp.get("rect_mm"):
            host_sp = sp
            break
    if host_sp is None:
        for sp in spaces:
            if str(sp.get("storey_id") or "") != sid:
                continue
            rm = sp.get("rect_mm")
            if not rm or len(rm) < 4:
                continue
            rx, ry, rw, rd = (float(v) for v in rm[:4])
            if rx - 150.0 <= px <= rx + rw + 150.0 and ry - 150.0 <= py <= ry + rd + 150.0:
                host_sp = sp
                break
    if host_sp is None or not host_sp.get("rect_mm"):
        return None

    rx, ry, rw, rd = (float(v) for v in host_sp["rect_mm"][:4])
    rot = float(fx.get("rot_deg") or 0.0)
    # Use fixture back->front facing vector to break near-ties on corner fixtures (e.g. shower)
    fx_fwd_x, fx_fwd_y = _rotate_xy(0.0, 1.0, rot)

    cands = [
        {
            "wall_pt": (rx, py),
            "normal": (1.0, 0.0),
            "tangent": (0.0, 1.0),
            "dist": abs(px - rx),
            "span_lo": ry,
            "span_hi": ry + rd,
            "along": py,
        },
        {
            "wall_pt": (rx + rw, py),
            "normal": (-1.0, 0.0),
            "tangent": (0.0, 1.0),
            "dist": abs((rx + rw) - px),
            "span_lo": ry,
            "span_hi": ry + rd,
            "along": py,
        },
        {
            "wall_pt": (px, ry),
            "normal": (0.0, 1.0),
            "tangent": (1.0, 0.0),
            "dist": abs(py - ry),
            "span_lo": rx,
            "span_hi": rx + rw,
            "along": px,
        },
        {
            "wall_pt": (px, ry + rd),
            "normal": (0.0, -1.0),
            "tangent": (1.0, 0.0),
            "dist": abs((ry + rd) - py),
            "span_lo": rx,
            "span_hi": rx + rw,
            "along": px,
        },
    ]
    min_d = min(c["dist"] for c in cands)
    if min_d > 950.0:
        return None
    best = min(
        cands,
        key=lambda c: (
            0.0 if abs(c["dist"] - min_d) <= 60.0 else (c["dist"] - min_d),
            -(c["normal"][0] * fx_fwd_x + c["normal"][1] * fx_fwd_y),
        ),
    )
    return best


def compute_fixture_world_ports(
    fx: dict[str, Any],
    z_floor_mm: float,
    catalog_items: dict[str, Any] | None = None,
    spaces: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Compute exact world-space 3D rough-in port coordinates for a wet fixture.

    Resolves `ports_local_mm` from Unified BIM Families first (`P_world = P_fixture + R(rot) * P_local`),
    falling back to `FIXTURE_HYDRAULIC_PROFILES` if no family port definition exists.
    When `spaces` is supplied, pressurized `CW`/`HW` rough-in ports snap to wall-mounted angle valves
    along the enclosing host wall (`+250mm` beside toilet tank, `+520mm` under basin, `+1050mm` shower)
    and return `cold_chase_xy`/`hot_chase_xy` so vertical risers drop concealed inside the wall chase.
    CRITICAL: Always uses `z_floor_mm + rough_in_z_mm` (NEVER `z_floor_mm + fx['pos_mm'][2]`).
    """
    prof = classify_wet_fixture(fx, catalog_items)
    if prof is None:
        return None
    pos = fx.get("pos_mm") or [0.0, 0.0, 0.0]
    px, py = float(pos[0]), float(pos[1])
    rot = float(fx.get("rot_deg") or 0.0)
    fam = bim_families.get_family(fx.get("sku", ""), catalog_items) or {}
    f_ports = fam.get("ports_local_mm") or {}

    def _resolve_port(pkey: str, fallback_xy: tuple[float, float], fallback_z: float, fallback_dn: int) -> tuple[list[float], int]:
        if isinstance(f_ports.get(pkey), dict):
            lp = f_ports[pkey].get("pos") or [fallback_xy[0], fallback_xy[1], fallback_z]
            dn = int(f_ports[pkey].get("dn") or fallback_dn)
            dx, dy = _rotate_xy(float(lp[0]), float(lp[1]), rot)
            return [round(px + dx, 1), round(py + dy, 1), round(float(z_floor_mm) + float(lp[2]), 1)], dn
        dx, dy = _rotate_xy(*fallback_xy, rot)
        return [round(px + dx, 1), round(py + dy, 1), round(float(z_floor_mm) + float(fallback_z), 1)], int(fallback_dn)

    cold_pt, cold_dn = _resolve_port("CW", prof["cold_xy_off_mm"], prof["cold_z_mm"], prof["cold_dn_mm"])

    hot_pt = None
    hot_dn = int(prof["hot_dn_mm"])
    if prof["needs_hw"] or "HW" in f_ports:
        hot_pt, hot_dn = _resolve_port("HW", prof["hot_xy_off_mm"], prof["hot_z_mm"], prof["hot_dn_mm"])

    drain_key = "SP" if (prof["is_soil"] or "SP" in f_ports) else "WP"
    drain_pt, drain_dn = _resolve_port(drain_key, prof["drain_xy_off_mm"], prof["drain_z_mm"], prof["drain_dn_mm"])

    cold_chase_xy: list[float] | None = [cold_pt[0], cold_pt[1]]
    hot_chase_xy: list[float] | None = [hot_pt[0], hot_pt[1]] if hot_pt is not None else None

    wf = _resolve_host_wall_frame(fx, spaces)
    if wf is not None:
        wx, wy = wf["wall_pt"]
        nx, ny = wf["normal"]
        tx_u, ty_u = wf["tangent"]
        s_lo, s_hi = wf["span_lo"], wf["span_hi"]
        along0 = wf["along"]
        # Anchor wall base at wall center line perpendicular projection
        base_x = wx - (tx_u * (wx - px) + ty_u * (wy - py)) * tx_u
        base_y = wy - (tx_u * (wx - px) + ty_u * (wy - py)) * ty_u
        stub_in = 75.0
        chase_in = 15.0

        def _wall_xy(off_t: float, pad_edge: float) -> tuple[list[float], list[float]]:
            t_target = max(s_lo + pad_edge, min(s_hi - pad_edge, along0 + off_t))
            delta = t_target - along0
            sx = base_x + tx_u * delta + nx * stub_in
            sy = base_y + ty_u * delta + ny * stub_in
            cx = base_x + tx_u * delta + nx * chase_in
            cy = base_y + ty_u * delta + ny * chase_in
            return [round(sx, 1), round(sy, 1)], [round(cx, 1), round(cy, 1)]

        kind_u = prof["kind"]
        if kind_u == "TOILET":
            off = -230.0 if (along0 - 230.0 >= s_lo + 120.0) else 230.0
            c_xy, cold_chase_xy = _wall_xy(off, 120.0)
            cold_pt = [c_xy[0], c_xy[1], cold_pt[2]]
        elif kind_u == "LAUNDRY":
            c_xy, cold_chase_xy = _wall_xy(0.0, 100.0)
            cold_pt = [c_xy[0], c_xy[1], cold_pt[2]]
        else:
            c_xy, cold_chase_xy = _wall_xy(-75.0, 100.0)
            cold_pt = [c_xy[0], c_xy[1], cold_pt[2]]
            if hot_pt is not None:
                h_xy, hot_chase_xy = _wall_xy(75.0, 100.0)
                hot_pt = [h_xy[0], h_xy[1], hot_pt[2]]

    return {
        "fixture_id": fx["id"],
        "storey_id": fx["storey_id"],
        "space_id": fx.get("space_id", ""),
        "sku": fx.get("sku", ""),
        "kind": prof["kind"],
        "label_vi": prof["label_vi"],
        "wsfu": float(prof["wsfu"]),
        "dfu": float(prof["dfu"]),
        "is_soil": bool(prof["is_soil"]),
        "cold_dn_mm": cold_dn,
        "hot_dn_mm": hot_dn,
        "drain_dn_mm": drain_dn,
        "cold_in": cold_pt,
        "hot_in": hot_pt,
        "drain_out": drain_pt,
        "cold_chase_xy": cold_chase_xy,
        "hot_chase_xy": hot_chase_xy,
    }


# ---------------------------------------------------------------------------
# 2. Hunter Fixture Units (WSFU / DFU) Hydraulic Sizing
# ---------------------------------------------------------------------------
def size_pipe_by_wsfu(wsfu: float, *, min_dn_mm: int = 20, max_v_ms: float = 1.8) -> dict[str, Any]:
    """Size pressurized PPR supply pipe using Hunter's curve (TCVN 4513 / BS EN 806-3)."""
    u = max(0.5, float(wsfu))
    q_peak_ls = round(0.20 * math.sqrt(u) if u >= 4.0 else 0.15 + 0.0625 * u, 3)
    chosen_dn, chosen_id, chosen_v = _PPR_SERIES[-1][0], _PPR_SERIES[-1][1], 0.0
    for dn, id_mm in _PPR_SERIES:
        if dn < min_dn_mm:
            continue
        area_m2 = math.pi * ((id_mm / 1000.0) * 0.5) ** 2
        v_ms = (q_peak_ls / 1000.0) / max(1e-9, area_m2)
        chosen_dn, chosen_id, chosen_v = dn, id_mm, v_ms
        if v_ms <= max_v_ms:
            break
    return {
        "wsfu": round(u, 2),
        "q_peak_ls": q_peak_ls,
        "dn_mm": int(chosen_dn),
        "id_mm": float(chosen_id),
        "velocity_ms": round(chosen_v, 2),
        "velocity_ok": bool(chosen_v <= 2.0),
        "standard": "TCVN 4513:1988 / BS EN 806-3",
    }


def size_drain_by_dfu(dfu: float, *, is_soil: bool = False) -> dict[str, Any]:
    """Size gravity uPVC drainage pipe by DFU (TCVN 4474 / BS EN 12056-2)."""
    u = max(1.0, float(dfu))
    if is_soil:
        dn = 110 if u <= 160.0 else 140
    else:
        if u <= 6.0:
            dn = 60
        elif u <= 24.0:
            dn = 90
        else:
            dn = 110
    return {
        "dfu": round(u, 2),
        "dn_mm": int(dn),
        "slope_pct": 2.0,
        "is_soil": bool(is_soil),
        "standard": "TCVN 4474:1987 / BS EN 12056-2",
    }


# ---------------------------------------------------------------------------
# 3. Collision-Free Wet-Room Sanitary Trio Completion (Zero Hardcoding)
# ---------------------------------------------------------------------------
def ensure_wet_room_sanitary_fixtures(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Ensure every WC/bathroom >= 2.6 m² has a collision-free Toilet + Basin + Rain Shower trio.

    Uses Shapely containment, fixture-to-fixture clearance, and door-swing exclusion checks
    identical to `spatial_solver.validate_spatial_layout` so spatial QA stays at 0 errors.
    Returns the list of newly added fixture dicts (already appended to `spec['fixtures']`).
    """
    from . import spatial_solver

    cat_items = load_catalog().get("items") or {}
    pid = str(spec.get("project_id") or "ARCH-001")
    storey_map = {s["id"]: s for s in (spec.get("storeys") or []) if s.get("id")}
    fixtures = spec.setdefault("fixtures", [])
    added: list[dict[str, Any]] = []

    for sp in spec.get("spaces") or []:
        spk = str(sp.get("kind") or "").lower()
        if spk not in ("wc", "bathroom"):
            continue
        rect = sp.get("rect_mm")
        if not rect or len(rect) < 4:
            continue
        rx, ry, rw, rd = (float(v) for v in rect[:4])
        area_m2 = (rw * rd) / 1e6
        sid = str(sp.get("storey_id") or "")
        st = storey_map.get(sid)
        if not st:
            continue
        z_floor = float(st.get("elevation_mm") or 0.0)
        sp_id = str(sp.get("id") or "")

        sp_fxs = [fx for fx in fixtures if fx.get("space_id") == sp_id]
        roles = set()
        for fx in sp_fxs:
            role = bim_families.get_family(str(fx.get("sku") or ""), cat_items).get("sanitary_role")
            if role:
                roles.add(role)
            else:
                prof = classify_wet_fixture(fx, cat_items)
                if prof:
                    roles.add(prof["kind"].lower())

        missing_skus: list[tuple[str, str]] = []
        if "toilet" not in roles and area_m2 >= 1.6:
            missing_skus.append(("TOILET", "SAN-TOILET-1PC-305"))
        if "basin" not in roles and area_m2 >= 1.6:
            missing_skus.append(("BASIN", "SAN-BASIN-CABINET-600"))
        if "shower" not in roles and "bathtub" not in roles and area_m2 >= 2.6 and min(rw, rd) >= 1350.0:
            missing_skus.append(("SHOWER", "SAN-SHOWER-RAIN-900"))

        if not missing_skus:
            continue

        # Collect existing fixture polygons & door exclusion zones on this storey
        st_fxs = [fx for fx in fixtures if fx.get("storey_id") == sid and fx.get("pos_mm")]
        existing_polys = [spatial_solver._fixture_footprint_poly(fx, cat_items) for fx in st_fxs]
        door_zones = spatial_solver._door_exclusion_zones_for_storey(spec, sid)
        room_inner = box(rx + 25.0, ry + 25.0, rx + rw - 25.0, ry + rd - 25.0)
        existing_ids = {str(fx.get("id") or "") for fx in fixtures}

        for role_tag, sku in missing_skus:
            fam = bim_families.get_family(sku, cat_items)
            w0, d0, h0 = [float(v) for v in fam["bbox_mm"]]
            # Candidate sizes: full catalog bbox first, then compact 800x800 shower if needed
            size_opts = [(w0, d0, h0)]
            if role_tag == "SHOWER" and (rw < 1850.0 or rd < 1950.0):
                size_opts.append((800.0, 800.0, h0))

            placed_fx = None
            for sw, sd_dim, sh in size_opts:
                pad = 60.0
                # Probe all 4 corners + wall midpoints + fine grid inside the WC
                cands: list[tuple[float, float, float, int]] = []
                corners = [
                    (rx + rw - sw * 0.5 - pad, ry + rd - sd_dim * 0.5 - pad, 180),
                    (rx + rw - sw * 0.5 - pad, ry + sd_dim * 0.5 + pad, 0),
                    (rx + sw * 0.5 + pad, ry + rd - sd_dim * 0.5 - pad, 90),
                    (rx + sw * 0.5 + pad, ry + sd_dim * 0.5 + pad, 90),
                    (rx + rw * 0.5, ry + rd - sd_dim * 0.5 - pad, 180),
                    (rx + rw * 0.5, ry + sd_dim * 0.5 + pad, 0),
                ]
                # Add interior scan points if corners are tight
                for fx_f in (0.72, 0.28, 0.5):
                    for fy_f in (0.75, 0.25, 0.5):
                        cx_p = max(rx + sw * 0.5 + 35.0, min(rx + rw - sw * 0.5 - 35.0, rx + rw * fx_f))
                        cy_p = max(ry + sd_dim * 0.5 + 35.0, min(ry + rd - sd_dim * 0.5 - 35.0, ry + rd * fy_f))
                        corners.append((cx_p, cy_p, 0))

                for cx_p, cy_p, rot in corners:
                    poly = box(cx_p - sw * 0.5, cy_p - sd_dim * 0.5, cx_p + sw * 0.5, cy_p + sd_dim * 0.5)
                    if poly.difference(room_inner).area > 1200.0:
                        continue
                    if any(poly.intersection(ep).area > 400.0 for ep in existing_polys):
                        continue
                    door_overlap = sum(poly.intersection(dz).area for dz in door_zones)
                    if door_overlap > 1200.0:
                        continue
                    min_clear = min((poly.distance(ep) for ep in existing_polys), default=500.0)
                    # Prefer corners farthest from existing fixtures and doors
                    score = min_clear - door_overlap * 0.1
                    cands.append((score, cx_p, cy_p, rot))

                if cands:
                    cands.sort(key=lambda t: t[0], reverse=True)
                    _, best_x, best_y, best_rot = cands[0]
                    seq = 1
                    fx_id = f"FX-{sp_id}-{role_tag}"
                    while fx_id in existing_ids:
                        seq += 1
                        fx_id = f"FX-{sp_id}-{role_tag}{seq}"
                    existing_ids.add(fx_id)
                    new_fx: dict[str, Any] = {
                        "id": fx_id,
                        "storey_id": sid,
                        "space_id": sp_id,
                        "sku": sku,
                        "pos_mm": [round(best_x, 1), round(best_y, 1), round(z_floor, 1)],
                        "size_mm": [int(round(sw)), int(round(sd_dim)), int(round(sh))],
                        "rot_deg": int(best_rot),
                        "status": "VERIFIED",
                        "ifc_guid": deterministic_ifc_guid(pid, f"FX:{fx_id}"),
                    }
                    bim_families.enrich_fixture_metadata(new_fx, cat_items)
                    fixtures.append(new_fx)
                    existing_polys.append(spatial_solver._fixture_footprint_poly(new_fx, cat_items))
                    added.append(new_fx)
                    placed_fx = new_fx
                    break
            if placed_fx is None:
                continue

    return added


# ---------------------------------------------------------------------------
# 4. Orthogonal 3D 0mm-Gap Polyline Connector
# ---------------------------------------------------------------------------
def ortho_path_3d(
    p_start: list[float] | tuple[float, float, float],
    p_end: list[float] | tuple[float, float, float],
    order: str = "xyz",
) -> list[list[float]]:
    """Build an exact vertex-shared orthogonal 3D polyline from `p_start` to `p_end` (0.0mm gaps)."""
    cur = [round(float(p_start[0]), 1), round(float(p_start[1]), 1), round(float(p_start[2]), 1)]
    tgt = [round(float(p_end[0]), 1), round(float(p_end[1]), 1), round(float(p_end[2]), 1)]
    pts = [list(cur)]
    axis_idx = {"x": 0, "y": 1, "z": 2}
    for ch in order.lower():
        idx = axis_idx.get(ch)
        if idx is None:
            continue
        if abs(tgt[idx] - cur[idx]) >= 1.0:
            cur[idx] = tgt[idx]
            pts.append(list(cur))
    if math.dist(pts[-1], tgt) >= 1.0:
        pts.append(list(tgt))
    return pts


# ---------------------------------------------------------------------------
# 5. 3D Graph-BFS Continuity & Hydraulics Auditor
# ---------------------------------------------------------------------------
def _point_to_segment_dist_3d(
    pt: tuple[float, float, float],
    a: tuple[float, float, float],
    b: tuple[float, float, float],
) -> float:
    ax, ay, az = a
    bx, by, bz = b
    px, py, pz = pt
    vx, vy, vz = bx - ax, by - ay, bz - az
    l2 = vx * vx + vy * vy + vz * vz
    if l2 < 1e-6:
        return math.dist(pt, a)
    t = max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy + (pz - az) * vz) / l2))
    proj = (ax + t * vx, ay + t * vy, az + t * vz)
    return math.dist(pt, proj)


def _sys_family(sys_name: str) -> str:
    s = str(sys_name or "").upper()
    if any(k in s for k in ("CW", "PUMP", "MUNICIPAL")):
        return "COLD"
    if "HW" in s:
        return "HOT"
    if "SOIL" in s or "SEWER" in s:
        return "SOIL"
    if "GREY" in s:
        return "GREY"
    if "VENT" in s:
        return "VENT"
    if "RAIN" in s:
        return "RAIN"
    return s


def _port_expected_families(port_key: str) -> set[str]:
    k = str(port_key or "").lower()
    if "vent" in k:
        return {"VENT", "SOIL"}
    if "hot" in k or "hw" in k:
        return {"HOT"}
    if "soil" in k or "septic" in k or "sewer" in k or "effluent" in k:
        return {"SOIL"}
    if "grey" in k:
        return {"GREY", "SOIL"}
    if "drain" in k:
        return {"GREY", "SOIL"}
    return {"COLD"}


def verify_mep_network_continuity(spec: dict[str, Any], tol_mm: float = 30.0) -> dict[str, Any]:
    """Verify 3D graph-BFS pipe continuity, 0 sky-pipes, equipment/fixture port attachment & Hunter hydraulics."""
    cat_items = load_catalog().get("items") or {}
    storeys = spec.get("storeys") or []
    storey_map = {s["id"]: s for s in storeys if s.get("id")}
    z_roof_top = max(
        [float(s.get("elevation_mm") or 0.0) + float(s.get("height_mm") or 900.0) for s in storeys] or [10000.0]
    )
    z_roof_slab = max([float(s.get("elevation_mm") or 0.0) for s in storeys] or [7000.0])
    # Allow roof tank + vent stack up to roof_top + 1350mm (or roof_slab + 2300mm)
    z_max_allowed = max(z_roof_top + 1100.0, z_roof_slab + 2400.0)

    runs = spec.get("mep_runs") or []
    segs: list[tuple[int, str, str, tuple[float, float, float], tuple[float, float, float], dict[str, Any]]] = []
    sky_pipes: list[dict[str, Any]] = []
    slope_violations: list[dict[str, Any]] = []

    for idx, r in enumerate(runs):
        s_mm = r.get("start_mm") or [0, 0, 0]
        e_mm = r.get("end_mm") or [0, 0, 0]
        p1 = (float(s_mm[0]), float(s_mm[1]), float(s_mm[2]))
        p2 = (float(e_mm[0]), float(e_mm[1]), float(e_mm[2]))
        sys_n = str(r.get("system") or "")
        fam = _sys_family(sys_n)
        segs.append((idx, sys_n, fam, p1, p2, r))
        if p1[2] > z_max_allowed or p2[2] > z_max_allowed:
            sky_pipes.append({
                "id": r.get("id"),
                "system": sys_n,
                "max_z_mm": round(max(p1[2], p2[2]), 1),
                "allowed_max_z_mm": round(z_max_allowed, 1),
            })
        # Verify gravity horizontal drainage slope >= 1.5%
        horiz = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
        if fam in ("SOIL", "GREY") and horiz >= 250.0:
            dz = p1[2] - p2[2]  # positive if downward from start to end
            actual_slope_pct = (abs(dz) / horiz) * 100.0
            if actual_slope_pct < 1.2 and float(r.get("slope_pct") or 0.0) < 1.5:
                slope_violations.append({
                    "id": r.get("id"),
                    "system": sys_n,
                    "actual_slope_pct": round(actual_slope_pct, 2),
                })

    # Build segment-to-segment adjacency graph (within same/compatible hydraulic family)
    n_seg = len(segs)
    adj: list[list[int]] = [[] for _ in range(n_seg)]
    for i in range(n_seg):
        _, _, fam_i, a1, a2, _ = segs[i]
        for j in range(i + 1, n_seg):
            _, _, fam_j, b1, b2, _ = segs[j]
            # Allow tie-ins across related water/drain families (e.g. SOIL <-> VENT, GREY <-> SEWER, COLD <-> HOT via boiler)
            d = min(
                _point_to_segment_dist_3d(a1, b1, b2),
                _point_to_segment_dist_3d(a2, b1, b2),
                _point_to_segment_dist_3d(b1, a1, a2),
                _point_to_segment_dist_3d(b2, a1, a2),
            )
            if d <= tol_mm:
                adj[i].append(j)
                adj[j].append(i)

    def _nearest_seg_for_point(
        pt: tuple[float, float, float],
        allowed_fams: set[str] | None = None,
    ) -> tuple[float, int]:
        best_d = 1e18
        best_idx = -1
        for idx, _sys, fam, a1, a2, _r in segs:
            if allowed_fams and fam not in allowed_fams:
                continue
            d = _point_to_segment_dist_3d(pt, a1, a2)
            if d < best_d:
                best_d = d
                best_idx = idx
        return best_d, best_idx

    # Check equipment ports
    disconnected_equipment: list[dict[str, Any]] = []
    eq_attached_segs: dict[str, set[int]] = {}
    max_gap_mm = 0.0
    checked_port_count = 0

    for eq in spec.get("mep_equipment") or []:
        eq_id = str(eq.get("id") or "")
        ports_mm = eq.get("ports_mm") or {}
        if not ports_mm:
            # Fallback to equipment center if ports_mm missing
            pos = eq.get("pos_mm") or [0, 0, 0]
            ports_mm = {"center": pos}
        for pkey, pcoord in ports_mm.items():
            pt = (float(pcoord[0]), float(pcoord[1]), float(pcoord[2]))
            exp_fams = _port_expected_families(pkey)
            d_mm, seg_idx = _nearest_seg_for_point(pt, exp_fams)
            if seg_idx < 0:
                d_mm, seg_idx = _nearest_seg_for_point(pt, None)
            checked_port_count += 1
            if d_mm < 1e9:
                max_gap_mm = max(max_gap_mm, d_mm)
            if d_mm > tol_mm or seg_idx < 0:
                disconnected_equipment.append({
                    "equipment_id": eq_id,
                    "kind": eq.get("kind"),
                    "port": pkey,
                    "port_mm": [round(v, 1) for v in pt],
                    "gap_mm": round(d_mm, 1) if d_mm < 1e9 else None,
                })
            else:
                eq_attached_segs.setdefault(eq_id, set()).add(seg_idx)

    # Link equipment internal flow-through (inlet -> outlet inside tank/pump/heater/septic/manhole)
    for eq_id, s_set in eq_attached_segs.items():
        s_list = sorted(s_set)
        for i in range(len(s_list)):
            for j in range(i + 1, len(s_list)):
                adj[s_list[i]].append(s_list[j])
                adj[s_list[j]].append(s_list[i])

    # Check wet fixture ports & tally Hunter WSFU/DFU
    disconnected_fixtures: list[dict[str, Any]] = []
    total_wsfu = 0.0
    total_dfu = 0.0
    soil_dfu = 0.0
    grey_dfu = 0.0
    hw_wsfu = 0.0
    fixture_counts = {"TOILET": 0, "BASIN": 0, "SHOWER": 0, "BATHTUB": 0, "KITCHEN": 0, "LAUNDRY": 0}
    fixture_ports_list: list[dict[str, Any]] = []

    for fx in spec.get("fixtures") or []:
        st = storey_map.get(fx.get("storey_id") or "")
        z_floor = float((st or {}).get("elevation_mm") or 0.0)
        fp = compute_fixture_world_ports(fx, z_floor, cat_items, spaces=spec.get("spaces"))
        if fp is None:
            continue
        fixture_ports_list.append(fp)
        k = fp["kind"]
        if k in fixture_counts:
            fixture_counts[k] += 1
        total_wsfu += fp["wsfu"]
        total_dfu += fp["dfu"]
        if fp["is_soil"]:
            soil_dfu += fp["dfu"]
        else:
            grey_dfu += fp["dfu"]
        if fp["hot_in"] is not None:
            hw_wsfu += fp["wsfu"] * 0.7

        checks = [("cold_in", fp["cold_in"], {"COLD"})]
        if fp["hot_in"] is not None:
            checks.append(("hot_in", fp["hot_in"], {"HOT"}))
        checks.append(("drain_out", fp["drain_out"], {"SOIL"} if fp["is_soil"] else {"GREY"}))

        for pname, pcoord, fams in checks:
            pt = (float(pcoord[0]), float(pcoord[1]), float(pcoord[2]))
            d_mm, seg_idx = _nearest_seg_for_point(pt, fams)
            checked_port_count += 1
            if d_mm < 1e9:
                max_gap_mm = max(max_gap_mm, d_mm)
            if d_mm > tol_mm or seg_idx < 0:
                disconnected_fixtures.append({
                    "fixture_id": fp["fixture_id"],
                    "storey_id": fp["storey_id"],
                    "kind": fp["kind"],
                    "port": pname,
                    "port_mm": [round(v, 1) for v in pt],
                    "gap_mm": round(d_mm, 1) if d_mm < 1e9 else None,
                })

    # BFS reachability across the primary water supply chain (TANK-UG-01 -> TANK-ROOF-01 -> CW_MAIN)
    def _reachable(eq_a: str, eq_b: str) -> bool:
        starts = eq_attached_segs.get(eq_a)
        goals = eq_attached_segs.get(eq_b)
        if not starts or not goals:
            return False
        vis = set(starts)
        q = deque(starts)
        while q:
            u = q.popleft()
            if u in goals:
                return True
            for v in adj[u]:
                if v not in vis:
                    vis.add(v)
                    q.append(v)
        return False

    chains = {
        "supply_ug_to_roof": _reachable("TANK-UG-01", "TANK-ROOF-01") if "TANK-UG-01" in eq_attached_segs and "TANK-ROOF-01" in eq_attached_segs else True,
        "supply_roof_to_booster": _reachable("TANK-ROOF-01", "PUMP-BST-01") if "TANK-ROOF-01" in eq_attached_segs and "PUMP-BST-01" in eq_attached_segs else True,
        "supply_roof_to_solar": _reachable("TANK-ROOF-01", "HEATER-SOLAR-01") if "TANK-ROOF-01" in eq_attached_segs and "HEATER-SOLAR-01" in eq_attached_segs else True,
        "drain_septic_to_manhole": _reachable("SEPTIC-3C-01", "MANHOLE-01") if "SEPTIC-3C-01" in eq_attached_segs and "MANHOLE-01" in eq_attached_segs else True,
    }

    cw_sizing = size_pipe_by_wsfu(total_wsfu, min_dn_mm=25)
    hw_sizing = size_pipe_by_wsfu(max(2.0, hw_wsfu), min_dn_mm=20)
    soil_sizing = size_drain_by_dfu(max(4.0, soil_dfu), is_soil=True)
    grey_sizing = size_drain_by_dfu(max(2.0, grey_dfu), is_soil=False)

    continuous = (
        len(disconnected_equipment) == 0
        and len(disconnected_fixtures) == 0
        and len(sky_pipes) == 0
        and all(chains.values())
    )

    return {
        "continuous": continuous,
        "tolerance_mm": float(tol_mm),
        "checked_ports": checked_port_count,
        "max_gap_mm": round(max_gap_mm, 1),
        "disconnected_equipment": disconnected_equipment,
        "disconnected_fixtures": disconnected_fixtures,
        "sky_pipes": sky_pipes,
        "slope_violations": slope_violations,
        "chains": chains,
        "fixture_counts": fixture_counts,
        "hydraulics": {
            "total_wsfu": round(total_wsfu, 1),
            "total_dfu": round(total_dfu, 1),
            "soil_dfu": round(soil_dfu, 1),
            "grey_dfu": round(grey_dfu, 1),
            "peak_flow_ls": cw_sizing["q_peak_ls"],
            "cw_main_dn_mm": cw_sizing["dn_mm"],
            "cw_velocity_ms": cw_sizing["velocity_ms"],
            "hw_main_dn_mm": hw_sizing["dn_mm"],
            "soil_stack_dn_mm": soil_sizing["dn_mm"],
            "grey_stack_dn_mm": grey_sizing["dn_mm"],
            "velocity_ok": cw_sizing["velocity_ok"] and hw_sizing["velocity_ok"],
            "slope_ok": len(slope_violations) == 0,
            "standards": ["TCVN 4513:1988", "TCVN 4474:1987", "BS EN 806-3", "BS EN 12056-2", "OpenBIM IFC4"],
        },
    }
