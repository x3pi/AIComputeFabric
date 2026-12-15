"""3-Stage Stainless Grease Trap (Kitchen Wastewater) & Roof Inverter Booster Pump + Float Switch."""
from ..spec_schema import deterministic_ifc_guid


def synthesize(spec: dict, params: dict) -> dict:
    """Synthesize a 3-stage kitchen grease trap (when kitchen exists) and roof booster pump + water tank automation."""
    pid = spec.get("project_id", "ARCH-001")
    storeys = spec.get("storeys") or []
    occ_storeys = [s for s in storeys if not s.get("is_roof")]
    if not occ_storeys:
        return {"devices": [], "runs": [], "summary": {}}

    W_mm = int(spec["site"]["width_mm"])
    D_mm = int(spec["site"]["depth_mm"])
    top_st = storeys[-1]
    z_roof = float(top_st["elevation_mm"] + (0 if top_st.get("is_roof") else top_st.get("height_mm", 3400)))
    shafts = spec.get("mep_shafts") or []
    sh_x = float(shafts[0]["rect_mm"][0] + 250) if shafts else float(W_mm * 0.25)
    sh_y = float(shafts[0]["rect_mm"][1] + 200) if shafts else float(D_mm * 0.55)

    devices = []

    # 1. Grease Trap 3-Stage under Ground Kitchen
    kitchen_sp = next(
        (sp for sp in (spec.get("spaces") or []) if sp.get("kind") == "kitchen_dining" or "bếp" in str(sp.get("name", "")).lower()),
        None,
    )
    if kitchen_sp is not None or params.get("force_grease_trap"):
        ksid = kitchen_sp["storey_id"] if kitchen_sp else occ_storeys[0]["id"]
        if kitchen_sp:
            rx, ry, rw, rd = [float(v) for v in kitchen_sp["rect_mm"]]
            gx, gy = rx + 500.0, ry + rd - 550.0
        else:
            gx, gy = sh_x + 400.0, sh_y + 800.0
        devices.append({
            "id": "PLB-GREASE-TRAP-01",
            "subsystem_id": "grease_trap_booster",
            "storey_id": ksid,
            "space_id": kitchen_sp["id"] if kitchen_sp else "",
            "kind": "GREASE_TRAP",
            "ifc_class": "IfcInterceptor",
            "work_code": "PLUMB_GREASE_TRAP_SET",
            "unit": "bộ",
            "label": f"Bẫy tách mỡ Inox 304 3 ngăn ({int(params.get('volume_l', 120))}L) nhánh thoát bếp",
            "pos_mm": [round(gx, 1), round(gy, 1), 220.0],
            "size_mm": [700, 450, 420],
            "status": "VERIFIED",
            "ifc_guid": deterministic_ifc_guid(pid, "SUBDEV:PLB-GREASE-TRAP-01"),
        })

    # 2. Roof Inverter Booster Pump + Float Switch Automation (important for top-floor water pressure)
    devices.append({
        "id": "PLB-BOOSTER-PUMP-01",
        "subsystem_id": "grease_trap_booster",
        "storey_id": top_st["id"],
        "space_id": "",
        "kind": "BOOSTER_PUMP",
        "ifc_class": "IfcPump",
        "work_code": "PLUMB_BOOSTER_PUMP_SET",
        "unit": "bộ",
        "label": "Bơm tăng áp biến tần lắp mái + phao điện tự động bể ngầm/bể mái",
        "pos_mm": [round(min(W_mm - 450.0, sh_x + 450.0), 1), round(min(D_mm - 500.0, sh_y + 450.0), 1), z_roof + 260.0],
        "size_mm": [420, 320, 380],
        "status": "VERIFIED",
        "ifc_guid": deterministic_ifc_guid(pid, "SUBDEV:PLB-BOOSTER-PUMP-01"),
    })

    return {
        "devices": devices,
        "runs": [],
        "summary": {
            "has_grease_trap": any(d["kind"] == "GREASE_TRAP" for d in devices),
            "has_booster_pump": True,
        },
    }
