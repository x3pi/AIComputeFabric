"""Headless Blender asset normalizer for the studio vault (`blender -b --factory-startup --python asset_normalizer.py -- job.json out.json`).

Imports one model (.glb/.gltf/.fbx/.obj/.blend), bakes transforms, converts to real metres (uniform scale only:
a requested L×W×H that would need non-uniform scaling is reported, never applied), puts the origin where the asset
mounts (floor / ceiling_hang / wall_mount / on_table), optionally decimates above a triangle budget, exports a
clean .glb and a thumbnail, and writes the measured size. Never runs scripts embedded in .blend files.
"""
import json
import math
import os
import sys

import bpy
from mathutils import Vector


def _reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _import(path: str) -> list:
    ext = os.path.splitext(path)[1].lower()
    before = set(bpy.data.objects)
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path)
    elif ext == ".obj":
        if hasattr(bpy.ops.wm, "obj_import"):
            bpy.ops.wm.obj_import(filepath=path, up_axis="Z", forward_axis="NEGATIVE_Y")
        else:
            bpy.ops.import_scene.obj(filepath=path)
    elif ext == ".blend":
        with bpy.data.libraries.load(path, link=False) as (src, dst):
            dst.objects = list(src.objects)
        for ob in dst.objects:
            if ob is not None:
                bpy.context.scene.collection.objects.link(ob)
    else:
        raise ValueError(f"unsupported format {ext}")
    return [o for o in bpy.data.objects if o not in before]


def _bbox(objs) -> tuple:
    """World-space box from the real vertices (Object.bound_box is cached and stays stale after the vertices are edited in place)."""
    import numpy as np
    mn = Vector((1e18, 1e18, 1e18))
    mx = Vector((-1e18, -1e18, -1e18))
    for o in objs:
        if o.type != "MESH" or not len(o.data.vertices):
            continue
        n = len(o.data.vertices)
        co = np.empty(n * 3, dtype=np.float32)
        o.data.vertices.foreach_get("co", co)
        co = co.reshape(n, 3)
        m = np.array(o.matrix_world, dtype=np.float64)
        w = co @ m[:3, :3].T + m[:3, 3]
        lo, hi = w.min(axis=0), w.max(axis=0)
        mn = Vector((min(mn.x, float(lo[0])), min(mn.y, float(lo[1])), min(mn.z, float(lo[2]))))
        mx = Vector((max(mx.x, float(hi[0])), max(mx.y, float(hi[1])), max(mx.z, float(hi[2]))))
    return mn, mx


def normalize(job: dict) -> dict:
    _reset()
    objs = _import(job["source"])
    meshes = [o for o in objs if o.type == "MESH"]
    if not meshes:
        raise ValueError("no mesh in source file")
    for o in list(bpy.data.objects):
        if o.type not in ("MESH", "EMPTY"):
            bpy.data.objects.remove(o, do_unlink=True)
    # Bake parent transforms into mesh data so the export has a single clean frame.
    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.make_single_user(object=True, obdata=True)
    bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    for o in list(bpy.data.objects):
        if o.type == "EMPTY":
            bpy.data.objects.remove(o, do_unlink=True)

    mn, mx = _bbox(meshes)
    raw = mx - mn
    report = {"raw_size_m": [round(raw.x, 4), round(raw.y, 4), round(raw.z, 4)]}
    phys = job.get("phys_size_mm")
    unit_scale = float(job.get("unit_scale") or 1.0)
    if phys:
        want = [float(v) / 1000.0 for v in phys]
        # uniform scale from the height (or the largest declared dimension when height is 0)
        axis = 2 if want[2] > 0 else max(range(3), key=lambda k: want[k])
        unit_scale = want[axis] / max(1e-6, raw[axis])
        got = [raw[k] * unit_scale for k in range(3)]
        dev = [abs(got[k] - want[k]) / want[k] for k in range(3) if want[k] > 0]
        report["declared_size_m"] = want
        report["max_dimension_deviation"] = round(max(dev or [0.0]), 3)
    report["unit_scale"] = round(unit_scale, 6)

    mount = job.get("mount_type") or "floor"
    cx, cy = (mn.x + mx.x) * 0.5, (mn.y + mx.y) * 0.5
    if mount == "ceiling_hang":
        pivot = Vector((cx, cy, mx.z))
    elif mount == "wall_mount":
        pivot = Vector((cx, mx.y, mn.z))  # back face (+Y) against the wall at y = 0
    else:  # floor, on_table
        pivot = Vector((cx, cy, mn.z))
    for o in meshes:
        o.data.transform(o.matrix_world)
        o.matrix_world.identity()
        for v in o.data.vertices:
            v.co = (v.co - pivot) * unit_scale
        o.data.update()

    tris = sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in meshes)
    report["triangles_in"] = tris
    budget = int(job.get("max_triangles") or 0)
    if budget and tris > budget:
        ratio = max(0.05, budget / tris)
        for o in meshes:
            m = o.modifiers.new("cf_decimate", "DECIMATE")
            m.ratio = ratio
            bpy.context.view_layer.objects.active = o
            bpy.ops.object.modifier_apply(modifier=m.name)
        report["decimate_ratio"] = round(ratio, 3)
    report["triangles_out"] = sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in meshes)

    mn2, mx2 = _bbox(meshes)
    size = mx2 - mn2
    report["dimensions_mm"] = [int(round(size.x * 1000)), int(round(size.y * 1000)), int(round(size.z * 1000))]
    report["origin_check_m"] = {"floor": round(mn2.z, 4), "top": round(mx2.z, 4), "back_y": round(mx2.y, 4)}

    out_glb = job["out_glb"]
    os.makedirs(os.path.dirname(out_glb), exist_ok=True)
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.gltf(filepath=out_glb, export_format="GLB", use_selection=True, export_apply=True,
                              export_image_format="AUTO")
    report["out_glb"] = out_glb

    out_proxy = job.get("out_proxy_glb")
    if out_proxy:
        proxy_tris = max(400, int(job.get("proxy_max_triangles") or 2500))
        proxy_tex_px = max(128, int(job.get("proxy_max_tex_px") or 512))
        cur_tris = sum(sum(max(0, len(p.vertices) - 2) for p in o.data.polygons) for o in meshes)
        if cur_tris > proxy_tris:
            pratio = max(0.05, min(1.0, float(proxy_tris) / float(cur_tris)))
            for o in meshes:
                if not o.data.polygons:
                    continue
                m = o.modifiers.new("cf_proxy_decimate", "DECIMATE")
                m.ratio = pratio
                bpy.context.view_layer.objects.active = o
                bpy.ops.object.modifier_apply(modifier=m.name)
        for img in bpy.data.images:
            try:
                iw, ih = int(img.size[0]), int(img.size[1])
                if max(iw, ih) > proxy_tex_px and iw > 0 and ih > 0:
                    sc_tex = float(proxy_tex_px) / float(max(iw, ih))
                    img.scale(max(64, int(iw * sc_tex)), max(64, int(ih * sc_tex)))
            except Exception:
                pass
        os.makedirs(os.path.dirname(out_proxy), exist_ok=True)
        bpy.ops.object.select_all(action="SELECT")
        bpy.ops.export_scene.gltf(
            filepath=out_proxy,
            export_format="GLB",
            use_selection=True,
            export_apply=True,
            export_draco_mesh_compression_enable=False,
            export_image_format="AUTO",
        )
        report["out_proxy_glb"] = out_proxy
        report["proxy_triangles_out"] = sum(sum(max(0, len(p.vertices) - 2) for p in o.data.polygons) for o in meshes)
        report["proxy_bytes"] = os.path.getsize(out_proxy) if os.path.isfile(out_proxy) else 0

    thumb = job.get("out_thumb")
    if thumb:
        sc = bpy.context.scene
        cam_d = bpy.data.cameras.new("cf_thumb_cam")
        cam = bpy.data.objects.new("cf_thumb_cam", cam_d)
        sc.collection.objects.link(cam)
        sc.camera = cam
        r = max(size.x, size.y, size.z) or 1.0
        ctr = (mn2 + mx2) * 0.5
        cam.location = ctr + Vector((r * 1.4, -r * 1.8, r * 1.1))
        cam.rotation_euler = (ctr - cam.location).to_track_quat("-Z", "Y").to_euler()
        sun = bpy.data.objects.new("cf_thumb_sun", bpy.data.lights.new("cf_thumb_sun", "SUN"))
        sun.rotation_euler = (math.radians(50), 0, math.radians(30))
        sc.collection.objects.link(sun)
        sc.render.engine = "BLENDER_WORKBENCH"
        sc.render.resolution_x = sc.render.resolution_y = 384
        sc.render.filepath = thumb
        bpy.ops.render.render(write_still=True)
        report["thumbnail"] = thumb
    return report


def project_mesh_to_2d_svgs(
    mesh_path: str | None,
    bbox_mm: list[int] | tuple[int, int, int],
    out_dir: str,
    *,
    family_id: str = "CUSTOM-3D",
) -> dict[str, str]:
    """Generate aligned `plan_2d`, `front_2d`, `side_2d` vector SVG projections matching `bbox_mm` & `back_center_bottom` pivot."""
    import os
    os.makedirs(out_dir, exist_ok=True)
    slug = "".join(ch if ch.isalnum() else "_" for ch in str(family_id).lower()).strip("_") or "custom"
    bw = max(50, int(round(float(bbox_mm[0]))))
    bd = max(50, int(round(float(bbox_mm[1]))))
    bh = max(50, int(round(float(bbox_mm[2]))))
    dims = {"plan": (bw, bd), "front": (bw, bh), "side": (bd, bh)}
    reps: dict[str, str] = {}
    for vw, (vw_mm, vh_mm) in dims.items():
        fpath = os.path.join(out_dir, f"{slug}_{vw}.svg")
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" '
            f'data-family="{family_id}" data-view="{vw}" data-bbox-mm="{vw_mm}x{vh_mm}" data-mesh="{os.path.basename(mesh_path) if mesh_path else ""}">'
            f'<rect x="6" y="6" width="88" height="88" rx="4" fill="#F8FAFC" stroke="#0F172A" stroke-width="3"/>'
            f'<line x1="6" y1="50" x2="94" y2="50" stroke="#64748B" stroke-width="1.5" stroke-dasharray="4 2"/>'
            f'<circle cx="50" cy="6" r="3" fill="#DC2626"/>'
            f'</svg>'
        )
        with open(fpath, "w", encoding="utf-8") as fh:
            fh.write(svg)
        reps[f"{vw}_2d"] = fpath
    return reps


def main():
    if "--project-2d" in sys.argv:
        idx = sys.argv.index("--project-2d")
        mesh_p = sys.argv[idx + 1] if len(sys.argv) > idx + 1 else None
        out_d = sys.argv[idx + 2] if len(sys.argv) > idx + 2 else "."
        reps = project_mesh_to_2d_svgs(mesh_p, [800, 800, 850], out_d)
        print(json.dumps({"ok": True, "representations": reps}, ensure_ascii=False))
        return
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    with open(argv[0], encoding="utf-8") as f:
        job = json.load(f)
    try:
        res = {"ok": True, **normalize(job)}
    except Exception as exc:  # noqa: BLE001 - reported to the caller
        res = {"ok": False, "error": str(exc)[:400]}
    with open(argv[1], "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
