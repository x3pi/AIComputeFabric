"""Headless Blender 4.2 Cycles AgX Joint & Assembly Inspection Renderer (`cadfabric mech inspect-joints`).

Usage:
  blender -b --factory-startup --python blender_inspect_joints.py -- <stl_tar> <meta_json> <renders_dir> <WxH> <samples>
"""
import fnmatch
import json
import math
import os
import sys
import tarfile
import tempfile

import bpy
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import blender_studio as bs


def _make_xray_material(name, hex_c):
    mat = bpy.data.materials.new(name=name + "_xray")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = bs._hex(hex_c)
    bsdf.inputs["Metallic"].default_value = 0.05
    bsdf.inputs["Roughness"].default_value = 0.12
    if "Alpha" in bsdf.inputs:
        bsdf.inputs["Alpha"].default_value = 0.24
    return mat


def _focus_camera(cam, target_m, span_m, az_deg, el_deg):
    az, el = math.radians(az_deg), math.radians(el_deg)
    d = Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el))).normalized()
    fov = 2.0 * math.atan(0.5 * 36.0 / max(24.0, cam.data.lens))
    dist = max(0.08, (0.62 * max(span_m, 0.06)) / max(0.25, math.tan(0.5 * fov)))
    cam.location = Vector(target_m) + d * dist
    cam.rotation_euler = (Vector(target_m) - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.clip_start = 0.002
    cam.data.clip_end = max(10.0, dist * 10.0)


def _derive_views(meta, objs):
    """Build list of {name, target_mm, span_mm, az, el, xray_patterns} dicts from INSPECT_VIEWS or JOINTS."""
    explicit = meta.get("INSPECT_VIEWS")
    if isinstance(explicit, list) and explicit:
        return explicit
    views = []
    joints = meta.get("JOINTS") or {}
    if isinstance(joints, dict):
        for jn, spec in list(joints.items())[:5]:
            orig = spec.get("origin") or [0, 0, 100]
            views.append({
                "name": str(jn),
                "target_mm": list(orig),
                "span_mm": 120.0,
                "az": -42.0,
                "el": 24.0,
                "xray_patterns": [],
            })
    if not views and objs:
        # Auto fallback: cluster center
        pts = [o.matrix_world @ Vector(c) for o in objs.values() for c in o.bound_box]
        c = sum(pts, Vector()) / max(1, len(pts))
        views.append({"name": "Center", "target_mm": [c.x * 1000, c.y * 1000, c.z * 1000], "span_mm": 200.0, "az": -42.0, "el": 24.0})
    return views


def main():
    args = sys.argv[sys.argv.index("--") + 1:]
    stl_tar, meta_json, renders_dir, res_str, samples_str = args[:5]
    w_str, h_str = res_str.lower().split("x")
    width, height, samples = int(w_str), int(h_str), int(samples_str)

    meta = {}
    if meta_json and os.path.isfile(meta_json):
        meta = json.load(open(meta_json, encoding="utf-8")) or {}
    colors = meta.get("COLORS") or meta.get("colors") or {}
    materials = meta.get("MATERIALS") or meta.get("materials") or {}

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bs.setup_cycles_agx(width, height, samples)

    imported = {}
    with tempfile.TemporaryDirectory(prefix="cf-insp-") as tmp:
        with tarfile.open(stl_tar, "r") as tf:
            tf.extractall(tmp, filter="data")
        for root, _, files in os.walk(tmp):
            for fn in sorted(files):
                if not fn.lower().endswith(".stl"):
                    continue
                fp = os.path.join(root, fn)
                name = os.path.splitext(fn)[0]
                before = set(bpy.data.objects)
                try:
                    bpy.ops.wm.stl_import(filepath=fp, global_scale=0.001)
                except (AttributeError, TypeError):
                    bpy.ops.import_mesh.stl(filepath=fp, global_scale=0.001)
                new_objs = sorted(set(bpy.data.objects) - before, key=lambda o: o.name)
                if not new_objs:
                    continue
                obj = new_objs[0]
                obj.name = name
                bs.clean_mesh(obj)
                hc = bs._match_map(name, colors) or "#6E7781"
                mh = bs._match_map(name, materials)
                hint = str(mh.get("name") if isinstance(mh, dict) else (mh or name))
                mat = bs.make_pbr_material("mat_" + name, hc, mat_hint=hint)
                obj.data.materials.clear()
                obj.data.materials.append(mat)
                imported[name] = (obj, mat, _make_xray_material("mat_" + name, hc))

    all_objs = {k: v[0] for k, v in imported.items()}
    mins, maxs, center, radius = bs.compute_scene_bounds(all_objs)
    bs.setup_lighting_for_bounds(mins, maxs, center, radius)
    cam = bpy.data.objects.new("inspect_cam", bpy.data.cameras.new("inspect_cam"))
    bpy.context.scene.collection.objects.link(cam)
    bpy.context.scene.camera = cam
    cam.data.type = "PERSP"
    cam.data.lens = 65.0

    sc = bpy.context.scene
    sc.render.resolution_x, sc.render.resolution_y = width, height
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    # Higher transmission bounces for crisp semi-transparent X-ray housings
    sc.cycles.transparent_max_bounces = 12

    os.makedirs(renders_dir, exist_ok=True)
    rendered = []
    for vw in _derive_views(meta, all_objs):
        vname = "".join(ch for ch in str(vw.get("name", "Joint")) if ch.isalnum() or ch in ("_", "-"))
        t_mm = vw.get("target_mm") or [0, 0, 150]
        target_m = (float(t_mm[0]) * 0.001, float(t_mm[1]) * 0.001, float(t_mm[2]) * 0.001)
        span_m = float(vw.get("span_mm", 110.0)) * 0.001
        az = float(vw.get("az", -36.0))
        el = float(vw.get("el", 22.0))
        xray_pats = vw.get("xray_patterns") or []

        # 1. Solid close-up pass
        for name, (obj, mat_solid, _) in imported.items():
            obj.data.materials[0] = mat_solid
        _focus_camera(cam, target_m, span_m, az, el)
        out_solid = os.path.join(renders_dir, f"Joint_{vname}.png")
        sc.render.filepath = out_solid
        bpy.ops.render.render(write_still=True)
        rendered.append(out_solid)

        # 2. Optional X-ray translucent outer housing pass (exposes captive rods, thru-bores, bearings & bolts)
        if xray_pats:
            for name, (obj, mat_solid, mat_xray) in imported.items():
                is_xray = any(fnmatch.fnmatchcase(name, pat) for pat in xray_pats)
                obj.data.materials[0] = mat_xray if is_xray else mat_solid
            out_xray = os.path.join(renders_dir, f"Joint_{vname}_xray.png")
            sc.render.filepath = out_xray
            bpy.ops.render.render(write_still=True)
            rendered.append(out_xray)

    print("INSPECT_JOINTS_OK " + json.dumps(rendered))


if __name__ == "__main__":
    main()

