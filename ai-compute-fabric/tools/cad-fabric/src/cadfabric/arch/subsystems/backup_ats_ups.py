"""Backup Power Subsystem: Automatic Transfer Switch (ATS) / Online UPS for Critical Loads (Fire, POS, Medical, Server)."""
from ..spec_schema import deterministic_ifc_guid


def synthesize(spec: dict, params: dict) -> dict:
    """Place an ATS / Online UPS backup cabinet next to MSB-MAIN on F1."""
    pid = spec.get("project_id", "ARCH-001")
    occ_storeys = [s for s in (spec.get("storeys") or []) if not s.get("is_roof")]
    if not occ_storeys:
        return {"devices": [], "runs": [], "summary": {}}

    f1 = occ_storeys[0]
    msb = next((p for p in (spec.get("elec_panels") or []) if "MSB" in p.get("id", "")), None)
    if msb:
        px, py, pz = msb["pos_mm"]
        pos = [float(px) + 520.0, float(py), float(f1["elevation_mm"]) + 1150.0]
    else:
        pos = [750.0, float(spec["site"].get("front_setback_mm", 0)) + 900.0, float(f1["elevation_mm"]) + 1150.0]

    mode = str(params.get("mode") or "ats_ups_priority")
    devices = [
        {
            "id": "BKP-ATS-UPS-F1-01",
            "subsystem_id": "backup_ats_ups",
            "storey_id": f1["id"],
            "space_id": "",
            "kind": "BACKUP_ATS_UPS",
            "ifc_class": "IfcElectricDistributionBoard",
            "work_code": "BACKUP_ATS_UPS_SET",
            "unit": "hệ",
            "label": "Tủ chuyển nguồn tự động ATS & UPS Online cho tải ưu tiên (PCCC, POS, Camera, Chiếu sáng khẩn)",
            "pos_mm": [round(v, 1) for v in pos],
            "size_mm": [480, 260, 620],
            "status": "VERIFIED",
            "ifc_guid": deterministic_ifc_guid(pid, "SUBDEV:BKP-ATS-UPS-F1-01"),
        }
    ]
    return {"devices": devices, "runs": [], "summary": {"mode": mode}}
