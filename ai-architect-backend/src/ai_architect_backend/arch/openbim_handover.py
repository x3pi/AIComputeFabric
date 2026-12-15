"""OpenBIM handover exporters: COBie Spreadsheet (`COBie_Handover.xlsx`) and BCF 2.1 (`QA_Issues.bcfzip`)."""
from __future__ import annotations

import datetime as _dt
import html
import os
import uuid
import zipfile
from typing import Any

import openpyxl
from openpyxl.styles import Font, PatternFill

COBIE_SHEETS: list[tuple[str, list[str]]] = [
    ("Instruction", ["Title", "Version", "Release", "Status", "Region", "Description"]),
    ("Contact", ["Email", "CreatedBy", "CreatedOn", "Category", "Company", "Department", "Role"]),
    ("Facility", ["Name", "CreatedBy", "CreatedOn", "Category", "ProjectName", "SiteName", "LinearUnits", "AreaUnits", "VolumeUnits", "CurrencyUnit"]),
    ("Floor", ["Name", "CreatedBy", "CreatedOn", "Category", "ExtSystem", "ExtObject", "ExtIdentifier", "Description", "Elevation", "Height"]),
    ("Space", ["Name", "CreatedBy", "CreatedOn", "Category", "FloorName", "Description", "ExtSystem", "ExtObject", "ExtIdentifier", "UsableHeight", "GrossArea", "NetArea"]),
    ("Zone", ["Name", "CreatedBy", "CreatedOn", "Category", "SpaceNames", "ExtSystem", "Description"]),
    ("Type", ["Name", "CreatedBy", "CreatedOn", "Category", "Description", "AssetType", "Manufacturer", "ModelNumber", "WarrantyDurationParts", "ExpectedLife"]),
    ("Component", ["Name", "CreatedBy", "CreatedOn", "TypeName", "Space", "Description", "ExtSystem", "ExtObject", "ExtIdentifier", "SerialNumber", "InstallationDate"]),
    ("System", ["Name", "CreatedBy", "CreatedOn", "Category", "ComponentNames", "ExtSystem", "Description"]),
    ("Attribute", ["Name", "CreatedBy", "CreatedOn", "Category", "SheetName", "RowName", "Value", "Unit", "ExtSystem", "Description"]),
]


def _iso_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def export_cobie_xlsx(spec: dict[str, Any], qto_data: dict[str, Any] | None, out_xlsx_path: str) -> dict[str, Any]:
    """Export a structured 10-sheet COBie v2.4 handover workbook from `spec` and optional `qto_data`."""
    os.makedirs(os.path.dirname(os.path.abspath(out_xlsx_path)), exist_ok=True)
    wb = openpyxl.Workbook()
    # Remove default sheet after creating first named sheet
    default_ws = wb.active

    now_s = _iso_now()
    creator = "kts@ai-architect.local"
    pid = str(spec.get("project_id") or "AA-PROJ")
    proj_name = str(spec.get("name") or pid)
    site = spec.get("site") or {}

    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF", size=10)

    ws_map: dict[str, Any] = {}
    for idx, (sheet_name, headers) in enumerate(COBIE_SHEETS):
        ws = wb.create_sheet(title=sheet_name) if idx > 0 else default_ws
        ws.title = sheet_name
        ws.append(headers)
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
        ws.freeze_panes = "A2"
        ws_map[sheet_name] = ws

    # 1. Instruction & Contact & Facility
    ws_map["Instruction"].append(["AI Architect OpenBIM COBie", "2.4", "IFC4", "Design", "VN-TCVN", f"Hồ sơ bàn giao công trình {proj_name}"])
    ws_map["Contact"].append([creator, creator, now_s, "Architect", "AI Architect Studio", "Architecture & BIM", "Lead Architect"])
    ws_map["Facility"].append([
        proj_name, creator, now_s, "Residential Building", proj_name,
        str(site.get("name") or "Khu đất xây dựng"), "millimeters", "squaremeters", "cubicmeters", "VND",
    ])

    # 2. Floor
    storey_by_id = {}
    for st in spec.get("storeys") or []:
        sid = str(st.get("id") or "")
        storey_by_id[sid] = st
        ws_map["Floor"].append([
            str(st.get("name") or sid),
            creator,
            now_s,
            "Roof" if st.get("is_roof") else "Floor",
            "AI-Architect-IFC4",
            "IfcBuildingStorey",
            str(st.get("ifc_guid") or sid),
            f"Tầng {sid}",
            round(float(st.get("elevation_mm") or 0.0) / 1000.0, 3),
            round(float(st.get("height_mm") or 3400.0) / 1000.0, 3),
        ])

    # 3. Space & Zone grouping
    spaces_by_floor: dict[str, list[str]] = {}
    zones: dict[str, list[str]] = {}
    for sp in spec.get("spaces") or []:
        if sp.get("kind") == "void":
            continue
        sid = str(sp.get("storey_id") or "F1")
        st = storey_by_id.get(sid) or {}
        fl_name = str(st.get("name") or sid)
        sp_name = str(sp.get("name") or sp.get("id") or "Space")
        rect = sp.get("rect_mm") or [0, 0, 1000, 1000]
        area_m2 = round((float(rect[2]) * float(rect[3])) / 1e6, 2) if len(rect) >= 4 else 0.0
        usable_h = round(float(sp.get("height_mm") or max(2400, int(st.get("height_mm") or 3400) - 250)) / 1000.0, 3)
        ws_map["Space"].append([
            sp_name, creator, now_s, str(sp.get("kind") or "room"), fl_name,
            f"{sp_name} ({sid})", "AI-Architect-IFC4", "IfcSpace",
            str(sp.get("ifc_guid") or sp.get("id") or sp_name), usable_h, area_m2, round(area_m2 * 0.94, 2),
        ])
        spaces_by_floor.setdefault(sid, []).append(sp_name)
        kind_z = str(sp.get("kind") or "room").upper()
        zones.setdefault(f"ZONE_{kind_z}", []).append(sp_name)

    for z_name, sp_names in zones.items():
        ws_map["Zone"].append([z_name, creator, now_s, "FunctionalZone", ", ".join(sp_names[:24]), "AI-Architect-IFC4", f"Phân khu {z_name}"])

    # 4. Type & Component from Openings, Stairs, Fixtures, MEP, Columns
    seen_types: set[str] = set()
    sys_components: dict[str, list[str]] = {
        "Architecture_Envelope": [],
        "Structure_RC_Frame": [],
        "MEP_Plumbing": [],
        "MEP_Electrical": [],
    }

    def _ensure_type(t_name: str, cat: str, desc: str) -> None:
        if t_name in seen_types:
            return
        seen_types.add(t_name)
        ws_map["Type"].append([t_name, creator, now_s, cat, desc, "Fixed", "Standard Catalog", t_name, 2, 25])

    for op in spec.get("openings") or []:
        t_name = str(op.get("sku") or f"{op.get('kind', 'opening').upper()}_STD")
        cat = "Door" if str(op.get("kind")).lower() == "door" else "Window"
        _ensure_type(t_name, cat, f"{cat} {op.get('width_mm', 900)}x{op.get('height_mm', 2200)}mm")
        comp_name = str(op.get("id") or t_name)
        fl_sp = (spaces_by_floor.get(str(op.get("storey_id") or "F1")) or [str(op.get("storey_id") or "F1")])[0]
        ws_map["Component"].append([
            comp_name, creator, now_s, t_name, fl_sp,
            f"{cat} tầng {op.get('storey_id', 'F1')}", "AI-Architect-IFC4",
            "IfcDoor" if cat == "Door" else "IfcWindow",
            str(op.get("ifc_guid") or comp_name), comp_name, "Design",
        ])
        sys_components["Architecture_Envelope"].append(comp_name)

    for fx in spec.get("fixtures") or []:
        t_name = str(fx.get("sku") or "FIXTURE_STD")
        _ensure_type(t_name, "Fixture", f"Thiết bị {t_name}")
        comp_name = str(fx.get("id") or t_name)
        sid = str(fx.get("storey_id") or "F1")
        fl_sp = (spaces_by_floor.get(sid) or [sid])[0]
        ws_map["Component"].append([
            comp_name, creator, now_s, t_name, fl_sp,
            f"Thiết bị tại {sid}", "AI-Architect-IFC4", "IfcFurnishingElement",
            str(fx.get("ifc_guid") or comp_name), comp_name, "Design",
        ])
        sys_components["MEP_Plumbing" if "WC" in t_name or "BASIN" in t_name or "SINK" in t_name else "Architecture_Envelope"].append(comp_name)

    for col in spec.get("columns") or []:
        sz = col.get("size_mm") or [220, 220]
        t_name = f"COL_RC_{int(sz[0])}x{int(sz[1])}"
        _ensure_type(t_name, "StructuralColumn", f"Cột BTCT {int(sz[0])}x{int(sz[1])}mm")
        comp_name = str(col.get("id") or t_name)
        sid = str(col.get("storey_id") or "F1")
        fl_sp = (spaces_by_floor.get(sid) or [sid])[0]
        ws_map["Component"].append([
            comp_name, creator, now_s, t_name, fl_sp,
            f"Cột kết cấu {sid}", "AI-Architect-IFC4", "IfcColumn",
            str(col.get("ifc_guid") or comp_name), comp_name, "Design",
        ])
        sys_components["Structure_RC_Frame"].append(comp_name)

    for er in (spec.get("elec_runs") or [])[:40]:
        t_name = str(er.get("system") or "ELEC_CIRCUIT")
        _ensure_type(t_name, "Electrical", f"Tuyến điện {t_name}")
        comp_name = str(er.get("id") or t_name)
        sid = str(er.get("storey_id") or "F1")
        fl_sp = (spaces_by_floor.get(sid) or [sid])[0]
        ws_map["Component"].append([
            comp_name, creator, now_s, t_name, fl_sp,
            "Tuyến cấp điện/chiếu sáng", "AI-Architect-IFC4", "IfcCableCarrierSegment",
            str(er.get("ifc_guid") or comp_name), comp_name, "Design",
        ])
        sys_components["MEP_Electrical"].append(comp_name)

    for mr in (spec.get("mep_runs") or [])[:40]:
        t_name = str(mr.get("system") or "PLUMBING_PIPE")
        _ensure_type(t_name, "Plumbing", f"Ống nước {t_name}")
        comp_name = str(mr.get("id") or t_name)
        sid = str(mr.get("storey_id") or "F1")
        fl_sp = (spaces_by_floor.get(sid) or [sid])[0]
        ws_map["Component"].append([
            comp_name, creator, now_s, t_name, fl_sp,
            "Tuyến cấp/thoát nước", "AI-Architect-IFC4", "IfcPipeSegment",
            str(mr.get("ifc_guid") or comp_name), comp_name, "Design",
        ])
        sys_components["MEP_Plumbing"].append(comp_name)

    for sys_name, comps in sys_components.items():
        if comps:
            ws_map["System"].append([sys_name, creator, now_s, "BuildingSystem", ", ".join(comps[:50]), "AI-Architect-IFC4", f"Hệ {sys_name}"])

    # 5. Summary QTO Attributes
    areas = (qto_data or {}).get("areas") or {}
    for k, unit in (("site_area_m2", "m2"), ("gross_floor_area_m2", "m2"), ("net_usable_indoor_m2", "m2")):
        if areas.get(k) is not None:
            ws_map["Attribute"].append([k, creator, now_s, "QTOArea", "Facility", proj_name, areas[k], unit, "AI-Architect-QTO", "Diện tích bóc tách tự động"])

    wb.save(out_xlsx_path)
    return {
        "xlsx_path": out_xlsx_path,
        "sheet_count": len(COBIE_SHEETS),
        "types_count": len(seen_types),
        "components_count": ws_map["Component"].max_row - 1,
    }


def export_bcfzip(issues: list[dict[str, Any]], spec: dict[str, Any], out_bcf_path: str) -> dict[str, Any]:
    """Export validation/QA issues as a standard BCF 2.1 `.bcfzip` archive."""
    os.makedirs(os.path.dirname(os.path.abspath(out_bcf_path)), exist_ok=True)
    site = spec.get("site") or {}
    w_m = float(site.get("width_mm") or 5000.0) / 1000.0
    d_m = float(site.get("depth_mm") or 16000.0) / 1000.0
    cam_x, cam_y, cam_z = round(w_m * 0.5 + 8.0, 2), round(-8.0, 2), 6.0

    items = list(issues or [])
    if not items:
        items = [{
            "code": "QA_ALL_GATES_PASSED",
            "severity": "INFO",
            "field": "OpenBIM",
            "message": "Mô hình 2D/3D/IFC4 đạt kiểm tra đồng bộ & quy chuẩn thiết kế.",
        }]

    now_s = _iso_now()
    proj_id = str(spec.get("project_id") or "AA-PROJ")

    bcf_version_xml = '<?xml version="1.0" encoding="UTF-8"?>\n<Version VersionId="2.1">\n  <DetailedVersion>2.1</DetailedVersion>\n</Version>\n'
    project_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<ProjectExtension>\n'
        f'  <Project ProjectId="{html.escape(proj_id)}">\n'
        f'    <Name>{html.escape(str(spec.get("name") or proj_id))}</Name>\n'
        '  </Project>\n'
        '</ProjectExtension>\n'
    )

    topics_written = 0
    with zipfile.ZipFile(out_bcf_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("bcf.version", bcf_version_xml)
        zf.writestr("project.bcfp", project_xml)
        for idx, iss in enumerate(items[:50]):
            topic_guid = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{proj_id}:bcf:{idx}:{iss.get('code')}:{iss.get('field')}"))
            vp_guid = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{topic_guid}:vp"))
            title = str(iss.get("code") or iss.get("gate") or f"QA-{idx + 1}")[:80]
            sev = str(iss.get("severity") or "WARNING")
            msg = str(iss.get("message") or iss.get("summary") or "Kiểm tra đồng bộ mô hình")
            markup = (
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<Markup>\n'
                '  <Header />\n'
                f'  <Topic Guid="{topic_guid}" TopicType="{html.escape(sev)}" TopicStatus="Open">\n'
                f'    <Title>{html.escape(title)}</Title>\n'
                f'    <CreationDate>{now_s}</CreationDate>\n'
                '    <CreationAuthor>qa@ai-architect.local</CreationAuthor>\n'
                f'    <Description>{html.escape(msg)}</Description>\n'
                '  </Topic>\n'
                f'  <Viewpoints Guid="{vp_guid}">\n'
                '    <Viewpoint>viewpoint.bcfv</Viewpoint>\n'
                '  </Viewpoints>\n'
                '</Markup>\n'
            )
            viewpoint = (
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                f'<VisualizationInfo Guid="{vp_guid}">\n'
                '  <PerspectiveCamera>\n'
                f'    <CameraViewPoint><X>{cam_x}</X><Y>{cam_y}</Y><Z>{cam_z}</Z></CameraViewPoint>\n'
                '    <CameraDirection><X>-0.577</X><Y>0.707</Y><Z>-0.408</Z></CameraDirection>\n'
                '    <CameraUpVector><X>0.0</X><Y>0.0</Y><Z>1.0</Z></CameraUpVector>\n'
                '    <FieldOfView>45.0</FieldOfView>\n'
                '  </PerspectiveCamera>\n'
                '</VisualizationInfo>\n'
            )
            zf.writestr(f"{topic_guid}/markup.bcf", markup)
            zf.writestr(f"{topic_guid}/viewpoint.bcfv", viewpoint)
            topics_written += 1

    return {"bcf_path": out_bcf_path, "topics": topics_written}
