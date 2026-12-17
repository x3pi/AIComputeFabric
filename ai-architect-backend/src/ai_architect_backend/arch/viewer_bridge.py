"""Export synchronized colored glTF 2.0 (`building.glb`) & `element_map.json` for `viewer3d.js`."""
import json
import os
import re
import struct
import ifcopenshell
import ifcopenshell.geom
import pygltflib


CATEGORY_COLORS_RGBA = {
    "IfcWall": (0.93, 0.89, 0.82, 0.30),                     # Semi-transparent X-Ray wall so 3D pipes/wires/columns shine through!
    "IfcSlab": (0.85, 0.83, 0.79, 0.36),                     # Semi-transparent floor slab
    "IfcColumn": (0.58, 0.62, 0.68, 1.0),                    # Structural RC column
    "IfcBeam": (0.64, 0.68, 0.74, 1.0),                      # Structural RC beam
    "IfcFooting": (0.47, 0.52, 0.58, 1.0),                   # Foundation pad footing
    "IfcDoor": (0.17, 0.19, 0.21, 0.72),                     # Dark charcoal aluminum frame
    "IfcWindow": (0.55, 0.78, 0.90, 0.42),                   # Architectural glass
    "IfcRailing": (0.62, 0.84, 0.92, 0.45),                  # Tempered glass balustrade
    "IfcShadingDevice": (0.73, 0.51, 0.31, 0.85),            # Warm oak timber louvers/pergola/signage #B9834F
    "IfcStairFlight": (0.76, 0.60, 0.42, 0.92),              # Timber-tread stair
    "IfcSanitaryTerminal": (0.97, 0.98, 0.99, 1.0),          # Ceramic white sanitaryware
    "IfcFurniture": (0.68, 0.48, 0.29, 0.75),                # Warm oak furniture
    "IfcLightFixture": (0.98, 0.80, 0.18, 1.0),              # LED / Rattan light fixture (warm gold)
    "IfcPipeSegment_CW": (0.01, 0.52, 0.82, 1.0),            # Cold water PPR supply pipe (Blue #0284C7)
    "IfcPipeSegment_SAN": (0.92, 0.35, 0.05, 1.0),           # Sanitary uPVC 2%-sloped drain pipe (Orange #EA580C)
    "IfcPipeFitting": (0.08, 0.42, 0.76, 1.0),               # Plumbing tee/elbow/trap
    "IfcElectricDistributionBoard": (0.18, 0.24, 0.33, 1.0), # Main MSB / Storey DB switchboard
    "IfcCableCarrierSegment_LIGHT": (0.09, 0.64, 0.29, 1.0), # Lighting PVC conduit (Green #16A34A)
    "IfcCableCarrierSegment_POWER": (0.86, 0.15, 0.15, 1.0), # Power & 32A Kitchen Steamer cable/trunking (Red #DC2626)
    "IfcOutlet": (0.92, 0.28, 0.12, 1.0),                    # Grounded 16A/20A socket
    "IfcSwitchingDevice": (0.12, 0.72, 0.42, 1.0),           # Wall switch / 32A isolator
    "IfcUnitaryEquipment": (0.85, 0.92, 0.98, 1.0),          # Commercial Inverter AC / Exhaust fan
    "IfcAlarm": (0.88, 0.11, 0.28, 1.0),                     # Fire alarm bell / MCP (Crimson #E11D48)
    "IfcSensor": (0.95, 0.25, 0.37, 1.0),                    # Fire Heat/Smoke detector
    "IfcFireSuppressionTerminal": (0.80, 0.08, 0.18, 1.0),   # Fire extinguisher / hydrant
    "IfcProtectiveDevice": (0.92, 0.70, 0.03, 1.0),          # Lightning rod / earthing pit (Amber #EAB308)
    "IfcDuctSegment": (0.02, 0.71, 0.83, 1.0),               # HVAC exhaust / fresh air duct (Cyan #06B6D4)
    "IfcFan": (0.04, 0.58, 0.72, 1.0),                       # Roof exhaust / fresh air fan
    "IfcAirTerminalBox": (0.55, 0.72, 0.80, 1.0),            # Commercial kitchen stainless hood
    "IfcInterceptor": (0.05, 0.65, 0.91, 1.0),               # 3-stage grease trap
    "IfcPump": (0.02, 0.48, 0.80, 1.0),                      # Inverter booster pump
    "IfcCommunicationsAppliance": (0.55, 0.36, 0.96, 1.0),   # ELV Network Rack / Wi-Fi / CCTV (Violet #8B5CF6)
    "IfcAudioVisualAppliance": (0.66, 0.33, 0.97, 1.0),      # BGM / PA speaker
    "IfcCableCarrierSegment_FIRE": (0.88, 0.11, 0.28, 1.0),  # Fire alarm conduit
    "IfcCableCarrierSegment_ELV": (0.55, 0.36, 0.96, 1.0),   # ELV Cat6 conduit
    "IfcCableCarrierSegment_LTG": (0.92, 0.70, 0.03, 1.0),   # Lightning down conductor
    "IfcRamp": (0.06, 0.72, 0.51, 0.95),                     # Barrier-free accessibility ramp
    "IfcGeographicElement": (0.16, 0.58, 0.24, 0.90),        # Landscape garden trees / lawn
    "IfcBuildingElementProxy": (0.12, 0.56, 0.68, 0.90),     # Koi pond / Tea pavilion
    "IfcCovering": (0.82, 0.71, 0.56, 0.72),                 # Interior Studio ceiling cove / fluted feature wall / drapery / rug
}


def _load_bundled_glb_primitives(sku: str, cat_items: dict):
    """If catalog `sku` provides a `bundled_glb` under arch_libraries/models/, return parsed glTF2 + binary blob."""
    it = cat_items.get(sku or "") if cat_items else None
    rel = (it or {}).get("bundled_glb")
    if not rel or "/" in str(rel) or "\\" in str(rel):
        return None
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "arch_libraries", "models", str(rel))
    if not os.path.isfile(p):
        return None
    try:
        return pygltflib.GLTF2().load_binary(p)
    except Exception:  # noqa: BLE001
        return None


def _accessor_array(gltf_src, acc_idx: int, dtype_chr: str, comps: int):
    acc = gltf_src.accessors[acc_idx]
    bv = gltf_src.bufferViews[acc.bufferView]
    blob = gltf_src.binary_blob()
    start = (bv.byteOffset or 0) + (acc.byteOffset or 0)
    stride = bv.byteStride or (struct.calcsize("<" + dtype_chr * comps))
    out = []
    sz = struct.calcsize("<" + dtype_chr * comps)
    for i in range(acc.count):
        off = start + i * stride
        vals = struct.unpack_from("<" + dtype_chr * comps, blob, off)
        out.append(vals if comps > 1 else vals[0])
    return out


def export_glb_and_element_map(ifc_path: str, spec: dict, est_data: dict, out_glb_path: str, out_map_path: str) -> dict:
    """Tessellate `design.ifc` with `ifcopenshell.geom`, preserving exact `element_id` & `ifc_guid` per node."""
    f = ifcopenshell.open(ifc_path)
    settings = ifcopenshell.geom.settings()
    settings.set(settings.USE_WORLD_COORDS, True)

    gltf = pygltflib.GLTF2(
        scene=0,
        scenes=[pygltflib.Scene(nodes=[])],
        nodes=[],
        meshes=[],
        materials=[],
        accessors=[],
        bufferViews=[],
        buffers=[],
    )

    mat_index_by_cls = {}
    finish_mats = {}
    for cls_name, rgba in CATEGORY_COLORS_RGBA.items():
        idx = len(gltf.materials)
        mat_index_by_cls[cls_name] = idx
        gltf.materials.append(pygltflib.Material(
            name=cls_name,
            doubleSided=True,
            alphaMode=pygltflib.BLEND if rgba[3] < 0.99 else pygltflib.OPAQUE,
            pbrMetallicRoughness=pygltflib.PbrMetallicRoughness(
                baseColorFactor=list(rgba),
                metallicFactor=0.15 if cls_name in ("IfcDoor", "IfcWindow") else 0.04,
                roughnessFactor=0.15 if cls_name in ("IfcWindow", "IfcRailing") else 0.68,
            ),
        ))

    # Index cost lines by `ifc_guid`
    cost_by_guid = {}
    for ln in (est_data or {}).get("boq_lines", []):
        cost_by_guid.setdefault(ln["ifc_guid"], []).append({
            "work_code": ln["work_code"],
            "description": ln["description"],
            "qty": ln["qty"],
            "unit": ln["unit"],
            "line_total_vnd": ln["line_total_vnd"],
            "status": ln["epistemic_status"],
        })

    # Map IFC GUID -> storey, element metadata & rich engineering datasheet (`tech_specs`) from spec
    storey_elev = {s["id"]: float(s.get("elevation_mm", 0.0)) for s in (spec.get("storeys") or [])}
    space_names = {sp["id"]: (sp.get("name") or sp["id"]) for sp in (spec.get("spaces") or [])}
    panel_by_storey = {}
    for pnl in spec.get("elec_panels") or []:
        if pnl.get("storey_id") and (pnl["storey_id"] not in panel_by_storey or str(pnl["id"]).startswith("DB-")):
            panel_by_storey[pnl["storey_id"]] = pnl["id"]

    def _fmt_tech_specs(coll: str, item: dict) -> list:
        out = []
        sid = item.get("storey_id", "")
        z0 = storey_elev.get(sid, 0.0)
        sp_id = item.get("space_id", "")
        if sp_id and sp_id in space_names:
            out.append(f"Không gian: {space_names[sp_id]} ({sp_id})")
        if coll == "elec_devices":
            pos = item.get("pos_mm") or [0, 0, 0]
            rel_z_m = (float(pos[2]) - z0) / 1000.0
            dk = str(item.get("kind") or "")
            pw = item.get("power_w")
            db_id = panel_by_storey.get(sid, "MSB-MAIN")
            out.append(f"Cao độ lắp đặt: +{rel_z_m:.2f}m từ sàn {sid or 'F1'} · Tọa độ ({int(pos[0])}, {int(pos[1])}, {int(pos[2])}) mm")
            if dk == "OUTLET_16A":
                out.append("Thông số: Ổ cắm đôi 3 chấu 16A - 250V~ (có chân tiếp địa an toàn PE)")
                out.append(f"Tủ cấp & Bảo vệ: {db_id} · RCBO 16A-30mA chống giật · Dây Cu/PVC 2×2.5+E2.5mm² (Ống PVC Ø20)")
            elif dk == "OUTLET_COUNTER_20A":
                out.append("Thông số: Ổ cắm chuyên dụng mặt bàn/quầy 20A - 250V~ (tiếp địa PE)")
                out.append(f"Tủ cấp & Bảo vệ: {db_id} · RCBO 20A-30mA chống giật · Dây Cu/PVC 2×4.0+E2.5mm² (Ống PVC Ø20)")
            elif dk == "OUTLET_IP44":
                out.append("Thông số: Ổ cắm chống ẩm nắp che kín nước IP44 - 16A/250V~")
                out.append(f"Tủ cấp & Bảo vệ: {db_id} · RCBO 16A-30mA chống giật · Dây Cu/PVC 2×2.5+E2.5mm² (Ống PVC Ø20)")
            elif dk == "POWER_32A_STEAMER":
                out.append(f"Thông số: Nguồn động lực công suất lớn 32A ({pw or 6000}W)")
                out.append(f"Tủ cấp & Bảo vệ: {db_id} · RCBO C32-30mA lộ riêng · Cáp Cu/XLPE 3×6.0+E4.0mm² (Ống Ø25)")
            elif dk == "SWITCH":
                out.append("Thông số: Công tắc điều khiển chiếu sáng 10A - 250V~")
                out.append(f"Tủ cấp & Bảo vệ: {db_id} · MCB C10 · Dây Cu/PVC 2×1.5mm² (Ống PVC Ø20)")
            elif dk == "LED_DOWNLIGHT":
                out.append(f"Thông số: Đèn LED âm trần {pw or 12}W · Ánh sáng ấm 3000K CRI≥90")
                out.append(f"Tủ cấp & Bảo vệ: {db_id} · MCB C10 · Dây Cu/PVC 2×1.5mm² (Ống PVC Ø20)")
            elif dk == "AC_INVERTER":
                out.append(f"Thông số: Dàn lạnh Điều hòa Inverter ({pw or 1800}W điện)")
                out.append(f"Tủ cấp & Bảo vệ: {db_id} · MCB C20 lộ riêng · Dây Cu/PVC 2×4.0+E2.5mm² (Ống PVC Ø25)")
            elif dk == "EXHAUST_FAN":
                out.append(f"Thông số: Quạt hút thông gió âm trần ({pw or 35}W) nối ống thoát mùi")
                out.append(f"Tủ cấp & Bảo vệ: {db_id} · MCB C10 · Dây Cu/PVC 2×1.5mm²")
            elif pw:
                out.append(f"Công suất định mức: {pw}W · Nguồn từ {db_id}")
        elif coll == "elec_panels":
            pos = item.get("pos_mm") or [0, 0, 0]
            rel_z_m = (float(pos[2]) - z0) / 1000.0
            if item.get("breaker"):
                out.append(f"Thiết bị đóng cắt & Bảo vệ: {item['breaker']}")
            if item.get("feeder_cable"):
                out.append(f"Cáp nguồn cấp vào: {item['feeder_cable']}")
            out.append(f"Cao độ tâm tủ: +{rel_z_m:.2f}m từ sàn {sid or 'F1'}")
        elif coll == "elec_runs":
            L_m = float(item.get("length_mm") or 0.0) / 1000.0
            Lw_m = float(item.get("wire_length_mm") or 0.0) / 1000.0
            out.append(f"Mạch điện: {item.get('circuit_type', 'POWER')} · Quy cách: {item.get('cable_spec', '')}")
            out.append(f"Ống/Máng Ø{item.get('diameter_mm', 20)}mm · Chiều dài tuyến: {L_m:.2f}m" + (f" (Tổng dây đơn: {Lw_m:.2f}m)" if Lw_m > 0 else ""))
        elif coll == "mep_runs":
            sys_c = str(item.get("system") or "")
            sys_lbl = "Cấp nước sạch PPR PN16" if ("CW" in sys_c or "WATER" in sys_c) else "Thoát nước thải uPVC Class 2"
            L_m = float(item.get("length_mm") or 0.0) / 1000.0
            slp = float(item.get("slope_pct") or 0.0)
            p1, p2 = item.get("start_mm") or [0, 0, 0], item.get("end_mm") or [0, 0, 0]
            out.append(f"Hệ thống: {sys_lbl} ({sys_c}) · Đường kính: Ø{item.get('diameter_mm', 32)}mm")
            out.append(f"Chiều dài đoạn: {L_m:.2f}m · Cao độ Z: {p1[2]/1000:.2f}m → {p2[2]/1000:.2f}m" + (f" · Độ dốc tự chảy i = {slp:.1f}%" if slp > 0 else " (Trục/nhánh áp lực)"))
        elif coll == "mep_fittings":
            pos = item.get("pos_mm") or [0, 0, 0]
            out.append(f"Phụ kiện nối ống: {item.get('kind', '')} · Hệ {item.get('system', '')}")
            out.append(f"Tọa độ 3D: ({int(pos[0])}, {int(pos[1])}, {int(pos[2])}) mm")
        elif coll in ("subsystem_devices", "subsystem_runs"):
            sub_id = item.get("subsystem_id", "")
            out.append(f"Hệ kỹ thuật chuyên ngành: {sub_id}")
            if item.get("pos_mm"):
                pos = item["pos_mm"]
                out.append(f"Cao độ lắp đặt: +{(float(pos[2]) - z0)/1000.0:.2f}m từ sàn {sid or 'F1'}")
            if item.get("cable_spec") or item.get("spec"):
                out.append(f"Quy cách: {item.get('cable_spec') or item.get('spec')}")
        elif coll == "columns":
            sz = item.get("size_mm") or [200, 300]
            out.append(f"Tiết diện cột BTCT sơ bộ: {sz[0]}×{sz[1]} mm (Bê tông C25 — cốt thép chờ kỹ sư ký BBS)")
        elif coll == "beams":
            sz = item.get("size_mm") or [200, 350]
            s1, s2 = item.get("start_mm") or [0, 0], item.get("end_mm") or [0, 0]
            span_m = (((s2[0] - s1[0]) ** 2 + (s2[1] - s1[1]) ** 2) ** 0.5) / 1000.0
            out.append(f"Tiết diện dầm BTCT sơ bộ: {sz[0]}×{sz[1]} mm · Nhịp tim trục: {span_m:.2f}m")
        elif coll == "footings":
            rc = item.get("rect_mm") or [0, 0, 1100, 1200]
            out.append(f"Đài móng BTCT sơ bộ: {rc[2]}×{rc[3]}×{item.get('thickness_mm', 450)} mm (chờ khảo sát địa chất)")
        elif coll == "walls":
            out.append(f"Chiều dày tường xây hoàn thiện: {item.get('thickness_mm', 200)} mm · Mã cấu tạo: {item.get('assembly_id', '')}")
        elif coll == "stairs":
            if item.get("steps_count"):
                out.append(f"Cầu thang: {item['steps_count']} bậc · Cổ bậc {item.get('riser_height_mm', 0):.1f}mm × Mặt bậc {item.get('tread_depth_mm', 280)}mm")
        elif coll == "landscape_elements":
            out.append(f"Hạng mục Cảnh quan & Quy hoạch sân vườn: {item.get('qty', '')} {item.get('unit', '')}")
            for ts in item.get("tech_specs") or []:
                out.append(str(ts))
        elif coll == "interior_elements":
            out.append(f"Kiến trúc Nội thất Studio ({item.get('kind', '')}): {item.get('qty', '')} {item.get('unit', '')}")
            for ts in item.get("tech_specs") or []:
                out.append(str(ts))
        return out

    from .lib_store import load_catalog
    cat_items = load_catalog()["items"]
    fx_rot_by_guid = {fx["ifc_guid"]: float(fx.get("rot_deg") or 0.0) for fx in (spec.get("fixtures") or []) if fx.get("ifc_guid")}

    meta_by_guid = {}
    for coll in (
        "walls", "slabs", "columns", "beams", "footings", "openings", "stairs", "railings",
        "facade_elements", "fixtures", "spaces", "mep_runs", "mep_fittings",
        "elec_panels", "elec_devices", "elec_runs", "subsystem_devices", "subsystem_runs",
        "landscape_elements", "interior_elements",
    ):
        for item in spec.get(coll) or []:
            meta_by_guid[item["ifc_guid"]] = {
                "element_id": item["id"],
                "storey_id": item.get("storey_id", ""),
                "collection": coll,
                "name": item.get("name") or item.get("label") or item.get("cable_spec") or item.get("kind") or item["id"],
                "sku": item.get("sku"),
                "finish_hex": item.get("finish_hex") if coll == "fixtures" else None,
                "system": item.get("system") or item.get("circuit_type") or item.get("subsystem_id") or "",
                "status": item.get("status", "VERIFIED"),
                "tech_specs": _fmt_tech_specs(coll, item),
            }

    blob = bytearray()
    element_map = {}

    products = [
        p for p in f.by_type("IfcProduct")
        if not p.is_a("IfcOpeningElement") and not p.is_a("IfcSpace") and p.Representation is not None
    ]

    for prod in products:
        try:
            shape = ifcopenshell.geom.create_shape(settings, prod)
        except Exception:
            continue
        verts_raw = shape.geometry.verts  # flat (x, y, z) in meters Z-up
        faces_raw = shape.geometry.faces  # flat triangle indices
        if not verts_raw or not faces_raw:
            continue

        # Convert IFC Z-up (X right, Y depth, Z up) -> glTF Y-up (X right, Y=Z_ifc, Z=-Y_ifc) in millimeters for viewer3d.js!
        n_v = len(verts_raw) // 3
        v_bytes = bytearray()
        min_v = [1e18, 1e18, 1e18]
        max_v = [-1e18, -1e18, -1e18]
        for i in range(n_v):
            vx = float(verts_raw[3 * i]) * 1000.0
            vy = float(verts_raw[3 * i + 2]) * 1000.0
            vz = -float(verts_raw[3 * i + 1]) * 1000.0
            v_bytes.extend(struct.pack("<3f", vx, vy, vz))
            for k, val in enumerate((vx, vy, vz)):
                if val < min_v[k]:
                    min_v[k] = val
                if val > max_v[k]:
                    max_v[k] = val

        idx_bytes = bytearray()
        for idx_val in faces_raw:
            idx_bytes.extend(struct.pack("<I", int(idx_val)))

        # Pad 4-byte alignment
        while len(blob) % 4:
            blob.append(0)
        v_off = len(blob)
        blob.extend(v_bytes)
        v_bv = len(gltf.bufferViews)
        gltf.bufferViews.append(pygltflib.BufferView(buffer=0, byteOffset=v_off, byteLength=len(v_bytes), target=pygltflib.ARRAY_BUFFER))
        v_acc = len(gltf.accessors)
        gltf.accessors.append(pygltflib.Accessor(
            bufferView=v_bv, byteOffset=0, componentType=pygltflib.FLOAT, count=n_v, type=pygltflib.VEC3, min=min_v, max=max_v
        ))

        while len(blob) % 4:
            blob.append(0)
        i_off = len(blob)
        blob.extend(idx_bytes)
        i_bv = len(gltf.bufferViews)
        gltf.bufferViews.append(pygltflib.BufferView(buffer=0, byteOffset=i_off, byteLength=len(idx_bytes), target=pygltflib.ELEMENT_ARRAY_BUFFER))
        i_acc = len(gltf.accessors)
        gltf.accessors.append(pygltflib.Accessor(
            bufferView=i_bv, byteOffset=0, componentType=pygltflib.UNSIGNED_INT, count=len(faces_raw), type=pygltflib.SCALAR
        ))

        cls_name = prod.is_a()
        guid = prod.GlobalId
        m_info = meta_by_guid.get(guid, {"element_id": prod.Name or guid, "storey_id": "", "collection": cls_name, "name": prod.Name or guid, "system": "", "status": "VERIFIED"})
        mat_key = cls_name
        if cls_name == "IfcPipeSegment":
            mat_key = "IfcPipeSegment_CW" if "CW" in str(m_info.get("system", "")) or "WATER" in str(m_info.get("system", "")) else "IfcPipeSegment_SAN"
        elif cls_name == "IfcCableCarrierSegment":
            sys_s = str(m_info.get("system") or "")
            if sys_s == "LIGHT":
                mat_key = "IfcCableCarrierSegment_LIGHT"
            elif sys_s == "FIRE_SIGNAL":
                mat_key = "IfcCableCarrierSegment_FIRE"
            elif sys_s == "ELV_DATA":
                mat_key = "IfcCableCarrierSegment_ELV"
            elif sys_s == "LIGHTNING":
                mat_key = "IfcCableCarrierSegment_LTG"
            else:
                mat_key = "IfcCableCarrierSegment_POWER"
        mat_idx = mat_index_by_cls.get(mat_key, mat_index_by_cls.get(cls_name, 0))
        fh = m_info.get("finish_hex")
        if fh and re.fullmatch(r"#[0-9A-Fa-f]{6}", str(fh)):                      # a colour chosen for this one fixture (set_finish)
            if (mat_idx, fh) not in finish_mats:
                rgb = [int(str(fh)[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
                finish_mats[(mat_idx, fh)] = len(gltf.materials)
                gltf.materials.append(pygltflib.Material(name="finish_" + str(fh)[1:], doubleSided=True, alphaMode=pygltflib.OPAQUE,
                                                         pbrMetallicRoughness=pygltflib.PbrMetallicRoughness(baseColorFactor=rgb + [1.0], metallicFactor=0.04, roughnessFactor=0.68)))
            mat_idx = finish_mats[(mat_idx, fh)]
        node_name = m_info["element_id"]
        mesh_idx = len(gltf.meshes)
        src_glb = _load_bundled_glb_primitives(m_info.get("sku"), cat_items) if cls_name in ("IfcFurniture", "IfcSanitaryTerminal") else None
        if src_glb and src_glb.meshes:
            import math
            cx_g = 0.5 * (min_v[0] + max_v[0])
            cy_g = min_v[1]
            cz_g = 0.5 * (min_v[2] + max_v[2])
            yaw = math.radians(fx_rot_by_guid.get(guid, 0.0))
            cos_y, sin_y = math.cos(yaw), math.sin(yaw)
            new_prims = []
            for s_prim in src_glb.meshes[0].primitives:
                if s_prim.attributes.POSITION is None or s_prim.indices is None:
                    continue
                s_pos = _accessor_array(src_glb, s_prim.attributes.POSITION, "f", 3)
                s_idx_acc = src_glb.accessors[s_prim.indices]
                i_chr = "I" if s_idx_acc.componentType == pygltflib.UNSIGNED_INT else "H"
                s_idx = _accessor_array(src_glb, s_prim.indices, i_chr, 1)
                pv_bytes = bytearray()
                pmin, pmax = [1e18, 1e18, 1e18], [-1e18, -1e18, -1e18]
                for lx, ly, lz in s_pos:
                    # src glb is metres Y-up centered at bottom (0, 0, 0) -> scale to mm and apply IFC rot_deg around +Y
                    gx = cx_g + (lx * cos_y + lz * sin_y) * 1000.0
                    gy = cy_g + ly * 1000.0
                    gz = cz_g + (-lx * sin_y + lz * cos_y) * 1000.0
                    pv_bytes.extend(struct.pack("<3f", gx, gy, gz))
                    for k, val in enumerate((gx, gy, gz)):
                        pmin[k] = min(pmin[k], val)
                        pmax[k] = max(pmax[k], val)
                pi_bytes = bytearray()
                for iv in s_idx:
                    pi_bytes.extend(struct.pack("<I", int(iv)))
                while len(blob) % 4:
                    blob.append(0)
                pv_off = len(blob); blob.extend(pv_bytes)
                pv_bv = len(gltf.bufferViews)
                gltf.bufferViews.append(pygltflib.BufferView(buffer=0, byteOffset=pv_off, byteLength=len(pv_bytes), target=pygltflib.ARRAY_BUFFER))
                pv_acc = len(gltf.accessors)
                gltf.accessors.append(pygltflib.Accessor(bufferView=pv_bv, byteOffset=0, componentType=pygltflib.FLOAT, count=len(s_pos), type=pygltflib.VEC3, min=pmin, max=pmax))
                while len(blob) % 4:
                    blob.append(0)
                pi_off = len(blob); blob.extend(pi_bytes)
                pi_bv = len(gltf.bufferViews)
                gltf.bufferViews.append(pygltflib.BufferView(buffer=0, byteOffset=pi_off, byteLength=len(pi_bytes), target=pygltflib.ELEMENT_ARRAY_BUFFER))
                pi_acc = len(gltf.accessors)
                gltf.accessors.append(pygltflib.Accessor(bufferView=pi_bv, byteOffset=0, componentType=pygltflib.UNSIGNED_INT, count=len(s_idx), type=pygltflib.SCALAR))
                p_mat_idx = mat_idx
                if s_prim.material is not None and src_glb.materials and s_prim.material < len(src_glb.materials):
                    sm = src_glb.materials[s_prim.material]
                    m_key = ("bundled", m_info.get("sku"), s_prim.material)
                    if m_key not in finish_mats:
                        finish_mats[m_key] = len(gltf.materials)
                        pbr = sm.pbrMetallicRoughness
                        gltf.materials.append(pygltflib.Material(
                            name=sm.name or f"{m_info.get('sku')}_{s_prim.material}",
                            doubleSided=True,
                            alphaMode=pygltflib.OPAQUE,
                            emissiveFactor=list(sm.emissiveFactor or [0.0, 0.0, 0.0]),
                            pbrMetallicRoughness=pygltflib.PbrMetallicRoughness(
                                baseColorFactor=list((pbr.baseColorFactor if pbr and pbr.baseColorFactor else [0.7, 0.7, 0.7, 1.0])),
                                metallicFactor=float(pbr.metallicFactor if pbr and pbr.metallicFactor is not None else 0.1),
                                roughnessFactor=float(pbr.roughnessFactor if pbr and pbr.roughnessFactor is not None else 0.6),
                            ),
                        ))
                    p_mat_idx = finish_mats[m_key]
                new_prims.append(pygltflib.Primitive(attributes=pygltflib.Attributes(POSITION=pv_acc), indices=pi_acc, material=p_mat_idx))
            gltf.meshes.append(pygltflib.Mesh(name=node_name, primitives=new_prims))
        else:
            gltf.meshes.append(pygltflib.Mesh(
                name=node_name,
                primitives=[pygltflib.Primitive(attributes=pygltflib.Attributes(POSITION=v_acc), indices=i_acc, material=mat_idx)],
            ))
        node_idx = len(gltf.nodes)
        gltf.nodes.append(pygltflib.Node(
            name=node_name,
            mesh=mesh_idx,
            extras={"ifc_guid": guid, "ifc_class": cls_name, "storey_id": m_info["storey_id"], "status": m_info["status"]},
        ))
        gltf.scenes[0].nodes.append(node_idx)

        element_map[node_name] = {
            "element_id": node_name,
            "ifc_guid": guid,
            "ifc_class": cls_name,
            "storey_id": m_info["storey_id"],
            "name": m_info["name"],
            "sku": m_info.get("sku"),
            "epistemic_status": m_info["status"],
            "tech_specs": m_info.get("tech_specs", []),
            "bbox_gltf_mm": {"min": [round(x, 1) for x in min_v], "max": [round(x, 1) for x in max_v]},
            "cost_lines": cost_by_guid.get(guid, []),
        }

    gltf.buffers.append(pygltflib.Buffer(byteLength=len(blob)))
    gltf.set_binary_blob(bytes(blob))
    os.makedirs(os.path.dirname(os.path.abspath(out_glb_path)), exist_ok=True)
    gltf.save_binary(out_glb_path)
    from . import walk_tags
    walk_tags.annotate_glb_file(out_glb_path, spec=spec)

    with open(out_map_path, "w", encoding="utf-8") as fm:
        json.dump({"project_id": spec["project_id"], "elements": element_map}, fm, ensure_ascii=False, indent=2)

    return {"glb_path": out_glb_path, "element_map_path": out_map_path, "exported_nodes": len(element_map)}

