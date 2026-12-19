"""OpenBIM `IFC4` Compiler (`IfcOpenShell 0.9+`) with Deterministic `GlobalId`, Void/Fill Openings & MEP Ports."""
import json
import math
import os
import numpy as np
import ifcopenshell
import ifcopenshell.api.aggregate
import ifcopenshell.api.context
import ifcopenshell.api.feature
import ifcopenshell.api.geometry
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.api.system
import ifcopenshell.api.unit
from .lib_store import load_catalog
from .spec_schema import deterministic_ifc_guid
from .stair_studio import stair_solid_boxes_mm
from .rebar_bbs import compute_approved_bbs


def _mat4(x_m: float, y_m: float, z_m: float, yaw_rad: float = 0.0) -> np.ndarray:
    c, s = math.cos(yaw_rad), math.sin(yaw_rad)
    return np.array([
        [c, -s, 0.0, x_m],
        [s,  c, 0.0, y_m],
        [0.0, 0.0, 1.0, z_m],
        [0.0, 0.0, 0.0, 1.0],
    ], dtype=float)


def _box_rep(f, body_ctx, sx_m: float, sy_m: float, sz_m: float):
    poly = [(0.0, 0.0), (sx_m, 0.0), (sx_m, sy_m), (0.0, sy_m)]
    return ifcopenshell.api.geometry.add_slab_representation(
        f, context=body_ctx, depth=max(0.01, sz_m), polyline=poly
    )


def _boxes_rep(f, body_ctx, boxes_mm: list):
    """Body representation = one extruded rectangle per (x0, y0, z0, x1, y1, z1) box, in project units (mm),
    relative to the product placement."""
    items = []
    z_dir = f.createIfcDirection((0.0, 0.0, 1.0))
    for (x0, y0, z0, x1, y1, z1) in boxes_mm:
        prof = f.createIfcRectangleProfileDef("AREA", None, f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.5 * (x0 + x1), 0.5 * (y0 + y1)))),
                                              max(1.0, x1 - x0), max(1.0, y1 - y0))
        items.append(f.createIfcExtrudedAreaSolid(prof, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, float(z0)))), z_dir, max(1.0, z1 - z0)))
    return f.createIfcShapeRepresentation(body_ctx, "Body", "SweptSolid", items)


def _triangulated_faceset_rep(f, body_ctx, vertices_m: list, triangles: list, color_hex: str | None = None):
    """Create IFC4 `IfcTriangulatedFaceSet` representation in project units (millimeters) with optional RGB style."""
    pts_mm = [(float(v[0]) * 1000.0, float(v[1]) * 1000.0, float(v[2]) * 1000.0) for v in vertices_m]
    coord_list = f.createIfcCartesianPointList3D(pts_mm)
    coord_idx = [(int(t[0]) + 1, int(t[1]) + 1, int(t[2]) + 1) for t in triangles]
    tfs = f.createIfcTriangulatedFaceSet(coord_list, None, True, coord_idx, None)
    if color_hex:
        s = str(color_hex).strip().lstrip("#")
        if len(s) == 6:
            try:
                r, g, b = int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0
                col_ent = f.createIfcColourRgb(None, r, g, b)
                ssr = f.createIfcSurfaceStyleRendering(col_ent, 0.0, None, None, None, None, None, None, "NOTDEFINED")
                ss = f.createIfcSurfaceStyle(None, "BOTH", [ssr])
                f.createIfcStyledItem(tfs, [ss], None)
            except ValueError:
                pass
    return f.createIfcShapeRepresentation(body_ctx, "Body", "Tessellation", [tfs])


def _set_arch_pset(f, elem, element_id: str, status: str, category: str, source_id: str, extra: dict = None):
    ps = ifcopenshell.api.pset.add_pset(f, product=elem, name="Pset_CadFabricArch")
    props = {
        "ElementId": str(element_id),
        "EpistemicStatus": str(status or "VERIFIED"),
        "ArchCategory": str(category),
        "SourceId": str(source_id or "CADFABRIC-ARCH"),
    }
    if extra:
        for k, v in extra.items():
            if v is not None:
                props[k] = v
    ifcopenshell.api.pset.edit_pset(f, pset=ps, properties=props)


def _add_base_qto(f, elem, qto_name: str, quantities: dict[str, float]) -> None:
    """Attach IFC4 `IfcElementQuantity` (`Qto_*BaseQuantities`) to `elem`."""
    clean: dict[str, float] = {}
    for k, v in quantities.items():
        try:
            fv = float(v)
        except (TypeError, ValueError):
            continue
        if math.isfinite(fv) and fv >= 0.0:
            clean[str(k)] = round(fv, 4)
    if not clean:
        return
    qto = ifcopenshell.api.pset.add_qto(f, product=elem, name=qto_name)
    ifcopenshell.api.pset.edit_qto(f, qto=qto, properties=clean)


def compile_ifc4(spec: dict, out_ifc_path: str, company_dir: str = None) -> dict:
    """Compile a propagated `DesignSpec` into a valid, standards-compliant `IFC4` file."""
    os.makedirs(os.path.dirname(os.path.abspath(out_ifc_path)), exist_ok=True)
    cat = load_catalog(company_dir)["items"]

    f = ifcopenshell.file(schema="IFC4")
    proj = ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name=spec.get("name", spec["project_id"]))
    proj.GlobalId = spec["ifc_guid"]

    ifcopenshell.api.unit.assign_unit(
        f,
        length={"is_metric": True, "raw": "MILLIMETERS"},
        area={"is_metric": True, "raw": "METERS"},
        volume={"is_metric": True, "raw": "METERS"},
    )
    model_ctx = ifcopenshell.api.context.add_context(f, context_type="Model")
    body_ctx = ifcopenshell.api.context.add_context(
        f, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=model_ctx
    )

    site_spec = spec["site"]
    site = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSite", name=site_spec.get("name", "Khu đất xây dựng"))
    site.GlobalId = site_spec["ifc_guid"]
    ifcopenshell.api.aggregate.assign_object(f, products=[site], relating_object=proj)
    pc = site_spec.get("planning_compliance") or {}
    cad = site_spec.get("cadastral") or {}
    site_ps = ifcopenshell.api.pset.add_pset(f, product=site, name="Pset_SiteCadastral")
    site_props = {
        "LotAreaM2": float(site_spec.get("area_m2") or ((site_spec["width_mm"] * site_spec["depth_mm"]) / 1e6)),
        "IsIrregularLot": bool(site_spec.get("is_irregular_lot", False)),
        "RoadWidthM": float(pc.get("road_width_m") or 6.0),
        "MaxBalconyOverhangM": float(pc.get("max_balcony_overhang_m") or 0.0),
        "MaxDensityPct": float(pc.get("max_density_pct") or 100.0),
        "PolygonVertices": json.dumps(site_spec.get("polygon_mm") or []),
    }
    if cad.get("origin_vn2000_m"):
        site_props["VN2000Origin"] = json.dumps(cad["origin_vn2000_m"])
    ifcopenshell.api.pset.edit_pset(f, pset=site_ps, properties=site_props)

    bldg = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuilding", name=spec.get("name", "Công trình Nhà phố"))
    bldg.GlobalId = spec["building_ifc_guid"]
    ifcopenshell.api.aggregate.assign_object(f, products=[bldg], relating_object=site)
    if spec.get("mep_sleeves") or spec.get("mep_plumbing_schedule") or spec.get("elec_schedule"):
        mep_ps = ifcopenshell.api.pset.add_pset(f, product=bldg, name="Pset_MEP_Coordination")
        esch_b = spec.get("elec_schedule") or {}
        ifcopenshell.api.pset.edit_pset(
            f,
            pset=mep_ps,
            properties={
                "SleeveCount": len(spec.get("mep_sleeves") or []),
                "SlopedDrainSegments": len(spec.get("mep_plumbing_schedule") or []),
                "TotalElectricalCalcKw": float(esch_b.get("total_calc_kw") or 0.0),
                "MsbMainBreaker": str(esch_b.get("msb_main_breaker") or ""),
                "EarthingTargetOhm": float((esch_b.get("earthing_and_lightning") or {}).get("target_resistance_ohm") or 4.0),
            },
        )

    # Create Storeys
    storey_entities = {}
    storey_specs = {}
    for st in spec.get("storeys") or []:
        sid = st["id"]
        st_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuildingStorey", name=st.get("name", sid))
        st_ent.GlobalId = st["ifc_guid"]
        z_m = st["elevation_mm"] / 1000.0
        ifcopenshell.api.geometry.edit_object_placement(f, product=st_ent, matrix=_mat4(0.0, 0.0, z_m), is_si=True)
        st_ent.Elevation = float(st["elevation_mm"])
        ifcopenshell.api.aggregate.assign_object(f, products=[st_ent], relating_object=bldg)
        storey_entities[sid] = st_ent
        storey_specs[sid] = st

    # Create Spaces (`IfcSpace`)
    space_entities = {}
    for sp in spec.get("spaces") or []:
        if sp.get("kind") == "void":
            continue
        sid = sp["storey_id"]
        st = storey_specs[sid]
        z_m = st["elevation_mm"] / 1000.0
        h_m = (sp.get("height_mm") or (st["height_mm"] - 250)) / 1000.0
        sp_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSpace", name=sp.get("name", sp["id"]))
        sp_ent.GlobalId = sp["ifc_guid"]
        sp_ent.LongName = sp.get("name", sp["id"])
        if "polygon_mm" in sp and sp["polygon_mm"]:
            poly_m = [(pt[0] / 1000.0, pt[1] / 1000.0) for pt in sp["polygon_mm"]]
            rep = ifcopenshell.api.geometry.add_slab_representation(f, context=body_ctx, depth=h_m, polyline=poly_m)
            ifcopenshell.api.geometry.assign_representation(f, product=sp_ent, representation=rep)
            ifcopenshell.api.geometry.edit_object_placement(f, product=sp_ent, matrix=_mat4(0.0, 0.0, z_m), is_si=True)
            sp_area_m2 = abs(
                0.5 * sum(
                    poly_m[i][0] * poly_m[(i + 1) % len(poly_m)][1]
                    - poly_m[(i + 1) % len(poly_m)][0] * poly_m[i][1]
                    for i in range(len(poly_m))
                )
            )
        else:
            x, y, w, d = [v / 1000.0 for v in sp["rect_mm"]]
            rep = _box_rep(f, body_ctx, w, d, h_m)
            ifcopenshell.api.geometry.assign_representation(f, product=sp_ent, representation=rep)
            ifcopenshell.api.geometry.edit_object_placement(f, product=sp_ent, matrix=_mat4(x, y, z_m), is_si=True)
            sp_area_m2 = max(0.0, w * d)
        ifcopenshell.api.aggregate.assign_object(f, products=[sp_ent], relating_object=storey_entities[sid])
        _set_arch_pset(f, sp_ent, sp["id"], sp.get("status", "USER_CONFIRMED"), sp.get("kind", "room"), spec.get("source_id"))
        _add_base_qto(
            f,
            sp_ent,
            "Qto_SpaceBaseQuantities",
            {
                "NetFloorArea": sp_area_m2,
                "GrossFloorArea": sp_area_m2,
                "Height": h_m,
                "GrossVolume": sp_area_m2 * h_m,
            },
        )
        space_entities[sp["id"]] = sp_ent

    # Create Slabs (`IfcSlab` + stairwell/skylight & MEP shaft/riser openings via `IfcOpeningElement`)
    shafts_spec = list(spec.get("mep_shafts") or [])
    riser_runs = (
        list(spec.get("mep_runs") or [])
        + list(spec.get("elec_runs") or [])
        + list(spec.get("subsystem_runs") or [])
    )
    for sl in spec.get("slabs") or []:
        sid = sl["storey_id"]
        st = storey_specs[sid]
        t_m = sl.get("thickness_mm", 120) / 1000.0
        z_m = (st["elevation_mm"] + int(sl.get("z_offset_mm", -int(sl.get("thickness_mm", 120))))) / 1000.0
        sl_ent = ifcopenshell.api.root.create_entity(
            f, ifc_class="IfcSlab", predefined_type="ROOF" if st.get("is_roof") else "FLOOR", name=sl.get("name", sl["id"])
        )
        sl_ent.GlobalId = sl["ifc_guid"]
        if "polygon_mm" in sl and sl["polygon_mm"]:
            poly_m = [(pt[0] / 1000.0, pt[1] / 1000.0) for pt in sl["polygon_mm"]]
            rep = ifcopenshell.api.geometry.add_slab_representation(f, context=body_ctx, depth=t_m, polyline=poly_m)
            ifcopenshell.api.geometry.assign_representation(f, product=sl_ent, representation=rep)
            ifcopenshell.api.geometry.edit_object_placement(f, product=sl_ent, matrix=_mat4(0.0, 0.0, z_m), is_si=True)
            sx0, sy0 = min(p[0] for p in sl["polygon_mm"]), min(p[1] for p in sl["polygon_mm"])
            sx1, sy1 = max(p[0] for p in sl["polygon_mm"]), max(p[1] for p in sl["polygon_mm"])
        else:
            sx0, sy0, sw_mm, sd_mm = [float(v) for v in sl["rect_mm"]]
            sx1, sy1 = sx0 + sw_mm, sy0 + sd_mm
            x, y, w, d = sx0 / 1000.0, sy0 / 1000.0, sw_mm / 1000.0, sd_mm / 1000.0
            rep = _box_rep(f, body_ctx, w, d, t_m)
            ifcopenshell.api.geometry.assign_representation(f, product=sl_ent, representation=rep)
            ifcopenshell.api.geometry.edit_object_placement(f, product=sl_ent, matrix=_mat4(x, y, z_m), is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[sl_ent], relating_structure=storey_entities[sid])
        _set_arch_pset(f, sl_ent, sl["id"], sl.get("status", "USER_CONFIRMED"), "slab", spec.get("source_id"))

        # Cut stairwell, skylight & MEP shaft/riser sleeve voids in slab (deduplicating overlapping openings)
        void_rects = []

        def _is_box_covered(bx0: float, by0: float, bx1: float, by1: float) -> bool:
            return any(r[0] <= bx0 + 1.0 and r[1] <= by0 + 1.0 and r[0] + r[2] >= bx1 - 1.0 and r[1] + r[3] >= by1 - 1.0 for r in void_rects)

        def _append_void(cand: list[float]) -> None:
            cx0, cy0, cw, cd = [float(v) for v in cand[:4]]
            if cw <= 10.0 or cd <= 10.0:
                return
            cx1, cy1 = cx0 + cw, cy0 + cd
            c_area = cw * cd
            for idx_e, ex in enumerate(void_rects):
                ix = max(0.0, min(cx1, ex[0] + ex[2]) - max(cx0, ex[0]))
                iy = max(0.0, min(cy1, ex[1] + ex[3]) - max(cy0, ex[1]))
                if ix * iy >= 0.70 * min(c_area, ex[2] * ex[3]):
                    if cx0 <= ex[0] and cy0 <= ex[1] and cx1 >= ex[0] + ex[2] and cy1 >= ex[1] + ex[3]:
                        void_rects[idx_e] = [cx0, cy0, cw, cd]
                    return
            void_rects.append([cx0, cy0, cw, cd])

        for vr in sorted((sl.get("void_rects_mm") or []), key=lambda r: float(r[2]) * float(r[3]), reverse=True):
            _append_void(vr)

        z_bot_mm = z_m * 1000.0
        z_top_mm = (z_m + t_m) * 1000.0
        if sl.get("elevated") is not False:
            for sh in shafts_spec:
                sr = [float(v) for v in (sh.get("rect_mm") or [0, 0, 0, 0])[:4]]
                if sr[2] <= 0 or sr[3] <= 0:
                    continue
                ox0 = max(sx0 + 15.0, sr[0] - 25.0)
                oy0 = max(sy0 + 15.0, sr[1] - 25.0)
                ox1 = min(sx1 - 15.0, sr[0] + sr[2] + 25.0)
                oy1 = min(sy1 - 15.0, sr[1] + sr[3] + 25.0)
                if ox1 - ox0 >= 80.0 and oy1 - oy0 >= 80.0 and not _is_box_covered(ox0, oy0, ox1, oy1):
                    _append_void([ox0, oy0, ox1 - ox0, oy1 - oy0])
        for rr in sorted(riser_runs, key=lambda r: float(r.get("diameter_mm", 32)), reverse=True):
            p1 = rr.get("start_mm") or [0, 0, 0]
            p2 = rr.get("end_mm") or [0, 0, 0]
            if abs(float(p2[2]) - float(p1[2])) < 120.0:
                continue
            if math.hypot(float(p2[0]) - float(p1[0]), float(p2[1]) - float(p1[1])) > 60.0:
                continue
            rz0, rz1 = min(float(p1[2]), float(p2[2])), max(float(p1[2]), float(p2[2]))
            if rz1 <= z_bot_mm - 5.0 or rz0 >= z_top_mm + 5.0:
                continue
            rx_m, ry_m = 0.5 * (float(p1[0]) + float(p2[0])), 0.5 * (float(p1[1]) + float(p2[1]))
            if not ((sx0 + 20.0) <= rx_m <= (sx1 - 20.0) and (sy0 + 20.0) <= ry_m <= (sy1 - 20.0)):
                continue
            sz = max(100.0, float(rr.get("diameter_mm", 32)) + 50.0)
            half = sz * 0.5
            ox0 = max(sx0 + 15.0, rx_m - half)
            oy0 = max(sy0 + 15.0, ry_m - half)
            ox1 = min(sx1 - 15.0, rx_m + half)
            oy1 = min(sy1 - 15.0, ry_m + half)
            if ox1 - ox0 >= 60.0 and oy1 - oy0 >= 60.0 and not _is_box_covered(ox0, oy0, ox1, oy1):
                _append_void([ox0, oy0, ox1 - ox0, oy1 - oy0])

        for v_idx, vr in enumerate(void_rects):
            vx, vy, vw, vd = [v / 1000.0 for v in vr]
            op_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcOpeningElement", name=f"{sl['id']}_VOID_{v_idx+1}")
            vrep = _box_rep(f, body_ctx, vw, vd, t_m + 0.04)
            ifcopenshell.api.geometry.assign_representation(f, product=op_ent, representation=vrep)
            ifcopenshell.api.geometry.edit_object_placement(f, product=op_ent, matrix=_mat4(vx, vy, z_m - 0.02), is_si=True)
            ifcopenshell.api.feature.add_feature(f, feature=op_ent, element=sl_ent)

        if "polygon_mm" in sl and sl["polygon_mm"]:
            p_m = [(pt[0] / 1000.0, pt[1] / 1000.0) for pt in sl["polygon_mm"]]
            sl_gross_area = abs(
                0.5 * sum(p_m[i][0] * p_m[(i + 1) % len(p_m)][1] - p_m[(i + 1) % len(p_m)][0] * p_m[i][1] for i in range(len(p_m)))
            )
        else:
            sl_gross_area = max(0.0, (sx1 - sx0) * (sy1 - sy0) / 1e6)
        void_area_m2 = sum((vr[2] * vr[3]) / 1e6 for vr in void_rects)
        sl_net_area = max(0.0, sl_gross_area - void_area_m2)
        _add_base_qto(
            f,
            sl_ent,
            "Qto_SlabBaseQuantities",
            {
                "Width": t_m,
                "GrossArea": sl_gross_area,
                "NetArea": sl_net_area,
                "GrossVolume": sl_net_area * t_m,
            },
        )

    # Create Structural Columns & Beams
    for col in spec.get("columns") or []:
        sid = col["storey_id"]
        st = storey_specs[sid]
        cx, cy = col["center_mm"][0] / 1000.0, col["center_mm"][1] / 1000.0
        cw, cd = col["size_mm"][0] / 1000.0, col["size_mm"][1] / 1000.0
        ch = st["height_mm"] / 1000.0
        z_m = st["elevation_mm"] / 1000.0
        c_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcColumn", name=col["id"])
        c_ent.GlobalId = col["ifc_guid"]
        rep = _box_rep(f, body_ctx, cw, cd, ch)
        ifcopenshell.api.geometry.assign_representation(f, product=c_ent, representation=rep)
        ifcopenshell.api.geometry.edit_object_placement(f, product=c_ent, matrix=_mat4(cx - cw / 2.0, cy - cd / 2.0, z_m), is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[c_ent], relating_structure=storey_entities[sid])
        _set_arch_pset(f, c_ent, col["id"], col.get("status", "ASSUMED"), "column", spec.get("source_id"))
        _add_base_qto(
            f,
            c_ent,
            "Qto_ColumnBaseQuantities",
            {"Length": ch, "CrossSectionArea": cw * cd, "GrossVolume": cw * cd * ch},
        )

    for bm in spec.get("beams") or []:
        sid = bm["storey_id"]
        st = storey_specs[sid]
        x1, y1 = bm["start_mm"][0] / 1000.0, bm["start_mm"][1] / 1000.0
        x2, y2 = bm["end_mm"][0] / 1000.0, bm["end_mm"][1] / 1000.0
        L_m = math.hypot(x2 - x1, y2 - y1)
        yaw = math.atan2(y2 - y1, x2 - x1)
        bw, bh = bm["size_mm"][0] / 1000.0, bm["size_mm"][1] / 1000.0
        z_m = (st["elevation_mm"] + st["height_mm"]) / 1000.0 - bh
        b_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBeam", name=bm["id"])
        b_ent.GlobalId = bm["ifc_guid"]
        rep = ifcopenshell.api.geometry.add_wall_representation(
            f, context=body_ctx, length=L_m, height=bh, thickness=bw, offset=-bw / 2.0
        )
        ifcopenshell.api.geometry.assign_representation(f, product=b_ent, representation=rep)
        ifcopenshell.api.geometry.edit_object_placement(f, product=b_ent, matrix=_mat4(x1, y1, z_m, yaw), is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[b_ent], relating_structure=storey_entities[sid])
        _set_arch_pset(f, b_ent, bm["id"], bm.get("status", "ASSUMED"), "beam", spec.get("source_id"))
        _add_base_qto(
            f,
            b_ent,
            "Qto_BeamBaseQuantities",
            {"Length": L_m, "CrossSectionArea": bw * bh, "GrossVolume": L_m * bw * bh},
        )

    # Create Walls (`IfcWall`)
    wall_entities = {}
    wall_geom_info = {}
    for w in spec.get("walls") or []:
        sid = w["storey_id"]
        st = storey_specs[sid]
        x1, y1 = w["start_mm"][0] / 1000.0, w["start_mm"][1] / 1000.0
        x2, y2 = w["end_mm"][0] / 1000.0, w["end_mm"][1] / 1000.0
        L_m = math.hypot(x2 - x1, y2 - y1)
        yaw = math.atan2(y2 - y1, x2 - x1)
        t_m = w.get("thickness_mm", 100) / 1000.0
        h_m = (w.get("height_mm") or max(500, st["height_mm"] - 250)) / 1000.0
        z_m = (st["elevation_mm"] + int(w.get("base_offset_mm", 0))) / 1000.0

        w_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWall", name=w.get("name", w["id"]))
        w_ent.GlobalId = w["ifc_guid"]
        rep = ifcopenshell.api.geometry.add_wall_representation(
            f, context=body_ctx, length=L_m, height=h_m, thickness=t_m, offset=-t_m / 2.0
        )
        ifcopenshell.api.geometry.assign_representation(f, product=w_ent, representation=rep)
        ifcopenshell.api.geometry.edit_object_placement(f, product=w_ent, matrix=_mat4(x1, y1, z_m, yaw), is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[w_ent], relating_structure=storey_entities[sid])
        _set_arch_pset(
            f, w_ent, w["id"], w.get("status", "USER_CONFIRMED"), "wall", spec.get("source_id"),
            {"AssemblyId": w.get("assembly_id", "WALL"), "IsExterior": bool(w.get("is_exterior", False))},
        )
        _add_base_qto(
            f,
            w_ent,
            "Qto_WallBaseQuantities",
            {
                "Length": L_m,
                "Width": t_m,
                "Height": h_m,
                "GrossSideArea": L_m * h_m,
                "GrossVolume": L_m * t_m * h_m,
            },
        )
        wall_entities[w["id"]] = w_ent
        wall_geom_info[w["id"]] = {"x1": x1, "y1": y1, "z": z_m, "yaw": yaw, "t": t_m, "L": L_m, "h": h_m}

    # Create Openings (`IfcOpeningElement`) + Doors/Windows (`IfcDoor` / `IfcWindow`) with Void & Fill!
    for op in spec.get("openings") or []:
        sid = op["storey_id"]
        wid = op["host_wall_id"]
        wg = wall_geom_info[wid]
        w_ent = wall_entities[wid]
        sku_d = cat.get(op["sku"], {})
        ow_m = (op.get("width_mm") or sku_d.get("width_mm") or 900) / 1000.0
        oh_m = (op.get("height_mm") or sku_d.get("height_mm") or 2100) / 1000.0
        raw_sill = op.get("sill_height_mm") if op.get("sill_height_mm") is not None else op.get("sill_mm")
        if raw_sill is None:
            raw_sill = 0 if op.get("kind") == "door" else 900
        sill_m = int(raw_sill) / 1000.0
        off_m = op["offset_mm"] / 1000.0

        ux, uy = math.cos(wg["yaw"]), math.sin(wg["yaw"])
        nx, ny = -uy, ux
        ox = wg["x1"] + ux * off_m - nx * (wg["t"] * 0.7)
        oy = wg["y1"] + uy * off_m - ny * (wg["t"] * 0.7)
        oz = wg["z"] + sill_m

        pid_str = str(spec.get("project_id") or "AA-PROJ")
        void_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcOpeningElement", name=f"VOID_{op['id']}")
        void_ent.GlobalId = op.get("opening_void_guid") or deterministic_ifc_guid(pid_str, f"VOID:{op['id']}")
        vrep = ifcopenshell.api.geometry.add_wall_representation(
            f, context=body_ctx, length=ow_m, height=oh_m, thickness=wg["t"] * 1.4
        )
        ifcopenshell.api.geometry.assign_representation(f, product=void_ent, representation=vrep)
        ifcopenshell.api.geometry.edit_object_placement(f, product=void_ent, matrix=_mat4(ox, oy, oz, wg["yaw"]), is_si=True)
        ifcopenshell.api.feature.add_feature(f, feature=void_ent, element=w_ent)

        ifc_cls = "IfcDoor" if op.get("kind") == "door" else "IfcWindow"
        fill_ent = ifcopenshell.api.root.create_entity(f, ifc_class=ifc_cls, name=op["id"])
        fill_ent.GlobalId = op.get("ifc_guid") or deterministic_ifc_guid(pid_str, f"OPEN:{op['id']}")
        fill_ent.OverallWidth = float(ow_m * 1000.0)
        fill_ent.OverallHeight = float(oh_m * 1000.0)
        fd_m = (sku_d.get("depth_mm") or 90) / 1000.0
        frep = ifcopenshell.api.geometry.add_wall_representation(
            f, context=body_ctx, length=ow_m, height=oh_m, thickness=fd_m, offset=-fd_m / 2.0
        )
        ifcopenshell.api.geometry.assign_representation(f, product=fill_ent, representation=frep)
        fx = wg["x1"] + ux * off_m
        fy = wg["y1"] + uy * off_m
        ifcopenshell.api.geometry.edit_object_placement(f, product=fill_ent, matrix=_mat4(fx, fy, oz, wg["yaw"]), is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[fill_ent], relating_structure=storey_entities[sid])
        ifcopenshell.api.feature.add_filling(f, opening=void_ent, element=fill_ent)
        _set_arch_pset(f, fill_ent, op["id"], op.get("status", "VERIFIED"), op["kind"], spec.get("source_id"), {"SKU": op["sku"]})
        _add_base_qto(
            f,
            fill_ent,
            "Qto_DoorBaseQuantities" if ifc_cls == "IfcDoor" else "Qto_WindowBaseQuantities",
            {"Width": ow_m, "Height": oh_m, "Area": ow_m * oh_m},
        )

    # Create Stairs (`IfcStair` parent assembly aggregating `IfcStairFlight`)
    pid_str = str(spec.get("project_id") or "AA")
    for st_item in spec.get("stairs") or []:
        sid = st_item["storey_id"]
        st = storey_specs[sid]
        x, y, w, d = [v / 1000.0 for v in st_item["rect_mm"]]
        z_m = st["elevation_mm"] / 1000.0
        h_m = st["height_mm"] / 1000.0
        layout_raw = str(st_item.get("layout") or "").lower()
        stair_ptype = "HALF_TURN_STAIR" if ("u_turn" in layout_raw or "half" in layout_raw) else "STRAIGHT_RUN_STAIR"
        stair_ent = ifcopenshell.api.root.create_entity(
            f, ifc_class="IfcStair", predefined_type=stair_ptype, name=f"{st_item['id']}_ASSEMBLY"
        )
        stair_ent.GlobalId = deterministic_ifc_guid(pid_str, f"IFCSTAIR:{st_item['id']}")
        ifcopenshell.api.geometry.edit_object_placement(f, product=stair_ent, matrix=_mat4(x, y, z_m), is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[stair_ent], relating_structure=storey_entities[sid])
        _set_arch_pset(f, stair_ent, f"{st_item['id']}_ASSEMBLY", "VERIFIED", "stair_assembly", spec.get("source_id"))
        _add_base_qto(f, stair_ent, "Qto_StairBaseQuantities", {"Length": d, "Width": w, "Height": h_m})

        sf = ifcopenshell.api.root.create_entity(f, ifc_class="IfcStairFlight", name=st_item["id"])
        sf.GlobalId = st_item["ifc_guid"]
        sf.NumberOfRisers = int(st_item["num_risers"])
        sf.RiserHeight = float(st_item["riser_height_mm"])
        sf.TreadLength = float(st_item["tread_depth_mm"])
        # Real treads + landing slabs (same geometry as the 3D model), relative to the stair-rect placement
        sb = stair_solid_boxes_mm(st_item, float(st["elevation_mm"]), float(st["height_mm"]), float((spec.get("site") or {}).get("width_mm") or 16000.0))
        ox_mm, oy_mm, oz_mm = x * 1000.0, y * 1000.0, float(st["elevation_mm"])
        rep = _boxes_rep(f, body_ctx, [(b[0] - ox_mm, b[1] - oy_mm, b[2] - oz_mm, b[3] - ox_mm, b[4] - oy_mm, b[5] - oz_mm)
                                       for b in [t for _, t in sb["treads"]] + sb["landings"]])
        ifcopenshell.api.geometry.assign_representation(f, product=sf, representation=rep)
        ifcopenshell.api.geometry.edit_object_placement(f, product=sf, matrix=_mat4(x, y, z_m), is_si=True)
        ifcopenshell.api.aggregate.assign_object(f, products=[sf], relating_object=stair_ent)
        _set_arch_pset(f, sf, st_item["id"], "VERIFIED", "stair", spec.get("source_id"),
                       {"TreadBlocks": len(sb["treads"]), "LandingSlabs": len(sb["landings"]),
                        "FlightOneRisers": int(st_item.get("flight1_risers") or (int(st_item["num_risers"]) + 1) // 2)})

    # Create Railings (`IfcRailing`) & Facade Shading Elements (`IfcShadingDevice`)
    for rl in spec.get("railings") or []:
        sid = rl["storey_id"]
        st = storey_specs[sid]
        x1, y1 = rl["start_mm"][0] / 1000.0, rl["start_mm"][1] / 1000.0
        x2, y2 = rl["end_mm"][0] / 1000.0, rl["end_mm"][1] / 1000.0
        L_m = math.hypot(x2 - x1, y2 - y1)
        yaw = math.atan2(y2 - y1, x2 - x1)
        z_m = st["elevation_mm"] / 1000.0
        r_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcRailing", predefined_type="BALUSTRADE", name=rl["id"])
        r_ent.GlobalId = rl["ifc_guid"]
        rep = ifcopenshell.api.geometry.add_wall_representation(
            f, context=body_ctx, length=L_m, height=rl.get("height_mm", 1100) / 1000.0, thickness=0.02, offset=-0.01
        )
        ifcopenshell.api.geometry.assign_representation(f, product=r_ent, representation=rep)
        ifcopenshell.api.geometry.edit_object_placement(f, product=r_ent, matrix=_mat4(x1, y1, z_m, yaw), is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[r_ent], relating_structure=storey_entities[sid])
        _set_arch_pset(f, r_ent, rl["id"], "VERIFIED", "railing", spec.get("source_id"))

    for fe in spec.get("facade_elements") or []:
        sid = fe["storey_id"]
        mn = [v / 1000.0 for v in fe["bbox_min_mm"]]
        mx = [v / 1000.0 for v in fe["bbox_max_mm"]]
        fe_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcShadingDevice", name=fe["id"])
        fe_ent.GlobalId = fe["ifc_guid"]
        rep = _box_rep(f, body_ctx, max(0.05, mx[0] - mn[0]), max(0.05, mx[1] - mn[1]), max(0.05, mx[2] - mn[2]))
        ifcopenshell.api.geometry.assign_representation(f, product=fe_ent, representation=rep)
        ifcopenshell.api.geometry.edit_object_placement(f, product=fe_ent, matrix=_mat4(mn[0], mn[1], mn[2]), is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[fe_ent], relating_structure=storey_entities[sid])
        _set_arch_pset(f, fe_ent, fe["id"], fe.get("status", "VERIFIED"), fe.get("kind", "facade"), spec.get("source_id"))

    # Create Sanitary Terminals, Kitchen, Furniture & MEP Distribution Ports
    from . import mep_port_graph

    plumbing_sys = ifcopenshell.api.system.add_system(f, ifc_class="IfcDistributionSystem")
    plumbing_sys.Name = "SYS_PLUMBING_WATER_AND_DRAIN"
    fx_ports_all = []
    eq_ports_all = []

    for fx in spec.get("fixtures") or []:
        sid = fx["storey_id"]
        sku_d = cat.get(fx["sku"], {})
        ifc_cls = sku_d.get("ifc_class", "IfcFurniture")
        bb = fx["size_mm"] if (isinstance(fx.get("size_mm"), list) and len(fx["size_mm"]) == 3 and all(float(v) > 0 for v in fx["size_mm"])) else sku_d.get("bbox_mm", [600, 600, 750])
        sx, sy, sz = bb[0] / 1000.0, bb[1] / 1000.0, bb[2] / 1000.0
        px, py, pz = [v / 1000.0 for v in fx["pos_mm"]]
        yaw = math.radians(float(fx.get("rot_deg", 0.0)))

        fx_ent = ifcopenshell.api.root.create_entity(f, ifc_class=ifc_cls, name=fx["id"])
        fx_ent.GlobalId = fx["ifc_guid"]
        rep = _box_rep(f, body_ctx, sx, sy, sz)
        ifcopenshell.api.geometry.assign_representation(f, product=fx_ent, representation=rep)
        ifcopenshell.api.geometry.edit_object_placement(f, product=fx_ent, matrix=_mat4(px - sx / 2.0, py - sy / 2.0, pz, yaw), is_si=True)
        target_container = space_entities.get(fx.get("space_id")) or storey_entities[sid]
        ifcopenshell.api.spatial.assign_container(f, products=[fx_ent], relating_structure=target_container)
        _set_arch_pset(f, fx_ent, fx["id"], fx.get("status", "VERIFIED"), sku_d.get("category", "fixture"), spec.get("source_id"), {"SKU": fx["sku"]})

        z_floor_fx = float((storey_specs.get(sid) or {}).get("elevation_mm") or 0.0)
        wet_fp = mep_port_graph.compute_fixture_world_ports(fx, z_floor_fx, cat, spaces=spec.get("spaces"))
        if wet_fp is not None:
            pset_hyd = ifcopenshell.api.pset.add_pset(f, product=fx_ent, name="Pset_CustomPlumbingDesign")
            ifcopenshell.api.pset.edit_pset(
                f,
                pset=pset_hyd,
                properties={
                    "FixtureKind": str(wet_fp["kind"]),
                    "FixtureUnits_WSFU": float(wet_fp["wsfu"]),
                    "DischargeUnits_DFU": float(wet_fp["dfu"]),
                    "ColdWaterDN_mm": int(wet_fp["cold_dn_mm"]),
                    "HotWaterDN_mm": int(wet_fp["hot_dn_mm"]),
                    "DrainDN_mm": int(wet_fp["drain_dn_mm"]),
                    "IsSoilWaste": bool(wet_fp["is_soil"]),
                    "PipeSizingStandard": "TCVN 4513:1988 / TCVN 4474:1987 / BS EN 806-3 / BS EN 12056-2",
                },
            )
            p_defs = [("cold_water_in", "SINK", wet_fp["cold_in"])]
            if wet_fp["hot_in"] is not None:
                p_defs.append(("hot_water_in", "SINK", wet_fp["hot_in"]))
            p_defs.append(("soil_drain_out" if wet_fp["is_soil"] else "grey_drain_out", "SOURCE", wet_fp["drain_out"]))
            for p_idx, (pk_name, p_dir, p_xyz) in enumerate(p_defs):
                port = ifcopenshell.api.system.add_port(f, element=fx_ent)
                port.Name = f"{fx['id']}_P{p_idx + 1}_{pk_name}"
                try:
                    port.FlowDirection = p_dir
                except Exception:
                    pass
                fx_ports_all.append((port, pk_name, p_dir, p_xyz))
        else:
            for p_idx, pdef in enumerate(sku_d.get("ports") or []):
                port = ifcopenshell.api.system.add_port(f, element=fx_ent)
                port.Name = f"{fx['id']}_P{p_idx+1}_{pdef['kind']}"
                off_mm = pdef.get("offset_mm") or [0, 0, 0]
                fx_ports_all.append((port, pdef["kind"], "SOURCEANDSINK", [fx["pos_mm"][0] + off_mm[0], fx["pos_mm"][1] + off_mm[1], fx["pos_mm"][2] + off_mm[2]]))

        # Real chairs of a dining set (catalog seating -> seating.world_chairs, the same chairs plans and 3D draw)
        if sku_d.get("seating"):
            from .seating import resolve as _seat_resolve, world_chairs
            chair_ref = (_seat_resolve(sku_d) or {}).get("chair_ref")
            for ci, ch in enumerate(world_chairs(fx, sku_d)):
                cw, cd, chh = ch["w"] / 1000.0, ch["d"] / 1000.0, ch["h"] / 1000.0
                a = math.radians(ch["yaw_deg"])
                ca, sa = math.cos(a), math.sin(a)
                cx, cy = ch["x"] / 1000.0, ch["y"] / 1000.0
                ch_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcFurniture", predefined_type="CHAIR", name=f"{fx['id']}_CH{ci + 1}")
                ch_ent.GlobalId = deterministic_ifc_guid(spec["project_id"], f"{fx['id']}_CH{ci + 1}")
                ifcopenshell.api.geometry.assign_representation(f, product=ch_ent, representation=_box_rep(f, body_ctx, cw, cd, chh))
                ifcopenshell.api.geometry.edit_object_placement(
                    f, product=ch_ent, matrix=_mat4(cx - (ca * cw - sa * cd) / 2.0, cy - (sa * cw + ca * cd) / 2.0, pz, a), is_si=True)
                ifcopenshell.api.spatial.assign_container(f, products=[ch_ent], relating_structure=target_container)
                _set_arch_pset(f, ch_ent, f"{fx['id']}_CH{ci + 1}", fx.get("status", "VERIFIED"), "furniture", spec.get("source_id"),
                               {"SKU": str(chair_ref or ""), "DiningSet": fx["id"]})

    # Create Shallow Footings (`IfcFooting`)
    for ftg in spec.get("footings") or []:
        sid = ftg["storey_id"]
        fx, fy, fw, fd = [v / 1000.0 for v in ftg["rect_mm"]]
        fh = ftg.get("thickness_mm", 450) / 1000.0
        z_bot = (ftg.get("top_z_mm", -350) - ftg.get("thickness_mm", 450)) / 1000.0
        ft_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcFooting", predefined_type="PAD_FOOTING", name=ftg["id"])
        ft_ent.GlobalId = ftg["ifc_guid"]
        rep = _box_rep(f, body_ctx, fw, fd, fh)
        ifcopenshell.api.geometry.assign_representation(f, product=ft_ent, representation=rep)
        ifcopenshell.api.geometry.edit_object_placement(f, product=ft_ent, matrix=_mat4(fx, fy, z_bot), is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[ft_ent], relating_structure=storey_entities[sid])
        _set_arch_pset(f, ft_ent, ftg["id"], ftg.get("status", "ASSUMED"), "footing", spec.get("source_id"))

    # Create 3D Routed MEP Pipe Segments (`IfcPipeSegment`) & Fittings (`IfcPipeFitting`)
    pipe_products = []
    pipe_segments_all = []
    hyd_meta = (spec.get("mep_water_system") or {}).get("hydraulics") or {}
    for run in spec.get("mep_runs") or []:
        sid = run["storey_id"]
        p1 = [v / 1000.0 for v in run["start_mm"]]
        p2 = [v / 1000.0 for v in run["end_mm"]]
        dm = max(0.02, float(run.get("diameter_mm", 32)) / 1000.0)
        dx, dy, dz = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
        p_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcPipeSegment", name=run["id"])
        p_ent.GlobalId = run["ifc_guid"]
        if math.hypot(dx, dy) >= abs(dz):
            L_xy = max(0.02, math.hypot(dx, dy))
            yaw = math.atan2(dy, dx)
            rep = ifcopenshell.api.geometry.add_wall_representation(
                f, context=body_ctx, length=L_xy, height=dm, thickness=dm, offset=-0.5 * dm
            )
            ifcopenshell.api.geometry.assign_representation(f, product=p_ent, representation=rep)
            ifcopenshell.api.geometry.edit_object_placement(f, product=p_ent, matrix=_mat4(p1[0], p1[1], min(p1[2], p2[2]), yaw), is_si=True)
        else:
            L_z = max(0.02, abs(dz))
            rep = _box_rep(f, body_ctx, dm, dm, L_z)
            ifcopenshell.api.geometry.assign_representation(f, product=p_ent, representation=rep)
            ifcopenshell.api.geometry.edit_object_placement(f, product=p_ent, matrix=_mat4(p1[0] - 0.5 * dm, p1[1] - 0.5 * dm, min(p1[2], p2[2])), is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[p_ent], relating_structure=storey_entities[sid])
        _set_arch_pset(
            f, p_ent, run["id"], run.get("status", "VERIFIED"), "mep_pipe", spec.get("source_id"),
            {
                "System": run["system"],
                "DiameterMm": int(run.get("diameter_mm", 32)),
                "SlopePct": run.get("slope_pct", 0.0),
                "InstallMode": str(run.get("install_mode") or "CONCEALED_ABOVE_CEILING"),
            },
        )
        pipe_products.append(p_ent)
        pipe_segments_all.append((p_ent, str(run["system"]), run["start_mm"], run["end_mm"]))

    for fit in spec.get("mep_fittings") or []:
        sid = fit["storey_id"]
        px, py, pz = [v / 1000.0 for v in fit["pos_mm"]]
        f_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcPipeFitting", name=fit["id"])
        f_ent.GlobalId = fit["ifc_guid"]
        rep = _box_rep(f, body_ctx, 0.09, 0.09, 0.09)
        ifcopenshell.api.geometry.assign_representation(f, product=f_ent, representation=rep)
        ifcopenshell.api.geometry.edit_object_placement(f, product=f_ent, matrix=_mat4(px - 0.045, py - 0.045, pz - 0.045), is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[f_ent], relating_structure=storey_entities[sid])
        _set_arch_pset(f, f_ent, fit["id"], fit.get("status", "VERIFIED"), "mep_fitting", spec.get("source_id"), {"FittingKind": fit["kind"]})
        pipe_products.append(f_ent)

    for eq in spec.get("mep_equipment") or []:
        sid_eq = eq["storey_id"] if eq.get("storey_id") in storey_entities else next(iter(storey_entities))
        px, py, pz = [float(v) / 1000.0 for v in (eq.get("pos_mm") or [0.0, 0.0, 0.0])]
        sx, sy, sz = [max(0.15, float(v) / 1000.0) for v in (eq.get("size_mm") or [600, 600, 600])]
        cls_eq = str(eq.get("ifc_class") or "IfcDistributionElement")
        try:
            eq_ent = ifcopenshell.api.root.create_entity(f, ifc_class=cls_eq, name=eq["id"])
        except Exception:
            eq_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcDistributionElement", name=eq["id"])
        eq_ent.GlobalId = eq["ifc_guid"]
        rep = _box_rep(f, body_ctx, sx, sy, sz)
        ifcopenshell.api.geometry.assign_representation(f, product=eq_ent, representation=rep)
        ifcopenshell.api.geometry.edit_object_placement(f, product=eq_ent, matrix=_mat4(px - 0.5 * sx, py - 0.5 * sy, pz - 0.5 * sz), is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[eq_ent], relating_structure=storey_entities[sid_eq])
        pset_eq = {"Kind": str(eq.get("kind") or ""), "Label": str(eq.get("label") or "")}
        for sk, sv in (eq.get("specs") or {}).items():
            pset_eq[str(sk)] = sv if isinstance(sv, (int, float, bool)) else str(sv)
        _set_arch_pset(f, eq_ent, eq["id"], eq.get("status", "VERIFIED"), "mep_equipment", spec.get("source_id"), pset_eq)
        if hyd_meta:
            pset_ehyd = ifcopenshell.api.pset.add_pset(f, product=eq_ent, name="Pset_CustomPlumbingDesign")
            ifcopenshell.api.pset.edit_pset(
                f,
                pset=pset_ehyd,
                properties={
                    "TotalWSFU": float(hyd_meta.get("total_wsfu") or 0.0),
                    "TotalDFU": float(hyd_meta.get("total_dfu") or 0.0),
                    "DesignFlowRate_Ls": float(hyd_meta.get("peak_flow_ls") or 0.0),
                    "PipeSizingStandard": "TCVN 4513:1988 / TCVN 4474:1987 / BS EN 806-3 / BS EN 12056-2",
                },
            )
        for p_idx, (pkey, pcoord) in enumerate((eq.get("ports_mm") or {}).items()):
            eport = ifcopenshell.api.system.add_port(f, element=eq_ent)
            eport.Name = f"{eq['id']}_P{p_idx + 1}_{pkey}"
            p_dir = "SINK" if "in" in str(pkey).lower() else "SOURCE"
            try:
                eport.FlowDirection = p_dir
            except Exception:
                pass
            eq_ports_all.append((eport, str(pkey), p_dir, pcoord))
        pipe_products.append(eq_ent)

    if pipe_products:
        ifcopenshell.api.system.assign_system(f, products=pipe_products, system=plumbing_sys)

    # Connect Sanitary Fixture & Equipment `IfcDistributionPort` -> Pipe `IfcDistributionPort` via `IfcRelConnectsPorts`
    def _connect_port_to_nearest_pipe(port_ent, pkind: str, pdir: str, pxyz: list):
        exp_fams = mep_port_graph._port_expected_families(pkind)
        pt = (float(pxyz[0]), float(pxyz[1]), float(pxyz[2]))
        best_seg = None
        best_d = 1e18
        for p_ent, psys, s_mm, e_mm in pipe_segments_all:
            if mep_port_graph._sys_family(psys) not in exp_fams:
                continue
            d_3d = mep_port_graph._point_to_segment_dist_3d(
                pt,
                (float(s_mm[0]), float(s_mm[1]), float(s_mm[2])),
                (float(e_mm[0]), float(e_mm[1]), float(e_mm[2])),
            )
            if d_3d < best_d:
                best_d = d_3d
                best_seg = p_ent
        if best_seg is not None and best_d <= 600.0:
            seg_port = ifcopenshell.api.system.add_port(f, element=best_seg)
            seg_port.Name = f"{best_seg.Name}_CONN_{port_ent.Name}"
            ifcopenshell.api.system.connect_port(f, port1=port_ent, port2=seg_port, direction=pdir)

    for fport, pkind, pdir, fxyz in fx_ports_all:
        _connect_port_to_nearest_pipe(fport, pkind, pdir, fxyz)
    for eport, pkind, pdir, exyz in eq_ports_all:
        _connect_port_to_nearest_pipe(eport, pkind, pdir, exyz)

    # Compile Engineer-Approved Structural Rebar (`IfcReinforcingBar`) when `approved_rebar_schedule` is supplied (`M4`)
    bbs_info = compute_approved_bbs(spec)
    if bbs_info.get("approved"):
        for rb in bbs_info["bars"]:
            sid_r = rb["storey_id"] if rb["storey_id"] in storey_entities else next(iter(storey_entities))
            rb_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcReinforcingBar", name=f"{rb['member_id']}_{rb['bar_mark']}")
            rb_ent.GlobalId = rb["ifc_guid"]
            rb_ent.NominalDiameter = float(rb["diameter_mm"])
            rb_ent.BarLength = float(rb["cut_length_mm"])
            px, py, pz = [v / 1000.0 for v in rb["pos_mm"]]
            d_m = max(0.012, rb["diameter_mm"] / 1000.0)
            L_m = min(4.5, max(0.2, rb["cut_length_mm"] / 1000.0))
            rep = _box_rep(f, body_ctx, L_m, d_m, d_m)
            ifcopenshell.api.geometry.assign_representation(f, product=rb_ent, representation=rep)
            ifcopenshell.api.geometry.edit_object_placement(f, product=rb_ent, matrix=_mat4(px, py, pz), is_si=True)
            ifcopenshell.api.spatial.assign_container(f, products=[rb_ent], relating_structure=storey_entities[sid_r])
            _set_arch_pset(
                f, rb_ent, rb["bar_mark"], "VERIFIED", "rebar", bbs_info["source_id"],
                {"SteelGrade": rb["grade"], "BarCount": rb["count"], "MassKg": rb["mass_kg"], "ApprovalId": bbs_info["approval_id"]},
            )

    # Create 3D Electrical Distribution Boards (`IfcElectricDistributionBoard`), Devices & Conduits (`IfcCableCarrierSegment`)
    elec_sys = ifcopenshell.api.system.add_system(f, ifc_class="IfcDistributionSystem")
    elec_sys.Name = "SYS_ELECTRICAL_POWER_AND_LIGHTING"
    elec_products = []

    def _orient_wall_dims(along_m: float, depth_m: float, wn: list | None) -> tuple[float, float]:
        if isinstance(wn, (list, tuple)) and len(wn) >= 2 and (abs(float(wn[0])) > 0.01 or abs(float(wn[1])) > 0.01):
            if abs(float(wn[0])) > abs(float(wn[1])):
                return depth_m, along_m
            return along_m, depth_m
        return along_m, depth_m

    for pnl in spec.get("elec_panels") or []:
        sid = pnl["storey_id"]
        px, py, pz = [v / 1000.0 for v in pnl["pos_mm"]]
        is_msb = "MSB" in pnl["id"]
        along_p, depth_p, ph_m = (0.50, 0.13, 0.70) if is_msb else (0.36, 0.12, 0.45)
        pw_m, pd_m = _orient_wall_dims(along_p, depth_p, pnl.get("wall_normal"))
        pb_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcElectricDistributionBoard", name=pnl["id"])
        pb_ent.GlobalId = pnl["ifc_guid"]
        rep = _box_rep(f, body_ctx, pw_m, pd_m, ph_m)
        ifcopenshell.api.geometry.assign_representation(f, product=pb_ent, representation=rep)
        ifcopenshell.api.geometry.edit_object_placement(f, product=pb_ent, matrix=_mat4(px - 0.5 * pw_m, py - 0.5 * pd_m, pz - 0.5 * ph_m), is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[pb_ent], relating_structure=storey_entities[sid])
        _set_arch_pset(
            f, pb_ent, pnl["id"], pnl.get("status", "VERIFIED"), "elec_panel", spec.get("source_id"),
            {
                "BreakerSpec": pnl.get("breaker", ""),
                "FeederCable": pnl.get("feeder_cable", ""),
                "InstallMode": str(pnl.get("install_mode") or "RECESSED_IN_WALL"),
            },
        )
        elec_products.append(pb_ent)

    # Tuple format: (ifc_class, (along_wall_m, depth_normal_m, height_z_m))
    dev_cls_map = {
        "LED_DOWNLIGHT": ("IfcLightFixture", (0.16, 0.16, 0.06)),
        "SWITCH": ("IfcSwitchingDevice", (0.116, 0.024, 0.080)),
        "OUTLET_16A": ("IfcOutlet", (0.120, 0.024, 0.080)),
        "OUTLET_IP44": ("IfcOutlet", (0.120, 0.026, 0.095)),
        "OUTLET_COUNTER_20A": ("IfcOutlet", (0.125, 0.024, 0.085)),
        "POWER_32A_STEAMER": ("IfcSwitchingDevice", (0.20, 0.13, 0.26)),
        "AC_INVERTER": ("IfcUnitaryEquipment", (0.90, 0.22, 0.29)),
        "EXHAUST_FAN": ("IfcUnitaryEquipment", (0.25, 0.25, 0.14)),
        "WATER_HEATER_WC": ("IfcBoiler", (0.130, 0.028, 0.130)),
    }
    for dev in spec.get("elec_devices") or []:
        sid = dev["storey_id"]
        px, py, pz = [v / 1000.0 for v in dev["pos_mm"]]
        ifc_cls, (along_m, depth_m, dz_m) = dev_cls_map.get(dev["kind"], ("IfcOutlet", (0.12, 0.024, 0.08)))
        if dev["kind"] == "AC_INVERTER" and dev.get("unit_type") == "cassette":
            dx_m, dy_m, dz_m = 0.65, 0.65, 0.22
        else:
            dx_m, dy_m = _orient_wall_dims(along_m, depth_m, dev.get("wall_normal"))
        dv_ent = ifcopenshell.api.root.create_entity(f, ifc_class=ifc_cls, name=dev["id"])
        dv_ent.GlobalId = dev["ifc_guid"]
        rep = _box_rep(f, body_ctx, dx_m, dy_m, dz_m)
        ifcopenshell.api.geometry.assign_representation(f, product=dv_ent, representation=rep)
        ifcopenshell.api.geometry.edit_object_placement(f, product=dv_ent, matrix=_mat4(px - 0.5 * dx_m, py - 0.5 * dy_m, pz - 0.5 * dz_m), is_si=True)
        target_c = space_entities.get(dev.get("space_id")) or storey_entities[sid]
        ifcopenshell.api.spatial.assign_container(f, products=[dv_ent], relating_structure=target_c)
        _set_arch_pset(
            f, dv_ent, dev["id"], dev.get("status", "VERIFIED"), "elec_device", spec.get("source_id"),
            {
                "DeviceKind": dev["kind"],
                "PowerW": int(dev.get("power_w", 0)),
                "Label": dev.get("label", ""),
                "SwitchGroup": str(dev.get("switch_group") or ""),
                "ControlsGroups": ",".join(str(g) for g in (dev.get("controls_groups") or [])),
                "MountingHeightMm": float(dev.get("mounting_height_mm") or 0.0),
                "BtuH": int(dev.get("btu") or 0),
                "InstallMode": str(dev.get("install_mode") or "FLUSH_IN_WALL"),
            },
        )
        elec_products.append(dv_ent)

    for erun in spec.get("elec_runs") or []:
        sid = erun["storey_id"]
        p1 = [v / 1000.0 for v in erun["start_mm"]]
        p2 = [v / 1000.0 for v in erun["end_mm"]]
        dm = max(0.02, float(erun.get("diameter_mm", 20)) / 1000.0)
        dx, dy, dz = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
        c_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcCableCarrierSegment", name=erun["id"])
        c_ent.GlobalId = erun["ifc_guid"]
        if math.hypot(dx, dy) >= abs(dz):
            L_xy = max(0.02, math.hypot(dx, dy))
            yaw = math.atan2(dy, dx)
            rep = ifcopenshell.api.geometry.add_wall_representation(
                f, context=body_ctx, length=L_xy, height=dm, thickness=dm, offset=-0.5 * dm
            )
            ifcopenshell.api.geometry.assign_representation(f, product=c_ent, representation=rep)
            ifcopenshell.api.geometry.edit_object_placement(f, product=c_ent, matrix=_mat4(p1[0], p1[1], min(p1[2], p2[2]), yaw), is_si=True)
        else:
            L_z = max(0.02, abs(dz))
            rep = _box_rep(f, body_ctx, dm, dm, L_z)
            ifcopenshell.api.geometry.assign_representation(f, product=c_ent, representation=rep)
            ifcopenshell.api.geometry.edit_object_placement(f, product=c_ent, matrix=_mat4(p1[0] - 0.5 * dm, p1[1] - 0.5 * dm, min(p1[2], p2[2])), is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[c_ent], relating_structure=storey_entities[sid])
        _set_arch_pset(
            f, c_ent, erun["id"], erun.get("status", "VERIFIED"), "elec_conduit", spec.get("source_id"),
            {
                "CircuitType": erun["circuit_type"],
                "CableSpec": erun.get("cable_spec", ""),
                "InstallMode": str(erun.get("install_mode") or "CONCEALED_ABOVE_CEILING"),
            },
        )
        elec_products.append(c_ent)

    for elv_d in (spec.get("elec_elv") or {}).get("devices") or []:
        sid_lv = elv_d["storey_id"] if elv_d.get("storey_id") in storey_entities else next(iter(storey_entities))
        px, py, pz = [float(v) / 1000.0 for v in (elv_d.get("pos_mm") or [0.0, 0.0, 1500.0])]
        if elv_d.get("kind") == "RACK_SWITCH":
            dx_m, dy_m, dz_m = 0.22, 0.22, 0.48
        elif elv_d.get("kind") == "RJ45_OUTLET":
            dx_m, dy_m, dz_m = 0.024, 0.024, 0.080
        else:
            dx_m, dy_m, dz_m = 0.16, 0.16, 0.06
        lv_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcCommunicationsAppliance", name=elv_d["id"])
        lv_ent.GlobalId = elv_d["ifc_guid"]
        rep = _box_rep(f, body_ctx, dx_m, dy_m, dz_m)
        ifcopenshell.api.geometry.assign_representation(f, product=lv_ent, representation=rep)
        ifcopenshell.api.geometry.edit_object_placement(f, product=lv_ent, matrix=_mat4(px - 0.5 * dx_m, py - 0.5 * dy_m, pz - 0.5 * dz_m), is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[lv_ent], relating_structure=storey_entities[sid_lv])
        _set_arch_pset(f, lv_ent, elv_d["id"], "VERIFIED", "elec_elv", spec.get("source_id"), {"Kind": str(elv_d.get("kind") or ""), "Label": str(elv_d.get("label") or "")})
        elec_products.append(lv_ent)

    if elec_products:
        ifcopenshell.api.system.assign_system(f, products=elec_products, system=elec_sys)

    # Create Modular Subsystem Equipment & Runs (Fire Alarm/EXIT, Lightning/Earthing, HVAC Exhaust, Grease Trap/Booster, ELV, Backup ATS/UPS)
    sub_products_by_sys = {}
    for sdev in spec.get("subsystem_devices") or []:
        sid = sdev["storey_id"] if sdev["storey_id"] in storey_entities else next(iter(storey_entities))
        px, py, pz = [v / 1000.0 for v in sdev["pos_mm"]]
        sx, sy, sz = [max(0.05, float(v) / 1000.0) for v in (sdev.get("size_mm") or [180, 180, 120])]
        ifc_cls = str(sdev.get("ifc_class") or "IfcDistributionElement")
        try:
            sd_ent = ifcopenshell.api.root.create_entity(f, ifc_class=ifc_cls, name=sdev["id"])
        except Exception:
            sd_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcDistributionElement", name=sdev["id"])
        sd_ent.GlobalId = sdev["ifc_guid"]
        rep = _box_rep(f, body_ctx, sx, sy, sz)
        ifcopenshell.api.geometry.assign_representation(f, product=sd_ent, representation=rep)
        ifcopenshell.api.geometry.edit_object_placement(f, product=sd_ent, matrix=_mat4(px - 0.5 * sx, py - 0.5 * sy, pz - 0.5 * sz), is_si=True)
        target_c = space_entities.get(sdev.get("space_id")) or storey_entities[sid]
        ifcopenshell.api.spatial.assign_container(f, products=[sd_ent], relating_structure=target_c)
        _set_arch_pset(
            f, sd_ent, sdev["id"], sdev.get("status", "VERIFIED"), "subsystem_device", spec.get("source_id"),
            {"SubsystemId": sdev.get("subsystem_id", ""), "DeviceKind": sdev.get("kind", ""), "Label": sdev.get("label", "")},
        )
        sub_products_by_sys.setdefault(sdev.get("subsystem_id", "SUBSYSTEM"), []).append(sd_ent)

    for srun in spec.get("subsystem_runs") or []:
        sid = srun["storey_id"] if srun["storey_id"] in storey_entities else next(iter(storey_entities))
        p1 = [v / 1000.0 for v in srun["start_mm"]]
        p2 = [v / 1000.0 for v in srun["end_mm"]]
        dm = max(0.02, float(srun.get("diameter_mm", 20)) / 1000.0)
        dx, dy, dz = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
        r_cls = str(srun.get("ifc_class") or "IfcCableCarrierSegment")
        try:
            sr_ent = ifcopenshell.api.root.create_entity(f, ifc_class=r_cls, name=srun["id"])
        except Exception:
            sr_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcCableCarrierSegment", name=srun["id"])
        sr_ent.GlobalId = srun["ifc_guid"]
        if math.hypot(dx, dy) >= abs(dz):
            L_xy = max(0.02, math.hypot(dx, dy))
            yaw = math.atan2(dy, dx)
            rep = ifcopenshell.api.geometry.add_wall_representation(
                f, context=body_ctx, length=L_xy, height=dm, thickness=dm, offset=-0.5 * dm
            )
            ifcopenshell.api.geometry.assign_representation(f, product=sr_ent, representation=rep)
            ifcopenshell.api.geometry.edit_object_placement(f, product=sr_ent, matrix=_mat4(p1[0], p1[1], min(p1[2], p2[2]), yaw), is_si=True)
        else:
            L_z = max(0.02, abs(dz))
            rep = _box_rep(f, body_ctx, dm, dm, L_z)
            ifcopenshell.api.geometry.assign_representation(f, product=sr_ent, representation=rep)
            ifcopenshell.api.geometry.edit_object_placement(f, product=sr_ent, matrix=_mat4(p1[0] - 0.5 * dm, p1[1] - 0.5 * dm, min(p1[2], p2[2])), is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[sr_ent], relating_structure=storey_entities[sid])
        _set_arch_pset(
            f, sr_ent, srun["id"], srun.get("status", "VERIFIED"), "subsystem_run", spec.get("source_id"),
            {"SubsystemId": srun.get("subsystem_id", ""), "System": srun.get("system", ""), "Label": srun.get("label", "")},
        )
        sub_products_by_sys.setdefault(srun.get("subsystem_id", "SUBSYSTEM"), []).append(sr_ent)

    for sub_id_k, s_prods in sub_products_by_sys.items():
        ssys = ifcopenshell.api.system.add_system(f, ifc_class="IfcDistributionSystem")
        ssys.Name = f"SYS_{str(sub_id_k).upper()}"
        ifcopenshell.api.system.assign_system(f, products=s_prods, system=ssys)

    # Create 3D HVAC Outdoor Units, Grilles, Copper Refrigerant Lines, Condensate Pipes & Exhaust Ducts (`spec["hvac_system"]`)
    hvac_sys = spec.get("hvac_system") or {}
    hvac_products: list = []
    proj_id_ifc = str(spec.get("project_id") or "ARCH-001")
    for od in hvac_sys.get("outdoor_units") or []:
        sid = od["storey_id"] if od.get("storey_id") in storey_entities else next(iter(storey_entities))
        px, py, pz = [float(v) / 1000.0 for v in (od.get("pos_mm") or [0, 0, 900])]
        od_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcUnitaryEquipment", name=od["id"])
        od_ent.GlobalId = deterministic_ifc_guid(proj_id_ifc, f"HVACOD:{od['id']}")
        rep_od = _box_rep(f, body_ctx, 0.78, 0.32, 0.56)
        ifcopenshell.api.geometry.assign_representation(f, product=od_ent, representation=rep_od)
        ifcopenshell.api.geometry.edit_object_placement(f, product=od_ent, matrix=_mat4(px - 0.39, py - 0.16, pz - 0.28), is_si=True)
        target_od = space_entities.get(od.get("space_id")) or storey_entities[sid]
        ifcopenshell.api.spatial.assign_container(f, products=[od_ent], relating_structure=target_od)
        _set_arch_pset(
            f, od_ent, od["id"], "VERIFIED", "hvac_outdoor_unit", spec.get("source_id"),
            {
                "Tag": str(od.get("tag") or ""),
                "Model": str(od.get("model") or ""),
                "BtuH": int(od.get("btu_h") or 0),
                "PairedIndoorId": str(od.get("paired_id") or ""),
            },
        )
        hvac_products.append(od_ent)

    for grl in hvac_sys.get("grilles") or []:
        sid = grl["storey_id"] if grl.get("storey_id") in storey_entities else next(iter(storey_entities))
        px, py, pz = [float(v) / 1000.0 for v in (grl.get("pos_mm") or [0, 0, 2900])]
        gr_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcAirTerminal", name=grl["id"])
        gr_ent.GlobalId = deterministic_ifc_guid(proj_id_ifc, f"HVACGRL:{grl['id']}")
        rep_gr = _box_rep(f, body_ctx, 0.25, 0.25, 0.08)
        ifcopenshell.api.geometry.assign_representation(f, product=gr_ent, representation=rep_gr)
        ifcopenshell.api.geometry.edit_object_placement(f, product=gr_ent, matrix=_mat4(px - 0.125, py - 0.125, pz - 0.04), is_si=True)
        target_gr = space_entities.get(grl.get("space_id")) or storey_entities[sid]
        ifcopenshell.api.spatial.assign_container(f, products=[gr_ent], relating_structure=target_gr)
        _set_arch_pset(
            f, gr_ent, grl["id"], "VERIFIED", "hvac_grille", spec.get("source_id"),
            {"Tag": str(grl.get("tag") or "EAG 250x250")},
        )
        hvac_products.append(gr_ent)

    for r_cls_h, min_dm_m, run_list in (
        ("IfcPipeSegment", 0.015, hvac_sys.get("copper_runs") or []),
        ("IfcPipeSegment", 0.020, hvac_sys.get("condensate_runs") or []),
        ("IfcDuctSegment", 0.100, hvac_sys.get("exhaust_ducts") or []),
    ):
        for hrun in run_list:
            sid = hrun["storey_id"] if hrun.get("storey_id") in storey_entities else next(iter(storey_entities))
            p1 = [float(v) / 1000.0 for v in (hrun.get("start_mm") or [0, 0, 2900])]
            p2 = [float(v) / 1000.0 for v in (hrun.get("end_mm") or [0, 0, 2900])]
            dm = max(min_dm_m, float(hrun.get("diameter_mm") or (min_dm_m * 1000.0)) / 1000.0)
            dx, dy, dz = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
            hr_ent = ifcopenshell.api.root.create_entity(f, ifc_class=r_cls_h, name=hrun["id"])
            hr_ent.GlobalId = hrun.get("ifc_guid") or deterministic_ifc_guid(proj_id_ifc, f"HVACRUN:{hrun['id']}")
            if math.hypot(dx, dy) >= abs(dz):
                L_xy = max(0.02, math.hypot(dx, dy))
                yaw = math.atan2(dy, dx)
                rep_h = ifcopenshell.api.geometry.add_wall_representation(
                    f, context=body_ctx, length=L_xy, height=dm, thickness=dm, offset=-0.5 * dm
                )
                ifcopenshell.api.geometry.assign_representation(f, product=hr_ent, representation=rep_h)
                ifcopenshell.api.geometry.edit_object_placement(f, product=hr_ent, matrix=_mat4(p1[0], p1[1], min(p1[2], p2[2]), yaw), is_si=True)
            else:
                L_z = max(0.02, abs(dz))
                rep_h = _box_rep(f, body_ctx, dm, dm, L_z)
                ifcopenshell.api.geometry.assign_representation(f, product=hr_ent, representation=rep_h)
                ifcopenshell.api.geometry.edit_object_placement(f, product=hr_ent, matrix=_mat4(p1[0] - 0.5 * dm, p1[1] - 0.5 * dm, min(p1[2], p2[2])), is_si=True)
            ifcopenshell.api.spatial.assign_container(f, products=[hr_ent], relating_structure=storey_entities[sid])
            _set_arch_pset(
                f, hr_ent, hrun["id"], "VERIFIED", "hvac_run", spec.get("source_id"),
                {
                    "Kind": str(hrun.get("kind") or ""),
                    "Tag": str(hrun.get("tag") or ""),
                    "DiameterMm": float(hrun.get("diameter_mm") or 0.0),
                },
            )
            hvac_products.append(hr_ent)

    if hvac_products:
        hvsys = ifcopenshell.api.system.add_system(f, ifc_class="IfcDistributionSystem")
        hvsys.Name = "SYS_HVAC"
        ifcopenshell.api.system.assign_system(f, products=hvac_products, system=hvsys)

    # Create Estate Masterplan Landscape & Universal-Access Site Entities (`landscape_elements`)
    first_st_ent = next(iter(storey_entities.values())) if storey_entities else None
    for ls in spec.get("landscape_elements") or []:
        px, py, pz = [float(v) / 1000.0 for v in (ls.get("pos_mm") or [0, 0, 0])]
        sx, sy, sz = [max(0.15, float(v) / 1000.0) for v in (ls.get("size_mm") or [1500, 1500, 400])]
        ls_cls = str(ls.get("ifc_class") or "IfcBuildingElementProxy")
        try:
            ls_ent = ifcopenshell.api.root.create_entity(f, ifc_class=ls_cls, name=ls["id"])
        except Exception:
            ls_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuildingElementProxy", name=ls["id"])
        ls_ent.GlobalId = ls["ifc_guid"]
        rep = _box_rep(f, body_ctx, min(sx, 12.0), min(sy, 12.0), min(sz, 5.0))
        ifcopenshell.api.geometry.assign_representation(f, product=ls_ent, representation=rep)
        ifcopenshell.api.geometry.edit_object_placement(
            f, product=ls_ent, matrix=_mat4(px - 0.5 * min(sx, 12.0), py - 0.5 * min(sy, 12.0), max(0.0, pz - 0.5 * min(sz, 5.0))), is_si=True
        )
        if first_st_ent is not None:
            ifcopenshell.api.spatial.assign_container(f, products=[ls_ent], relating_structure=first_st_ent)
        _set_arch_pset(
            f, ls_ent, ls["id"], ls.get("status", "VERIFIED"), "landscape_element", spec.get("source_id"),
            {"LandscapeKind": ls.get("kind", ""), "Label": ls.get("name", ""), "Quantity": float(ls.get("qty", 0)), "Unit": ls.get("unit", "")},
        )

    # Create Bespoke Interior Studio Architectural Millwork, Cove Ceilings, Drapery & Rugs (`interior_elements`)
    for ie in spec.get("interior_elements") or []:
        sid_ie = ie.get("storey_id", "F1")
        st_ent_ie = storey_entities.get(sid_ie) or first_st_ent
        bmin = [float(v) / 1000.0 for v in (ie.get("bbox_min_mm") or [0, 0, 0])]
        bmax = [float(v) / 1000.0 for v in (ie.get("bbox_max_mm") or [1, 1, 0.2])]
        sx_ie = max(0.05, bmax[0] - bmin[0])
        sy_ie = max(0.05, bmax[1] - bmin[1])
        sz_ie = max(0.02, bmax[2] - bmin[2])
        ie_cls = str(ie.get("ifc_class") or "IfcCovering")
        try:
            ie_ent = ifcopenshell.api.root.create_entity(f, ifc_class=ie_cls, name=ie["id"])
        except Exception:
            ie_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcCovering", name=ie["id"])
        ie_ent.GlobalId = ie["ifc_guid"]
        rep_ie = _box_rep(f, body_ctx, sx_ie, sy_ie, sz_ie)
        ifcopenshell.api.geometry.assign_representation(f, product=ie_ent, representation=rep_ie)
        ifcopenshell.api.geometry.edit_object_placement(f, product=ie_ent, matrix=_mat4(bmin[0], bmin[1], bmin[2]), is_si=True)
        target_ie = space_entities.get(ie.get("space_id")) or st_ent_ie
        if target_ie is not None:
            ifcopenshell.api.spatial.assign_container(f, products=[ie_ent], relating_structure=target_ie)
        _set_arch_pset(
            f, ie_ent, ie["id"], ie.get("status", "VERIFIED"), "interior_millwork", spec.get("source_id"),
            {"InteriorKind": ie.get("kind", ""), "Label": ie.get("name", ""), "Quantity": float(ie.get("qty", 0)), "Unit": ie.get("unit", "")},
        )

    # Create OpenCASCADE B-Rep Complex Architectural Features (`bim_cad_features`) as Native IFC4 Tessellation
    if spec.get("bim_cad_features"):
        from .bim_cad_tools import build_ocp_shape_and_metrics
        for feat in spec.get("bim_cad_features") or []:
            sid_bc = str(feat.get("storey_id") or "F1")
            st_ent_bc = storey_entities.get(sid_bc) or (storey_entities.get("ROOF") if sid_bc == "ROOF" else first_st_ent)
            if st_ent_bc is None:
                continue
            metrics_bc = build_ocp_shape_and_metrics(feat, spec)
            if not metrics_bc["triangles"]:
                continue
            bc_cls = str(feat.get("ifc_class") or "IfcBuildingElementProxy")
            try:
                bc_ent = ifcopenshell.api.root.create_entity(f, ifc_class=bc_cls, name=feat.get("label_vi") or feat["id"])
            except Exception:
                bc_ent = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuildingElementProxy", name=feat.get("label_vi") or feat["id"])
            bc_ent.GlobalId = feat["ifc_guid"]
            rep_bc = _triangulated_faceset_rep(
                f, body_ctx, metrics_bc["vertices_m"], metrics_bc["triangles"], color_hex=feat.get("material_hex")
            )
            ifcopenshell.api.geometry.assign_representation(f, product=bc_ent, representation=rep_bc)
            ifcopenshell.api.geometry.edit_object_placement(f, product=bc_ent, matrix=_mat4(0.0, 0.0, 0.0), is_si=True)
            ifcopenshell.api.spatial.assign_container(f, products=[bc_ent], relating_structure=st_ent_bc)
            _set_arch_pset(
                f,
                bc_ent,
                feat["id"],
                feat.get("status", "VERIFIED"),
                feat.get("tool_name", "bim_cad_feature"),
                spec.get("source_id"),
                {
                    "Kernel": "OpenCASCADE_OCP",
                    "ToolName": feat.get("tool_name", ""),
                    "PartId": feat.get("part_id", "facade"),
                    "MaterialHex": feat.get("material_hex", ""),
                },
            )
            _add_base_qto(
                f,
                bc_ent,
                "Qto_BimCadFeatureBaseQuantities",
                {
                    "NetVolume": metrics_bc["net_volume_m3"],
                    "GrossSurfaceArea": metrics_bc["gross_surface_area_m2"],
                },
            )

    f.write(out_ifc_path)
    return {
        "ifc_path": out_ifc_path,
        "schema": f.schema,
        "total_ifc_entities": len(list(f)),
        "counts": {
            "storeys": len(f.by_type("IfcBuildingStorey")),
            "spaces": len(f.by_type("IfcSpace")),
            "walls": len(f.by_type("IfcWall")),
            "slabs": len(f.by_type("IfcSlab")),
            "columns": len(f.by_type("IfcColumn")),
            "beams": len(f.by_type("IfcBeam")),
            "footings": len(f.by_type("IfcFooting")),
            "openings": len(f.by_type("IfcOpeningElement")),
            "doors": len(f.by_type("IfcDoor")),
            "windows": len(f.by_type("IfcWindow")),
            "stairs": len(f.by_type("IfcStairFlight")),
            "stair_assemblies": len(f.by_type("IfcStair")),
            "element_quantities": len(f.by_type("IfcElementQuantity")),
            "railings": len(f.by_type("IfcRailing")),
            "shading_devices": len(f.by_type("IfcShadingDevice")),
            "sanitary_terminals": len(f.by_type("IfcSanitaryTerminal")),
            "furniture": len(f.by_type("IfcFurniture")),
            "ports": len(f.by_type("IfcDistributionPort")),
            "port_connections": len(f.by_type("IfcRelConnectsPorts")),
            "reinforcing_bars": len(f.by_type("IfcReinforcingBar")),
            "pipe_segments": len(f.by_type("IfcPipeSegment")),
            "pipe_fittings": len(f.by_type("IfcPipeFitting")),
            "elec_panels": len(f.by_type("IfcElectricDistributionBoard")),
            "light_fixtures": len(f.by_type("IfcLightFixture")),
            "outlets_switches": len(f.by_type("IfcOutlet")) + len(f.by_type("IfcSwitchingDevice")),
            "hvac_units": len(f.by_type("IfcUnitaryEquipment")),
            "duct_segments": len(f.by_type("IfcDuctSegment")),
            "air_terminals": len(f.by_type("IfcAirTerminal")),
            "hvac_outdoor_units": len(hvac_sys.get("outdoor_units") or []),
            "hvac_copper_runs": len(hvac_sys.get("copper_runs") or []),
            "hvac_condensate_runs": len(hvac_sys.get("condensate_runs") or []),
            "hvac_exhaust_ducts": len(hvac_sys.get("exhaust_ducts") or []),
            "cable_segments": len(f.by_type("IfcCableCarrierSegment")),
            "mep_tanks_pumps": len(f.by_type("IfcTank")) + len(f.by_type("IfcPump")) + len(f.by_type("IfcBoiler")),
            "elv_devices": len(f.by_type("IfcCommunicationsAppliance")),
            "subsystem_devices": len(spec.get("subsystem_devices") or []),
            "subsystem_runs": len(spec.get("subsystem_runs") or []),
            "bim_cad_features": len(spec.get("bim_cad_features") or []),
        },
    }

