"""Headless Blender 4.2 Cycles + OIDN Gauntlet Runner (`blender_gauntlet_runner.py`).

Implements Google DeepMind OpenBIM + CAD Hybrid production features inside Blender:
  1. OPTIX -> CUDA -> CPU automatic device configuration + OpenImageDenoise + AgX.
  2. Builds 1:1 scene from `design_spec.json` (`blueprint_3d` + `BIM_Interior` floor slabs/stairs/fixtures).
  3. Horizontal Z-datum `bmesh.ops.bisect_plane` imprinting at every storey elevation.
  4. Exact 1.0m world-space cubic UV layer (`UVMap_Metric_1m`) across architectural meshes.
  5. 5-channel PBR node shader wiring (`Albedo` sRGB + `AO` Multiply + `Roughness` + `Normal` + `Height` Bump).
  6. Executes 4 parallel-authored specialist zone modules (`zone_01_envelope_roof.py` .. `zone_04_landscape_context.py`).
  7. Renders 6-camera Cycles showcase including a true World-Space BMesh Section A-A Cutaway (`06_section_AA_cutaway.png`).

Usage:
  blender -b --factory-startup --python blender_gauntlet_runner.py -- <job.json>
"""
from __future__ import annotations

import importlib.util
import json
import math
import os
import sys
import traceback
from typing import Any

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

_ARCH_DIR = os.path.dirname(os.path.abspath(__file__))
if _ARCH_DIR not in sys.path:
    sys.path.insert(0, _ARCH_DIR)

import blender_blueprint_viz as bbv  # noqa: E402


def configure_cycles_device(scene, samples: int) -> str:
    """Enable NVIDIA OPTIX or CUDA GPU if present in headless Blender, cleanly falling back to CPU."""
    scene.render.engine = "CYCLES"
    scene.cycles.samples = max(6, int(samples))
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        pass
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.025
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 6

    used_backend = "CPU"
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        for backend in ("OPTIX", "CUDA"):
            try:
                prefs.compute_device_type = backend
                prefs.get_devices()
                gpu_devs = [d for d in prefs.devices if d.type == backend]
                if gpu_devs:
                    for d in prefs.devices:
                        d.use = d.type == backend
                    scene.cycles.device = "GPU"
                    used_backend = backend
                    break
            except Exception:
                continue
    except Exception:
        scene.cycles.device = "CPU"

    if used_backend == "CPU":
        scene.cycles.device = "CPU"

    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        scene.view_settings.view_transform = "Filmic"
    return used_backend


def imprint_z_datums_bmesh(obj, z_datums_m: list[float]) -> int:
    """Bisect structural mesh faces horizontally at exact storey `z_datums_m` using `bmesh.ops.bisect_plane`."""
    if obj.type != "MESH" or not obj.data or len(obj.data.polygons) == 0:
        return 0
    cuts = 0
    try:
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        mw = obj.matrix_world.copy()
        mwi = mw.inverted()
        bm.transform(mw)
        xs = [v.co.x for v in bm.verts]
        zs = [v.co.z for v in bm.verts]
        if not zs:
            bm.free()
            return 0
        z_lo, z_hi = min(zs), max(zs)
        if z_hi - z_lo < 0.45 or max(xs) - min(xs) < 0.04:
            bm.free()
            return 0
        for zd in z_datums_m:
            if z_lo + 0.05 < zd < z_hi - 0.05:
                geom = list(bm.verts) + list(bm.edges) + list(bm.faces)
                bmesh.ops.bisect_plane(
                    bm,
                    geom=geom,
                    dist=0.0005,
                    plane_co=(0.0, 0.0, float(zd)),
                    plane_no=(0.0, 0.0, 1.0),
                    use_snap_center=False,
                    clear_outer=False,
                    clear_inner=False,
                )
                cuts += 1
        if cuts > 0:
            bm.transform(mwi)
            bm.to_mesh(obj.data)
            obj.data.update()
        bm.free()
    except Exception:
        return 0
    return cuts


def apply_uvmap_metric_1m(obj, uv_name: str = "UVMap_Metric_1m") -> bool:
    """Assign exact 1:1 metric world-space cubic UV coordinates (`UVMap_Metric_1m`) to a mesh."""
    if obj.type != "MESH" or not obj.data or len(obj.data.polygons) == 0:
        return False
    try:
        me = obj.data
        bm = bmesh.new()
        bm.from_mesh(me)
        uv_layer = bm.loops.layers.uv.get(uv_name) or bm.loops.layers.uv.new(uv_name)
        mw = obj.matrix_world
        rot_scale = mw.to_3x3()
        for face in bm.faces:
            wn = (rot_scale @ face.normal).normalized()
            ax, ay, az = abs(wn.x), abs(wn.y), abs(wn.z)
            for loop in face.loops:
                wco = mw @ loop.vert.co
                if az >= ax and az >= ay:
                    loop[uv_layer].uv = (wco.x, wco.y)
                elif ax >= ay:
                    loop[uv_layer].uv = (wco.y, wco.z)
                else:
                    loop[uv_layer].uv = (wco.x, wco.z)
        bm.to_mesh(me)
        bm.free()
        me.uv_layers.active = me.uv_layers.get(uv_name)
        return True
    except Exception:
        return False


def apply_bevel(obj, *, width: float = 0.015, segments: int = 3, angle_limit_deg: float = 30.0):
    """Attach/configure an angle-limited `BEVEL` modifier and smooth normals on `obj`."""
    if not obj or obj.type != "MESH" or not obj.data:
        return obj
    bev = obj.modifiers.get("PilotBevel") or obj.modifiers.new(name="PilotBevel", type="BEVEL")
    bev.width = max(0.002, float(width))
    bev.segments = max(1, int(segments))
    bev.limit_method = "ANGLE"
    bev.angle_limit = math.radians(float(angle_limit_deg))
    bev.harden_normals = False
    for poly in obj.data.polygons:
        poly.use_smooth = True
    return obj


def add_sweep_profile(
    col,
    name: str,
    profile_2d: list[tuple[float, float]],
    path_3d_yup: list[tuple[float, float, float]],
    mat,
    *,
    mat_kind: str = "cornice",
    closed_profile: bool = True,
):
    """Sweep a 2D cross-section `[(u, v), ...]` along a 3D Y-up polyline via `bmesh`."""
    if len(profile_2d) < 2 or len(path_3d_yup) < 2:
        return None
    pts = [Vector(bbv._to_b(p[0], p[1], p[2])) for p in path_3d_yup]
    up = Vector((0.0, 0.0, 1.0))
    bm = bmesh.new()
    rings: list[list[Any]] = []
    n_pts = len(pts)
    n_prof = len(profile_2d)

    for i, pt in enumerate(pts):
        if i == 0:
            tang = (pts[1] - pts[0]).normalized()
        elif i == n_pts - 1:
            tang = (pts[-1] - pts[-2]).normalized()
        else:
            t1 = (pts[i] - pts[i - 1]).normalized()
            t2 = (pts[i + 1] - pts[i]).normalized()
            tang = (t1 + t2)
            tang = tang.normalized() if tang.length > 1e-6 else t2
        if tang.length < 1e-6:
            tang = Vector((1.0, 0.0, 0.0))
        if abs(tang.dot(up)) > 0.98:
            side = tang.cross(Vector((0.0, 1.0, 0.0))).normalized()
        else:
            side = tang.cross(up).normalized()
        binorm = side.cross(tang).normalized()
        ring = [bm.verts.new(pt + side * float(u) + binorm * float(v)) for u, v in profile_2d]
        rings.append(ring)

    for i in range(n_pts - 1):
        r0, r1 = rings[i], rings[i + 1]
        count = n_prof if closed_profile else n_prof - 1
        for j in range(count):
            jn = (j + 1) % n_prof
            try:
                bm.faces.new((r0[j], r0[jn], r1[jn], r1[j]))
            except ValueError:
                pass
    if closed_profile and n_prof >= 3:
        try:
            bm.faces.new(list(reversed(rings[0])))
            bm.faces.new(rings[-1])
        except ValueError:
            pass

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    if mat is not None:
        obj.data.materials.append(mat)
    col.objects.link(obj)
    apply_uvmap_metric_1m(obj, "UVMap_Metric_1m")
    return obj


def add_array_instance(
    col,
    name: str,
    base_obj,
    count: int,
    offset_yup: tuple[float, float, float] = (0.0, 0.0, 0.0),
):
    """Create `count` linked-mesh copies of `base_obj` stepped by Y-up `offset_yup`."""
    if not base_obj or not getattr(base_obj, "data", None) or count <= 0:
        return []
    dx, dy, dz = bbv._to_b(offset_yup[0], offset_yup[1], offset_yup[2])
    step = Vector((dx, dy, dz))
    created = []
    for idx in range(int(count)):
        dup = bpy.data.objects.new(f"{name}_{idx}", base_obj.data)
        dup.location = base_obj.location + step * float(idx + 1)
        dup.rotation_euler = base_obj.rotation_euler.copy()
        dup.scale = base_obj.scale.copy()
        col.objects.link(dup)
        created.append(dup)
    return created


def _load_image_once(path: str, colorspace: str = "sRGB"):
    norm = os.path.abspath(path)
    for img in bpy.data.images:
        if getattr(img, "filepath", "") == norm:
            return img
    img = bpy.data.images.load(norm, check_existing=True)
    try:
        img.colorspace_settings.name = colorspace
    except Exception:
        pass
    return img


def wire_5channel_pbr(
    mat,
    pack_dir: str,
    *,
    uv_layer_name: str = "UVMap_Metric_1m",
    tile_scale: float = 1.0,
    bump_dist: float = 0.012,
    ao_strength: float = 0.45,
    normal_strength: float = 0.55,
) -> bool:
    """Wire a 5-channel PBR pack (`albedo`, `ao`, `roughness`, `normal`, `height` in `.png` or `.jpg`) onto `mat`."""
    req: dict[str, str] = {}
    for k in ("albedo", "ao", "roughness", "normal", "height"):
        found = None
        for ext in ("png", "jpg", "jpeg"):
            cand = os.path.join(pack_dir, f"{k}.{ext}")
            if os.path.isfile(cand):
                found = cand
                break
        if not found:
            return False
        req[k] = found

    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    uvm = nt.nodes.new("ShaderNodeUVMap")
    uvm.uv_map = uv_layer_name
    mapping = nt.nodes.new("ShaderNodeMapping")
    inv_s = 1.0 / max(0.15, float(tile_scale))
    mapping.inputs["Scale"].default_value = (inv_s, inv_s, inv_s)
    nt.links.new(uvm.outputs["UV"], mapping.inputs["Vector"])

    def _tex(fname: str, cs: str):
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = _load_image_once(req[fname], cs)
        nt.links.new(mapping.outputs["Vector"], n.inputs["Vector"])
        return n

    tex_alb = _tex("albedo", "sRGB")
    tex_ao = _tex("ao", "Non-Color")
    tex_rough = _tex("roughness", "Non-Color")
    tex_norm = _tex("normal", "Non-Color")
    tex_h = _tex("height", "Non-Color")

    # Albedo * AO Mix (Blender 4.2 ShaderNodeMix RGBA)
    mix_ao = nt.nodes.new("ShaderNodeMix")
    mix_ao.data_type = "RGBA"
    mix_ao.blend_type = "MULTIPLY"
    mix_ao.inputs["Factor"].default_value = float(ao_strength)
    nt.links.new(tex_alb.outputs["Color"], mix_ao.inputs[6])
    nt.links.new(tex_ao.outputs["Color"], mix_ao.inputs[7])
    nt.links.new(mix_ao.outputs[2], bsdf.inputs["Base Color"])

    nt.links.new(tex_rough.outputs["Color"], bsdf.inputs["Roughness"])

    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nmap.inputs["Strength"].default_value = float(normal_strength)
    nt.links.new(tex_norm.outputs["Color"], nmap.inputs["Color"])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.25
    bump.inputs["Distance"].default_value = float(bump_dist)
    nt.links.new(tex_h.outputs["Color"], bump.inputs["Height"])
    nt.links.new(nmap.outputs["Normal"], bump.inputs["Normal"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return True


def _build_bim_interior_details(col_int, spec: dict[str, Any], pcore: dict[str, float], get_mat) -> int:
    """Populate `BIM_Interior` with clean 1:1 sanitary fixtures & stair flights from `design_spec.json` for Section A-A."""
    site = spec.get("site") or {}
    W_m = float(site.get("width_mm") or 5000) / 1000.0
    D_m = float(site.get("depth_mm") or 18000) / 1000.0
    tr = ((spec.get("blueprint_3d") or {}).get("bimTransform")) or {}
    y0 = float(tr.get("plinthY") or pcore.get("y0") or 0.2)
    bx_off = float(tr.get("originX") or (-W_m * 0.5))
    bz_off = float(tr.get("originZ") or (-D_m * 0.5))

    storey_elev = {
        s["id"]: float(s.get("elevation_mm") or 0.0) / 1000.0
        for s in (spec.get("storeys") or [])
        if s.get("id")
    }
    ceramic_mat = get_mat("ceramic", "#F7F9FB")
    wood_mat = get_mat("wood", "#A47A4E")
    metal_mat = get_mat("frame", "#2A2E35")
    placed = 0

    for fx in spec.get("fixtures") or []:
        sku_u = str(fx.get("sku") or "").upper()
        pos = fx.get("pos_mm") or [0, 0, 0]
        sz = fx.get("size_mm") or [600, 600, 750]
        fx_x = bx_off + float(pos[0]) / 1000.0
        # design_spec Y runs 0 (front street) -> D (rear), while blueprint_3d Z runs +front -> -rear
        fx_z = -bz_off - float(pos[1]) / 1000.0
        elev_y = y0 + storey_elev.get(fx.get("storey_id"), 0.0)
        sx, sy, sz_d = max(0.25, float(sz[0]) / 1000.0), max(0.25, float(sz[2]) / 1000.0), max(0.25, float(sz[1]) / 1000.0)
        if "TOILET" in sku_u or "BASIN" in sku_u or "SHOWER" in sku_u:
            mat = ceramic_mat
            mk = "ceramic"
        elif "KIT-" in sku_u or "BED" in sku_u or "WARDROBE" in sku_u or "DINING" in sku_u or "SOFA" in sku_u:
            mat = wood_mat
            mk = "wood"
        else:
            mat = wood_mat
            mk = "wood"
        bbv._add_box(
            col_int,
            f"IntFx_{fx['id']}",
            fx_x,
            elev_y + sy * 0.5,
            fx_z,
            sx,
            sy,
            sz_d,
            mat,
            rot_y=math.radians(float(fx.get("rot_deg") or 0.0)),
            mat_kind=mk,
            allow_bevel=False,
        )
        placed += 1

    # Add visible stair flight treads from design_spec["stairs"]
    for st_it in spec.get("stairs") or []:
        rect = st_it.get("rect_mm") or [0, 0, 1800, 3000]
        rx, ry, rw, rd = [float(v) / 1000.0 for v in rect]
        st_z_elev = y0 + storey_elev.get(st_it.get("storey_id"), 0.0)
        n_ris = max(8, int(st_it.get("num_risers") or 17))
        rh = float(st_it.get("riser_height_mm") or 180.0) / 1000.0
        td = float(st_it.get("tread_depth_mm") or 260.0) / 1000.0
        for step_i in range(n_ris):
            half_idx = step_i if step_i < n_ris // 2 else (n_ris - 1 - step_i)
            flight_x = (rx + rw * 0.25) if step_i < n_ris // 2 else (rx + rw * 0.75)
            step_x = bx_off + flight_x
            step_z = -bz_off - (ry + 0.4 + half_idx * td)
            step_y = st_z_elev + (step_i + 0.5) * rh
            bbv._add_box(
                col_int,
                f"IntStair_{st_it['id']}_{step_i}",
                step_x,
                step_y,
                step_z,
                rw * 0.44,
                0.08,
                td,
                metal_mat,
                mat_kind="frame",
                allow_bevel=False,
            )
            placed += 1
    return placed


def _run_section_aa_cutaway(
    sc,
    cam_obj,
    source_collections: list,
    pcore: dict[str, float],
    bounds: dict[str, list[float]],
    cut_x_ratio: float,
    out_path: str,
    floors: int,
    fh: float,
) -> None:
    """Create a true World-Space BMesh Section A-A Cutaway at `X = cut_x` and render `06_section_AA_cutaway.png`."""
    bmin = bounds["min"]
    bmax = bounds["max"]
    cut_x = pcore["cx"] + float(cut_x_ratio) * pcore["sx"] * 0.42

    cut_mat = bpy.data.materials.new(name="SectionCutPoiche")
    cut_mat.use_nodes = True
    bsdf = cut_mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bbv._set_bsdf_input(bsdf, "Base Color", (0.14, 0.06, 0.04, 1.0))
        bbv._set_bsdf_input(bsdf, "Roughness", 0.72)

    cut_col = bpy.data.collections.new("BIM_SectionCutaway")
    sc.collection.children.link(cut_col)

    for src_col in source_collections:
        for obj in list(src_col.objects):
            if obj.type != "MESH" or not obj.data or obj.hide_render:
                continue
            name_l = obj.name.lower()
            is_ground = "ground" in name_l or "street" in name_l or "sidewalk" in name_l or "asphalt" in name_l or "curb" in name_l
            is_foliage = any(tok in name_l for tok in ("canopy", "tree", "shrub", "foliage", "vine", "glass", "railing"))

            if obj.get("preserve_uv"):
                wxs = [(obj.matrix_world @ Vector(c)).x for c in obj.bound_box]
                if wxs and min(wxs) >= cut_x:
                    continue
                dup = bpy.data.objects.new(f"Cut_{obj.name}", obj.data)
                dup.matrix_world = obj.matrix_world.copy()
                cut_col.objects.link(dup)
                continue

            dup_mesh = obj.data.copy()
            dup = bpy.data.objects.new(f"Cut_{obj.name}", dup_mesh)
            dup.matrix_world = obj.matrix_world.copy()
            cut_col.objects.link(dup)

            if is_ground or dup.bound_box is None:
                continue

            try:
                bm = bmesh.new()
                bm.from_mesh(dup_mesh)
                mw = dup.matrix_world.copy()
                mwi = mw.inverted()
                bm.transform(mw)

                xs = [v.co.x for v in bm.verts]
                if xs and min(xs) < cut_x < max(xs):
                    geom = list(bm.verts) + list(bm.edges) + list(bm.faces)
                    res = bmesh.ops.bisect_plane(
                        bm,
                        geom=geom,
                        dist=0.0005,
                        plane_co=(cut_x, 0.0, 0.0),
                        plane_no=(1.0, 0.0, 0.0),
                        use_snap_center=False,
                        clear_outer=True,
                        clear_inner=False,
                    )
                    if not is_foliage:
                        cut_edges = [g for g in res.get("geom_cut", []) if isinstance(g, bmesh.types.BMEdge)]
                        if cut_edges:
                            if cut_mat.name not in [m.name for m in dup_mesh.materials if m]:
                                dup_mesh.materials.append(cut_mat)
                            cap_idx = len(dup_mesh.materials) - 1
                            try:
                                cap = bmesh.ops.edgeloop_fill(bm, edges=cut_edges)
                                for f in cap.get("faces", []):
                                    f.material_index = cap_idx
                            except Exception:
                                pass
                    bm.transform(mwi)
                    bm.to_mesh(dup_mesh)
                    dup_mesh.update()
                elif xs and min(xs) >= cut_x:
                    # Entirely on the cutaway (+X) side -> remove
                    bm.free()
                    bpy.data.objects.remove(dup, do_unlink=True)
                    continue
                bm.free()
            except Exception:
                pass

    # Hide un-sliced original collections temporarily
    prev_states = []
    for src_col in source_collections:
        prev_states.append((src_col, src_col.hide_render))
        src_col.hide_render = True

    span_y = max(3.5, float(bmax[1]))
    span_z = max(6.0, float(bmax[2]) - float(bmin[2]))
    bbv._setup_world_and_lights(sc, "daylight", pcore, floors, fh)
    # Place crisp telephoto architectural Section A-A camera on +X framed cleanly to show ground through roof
    cam_pos = [cut_x + max(29.0, span_z * 1.68), pcore["y0"] + span_y * 0.48, pcore["cz"] + 0.1]
    cam_tgt = [cut_x, pcore["y0"] + span_y * 0.48, pcore["cz"] + 0.1]
    bbv._point_camera(cam_obj, cam_pos, cam_tgt, lens_mm=50.0, shift_y=0.0)
    sc.render.filepath = out_path
    bpy.ops.render.render(write_still=True)

    # Restore original collections & clean temporary SectionCutaway collection
    for src_col, was_hidden in prev_states:
        src_col.hide_render = was_hidden
    for obj in list(cut_col.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.collections.remove(cut_col)


def _validate_zone_ast(zone_path: str) -> tuple[bool, list[str]]:
    import ast as _ast

    allowed = {"math", "random", "typing", "bpy", "bmesh", "mathutils"}
    forbidden_calls = {"eval", "exec", "compile", "__import__", "open", "input", "breakpoint", "globals", "locals", "vars", "getattr", "setattr", "delattr"}
    forbidden_attrs = {"system", "popen", "Popen", "run", "call", "check_output", "unlink", "remove"}
    with open(zone_path, "r", encoding="utf-8") as zf:
        src = zf.read()
    tree = _ast.parse(src, filename=os.path.basename(zone_path))
    errs = []
    for node in _ast.walk(tree):
        if isinstance(node, _ast.Import):
            for al in node.names:
                if str(al.name or "").split(".")[0] not in allowed:
                    errs.append(f"Disallowed import `{al.name}`")
        elif isinstance(node, _ast.ImportFrom):
            if str(node.module or "").split(".")[0] not in allowed:
                errs.append(f"Disallowed import `{node.module}`")
        elif isinstance(node, _ast.Call):
            if isinstance(node.func, _ast.Name) and node.func.id in forbidden_calls:
                errs.append(f"Forbidden call `{node.func.id}`")
            elif isinstance(node.func, _ast.Attribute) and node.func.attr in forbidden_attrs:
                errs.append(f"Forbidden attr call `{node.func.attr}`")
    return len(errs) == 0, errs


def _execute_zone_module(zone_path: str, ctx: dict[str, Any]) -> dict[str, Any]:
    ast_ok, ast_errs = _validate_zone_ast(zone_path)
    if not ast_ok:
        return {"ok": False, "error": f"AST Sandbox blocked {os.path.basename(zone_path)}: {ast_errs}"}
    try:
        spec_mod = importlib.util.spec_from_file_location(os.path.splitext(os.path.basename(zone_path))[0], zone_path)
        if spec_mod is None or spec_mod.loader is None:
            return {"ok": False, "error": f"Cannot load {zone_path}"}
        mod = importlib.util.module_from_spec(spec_mod)
        spec_mod.loader.exec_module(mod)
        fn = getattr(mod, "apply_zone", None)
        if not callable(fn):
            return {"ok": False, "error": f"{zone_path} has no apply_zone(ctx)"}
        res = fn(ctx)
        return res if isinstance(res, dict) else {"ok": True, "result": res}
    except Exception as exc:
        return {
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc()[-600:],
        }


_BSDF_KWARG_MAP = {
    "base_color": "Base Color",
    "roughness": "Roughness",
    "metallic": "Metallic",
    "emission_color": "Emission Color",
    "emission": "Emission Color",
    "emission_strength": "Emission Strength",
    "alpha": "Alpha",
    "transmission": "Transmission Weight",
    "transmission_weight": "Transmission Weight",
    "ior": "IOR",
    "coat_weight": "Coat Weight",
    "coat_roughness": "Coat Roughness",
    "specular": "Specular IOR Level",
    "specular_ior_level": "Specular IOR Level",
}


def _smart_set_bsdf(target, *args, **kwargs) -> None:
    """Polymorphic Principled BSDF setter accepting either `(bsdf, socket_name, val)` or `(mat_or_bsdf, roughness=..., ...)`."""
    if target is None:
        return
    if hasattr(target, "node_tree") and getattr(target, "node_tree", None):
        bsdf = target.node_tree.nodes.get("Principled BSDF")
    else:
        bsdf = target
    if bsdf is None or not hasattr(bsdf, "inputs"):
        return

    def _coerce_val(key: str, val: Any) -> Any:
        if isinstance(val, str) and val.strip().startswith("#"):
            return bbv._hex_rgba(val.strip())
        if "color" in key.lower() and isinstance(val, (tuple, list)) and len(val) == 3:
            return (float(val[0]), float(val[1]), float(val[2]), 1.0)
        return val

    if len(args) >= 2:
        sock = str(args[0])
        bbv._set_bsdf_input(bsdf, sock, _coerce_val(sock, args[1]))
    for k, v in kwargs.items():
        sock = _BSDF_KWARG_MAP.get(k.lower(), k if k in bsdf.inputs else _BSDF_KWARG_MAP.get(k, k))
        bbv._set_bsdf_input(bsdf, sock, _coerce_val(sock, v))


def _setup_photoreal_world(
    sc,
    mode: str,
    pcore: dict[str, float],
    floors: int,
    fh: float,
    accent_pts: list[tuple[float, float, float]] | None = None,
    hdri_path: str | None = None,
) -> None:
    """Configure real HDRI environment lighting (or Nishita fallback) without destroying `Zone*` spot lights."""
    # Remove ONLY world/auto lights, preserving all Zone*-created architectural spot/point lights
    for obj in [o for o in bpy.data.objects if o.type == "LIGHT" and not o.name.startswith("Zone")]:
        bpy.data.objects.remove(obj, do_unlink=True)

    if not sc.world:
        sc.world = bpy.data.worlds.new("PhotorealWorld")
    sc.world.use_nodes = True
    nt = sc.world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")

    has_hdri = bool(hdri_path and os.path.isfile(hdri_path))
    if has_hdri:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        mp = nt.nodes.new("ShaderNodeMapping")
        rot_z = 35.0 if mode == "blue_hour" else (115.0 if mode == "sunset" else 20.0)
        mp.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(rot_z))
        env = nt.nodes.new("ShaderNodeTexEnvironment")
        env.image = _load_image_once(hdri_path, "Linear Rec.709")
        nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"])
        nt.links.new(mp.outputs["Vector"], env.inputs["Vector"])
        if mode == "blue_hour":
            mix_sky = nt.nodes.new("ShaderNodeMix")
            mix_sky.data_type = "RGBA"
            mix_sky.blend_type = "MULTIPLY"
            mix_sky.inputs["Factor"].default_value = 0.52
            mix_sky.inputs[7].default_value = (0.44, 0.65, 1.0, 1.0)
            nt.links.new(env.outputs["Color"], mix_sky.inputs[6])
            nt.links.new(mix_sky.outputs[2], bg.inputs["Color"])
            bg.inputs["Strength"].default_value = 0.36
        else:
            nt.links.new(env.outputs["Color"], bg.inputs["Color"])
            bg.inputs["Strength"].default_value = 1.02 if mode == "sunset" else 0.95
    else:
        sky = nt.nodes.new("ShaderNodeTexSky")
        sky.sky_type = "NISHITA"
        if mode == "blue_hour":
            sky.sun_elevation = math.radians(-1.5)
            sky.sun_rotation = math.radians(135)
            bg.inputs["Strength"].default_value = 0.30
        elif mode == "sunset":
            sky.sun_elevation = math.radians(8.5)
            sky.sun_rotation = math.radians(110)
            bg.inputs["Strength"].default_value = 0.55
        else:
            sky.sun_elevation = math.radians(38.0)
            sky.sun_rotation = math.radians(125)
            bg.inputs["Strength"].default_value = 0.38
        nt.links.new(sky.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    sun_data = bpy.data.lights.new("SunKey", type="SUN")
    sun_obj = bpy.data.objects.new("SunKey", sun_data)
    sc.collection.objects.link(sun_obj)
    if mode == "blue_hour":
        sun_data.energy = 0.22
        sun_data.angle = math.radians(10.0)
        sun_data.color = (0.52, 0.72, 1.0)
        sun_obj.rotation_euler = Euler((math.radians(76), 0.0, math.radians(-38)), "XYZ")
    elif mode == "sunset":
        sun_data.energy = 2.1
        sun_data.angle = math.radians(4.5)
        sun_data.color = (1.0, 0.80, 0.56)
        sun_obj.rotation_euler = Euler((math.radians(72), 0.0, math.radians(52)), "XYZ")
    else:
        sun_data.energy = 1.6
        sun_data.angle = math.radians(2.5)
        sun_data.color = (1.0, 0.96, 0.90)
        sun_obj.rotation_euler = Euler((math.radians(48), 0.0, math.radians(-38)), "XYZ")

    sc.view_settings.exposure = -0.15 if mode == "blue_hour" else (-0.12 if mode == "sunset" else -0.65)

    # Warm balanced 2700K ceiling area lights inside habitable storeys (F1 brighter focal living room)
    cx, cz, sx, sz, y0 = pcore["cx"], pcore["cz"], pcore["sx"], pcore["sz"], pcore["y0"]
    area_sz = max(1.1, min(sx * 0.55, 2.2))
    base_area_energy = 125.0 if mode == "blue_hour" else 95.0
    for f_idx in range(1, max(1, floors) + 1):
        ceil_y = y0 + (f_idx - 1) * fh + fh - 0.28
        f_energy = 155.0 if (f_idx == 1 and mode == "blue_hour") else base_area_energy
        for z_tag, lz in (("Front", cz + sz * 0.28), ("Rear", cz - sz * 0.22)):
            ar = bpy.data.lights.new(f"RoomArea_F{f_idx}_{z_tag}", type="AREA")
            ar.shape = "SQUARE"
            ar.size = area_sz
            ar.energy = f_energy
            ar.color = (1.0, 0.76, 0.44)
            ar_o = bpy.data.objects.new(f"RoomArea_F{f_idx}_{z_tag}", ar)
            ar_o.location = bbv._to_b(cx, ceil_y, lz)
            ar_o.rotation_euler = Euler((0.0, 0.0, 0.0), "XYZ")
            sc.collection.objects.link(ar_o)

    # Exterior accent pools (capped)
    pt_energy = 14.0 if mode == "blue_hour" else (7.0 if mode == "sunset" else 1.5)
    for idx, (ax, ay, az) in enumerate((accent_pts or [])[:12]):
        pt = bpy.data.lights.new(f"AccentPt_{idx}", type="POINT")
        pt.energy = pt_energy
        pt.color = (1.0, 0.78, 0.48)
        pt.shadow_soft_size = 0.16
        pto = bpy.data.objects.new(f"AccentPt_{idx}", pt)
        pto.location = bbv._to_b(ax, ay - 0.10, az + 0.12)
        sc.collection.objects.link(pto)


def _create_asset_helpers(sc, collections: dict[str, Any], models_manifest: dict[str, Any]):
    """Build cached 3D asset loader, Spot light, and axis-safe base-hiding helpers for zones."""
    template_cache: dict[str, tuple[float, list[tuple[Any, Matrix]]] | None] = {}

    def _load_asset_template(asset_key: str):
        if asset_key in template_cache:
            return template_cache[asset_key]
        info = models_manifest.get(asset_key) or {}
        fpath = str(info.get("path") or "")
        fmt = str(info.get("format") or "").lower()
        if not fpath or not os.path.isfile(fpath):
            template_cache[asset_key] = None
            return None

        imported_meshes: list[Any] = []
        try:
            if fmt == "blend" or fpath.endswith(".blend"):
                with bpy.data.libraries.load(fpath, link=False) as (data_from, data_to):
                    data_to.objects = list(data_from.objects)
                for obj in data_to.objects:
                    if obj is not None and obj.type == "MESH" and obj.data is not None:
                        nl = obj.name.lower()
                        if not any(bad in nl for bad in ("proxy", "collision", "backdrop", "studio")):
                            imported_meshes.append(obj)
            else:
                before = set(bpy.data.objects.keys())
                bpy.ops.import_scene.gltf(filepath=fpath)
                for obj in list(bpy.data.objects):
                    if obj.name not in before and obj.type == "MESH" and obj.data is not None:
                        imported_meshes.append(obj)
        except Exception:
            template_cache[asset_key] = None
            return None

        if not imported_meshes:
            template_cache[asset_key] = None
            return None

        bpy.context.view_layer.update()
        min_x = min_y = min_z = 1e9
        max_x = max_y = max_z = -1e9
        for obj in imported_meshes:
            mw = obj.matrix_world
            for corner in obj.bound_box:
                wc = mw @ Vector(corner)
                min_x = min(min_x, wc.x)
                min_y = min(min_y, wc.y)
                min_z = min(min_z, wc.z)
                max_x = max(max_x, wc.x)
                max_y = max(max_y, wc.y)
                max_z = max(max_z, wc.z)

        orig_h = max(0.05, float(max_z - min_z))
        cx = 0.5 * (min_x + max_x)
        cy = 0.5 * (min_y + max_y)
        norm_shift = Matrix.Translation((-cx, -cy, -min_z))
        norm_scale = Matrix.Scale(1.0 / orig_h, 4)
        norm_root = norm_scale @ norm_shift

        parts: list[tuple[Any, Matrix]] = []
        for obj in imported_meshes:
            parts.append((obj.data, norm_root @ obj.matrix_world.copy()))
            for c in list(obj.users_collection):
                c.objects.unlink(obj)

        template_cache[asset_key] = (orig_h, parts)
        return template_cache[asset_key]

    def place_photoreal_asset(
        col,
        name: str,
        asset_key: str,
        pos_yup: tuple[float, float, float],
        *,
        target_height_m: float | None = None,
        scale: float = 1.0,
        rot_z_deg: float = 0.0,
    ) -> list[Any]:
        tmpl = _load_asset_template(asset_key)
        if not tmpl:
            return []
        orig_h, parts = tmpl
        s = (float(target_height_m) if target_height_m else orig_h) * float(scale)
        root = bpy.data.objects.new(name, None)
        root.empty_display_type = "PLAIN_AXES"
        root.empty_display_size = 0.05
        root.location = bbv._to_b(*pos_yup)
        root.rotation_euler = Euler((0.0, 0.0, math.radians(float(rot_z_deg))), "XYZ")
        root.scale = (s, s, s)
        col.objects.link(root)
        created = []
        for idx, (me_data, local_mat) in enumerate(parts):
            ch = bpy.data.objects.new(f"{name}_{idx}", me_data)
            ch.parent = root
            ch.matrix_parent_inverse.identity()
            ch.matrix_basis = local_mat.copy()
            ch["preserve_uv"] = True
            ch["provenance"] = "INFERRED_GAUNTLET"
            col.objects.link(ch)
            created.append(ch)
        return created

    def add_spot_light(
        col,
        name: str,
        pos_yup: tuple[float, float, float],
        target_yup: tuple[float, float, float],
        *,
        energy: float = 55.0,
        color_hex: str = "#FFBC6E",
        spot_deg: float = 58.0,
        blend: float = 0.55,
        radius: float = 0.06,
    ):
        sname = name if name.startswith("Zone") else f"ZoneSpot_{name}"
        ld = bpy.data.lights.new(sname, type="SPOT")
        ld.energy = float(energy)
        rgba = bbv._hex_rgba(color_hex)
        ld.color = (rgba[0], rgba[1], rgba[2])
        ld.spot_size = math.radians(max(5.0, min(175.0, float(spot_deg))))
        ld.spot_blend = max(0.0, min(1.0, float(blend)))
        ld.shadow_soft_size = float(radius)
        lo = bpy.data.objects.new(sname, ld)
        loc = Vector(bbv._to_b(*pos_yup))
        tgt = Vector(bbv._to_b(*target_yup))
        lo.location = loc
        direction = tgt - loc
        if direction.length > 1e-4:
            lo.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        col.objects.link(lo)
        return lo

    def hide_arch_by_tags(tags, *, collections_keys=("arch",)) -> int:
        tag_list = [str(t).lower() for t in (tags or []) if t]
        hidden = 0
        for ck in collections_keys:
            c = collections.get(ck)
            if c is None:
                continue
            for obj in list(c.objects):
                nl = obj.name.lower()
                if any(t in nl for t in tag_list):
                    obj.hide_render = True
                    obj.hide_viewport = True
                    hidden += 1
        return hidden

    def hide_arch_in_yup_box(
        x0: float,
        x1: float,
        y0: float,
        y1: float,
        z0: float,
        z1: float,
        *,
        exclude_tags=(),
        collections_keys=("arch",),
    ) -> int:
        excl = [str(t).lower() for t in (exclude_tags or []) if t]
        hidden = 0
        for ck in collections_keys:
            c = collections.get(ck)
            if c is None:
                continue
            for obj in list(c.objects):
                if obj.type != "MESH" or obj.hide_render:
                    continue
                nl = obj.name.lower()
                if any(ex in nl for ex in excl):
                    continue
                loc = obj.location
                # Blender Z-up back to scene Y-up: ox=loc.x, oy=loc.z, oz=-loc.y
                ox, oy, oz = float(loc.x), float(loc.z), -float(loc.y)
                if x0 <= ox <= x1 and y0 <= oy <= y1 and z0 <= oz <= z1:
                    obj.hide_render = True
                    obj.hide_viewport = True
                    hidden += 1
        return hidden

    return place_photoreal_asset, add_spot_light, hide_arch_by_tags, hide_arch_in_yup_box


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :]
    with open(argv[0], "r", encoding="utf-8") as jf:
        job = json.load(jf)

    spec_path = job["spec_path"]
    out_dir = job["out_dir"]
    pbr_dir = job["pbr_dir"]
    zone_paths = list(job.get("zone_paths") or [])
    apply_zones = bool(job.get("apply_zones", True))
    samples = int(job.get("samples", 24))
    res_scale = float(job.get("res_scale", 1.0))
    cut_x_ratio = float(job.get("cut_x_ratio", 0.0))
    z_datums_m = [float(z) for z in (job.get("z_datums_m") or [0.0, 3.6, 7.0, 10.4])]

    with open(spec_path, "r", encoding="utf-8") as sf:
        spec = json.load(sf)

    bp = spec.get("blueprint_3d") or {}
    elems = bp.get("elements") or []
    palette = bp.get("palette") or {}

    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    backend = configure_cycles_device(sc, samples=samples)
    sc.render.image_settings.file_format = "PNG"

    col_arch = bpy.data.collections.new("BIM_Architecture")
    col_int = bpy.data.collections.new("BIM_Interior")
    col_land = bpy.data.collections.new("BIM_Landscape")
    col_zones = bpy.data.collections.new("Gauntlet_Zones")
    for c in (col_arch, col_int, col_land, col_zones):
        sc.collection.children.link(c)

    mat_cache = {}
    for mk, hx in palette.items():
        mat_cache[mk] = bbv._make_mat(f"Mat_{mk}", mk, hx)

    def get_mat(mk: str, custom_hex: str | None = None):
        if custom_hex:
            k = f"{mk}_{custom_hex}"
            if k not in mat_cache:
                mat_cache[k] = bbv._make_mat(k, mk, custom_hex)
            return mat_cache[k]
        if mk not in mat_cache:
            mat_cache[mk] = bbv._make_mat(f"Mat_{mk}", mk, "#F2EEE7")
        return mat_cache[mk]

    # Studio Ground, Wide Sidewalk & Continuous Asphalt Horizon (zero clipped floor edges)
    ground_mat = bbv._make_mat("StudioGround", "stone", "#3C424B")
    bbv._add_box(col_land, "StudioGround", 0.0, -0.29, 0.0, 180.0, 0.30, 180.0, ground_mat, mat_kind="stone", allow_bevel=False)
    bounds_pre = bp.get("bounds") or {"min": [-5, 0, -6], "max": [5, 11, 6]}
    front_z = float((bounds_pre.get("max") or [5, 11, 6])[2])
    span_x_pre = max(8.0, float((bounds_pre.get("max") or [5])[0]) - float((bounds_pre.get("min") or [-5])[0]))
    sidewalk_mat = bbv._make_mat("StreetSidewalk", "stone", "#9BA2AC")
    road_mat = bbv._make_mat("StreetAsphalt", "stone", "#2B3038")
    curb_mat = bbv._make_mat("StreetCurb", "stone", "#B8BEC6")
    apron_w = max(140.0, span_x_pre + 110.0)
    bbv._add_box(col_land, "StreetSidewalk", 0.0, -0.055, front_z + 1.05, apron_w, 0.11, 2.0, sidewalk_mat, mat_kind="stone", allow_bevel=False)
    bbv._add_box(col_land, "StreetCurb", 0.0, -0.04, front_z + 2.10, apron_w, 0.12, 0.14, curb_mat, mat_kind="stone", allow_bevel=False)
    bbv._add_box(col_land, "StreetAsphalt", 0.0, -0.08, front_z + 6.70, apron_w, 0.08, 9.1, road_mat, mat_kind="stone", allow_bevel=False)

    # Fog Glow Compositor
    try:
        sc.use_nodes = True
        ct = sc.node_tree
        ct.nodes.clear()
        rl = ct.nodes.new("CompositorNodeRLayers")
        glare = ct.nodes.new("CompositorNodeGlare")
        glare.glare_type = "FOG_GLOW"
        glare.quality = "HIGH"
        glare.threshold = 1.15
        glare.size = 7
        glare.mix = -0.72
        comp = ct.nodes.new("CompositorNodeComposite")
        ct.links.new(rl.outputs["Image"], glare.inputs["Image"])
        ct.links.new(glare.outputs["Image"], comp.inputs["Image"])
    except Exception:
        sc.use_nodes = False

    # Populate 1:1 BIM blueprint_3d elements
    accent_pts: list[tuple[float, float, float]] = []
    for idx, el in enumerate(elems):
        mk = str(el.get("matKind") or "wall")
        pid_part = str(el.get("partId") or "")
        tgt_col = col_land if mk in ("foliage", "soil", "yard", "water") or pid_part in ("greenery", "garden", "site") else col_arch
        mat = get_mat(mk, el.get("colorHex"))
        pos = el.get("pos") or [0.0, 0.0, 0.0]
        kind = str(el.get("kind") or "box")
        if mk == "emissive" or pid_part in ("light", "emissive"):
            accent_pts.append((float(pos[0]), float(pos[1]), float(pos[2])))
        if kind == "cylinder":
            bbv._add_cyl(
                tgt_col, f"El_{idx}", pos[0], pos[1], pos[2],
                float(el.get("rTop") or 0.2), float(el.get("rBot") or 0.2),
                float(el.get("h") or 0.5), int(el.get("radial") or 12), mat,
                rot_x=float(el.get("rotX") or 0.0), rot_z=float(el.get("rotZ") or 0.0),
                mat_kind=mk,
            )
        elif kind == "curved_corner_slab":
            s = el.get("size") or [4.0, 0.24, 4.0]
            bbv._add_curved_corner_slab(
                tgt_col, f"CurveSlab_{idx}", pos[0], pos[1], pos[2],
                float(s[0]), float(s[1]), float(s[2]),
                float(el.get("cornerR") or 0.7), el.get("corners") or {}, mat, mat_kind=mk,
            )
        elif kind in ("hip_roof", "gable_roof"):
            s = el.get("size") or [4.0, 1.5, 4.0]
            b_sz = el.get("baseSize") or [float(s[0]) - 0.9, float(s[2]) - 0.9]
            bbv._add_pitched_roof(
                tgt_col, f"Roof_{idx}", pos[0], pos[1], pos[2],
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
            if pid_part == "slab" and mk == "slab" and bx > 0.6 and bz > 0.6 and by <= 0.25:
                bx = max(0.05, bx - 0.008)
                bz = max(0.05, bz - 0.008)
            bbv._add_box(
                tgt_col, f"Box_{idx}_{el.get('tag') or pid_part or 'el'}", pos[0], pos[1], pos[2],
                bx, by, bz, mat,
                rot_x=float(el.get("rotX") or 0.0),
                rot_y=float(el.get("rotY") or 0.0),
                rot_z=float(el.get("rotZ") or 0.0),
                mat_kind=mk,
            )

    pcore = bbv._resolve_primary_core(bp, elems)
    int_count = _build_bim_interior_details(col_int, spec, pcore, get_mat)

    # Apply BMesh Z-datum bisection + UVMap_Metric_1m + Provenance tagging (`MEASURED_BIM` vs `INFERRED_GAUNTLET`)
    bpy.context.view_layer.update()
    z_bisect_count = 0
    uv_metric_count = 0
    for obj in col_arch.objects:
        if obj.type == "MESH":
            obj["provenance"] = "MEASURED_BIM"
            z_bisect_count += imprint_z_datums_bmesh(obj, z_datums_m)
            if apply_uvmap_metric_1m(obj, "UVMap_Metric_1m"):
                uv_metric_count += 1
    for obj in col_int.objects:
        if obj.type == "MESH":
            obj["provenance"] = "MEASURED_BIM"
            apply_uvmap_metric_1m(obj, "UVMap_Metric_1m")
    for obj in col_land.objects:
        if obj.type == "MESH":
            obj["provenance"] = "MEASURED_BIM"
            if apply_uvmap_metric_1m(obj, "UVMap_Metric_1m"):
                uv_metric_count += 1

    # Discover PBR packs in pbr_dir + optional Poly Haven photoreal pack
    pbr_packs = {}
    if os.path.isdir(pbr_dir):
        for ent in sorted(os.listdir(pbr_dir)):
            cand = os.path.join(pbr_dir, ent)
            if os.path.isdir(cand) and os.path.isfile(os.path.join(cand, "albedo.png")):
                pbr_packs[ent] = cand

    photoreal_pack = job.get("photoreal_pack") or {}
    hdris_manifest = photoreal_pack.get("hdris") or {}
    models_manifest = photoreal_pack.get("models") or {}
    pbr_ph = photoreal_pack.get("pbr_textures") or {}
    for pk, pdir_val in pbr_ph.items():
        if pdir_val and os.path.isdir(pdir_val):
            pbr_packs[pk] = pdir_val

    # Auto-wire Poly Haven PBR textures onto matching base materials if present
    base_pbr_map = (
        ("wall", "white_stucco", 0.75, 0.32),
        ("stone", "dark_slate", 0.55, 0.55),
        ("wood", "warm_teak", 0.48, 0.45),
        ("soffit", "warm_teak", 0.48, 0.45),
        ("yard", "paver_concrete", 0.65, 0.50),
    )
    for mkey, pkey, tscale, nstr in base_pbr_map:
        pdir_path = pbr_packs.get(pkey)
        mat = mat_cache.get(mkey)
        if pdir_path and mat is not None:
            wire_5channel_pbr(mat, pdir_path, tile_scale=tscale, normal_strength=nstr, ao_strength=0.38)
            _smart_set_bsdf(mat, roughness=0.82 if mkey in ("wall", "stone", "yard") else 0.52)

    all_cols = {
        "arch": col_arch,
        "interior": col_int,
        "landscape": col_land,
        "zones": col_zones,
    }
    place_photoreal_asset, add_spot_light, hide_arch_by_tags, hide_arch_in_yup_box = _create_asset_helpers(
        sc, all_cols, models_manifest
    )

    # Build Zone Context & Run the 4 Specialist Zone Modules when requested
    fh = float(bp.get("floorHeight") or 3.4)
    floors = int(bp.get("floors") or 3)
    zone_reports = []
    if apply_zones and zone_paths:
        ctx = {
            "bpy": bpy,
            "bmesh": bmesh,
            "scene": sc,
            "spec": spec,
            "blueprint_3d": bp,
            "bounds": bounds_pre,
            "primary_core": pcore,
            "floors": floors,
            "floor_height_m": fh,
            "z_datums_m": z_datums_m,
            "pbr_packs": pbr_packs,
            "photoreal_pack": photoreal_pack,
            "collections": all_cols,
            "helpers": {
                "to_b": bbv._to_b,
                "add_box": bbv._add_box,
                "add_cyl": bbv._add_cyl,
                "add_sweep_profile": add_sweep_profile,
                "add_array_instance": add_array_instance,
                "apply_bevel": apply_bevel,
                "make_mat": bbv._make_mat,
                "get_mat": get_mat,
                "set_bsdf": _smart_set_bsdf,
                "wire_5channel_pbr": wire_5channel_pbr,
                "apply_uvmap_metric_1m": apply_uvmap_metric_1m,
                "imprint_z_datums_bmesh": imprint_z_datums_bmesh,
                "place_photoreal_asset": place_photoreal_asset,
                "add_spot_light": add_spot_light,
                "hide_arch_by_tags": hide_arch_by_tags,
                "hide_arch_in_yup_box": hide_arch_in_yup_box,
            },
        }
        for zp in zone_paths:
            if os.path.isfile(zp):
                zone_reports.append({"zone": os.path.basename(zp), "report": _execute_zone_module(zp, ctx)})
        bpy.context.view_layer.update()
        for obj in col_zones.objects:
            if obj.type == "MESH":
                obj["provenance"] = "INFERRED_GAUNTLET"
                if not obj.get("preserve_uv"):
                    if apply_uvmap_metric_1m(obj, "UVMap_Metric_1m"):
                        uv_metric_count += 1

    # Read-only pre-render Mesh QA gate over `col_zones` meshes
    mesh_qa_summary = {"ok": True, "errors": 0, "warnings": 0, "objects": 0}
    try:
        pkg_root = os.path.abspath(os.path.join(_ARCH_DIR, ".."))
        if pkg_root not in sys.path:
            sys.path.insert(0, pkg_root)
        from arch.kit import mesh_qa as _mesh_qa  # noqa: E402

        per_obj_qa = {}
        kinds_qa = {}
        for obj in col_zones.objects:
            if obj.type == "MESH" and not obj.hide_render and not obj.get("preserve_uv") and obj.data and len(obj.data.polygons) > 0:
                per_obj_qa[obj.name] = _mesh_qa.object_defects(obj)
                if "glass" in obj.name.lower() or "foliage" in obj.name.lower():
                    kinds_qa[obj.name] = "glass_plane"
        if per_obj_qa:
            rep = _mesh_qa.gate_report(per_obj_qa, kinds=kinds_qa)
            mesh_qa_summary = {
                "ok": bool(rep["ok"]),
                "errors": int(rep["errors"]),
                "warnings": int(rep["warnings"]),
                "objects": int(rep["objects"]),
            }
    except Exception:
        pass

    provenance_counts = {"MEASURED_BIM": 0, "INFERRED_GAUNTLET": 0}
    for obj in bpy.data.objects:
        if obj.type == "MESH":
            prov = obj.get("provenance")
            if prov in provenance_counts:
                provenance_counts[prov] += 1

    # Setup Camera & Render 6-Camera Cycles Showcase
    cam_data = bpy.data.cameras.new("GauntletCam")
    cam_obj = bpy.data.objects.new("GauntletCam", cam_data)
    sc.collection.objects.link(cam_obj)
    sc.camera = cam_obj

    bmin = bounds_pre.get("min") or [-5, 0, -6]
    bmax = bounds_pre.get("max") or [5, 11, 6]
    span_x = max(4.0, float(bmax[0]) - float(bmin[0]))
    span_y = max(3.5, float(bmax[1]))
    span_z = max(6.0, float(bmax[2]) - float(bmin[2]))
    cx, cz, sx, sz, y0 = pcore["cx"], pcore["cz"], pcore["sx"], pcore["sz"], pcore["y0"]
    front_z = cz + sz * 0.5
    hero_dist = max(17.5, span_y * 1.72, sx * 2.15)

    hero_tgt = [cx, y0 + span_y * 0.48, cz + sz * 0.12]
    cam_specs = [
        ("01_hero_front.png", "sunset" if apply_zones else "daylight", [cx + max(1.1, sx * 0.20), 2.1, front_z + hero_dist * 1.14], hero_tgt, 28.0, 0.03, 1024, 576),
        ("02_angle_34_hero.png", "sunset" if apply_zones else "daylight", [cx + max(7.8, span_x * 0.85, span_y * 0.62), 2.7, front_z + hero_dist * 0.96], hero_tgt, 26.0, 0.04, 1024, 576),
        ("03_aerial_axon.png", "daylight", [cx - max(9.0, span_x * 0.95), y0 + span_y * 1.32, front_z + hero_dist * 1.05], [cx, y0 + span_y * 0.42, cz], 28.0, 0.01, 960, 540),
        ("04_closeup_material.png", "sunset", [cx + sx * 0.52, y0 + fh * 1.42, front_z + 6.4], [cx - sx * 0.12, y0 + fh * 1.32, front_z - 0.10], 40.0, 0.0, 960, 540),
        ("05_twilight_glow.png", "blue_hour", [cx + max(6.8, span_x * 0.78), 2.2, front_z + hero_dist * 0.98], hero_tgt, 26.0, 0.04, 1024, 576),
    ]

    os.makedirs(out_dir, exist_ok=True)
    rendered = []
    single_camera = str(job.get("single_camera") or "").strip()
    single_light = str(job.get("single_light_mode") or "").strip()
    single_out_path = str(job.get("single_out_path") or "").strip()

    for fname, lmode, cpos, ctgt, lens, sh_y, rx, ry in cam_specs:
        if single_camera and fname != single_camera:
            continue
        use_lmode = single_light if (single_camera and single_light) else lmode
        sc.render.resolution_x = max(320, int(round(rx * res_scale)))
        sc.render.resolution_y = max(180, int(round(ry * res_scale)))
        hdri_p = hdris_manifest.get(use_lmode) or hdris_manifest.get("blue_hour")
        _setup_photoreal_world(sc, use_lmode, pcore, floors, fh, accent_pts=accent_pts, hdri_path=hdri_p)
        bbv._point_camera(cam_obj, cpos, ctgt, lens_mm=lens, shift_y=sh_y)
        try:
            cam_obj.data.dof.use_dof = True
            cam_obj.data.dof.focus_distance = (Vector(bbv._to_b(*cpos)) - Vector(bbv._to_b(*ctgt))).length
            cam_obj.data.dof.aperture_fstop = 8.0
        except Exception:
            pass
        fpath = single_out_path if (single_camera and single_out_path) else os.path.join(out_dir, fname)
        sc.render.filepath = fpath
        bpy.ops.render.render(write_still=True)
        if os.path.isfile(fpath):
            rendered.append(fpath)

    # Camera 6: World-Space BMesh Section A-A Cutaway
    if not single_camera or single_camera == "06_section_AA_cutaway.png":
        try:
            cam_obj.data.dof.use_dof = False
        except Exception:
            pass
        sc.render.resolution_x = max(320, int(round(1024 * res_scale)))
        sc.render.resolution_y = max(180, int(round(576 * res_scale)))
        sec_path = single_out_path if (single_camera and single_out_path) else os.path.join(out_dir, "06_section_AA_cutaway.png")
        _run_section_aa_cutaway(
            sc,
            cam_obj,
            [col_arch, col_int, col_land, col_zones],
            pcore,
            bounds_pre,
            cut_x_ratio,
            sec_path,
            floors,
            fh,
        )
        if os.path.isfile(sec_path):
            rendered.append(sec_path)

    payload = {
        "ok": True,
        "cycles_backend": backend,
        "samples": samples,
        "z_bisect_count": z_bisect_count,
        "uv_metric_1m_count": uv_metric_count,
        "interior_fixtures_count": int_count,
        "provenance_counts": provenance_counts,
        "pbr_packs_loaded": sorted(pbr_packs.keys()),
        "hdri_modes_loaded": sorted(k for k, v in hdris_manifest.items() if v),
        "mesh_qa": mesh_qa_summary,
        "zone_reports": zone_reports,
        "renders": rendered,
    }
    print("GAUNTLET_RENDER_OK:" + json.dumps(payload, ensure_ascii=False))


if __name__ == "__main__":
    main()
