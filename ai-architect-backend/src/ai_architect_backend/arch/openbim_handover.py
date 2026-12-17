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


def export_technical_submittal_pdf(
    spec: dict[str, Any],
    qto_data: dict[str, Any] | None,
    check_data: dict[str, Any] | None,
    out_pdf_path: str,
    company_dir: str | None = None,
) -> dict[str, Any]:
    """Generate an A4 Technical Design Narrative + Door/Window/Equipment Submittal PDF."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas as pdf_canvas

    from .drawings_2d import _register_pdf_fonts
    from .lib_store import load_catalog

    os.makedirs(os.path.dirname(os.path.abspath(out_pdf_path)), exist_ok=True)
    f_reg, f_bld = _register_pdf_fonts()
    cat = load_catalog(company_dir)["items"]

    pw, ph = A4  # 595.27 x 841.89 pt
    c = pdf_canvas.Canvas(out_pdf_path, pagesize=A4)

    site = spec.get("site") or {}
    w_m = float(site.get("width_mm") or 5000.0) / 1000.0
    d_m = float(site.get("depth_mm") or 16000.0) / 1000.0
    front_sb_m = float(site.get("front_setback_mm") or 0.0) / 1000.0
    rear_sb_m = float(site.get("rear_setback_mm") or 1500.0) / 1000.0
    non_roof = [s for s in (spec.get("storeys") or []) if not s.get("is_roof") and str(s.get("id", "")).upper() != "ROOF"]
    areas = (qto_data or {}).get("areas") or {}
    bp = spec.get("blueprint_3d") if isinstance(spec.get("blueprint_3d"), dict) else {}
    sync_p = bp.get("syncParams") if isinstance(bp.get("syncParams"), dict) else {}
    proj_name = str(spec.get("name") or spec.get("project_id") or "Công trình Nhà ở Dân dụng")

    def _draw_page_header(page_title: str, subtitle: str, page_num: int) -> float:
        c.setFillColor(colors.HexColor("#0F172A"))
        c.rect(36, ph - 82, pw - 72, 46, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(f_bld, 12.0)
        c.drawString(48, ph - 56, page_title)
        c.setFont(f_reg, 8.2)
        c.drawString(48, ph - 72, subtitle)
        c.drawRightString(pw - 48, ph - 72, f"Trang {page_num}")
        c.setFillColor(colors.HexColor("#475569"))
        c.setFont(f_reg, 7.2)
        c.drawString(40, 22, f"AI Architect · Hồ sơ Kỹ thuật & Submittal · {proj_name[:52]}")
        c.drawRightString(pw - 40, 22, "Chuẩn TCVN 5671:2012 / OpenBIM IFC4")
        return ph - 102

    # ---- PAGE 1: THUYẾT MINH THIẾT KẾ KỸ THUẬT ----
    y = _draw_page_header(
        "THUYẾT MINH THIẾT KẾ KỸ THUẬT & ĐỒNG BỘ MÔ HÌNH",
        f"Công trình: {proj_name}  |  Khổ đất: {w_m:g} × {d_m:g} m  |  Quy mô: {len(non_roof)} tầng",
        1,
    )

    def _section_heading(title: str, y_pos: float) -> float:
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.rect(40, y_pos - 16, pw - 80, 18, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 9.2)
        c.drawString(46, y_pos - 11, title)
        return y_pos - 28

    def _kv_line(k_txt: str, v_txt: str, y_pos: float) -> float:
        c.setFont(f_bld, 8.2)
        c.setFillColor(colors.HexColor("#1E293B"))
        c.drawString(48, y_pos, k_txt)
        c.setFont(f_reg, 8.2)
        c.setFillColor(colors.HexColor("#334155"))
        clean_v = v_txt.replace("↔", "<->").replace("≤", "<=").replace("≥", ">=").replace("→", "->")
        c.drawString(185, y_pos, clean_v[:90])
        return y_pos - 14

    y = _section_heading("1. THÔNG SỐ QUY HOẠCH & CHỈ TIÊU DIỆN TÍCH (TCVN 5671:2012 & QCVN 01:2021)", y)
    gfa = areas.get("gross_floor_area_m2") or "—"
    nfa = areas.get("net_usable_indoor_m2") or "—"
    site_a = areas.get("site_area_m2") or round(w_m * d_m, 2)
    pc_sub = site.get("planning_compliance") or {}
    lot_form = "Đa giác / VN-2000" if site.get("cadastral") else ("Đất không vuông" if site.get("is_irregular_lot") else "Chữ nhật")
    y = _kv_line("Tên công trình:", proj_name, y)
    y = _kv_line("Lô đất & Quy hoạch:", f"{lot_form} {w_m:.2f} × {d_m:.2f} m (Tổng {site_a} m²) · MĐXD tối đa {pc_sub.get('max_density_pct', 100):.0f}% · Vươn BC ≤ {pc_sub.get('max_balcony_overhang_m', 0):.1f}m", y)
    y = _kv_line("Tổng diện tích sàn (GFA):", f"{gfa} m²  (Sử dụng hữu ích NFA: {nfa} m²)", y)
    y = _kv_line("Chiều cao các tầng:", ", ".join(f"{s['id']} (+{float(s['elevation_mm'])/1000:.2f}m, H={float(s['height_mm'])/1000:.2f}m)" for s in non_roof[:5]), y)
    y = _kv_line("Hệ mái & độ dốc:", f"{spec.get('roof_type') or sync_p.get('roofKind') or 'Mái bằng'} (Độ dốc: {spec.get('roof_slope_pct') or 3}%)", y - 4)

    y = _section_heading("2. GIẢI PHÁP KIẾN TRÚC - KẾT CẤU (TCVN 5574:2018) - CƠ ĐIỆN SHOP-DRAWING", y - 6)
    sdet_sub = spec.get("structural_detailing") or {}
    esch_sub = spec.get("elec_schedule") or {}
    grade = sdet_sub.get("concrete_grade") or ((spec.get("structural_presize") or {}).get("assumptions") or {}).get("concrete", "B25")
    steel_g = sdet_sub.get("steel_grade") or "CB400-V"
    bbs_st = "ĐÃ DUYỆT BBS" if sdet_sub.get("bbs_approved") else "SƠ BỘ (BBS = Null != 0, chờ KS Kết cấu duyệt)"
    y = _kv_line("Kết cấu chịu lực:", f"BT {grade}, Thép {steel_g} ({len(sdet_sub.get('column_details') or [])} nhóm cột, {len(sdet_sub.get('beam_details') or [])} nhóm dầm) · {bbs_st}", y)
    y = _kv_line("Vỏ bao che & Hoàn thiện:", "Tường xây gạch tuynel 110/220mm, chống thấm sàn âm WC -50mm vén tường +300mm.", y)
    y = _kv_line("Hệ thống Điện (ME-02..04):", f"P_tt = {esch_sub.get('total_calc_kw', 0)} kW ({esch_sub.get('msb_main_breaker', 'MCCB + RCBO 30mA')}), tiếp địa R ≤ 4Ω.", y)
    y = _kv_line("Hệ thống Nước & Sleeve:", f"PPR/uPVC dốc i=2.0%, {len(spec.get('mep_plumbing_schedule') or [])} đoạn kiểm cao độ IL, {len(spec.get('mep_sleeves') or [])} lỗ mở sleeve.", y - 4)

    y = _section_heading("3. TRẠNG THÁI ĐỒNG BỘ 2D <-> 3D <-> OPENBIM IFC4", y - 6)
    passed = (check_data or {}).get("passed")
    total = (check_data or {}).get("total")
    gate_str = f"{passed}/{total} cổng quy chuẩn đạt chuẩn" if passed is not None else "Đã kiểm tra hình học & quy chuẩn"
    y = _kv_line("Kiểm định OpenBIM:", gate_str, y)
    y = _kv_line("Cấu trúc đồng bộ:", f"2D CAD <-> 3D GLB/Cycles <-> IFC4 ({len(spec.get('openings') or [])} cửa, {len(spec.get('stairs') or [])} thang, {len(spec.get('columns') or [])} cột)", y - 4)

    # Gate summary mini-table
    gates = (check_data or {}).get("results") or []
    if gates:
        y = _section_heading("4. TÓM TẮT KẾT QUẢ KIỂM ĐỊNH KỸ THUẬT", y - 6)
        for g in gates[:16]:
            if y < 56:
                break
            ok_flag = bool(g.get("ok"))
            c.setFillColor(colors.HexColor("#059669" if ok_flag else "#DC2626"))
            c.setFont(f_bld, 7.6)
            c.drawString(48, y, "[ĐẠT]" if ok_flag else "[LỖI]")
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bld, 7.6)
            c.drawString(82, y, str(g.get("gate") or "")[:32])
            c.setFont(f_reg, 7.5)
            c.setFillColor(colors.HexColor("#334155"))
            g_sum = str(g.get("summary") or "").replace("↔", "<->").replace("≤", "<=").replace("≥", ">=").replace("→", "->")
            c.drawString(220, y, g_sum[:74])
            y -= 13

    c.showPage()

    # ---- PAGE 2+: PHIẾU THÔNG SỐ KỸ THUẬT CỬA & THIẾT BỊ (SUBMITTAL SHEETS) ----
    submittal_rows: list[dict[str, Any]] = []
    agg: dict[str, dict[str, Any]] = {}
    for op in spec.get("openings") or []:
        sku = str(op.get("sku") or op.get("id") or "OPEN-STD")
        citem = cat.get(sku) or {}
        key = f"OP:{sku}"
        row = agg.setdefault(key, {
            "sku": sku,
            "name": str(citem.get("name") or f"{op.get('kind', 'Cửa').title()} kiến trúc"),
            "dims": f"{int(op.get('width_mm') or citem.get('width_mm') or 900)} × {int(op.get('height_mm') or citem.get('height_mm') or 2200)} mm",
            "storeys": set(),
            "qty": 0,
            "spec_note": "Nhôm kính cường lực / phụ kiện đồng bộ" if "win" in sku.lower() or "alu" in sku.lower() or "slide" in sku.lower() else "Gỗ công nghiệp chống ẩm / khóa đồng bộ",
        })
        row["storeys"].add(str(op.get("storey_id") or "F1"))
        row["qty"] += 1

    for fx in spec.get("fixtures") or []:
        sku = str(fx.get("sku") or fx.get("id") or "FIX-STD")
        citem = cat.get(sku) or {}
        bb = citem.get("bbox_mm") or [600, 500, 800]
        key = f"FX:{sku}"
        row = agg.setdefault(key, {
            "sku": sku,
            "name": str(citem.get("name") or sku),
            "dims": f"{int(bb[0])} × {int(bb[1])} × {int(bb[2])} mm",
            "storeys": set(),
            "qty": 0,
            "spec_note": str(citem.get("category") or "Thiết bị vệ sinh / Nội thất").replace("_", " ").title(),
        })
        row["storeys"].add(str(fx.get("storey_id") or "F1"))
        row["qty"] += int(fx.get("qty") or 1)

    submittal_rows = list(agg.values())
    page_no = 2
    y = _draw_page_header(
        "HỒ SƠ PHIẾU THÔNG SỐ THIẾT BỊ & VẬT TƯ CHÍNH (SUBMITTAL)",
        f"Tổng hợp {len(submittal_rows)} chủng loại cửa & thiết bị trích xuất tự động từ mô hình IFC4",
        page_no,
    )
    cols = [36, 178, 356, 456, 514, pw - 36]
    def _draw_submittal_hdr(yy: float) -> float:
        c.setFillColor(colors.HexColor("#1E293B"))
        c.rect(cols[0], yy - 18, cols[-1] - cols[0], 18, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(f_bld, 7.6)
        for ci, htxt in enumerate(["Mã SKU", "Tên chủng loại & Quy cách", "Kích thước", "Tầng", "SL"]):
            c.drawString(cols[ci] + 4, yy - 12, htxt)
        return yy - 18

    y = _draw_submittal_hdr(y)
    for idx_r, r in enumerate(submittal_rows):
        if y < 74:
            c.showPage()
            page_no += 1
            y = _draw_page_header(
                "PHIẾU THÔNG SỐ THIẾT BỊ & VẬT TƯ CHÍNH (TIẾP THEO)",
                f"Danh mục submittal cho {proj_name}",
                page_no,
            )
            y = _draw_submittal_hdr(y)
        row_h = 26
        c.setFillColor(colors.HexColor("#FFFFFF" if idx_r % 2 == 0 else "#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.rect(cols[0], y - row_h, cols[-1] - cols[0], row_h, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bld, 6.4)
        c.drawString(cols[0] + 4, y - 11, str(r["sku"])[:28])
        c.setFont(f_bld, 6.8)
        c.drawString(cols[1] + 4, y - 10, str(r["name"])[:38])
        c.setFont(f_reg, 6.2)
        c.setFillColor(colors.HexColor("#475569"))
        c.drawString(cols[1] + 4, y - 21, str(r["spec_note"])[:42])
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_reg, 6.5)
        c.drawString(cols[2] + 4, y - 13, str(r["dims"])[:24])
        c.drawString(cols[3] + 4, y - 13, ", ".join(sorted(r["storeys"]))[:12])
        c.setFont(f_bld, 7.2)
        c.drawCentredString((cols[4] + cols[5]) * 0.5, y - 13, str(r["qty"]))
        y -= row_h

    c.showPage()
    c.save()
    return {"pdf_path": out_pdf_path, "pages": page_no, "submittal_items": len(submittal_rows)}
