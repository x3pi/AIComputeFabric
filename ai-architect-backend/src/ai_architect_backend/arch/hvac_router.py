"""3D HVAC Refrigerant, Condensate Drain & Exhaust Ventilation Router (`M101–M104`).

Synthesizes structured `spec["hvac_system"]`:
- `indoor_units`: Inverter split / cassette AC indoor units (`ID-<Space>`, `9000/12000/18000 Btu/h`)
- `outdoor_units`: Paired outdoor condensers (`OD-<Space>`) placed on nearest balcony or exterior ledge
- `copper_runs`: Paired rectilinear copper refrigerant lines (`CP-Cu-6.4` + `CP-Cu-12.7`, `COP=FL+3000`)
- `condensate_runs`: Sloped condensate drain pipes (`DP-DN21`, `BOP=FFL+2920`, `i=1.5%`) to WC shaft/balcony
- `exhaust_ducts` & `grilles`: WC (`EAD-D100`) & Kitchen (`KEAD-D100`) exhaust ducts + grilles (`EAG 250x250`)
"""
from __future__ import annotations

import math
from typing import Any

from .mep_router import _astar_2d_rectilinear, _column_obstacle_cells, _to_grid
from .spec_schema import deterministic_ifc_guid


def _space_short_tag(sp_name: str, fallback: str) -> str:
    raw = str(sp_name or fallback or "PHONG").strip().upper()
    cleaned = "".join(c if c.isalnum() or c in (" ", ".", "-") else " " for c in raw)
    return " ".join(cleaned.split())[:16] or fallback


def route_building_hvac(spec: dict[str, Any]) -> dict[str, Any]:
    """Populate `spec["hvac_system"]` from electrical AC/exhaust devices, spaces, and MEP shafts."""
    pid = str(spec.get("project_id") or "ARCH-001")
    storeys = spec.get("storeys") or []
    non_roof = [s for s in storeys if not s.get("is_roof") and str(s.get("id", "")).upper() != "ROOF"]
    if not non_roof:
        spec["hvac_system"] = {
            "indoor_units": [],
            "outdoor_units": [],
            "copper_runs": [],
            "condensate_runs": [],
            "exhaust_ducts": [],
            "grilles": [],
            "summary": {},
        }
        return spec

    site = spec.get("site") or {}
    W_mm = float(site.get("width_mm") or 5200.0)
    D_mm = float(site.get("depth_mm") or 16000.0)
    front_sb = float(site.get("front_setback_mm") or 0.0)
    rear_sb = float(site.get("rear_setback_mm") or 0.0)
    max_gx, max_gy = _to_grid(W_mm), _to_grid(D_mm)

    st_map = {str(s["id"]): s for s in non_roof}
    spaces_by_st: dict[str, list[dict[str, Any]]] = {}
    space_by_id: dict[str, dict[str, Any]] = {}
    for sp in spec.get("spaces") or []:
        sid = str(sp.get("storey_id") or "")
        spaces_by_st.setdefault(sid, []).append(sp)
        if sp.get("id"):
            space_by_id[str(sp["id"])] = sp

    shafts = spec.get("mep_shafts") or []
    default_shaft_xy = (
        round(float(shafts[0]["rect_mm"][0]) + float(shafts[0]["rect_mm"][2]) * 0.5, 1),
        round(float(shafts[0]["rect_mm"][1]) + float(shafts[0]["rect_mm"][3]) * 0.5, 1),
    ) if shafts else (round(W_mm - 320.0, 1), round(max(front_sb + 1200.0, (D_mm - rear_sb) * 0.5), 1))

    indoor_units: list[dict[str, Any]] = []
    outdoor_units: list[dict[str, Any]] = []
    copper_runs: list[dict[str, Any]] = []
    condensate_runs: list[dict[str, Any]] = []
    exhaust_ducts: list[dict[str, Any]] = []
    grilles: list[dict[str, Any]] = []

    od_slots_by_st: dict[str, int] = {}
    run_seq = 0

    def _add_segment(bucket: list[dict[str, Any]], sid: str, kind: str, tag: str, diam_mm: float, p1: list[float], p2: list[float]) -> None:
        nonlocal run_seq
        L = math.sqrt(sum((p2[i] - p1[i]) ** 2 for i in range(3)))
        if L < 25.0:
            return
        run_seq += 1
        rid = f"HVACR-{kind}-{sid}-{run_seq:03d}"
        bucket.append({
            "id": rid,
            "storey_id": sid,
            "kind": kind,
            "tag": tag,
            "diameter_mm": round(float(diam_mm), 1),
            "start_mm": [round(float(v), 1) for v in p1],
            "end_mm": [round(float(v), 1) for v in p2],
            "length_mm": round(L, 1),
            "ifc_guid": deterministic_ifc_guid(pid, f"HVACRUN:{rid}"),
        })

    # Track AC indoor units & exhaust fans grouped per storey
    for st in non_roof:
        sid = str(st["id"])
        z_fl = float(st.get("elevation_mm") or 0.0)
        h_st = float(st.get("height_mm") or 3400.0)
        z_copper = round(z_fl + min(3000.0, h_st - 300.0), 1)
        z_drain = round(z_fl + min(2920.0, h_st - 380.0), 1)
        z_duct = round(z_fl + min(2900.0, h_st - 400.0), 1)
        blocked = _column_obstacle_cells(spec, sid, clearance_mm=60)

        st_balcs = [sp for sp in spaces_by_st.get(sid, []) if sp.get("kind") in ("balcony", "terrace")]
        st_wcs = [sp for sp in spaces_by_st.get(sid, []) if sp.get("kind") == "wc"]

        ac_idx = 0
        for dv in spec.get("elec_devices") or []:
            if dv.get("storey_id") != sid or dv.get("kind") != "AC_INVERTER":
                continue
            ac_idx += 1
            sp = space_by_id.get(str(dv.get("space_id") or ""))
            sp_tag = _space_short_tag((sp or {}).get("name") or "", f"P{ac_idx:02d}")
            btu = int(dv.get("btu") or 9000)
            if not dv.get("btu"):
                # Infer BTU cleanly from cooling watts / label
                lbl_s = str(dv.get("label") or "")
                if "18k" in lbl_s:
                    btu = 18000
                elif "12k" in lbl_s:
                    btu = 12000
                elif "24k" in lbl_s:
                    btu = 24000
            model_code = "19PU1H5B" if btu <= 9000 else ("24PU1H5B" if btu <= 12000 else "36PU1H5B")
            id_pos = [float(dv["pos_mm"][0]), float(dv["pos_mm"][1]), z_copper - 180.0]
            id_tag = f"ID-{sp_tag}"
            od_tag = f"OD-{sp_tag}"

            slot = od_slots_by_st.get(sid, 0)
            od_slots_by_st[sid] = slot + 1

            # Choose outdoor unit location on balcony ledge (else side/front exterior wall ledge)
            if st_balcs:
                bsp = st_balcs[slot % len(st_balcs)]
                br = bsp["rect_mm"]
                od_x = round(float(br[0]) + min(float(br[2]) - 260.0, 320.0 + (slot // len(st_balcs)) * 750.0), 1)
                od_y = round(float(br[1]) + float(br[3]) * 0.5, 1)
            else:
                # Place neatly on front setback wall outer bracket or left/right setback
                od_x = round(max(360.0, min(W_mm - 360.0, 480.0 + slot * 820.0)), 1)
                od_y = round(max(180.0, front_sb - 180.0), 1)
            od_pos = [od_x, od_y, round(z_fl + 900.0, 1)]

            indoor_units.append({
                "id": f"HVAC-ID-{sid}-{ac_idx:02d}",
                "storey_id": sid,
                "space_id": dv.get("space_id") or "",
                "tag": id_tag,
                "model": model_code,
                "btu_h": btu,
                "unit_type": dv.get("unit_type") or "split",
                "pos_mm": id_pos,
            })
            outdoor_units.append({
                "id": f"HVAC-OD-{sid}-{ac_idx:02d}",
                "storey_id": sid,
                "space_id": dv.get("space_id") or "",
                "paired_id": f"HVAC-ID-{sid}-{ac_idx:02d}",
                "tag": od_tag,
                "model": model_code,
                "btu_h": btu,
                "pos_mm": od_pos,
            })

            # Rectilinear copper pair (CP-Cu-12.7 gas + CP-Cu-6.4 liquid)
            pts_cu = _astar_2d_rectilinear((id_pos[0], id_pos[1]), (od_x, od_y), blocked, max_gx, max_gy, turn_penalty=4)
            for idx_p in range(len(pts_cu) - 1):
                a, b = pts_cu[idx_p], pts_cu[idx_p + 1]
                _add_segment(
                    copper_runs, sid, "CP_GAS", f"CP-Cu-12.7-COP=FL+{int(round(z_copper - z_fl))}",
                    12.7, [a[0], a[1], z_copper], [b[0], b[1], z_copper],
                )
                _add_segment(
                    copper_runs, sid, "CP_LIQ", f"CP-Cu-6.4-COP=FL+{int(round(z_copper - z_fl))}",
                    6.4, [a[0] + 60.0, a[1] + 60.0, z_copper], [b[0] + 60.0, b[1] + 60.0, z_copper],
                )

            # Condensate drain DP-DN21 toward nearest WC floor drain / shaft (or balcony)
            drain_goal = (
                (float(st_wcs[0]["rect_mm"][0]) + float(st_wcs[0]["rect_mm"][2]) * 0.5,
                 float(st_wcs[0]["rect_mm"][1]) + float(st_wcs[0]["rect_mm"][3]) * 0.5)
                if st_wcs else default_shaft_xy
            )
            pts_dp = _astar_2d_rectilinear((id_pos[0], id_pos[1]), drain_goal, blocked, max_gx, max_gy, turn_penalty=4)
            cum_len = 0.0
            for idx_p in range(len(pts_dp) - 1):
                a, b = pts_dp[idx_p], pts_dp[idx_p + 1]
                seg_l = math.hypot(b[0] - a[0], b[1] - a[1])
                z_a = z_drain - 0.015 * cum_len
                z_b = z_drain - 0.015 * (cum_len + seg_l)
                cum_len += seg_l
                _add_segment(
                    condensate_runs, sid, "DP", "DP-DN21-BOP=FFL+2920",
                    21.0, [a[0], a[1], z_a], [b[0], b[1], z_b],
                )

        # Exhaust ducts for WCs (`EAD-D100`) and Kitchens (`KEAD-D100`) + grilles `EAG 250x250`
        ex_target = (W_mm - 160.0, default_shaft_xy[1])
        if st_balcs:
            br0 = st_balcs[0]["rect_mm"]
            ex_target = (float(br0[0]) + float(br0[2]) * 0.5, max(200.0, float(br0[1]) + 150.0))

        for sp in spaces_by_st.get(sid, []):
            skind = str(sp.get("kind") or "")
            if skind not in ("wc", "kitchen_dining"):
                continue
            rx, ry, rw, rd = [float(v) for v in sp["rect_mm"]]
            gx, gy = round(rx + rw * 0.5, 1), round(ry + rd * 0.5, 1)
            prefix = "EAD" if skind == "wc" else "KEAD"
            grilles.append({
                "id": f"EAG-{sid}-{sp['id']}",
                "storey_id": sid,
                "space_id": sp["id"],
                "tag": "EAG 250x250",
                "pos_mm": [gx, gy, z_duct],
                "size_mm": [250, 250],
            })
            # Connect to nearest shaft or exterior discharge louver
            goal_xy = default_shaft_xy if shafts else (W_mm - 140.0 if gx >= W_mm * 0.45 else 140.0, gy)
            pts_ex = _astar_2d_rectilinear((gx, gy), goal_xy, blocked, max_gx, max_gy, turn_penalty=4)
            for idx_p in range(len(pts_ex) - 1):
                a, b = pts_ex[idx_p], pts_ex[idx_p + 1]
                _add_segment(
                    exhaust_ducts, sid, prefix, f"{prefix}-D100-BOD=FL+{int(round(z_duct - z_fl))}",
                    100.0, [a[0], a[1], z_duct], [b[0], b[1], z_duct],
                )

    spec["hvac_system"] = {
        "indoor_units": indoor_units,
        "outdoor_units": outdoor_units,
        "copper_runs": copper_runs,
        "condensate_runs": condensate_runs,
        "exhaust_ducts": exhaust_ducts,
        "grilles": grilles,
        "summary": {
            "ac_unit_count": len(indoor_units),
            "copper_m": round(sum(r["length_mm"] for r in copper_runs) / 1000.0, 2),
            "condensate_m": round(sum(r["length_mm"] for r in condensate_runs) / 1000.0, 2),
            "exhaust_duct_m": round(sum(r["length_mm"] for r in exhaust_ducts) / 1000.0, 2),
            "grille_count": len(grilles),
        },
    }
    return spec
