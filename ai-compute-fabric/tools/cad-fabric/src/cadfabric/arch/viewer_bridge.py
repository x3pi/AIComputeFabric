"""Export synchronized colored glTF 2.0 (`building.glb`) & `element_map.json` for `viewer3d.js`."""
import json
import os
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
}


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

    # Map IFC GUID -> storey & element metadata from spec
    meta_by_guid = {}
    for coll in (
        "walls", "slabs", "columns", "beams", "footings", "openings", "stairs", "railings",
        "facade_elements", "fixtures", "spaces", "mep_runs", "mep_fittings",
        "elec_panels", "elec_devices", "elec_runs",
    ):
        for item in spec.get(coll) or []:
            meta_by_guid[item["ifc_guid"]] = {
                "element_id": item["id"],
                "storey_id": item.get("storey_id", ""),
                "collection": coll,
                "name": item.get("name") or item.get("label") or item.get("cable_spec") or item["id"],
                "sku": item.get("sku"),
                "system": item.get("system") or item.get("circuit_type") or "",
                "status": item.get("status", "VERIFIED"),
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
            mat_key = "IfcCableCarrierSegment_LIGHT" if m_info.get("system") == "LIGHT" else "IfcCableCarrierSegment_POWER"
        mat_idx = mat_index_by_cls.get(mat_key, mat_index_by_cls.get(cls_name, 0))
        node_name = m_info["element_id"]

        mesh_idx = len(gltf.meshes)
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
            "bbox_gltf_mm": {"min": [round(x, 1) for x in min_v], "max": [round(x, 1) for x in max_v]},
            "cost_lines": cost_by_guid.get(guid, []),
        }

    gltf.buffers.append(pygltflib.Buffer(byteLength=len(blob)))
    gltf.set_binary_blob(bytes(blob))
    os.makedirs(os.path.dirname(os.path.abspath(out_glb_path)), exist_ok=True)
    gltf.save_binary(out_glb_path)

    with open(out_map_path, "w", encoding="utf-8") as fm:
        json.dump({"project_id": spec["project_id"], "elements": element_map}, fm, ensure_ascii=False, indent=2)

    return {"glb_path": out_glb_path, "element_map_path": out_map_path, "exported_nodes": len(element_map)}

