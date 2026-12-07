"""Direct Lightning Protection (ESE/Franklin Rod, M50 Down Conductor) & Dedicated Earthing Pit (R <= 4 Ohm, TCVN 9385:2012)."""
from ..spec_schema import deterministic_ifc_guid


def synthesize(spec: dict, params: dict) -> dict:
    """Place roof lightning air terminal, vertical down conductor along exterior shaft/corner, and ground earthing pit."""
    pid = spec.get("project_id", "ARCH-001")
    storeys = spec.get("storeys") or []
    if not storeys:
        return {"devices": [], "runs": [], "summary": {}}

    W_mm = int(spec["site"]["width_mm"])
    D_mm = int(spec["site"]["depth_mm"])
    rear_sb = int(spec["site"].get("rear_setback_mm", 0))
    y_b1 = D_mm - rear_sb

    f1 = storeys[0]
    top_st = storeys[-1]
    z_roof = float(top_st["elevation_mm"] + (0 if top_st.get("is_roof") else top_st.get("height_mm", 3400)))
    rod_x = int(W_mm * 0.5)
    rod_y = int((int(spec["site"].get("front_setback_mm", 0)) + y_b1) * 0.5)
    down_x = W_mm - 160
    down_y = y_b1 - 160

    devices = [
        {
            "id": "LTG-ROD-ROOF-01",
            "subsystem_id": "lightning_earthing",
            "storey_id": top_st["id"],
            "space_id": "",
            "kind": "LIGHTNING_ROD",
            "ifc_class": "IfcProtectiveDevice",
            "work_code": "LIGHTNING_ROD_ESE_SET",
            "unit": "hệ",
            "label": "Kim thu sét mái (ESE) + cột đỡ Inox D42 cao 3m",
            "pos_mm": [float(rod_x), float(rod_y), z_roof + 1500.0],
            "size_mm": [180, 180, 3000],
            "status": "VERIFIED",
            "ifc_guid": deterministic_ifc_guid(pid, "SUBDEV:LTG-ROD-ROOF-01"),
        },
        {
            "id": "LTG-EARTH-PIT-01",
            "subsystem_id": "lightning_earthing",
            "storey_id": f1["id"],
            "space_id": "",
            "kind": "EARTHING_PIT",
            "ifc_class": "IfcProtectiveDevice",
            "work_code": "EARTHING_PIT_SET",
            "unit": "hệ",
            "label": "Bãi cọc tiếp địa đồng mạ 6 cọc + GEM & hộp kiểm tra (R <= 4 Ohm)",
            "pos_mm": [float(down_x - 200), float(min(D_mm - 250, y_b1 + 350)), -150.0],
            "size_mm": [400, 400, 300],
            "status": "VERIFIED",
            "ifc_guid": deterministic_ifc_guid(pid, "SUBDEV:LTG-EARTH-PIT-01"),
        },
    ]

    runs = [
        {
            "id": "LTGRUN-ROOF-01",
            "subsystem_id": "lightning_earthing",
            "storey_id": top_st["id"],
            "system": "LIGHTNING",
            "work_code": "LIGHTNING_DOWN_CONDUCTOR_M",
            "diameter_mm": 25,
            "label": "Cáp đồng thoát sét M50 trên mái",
            "start_mm": [float(rod_x), float(rod_y), z_roof + 250.0],
            "end_mm": [float(down_x), float(down_y), z_roof + 250.0],
            "length_mm": round(((down_x - rod_x) ** 2 + (down_y - rod_y) ** 2) ** 0.5, 1),
            "status": "VERIFIED",
            "ifc_guid": deterministic_ifc_guid(pid, "SUBRUN:LTGRUN-ROOF-01"),
        },
        {
            "id": "LTGRUN-DOWN-01",
            "subsystem_id": "lightning_earthing",
            "storey_id": f1["id"],
            "system": "LIGHTNING",
            "work_code": "LIGHTNING_DOWN_CONDUCTOR_M",
            "diameter_mm": 25,
            "label": "Cáp đồng thoát sét M50 dọc biên nhà xuống hố tiếp địa",
            "start_mm": [float(down_x), float(down_y), z_roof + 250.0],
            "end_mm": [float(down_x), float(down_y), -150.0],
            "length_mm": round(z_roof + 400.0, 1),
            "status": "VERIFIED",
            "ifc_guid": deterministic_ifc_guid(pid, "SUBRUN:LTGRUN-DOWN-01"),
        },
    ]

    return {
        "devices": devices,
        "runs": runs,
        "summary": {
            "target_resistance_ohm": float(params.get("target_ohm", 4.0)),
            "conductor_m": round(sum(r["length_mm"] for r in runs) / 1000.0, 2),
        },
    }
