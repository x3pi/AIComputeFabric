"""Runs inside Blender: blender -b --factory-startup --python blender_anim.py -- <stl_tar> <meta_json> <out_blend> <out_glb> <frames_dir> [n_frames]
Imports an exported mechanical STL assembly, assigns PBR materials, rigs LINKS/JOINTS, animates gait/joints, saves .blend/.glb, and renders HD Workbench frames."""
import json
import math
import os
import sys
import tarfile
import tempfile

import bpy
from mathutils import Quaternion, Vector


def _material(name, rgba, metallic=0.2, roughness=0.45):
    mat = bpy.data.materials.get(name)
    if mat is not None:
        return mat
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    mat.diffuse_color = rgba
    mat.metallic = metallic
    mat.roughness = roughness
    bsdf = mat.node_tree.nodes.get("Principled BSDF") if mat.node_tree else None
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Metallic"].default_value = metallic
        bsdf.inputs["Roughness"].default_value = roughness
    return mat


def _part_material(part_name):
    if part_name in ("shell_head", "shell_abdomen"):
        return _material("mat_carapace", (0.14, 0.16, 0.20, 1.0), 0.35, 0.32)
    if part_name in ("body_bottom", "body_top"):
        return _material("mat_chassis", (0.22, 0.25, 0.30, 1.0), 0.55, 0.38)
    if part_name.startswith(("coxa_", "tibia_")):
        return _material("mat_orange", (0.86, 0.38, 0.12, 1.0), 0.25, 0.35)
    if part_name.startswith("femur_"):
        return _material("mat_titanium", (0.76, 0.78, 0.82, 1.0), 0.65, 0.32)
    if part_name.startswith("foot_"):
        return _material("mat_rubber", (0.08, 0.08, 0.09, 1.0), 0.0, 0.88)
    if part_name.startswith("servo_"):
        return _material("mat_servo", (0.11, 0.12, 0.14, 1.0), 0.05, 0.45)
    if part_name.startswith("horn_"):
        return _material("mat_horn", (0.75, 0.16, 0.16, 1.0), 0.80, 0.28)
    if part_name.startswith(("bearing_", "screw_")):
        return _material("mat_steel", (0.82, 0.85, 0.89, 1.0), 0.92, 0.22)
    if part_name.startswith("pcb_") or part_name == "regulator":
        return _material("mat_pcb", (0.08, 0.42, 0.22, 1.0), 0.10, 0.40)
    if part_name == "sensor_ultrasonic":
        return _material("mat_sensor", (0.16, 0.44, 0.78, 1.0), 0.30, 0.35)
    if part_name == "battery":
        return _material("mat_battery", (0.15, 0.32, 0.68, 1.0), 0.15, 0.42)
    return _material("mat_default", (0.68, 0.72, 0.76, 1.0), 0.60, 0.35)


def _smoothstep(edge0, edge1, x):
    if edge0 == edge1:
        return 1.0 if x >= edge1 else 0.0
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def _import_stl(path, part_name):
    before = set(bpy.data.objects)
    try:
        bpy.ops.wm.stl_import(filepath=path, global_scale=0.001)
    except (AttributeError, TypeError):
        bpy.ops.import_mesh.stl(filepath=path, global_scale=0.001)
    objs = sorted(set(bpy.data.objects) - before, key=lambda o: o.name)
    if not objs:
        return None
    obj = objs[0]
    obj.name = part_name
    if obj.data:
        obj.data.name = part_name
        obj.data.materials.clear()
        obj.data.materials.append(_part_material(part_name))
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    try:
        bpy.ops.object.shade_smooth_by_angle(angle=0.52)
    except Exception:
        pass
    obj.select_set(False)
    return obj


def _build_rig(joints, links, imported):
    sc = bpy.context.scene
    root_emp = bpy.data.objects.new("link_body", None)
    root_emp.location = (0.0, 0.0, 0.0)
    root_emp.rotation_mode = "QUATERNION"
    sc.collection.objects.link(root_emp)

    link_emp = {"body": root_emp}
    joint_emp = {}
    pending = dict(joints)
    while pending:
        progressed = False
        for jname, j in list(pending.items()):
            par_name = j.get("parent") or "body"
            if par_name not in link_emp:
                continue
            emp = bpy.data.objects.new("joint_" + jname, None)
            emp.location = Vector(j["origin"]) * 0.001
            emp.rotation_mode = "QUATERNION"
            sc.collection.objects.link(emp)
            bpy.context.view_layer.update()
            par = link_emp[par_name]
            emp.parent = par
            emp.matrix_parent_inverse = par.matrix_world.inverted()
            child_name = j.get("child") or jname
            link_emp[child_name] = emp
            joint_emp[jname] = emp
            del pending[jname]
            progressed = True
        if not progressed:
            for jname, j in pending.items():
                emp = bpy.data.objects.new("joint_" + jname, None)
                emp.location = Vector(j["origin"]) * 0.001
                emp.rotation_mode = "QUATERNION"
                sc.collection.objects.link(emp)
                emp.parent = root_emp
                emp.matrix_parent_inverse = root_emp.matrix_world.inverted()
                link_emp[j.get("child") or jname] = emp
                joint_emp[jname] = emp
            break

    bpy.context.view_layer.update()
    for part_name, obj in imported.items():
        par = link_emp.get(links.get(part_name, "body"), root_emp)
        obj.parent = par
        obj.matrix_parent_inverse = par.matrix_world.inverted()
    bpy.context.view_layer.update()
    return root_emp, joint_emp


def _animate_spider(root_emp, joint_emp, joints, n_frames):
    legs = sorted({j[:-5] for j in joints if j.endswith(".coxa") and (j[:-5] + ".femur") in joints})
    key_frames = sorted(set(list(range(1, n_frames + 1, 2)) + [1, n_frames]))

    if legs:
        left = sorted([x for x in legs if joints[x + ".coxa"]["origin"][1] >= 0], key=lambda x: -joints[x + ".coxa"]["origin"][0])
        right = sorted([x for x in legs if joints[x + ".coxa"]["origin"][1] < 0], key=lambda x: -joints[x + ".coxa"]["origin"][0])
        phases = {}
        for i, x in enumerate(left):
            phases[x] = (i % 2) * 0.5
        for i, x in enumerate(right):
            phases[x] = ((i + 1) % 2) * 0.5

        leg_cfg = {}
        for x in legs:
            jc, jf = joints[x + ".coxa"], joints[x + ".femur"]
            ax_c = Vector(jc["axis"]).normalized()
            r_vec = Vector(jf["origin"]) - Vector(jc["origin"])
            fwd_sign = 1.0 if ax_c.cross(r_vec).x >= 0 else -1.0
            c_lo, c_hi = jc["range"]
            f_lo, f_hi = jf["range"]
            t_lo, _t_hi = joints[x + ".tibia"]["range"] if (x + ".tibia") in joints else (-30.0, 30.0)
            leg_cfg[x] = {
                "phase": phases[x],
                "fwd": fwd_sign,
                "coxa_amp": min(16.0, 0.8 * min(abs(c_lo), abs(c_hi))),
                "femur_lift": min(22.0, 0.85 * max(0.0, f_hi)),
                "tibia_tuck": max(-10.0, 0.5 * min(0.0, t_lo)),
            }

        cycles = 2.5
        for fr in key_frames:
            u = (fr - 1) / max(1, n_frames - 1)
            env = _smoothstep(0.0, 0.12, u) * _smoothstep(1.0, 0.88, u)
            root_emp.location = (0.0, 0.0, 0.002 * math.sin(4.0 * math.pi * cycles * u) * env)
            root_emp.rotation_quaternion = Quaternion((1.0, 0.0, 0.0), math.radians(1.2 * math.sin(2.0 * math.pi * cycles * u) * env))
            root_emp.keyframe_insert("location", frame=fr)
            root_emp.keyframe_insert("rotation_quaternion", frame=fr)

            for x, cfg in leg_cfg.items():
                phi = (cycles * u + cfg["phase"]) % 1.0
                if phi < 0.5:
                    s = phi / 0.5
                    coxa_deg = -cfg["coxa_amp"] * math.cos(math.pi * s) * cfg["fwd"]
                    femur_deg = cfg["femur_lift"] * math.sin(math.pi * s)
                    tibia_deg = cfg["tibia_tuck"] * math.sin(math.pi * s)
                else:
                    s = (phi - 0.5) / 0.5
                    coxa_deg = cfg["coxa_amp"] * (1.0 - 2.0 * s) * cfg["fwd"]
                    femur_deg = 0.0
                    tibia_deg = 0.0

                for suffix, deg in (("coxa", coxa_deg), ("femur", femur_deg), ("tibia", tibia_deg)):
                    jn = x + "." + suffix
                    emp = joint_emp.get(jn)
                    if emp is None:
                        continue
                    ax = Vector(joints[jn]["axis"]).normalized()
                    emp.rotation_quaternion = Quaternion(ax, math.radians(deg * env))
                    emp.keyframe_insert("rotation_quaternion", frame=fr)
    else:
        for fr in key_frames:
            u = (fr - 1) / max(1, n_frames - 1)
            for jn, emp in joint_emp.items():
                lo, hi = joints[jn].get("range", (-20.0, 20.0))
                deg = 0.7 * (hi if u <= 0.5 else -lo) * math.sin(2.0 * math.pi * u)
                ax = Vector(joints[jn]["axis"]).normalized()
                emp.rotation_quaternion = Quaternion(ax, math.radians(deg))
                emp.keyframe_insert("rotation_quaternion", frame=fr)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    stl_tar, meta_json, out_blend, out_glb, frames_dir = argv[:5]
    n_frames = max(12, int(argv[5])) if len(argv) > 5 else 144

    for path in (out_blend, out_glb):
        os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    os.makedirs(frames_dir, exist_ok=True)

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    sc = bpy.context.scene
    sc.render.fps = 24

    with open(meta_json, encoding="utf-8") as f:
        meta = json.load(f) or {}
    links = meta.get("LINKS") or {}
    joints = meta.get("JOINTS") or {}

    imported = {}
    with tempfile.TemporaryDirectory(prefix="cf-stl-") as tmp:
        with tarfile.open(stl_tar, "r") as tf:
            tf.extractall(tmp, filter="data")
        stl_files = []
        for root, _, files in os.walk(tmp):
            for fn in sorted(files):
                if fn.lower().endswith(".stl"):
                    stl_files.append(os.path.join(root, fn))
        for fp in stl_files:
            part_name = os.path.splitext(os.path.basename(fp))[0]
            obj = _import_stl(fp, part_name)
            if obj is not None:
                imported[part_name] = obj

    if not imported:
        raise RuntimeError("no STL meshes found in " + stl_tar)

    root_emp, joint_emp = _build_rig(joints, links, imported)
    _animate_spider(root_emp, joint_emp, joints, n_frames)

    sc.frame_start, sc.frame_end = 1, n_frames
    sc.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out_blend))
    bpy.ops.export_scene.gltf(filepath=os.path.abspath(out_glb), export_format="GLB", export_animations=True, export_yup=True)

    meshes = list(imported.values())
    lo_all = Vector((1e9, 1e9, 1e9))
    hi_all = Vector((-1e9, -1e9, -1e9))
    for fr in [int(round(1 + (n_frames - 1) * k / 8)) for k in range(9)]:
        sc.frame_set(fr)
        for o in meshes:
            for c in o.bound_box:
                p = o.matrix_world @ Vector(c)
                for ax in range(3):
                    lo_all[ax] = min(lo_all[ax], p[ax])
                    hi_all[ax] = max(hi_all[ax], p[ax])

    center = (lo_all + hi_all) / 2
    diag = (hi_all - lo_all).length or 1.0

    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=diag * 1.6, depth=0.004, location=(center.x, center.y, lo_all.z - 0.0021))
    plinth = bpy.context.active_object
    plinth.name = "studio_plinth"
    plinth.data.materials.append(_material("mat_plinth", (0.84, 0.86, 0.89, 1.0), 0.05, 0.90))

    sc.render.engine = "BLENDER_WORKBENCH"
    sc.render.resolution_x, sc.render.resolution_y = 1280, 720
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"

    sh = sc.display.shading
    sh.light = "STUDIO"
    sh.color_type = "MATERIAL"
    sh.show_cavity = True
    sh.show_object_outline = True
    for attr, val in (("cavity_type", "BOTH"), ("show_shadows", True), ("shadow_intensity", 0.35)):
        try:
            setattr(sh, attr, val)
        except Exception:
            pass
    try:
        sc.display.render_aa = "8"
    except Exception:
        pass

    sc.world = sc.world or bpy.data.worlds.new("w")
    sc.world.color = (0.93, 0.94, 0.96)

    cam = bpy.data.objects.new("anim_cam", bpy.data.cameras.new("anim_cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.type = "PERSP"
    cam.data.lens = 50.0
    cam.data.clip_start, cam.data.clip_end = 0.005, diag * 20

    for i in range(n_frames):
        u = i / max(1, n_frames - 1)
        sc.frame_set(1 + i)
        az = math.radians(-42.0 + 94.0 * u)
        el = math.radians(23.0 + 6.0 * math.sin(u * math.pi))
        d = Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el))).normalized()
        cam.location = center + d * (diag * 1.95)
        cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
        sc.render.filepath = os.path.join(frames_dir, f"frame_{i:03d}.png")
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    main()

