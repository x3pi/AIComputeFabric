"""Universal Elderly Accessibility & Assisted-Safety Subsystem (`universal_elderly_access.py` — QCVN 10:2014/BXD).

Synthesizes 3D BIM + IFC4 + QTO/BOQ safety & comfort equipment for seniors and multi-generational living:
  - Stainless-steel L-shaped WC grab bars & fold-down shower seats in every bathroom,
  - IP65 waterproof SOS emergency call / pull-cord buttons beside elderly beds and inside every WC,
  - Central family care chime / smartphone alert panel (`ACC-CARE-PANEL`) on F1,
  - Motion-activated warm 2700K low-level skirting night-guide LEDs (+0.30m) from bedrooms to WCs.
"""
import math
from ..spec_schema import deterministic_ifc_guid


def synthesize(spec: dict, params: dict) -> dict:
    pid = spec.get("project_id", "ARCH-001")
    storeys = [s for s in (spec.get("storeys") or []) if not s.get("is_roof")]
    if not storeys:
        return {"devices": [], "runs": [], "summary": {}}

    W_mm = int(spec["site"]["width_mm"])
    spaces_by_st = {}
    for sp in spec.get("spaces") or []:
        spaces_by_st.setdefault(sp["storey_id"], []).append(sp)

    devices = []
    runs = []
    d_seq = 0
    r_seq = 0

    def add_dev(sid, sp_id, kind, ifc_cls, work_code, unit, label, pos, size_mm=(160, 120, 160), spec_txt=""):
        nonlocal d_seq
        d_seq += 1
        did = f"ACC-{kind}-{sid}-{d_seq:03d}"
        devices.append({
            "id": did,
            "subsystem_id": "universal_elderly_access",
            "storey_id": sid,
            "space_id": sp_id,
            "kind": kind,
            "ifc_class": ifc_cls,
            "work_code": work_code,
            "unit": unit,
            "label": label,
            "spec": spec_txt,
            "pos_mm": [round(float(v), 1) for v in pos],
            "size_mm": [int(v) for v in size_mm],
            "status": "VERIFIED",
            "ifc_guid": deterministic_ifc_guid(pid, f"SUBDEV:{did}"),
        })
        return did

    def add_run(sid, p1, p2, label="Cáp tín hiệu chuông gọi khẩn cấp SOS 24VDC 2x1.0mm²"):
        nonlocal r_seq
        L = math.sqrt(sum((p2[i] - p1[i]) ** 2 for i in range(3)))
        if L < 20.0:
            return
        r_seq += 1
        rid = f"ACCRUN-{sid}-{r_seq:03d}"
        runs.append({
            "id": rid,
            "subsystem_id": "universal_elderly_access",
            "storey_id": sid,
            "system": "ELV_DATA",
            "work_code": "ELV_CAT6_CABLE_M",
            "diameter_mm": 20,
            "label": label,
            "cable_spec": label,
            "start_mm": [round(float(v), 1) for v in p1],
            "end_mm": [round(float(v), 1) for v in p2],
            "length_mm": round(L, 1),
            "status": "VERIFIED",
            "ifc_guid": deterministic_ifc_guid(pid, f"SUBRUN:{rid}"),
        })

    f1 = storeys[0]
    panel_pos = [min(W_mm - 300, 1250), int(spec["site"].get("front_setback_mm", 0)) + 1600, float(f1["elevation_mm"]) + 1350.0]
    add_dev(
        f1["id"], "", "CARE_ALERT_PANEL", "IfcCommunicationsAppliance",
        "ELDERLY_SOS_PANEL_SET", "bộ",
        "Bộ trung tâm báo gọi hỗ trợ khẩn cấp SOS người cao tuổi (chuông màn hình + báo qua điện thoại)",
        panel_pos, size_mm=(260, 65, 190),
        spec_txt="Nguồn 24VDC có pin lưu điện 24h, kết nối Wi-Fi/4G báo tin nhắn tức thời cho con cháu",
    )

    grab_count = 0
    sos_count = 0
    night_led_count = 0

    for st in storeys:
        sid = st["id"]
        z_fl = float(st["elevation_mm"])
        h_st = float(st.get("height_mm", 3500))
        z_tray = z_fl + h_st - 300.0
        sos_pts = []

        for sp in spaces_by_st.get(sid, []):
            k = sp.get("kind", "")
            rx, ry, rw, rd = [float(v) for v in sp["rect_mm"]]
            cx, cy = rx + 0.5 * rw, ry + 0.5 * rd

            if k == "wc":
                # 1) L-shaped Stainless Steel Grab Bar + Fold-down Shower Bench (QCVN 10:2014/BXD: +750mm)
                add_dev(
                    sid, sp["id"], "WC_GRAB_BAR_SET", "IfcSanitaryTerminal",
                    "ELDERLY_WC_GRABBAR_SEAT_SET", "bộ",
                    f"Bộ thanh vịn Inox 304 chữ L chống trượt & ghế tắm gập gắn tường ({sp.get('name', sid)})",
                    [rx + 140.0, cy, z_fl + 760.0], size_mm=(90, 680, 620),
                    spec_txt="Inox SUS304 nhám chống trơn Ø32 chịu tải 150kg + ghế tắm nhựa ABS kháng khuẩn gập gọn (QCVN 10:2014/BXD)",
                )
                grab_count += 1
                # 2) Waterproof IP65 SOS Pull-Cord Button at +650mm (reachable even from floor level!)
                s_pos = [rx + rw - 140.0, cy, z_fl + 650.0]
                add_dev(
                    sid, sp["id"], "SOS_PULL_CORD", "IfcAlarm",
                    "ELDERLY_SOS_CALL_BTN_PC", "bộ",
                    f"Nút nhấn & dây giật khẩn cấp SOS chống nước IP65 trong WC ({sp.get('name', sid)})",
                    s_pos, size_mm=(90, 45, 130),
                    spec_txt="Chuẩn kín nước IP65, dây giật đỏ dài tới cao độ +0.15m sát sàn phòng trường hợp trượt ngã",
                )
                sos_pts.append(s_pos)
                sos_count += 1

            elif k in ("bedroom", "living"):
                # Bedside SOS Call Button (+750mm) & Low-level Motion Night-Guide LED (+300mm, 2700K amber)
                if k == "bedroom" or sid == "F1":
                    b_pos = [rx + 150.0, cy - min(900.0, rd * 0.22), z_fl + 750.0]
                    add_dev(
                        sid, sp["id"], "SOS_BEDSIDE_BTN", "IfcAlarm",
                        "ELDERLY_SOS_CALL_BTN_PC", "bộ",
                        f"Nút gọi hỗ trợ khẩn cấp đầu giường / sofa ({sp.get('name', sid)})",
                        b_pos, size_mm=(90, 40, 90),
                        spec_txt="Nút nhấn dạ quang cỡ lớn dễ thao tác ban đêm cho người lớn tuổi",
                    )
                    sos_pts.append(b_pos)
                    sos_count += 1

                n_pos = [rx + rw - 130.0, ry + 320.0, z_fl + 300.0]
                add_dev(
                    sid, sp["id"], "NIGHT_GUIDE_LED", "IfcLightFixture",
                    "ELDERLY_NIGHT_SENSOR_LED_PC", "bộ",
                    f"Đèn LED âm chân tường cảm biến chuyển động dẫn hướng ban đêm ({sp.get('name', sid)})",
                    n_pos, size_mm=(120, 45, 75),
                    spec_txt="Cảm biến hồng ngoại PIR tự sáng dịu 2W (2700K chống lóa mắt) khi bước xuống giường ban đêm",
                )
                night_led_count += 1

        # Connect SOS call points back to F1 care panel via ceiling low-voltage trunk
        hub_xy = [panel_pos[0], panel_pos[1]]
        if sid != f1["id"]:
            add_run(sid, [hub_xy[0], hub_xy[1], float(f1["elevation_mm"]) + 1350.0], [hub_xy[0], hub_xy[1], z_tray])
        for sp_pt in sos_pts:
            add_run(sid, [sp_pt[0], sp_pt[1], sp_pt[2]], [sp_pt[0], sp_pt[1], z_tray])
            add_run(sid, [sp_pt[0], sp_pt[1], z_tray], [hub_xy[0], sp_pt[1], z_tray])
            add_run(sid, [hub_xy[0], sp_pt[1], z_tray], [hub_xy[0], hub_xy[1], z_tray])

    return {
        "devices": devices,
        "runs": runs,
        "summary": {
            "wc_grab_bar_sets": grab_count,
            "sos_emergency_buttons": sos_count,
            "night_guide_sensor_leds": night_led_count,
            "ground_floor_has_bedroom": any(sp.get("storey_id") == "F1" and sp.get("kind") == "bedroom" for sp in (spec.get("spaces") or [])),
        },
    }

