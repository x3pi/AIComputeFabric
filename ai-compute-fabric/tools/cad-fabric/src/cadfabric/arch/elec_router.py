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
from .lib_store import load_catalog
from .mep_router import _astar_2d_rectilinear, _column_obstacle_cells, _to_grid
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
    """Return merged blocked intervals `[t0, t1]` along room perimeter `[0, 2*(rw+rd))` where doors/windows sit."""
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
    return _merge_intervals([(max(0.0, a), min(per, b)) for a, b in blocked if b > a])


def _nudge_perimeter_point(per: float, t: float, blocked: list[tuple[float, float]]) -> float:
    """Shift perimeter coordinate `t` outside any blocked opening span, choosing nearest clear wall point."""
    t = t % per
    if not blocked or not any(a <= t <= b for a, b in blocked):
        return t
    candidates = []
    for a, b in blocked:
        for edge in (a - 20.0, b + 20.0):
            cand = edge % per
            if not any(ia <= cand <= ib for ia, ib in blocked):
                dist = min(abs(cand - t), per - abs(cand - t))
                candidates.append((dist, cand))
    return min(candidates, key=lambda x: x[0])[1] if candidates else t


def _perimeter_xy(rect_mm: list, t: float) -> tuple[float, float]:
    rx, ry, rw, rd = [float(v) for v in rect_mm]
    per = 2.0 * (rw + rd)
    t = t % per
    cx0, cx1 = rx + min(220.0, rw * 0.25), rx + rw - min(220.0, rw * 0.25)
    cy0, cy1 = ry + min(220.0, rd * 0.25), ry + rd - min(220.0, rd * 0.25)
    if t < rw:
        return max(cx0, min(cx1, rx + t)), ry + 120.0
    if t < rw + rd:
        return rx + rw - 120.0, max(cy0, min(cy1, ry + (t - rw)))
    if t < 2.0 * rw + rd:
        return max(cx0, min(cx1, rx + rw - (t - rw - rd))), ry + rd - 120.0
    return rx + 120.0, max(cy0, min(cy1, ry + rd - (t - 2.0 * rw - rd)))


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

    # Place vertical electrical riser >= 350mm away from wet shaft water/drain stacks (IEC/TCVN safety!)
    shafts = spec.get("mep_shafts") or []
    if shafts:
        sx, sy, sw, sd = [int(v) for v in shafts[0]["rect_mm"]]
        elec_riser_xy = (min(W_mm - 300, sx + sw + 400), sy + int(0.5 * sd))
    else:
        elec_riser_xy = (2250, 7000)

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

    def _add_dev(sid: str, space_id: str, kind: str, work_code: str, label: str, pos_mm: list, power_w: int):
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
        })
        return devices[-1]

    def _add_run(sid: str, circuit_type: str, work_code: str, spec_label: str, diam_mm: int, p1: list, p2: list):
        nonlocal run_seq
        dx, dy, dz = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
        L_mm = math.sqrt(dx * dx + dy * dy + dz * dz)
        if L_mm < 20.0:
            return
        run_seq += 1
        rid = f"COND-{circuit_type}-{sid}-{run_seq:03d}"
        n_cond = 2 if circuit_type == "LIGHT" else (3 if circuit_type == "POWER" else (4 if circuit_type == "KITCHEN_3P" else 5))
        wire_mm = L_mm * n_cond + 300.0  # +300mm terminal splice slack per segment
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
            "status": "VERIFIED",
            "ifc_guid": deterministic_ifc_guid(pid, f"ELRUN:{rid}"),
        })

    # 1. Main Switchboard MSB-F1 + Vertical 3-Phase Feeder Trunking Riser (F1 -> Top Storey / Roof)
    g_st = non_roof[0]
    g_sid = g_st["id"]
    msb_pos = [elec_riser_xy[0], elec_riser_xy[1] + 250, 1500.0]
    panels.append({
        "id": "MSB-MAIN",
        "storey_id": g_sid,
        "name": "Tủ Điện Tổng MSB (3P 380/220V - 80A + SPD)",
        "breaker": "MCCB 3P-80A, 25kA + SPD Type 2",
        "feeder_cable": "Cu/XLPE/PVC 4x25 + E16 mm²",
        "work_code": "ELEC_PANEL_MSB_DB_SET",
        "pos_mm": msb_pos,
        "status": "VERIFIED",
        "ifc_guid": deterministic_ifc_guid(pid, "ELPNL:MSB-MAIN"),
    })

    top_st = storeys[-1]
    z_roof_top = float(top_st["elevation_mm"] + 600)
    _add_run(
        g_sid, "FEEDER_3P", "ELEC_FEEDER_3P_CABLE_M", "Máng cáp 100x50 + Cu/XLPE 4x10+E6mm²",
        50, [elec_riser_xy[0], elec_riser_xy[1], 1500.0], [elec_riser_xy[0], elec_riser_xy[1], z_roof_top]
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
        blocked = _column_obstacle_cells(spec, sid, clearance_mm=70)

        db_id = f"DB-{sid}"
        db_xy = (elec_riser_xy[0], elec_riser_xy[1])
        db_pos = [db_xy[0], db_xy[1], z_fl + 1600.0]
        panels.append({
            "id": db_id,
            "storey_id": sid,
            "name": f"Tủ Điện Phân Phối Tầng {sid} (MCB + RCBO 30mA)",
            "breaker": "MCB 2P-40A + RCBO 30mA",
            "feeder_cable": "Cu/XLPE 2x6 + E4 mm²" if sid != "F1" else "Cu/XLPE 4x10 + E6 mm²",
            "work_code": "ELEC_PANEL_MSB_DB_SET",
            "pos_mm": db_pos,
            "status": "VERIFIED",
            "ifc_guid": deterministic_ifc_guid(pid, f"ELPNL:{db_id}"),
        })
        # Vertical riser drop from ceiling plenum into DB
        _add_run(sid, "FEEDER_DB", "ELEC_FEEDER_3P_CABLE_M", "Cu/XLPE 2x6+E4mm²", 32,
                 [db_xy[0], db_xy[1], z_elec], db_pos)

        light_pts = []
        power_pts = []
        heavy_pts = []
        st_light_w = 0
        st_socket_w = 0
        st_hvac_w = 0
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
                d_l = _add_dev(sid, sp["id"], lum.get("device_kind", "LED_DOWNLIGHT"), lum["work_code"], lum.get("label_vi", ds["lighting"]["luminaire"]),
                               [lx, ly, z_lum], int(lum["watt"]))
                d_l["luminaire_type"] = ds["lighting"]["luminaire"]
                if lum.get("symbol"):
                    d_l["symbol"] = lum["symbol"]
                light_pts.append((int(round(lx)), int(round(ly)), d_l["pos_mm"][2]))
                st_light_w += int(lum["watt"])

            blocked_per = _wall_opening_spans_for_room(spec, sid, sp["rect_mm"])
            per = 2.0 * (rw + rd)

            # Wall Switch near room entry (avoid door/window leaf; switches for balcony/terrace stay indoors, so skip exterior exposed walls)
            if k not in ("balcony", "terrace"):
                sw_x = rx + 250.0 if cx > W_mm * 0.5 else rx + rw - 250.0
                sw_y = ry + rd - 200.0 if ry < 6800 else ry + 200.0
                sw_t_approx = (rw + rd + (rx + rw - sw_x)) if ry < 6800 else (sw_x - rx)
                if any(a <= sw_t_approx <= b for a, b in blocked_per):
                    sw_x, sw_y = _perimeter_xy(sp["rect_mm"], _nudge_perimeter_point(per, sw_t_approx, blocked_per))
                _add_dev(sid, sp["id"], "SWITCH", "ELEC_OUTLET_SWITCH_SET", f"Công tắc {sp['id']}", [sw_x, sw_y, z_fl + 1250.0], 0)
                light_pts.append((int(round(sw_x)), int(round(sw_y)), z_fl + 1250.0))

            # 2b. Socket outlets: density from the rules, spread along the room perimeter avoiding doors/windows
            btype_lc = str(spec.get("typology_id") or spec.get("building_type") or "").lower()
            outlet_z = z_fl + (1500.0 if btype_lc == "kindergarten" else 400.0)
            if sp_use == "wc" or k == "laundry":
                t_ip = _nudge_perimeter_point(per, 2.0 * rw + 1.5 * rd, blocked_per)
                ox, oy = _perimeter_xy(sp["rect_mm"], t_ip)
                oz = z_fl + 1150.0
                _add_dev(sid, sp["id"], "OUTLET_IP44", "ELEC_OUTLET_SWITCH_SET", "Ổ cắm chống nước IP44", [ox, oy, oz], 300)
                power_pts.append((int(round(ox)), int(round(oy)), oz))
                st_socket_w += 300
            elif ds["sockets"] > 0:
                n_out = max(2, ds["sockets"])
                for oi in range(n_out):
                    t = _nudge_perimeter_point(per, (oi + 0.5) * per / n_out, blocked_per)
                    ox, oy = _perimeter_xy(sp["rect_mm"], t)
                    _add_dev(sid, sp["id"], "OUTLET_16A", "ELEC_OUTLET_SWITCH_SET",
                             "Ổ cắm đôi 16A an toàn trẻ em (1.5m)" if btype_lc == "kindergarten" else "Ổ cắm đôi 16A",
                             [ox, oy, outlet_z], 350)
                    power_pts.append((int(round(ox)), int(round(oy)), outlet_z))
                    st_socket_w += 350

            # 2c. Air conditioning sized from the cooling load; WC exhaust fan
            units = ds["cooling"]["units"]
            if units:
                fam = ds["cooling"]["family"]
                if fam == "cassette":
                    upts = _mep.grid_points(sp["rect_mm"], len(units), inset_frac=0.25)
                    zc = z_fl + h_st - 300.0
                else:
                    upts = []
                    for ui in range(len(units)):
                        t_ac = _nudge_perimeter_point(per, rw + (ui + 0.5) * rd / len(units), blocked_per)
                        ax, ay = _perimeter_xy(sp["rect_mm"], t_ac)
                        upts.append((ax, ay))
                    zc = z_fl + h_st - 450.0
                for (ux_, uy_), u in zip(upts, units):
                    ac_w = int(round(u["kw"] * 1000.0 / float(mep_rules["cooling_calc"]["cop"])))
                    d_ac = _add_dev(sid, sp["id"], "AC_INVERTER", u["work_code"],
                                    f"ĐH {'âm trần cassette' if fam == 'cassette' else 'treo tường'} Inverter {u['btu'] // 1000}kBTU", [ux_, uy_, zc], ac_w)
                    d_ac["capacity_kw"] = u["kw"]
                    d_ac["unit_type"] = fam
                    power_pts.append((int(round(ux_)), int(round(uy_)), zc))
                    st_hvac_w += ac_w
            if sp_use == "wc":
                ef = mep_rules["exhaust_fan"]
                z_ef = z_fl + h_st - max(slab_above_thick.get(sid, 120.0), 150.0) - 105.0
                ef_pos = [rx + 350.0, ry + 350.0, z_ef]
                _add_dev(sid, sp["id"], "EXHAUST_FAN", ef["work_code"], ef.get("label_vi", "Quạt hút WC"), ef_pos, int(ef["watt"]))
                light_pts.append((int(round(ef_pos[0])), int(round(ef_pos[1])), ef_pos[2]))
                st_hvac_w += int(ef["watt"])

        # 2d. Dedicated Heavy Kitchen / Commercial Equipment Power Circuits from Fixtures
        for fx in fixtures_by_storey.get(sid, []):
            sku_d = cat.get(fx["sku"], {})
            px, py, pz = [float(v) for v in fx["pos_mm"]]
            if "STEAMER" in fx["sku"] or sku_d.get("heavy_power_w"):
                pw_w = int(sku_d.get("heavy_power_w") or 6000)
                _add_dev(sid, fx.get("space_id", ""), "POWER_32A_STEAMER", "ELEC_OUTLET_SWITCH_SET",
                         f"Tủ cắt/Ổ công nghiệp 32A Thiết bị Bếp/Động lực ({pw_w/1000:.0f}kW)", [px, py, z_fl + 1200.0], pw_w)
                heavy_pts.append((int(round(px)), int(round(py)), z_fl + 1200.0))
                st_kitchen_w += pw_w
            elif "PANTRY" in fx["sku"] or "CABINET" in fx["sku"]:
                _add_dev(sid, fx.get("space_id", ""), "OUTLET_COUNTER_20A", "ELEC_OUTLET_SWITCH_SET",
                         "Ổ cắm quầy Bếp/Pantry 20A (RCBO 30mA)", [px, py, z_fl + 1100.0], 2200)
                power_pts.append((int(round(px)), int(round(py)), z_fl + 1100.0))
                st_kitchen_w += 2200

        # 2e. Route Orthogonal Ceiling Lighting Conduits (`PVC Ø20 + Cu/PVC 2x1.5`) as daisy-chained trunk
        if light_pts:
            # Sort lighting points front-to-back for clean contractor daisy-chain trunking; use lintel Z above door head for balcony/terrace drops
            balc_spaces = {sp["id"]: sp for sp in spaces_by_storey.get(sid, []) if sp.get("kind") == "balcony"}
            ext_light_info = {
                (int(round(d["pos_mm"][0])), int(round(d["pos_mm"][1]))): balc_spaces[d["space_id"]]
                for d in devices
                if d.get("storey_id") == sid and d.get("space_id") in balc_spaces
            }
            z_lintel = z_fl + h_st - slab_above_thick.get(sid, 120.0) - 30.0
            light_pts_sorted = sorted(light_pts, key=lambda p: (p[1], p[0]))
            cur_xy = db_xy
            for lx, ly, lz in light_pts_sorted:
                ext_sp = ext_light_info.get((lx, ly))
                if ext_sp and ext_sp.get("rect_mm"):
                    er = ext_sp["rect_mm"]
                    y_step = int(min(float(D_mm) - 250.0, float(er[1]) + float(er[3]) + 300.0))
                    pts_2d = _astar_2d_rectilinear(cur_xy, (lx, y_step), blocked, max_gx, max_gy, turn_penalty=4)
                    for i in range(len(pts_2d) - 1):
                        _add_run(sid, "LIGHT", "ELEC_CONDUIT_WIRE_LIGHT_M", "PVC Ø20 + Cu/PVC 2x1.5mm²", 20,
                                 [pts_2d[i][0], pts_2d[i][1], z_elec], [pts_2d[i + 1][0], pts_2d[i + 1][1], z_elec])
                    _add_run(sid, "LIGHT", "ELEC_CONDUIT_WIRE_LIGHT_M", "PVC Ø20 + Cu/PVC 2x1.5mm²", 20,
                             [lx, y_step, z_elec], [lx, y_step, z_lintel])
                    _add_run(sid, "LIGHT", "ELEC_CONDUIT_WIRE_LIGHT_M", "PVC Ø20 + Cu/PVC 2x1.5mm²", 20,
                             [lx, y_step, z_lintel], [lx, ly, z_lintel])
                    if abs(z_lintel - lz) > 150.0:
                        _add_run(sid, "LIGHT", "ELEC_CONDUIT_WIRE_LIGHT_M", "PVC Ø20 + Cu/PVC 2x1.5mm²", 20,
                                 [lx, ly, z_lintel], [lx, ly, lz])
                    cur_xy = (lx, y_step)
                else:
                    pts_2d = _astar_2d_rectilinear(cur_xy, (lx, ly), blocked, max_gx, max_gy, turn_penalty=4)
                    for i in range(len(pts_2d) - 1):
                        _add_run(sid, "LIGHT", "ELEC_CONDUIT_WIRE_LIGHT_M", "PVC Ø20 + Cu/PVC 2x1.5mm²", 20,
                                 [pts_2d[i][0], pts_2d[i][1], z_elec], [pts_2d[i + 1][0], pts_2d[i + 1][1], z_elec])
                    if abs(z_elec - lz) > 150.0:
                        _add_run(sid, "LIGHT", "ELEC_CONDUIT_WIRE_LIGHT_M", "PVC Ø20 + Cu/PVC 2x1.5mm²", 20,
                                 [lx, ly, z_elec], [lx, ly, lz])
                    cur_xy = (lx, ly)

        # 2f. Route Orthogonal Power & AC Conduits (`PVC Ø25 + Cu/PVC 2x2.5+E`)
        if power_pts:
            power_sorted = sorted(power_pts, key=lambda p: (p[1], p[0]))
            cur_xy = db_xy
            for ox, oy, oz in power_sorted:
                pts_2d = _astar_2d_rectilinear(cur_xy, (ox, oy), blocked, max_gx, max_gy, turn_penalty=4)
                for i in range(len(pts_2d) - 1):
                    _add_run(sid, "POWER", "ELEC_CONDUIT_WIRE_POWER_M", "PVC Ø25 + Cu/PVC 2x2.5+E1.5mm²", 25,
                             [pts_2d[i][0], pts_2d[i][1], z_elec - 15.0], [pts_2d[i + 1][0], pts_2d[i + 1][1], z_elec - 15.0])
                _add_run(sid, "POWER", "ELEC_CONDUIT_WIRE_POWER_M", "PVC Ø25 + Cu/PVC 2x2.5+E1.5mm²", 25,
                         [ox, oy, z_elec - 15.0], [ox, oy, oz])
                cur_xy = (ox, oy)

        # 2g. Dedicated Heavy Steamer Feeders (`Cu/XLPE 4x10+E6`) straight from MSB/DB
        for hx, hy, hz in heavy_pts:
            pts_2d = _astar_2d_rectilinear(db_xy, (hx, hy), blocked, max_gx, max_gy, turn_penalty=5)
            for i in range(len(pts_2d) - 1):
                _add_run(sid, "KITCHEN_3P", "ELEC_FEEDER_3P_CABLE_M", "Cu/XLPE 3x6+E4mm² (Bếp hơi)", 32,
                         [pts_2d[i][0], pts_2d[i][1], z_elec + 15.0], [pts_2d[i + 1][0], pts_2d[i + 1][1], z_elec + 15.0])
            _add_run(sid, "KITCHEN_3P", "ELEC_FEEDER_3P_CABLE_M", "Cu/XLPE 3x6+E4mm² (Bếp hơi)", 32,
                     [hx, hy, z_elec + 15.0], [hx, hy, hz])

        p_inst_kw = round((st_light_w + st_socket_w + st_hvac_w + st_kitchen_w) / 1000.0, 2)
        ed = mep_rules["electrical_distribution"]
        kd = float(ed["demand_factor_floor_kitchen"] if st_kitchen_w > float(ed["kitchen_heavy_threshold_w"]) else ed["demand_factor_floor"])
        p_calc_kw = round(p_inst_kw * kd, 2)
        fd = _mep.size_feeder(p_calc_kw, mep_rules)
        i_calc_a = round((p_calc_kw * 1000.0) / (float(ed["voltage_1p_v"]) * float(ed["cos_phi"])), 1)
        panels[[pp["id"] for pp in panels].index(db_id)].update({"breaker": fd["breaker"] + " + RCBO 30mA (mạch ổ cắm)", "feeder_cable": fd["cable"], "phases": fd["phases"]})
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
        })

    ed = mep_rules["electrical_distribution"]
    tot_inst_kw = round(sum(p["p_installed_kw"] for p in panel_loads) + float(ed["building_fixed_loads_kw"]), 2)
    tot_kd = float(ed["demand_factor_building"])
    tot_calc_kw = round(tot_inst_kw * tot_kd, 2)
    msb = _mep.size_feeder(tot_calc_kw, mep_rules, force_3p=True)
    tot_i_3p_a = msb["i_calc_a"]

    # Explicit separation of Conduit meters vs Single-Core Conductor Wire meters (`AI-House-BIM` Section 05)
    cond_d20_m = round(sum(r["length_mm"] for r in runs if r["circuit_type"] == "LIGHT") / 1000.0, 2)
    cond_d25_m = round(sum(r["length_mm"] for r in runs if r["circuit_type"] == "POWER") / 1000.0, 2)
    trunk_3p_m = round(sum(r["length_mm"] for r in runs if r["circuit_type"] not in ("LIGHT", "POWER")) / 1000.0, 2)
    wire_1p5_m = round(sum(r["wire_length_mm"] for r in runs if r["circuit_type"] == "LIGHT") / 1000.0, 2)
    wire_2p5_m = round(sum(r["wire_length_mm"] for r in runs if r["circuit_type"] == "POWER") / 1000.0, 2)
    wire_6_10_m = round(sum(r["wire_length_mm"] for r in runs if r["circuit_type"] not in ("LIGHT", "POWER")) / 1000.0, 2)

    # MSB main breaker & incoming feeder from the rule tables (was a 4-step ladder capped at 160 A)
    msb_brk = msb["breaker"] + " + Chống sét SPD Type 2"
    inc_fdr = msb["cable"] + " từ trạm/công tơ Điện lực"
    for pp in panels:
        if pp["id"] == "MSB-MAIN":
            pp.update({"breaker": msb_brk, "feeder_cable": msb["cable"]})

    spec["elec_panels"] = panels
    spec["elec_devices"] = devices
    spec["elec_runs"] = runs
    spec["elec_schedule"] = {
        "supply_system": "3 Pha 4 Dây 380/220V - 50Hz, nối đất an toàn TN-S (R_đất <= 4 Ohm)",
        "msb_id": "MSB-MAIN",
        "total_installed_kw": tot_inst_kw,
        "simultaneity_ks": tot_kd,
        "total_calc_kw": tot_calc_kw,
        "design_current_3p_a": tot_i_3p_a,
        "msb_main_breaker": msb_brk,
        "incoming_feeder": inc_fdr,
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
    return spec
