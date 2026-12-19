"""Blender background worker rendering Technical Architectural 3D Cycles + Freestyle linework views."""
from __future__ import annotations

import argparse
import copy
import json
import math
import os
import shutil
import sys
from typing import Any

import bmesh
import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

_SYS_COLORS = {
    "CW": ("#16A34A", 0.22),
    "PUMP": ("#16A34A", 0.22),
    "IW": ("#EA580C", 0.22),
    "HW": ("#DC2626", 0.22),
    "SOIL": ("#7C3AED", 0.26),
    "SEWER": ("#7C3AED", 0.26),
    "GREY": ("#2563EB", 0.24),
    "RAIN": ("#0284C7", 0.24),
    "VENT": ("#0D9488", 0.28),
}

_EXTERIOR_SKIP_TOKS = (
    "land_ground", "sidewalk", "land_curb", "streetcurb", "ctx_curb", "sidewalkcurb", "roadcurb", "asphalt", "courtyard", "sidelawn",
    "outertree", "herotree", "backdrop", "src_", "proto_", "_source",
    "land_entry", "land_stepled", "planter", "shrub", "hedge", "tree", "fir_", "car_",
    "boundary", "driveway", "road", "potted", "plant", "vine", "foliage", "leaves",
    "lantern", "lamp_post", "palm", "balplant", "boulder", "vase", "bush", "flower", "pot",
    "fac_pier", "land_pier", "gate", "fence",
    "fern", "bollard", "plantersoil", "plantercurb",
)

_FOLIAGE_ONLY_TOKS = (
    "outertree", "herotree", "backdrop", "src_", "proto_", "_source",
    "shrub", "hedge", "tree", "fir_", "car_", "vine", "foliage", "leaves",
    "palm", "balplant", "boulder", "plant", "vase", "bush", "flower", "pot",
    "fern", "bollard", "plantersoil", "plantercurb",
)

_EXTERIOR_SITE_SKIP_TOKS = _FOLIAGE_ONLY_TOKS + (
    "land_ground", "sidewalk", "land_curb", "streetcurb", "ctx_curb", "sidewalkcurb", "roadcurb", "asphalt", "sidelawn", "road", "driveway", "boundary",
)

_CUTAWAY_FLOAT_SKIP_TOKS = (
    "roof", "fascia", "soffit", "rafter", "gutter", "parapet", "ceiling",
    "ceilbeam", "beam_", "_beam", "joist", "chandelier", "pendant",
    "light_pilaster", "light_arch", "walllamp", "rooftank", "solarheater",
    "pierlampframe", "piersconceframe", "lantern_frame", "cap", "dormer",
    "bim_pipe", "bim_eq_", "bim_conduit", "bim_mep",
    "-cove_", "pendcord", "pendshade", "linearlamp", "wirel", "wirer",
    "undercabled", "ctx_", "light_int-",
)

_XRAY_MEP_BG_SKIP = (
    "fac_pier", "land_pier", "gate", "fence", "lantern", "lamp_post", "courtyard",
    "entry", "planter", "potted", "rug", "chandelier", "pendant",
    "ceilbeam", "joist", "slat", "curtain", "mirror",
)


def _hex_rgba(hx: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    s = str(hx or "#FFFFFF").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        s = "CBD5E1"
    return (
        pow(int(s[0:2], 16) / 255.0, 2.2),
        pow(int(s[2:4], 16) / 255.0, 2.2),
        pow(int(s[4:6], 16) / 255.0, 2.2),
        float(alpha),
    )


def _make_pbr_mat(name: str, hex_c: str, *, roughness: float = 0.45, metallic: float = 0.0, emit_hex: str | None = None, emit_strength: float = 0.0):
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = _hex_rgba(hex_c)
        bsdf.inputs["Roughness"].default_value = roughness
        bsdf.inputs["Metallic"].default_value = metallic
        if emit_hex and "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = _hex_rgba(emit_hex)
        if emit_strength > 0.0 and "Emission Strength" in bsdf.inputs:
            bsdf.inputs["Emission Strength"].default_value = emit_strength
    return mat


def _make_glass_mat(name: str = "Tech_Glass", hex_c: str = "#BAE6FD", opacity: float = 0.30):
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.inputs["Fac"].default_value = float(opacity)
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = _hex_rgba(hex_c)
    bsdf.inputs["Roughness"].default_value = 0.15
    nt.links.new(tr.outputs["BSDF"], mix.inputs[1])
    nt.links.new(bsdf.outputs["BSDF"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def _make_xray_shell_mat(name: str = "Tech_XRay_Shell", hex_c: str = "#CBD5E1", opacity: float = 0.045):
    """Ultra-sheer constant-opacity ghost shell so stacked multi-wall rays remain crystal transparent."""
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.inputs["Fac"].default_value = float(opacity)
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = _hex_rgba(hex_c)
    bsdf.inputs["Roughness"].default_value = 0.70
    nt.links.new(tr.outputs["BSDF"], mix.inputs[1])
    nt.links.new(bsdf.outputs["BSDF"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def _make_flat_white_mat(name: str = "Tech_FlatWhite", hex_c: str = "#F8FAFC", emit_strength: float = 0.78):
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        rgba = _hex_rgba(hex_c)
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = 0.90
        if "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = rgba
        if "Emission Strength" in bsdf.inputs:
            bsdf.inputs["Emission Strength"].default_value = float(emit_strength)
    return mat


def _apply_technical_materials(arch_cols: list) -> None:
    """Replace all image-linked / pink-broken shaders with Consistent-Colors technical architectural clay."""
    mats = {
        "roof": _make_pbr_mat("Tech_RoofSlate", "#475569", roughness=0.65),
        "trim": _make_pbr_mat("Tech_TrimWhite", "#FAFAFA", roughness=0.55),
        "wall": _make_pbr_mat("Tech_Wall", "#F3F4F6", roughness=0.78),
        "floor": _make_pbr_mat("Tech_Floor", "#EAE6DF", roughness=0.70),
        "wc_floor": _make_pbr_mat("Tech_WCFloor", "#E2E8F0", roughness=0.55),
        "metal": _make_pbr_mat("Tech_DarkFrame", "#1E293B", roughness=0.38, metallic=0.35),
        "timber": _make_pbr_mat("Tech_TimberGate", "#92633D", roughness=0.55),
        "glass": _make_glass_mat("Tech_Glass", "#BAE6FD", opacity=0.30),
        "stair": _make_pbr_mat("Tech_StairOak", "#9C6B3F", roughness=0.48),
        "porcelain": _make_pbr_mat("Tech_Porcelain", "#FFFFFF", roughness=0.18),
        "chrome": _make_pbr_mat("Tech_Chrome", "#CBD5E1", roughness=0.18, metallic=0.88),
        "furn": _make_pbr_mat("Tech_Furniture", "#DDD6C7", roughness=0.72),
        "site": _make_pbr_mat("Tech_Site", "#E2E8F0", roughness=0.88),
    }
    for col in arch_cols:
        for obj in col.objects:
            if obj.type != "MESH" or not obj.data:
                continue
            nl = obj.name.lower()
            if any(k in nl for k in ("faucet", "showerhead", "handle", "knob", "arm")):
                m = mats["chrome"]
            elif any(k in nl for k in ("wcbowl", "wctank", "wcseat", "basin", "showercurb", "toilet", "sink")):
                m = mats["porcelain"]
            elif any(k in nl for k in ("glass", "windowpane", "showerglass", "glaz")):
                m = mats["glass"]
            elif any(k in nl for k in ("gateleaf", "doorleaf", "intdoorleaf", "woodpanel")):
                m = mats["timber"]
            elif any(k in nl for k in ("frame", "mullion", "jamb", "head", "lintel", "sill", "corbel", "rail", "baluster", "gate", "fence")):
                m = mats["metal"]
            elif any(k in nl for k in ("dormer", "cornice", "mold", "trim", "pilaster", "pilcap", "pilbase", "portico")):
                m = mats["trim"]
            elif any(k in nl for k in ("mansard", "roof")):
                m = mats["roof"]
            elif "riser" in nl:
                m = mats["wall"]
            elif any(k in nl for k in ("tread", "landing", "env_stair")) or ("int_stair" in nl and "rail" not in nl and "bal" not in nl):
                m = mats["stair"]
            elif "wc_floor" in nl:
                m = mats["wc_floor"]
            elif any(k in nl for k in ("floor", "tile", "paver", "deck", "rug")):
                m = mats["floor"]
            elif any(k in nl for k in ("sofa", "bed", "table", "chair", "cabinet", "island", "wardrobe", "desk", "slat", "headboard", "vanity", "bench", "kitbase", "kittall")):
                m = mats["furn"]
            elif any(k in nl for k in ("ground", "sidewalk", "curb", "asphalt", "lawn", "courtyard", "road")):
                m = mats["site"]
            else:
                m = mats["wall"]
            obj.data.materials.clear()
            obj.data.materials.append(m)


def _configure_optix_fast(scene, samples: int = 24) -> str:
    scene.render.engine = "CYCLES"
    backend = "CPU"
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        for ct in ("OPTIX", "CUDA", "NONE"):
            try:
                prefs.compute_device_type = ct
                prefs.get_devices()
                devs = [d for d in prefs.devices if d.type != "CPU"]
                if ct != "NONE" and devs:
                    for d in prefs.devices:
                        d.use = (d.type == ct)
                    scene.cycles.device = "GPU"
                    backend = ct
                    break
            except Exception:
                continue
        if backend == "CPU":
            scene.cycles.device = "CPU"
    except Exception:
        scene.cycles.device = "CPU"

    scene.cycles.samples = max(8, int(samples))
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.03
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        pass
    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 2
    scene.cycles.transmission_bounces = 6
    scene.cycles.transparent_max_bounces = 32
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    return backend


def _configure_freestyle(scene, *, enabled: bool = True, thickness: float = 0.95, color: tuple[float, float, float] = (0.07, 0.10, 0.15)) -> None:
    scene.render.use_freestyle = bool(enabled)
    for vl in scene.view_layers:
        vl.use_freestyle = bool(enabled)
        if not enabled:
            continue
        fs = vl.freestyle_settings
        fs.crease_angle = math.radians(134.0)
        ls = fs.linesets.get("TechInk") or fs.linesets.new("TechInk")
        ls.select_silhouette = True
        ls.select_crease = True
        ls.select_border = True
        ls.select_contour = True
        ls.select_external_contour = True
        ls.linestyle.color = color
        ls.linestyle.thickness = float(thickness)


def _apply_plan_color_materials(col, poche_plan) -> None:
    """Apply rich, glare-free Consistent Colors palette to temporary colored floorplan slice."""
    pm = {
        "wall": _make_pbr_mat("PlanC_Wall", "#EAECEF", roughness=0.82),
        "poche": poche_plan,
        "floor": _make_pbr_mat("PlanC_Floor", "#DED9CE", roughness=0.78),
        "rug": _make_pbr_mat("PlanC_Rug", "#C8BFB0", roughness=0.88),
        "wc_floor": _make_pbr_mat("PlanC_WCFloor", "#CBD5E1", roughness=0.65),
        "bed": _make_pbr_mat("PlanC_BedBlue", "#BFDBFE", roughness=0.75),
        "wood": _make_pbr_mat("PlanC_WoodFurn", "#D2BC9E", roughness=0.62),
        "seat": _make_pbr_mat("PlanC_Seating", "#B8AFA2", roughness=0.78),
        "stair": _make_pbr_mat("PlanC_StairOak", "#A47148", roughness=0.52),
        "door": _make_pbr_mat("PlanC_DoorLeaf", "#8C5E3C", roughness=0.52),
        "metal": _make_pbr_mat("PlanC_DarkFrame", "#334155", roughness=0.45),
        "porcelain": _make_pbr_mat("PlanC_Porcelain", "#F8FAFC", roughness=0.25),
        "glass": _make_glass_mat("PlanC_Glass", "#93C5FD", opacity=0.38),
    }
    poche_name = poche_plan.name if poche_plan else ""
    for obj in col.objects:
        if obj.type != "MESH" or not obj.data:
            continue
        nl = obj.name.lower()
        existing_poche = any(m and m.name == poche_name for m in obj.data.materials)
        if any(k in nl for k in ("wcbowl", "wctank", "wcseat", "basin", "showercurb")):
            m = pm["porcelain"]
        elif any(k in nl for k in ("glass", "showerglass", "windowpane", "glaz")):
            m = pm["glass"]
        elif any(k in nl for k in ("intdoorleaf", "doorleaf", "gateleaf")):
            m = pm["door"]
        elif any(k in nl for k in ("frame", "mullion", "jamb", "head", "rail", "bal", "handle", "knob")):
            m = pm["metal"]
        elif "stair" in nl or "tread" in nl or "landing" in nl:
            m = pm["stair"]
        elif "wc_floor" in nl:
            m = pm["wc_floor"]
        elif "rug" in nl:
            m = pm["rug"]
        elif any(k in nl for k in ("floor", "tile", "paver", "deck")):
            m = pm["floor"]
        elif any(k in nl for k in ("wardrobe", "nightstand", "desk", "kitbase", "kittall", "kitisland", "island", "counter", "diningtop", "coffeetable", "console", "vanity", "cabinet")):
            m = pm["wood"]
        elif any(k in nl for k in ("bedfront", "bedrear", "bed_", "_bed", "pillow", "mattress")):
            m = pm["bed"]
        elif any(k in nl for k in ("sofa", "armchair", "dinchair", "barstool", "chair", "bench")):
            m = pm["seat"]
        else:
            m = pm["wall"]
        if existing_poche and len(obj.data.materials) >= 2:
            obj.data.materials[0] = m
        else:
            obj.data.materials.clear()
            obj.data.materials.append(m)


def _set_white_studio_world(scene, strength: float = 0.50) -> None:
    world = bpy.data.worlds.get("DossierWhiteStudio") or bpy.data.worlds.new("DossierWhiteStudio")
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    bg.inputs["Strength"].default_value = float(strength)
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    scene.world = world
    scene.render.film_transparent = False
    try:
        scene.view_settings.view_transform = "Standard"
        scene.view_settings.exposure = 0.0
    except Exception:
        pass


def _set_studio_lighting(scene, key_sun, fill_sun, *, world_str: float, key_eng: float, key_ang_deg: float, fill_eng: float) -> None:
    if scene.world and scene.world.use_nodes:
        bg = scene.world.node_tree.nodes.get("Background")
        if bg:
            bg.inputs["Strength"].default_value = float(world_str)
    if key_sun:
        key_sun.energy = float(key_eng)
        key_sun.angle = math.radians(float(key_ang_deg))
    if fill_sun:
        fill_sun.energy = float(fill_eng)


def _add_tube_to_bm(bm: bmesh.types.BMesh, p1: Vector, p2: Vector, radius: float, segs: int = 8) -> None:
    vec = p2 - p1
    length = vec.length
    if length < 1e-4:
        return
    z_axis = vec.normalized()
    up = Vector((0.0, 0.0, 1.0)) if abs(z_axis.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    x_axis = up.cross(z_axis).normalized()
    y_axis = z_axis.cross(x_axis).normalized()
    ring0, ring1 = [], []
    for i in range(segs):
        ang = 2.0 * math.pi * i / segs
        off = (x_axis * math.cos(ang) + y_axis * math.sin(ang)) * radius
        ring0.append(bm.verts.new(p1 + off))
        ring1.append(bm.verts.new(p2 + off))
    for i in range(segs):
        ni = (i + 1) % segs
        bm.faces.new((ring0[i], ring0[ni], ring1[ni], ring1[i]))
    bm.faces.new(tuple(reversed(ring0)))
    bm.faces.new(tuple(ring1))


def _add_box_to_bm(bm: bmesh.types.BMesh, center: Vector, dims: Vector) -> None:
    res = bmesh.ops.create_cube(bm, size=1.0)
    verts = res["verts"]
    for v in verts:
        v.co.x = v.co.x * dims.x + center.x
        v.co.y = v.co.y * dims.y + center.y
        v.co.z = v.co.z * dims.z + center.z


def _add_sphere_to_bm(bm: bmesh.types.BMesh, center: Vector, radius: float, segs: int = 8) -> None:
    res = bmesh.ops.create_icosphere(bm, subdivisions=1 if segs <= 8 else 2, radius=max(1e-3, float(radius)))
    for v in res["verts"]:
        v.co += center


def _add_cyl_axis_to_bm(bm: bmesh.types.BMesh, center: Vector, radius: float, length: float, axis: str = "Z", segs: int = 16) -> None:
    from mathutils import Matrix

    res = bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=max(6, int(segs)),
        radius1=max(1e-3, float(radius)),
        radius2=max(1e-3, float(radius)),
        depth=max(1e-3, float(length)),
    )
    ax = axis.upper()
    rot_m = Matrix.Rotation(math.pi * 0.5, 3, "Y") if ax == "X" else (Matrix.Rotation(math.pi * 0.5, 3, "X") if ax == "Y" else None)
    for v in res["verts"]:
        if rot_m is not None:
            v.co = rot_m @ v.co
        v.co += center


def _add_valve_to_bm(bm: bmesh.types.BMesh, center: Vector) -> None:
    # Compact chrome angle valve within ~56mm envelope
    _add_cyl_axis_to_bm(bm, center, 0.017, 0.044, axis="X", segs=10)
    _add_cyl_axis_to_bm(bm, center + Vector((0.0, 0.0, 0.020)), 0.008, 0.024, axis="Z", segs=8)
    _add_box_to_bm(bm, center + Vector((0.0, 0.0, 0.032)), Vector((0.048, 0.012, 0.009)))


def _add_rooftank_to_bm(bm_inox: bmesh.types.BMesh, bm_frame: bmesh.types.BMesh, ctr: Vector, dims: Vector) -> None:
    along_x = dims.x >= dims.y
    length = max(0.55, dims.x if along_x else dims.y)
    cross = max(0.40, min(dims.y if along_x else dims.x, dims.z))
    rad = max(0.20, min(dims.x, dims.y, dims.z) * 0.40)
    tank_c = ctr + Vector((0.0, 0.0, dims.z * 0.14))
    _add_cyl_axis_to_bm(bm_inox, tank_c, rad, length * 0.94, axis="X" if along_x else "Y", segs=18)
    # Top manhole cap + end stub flanges
    _add_cyl_axis_to_bm(bm_inox, tank_c + Vector((0.0, 0.0, rad + 0.04)), min(0.18, rad * 0.36), 0.08, axis="Z", segs=12)
    off_end = Vector((length * 0.48, 0.0, -rad * 0.45)) if along_x else Vector((0.0, length * 0.48, -rad * 0.45))
    _add_cyl_axis_to_bm(bm_inox, tank_c + off_end, 0.04, 0.09, axis="X" if along_x else "Y", segs=10)
    _add_cyl_axis_to_bm(bm_inox, tank_c - off_end, 0.04, 0.09, axis="X" if along_x else "Y", segs=10)
    # 4 cradle legs below cylinder
    z_bot = ctr.z - dims.z * 0.5
    leg_h = max(0.16, (tank_c.z - rad * 0.6) - z_bot)
    for sa in (-0.32, 0.32):
        for sb in (-0.28, 0.28):
            lx = length * sa if along_x else cross * sb
            ly = cross * sb if along_x else length * sa
            _add_box_to_bm(bm_frame, Vector((ctr.x + lx, ctr.y + ly, z_bot + leg_h * 0.5)), Vector((0.05, 0.05, leg_h)))
    _add_box_to_bm(bm_frame, Vector((ctr.x, ctr.y, z_bot + 0.025)), Vector((dims.x * 0.85, dims.y * 0.85, 0.04)))


def _add_solar_heater_to_bm(bm_inox: bmesh.types.BMesh, bm_glass: bmesh.types.BMesh, bm_frame: bmesh.types.BMesh, ctr: Vector, dims: Vector) -> None:
    from mathutils import Matrix

    tank_r = max(0.16, min(dims.y, dims.z) * 0.26)
    z_bot = ctr.z - dims.z * 0.5
    z_top = ctr.z + dims.z * 0.5
    tank_c = Vector((ctr.x, ctr.y + dims.y * 0.26, z_top - tank_r - 0.02))
    _add_cyl_axis_to_bm(bm_inox, tank_c, tank_r, max(0.70, dims.x * 0.94), axis="X", segs=18)
    # 8 angled vacuum glass tubes
    tilt = math.radians(-30.0)
    rot_m = Matrix.Rotation(tilt, 3, "X")
    tube_len = max(0.55, dims.y * 0.82)
    tube_r = max(0.022, min(0.036, dims.x / 34.0))
    n_tubes = 8
    for ti in range(n_tubes):
        tx = ctr.x + ((ti / (n_tubes - 1)) - 0.5) * dims.x * 0.82
        tc = Vector((tx, ctr.y - dims.y * 0.06, ctr.z - dims.z * 0.04))
        res = bmesh.ops.create_cone(bm_glass, cap_ends=True, cap_tris=False, segments=8, radius1=tube_r, radius2=tube_r, depth=tube_len)
        for v in res["verts"]:
            v.co = (Matrix.Rotation(math.pi * 0.5, 3, "X") @ v.co)
            v.co = (rot_m @ v.co) + tc
    # Steel A-frame legs
    for sx in (-0.38, 0.38):
        lx = ctr.x + dims.x * sx
        _add_box_to_bm(bm_frame, Vector((lx, ctr.y + dims.y * 0.26, 0.5 * (z_bot + tank_c.z))), Vector((0.045, 0.045, max(0.25, tank_c.z - z_bot))))
        _add_box_to_bm(bm_frame, Vector((lx, ctr.y - dims.y * 0.36, z_bot + 0.14)), Vector((0.045, 0.045, 0.28)))
        _add_box_to_bm(bm_frame, Vector((lx, ctr.y, z_bot + 0.02)), Vector((0.045, dims.y * 0.78, 0.04)))


def _make_mm_converter(brief: dict[str, Any]):
    bt = (brief.get("bim_core") or {}).get("bim_transform") or {}
    src_mid_x = 0.5 * (float(bt.get("srcMinX", 0.0)) + float(bt.get("srcMaxX", 9.0)))
    src_mid_y = 0.5 * (float(bt.get("srcMinY", 3.0)) + float(bt.get("srcMaxY", 14.0)))
    dst_cx = float(bt.get("dstCenterX", 0.0))
    dst_cz = float(bt.get("dstCenterZ", 0.0))
    sx_r = float(bt.get("sx_r", 1.0))
    sz_r = float(bt.get("sz_r", 1.0))
    plinth_y = float(bt.get("plinthY", 0.2))

    def _conv(xmm: float, ymm: float, zmm: float = 0.0) -> Vector:
        wx = dst_cx + (float(xmm) / 1000.0 - src_mid_x) * sx_r
        wy = plinth_y + float(zmm) / 1000.0
        wz = dst_cz + (src_mid_y - float(ymm) / 1000.0) * sz_r
        return Vector((wx, -wz, wy))

    return _conv


def _finish_bm_obj(col, name: str, bm: bmesh.types.BMesh, mat) -> bpy.types.Object | None:
    if len(bm.verts) == 0:
        bm.free()
        return None
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    obj.data.materials.append(mat)
    col.objects.link(obj)
    return obj


def _build_bim_mep_collections(spec: dict[str, Any], brief: dict[str, Any], *, mm2bl_override=None) -> dict[str, Any]:
    mm2bl = mm2bl_override if mm2bl_override is not None else _make_mm_converter(brief)

    col_drain = bpy.data.collections.new("BIM_Dossier_Drainage")
    col_supply = bpy.data.collections.new("BIM_Dossier_Supply")
    col_elec = bpy.data.collections.new("BIM_Dossier_Elec")
    col_hvac = bpy.data.collections.new("BIM_Dossier_HVAC")
    for col in (col_drain, col_supply, col_elec, col_hvac):
        bpy.context.scene.collection.children.link(col)

    bms_drain: dict[str, bmesh.types.BMesh] = {}
    bms_supply: dict[str, bmesh.types.BMesh] = {}
    sys_colors: dict[str, str] = {}

    def _sys_bucket(sys_name: str):
        su = str(sys_name or "").upper()
        for key, (hx, _) in _SYS_COLORS.items():
            if key in su:
                is_drain = key in ("SOIL", "SEWER", "GREY", "RAIN", "VENT")
                return key, hx, is_drain
        return "CW", "#1D4ED8", False

    # Track endpoints per (is_drain, sys_key) bucket rounded to 10mm for clean molded elbows/tees
    ep_counts: dict[tuple[bool, str], dict[tuple[int, int, int], list[Any]]] = {}
    for r in spec.get("mep_runs") or []:
        p1m, p2m = r.get("start_mm"), r.get("end_mm")
        if not p1m or not p2m:
            continue
        k, hx, is_dr = _sys_bucket(r.get("system", ""))
        sys_colors[k] = hx
        target = bms_drain if is_dr else bms_supply
        bm = target.setdefault(k, bmesh.new())
        rad = max(0.032 if is_dr else 0.028, float(r.get("diameter_mm") or 25.0) / 1100.0)
        q1 = mm2bl(p1m[0], p1m[1], p1m[2] if len(p1m) > 2 else 0.0)
        q2 = mm2bl(p2m[0], p2m[1], p2m[2] if len(p2m) > 2 else 0.0)
        _add_tube_to_bm(bm, q1, q2, rad, segs=10)
        bdict = ep_counts.setdefault((is_dr, k), {})
        for qp in (q1, q2):
            key_pt = (int(round(qp.x * 100)), int(round(qp.y * 100)), int(round(qp.z * 100)))
            entry = bdict.get(key_pt)
            if entry is None:
                bdict[key_pt] = [1, rad, qp]
            else:
                entry[0] += 1
                if rad > entry[1]:
                    entry[1] = rad
    for (is_dr, k), bdict in ep_counts.items():
        bm = (bms_drain if is_dr else bms_supply).get(k)
        if not bm:
            continue
        for cnt, mrad, qp in bdict.values():
            if cnt >= 2:
                _add_sphere_to_bm(bm, qp, mrad * 1.16, segs=8)

    # Clean chrome angle valves / mixer tees ONLY at actual routed ANGLE_VALVE rough-in positions
    bm_valves = bmesh.new()
    for ft in spec.get("mep_fittings") or []:
        if str(ft.get("kind") or "").upper() == "ANGLE_VALVE":
            pm = ft.get("pos_mm") or []
            if len(pm) >= 3:
                _add_valve_to_bm(bm_valves, mm2bl(pm[0], pm[1], pm[2]))

    for k, bm in bms_drain.items():
        _finish_bm_obj(col_drain, f"DossierPipe_{k}", bm, _make_pbr_mat(f"Mat_Pipe_{k}", sys_colors[k], roughness=0.25, emit_hex=sys_colors[k], emit_strength=0.18))
    for k, bm in bms_supply.items():
        _finish_bm_obj(col_supply, f"DossierPipe_{k}", bm, _make_pbr_mat(f"Mat_Pipe_{k}", sys_colors[k], roughness=0.22, emit_hex=sys_colors[k], emit_strength=0.22))
    _finish_bm_obj(col_supply, "Dossier_FixtureValves_Supply", bm_valves, _make_pbr_mat("Mat_ChromeValve", "#E2E8F0", roughness=0.18, metallic=0.88))

    bm_eq_dr, bm_eq_sup = bmesh.new(), bmesh.new()
    bm_eq_inox, bm_eq_solar, bm_eq_frame, bm_eq_pump = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
    for eq in spec.get("mep_equipment") or []:
        pm = eq.get("pos_mm") or [0, 0, 0]
        sm = eq.get("size_mm") or [500, 500, 500]
        ctr = mm2bl(pm[0], pm[1], pm[2] if len(pm) > 2 else 0.0)
        dims = Vector((max(0.18, float(sm[0]) / 1000.0), max(0.18, float(sm[1]) / 1000.0), max(0.18, float(sm[2]) / 1000.0)))
        kind = str(eq.get("kind") or "").upper()
        if kind == "ROOF_TANK":
            _add_rooftank_to_bm(bm_eq_inox, bm_eq_frame, ctr, dims)
        elif kind == "SOLAR_HEATER":
            _add_solar_heater_to_bm(bm_eq_inox, bm_eq_solar, bm_eq_frame, ctr, dims)
        elif kind == "SEPTIC_TANK":
            _add_box_to_bm(bm_eq_dr, ctr, dims)
            # 2 baffle ribs + 2 raised manhole inspection collars
            for fx_b in (-0.17, 0.17):
                _add_box_to_bm(bm_eq_dr, ctr + Vector((dims.x * fx_b, 0.0, dims.z * 0.5 + 0.02)), Vector((0.05, dims.y * 0.96, 0.04)))
            for fx_m in (-0.28, 0.28):
                _add_cyl_axis_to_bm(bm_eq_frame, ctr + Vector((dims.x * fx_m, 0.0, dims.z * 0.5 + 0.05)), min(0.20, dims.y * 0.24), 0.10, axis="Z", segs=14)
        elif kind == "MANHOLE":
            r_mh = min(dims.x, dims.y) * 0.45
            _add_cyl_axis_to_bm(bm_eq_dr, ctr, r_mh, dims.z, axis="Z", segs=14)
            _add_cyl_axis_to_bm(bm_eq_frame, ctr + Vector((0.0, 0.0, dims.z * 0.5 + 0.03)), r_mh * 1.12, 0.06, axis="Z", segs=14)
        elif kind == "UNDERGROUND_TANK":
            _add_box_to_bm(bm_eq_sup, ctr, dims)
            _add_cyl_axis_to_bm(bm_eq_frame, ctr + Vector((0.0, 0.0, dims.z * 0.5 + 0.05)), min(0.24, min(dims.x, dims.y) * 0.22), 0.10, axis="Z", segs=14)
        elif kind in ("TRANSFER_PUMP", "BOOSTER_PUMP"):
            z_b = ctr.z - dims.z * 0.5
            _add_box_to_bm(bm_eq_frame, Vector((ctr.x, ctr.y, z_b + 0.025)), Vector((dims.x * 0.92, dims.y * 0.72, 0.05)))
            _add_cyl_axis_to_bm(bm_eq_pump, Vector((ctr.x - dims.x * 0.12, ctr.y, z_b + 0.15)), min(0.11, dims.y * 0.30), max(0.20, dims.x * 0.48), axis="X", segs=14)
            _add_cyl_axis_to_bm(bm_eq_pump, Vector((ctr.x + dims.x * 0.22, ctr.y, z_b + 0.16)), min(0.12, dims.y * 0.32), 0.11, axis="X", segs=14)
            _add_cyl_axis_to_bm(bm_eq_inox, Vector((ctr.x + dims.x * 0.22, ctr.y, z_b + 0.29)), 0.038, 0.10, axis="Z", segs=10)
        elif kind == "WATER_HEATER_WC":
            along_x = dims.x >= dims.y
            r_wh = min(dims.y, dims.z) * 0.44 if along_x else min(dims.x, dims.z) * 0.44
            _add_cyl_axis_to_bm(bm_eq_inox, ctr, r_wh, max(dims.x, dims.y) * 0.94, axis="X" if along_x else "Y", segs=16)
            _add_cyl_axis_to_bm(bm_eq_sup, ctr, r_wh * 1.03, 0.05, axis="X" if along_x else "Y", segs=16)
        else:
            _add_box_to_bm(bm_eq_sup, ctr, dims)
    _finish_bm_obj(col_drain, "Dossier_Eq_Drain", bm_eq_dr, _make_pbr_mat("Mat_EqDrain", "#7C3AED", roughness=0.35))
    _finish_bm_obj(col_supply, "Dossier_Eq_Supply", bm_eq_sup, _make_pbr_mat("Mat_EqSupply", "#0EA5E9", roughness=0.28, metallic=0.25))
    _finish_bm_obj(col_supply, "Dossier_Eq_Inox", bm_eq_inox, _make_pbr_mat("Mat_TankInox", "#CBD5E1", roughness=0.24, metallic=0.82))
    _finish_bm_obj(col_supply, "Dossier_Eq_SolarGlass", bm_eq_solar, _make_pbr_mat("Mat_SolarGlass", "#1E3A5F", roughness=0.14, metallic=0.18))
    _finish_bm_obj(col_supply, "Dossier_Eq_Pump", bm_eq_pump, _make_pbr_mat("Mat_PumpOrange", "#EA580C", roughness=0.32, metallic=0.35))
    _finish_bm_obj(col_supply, "Dossier_Eq_Frames", bm_eq_frame, _make_pbr_mat("Mat_EqSteel", "#475569", roughness=0.38, metallic=0.60))

    # Pre-index walls per storey to align switch/outlet faceplates cleanly along host wall
    walls_by_st: dict[str, list[tuple[bool, float, float, float]]] = {}
    for wl in spec.get("walls") or []:
        wsid = str(wl.get("storey_id") or "")
        s_m, e_m = wl.get("start_mm"), wl.get("end_mm")
        if not s_m or not e_m:
            continue
        horiz = abs(float(e_m[1]) - float(s_m[1])) <= abs(float(e_m[0]) - float(s_m[0]))
        if horiz:
            walls_by_st.setdefault(wsid, []).append((True, 0.5 * (float(s_m[1]) + float(e_m[1])), min(float(s_m[0]), float(e_m[0])), max(float(s_m[0]), float(e_m[0]))))
        else:
            walls_by_st.setdefault(wsid, []).append((False, 0.5 * (float(s_m[0]) + float(e_m[0])), min(float(s_m[1]), float(e_m[1])), max(float(s_m[1]), float(e_m[1]))))

    def _is_horiz_wall_near(wsid: str, xmm: float, ymm: float) -> bool:
        best_d, best_h = 1e9, True
        for horiz, cv, a0, a1 in walls_by_st.get(wsid, ()):
            if horiz and a0 - 250.0 <= xmm <= a1 + 250.0:
                dd = abs(ymm - cv)
            elif (not horiz) and a0 - 250.0 <= ymm <= a1 + 250.0:
                dd = abs(xmm - cv)
            else:
                continue
            if dd < best_d:
                best_d, best_h = dd, horiz
        return best_h

    bm_led, bm_led_trim, bm_sw, bm_sw_acc, bm_panel, bm_panel_door, bm_cond = (
        bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
    )
    for dv in spec.get("elec_devices") or []:
        pm = dv.get("pos_mm") or []
        if len(pm) < 2:
            continue
        pz = float(pm[2]) if len(pm) > 2 else 2800.0
        pt = mm2bl(pm[0], pm[1], pz)
        k_u = str(dv.get("kind") or "").upper()
        if "LED" in k_u or "LIGHT" in k_u or "LAMP" in k_u:
            _add_cyl_axis_to_bm(bm_led_trim, pt, 0.095, 0.022, axis="Z", segs=16)
            _add_cyl_axis_to_bm(bm_led, pt - Vector((0.0, 0.0, 0.004)), 0.072, 0.024, axis="Z", segs=16)
        else:
            on_h = _is_horiz_wall_near(str(dv.get("storey_id") or ""), float(pm[0]), float(pm[1]))
            fp_dims = Vector((0.095, 0.032, 0.115)) if on_h else Vector((0.032, 0.095, 0.115))
            rk_dims = Vector((0.048, 0.044, 0.056)) if on_h else Vector((0.044, 0.048, 0.056))
            _add_box_to_bm(bm_sw, pt, fp_dims)
            _add_box_to_bm(bm_sw_acc, pt, rk_dims)
    for ep in spec.get("elec_panels") or []:
        pm = ep.get("pos_mm") or []
        if len(pm) >= 2:
            pz_p = float(pm[2]) if len(pm) > 2 else 1550.0
            pt_p = mm2bl(pm[0], pm[1], pz_p)
            on_h = _is_horiz_wall_near(str(ep.get("storey_id") or ""), float(pm[0]), float(pm[1]))
            if on_h:
                _add_box_to_bm(bm_panel, pt_p, Vector((0.44, 0.16, 0.60)))
                _add_box_to_bm(bm_panel_door, pt_p + Vector((0.0, -0.088, 0.0)), Vector((0.38, 0.022, 0.52)))
                _add_box_to_bm(bm_panel, pt_p + Vector((0.0, -0.102, 0.19)), Vector((0.34, 0.012, 0.045)))
            else:
                _add_box_to_bm(bm_panel, pt_p, Vector((0.16, 0.44, 0.60)))
                _add_box_to_bm(bm_panel_door, pt_p + Vector((0.088, 0.0, 0.0)), Vector((0.022, 0.38, 0.52)))
                _add_box_to_bm(bm_panel, pt_p + Vector((0.102, 0.0, 0.19)), Vector((0.012, 0.34, 0.045)))
            for gx_c in (-0.12, 0.0, 0.12):
                off_c = Vector((gx_c, 0.0, 0.32)) if on_h else Vector((0.0, gx_c, 0.32))
                _add_cyl_axis_to_bm(bm_panel_door, pt_p + off_c, 0.018, 0.06, axis="Z", segs=8)
                _add_cyl_axis_to_bm(bm_panel_door, pt_p - off_c, 0.018, 0.06, axis="Z", segs=8)
    for er in spec.get("elec_runs") or []:
        p1m, p2m = er.get("start_mm"), er.get("end_mm")
        if p1m and p2m:
            _add_tube_to_bm(
                bm_cond,
                mm2bl(p1m[0], p1m[1], p1m[2] if len(p1m) > 2 else 2800.0),
                mm2bl(p2m[0], p2m[1], p2m[2] if len(p2m) > 2 else 2800.0),
                0.028,
                segs=6,
            )
    _finish_bm_obj(col_elec, "Dossier_Elec_Lights", bm_led, _make_pbr_mat("Mat_ElecLED", "#F59E0B", roughness=0.2, emit_hex="#FDE047", emit_strength=4.5))
    _finish_bm_obj(col_elec, "Dossier_Elec_LightTrims", bm_led_trim, _make_pbr_mat("Mat_ElecLEDTrim", "#E2E8F0", roughness=0.32, metallic=0.25))
    _finish_bm_obj(col_elec, "Dossier_Elec_SwitchesSockets", bm_sw, _make_pbr_mat("Mat_ElecPlate", "#F8FAFC", roughness=0.28))
    _finish_bm_obj(col_elec, "Dossier_Elec_SwitchAccents", bm_sw_acc, _make_pbr_mat("Mat_ElecSwitch", "#1D4ED8", roughness=0.25))
    _finish_bm_obj(col_elec, "Dossier_Elec_Panels", bm_panel, _make_pbr_mat("Mat_ElecPanel", "#DC2626", roughness=0.28))
    _finish_bm_obj(col_elec, "Dossier_Elec_PanelDoors", bm_panel_door, _make_pbr_mat("Mat_ElecPanelDoor", "#E2E8F0", roughness=0.32, metallic=0.45))
    _finish_bm_obj(col_elec, "Dossier_Elec_Conduits", bm_cond, _make_pbr_mat("Mat_ElecConduit", "#EA580C", roughness=0.30, emit_hex="#EA580C", emit_strength=0.30))

    hv = spec.get("hvac_system") or {}
    bm_idu, bm_idu_acc, bm_odu, bm_odu_grille, bm_cop, bm_cnd = (
        bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
    )
    for idu in hv.get("indoor_units") or []:
        pm = idu.get("pos_mm") or [0, 0, 2600]
        cp = mm2bl(pm[0], pm[1], pm[2])
        # Split-AC indoor unit: light shell + lower chamfered discharge lip + recessed dark louver + blue status strip
        _add_box_to_bm(bm_idu, cp, Vector((0.88, 0.22, 0.27)))
        _add_box_to_bm(bm_idu, cp + Vector((0.0, -0.02, -0.13)), Vector((0.84, 0.18, 0.04)))
        _add_box_to_bm(bm_odu_grille, cp + Vector((0.0, -0.105, -0.10)), Vector((0.76, 0.032, 0.055)))
        _add_box_to_bm(bm_idu_acc, cp + Vector((0.0, -0.114, 0.06)), Vector((0.68, 0.012, 0.026)))
    for odu in hv.get("outdoor_units") or []:
        pm = odu.get("pos_mm") or [0, 0, 500]
        cp = mm2bl(pm[0], pm[1], pm[2])
        # Condenser cabinet + protruding circular fan shroud + side valve cover + louver ribs + twin mounting feet
        _add_box_to_bm(bm_odu, cp, Vector((0.84, 0.34, 0.58)))
        _add_cyl_axis_to_bm(bm_odu_grille, cp + Vector((-0.14, -0.18, 0.02)), 0.20, 0.048, axis="Y", segs=18)
        _add_box_to_bm(bm_odu_grille, cp + Vector((0.26, -0.175, 0.02)), Vector((0.20, 0.026, 0.44)))
        _add_box_to_bm(bm_odu_grille, cp + Vector((0.44, 0.02, -0.04)), Vector((0.06, 0.14, 0.22)))
        for z_l in (-0.12, -0.04, 0.04, 0.12):
            _add_box_to_bm(bm_odu_grille, cp + Vector((-0.14, -0.208, z_l)), Vector((0.36, 0.012, 0.014)))
        for fx_f in (-0.30, 0.30):
            _add_box_to_bm(bm_odu_grille, cp + Vector((fx_f, 0.0, -0.31)), Vector((0.08, 0.38, 0.04)))
    for cr in hv.get("copper_runs") or []:
        _add_tube_to_bm(bm_cop, mm2bl(*cr["start_mm"][:3]), mm2bl(*cr["end_mm"][:3]), 0.030, segs=8)
    for dr in hv.get("condensate_runs") or []:
        _add_tube_to_bm(bm_cnd, mm2bl(*dr["start_mm"][:3]), mm2bl(*dr["end_mm"][:3]), 0.024, segs=8)
    _finish_bm_obj(col_hvac, "Dossier_HVAC_IDU", bm_idu, _make_pbr_mat("Mat_HVAC_IDU", "#EFF6FF", roughness=0.22))
    _finish_bm_obj(col_hvac, "Dossier_HVAC_IDU_Accent", bm_idu_acc, _make_pbr_mat("Mat_HVAC_IDUAcc", "#1D4ED8", roughness=0.24))
    _finish_bm_obj(col_hvac, "Dossier_HVAC_ODU", bm_odu, _make_pbr_mat("Mat_HVAC_ODU", "#CBD5E1", roughness=0.35, metallic=0.40))
    _finish_bm_obj(col_hvac, "Dossier_HVAC_Grilles", bm_odu_grille, _make_pbr_mat("Mat_HVAC_Grille", "#1E293B", roughness=0.42, metallic=0.35))
    _finish_bm_obj(col_hvac, "Dossier_HVAC_Copper", bm_cop, _make_pbr_mat("Mat_HVAC_Cop", "#15803D", roughness=0.25, emit_hex="#16A34A", emit_strength=0.28))
    _finish_bm_obj(col_hvac, "Dossier_HVAC_Cond", bm_cnd, _make_pbr_mat("Mat_HVAC_Cond", "#0284C7", roughness=0.25, emit_hex="#0EA5E9", emit_strength=0.28))

    return {
        "drain": col_drain,
        "supply": col_supply,
        "elec": col_elec,
        "hvac": col_hvac,
        "mm2bl": mm2bl,
    }


def _point_cam(cam_obj, pos_bl: tuple[float, float, float], tgt_bl: tuple[float, float, float], *, lens_mm: float = 42.0, ortho: bool = False, ortho_scale: float = 10.0, sensor_fit: str = "AUTO") -> None:
    cam_obj.data.type = "ORTHO" if ortho else "PERSP"
    cam_obj.data.ortho_scale = float(ortho_scale)
    cam_obj.data.lens = float(lens_mm)
    cam_obj.data.sensor_fit = sensor_fit
    cam_obj.data.shift_y = 0.0
    cam_obj.data.dof.use_dof = False
    cam_obj.location = Vector(pos_bl)
    direction = Vector(tgt_bl) - Vector(pos_bl)
    if direction.length < 1e-4:
        cam_obj.rotation_euler = (0.0, 0.0, 0.0)
    else:
        cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    bpy.context.view_layer.update()


def _proj_uv(scene, cam_obj, pt_bl: Vector) -> tuple[float, float]:
    co = world_to_camera_view(scene, cam_obj, pt_bl)
    return (round(float(co.x), 5), round(float(co.y), 5))


def _write_view_meta(out_dir: str, view_name: str, res_x: int, res_y: int, payload: dict[str, Any]) -> None:
    data = {"view": view_name, "width_px": int(res_x), "height_px": int(res_y), **payload}
    with open(os.path.join(out_dir, f"{view_name}.meta.json"), "w", encoding="utf-8") as mf:
        json.dump(data, mf, ensure_ascii=False, indent=2)


def _sanitize_scene_2d_3d_parity(arch_cols: list, spec: dict[str, Any], mm2bl) -> None:
    """Enforce Single-Owner Zone Contract & exact 2D swing_dir/hinge_side in memory (never mutates scene.blend on disk)."""
    int_door_ids = {
        o.name[len("IntDoorLeaf_"):]
        for col in arch_cols
        for o in col.objects
        if o.type == "MESH" and o.name.startswith("IntDoorLeaf_")
    }
    has_env_wc = any(
        o.type == "MESH" and "env_intwc" in o.name.lower()
        for col in arch_cols
        for o in col.objects
    )
    has_int_stair = any(
        o.type == "MESH" and "int_stair" in o.name.lower()
        for col in arch_cols
        for o in col.objects
    )
    for col in arch_cols:
        for obj in col.objects:
            if obj.type != "MESH":
                continue
            nl = obj.name.lower()
            if any(k in nl for k in ("fac_intdoorleaf_", "fac_intdoorframe_", "fac_intdoorknob_")):
                parts = obj.name.split("_", 3)
                did = parts[3] if len(parts) >= 4 else ""
                if not int_door_ids or did in int_door_ids:
                    obj.hide_render = True
            elif has_env_wc and nl.startswith("intpart_") and ("wc-side" in nl or "wc-back" in nl):
                obj.hide_render = True
            elif has_int_stair and (nl.startswith("env_stair") or nl.startswith("bim_stair")):
                obj.hide_render = True

    walls_by_id = {str(w.get("id")): w for w in (spec.get("walls") or []) if w.get("id")}
    storeys_elev = {str(s.get("id")): float(s.get("elevation_mm") or 0.0) for s in (spec.get("storeys") or []) if s.get("id")}
    ang_rad = math.radians(38.0)

    for op in (spec.get("openings") or []):
        if str(op.get("kind") or "").lower() != "door":
            continue
        did = str(op.get("id") or "")
        leaf = bpy.data.objects.get(f"IntDoorLeaf_{did}")
        w = walls_by_id.get(str(op.get("host_wall_id") or ""))
        if leaf is None or leaf.type != "MESH" or not w:
            continue
        sid = str(op.get("storey_id") or w.get("storey_id") or "F1")
        z_fl = storeys_elev.get(sid, 0.0)
        ws = w.get("start_mm") or [0.0, 0.0]
        we = w.get("end_mm") or [0.0, 0.0]
        dx_m, dy_m = float(we[0]) - float(ws[0]), float(we[1]) - float(ws[1])
        L_m = math.hypot(dx_m, dy_m)
        if L_m < 100.0:
            continue
        ux2, uy2 = dx_m / L_m, dy_m / L_m
        off_m = float(op.get("offset_mm") or 0.0)
        ow_m = float(op.get("width_mm") or 900.0)
        oh_m = max(1.85, float(op.get("height_mm") or 2150.0) / 1000.0 - 0.04)
        hs = str(op.get("hinge_side") or "start").lower()
        sw = str(op.get("swing_dir") or "in_pos")
        hx_m = float(ws[0]) + ux2 * (off_m if hs != "end" else (off_m + ow_m))
        hy_m = float(ws[1]) + uy2 * (off_m if hs != "end" else (off_m + ow_m))
        t_x, t_y = (ux2, uy2) if hs != "end" else (-ux2, -uy2)
        s_eff = sw if hs != "end" else ("in_neg" if sw == "in_pos" else "in_pos")
        nx2, ny2 = (-t_y, t_x) if s_eff == "in_pos" else (t_y, -t_x)

        jamb_in_x = hx_m + t_x * 40.0
        jamb_in_y = hy_m + t_y * 40.0
        hinge_b = mm2bl(jamb_in_x, jamb_in_y, z_fl)
        closed_b = mm2bl(jamb_in_x + t_x * (ow_m - 80.0), jamb_in_y + t_y * (ow_m - 80.0), z_fl)
        open_b = mm2bl(jamb_in_x + nx2 * (ow_m - 80.0), jamb_in_y + ny2 * (ow_m - 80.0), z_fl)
        v_closed = (closed_b - hinge_b).xy
        v_open = (open_b - hinge_b).xy
        if v_closed.length < 1e-4 or v_open.length < 1e-4:
            continue
        dir_xy = (v_closed.normalized() * math.cos(ang_rad) + v_open.normalized() * math.sin(ang_rad)).normalized()
        n_xy = Vector((-dir_xy.y, dir_xy.x))
        leaf_len = max(0.50, ow_m / 1000.0 - 0.08)
        half_t = 0.021
        p_a = hinge_b.xy
        p_b = p_a + dir_xy * leaf_len

        bm = bmesh.new()
        z0, z1 = hinge_b.z, hinge_b.z + oh_m
        pts_bot = [p_a - n_xy * half_t, p_b - n_xy * half_t, p_b + n_xy * half_t, p_a + n_xy * half_t]
        v_b = [bm.verts.new((pt.x, pt.y, z0)) for pt in pts_bot]
        v_t = [bm.verts.new((pt.x, pt.y, z1)) for pt in pts_bot]
        bm.faces.new(tuple(reversed(v_b)))
        bm.faces.new(tuple(v_t))
        for idx_f in range(4):
            ni = (idx_f + 1) % 4
            bm.faces.new((v_b[idx_f], v_b[ni], v_t[ni], v_t[idx_f]))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        leaf.matrix_world.identity()
        bm.to_mesh(leaf.data)
        bm.free()
        leaf.data.update()

        handle = bpy.data.objects.get(f"IntDoorHandle_{did}")
        if handle and handle.type == "MESH":
            hc = p_a + dir_xy * (leaf_len - 0.09)
            bm_h = bmesh.new()
            hz0, hz1 = z0 + 1.00, z0 + 1.035
            hpts = [
                hc - dir_xy * 0.055 - n_xy * 0.045,
                hc + dir_xy * 0.055 - n_xy * 0.045,
                hc + dir_xy * 0.055 + n_xy * 0.045,
                hc - dir_xy * 0.055 + n_xy * 0.045,
            ]
            hb = [bm_h.verts.new((pt.x, pt.y, hz0)) for pt in hpts]
            ht = [bm_h.verts.new((pt.x, pt.y, hz1)) for pt in hpts]
            bm_h.faces.new(tuple(reversed(hb)))
            bm_h.faces.new(tuple(ht))
            for idx_f in range(4):
                ni = (idx_f + 1) % 4
                bm_h.faces.new((hb[idx_f], hb[ni], ht[ni], ht[idx_f]))
            bmesh.ops.recalc_face_normals(bm_h, faces=bm_h.faces)
            handle.matrix_world.identity()
            bm_h.to_mesh(handle.data)
            bm_h.free()
            handle.data.update()

    bpy.context.view_layer.update()


def _world_z_bounds(obj) -> tuple[float, float]:
    me = getattr(obj, "data", None)
    if me and getattr(me, "vertices", None) and 0 < len(me.vertices) <= 8192:
        mw = obj.matrix_world
        zs = [(mw @ v.co).z for v in me.vertices]
        return (min(zs), max(zs))
    wcs = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    if not wcs:
        return (0.0, 0.0)
    zs = [v.z for v in wcs]
    return (min(zs), max(zs))


def _world_xy_bounds(obj) -> tuple[float, float, float, float]:
    me = getattr(obj, "data", None)
    if me and getattr(me, "vertices", None) and 0 < len(me.vertices) <= 8192:
        mw = obj.matrix_world
        pts = [mw @ v.co for v in me.vertices]
        return (min(v.x for v in pts), max(v.x for v in pts), min(v.y for v in pts), max(v.y for v in pts))
    wcs = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    if not wcs:
        return (0.0, 0.0, 0.0, 0.0)
    xs = [v.x for v in wcs]
    ys = [v.y for v in wcs]
    return (min(xs), max(xs), min(ys), max(ys))


def _slice_objects_into_temp(
    src_collections: list,
    z_lo: float | None,
    z_hi: float | None,
    *,
    skip_tokens: tuple[str, ...] = (),
    xy_clip: tuple[float, float, float, float] | None = None,
    strict_box_clip: tuple[float, float, float, float] | None = None,
    hide_names_matching: tuple[str, ...] = (),
    frosted_names_matching: tuple[str, ...] = (),
    xray_mat=None,
    poche_mat=None,
    z_shift: float = 0.0,
) -> tuple[bpy.types.Collection, list[bpy.types.Object]]:
    tmp_col = bpy.data.collections.new("DossierTmpSlice")
    bpy.context.scene.collection.children.link(tmp_col)
    created: list[bpy.types.Object] = []

    clip_box = strict_box_clip or xy_clip
    for src_c in src_collections:
        for obj in list(src_c.objects):
            if obj.type != "MESH" or not obj.data or obj.hide_render:
                continue
            nl = obj.name.lower()
            if skip_tokens and any(tok in nl for tok in skip_tokens):
                continue
            if hide_names_matching and any(tok in nl for tok in hide_names_matching):
                continue
            if nl.startswith("bim_pipe_"):
                continue
            if src_c.name in ("Sov_LandscapeInterior", "Sov_Interior") and len(obj.data.edges) > 4500:
                continue

            mz0, mz1 = _world_z_bounds(obj)
            if z_hi is not None and mz0 >= z_hi - 0.02:
                continue
            if z_lo is not None and mz1 <= z_lo + 0.02:
                continue
            ox0, ox1, oy0, oy1 = _world_xy_bounds(obj)
            if clip_box is not None:
                cx0, cx1, cy0, cy1 = clip_box
                if ox1 < cx0 + 0.01 or ox0 > cx1 - 0.01 or oy1 < cy0 + 0.01 or oy0 > cy1 - 0.01:
                    continue

            dup_mesh = obj.data.copy()
            dup = bpy.data.objects.new(f"Tmp_{obj.name}", dup_mesh)
            dup.matrix_world = obj.matrix_world.copy()
            tmp_col.objects.link(dup)
            created.append(dup)

            is_frosted = bool(frosted_names_matching and (frosted_names_matching == ("__ALL_ARCH__",) or any(tok in nl for tok in frosted_names_matching)))
            if xray_mat and is_frosted:
                dup_mesh.materials.clear()
                dup_mesh.materials.append(xray_mat)
                dup.visible_shadow = False

            need_cut_top = z_hi is not None and mz1 > z_hi + 0.015
            need_cut_bot = z_lo is not None and mz0 < z_lo - 0.015
            need_cut_xy = strict_box_clip is not None and (
                ox0 < strict_box_clip[0] - 0.01
                or ox1 > strict_box_clip[1] + 0.01
                or oy0 < strict_box_clip[2] - 0.01
                or oy1 > strict_box_clip[3] + 0.01
            )
            if need_cut_top or need_cut_bot or need_cut_xy:
                bm = bmesh.new()
                bm.from_mesh(dup_mesh)
                mw = dup.matrix_world.copy()
                bm.transform(mw)

                def _bisect(p_co, p_no, cap_it: bool = False):
                    res = bmesh.ops.bisect_plane(
                        bm,
                        geom=list(bm.verts) + list(bm.edges) + list(bm.faces),
                        dist=0.0005,
                        plane_co=p_co,
                        plane_no=p_no,
                        clear_outer=True,
                    )
                    if cap_it and poche_mat and (not is_frosted):
                        cut_e = [g for g in res.get("geom_cut", []) if isinstance(g, bmesh.types.BMEdge)]
                        if cut_e:
                            if poche_mat.name not in [m.name for m in dup_mesh.materials if m]:
                                dup_mesh.materials.append(poche_mat)
                            cap_idx = len(dup_mesh.materials) - 1
                            try:
                                cap = bmesh.ops.edgeloop_fill(bm, edges=cut_e)
                                for f in cap.get("faces", []):
                                    f.material_index = cap_idx
                            except Exception:
                                pass

                if need_cut_top:
                    _bisect((0.0, 0.0, float(z_hi)), (0.0, 0.0, 1.0), cap_it=(not is_frosted and "dossierpipe" not in nl))
                if need_cut_bot:
                    _bisect((0.0, 0.0, float(z_lo)), (0.0, 0.0, -1.0))
                if need_cut_xy and strict_box_clip is not None:
                    sx0, sx1, sy0, sy1 = strict_box_clip
                    if ox0 < sx0 - 0.01:
                        _bisect((sx0, 0.0, 0.0), (-1.0, 0.0, 0.0))
                    if ox1 > sx1 + 0.01:
                        _bisect((sx1, 0.0, 0.0), (1.0, 0.0, 0.0))
                    if oy0 < sy0 - 0.01:
                        _bisect((0.0, sy0, 0.0), (0.0, -1.0, 0.0))
                    if oy1 > sy1 + 0.01:
                        _bisect((0.0, sy1, 0.0), (0.0, 1.0, 0.0))

                if len(bm.verts) > 0:
                    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
                    bm.transform(mw.inverted())
                    bm.to_mesh(dup_mesh)
                else:
                    dup_mesh.clear_geometry()
                bm.free()

            if abs(z_shift) > 1e-4:
                dup.location.z += float(z_shift)

    return tmp_col, created


def _cleanup_temp(tmp_col) -> None:
    if not tmp_col:
        return
    for obj in list(tmp_col.objects):
        me = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if me and me.users == 0:
            bpy.data.meshes.remove(me)
    bpy.data.collections.remove(tmp_col)


def _flatten_rgba_on_white(rgba_path: str) -> None:
    """Composite a transparent RGBA PNG over pure white (#FFFFFF) using numpy + bpy.data.images."""
    im = bpy.data.images.load(rgba_path, check_existing=False)
    try:
        w, h = int(im.size[0]), int(im.size[1])
        if w <= 0 or h <= 0:
            return
        px = np.empty(w * h * 4, dtype=np.float32)
        im.pixels.foreach_get(px)
        arr = px.reshape((h, w, 4))
        a = np.clip(arr[..., 3:4], 0.0, 1.0)
        rgb = np.clip(arr[..., :3] * a + 1.0 * (1.0 - a), 0.0, 1.0)
        out = np.ones((h, w, 4), dtype=np.float32)
        out[..., :3] = rgb
        im_out = bpy.data.images.new("_tmp_flat", width=w, height=h, alpha=False)
        tmp_path = f"{rgba_path}.tmp.{os.getpid()}.png"
        try:
            im_out.pixels.foreach_set(out.ravel())
            im_out.filepath_raw = tmp_path
            im_out.file_format = "PNG"
            im_out.save()
            os.replace(tmp_path, rgba_path)
        finally:
            if os.path.isfile(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            bpy.data.images.remove(im_out)
    finally:
        bpy.data.images.remove(im)


def _composite_two_layer_white(bg_path: str, fg_path: str, out_path: str, bg_fade: float = 0.45) -> None:
    """Composite faint architectural linework BG (faded by bg_fade) + 100% solid MEP FG onto pure white."""
    im_bg = bpy.data.images.load(bg_path, check_existing=False)
    im_fg = bpy.data.images.load(fg_path, check_existing=False)
    try:
        w, h = int(im_fg.size[0]), int(im_fg.size[1])
        buf_bg = np.empty(w * h * 4, dtype=np.float32)
        buf_fg = np.empty(w * h * 4, dtype=np.float32)
        im_bg.pixels.foreach_get(buf_bg)
        im_fg.pixels.foreach_get(buf_fg)
        bg = buf_bg.reshape((h, w, 4))
        fg = buf_fg.reshape((h, w, 4))

        out_rgb = np.ones((h, w, 3), dtype=np.float32)
        a_bg = np.clip(bg[..., 3:4] * float(bg_fade), 0.0, 1.0)
        out_rgb = bg[..., :3] * a_bg + out_rgb * (1.0 - a_bg)
        a_fg = np.clip(fg[..., 3:4], 0.0, 1.0)
        out_rgb = np.clip(fg[..., :3] * a_fg + out_rgb * (1.0 - a_fg), 0.0, 1.0)

        out = np.ones((h, w, 4), dtype=np.float32)
        out[..., :3] = out_rgb
        im_out = bpy.data.images.new("_tmp_comp", width=w, height=h, alpha=False)
        tmp_path = f"{out_path}.tmp.{os.getpid()}.png"
        try:
            im_out.pixels.foreach_set(out.ravel())
            im_out.filepath_raw = tmp_path
            im_out.file_format = "PNG"
            im_out.save()
            os.replace(tmp_path, out_path)
        finally:
            if os.path.isfile(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            bpy.data.images.remove(im_out)
    finally:
        bpy.data.images.remove(im_bg)
        bpy.data.images.remove(im_fg)


def _render_scene_only(
    scene,
    active_cols: list,
    filepath: str,
    res_x: int,
    res_y: int,
    *,
    transparent_bg: bool = True,
    flatten_white: bool = True,
    samples: int | None = None,
) -> None:
    all_cols = list(bpy.data.collections)
    prev = [(c, c.hide_render) for c in all_cols]
    prev_trans = bool(scene.render.film_transparent)
    prev_samp = int(scene.cycles.samples)
    active_ids = {id(c) for c in active_cols}
    try:
        for c in all_cols:
            c.hide_render = id(c) not in active_ids
        scene.render.film_transparent = bool(transparent_bg)
        if samples is not None:
            scene.cycles.samples = max(4, int(samples))
        scene.render.resolution_x = int(res_x)
        scene.render.resolution_y = int(res_y)
        scene.render.filepath = filepath
        bpy.ops.render.render(write_still=True)
        if transparent_bg and flatten_white and os.path.isfile(filepath):
            _flatten_rgba_on_white(filepath)
    finally:
        scene.render.film_transparent = prev_trans
        scene.cycles.samples = prev_samp
        for c, h in prev:
            c.hide_render = h


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--brief", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--views", default="all")
    ap.add_argument("--samples", type=int, default=20)
    ap.add_argument("--wcs-json", default="[]")
    ap.add_argument("--stairs-json", default="[]")
    ap.add_argument("--build-from-spec", action="store_true")
    ap.add_argument("--rev-dir", default="")
    args = ap.parse_args(argv)

    os.makedirs(args.out, exist_ok=True)
    with open(args.spec, "r", encoding="utf-8") as sf:
        spec = json.load(sf)
    wc_list = json.loads(args.wcs_json)
    stair_list = json.loads(args.stairs_json)

    want = None if args.views == "all" else {v.strip() for v in args.views.split(",") if v.strip()}

    def _need(vname: str) -> bool:
        return want is None or vname in want

    build_from_spec = bool(args.build_from_spec) or not (args.brief and os.path.isfile(args.brief))
    mm2bl_override = None
    brief: dict[str, Any] = {}

    if build_from_spec:
        arch_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if arch_dir not in sys.path:
            sys.path.insert(0, arch_dir)
        import blender_arch  # noqa: E402

        spec_work = copy.deepcopy(spec)
        spec_work["standalone_showcase"] = True
        spec_work["context"] = {"mode": "standalone"}
        _col_east, col_mep, W_site, D_site = blender_arch.build_scene_from_spec(spec_work)
        if col_mep is not None:
            col_mep.hide_render = True
            col_mep.hide_viewport = True

        scene = bpy.context.scene
        blender_arch.setup_cycles_sun_sky(W=max(6.0, W_site), samples=max(20, int(args.samples)))
        _configure_optix_fast(scene, samples=max(20, int(args.samples)))
        scene.cycles.adaptive_threshold = 0.035
        scene.render.use_freestyle = False
        try:
            scene.view_settings.view_transform = "AgX"
            scene.view_settings.look = "AgX - Medium High Contrast"
        except Exception:
            scene.view_settings.view_transform = "Filmic"

        cam = scene.camera or next((o for o in bpy.data.objects if o.type == "CAMERA"), None)
        if cam is None:
            cam_d = bpy.data.cameras.new("DossierCam")
            cam = bpy.data.objects.new("DossierCam", cam_d)
            scene.collection.objects.link(cam)
        scene.camera = cam

        def _identity_mm2bl(xmm: float, ymm: float, zmm: float = 0.0) -> Vector:
            return Vector((float(xmm) / 1000.0, float(ymm) / 1000.0, float(zmm) / 1000.0))

        mm2bl_override = _identity_mm2bl

        # Build exact 1:1 metric brief directly from design_spec.json
        bpoly_pre = (spec.get("site") or {}).get("buildable_polygon_mm") or []
        if len(bpoly_pre) >= 3:
            bx0_b = min(float(p[0]) for p in bpoly_pre) / 1000.0
            bx1_b = max(float(p[0]) for p in bpoly_pre) / 1000.0
            by0_b = min(float(p[1]) for p in bpoly_pre) / 1000.0
            by1_b = max(float(p[1]) for p in bpoly_pre) / 1000.0
        else:
            site_d = spec.get("site") or {}
            fsb_m = float(site_d.get("front_setback_mm") or 0.0) / 1000.0
            rsb_m = float(site_d.get("rear_setback_mm") or 0.0) / 1000.0
            bx0_b, bx1_b = 0.0, float(W_site)
            by0_b, by1_b = fsb_m, max(fsb_m + 2.0, float(D_site) - rsb_m)

        z_datums_built: dict[str, Any] = {}
        sorted_st = sorted(
            [s for s in (spec.get("storeys") or []) if isinstance(s, dict)],
            key=lambda s: float(s.get("elevation_mm") or 0.0),
        )
        for idx_s, s_it in enumerate(sorted_st):
            sid_s = str(s_it.get("id") or f"F{idx_s + 1}")
            el_m = float(s_it.get("elevation_mm") or 0.0) / 1000.0
            h_m = float(s_it.get("height_mm") or (900.0 if s_it.get("is_roof") else 3400.0)) / 1000.0
            z_datums_built[sid_s] = {
                "idx": idx_s,
                "y_floor": el_m,
                "y_ceil": el_m + h_m,
                "is_roof": bool(s_it.get("is_roof")) or sid_s.upper().startswith("ROOF"),
            }

        brief = {
            "primary_core": {
                "sx": max(2.0, bx1_b - bx0_b),
                "sz": max(2.0, by1_b - by0_b),
                "cx": 0.5 * (bx0_b + bx1_b),
                "cz": -0.5 * (by0_b + by1_b),
                "y0": 0.0,
            },
            "layout_2d": {"z_datums_m": z_datums_built},
        }

        # Save unified Master Scene (`archviz/design_3d_scene.blend`) while photoreal lighting is active
        if args.rev_dir:
            av_dir = os.path.join(args.rev_dir, "archviz")
            os.makedirs(av_dir, exist_ok=True)
            try:
                bpy.ops.wm.save_as_mainfile(filepath=os.path.join(av_dir, "design_3d_scene.blend"))
            except Exception:
                pass

        # Render Stage 06 Interior Design Perspectives FIRST (with real Interior Studio Cove AREA lights + AgX!)
        icams = [c for c in (spec.get("interior_cameras") or []) if isinstance(c, dict)][:4]
        int_manifest: dict[str, Any] = {}
        if icams:
            aa_dir = os.path.join(args.rev_dir, "ai_architect") if args.rev_dir else ""
            if aa_dir:
                os.makedirs(aa_dir, exist_ok=True)
            prev_trans = bool(scene.render.film_transparent)
            scene.render.film_transparent = False
            scene.render.resolution_x = 1200
            scene.render.resolution_y = 840
            for idx_c, icam in enumerate(icams):
                vkey = f"interior_cam_{idx_c}"
                out_png = os.path.join(args.out, f"{vkey}.png")
                if _need(vkey):
                    lx, ly, lz = [float(v) / 1000.0 for v in (icam.get("location_mm") or [1500, 1500, 1500])]
                    tx, ty, tz = [float(v) / 1000.0 for v in (icam.get("target_mm") or [3000, 4500, 1100])]
                    _point_cam(cam, (lx, ly, lz), (tx, ty, tz), lens_mm=float(icam.get("lens_mm") or 22.0))
                    scene.render.filepath = out_png
                    bpy.ops.render.render(write_still=True)
                if os.path.isfile(out_png):
                    if aa_dir and icam.get("id"):
                        dst_aa = os.path.join(aa_dir, str(icam["id"]))
                        shutil.copyfile(out_png, dst_aa)
                        if idx_c == 0:
                            shutil.copyfile(out_png, os.path.join(aa_dir, "05_interior_rerender.png"))
                        elif idx_c == 1:
                            shutil.copyfile(out_png, os.path.join(aa_dir, "06_interior_rerender.png"))
                    int_manifest[vkey] = {
                        "id": str(icam.get("id") or f"{vkey}.png"),
                        "room_name": str(icam.get("room_name") or ""),
                        "storey_id": str(icam.get("storey_id") or "F1"),
                        "png_path": out_png,
                        "style_name_vi": str((spec.get("interior_studio") or {}).get("style_name_vi") or ""),
                        "palette": (spec.get("interior_studio") or {}).get("palette") or {},
                    }
            scene.render.film_transparent = prev_trans
            with open(os.path.join(args.out, "interior_cameras_manifest.json"), "w", encoding="utf-8") as mf:
                json.dump(int_manifest, mf, ensure_ascii=False, indent=2)

        # Export unified 3D Web GLBs (non-destructively via temporary selection & name restore)
        arch_col_names = ("BIM_Main", "BIM_CutawayWall_East", "Decor_NotInBOQ")
        arch_cols = [bpy.data.collections[n] for n in arch_col_names if n in bpy.data.collections]
        if args.rev_dir:
            try:
                import aa_glb_standalone  # noqa: E402
                import walk_tags  # noqa: E402

                build_dir = os.path.join(args.rev_dir, "build")
                aa_dir = os.path.join(args.rev_dir, "ai_architect")
                os.makedirs(build_dir, exist_ok=True)
                os.makedirs(aa_dir, exist_ok=True)
                bpy.ops.object.select_all(action="DESELECT")
                orig_names: list[tuple[Any, str]] = []
                storeys_spec = spec.get("storeys") or []
                for col_g in arch_cols:
                    for obj in col_g.objects:
                        if obj.type == "MESH" and not obj.hide_render:
                            obj.select_set(True)
                            orig_names.append((obj, obj.name))
                            if not obj.name.startswith("CF_STOREY_"):
                                mat_name = obj.data.materials[0].name if (obj.data and obj.data.materials and obj.data.materials[0]) else ""
                                zs = [(obj.matrix_world @ Vector(v)).z for v in obj.bound_box] if getattr(obj, "bound_box", None) else [0.0]
                                sid_g, pid_g = aa_glb_standalone.classify_cf_node(obj.name, mat_name, min(zs), max(zs), storeys_spec)
                                obj.name = f"CF_STOREY_{sid_g}__CF_PART_{pid_g}__{obj.name}"
                standalone_glb = os.path.join(aa_dir, "building_standalone.glb")
                full_glb = os.path.join(build_dir, "building_visual_full.glb")
                bpy.ops.export_scene.gltf(filepath=standalone_glb, export_format="GLB", use_selection=True, export_apply=True)
                walk_tags.annotate_glb_file(standalone_glb, spec=spec)
                shutil.copyfile(standalone_glb, full_glb)
                for obj, oname in orig_names:
                    obj.name = oname
                bpy.ops.object.select_all(action="DESELECT")
            except Exception as glb_exc:
                print(f"[dossier_worker] GLB export skipped: {glb_exc}")
    else:
        with open(args.brief, "r", encoding="utf-8") as bf:
            brief = json.load(bf)
        scene = bpy.context.scene
        _configure_optix_fast(scene, samples=args.samples)
        cam = scene.camera or next((o for o in bpy.data.objects if o.type == "CAMERA"), None)
        if cam is None:
            cam_d = bpy.data.cameras.new("DossierCam")
            cam = bpy.data.objects.new("DossierCam", cam_d)
            scene.collection.objects.link(cam)
        scene.camera = cam
        arch_col_names = ("Sov_Structure", "Sov_Facade", "Sov_Interior", "Sov_LandscapeInterior", "Sov_Lighting", "BIM_OpenBIM_Core")
        arch_cols = [bpy.data.collections[n] for n in arch_col_names if n in bpy.data.collections]
        # Replace missing Poly Haven textures with technical clay on Sovereign scenes only
        _apply_technical_materials(arch_cols)

    mep_cols = _build_bim_mep_collections(spec, brief, mm2bl_override=mm2bl_override)
    mm2bl = mep_cols["mm2bl"]
    if not build_from_spec:
        _sanitize_scene_2d_3d_parity(arch_cols, spec, mm2bl)

    # Calibrated glare-free studio lighting + Freestyle Technical Ink lines
    _set_white_studio_world(scene, strength=0.58 if build_from_spec else 0.50)
    _configure_freestyle(scene, enabled=True, thickness=0.90 if build_from_spec else 0.95, color=(0.07, 0.10, 0.15))

    studio_light_col = bpy.data.collections.new("DossierStudioLights")
    bpy.context.scene.collection.children.link(studio_light_col)
    key_sun = None
    fill_sun = None
    for lname, eng, ang, rot_deg in (
        ("DossierKeySun", 1.45, 10.0, (48.0, 14.0, -38.0)),
        ("DossierFillSun", 0.48, 22.0, (54.0, -18.0, 138.0)),
    ):
        sd = bpy.data.lights.new(lname, type="SUN")
        sd.energy = eng
        sd.angle = math.radians(ang)
        so = bpy.data.objects.new(lname, sd)
        so.rotation_euler = tuple(math.radians(a) for a in rot_deg)
        studio_light_col.objects.link(so)
        if lname == "DossierKeySun":
            key_sun = sd
        else:
            fill_sun = sd

    flat_white_mat = _make_flat_white_mat("Tech_FlatWhite", "#F8FAFC", emit_strength=0.78)
    wc_glass_mat = _make_xray_shell_mat("Dossier_WC_Frosted", "#CBD5E1", opacity=0.14)
    poche_dark = _make_pbr_mat("Dossier_PocheDark", "#1E242B", roughness=0.88)
    poche_brick = _make_pbr_mat("Dossier_PocheBrick", "#A85524", roughness=0.78)
    poche_plan = _make_pbr_mat("Dossier_PochePlan", "#475569", roughness=0.82)

    pcore = brief.get("primary_core") or {}
    W_m = float(pcore.get("sx") or 9.0)
    D_m = float(pcore.get("sz") or 11.0)
    b_cx = float(pcore.get("cx") or 0.0)
    b_cy = -float(pcore.get("cz") or 0.0)
    y0_m = float(pcore.get("y0") or 0.2)
    z_datums = (brief.get("layout_2d") or {}).get("z_datums_m") or {}
    max_z_m = max([float(v.get("y_ceil") or 4.5) for v in z_datums.values() if isinstance(v, dict)] + [4.5])

    bpoly = (spec.get("site") or {}).get("buildable_polygon_mm") or [[0.0, 3000.0], [9000.0, 14000.0]]
    bx0_mm = min(float(p[0]) for p in bpoly)
    bx1_mm = max(float(p[0]) for p in bpoly)
    by0_mm = min(float(p[1]) for p in bpoly)
    by1_mm = max(float(p[1]) for p in bpoly)
    storeys_elev_mm = {str(s.get("id")): float(s.get("elevation_mm") or 0.0) for s in (spec.get("storeys") or []) if s.get("id")}

    # 1 & 2. Exterior 45° Technical Perspectives (KT-03 Left, KT-04 Right) — full unclipped building
    if _need("persp_45_left") or _need("persp_45_right"):
        ext_skip = ("dossier_eq_", "outertree", "herotree", "backdrop") if build_from_spec else _EXTERIOR_SITE_SKIP_TOKS
        tc_ext, _ = _slice_objects_into_temp(arch_cols, None, None, skip_tokens=ext_skip)
        if build_from_spec:
            # Remove only giant street asphalt/sidewalk context slabs if present
            for o in list(tc_ext.objects):
                if any(tok in o.name.lower() for tok in ("ctx_asphalt", "ctx_sidewalk", "ctx_curb", "ctx_groundrear", "ctx_lanemarkings", "ctx_adjacent")):
                    me = o.data
                    bpy.data.objects.remove(o, do_unlink=True)
                    if me and me.users == 0:
                        bpy.data.meshes.remove(me)
        span_max = max(W_m, D_m, max_z_m)
        dist_xy = max(14.0, span_max * 1.62)
        cam_z_ext = y0_m + max(4.2, max_z_m * 0.85 + W_m * 0.16)
        tgt_ext = (b_cx, b_cy, y0_m + max_z_m * 0.44)
        if _need("persp_45_left"):
            _point_cam(cam, (b_cx - dist_xy * 0.85, b_cy - dist_xy * 0.92, cam_z_ext), tgt_ext, lens_mm=38.0)
            _render_scene_only(scene, [tc_ext, studio_light_col], os.path.join(args.out, "persp_45_left.png"), 1500, 1020)
        if _need("persp_45_right"):
            _point_cam(cam, (b_cx + dist_xy * 0.85, b_cy - dist_xy * 0.92, cam_z_ext), tgt_ext, lens_mm=38.0)
            _render_scene_only(scene, [tc_ext, studio_light_col], os.path.join(args.out, "persp_45_right.png"), 1500, 1020)
        _cleanup_temp(tc_ext)

    hab_storeys = sorted(
        [(sid, zd) for sid, zd in z_datums.items() if isinstance(zd, dict) and not zd.get("is_roof")],
        key=lambda t: int(t[1].get("idx") or 0),
    )

    # 3. Exploded Storeys Z-axis Cutaway (`KT-05-ISO`) — all storeys wide open inside + dashed guides + exact callouts
    if _need("exploded_storeys"):
        exp_cols = []
        roof_gap = max(2.8, (W_m * 0.25 + D_m * 0.25) + 1.4)
        all_slices = list(hab_storeys) + [
            (sid, zd) for sid, zd in z_datums.items() if isinstance(zd, dict) and zd.get("is_roof")
        ]
        if not all_slices:
            all_slices = [("F1", {"idx": 0, "y_floor": y0_m, "y_ceil": y0_m + 3.5})]
        storey_meta_anchors: list[dict[str, Any]] = []
        spec_st_by_id = {str(s.get("id") or ""): s for s in (spec.get("storeys") or []) if isinstance(s, dict)}
        for idx_s, (sid, zd) in enumerate(all_slices):
            yf = float(zd.get("y_floor") or y0_m)
            yc = float(zd.get("y_ceil") or (yf + 3.4))
            is_r = bool(zd.get("is_roof"))
            z_lo = yf - 0.14
            z_hi = (yc + 5.0) if is_r else min(yc - 0.55, yf + 1.95)
            skip_t = _EXTERIOR_SKIP_TOKS + ("ctx_",) if is_r else (_EXTERIOR_SKIP_TOKS + _CUTAWAY_FLOAT_SKIP_TOKS + ("dossier_eq_",))
            # For pitched roof slice keep roof mesh objects!
            if is_r:
                skip_t = tuple(tok for tok in skip_t if tok not in ("roof", "fascia", "rafter"))
            z_shift = idx_s * roof_gap
            tc, _ = _slice_objects_into_temp(
                arch_cols + ([] if is_r else [mep_cols["drain"], mep_cols["supply"]]),
                z_lo,
                z_hi,
                skip_tokens=skip_t,
                poche_mat=poche_brick,
                z_shift=z_shift,
            )
            exp_cols.append(tc)
            st_obj_s = spec_st_by_id.get(sid) or {}
            st_spaces = [sp for sp in (spec.get("spaces") or []) if str(sp.get("storey_id") or "") == sid and len(sp.get("rect_mm") or []) >= 4]
            area_s = sum(float(sp.get("area_m2") or (float(sp["rect_mm"][2]) * float(sp["rect_mm"][3]) / 1e6)) for sp in st_spaces)
            storey_meta_anchors.append({
                "sid": sid,
                "title": str(st_obj_s.get("name_vi") or st_obj_s.get("name") or sid),
                "elev_m": round(float(st_obj_s.get("elevation_mm") or (yf - y0_m) * 1000.0) / 1000.0, 2),
                "area_m2": round(area_s if area_s >= 1.0 else (W_m * D_m), 1),
                "is_roof": is_r,
                "pt_bl": (b_cx + W_m * 0.50, b_cy - D_m * 0.50, yf + z_shift + 0.15),
            })

        total_exp_h = max_z_m + max(0, len(all_slices) - 1) * roof_gap + 2.5

        col_guides = bpy.data.collections.new("DossierExplodeGuides")
        bpy.context.scene.collection.children.link(col_guides)
        bm_g = bmesh.new()
        z_g0, z_g1 = y0_m, y0_m + total_exp_h - 1.5
        for gx in (b_cx - W_m * 0.48, b_cx + W_m * 0.48):
            for gy in (b_cy - D_m * 0.48, b_cy + D_m * 0.48):
                zc = z_g0
                while zc < z_g1 - 0.10:
                    _add_tube_to_bm(bm_g, Vector((gx, gy, zc)), Vector((gx, gy, min(z_g1, zc + 0.35))), 0.018, segs=6)
                    zc += 0.70
        _finish_bm_obj(col_guides, "ExplodeDashGuides", bm_g, _make_pbr_mat("Tech_DashGuide", "#475569", roughness=0.7))

        mid_z = y0_m + total_exp_h * 0.44
        # Slight horizontal shift so right ~18% stays clear for Vietnamese storey callout pills
        ortho_exp = max(W_m * 1.92, D_m * 1.92, total_exp_h * 1.18)
        _point_cam(
            cam,
            (b_cx - 26.0 + 1.8, b_cy - 26.0 - 1.2, mid_z + 21.0),
            (b_cx + 1.8, b_cy - 1.2, mid_z),
            ortho=True,
            ortho_scale=ortho_exp,
            sensor_fit="VERTICAL",
        )
        _render_scene_only(scene, exp_cols + [col_guides, studio_light_col], os.path.join(args.out, "exploded_storeys.png"), 1350, 1120)
        call_storeys = []
        for sm in storey_meta_anchors:
            u, v = _proj_uv(scene, cam, Vector(sm["pt_bl"]))
            call_storeys.append({
                "sid": sm["sid"],
                "title": sm["title"],
                "elev_m": sm["elev_m"],
                "area_m2": sm["area_m2"],
                "is_roof": sm["is_roof"],
                "u": u,
                "v": v,
            })
        _write_view_meta(args.out, "exploded_storeys", 1350, 1120, {
            "kind": "exploded_storeys",
            "storeys": call_storeys,
        })
        _cleanup_temp(col_guides)
        for tc in exp_cols:
            _cleanup_temp(tc)

    # 4 & 5. Per-Storey Orthographic Colored Plans (`KT-06-COLOR`) & High-Angle Ortho Cutaways (`KT-12`, `KT-19`, `KT-26`)
    for sid, zd in hab_storeys:
        yf = float(zd.get("y_floor") or y0_m)
        yc = float(zd.get("y_ceil") or (yf + 3.5))
        elev_s = storeys_elev_mm.get(sid, (yf - y0_m) * 1000.0)
        if _need(f"plan_color_{sid}"):
            tc, _ = _slice_objects_into_temp(
                arch_cols,
                yf - 0.10,
                yf + 1.55,
                skip_tokens=_EXTERIOR_SKIP_TOKS + _CUTAWAY_FLOAT_SKIP_TOKS,
                poche_mat=poche_plan,
            )
            if not build_from_spec:
                _apply_plan_color_materials(tc, poche_plan)
            _configure_freestyle(scene, enabled=True, thickness=0.85, color=(0.10, 0.14, 0.20))
            _set_studio_lighting(scene, key_sun, fill_sun, world_str=0.34, key_eng=0.95, key_ang_deg=7.0, fill_eng=0.22)
            _point_cam(
                cam,
                (b_cx, b_cy, yf + 16.0),
                (b_cx, b_cy, yf + 0.5),
                ortho=True,
                ortho_scale=max(D_m * 1.26, W_m * 1.26 * (1380.0 / 1000.0)),
                sensor_fit="VERTICAL",
            )
            _render_scene_only(scene, [tc, studio_light_col], os.path.join(args.out, f"plan_color_{sid}.png"), 1000, 1380)

            c_bl = _proj_uv(scene, cam, mm2bl(bx0_mm, by0_mm, elev_s))
            c_tr = _proj_uv(scene, cam, mm2bl(bx1_mm, by1_mm, elev_s))
            u0, u1 = min(c_bl[0], c_tr[0]), max(c_bl[0], c_tr[0])
            v0, v1 = min(c_bl[1], c_tr[1]), max(c_bl[1], c_tr[1])
            xs_edges = {round(bx0_mm), round(bx1_mm)}
            ys_edges = {round(by0_mm), round(by1_mm)}
            rooms_meta = []
            for sp in (spec.get("spaces") or []):
                if str(sp.get("storey_id") or "") != sid or str(sp.get("kind") or "").lower() == "courtyard":
                    continue
                rm = sp.get("rect_mm") or []
                if len(rm) < 4:
                    continue
                rx0, ry0, rsw, rsd = [float(v) for v in rm[:4]]
                if rx0 >= bx0_mm - 50 and rx0 + rsw <= bx1_mm + 50:
                    xs_edges.update([round(rx0), round(rx0 + rsw)])
                if ry0 >= by0_mm - 50 and ry0 + rsd <= by1_mm + 50:
                    ys_edges.update([round(ry0), round(ry0 + rsd)])
                ru, rv = _proj_uv(scene, cam, mm2bl(rx0 + rsw * 0.5, ry0 + rsd * 0.5, elev_s))
                rooms_meta.append({
                    "name": str(sp.get("name_vi") or sp.get("name") or sp.get("id") or ""),
                    "area_m2": round((rsw * rsd) / 1e6, 1),
                    "w_mm": int(round(rsw)),
                    "d_mm": int(round(rsd)),
                    "u": ru,
                    "v": rv,
                })
            # Merge ticks within 250mm so double-wall gap ticks don't clutter
            def _clean_ticks(vals: set[float]) -> list[float]:
                out_t: list[float] = []
                for val in sorted(vals):
                    if not out_t or abs(val - out_t[-1]) >= 350.0:
                        out_t.append(val)
                    elif val == sorted(vals)[-1]:
                        out_t[-1] = val
                return out_t

            x_ticks = [{"mm": int(round(xm - bx0_mm)), "abs_mm": int(round(xm)), "u": _proj_uv(scene, cam, mm2bl(xm, by0_mm, elev_s))[0]} for xm in _clean_ticks(xs_edges)]
            y_ticks = [{"mm": int(round(ym - by0_mm)), "abs_mm": int(round(ym)), "v": _proj_uv(scene, cam, mm2bl(bx0_mm, ym, elev_s))[1]} for ym in _clean_ticks(ys_edges)]
            _write_view_meta(args.out, f"plan_color_{sid}", 1000, 1380, {
                "kind": "plan_color",
                "storey_id": sid,
                "footprint_uv": [u0, v0, u1, v1],
                "w_mm": int(round(bx1_mm - bx0_mm)),
                "d_mm": int(round(by1_mm - by0_mm)),
                "x_ticks": x_ticks,
                "y_ticks": y_ticks,
                "rooms": rooms_meta,
            })

            _set_studio_lighting(scene, key_sun, fill_sun, world_str=0.50, key_eng=1.45, key_ang_deg=10.0, fill_eng=0.48)
            _configure_freestyle(scene, enabled=True, thickness=0.95, color=(0.07, 0.10, 0.15))
            _cleanup_temp(tc)

        if _need(f"iso_3d_{sid}"):
            _configure_freestyle(scene, enabled=True, thickness=1.0, color=(0.067, 0.094, 0.153))
            tc, _ = _slice_objects_into_temp(
                arch_cols,
                yf - 0.10,
                min(yc - 0.50, yf + 1.85),
                skip_tokens=_EXTERIOR_SKIP_TOKS + _CUTAWAY_FLOAT_SKIP_TOKS + ("dossier_eq_",),
                poche_mat=poche_dark,
            )
            _point_cam(
                cam,
                (b_cx - 16.0, b_cy - 16.0, yf + 22.5),
                (b_cx, b_cy, yf + 0.65),
                ortho=True,
                ortho_scale=max(W_m, D_m) * 1.24,
                sensor_fit="HORIZONTAL",
            )
            _render_scene_only(scene, [tc, studio_light_col], os.path.join(args.out, f"iso_3d_{sid}.png"), 1500, 1020)
            _configure_freestyle(scene, enabled=True, thickness=0.95, color=(0.07, 0.10, 0.15))
            _cleanup_temp(tc)

    # 6 & 7. Zoomed WC 3D Architectural (clean arch only) + 2-Layer MEP Cutaways in true ortho axonometric
    _fx_keep_toks = (
        "wcbowl", "wctank", "wcseat", "basin", "vanity", "shower", "_bowl", "_tank",
        "_wc-t", "_wc-b", "toilet", "lavabo", "mirrorglass",
        "stonetop", "mirrorhalo", "glassscreen", "riserpipe", "mixervalve", "rainshower", "framebar", "showerarm",
        "showerhinge", "showerclamp", "showercorner", "showerdoorhandle",
    )
    shower_glass_mat = _make_glass_mat("Dossier_ShowerGlass", "#BAE6FD", opacity=0.24)

    def _tint_shower_glass(col_tmp) -> None:
        for o in col_tmp.objects:
            if o.type == "MESH" and "glassscreen" in o.name.lower() and o.data:
                o.data.materials.clear()
                o.data.materials.append(shower_glass_mat)
    for wc in wc_list:
        wc_id = str(wc.get("wc_id") or "WC1")
        sp = wc.get("space") or {}
        rect = [float(v) for v in (sp.get("rect_mm") or [200, 6950, 1950, 2300])[:4]]
        sid_w = str(sp.get("storey_id") or "F1")
        zd_w = z_datums.get(sid_w) or {"y_floor": y0_m, "y_ceil": y0_m + 3.5}
        yf = float(zd_w.get("y_floor") or y0_m)
        p_a = mm2bl(rect[0], rect[1], 0.0)
        p_b = mm2bl(rect[0] + rect[2], rect[1] + rect[3], 0.0)
        wx0, wx1 = min(p_a.x, p_b.x), max(p_a.x, p_b.x)
        wy0, wy1 = min(p_a.y, p_b.y), max(p_a.y, p_b.y)
        wcx, wcy = 0.5 * (wx0 + wx1), 0.5 * (wy0 + wy1)
        strict_wc_box = (wx0 - 0.28, wx1 + 0.14, wy0 - 0.14, wy1 + 0.58) if build_from_spec else (wx0 - 0.28, wx1 - 0.06, wy0 + 0.06, wy1 + 0.58)
        # Dynamic cutaway quadrant selection: NEVER hide a wall carrying a vanity mirror, rain shower, or toilet!
        _cut_qx, _cut_qy = 1.0, -1.0  # classic SE default
        if build_from_spec and isinstance(spec, dict):
            try:
                _src_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
                if _src_dir not in sys.path:
                    sys.path.insert(0, _src_dir)
                from ai_architect_backend.arch import bim_families as _bf_wc
                from ai_architect_backend.arch import enclosure_solver as _es_wc

                _wall_scores = {"west": 0, "east": 0, "south": 0, "north": 0}
                _sp_id_w = str(sp.get("id") or "")
                _rx_m, _ry_m, _rw_m, _rd_m = rect[0], rect[1], rect[2], rect[3]
                for _fx_w in spec.get("fixtures") or []:
                    if not isinstance(_fx_w, dict) or str(_fx_w.get("storey_id") or "") != sid_w:
                        continue
                    if _sp_id_w and str(_fx_w.get("space_id") or "") != _sp_id_w:
                        continue
                    _sku_w = str(_fx_w.get("sku") or "").upper()
                    if "SHOWER" in _sku_w:
                        _sol_w = _es_wc.solve_shower_enclosure(_fx_w, spec, sp)
                        _pw_w = str(_sol_w.get("plumbing_wall") or "")
                        if _pw_w in _wall_scores:
                            _wall_scores[_pw_w] -= 120
                    elif "BASIN" in _sku_w or "LAVABO" in _sku_w:
                        (_bx_w, _by_w), _ = _bf_wc.fixture_world_back_front_vecs(_sku_w, float(_fx_w.get("rot_deg") or 0.0))
                        _side_w = ("east" if _bx_w > 0 else "west") if abs(_bx_w) >= abs(_by_w) else ("north" if _by_w > 0 else "south")
                        _wall_scores[_side_w] -= 250
                    elif "TOILET" in _sku_w:
                        (_bx_w, _by_w), _ = _bf_wc.fixture_world_back_front_vecs(_sku_w, float(_fx_w.get("rot_deg") or 0.0))
                        _side_w = ("east" if _bx_w > 0 else "west") if abs(_bx_w) >= abs(_by_w) else ("north" if _by_w > 0 else "south")
                        _wall_scores[_side_w] -= 60
                # Reward hiding the wall with the WC entry door
                _wm_wc = {str(w["id"]): w for w in (spec.get("walls") or []) if isinstance(w, dict) and w.get("id") and w.get("storey_id") == sid_w}
                for _op_w in spec.get("openings") or []:
                    if not isinstance(_op_w, dict) or _op_w.get("storey_id") != sid_w or str(_op_w.get("kind") or "").lower() != "door":
                        continue
                    _hw_w = _wm_wc.get(str(_op_w.get("host_wall_id") or ""))
                    if not _hw_w:
                        continue
                    _sx_o, _sy_o = float(_hw_w["start_mm"][0]), float(_hw_w["start_mm"][1])
                    _ex_o, _ey_o = float(_hw_w["end_mm"][0]), float(_hw_w["end_mm"][1])
                    _ln_o = math.hypot(_ex_o - _sx_o, _ey_o - _sy_o) or 1.0
                    _off_o = float(_op_w.get("offset_mm") or 0.0) + float(_op_w.get("width_mm") or 750.0) * 0.5
                    _mx_o = _sx_o + (_ex_o - _sx_o) / _ln_o * _off_o
                    _my_o = _sy_o + (_ey_o - _sy_o) / _ln_o * _off_o
                    if _rx_m - 220 <= _mx_o <= _rx_m + _rw_m + 220 and _ry_m - 220 <= _my_o <= _ry_m + _rd_m + 220:
                        _ds_m = {"west": abs(_mx_o - _rx_m), "east": abs(_mx_o - (_rx_m + _rw_m)), "south": abs(_my_o - _ry_m), "north": abs(_my_o - (_ry_m + _rd_m))}
                        _wall_scores[min(_ds_m, key=_ds_m.get)] += 50

                _quads = [
                    (1.0, -1.0, ("east", "south"), 2),   # SE (classic tie-break)
                    (-1.0, -1.0, ("west", "south"), 1),  # SW
                    (1.0, 1.0, ("east", "north"), 1),    # NE
                    (-1.0, 1.0, ("west", "north"), 0),   # NW
                ]
                _best_q = max(_quads, key=lambda q: (_wall_scores[q[2][0]] + _wall_scores[q[2][1]], q[3]))
                _cut_qx, _cut_qy = _best_q[0], _best_q[1]
                print(f"[dossier_worker] WC cutaway {wc_id}: scores={_wall_scores} -> q=({_cut_qx},{_cut_qy}) hide={_best_q[2]}")
            except Exception as _q_exc:
                print(f"[dossier_worker] WARN dynamic WC cutaway failed for {wc_id}: {_q_exc}")
                _cut_qx, _cut_qy = 1.0, -1.0

        _cam_pad_x0 = 0.28 if _cut_qx > 0 else 0.14
        _cam_pad_x1 = 0.14 if _cut_qx > 0 else 0.28
        _cam_pad_y0 = 0.14 if _cut_qy < 0 else 0.58
        _cam_pad_y1 = 0.58 if _cut_qy < 0 else 0.14
        if build_from_spec:
            strict_wc_box = (wx0 - _cam_pad_x0, wx1 + _cam_pad_x1, wy0 - _cam_pad_y0, wy1 + _cam_pad_y1)
        hide_wc_front = (
            ("intwcside", "intdoor", "doorleaf", "doorframe", "intdoorhandle", "bed", "sofa", "headboard", "dossier_eq_")
            if build_from_spec
            else ("wc-side", "intwcside", f"d-{sid_w.lower()}-wc", "front-div", "intdoor", "doorleaf", "doorframe", "intdoorhandle", "bed", "sofa", "headboard", "dossier_eq_")
        )
        frost_wc_back = ("intshaft", "rear-div", "fac_pil")

        def _hide_wc_camera_walls(col_tmp) -> None:
            """Dynamically hide ONLY the 2 camera-facing walls (and their shared corner pillar/stub) of the winning cutaway quadrant `(_cut_qx, _cut_qy)`."""
            if not build_from_spec:
                return
            _cam_x = wx1 if _cut_qx > 0 else wx0
            _cam_y = wy0 if _cut_qy < 0 else wy1
            for o in list(col_tmp.objects):
                if o.type != "MESH":
                    continue
                nl = o.name.lower()
                is_wall_or_op = (
                    nl.startswith("w-") or nl.startswith("tmp_w-")
                    or nl.startswith("col-") or nl.startswith("tmp_col-")
                    or "__w-" in nl or "__col-" in nl
                    or "_frame" in nl or "_glass" in nl
                    or "intdoorleaf_" in nl or "intdoorhandle_" in nl
                )
                if not is_wall_or_op:
                    continue
                ox0, ox1, oy0, oy1 = _world_xy_bounds(o)
                dx_o, dy_o = ox1 - ox0, oy1 - oy0
                mid_x, mid_y = 0.5 * (ox0 + ox1), 0.5 * (oy0 + oy1)
                hit_y = (
                    dy_o < 0.35 and abs(mid_y - _cam_y) < 0.25 and ox1 > wx0 - 0.12 and ox0 < wx1 + 0.12
                )
                hit_x = (
                    dx_o < 0.35 and abs(mid_x - _cam_x) < 0.25 and oy1 > wy0 - 0.12 and oy0 < wy1 + 0.12
                )
                hit_corner = (
                    dx_o < 0.45 and dy_o < 0.45 and abs(mid_x - _cam_x) < 0.32 and abs(mid_y - _cam_y) < 0.32
                )
                if hit_x or hit_y or hit_corner:
                    me = o.data
                    bpy.data.objects.remove(o, do_unlink=True)
                    if me and me.users == 0:
                        bpy.data.meshes.remove(me)

        _wc_cam_pos = (wcx + _cut_qx * 3.1, wcy + _cut_qy * 3.2, yf + 4.4)
        _wc_cam_tgt = (wcx, wcy, yf + 0.72)

        if _need(f"wc_3d_{wc_id}"):
            tc, _ = _slice_objects_into_temp(
                arch_cols,
                yf - 0.30,
                yf + 2.48,
                skip_tokens=_EXTERIOR_SKIP_TOKS + _CUTAWAY_FLOAT_SKIP_TOKS + ("dossier_eq_",),
                strict_box_clip=strict_wc_box,
                hide_names_matching=hide_wc_front,
                frosted_names_matching=frost_wc_back,
                xray_mat=wc_glass_mat,
                poche_mat=poche_dark,
            )
            _hide_wc_camera_walls(tc)
            _tint_shower_glass(tc)
            _point_cam(cam, _wc_cam_pos, _wc_cam_tgt, ortho=True, ortho_scale=3.35, sensor_fit="AUTO")
            _render_scene_only(scene, [tc, studio_light_col], os.path.join(args.out, f"wc_3d_{wc_id}.png"), 1200, 1020)
            _cleanup_temp(tc)

        for mode_k, mep_key in (("drain", f"wc_mep_drain_{wc_id}"), ("supply", f"wc_mep_supply_{wc_id}")):
            if _need(mep_key):
                z_arch_hi = (yf + 2.40) if mode_k == "drain" else (yf + 2.55)
                z_mep_lo = (yf - 0.32) if mode_k == "drain" else (yf - 0.02)
                z_mep_hi = (yf + 2.35) if mode_k == "drain" else (yf + 2.75)
                tc_arch, _ = _slice_objects_into_temp(
                    arch_cols,
                    yf - 0.30,
                    z_arch_hi,
                    skip_tokens=_EXTERIOR_SKIP_TOKS + _CUTAWAY_FLOAT_SKIP_TOKS + _fx_keep_toks,
                    strict_box_clip=strict_wc_box,
                    hide_names_matching=hide_wc_front,
                    frosted_names_matching=("__ALL_ARCH__",),
                    xray_mat=flat_white_mat,
                )
                _hide_wc_camera_walls(tc_arch)
                tc_fx, _ = _slice_objects_into_temp(
                    arch_cols,
                    yf - 0.30,
                    z_arch_hi,
                    skip_tokens=_EXTERIOR_SKIP_TOKS + _CUTAWAY_FLOAT_SKIP_TOKS,
                    strict_box_clip=strict_wc_box,
                    hide_names_matching=hide_wc_front,
                )
                for o in list(tc_fx.objects):
                    nl_f = o.name.lower()
                    is_wall_f = nl_f.startswith("w-") or nl_f.startswith("tmp_w-") or "intdoor" in nl_f
                    if is_wall_f or not any(k in nl_f for k in _fx_keep_toks):
                        me = o.data
                        bpy.data.objects.remove(o, do_unlink=True)
                        if me and me.users == 0:
                            bpy.data.meshes.remove(me)
                _tint_shower_glass(tc_fx)
                tc_mep, _ = _slice_objects_into_temp(
                    [mep_cols[mode_k]],
                    z_mep_lo,
                    z_mep_hi,
                    skip_tokens=("dossier_eq_",),
                    strict_box_clip=(wx0 - 0.45, wx1 + 0.25, wy0 - 0.25, wy1 + 0.70) if build_from_spec else (wx0 - 0.45, wx1 - 0.05, wy0 + 0.05, wy1 + 0.70),
                )
                _point_cam(cam, _wc_cam_pos, _wc_cam_tgt, ortho=True, ortho_scale=3.45, sensor_fit="AUTO")
                bg_p = os.path.join(args.out, f"_tmp_wc_bg_{wc_id}_{mode_k}.png")
                fg_p = os.path.join(args.out, f"_tmp_wc_fg_{wc_id}_{mode_k}.png")
                out_p = os.path.join(args.out, f"{mep_key}.png")
                _configure_freestyle(scene, enabled=True, thickness=1.05, color=(0.12, 0.16, 0.22))
                _render_scene_only(scene, [tc_arch, studio_light_col], bg_p, 1000, 860, transparent_bg=True, flatten_white=False, samples=max(4, min(6, args.samples)))
                _configure_freestyle(scene, enabled=True, thickness=0.38, color=(0.07, 0.10, 0.15))
                _render_scene_only(scene, [tc_fx, tc_mep, studio_light_col], fg_p, 1000, 860, transparent_bg=True, flatten_white=False, samples=max(14, args.samples))
                _composite_two_layer_white(bg_p, fg_p, out_p, bg_fade=0.68)

                elev_w = storeys_elev_mm.get(sid_w, (yf - y0_m) * 1000.0)
                wet_fx_by_id = {
                    str(wf.get("fixture_id") or ""): wf
                    for wf in ((spec.get("mep_water_system") or {}).get("wet_fixtures") or [])
                    if isinstance(wf, dict) and wf.get("fixture_id")
                }
                wc_calls = []
                for fx in (spec.get("fixtures") or []):
                    if str(fx.get("storey_id") or "") != sid_w:
                        continue
                    pm = fx.get("pos_mm") or []
                    if len(pm) < 2 or not (rect[0] - 150 <= pm[0] <= rect[0] + rect[2] + 150 and rect[1] - 150 <= pm[1] <= rect[1] + rect[3] + 150):
                        continue
                    fp_w = wet_fx_by_id.get(str(fx.get("id") or "")) or {}
                    sub = str(fx.get("subtype") or fx.get("sku") or "").lower()
                    if "toilet" in sub:
                        pt = fp_w.get("cold_in") if (mode_k == "supply" and fp_w.get("cold_in")) else [pm[0], pm[1], elev_w + (260 if mode_k == "drain" else 250)]
                        u, v = _proj_uv(scene, cam, mm2bl(pt[0], pt[1], pt[2]))
                        wc_calls.append({"label": "SP-uPVC-Ø110 (i=2%) · XẢ XÍ BỆT" if mode_k == "drain" else "CW-PPR-Ø20 (+250mm) · KÉT XÍ", "color": "#7C3AED" if mode_k == "drain" else "#16A34A", "u": u, "v": v})
                    elif "basin" in sub or "lavabo" in sub:
                        pt = fp_w.get("cold_in") if (mode_k == "supply" and fp_w.get("cold_in")) else [pm[0], pm[1], elev_w + (480 if mode_k == "drain" else 520)]
                        u, v = _proj_uv(scene, cam, mm2bl(pt[0], pt[1], pt[2]))
                        wc_calls.append({"label": "WP-uPVC-Ø60 (+450mm) · LAVABO" if mode_k == "drain" else "CW+HW-PPR-Ø20 (+520mm) · LAVABO", "color": "#2563EB" if mode_k == "drain" else "#DC2626", "u": u, "v": v})
                    elif "shower" in sub:
                        pt = fp_w.get("cold_in") if (mode_k == "supply" and fp_w.get("cold_in")) else [pm[0], pm[1], elev_w + (100 if mode_k == "drain" else 1050)]
                        u, v = _proj_uv(scene, cam, mm2bl(pt[0], pt[1], pt[2]))
                        wc_calls.append({"label": "FD-Ø60 (i=1.5%) · PHỄU SÀN" if mode_k == "drain" else "CW+HW-PPR-Ø20 (+1050mm) · SEN TẮM", "color": "#0284C7" if mode_k == "drain" else "#DC2626", "u": u, "v": v})
                sh_u, sh_v = _proj_uv(scene, cam, mm2bl(rect[0] + 350, rect[1] + rect[3] + 220, elev_w + 1750))
                wc_calls.append({"label": "HỘP GEN: SP-Ø110 / WP-Ø90 / VP-Ø60" if mode_k == "drain" else "HỘP GEN: CW-Ø40 / HW-Ø32", "color": "#0D9488" if mode_k == "drain" else "#EA580C", "u": sh_u, "v": sh_v})
                _write_view_meta(args.out, mep_key, 1000, 860, {
                    "kind": "wc_mep_callouts",
                    "clear_dims": f"KT THÔNG THỦY: {int(round(rect[2]))}×{int(round(rect[3]))} mm · ĐV: mm",
                    "callouts": wc_calls,
                })

                for tp in (bg_p, fg_p):
                    if os.path.isfile(tp):
                        os.remove(tp)
                _cleanup_temp(tc_arch)
                _cleanup_temp(tc_fx)
                _cleanup_temp(tc_mep)

    # 8. Stair 3D Cutaways: Cam 1 isolated staircase ONLY; Cam 2 stairwell cutaway
    for stc in stair_list:
        st_id = str(stc.get("stair_id") or "STAIR-F1-F2")
        st = stc.get("stair") or {}
        rect = [float(v) for v in (st.get("rect_mm") or [3800, 7020, 4942, 2460])[:4]]
        sid_s = str(st.get("storey_id") or "F1")
        zd_s = z_datums.get(sid_s) or {"y_floor": y0_m, "y_ceil": y0_m + 3.5}
        yf = float(zd_s.get("y_floor") or y0_m)
        yc = float(zd_s.get("y_ceil") or (yf + 3.5))
        p_a = mm2bl(rect[0], rect[1], 0.0)
        p_b = mm2bl(rect[0] + rect[2], rect[1] + rect[3], 0.0)
        sx0, sx1 = min(p_a.x, p_b.x), max(p_a.x, p_b.x)
        sy0, sy1 = min(p_a.y, p_b.y), max(p_a.y, p_b.y)
        scx, scy = 0.5 * (sx0 + sx1), 0.5 * (sy0 + sy1)
        strict_st_box = (sx0 - 0.30, sx1 + 0.30, sy0 - 0.15, sy1 + 0.30)

        for c_idx, pos_off in ((1, (-4.8, -5.8, 4.4)), (2, (5.0, -5.6, 4.6))):
            vname = f"stair_3d_{st_id}_cam{c_idx}"
            if _need(vname):
                tc, _ = _slice_objects_into_temp(
                    arch_cols,
                    yf - 0.08,
                    yc - 0.05,
                    skip_tokens=_EXTERIOR_SKIP_TOKS + _CUTAWAY_FLOAT_SKIP_TOKS,
                    strict_box_clip=strict_st_box,
                    hide_names_matching=("front-div", "extwall", "env_floorslab", "fac_", "bim_stair"),
                    poche_mat=poche_dark if c_idx == 2 else None,
                )
                if c_idx == 1:
                    for o in list(tc.objects):
                        nl = o.name.lower()
                        is_st = any(k in nl for k in ("stair", "tread", "riser", "waist", "handrail", "balustrade", "rail", "bal_", "newel", "landing"))
                        is_bad = any(b in nl for b in ("window", "win_", "fence", "gate"))
                        if not is_st or is_bad:
                            me = o.data
                            bpy.data.objects.remove(o, do_unlink=True)
                            if me and me.users == 0:
                                bpy.data.meshes.remove(me)
                _point_cam(cam, (scx + pos_off[0], scy + pos_off[1], yf + pos_off[2]), (scx, scy, yf + 1.65), lens_mm=38.0)
                _render_scene_only(scene, [tc, studio_light_col], os.path.join(args.out, f"{vname}.png"), 1100, 1000)
                _cleanup_temp(tc)

    # 9. Whole-Building 2-Layer Technical Ortho Isometric MEP Views (`P101`, `P106`, `ME-01-05`, `ME-05-03`)
    xray_targets = (
        ("mep_3d_drainage", mep_cols["drain"], 1300, 1150, True),
        ("mep_3d_supply", mep_cols["supply"], 1300, 1150, True),
        ("mep_3d_elec", mep_cols["elec"], 1400, 1120, False),
        ("mep_3d_hvac", mep_cols["hvac"], 1300, 1150, False),
    )
    if any(_need(vt[0]) for vt in xray_targets):
        tc_ghost_shell, _ = _slice_objects_into_temp(
            arch_cols,
            None,
            None,
            skip_tokens=_EXTERIOR_SKIP_TOKS + _XRAY_MEP_BG_SKIP,
            frosted_names_matching=("__ALL_ARCH__",),
            xray_mat=flat_white_mat,
        )
        tc_solid_plumb, _ = _slice_objects_into_temp(arch_cols, None, None, skip_tokens=_EXTERIOR_SKIP_TOKS)
        plumb_keep = _fx_keep_toks + ("kitbase", "kittall", "island", "kitchenfloor", "sink", "kit-home", "kit-island")
        for o in list(tc_solid_plumb.objects):
            nl_p = o.name.lower()
            is_wall_p = nl_p.startswith("w-") or nl_p.startswith("tmp_w-") or "intdoor" in nl_p
            if is_wall_p or not any(k in nl_p for k in plumb_keep):
                me = o.data
                bpy.data.objects.remove(o, do_unlink=True)
                if me and me.users == 0:
                    bpy.data.meshes.remove(me)
        _tint_shower_glass(tc_solid_plumb)

        cam_pos = (b_cx - 22.0, b_cy - 22.0, y0_m + max_z_m * 0.92 + max(W_m, D_m) * 0.65)
        cam_tgt = (b_cx, b_cy, y0_m + max_z_m * 0.44)
        mep_ortho = max(W_m * 1.48, D_m * 1.48, max_z_m * 1.38)
        bg_cache: dict[tuple[int, int], str] = {}
        tmp_files: list[str] = []

        for vname, mcol, rx, ry, use_plumb_fx in xray_targets:
            if not _need(vname):
                continue
            _point_cam(cam, cam_pos, cam_tgt, ortho=True, ortho_scale=mep_ortho, sensor_fit="VERTICAL")
            res_key = (rx, ry)
            if res_key not in bg_cache:
                bg_p = os.path.join(args.out, f"_tmp_arch_bg_{rx}x{ry}.png")
                _configure_freestyle(scene, enabled=True, thickness=1.05, color=(0.12, 0.16, 0.22))
                _render_scene_only(scene, [tc_ghost_shell, studio_light_col], bg_p, rx, ry, transparent_bg=True, flatten_white=False, samples=max(4, min(6, args.samples)))
                bg_cache[res_key] = bg_p
                tmp_files.append(bg_p)

            fg_p = os.path.join(args.out, f"_tmp_fg_{vname}.png")
            tmp_files.append(fg_p)
            fg_cols = ([tc_solid_plumb, mcol] if use_plumb_fx else [mcol]) + [studio_light_col]
            _configure_freestyle(scene, enabled=False)
            _render_scene_only(scene, fg_cols, fg_p, rx, ry, transparent_bg=True, flatten_white=False, samples=max(12, args.samples))
            _configure_freestyle(scene, enabled=True, thickness=0.95, color=(0.07, 0.10, 0.15))
            _composite_two_layer_white(bg_cache[res_key], fg_p, os.path.join(args.out, f"{vname}.png"), bg_fade=0.58)

            # Emit exact 0.0px world_to_camera_view projection sidecar for crisp pipe/equipment labels
            datums_meta = []
            for st_d in (spec.get("storeys") or []):
                sid_d = str(st_d.get("id") or "")
                el_d = float(st_d.get("elevation_mm") or 0.0)
                du, dv = _proj_uv(scene, cam, mm2bl(bx1_mm, by0_mm, el_d))
                datums_meta.append({"label": f"{sid_d} ({'±0.00' if abs(el_d) < 1 else f'+{el_d/1000:.2f}'}m)", "u": du, "v": dv})

            calls: list[dict[str, Any]] = []
            legend_rows: list[list[str]] = []
            m_runs = spec.get("mep_runs") or []
            m_eq = spec.get("mep_equipment") or []

            def _mid_run(sys_key: str, z_bias: float = 0.5):
                for r in m_runs:
                    if sys_key in str(r.get("system") or "").upper():
                        p1r, p2r = r.get("start_mm"), r.get("end_mm")
                        if p1r and p2r:
                            p_pt = [
                                float(p1r[0]) + (float(p2r[0]) - float(p1r[0])) * z_bias,
                                float(p1r[1]) + (float(p2r[1]) - float(p1r[1])) * z_bias,
                                float(p1r[2] if len(p1r) > 2 else 0.0) + (float(p2r[2] if len(p2r) > 2 else 0.0) - float(p1r[2] if len(p1r) > 2 else 0.0)) * z_bias,
                            ]
                            return r, p_pt
                return None, None

            if vname == "mep_3d_drainage":
                for sys_k, z_b, col_h, fmt_fn in (
                    ("VENT_STACK", 0.92, "#0D9488", lambda r: f"VP-uPVC-Ø{int(r.get('diameter_mm') or 60)} · THÔNG HƠI MÁI +700mm"),
                    ("RAIN_STACK", 0.65, "#0284C7", lambda r: f"RWP-uPVC-Ø{int(r.get('diameter_mm') or 90)} · THOÁT MƯA"),
                    ("SOIL_STACK", 0.62, "#7C3AED", lambda r: f"SP-uPVC-Ø{int(r.get('diameter_mm') or 110)} · TRỤC THOÁT XÍ"),
                    ("GREY_STACK", 0.42, "#2563EB", lambda r: f"WP-uPVC-Ø{int(r.get('diameter_mm') or 90)} · TRỤC THOÁT XÁM"),
                    ("SOIL_DRAIN", 0.50, "#6D28D9", lambda r: f"SP-uPVC-Ø{int(r.get('diameter_mm') or 110)} (i={float(r.get('slope_pct') or 2.0):.1f}%)"),
                    ("SEWER_OUT", 0.50, "#5B21B6", lambda r: f"CỐNG RA Ø{int(r.get('diameter_mm') or 140)} (i={float(r.get('slope_pct') or 2.0):.1f}%)"),
                ):
                    r, pm = _mid_run(sys_k, z_b)
                    if r and pm:
                        u, v = _proj_uv(scene, cam, mm2bl(*pm))
                        calls.append({"label": fmt_fn(r), "color": col_h, "u": u, "v": v})
                for eq in m_eq:
                    kd = str(eq.get("kind") or "").upper()
                    if kd in ("SEPTIC_TANK", "MANHOLE"):
                        pm = eq.get("pos_mm") or [0, 0, -500]
                        u, v = _proj_uv(scene, cam, mm2bl(pm[0], pm[1], pm[2]))
                        calls.append({"label": f"{eq.get('label', kd)} ({int(pm[2])}mm)", "color": "#7C3AED" if kd == "SEPTIC_TANK" else "#0284C7", "u": u, "v": v})
                legend_rows = [
                    ["#7C3AED", "SP-uPVC Ø110", "Thoát phân (i=2.0%)"],
                    ["#2563EB", "WP-uPVC Ø90/60", "Thoát sàn/chậu"],
                    ["#0D9488", "VP-uPVC Ø60", "Thông hơi vượt mái"],
                    ["#0284C7", "RWP-uPVC Ø90", "Thoát nước mưa"],
                ]
            elif vname == "mep_3d_supply":
                for eq in m_eq:
                    kd = str(eq.get("kind") or "").upper()
                    pm = eq.get("pos_mm") or [0, 0, 0]
                    if kd == "ROOF_TANK":
                        u, v = _proj_uv(scene, cam, mm2bl(pm[0], pm[1], pm[2]))
                        calls.append({"label": f"BỒN MÁI INOX 2000L (+{pm[2]/1000:.2f}m)", "color": "#0284C7", "u": u, "v": v})
                    elif kd == "SOLAR_HEATER":
                        u, v = _proj_uv(scene, cam, mm2bl(pm[0], pm[1], pm[2]))
                        calls.append({"label": "THÁI DƯƠNG NĂNG 300L (ΔH≥300mm)", "color": "#DC2626", "u": u, "v": v})
                    elif kd == "UNDERGROUND_TANK":
                        u, v = _proj_uv(scene, cam, mm2bl(pm[0], pm[1], pm[2]))
                        calls.append({"label": f"BỂ NGẦM 3.0m³ ({int(pm[2])}mm)", "color": "#0284C7", "u": u, "v": v})
                    elif kd == "TRANSFER_PUMP":
                        u, v = _proj_uv(scene, cam, mm2bl(pm[0], pm[1], pm[2]))
                        calls.append({"label": "BƠM ĐẨY 750W · HÚT Ø32/ĐẨY Ø25", "color": "#EA580C", "u": u, "v": v})
                for sys_k, z_b, col_h, fmt_fn in (
                    ("CW_MAIN", 0.58, "#16A34A", lambda r: f"TRỤC LẠNH CW-PPR-Ø{int(r.get('diameter_mm') or 40)}"),
                    ("HW_MAIN", 0.45, "#DC2626", lambda r: f"TRỤC NÓNG HW-PPR-Ø{int(r.get('diameter_mm') or 32)}"),
                    ("PUMP_RISER", 0.72, "#EA580C", lambda r: f"ỐNG BƠM LÊN MÁI IW-PPR-Ø{int(r.get('diameter_mm') or 25)}"),
                ):
                    r, pm = _mid_run(sys_k, z_b)
                    if r and pm:
                        u, v = _proj_uv(scene, cam, mm2bl(*pm))
                        calls.append({"label": fmt_fn(r), "color": col_h, "u": u, "v": v})
                legend_rows = [
                    ["#16A34A", "CW-PPR Ø40/25/20", "Cấp nước lạnh PN16"],
                    ["#DC2626", "HW-PPR Ø32/20", "Cấp nước nóng PN20"],
                    ["#EA580C", "IW-PPR Ø32/25", "Bơm đẩy bể mái"],
                    ["#0284C7", "TANK / PUMP", "Bồn nước & bơm"],
                ]
            elif vname == "mep_3d_elec":
                for ep in (spec.get("elec_panels") or []):
                    pm = ep.get("pos_mm") or [1150, 9800, 1500]
                    u, v = _proj_uv(scene, cam, mm2bl(pm[0], pm[1], pm[2] if len(pm) > 2 else 1550))
                    calls.append({"label": f"TỦ {ep.get('id', 'DB')} (H=+{int(pm[2] if len(pm)>2 else 1550)}mm)", "color": "#DC2626", "u": u, "v": v})
                picked = set()
                top_sid = hab_storeys[-1][0] if hab_storeys else "F1"
                e_devs = spec.get("elec_devices") or []
                for dv in e_devs:
                    k_u = str(dv.get("kind") or "").upper()
                    pm = dv.get("pos_mm") or []
                    if len(pm) < 2:
                        continue
                    pz = float(pm[2] if len(pm) > 2 else 2800)
                    if ("LED" in k_u or "LIGHT" in k_u) and "LED" not in picked and str(dv.get("storey_id") or "") == top_sid:
                        picked.add("LED")
                        u, v = _proj_uv(scene, cam, mm2bl(pm[0], pm[1], pz))
                        calls.append({"label": f"ĐÈN LED 12W · CỐT TRẦN +{int(pz)}mm", "color": "#B45309", "u": u, "v": v})
                    elif "SWITCH" in k_u and "SW" not in picked and str(dv.get("storey_id") or "") == "F1":
                        picked.add("SW")
                        u, v = _proj_uv(scene, cam, mm2bl(pm[0], pm[1], pz))
                        calls.append({"label": f"CÔNG TẮC · H=+{int(pz)}mm", "color": "#1D4ED8", "u": u, "v": v})
                    elif "OUTLET" in k_u and "SOC" not in picked and str(dv.get("storey_id") or "") == "F1":
                        picked.add("SOC")
                        u, v = _proj_uv(scene, cam, mm2bl(pm[0], pm[1], pz))
                        calls.append({"label": f"Ổ CẮM 16A · H=+{int(pz)}mm", "color": "#1D4ED8", "u": u, "v": v})
                if "LED" not in picked:
                    for dv in e_devs:
                        k_u = str(dv.get("kind") or "").upper()
                        pm = dv.get("pos_mm") or []
                        if len(pm) >= 2 and ("LED" in k_u or "LIGHT" in k_u):
                            pz = float(pm[2] if len(pm) > 2 else 2800)
                            u, v = _proj_uv(scene, cam, mm2bl(pm[0], pm[1], pz))
                            calls.append({"label": f"ĐÈN LED 12W · CỐT TRẦN +{int(pz)}mm", "color": "#B45309", "u": u, "v": v})
                            break
                for er in (spec.get("elec_runs") or [])[:1]:
                    p1r, p2r = er.get("start_mm"), er.get("end_mm")
                    if p1r and p2r:
                        u, v = _proj_uv(scene, cam, mm2bl(0.5 * (p1r[0] + p2r[0]), 0.5 * (p1r[1] + p2r[1]), 0.5 * (p1r[2] + p2r[2])))
                        calls.append({"label": "ỐNG GEN uPVC Ø20 · Cu/PVC 2×2.5+E", "color": "#EA580C", "u": u, "v": v})
                legend_rows = [
                    ["#F59E0B", "LED 12W", "Đèn âm trần đúng cốt trần"],
                    ["#1D4ED8", "SW / SOC", "Công tắc +1250 / Ổ cắm +400mm"],
                    ["#DC2626", "MSB / DB", "Tủ điện tổng & tủ tầng"],
                    ["#EA580C", "CONDUIT Ø20", "Ống gen âm trần/tường"],
                ]
            elif vname == "mep_3d_hvac":
                hv = spec.get("hvac_system") or {}
                seen_st = set()
                for idu in (hv.get("indoor_units") or []):
                    sid_h = str(idu.get("storey_id") or "F1")
                    if sid_h in seen_st:
                        continue
                    seen_st.add(sid_h)
                    pm = idu.get("pos_mm") or [0, 0, 2800]
                    btu = int(idu.get("btu_h") or idu.get("capacity_btu") or 12000)
                    u, v = _proj_uv(scene, cam, mm2bl(pm[0], pm[1], pm[2]))
                    calls.append({"label": f"{idu.get('tag') or idu.get('id', 'IDU')} · {btu:,} BTU (+{int(pm[2])}mm)", "color": "#1D4ED8", "u": u, "v": v})
                for odu in (hv.get("outdoor_units") or [])[:1]:
                    pm = odu.get("pos_mm") or [480, 2820, 900]
                    u, v = _proj_uv(scene, cam, mm2bl(pm[0], pm[1], pm[2]))
                    calls.append({"label": f"DÀN NÓNG {odu.get('id', 'ODU')} (CÁCH TƯỜNG ≥100mm)", "color": "#334155", "u": u, "v": v})
                for cr in (hv.get("copper_runs") or [])[:1]:
                    u, v = _proj_uv(scene, cam, mm2bl(*[0.5 * (cr["start_mm"][k] + cr["end_mm"][k]) for k in range(3)]))
                    calls.append({"label": "ỐNG ĐỒNG Ø6.4/Ø12.7mm · BẢO ÔN ≥9mm", "color": "#15803D", "u": u, "v": v})
                for dr in (hv.get("condensate_runs") or [])[:1]:
                    u, v = _proj_uv(scene, cam, mm2bl(*[0.5 * (dr["start_mm"][k] + dr["end_mm"][k]) for k in range(3)]))
                    calls.append({"label": "ỐNG NGƯNG DP-uPVC Ø21mm (i≥1%)", "color": "#0284C7", "u": u, "v": v})
                legend_rows = [
                    ["#1D4ED8", "IDU", "Dàn lạnh treo tường (IDU)"],
                    ["#334155", "ODU", "Dàn nóng giải nhiệt gió"],
                    ["#15803D", "COPPER", "Ống đồng Ø6.4/Ø12.7mm"],
                    ["#0284C7", "DP-uPVC Ø21", "Thoát nước ngưng (i≥1%)"],
                ]

            _write_view_meta(args.out, vname, rx, ry, {
                "kind": "mep_callouts",
                "datums": datums_meta,
                "legend": legend_rows,
                "callouts": calls,
            })

        for tp in tmp_files:
            if os.path.isfile(tp):
                os.remove(tp)
        _cleanup_temp(tc_ghost_shell)
        _cleanup_temp(tc_solid_plumb)


if __name__ == "__main__":
    main()
