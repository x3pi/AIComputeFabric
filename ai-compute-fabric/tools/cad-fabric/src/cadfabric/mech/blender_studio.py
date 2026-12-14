"""Headless Blender 4.2 Cycles GPU + AgX Studio Renderer for mechanical CAD assemblies (`cadfabric mech render`).

Usage:
  blender -b --factory-startup --python blender_studio.py -- <stl_tar> <meta_json> <renders_dir> <blend_out> <WxH> <samples> <views_csv>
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

_KW_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "arch_libraries", "tunables", "keyword_rules.json")
_KW_GROUPS = None


def _has_kw(text: str, group: str) -> bool:
    global _KW_GROUPS
    if _KW_GROUPS is None:
        with open(_KW_PATH, encoding="utf-8") as f:
            _KW_GROUPS = (json.load(f).get("groups") or {})
    return any(k in text for k in (_KW_GROUPS.get(group) or ()))


def _hex(h):
    h = str(h or "#5E6873").lstrip("#")
    if len(h) != 6:
        h = "5E6873"
    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0, 1.0)


def _match_map(name, mapping):
    if not isinstance(mapping, dict):
        return None
    for pat, val in mapping.items():
        if fnmatch.fnmatchcase(name.lower(), str(pat).lower()):
            return val
    return None


def make_pbr_material(name, hex_c, mat_hint=""):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    up = (mat_hint or name).upper()
    metallic, roughness, transmission = 0.72, 0.36, 0.0
    if _has_kw(up, "mech.studio.glass"):
        metallic, roughness, transmission = 0.0, 0.03, 0.90
    elif _has_kw(up, "mech.studio.concrete"):
        metallic, roughness = 0.0, 0.82
    elif _has_kw(up, "mech.studio.alloy_pin"):
        metallic, roughness = 1.0, 0.16
    elif _has_kw(up, "mech.studio.bronze"):
        metallic, roughness = 0.95, 0.22
    elif _has_kw(up, "mech.studio.polymer_safety"):
        metallic, roughness = 0.05, 0.40
    elif _has_kw(up, "mech.studio.solar"):
        metallic, roughness = 0.08, 0.05

    bsdf.inputs["Base Color"].default_value = _hex(hex_c)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if "Transmission Weight" in bsdf.inputs and transmission > 0:
        bsdf.inputs["Transmission Weight"].default_value = transmission
    return mat


def clean_mesh(obj):
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.remove_doubles(threshold=0.0001)
    bpy.ops.mesh.tris_convert_to_quads(face_threshold=0.698132, shape_threshold=0.698132, uvs=True)
    bpy.ops.mesh.normals_make_consistent(inside=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    try:
        bpy.ops.object.shade_smooth_by_angle(angle=0.698132)
    except Exception:
        bpy.ops.object.shade_smooth()
    wn = obj.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
    wn.keep_sharp = True
    wn.mode = "FACE_AREA"
    wn.weight = 50
    obj.select_set(False)


def setup_cycles_agx(width, height, samples):
    sc = bpy.context.scene
    sc.unit_settings.system = "METRIC"
    sc.unit_settings.scale_length = 1.0
    sc.unit_settings.length_unit = "METERS"

    sc.render.engine = "CYCLES"
    cy = sc.cycles
    cy.device = "GPU"
    gpu_ok = False
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        for dtype in ("OPTIX", "CUDA"):
            try:
                prefs.compute_device_type = dtype
                prefs.get_devices()
                gpus = [d for d in prefs.devices if d.type == dtype]
                if gpus:
                    for d in prefs.devices:
                        d.use = (d.type == dtype)
                    print(f"Cycles GPU enabled via {dtype}: {[d.name for d in gpus]}")
                    gpu_ok = True
                    break
            except Exception:
                continue
    except Exception:
        pass
    if not gpu_ok:
        cy.device = "CPU"
        print("Cycles running on CPU fallback")

    cy.samples = int(samples)
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = 0.02
    cy.adaptive_min_samples = min(32, int(samples))
    cy.max_bounces = 8
    cy.diffuse_bounces = 4
    cy.glossy_bounces = 4
    cy.transmission_bounces = 6
    cy.use_denoising = True
    cy.denoiser = "OPENIMAGEDENOISE"
    cy.denoising_input_passes = "RGB_ALBEDO_NORMAL"

    sc.display_settings.display_device = "sRGB"
    sc.view_settings.view_transform = "AgX"
    for look_name in ("AgX - Medium High Contrast", "Medium High Contrast", "None"):
        try:
            sc.view_settings.look = look_name
            break
        except Exception:
            continue
    sc.view_settings.exposure = -0.25
    sc.view_settings.gamma = 1.0

    sc.render.resolution_x = int(width)
    sc.render.resolution_y = int(height)
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_depth = "16"
    sc.render.image_settings.color_mode = "RGB"


def compute_scene_bounds(objs):
    mins = Vector((1e18, 1e18, 1e18))
    maxs = Vector((-1e18, -1e18, -1e18))
    for o in objs.values():
        for corner in o.bound_box:
            wc = o.matrix_world @ Vector(corner)
            mins.x = min(mins.x, wc.x); mins.y = min(mins.y, wc.y); mins.z = min(mins.z, wc.z)
            maxs.x = max(maxs.x, wc.x); maxs.y = max(maxs.y, wc.y); maxs.z = max(maxs.z, wc.z)
    center = 0.5 * (mins + maxs)
    radius = max(0.05, 0.5 * (maxs - mins).length)
    return mins, maxs, center, radius


def setup_lighting_for_bounds(mins, maxs, center, radius):
    sc = bpy.context.scene
    w = sc.world or bpy.data.worlds.new("StudioWorld")
    sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.44, 0.50, 0.58, 1.0)
        bg.inputs["Strength"].default_value = 0.35

    col = bpy.data.collections.new("Studio_Lighting")
    sc.collection.children.link(col)

    # Energy scales as distance^2 (~radius^2) to keep exposure invariant from 50mm parts to 25m warehouses
    base_e = 180.0 * (radius ** 2)

    def add_area(name, offset_vec, size_mul, energy_mul, rgb):
        loc = center + offset_vec * radius
        ldata = bpy.data.lights.new(name=name, type="AREA")
        ldata.shape = "SQUARE"
        ldata.size = max(0.2, size_mul * radius)
        ldata.energy = base_e * energy_mul
        ldata.color = rgb
        lobj = bpy.data.objects.new(name, ldata)
        lobj.location = loc
        lobj.rotation_euler = (center - loc).to_track_quat("-Z", "Y").to_euler()
        col.objects.link(lobj)

    add_area("Key_5500K", Vector((2.2, -2.4, 2.0)), 1.0, 1.0, (1.0, 0.96, 0.91))
    add_area("Fill_6500K", Vector((-2.0, 1.8, 1.2)), 1.6, 0.32, (0.86, 0.93, 1.0))
    add_area("Rim_Light", Vector((-1.0, 2.6, 1.9)), 0.8, 0.65, (1.0, 0.98, 0.95))

    bpy.ops.mesh.primitive_plane_add(size=max(2.0, radius * 14.0), location=(center.x, center.y, mins.z - 0.002))
    gnd = bpy.context.active_object
    gnd.name = "Studio_Floor"
    gmat = bpy.data.materials.new("MAT_Studio_Floor")
    gmat.use_nodes = True
    bsdf = gmat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.34, 0.36, 0.40, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.88
    gnd.data.materials.append(gmat)


def add_cam(name, loc, target, lens=45.0, use_dof=False, fstop=8.0, radius=1.0):
    sc = bpy.context.scene
    cdata = bpy.data.cameras.new(name)
    cdata.lens = lens
    cdata.clip_start = max(0.002, radius * 0.002)
    cdata.clip_end = max(50.0, radius * 40.0)
    if use_dof:
        cdata.dof.use_dof = True
        cdata.dof.focus_distance = (target - loc).length
        cdata.dof.aperture_fstop = fstop
    cobj = bpy.data.objects.new(name, cdata)
    cobj.location = loc
    cobj.rotation_euler = (target - loc).to_track_quat("-Z", "Y").to_euler()
    sc.collection.objects.link(cobj)
    return cobj


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    stl_tar, meta_json, out_dir, blend_out, res_str, samples_str, views_csv = argv
    w_px, h_px = (int(x) for x in res_str.lower().split("x"))
    samples = int(samples_str)
    views = [v.strip().lower() for v in views_csv.split(",") if v.strip()]

    os.makedirs(out_dir, exist_ok=True)
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    meta = {}
    if meta_json and os.path.isfile(meta_json):
        with open(meta_json, encoding="utf-8") as f:
            meta = json.load(f) or {}

    setup_cycles_agx(w_px, h_px, samples)

    colors_map = meta.get("COLORS") or {}
    mats_map = meta.get("MATERIALS") or {}
    clay_mat = make_pbr_material("MAT_Clay_Topology", "#CFD5DC", "PLA")

    objs = {}
    with tempfile.TemporaryDirectory(prefix="cf-studio-") as tmp:
        with tarfile.open(stl_tar, "r") as tf:
            tf.extractall(tmp, filter="data")
        for root, _, files in os.walk(tmp):
            for fn in sorted(files):
                if not fn.lower().endswith(".stl"):
                    continue
                pname = os.path.splitext(fn)[0]
                bpy.ops.wm.stl_import(filepath=os.path.join(root, fn), global_scale=0.001)
                obj = bpy.context.selected_objects[0]
                obj.name = pname
                obj.data.name = pname
                clean_mesh(obj)
                hx = _match_map(pname, colors_map) or "#4A525A"
                mh = _match_map(pname, mats_map)
                hint = (mh.get("name") if isinstance(mh, dict) else mh) or pname
                obj.data.materials.clear()
                obj.data.materials.append(make_pbr_material("MAT_" + pname, hx, hint))
                objs[pname] = obj

    if not objs:
        raise RuntimeError("No STL solids loaded from " + stl_tar)

    mins, maxs, center, radius = compute_scene_bounds(objs)
    setup_lighting_for_bounds(mins, maxs, center, radius)

    dist = radius * 3.1
    cams = {
        "hero": add_cam("Cam_Hero", center + Vector((1.55, -2.05, 1.15)).normalized() * dist, center, lens=45.0, use_dof=True, fstop=11.0, radius=radius),
        "front": add_cam("Cam_Front", center + Vector((0.0, -1.0, 0.12)).normalized() * dist, center, lens=50.0, radius=radius),
        "top": add_cam("Cam_Top", center + Vector((0.0, -0.05, 1.0)).normalized() * dist, center, lens=50.0, radius=radius),
        "side": add_cam("Cam_Side", center + Vector((1.0, 0.0, 0.12)).normalized() * dist, center, lens=50.0, radius=radius),
    }

    if blend_out:
        bpy.ops.wm.save_as_mainfile(filepath=blend_out)

    sc = bpy.context.scene
    vl = sc.view_layers[0]
    for v in views:
        if v == "wireframe":
            sc.camera = cams["hero"]
            sc.render.use_freestyle = True
            vl.use_freestyle = True
            vl.material_override = clay_mat
            ls = vl.freestyle_settings.linesets.new("CAD_Wire")
            ls.select_edge_mark = False
            ls.select_silhouette = True
            ls.select_crease = True
            ls.select_border = True
            ls.linestyle.color = (0.05, 0.06, 0.08)
            ls.linestyle.thickness = 1.15
            sc.render.filepath = os.path.join(out_dir, "Render_wireframe.png")
            bpy.ops.render.render(write_still=True)
            vl.material_override = None
            sc.render.use_freestyle = False
            vl.use_freestyle = False
        elif v in cams:
            sc.camera = cams[v]
            sc.render.filepath = os.path.join(out_dir, f"Render_{v}.png")
            bpy.ops.render.render(write_still=True)

    print("STUDIO_RENDER_OK")


if __name__ == "__main__":
    main()

