"""Commercial Kitchen Exhaust Hood + Roof Exhaust Duct & Fresh Make-Up Air Fan (TCVN 5687:2024)."""
import math
from ..spec_schema import deterministic_ifc_guid


def synthesize(spec: dict, params: dict) -> dict:
    """Synthesize commercial kitchen stainless hood(s), vertical exhaust duct rising to roof fan, and fresh-air supply fan."""
    pid = spec.get("project_id", "ARCH-001")
    storeys = spec.get("storeys") or []
    occ_storeys = [s for s in storeys if not s.get("is_roof")]
    if not occ_storeys:
        return {"devices": [], "runs": [], "summary": {}}

    W_mm = int(spec["site"]["width_mm"])
    D_mm = int(spec["site"]["depth_mm"])
    top_st = storeys[-1]
    z_roof = float(top_st["elevation_mm"] + (0 if top_st.get("is_roof") else top_st.get("height_mm", 3400)))
    st_map = {s["id"]: s for s in storeys}

    # Find kitchen spaces / commercial kitchen fixtures
    kitchen_spaces = []
    for sp in spec.get("spaces") or []:
        if sp.get("kind") == "kitchen_dining" or "bếp" in str(sp.get("name", "")).lower():
            kitchen_spaces.append(sp)

    devices = []
    runs = []
    d_seq = 0
    r_seq = 0

    def add_dev(sid, sp_id, kind, ifc_cls, work_code, unit, label, pos, size_mm):
        nonlocal d_seq
        d_seq += 1
        did = f"HVAC-{kind}-{sid}-{d_seq:03d}"
        devices.append({
            "id": did,
            "subsystem_id": "hvac_exhaust",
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

    def add_duct(sid, p1, p2, diam_mm=300, label="Ống gió tôn mạ kẽm / Inox hút mùi lên mái"):
        nonlocal r_seq
        L = math.sqrt(sum((p2[i] - p1[i]) ** 2 for i in range(3)))
        if L < 50.0:
            return
        r_seq += 1
        rid = f"DUCT-{sid}-{r_seq:03d}"
        runs.append({
            "id": rid,
            "subsystem_id": "hvac_exhaust",
            "storey_id": sid,
            "system": "HVAC_DUCT",
            "ifc_class": "IfcDuctSegment",
            "work_code": "HVAC_EXHAUST_DUCT_M",
            "diameter_mm": int(diam_mm),
            "label": label,
            "start_mm": [round(float(v), 1) for v in p1],
            "end_mm": [round(float(v), 1) for v in p2],
            "length_mm": round(L, 1),
            "status": "VERIFIED",
            "ifc_guid": deterministic_ifc_guid(pid, f"SUBRUN:{rid}"),
        })

    # Place commercial exhaust hood(s) for ground-floor / primary kitchen
    if kitchen_spaces:
        ksp = kitchen_spaces[0]
        ksid = ksp["storey_id"]
        kst = st_map.get(ksid, occ_storeys[0])
        rx, ry, rw, rd = [float(v) for v in ksp["rect_mm"]]
        z_fl = float(kst["elevation_mm"])
        h_st = float(kst.get("height_mm", 3600))
        hood_x = rx + 650.0
        hood_y = ry + 0.5 * rd
        hood_z = z_fl + 2150.0
        add_dev(ksid, ksp["id"], "KITCHEN_HOOD", "IfcAirTerminalBox", "KITCHEN_HOOD_INOX_SET", "bộ",
                "Chụp hút mùi bếp Inox 304 kèm phin lọc mỡ & đèn chịu nhiệt",
                [hood_x, hood_y, hood_z], size_mm=(900, min(2200, int(rd * 0.55)), 550))

        # Route horizontal duct clear of beams & ceiling cove into exhaust/MEP shaft -> vertical riser up to roof centrifugal fan
        shafts_k = spec.get("mep_shafts") or []
        ex_sh = next((s for s in shafts_k if "EXHAUST" in str(s.get("id", "")).upper()), None) or (shafts_k[0] if shafts_k else None)
        if ex_sh and ex_sh.get("rect_mm"):
            sr = [float(v) for v in ex_sh["rect_mm"][:4]]
            rear_x = sr[0] + sr[2] * 0.5
            rear_y = sr[1] + sr[3] * 0.5
        else:
            rear_x = rx + 260.0
            rear_y = ry + rd - 240.0
        st_beams_h = [float((b.get("size_mm") or [200, 350])[1]) for b in (spec.get("beams") or []) if b.get("storey_id") == ksid]
        max_bh_k = max(st_beams_h + [350.0])
        z_plenum = max(z_fl + 2450.0, z_fl + h_st - max_bh_k - 340.0)
        add_duct(ksid, [hood_x, hood_y, hood_z + 250.0], [hood_x, hood_y, z_plenum], 300, "Ống nối chụp hút mùi lên trần kỹ thuật")
        add_duct(ksid, [hood_x, hood_y, z_plenum], [rear_x, rear_y, z_plenum], 300, "Ống gió ngang hút mùi bếp Inox Ø300")
        add_duct(ksid, [rear_x, rear_y, z_plenum], [rear_x, rear_y, z_roof + 650.0], 300, "Trục ống gió đứng hút mùi bếp lên mái Ø300")
        add_dev(top_st["id"], "", "ROOF_EXHAUST_FAN", "IfcFan", "HVAC_INLINE_FAN_SET", "bộ",
                "Quạt hút ly tâm lắp mái xử lý mùi bếp (kèm tiêu âm & van 1 chiều)",
                [rear_x, rear_y, z_roof + 750.0], size_mm=(550, 550, 500))

    # Fresh make-up air / ventilation fan for occupied floors (TCVN 5687:2024)
    shafts = spec.get("mep_shafts") or []
    fa_x = float(shafts[0]["rect_mm"][0] + shafts[0]["rect_mm"][2] * 0.5) if shafts else float(W_mm - 450)
    fa_y = float(shafts[0]["rect_mm"][1] + shafts[0]["rect_mm"][3] * 0.25) if shafts else float(D_mm * 0.5)
    add_dev(top_st["id"], "", "FRESH_AIR_FAN", "IfcFan", "HVAC_INLINE_FAN_SET", "bộ",
            "Quạt cấp gió tươi (Fresh Air / HRV) bổ sung oxy cho các tầng",
            [fa_x, fa_y, z_roof + 500.0], size_mm=(480, 480, 420))
    add_duct(occ_storeys[0]["id"], [fa_x, fa_y, float(occ_storeys[0]["elevation_mm"]) + 2800.0],
             [fa_x, fa_y, z_roof + 420.0], 200, "Trục ống gió tươi cấp xuống các tầng Ø200")

    return {
        "devices": devices,
        "runs": runs,
        "summary": {
            "has_kitchen_hood": bool(kitchen_spaces),
            "duct_m": round(sum(r["length_mm"] for r in runs) / 1000.0, 2),
            "fans": sum(1 for d in devices if "FAN" in d["kind"]),
        },
    }
