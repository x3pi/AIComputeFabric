"""OpenCASCADE (OCP) B-Rep + IfcOpenShell Native IFC4 Complex BIM-CAD Tool Kernel.

Enables AI and users to design sculptural, curved, neoclassical, and parametric architectural
geometry (curved walls, arched portals, 3D sun-shading louvers, stepped cornices, tapered canopies,
barrel/butterfly/mansard roofs, recessed loggias, fluted columns with capitals, curved skylights,
and spiral staircases) as true OpenCASCADE `TopoDS_Shape` B-Reps wrapped into Native IFC4
(`IfcTriangulatedFaceSet` + `IfcElementQuantity`) with `Preview -> Apply` transaction safety.
"""
from __future__ import annotations

import copy
import datetime as _dt
import json
import math
import os
import re
import time
import unicodedata
import uuid
from typing import Any

from OCP.BRep import BRep_Tool
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
from OCP.BRepGProp import BRepGProp
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCone, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
from OCP.GC import GC_MakeArcOfCircle
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS, TopoDS_Builder, TopoDS_Compound, TopoDS_Shape

from .spec_schema import deterministic_ifc_guid, propagate_spec

BIM_CAD_TOOL_REGISTRY: list[dict[str, Any]] = [
    {
        "name": "create_curved_wall",
        "label_vi": "Tường cong mặt tiền (B-Rep Arc Wall)",
        "category": "envelope",
        "ifc_class": "IfcWall",
        "part_id": "walls",
        "unit_rate_vnd_m2": 1_850_000,
        "parameters": {
            "storey_id": "F2",
            "width_mm": 4200,
            "sagitta_mm": 650,
            "thickness_mm": 200,
            "height_mm": 3400,
            "y_offset_mm": 0,
            "material_hex": "#F3EFE8",
        },
    },
    {
        "name": "create_arch_opening",
        "label_vi": "Cửa vòm cong (Tân cổ điển / Địa Trung Hải)",
        "category": "opening",
        "ifc_class": "IfcWindow",
        "part_id": "windows",
        "unit_rate_vnd_m2": 3_450_000,
        "parameters": {
            "storey_id": "F1",
            "width_mm": 2200,
            "height_mm": 2800,
            "depth_mm": 220,
            "arch_rise_mm": 900,
            "x_center_mm": 2500,
            "y_mm": 0,
            "material_hex": "#2A3038",
        },
    },
    {
        "name": "create_facade_louver_array",
        "label_vi": "Hệ lam chắn nắng 3D xoay góc (Louver Array)",
        "category": "facade",
        "ifc_class": "IfcShadingDevice",
        "part_id": "facade",
        "unit_rate_vnd_m2": 2_250_000,
        "parameters": {
            "storey_id": "F2",
            "span_mm": 2400,
            "height_mm": 3000,
            "slat_count": 10,
            "slat_width_mm": 55,
            "slat_depth_mm": 160,
            "angle_deg": 28,
            "side": "left",
            "material_hex": "#A67346",
        },
    },
    {
        "name": "create_cornice_molding",
        "label_vi": "Phào chỉ / Diềm mái giật cấp (Cornice Molding)",
        "category": "facade",
        "ifc_class": "IfcCovering",
        "part_id": "facade",
        "unit_rate_vnd_m2": 1_250_000,
        "parameters": {
            "storey_id": "F2",
            "profile_style": "neoclassical_stepped",
            "width_mm": 5000,
            "projection_mm": 320,
            "height_mm": 360,
            "material_hex": "#EAE3D5",
        },
    },
    {
        "name": "create_cantilever_canopy",
        "label_vi": "Ô văng / Mái sảnh vát côn (Tapered Canopy)",
        "category": "facade",
        "ifc_class": "IfcSlab",
        "part_id": "balcony",
        "unit_rate_vnd_m2": 2_600_000,
        "parameters": {
            "storey_id": "F1",
            "width_mm": 3600,
            "depth_mm": 1350,
            "thickness_mm": 180,
            "taper_mm": 90,
            "material_hex": "#3B424C",
        },
    },
    {
        "name": "create_custom_roof_brep",
        "label_vi": "Mái vòm / Mái cánh bướm / Mansard (Custom B-Rep Roof)",
        "category": "roof",
        "ifc_class": "IfcRoof",
        "part_id": "roof",
        "unit_rate_vnd_m2": 2_950_000,
        "parameters": {
            "storey_id": "ROOF",
            "roof_form": "barrel_vault",
            "rise_mm": 1450,
            "overhang_mm": 450,
            "material_hex": "#4B5563",
        },
    },
    {
        "name": "create_recessed_loggia",
        "label_vi": "Khung cổng / Loggia giật khối điêu khắc",
        "category": "facade",
        "ifc_class": "IfcCurtainWall",
        "part_id": "facade",
        "unit_rate_vnd_m2": 3_100_000,
        "parameters": {
            "storey_id": "F2",
            "width_mm": 3600,
            "height_mm": 3200,
            "depth_mm": 650,
            "frame_thickness_mm": 220,
            "material_hex": "#DDD6C8",
        },
    },
    {
        "name": "create_parametric_column_pilaster",
        "label_vi": "Cột tròn / Trụ sảnh tân cổ điển có đầu cột",
        "category": "structure_facade",
        "ifc_class": "IfcColumn",
        "part_id": "facade",
        "unit_rate_vnd_m2": 2_400_000,
        "parameters": {
            "storey_id": "F1",
            "style": "neoclassical_capital",
            "diameter_mm": 340,
            "height_mm": 3400,
            "count": 2,
            "material_hex": "#F3EFE8",
        },
    },
    {
        "name": "create_atrium_skylight_dome",
        "label_vi": "Mái kính vòm giếng trời (Skylight Vault)",
        "category": "roof",
        "ifc_class": "IfcRoof",
        "part_id": "windows",
        "unit_rate_vnd_m2": 3_650_000,
        "parameters": {
            "storey_id": "ROOF",
            "width_mm": 2200,
            "depth_mm": 2800,
            "rise_mm": 620,
            "material_hex": "#A9D3E6",
        },
    },
    {
        "name": "create_spiral_or_feature_stair",
        "label_vi": "Cầu thang xoắn ốc nghệ thuật (Helical B-Rep Stair)",
        "category": "circulation",
        "ifc_class": "IfcStair",
        "part_id": "walls",
        "unit_rate_vnd_m2": 4_200_000,
        "parameters": {
            "storey_id": "F1",
            "outer_radius_mm": 1150,
            "inner_radius_mm": 160,
            "steps": 17,
            "total_rise_mm": 3400,
            "material_hex": "#C59A6C",
        },
    },
    {
        "name": "modify_bim_feature",
        "label_vi": "Chỉnh sửa thông số / vật liệu cấu kiện BIM-CAD",
        "category": "edit",
        "ifc_class": "IfcBuildingElementProxy",
        "part_id": "facade",
        "unit_rate_vnd_m2": 0,
        "parameters": {"target_guid": "", "feature_id": "", "params": {}},
    },
    {
        "name": "remove_bim_feature",
        "label_vi": "Xóa cấu kiện BIM-CAD theo ID / GlobalId",
        "category": "edit",
        "ifc_class": "IfcBuildingElementProxy",
        "part_id": "facade",
        "unit_rate_vnd_m2": 0,
        "parameters": {"target_guid": "", "feature_id": ""},
    },
]

_TOOL_META = {t["name"]: t for t in BIM_CAD_TOOL_REGISTRY}


def list_bim_cad_tools() -> list[dict[str, Any]]:
    """Return all registered parametric OpenCASCADE BIM-CAD tools."""
    return copy.deepcopy(BIM_CAD_TOOL_REGISTRY)


def _norm(s: str) -> str:
    t = unicodedata.normalize("NFD", str(s or "")).replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower().strip()


def _compound(shapes: list[TopoDS_Shape]) -> TopoDS_Shape:
    comp = TopoDS_Compound()
    builder = TopoDS_Builder()
    builder.MakeCompound(comp)
    for sh in shapes:
        if sh is not None and not sh.IsNull():
            builder.Add(comp, sh)
    return comp


def _make_poly_wire(pts_xyz: list[tuple[float, float, float]]) -> Any:
    wb = BRepBuilderAPI_MakeWire()
    n = len(pts_xyz)
    for i in range(n):
        p0 = pts_xyz[i]
        p1 = pts_xyz[(i + 1) % n]
        if math.dist(p0, p1) < 1e-4:
            continue
        wb.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(*p0), gp_Pnt(*p1)).Edge())
    return wb.Wire()


def _make_box_at(x0: float, y0: float, z0: float, dx: float, dy: float, dz: float) -> TopoDS_Shape:
    return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), max(10.0, dx), max(10.0, dy), max(10.0, dz)).Shape()


def _storey_bounds(spec: dict, storey_id: str) -> tuple[float, float, float, float, float, float]:
    """Return `(z0_mm, h_mm, site_w_mm, site_d_mm, front_sb_mm, rear_sb_mm)`."""
    site = spec.get("site") or {}
    W = float(site.get("width_mm") or 5000.0)
    D = float(site.get("depth_mm") or 16000.0)
    front_sb = float(site.get("front_setback_mm") or 0.0)
    rear_sb = float(site.get("rear_setback_mm") or 0.0)
    storeys = spec.get("storeys") or []
    st = next((s for s in storeys if str(s.get("id") or "").upper() == str(storey_id or "").upper()), None)
    if st is None:
        non_roof = [s for s in storeys if not s.get("is_roof")]
        if str(storey_id or "").upper() == "ROOF":
            top = non_roof[-1] if non_roof else (storeys[-1] if storeys else {"elevation_mm": 6800, "height_mm": 3400})
            z0 = float(top.get("elevation_mm") or 0.0) + float(top.get("height_mm") or 3400.0)
            return z0, 900.0, W, D, front_sb, rear_sb
        st = non_roof[0] if non_roof else {"elevation_mm": 0, "height_mm": 3400}
    return float(st.get("elevation_mm") or 0.0), float(st.get("height_mm") or 3400.0), W, D, front_sb, rear_sb


def _build_curved_wall_shape(p: dict, spec: dict) -> TopoDS_Shape:
    z0, h_st, W, _D, front_sb, _ = _storey_bounds(spec, p.get("storey_id", "F2"))
    w = min(W - 100.0, max(1200.0, float(p.get("width_mm") or W * 0.8)))
    sag = max(150.0, min(1800.0, float(p.get("sagitta_mm") or 650.0)))
    th = max(100.0, min(400.0, float(p.get("thickness_mm") or 200.0)))
    h = max(1200.0, min(h_st, float(p.get("height_mm") or h_st)))
    y_base = front_sb + float(p.get("y_offset_mm") or 0.0)
    xc = W * 0.5

    n_seg = 18
    pts_outer: list[tuple[float, float, float]] = []
    pts_inner: list[tuple[float, float, float]] = []
    for i in range(n_seg + 1):
        u = -1.0 + 2.0 * (i / n_seg)  # -1..+1
        x = xc + u * (w * 0.5)
        dy_bow = -sag * (1.0 - u * u)  # bows forward toward street (-Y)
        pts_outer.append((x, y_base + dy_bow, z0))
        pts_inner.append((x, y_base + dy_bow + th, z0))
    wire = _make_poly_wire(pts_outer + list(reversed(pts_inner)))
    face = BRepBuilderAPI_MakeFace(wire).Face()
    return BRepPrimAPI_MakePrism(face, gp_Vec(0.0, 0.0, h)).Shape()


def _build_arch_opening_shape(p: dict, spec: dict) -> TopoDS_Shape:
    z0, h_st, W, _D, front_sb, _ = _storey_bounds(spec, p.get("storey_id", "F1"))
    w = min(W - 400.0, max(900.0, float(p.get("width_mm") or 2200.0)))
    h = min(h_st - 150.0, max(1600.0, float(p.get("height_mm") or 2800.0)))
    depth = max(120.0, min(400.0, float(p.get("depth_mm") or 220.0)))
    arch_r = min(w * 0.48, max(350.0, float(p.get("arch_rise_mm") or (w * 0.42))))
    xc = float(p.get("x_center_mm") or (W * 0.5))
    y0 = front_sb + float(p.get("y_mm") or -60.0)
    x0 = max(150.0, min(W - w - 150.0, xc - w * 0.5))

    # Build arched frame wire in XZ plane, extrude along +Y
    frame_t = 120.0
    z_spring = z0 + (h - arch_r)
    n_arc = 14

    def _arch_pts(xa: float, xb: float, zb: float, zs: float, r_rise: float) -> list[tuple[float, float, float]]:
        pts = [(xa, y0, zb), (xa, y0, zs)]
        mid_x = (xa + xb) * 0.5
        half_w = (xb - xa) * 0.5
        for i in range(1, n_arc):
            ang = math.pi * (1.0 - i / n_arc)
            pts.append((mid_x + half_w * math.cos(ang), y0, zs + r_rise * math.sin(ang)))
        pts.extend([(xb, y0, zs), (xb, y0, zb)])
        return pts

    outer_face = BRepBuilderAPI_MakeFace(_make_poly_wire(_arch_pts(x0, x0 + w, z0, z_spring, arch_r))).Face()
    outer_solid = BRepPrimAPI_MakePrism(outer_face, gp_Vec(0.0, depth, 0.0)).Shape()

    inner_face = BRepBuilderAPI_MakeFace(
        _make_poly_wire(_arch_pts(x0 + frame_t, x0 + w - frame_t, z0 + 40.0, z_spring, max(200.0, arch_r - frame_t)))
    ).Face()
    inner_cut = BRepPrimAPI_MakePrism(
        BRepBuilderAPI_MakeFace(
            _make_poly_wire([(p[0], y0 - 20.0, p[2]) for p in _arch_pts(x0 + frame_t, x0 + w - frame_t, z0 + 40.0, z_spring, max(200.0, arch_r - frame_t))])
        ).Face(),
        gp_Vec(0.0, depth + 40.0, 0.0),
    ).Shape()
    frame_shape = BRepAlgoAPI_Cut(outer_solid, inner_cut).Shape()
    # Center mullion bar
    mullion = _make_box_at(x0 + w * 0.5 - 30.0, y0 + depth * 0.35, z0 + 40.0, 60.0, 60.0, h - 60.0)
    transom = _make_box_at(x0 + frame_t, y0 + depth * 0.35, z_spring - 30.0, w - 2.0 * frame_t, 60.0, 60.0)
    return _compound([frame_shape, mullion, transom])


def _build_louver_array_shape(p: dict, spec: dict) -> TopoDS_Shape:
    z0, h_st, W, _D, front_sb, _ = _storey_bounds(spec, p.get("storey_id", "F2"))
    span = min(W * 0.65, max(800.0, float(p.get("span_mm") or 2200.0)))
    h = min(h_st - 120.0, max(1200.0, float(p.get("height_mm") or (h_st - 300.0))))
    cnt = max(4, min(24, int(p.get("slat_count") or 10)))
    sw = max(30.0, min(120.0, float(p.get("slat_width_mm") or 55.0)))
    sd = max(60.0, min(300.0, float(p.get("slat_depth_mm") or 160.0)))
    ang_rad = math.radians(float(p.get("angle_deg") or 28.0))
    side = str(p.get("side") or "left").lower()
    x_start = 240.0 if side == "left" else max(240.0, W - span - 240.0)
    y_pos = front_sb - 260.0

    slats: list[TopoDS_Shape] = []
    # Top and bottom tie rails
    slats.append(_make_box_at(x_start, y_pos - sd * 0.5, z0 + 120.0, span, 50.0, 50.0))
    slats.append(_make_box_at(x_start, y_pos - sd * 0.5, z0 + 120.0 + h - 50.0, span, 50.0, 50.0))

    dx_c = math.cos(ang_rad) * (sd * 0.5)
    dy_c = math.sin(ang_rad) * (sd * 0.5)
    nx_c = -math.sin(ang_rad) * (sw * 0.5)
    ny_c = math.cos(ang_rad) * (sw * 0.5)
    for i in range(cnt):
        cx = x_start + (i + 0.5) * (span / cnt)
        cy = y_pos
        pts = [
            (cx - dx_c - nx_c, cy - dy_c - ny_c, z0 + 120.0),
            (cx + dx_c - nx_c, cy + dy_c - ny_c, z0 + 120.0),
            (cx + dx_c + nx_c, cy + dy_c + ny_c, z0 + 120.0),
            (cx - dx_c + nx_c, cy - dy_c + ny_c, z0 + 120.0),
        ]
        face = BRepBuilderAPI_MakeFace(_make_poly_wire(pts)).Face()
        slats.append(BRepPrimAPI_MakePrism(face, gp_Vec(0.0, 0.0, h)).Shape())
    return _compound(slats)


def _build_cornice_molding_shape(p: dict, spec: dict) -> TopoDS_Shape:
    z0, h_st, W, _D, front_sb, _ = _storey_bounds(spec, p.get("storey_id", "F2"))
    w = min(W + 300.0, max(1200.0, float(p.get("width_mm") or W)))
    proj = max(120.0, min(600.0, float(p.get("projection_mm") or 320.0)))
    h = max(150.0, min(650.0, float(p.get("height_mm") or 360.0)))
    style = str(p.get("profile_style") or "neoclassical_stepped").lower()
    x0 = (W - w) * 0.5
    z_top = z0 + h_st
    y_wall = front_sb

    if "chamfer" in style or "modern" in style:
        prof = [
            (x0, y_wall, z_top - h),
            (x0, y_wall - proj * 0.45, z_top - h * 0.55),
            (x0, y_wall - proj, z_top - h * 0.2),
            (x0, y_wall - proj, z_top),
            (x0, y_wall, z_top),
        ]
    else:
        prof = [
            (x0, y_wall, z_top - h),
            (x0, y_wall - proj * 0.35, z_top - h),
            (x0, y_wall - proj * 0.35, z_top - h * 0.66),
            (x0, y_wall - proj * 0.70, z_top - h * 0.66),
            (x0, y_wall - proj * 0.70, z_top - h * 0.33),
            (x0, y_wall - proj, z_top - h * 0.33),
            (x0, y_wall - proj, z_top),
            (x0, y_wall, z_top),
        ]
    face = BRepBuilderAPI_MakeFace(_make_poly_wire(prof)).Face()
    return BRepPrimAPI_MakePrism(face, gp_Vec(w, 0.0, 0.0)).Shape()


def _build_canopy_shape(p: dict, spec: dict) -> TopoDS_Shape:
    z0, h_st, W, _D, front_sb, _ = _storey_bounds(spec, p.get("storey_id", "F1"))
    w = min(W, max(1200.0, float(p.get("width_mm") or (W * 0.75))))
    d = max(500.0, min(2200.0, float(p.get("depth_mm") or 1350.0)))
    th = max(100.0, min(320.0, float(p.get("thickness_mm") or 180.0)))
    taper = max(40.0, min(th - 20.0, float(p.get("taper_mm") or 90.0)))
    x0 = (W - w) * 0.5
    z_top = z0 + h_st - 120.0
    y_wall = front_sb
    prof = [
        (x0, y_wall, z_top - th),
        (x0, y_wall - d, z_top - taper),
        (x0, y_wall - d, z_top),
        (x0, y_wall, z_top),
    ]
    face = BRepBuilderAPI_MakeFace(_make_poly_wire(prof)).Face()
    return BRepPrimAPI_MakePrism(face, gp_Vec(w, 0.0, 0.0)).Shape()


def _build_custom_roof_shape(p: dict, spec: dict) -> TopoDS_Shape:
    z0, _h, W, D, front_sb, rear_sb = _storey_bounds(spec, "ROOF")
    ovh = max(0.0, min(900.0, float(p.get("overhang_mm") or 450.0)))
    rise = max(400.0, min(3200.0, float(p.get("rise_mm") or 1450.0)))
    form = str(p.get("roof_form") or "barrel_vault").lower()
    y0 = front_sb - ovh
    y1 = (D - rear_sb) + ovh
    len_y = max(3000.0, y1 - y0)
    x0, x1 = -ovh, W + ovh
    span_x = x1 - x0
    th = 160.0

    if form == "butterfly":
        xm = (x0 + x1) * 0.5
        prof = [
            (x0, y0, z0 + rise),
            (xm, y0, z0 + 120.0),
            (x1, y0, z0 + rise),
            (x1, y0, z0 + rise + th),
            (xm, y0, z0 + 120.0 + th),
            (x0, y0, z0 + rise + th),
        ]
        face = BRepBuilderAPI_MakeFace(_make_poly_wire(prof)).Face()
        return BRepPrimAPI_MakePrism(face, gp_Vec(0.0, len_y, 0.0)).Shape()

    if form == "mansard":
        inset = min(900.0, span_x * 0.18)
        b_base = _make_box_at(x0, y0, z0, span_x, len_y, 120.0)
        # Stepped sloped mansard tiers
        tiers = [b_base]
        for ti in range(4):
            frac0 = ti / 4.0
            frac1 = (ti + 1) / 4.0
            dx_in = inset * frac0
            tier_h = rise / 4.0
            tiers.append(_make_box_at(x0 + dx_in, y0 + dx_in, z0 + frac0 * rise, span_x - 2 * dx_in, len_y - 2 * dx_in, tier_h))
        return _compound(tiers)

    # Default: barrel_vault (parabolic arch shell along Y)
    n_seg = 16
    pts_bot: list[tuple[float, float, float]] = []
    pts_top: list[tuple[float, float, float]] = []
    for i in range(n_seg + 1):
        u = -1.0 + 2.0 * (i / n_seg)
        x = (x0 + x1) * 0.5 + u * (span_x * 0.5)
        z_curve = z0 + rise * (1.0 - u * u)
        pts_bot.append((x, y0, z_curve))
        pts_top.append((x, y0, z_curve + th))
    face = BRepBuilderAPI_MakeFace(_make_poly_wire(pts_bot + list(reversed(pts_top)))).Face()
    return BRepPrimAPI_MakePrism(face, gp_Vec(0.0, len_y, 0.0)).Shape()


def _build_recessed_loggia_shape(p: dict, spec: dict) -> TopoDS_Shape:
    z0, h_st, W, _D, front_sb, _ = _storey_bounds(spec, p.get("storey_id", "F2"))
    w = min(W - 200.0, max(1600.0, float(p.get("width_mm") or (W * 0.78))))
    h = min(h_st * 1.8, max(2200.0, float(p.get("height_mm") or (h_st - 150.0))))
    d = max(300.0, min(1400.0, float(p.get("depth_mm") or 650.0)))
    ft = max(120.0, min(400.0, float(p.get("frame_thickness_mm") or 220.0)))
    x0 = (W - w) * 0.5
    y0 = front_sb - d * 0.7
    outer = _make_box_at(x0, y0, z0, w, d, h)
    inner = _make_box_at(x0 + ft, y0 - 40.0, z0 + ft, w - 2.0 * ft, d + 80.0, h - 2.0 * ft)
    return BRepAlgoAPI_Cut(outer, inner).Shape()


def _build_parametric_columns_shape(p: dict, spec: dict) -> TopoDS_Shape:
    z0, h_st, W, _D, front_sb, _ = _storey_bounds(spec, p.get("storey_id", "F1"))
    dia = max(200.0, min(650.0, float(p.get("diameter_mm") or 340.0)))
    h = max(2200.0, min(h_st * 2.0, float(p.get("height_mm") or h_st)))
    cnt = max(2, min(6, int(p.get("count") or 2)))
    style = str(p.get("style") or "neoclassical_capital").lower()
    r = dia * 0.5
    y_c = front_sb - 280.0

    cols: list[TopoDS_Shape] = []
    for i in range(cnt):
        cx = 550.0 + i * ((W - 1100.0) / max(1, cnt - 1))
        plinth_h = 260.0
        cap_h = 280.0
        shaft_h = max(800.0, h - plinth_h - cap_h)
        plinth = _make_box_at(cx - r * 1.4, y_c - r * 1.4, z0, r * 2.8, r * 2.8, plinth_h)
        shaft = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(cx, y_c, z0 + plinth_h), gp_Dir(0, 0, 1)), r, shaft_h).Shape()
        r_cap_top = r * (1.45 if "neoclassical" in style else 1.15)
        cap = BRepPrimAPI_MakeCone(gp_Ax2(gp_Pnt(cx, y_c, z0 + plinth_h + shaft_h), gp_Dir(0, 0, 1)), r, r_cap_top, cap_h).Shape()
        cols.extend([plinth, shaft, cap])
    return _compound(cols)


def _build_skylight_dome_shape(p: dict, spec: dict) -> TopoDS_Shape:
    z0, _h, W, D, front_sb, rear_sb = _storey_bounds(spec, "ROOF")
    w = min(W - 600.0, max(1200.0, float(p.get("width_mm") or 2200.0)))
    d = min(D - 2000.0, max(1200.0, float(p.get("depth_mm") or 2800.0)))
    rise = max(250.0, min(1400.0, float(p.get("rise_mm") or 620.0)))
    x0 = (W - w) * 0.5
    y0 = front_sb + (D - front_sb - rear_sb) * 0.45 - d * 0.5
    curb = _make_box_at(x0, y0, z0, w, d, 180.0)
    curb_hole = _make_box_at(x0 + 120.0, y0 + 120.0, z0 - 20.0, w - 240.0, d - 240.0, 220.0)
    curb_frame = BRepAlgoAPI_Cut(curb, curb_hole).Shape()

    n_seg = 12
    pts_b, pts_t = [], []
    for i in range(n_seg + 1):
        u = -1.0 + 2.0 * (i / n_seg)
        x = x0 + w * 0.5 + u * (w * 0.5)
        zv = z0 + 180.0 + rise * (1.0 - u * u)
        pts_b.append((x, y0, zv))
        pts_t.append((x, y0, zv + 45.0))
    vault = BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(_make_poly_wire(pts_b + list(reversed(pts_t)))).Face(), gp_Vec(0.0, d, 0.0)).Shape()
    return _compound([curb_frame, vault])


def _build_spiral_stair_shape(p: dict, spec: dict) -> TopoDS_Shape:
    z0, h_st, W, D, front_sb, _ = _storey_bounds(spec, p.get("storey_id", "F1"))
    r_out = max(850.0, min(1800.0, float(p.get("outer_radius_mm") or 1150.0)))
    r_in = max(100.0, min(300.0, float(p.get("inner_radius_mm") or 160.0)))
    steps = max(10, min(24, int(p.get("steps") or 17)))
    rise = max(2400.0, min(h_st + 200.0, float(p.get("total_rise_mm") or h_st)))
    cx = W * 0.5
    cy = front_sb + min(D * 0.48, 6800.0)

    parts = [BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(cx, cy, z0), gp_Dir(0, 0, 1)), r_in, rise).Shape()]
    d_ang = (2.0 * math.pi * 0.9) / steps
    step_h = rise / steps
    for i in range(steps):
        a0 = i * d_ang
        a1 = a0 + d_ang * 1.08
        zt = z0 + i * step_h
        pts = [
            (cx + r_in * math.cos(a0), cy + r_in * math.sin(a0), zt),
            (cx + r_out * math.cos(a0), cy + r_out * math.sin(a0), zt),
            (cx + r_out * math.cos(a1), cy + r_out * math.sin(a1), zt),
            (cx + r_in * math.cos(a1), cy + r_in * math.sin(a1), zt),
        ]
        face = BRepBuilderAPI_MakeFace(_make_poly_wire(pts)).Face()
        parts.append(BRepPrimAPI_MakePrism(face, gp_Vec(0.0, 0.0, 65.0)).Shape())
    return _compound(parts)


_SHAPE_BUILDERS = {
    "create_curved_wall": _build_curved_wall_shape,
    "create_arch_opening": _build_arch_opening_shape,
    "create_facade_louver_array": _build_louver_array_shape,
    "create_cornice_molding": _build_cornice_molding_shape,
    "create_cantilever_canopy": _build_canopy_shape,
    "create_custom_roof_brep": _build_custom_roof_shape,
    "create_recessed_loggia": _build_recessed_loggia_shape,
    "create_parametric_column_pilaster": _build_parametric_columns_shape,
    "create_atrium_skylight_dome": _build_skylight_dome_shape,
    "create_spiral_or_feature_stair": _build_spiral_stair_shape,
}


def build_ocp_shape_and_metrics(
    feature: dict[str, Any],
    spec: dict[str, Any],
    *,
    include_shape: bool = False,
) -> dict[str, Any]:
    """Build OpenCASCADE `TopoDS_Shape`, compute exact SI volume/area, and tessellate to meters."""
    tool_name = str(feature.get("tool_name") or "")
    builder = _SHAPE_BUILDERS.get(tool_name)
    if builder is None:
        raise ValueError(f"Unsupported BIM-CAD tool: {tool_name}")

    params = feature.get("params") or {}
    shape = builder(params, spec)
    BRepMesh_IncrementalMesh(shape, 25.0, False, 0.35, True)

    vprops = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, vprops)
    sprops = GProp_GProps()
    BRepGProp.SurfaceProperties_s(shape, sprops)
    vol_m3 = max(0.001, abs(float(vprops.Mass())) / 1e9)
    area_m2 = max(0.01, abs(float(sprops.Mass())) / 1e6)

    verts_m: list[list[float]] = []
    tris: list[list[int]] = []
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = TopoDS.Face(exp.Current())
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(face, loc)
        if tri is not None:
            trsf = loc.Transformation()
            base = len(verts_m)
            for i in range(1, tri.NbNodes() + 1):
                pt = tri.Node(i).Transformed(trsf)
                verts_m.append([round(pt.X() / 1000.0, 4), round(pt.Y() / 1000.0, 4), round(pt.Z() / 1000.0, 4)])
            is_rev = face.Orientation() == TopAbs_REVERSED
            for i in range(1, tri.NbTriangles() + 1):
                n1, n2, n3 = tri.Triangle(i).Get()
                if is_rev:
                    tris.append([base + n1 - 1, base + n3 - 1, base + n2 - 1])
                else:
                    tris.append([base + n1 - 1, base + n2 - 1, base + n3 - 1])
        exp.Next()

    if verts_m:
        xs = [v[0] * 1000.0 for v in verts_m]
        ys = [v[1] * 1000.0 for v in verts_m]
        zs = [v[2] * 1000.0 for v in verts_m]
        bbox_mm = [round(min(xs), 1), round(min(ys), 1), round(min(zs), 1), round(max(xs), 1), round(max(ys), 1), round(max(zs), 1)]
    else:
        bbox_mm = [0.0, 0.0, 0.0, 1000.0, 1000.0, 1000.0]

    out = {
        "vertices_m": verts_m,
        "triangles": tris,
        "net_volume_m3": round(vol_m3, 4),
        "gross_surface_area_m2": round(area_m2, 3),
        "bbox_mm": bbox_mm,
    }
    if include_shape:
        out["shape"] = shape
    return out


def _extract_color_hex(n_text: str) -> str | None:
    color_hints = (
        (("go", "walnut", "nau", "wood"), "#A67346"),
        (("vang", "gold", "champagne"), "#D9BE8C"),
        (("trang", "white", "kem", "cream", "beige"), "#F3EFE8"),
        (("den", "than", "charcoal", "xam", "ghi"), "#3B424C"),
        (("xanh", "kinh", "glass"), "#A9D3E6"),
    )
    for kws, hx in color_hints:
        if any(k in n_text for k in kws):
            return hx
    return None


def _extract_storey_id(n_text: str, spec: dict, default_sid: str) -> str:
    if any(k in n_text for k in ("tang mai", "tren mai", "san thuong")):
        return "ROOF"
    m = re.search(r"tang\s*(\d+)", n_text)
    if m:
        idx = int(m.group(1))
        non_roof = [s["id"] for s in (spec.get("storeys") or []) if not s.get("is_roof")]
        if 1 <= idx <= len(non_roof):
            return non_roof[idx - 1]
    return default_sid


def parse_text_to_bim_cad_tools(
    prompt: str,
    spec: dict[str, Any],
    target_guid: str | None = None,
) -> dict[str, Any]:
    """Parse natural Vietnamese/English text into structured OpenCASCADE BIM-CAD tool calls."""
    raw = str(prompt or "").strip()
    n = _norm(raw)
    if not n:
        return {"matched": False, "tool_calls": [], "summary_vi": []}

    site = spec.get("site") or {}
    W = float(site.get("width_mm") or 5000.0)
    color_hex = _extract_color_hex(n)

    def _num_after(pat: str, scale: float = 1000.0) -> float | None:
        m = re.search(pat, n)
        return float(m.group(1)) * scale if m else None

    w_mm = _num_after(r"(?:rong|ngang)\s+(\d+(?:\.\d+)?)\s*m", 1000.0)
    h_mm = _num_after(r"cao\s+(\d+(?:\.\d+)?)\s*m", 1000.0)
    d_mm = _num_after(r"(?:vuon|sau|nho)\s+(\d+(?:\.\d+)?)\s*m", 1000.0)

    # Target existing feature by GlobalId if specified
    if target_guid:
        existing = next((f for f in (spec.get("bim_cad_features") or []) if f.get("ifc_guid") == target_guid), None)
        if existing:
            if any(k in n for k in ("xoa", "bo ", "remove", "delete")):
                return {
                    "matched": True,
                    "tool_calls": [{"tool": "remove_bim_feature", "params": {"target_guid": target_guid, "feature_id": existing["id"]}}],
                    "summary_vi": [f"Xóa cấu kiện {existing['label_vi']} ({existing['id']})"],
                }
            mod_p = {}
            if color_hex:
                mod_p["material_hex"] = color_hex
            if w_mm:
                mod_p["width_mm"] = w_mm
            if h_mm:
                mod_p["height_mm"] = h_mm
            if d_mm:
                mod_p["depth_mm"] = d_mm
            if mod_p:
                return {
                    "matched": True,
                    "tool_calls": [{"tool": "modify_bim_feature", "params": {"target_guid": target_guid, "feature_id": existing["id"], "params": mod_p}}],
                    "summary_vi": [f"Cập nhật {existing['label_vi']} ({existing['id']})"],
                }

    calls: list[dict[str, Any]] = []
    summaries: list[str] = []

    if any(k in n for k in ("tuong cong", "uon cong", "curved wall", "mat dung cong")):
        sid = _extract_storey_id(n, spec, "F2")
        p = {
            "storey_id": sid,
            "width_mm": w_mm or round(W * 0.84),
            "sagitta_mm": d_mm or 650,
            "height_mm": h_mm or 3400,
            **({"material_hex": color_hex} if color_hex else {}),
        }
        calls.append({"tool": "create_curved_wall", "params": p})
        summaries.append(f"Tường cong mặt tiền {sid} (B-Rep)")

    is_skylight_phrase = any(k in n for k in ("mai kinh", "gieng troi", "skylight"))
    is_roof_vault_phrase = any(k in n for k in ("mai vom", "mai canh buom", "mansard", "mai cong"))

    if any(k in n for k in ("cua vom", "arch", "cua cong")) or ("vom cong" in n and not is_skylight_phrase and not is_roof_vault_phrase):
        sid = _extract_storey_id(n, spec, "F1")
        p = {
            "storey_id": sid,
            "width_mm": w_mm or min(2400.0, W * 0.48),
            "height_mm": h_mm or 2800,
            **({"material_hex": color_hex} if color_hex else {}),
        }
        calls.append({"tool": "create_arch_opening", "params": p})
        summaries.append(f"Cửa vòm cong {sid}")

    if any(k in n for k in ("lam go", "lam chan nang", "lam 3d", "louver", "he lam")) and not any(
        b in n for b in ("bo lam", "xoa lam", "go lam", "thao lam", "khong lam lam", "bo he lam", "xoa he lam")
    ):
        sid = _extract_storey_id(n, spec, "F2")
        m_cnt = re.search(r"(\d+)\s*(?:thanh|lam)", n)
        p = {
            "storey_id": sid,
            "span_mm": w_mm or min(2400.0, W * 0.45),
            "height_mm": h_mm or 3000,
            "slat_count": int(m_cnt.group(1)) if m_cnt else 10,
            "side": "right" if "phai" in n else "left",
            **({"material_hex": color_hex} if color_hex else {}),
        }
        calls.append({"tool": "create_facade_louver_array", "params": p})
        summaries.append(f"Hệ lam chắn nắng 3D {sid}")

    if any(k in n for k in ("phao chi", "cornice", "chi noi", "diem co dien")):
        sid = _extract_storey_id(n, spec, "F2")
        p = {
            "storey_id": sid,
            "profile_style": "modern_chamfer" if "hien dai" in n else "neoclassical_stepped",
            "width_mm": w_mm or W,
            "projection_mm": d_mm or 320,
            **({"material_hex": color_hex} if color_hex else {}),
        }
        calls.append({"tool": "create_cornice_molding", "params": p})
        summaries.append(f"Phào chỉ giật cấp {sid}")

    if any(k in n for k in ("o vang", "mai sanh", "canopy", "mai don")):
        sid = _extract_storey_id(n, spec, "F1")
        p = {
            "storey_id": sid,
            "width_mm": w_mm or round(W * 0.72),
            "depth_mm": d_mm or 1350,
            **({"material_hex": color_hex} if color_hex else {}),
        }
        calls.append({"tool": "create_cantilever_canopy", "params": p})
        summaries.append(f"Ô văng / mái sảnh vát côn {sid}")

    if any(k in n for k in ("mai vom", "mai canh buom", "mansard", "mai cong")):
        form = "butterfly" if "buom" in n else ("mansard" if "mansard" in n else "barrel_vault")
        p = {
            "storey_id": "ROOF",
            "roof_form": form,
            "rise_mm": h_mm or 1450,
            **({"material_hex": color_hex} if color_hex else {}),
        }
        calls.append({"tool": "create_custom_roof_brep", "params": p})
        summaries.append(f"Mái kiến trúc B-Rep ({form})")

    if any(k in n for k in ("loggia", "giat khoi", "dieu khac", "khung cong")):
        sid = _extract_storey_id(n, spec, "F2")
        p = {
            "storey_id": sid,
            "width_mm": w_mm or round(W * 0.76),
            "height_mm": h_mm or 3200,
            "depth_mm": d_mm or 650,
            **({"material_hex": color_hex} if color_hex else {}),
        }
        calls.append({"tool": "create_recessed_loggia", "params": p})
        summaries.append(f"Khung Loggia giật khối {sid}")

    if any(k in n for k in ("cot tron", "tru sanh", "dau cot", "pilaster", "cot tan co dien")):
        sid = _extract_storey_id(n, spec, "F1")
        p = {
            "storey_id": sid,
            "style": "neoclassical_capital",
            "height_mm": h_mm or 3400,
            **({"material_hex": color_hex} if color_hex else {}),
        }
        calls.append({"tool": "create_parametric_column_pilaster", "params": p})
        summaries.append(f"Hệ cột sảnh có đầu cột {sid}")

    if is_skylight_phrase:
        p = {
            "storey_id": "ROOF",
            "width_mm": w_mm or 2200,
            "depth_mm": d_mm or 2800,
            "rise_mm": h_mm or 620,
            **({"material_hex": color_hex} if color_hex else {}),
        }
        calls.append({"tool": "create_atrium_skylight_dome", "params": p})
        summaries.append("Mái kính vòm giếng trời")

    if any(k in n for k in ("thang xoan", "cau thang xoan", "spiral stair", "helical")):
        sid = _extract_storey_id(n, spec, "F1")
        p = {
            "storey_id": sid,
            **({"material_hex": color_hex} if color_hex else {}),
        }
        calls.append({"tool": "create_spiral_or_feature_stair", "params": p})
        summaries.append(f"Cầu thang xoắn ốc nghệ thuật {sid}")

    return {"matched": len(calls) > 0, "tool_calls": calls, "summary_vi": summaries}


def _apply_calls_to_spec_copy(spec: dict[str, Any], tool_calls: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    sim = copy.deepcopy(spec)
    pid = str(sim.get("project_id") or "AA-PROJ")
    feats: list[dict[str, Any]] = list(sim.get("bim_cad_features") or [])
    added, modified, removed = [], [], []
    seq = len(feats)

    for tc in tool_calls:
        tname = str(tc.get("tool") or "")
        raw_p = dict(tc.get("params") or {})
        if tname == "remove_bim_feature":
            tg = str(raw_p.get("target_guid") or "")
            fid = str(raw_p.get("feature_id") or "")
            kept = []
            for f in feats:
                if (tg and f.get("ifc_guid") == tg) or (fid and f.get("id") == fid):
                    removed.append(f)
                else:
                    kept.append(f)
            feats = kept
            continue
        if tname == "modify_bim_feature":
            tg = str(raw_p.get("target_guid") or "")
            fid = str(raw_p.get("feature_id") or "")
            upd = dict(raw_p.get("params") or {})
            for f in feats:
                if (tg and f.get("ifc_guid") == tg) or (fid and f.get("id") == fid):
                    f["params"].update(upd)
                    if upd.get("material_hex"):
                        f["material_hex"] = str(upd["material_hex"])
                    metrics = build_ocp_shape_and_metrics(f, sim)
                    f["net_volume_m3"] = metrics["net_volume_m3"]
                    f["gross_surface_area_m2"] = metrics["gross_surface_area_m2"]
                    f["bbox_mm"] = metrics["bbox_mm"]
                    modified.append(f)
            continue

        meta = _TOOL_META.get(tname)
        if not meta:
            raise ValueError(f"Unknown BIM-CAD tool `{tname}`")
        merged_p = dict(meta["parameters"])
        merged_p.update(raw_p)
        seq += 1
        fid = f"BIMCAD-{seq:03d}"
        feat = {
            "id": fid,
            "tool_name": tname,
            "label_vi": meta["label_vi"],
            "ifc_class": meta["ifc_class"],
            "part_id": meta["part_id"],
            "storey_id": str(merged_p.get("storey_id") or "F2"),
            "material_hex": str(merged_p.get("material_hex") or "#F3EFE8"),
            "params": merged_p,
            "unit_rate_vnd_m2": int(meta.get("unit_rate_vnd_m2") or 2_000_000),
            "status": "VERIFIED",
            "ifc_guid": deterministic_ifc_guid(pid, f"BIMCAD:{fid}"),
        }
        metrics = build_ocp_shape_and_metrics(feat, sim)
        if not metrics["triangles"]:
            raise ValueError(f"Tool `{tname}` produced empty B-Rep mesh")
        feat["net_volume_m3"] = metrics["net_volume_m3"]
        feat["gross_surface_area_m2"] = metrics["gross_surface_area_m2"]
        feat["bbox_mm"] = metrics["bbox_mm"]
        feats.append(feat)
        added.append(feat)

    sim["bim_cad_features"] = feats
    sim = propagate_spec(sim)

    old_vol = sum(float(f.get("net_volume_m3") or 0.0) for f in (spec.get("bim_cad_features") or []))
    new_vol = sum(float(f.get("net_volume_m3") or 0.0) for f in feats)
    old_area = sum(float(f.get("gross_surface_area_m2") or 0.0) for f in (spec.get("bim_cad_features") or []))
    new_area = sum(float(f.get("gross_surface_area_m2") or 0.0) for f in feats)
    old_cost = sum(float(f.get("gross_surface_area_m2") or 0.0) * float(f.get("unit_rate_vnd_m2") or 2_000_000) for f in (spec.get("bim_cad_features") or []))
    new_cost = sum(float(f.get("gross_surface_area_m2") or 0.0) * float(f.get("unit_rate_vnd_m2") or 2_000_000) for f in feats)

    return sim, {
        "added": added,
        "modified": modified,
        "removed": removed,
        "delta_volume_m3": round(new_vol - old_vol, 3),
        "delta_surface_area_m2": round(new_area - old_area, 2),
        "estimated_cost_delta_vnd": int(round(new_cost - old_cost)),
    }


def preview_bim_cad_command(
    project_dir: str,
    rev: str = "rev1",
    prompt: str | None = None,
    tool_calls: list[dict[str, Any]] | None = None,
    target_guid: str | None = None,
) -> dict[str, Any]:
    """Simulate OpenCASCADE B-Rep tools & stage Preview in SQLite WITHOUT mutating `design_spec.json`."""
    from . import bim_history, engine as E

    spec, spath = E.load_spec(project_dir, rev)
    summary_vi: list[str] = []
    if tool_calls:
        calls = list(tool_calls)
        summary_vi = [(_TOOL_META.get(c.get("tool"), {}).get("label_vi") or str(c.get("tool"))) for c in calls]
    else:
        parsed = parse_text_to_bim_cad_tools(str(prompt or ""), spec, target_guid=target_guid)
        if not parsed["matched"]:
            return {
                "ok": False,
                "matched": False,
                "error": "Chưa nhận diện được lệnh hình khối 3D phức tạp. Thử: 'tường cong mặt tiền', 'cửa vòm tầng 1', 'lam gỗ 12 thanh', 'phào chỉ cổ điển', 'mái kính vòm' hoặc 'thang xoắn'.",
            }
        calls = parsed["tool_calls"]
        summary_vi = parsed["summary_vi"]

    sim_spec, diff = _apply_calls_to_spec_copy(spec, calls)
    metrics_payload = {
        "deltaVolumeM3": diff["delta_volume_m3"],
        "deltaSurfaceAreaM2": diff["delta_surface_area_m2"],
        "estimatedCostDeltaVnd": diff["estimated_cost_delta_vnd"],
    }
    preview_id = f"prev-{int(time.time())}-{uuid.uuid4().hex[:6]}"
    bim_history.stage_preview(
        project_dir,
        rev,
        actor="ai_chat",
        source="bim_cad",
        severity="major",
        prompt=str(prompt or ""),
        summary_vi=summary_vi,
        tool_calls=calls,
        before_spec=spec,
        after_spec=sim_spec,
        metrics=metrics_payload,
        preview_uid=preview_id,
    )

    return {
        "ok": True,
        "matched": True,
        "previewId": preview_id,
        "txUid": preview_id,
        "rev": rev,
        "toolCalls": calls,
        "featuresAdded": [
            {
                "id": f["id"],
                "toolName": f["tool_name"],
                "labelVi": f["label_vi"],
                "ifcClass": f["ifc_class"],
                "ifcGuid": f["ifc_guid"],
                "storeyId": f["storey_id"],
                "volumeM3": f["net_volume_m3"],
                "surfaceAreaM2": f["gross_surface_area_m2"],
            }
            for f in diff["added"]
        ],
        "featuresModified": [f["id"] for f in diff["modified"]],
        "featuresRemoved": [f["id"] for f in diff["removed"]],
        "metrics": metrics_payload,
        "summaryVi": summary_vi,
    }


def apply_bim_cad_preview(
    project_dir: str,
    rev: str = "rev1",
    preview_id: str | None = None,
    prompt: str | None = None,
    tool_calls: list[dict[str, Any]] | None = None,
    target_guid: str | None = None,
    rebuild_ifc: bool = True,
) -> dict[str, Any]:
    """Commit a preview (or direct tool calls) into `design_spec.json`, SQLite history, `design.ifc`, GLB, and QTO/BOQ."""
    from . import aa_glb_standalone, bim_history, chat_edit, engine as E, ifc_builder
    from .cost_vn import estimate_project_cost, export_cost_deliverables
    from .flow_io import _write_json
    from .qto_engine import compute_project_qto

    spec, spath = E.load_spec(project_dir, rev)
    rdir = os.path.dirname(os.path.abspath(spath))
    summary_vi: list[str] = []
    prompt_text = str(prompt or "")

    if preview_id:
        tx_rec = bim_history.get_transaction(project_dir, preview_id, include_specs=False)
        if tx_rec is not None:
            calls = list(tx_rec.get("toolCalls") or [])
            summary_vi = list(tx_rec.get("summaryVi") or [])
            prompt_text = prompt_text or str(tx_rec.get("prompt") or "")
        else:
            pfile = os.path.join(rdir, "build", "bim_cad_previews", f"{os.path.basename(preview_id)}.json")
            if not os.path.isfile(pfile):
                raise FileNotFoundError(f"Preview `{preview_id}` not found")
            with open(pfile, "r", encoding="utf-8") as pf:
                pdata = json.load(pf)
            calls = list(pdata.get("toolCalls") or [])
            summary_vi = list(pdata.get("summaryVi") or [])
            prompt_text = prompt_text or str(pdata.get("prompt") or "")
    elif tool_calls:
        calls = list(tool_calls)
        summary_vi = [(_TOOL_META.get(c.get("tool"), {}).get("label_vi") or str(c.get("tool"))) for c in calls]
    else:
        parsed = parse_text_to_bim_cad_tools(prompt_text, spec, target_guid=target_guid)
        if not parsed["matched"]:
            return {"ok": False, "error": "Không tìm thấy thao tác BIM-CAD phù hợp."}
        calls = parsed["tool_calls"]
        summary_vi = parsed["summary_vi"]

    updated_spec, diff = _apply_calls_to_spec_copy(spec, calls)
    metrics_payload = {
        "deltaVolumeM3": diff["delta_volume_m3"],
        "deltaSurfaceAreaM2": diff["delta_surface_area_m2"],
        "estimatedCostDeltaVnd": diff["estimated_cost_delta_vnd"],
    }

    try:
        with chat_edit.project_lock(project_dir, "áp dụng cấu kiện OCP BIM-CAD"):
            _write_json(spath, updated_spec)

        pb_path = E.project_pricebook(project_dir)
        qto = compute_project_qto(updated_spec, pricebook_path=pb_path)
        est = estimate_project_cost(updated_spec, qto, pricebook_path=pb_path)
        export_cost_deliverables(qto, est, os.path.join(rdir, "cost"))

        ifc_rebuilt = False
        ifc_path = os.path.join(rdir, "build", "design.ifc")
        if rebuild_ifc:
            os.makedirs(os.path.dirname(ifc_path), exist_ok=True)
            ifc_builder.compile_ifc4(updated_spec, ifc_path)
            ifc_rebuilt = True

        glb_path = os.path.join(rdir, "ai_architect", "building_standalone.glb")
        os.makedirs(os.path.dirname(glb_path), exist_ok=True)
        aa_glb_standalone.export_fast_standalone_glb(updated_spec, glb_path)
    except Exception as exc:
        with chat_edit.project_lock(project_dir, "hoàn tác lỗi OCP BIM-CAD"):
            _write_json(spath, spec)
        if preview_id:
            bim_history.mark_rolled_back(project_dir, preview_id, str(exc))
        raise

    tx_rec = bim_history.commit_transaction(
        project_dir,
        rev,
        tx_uid=preview_id if preview_id else None,
        actor="ai_chat",
        source="bim_cad",
        severity="major",
        prompt=prompt_text,
        summary_vi=summary_vi,
        tool_calls=calls,
        before_spec=spec,
        after_spec=updated_spec,
        metrics=metrics_payload,
    )
    hist = bim_history.list_transactions(project_dir, rev=rev, limit=20)

    diff_summary = list(summary_vi)
    if diff["delta_surface_area_m2"] != 0:
        diff_summary.append(f"B-Rep ΔS={diff['delta_surface_area_m2']:+.2f} m², ΔV={diff['delta_volume_m3']:+.3f} m³")

    return {
        "ok": True,
        "rev": rev,
        "txUid": tx_rec["txUid"],
        "appliedCount": len(calls),
        "ifcRebuilt": ifc_rebuilt,
        "glbRebuilt": True,
        "featuresCount": len(updated_spec.get("bim_cad_features") or []),
        "metrics": metrics_payload,
        "summaryVi": summary_vi,
        "diffSummary": diff_summary,
        "history": hist,
    }
