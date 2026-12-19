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


def _make_mat(name: str, mat_kind: str, hex_c: str):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    rgba = _hex_rgba(hex_c)
    bsdf.inputs["Base Color"].default_value = rgba

    if mat_kind in ("glass", "railing_glass"):
        bsdf.inputs["Roughness"].default_value = 0.05
        if "Transmission Weight" in bsdf.inputs:
            bsdf.inputs["Transmission Weight"].default_value = 0.82
        elif "Alpha" in bsdf.inputs:
            bsdf.inputs["Alpha"].default_value = 0.32
        if "IOR" in bsdf.inputs:
            bsdf.inputs["IOR"].default_value = 1.52
        return mat

    if mat_kind == "water":
        bsdf.inputs["Roughness"].default_value = 0.04
        if "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = 0.9
        if "IOR" in bsdf.inputs:
            bsdf.inputs["IOR"].default_value = 1.333
        return mat

    if mat_kind == "emissive":
        if "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = rgba
            bsdf.inputs["Emission Strength"].default_value = 7.5
        bsdf.inputs["Roughness"].default_value = 0.2
        return mat

    rough_map = {
        "wall": 0.78,
        "stone": 0.68,
        "wood": 0.52,
        "soffit": 0.50,
        "roof": 0.42,
        "frame": 0.32,
        "slab": 0.65,
        "cornice": 0.56,
        "container": 0.44,
        "foliage": 0.86,
        "soil": 0.92,
        "yard": 0.85,
        "metal": 0.22,
    }
    metal_map = {
        "frame": 0.65,
        "roof": 0.22,
        "container": 0.48,
        "metal": 0.88,
    }
    bsdf.inputs["Roughness"].default_value = rough_map.get(mat_kind, 0.65)
    bsdf.inputs["Metallic"].default_value = metal_map.get(mat_kind, 0.04)
    return mat


def _to_b(x: float, y: float, z: float) -> tuple[float, float, float]:
    """Convert blueprint Three.js Y-up (+Z front) to Blender Z-up (-Y front -> camera looks from -Y toward +Y or +Y?).
    Wait: map (x, y_up, z_front) -> Blender (x, -z_front, y_up) so right-handed +X right, -Y front, +Z up."""
    return (float(x), -float(z), float(y))


def _link_obj(obj, col):
    col.objects.link(obj)


def _add_box(col, name, cx, cy, cz, sx, sy, sz, mat, rot_x=0.0, rot_y=0.0, rot_z=0.0):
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
    _link_obj(obj, col)


def _add_cyl(col, name, cx, cy, cz, rt, rb, h, radial, mat, rot_x=0.0, rot_z=0.0):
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


def _add_pitched_roof(col, name, cx, y0, cz, sx, sz, rh, is_gable, ridge_axis, mat):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    hx, hz = sx * 0.5, sz * 0.5
    bx, by_c, bz = _to_b(cx, y0, cz)
    # In Blender coords: X in [bx-hx, bx+hx], Y in [by_c-hz, by_c+hz], Z at bz .. bz+rh
    fl = bm.verts.new((bx - hx, by_c - hz, bz))
    fr = bm.verts.new((bx + hx, by_c - hz, bz))
    br = bm.verts.new((bx + hx, by_c + hz, bz))
    bl = bm.verts.new((bx - hx, by_c + hz, bz))
    bm.faces.new((fl, bl, br, fr))

    if is_gable:
        ridge_x = (ridge_axis == "x")
        if ridge_x:
            ra = bm.verts.new((bx - hx, by_c, bz + rh))
            rb = bm.verts.new((bx + hx, by_c, bz + rh))
            bm.faces.new((fl, fr, rb, ra))
            bm.faces.new((br, bl, ra, rb))
            bm.faces.new((bl, fl, ra))
            bm.faces.new((fr, br, rb))
        else:
            rf = bm.verts.new((bx, by_c - hz, bz + rh))
            rb = bm.verts.new((bx, by_c + hz, bz + rh))
            bm.faces.new((fl, rf, rb, bl))
            bm.faces.new((fr, br, rb, rf))
            bm.faces.new((fl, fr, rf))
            bm.faces.new((br, bl, rb))
    else:
        ridge_along_y = sz >= sx
        if ridge_along_y:
            hr = max(0.25, hz - hx * 0.65)
            ra = bm.verts.new((bx, by_c - hr, bz + rh))
            rb = bm.verts.new((bx, by_c + hr, bz + rh))
            bm.faces.new((fl, fr, ra))
            bm.faces.new((br, bl, rb))
            bm.faces.new((bl, fl, ra, rb))
            bm.faces.new((fr, br, rb, ra))
        else:
            hr = max(0.25, hx - hz * 0.65)
            ra = bm.verts.new((bx - hr, by_c, bz + rh))
            rb = bm.verts.new((bx + hr, by_c, bz + rh))
            bm.faces.new((fl, fr, rb, ra))
            bm.faces.new((br, bl, ra, rb))
            bm.faces.new((bl, fl, ra))
            bm.faces.new((fr, br, rb))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.data.materials.append(mat)
    _link_obj(obj, col)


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


def _setup_world_and_lights(sc, mode: str, pcore: dict[str, float], floors: int, fh: float):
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
        bg.inputs["Strength"].default_value = 0.48
        sun_data.energy = 2.4
        sun_data.color = (1.0, 0.96, 0.90)
        sun_obj.rotation_euler = Euler((math.radians(48), 0.0, math.radians(-38)), "XYZ")

    nt.links.new(sky.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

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


def _point_camera(cam_obj, loc_yup, target_yup, lens_mm: float = 28.0):
    loc = Vector(_to_b(*loc_yup))
    tgt = Vector(_to_b(*target_yup))
    cam_obj.location = loc
    cam_obj.data.lens = lens_mm
    direction = tgt - loc
    cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :]
    spec_path = argv[0]
    out_dir = argv[1]
    samples = max(12, int(argv[2])) if len(argv) > 2 else 20
    shots_csv = argv[3] if len(argv) > 3 else "01_,02_,10_,05_,06_"
    req_shots = {s.strip() for s in shots_csv.split(",") if s.strip()}

    with open(spec_path, "r", encoding="utf-8") as f:
        spec = json.load(f)
    bp = spec.get("blueprint_3d") or {}
    elems = bp.get("elements") or []
    palette = bp.get("palette") or {}

    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = samples
    sc.cycles.use_denoising = True
    sc.render.resolution_x = 960
    sc.render.resolution_y = 540
    sc.render.image_settings.file_format = "PNG"
    try:
        sc.view_settings.view_transform = "AgX"
    except Exception:
        sc.view_settings.view_transform = "Filmic"

    col = sc.collection
    mat_cache = {}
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

    # Large clean matte studio plinth surrounding yard
    ground_mat = _make_mat("StudioGround", "stone", "#7A828C")
    _add_box(col, "StudioGround", 0.0, -0.35, 0.0, 80.0, 0.30, 80.0, ground_mat)

    for idx, el in enumerate(elems):
        mk = str(el.get("matKind") or "wall")
        mat = get_mat(mk, el.get("colorHex"))
        pos = el.get("pos") or [0.0, 0.0, 0.0]
        kind = str(el.get("kind") or "box")
        if kind == "cylinder":
            _add_cyl(
                col, f"El_{idx}", pos[0], pos[1], pos[2],
                float(el.get("rTop") or 0.2), float(el.get("rBot") or 0.2),
                float(el.get("h") or 0.5), int(el.get("radial") or 12), mat,
                rot_x=float(el.get("rotX") or 0.0), rot_z=float(el.get("rotZ") or 0.0),
            )
        elif kind in ("hip_roof", "gable_roof"):
            s = el.get("size") or [4.0, 1.5, 4.0]
            _add_pitched_roof(
                col, f"Roof_{idx}", pos[0], pos[1], pos[2],
                float(s[0]), float(s[2]), float(s[1]),
                is_gable=(kind == "gable_roof"),
                ridge_axis=str(el.get("ridgeAxis") or "x").lower(),
                mat=mat,
            )
        else:
            s = el.get("size") or [1.0, 1.0, 1.0]
            _add_box(
                col, f"Box_{idx}", pos[0], pos[1], pos[2],
                float(s[0]), float(s[1]), float(s[2]), mat,
                rot_x=float(el.get("rotX") or 0.0),
                rot_y=float(el.get("rotY") or 0.0),
                rot_z=float(el.get("rotZ") or 0.0),
            )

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
    ext_cam = [hero_pos[0] * 1.08, hero_pos[1] * 1.06, hero_pos[2] * 1.08]

    if floors >= 2:
        fy2 = y0 + fh + 0.16
        shot06_pos = [cx - sx * 0.26, fy2 + 1.48, cz + sz * 0.5 - 0.45]
        shot06_tgt = [cx + sx * 0.10, fy2 + 0.72, cz + sz * 0.25]
    else:
        part_z = cz + sz * 0.12
        shot06_pos = [cx + sx * 0.24, fy1 + 1.48, part_z - 0.32]
        shot06_tgt = [cx - sx * 0.10, fy1 + 0.80, cz - sz * 0.32]

    shot_defs = [
        ("01_", "01_facade_standalone.png", "daylight", ext_cam, hero_tgt, 27.0),
        ("02_", "02_axonometric_standalone.png", "sunset", [-hero_pos[0] * 1.15, hero_pos[1] * 1.25, hero_pos[2] * 1.05], hero_tgt, 27.0),
        ("10_", "10_blue_hour_standalone.png", "blue_hour", ext_cam, hero_tgt, 27.0),
        (
            "05_",
            "05_interior_rerender.png",
            "daylight",
            [cx + sx * 0.25, fy1 + 1.48, cz + sz * 0.5 - 0.45],
            [cx - sx * 0.14, fy1 + 0.72, cz + sz * 0.24],
            18.0,
        ),
        (
            "06_",
            "06_interior_rerender.png",
            "sunset",
            shot06_pos,
            shot06_tgt,
            18.0,
        ),
    ]

    os.makedirs(out_dir, exist_ok=True)
    rendered = []
    for prefix, fname, light_mode, cpos, ctgt, lens in shot_defs:
        if prefix not in req_shots:
            continue
        _setup_world_and_lights(sc, light_mode, pcore, floors, fh)
        _point_camera(cam_obj, cpos, ctgt, lens_mm=lens)
        out_path = os.path.join(out_dir, fname)
        sc.render.filepath = out_path
        bpy.ops.render.render(write_still=True)
        if os.path.isfile(out_path):
            rendered.append(out_path)

    print("BP3D_VIZ_OK:" + json.dumps(rendered))


if __name__ == "__main__":
    main()
