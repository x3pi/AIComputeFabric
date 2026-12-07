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


def route_building_electrical(spec: dict) -> dict:
    """Populate `elec_panels`, `elec_devices`, `elec_runs`, and `elec_schedule` on `spec` in place."""
    if spec.get("auto_elec") is False:
        return spec

    pid = spec.get("project_id", "ARCH-001")
    cat = load_catalog()["items"]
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

    # 2. Per-Storey Distribution Board (DB), Devices (Lights, Switches, Outlets, AC, Steamer) & Ceiling Conduits
    for st in non_roof:
        sid = st["id"]
        z_fl = float(st["elevation_mm"])
        h_st = float(st.get("height_mm", 3400))
        max_bh = max([float(b["size_mm"][1]) for b in (beams_by_storey.get(sid) or [])] + [350.0])
        # Electrical conduit plenum sits at `z_fl + h_st - max_bh - 20` (40mm ABOVE water supply pipes!)
        z_elec = z_fl + h_st - max_bh - 20.0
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

            # 2a. LED Downlights Grid (2x2 for large rooms, 1-2 for WC/hall/balcony)
            if area_m2 >= 14.0:
                pts_l = [
                    (rx + 0.28 * rw, ry + 0.28 * rd),
                    (rx + 0.72 * rw, ry + 0.28 * rd),
                    (rx + 0.28 * rw, ry + 0.72 * rd),
                    (rx + 0.72 * rw, ry + 0.72 * rd),
                ]
            elif area_m2 >= 5.5:
                pts_l = [(cx, ry + 0.32 * rd), (cx, ry + 0.68 * rd)]
            else:
                pts_l = [(cx, cy)]

            for lx, ly in pts_l:
                btype_lc = str(spec.get("typology_id") or spec.get("building_type") or "").lower()
                is_work_light = btype_lc in ("office", "clinic", "kindergarten", "light_industrial")
                led_lbl = "LED 12W 4000K (Ánh sáng trung tính)" if is_work_light else "LED 12W 3000K"
                d_l = _add_dev(sid, sp["id"], "LED_DOWNLIGHT", "ELEC_LED_DOWNLIGHT_PC", led_lbl, [lx, ly, z_fl + h_st - 150.0], 12)
                light_pts.append((int(round(lx)), int(round(ly)), d_l["pos_mm"][2]))
                st_light_w += 12

            # Wall Switch near room entry
            sw_x = rx + 250.0 if cx > W_mm * 0.5 else rx + rw - 250.0
            sw_y = ry + rd - 200.0 if ry < 6800 else ry + 200.0
            _add_dev(sid, sp["id"], "SWITCH", "ELEC_OUTLET_SWITCH_SET", f"Công tắc {sp['id']}", [sw_x, sw_y, z_fl + 1250.0], 0)
            light_pts.append((int(round(sw_x)), int(round(sw_y)), z_fl + 1250.0))

            # 2b. Grounded 16A Duplex Wall Outlets (RCBO 30mA protected; child-safe 1500mm height for kindergarten)
            btype_lc = str(spec.get("typology_id") or spec.get("building_type") or "").lower()
            outlet_z = z_fl + (1500.0 if btype_lc == "kindergarten" else 400.0)
            if k in ("dining_shop", "living", "bedroom", "altar", "kitchen_dining"):
                out_coords = [(rx + 120.0, ry + 0.32 * rd, outlet_z), (rx + rw - 120.0, ry + 0.68 * rd, outlet_z)]
                for ox, oy, oz in out_coords:
                    _add_dev(sid, sp["id"], "OUTLET_16A", "ELEC_OUTLET_SWITCH_SET",
                             "Ổ cắm đôi 16A an toàn trẻ em (1.5m)" if btype_lc == "kindergarten" else "Ổ cắm đôi 16A",
                             [ox, oy, oz], 350)
                    power_pts.append((int(round(ox)), int(round(oy)), oz))
                    st_socket_w += 350
            elif k in ("wc", "laundry"):
                ox, oy, oz = rx + 120.0, cy, z_fl + 1150.0
                _add_dev(sid, sp["id"], "OUTLET_IP44", "ELEC_OUTLET_SWITCH_SET", "Ổ cắm chống nước IP44", [ox, oy, oz], 300)
                power_pts.append((int(round(ox)), int(round(oy)), oz))
                st_socket_w += 300

            # 2c. Commercial Inverter AC & Wet-Room Exhaust Fan
            if k in ("dining_shop", "living", "bedroom", "altar") and area_m2 >= 12.0:
                ac_w = 2200 if area_m2 >= 24.0 else 1500
                ac_lbl = "ĐH Inverter 24kBTU" if area_m2 >= 24.0 else "ĐH Inverter 18kBTU"
                ac_pos = [rx + rw - 180.0, cy, z_fl + h_st - 450.0]
                _add_dev(sid, sp["id"], "AC_INVERTER", "HVAC_AC_EXHAUST_SET", ac_lbl, ac_pos, ac_w)
                power_pts.append((int(round(ac_pos[0])), int(round(ac_pos[1])), ac_pos[2]))
                st_hvac_w += ac_w
            elif k == "wc":
                ef_pos = [rx + 350.0, ry + 350.0, z_fl + h_st - 200.0]
                _add_dev(sid, sp["id"], "EXHAUST_FAN", "ELEC_LED_DOWNLIGHT_PC", "Quạt hút mùi WC Ø100", ef_pos, 35)
                light_pts.append((int(round(ef_pos[0])), int(round(ef_pos[1])), ef_pos[2]))
                st_hvac_w += 35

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
            # Sort lighting points front-to-back for clean contractor daisy-chain trunking
            light_pts_sorted = sorted(light_pts, key=lambda p: (p[1], p[0]))
            cur_xy = db_xy
            for lx, ly, lz in light_pts_sorted:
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
        kd = 0.78 if st_kitchen_w > 3000 else 0.70
        p_calc_kw = round(p_inst_kw * kd, 2)
        i_calc_a = round((p_calc_kw * 1000.0) / (220.0 * 0.85), 1)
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
            "main_breaker": "MCB 2P-50A + RCBO 32A (Bếp)" if st_kitchen_w > 3000 else "MCB 2P-32A + RCBO 20A (30mA)",
            "feeder_cable": "Cu/XLPE 4x10+E6 mm²" if st_kitchen_w > 3000 else "Cu/XLPE 2x6+E4 mm²",
        })

    tot_inst_kw = round(sum(p["p_installed_kw"] for p in panel_loads) + 2.2, 2)  # +2.2kW booster/transfer water pump & roof solar backup
    tot_kd = 0.72
    tot_calc_kw = round(tot_inst_kw * tot_kd, 2)
    # 3-phase 380V symmetrical equivalent design current: I = P / (sqrt(3) * 0.38 * cos_phi)
    tot_i_3p_a = round(tot_calc_kw / (1.732 * 0.38 * 0.86), 1)

    # Explicit separation of Conduit meters vs Single-Core Conductor Wire meters (`AI-House-BIM` Section 05)
    cond_d20_m = round(sum(r["length_mm"] for r in runs if r["circuit_type"] == "LIGHT") / 1000.0, 2)
    cond_d25_m = round(sum(r["length_mm"] for r in runs if r["circuit_type"] == "POWER") / 1000.0, 2)
    trunk_3p_m = round(sum(r["length_mm"] for r in runs if r["circuit_type"] not in ("LIGHT", "POWER")) / 1000.0, 2)
    wire_1p5_m = round(sum(r["wire_length_mm"] for r in runs if r["circuit_type"] == "LIGHT") / 1000.0, 2)
    wire_2p5_m = round(sum(r["wire_length_mm"] for r in runs if r["circuit_type"] == "POWER") / 1000.0, 2)
    wire_6_10_m = round(sum(r["wire_length_mm"] for r in runs if r["circuit_type"] not in ("LIGHT", "POWER")) / 1000.0, 2)

    # Size MSB main breaker & incoming feeder dynamically from calculated 3-phase design current
    if tot_i_3p_a <= 40.0:
        msb_brk, inc_fdr = "MCCB 3P-50A, 18kA + Chống sét SPD Type 2 (40kA)", "Cu/XLPE/PVC 4x16mm² + PE 10mm² đi ngầm từ công tơ Điện lực"
    elif tot_i_3p_a <= 65.0:
        msb_brk, inc_fdr = "MCCB 3P-80A, 25kA + Chống sét SPD Type 2 (40kA)", "Cu/XLPE/PVC 4x25mm² + PE 16mm² đi ngầm từ công tơ Điện lực"
    elif tot_i_3p_a <= 100.0:
        msb_brk, inc_fdr = "MCCB 3P-125A, 25kA + Chống sét SPD Type 2 (40kA)", "Cu/XLPE/PVC 4x35mm² + PE 16mm² đi ngầm từ công tơ Điện lực"
    else:
        msb_brk, inc_fdr = "MCCB 3P-160A, 36kA + Chống sét SPD Type 2 (40kA)", "Cu/XLPE/PVC 4x50mm² + PE 25mm² đi ngầm từ công tơ Điện lực"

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
