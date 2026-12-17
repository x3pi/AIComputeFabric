"""Headless Blender 4.2 Cycles + OpenImageDenoise photorealistic renderer for `blueprint_3d`.

Usage:
  blender -b --factory-startup --python blender_blueprint_viz.py -- <design_spec.json> <out_dir> [samples] [shots_csv]
"""

import json
import math
import os
import sys
from typing import Any

import bmesh
import bpy
from mathutils import Euler, Vector


def _hex_rgba(hx: str, alpha: float = 1.0):
    s = str(hx or "#F2EEE7").lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        s = "F2EEE7"
    return (
        pow(int(s[0:2], 16) / 255.0, 2.2),
        pow(int(s[2:4], 16) / 255.0, 2.2),
        pow(int(s[4:6], 16) / 255.0, 2.2),
        alpha,
    )


def _set_bsdf_input(bsdf, name: str, val: Any) -> None:
    if name in bsdf.inputs:
        bsdf.inputs[name].default_value = val


def _attach_procedural_pbr(
    mat,
    base_rgba: tuple[float, float, float, float],
    *,
    scale: float = 18.0,
    detail: float = 5.0,
    bump_dist: float = 0.018,
    bump_strength: float = 0.35,
    tint_fac: float = 0.08,
    use_wave: bool = False,
    wave_bands: str = "X",
    wave_scale: float = 6.0,
) -> None:
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    if bsdf is None:
        return
    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = detail
    noise.inputs["Roughness"].default_value = 0.6
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])

    height_out = noise.outputs["Fac"]
    if use_wave:
        wave = nt.nodes.new("ShaderNodeTexWave")
        wave.wave_type = "BANDS"
        wave.bands_direction = wave_bands
        wave.inputs["Scale"].default_value = wave_scale
        wave.inputs["Distortion"].default_value = 3.2
        wave.inputs["Detail"].default_value = 3.0
        nt.links.new(tc.outputs["Object"], wave.inputs["Vector"])
        height_out = wave.outputs["Fac"]

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = bump_strength
    bump.inputs["Distance"].default_value = bump_dist
    nt.links.new(height_out, bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    # Subtle natural color variation around base albedo
    dark_rgba = (
        max(0.0, base_rgba[0] * (1.0 - tint_fac)),
        max(0.0, base_rgba[1] * (1.0 - tint_fac)),
        max(0.0, base_rgba[2] * (1.0 - tint_fac)),
        base_rgba[3],
    )
    light_rgba = (
        min(1.0, base_rgba[0] * (1.0 + tint_fac * 0.5)),
        min(1.0, base_rgba[1] * (1.0 + tint_fac * 0.5)),
        min(1.0, base_rgba[2] * (1.0 + tint_fac * 0.5)),
        base_rgba[3],
    )
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs["Factor"].default_value = 0.5
    mix.inputs[6].default_value = dark_rgba
    mix.inputs[7].default_value = light_rgba
    nt.links.new(height_out, mix.inputs["Factor"])
    nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])


def _make_mat(name: str, mat_kind: str, hex_c: str):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    rgba = _hex_rgba(hex_c)
    _set_bsdf_input(bsdf, "Base Color", rgba)

    if mat_kind in ("glass", "railing_glass"):
        _set_bsdf_input(bsdf, "Roughness", 0.03)
        _set_bsdf_input(bsdf, "Transmission Weight", 0.84)
        _set_bsdf_input(bsdf, "Alpha", 0.32)
        _set_bsdf_input(bsdf, "IOR", 1.52)
        _set_bsdf_input(bsdf, "Coat Weight", 0.55)
        return mat

    if mat_kind == "water":
        _set_bsdf_input(bsdf, "Roughness", 0.02)
        _set_bsdf_input(bsdf, "Transmission Weight", 0.75)
        _set_bsdf_input(bsdf, "Coat Weight", 0.9)
        _set_bsdf_input(bsdf, "IOR", 1.333)
        _attach_procedural_pbr(mat, rgba, scale=16.0, detail=4.0, bump_dist=0.008, bump_strength=0.22, tint_fac=0.05)
        return mat

    if mat_kind == "emissive":
        _set_bsdf_input(bsdf, "Emission Color", rgba)
        _set_bsdf_input(bsdf, "Emission Strength", 7.5)
        _set_bsdf_input(bsdf, "Roughness", 0.2)
        return mat

    rough_map = {
        "wall": 0.76,
        "stone": 0.64,
        "wood": 0.46,
        "soffit": 0.46,
        "roof": 0.38,
        "frame": 0.30,
        "slab": 0.62,
        "cornice": 0.52,
        "container": 0.42,
        "foliage": 0.84,
        "soil": 0.90,
        "yard": 0.84,
        "metal": 0.22,
    }
    metal_map = {
        "frame": 0.68,
        "roof": 0.20,
        "container": 0.48,
        "metal": 0.88,
    }
    _set_bsdf_input(bsdf, "Roughness", rough_map.get(mat_kind, 0.65))
    _set_bsdf_input(bsdf, "Metallic", metal_map.get(mat_kind, 0.04))
    if mat_kind == "roof":
        _set_bsdf_input(bsdf, "Coat Weight", 0.15)
        _attach_procedural_pbr(mat, rgba, scale=14.0, detail=4.0, bump_dist=0.014, bump_strength=0.35, tint_fac=0.10, use_wave=True, wave_bands="Y", wave_scale=7.5)
    elif mat_kind in ("wood", "soffit"):
        _attach_procedural_pbr(mat, rgba, scale=10.0, detail=4.0, bump_dist=0.008, bump_strength=0.24, tint_fac=0.16, use_wave=True, wave_bands="X", wave_scale=5.5)
    elif mat_kind == "stone":
        _attach_procedural_pbr(mat, rgba, scale=9.0, detail=7.0, bump_dist=0.015, bump_strength=0.40, tint_fac=0.15)
    elif mat_kind in ("yard", "foliage", "soil"):
        _attach_procedural_pbr(mat, rgba, scale=14.0, detail=6.0, bump_dist=0.020, bump_strength=0.42, tint_fac=0.18)
    elif mat_kind in ("wall", "cornice", "slab"):
        _attach_procedural_pbr(mat, rgba, scale=28.0, detail=5.0, bump_dist=0.005, bump_strength=0.14, tint_fac=0.05)
    return mat


def _to_b(x: float, y: float, z: float) -> tuple[float, float, float]:
    """Convert blueprint Three.js Y-up (+Z front) to Blender Z-up (-Y front -> camera looks from -Y toward +Y or +Y?).
    Wait: map (x, y_up, z_front) -> Blender (x, -z_front, y_up) so right-handed +X right, -Y front, +Z up."""
    return (float(x), -float(z), float(y))


def _link_obj(obj, col):
    col.objects.link(obj)


def _maybe_add_bevel(obj, sx: float, sy: float, sz: float, mat_kind: str) -> None:
    if mat_kind in ("glass", "railing_glass", "yard", "water", "emissive", "slab", "cornice"):
        return
    if sx >= 0.40 and sy >= 0.45 and sz >= 0.12:
        bev = obj.modifiers.new(name="ArchBevel", type="BEVEL")
        bev.width = 0.012
        bev.segments = 2
        bev.limit_method = "ANGLE"
        bev.angle_limit = math.radians(32.0)


def _add_box(col, name, cx, cy, cz, sx, sy, sz, mat, rot_x=0.0, rot_y=0.0, rot_z=0.0, mat_kind="wall", allow_bevel=True):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(sx, sz, sy), verts=bm.verts)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = _to_b(cx, cy, cz)
    # Transform rotations cleanly from Y-up into Z-up
    obj.rotation_euler = Euler((rot_x, -rot_z, rot_y), "XYZ")
    obj.data.materials.append(mat)
    if allow_bevel:
        _maybe_add_bevel(obj, sx, sy, sz, mat_kind)
    _link_obj(obj, col)
    return obj


def _add_curved_corner_slab(col, name, cx, cy, cz, sx, sy, sz, corner_r, corners, mat, mat_kind="slab"):
    """Exact rounded-corner slab matching `buildCurvedCornerSlabGeo` in blueprint3dMeshFactory.js."""
    hw = sx * 0.5
    hd = sz * 0.5
    r = min(float(corner_r or 0.7), hw * 0.45, hd * 0.45)
    if r <= 0.02 or not any(corners.get(k) for k in ("lf", "rf", "rb", "lb")):
        return _add_box(col, name, cx, cy, cz, sx, sy, sz, mat, mat_kind=mat_kind)

    r_lf = r if corners.get("lf") else 0.0
    r_rf = r if corners.get("rf") else 0.0
    r_rb = r if corners.get("rb") else 0.0
    r_lb = r if corners.get("lb") else 0.0

    def _qarc(p0, pc, p1, steps=8):
        pts = []
        for i in range(1, steps + 1):
            t = i / steps
            u = 1.0 - t
            pts.append((u * u * p0[0] + 2 * u * t * pc[0] + t * t * p1[0], u * u * p0[1] + 2 * u * t * pc[1] + t * t * p1[1]))
        return pts

    outline = [(-hw + r_lf, -hd), (hw - r_rf, -hd)]
    if r_rf > 0:
        outline.extend(_qarc((hw - r_rf, -hd), (hw, -hd), (hw, -hd + r_rf)))
    outline.append((hw, hd - r_rb))
    if r_rb > 0:
        outline.extend(_qarc((hw, hd - r_rb), (hw, hd), (hw - r_rb, hd)))
    outline.append((-hw + r_lb, hd))
    if r_lb > 0:
        outline.extend(_qarc((-hw + r_lb, hd), (-hw, hd), (-hw, hd - r_lb)))
    outline.append((-hw, -hd + r_lf))
    if r_lf > 0:
        outline.extend(_qarc((-hw, -hd + r_lf), (-hw, -hd), (-hw + r_lf, -hd)))

    # Deduplicate consecutive identical points
    clean_pts = []
    for px, py in outline:
        if not clean_pts or math.hypot(px - clean_pts[-1][0], py - clean_pts[-1][1]) > 1e-4:
            clean_pts.append((px, py))
    if len(clean_pts) >= 2 and math.hypot(clean_pts[0][0] - clean_pts[-1][0], clean_pts[0][1] - clean_pts[-1][1]) <= 1e-4:
        clean_pts.pop()

    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    z_bot = -sy * 0.5
    verts = [bm.verts.new((px, py, z_bot)) for px, py in clean_pts]
    base_face = bm.faces.new(verts)
    res = bmesh.ops.extrude_face_region(bm, geom=[base_face])
    ext_verts = [g for g in res["geom"] if isinstance(g, bmesh.types.BMVert)]
    bmesh.ops.translate(bm, verts=ext_verts, vec=(0.0, 0.0, sy))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = _to_b(cx, cy, cz)
    obj.data.materials.append(mat)
    _maybe_add_bevel(obj, sx, sy, sz, mat_kind)
    _link_obj(obj, col)
    return obj


def _add_organic_canopy(col, name, cx, cy, cz, rad, h, mat):
    """Build lightweight 3-lobe smooth organic foliage canopy for realistic architectural trees."""
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    rx = max(0.32, rad)
    ry = max(0.35, h * 0.42)
    lobes = (
        (0.0, 0.0, h * 0.08, rx, ry),
        (-rx * 0.36, rx * 0.22, -h * 0.10, rx * 0.78, ry * 0.76),
        (rx * 0.34, -rx * 0.20, -h * 0.06, rx * 0.74, ry * 0.74),
    )
    for ox, oy, oz, lr, lry in lobes:
        res = bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0)
        for v in res["verts"]:
            jitter = 1.0 + 0.14 * math.sin(v.co.x * 5.3 + v.co.y * 4.1 + v.co.z * 3.7)
            v.co.x = v.co.x * lr * jitter + ox
            v.co.y = v.co.y * lr * jitter + oy
            v.co.z = v.co.z * lry * jitter + oz
    bm.to_mesh(mesh)
    bm.free()
    for p in mesh.polygons:
        p.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    obj.location = _to_b(cx, cy, cz)
    obj.data.materials.append(mat)
    _link_obj(obj, col)
    return obj


def _add_cyl(col, name, cx, cy, cz, rt, rb, h, radial, mat, rot_x=0.0, rot_z=0.0, mat_kind=""):
    if mat_kind == "foliage" and h >= 0.45 and max(rt, rb) >= 0.30:
        _add_organic_canopy(col, name, cx, cy, cz, max(rt, rb), h, mat)
        return
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=max(6, int(radial)),
        radius1=float(rb),
        radius2=float(rt),
        depth=float(h),
    )
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = _to_b(cx, cy, cz)
    obj.rotation_euler = Euler((rot_x, -rot_z, 0.0), "XYZ")
    obj.data.materials.append(mat)
    _link_obj(obj, col)
    return obj


def _add_seg_cyl(col, name, p1_yup, p2_yup, rad, mat):
    v1 = Vector(_to_b(*p1_yup))
    v2 = Vector(_to_b(*p2_yup))
    dv = v2 - v1
    length = dv.length
    if length < 0.02:
        return
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=8, radius1=rad, radius2=rad, depth=length)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = (v1 + v2) * 0.5
    obj.rotation_euler = dv.normalized().to_track_quat("Z", "Y").to_euler()
    obj.data.materials.append(mat)
    _link_obj(obj, col)
    return obj


def _add_pitched_roof(
    col,
    name,
    cx,
    y0,
    cz,
    sx,
    sz,
    rh,
    is_gable,
    ridge_axis,
    mat,
    *,
    base_sx=None,
    base_sz=None,
    overhang=0.45,
    soffit_mat=None,
    trim_mat=None,
    wall_mat=None,
):
    soffit_m = soffit_mat or mat
    trim_m = trim_mat or mat
    wall_m = wall_mat or mat

    if is_gable:
        # Flush gable roof matching `buildPitchedGableRoofGroup` in blueprint3dMeshFactory.js
        bw = float(base_sx or max(2.0, sx - overhang * 2.0))
        bd = float(base_sz or max(2.0, sz - overhang * 2.0))
        ridge_x = (ridge_axis == "x")
        span_w, span_d = (bd, bw) if ridge_x else (bw, bd)
        rot_y = math.pi * 0.5 if ridge_x else 0.0
        half_span = span_w * 0.5 + overhang
        total_depth = span_d + overhang * 2.0
        slope_angle = math.atan2(rh, half_span)
        slope_len = math.hypot(half_span, rh) + 0.08

        def _rot_local(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
            if ridge_x:
                return (cx + lz, y0 + ly, cz - lx)
            return (cx + lx, y0 + ly, cz + lz)

        # Triangular gable end wall sitting flush at y0
        mesh = bpy.data.meshes.new(f"{name}_GableWall")
        bm = bmesh.new()
        hw_b, hd_b = span_w * 0.5, span_d * 0.5
        if ridge_x:
            # Convert Y-up (cx+lz, y0, cz-lx) to Blender Z-up (x, -z_yup, y_yup)
            v_fl = bm.verts.new((cx - hd_b, -cz - hw_b, y0))
            v_fr = bm.verts.new((cx + hd_b, -cz - hw_b, y0))
            v_br = bm.verts.new((cx + hd_b, -cz + hw_b, y0))
            v_bl = bm.verts.new((cx - hd_b, -cz + hw_b, y0))
            ra = bm.verts.new((cx - hd_b, -cz, y0 + rh - 0.02))
            rb = bm.verts.new((cx + hd_b, -cz, y0 + rh - 0.02))
            bm.faces.new((v_fl, v_fr, rb, ra))
            bm.faces.new((v_br, v_bl, ra, rb))
            bm.faces.new((v_bl, v_fl, ra))
            bm.faces.new((v_fr, v_br, rb))
            bm.faces.new((v_fl, v_bl, v_br, v_fr))
        else:
            bx, by_c, bz = _to_b(cx, y0, cz)
            v_fl = bm.verts.new((bx - hw_b, by_c - hd_b, bz))
            v_fr = bm.verts.new((bx + hw_b, by_c - hd_b, bz))
            v_br = bm.verts.new((bx + hw_b, by_c + hd_b, bz))
            v_bl = bm.verts.new((bx - hw_b, by_c + hd_b, bz))
            ra = bm.verts.new((bx, by_c - hd_b, bz + rh - 0.02))
            rb = bm.verts.new((bx, by_c + hd_b, bz + rh - 0.02))
            bm.faces.new((v_fl, ra, rb, v_bl))
            bm.faces.new((v_fr, v_br, rb, ra))
            bm.faces.new((v_fl, v_fr, ra))
            bm.faces.new((v_br, v_bl, rb))
            bm.faces.new((v_fl, v_bl, v_br, v_fr))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(mesh)
        bm.free()
        gobj = bpy.data.objects.new(f"{name}_GableWall", mesh)
        gobj.data.materials.append(wall_m)
        _link_obj(gobj, col)

        # Two sloped roof planes + warm wood soffits + standing seam ribs
        for side in (-1.0, 1.0):
            ang_z = -side * slope_angle
            wing_euler = (Euler((0.0, 0.0, rot_y), "XYZ").to_matrix() @ Euler((0.0, -ang_z, 0.0), "XYZ").to_matrix()).to_euler("XYZ")
            wx, wy, wz = _rot_local(side * half_span * 0.5, rh * 0.5 + 0.02, 0.0)
            obj_w = _add_box(col, f"{name}_Wing_{int(side)}", wx, wy, wz, slope_len, 0.13, total_depth, mat, allow_bevel=False)
            obj_w.rotation_euler = wing_euler

            sx_p, sy_p, sz_p = _rot_local(side * half_span * 0.5, rh * 0.5 - 0.04, 0.0)
            obj_s = _add_box(col, f"{name}_Soffit_{int(side)}", sx_p, sy_p, sz_p, slope_len - 0.12, 0.05, total_depth - 0.12, soffit_m, allow_bevel=False)
            obj_s.rotation_euler = wing_euler

            for ri in range(6):
                rz = -total_depth * 0.44 + (ri / 5.0) * (total_depth * 0.88)
                rx_p, ry_p, rz_p = _rot_local(side * half_span * 0.5, rh * 0.5 + 0.10, rz)
                obj_r = _add_box(col, f"{name}_Rib_{int(side)}_{ri}", rx_p, ry_p, rz_p, slope_len - 0.06, 0.045, 0.065, trim_m, allow_bevel=False)
                obj_r.rotation_euler = wing_euler

        p_r1 = _rot_local(0.0, rh + 0.06, -total_depth * 0.5 - 0.04)
        p_r2 = _rot_local(0.0, rh + 0.06, total_depth * 0.5 + 0.04)
        _add_seg_cyl(col, f"{name}_RidgeCap", p_r1, p_r2, 0.105, trim_m)
        return

    # Flush Japanese Hip Roof matching `buildJapaneseHipRoofGroup` (soffit + fascia + hip ridges)
    _add_box(col, f"{name}_Soffit", cx, y0 + 0.025, cz, sx - 0.14, 0.05, sz - 0.14, soffit_m, allow_bevel=False)
    _add_box(col, f"{name}_Fascia", cx, y0 + 0.11, cz, sx + 0.08, 0.14, sz + 0.08, trim_m, allow_bevel=False)

    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    hx, hz = sx * 0.5, sz * 0.5
    bx, by_c, bz = _to_b(cx, y0 + 0.08, cz)
    fl = bm.verts.new((bx - hx, by_c - hz, bz))
    fr = bm.verts.new((bx + hx, by_c - hz, bz))
    br = bm.verts.new((bx + hx, by_c + hz, bz))
    bl = bm.verts.new((bx - hx, by_c + hz, bz))
    bm.faces.new((fl, bl, br, fr))

    ridge_along_z = sz >= sx
    if ridge_along_z:
        hr = max(0.25, hz - hx * 0.65)
        ra = bm.verts.new((bx, by_c - hr, bz + rh))
        rb = bm.verts.new((bx, by_c + hr, bz + rh))
        bm.faces.new((fl, fr, ra))
        bm.faces.new((br, bl, rb))
        bm.faces.new((bl, fl, ra, rb))
        bm.faces.new((fr, br, rb, ra))
        c_ra = (cx, y0 + 0.09 + rh, cz + hr)
        c_rb = (cx, y0 + 0.09 + rh, cz - hr)
    else:
        hr = max(0.25, hx - hz * 0.65)
        ra = bm.verts.new((bx - hr, by_c, bz + rh))
        rb = bm.verts.new((bx + hr, by_c, bz + rh))
        bm.faces.new((fl, fr, rb, ra))
        bm.faces.new((br, bl, ra, rb))
        bm.faces.new((bl, fl, ra))
        bm.faces.new((fr, br, rb))
        c_ra = (cx - hr, y0 + 0.09 + rh, cz)
        c_rb = (cx + hr, y0 + 0.09 + rh, cz)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.data.materials.append(mat)
    _link_obj(obj, col)

    y_eave = y0 + 0.09
    p_fl = (cx - hx, y_eave, cz + hz)
    p_fr = (cx + hx, y_eave, cz + hz)
    p_br = (cx + hx, y_eave, cz - hz)
    p_bl = (cx - hx, y_eave, cz - hz)
    _add_seg_cyl(col, f"{name}_RidgeMain", c_ra, c_rb, 0.09, trim_m)
    if ridge_along_z:
        _add_seg_cyl(col, f"{name}_HipFL", p_fl, c_ra, 0.072, trim_m)
        _add_seg_cyl(col, f"{name}_HipFR", p_fr, c_ra, 0.072, trim_m)
        _add_seg_cyl(col, f"{name}_HipBR", p_br, c_rb, 0.072, trim_m)
        _add_seg_cyl(col, f"{name}_HipBL", p_bl, c_rb, 0.072, trim_m)
    else:
        _add_seg_cyl(col, f"{name}_HipFL", p_fl, c_ra, 0.072, trim_m)
        _add_seg_cyl(col, f"{name}_HipBL", p_bl, c_ra, 0.072, trim_m)
        _add_seg_cyl(col, f"{name}_HipFR", p_fr, c_rb, 0.072, trim_m)
        _add_seg_cyl(col, f"{name}_HipBR", p_br, c_rb, 0.072, trim_m)


def _resolve_primary_core(bp: dict[str, Any], elems: list[dict[str, Any]]) -> dict[str, float]:
    """Return exact primary core {cx, cz, sx, sz, y0} from `primaryCore` or infer from F1 walls/interior."""
    pc = bp.get("primaryCore")
    if isinstance(pc, dict) and all(k in pc for k in ("cx", "cz", "sx", "sz", "y0")):
        return {k: float(pc[k]) for k in ("cx", "cz", "sx", "sz", "y0")}

    tr = bp.get("bimTransform") or {}
    y0 = float(tr.get("plinthY") or 0.2)
    w_fb = max(3.6, float(bp.get("width") or 5.0))
    d_fb = max(5.0, float(bp.get("depth") or 10.0))

    # Infer core x span from longest horizontal interior_partition run at floor==1 if available
    parts_z = [
        e for e in elems
        if e.get("floor") == 1 and e.get("tag") == "interior_partition"
        and float((e.get("size") or [0, 0, 0])[0]) > float((e.get("size") or [0, 0, 0])[2])
    ]
    cx = 0.0
    sx = w_fb
    cz = 0.0
    sz = d_fb
    if parts_z:
        part_z = float(parts_z[0]["pos"][2])
        same_row = [e for e in parts_z if abs(float(e["pos"][2]) - part_z) < 0.2]
        x_min = min(float(e["pos"][0]) - float(e["size"][0]) * 0.5 for e in same_row) - 0.22
        x_max = max(float(e["pos"][0]) + float(e["size"][0]) * 0.5 for e in same_row) + 0.22
        cx = (x_min + x_max) * 0.5
        sx = max(3.2, x_max - x_min)

    ext_f1_z = [
        e for e in elems
        if e.get("floor") == 1 and e.get("tag") == "exterior_wall"
        and float((e.get("size") or [0, 0, 0])[0]) >= 0.9
        and float((e.get("size") or [0, 0, 0])[2]) <= 0.35
        and (float(e["pos"][0]) - float(e["size"][0]) * 0.5) <= cx + 0.8
        and (float(e["pos"][0]) + float(e["size"][0]) * 0.5) >= cx - 0.8
    ]
    if ext_f1_z:
        zs = [float(e["pos"][2]) for e in ext_f1_z]
        z_min, z_max = min(zs), max(zs)
        if z_max - z_min >= 4.0:
            cz = (z_min + z_max) * 0.5
            sz = z_max - z_min

    return {"cx": cx, "cz": cz, "sx": sx, "sz": sz, "y0": y0}


def _setup_world_and_lights(sc, mode: str, pcore: dict[str, float], floors: int, fh: float, accent_pts: list[tuple[float, float, float]] | None = None):
    world = sc.world or bpy.data.worlds.new("World")
    sc.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    sky = nt.nodes.new("ShaderNodeTexSky")
    sky.sky_type = "NISHITA"
    sky.sun_disc = True

    for obj in [o for o in bpy.data.objects if o.type == "LIGHT"]:
        bpy.data.objects.remove(obj, do_unlink=True)

    sun_data = bpy.data.lights.new("SunKey", type="SUN")
    sun_obj = bpy.data.objects.new("SunKey", sun_data)
    sc.collection.objects.link(sun_obj)

    if mode == "blue_hour":
        sky.sun_elevation = math.radians(-1.5)
        sky.sun_rotation = math.radians(135)
        bg.inputs["Strength"].default_value = 0.25
        sun_data.energy = 0.8
        sun_data.color = (0.55, 0.72, 1.0)
        sun_obj.rotation_euler = Euler((math.radians(78), 0.0, math.radians(-42)), "XYZ")
    elif mode == "sunset":
        sky.sun_elevation = math.radians(8.5)
        sky.sun_rotation = math.radians(110)
        bg.inputs["Strength"].default_value = 0.55
        sun_data.energy = 2.6
        sun_data.color = (1.0, 0.80, 0.56)
        sun_obj.rotation_euler = Euler((math.radians(72), 0.0, math.radians(52)), "XYZ")
    else:
        sky.sun_elevation = math.radians(38.0)
        sky.sun_rotation = math.radians(125)
        bg.inputs["Strength"].default_value = 0.34
        sun_data.energy = 1.65
        sun_data.color = (1.0, 0.96, 0.90)
        sun_obj.rotation_euler = Euler((math.radians(48), 0.0, math.radians(-38)), "XYZ")

    sc.view_settings.exposure = -0.85 if mode == "daylight" else (-0.15 if mode == "sunset" else 0.0)

    nt.links.new(sky.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Tune emissive fixture intensity by time-of-day
    emissive_strength = 9.0 if mode == "blue_hour" else (6.5 if mode == "sunset" else 4.0)
    for m in bpy.data.materials:
        if m.use_nodes and "emissive" in m.name.lower():
            bsdf = m.node_tree.nodes.get("Principled BSDF")
            if bsdf:
                _set_bsdf_input(bsdf, "Emission Strength", emissive_strength)

    # Downward-facing warm architectural ceiling AREA lights in both front & rear zones of every habitable floor
    cx, cz, sx, sz, y0 = pcore["cx"], pcore["cz"], pcore["sx"], pcore["sz"], pcore["y0"]
    area_sz = max(1.1, min(sx * 0.55, 2.2))
    area_energy = 190.0 if mode == "blue_hour" else 150.0
    for f_idx in range(1, max(1, floors) + 1):
        ceil_y = y0 + (f_idx - 1) * fh + fh - 0.28
        for z_tag, lz in (("Front", cz + sz * 0.30), ("Rear", cz - sz * 0.22)):
            ar = bpy.data.lights.new(f"RoomArea_F{f_idx}_{z_tag}", type="AREA")
            ar.shape = "SQUARE"
            ar.size = area_sz
            ar.energy = area_energy
            ar.color = (1.0, 0.93, 0.84)
            ar_o = bpy.data.objects.new(f"RoomArea_F{f_idx}_{z_tag}", ar)
            ar_o.location = _to_b(cx, ceil_y, lz)
            ar_o.rotation_euler = Euler((0.0, 0.0, 0.0), "XYZ")
            sc.collection.objects.link(ar_o)

    # Exterior soffit / wall sconce warm accent POINT lights (capped at 16)
    pt_energy = 24.0 if mode == "blue_hour" else (10.0 if mode == "sunset" else 2.5)
    for idx, (ax, ay, az) in enumerate((accent_pts or [])[:16]):
        pt = bpy.data.lights.new(f"AccentPt_{idx}", type="POINT")
        pt.energy = pt_energy
        pt.color = (1.0, 0.82, 0.56)
        pt.shadow_soft_size = 0.14
        pto = bpy.data.objects.new(f"AccentPt_{idx}", pt)
        pto.location = _to_b(ax, ay - 0.10, az + 0.12)
        sc.collection.objects.link(pto)


def _point_camera(cam_obj, loc_yup, target_yup, lens_mm: float = 34.0, shift_y: float = 0.04):
    loc = Vector(_to_b(*loc_yup))
    tgt = Vector(_to_b(*target_yup))
    cam_obj.location = loc
    cam_obj.data.lens = lens_mm
    cam_obj.data.shift_y = shift_y
    direction = tgt - loc
    cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def enable_gpu_cycles(sc, prefer_optix: bool = True) -> dict[str, Any]:
    """Enable GPU Cycles (`OPTIX` -> `CUDA` -> `CPU`) and set matching denoiser."""
    sc.render.engine = "CYCLES"
    backends = ("OPTIX", "CUDA") if prefer_optix else ("CUDA", "OPTIX")
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
    except Exception:
        sc.cycles.device = "CPU"
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
        return {"device": "CPU", "backend": "CPU", "gpu_names": []}

    for backend in backends:
        try:
            prefs.compute_device_type = backend
            prefs.get_devices()
            gpu_names: list[str] = []
            for dev in prefs.devices:
                if dev.type == backend:
                    dev.use = True
                    gpu_names.append(str(dev.name))
                else:
                    dev.use = False
            if gpu_names:
                sc.cycles.device = "GPU"
                try:
                    sc.cycles.denoiser = "OPTIX" if backend == "OPTIX" else "OPENIMAGEDENOISE"
                except Exception:
                    sc.cycles.denoiser = "OPENIMAGEDENOISE"
                return {"device": "GPU", "backend": backend, "gpu_names": gpu_names}
        except Exception:
            continue

    sc.cycles.device = "CPU"
    try:
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        pass
    return {"device": "CPU", "backend": "CPU", "gpu_names": []}


def build_blueprint_scene(spec: dict[str, Any], *, prefer_optix: bool = True) -> dict[str, Any]:
    """Build full Blender Cycles scene from `design_spec.json` and return reusable state handle."""
    bp = spec.get("blueprint_3d") or {}
    elems = bp.get("elements") or []
    palette = bp.get("palette") or {}

    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    gpu_info = enable_gpu_cycles(sc, prefer_optix=prefer_optix)
    sc.cycles.samples = 20
    sc.cycles.use_denoising = True
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.adaptive_threshold = 0.025
    sc.cycles.max_bounces = 8
    sc.cycles.diffuse_bounces = 4
    sc.cycles.glossy_bounces = 4
    sc.cycles.transmission_bounces = 6
    sc.render.resolution_x = 960
    sc.render.resolution_y = 540
    sc.render.image_settings.file_format = "PNG"
    try:
        sc.view_settings.view_transform = "AgX"
        sc.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        sc.view_settings.view_transform = "Filmic"

    col = sc.collection
    mat_cache: dict[str, Any] = {}
    for mk, hx in palette.items():
        mat_cache[mk] = _make_mat(f"Mat_{mk}", mk, hx)

    def get_mat(mk: str, custom_hex: str | None = None):
        if custom_hex:
            k = f"{mk}_{custom_hex}"
            if k not in mat_cache:
                mat_cache[k] = _make_mat(k, mk, custom_hex)
            return mat_cache[k]
        if mk not in mat_cache:
            mat_cache[mk] = _make_mat(f"Mat_{mk}", mk, "#F2EEE7")
        return mat_cache[mk]

    # Clean matte studio ground seated flush beneath yard_turf + front architectural sidewalk & road apron
    ground_mat = _make_mat("StudioGround", "stone", "#78808A")
    _add_box(col, "StudioGround", 0.0, -0.29, 0.0, 80.0, 0.30, 80.0, ground_mat, mat_kind="stone", allow_bevel=False)

    bounds_pre = bp.get("bounds") or {"min": [-5, 0, -6], "max": [5, 7, 6]}
    front_z = float((bounds_pre.get("max") or [5, 7, 6])[2])
    span_x_pre = max(8.0, float((bounds_pre.get("max") or [5])[0]) - float((bounds_pre.get("min") or [-5])[0]))
    sidewalk_mat = _make_mat("StreetSidewalk", "stone", "#AEB4BC")
    road_mat = _make_mat("StreetAsphalt", "stone", "#464C54")
    curb_mat = _make_mat("StreetCurb", "stone", "#C5C9CE")
    apron_w = max(24.0, span_x_pre + 14.0)
    _add_box(col, "StreetSidewalk", 0.0, -0.055, front_z + 1.05, apron_w, 0.11, 2.0, sidewalk_mat, mat_kind="stone", allow_bevel=False)
    _add_box(col, "StreetCurb", 0.0, -0.04, front_z + 2.10, apron_w, 0.12, 0.14, curb_mat, mat_kind="stone", allow_bevel=False)
    _add_box(col, "StreetAsphalt", 0.0, -0.08, front_z + 4.70, apron_w, 0.08, 5.1, road_mat, mat_kind="stone", allow_bevel=False)

    # Subtle architectural Fog Glow glare compositor for realistic warm window/sconce halation
    try:
        sc.use_nodes = True
        ct = sc.node_tree
        ct.nodes.clear()
        rl = ct.nodes.new("CompositorNodeRLayers")
        glare = ct.nodes.new("CompositorNodeGlare")
        glare.glare_type = "FOG_GLOW"
        glare.quality = "MEDIUM"
        glare.threshold = 1.35
        glare.size = 6
        glare.mix = -0.65
        comp = ct.nodes.new("CompositorNodeComposite")
        ct.links.new(rl.outputs["Image"], glare.inputs["Image"])
        ct.links.new(glare.outputs["Image"], comp.inputs["Image"])
    except Exception:
        sc.use_nodes = False

    accent_pts: list[tuple[float, float, float]] = []
    objects_by_tag: dict[str, Any] = {}
    for idx, el in enumerate(elems):
        mk = str(el.get("matKind") or "wall")
        mat = get_mat(mk, el.get("colorHex"))
        pos = el.get("pos") or [0.0, 0.0, 0.0]
        kind = str(el.get("kind") or "box")
        el_tag = str(el.get("id") or el.get("tag") or f"el_{idx}")
        if mk == "emissive" or el.get("partId") in ("light", "emissive"):
            accent_pts.append((float(pos[0]), float(pos[1]), float(pos[2])))
        if kind == "cylinder":
            ob = _add_cyl(
                col, f"El_{idx}", pos[0], pos[1], pos[2],
                float(el.get("rTop") or 0.2), float(el.get("rBot") or 0.2),
                float(el.get("h") or 0.5), int(el.get("radial") or 12), mat,
                rot_x=float(el.get("rotX") or 0.0), rot_z=float(el.get("rotZ") or 0.0),
                mat_kind=mk,
            )
            if ob is not None:
                objects_by_tag[el_tag] = ob
        elif kind == "curved_corner_slab":
            s = el.get("size") or [4.0, 0.24, 4.0]
            ob = _add_curved_corner_slab(
                col, f"CurveSlab_{idx}", pos[0], pos[1], pos[2],
                float(s[0]), float(s[1]), float(s[2]),
                float(el.get("cornerR") or 0.7), el.get("corners") or {}, mat, mat_kind=mk,
            )
            if ob is not None:
                objects_by_tag[el_tag] = ob
        elif kind in ("hip_roof", "gable_roof"):
            s = el.get("size") or [4.0, 1.5, 4.0]
            b_sz = el.get("baseSize") or [float(s[0]) - 0.9, float(s[2]) - 0.9]
            _add_pitched_roof(
                col, f"Roof_{idx}", pos[0], pos[1], pos[2],
                float(s[0]), float(s[2]), float(s[1]),
                is_gable=(kind == "gable_roof"),
                ridge_axis=str(el.get("ridgeAxis") or "x").lower(),
                mat=mat,
                base_sx=float(b_sz[0]),
                base_sz=float(b_sz[1]),
                overhang=float(el.get("overhang") or 0.48),
                soffit_mat=get_mat("soffit"),
                trim_mat=get_mat("frame"),
                wall_mat=get_mat("wall"),
            )
        else:
            s = el.get("size") or [1.0, 1.0, 1.0]
            bx, by, bz = float(s[0]), float(s[1]), float(s[2])
            if el.get("partId") == "slab" and mk == "slab" and bx > 0.6 and bz > 0.6 and by <= 0.25:
                # Inset structural floor slabs slightly inside flush exterior wall cladding to prevent Cycles coplanar shadow acne
                bx = max(0.05, bx - 0.008)
                bz = max(0.05, bz - 0.008)
            ob = _add_box(
                col, f"Box_{idx}", pos[0], pos[1], pos[2],
                bx, by, bz, mat,
                rot_x=float(el.get("rotX") or 0.0),
                rot_y=float(el.get("rotY") or 0.0),
                rot_z=float(el.get("rotZ") or 0.0),
                mat_kind=mk,
            )
            if ob is not None:
                objects_by_tag[el_tag] = ob

    cam_data = bpy.data.cameras.new("ArchCam")
    cam_obj = bpy.data.objects.new("ArchCam", cam_data)
    col.objects.link(cam_obj)
    sc.camera = cam_obj

    bounds = bp.get("bounds") or {"min": [-5, 0, -6], "max": [5, 7, 6]}
    bmax = bounds["max"]
    span_x = float(bmax[0]) - float(bounds["min"][0])
    span_y = max(3.5, float(bmax[1]))
    span_z = float(bmax[2]) - float(bounds["min"][2])
    cam_cfg = bp.get("camera") or {}
    hero_pos = cam_cfg.get("position") or [max(10.0, span_x * 0.8), span_y * 0.55 + 2.5, max(12.0, span_z * 1.1)]
    hero_tgt = cam_cfg.get("target") or [0.0, span_y * 0.40, 0.2]

    pcore = _resolve_primary_core(bp, elems)
    fh = float(bp.get("floorHeight") or 3.4)
    floors = int(bp.get("floors") or 1)
    cx, cz, sx, sz, y0 = pcore["cx"], pcore["cz"], pcore["sx"], pcore["sz"], pcore["y0"]
    fy1 = y0 + 0.16
    ext_cam = [hero_pos[0] * 1.18, hero_pos[1] * 1.04, hero_pos[2] * 1.18]

    if floors >= 2:
        fy2 = y0 + fh + 0.16
        shot06_pos = [cx - sx * 0.26, fy2 + 1.48, cz + sz * 0.5 - 0.45]
        shot06_tgt = [cx + sx * 0.10, fy2 + 0.72, cz + sz * 0.25]
    else:
        part_z = cz + sz * 0.12
        shot06_pos = [cx + sx * 0.24, fy1 + 1.48, part_z - 0.32]
        shot06_tgt = [cx - sx * 0.10, fy1 + 0.80, cz - sz * 0.32]

    style_id = str(
        ((spec.get("architectural_plan") or {}).get("style_id"))
        or (((spec.get("template_3d_context") or {}).get("ai_synthesis") or {}).get("style_id"))
        or "hien_dai"
    ).lower()
    hero_light_mode = "sunset" if style_id in ("indochine", "nhiet_doi", "dia_trung_hai", "nha_vuon_truyen_thong") else "daylight"
    front_face_z = cz + sz * 0.5
    hero_dist_z = max((float(bmax[2]) - front_face_z) + 5.5, span_y * 1.48, sx * 1.55, 13.5)
    hero_eye_pos = [
        round(cx + max(5.8, span_x * 0.65, span_y * 0.45), 2),
        round(min(2.6, 1.65 + span_y * 0.05), 2),
        round(front_face_z + hero_dist_z, 2),
    ]
    hero_eye_tgt = [cx, round(max(2.0, span_y * 0.42), 2), round(cz + sz * 0.14, 2)]

    shot_defs = [
        ("00_", "00_hero_photoreal.png", hero_light_mode, hero_eye_pos, hero_eye_tgt, 28.0, 0.08, 1280, 720),
        ("01_", "01_facade_standalone.png", "daylight", ext_cam, hero_tgt, 34.0, 0.04, 960, 540),
        ("02_", "02_axonometric_standalone.png", "sunset", [-hero_pos[0] * 1.20, hero_pos[1] * 1.18, hero_pos[2] * 1.14], hero_tgt, 34.0, 0.03, 960, 540),
        ("10_", "10_blue_hour_standalone.png", "blue_hour", ext_cam, hero_tgt, 34.0, 0.04, 960, 540),
        (
            "05_",
            "05_interior_rerender.png",
            "daylight",
            [cx + sx * 0.25, fy1 + 1.48, cz + sz * 0.5 - 0.45],
            [cx - sx * 0.14, fy1 + 0.72, cz + sz * 0.24],
            18.0,
            0.0,
            960,
            540,
        ),
        (
            "06_",
            "06_interior_rerender.png",
            "sunset",
            shot06_pos,
            shot06_tgt,
            18.0,
            0.0,
            960,
            540,
        ),
    ]

    return {
        "scene": sc,
        "cam_obj": cam_obj,
        "pcore": pcore,
        "floors": floors,
        "fh": fh,
        "accent_pts": accent_pts,
        "shot_defs": shot_defs,
        "mat_cache": mat_cache,
        "objects_by_tag": objects_by_tag,
        "gpu_info": gpu_info,
        "light_override": None,
        "camera_override": None,
        "current_light_mode": None,
    }


def apply_scene_delta_ops(state: dict[str, Any], delta_ops: list[dict[str, Any]] | None) -> int:
    """Apply instant in-memory scene deltas (`move_camera`, `set_lighting`, `move_asset`, `swap_material_color`)."""
    if not delta_ops:
        state["camera_override"] = None
        state["light_override"] = None
        return 0
    applied = 0
    state["camera_override"] = None
    state["light_override"] = None
    mat_cache = state.get("mat_cache") or {}
    objects_by_tag = state.get("objects_by_tag") or {}

    for op in delta_ops:
        if not isinstance(op, dict):
            continue
        kind = str(op.get("op") or "").strip().lower()
        if kind == "move_camera":
            pos = op.get("position") or op.get("pos")
            tgt = op.get("target")
            if isinstance(pos, (list, tuple)) and len(pos) >= 3 and isinstance(tgt, (list, tuple)) and len(tgt) >= 3:
                state["camera_override"] = {
                    "pos": [float(pos[0]), float(pos[1]), float(pos[2])],
                    "tgt": [float(tgt[0]), float(tgt[1]), float(tgt[2])],
                    "lens_mm": float(op.get("lens_mm") or 28.0),
                    "shift_y": float(op.get("shift_y") or 0.04),
                }
                applied += 1
        elif kind == "set_lighting":
            mode = str(op.get("mode") or "daylight").strip().lower()
            if mode in ("daylight", "sunset", "blue_hour"):
                state["light_override"] = mode
                state["current_light_mode"] = None
                applied += 1
        elif kind == "move_asset":
            name = str(op.get("name") or op.get("id") or "")
            ob = bpy.data.objects.get(name) or objects_by_tag.get(name)
            if ob is not None:
                pos = op.get("pos") or op.get("position")
                if isinstance(pos, (list, tuple)) and len(pos) >= 3:
                    ob.location = _to_b(float(pos[0]), float(pos[1]), float(pos[2]))
                if op.get("rot_z") is not None:
                    ob.rotation_euler.z = float(op["rot_z"])
                sc_val = op.get("scale")
                if isinstance(sc_val, (list, tuple)) and len(sc_val) >= 3:
                    ob.scale = (float(sc_val[0]), float(sc_val[1]), float(sc_val[2]))
                elif isinstance(sc_val, (int, float)):
                    ob.scale = (float(sc_val), float(sc_val), float(sc_val))
                applied += 1
        elif kind == "swap_material_color":
            mk = str(op.get("mat_kind") or op.get("matKind") or "")
            hx = str(op.get("color_hex") or op.get("colorHex") or "")
            if mk and hx and mk in mat_cache:
                mat = mat_cache[mk]
                bsdf = mat.node_tree.nodes.get("Principled BSDF") if mat.use_nodes else None
                if bsdf is not None:
                    rgba = _hex_rgba(hx)
                    _set_bsdf_input(bsdf, "Base Color", rgba)
                    applied += 1
    return applied


def render_blueprint_shots(
    state: dict[str, Any],
    out_dir: str,
    *,
    samples: int = 20,
    shots: list[str] | set[str] | None = None,
    mode: str = "fast_preview",
    upscale_2x: bool = False,
) -> dict[str, Any]:
    """Render requested camera shots from a built scene in `fast_preview` or `final` mode."""
    sc = state["scene"]
    cam_obj = state["cam_obj"]
    req_shots = {str(s).strip() for s in (shots or ["01_", "02_", "10_", "05_", "06_"]) if str(s).strip()}
    mode_norm = "final" if str(mode).strip().lower() == "final" else "fast_preview"

    if mode_norm == "fast_preview":
        sc.cycles.samples = max(12, min(int(samples), 16))
        sc.cycles.adaptive_threshold = 0.04
        sc.cycles.max_bounces = 6
        sc.cycles.diffuse_bounces = 3
        sc.cycles.glossy_bounces = 3
        sc.cycles.transmission_bounces = 4
    else:
        sc.cycles.samples = max(48, int(samples))
        sc.cycles.adaptive_threshold = 0.015
        sc.cycles.max_bounces = 8
        sc.cycles.diffuse_bounces = 4
        sc.cycles.glossy_bounces = 4
        sc.cycles.transmission_bounces = 6

    os.makedirs(out_dir, exist_ok=True)
    rendered: list[str] = []
    cam_ovr = state.get("camera_override")
    light_ovr = state.get("light_override")

    for prefix, fname, light_mode, cpos, ctgt, lens, sh_y, res_x, res_y in state["shot_defs"]:
        if prefix not in req_shots:
            continue
        eff_rx = max(480, int(round(res_x * 0.67))) if (mode_norm == "fast_preview" and upscale_2x) else res_x
        eff_ry = max(270, int(round(res_y * 0.67))) if (mode_norm == "fast_preview" and upscale_2x) else res_y
        sc.render.resolution_x = eff_rx
        sc.render.resolution_y = eff_ry

        eff_light = light_ovr or light_mode
        if state.get("current_light_mode") != eff_light:
            _setup_world_and_lights(
                sc, eff_light, state["pcore"], state["floors"], state["fh"], accent_pts=state["accent_pts"]
            )
            state["current_light_mode"] = eff_light

        if cam_ovr:
            _point_camera(cam_obj, cam_ovr["pos"], cam_ovr["tgt"], lens_mm=cam_ovr["lens_mm"], shift_y=cam_ovr["shift_y"])
        else:
            _point_camera(cam_obj, cpos, ctgt, lens_mm=lens, shift_y=sh_y)

        out_path = os.path.join(out_dir, fname)
        sc.render.filepath = out_path
        bpy.ops.render.render(write_still=True)
        if os.path.isfile(out_path):
            rendered.append(out_path)

    return {
        "renders": rendered,
        "gpu_info": state["gpu_info"],
        "mode": mode_norm,
        "samples": int(sc.cycles.samples),
        "upscale_2x": bool(upscale_2x),
    }


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :]
    spec_path = argv[0]
    out_dir = argv[1]
    samples = max(12, int(argv[2])) if len(argv) > 2 else 20
    shots_csv = argv[3] if len(argv) > 3 else "01_,02_,10_,05_,06_"
    mode = argv[4] if len(argv) > 4 else "fast_preview"
    req_shots = [s.strip() for s in shots_csv.split(",") if s.strip()]

    with open(spec_path, "r", encoding="utf-8") as f:
        spec = json.load(f)

    state = build_blueprint_scene(spec, prefer_optix=True)
    res = render_blueprint_shots(state, out_dir, samples=samples, shots=req_shots, mode=mode, upscale_2x=False)
    print("BP3D_VIZ_OK:" + json.dumps(res["renders"]))


if __name__ == "__main__":
    main()
