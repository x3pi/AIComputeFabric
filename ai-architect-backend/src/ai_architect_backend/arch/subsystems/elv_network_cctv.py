"""Extra-Low Voltage (ELV) Subsystem: Network Rack + PoE Switch, Ceiling Wi-Fi 6 APs, PoE CCTV Cameras & BGM/PA Speakers."""
import math
from ..mep_router import _astar_2d_rectilinear, _column_obstacle_cells, _to_grid
from ..spec_schema import deterministic_ifc_guid


def synthesize(spec: dict, params: dict) -> dict:
    """Synthesize central 6U-9U ELV Network Rack, per-storey Wi-Fi AP, CCTV cameras, optional BGM speakers, and Cat6 runs."""
    pid = spec.get("project_id", "ARCH-001")
    occ_storeys = [s for s in (spec.get("storeys") or []) if not s.get("is_roof")]
    if not occ_storeys:
        return {"devices": [], "runs": [], "summary": {}}

    W_mm = int(spec["site"]["width_mm"])
    D_mm = int(spec["site"]["depth_mm"])
    max_gx, max_gy = _to_grid(W_mm), _to_grid(D_mm)
    shafts = spec.get("mep_shafts") or []
    riser_xy = (
        int(shafts[0]["rect_mm"][0] + shafts[0]["rect_mm"][2] * 0.5),
        int(shafts[0]["rect_mm"][1] + shafts[0]["rect_mm"][3] * 0.5),
    ) if shafts else (int(W_mm * 0.30), int(D_mm * 0.50))

    btype = str(spec.get("typology_id") or spec.get("building_type") or "townhouse").lower()
    want_bgm = bool(params.get("bgm_speakers", btype in ("fnb_shophouse", "restaurant", "cafe", "office", "kindergarten", "mini_hotel")))

    spaces_by_st = {}
    for sp in spec.get("spaces") or []:
        spaces_by_st.setdefault(sp["storey_id"], []).append(sp)

    devices = []
    runs = []
    d_seq = 0
    r_seq = 0

    def add_dev(sid, sp_id, kind, ifc_cls, work_code, unit, label, pos, size_mm):
        nonlocal d_seq
        d_seq += 1
        did = f"ELV-{kind}-{sid}-{d_seq:03d}"
        devices.append({
            "id": did,
            "subsystem_id": "elv_network_cctv",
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

    def add_run(sid, p1, p2, label="Ống Ø20 + Cáp mạng đồng Cat6 UTP"):
        nonlocal r_seq
        L = math.sqrt(sum((p2[i] - p1[i]) ** 2 for i in range(3)))
        if L < 20.0:
            return
        r_seq += 1
        rid = f"ELVRUN-{sid}-{r_seq:03d}"
        runs.append({
            "id": rid,
            "subsystem_id": "elv_network_cctv",
            "storey_id": sid,
            "system": "ELV_DATA",
            "work_code": "ELV_CAT6_CABLE_M",
            "diameter_mm": 20,
            "label": label,
            "start_mm": [round(float(v), 1) for v in p1],
            "end_mm": [round(float(v), 1) for v in p2],
            "length_mm": round(L, 1),
            "status": "VERIFIED",
            "ifc_guid": deterministic_ifc_guid(pid, f"SUBRUN:{rid}"),
        })

    # Central Rack on F1
    f1 = occ_storeys[0]
    rack_x = min(W_mm - 350, max(350, riser_xy[0] + 350))
    rack_y = max(500, riser_xy[1] - 400)
    add_dev(f1["id"], "", "NET_RACK", "IfcCommunicationsAppliance", "ELV_RACK_SWITCH_SET", "tủ",
            "Tủ Rack mạng 6U-9U + Switch PoE 16P + Router & NVR", [rack_x, rack_y, float(f1["elevation_mm"]) + 1900.0], size_mm=(550, 400, 480))

    z_top = float(occ_storeys[-1]["elevation_mm"] + occ_storeys[-1].get("height_mm", 3400) - 380)
    add_run(f1["id"], [riser_xy[0], riser_xy[1], float(f1["elevation_mm"]) + 1900.0],
            [riser_xy[0], riser_xy[1], z_top], "Trục đứng cáp mạng Cat6 & PoE lên các tầng")

    wifi_n, cctv_n, bgm_n = 0, 0, 0

    for idx, st in enumerate(occ_storeys):
        sid = st["id"]
        z_fl = float(st["elevation_mm"])
        h_st = float(st.get("height_mm", 3400))
        z_ceil = z_fl + h_st - 130.0
        z_tray = z_fl + h_st - 360.0
        blocked = _column_obstacle_cells(spec, sid, clearance_mm=60)
        pts = []

        # 1 Wi-Fi 6 Ceiling AP per floor (centered in front/main hall)
        main_sps = [sp for sp in spaces_by_st.get(sid, []) if sp.get("kind") not in ("void", "courtyard", "wc", "balcony", "terrace")]
        if main_sps:
            sp0 = main_sps[0]
            rx, ry, rw, rd = [float(v) for v in sp0["rect_mm"]]
            ap_pos = [rx + 0.5 * rw, ry + 0.5 * rd, z_ceil]
            add_dev(sid, sp0["id"], "WIFI_AP", "IfcCommunicationsAppliance", "ELV_WIFI_AP_PC", "bộ",
                    f"Bộ phát Wi-Fi 6 ốp trần PoE {sid}", ap_pos, size_mm=(190, 190, 55))
            pts.append((int(ap_pos[0]), int(ap_pos[1]), z_ceil))
            wifi_n += 1

            # PoE CCTV Camera monitoring entrance/hall
            cam_pos = [rx + 260.0, ry + 260.0, z_fl + h_st - 260.0]
            add_dev(sid, sp0["id"], "CCTV_POE", "IfcCommunicationsAppliance", "ELV_CCTV_POE_PC", "bộ",
                    f"Camera IP PoE 4MP giám sát {sid}", cam_pos, size_mm=(130, 180, 110))
            pts.append((int(cam_pos[0]), int(cam_pos[1]), cam_pos[2]))
            cctv_n += 1

            # Extra street-facing outdoor CCTV on F1
            if idx == 0:
                ext_cam = [W_mm - 320.0, float(spec["site"].get("front_setback_mm", 0)) + 120.0, z_fl + 3100.0]
                add_dev(sid, sp0["id"], "CCTV_POE", "IfcCommunicationsAppliance", "ELV_CCTV_POE_PC", "bộ",
                        "Camera IP PoE ngoài trời mặt tiền & bãi xe T1", ext_cam, size_mm=(140, 220, 120))
                pts.append((int(ext_cam[0]), int(ext_cam[1]), ext_cam[2]))
                cctv_n += 1

            # BGM / PA ceiling speakers for commercial/public spaces
            if want_bgm:
                for sp in main_sps[:2]:
                    srx, sry, srw, srd = [float(v) for v in sp["rect_mm"]]
                    if (srw * srd) * 1e-6 >= 10.0:
                        spk_pos = [srx + 0.35 * srw, sry + 0.65 * srd, z_ceil]
                        add_dev(sid, sp["id"], "BGM_SPEAKER", "IfcAudioVisualAppliance", "ELV_BGM_SPEAKER_PC", "bộ",
                                f"Loa âm trần BGM/PA {sp.get('name', sp['id'])}", spk_pos, size_mm=(180, 180, 80))
                        pts.append((int(spk_pos[0]), int(spk_pos[1]), z_ceil))
                        bgm_n += 1

        if pts:
            cur_xy = riser_xy
            for px, py, pz in sorted(pts, key=lambda p: (p[1], p[0])):
                path = _astar_2d_rectilinear(cur_xy, (px, py), blocked, max_gx, max_gy, turn_penalty=4)
                for i in range(len(path) - 1):
                    add_run(sid, [path[i][0], path[i][1], z_tray], [path[i + 1][0], path[i + 1][1], z_tray])
                add_run(sid, [px, py, z_tray], [px, py, pz])
                cur_xy = (px, py)

    return {
        "devices": devices,
        "runs": runs,
        "summary": {
            "wifi_aps": wifi_n,
            "cctv_cameras": cctv_n,
            "bgm_speakers": bgm_n,
            "cat6_m": round(sum(r["length_mm"] for r in runs) / 1000.0, 2),
        },
    }
