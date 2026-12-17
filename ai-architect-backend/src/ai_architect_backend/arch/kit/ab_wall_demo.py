"""A/B: box-stacked openings (current blender_arch.py method) vs kit wall openings, same scene.

Run inside Blender:
  blender -b --factory-startup --python ab_wall_demo.py -- <out_dir> <variant: boxes|kit|both> [samples] [--no-render] [--style ID]

Same synthetic 3-storey 5 m townhouse facade, same materials, sun, sky and camera for both variants.
Writes <out_dir>/ab_<variant>.png and ab_<variant>.json (render seconds, objects, verts, faces, mesh QA).
"""
from __future__ import annotations

import json
import math
import os
import sys
import time

_SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

import bpy  # noqa: E402

from ai_architect_backend.arch.kit import blender_io as B, mesh_qa, wall_opening as W  # noqa: E402
from ai_architect_backend.arch.kit.rules import load_kit_rules  # noqa: E402

WALL_L, STOREY_H, WALL_T = 5.0, 3.6, 0.22
FACADE = [  # synthetic test facade (local wall frame per storey)
    [{"id": "F1-D", "kind": "door", "x0": 0.6, "x1": 4.4, "z0": 0.0, "z1": 2.85}],
    [{"id": "F2-W1", "kind": "window", "x0": 0.5, "x1": 2.9, "z0": 0.9, "z1": 2.5},
     {"id": "F2-W2", "kind": "window", "x0": 3.6, "x1": 4.3, "z0": 0.9, "z1": 2.5}],
    [{"id": "F3-W1", "kind": "window", "x0": 0.5, "x1": 2.9, "z0": 0.9, "z1": 2.5},
     {"id": "F3-W2", "kind": "window", "x0": 3.6, "x1": 4.3, "z0": 0.9, "z1": 2.5}],
]


def _mat(name, rgb, rough, metal=0.0, transmission=0.0, ior=1.45):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1.0)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Transmission Weight"].default_value = transmission
    b.inputs["IOR"].default_value = ior
    return m


def _materials():
    return {
        "wall": _mat("Plaster", (0.80, 0.78, 0.74), 0.85),
        "frame": _mat("AluCharcoal", (0.05, 0.05, 0.055), 0.35, metal=0.9),
        "glass": _mat("Glass", (0.85, 0.9, 0.92), 0.02, transmission=1.0, ior=1.52),
        "sill": _mat("StoneSill", (0.62, 0.61, 0.58), 0.55),
        "trim": _mat("Trim", (0.9, 0.89, 0.86), 0.6),
        "interior": _mat("InteriorDark", (0.12, 0.1, 0.09), 0.9),
    }


def _box(name, lo, hi, mat, col):
    """Axis-aligned box in world coords (same primitive blender_arch.add_box uses)."""
    import bmesh
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    sx, sy, sz = hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]
    bmesh.ops.scale(bm, vec=(sx, sy, sz), verts=bm.verts)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    ob.location = ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2)
    ob.data.materials.append(mat)
    col.objects.link(ob)
    return ob


def build_boxes(mats, col, z0, ops):
    """Port of blender_arch.build_scene_from_spec wall/opening boxes (segments, sill, lintel, frame bars, glass)."""
    t = WALL_T
    y0, y1 = -t / 2, t / 2
    cursor = 0.0
    for o in sorted(ops, key=lambda o: o["x0"]):
        if o["x0"] > cursor + 0.02:
            _box(f"seg_{o['id']}", (cursor, y0, z0), (o["x0"], y1, z0 + STOREY_H), mats["wall"], col)
        if o["z0"] > 0.02:
            _box(f"sill_{o['id']}", (o["x0"], y0, z0), (o["x1"], y1, z0 + o["z0"]), mats["wall"], col)
        if STOREY_H > o["z1"] + 0.02:
            _box(f"lintel_{o['id']}", (o["x0"], y0, z0 + o["z1"]), (o["x1"], y1, z0 + STOREY_H), mats["wall"], col)
        gx0, gx1, oz0, oz1 = o["x0"], o["x1"], z0 + o["z0"], z0 + o["z1"]
        _box(f"fr_top_{o['id']}", (gx0 - 0.03, -0.045, oz1 - 0.055), (gx1 + 0.03, 0.045, oz1), mats["frame"], col)
        _box(f"fr_bot_{o['id']}", (gx0 - 0.03, -0.045, oz0), (gx1 + 0.03, 0.045, oz0 + 0.045), mats["frame"], col)
        n_bays = max(1, math.ceil((gx1 - gx0) / 1.5 - 1e-6))
        for bi in range(n_bays + 1):
            mx = gx0 + (gx1 - gx0) * bi / n_bays
            mw = 0.034 if bi in (0, n_bays) else 0.026
            _box(f"fr_m{bi}_{o['id']}", (mx - mw, -0.045, oz0), (mx + mw, 0.045, oz1), mats["frame"], col)
        _box(f"glass_{o['id']}", (gx0, -0.006, oz0 + 0.04), (gx1, 0.006, oz1 - 0.05), mats["glass"], col)
        cursor = o["x1"]
    if WALL_L > cursor + 0.02:
        _box("seg_end", (cursor, y0, z0), (WALL_L, y1, z0 + STOREY_H), mats["wall"], col)


def build_kit(mats, col, z0, ops, rules):
    groups = rules["material_groups"]
    by_group = {g: mats[k] for g, k in groups.items() if not g.startswith("_") and k in mats}
    plan, rep = W.plan_wall_with_openings(WALL_L, STOREY_H, WALL_T, ops, rules)
    tf = B.wall_to_world((0.0, 0.0), (WALL_L, 0.0), z0, inward_xy=(0.0, 1.0))
    ob = B.plan_to_object(plan, f"KitWall_{z0:.1f}", by_group, collection=col, transform=tf)
    return rep, ob


def setup_scene(samples):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "OPTIX"
        prefs.get_devices()
        for d in prefs.devices:
            d.use = d.type != "CPU"
        sc.cycles.device = "GPU"
    except Exception:  # noqa: BLE001
        sc.cycles.device = "CPU"
    sc.cycles.samples = samples
    sc.cycles.use_denoising = True
    sc.render.resolution_x, sc.render.resolution_y = 1280, 720
    sc.view_settings.view_transform = "AgX"
    world = bpy.data.worlds.new("W")
    sc.world = world
    world.use_nodes = True
    nt = world.node_tree
    sky = nt.nodes.new("ShaderNodeTexSky")
    sky.sky_type = "NISHITA"
    sky.sun_elevation = math.radians(28)
    sky.sun_rotation = math.radians(215)
    nt.links.new(sky.outputs["Color"], nt.nodes["Background"].inputs["Color"])
    nt.nodes["Background"].inputs["Strength"].default_value = 0.25
    sc.view_settings.exposure = -0.6
    sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN"))
    sun.data.energy = 3.5
    sun.data.angle = math.radians(0.6)
    sun.rotation_euler = (math.radians(70), 0.0, math.radians(-60))   # low sun from the front-left: raking light shows reveal depth
    sc.collection.objects.link(sun)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
    cam.data.lens = 35
    cam.location = (-4.5, -15.0, 5.0)
    sc.collection.objects.link(cam)
    sc.camera = cam
    target = (2.5, 0.0, 5.3)
    d = (target[0] - cam.location[0], target[1] - cam.location[1], target[2] - cam.location[2])
    cam.rotation_euler = (math.atan2(math.hypot(d[0], d[1]), -d[2]), 0.0, math.atan2(d[1], d[0]) - math.pi / 2)
    return sc


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    out_dir = argv[0]
    variant = argv[1]
    samples = int(argv[2]) if len(argv) > 2 and argv[2].isdigit() else 64
    no_render = "--no-render" in argv
    style = argv[argv.index("--style") + 1] if "--style" in argv else "hien_dai"
    os.makedirs(out_dir, exist_ok=True)
    rules = load_kit_rules({"architectural_plan": {"style_id": style}})
    variants = ["boxes", "kit"] if variant == "both" else [variant]
    for v in variants:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        sc = setup_scene(samples)
        mats = _materials()
        col = bpy.data.collections.new("Facade")
        sc.collection.children.link(col)
        ground = _box("Ground", (-20, -20, -0.2), (25, 20, 0.0), mats["sill"], col)
        ground.name = "Ground"
        back = _box("InteriorBack", (0.0, 3.0, 0.0), (WALL_L, 3.2, 3 * STOREY_H), mats["interior"], col)   # dark interior behind glass
        reps = []
        t0 = time.monotonic()
        for i, ops in enumerate(FACADE):
            if v == "boxes":
                build_boxes(mats, col, i * STOREY_H, ops)
            else:
                rep, _ = build_kit(mats, col, i * STOREY_H, ops, rules)
                reps.append(rep)
        build_s = round(time.monotonic() - t0, 3)
        dg = bpy.context.evaluated_depsgraph_get()
        facade = [o for o in col.objects if o.type == "MESH" and o not in (ground, back)]
        per_obj = {o.name: mesh_qa.object_defects(o, dg, rules["mesh_qa"]) for o in facade}
        qa = mesh_qa.gate_report(per_obj, rules["mesh_qa"])
        info = {
            "variant": v, "style": style, "samples": samples, "build_s": build_s,
            "objects": len(facade),
            "verts": sum(d["verts"] for d in per_obj.values()),
            "faces": sum(d["faces"] for d in per_obj.values()),
            "mesh_qa": {k: qa[k] for k in ("ok", "errors", "warnings")},
            "kit_openings": [o for r in reps for o in r["openings"]] if reps else None,
        }
        if not no_render:
            sc.render.filepath = os.path.join(out_dir, f"ab_{v}_{style}.png")
            t1 = time.monotonic()
            bpy.ops.render.render(write_still=True)
            info["render_s"] = round(time.monotonic() - t1, 2)
            info["device"] = sc.cycles.device
        with open(os.path.join(out_dir, f"ab_{v}_{style}.json"), "w", encoding="utf-8") as f:
            json.dump(info, f, ensure_ascii=False, indent=1)
        print("AB_RESULT:" + json.dumps({k: info[k] for k in info if k != "kit_openings"}))


if __name__ == "__main__":
    main()
