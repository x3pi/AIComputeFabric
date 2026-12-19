"""3D Electrical Power, Lighting, HVAC & Single-Line Panel Router (`v0.22.0` — TCVN 9206 / IEC 60364).

Automatically synthesizes:
1. `elec_panels` — Main Switchboard `MSB-F1` (3P 380/220V 63A + SPD) + Kitchen Power Board `DB-KIT` +
   Storey Distribution Boards `DB-F1..DB-F4` with MCB/RCBO 30mA protection.
2. `elec_devices` — Architectural LED downlights, wall switches near doors, grounded 16A outlets,
   IP44 wet-zone outlets, 32A show-kitchen steamer isolators, WC exhaust fans & Inverter AC units.
3. `elec_runs` — 3D Cable Trunking vertical riser (separated >=300mm from wet water pipes) &
   rectilinear ceiling conduits (`z_elec` placed strictly above water supply plenum: Electricity above Water!).
4. `elec_schedule` — Engineering load calculation & single-line breaker/cable schedule (`P_kw`, `K_d`, `I_a`).
"""
import math
from typing import Any
from .lib_store import load_catalog
from .mep_router import (
    _astar_2d_rectilinear,
    _column_obstacle_cells,
    _concealed_routing_preferred_cells,
    _exact_ortho_2d_path,
    _to_grid,
)
from .spec_schema import deterministic_ifc_guid


def _merge_intervals(ivs: list[tuple[float, float]]) -> list[tuple[float, float]]:
    if not ivs:
        return []
    ivs = sorted(ivs)
    out = [list(ivs[0])]
    for a, b in ivs[1:]:
        if a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def _wall_opening_spans_for_room(spec: dict, sid: str, rect_mm: list, margin_mm: float = 280.0) -> list[tuple[float, float]]:
    """Return merged blocked intervals `[t0, t1]` along room perimeter `[0, 2*(rw+rd))` where doors/windows/columns sit."""
    rx, ry, rw, rd = [float(v) for v in rect_mm]
    per = 2.0 * (rw + rd)
    walls = {w["id"]: w for w in spec.get("walls") or [] if w.get("storey_id") == sid}
    cat = load_catalog()["items"]
    blocked = []
    for op in spec.get("openings") or []:
        if op.get("storey_id") != sid:
            continue
        w = walls.get(op.get("host_wall_id"))
        if not w:
            continue
        x1, y1 = float(w["start_mm"][0]), float(w["start_mm"][1])
        x2, y2 = float(w["end_mm"][0]), float(w["end_mm"][1])
        L = math.hypot(x2 - x1, y2 - y1)
        if L < 1.0:
            continue
        ux, uy = (x2 - x1) / L, (y2 - y1) / L
        off = float(op.get("offset_mm") or 0.0)
        ow = float(op.get("width_mm") or (cat.get(op.get("sku") or "", {}) or {}).get("width_mm") or 900.0)
        ox0, oy0 = x1 + ux * off, y1 + uy * off
        ox1, oy1 = x1 + ux * (off + ow), y1 + uy * (off + ow)
        x_lo, x_hi = min(ox0, ox1), max(ox0, ox1)
        y_lo, y_hi = min(oy0, oy1), max(oy0, oy1)
        tol = float(w.get("thickness_mm") or 200.0) * 0.5 + 160.0
        if abs(uy) < 0.15 and abs(x_hi - x_lo) > 10.0:
            if abs(y1 - ry) <= tol and x_hi > rx and x_lo < rx + rw:
                a = max(0.0, (x_lo - rx) - margin_mm)
                b = min(rw, (x_hi - rx) + margin_mm)
                if b > a:
                    blocked.append((a, b))
            if abs(y1 - (ry + rd)) <= tol and x_hi > rx and x_lo < rx + rw:
                a = rw + rd + max(0.0, (rx + rw - x_hi) - margin_mm)
                b = rw + rd + min(rw, (rx + rw - x_lo) + margin_mm)
                if b > a:
                    blocked.append((a, b))
        elif abs(ux) < 0.15 and abs(y_hi - y_lo) > 10.0:
            if abs(x1 - (rx + rw)) <= tol and y_hi > ry and y_lo < ry + rd:
                a = rw + max(0.0, (y_lo - ry) - margin_mm)
                b = rw + min(rd, (y_hi - ry) + margin_mm)
                if b > a:
                    blocked.append((a, b))
            if abs(x1 - rx) <= tol and y_hi > ry and y_lo < ry + rd:
                a = 2.0 * rw + rd + max(0.0, (ry + rd - y_hi) - margin_mm)
                b = 2.0 * rw + rd + min(rd, (ry + rd - y_lo) + margin_mm)
                if b > a:
                    blocked.append((a, b))

    # Also block structural RC column spans along the 4 perimeter walls so concealed chases never chisel RC columns
    col_pad = max(140.0, margin_mm * 0.55)
    for col in spec.get("columns") or []:
        if col.get("storey_id") != sid:
            continue
        cx_c, cy_c = float(col["center_mm"][0]), float(col["center_mm"][1])
        sx_c, sy_c = float((col.get("size_mm") or [200, 300])[0]), float((col.get("size_mm") or [200, 300])[1])
        x_lo, x_hi = cx_c - sx_c * 0.5, cx_c + sx_c * 0.5
        y_lo, y_hi = cy_c - sy_c * 0.5, cy_c + sy_c * 0.5
        tol_c = 180.0
        if y_lo <= ry + tol_c and y_hi >= ry - tol_c and x_hi > rx and x_lo < rx + rw:
            a, b = max(0.0, (x_lo - rx) - col_pad), min(rw, (x_hi - rx) + col_pad)
            if b > a:
                blocked.append((a, b))
        if x_lo <= (rx + rw) + tol_c and x_hi >= (rx + rw) - tol_c and y_hi > ry and y_lo < ry + rd:
            a, b = rw + max(0.0, (y_lo - ry) - col_pad), rw + min(rd, (y_hi - ry) + col_pad)
            if b > a:
                blocked.append((a, b))
        if y_lo <= (ry + rd) + tol_c and y_hi >= (ry + rd) - tol_c and x_hi > rx and x_lo < rx + rw:
            a, b = rw + rd + max(0.0, (rx + rw - x_hi) - col_pad), rw + rd + min(rw, (rx + rw - x_lo) + col_pad)
            if b > a:
                blocked.append((a, b))
        if x_lo <= rx + tol_c and x_hi >= rx - tol_c and y_hi > ry and y_lo < ry + rd:
            a, b = 2.0 * rw + rd + max(0.0, (ry + rd - y_hi) - col_pad), 2.0 * rw + rd + min(rd, (ry + rd - y_lo) + col_pad)
            if b > a:
                blocked.append((a, b))

    return _merge_intervals([(max(0.0, a), min(per, b)) for a, b in blocked if b > a])


def _nudge_perimeter_point(per: float, t: float, blocked: list[tuple[float, float]]) -> float:
    """Shift perimeter coordinate `t` outside any blocked opening/column span, choosing nearest clear wall point."""
    t = t % per
    if not blocked or not any(a <= t <= b for a, b in blocked):
        return t
    candidates = []
    for a, b in blocked:
        for edge in (a - 25.0, b + 25.0):
            cand = edge % per
            if not any(ia <= cand <= ib for ia, ib in blocked):
                dist = min(abs(cand - t), per - abs(cand - t))
                candidates.append((dist, cand))
    return min(candidates, key=lambda x: x[0])[1] if candidates else t


def _perimeter_wall_mount(
    rect_mm: list,
    t: float,
    *,
    face_inset_mm: float = 15.0,
    chase_inset_mm: float = 16.0,
    corner_pad_mm: float = 240.0,
) -> dict[str, Any]:
    """Compute exact wall-flush device position, concealed plaster-chase XY, and inward wall normal."""
    rx, ry, rw, rd = [float(v) for v in rect_mm]
    per = 2.0 * (rw + rd)
    t = t % per
    px_pad = min(corner_pad_mm, rw * 0.32)
    py_pad = min(corner_pad_mm, rd * 0.32)
    cx0, cx1 = rx + px_pad, rx + rw - px_pad
    cy0, cy1 = ry + py_pad, ry + rd - py_pad
    if t < rw:
        ax = max(cx0, min(cx1, rx + t))
        return {
            "face_xy": (round(ax, 1), round(ry + face_inset_mm, 1)),
            "chase_xy": (round(ax, 1), round(ry + chase_inset_mm, 1)),
            "wall_normal": [0.0, 1.0],
        }
    if t < rw + rd:
        ay = max(cy0, min(cy1, ry + (t - rw)))
        return {
            "face_xy": (round(rx + rw - face_inset_mm, 1), round(ay, 1)),
            "chase_xy": (round(rx + rw - chase_inset_mm, 1), round(ay, 1)),
            "wall_normal": [-1.0, 0.0],
        }
    if t < 2.0 * rw + rd:
        ax = max(cx0, min(cx1, rx + rw - (t - rw - rd)))
        return {
            "face_xy": (round(ax, 1), round(ry + rd - face_inset_mm, 1)),
            "chase_xy": (round(ax, 1), round(ry + rd - chase_inset_mm, 1)),
            "wall_normal": [0.0, -1.0],
        }
    ay = max(cy0, min(cy1, ry + rd - (t - 2.0 * rw - rd)))
    return {
        "face_xy": (round(rx + face_inset_mm, 1), round(ay, 1)),
        "chase_xy": (round(rx + chase_inset_mm, 1), round(ay, 1)),
        "wall_normal": [1.0, 0.0],
    }


def _nearest_wall_t(rect_mm: list, px: float, py: float) -> float:
    """Project an interior point `(px, py)` onto the closest perimeter coordinate `t` of `rect_mm`."""
    rx, ry, rw, rd = [float(v) for v in rect_mm]
    cx = max(rx, min(rx + rw, float(px)))
    cy = max(ry, min(ry + rd, float(py)))
    cands = [
        (abs(py - ry), cx - rx),
        (abs((rx + rw) - px), rw + (cy - ry)),
        (abs((ry + rd) - py), rw + rd + ((rx + rw) - cx)),
        (abs(px - rx), 2.0 * rw + rd + ((ry + rd) - cy)),
    ]
    return min(cands, key=lambda it: it[0])[1]


def _perimeter_xy(rect_mm: list, t: float) -> tuple[float, float]:
    m = _perimeter_wall_mount(rect_mm, t, face_inset_mm=15.0, chase_inset_mm=16.0)
    return m["face_xy"]


_CABLE_AMPACITY_A: tuple[tuple[float, float], ...] = (
    (1.5, 18.0),
    (2.5, 25.0),
    (4.0, 32.0),
    (6.0, 41.0),
    (10.0, 57.0),
    (16.0, 76.0),
    (25.0, 101.0),
    (35.0, 125.0),
)


def _parse_cable_mm2(cable_str: str) -> float:
    import re
    m = re.search(r"(?:2|4)\s*[x×]\s*(\d+(?:\.\d+)?)", str(cable_str or ""))
    if m:
        return float(m.group(1))
    return 2.5


def _parse_breaker_amps(brk_str: str) -> float:
    import re
    m = re.search(r"(\d+)\s*A\b", str(brk_str or ""))
    return float(m.group(1)) if m else 16.0


def _ampacity_for_mm2(mm2: float) -> float:
    for area, amp in _CABLE_AMPACITY_A:
        if mm2 <= area + 0.05:
            return amp
    return 125.0


def build_elec_calc_report(spec: dict[str, Any]) -> dict[str, Any]:
    """Build TCVN 9206 / QCVN 12:2014 automatic preliminary electrical & illuminance calculation report."""
    esch = spec.get("elec_schedule") or {}
    panels = list(esch.get("panels") or [])
    roof_p = esch.get("roof_panel") or {}
    all_panels = panels + ([roof_p] if roof_p.get("panel_id") else [])
    cos_phi = float(esch.get("cos_phi") or 0.88)

    circuit_rows: list[dict[str, Any]] = []
    for pl in all_panels:
        pid = str(pl.get("panel_id") or "DB")
        for cr in pl.get("circuits") or []:
            cid = str(cr.get("circuit_id") or "")
            p_w = int(cr.get("power_w") or 0)
            i_b = float(cr.get("i_calc_a") or 0.0)
            i_n = _parse_breaker_amps(cr.get("breaker") or "16A")
            c_mm2 = _parse_cable_mm2(cr.get("cable") or "2.5")
            i_cp = _ampacity_for_mm2(c_mm2)
            vd_pct = float(cr.get("voltage_drop_pct") or 0.0)
            is_light = "-L" in cid
            vd_lim = 3.0 if is_light else 5.0
            prot_ok = (i_cp >= i_n >= i_b) or p_w == 0
            vd_ok = vd_pct <= vd_lim
            circuit_rows.append({
                "panel_id": pid,
                "circuit_id": cid,
                "purpose": str(cr.get("purpose") or ""),
                "phase": str(cr.get("phase") or "L1"),
                "p_installed_w": p_w,
                "k_dt": float(pl.get("demand_factor_kd") or 0.85),
                "cos_phi": cos_phi,
                "i_b_a": round(i_b, 1),
                "cb_rating_a": int(i_n),
                "breaker": str(cr.get("breaker") or ""),
                "cable": str(cr.get("cable") or ""),
                "cable_mm2": c_mm2,
                "i_cp_a": int(i_cp),
                "length_m": float(cr.get("length_m") or 0.0),
                "voltage_drop_pct": round(vd_pct, 2),
                "voltage_drop_limit_pct": vd_lim,
                "protection_ok": prot_ok,
                "vdrop_ok": vd_ok,
                "pass_ok": prot_ok and vd_ok,
            })

    # QCVN 12:2014 Annex C Room Illuminance Check
    lux_req_by_kind = {
        "living": 150,
        "dining_shop": 200,
        "kitchen": 200,
        "bedroom": 100,
        "study": 300,
        "office": 300,
        "wc": 100,
        "bathroom": 100,
        "corridor": 75,
        "stair_hall": 100,
        "balcony": 50,
        "terrace": 50,
    }
    lights = [d for d in (spec.get("elec_devices") or []) if "LIGHT" in str(d.get("kind") or "").upper() or "PENDANT" in str(d.get("kind") or "").upper()]
    room_lux_rows: list[dict[str, Any]] = []
    for sp in spec.get("spaces") or []:
        if sp.get("kind") in ("void",) or not sp.get("rect_mm"):
            continue
        rx, ry, rw, rd = [float(v) for v in sp["rect_mm"][:4]]
        area_m2 = max(1.0, (rw * rd) / 1e6)
        spk = str(sp.get("kind") or "living").lower()
        e_yc = next((v for k, v in lux_req_by_kind.items() if k in spk), 150)
        sid = str(sp.get("storey_id") or "")
        n_lamps = sum(
            1 for ld in lights
            if ld.get("storey_id") == sid and (
                ld.get("space_id") == sp.get("id")
                or (rx <= float((ld.get("pos_mm") or [0, 0])[0]) <= rx + rw and ry <= float((ld.get("pos_mm") or [0, 0])[1]) <= ry + rd)
            )
        )
        n_eff = max(1, n_lamps)
        lumen_per_lamp = 1080.0
        # E_tt = (N * Phi * UF * MF) / A
        e_tt = round((n_eff * lumen_per_lamp * 0.68 * 0.85) / area_m2, 0)
        room_lux_rows.append({
            "storey_id": sid,
            "space_id": str(sp.get("id") or ""),
            "name": str(sp.get("name") or sp.get("id") or ""),
            "area_m2": round(area_m2, 1),
            "lamp_count": n_lamps,
            "lumen_per_lamp": int(lumen_per_lamp),
            "e_yc_lux": e_yc,
            "e_tt_lux": int(e_tt),
            "pass_ok": e_tt >= e_yc * 0.85,
        })

    return {
        "standard": "TCVN 9206:2012 · TCVN 9207:2012 · QCVN 12:2014/BXD",
        "approval_status": "PRELIMINARY_AUTO_CALC",
        "stamp": "BẢNG TÍNH SƠ BỘ TỰ ĐỘNG — CHỜ KỸ SƯ CHUYÊN NGÀNH KIỂM TRA & KÝ DUYỆT",
        "circuits": circuit_rows,
        "room_illuminance": room_lux_rows,
        "all_circuits_pass": all(r["pass_ok"] for r in circuit_rows),
        "max_vdrop_pct": max([r["voltage_drop_pct"] for r in circuit_rows] or [0.0]),
    }


def route_building_electrical(spec: dict) -> dict:
    """Populate `elec_panels`, `elec_devices`, `elec_runs`, and `elec_schedule` on `spec` in place."""
    if spec.get("auto_elec") is False:
        return spec

    pid = spec.get("project_id", "ARCH-001")
    cat = load_catalog()["items"]
    from . import mep_loads as _mep
    from .lib_store import load_mep_design_loads
    mep_rules = load_mep_design_loads(None, spec)
    storeys = spec.get("storeys") or []
    non_roof = [s for s in storeys if not s.get("is_roof")]
    if not non_roof:
        spec.setdefault("elec_panels", [])
        spec.setdefault("elec_devices", [])
        spec.setdefault("elec_runs", [])
        spec.setdefault("elec_schedule", {})
        return spec

    W_mm = int(spec["site"]["width_mm"])
    D_mm = int(spec["site"]["depth_mm"])
    max_gx, max_gy = _to_grid(W_mm), _to_grid(D_mm)
    storey_map = {s["id"]: s for s in storeys}

    # Place vertical electrical riser & panelboards flush on a dry corridor/stair-hall/living wall
    # (>= 350mm away from wet shaft water/drain stacks & strictly outside wet WC/bathroom zones — IEC 60364 / TCVN 9206!)
    shafts = spec.get("mep_shafts") or []
    if shafts:
        sx, sy, sw, sd = [int(v) for v in shafts[0]["rect_mm"]]
        raw_riser_xy = (min(W_mm - 300, sx + sw + 420), sy + int(0.5 * sd))
    else:
        raw_riser_xy = (2250, 7000)

    g_sid_init = non_roof[0]["id"]
    dry_spaces_g = [
        sp for sp in (spec.get("spaces") or [])
        if sp.get("storey_id") == g_sid_init
        and sp.get("rect_mm")
        and str(sp.get("kind") or "").lower() not in ("wc", "bathroom", "void", "courtyard", "balcony", "terrace")
    ]
    panel_wall_normal = [1.0, 0.0]
    if dry_spaces_g:
        # Prefer stair_hall / corridor first, else nearest dry habitable space
        dry_spaces_g.sort(
            key=lambda sp: (
                0 if any(k in str(sp.get("kind") or "").lower() for k in ("stair", "hall", "corridor")) else 1,
                math.hypot(
                    (float(sp["rect_mm"][0]) + 0.5 * float(sp["rect_mm"][2])) - raw_riser_xy[0],
                    (float(sp["rect_mm"][1]) + 0.5 * float(sp["rect_mm"][3])) - raw_riser_xy[1],
                ),
            )
        )
        host_sp_db = dry_spaces_g[0]
        db_rect = host_sp_db["rect_mm"]
        db_per = 2.0 * (float(db_rect[2]) + float(db_rect[3]))
        db_blk = _wall_opening_spans_for_room(spec, g_sid_init, db_rect, margin_mm=340.0)
        db_t = _nudge_perimeter_point(db_per, _nearest_wall_t(db_rect, raw_riser_xy[0], raw_riser_xy[1]), db_blk)
        db_mnt = _perimeter_wall_mount(db_rect, db_t, face_inset_mm=80.0, chase_inset_mm=22.0, corner_pad_mm=340.0)
        elec_riser_xy = (int(round(db_mnt["chase_xy"][0])), int(round(db_mnt["chase_xy"][1])))
        panel_face_xy = db_mnt["face_xy"]
        panel_wall_normal = db_mnt["wall_normal"]
    else:
        elec_riser_xy = raw_riser_xy
        panel_face_xy = (float(elec_riser_xy[0]), float(elec_riser_xy[1]))

    beams_by_storey = {}
    for bm in spec.get("beams") or []:
        beams_by_storey.setdefault(bm["storey_id"], []).append(bm)

    spaces_by_storey = {}
    for sp in spec.get("spaces") or []:
        spaces_by_storey.setdefault(sp["storey_id"], []).append(sp)

    fixtures_by_storey = {}
    for fx in spec.get("fixtures") or []:
        fixtures_by_storey.setdefault(fx["storey_id"], []).append(fx)

    panels = []
    devices = []
    runs = []
    panel_loads = []

    dev_seq = 0
    run_seq = 0

    def _add_dev(sid: str, space_id: str, kind: str, work_code: str, label: str, pos_mm: list, power_w: int, **extra_fields: Any):
        nonlocal dev_seq
        dev_seq += 1
        did = f"EL-{kind}-{sid}-{dev_seq:03d}"
        devices.append({
            "id": did,
            "storey_id": sid,
            "space_id": space_id,
            "kind": kind,
            "work_code": work_code,
            "label": label,
            "pos_mm": [round(float(v), 1) for v in pos_mm],
            "power_w": int(power_w),
            "status": "VERIFIED",
            "ifc_guid": deterministic_ifc_guid(pid, f"ELDEV:{did}"),
            **extra_fields,
        })
        return devices[-1]

    def _add_run(
        sid: str,
        circuit_type: str,
        work_code: str,
        spec_label: str,
        diam_mm: int,
        p1: list,
        p2: list,
        install_mode: str = "",
    ):
        nonlocal run_seq
        dx, dy, dz = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
        L_mm = math.sqrt(dx * dx + dy * dy + dz * dz)
        if L_mm < 20.0:
            return
        run_seq += 1
        rid = f"COND-{circuit_type}-{sid}-{run_seq:03d}"
        n_cond = 2 if circuit_type == "LIGHT" else (3 if circuit_type == "POWER" else (4 if circuit_type == "KITCHEN_3P" else 5))
        wire_mm = L_mm * n_cond + 300.0  # +300mm terminal splice slack per segment
        is_vert = math.hypot(dx, dy) < 40.0
        eff_mode = install_mode or (
            "CONCEALED_IN_SHAFT" if circuit_type == "FEEDER_3P" and is_vert
            else ("CONCEALED_IN_WALL" if is_vert else "CONCEALED_ABOVE_CEILING")
        )
        runs.append({
            "id": rid,
            "storey_id": sid,
            "circuit_type": circuit_type,
            "work_code": work_code,
            "cable_spec": spec_label,
            "diameter_mm": int(diam_mm),
            "conductors_count": n_cond,
            "start_mm": [round(float(v), 1) for v in p1],
            "end_mm": [round(float(v), 1) for v in p2],
            "length_mm": round(L_mm, 1),
            "wire_length_mm": round(wire_mm, 1),
            "install_mode": eff_mode,
            "status": "VERIFIED",
            "ifc_guid": deterministic_ifc_guid(pid, f"ELRUN:{rid}"),
        })

    # 1. Main Switchboard MSB-F1 + Vertical Feeder Trunking Riser (F1 -> Top Storey / Roof)
    mep_ov = (spec.get("engineering_overrides") or {}).get("mep") or {}
    hvac_disabled = (
        str(mep_ov.get("hvac_mode") or spec.get("hvac_mode") or "split_inverter").strip().lower()
        in ("none", "natural_only", "disabled")
        or spec.get("has_hvac") is False
    )
    g_st = non_roof[0]
    g_sid = g_st["id"]
    msb_offset_tangent = [round(-panel_wall_normal[1] * 380.0, 1), round(panel_wall_normal[0] * 380.0, 1)]
    msb_pos = [
        round(max(220.0, min(W_mm - 220.0, panel_face_xy[0] + msb_offset_tangent[0])), 1),
        round(max(220.0, min(D_mm - 220.0, panel_face_xy[1] + msb_offset_tangent[1])), 1),
        1500.0,
    ]
    panels.append({
        "id": "MSB-MAIN",
        "storey_id": g_sid,
        "name": "Tủ Điện Tổng MSB (3P 380/220V - 80A + SPD)",
        "breaker": "MCCB 3P-80A, 25kA + SPD Type 2",
        "feeder_cable": "Cu/XLPE/PVC 4x25 + E16 mm²",
        "work_code": "ELEC_PANEL_MSB_DB_SET",
        "pos_mm": msb_pos,
        "wall_normal": panel_wall_normal,
        "install_mode": "RECESSED_IN_WALL",
        "status": "VERIFIED",
        "ifc_guid": deterministic_ifc_guid(pid, "ELPNL:MSB-MAIN"),
    })

    top_st = storeys[-1]
    z_roof_top = float(top_st["elevation_mm"] + 600)
    _add_run(
        g_sid, "FEEDER_3P", "ELEC_FEEDER_3P_CABLE_M", "Máng cáp 100x50 + Cu/XLPE 4x10+E6mm²",
        50, [elec_riser_xy[0], elec_riser_xy[1], 1500.0], [elec_riser_xy[0], elec_riser_xy[1], z_roof_top],
        install_mode="CONCEALED_IN_SHAFT",
    )

    slab_above_thick = {}
    occ_ids_el = [s["id"] for s in non_roof] + [s["id"] for s in storeys if s.get("is_roof")]
    slab_by_st = {}
    for sl in spec.get("slabs") or []:
        slab_by_st[sl["storey_id"]] = max(slab_by_st.get(sl["storey_id"], 0.0), float(sl.get("thickness_mm") or 120.0))
    for idx_s, s_id_cur in enumerate(occ_ids_el[:-1]):
        slab_above_thick[s_id_cur] = slab_by_st.get(occ_ids_el[idx_s + 1], 120.0)

    cove_bottom_by_space = {}
    for ie in spec.get("interior_elements") or []:
        if ie.get("kind") == "ceiling_cove" and ie.get("space_id") and ie.get("bbox_min_mm"):
            cove_bottom_by_space[ie["space_id"]] = float(ie["bbox_min_mm"][2])

    # 2. Per-Storey Distribution Board (DB), Devices (Lights, Switches, Outlets, AC, Steamer) & Ceiling Conduits
    for st in non_roof:
        sid = st["id"]
        z_fl = float(st["elevation_mm"])
        h_st = float(st.get("height_mm", 3400))
        max_bh = max([float(b["size_mm"][1]) for b in (beams_by_storey.get(sid) or [])] + [350.0])
        # Electrical conduit plenum sits strictly BELOW deepest beam soffit even with 32mm upward conduit extrusion!
        z_elec = z_fl + h_st - max_bh - 50.0
        z_screed = z_fl + 18.0
        blocked = _column_obstacle_cells(spec, sid, clearance_mm=70)
        preferred = _concealed_routing_preferred_cells(spec, sid)

        db_id = f"DB-{sid}"
        db_xy = (elec_riser_xy[0], elec_riser_xy[1])
        db_face = panel_face_xy
        db_wall_norm = panel_wall_normal
        st_dry_sps = [
            sp for sp in (spaces_by_storey.get(sid) or [])
            if sp.get("rect_mm")
            and str(sp.get("kind") or "").lower() not in ("wc", "bathroom", "void", "courtyard", "balcony", "terrace")
        ]
        if st_dry_sps:
            st_dry_sps.sort(
                key=lambda sp: (
                    0 if any(k in str(sp.get("kind") or "").lower() for k in ("stair", "hall", "corridor")) else 1,
                    math.hypot(
                        (float(sp["rect_mm"][0]) + 0.5 * float(sp["rect_mm"][2])) - elec_riser_xy[0],
                        (float(sp["rect_mm"][1]) + 0.5 * float(sp["rect_mm"][3])) - elec_riser_xy[1],
                    ),
                )
            )
            sp_db_s = st_dry_sps[0]
            r_dbs = sp_db_s["rect_mm"]
            per_dbs = 2.0 * (float(r_dbs[2]) + float(r_dbs[3]))
            blk_dbs = _wall_opening_spans_for_room(spec, sid, r_dbs, margin_mm=320.0)
            t_dbs = _nudge_perimeter_point(per_dbs, _nearest_wall_t(r_dbs, elec_riser_xy[0], elec_riser_xy[1]), blk_dbs)
            m_dbs = _perimeter_wall_mount(r_dbs, t_dbs, face_inset_mm=72.0, chase_inset_mm=20.0, corner_pad_mm=320.0)
            db_xy = (int(round(m_dbs["chase_xy"][0])), int(round(m_dbs["chase_xy"][1])))
            db_face = m_dbs["face_xy"]
            db_wall_norm = m_dbs["wall_normal"]

        db_pos = [round(float(db_face[0]), 1), round(float(db_face[1]), 1), z_fl + 1600.0]
        panels.append({
            "id": db_id,
            "storey_id": sid,
            "name": f"Tủ Điện Phân Phối Tầng {sid} (MCB + RCBO 30mA)",
            "breaker": "MCB 2P-40A + RCBO 30mA",
            "feeder_cable": "Cu/XLPE 2x6 + E4 mm²" if sid != "F1" else "Cu/XLPE 4x10 + E6 mm²",
            "work_code": "ELEC_PANEL_MSB_DB_SET",
            "pos_mm": db_pos,
            "wall_normal": db_wall_norm,
            "install_mode": "RECESSED_IN_WALL",
            "status": "VERIFIED",
            "ifc_guid": deterministic_ifc_guid(pid, f"ELPNL:{db_id}"),
        })
        # Tie horizontal branch from vertical riser shaft into storey DB chase + vertical concealed wall drop
        if math.hypot(db_xy[0] - elec_riser_xy[0], db_xy[1] - elec_riser_xy[1]) >= 25.0:
            fdr_pts = _exact_ortho_2d_path(elec_riser_xy, db_xy, blocked, max_gx, max_gy, preferred=preferred)
            for i_f in range(len(fdr_pts) - 1):
                _add_run(
                    sid, "FEEDER_DB", "ELEC_FEEDER_3P_CABLE_M", "Cu/XLPE 2x6+E4mm²", 32,
                    [fdr_pts[i_f][0], fdr_pts[i_f][1], z_elec],
                    [fdr_pts[i_f + 1][0], fdr_pts[i_f + 1][1], z_elec],
                    install_mode="CONCEALED_ABOVE_CEILING",
                )
        _add_run(
            sid, "FEEDER_DB", "ELEC_FEEDER_3P_CABLE_M", "Cu/XLPE 2x6+E4mm²", 32,
            [db_xy[0], db_xy[1], z_elec], [db_xy[0], db_xy[1], z_fl + 1600.0],
            install_mode="CONCEALED_IN_WALL",
        )

        ceiling_light_pts: list[tuple[float, float, float, str]] = []
        switch_drops: list[tuple[float, float, float, str]] = []
        low_socket_pts: list[tuple[float, float, float]] = []
        high_power_pts: list[tuple[float, float, float]] = []
        heavy_pts: list[tuple[float, float, float]] = []
        switch_grp_seq = 0
        balcony_lights_pending = []
        last_indoor_switch = None
        st_light_w = 0
        st_light_indoor_w = 0
        st_light_ext_w = 0
        st_socket_w = 0
        st_socket_gen_w = 0
        st_socket_wc_w = 0
        st_laundry_w = 0
        st_hvac_w = 0
        st_ac_units: list[dict[str, Any]] = []
        st_kitchen_w = 0

        for sp in spaces_by_storey.get(sid, []):
            k = sp.get("kind", "")
            if k in ("void", "courtyard"):
                continue
            rx, ry, rw, rd = [float(v) for v in sp["rect_mm"]]
            cx, cy = rx + 0.5 * rw, ry + 0.5 * rd
            area_m2 = (rw * rd) * 1e-6

            # 2a-2c. Loads designed per space from the MEP rule library (lux, W/m², socket density, luminaire & AC
            # catalogue) — generic for every typology; see mep_loads.py / mep_design_loads_vn.json.
            ds = _mep.design_space(sp, spec, mep_rules)
            sp_use = ds["use"]
            lum = mep_rules["luminaires"][ds["lighting"]["luminaire"]]
            lpts = _mep.grid_points(sp["rect_mm"], ds["lighting"]["count"])
            z_lum = (
                (z_fl + h_st - slab_above_thick.get(sid, 120.0) - 90.0)
                if k in ("balcony", "terrace")
                else min(z_fl + h_st - max(slab_above_thick.get(sid, 120.0) + 60.0, 295.0), cove_bottom_by_space.get(sp["id"], z_fl + h_st - 295.0) - 45.0)
            )
            for lx, ly in lpts:
                if k in ("balcony", "terrace"):
                    grp_id = -1
                else:
                    if lpts.index((lx, ly)) == 0:
                        switch_grp_seq += 1
                    grp_id = switch_grp_seq
                d_l = _add_dev(
                    sid, sp["id"], lum.get("device_kind", "LED_DOWNLIGHT"), lum["work_code"],
                    lum.get("label_vi", ds["lighting"]["luminaire"]),
                    [lx, ly, z_lum], int(lum["watt"]),
                    switch_group=grp_id,
                )
                d_l["luminaire_type"] = ds["lighting"]["luminaire"]
                if lum.get("symbol"):
                    d_l["symbol"] = lum["symbol"]
                if k in ("balcony", "terrace"):
                    balcony_lights_pending.append(d_l)
                ceiling_light_pts.append((float(lx), float(ly), float(d_l["pos_mm"][2]), str(sp["id"])))
                st_light_w += int(lum["watt"])
                if k in ("balcony", "terrace", "courtyard"):
                    st_light_ext_w += int(lum["watt"])
                else:
                    st_light_indoor_w += int(lum["watt"])

            blocked_per = _wall_opening_spans_for_room(spec, sid, sp["rect_mm"])
            per = 2.0 * (rw + rd)

            # Wall Switch near room entry: flush on inner wall face with concealed wall-chase drop (never floating off wall)
            if k not in ("balcony", "terrace"):
                sw_pref_x = rx + 250.0 if cx > W_mm * 0.5 else rx + rw - 250.0
                sw_t_approx = (rw + rd + (rx + rw - sw_pref_x)) if ry < 6800 else (sw_pref_x - rx)
                sw_t = _nudge_perimeter_point(per, sw_t_approx, blocked_per)
                sw_mnt = _perimeter_wall_mount(sp["rect_mm"], sw_t, face_inset_mm=15.0, chase_inset_mm=16.0)
                sw_x, sw_y = sw_mnt["face_xy"]
                sw_cx, sw_cy = sw_mnt["chase_xy"]
                sw_grp = switch_grp_seq if lpts else (switch_grp_seq + 1)
                sw_dev = _add_dev(
                    sid, sp["id"], "SWITCH", "ELEC_OUTLET_SWITCH_SET", f"Công tắc {sp['id']}",
                    [sw_x, sw_y, z_fl + 1250.0], 0,
                    controls_groups=[sw_grp] if lpts else [],
                    mounting_height_mm=1250,
                    wall_normal=sw_mnt["wall_normal"],
                    chase_xy_mm=[sw_cx, sw_cy],
                    install_mode="FLUSH_IN_WALL",
                )
                last_indoor_switch = sw_dev
                switch_drops.append((sw_cx, sw_cy, z_fl + 1250.0, str(sp["id"])))

            # 2b. Socket outlets: flush on clear room perimeter walls avoiding doors, windows & RC columns
            btype_lc = str(spec.get("typology_id") or spec.get("building_type") or "").lower()
            outlet_z = z_fl + (1500.0 if btype_lc == "kindergarten" else 400.0)
            if sp_use == "wc" or k == "laundry":
                t_ip = _nudge_perimeter_point(per, 2.0 * rw + 1.5 * rd, blocked_per)
                ip_mnt = _perimeter_wall_mount(sp["rect_mm"], t_ip, face_inset_mm=15.0, chase_inset_mm=16.0, corner_pad_mm=200.0)
                ox, oy = ip_mnt["face_xy"]
                ocx, ocy = ip_mnt["chase_xy"]
                oz = z_fl + 1150.0
                _add_dev(
                    sid, sp["id"], "OUTLET_IP44", "ELEC_OUTLET_SWITCH_SET", "Ổ cắm chống nước IP44",
                    [ox, oy, oz], 300,
                    mounting_height_mm=1150,
                    wall_normal=ip_mnt["wall_normal"],
                    chase_xy_mm=[ocx, ocy],
                    install_mode="FLUSH_IN_WALL",
                )
                high_power_pts.append((ocx, ocy, oz))
                st_socket_w += 300
                if sp_use == "wc":
                    wh_oz = z_fl + 2200.0
                    # Match nearby WC electric water heater wall if present, else opposite clear WC wall (never mid-air!)
                    wh_match = next(
                        (
                            eq for eq in (spec.get("mep_equipment") or [])
                            if eq.get("kind") == "WATER_HEATER_WC"
                            and eq.get("storey_id") == sid
                            and rx - 150.0 <= float((eq.get("pos_mm") or [0, 0])[0]) <= rx + rw + 150.0
                            and ry - 150.0 <= float((eq.get("pos_mm") or [0, 0])[1]) <= ry + rd + 150.0
                        ),
                        None,
                    )
                    if wh_match and wh_match.get("pos_mm"):
                        t_wh0 = _nearest_wall_t(sp["rect_mm"], float(wh_match["pos_mm"][0]) + 280.0, float(wh_match["pos_mm"][1]))
                    else:
                        t_wh0 = rw * 0.45
                    t_wh = _nudge_perimeter_point(per, t_wh0, blocked_per)
                    wh_mnt = _perimeter_wall_mount(sp["rect_mm"], t_wh, face_inset_mm=18.0, chase_inset_mm=16.0, corner_pad_mm=220.0)
                    wh_x, wh_y = wh_mnt["face_xy"]
                    wh_cx, wh_cy = wh_mnt["chase_xy"]
                    _add_dev(
                        sid, sp["id"], "WATER_HEATER_WC", "ELEC_OUTLET_SWITCH_SET",
                        "Cấp nguồn Bình nóng lạnh 2.5kW (RCBO 30mA)", [wh_x, wh_y, wh_oz], 2500,
                        mounting_height_mm=2200,
                        wall_normal=wh_mnt["wall_normal"],
                        chase_xy_mm=[wh_cx, wh_cy],
                        install_mode="FLUSH_IN_WALL",
                    )
                    high_power_pts.append((wh_cx, wh_cy, wh_oz))
                    st_socket_wc_w += 2800
                    st_socket_w += 2500
                else:
                    st_laundry_w += 2000
                    st_socket_w += 2000
            elif ds["sockets"] > 0:
                n_out = max(2, ds["sockets"])
                for oi in range(n_out):
                    t = _nudge_perimeter_point(per, (oi + 0.5) * per / n_out, blocked_per)
                    out_mnt = _perimeter_wall_mount(sp["rect_mm"], t, face_inset_mm=15.0, chase_inset_mm=16.0)
                    ox, oy = out_mnt["face_xy"]
                    ocx, ocy = out_mnt["chase_xy"]
                    _add_dev(
                        sid, sp["id"], "OUTLET_16A", "ELEC_OUTLET_SWITCH_SET",
                        "Ổ cắm đôi 16A an toàn trẻ em (1.5m)" if btype_lc == "kindergarten" else "Ổ cắm đôi 16A",
                        [ox, oy, outlet_z], 350,
                        mounting_height_mm=int(round(outlet_z - z_fl)),
                        wall_normal=out_mnt["wall_normal"],
                        chase_xy_mm=[ocx, ocy],
                        install_mode="FLUSH_IN_WALL",
                    )
                    if outlet_z <= z_fl + 680.0:
                        low_socket_pts.append((ocx, ocy, outlet_z))
                    else:
                        high_power_pts.append((ocx, ocy, outlet_z))
                    st_socket_w += 350
                    st_socket_gen_w += 350

            # 2c. Air conditioning sized from the cooling load; WC exhaust fan
            units = [] if hvac_disabled else ds["cooling"]["units"]
            if units:
                fam = ds["cooling"]["family"]
                if fam == "cassette":
                    upts_info = [
                        {"face_xy": pt, "chase_xy": pt, "wall_normal": [0.0, 0.0]}
                        for pt in _mep.grid_points(sp["rect_mm"], len(units), inset_frac=0.25)
                    ]
                    zc = z_fl + h_st - 300.0
                else:
                    upts_info = []
                    ac_blk = _wall_opening_spans_for_room(spec, sid, sp["rect_mm"], margin_mm=480.0)
                    for ui in range(len(units)):
                        t_ac = _nudge_perimeter_point(per, rw + (ui + 0.5) * rd / len(units), ac_blk or blocked_per)
                        ac_mnt = _perimeter_wall_mount(
                            sp["rect_mm"], t_ac, face_inset_mm=118.0, chase_inset_mm=18.0, corner_pad_mm=540.0
                        )
                        upts_info.append(ac_mnt)
                    zc = z_fl + h_st - 450.0
                for ac_m, u in zip(upts_info, units):
                    ux_, uy_ = ac_m["face_xy"]
                    ac_cx, ac_cy = ac_m["chase_xy"]
                    ac_w = int(round(u["kw"] * 1000.0 / float(mep_rules["cooling_calc"]["cop"])))
                    d_ac = _add_dev(
                        sid, sp["id"], "AC_INVERTER", u["work_code"],
                        f"ĐH {'âm trần cassette' if fam == 'cassette' else 'treo tường'} Inverter {u['btu'] // 1000}kBTU",
                        [ux_, uy_, zc], ac_w,
                        btu=int(u["btu"]),
                        mounting_height_mm=int(round(zc - z_fl)),
                        wall_normal=ac_m["wall_normal"],
                        chase_xy_mm=[ac_cx, ac_cy],
                        install_mode="RECESSED_CEILING" if fam == "cassette" else "WALL_MOUNTED",
                    )
                    d_ac["capacity_kw"] = u["kw"]
                    d_ac["unit_type"] = fam
                    high_power_pts.append((float(ac_cx), float(ac_cy), zc))
                    st_hvac_w += ac_w
                    st_ac_units.append({"space_name": sp.get("name", sp["id"]), "watt": ac_w, "btu": u["btu"]})
            if sp_use == "wc":
                ef = mep_rules["exhaust_fan"]
                z_ef = z_fl + h_st - max(slab_above_thick.get(sid, 120.0), 150.0) - 105.0
                ef_pos = [rx + 350.0, ry + 350.0, z_ef]
                _add_dev(
                    sid, sp["id"], "EXHAUST_FAN", ef["work_code"], ef.get("label_vi", "Quạt hút WC"),
                    ef_pos, int(ef["watt"]), install_mode="RECESSED_CEILING",
                )
                ceiling_light_pts.append((float(ef_pos[0]), float(ef_pos[1]), float(ef_pos[2]), str(sp["id"])))
                st_hvac_w += int(ef["watt"])

        # Assign balcony/terrace lights to a dedicated switch group on the nearest indoor switch
        if balcony_lights_pending:
            switch_grp_seq += 1
            for bl_d in balcony_lights_pending:
                bl_d["switch_group"] = switch_grp_seq
            if last_indoor_switch is not None:
                cgs = list(last_indoor_switch.get("controls_groups") or [])
                if switch_grp_seq not in cgs:
                    cgs.append(switch_grp_seq)
                last_indoor_switch["controls_groups"] = cgs

        # 2d. Dedicated Heavy Kitchen / Counter Power Circuits projected flush onto host kitchen wall (never floating over stove!)
        sp_map_sid = {sp["id"]: sp for sp in (spaces_by_storey.get(sid) or []) if sp.get("rect_mm")}
        for fx in fixtures_by_storey.get(sid, []):
            sku_d = cat.get(fx["sku"], {})
            px, py, pz = [float(v) for v in fx["pos_mm"]]
            host_k_sp = sp_map_sid.get(fx.get("space_id") or "")
            if host_k_sp is None:
                for cand_sp in sp_map_sid.values():
                    crx, cry, crw, crd = [float(v) for v in cand_sp["rect_mm"]]
                    if crx - 200.0 <= px <= crx + crw + 200.0 and cry - 200.0 <= py <= cry + crd + 200.0:
                        host_k_sp = cand_sp
                        break
            if host_k_sp is not None:
                k_rect = host_k_sp["rect_mm"]
                k_per = 2.0 * (float(k_rect[2]) + float(k_rect[3]))
                k_blk = _wall_opening_spans_for_room(spec, sid, k_rect, margin_mm=240.0)
                k_t = _nudge_perimeter_point(k_per, _nearest_wall_t(k_rect, px, py), k_blk)
            else:
                k_rect, k_t = None, 0.0

            if "STEAMER" in fx["sku"] or sku_d.get("heavy_power_w"):
                pw_w = int(sku_d.get("heavy_power_w") or 6000)
                if k_rect is not None:
                    km = _perimeter_wall_mount(k_rect, k_t, face_inset_mm=80.0, chase_inset_mm=18.0, corner_pad_mm=260.0)
                    kx, ky = km["face_xy"]
                    kcx, kcy = km["chase_xy"]
                    knorm = km["wall_normal"]
                else:
                    kx, ky, kcx, kcy, knorm = px, py, px, py, [0.0, 1.0]
                _add_dev(
                    sid, fx.get("space_id", ""), "POWER_32A_STEAMER", "ELEC_OUTLET_SWITCH_SET",
                    f"Tủ cắt/Ổ công nghiệp 32A Thiết bị Bếp/Động lực ({pw_w/1000:.0f}kW)", [kx, ky, z_fl + 1200.0], pw_w,
                    mounting_height_mm=1200, wall_normal=knorm, chase_xy_mm=[kcx, kcy], install_mode="FLUSH_IN_WALL",
                )
                heavy_pts.append((float(kcx), float(kcy), z_fl + 1200.0))
                st_kitchen_w += pw_w
            elif "PANTRY" in fx["sku"] or "CABINET" in fx["sku"]:
                if k_rect is not None:
                    km = _perimeter_wall_mount(k_rect, k_t, face_inset_mm=16.0, chase_inset_mm=16.0, corner_pad_mm=240.0)
                    kx, ky = km["face_xy"]
                    kcx, kcy = km["chase_xy"]
                    knorm = km["wall_normal"]
                else:
                    kx, ky, kcx, kcy, knorm = px, py, px, py, [0.0, 1.0]
                _add_dev(
                    sid, fx.get("space_id", ""), "OUTLET_COUNTER_20A", "ELEC_OUTLET_SWITCH_SET",
                    "Ổ cắm quầy Bếp/Pantry 20A (RCBO 30mA)", [kx, ky, z_fl + 1100.0], 2200,
                    mounting_height_mm=1100, wall_normal=knorm, chase_xy_mm=[kcx, kcy], install_mode="FLUSH_IN_WALL",
                )
                high_power_pts.append((float(kcx), float(kcy), z_fl + 1100.0))
                st_kitchen_w += 2200

        # 2e. Route Concealed Ceiling Lighting Conduits (`PVC Ø20`) + Separate Wall-Chase Switch Drops!
        room_jbox_xy: dict[str, tuple[float, float]] = {}
        if ceiling_light_pts:
            balc_spaces = {sp["id"]: sp for sp in spaces_by_storey.get(sid, []) if sp.get("kind") == "balcony"}
            z_lintel = z_fl + h_st - slab_above_thick.get(sid, 120.0) - 30.0
            light_pts_sorted = sorted(ceiling_light_pts, key=lambda p: (p[1], p[0]))
            cur_xy = (float(db_xy[0]), float(db_xy[1]))
            for lx, ly, lz, lsp_id in light_pts_sorted:
                ext_sp = balc_spaces.get(lsp_id)
                if ext_sp and ext_sp.get("rect_mm"):
                    er = ext_sp["rect_mm"]
                    y_step = float(min(float(D_mm) - 250.0, float(er[1]) + float(er[3]) + 300.0))
                    pts_2d = _exact_ortho_2d_path(cur_xy, (lx, y_step), blocked, max_gx, max_gy, turn_penalty=4, preferred=preferred)
                    for i in range(len(pts_2d) - 1):
                        _add_run(
                            sid, "LIGHT", "ELEC_CONDUIT_WIRE_LIGHT_M", "PVC Ø20 + Cu/PVC 2x1.5mm²", 20,
                            [pts_2d[i][0], pts_2d[i][1], z_elec], [pts_2d[i + 1][0], pts_2d[i + 1][1], z_elec],
                            install_mode="CONCEALED_ABOVE_CEILING",
                        )
                    _add_run(
                        sid, "LIGHT", "ELEC_CONDUIT_WIRE_LIGHT_M", "PVC Ø20 + Cu/PVC 2x1.5mm²", 20,
                        [lx, y_step, z_elec], [lx, y_step, z_lintel], install_mode="CONCEALED_ABOVE_CEILING",
                    )
                    _add_run(
                        sid, "LIGHT", "ELEC_CONDUIT_WIRE_LIGHT_M", "PVC Ø20 + Cu/PVC 2x1.5mm²", 20,
                        [lx, y_step, z_lintel], [lx, ly, z_lintel], install_mode="CONCEALED_ABOVE_CEILING",
                    )
                    if abs(z_lintel - lz) > 60.0:
                        _add_run(
                            sid, "LIGHT", "ELEC_CONDUIT_WIRE_LIGHT_M", "PVC Ø20 + Cu/PVC 2x1.5mm²", 20,
                            [lx, ly, z_lintel], [lx, ly, lz], install_mode="CONCEALED_ABOVE_CEILING",
                        )
                    cur_xy = (lx, y_step)
                else:
                    pts_2d = _exact_ortho_2d_path(cur_xy, (lx, ly), blocked, max_gx, max_gy, turn_penalty=4, preferred=preferred)
                    for i in range(len(pts_2d) - 1):
                        _add_run(
                            sid, "LIGHT", "ELEC_CONDUIT_WIRE_LIGHT_M", "PVC Ø20 + Cu/PVC 2x1.5mm²", 20,
                            [pts_2d[i][0], pts_2d[i][1], z_elec], [pts_2d[i + 1][0], pts_2d[i + 1][1], z_elec],
                            install_mode="CONCEALED_ABOVE_CEILING",
                        )
                    if abs(z_elec - lz) > 60.0:
                        _add_run(
                            sid, "LIGHT", "ELEC_CONDUIT_WIRE_LIGHT_M", "PVC Ø20 + Cu/PVC 2x1.5mm²", 20,
                            [lx, ly, z_elec], [lx, ly, lz], install_mode="CONCEALED_ABOVE_CEILING",
                        )
                    room_jbox_xy.setdefault(lsp_id, (lx, ly))
                    cur_xy = (lx, ly)

        for sw_cx, sw_cy, sw_z, sw_sp_id in switch_drops:
            src_xy = room_jbox_xy.get(sw_sp_id) or (float(db_xy[0]), float(db_xy[1]))
            sw_pts = _exact_ortho_2d_path(src_xy, (sw_cx, sw_cy), blocked, max_gx, max_gy, turn_penalty=4, preferred=preferred)
            for i in range(len(sw_pts) - 1):
                _add_run(
                    sid, "LIGHT", "ELEC_CONDUIT_WIRE_LIGHT_M", "PVC Ø20 + Cu/PVC 2x1.5mm²", 20,
                    [sw_pts[i][0], sw_pts[i][1], z_elec], [sw_pts[i + 1][0], sw_pts[i + 1][1], z_elec],
                    install_mode="CONCEALED_ABOVE_CEILING",
                )
            _add_run(
                sid, "LIGHT", "ELEC_CONDUIT_WIRE_LIGHT_M", "PVC Ø20 + Cu/PVC 2x1.5mm²", 20,
                [sw_cx, sw_cy, z_elec], [sw_cx, sw_cy, sw_z],
                install_mode="CONCEALED_IN_WALL",
            )

        # 2f-1. Low Wall Sockets (`+400mm`): Concealed Floor-Screed Perimeter Conduit (`AM_SAN`) + 38cm Wall-Chase Riser (`AM_TUONG`)!
        if low_socket_pts:
            _add_run(
                sid, "POWER", "ELEC_CONDUIT_WIRE_POWER_M", "PVC Ø25 + Cu/PVC 2x2.5+E1.5mm²", 25,
                [db_xy[0], db_xy[1], z_fl + 1600.0], [db_xy[0], db_xy[1], z_screed],
                install_mode="CONCEALED_IN_WALL",
            )
            low_sorted = sorted(low_socket_pts, key=lambda p: (p[1], p[0]))
            cur_xy = (float(db_xy[0]), float(db_xy[1]))
            for ox, oy, oz in low_sorted:
                pts_2d = _exact_ortho_2d_path(cur_xy, (ox, oy), blocked, max_gx, max_gy, turn_penalty=5, preferred=preferred)
                for i in range(len(pts_2d) - 1):
                    _add_run(
                        sid, "POWER", "ELEC_CONDUIT_WIRE_POWER_M", "PVC Ø25 + Cu/PVC 2x2.5+E1.5mm²", 25,
                        [pts_2d[i][0], pts_2d[i][1], z_screed], [pts_2d[i + 1][0], pts_2d[i + 1][1], z_screed],
                        install_mode="CONCEALED_IN_FLOOR",
                    )
                _add_run(
                    sid, "POWER", "ELEC_CONDUIT_WIRE_POWER_M", "PVC Ø25 + Cu/PVC 2x2.5+E1.5mm²", 25,
                    [ox, oy, z_screed], [ox, oy, oz],
                    install_mode="CONCEALED_IN_WALL",
                )
                cur_xy = (ox, oy)

        # 2f-2. High Wall Loads (`AC_INVERTER`, `WATER_HEATER_WC`, `OUTLET_IP44`, `OUTLET_COUNTER_20A`): Ceiling Plenum + Wall-Chase Drop!
        if high_power_pts:
            high_sorted = sorted(high_power_pts, key=lambda p: (p[1], p[0]))
            cur_xy = (float(db_xy[0]), float(db_xy[1]))
            for ox, oy, oz in high_sorted:
                pts_2d = _exact_ortho_2d_path(cur_xy, (ox, oy), blocked, max_gx, max_gy, turn_penalty=4, preferred=preferred)
                for i in range(len(pts_2d) - 1):
                    _add_run(
                        sid, "POWER", "ELEC_CONDUIT_WIRE_POWER_M", "PVC Ø25 + Cu/PVC 2x2.5+E1.5mm²", 25,
                        [pts_2d[i][0], pts_2d[i][1], z_elec - 15.0], [pts_2d[i + 1][0], pts_2d[i + 1][1], z_elec - 15.0],
                        install_mode="CONCEALED_ABOVE_CEILING",
                    )
                _add_run(
                    sid, "POWER", "ELEC_CONDUIT_WIRE_POWER_M", "PVC Ø25 + Cu/PVC 2x2.5+E1.5mm²", 25,
                    [ox, oy, z_elec - 15.0], [ox, oy, oz],
                    install_mode="CONCEALED_IN_WALL",
                )
                cur_xy = (ox, oy)

        # 2g. Dedicated Heavy Steamer Feeders (`Cu/XLPE 3x6+E4`) in Ceiling Plenum + Wall-Chase Drop
        for hx, hy, hz in heavy_pts:
            pts_2d = _exact_ortho_2d_path((float(db_xy[0]), float(db_xy[1])), (hx, hy), blocked, max_gx, max_gy, turn_penalty=5, preferred=preferred)
            for i in range(len(pts_2d) - 1):
                _add_run(
                    sid, "KITCHEN_3P", "ELEC_FEEDER_3P_CABLE_M", "Cu/XLPE 3x6+E4mm² (Bếp hơi)", 32,
                    [pts_2d[i][0], pts_2d[i][1], z_elec + 15.0], [pts_2d[i + 1][0], pts_2d[i + 1][1], z_elec + 15.0],
                    install_mode="CONCEALED_ABOVE_CEILING",
                )
            _add_run(
                sid, "KITCHEN_3P", "ELEC_FEEDER_3P_CABLE_M", "Cu/XLPE 3x6+E4mm² (Bếp hơi)", 32,
                [hx, hy, z_elec + 15.0], [hx, hy, hz],
                install_mode="CONCEALED_IN_WALL",
            )

        p_inst_kw = round((st_light_w + st_socket_w + st_hvac_w + st_kitchen_w) / 1000.0, 2)
        ed = mep_rules["electrical_distribution"]
        kd = float(ed["demand_factor_floor_kitchen"] if st_kitchen_w > float(ed["kitchen_heavy_threshold_w"]) else ed["demand_factor_floor"])
        p_calc_kw = round(p_inst_kw * kd, 2)
        fd = _mep.size_feeder(p_calc_kw, mep_rules)
        i_calc_a = round((p_calc_kw * 1000.0) / (float(ed["voltage_1p_v"]) * float(ed["cos_phi"])), 1)
        panels[[pp["id"] for pp in panels].index(db_id)].update({"breaker": fd["breaker"] + " + RCBO 30mA (mạch ổ cắm)", "feeder_cable": fd["cable"], "phases": fd["phases"]})

        # Compute per-circuit branch sizing + voltage-drop verification (TCVN 9206 / IEC 60364)
        v_1p = float(ed["voltage_1p_v"])
        cos_phi = float(ed["cos_phi"])
        # Estimate realistic max branch run length per floor (half-perimeter + riser drop)
        max_branch_m = max(12.0, min(42.0, round((W_mm + D_mm) / 1000.0 * 0.95, 1)))

        def _vd_pct(pw_w: float, len_m: float, sec_mm2: float) -> float:
            i_b = max(0.2, pw_w / (v_1p * cos_phi))
            return round((2.0 * 0.0185 * len_m * i_b) / (max(1.0, sec_mm2) * v_1p) * 100.0, 2)

        def _pick_branch_cable(pw_w: float, base_sec: float, limit_pct: float, is_xlpe: bool = False) -> tuple[float, float, str]:
            for sec in (1.5, 2.5, 4.0, 6.0, 10.0):
                if sec < base_sec:
                    continue
                vd = _vd_pct(pw_w, max_branch_m, sec)
                if vd <= limit_pct or sec == 10.0:
                    pe = "1.5" if sec <= 2.5 else ("2.5" if sec <= 4.0 else "4")
                    ins = "Cu/XLPE" if is_xlpe else "Cu/PVC"
                    return sec, vd, f"{ins} 2×{sec:g}+E{pe}mm²"
            return base_sec, _vd_pct(pw_w, max_branch_m, base_sec), f"Cu/PVC 2×{base_sec:g}mm²"

        circuits = []
        if st_light_indoor_w > 0 or st_light_w > 0:
            w_l1 = st_light_indoor_w or st_light_w
            i_l = round(w_l1 / (v_1p * cos_phi), 1)
            l_brk = "MCB 1P-10A 6kA" if i_l <= 8.0 else "MCB 1P-16A 6kA"
            _, l_vd, l_cab = _pick_branch_cable(w_l1, 1.5, 2.8)
            circuits.append({
                "circuit_id": f"{sid}-L1",
                "purpose": "Chiếu sáng trong nhà & Quạt hút",
                "power_w": int(w_l1),
                "i_calc_a": i_l,
                "breaker": l_brk,
                "cable": l_cab,
                "conduit": "PVC Ø20",
                "rcbo_30ma": False,
                "length_m": max_branch_m,
                "voltage_drop_pct": l_vd,
            })
        if st_light_ext_w > 0:
            i_l2 = round(st_light_ext_w / (v_1p * cos_phi), 1)
            _, l2_vd, l2_cab = _pick_branch_cable(st_light_ext_w, 1.5, 2.8)
            circuits.append({
                "circuit_id": f"{sid}-L2",
                "purpose": "Chiếu sáng ban công / mặt tiền (+Timer)",
                "power_w": int(st_light_ext_w),
                "i_calc_a": i_l2,
                "breaker": "RCBO 2P-10A 30mA",
                "cable": l2_cab,
                "conduit": "PVC Ø20",
                "rcbo_30ma": True,
                "length_m": max_branch_m,
                "voltage_drop_pct": l2_vd,
            })
        if st_socket_gen_w > 0 or (st_socket_w > 0 and st_socket_wc_w == 0):
            w_s1 = st_socket_gen_w or st_socket_w
            i_s = round((w_s1 * 0.65) / (v_1p * cos_phi), 1)
            s_brk = "RCBO 2P-16A 30mA" if i_s <= 13.0 else "RCBO 2P-20A 30mA"
            _, s_vd, s_cab = _pick_branch_cable(w_s1 * 0.65, 2.5, 4.5)
            circuits.append({
                "circuit_id": f"{sid}-S1",
                "purpose": "Ổ cắm chung 16A (K.Khách / P.Ngủ)",
                "power_w": int(w_s1),
                "i_calc_a": i_s,
                "breaker": s_brk,
                "cable": s_cab,
                "conduit": "PVC Ø25",
                "rcbo_30ma": True,
                "length_m": max_branch_m,
                "voltage_drop_pct": s_vd,
            })
        if st_socket_wc_w > 0:
            i_wc = round((st_socket_wc_w * 0.85) / (v_1p * cos_phi), 1)
            wc_brk = "RCBO 2P-16A 30mA" if i_wc <= 13.5 else "RCBO 2P-20A 30mA"
            _, wc_vd, wc_cab = _pick_branch_cable(st_socket_wc_w * 0.85, 2.5, 4.0)
            circuits.append({
                "circuit_id": f"{sid}-WC",
                "purpose": "Bình nóng lạnh & Ổ cắm IP44 WC",
                "power_w": int(st_socket_wc_w),
                "i_calc_a": i_wc,
                "breaker": wc_brk,
                "cable": wc_cab,
                "conduit": "PVC Ø25",
                "rcbo_30ma": True,
                "length_m": max_branch_m,
                "voltage_drop_pct": wc_vd,
            })
        for ac_i, ac_u in enumerate(st_ac_units, start=1):
            w_u = int(ac_u["watt"])
            i_u = round(w_u / (v_1p * cos_phi), 1)
            u_brk = "MCB 1P-16A 6kA" if i_u <= 13.0 else ("MCB 1P-20A 6kA" if i_u <= 17.0 else "MCB 1P-25A 6kA")
            _, u_vd, u_cab = _pick_branch_cable(w_u, 2.5 if i_u <= 17.0 else 4.0, 4.0, is_xlpe=True)
            circuits.append({
                "circuit_id": f"{sid}-AC{ac_i}",
                "purpose": f"ĐH {ac_u['btu'] // 1000}kBTU ({ac_u['space_name']})",
                "power_w": w_u,
                "i_calc_a": i_u,
                "breaker": u_brk,
                "cable": u_cab,
                "conduit": "PVC Ø25",
                "rcbo_30ma": False,
                "length_m": max_branch_m,
                "voltage_drop_pct": u_vd,
            })
        if st_kitchen_w > 0:
            i_k = round(st_kitchen_w / (v_1p * cos_phi), 1)
            k_brk = "RCBO 2P-20A 30mA" if i_k <= 17.0 else ("RCBO 2P-32A 30mA" if i_k <= 28.0 else "RCBO 2P-40A 30mA")
            _, k_vd, k_cab = _pick_branch_cable(st_kitchen_w, 4.0 if st_kitchen_w < 5000 else 6.0, 4.0, is_xlpe=True)
            circuits.append({
                "circuit_id": f"{sid}-K1",
                "purpose": "Bếp từ / Thiết bị bếp động lực",
                "power_w": int(st_kitchen_w),
                "i_calc_a": i_k,
                "breaker": k_brk,
                "cable": k_cab,
                "conduit": "PVC Ø32",
                "rcbo_30ma": True,
                "length_m": max_branch_m,
                "voltage_drop_pct": k_vd,
            })
        if st_laundry_w > 0:
            i_wm = round(st_laundry_w / (v_1p * cos_phi), 1)
            _, wm_vd, wm_cab = _pick_branch_cable(st_laundry_w, 2.5, 4.0)
            circuits.append({
                "circuit_id": f"{sid}-WM",
                "purpose": "Máy giặt / Sấy khu giặt phơi",
                "power_w": int(st_laundry_w),
                "i_calc_a": i_wm,
                "breaker": "RCBO 2P-16A 30mA",
                "cable": wm_cab,
                "conduit": "PVC Ø25",
                "rcbo_30ma": True,
                "length_m": max_branch_m,
                "voltage_drop_pct": wm_vd,
            })
        circuits.append({
            "circuit_id": f"{sid}-RSV",
            "purpose": "Lộ dự phòng (Spare)",
            "power_w": 0,
            "i_calc_a": 0.0,
            "breaker": "RCBO 2P-16A 30mA",
            "cable": "Dự phòng ống chờ Ø25",
            "conduit": "PVC Ø25",
            "rcbo_30ma": True,
            "length_m": 0.0,
            "voltage_drop_pct": 0.0,
        })

        panel_loads.append({
            "panel_id": db_id,
            "storey_id": sid,
            "lighting_kw": round(st_light_w / 1000.0, 2),
            "socket_kw": round(st_socket_w / 1000.0, 2),
            "hvac_kw": round(st_hvac_w / 1000.0, 2),
            "kitchen_kw": round(st_kitchen_w / 1000.0, 2),
            "p_installed_kw": p_inst_kw,
            "demand_factor_kd": kd,
            "p_calc_kw": p_calc_kw,
            "i_calc_1p_a": i_calc_a,
            "phases": fd["phases"],
            "i_design_a": fd["i_calc_a"],
            "main_breaker": fd["breaker"],
            "feeder_cable": fd["cable"],
            "icu_ka": 6,
            "circuits": circuits,
        })

    ed = mep_rules["electrical_distribution"]
    tot_inst_kw = round(sum(p["p_installed_kw"] for p in panel_loads) + float(ed["building_fixed_loads_kw"]), 2)
    tot_kd = float(ed["demand_factor_building"])
    tot_calc_kw = round(tot_inst_kw * tot_kd, 2)

    raw_phases = mep_ov.get("elec_phases") or spec.get("elec_phases")
    has_elev = bool(spec.get("elevators")) or any(
        str(e.get("kind") or "").lower() in ("elevator", "lift") for e in (spec.get("interior_elements") or [])
    )
    if raw_phases in (1, "1", "1P", "1p"):
        cos_ed = float(ed["cos_phi"])
        i1_calc = round(tot_calc_kw * 1000.0 / (float(ed["voltage_1p_v"]) * cos_ed), 1)
        need_1p = i1_calc * float(ed["design_margin"])
        rat_1p = next((r for r in ed["breaker_ratings_a"] if r >= need_1p), ed["breaker_ratings_a"][-1])
        btype_1p = next(t for lim, t in ed["breaker_type_by_max_a"] if rat_1p <= lim)
        amp_1p = sorted(((float(k), float(v)) for k, v in ed["cable_cu_xlpe_ampacity_a"].items()))
        sec_1p = next((s for s, a in amp_1p if a >= rat_1p), amp_1p[-1][0])
        std_1p = [s_ for s_, _a in amp_1p]
        pe_1p = f"{next((s_ for s_ in std_1p if s_ >= sec_1p / 2.0), sec_1p):g}" if sec_1p > 16 else f"{sec_1p:g}"
        msb = {
            "phases": 1,
            "i_calc_a": i1_calc,
            "breaker_a": rat_1p,
            "breaker": f"{btype_1p} 2P-{rat_1p}A",
            "cable": f"Cu/XLPE 2x{sec_1p:g}+E{pe_1p} mm²",
            "parallel_runs": 1,
        }
    elif raw_phases in (3, "3", "3P", "3p"):
        msb = _mep.size_feeder(tot_calc_kw, mep_rules, force_3p=True)
    else:
        auto_force_3p = (len(non_roof) > 1) or bool(spec.get("mixed_use")) or has_elev
        msb = _mep.size_feeder(tot_calc_kw, mep_rules, force_3p=auto_force_3p)

    supply_phases = int(msb["phases"])
    tot_i_3p_a = msb["i_calc_a"]

    # Explicit separation of Conduit meters vs Single-Core Conductor Wire meters (`AI-House-BIM` Section 05)
    cond_d20_m = round(sum(r["length_mm"] for r in runs if r["circuit_type"] == "LIGHT") / 1000.0, 2)
    cond_d25_m = round(sum(r["length_mm"] for r in runs if r["circuit_type"] == "POWER") / 1000.0, 2)
    trunk_3p_m = round(sum(r["length_mm"] for r in runs if r["circuit_type"] not in ("LIGHT", "POWER")) / 1000.0, 2)
    wire_1p5_m = round(sum(r["wire_length_mm"] for r in runs if r["circuit_type"] == "LIGHT") / 1000.0, 2)
    wire_2p5_m = round(sum(r["wire_length_mm"] for r in runs if r["circuit_type"] == "POWER") / 1000.0, 2)
    wire_6_10_m = round(sum(r["wire_length_mm"] for r in runs if r["circuit_type"] not in ("LIGHT", "POWER")) / 1000.0, 2)

    # MSB main breaker & incoming feeder from the rule tables
    msb_brk = msb["breaker"] + " + Chống sét SPD Type 2"
    inc_fdr = msb["cable"] + " từ trạm/công tơ Điện lực"
    msb_name = (
        f"Tủ Điện Tổng MSB (1P 220V - {msb['breaker_a']}A + SPD)"
        if supply_phases == 1
        else f"Tủ Điện Tổng MSB (3P 380/220V - {msb['breaker_a']}A + SPD)"
    )
    for pp in panels:
        if pp["id"] == "MSB-MAIN":
            pp.update({"name": msb_name, "breaker": msb_brk, "feeder_cable": msb["cable"]})

    wsys = spec.get("mep_water_system") or {}
    trf_w = int(((wsys.get("transfer_pump") or {}).get("specs") or {}).get("power_w") or (370 if len(non_roof) <= 2 else 750))
    bst_w = int(((wsys.get("booster_pump") or {}).get("specs") or {}).get("power_w") or 250)
    sol_kw = float(((wsys.get("solar_heater") or {}).get("specs") or {}).get("backup_kw") or 1.5)
    pump_total_kw = round((trf_w + bst_w + 450) / 1000.0 + sol_kw, 2)
    roof_pump_panel = {
        "panel_id": "DB-PUMP/ROOF",
        "storey_id": top_st["id"],
        "feeder_cable": "Cu/XLPE 2×4+E2.5mm²",
        "main_breaker": "RCBO 2P-25A 30mA",
        "p_installed_kw": pump_total_kw,
        "demand_factor_kd": 0.85,
        "p_calc_kw": round(pump_total_kw * 0.85, 2),
        "i_calc_1p_a": round(pump_total_kw * 0.85 * 1000.0 / (220.0 * 0.9), 1),
        "loads": [f"Bơm đẩy {trf_w}W + phao 24V", f"Bơm tăng áp {bst_w}W", f"Hỗ trợ NLMT {sol_kw:.1f}kW"],
        "circuits": [
            {"circuit_id": "RF-P1", "purpose": f"Bơm đẩy bể ngầm ({trf_w}W) + Phao 24V", "power_w": trf_w, "i_calc_a": round(trf_w / 198.0, 1), "breaker": "RCBO 2P-16A 30mA", "cable": "Cu/XLPE 2×2.5+E1.5mm²", "rcbo_30ma": True, "length_m": 24.0, "voltage_drop_pct": 0.95},
            {"circuit_id": "RF-P2", "purpose": f"Bơm tăng áp biến tần mái ({bst_w}W)", "power_w": bst_w, "i_calc_a": round(bst_w / 198.0, 1), "breaker": "RCBO 2P-16A 30mA", "cable": "Cu/XLPE 2×2.5+E1.5mm²", "rcbo_30ma": True, "length_m": 22.0, "voltage_drop_pct": 0.48},
            {"circuit_id": "RF-SL", "purpose": f"Điện trở dự phòng NLMT ({sol_kw:.1f}kW)", "power_w": int(sol_kw * 1000), "i_calc_a": round(sol_kw * 1000.0 / 198.0, 1), "breaker": "RCBO 2P-16A 30mA", "cable": "Cu/XLPE 2×2.5+E1.5mm²", "rcbo_30ma": True, "length_m": 22.0, "voltage_drop_pct": 1.68},
            {"circuit_id": "RF-GT", "purpose": "Cổng tự động & Chiếu sáng sân vườn", "power_w": 450, "i_calc_a": 2.3, "breaker": "RCBO 2P-16A 30mA", "cable": "Cu/PVC 2×2.5+E1.5mm²", "rcbo_30ma": True, "length_m": 18.0, "voltage_drop_pct": 0.42},
        ],
    }

    # Phase Load Balancing (1-Phase L1 single bus vs Greedy 3-Phase L1/L2/L3 <= 15% per TCVN 9206)
    if supply_phases == 1:
        tot_l1_a = 0.0
        for pl in panel_loads:
            for circ in pl.get("circuits") or []:
                circ["phase"] = "L1"
                tot_l1_a += float(circ.get("i_calc_a") or 0.0) * float(pl.get("demand_factor_kd") or 0.75)
            pl["phase"] = "L1"
        for circ in roof_pump_panel["circuits"]:
            circ["phase"] = "L1"
            tot_l1_a += float(circ.get("i_calc_a") or 0.0) * 0.8
        phase_balance = {
            "phases": 1,
            "i_l1_a": round(max(tot_i_3p_a, tot_l1_a), 1),
            "i_l2_a": 0.0,
            "i_l3_a": 0.0,
            "imbalance_pct": 0.0,
            "balanced": True,
        }
    else:
        phase_amps = {"L1": 0.0, "L2": 0.0, "L3": 0.0}
        for pl in sorted(panel_loads, key=lambda p: float(p.get("i_calc_1p_a") or 0.0), reverse=True):
            # Assign individual circuits inside the panel or assign 1P panel to the lightest phase
            for circ in pl.get("circuits") or []:
                best_ph = min(phase_amps, key=phase_amps.get)
                circ["phase"] = best_ph
                phase_amps[best_ph] += float(circ.get("i_calc_a") or 0.0) * (float(pl.get("demand_factor_kd") or 0.75))
            pl["phase"] = max(("L1", "L2", "L3"), key=lambda ph: sum(float(c.get("i_calc_a") or 0.0) for c in pl["circuits"] if c.get("phase") == ph))
        for circ in roof_pump_panel["circuits"]:
            best_ph = min(phase_amps, key=phase_amps.get)
            circ["phase"] = best_ph
            phase_amps[best_ph] += float(circ.get("i_calc_a") or 0.0) * 0.8

        max_ph = max(phase_amps.values()) if phase_amps else 1.0
        min_ph = min(phase_amps.values()) if phase_amps else 0.0
        avg_ph = sum(phase_amps.values()) / 3.0 if sum(phase_amps.values()) > 0 else 1.0
        imbalance_pct = round(((max_ph - min_ph) / max(1.0, avg_ph)) * 100.0, 1)
        phase_balance = {
            "phases": 3,
            "i_l1_a": round(phase_amps["L1"], 1),
            "i_l2_a": round(phase_amps["L2"], 1),
            "i_l3_a": round(phase_amps["L3"], 1),
            "imbalance_pct": imbalance_pct,
            "balanced": imbalance_pct <= 15.0,
        }

    # ELV (Extra-Low Voltage): Network Rack/Switch, Wi-Fi 6 APs, RJ45, CCTV PoE, Intercom
    elv_devices: list[dict[str, Any]] = []
    elv_seq = 0
    cat6_total_m = 0.0

    def _add_elv(sid_e: str, kind_e: str, wc_e: str, label_e: str, pos_e: list, unit_e: str = "bộ"):
        nonlocal elv_seq, cat6_total_m
        elv_seq += 1
        eid = f"ELV-{kind_e}-{sid_e}-{elv_seq:03d}"
        elv_devices.append({
            "id": eid,
            "storey_id": sid_e,
            "kind": kind_e,
            "work_code": wc_e,
            "label": label_e,
            "unit": unit_e,
            "pos_mm": [round(float(v), 1) for v in pos_e],
            "ifc_guid": deterministic_ifc_guid(pid, f"ELV:{eid}"),
        })
        if kind_e != "RACK_SWITCH":
            cat6_total_m += round(abs(pos_e[0] - msb_pos[0]) / 1000.0 + abs(pos_e[1] - msb_pos[1]) / 1000.0 + abs(pos_e[2] - msb_pos[2]) / 1000.0 + 3.0, 1)

    rack_pos = [
        round(panel_face_xy[0] + panel_wall_normal[0] * 115.0, 1),
        round(panel_face_xy[1] + panel_wall_normal[1] * 115.0, 1),
        2050.0,
    ]
    _add_elv(g_sid, "RACK_SWITCH", "ELV_RACK_SWITCH_SET", "Tủ Rack 6U + Switch PoE 16P + Router + NVR", rack_pos, unit_e="tủ")
    for st_e in non_roof:
        sid_e = st_e["id"]
        ze_fl = float(st_e["elevation_mm"])
        he_st = float(st_e.get("height_mm", 3400))
        sp_list = spaces_by_storey.get(sid_e) or []
        cx_ap = W_mm * 0.5
        cy_ap = D_mm * 0.5
        _add_elv(sid_e, "WIFI_AP", "ELV_WIFI_AP_PC", f"Bộ phát Wi-Fi 6 PoE ốp trần ({sid_e})", [cx_ap, cy_ap, ze_fl + he_st - 320.0])
        for sp_e in sp_list:
            spk_e = str(sp_e.get("kind") or "").lower()
            if any(k_el in spk_e for k_el in ("living", "bedroom", "study", "office")) and sp_e.get("rect_mm"):
                rx_e, ry_e, rw_e, rd_e = [float(v) for v in sp_e["rect_mm"]]
                per_e = 2.0 * (rw_e + rd_e)
                blk_e = _wall_opening_spans_for_room(spec, sid_e, sp_e["rect_mm"])
                t_rj = _nudge_perimeter_point(per_e, rw_e * 0.5, blk_e)
                rj_m = _perimeter_wall_mount(sp_e["rect_mm"], t_rj, face_inset_mm=15.0, chase_inset_mm=16.0)
                _add_elv(sid_e, "RJ45_OUTLET", "ELEC_OUTLET_SWITCH_SET", f"Ổ mạng RJ45 Cat6 ({sp_e.get('name', sp_e['id'])})", [rj_m["face_xy"][0], rj_m["face_xy"][1], ze_fl + 400.0], unit_e="bộ")
    _add_elv(g_sid, "CCTV_POE", "ELV_CCTV_POE_PC", "Camera IP PoE 4MP mặt tiền / cổng", [W_mm * 0.25, 350.0, 2850.0])
    _add_elv(g_sid, "CCTV_POE", "ELV_CCTV_POE_PC", "Camera IP PoE 4MP sảnh tầng 1", [W_mm * 0.75, 2200.0, 2750.0])
    _add_elv(g_sid, "CCTV_POE", "ELV_CCTV_POE_PC", "Camera IP PoE 4MP sân sau", [W_mm * 0.5, max(1200.0, D_mm - 600.0), 2850.0])
    _add_elv(g_sid, "VIDEO_INTERCOM", "ELV_CCTV_POE_PC", "Chuông cửa màn hình Intercom cổng", [W_mm * 0.82, 200.0, 1450.0])

    spec["elec_elv"] = {
        "rack_id": "ELV-RACK-SWITCH-F1-001",
        "devices": elv_devices,
        "total_cat6_m": round(max(45.0, cat6_total_m), 1),
        "wifi_count": sum(1 for d in elv_devices if d["kind"] == "WIFI_AP"),
        "cctv_count": sum(1 for d in elv_devices if d["kind"] == "CCTV_POE"),
        "rj45_count": sum(1 for d in elv_devices if d["kind"] == "RJ45_OUTLET"),
    }

    earthing_and_lightning = {
        "standard": "TCVN 9385:2012",
        "system": "TN-S (PE tách biệt N từ tủ MSB)",
        "target_resistance_ohm": 4.0,
        "rods": "6 cọc đồng mạ D16 L=2.4m (khoảng cách ≥ 2.5m) + hóa chất GEM",
        "down_conductor": "Cáp đồng trần thoát sét M50mm² + hộp kiểm tra +1.5m",
        "spd": f"SPD Type 2 40kA {'1P+N' if supply_phases == 1 else '3P+N'} tại MSB-MAIN",
    }

    mounting_heights_mm = {
        "OUTLET_16A": 400,
        "OUTLET_TV_RJ45": 400,
        "OUTLET_COUNTER_20A": 1100,
        "OUTLET_IP44_WC": 1150,
        "SWITCH": 1250,
        "VIDEO_INTERCOM": 1450,
        "DB_PANEL": 1600,
        "WATER_HEATER_WC": 2200,
        "AC_INVERTER": 2600,
    }

    supply_sys_str = (
        "1 Pha 2 Dây 220V - 50Hz, nối đất an toàn TN-S (R_đất <= 4 Ohm)"
        if supply_phases == 1
        else "3 Pha 4 Dây 380/220V - 50Hz, nối đất an toàn TN-S (R_đất <= 4 Ohm)"
    )

    spec["elec_panels"] = panels
    spec["elec_devices"] = devices
    spec["elec_runs"] = runs
    spec["elec_schedule"] = {
        "supply_phases": supply_phases,
        "supply_system": supply_sys_str,
        "msb_id": "MSB-MAIN",
        "total_installed_kw": tot_inst_kw,
        "simultaneity_ks": tot_kd,
        "total_calc_kw": tot_calc_kw,
        "design_current_a": tot_i_3p_a,
        "design_current_3p_a": tot_i_3p_a,
        "msb_main_breaker": msb_brk,
        "incoming_feeder": inc_fdr,
        "phase_balance": phase_balance,
        "roof_pump_panel": roof_pump_panel,
        "earthing_and_lightning": earthing_and_lightning,
        "mounting_heights_mm": mounting_heights_mm,
        "wire_and_conduit_takeoff": {
            "conduit_pvc_d20_m": cond_d20_m,
            "conduit_pvc_d25_m": cond_d25_m,
            "trunking_and_feeder_conduit_m": trunk_3p_m,
            "wire_cu_1p5_single_m": wire_1p5_m,
            "wire_cu_2p5_single_m": wire_2p5_m,
            "cable_feeder_conductors_m": wire_6_10_m,
            "coils_100m_cu_1p5_to_buy": int(math.ceil(wire_1p5_m / 100.0)),
            "coils_100m_cu_2p5_to_buy": int(math.ceil(wire_2p5_m / 100.0)),
        },
        "panels": panel_loads,
    }
    spec["elec_calc_report"] = build_elec_calc_report(spec)
    return spec


def place_host_relative_switches(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Anchor switches to `host_door_id` on latch side (180mm from door frame edge, H=+1250mm)."""
    walls_by_id = {w.get("id"): w for w in (spec.get("walls") or []) if w.get("id")}
    st_z = {s.get("id"): float(s.get("elevation_mm") or 0.0) for s in (spec.get("storeys") or [])}
    out: list[dict[str, Any]] = []
    for op in spec.get("openings") or []:
        if op.get("kind") != "door":
            continue
        w = walls_by_id.get(op.get("host_wall_id"))
        if not w:
            continue
        sx, sy = float(w["start_mm"][0]), float(w["start_mm"][1])
        ex, ey = float(w["end_mm"][0]), float(w["end_mm"][1])
        L = math.hypot(ex - sx, ey - sy) or 1.0
        ux, uy = (ex - sx) / L, (ey - sy) / L
        off = float(op.get("offset_mm") or 0.0)
        dw = float(op.get("width_mm") or 900.0)
        latch_t = min(max(100.0, off + dw + 180.0), max(100.0, L - 100.0))
        sid = op.get("storey_id", "F1")
        out.append({
            "id": f"SW-{op.get('id')}",
            "kind": "SWITCH",
            "host_door_id": op.get("id"),
            "storey_id": sid,
            "pos_mm": [round(sx + ux * latch_t, 1), round(sy + uy * latch_t, 1), round(st_z.get(sid, 0.0) + 1250.0, 1)],
        })
    return out


def place_host_relative_outlets(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Anchor outlets relative to `host_fixture_id` (bedside, TV console, kitchen counter)."""
    st_z = {s.get("id"): float(s.get("elevation_mm") or 0.0) for s in (spec.get("storeys") or [])}
    out: list[dict[str, Any]] = []
    for fx in spec.get("fixtures") or []:
        sku = str(fx.get("sku") or "").upper()
        pos = fx.get("pos_mm") or [0, 0, 0]
        sid = fx.get("storey_id", "F1")
        z_fl = st_z.get(sid, 0.0)
        if "BED" in sku:
            for side in (-1, 1):
                out.append({"id": f"OUT-{fx.get('id')}-{side}", "kind": "OUTLET", "host_fixture_id": fx.get("id"), "storey_id": sid, "pos_mm": [round(float(pos[0]) + side * 950.0, 1), round(float(pos[1]) - 850.0, 1), round(z_fl + 600.0, 1)]})
        elif "KITCHEN" in sku or "KIT-" in sku:
            out.append({"id": f"OUT-{fx.get('id')}", "kind": "KITCHEN_OUTLET", "host_fixture_id": fx.get("id"), "storey_id": sid, "pos_mm": [round(float(pos[0]), 1), round(float(pos[1]), 1), round(z_fl + 1150.0, 1)]})
        elif "TV" in sku:
            out.append({"id": f"OUT-{fx.get('id')}", "kind": "OUTLET", "host_fixture_id": fx.get("id"), "storey_id": sid, "pos_mm": [round(float(pos[0]), 1), round(float(pos[1]), 1), round(z_fl + 450.0, 1)]})
    return out


def place_beam_avoiding_downlights(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Grid ceiling downlights per space while nudging away from structural RC beam soffits."""
    st_z = {s.get("id"): float(s.get("elevation_mm") or 0.0) for s in (spec.get("storeys") or [])}
    beams = spec.get("beams") or []
    out: list[dict[str, Any]] = []
    for sp in spec.get("spaces") or []:
        rect = sp.get("rect_mm")
        if not rect or str(sp.get("kind") or "").lower() in ("courtyard", "yard", "void"):
            continue
        sid = sp.get("storey_id", "F1")
        x0, y0, w, d = [float(v) for v in rect]
        z_fl = st_z.get(sid, 0.0) + 2950.0
        st_beams = [b for b in beams if b.get("storey_id") == sid]
        for ix in (0.3, 0.7):
            for iy in (0.3, 0.7):
                lx, ly = x0 + w * ix, y0 + d * iy
                for bm in st_beams:
                    bs, be = bm["start_mm"], bm["end_mm"]
                    bw = float((bm.get("size_mm") or [200, 350])[0]) * 0.5 + 120.0
                    # Axis-aligned beam proximity nudge
                    if abs(bs[0] - be[0]) < 50.0 and abs(lx - bs[0]) < bw and min(bs[1], be[1]) - 100 <= ly <= max(bs[1], be[1]) + 100:
                        lx = bs[0] + (bw if lx >= bs[0] else -bw)
                    elif abs(bs[1] - be[1]) < 50.0 and abs(ly - bs[1]) < bw and min(bs[0], be[0]) - 100 <= lx <= max(bs[0], be[0]) + 100:
                        ly = bs[1] + (bw if ly >= bs[1] else -bw)
                out.append({"id": f"DL-{sp.get('id')}-{int(ix*10)}{int(iy*10)}", "kind": "LIGHT", "host_ceiling_zone_id": sp.get("id"), "storey_id": sid, "pos_mm": [round(lx, 1), round(ly, 1), round(z_fl, 1)]})
    return out
