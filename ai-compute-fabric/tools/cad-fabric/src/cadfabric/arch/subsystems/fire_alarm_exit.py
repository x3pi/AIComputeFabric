"""Fire Alarm (Heat/Smoke Detectors, FACP, Bell/Manual Call Point), EXIT & Emergency Lighting, Extinguishers (TCVN 3890:2023 / QCVN 06)."""
import math
from ..mep_router import _astar_2d_rectilinear, _column_obstacle_cells, _to_grid
from ..spec_schema import deterministic_ifc_guid


def _has_kitchen_fixture(spec: dict, space_id: str) -> bool:
    for fx in spec.get("fixtures") or []:
        if fx.get("space_id") == space_id and ("KIT" in str(fx.get("sku", "")) or "STEAMER" in str(fx.get("sku", ""))):
            return True
    return False


def synthesize(spec: dict, params: dict) -> dict:
    """Synthesize FACP, per-room Smoke/Heat detectors, Stair EXIT/Emergency lights, Manual Call Points & signal conduits."""
    pid = spec.get("project_id", "ARCH-001")
    storeys = [s for s in (spec.get("storeys") or []) if not s.get("is_roof")]
    if not storeys:
        return {"devices": [], "runs": [], "summary": {}}

    W_mm = int(spec["site"]["width_mm"])
    D_mm = int(spec["site"]["depth_mm"])
    max_gx, max_gy = _to_grid(W_mm), _to_grid(D_mm)
    shafts = spec.get("mep_shafts") or []
    riser_xy = (
        int(shafts[0]["rect_mm"][0] + shafts[0]["rect_mm"][2] * 0.5),
        int(shafts[0]["rect_mm"][1] + shafts[0]["rect_mm"][3] * 0.5),
    ) if shafts else (int(W_mm * 0.25), int(D_mm * 0.5))

    spaces_by_st = {}
    for sp in spec.get("spaces") or []:
        spaces_by_st.setdefault(sp["storey_id"], []).append(sp)

    devices = []
    runs = []
    d_seq = 0
    r_seq = 0

    def add_dev(sid, sp_id, kind, ifc_cls, work_code, unit, label, pos, size_mm=(160, 160, 80)):
        nonlocal d_seq
        d_seq += 1
        did = f"FIRE-{kind}-{sid}-{d_seq:03d}"
        devices.append({
            "id": did,
            "subsystem_id": "fire_alarm_exit",
            "storey_id": sid,
            "space_id": sp_id,
            "kind": kind,
            "ifc_class": ifc_cls,
            "work_code": work_code,
            "unit": unit,
            "label": label,
            "pos_mm": [round(float(v), 1) for v in pos],
            "size_mm": [int(v) for v in size_mm],
            "status": "VERIFIED",
            "ifc_guid": deterministic_ifc_guid(pid, f"SUBDEV:{did}"),
        })

    def add_run(sid, p1, p2, label="Cáp tín hiệu báo cháy chống cháy 2x1.5mm²"):
        nonlocal r_seq
        L = math.sqrt(sum((p2[i] - p1[i]) ** 2 for i in range(3)))
        if L < 20.0:
            return
        r_seq += 1
        rid = f"FIRERUN-{sid}-{r_seq:03d}"
        runs.append({
            "id": rid,
            "subsystem_id": "fire_alarm_exit",
            "storey_id": sid,
            "system": "FIRE_SIGNAL",
            "work_code": "FIRE_SIGNAL_CABLE_M",
            "diameter_mm": 20,
            "label": label,
            "start_mm": [round(float(v), 1) for v in p1],
            "end_mm": [round(float(v), 1) for v in p2],
            "length_mm": round(L, 1),
            "status": "VERIFIED",
            "ifc_guid": deterministic_ifc_guid(pid, f"SUBRUN:{rid}"),
        })

    # FACP Central Fire Alarm Panel on F1 near stair/entrance
    f1 = storeys[0]
    facp_pos = [min(W_mm - 350, max(350, riser_xy[0] + 500)), max(450, int(spec["site"].get("front_setback_mm", 0)) + 850), float(f1["elevation_mm"]) + 1500.0]
    add_dev(f1["id"], "", "FACP_PANEL", "IfcElectricDistributionBoard", "FIRE_FACP_PANEL_SET", "tủ",
            "Tủ trung tâm báo cháy FACP 8 kênh + ắc quy 24V", facp_pos, size_mm=(360, 140, 440))

    # Vertical fire signal riser across all occupied floors
    z_top_occ = float(storeys[-1]["elevation_mm"] + storeys[-1].get("height_mm", 3400) - 350)
    add_run(f1["id"], [riser_xy[0], riser_xy[1], float(f1["elevation_mm"]) + 1500.0],
            [riser_xy[0], riser_xy[1], z_top_occ], "Trục đứng tín hiệu báo cháy chống cháy 2x1.5mm²")

    heat_count = 0
    smoke_count = 0
    exit_count = 0

    for st in storeys:
        sid = st["id"]
        z_fl = float(st["elevation_mm"])
        h_st = float(st.get("height_mm", 3400))
        st_beams_f = [float((b.get("size_mm") or [200, 350])[1]) for b in (spec.get("beams") or []) if b.get("storey_id") == sid]
        max_bh_f = max(st_beams_f + [350.0])
        z_ceil = z_fl + h_st - 300.0
        z_tray = z_fl + h_st - max_bh_f - 45.0
        blocked = _column_obstacle_cells(spec, sid, clearance_mm=60)
        det_pts = []

        for sp in spaces_by_st.get(sid, []):
            k = sp.get("kind", "")
            if k in ("void", "courtyard", "balcony", "terrace", "wc"):
                continue
            rx, ry, rw, rd = [float(v) for v in sp["rect_mm"]]
            cx, cy = rx + 0.5 * rw, ry + 0.5 * rd
            is_kitchen = (k == "kitchen_dining") or _has_kitchen_fixture(spec, sp["id"]) or ("bếp" in str(sp.get("name", "")).lower())

            if is_kitchen:
                add_dev(sid, sp["id"], "HEAT_DETECTOR", "IfcSensor", "FIRE_DETECTOR_PC", "bộ",
                        "Đầu báo nhiệt gia tăng khu bếp (chống báo giả hơi nước)", [cx, cy, z_ceil], size_mm=(120, 120, 70))
                det_pts.append((int(cx), int(cy), z_ceil))
                heat_count += 1
            elif k == "stair_hall":
                add_dev(sid, sp["id"], "SMOKE_DETECTOR", "IfcSensor", "FIRE_DETECTOR_PC", "bộ",
                        "Đầu báo khói quang sảnh thang", [cx, cy, z_ceil], size_mm=(120, 120, 70))
                det_pts.append((int(cx), int(cy), z_ceil))
                smoke_count += 1
                # EXIT sign + Emergency twin-spot + Manual call point + Extinguisher per floor stair hall
                add_dev(sid, sp["id"], "EXIT_LIGHT", "IfcLightFixture", "FIRE_EXIT_EMERG_LIGHT_PC", "bộ",
                        f"Đèn chỉ dẫn EXIT thoát nạn {sid}", [rx + rw - 160.0, ry + 260.0, z_fl + 2300.0], size_mm=(340, 60, 160))
                add_dev(sid, sp["id"], "EMERG_LIGHT", "IfcLightFixture", "FIRE_EXIT_EMERG_LIGHT_PC", "bộ",
                        f"Đèn chiếu sáng sự cố lưu điện 120p {sid}", [rx + 180.0, cy, z_fl + 2350.0], size_mm=(260, 90, 220))
                add_dev(sid, sp["id"], "ALARM_BELL_MCP", "IfcAlarm", "FIRE_ALARM_BELL_BTN_SET", "bộ",
                        f"Tổ hợp chuông đèn + nút nhấn khẩn cấp {sid}", [rx + 180.0, ry + 260.0, z_fl + 1400.0], size_mm=(180, 90, 260))
                add_dev(sid, sp["id"], "EXTINGUISHER", "IfcFireSuppressionTerminal", "FIRE_EXTINGUISHER_SET", "bình",
                        f"Bình chữa cháy ABC 4kg + tiêu lệnh PCCC {sid}", [rx + 220.0, ry + rd - 240.0, z_fl + 450.0], size_mm=(160, 160, 520))
                det_pts.append((int(rx + 180.0), int(ry + 260.0), z_fl + 1400.0))
                exit_count += 2
            else:
                add_dev(sid, sp["id"], "SMOKE_DETECTOR", "IfcSensor", "FIRE_DETECTOR_PC", "bộ",
                        f"Đầu báo khói quang {sp.get('name', sp['id'])}", [cx, cy, z_ceil], size_mm=(120, 120, 70))
                det_pts.append((int(cx), int(cy), z_ceil))
                smoke_count += 1

        # Extra EXIT sign over F1 main street exit, offset clear of any front structural column
        if sid == f1["id"]:
            x_exit = float(W_mm) * 0.5
            y_exit = float(spec["site"].get("front_setback_mm", 0)) + 260.0
            for col in spec.get("columns") or []:
                if col.get("storey_id") != sid:
                    continue
                cx_c, cy_c = [float(v) for v in col["center_mm"][:2]]
                sw_c, sd_c = [float(v) for v in col["size_mm"][:2]]
                if abs(cy_c - y_exit) <= sd_c * 0.5 + 120.0 and abs(cx_c - x_exit) <= sw_c * 0.5 + 220.0:
                    cands = [cx_c - sw_c * 0.5 - 260.0, cx_c + sw_c * 0.5 + 260.0]
                    valid = [xc for xc in cands if 500.0 <= xc <= float(W_mm) - 500.0]
                    if valid:
                        x_exit = min(valid, key=lambda xc: abs(xc - float(W_mm) * 0.5))
                    break
            add_dev(sid, "", "EXIT_LIGHT", "IfcLightFixture", "FIRE_EXIT_EMERG_LIGHT_PC", "bộ",
                    "Đèn chỉ dẫn EXIT cửa thoát nạn chính T1", [x_exit, y_exit, z_fl + 2850.0], size_mm=(360, 60, 160))
            exit_count += 1

        # Daisy-chain fire signal conduit from riser to detectors
        if det_pts:
            cur_xy = riser_xy
            for px, py, pz in sorted(det_pts, key=lambda p: (p[1], p[0])):
                pts = _astar_2d_rectilinear(cur_xy, (px, py), blocked, max_gx, max_gy, turn_penalty=4)
                for i in range(len(pts) - 1):
                    add_run(sid, [pts[i][0], pts[i][1], z_tray], [pts[i + 1][0], pts[i + 1][1], z_tray])
                add_run(sid, [px, py, z_tray], [px, py, pz])
                cur_xy = (px, py)

    return {
        "devices": devices,
        "runs": runs,
        "summary": {
            "heat_detectors": heat_count,
            "smoke_detectors": smoke_count,
            "exit_and_emergency_lights": exit_count,
            "total_devices": len(devices),
            "cable_m": round(sum(r["length_mm"] for r in runs) / 1000.0, 2),
        },
    }
