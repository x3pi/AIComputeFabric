"""Runs inside Blender: blender -b --factory-startup --python blender_anim.py -- <stl_tar> <meta_json> <out_blend> <out_glb> <frames_dir> [n_frames]
Imports an exported mechanical STL assembly, assigns PBR materials, rigs LINKS/JOINTS, animates gait/joints, saves .blend/.glb, and renders HD Workbench frames."""
import fnmatch
import json
import math
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile

import bpy
from mathutils import Quaternion, Vector

_TUNABLES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "arch_libraries", "tunables")
_KW_CACHE = None
_TN_CACHE = None


def _has_kw(text: str, group: str) -> bool:
    global _KW_CACHE
    if _KW_CACHE is None:
        with open(os.path.join(_TUNABLES_DIR, "keyword_rules.json"), encoding="utf-8") as f:
            _KW_CACHE = (json.load(f).get("groups") or {})
    return any(k in text for k in (_KW_CACHE.get(group) or ()))


def _tune_int(key: str, fallback: int) -> int:
    global _TN_CACHE
    if _TN_CACHE is None:
        with open(os.path.join(_TUNABLES_DIR, "tunables.json"), encoding="utf-8") as f:
            _TN_CACHE = (json.load(f).get("params") or {})
    return int((_TN_CACHE.get(key) or {}).get("value", fallback))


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


def _pretty(sc, center, diag, video, studio):
    """Cycles with three soft area lights around the product, filmic colour and denoising. CPU unless the style (or CADFABRIC_RENDER_DEVICE)
    says "gpu": the GPU is often busy with other work, and a render must not take its memory unasked."""
    sc.render.engine = "CYCLES"
    cy = sc.cycles
    want = str(video.get("device") or os.environ.get("CADFABRIC_RENDER_DEVICE") or "cpu").lower()
    cy.device = "CPU"
    if want == "gpu":
        try:
            prefs = bpy.context.preferences.addons["cycles"].preferences
            for kind in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"):
                try:
                    prefs.compute_device_type = kind
                except Exception:
                    continue
                prefs.get_devices()
                gpus = [d for d in prefs.devices if d.type == kind]
                if gpus:
                    for d in prefs.devices:
                        d.use = d.type == kind
                    cy.device = "GPU"
                    try:
                        cy.denoising_use_gpu = True                  # Blender 4.1+: denoise on the card too, not on the CPU
                    except Exception:
                        pass
                    print("cycles device", kind, [d.name for d in gpus])
                    break
        except Exception as exc:
            print("no GPU for Cycles, CPU used:", exc)
    cy.samples = int(video.get("samples") or 48)
    for attr, val in (("use_adaptive_sampling", True), ("adaptive_threshold", 0.02), ("use_denoising", True), ("denoiser", "OPENIMAGEDENOISE"),
                      ("max_bounces", 6), ("diffuse_bounces", 3), ("glossy_bounces", 3), ("transmission_bounces", 4),
                      ("transparent_max_bounces", 24), ("caustics_reflective", False), ("caustics_refractive", False)):
        try:
            setattr(cy, attr, val)
        except Exception:
            pass
    for attr, val in (("view_transform", "AgX"), ("look", "AgX - Medium High Contrast")):
        try:
            setattr(sc.view_settings, attr, val)
        except Exception:
            pass
    sc.render.film_transparent = False
    floor = bpy.data.materials.get("mat_plinth")                # a dark satin floor: shadows and soft reflections, no glare
    bsdf = floor.node_tree.nodes.get("Principled BSDF") if floor is not None and floor.node_tree else None
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = (0.05, 0.055, 0.065, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.35
    d = max(diag, 0.05)
    # key (warm, front-left high), fill (cool, front-right low), rim (behind, high): sizes and power scale with the product
    for name, az, el, dist, size, power, color in (("key", -50, 45, 2.2, 1.2, 30, (1.0, 0.95, 0.88)),
                                                   ("fill", 40, 15, 2.6, 1.6, 9, (0.86, 0.92, 1.0)),
                                                   ("rim", 160, 55, 2.4, 0.9, 30, (1.0, 1.0, 1.0))):
        a, e = math.radians(az), math.radians(el)
        loc = center + Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e))) * d * dist
        lamp = bpy.data.lights.new("studio_" + name, "AREA")
        lamp.shape, lamp.size, lamp.color = "DISK", d * size, color
        lamp.energy = power * (d * dist) ** 2
        ob = bpy.data.objects.new("studio_" + name, lamp)
        sc.collection.objects.link(ob)
        ob.location = loc
        ob.rotation_euler = (center - loc).to_track_quat("-Z", "Y").to_euler()


def _pretty_world(sc, color):
    w = sc.world
    w.use_nodes = True
    bg = w.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs[0].default_value = (color[0], color[1], color[2], 1.0)
        bg.inputs[1].default_value = 0.15


def _hex_rgba(s):
    h = str(s or "").strip().lstrip("#")
    if len(h) == 6:
        try:
            return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0, 1.0)
        except ValueError:
            pass
    return None


def _lookup_custom_material(part_name, custom_colors):
    if not isinstance(custom_colors, dict):
        return None
    spec = custom_colors.get(part_name)
    if spec is None:
        for pat, val in custom_colors.items():
            if fnmatch.fnmatchcase(part_name, str(pat)):
                spec = val
                break
    if spec is None:
        return None
    if isinstance(spec, str):
        rgba = _hex_rgba(spec)
        return _material("mat_custom_" + spec.lstrip("#")[:10], rgba, 0.45, 0.38) if rgba else None
    if isinstance(spec, dict):
        rgba = _hex_rgba(spec.get("hex") or spec.get("color"))
        if not rgba:
            return None
        met = float(spec.get("metallic", 0.45))
        rgh = float(spec.get("roughness", 0.38))
        return _material("mat_custom_%s_%d_%d" % (str(spec.get("hex") or spec.get("color")).lstrip("#")[:8], round(met * 100), round(rgh * 100)), rgba, met, rgh)
    return None


def _part_material(part_name, custom_colors=None):
    custom = _lookup_custom_material(part_name, custom_colors)
    if custom is not None:
        return custom
    low = part_name.lower()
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
    if _has_kw(low, "mech.part.concrete"):
        return _material("mat_concrete", (0.73, 0.75, 0.77, 1.0), 0.0, 0.88)
    if "col_stage" in low:
        return _material("mat_col_slate", (0.23, 0.36, 0.50, 1.0), 0.52, 0.38)
    if _has_kw(low, "mech.part.skylight"):
        return _material("mat_skylight", (0.46, 0.73, 0.91, 1.0), 0.05, 0.18)
    if _has_kw(low, "mech.part.cladding"):
        return _material("mat_cladding", (0.87, 0.89, 0.92, 1.0), 0.28, 0.42)
    if _has_kw(low, "mech.part.truss"):
        return _material("mat_galv_truss", (0.76, 0.80, 0.84, 1.0), 0.72, 0.30)
    if _has_kw(low, "mech.part.safety_flag"):
        return _material("mat_safety_orange", (0.89, 0.44, 0.14, 1.0), 0.25, 0.38)
    if _has_kw(low, "mech.part.bronze_pad"):
        return _material("mat_bronze_pad", (0.78, 0.56, 0.22, 1.0), 0.32, 0.40)
    if _has_kw(low, "mech.part.hydraulic"):
        return _material("mat_hyd_teal", (0.15, 0.30, 0.40, 1.0), 0.58, 0.32)
    if _has_kw(low, "mech.part.gunmetal_anim"):
        return _material("mat_gunmetal", (0.20, 0.23, 0.27, 1.0), 0.62, 0.36)
    if _has_kw(low, "mech.part.alloy_anim"):
        return _material("mat_alloy_steel", (0.83, 0.86, 0.90, 1.0), 0.88, 0.24)
    if "pallet_cargo" in low:
        return _material("mat_cardboard", (0.76, 0.54, 0.34, 1.0), 0.0, 0.85)
    if "forklift_body" in low:
        return _material("mat_forklift_yellow", (0.91, 0.68, 0.09, 1.0), 0.20, 0.40)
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


def _import_stl(path, part_name, custom_colors=None):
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
        obj.data.materials.append(_part_material(part_name, custom_colors=custom_colors))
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


def _compute_studio_framing(lo_xyz, hi_xyz, meta=None):
    """Compute studio plinth height, bounding center/diag, and camera parameters from world bounds (meters)."""
    meta = meta or {}
    ground_z_mm = meta.get("ground_z")
    if ground_z_mm is not None:
        gz_m = float(ground_z_mm) * 0.001
        eff_lo = (lo_xyz[0], lo_xyz[1], max(lo_xyz[2], gz_m))
        plinth_depth = 0.08
        plinth_z = gz_m - 0.041
    else:
        eff_lo = tuple(lo_xyz)
        plinth_depth = 0.004
        plinth_z = lo_xyz[2] - 0.0021
    eff_hi = (hi_xyz[0], hi_xyz[1], max(hi_xyz[2], eff_lo[2] + 1e-4))
    center = tuple(0.5 * (eff_lo[i] + eff_hi[i]) for i in range(3))
    diag = math.sqrt(sum((eff_hi[i] - eff_lo[i]) ** 2 for i in range(3))) or 1.0
    cam_cfg = meta.get("camera") or {}
    return {
        "center": center,
        "diag": diag,
        "plinth_z": plinth_z,
        "plinth_depth": plinth_depth,
        "az_start": float(cam_cfg.get("az_start", -42.0)),
        "az_span": float(cam_cfg.get("az_span", 94.0)),
        "el_deg": float(cam_cfg.get("el_deg", 23.0)),
        "el_arc": float(cam_cfg.get("el_arc", 6.0)),
        "distance_scale": float(cam_cfg.get("distance_scale", 1.95)),
        "lens": float(cam_cfg.get("lens", 50.0)),
        "world_color": tuple(float(c) for c in cam_cfg.get("world_color", (0.93, 0.94, 0.96)))[:3],
        "plinth_color": (lambda c: c + (1.0,) if len(c) == 3 else c[:4])(tuple(float(v) for v in cam_cfg.get("plinth_color", (0.84, 0.86, 0.89, 1.0)))),
    }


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


def _interp(keys, frame, width):
    """keys = [[frame, v1, v2, ...]] sorted by frame; smooth steps between keys, held before the first and after the last."""
    rows = [[float(k[0])] + [float(v) for v in k[1:]] + [0.0] * (width - len(k) + 1) for k in keys]
    if frame <= rows[0][0]:
        return rows[0][1:]
    for a, b in zip(rows, rows[1:]):
        if frame <= b[0]:
            t = _smoothstep(a[0], b[0], frame)
            return [x + (y - x) * t for x, y in zip(a[1:], b[1:])]
    return rows[-1][1:]


def _actor_fields(spec):
    """The documented fields of an actor from the usual other spellings: a cylinder by "pos" (centre) + "axis" + "height" + "radius",
    a torus by "pos"/"radius"/"tube", a visibility end by "show_to"."""
    s = dict(spec)
    if "pos" in s and "center" not in s:
        s["center"] = s["pos"]
    if s.get("type") == "cylinder" and not ("a" in s and "b" in s):
        c, h = Vector(s["center"]), float(s.get("height", s.get("length", 1.0)))
        ax = Vector(s.get("axis") or (0, 0, 1))
        ax = ax.normalized() if ax.length > 0 else Vector((0, 0, 1))
        s["a"], s["b"] = list(c - ax * h / 2), list(c + ax * h / 2)
    if "d" not in s and "radius" in s and s.get("type") == "cylinder":
        s["d"] = 2.0 * float(s["radius"])
    if s.get("type") == "torus":
        s.setdefault("major", s.get("radius"))
        s.setdefault("minor", s.get("tube"))
    if "show_to" in s and "hide_from" not in s:
        s["hide_from"] = int(s["show_to"]) + 1
    return s


def _actor(spec):
    """Extra scene object of a TIMELINE (not a part of the model). World mm in, geometry baked at the origin."""
    from mathutils import Matrix
    spec = _actor_fields(spec)
    kind = spec["type"]
    if kind == "torus":                                              # axis along Y (a wheel standing in the XZ plane)
        bpy.ops.mesh.primitive_torus_add(major_radius=spec["major"] * 0.001, minor_radius=spec["minor"] * 0.001, major_segments=96,
                                         minor_segments=24, location=Vector(spec["center"]) * 0.001, rotation=(math.pi / 2, 0.0, 0.0))
    elif kind == "cylinder":
        a, b = Vector(spec["a"]) * 0.001, Vector(spec["b"]) * 0.001
        bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=spec["d"] * 0.0005, depth=(b - a).length, location=(a + b) / 2)
        obj = bpy.context.active_object
        obj.rotation_mode = "QUATERNION"
        obj.rotation_quaternion = (b - a).to_track_quat("Z", "Y")
    elif kind == "box":
        lo, hi = Vector(spec["min"]) * 0.001, Vector(spec["max"]) * 0.001
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(lo + hi) / 2)
        bpy.context.active_object.scale = hi - lo
    else:
        raise RuntimeError("unknown actor type: " + str(kind))
    obj = bpy.context.active_object
    bpy.context.view_layer.update()
    obj.data.transform(obj.matrix_world)
    obj.matrix_world = Matrix.Identity(4)
    obj.name = str(spec["name"])
    rgba = _hex_rgba(spec.get("color")) or (0.5, 0.5, 0.5, 1.0)
    obj.data.materials.clear()
    obj.data.materials.append(_material("mat_actor_" + str(spec.get("color", "")).lstrip("#"), rgba, 0.35, 0.4))
    return obj


def _track_matrix(track, frame):
    from mathutils import Matrix
    dx, dy, dz, deg = _interp(track["keys"], frame, 4)
    pivot = Vector(track.get("pivot") or (0, 0, 0)) * 0.001
    axis = Vector(track.get("axis") or (0, 0, 1)).normalized()
    turn = Matrix.Translation(pivot) @ Matrix.Rotation(math.radians(deg), 4, axis) @ Matrix.Translation(-pivot)
    return Matrix.Translation(Vector((dx, dy, dz)) * 0.001) @ turn


def _animate_timeline(timeline, objects, n_frames):
    """meta["TIMELINE"]: scripted part motions (translation and turn about a pivot), applied in the order of the track list."""
    from mathutils import Matrix
    all_tracks = timeline.get("tracks") or []
    world_mats = {}
    for name, obj in objects.items():
        tracks = [t for t in all_tracks if any(fnmatch.fnmatchcase(name, p) for p in t["parts"])]
        base = obj.matrix_world.copy()
        if tracks:
            obj.rotation_mode = "QUATERNION"
            last = None
            mats = [None] * (n_frames + 1)
            for fr in range(1, n_frames + 1):
                m = Matrix.Identity(4)
                for t in tracks:
                    m = _track_matrix(t, fr) @ m
                w = m @ base
                mats[fr] = w
                loc, rot, _ = w.decompose()
                if last is not None:
                    rot.make_compatible(last)
                last = rot.copy()
                obj.location, obj.rotation_quaternion = loc, rot
                obj.keyframe_insert("location", frame=fr)
                obj.keyframe_insert("rotation_quaternion", frame=fr)
            world_mats[name] = mats
        else:
            world_mats[name] = [base] * (n_frames + 1)

    for spec in timeline.get("actors") or []:
        name = str(spec.get("name") or "actor")
        try:
            spec = _actor_fields(spec)
            obj = _actor(spec)
        except Exception as exc:                                     # one bad extra object must not cost the whole video
            print("actor %s skipped: %s: %s" % (name, type(exc).__name__, exc))
            continue
        attaches = spec.get("attach") or []
        if attaches:
            by_from = {int(a["from"]): a for a in attaches}
            cur = obj.matrix_world.copy()
            active = None
            rel = None
            last = None
            obj.rotation_mode = "QUATERNION"
            for fr in range(1, n_frames + 1):
                if fr in by_from and by_from[fr].get("to") in world_mats:
                    active = by_from[fr]
                    rel = world_mats[active["to"]][fr].inverted() @ cur
                if active is not None:
                    end_fr = int(active.get("to_frame") or active.get("until") or n_frames)
                    if int(active["from"]) <= fr <= end_fr:
                        cur = world_mats[active["to"]][fr] @ rel
                    if fr >= end_fr:
                        active = None
                loc, rot, _ = cur.decompose()
                if last is not None:
                    rot.make_compatible(last)
                last = rot.copy()
                obj.location, obj.rotation_quaternion = loc, rot
                obj.keyframe_insert("location", frame=fr)
                obj.keyframe_insert("rotation_quaternion", frame=fr)
        else:
            tracks = [t for t in all_tracks if any(fnmatch.fnmatchcase(name, p) for p in t["parts"])]
            if tracks:
                base = obj.matrix_world.copy()
                obj.rotation_mode = "QUATERNION"
                last = None
                for fr in range(1, n_frames + 1):
                    m = Matrix.Identity(4)
                    for t in tracks:
                        m = _track_matrix(t, fr) @ m
                    loc, rot, _ = (m @ base).decompose()
                    if last is not None:
                        rot.make_compatible(last)
                    last = rot.copy()
                    obj.location, obj.rotation_quaternion = loc, rot
                    obj.keyframe_insert("location", frame=fr)
                    obj.keyframe_insert("rotation_quaternion", frame=fr)
        if spec.get("show_from"):
            for fr, hidden in ((1, True), (int(spec["show_from"]), False)):
                obj.hide_render = obj.hide_viewport = hidden
                obj.keyframe_insert("hide_render", frame=fr)
                obj.keyframe_insert("hide_viewport", frame=fr)
        if spec.get("hide_from"):
            for fr, hidden in ((1, False), (int(spec["hide_from"]), True)):
                obj.hide_render = obj.hide_viewport = hidden
                obj.keyframe_insert("hide_render", frame=fr)
                obj.keyframe_insert("hide_viewport", frame=fr)


def _ass_color(hex_color):
    h = str(hex_color or "").lstrip("#")
    h = h if len(h) == 6 else "555a62"
    return "&H%s%s%s&" % (h[4:6], h[2:4], h[0:2])                    # ASS colours are blue-green-red


def _label_ass(title, labels, width=1280, height=720):
    """ASS overlay for ONE frame. labels = [(text, "#rrggbb", x, y)] with (x, y) the pixel the label points at.
    Boxes stand in a left and a right column, ordered like their targets, each with a leader line."""
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: %d\nPlayResY: %d\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
            "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            "Style: Box,DejaVu Sans,19,&H00FFFFFF,&H00FFFFFF,&H00202020,&H00000000,1,0,0,0,100,100,0,0,3,5,0,4,0,0,0,1\n"
            "Style: Line,DejaVu Sans,10,&H00FFFFFF,&H00FFFFFF,&H00101010,&H00000000,0,0,0,0,100,100,0,0,1,1,0,7,0,0,0,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n") % (width, height)

    def event(layer, style, text):
        return "Dialogue: %d,0:00:00.00,0:00:10.00,%s,,0,0,0,,%s" % (layer, style, text)

    def clean(text):
        return str(text).replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", "\\N")     # \N: an ASS line break

    rows = []
    titles = [t for t in ([title] if isinstance(title, str) else list(title or [])) if t]
    lines = [ln for t in titles for ln in str(t).split("\n") if ln.strip()]    # a title of several lines counts as several titles
    for k, t in enumerate(lines[:6]):                   # every title active at this frame, the first one largest, the others below it
        rows.append(event(3, "Box", "{\\an8\\pos(%d,%d)\\fs%d\\3c&H202020&}%s" % (width // 2, 14 + (0 if k == 0 else 12 + 36 * k), 26 if k == 0 else 21, clean(t))))
    columns = ([], [])
    for item in sorted(labels, key=lambda v: v[2]):
        columns[0 if item[2] < width / 2 else 1].append(item)
    for side, items in enumerate(columns):
        items.sort(key=lambda v: v[3])
        step = min(64.0, (height - 120.0) / max(1, len(items)))
        top = max(80.0, min(height - 40.0 - step * (len(items) - 1), (sum(v[3] for v in items) / max(1, len(items))) - step * (len(items) - 1) / 2))
        for k, (text, color, x, y) in enumerate(items):
            ly, text = top + step * k, clean(text)
            wide = min(width * 0.46, 11.6 * len(text) + 14)
            lx, end = (18, 18 + wide) if side == 0 else (width - 18, width - 18 - wide)
            bright = sum(int(str(color).lstrip("#")[i:i + 2] or "0", 16) * w for i, w in ((0, 0.3), (2, 0.59), (4, 0.11))) if len(str(color)) == 7 else 0
            ink = "&H101010&" if bright > 140 else "&HFFFFFF&"
            x, y = max(0.0, min(width - 1.0, x)), max(0.0, min(height - 1.0, y))
            rows.append(event(1, "Line", "{\\an7\\pos(0,0)\\1c%s\\p1}m %d %d l %d %d l %d %d l %d %d{\\p0}" % (
                _ass_color(color), end, ly - 1, x, y - 1, x, y + 2, end, ly + 2)))
            rows.append(event(2, "Line", "{\\an7\\pos(0,0)\\1c%s\\p1}m %d %d l %d %d l %d %d l %d %d{\\p0}" % (
                _ass_color(color), x - 5, y - 5, x + 5, y - 5, x + 5, y + 5, x - 5, y + 5)))
            rows.append(event(4, "Box", "{\\an%d\\pos(%d,%d)\\1c%s\\3c%s}%s" % (4 if side == 0 else 6, lx, ly, ink, _ass_color(color), text)))
    return head + "\n".join(rows) + "\n"


def _burn_overlay(frame_png, ass_text):
    """Draws the overlay into the rendered frame with ffmpeg. -> False when ffmpeg (with libass) is not usable."""
    exe = shutil.which("ffmpeg")
    if not exe:
        return False
    folder, name = os.path.split(frame_png)
    with open(os.path.join(folder, "overlay.ass"), "w", encoding="utf-8") as f:
        f.write(ass_text)
    NOWIN = {"creationflags": 0x08000000} if os.name == "nt" else {}          # this script runs inside Blender: it cannot import cadfabric
    r = subprocess.run([exe, "-y", "-loglevel", "error", "-i", name, "-vf", "ass=overlay.ass", "-frames:v", "1", "overlay.png"],
                       cwd=folder, capture_output=True, timeout=_tune_int("mech.blender_anim.overlay.timeout_s", 60), **NOWIN)
    if r.returncode:
        return False
    os.replace(os.path.join(folder, "overlay.png"), frame_png)
    return True


def _expand_holds(frames_dir, n_frames, holds, limit=9999):
    """holds = [[frame, extra]]: repeats a rendered picture so that it stays on screen; renumbers frame_0000.png ... without rendering."""
    extra = {}
    for frame, count in holds or []:
        extra[int(frame) - 1] = extra.get(int(frame) - 1, 0) + max(0, int(count))
    order = []
    for i in range(n_frames):
        order += [i] * (1 + extra.get(i, 0))
    order = order[:limit]
    if len(order) == n_frames:
        return n_frames
    for i in range(n_frames):
        os.replace(os.path.join(frames_dir, f"frame_{i:04d}.png"), os.path.join(frames_dir, f"source_{i:04d}.png"))
    for k, i in enumerate(order):
        shutil.copyfile(os.path.join(frames_dir, f"source_{i:04d}.png"), os.path.join(frames_dir, f"frame_{k:04d}.png"))
    for i in range(n_frames):
        os.remove(os.path.join(frames_dir, f"source_{i:04d}.png"))
    return len(order)


def _matches(name, patterns):
    return any(fnmatch.fnmatchcase(name, str(p)) for p in (patterns or []))


def _hex3(s, default):
    rgba = _hex_rgba(s)
    return rgba[:3] if rgba else default


EDGE = 0.8                            # how opaque a see-through part gets where its surface is seen edge-on (its outline)


def _make_xray(ob, alpha, edges=True):
    """See-through materials for one object (once). The opacity is the value node "xray_alpha" (keyframed by a TIMELINE fade); with
    `edges` the surface seen edge-on stays nearly opaque, so the shell keeps a visible outline: a + (1 - a) * EDGE * facing^2.5."""
    for i, m in enumerate(list(ob.data.materials)):
        if m is None or m.get("cf_xray"):
            continue
        t = m.copy(); t.name = m.name + "_xray"; t["cf_xray"] = 1
        c = list(t.diffuse_color); c[3] = alpha; t.diffuse_color = c
        for attr, val in (("blend_method", "BLEND"), ("show_backface", False)):
            try:
                setattr(t, attr, val)
            except Exception:
                pass
        bsdf = t.node_tree.nodes.get("Principled BSDF") if t.use_nodes and t.node_tree else None
        if bsdf is not None and "Alpha" in bsdf.inputs:
            nodes, links = t.node_tree.nodes, t.node_tree.links
            a = nodes.new("ShaderNodeValue"); a.label = "xray_alpha"; a.outputs[0].default_value = alpha
            t["cf_xray_node"] = a.name
            out = a.outputs[0]
            if edges:
                lw = nodes.new("ShaderNodeLayerWeight"); lw.inputs["Blend"].default_value = 0.35
                def op(kind, x, y):
                    n = nodes.new("ShaderNodeMath"); n.operation = kind
                    for k, v in enumerate((x, y)):
                        if isinstance(v, (int, float)):
                            n.inputs[k].default_value = v
                        else:
                            links.new(v, n.inputs[k])
                    return n.outputs[0]
                f = op("POWER", lw.outputs["Facing"], 2.5)
                out = op("ADD", out, op("MULTIPLY", op("MULTIPLY", op("SUBTRACT", 1.0, out), f), EDGE))
                n = out.node; n.use_clamp = True
            links.new(out, bsdf.inputs["Alpha"])
        ob.data.materials[i] = t


def _animate_look(timeline, imported, extra, video):
    """TIMELINE "fade": [{"parts": [globs], "keys": [[frame, alpha]]}] (1 = solid, e.g. solid first, see-through later) and
    "cut": [[frame, amount]] (0 = the section plane is not cutting yet, 1 = cut at the style's plane): the look changes with time."""
    edges = bool(video.get("xray_edges", True))
    for fade in timeline.get("fade") or []:
        keys = sorted([float(k[0]), min(1.0, max(0.0, float(k[1])))] for k in fade.get("keys") or [])
        if not keys:
            continue
        for name, o in imported.items():
            if not _matches(name, fade.get("parts")):
                continue
            for ob in [o] + extra.get(name, []):
                _make_xray(ob, keys[0][1], edges)
                for m in ob.data.materials:
                    node = m.node_tree.nodes.get(m.get("cf_xray_node", "")) if m is not None and m.node_tree else None
                    for fr, a in keys:
                        if node is not None:
                            node.outputs[0].default_value = a
                            node.outputs[0].keyframe_insert("default_value", frame=fr)
                        c = list(m.diffuse_color); c[3] = a; m.diffuse_color = c
                        m.keyframe_insert("diffuse_color", frame=fr)
    cutter = bpy.data.objects.get("section_cutter")
    sec = video.get("section")
    if cutter is not None and sec and timeline.get("cut"):
        ax = "xyz".index(sec["axis"])
        base = cutter.location[ax]
        away = -1.0 if sec.get("keep", "+") == "+" else 1.0            # the cutter backs off the way it came: nothing cut at 0
        travel = float(cutter.get("travel") or cutter.dimensions[ax])    # the model's length across the plane
        for fr, amount in sorted([float(k[0]), min(1.0, max(0.0, float(k[1])))] for k in timeline["cut"]):
            cutter.location[ax] = base + away * (1.0 - amount) * travel
            cutter.keyframe_insert("location", index=ax, frame=fr)


def _apply_video(video, swap, imported, n_frames, custom_colors):
    """meta["VIDEO"] (mech/video.py) and meta["SWAP"] (the model rebuilt at each step of its motion): hidden, see-through and cut parts;
    a part that moves is shown as its mesh of the current step. -> ({label: [step objects]}, [objects the camera frames])."""
    hide, extra = video.get("hide") or [], {}
    for name, o in imported.items():
        if _matches(name, hide):
            o.hide_render = o.hide_viewport = True
    if swap:
        steps, cycles = max(1, int(swap.get("steps") or 1)), max(1, int(swap.get("cycles") or 1))
        step_of = [None] + [int((f - 1) * steps * cycles / n_frames) % steps for f in range(1, n_frames + 1)]
        if swap.get("keys"):                                  # TIMELINE morph: the step whose value is the frame's value (same easing as tracks)
            a, b = float(swap["from"]), float(swap["to"])
            step_of = [None] + [int(round((_interp(swap["keys"], f, 1)[0] - a) / (b - a) * steps)) % steps for f in range(1, n_frames + 1)]
        mats = swap.get("mats") or {}
        for name, paths in (swap.get("files") or {}).items():
            base = imported.get(name)
            if base is None or _matches(name, hide):
                continue
            base.hide_render = base.hide_viewport = True
            if name in mats and paths:                        # it only moves: its step-0 mesh carried by a matrix per step
                from mathutils import Matrix
                o = _import_stl(paths[0], "%s@moving" % name, custom_colors=custom_colors)
                if o is None:
                    continue
                if base.data and base.data.materials:
                    o.data.materials.clear(); o.data.materials.append(base.data.materials[0])
                o.rotation_mode = "QUATERNION"
                last = None
                for f in range(1, n_frames + 1):
                    m = Matrix(mats[name][step_of[f]])
                    m.translation = m.translation * 0.001
                    loc, rot, _ = m.decompose()
                    if last is not None:
                        rot.make_compatible(last)
                    last = rot.copy()
                    o.location, o.rotation_quaternion = loc, rot
                    o.keyframe_insert("location", frame=f); o.keyframe_insert("rotation_quaternion", frame=f)
                for fc in (o.animation_data.action.fcurves if o.animation_data and o.animation_data.action else []):
                    for kp in fc.keyframe_points:
                        kp.interpolation = "CONSTANT"
                extra[name] = [o]
                continue
            objs = []
            for k, path in enumerate(dict.fromkeys(paths)):        # each mesh once, shown at every step that uses it
                o = _import_stl(path, "%s@%03d" % (name, k), custom_colors=custom_colors)
                if o is None:
                    continue
                if base.data and base.data.materials:
                    o.data.materials.clear(); o.data.materials.append(base.data.materials[0])
                shown = {f for f in range(1, n_frames + 1) if paths[step_of[f] % len(paths)] == path}
                prev = None
                for f in range(0, n_frames + 1):
                    vis = f in shown
                    if vis != prev:
                        o.hide_render = o.hide_viewport = not vis
                        o.keyframe_insert("hide_render", frame=f); o.keyframe_insert("hide_viewport", frame=f)
                        prev = vis
                objs.append(o)
            extra[name] = objs
    alpha = float(video.get("xray_alpha", 0.25))
    edges = bool(video.get("xray_edges", True))
    for name, o in imported.items():
        if _matches(name, video.get("xray")):
            for ob in [o] + extra.get(name, []):
                _make_xray(ob, alpha, edges)
    sec = video.get("section")
    if sec:
        lo, hi = Vector((1e9, 1e9, 1e9)), Vector((-1e9, -1e9, -1e9))
        for o in imported.values():
            for c in o.bound_box:
                p = o.matrix_world @ Vector(c)
                for ax in range(3):
                    lo[ax], hi[ax] = min(lo[ax], p[ax]), max(hi[ax], p[ax])
        size = max((hi - lo).length, 0.01) * 3
        ax = "xyz".index(sec["axis"])
        at = float(sec.get("at", 0.0)) * 0.001
        loc = list((lo + hi) / 2)
        loc[ax] = at - size / 2 if sec.get("keep", "+") == "+" else at + size / 2      # the cutter fills the side that is removed
        bpy.ops.mesh.primitive_cube_add(size=size, location=loc)
        cutter = bpy.context.active_object
        cutter.name = "section_cutter"
        cutter["travel"] = (hi - lo)[ax] * 1.02                       # how far it backs off to cut nothing (TIMELINE "cut")
        cutter.hide_render = True
        cutter.display_type = "WIRE"
        for name, o in imported.items():
            if not sec.get("parts") or _matches(name, sec["parts"]):
                for ob in [o] + extra.get(name, []):
                    mod = ob.modifiers.new("section", "BOOLEAN")
                    mod.operation, mod.object = "DIFFERENCE", cutter
                    try:
                        mod.solver = "FAST"
                    except Exception:
                        pass
    focus = [o for n, o in imported.items() if _matches(n, video.get("focus"))]
    return extra, focus


_T0 = [None]


def _tick(what):
    """Time of each set-up step, printed for the log (the renderer's output is kept when it fails)."""
    import time
    now = time.monotonic()
    if _T0[0] is not None:
        print("TIME %-28s %.1f s" % (what, now - _T0[0]), flush=True)
    _T0[0] = now


def main():
    _tick("start")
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
    links = meta.get("LINKS") or meta.get("links") or {}
    raw_joints = meta.get("JOINTS") or meta.get("joints") or {}
    if isinstance(raw_joints, list):
        raw_joints = {str(j.get("name") or f"j_{idx}"): j for idx, j in enumerate(raw_joints) if isinstance(j, dict)}
    joints = {
        jn: j for jn, j in (raw_joints or {}).items()
        if isinstance(j, dict) and j.get("animate", True) and j.get("range") and j.get("origin") and j.get("axis")
    }
    custom_colors = meta.get("COLORS") or meta.get("colors") or {}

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
            obj = _import_stl(fp, part_name, custom_colors=custom_colors)
            if obj is not None:
                imported[part_name] = obj

    if not imported:
        raise RuntimeError("no STL meshes found in " + stl_tar)

    _tick("import parts")
    video = meta.get("VIDEO") or {}
    if video.get("colors"):
        custom_colors = dict(custom_colors or {}, **video["colors"])
        for name, o in imported.items():
            if _matches(name, list(video["colors"])):
                o.data.materials.clear(); o.data.materials.append(_part_material(name, custom_colors=custom_colors))
    timeline = dict(meta.get("TIMELINE") or {})
    if video.get("labels"):
        timeline["labels"] = list(timeline.get("labels") or []) + [{"part": n, "text": n, "from": 1, "to": 99999}
                                                                   for n in imported if _matches(n, video["labels"])]
    extra, focus = _apply_video(video, meta.get("SWAP"), imported, n_frames, custom_colors)
    _tick("video style + moving meshes")
    if timeline.get("tracks") or timeline.get("actors"):
        n_frames = max(12, min(9999, int(timeline.get("frames") or n_frames)))      # ffmpeg reads frame_%04d
        _animate_timeline(timeline, imported, n_frames)
        _animate_look(timeline, imported, extra, video)
    elif not meta.get("SWAP"):                                       # the model rebuilt at each step already moves
        root_emp, joint_emp = _build_rig(joints, links, imported)
        _animate_spider(root_emp, joint_emp, joints, n_frames)

    sc.frame_start, sc.frame_end = 1, n_frames
    sc.frame_set(1)
    _tick("animation")
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out_blend))
    _tick("save .blend")
    bpy.ops.export_scene.gltf(filepath=os.path.abspath(out_glb), export_format="GLB", export_animations=True, export_yup=True)
    _tick("export .glb")

    meshes = focus or [o for o in imported.values() if not o.hide_render] + [x for objs in extra.values() for x in objs]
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

    _tick("framing")
    studio = _compute_studio_framing((lo_all.x, lo_all.y, lo_all.z), (hi_all.x, hi_all.y, hi_all.z), meta)
    center = Vector(studio["center"])
    diag = studio["diag"]

    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=diag * 1.6, depth=studio["plinth_depth"], location=(center.x, center.y, studio["plinth_z"]))
    plinth = bpy.context.active_object
    plinth.name = "studio_plinth"
    plinth.data.materials.append(_material("mat_plinth", studio["plinth_color"], 0.05, 0.90))

    if video.get("render") == "pretty":
        _pretty(sc, center, diag, video, studio)
    else:
        sc.render.engine = "BLENDER_WORKBENCH"
    res = video.get("resolution") or [1280, 720]
    sc.render.resolution_x, sc.render.resolution_y = int(res[0]), int(res[1])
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
        sc.display.render_aa = "5" if timeline else "8"
    except Exception:
        pass

    sc.world = sc.world or bpy.data.worlds.new("w")
    sc.world.color = _hex3(video.get("background"), studio["world_color"])
    if video.get("render") == "pretty":
        _pretty_world(sc, _hex3(video.get("background"), studio["world_color"]))
    if video.get("xray"):
        try:
            sc.display.shading.show_xray = False                    # per-material alpha, not the whole scene
        except Exception:
            pass

    cam = bpy.data.objects.new("anim_cam", bpy.data.cameras.new("anim_cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.type = "PERSP"
    cam.data.lens = studio["lens"]
    cam.data.clip_start, cam.data.clip_end = 0.005, diag * 20

    shots = timeline.get("camera") or []
    vfov = 2 * math.atan(18.0 * sc.render.resolution_y / sc.render.resolution_x / cam.data.lens)     # 36 mm sensor across
    height, across = hi_all.z - lo_all.z, max(hi_all.x - lo_all.x, hi_all.y - lo_all.y)
    fit = 1.12 * (height / 2) / math.tan(vfov / 2) + across / 2         # a tall product fits the frame top to bottom
    only = {int(x) for x in os.environ.get("CADFABRIC_ANIM_PREVIEW", "").split(",") if x.strip()}     # render just these frames
    cache = "" if only else os.environ.get("CADFABRIC_FRAME_CACHE", "")      # finished frames kept here at once (engine.animate)
    for i in range(n_frames):
        if only and (1 + i) not in only:
            continue
        if cache and os.path.isfile(os.path.join(cache, f"done_{i:04d}.png")):     # rendered before a stop: taken, not rendered again
            shutil.copyfile(os.path.join(cache, f"done_{i:04d}.png"), os.path.join(frames_dir, f"frame_{i:04d}.png"))
            continue
        u = i / max(1, n_frames - 1)
        sc.frame_set(1 + i)
        if shots:
            az, el, dist, tx, ty, tz = _interp(shots, 1 + i, 6)
            az, el, target, dist = math.radians(az), math.radians(el), Vector((tx, ty, tz)) * 0.001, dist * 0.001
        else:
            vc = video.get("camera") or {}
            if vc.get("orbit", True):
                az = math.radians(vc.get("az", studio["az_start"]) + studio["az_span"] * u)
                el = math.radians(vc.get("el", studio["el_deg"]) + studio["el_arc"] * math.sin(u * math.pi))
            else:
                az = math.radians(vc.get("az", studio["az_start"] + studio["az_span"] / 2))
                el = math.radians(vc.get("el", studio["el_deg"]))
            target, dist = center, max(diag * studio["distance_scale"], fit) * float(vc.get("distance", 1.0))
        d = Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el))).normalized()
        cam.location = target + d * dist
        cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
        sc.render.filepath = os.path.join(frames_dir, f"frame_{i:04d}.png")
        bpy.ops.render.render(write_still=True)
        title = [t["text"] for t in timeline.get("titles") or [] if t["from"] <= 1 + i <= t["to"]]
        active = [v for v in timeline.get("labels") or [] if v["from"] <= 1 + i <= v["to"] and v.get("part") in imported]
        if title or active:
            from bpy_extras.object_utils import world_to_camera_view
            bpy.context.view_layer.update()
            pointed = []
            for v in active:
                o = imported[v["part"]]
                local = sum((Vector(c) for c in o.bound_box), Vector()) / 8
                p = world_to_camera_view(sc, cam, o.matrix_world @ local)
                if p.z > 0 and -0.05 <= p.x <= 1.05 and -0.05 <= p.y <= 1.05:
                    color = v.get("color") or next((c for pat, c in custom_colors.items() if fnmatch.fnmatchcase(v["part"], pat)), "")
                    pointed.append((v["text"], color or "#555a62", p.x * sc.render.resolution_x, (1 - p.y) * sc.render.resolution_y))
            if not _burn_overlay(sc.render.filepath, _label_ass(title, pointed, sc.render.resolution_x, sc.render.resolution_y)):
                print("labels skipped: ffmpeg with the ass filter is not available")
        if cache:
            os.makedirs(cache, exist_ok=True)
            shutil.copyfile(sc.render.filepath, os.path.join(cache, f"done_{i:04d}.tmp"))
            os.replace(os.path.join(cache, f"done_{i:04d}.tmp"), os.path.join(cache, f"done_{i:04d}.png"))
    if not only:
        _expand_holds(frames_dir, n_frames, timeline.get("holds"))


if __name__ == "__main__":
    main()

