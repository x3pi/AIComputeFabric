"""Deterministic 3D Scene Geometric & 2D<->3D Parity Auditor (`bim_audit_3d_scene`)."""
from __future__ import annotations

import math
from typing import Any


def _aabb_gap_3d(a: dict[str, Any], b: dict[str, Any]) -> float:
    ap, asz = a.get("pos") or [0, 0, 0], a.get("size") or [0, 0, 0]
    bp, bsz = b.get("pos") or [0, 0, 0], b.get("size") or [0, 0, 0]
    gaps = []
    for k in range(3):
        a0, a1 = float(ap[k]) - float(asz[k]) * 0.5, float(ap[k]) + float(asz[k]) * 0.5
        b0, b1 = float(bp[k]) - float(bsz[k]) * 0.5, float(bp[k]) + float(bsz[k]) * 0.5
        gaps.append(max(0.0, max(a0, b0) - min(a1, b1)))
    return math.sqrt(gaps[0] ** 2 + gaps[1] ** 2 + gaps[2] ** 2)


def audit_3d_scene(spec: dict[str, Any], *, auto_sanitize: bool = False) -> dict[str, Any]:
    """Verify hard 3D geometric & 2D<->3D parity invariants on `blueprint_3d` + `design_spec.json`.

    Gates:
      1. `no_slab_piercing_openings`: Doors/windows must not span taller than their storey or pierce slabs above.
      2. `no_floating_orphan_openings`: Doors/windows/frames must attach to a host wall on the same floor (`gap <= 0.45m`).
      3. `circulation_3d_clearance`: Stair flights/landings and hall corridors stay clear of doors.
      4. `parity_2d_3d`: Habitable `spec['fixtures']` project 1-to-1 into `blueprint_3d['elements']`.
      5. `envelope_and_trees`: Exterior trees stay strictly outside habitable floor footprint.
    """
    from . import arch_checks, design_rules

    bp = spec.get("blueprint_3d") or {}
    elems = bp.get("elements")
    if not isinstance(elems, list):
        elems = []

    storeys = [s for s in (spec.get("storeys") or []) if not s.get("is_roof") and str(s.get("id") or "").upper() != "ROOF"]
    plinth_y = float((bp.get("bimTransform") or {}).get("plinthY") or 0.18)
    floor_bounds: dict[int, tuple[float, float, float]] = {}
    y_cur = plinth_y
    for idx, st in enumerate(storeys, start=1):
        fh = max(2.2, float(st.get("height_mm") or 3400) / 1000.0)
        floor_bounds[idx] = (y_cur, y_cur + fh, fh)
        y_cur += fh

    walls_by_floor: dict[int, list[dict[str, Any]]] = {}
    for el in elems:
        if el.get("partId") == "wall" and isinstance(el.get("pos"), list) and isinstance(el.get("size"), list):
            fl = int(el.get("floor") or 1)
            walls_by_floor.setdefault(fl, []).append(el)

    by_gate: dict[str, list[dict[str, Any]]] = {
        "no_slab_piercing_openings": [],
        "no_floating_orphan_openings": [],
        "circulation_3d_clearance": [],
        "parity_2d_3d": [],
        "envelope_and_trees": [],
        "no_coplanar_z_fighting": [],
    }
    sanitized_count = 0

    if auto_sanitize:
        from . import aa_template_3d
        sanitized_count += aa_template_3d.sanitize_coplanar_seams(elems)

    # 1 & 2: Openings check (+ optional deterministic sanitize)
    kept_elems: list[dict[str, Any]] = []
    for el in elems:
        pid = str(el.get("partId") or "")
        if pid not in ("door", "window") or not isinstance(el.get("pos"), list) or not isinstance(el.get("size"), list):
            kept_elems.append(el)
            continue
        fl = int(el.get("floor") or 1)
        fl_y0, fl_y1, fh = floor_bounds.get(fl, (plinth_y + (fl - 1) * 3.6, plinth_y + fl * 3.6, 3.6))
        pos_y = float(el["pos"][1])
        sz_h = float(el["size"][1])
        top_y = pos_y + sz_h * 0.5
        bot_y = pos_y - sz_h * 0.5
        max_h_allowed = min(max(3.65, fh - 0.10), fh + 0.05)

        if sz_h > max_h_allowed + 0.12 or top_y > fl_y1 + 0.18:
            if auto_sanitize:
                clamped_top = min(fl_y1 - 0.08, bot_y + max(2.2, fh - 0.16))
                new_h = max(1.0, clamped_top - bot_y)
                el["size"][1] = round(new_h, 4)
                el["pos"][1] = round(bot_y + new_h * 0.5, 4)
                sanitized_count += 1
            else:
                by_gate["no_slab_piercing_openings"].append({
                    "floor": fl,
                    "partId": pid,
                    "severity": "error",
                    "message": f"[Tầng {fl}] `{pid}` cao {sz_h:.2f}m (đỉnh +{top_y:.2f}m) vượt cao độ sàn trên (+{fl_y1:.2f}m).",
                })

        # Wall host adjacency check on this floor (or nearby exterior floor)
        fl_walls = walls_by_floor.get(fl, [])
        if fl_walls:
            min_gap = min(_aabb_gap_3d(el, w) for w in fl_walls)
            if min_gap > 0.48:
                is_tiny_orphan_wood = pid == "door" and el.get("matKind") == "wood" and min(float(el["size"][0]), float(el["size"][2])) <= 0.15
                if auto_sanitize and is_tiny_orphan_wood:
                    sanitized_count += 1
                    continue
                if not auto_sanitize:
                    by_gate["no_floating_orphan_openings"].append({
                        "floor": fl,
                        "partId": pid,
                        "severity": "error",
                        "message": f"[Tầng {fl}] `{pid}` (cách tường gần nhất {min_gap:.2f}m) đang lơ lửng không bám tường.",
                    })
        kept_elems.append(el)

    if auto_sanitize and isinstance(bp.get("elements"), list):
        bp["elements"] = kept_elems

    # 3: Circulation 3D clearance (stairs, landings, doors)
    R = design_rules.load_design_rules()
    circ_errs = []
    circ_errs.extend(arch_checks.stair_hall_passage_issues(spec, R))
    for st_it in spec.get("stairs") or []:
        circ_errs.extend(arch_checks.stair_landing_door_issues(st_it, spec, R))
        circ_errs.extend(arch_checks.stair_wall_clash_issues(st_it, spec))
    for msg in circ_errs:
        by_gate["circulation_3d_clearance"].append({
            "severity": "error",
            "message": str(msg),
        })

    # 4: 2D <-> 3D Fixture Parity
    if elems:
        projected_ids = {str(e.get("fixtureId")) for e in kept_elems if e.get("fixtureId")}
        for fx in spec.get("fixtures") or []:
            if not isinstance(fx, dict):
                continue
            sid_u = str(fx.get("storey_id") or "").upper()
            sku_u = str(fx.get("sku") or "").upper()
            if sid_u == "ROOF" or sku_u.startswith(("LIGHT-", "MEP-")):
                continue
            if fx.get("id") not in projected_ids:
                by_gate["parity_2d_3d"].append({
                    "fixtureId": fx.get("id"),
                    "storeyId": fx.get("storey_id"),
                    "severity": "warning",
                    "message": f"[{fx.get('storey_id')}] Thiết bị `{fx.get('id')}` ({fx.get('sku')}) chưa có mesh đồng bộ trong `blueprint_3d`.",
                })

    # 5: Envelope & Trees
    f1_walls = walls_by_floor.get(1, [])
    if f1_walls:
        wx0 = min(float(w["pos"][0]) - float(w["size"][0]) * 0.5 for w in f1_walls)
        wx1 = max(float(w["pos"][0]) + float(w["size"][0]) * 0.5 for w in f1_walls)
        wz0 = min(float(w["pos"][2]) - float(w["size"][2]) * 0.5 for w in f1_walls)
        wz1 = max(float(w["pos"][2]) + float(w["size"][2]) * 0.5 for w in f1_walls)
        for el in kept_elems:
            if (
                el.get("partId") == "greenery"
                and el.get("tag") not in ("pergola_canopy", "vine", "planter", "balcony_planter")
                and (el.get("tag") == "exterior_tree" or int(el.get("floor") or 0) == 0)
                and isinstance(el.get("pos"), list)
                and len(el["pos"]) >= 3
            ):
                gx, gz = float(el["pos"][0]), float(el["pos"][2])
                if (wx0 + 0.35) < gx < (wx1 - 0.35) and (wz0 + 0.35) < gz < (wz1 - 0.35):
                    by_gate["envelope_and_trees"].append({
                        "severity": "error",
                        "message": f"Cây xanh ngoại thất tại ({gx:.2f}, {gz:.2f}) nằm lọt bên trong lòng nhà.",
                    })

    # 6: No Coplanar Z-Fighting Seams (exterior walls vs slabs) & Flush Inter-Floor Alignment
    ext_walls_z = [
        el for el in kept_elems
        if el.get("partId") == "wall"
        and el.get("tag") not in ("interior_partition", "left_blade_fin", "party_wall")
        and isinstance(el.get("pos"), list) and isinstance(el.get("size"), list)
        and len(el["pos"]) >= 3 and len(el["size"]) >= 3
    ]
    for sl in kept_elems:
        if sl.get("partId") != "slab" or sl.get("tag") == "balcony_cantilever_slab":
            continue
        if int(sl.get("floor") or 1) >= 99 or str(sl.get("kind") or "box") != "box":
            continue
        sp, ss = sl.get("pos"), sl.get("size")
        if not isinstance(sp, list) or not isinstance(ss, list) or len(sp) < 3 or len(ss) < 3:
            continue
        sx0, sx1 = float(sp[0]) - float(ss[0]) * 0.5, float(sp[0]) + float(ss[0]) * 0.5
        sy0, sy1 = float(sp[1]) - float(ss[1]) * 0.5, float(sp[1]) + float(ss[1]) * 0.5
        sz0, sz1 = float(sp[2]) - float(ss[2]) * 0.5, float(sp[2]) + float(ss[2]) * 0.5
        for wl in ext_walls_z:
            wp, ws = wl["pos"], wl["size"]
            wy0, wy1 = float(wp[1]) - float(ws[1]) * 0.5, float(wp[1]) + float(ws[1]) * 0.5
            y_ov = min(sy1, wy1) - max(sy0, wy0)
            if y_ov <= 0.01:
                continue
            wx0, wx1 = float(wp[0]) - float(ws[0]) * 0.5, float(wp[0]) + float(ws[0]) * 0.5
            wz0, wz1 = float(wp[2]) - float(ws[2]) * 0.5, float(wp[2]) + float(ws[2]) * 0.5
            z_ov = min(sz1, wz1) - max(sz0, wz0)
            x_ov = min(sx1, wx1) - max(sx0, wx0)
            coplanar_x = z_ov > 0.35 and (y_ov * z_ov) > 0.15 and (abs(sx0 - wx0) < 0.015 or abs(sx1 - wx1) < 0.015)
            coplanar_z = x_ov > 0.35 and (y_ov * x_ov) > 0.15 and (abs(sz0 - wz0) < 0.015 or abs(sz1 - wz1) < 0.015)
            if coplanar_x or coplanar_z:
                by_gate["no_coplanar_z_fighting"].append({
                    "floor": int(sl.get("floor") or 1),
                    "severity": "error",
                    "message": f"[Tầng {int(sl.get('floor') or 1)}] Sàn trùng mặt phẳng ngoài tường bao (Z-fighting seam).",
                })
                break

    mass_pat = str(((spec.get("template_3d_context") or {}).get("build_plan") or {}).get("massing", {}).get("pattern") or "standard_box").lower()
    if mass_pat not in ("zigzag", "stepped_terrace", "l_cantilever"):
        max_fl_n = max(walls_by_floor.keys() or [1])
        fl_env = {}
        for fl_k in range(1, max_fl_n + 1):
            ew_f = [w for w in walls_by_floor.get(fl_k, []) if w.get("tag") not in ("interior_partition", "left_blade_fin", "party_wall")]
            if ew_f:
                fl_env[fl_k] = (
                    min(float(w["pos"][0]) - float(w["size"][0]) * 0.5 for w in ew_f),
                    max(float(w["pos"][0]) + float(w["size"][0]) * 0.5 for w in ew_f),
                    min(float(w["pos"][2]) - float(w["size"][2]) * 0.5 for w in ew_f),
                )
        for fl_k in sorted(fl_env.keys()):
            if (fl_k + 1) in fl_env:
                a, b = fl_env[fl_k], fl_env[fl_k + 1]
                if abs(a[0] - b[0]) > 0.05 or abs(a[1] - b[1]) > 0.05 or abs(a[2] - b[2]) > 0.05:
                    by_gate["no_coplanar_z_fighting"].append({
                        "floor": fl_k + 1,
                        "severity": "warning",
                        "message": f"[Tầng {fl_k}->{fl_k + 1}] Mép tường bao hông/sau bị lệch ({a} vs {b}).",
                    })

    issues = [iss for lst in by_gate.values() for iss in lst]
    hard_errors = [iss for iss in issues if iss.get("severity") == "error"]
    return {
        "ok": len(hard_errors) == 0,
        "errorCount": len(hard_errors),
        "warningCount": len(issues) - len(hard_errors),
        "sanitizedCount": sanitized_count,
        "issues": issues,
        "byGate": by_gate,
    }

