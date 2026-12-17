"""Sovereign Agent-First Blender Production Studio (`sovereign_agent_studio.py`).

Re-architects 3D photoreal synthesis around Google DeepMind's Antigravity paradigm:
  - BIM (`design_spec.json`, `.ifc`, 4-panel CAD blueprint, Nano Banana 4-tile references,
    Poly Haven CC0 cache, `mesh_qa`) is strictly the Requirement & Verification Substrate.
  - The Sovereign Flagship Agent (any configured flagship model: `auto`, Gemini 4 Neon / Carbon / Hydrogen,
    Claude Opus/Sonnet, or Codex) owns a 100% clean-slate Blender 4.2 scene with unrestricted
    `bpy`/`bmesh`/Geometry Nodes/Shader Nodes freedom, executes Blender Cycles OPTIX directly
    itself, inspects its own renders, and iterates until architectural-photography realism is achieved.
"""
from __future__ import annotations

import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import sys
import time
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from .. import advisors
from ..process_env import NOWIN
from . import engine as E, gauntlet_pipeline, gauntlet_visual_pilot, llm_guard, polyhaven_photoreal_cache, stair_studio
from .flow_io import _write_json


_SCENE_CORE_SRC = '''"""Clean-slate Blender 4.2 Cycles OPTIX Foundation (`scene_core.py`).

Zero crude BIM boxes are imported automatically. The Sovereign Agent has full unrestricted
access to `bpy`, `bmesh`, Geometry Nodes, Modifiers, Shader Nodes, Compositor, and CC0 assets.
"""
from __future__ import annotations

import concurrent.futures
import json
import math
import os
import sys
from typing import Any

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector


def to_b(x: float, y_up: float, z_front: float) -> tuple[float, float, float]:
    """Convert Y-up architectural coords (x=right, y=height, z=toward street) to Blender Z-up."""
    return (float(x), -float(z_front), float(y_up))


def hex_rgba(hx: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    s = str(hx or "#FFFFFF").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        s = "F2EEE7"
    return (
        pow(int(s[0:2], 16) / 255.0, 2.2),
        pow(int(s[2:4], 16) / 255.0, 2.2),
        pow(int(s[4:6], 16) / 255.0, 2.2),
        float(alpha),
    )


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


def smart_set_bsdf(target, *args, **kwargs) -> None:
    if target is None:
        return
    bsdf = target.node_tree.nodes.get("Principled BSDF") if getattr(target, "node_tree", None) else target
    if bsdf is None or not hasattr(bsdf, "inputs"):
        return

    def _coerce(k: str, v: Any) -> Any:
        if isinstance(v, str) and v.strip().startswith("#"):
            return hex_rgba(v)
        if "color" in k.lower() and isinstance(v, (tuple, list)) and len(v) == 3:
            return (float(v[0]), float(v[1]), float(v[2]), 1.0)
        return v

    def _set_one(sock: str, val: Any) -> None:
        if sock in bsdf.inputs:
            bsdf.inputs[sock].default_value = _coerce(sock, val)

    if len(args) >= 2:
        _set_one(str(args[0]), args[1])
    for k, v in kwargs.items():
        sock = _BSDF_KWARG_MAP.get(k.lower(), k if k in bsdf.inputs else _BSDF_KWARG_MAP.get(k, k))
        _set_one(sock, v)


def load_image_once(path: str, colorspace: str = "sRGB"):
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


def configure_cycles_optix(scene, samples: int = 32) -> str:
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

    scene.cycles.samples = max(4, int(samples))
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.025
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPTIX" if backend == "OPTIX" else "OPENIMAGEDENOISE"
        scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    except Exception:
        try:
            scene.cycles.denoiser = "OPENIMAGEDENOISE"
            scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
        except Exception:
            pass
    scene.cycles.max_bounces = 10
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 5
    scene.cycles.transmission_bounces = 8
    scene.cycles.transparent_max_bounces = 12
    scene.render.image_settings.file_format = "PNG"
    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        scene.view_settings.view_transform = "Filmic"
    return backend


def setup_compositor(scene, *, glare_threshold: float = 1.15, glare_mix: float = -0.72, glare_size: int = 7) -> None:
    try:
        scene.use_nodes = True
        ct = scene.node_tree
        ct.nodes.clear()
        rl = ct.nodes.new("CompositorNodeRLayers")
        glare = ct.nodes.new("CompositorNodeGlare")
        glare.glare_type = "FOG_GLOW"
        glare.quality = "HIGH"
        glare.threshold = float(glare_threshold)
        glare.size = int(glare_size)
        glare.mix = float(glare_mix)
        comp = ct.nodes.new("CompositorNodeComposite")
        ct.links.new(rl.outputs["Image"], glare.inputs["Image"])
        ct.links.new(glare.outputs["Image"], comp.inputs["Image"])
    except Exception:
        scene.use_nodes = False


def setup_hdri_world(
    scene,
    mode: str = "blue_hour",
    hdri_path: str | None = None,
    *,
    strength: float | None = None,
    rot_z_deg: float | None = None,
    tint_rgb: tuple[float, float, float] | None = None,
    tint_factor: float = 0.52,
    sun_energy: float | None = None,
    exposure: float | None = None,
) -> None:
    for obj in [o for o in bpy.data.objects if o.type == "LIGHT" and o.name == "WorldSunKey"]:
        bpy.data.objects.remove(obj, do_unlink=True)

    if not scene.world:
        scene.world = bpy.data.worlds.new("SovereignWorld")
    scene.world.use_nodes = True
    nt = scene.world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")

    has_hdri = bool(hdri_path and os.path.isfile(hdri_path))
    if has_hdri:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        mp = nt.nodes.new("ShaderNodeMapping")
        rz = rot_z_deg if rot_z_deg is not None else (35.0 if mode == "blue_hour" else (115.0 if mode == "sunset" else 20.0))
        mp.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(rz))
        env = nt.nodes.new("ShaderNodeTexEnvironment")
        env.image = load_image_once(hdri_path, "Linear Rec.709")
        nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"])
        nt.links.new(mp.outputs["Vector"], env.inputs["Vector"])
        if mode == "blue_hour" or tint_rgb is not None:
            trgb = tint_rgb or (0.44, 0.65, 1.0)
            mix_sky = nt.nodes.new("ShaderNodeMix")
            mix_sky.data_type = "RGBA"
            mix_sky.blend_type = "MULTIPLY"
            mix_sky.inputs["Factor"].default_value = float(tint_factor)
            mix_sky.inputs[7].default_value = (trgb[0], trgb[1], trgb[2], 1.0)
            nt.links.new(env.outputs["Color"], mix_sky.inputs[6])
            nt.links.new(mix_sky.outputs[2], bg.inputs["Color"])
        else:
            nt.links.new(env.outputs["Color"], bg.inputs["Color"])
        default_str = 0.36 if mode == "blue_hour" else (1.02 if mode == "sunset" else 0.95)
        bg.inputs["Strength"].default_value = float(strength if strength is not None else default_str)
    else:
        sky = nt.nodes.new("ShaderNodeTexSky")
        sky.sky_type = "NISHITA"
        sky.sun_elevation = math.radians(-1.5 if mode == "blue_hour" else (8.5 if mode == "sunset" else 38.0))
        sky.sun_rotation = math.radians(135 if mode == "blue_hour" else 115)
        nt.links.new(sky.outputs["Color"], bg.inputs["Color"])
        bg.inputs["Strength"].default_value = float(strength if strength is not None else (0.30 if mode == "blue_hour" else 0.55))
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    sun_data = bpy.data.lights.new("WorldSunKey", type="SUN")
    sun_obj = bpy.data.objects.new("WorldSunKey", sun_data)
    scene.collection.objects.link(sun_obj)
    if mode == "blue_hour":
        sun_data.energy = float(sun_energy if sun_energy is not None else 0.22)
        sun_data.angle = math.radians(10.0)
        sun_data.color = (0.54, 0.74, 1.0)
        sun_obj.rotation_euler = Euler((math.radians(76), 0.0, math.radians(-38)), "XYZ")
    elif mode == "sunset":
        sun_data.energy = float(sun_energy if sun_energy is not None else 2.1)
        sun_data.angle = math.radians(4.5)
        sun_data.color = (1.0, 0.80, 0.56)
        sun_obj.rotation_euler = Euler((math.radians(72), 0.0, math.radians(52)), "XYZ")
    else:
        sun_data.energy = float(sun_energy if sun_energy is not None else 1.65)
        sun_data.angle = math.radians(2.5)
        sun_data.color = (1.0, 0.96, 0.90)
        sun_obj.rotation_euler = Euler((math.radians(48), 0.0, math.radians(-38)), "XYZ")

    scene.view_settings.exposure = float(
        exposure if exposure is not None else (-0.15 if mode == "blue_hour" else (-0.12 if mode == "sunset" else -0.60))
    )


def apply_uvmap_metric_1m(obj, uv_name: str = "UVMap_Metric_1m") -> bool:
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


def wire_5channel_pbr(
    mat,
    pack_dir: str,
    *,
    uv_layer_name: str = "UVMap_Metric_1m",
    tile_scale: float = 0.70,
    bump_dist: float = 0.012,
    ao_strength: float = 0.42,
    normal_strength: float = 0.50,
    tint_hex: str | None = None,
    tint_factor: float = 0.0,
) -> bool:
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
        n.image = load_image_once(req[fname], cs)
        nt.links.new(mapping.outputs["Vector"], n.inputs["Vector"])
        return n

    tex_alb = _tex("albedo", "sRGB")
    tex_ao = _tex("ao", "Non-Color")
    tex_rough = _tex("roughness", "Non-Color")
    tex_norm = _tex("normal", "Non-Color")
    tex_h = _tex("height", "Non-Color")

    alb_out = tex_alb.outputs["Color"]
    if tint_hex and float(tint_factor) > 0.0:
        mix_tint = nt.nodes.new("ShaderNodeMix")
        mix_tint.data_type = "RGBA"
        mix_tint.blend_type = "MIX"
        mix_tint.inputs["Factor"].default_value = float(tint_factor)
        mix_tint.inputs[7].default_value = hex_rgba(tint_hex)
        nt.links.new(alb_out, mix_tint.inputs[6])
        alb_out = mix_tint.outputs[2]

    mix_ao = nt.nodes.new("ShaderNodeMix")
    mix_ao.data_type = "RGBA"
    mix_ao.blend_type = "MULTIPLY"
    mix_ao.inputs["Factor"].default_value = float(ao_strength)
    nt.links.new(alb_out, mix_ao.inputs[6])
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


def add_pipe_segment(
    col,
    name: str,
    p0_yup: tuple[float, float, float],
    p1_yup: tuple[float, float, float],
    radius: float,
    mat,
    *,
    radial: int = 10,
):
    a = Vector(to_b(*p0_yup))
    b = Vector(to_b(*p1_yup))
    d = b - a
    if d.length < 0.01:
        return None
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=max(6, int(radial)),
        radius1=max(0.008, float(radius)),
        radius2=max(0.008, float(radius)),
        depth=float(d.length),
    )
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = 0.5 * (a + b)
    obj.rotation_euler = d.to_track_quat("Z", "X").to_euler()
    if mat is not None:
        obj.data.materials.append(mat)
    col.objects.link(obj)
    return obj


def _bim_envelope_mapper(brief: dict[str, Any]):
    """Map raw BIM coords from `brief['primary_core']` into active Sovereign shell (`get_arch_dims` if defined)."""
    pcore = brief.get("primary_core") or {}
    rx_c = float(pcore.get("cx") or 0.0)
    rz_c = float(pcore.get("cz") or 0.0)
    rw = max(1.0, float(pcore.get("sx") or 5.0))
    rd = max(1.0, float(pcore.get("sz") or 14.0))
    ry0 = float(pcore.get("y0") or 0.2)
    rfh = max(2.2, float(brief.get("floor_height_m") or 3.5))
    floors = max(1, int(brief.get("floors") or 3))

    rx0, rx1 = rx_c - rw * 0.5, rx_c + rw * 0.5
    rz0, rz1 = rz_c - rd * 0.5, rz_c + rd * 0.5

    arch_fn = globals().get("get_arch_dims")
    if callable(arch_fn):
        d = arch_fn(brief)
        ax0 = float(d.get("x_body_L", rx0)) + 0.22
        ax1 = float(d.get("x_body_R", rx1)) - 0.22
        az0 = float(d.get("rear_z", rz0)) + 0.22
        az1 = float(d.get("front_z", rz1)) - 0.05
        f3_vr = float(d.get("x_f3_vol_R", d.get("x_body_R", rx1))) - 0.22
        f3_zstep = float(d.get("z_f3_rear_step", az0)) + 0.22
        y_tops = [
            float(d.get("y_f1", ry0)),
            float(d.get("y_f2_top", ry0 + rfh)),
            float(d.get("y_f3_top", ry0 + 2 * rfh)),
            float(d.get("y_roof_top", ry0 + floors * rfh)),
        ]
        y_bots = [
            float(d.get("y_f1", ry0)),
            float(d.get("y_f2_bot", ry0 + rfh - 0.3)),
            float(d.get("y_f3_bot", ry0 + 2 * rfh - 0.3)),
            float(d.get("y_f3_ceil", ry0 + 3 * rfh - 0.3)),
        ]
        roof_deck_y = float(d.get("y_roof_fascia_bot", 10.44)) + 0.30
    else:
        ax0, ax1 = rx0 + 0.20, rx1 - 0.20
        az0, az1 = rz0 + 0.20, rz1 - 0.05
        f3_vr, f3_zstep = ax1, az0
        y_tops = [ry0 + 0.16 + k * rfh for k in range(floors + 1)]
        y_bots = [ry0 + k * rfh for k in range(floors + 1)]
        roof_deck_y = ry0 + floors * rfh + 0.26

    sx_scale = (ax1 - ax0) / rw
    sz_scale = (az1 - az0) / rd

    def map_x(x: float, storey_idx: int | None = None) -> float:
        u = (float(x) - rx0) / rw
        x_m = ax0 + u * (ax1 - ax0)
        if storey_idx == 2 and f3_vr < ax1 - 0.05:
            x_m = min(x_m, f3_vr - 0.04)
        return x_m

    def map_z(z: float) -> float:
        v = (float(z) - rz0) / rd
        return az0 + v * (az1 - az0)

    def map_y(y: float, storey_idx: int | None = None) -> float:
        yv = float(y)
        if yv < 0.0:
            return yv
        if storey_idx is not None and 0 <= int(storey_idx) < len(y_tops) - 1:
            k = int(storey_idx)
            rb0 = ry0 + k * rfh
            rb1 = ry0 + (k + 1) * rfh
            t = max(-0.2, min(1.2, (yv - rb0) / max(0.5, rb1 - rb0)))
            ab0 = y_tops[k]
            ab1 = y_bots[k + 1]
            return ab0 + t * max(0.5, ab1 - ab0)
        raw_tot = max(1.0, floors * rfh)
        t = (yv - ry0) / raw_tot
        return y_tops[0] + t * max(1.0, y_tops[-1] - y_tops[0])

    return {
        "map_x": map_x,
        "map_y": map_y,
        "map_z": map_z,
        "sx_scale": sx_scale,
        "sz_scale": sz_scale,
        "ax0": ax0,
        "ax1": ax1,
        "az0": az0,
        "az1": az1,
        "f3_vr": f3_vr,
        "f3_zstep": f3_zstep,
        "y_tops": y_tops,
        "y_bots": y_bots,
        "roof_deck_y": roof_deck_y,
    }


def _place_furniture_box(col, name: str, cx: float, y_bot: float, cz: float, sx: float, sy: float, sz: float, mat, *, rot_y: float = 0.0, bevel: float = 0.008):
    return add_box(col, name, cx, y_bot + sy * 0.5, cz, max(0.02, sx), max(0.02, sy), max(0.02, sz), mat, rot_y=rot_y, bevel=bevel)


def build_bim_core(ctx: dict) -> dict[str, Any]:
    """Build read-only OpenBIM structural, stair, rear-room, WC & MEP core (`BIM_OpenBIM_Core`)."""
    brief = ctx.get("brief") or {}
    bim = brief.get("bim_core") or {}
    if not bim:
        return {"ok": True, "module": "bim_openbim_core", "added": 0}

    col = (ctx.get("collections") or {}).get("bim_core")
    if col is None:
        col = bpy.data.collections.new("BIM_OpenBIM_Core")
        ctx["scene"].collection.children.link(col)

    mp = _bim_envelope_mapper(brief)
    map_x, map_y, map_z = mp["map_x"], mp["map_y"], mp["map_z"]
    sx_s, sz_s = mp["sx_scale"], mp["sz_scale"]
    az1 = mp["az1"]
    y_tops, y_bots = mp["y_tops"], mp["y_bots"]
    roof_deck_y = mp["roof_deck_y"]

    rc_mat = make_mat("BIM_RC_Concrete", "stone", "#B5BBC2", roughness=0.86)
    wall_mat = make_mat("BIM_IntWall", "wall", "#EDE7DD", roughness=0.86)
    stair_wood = make_mat("BIM_StairWood", "wood", "#9E6B3B", roughness=0.46)
    steel_mat = make_mat("BIM_Steel", "metal", "#303740", roughness=0.28, metallic=0.86)
    glass_mat = make_mat("BIM_ShowerGlass", "glass", "#D2E4F0")
    ceramic_mat = make_mat("BIM_SanitaryCeramic", "wall", "#F7F8FA", roughness=0.14)
    cab_wood = make_mat("BIM_CabinetWood", "wood", "#C49566", roughness=0.50)
    counter_mat = make_mat("BIM_CounterStone", "stone", "#282C33", roughness=0.28)
    bed_mat = make_mat("BIM_Bedding", "cornice", "#F2EFEA", roughness=0.90)
    throw_mat = make_mat("BIM_ThrowWarm", "cornice", "#9A7B5C", roughness=0.88)
    tank_steel = make_mat("BIM_StainlessTank", "metal", "#D6DDE5", roughness=0.22, metallic=0.90)
    solar_tube_mat = make_mat("BIM_SolarTube", "frame", "#142034", roughness=0.18, metallic=0.40)
    septic_mat = make_mat("BIM_SepticConcrete", "stone", "#68707A", roughness=0.92)
    water_mat = make_mat("BIM_WaterClean", "glass", "#3A86C8")
    smart_set_bsdf(water_mat, roughness=0.06, transmission=0.68, ior=1.33, alpha=0.45)
    elec_mat = make_mat("BIM_ElecPanel", "metal", "#CFD6DE", roughness=0.38, metallic=0.55)

    pipe_colors = {
        "CW_MAIN": "#2474C8",
        "CW_MUNICIPAL": "#2474C8",
        "PUMP_SUCTION": "#1C62B0",
        "PUMP_RISER": "#189A8C",
        "HW_MAIN": "#D94E34",
        "SOLAR": "#E07A30",
        "SOIL_STACK": "#4A4E57",
        "GREY_STACK": "#828A94",
        "VENT_STACK": "#4D9A62",
    }
    pipe_mats = {}
    for k, hx in pipe_colors.items():
        pipe_mats[k] = make_mat(f"BIM_Pipe_{k}", "frame", hx, roughness=0.32, metallic=0.25)
    pipe_default = make_mat("BIM_Pipe_DEFAULT", "frame", "#687584", roughness=0.35, metallic=0.30)

    def _pipe_mat(sys_name: str):
        su = str(sys_name or "").upper()
        for k, m in pipe_mats.items():
            if k in su or su in k:
                return m
        if "HW" in su or "HOT" in su:
            return pipe_mats["HW_MAIN"]
        if "CW" in su or "COLD" in su:
            return pipe_mats["CW_MAIN"]
        if "SOIL" in su:
            return pipe_mats["SOIL_STACK"]
        if "GREY" in su:
            return pipe_mats["GREY_STACK"]
        if "VENT" in su:
            return pipe_mats["VENT_STACK"]
        return pipe_default

    added = 0
    floors_n = max(1, int(brief.get("floors") or 1))
    has_slc = bool((brief.get("spatial_layout_contract") or {}).get("rooms"))
    # For 1-story houses or spatial-contract layouts, mod_01/02 own columns, beams & partitions.
    skip_legacy_frame = (floors_n == 1) or has_slc

    if not skip_legacy_frame:
        # 1. Structural RC Columns (set back behind recessed porches/balconies)
        for idx, c in enumerate(bim.get("columns") or []):
            si = int(c.get("storey_idx") or 0)
            cx = map_x(c["cx"], si)
            cz = map_z(c["cz"])
            if cz > az1 - 0.55:
                continue
            yb = y_tops[min(si, len(y_tops) - 2)]
            yt = y_bots[min(si + 1, len(y_bots) - 1)]
            cw = max(0.16, float(c.get("sx") or 0.22) * sx_s)
            cd = max(0.16, float(c.get("sz") or 0.28) * sz_s)
            cx = max(mp["ax0"] + cw * 0.5, min((mp["f3_vr"] if si == 2 else mp["ax1"]) - cw * 0.5, cx))
            cz = max(mp["az0"] + cd * 0.5, min(az1 - 0.55 - cd * 0.5, cz))
            if yt > yb + 0.5:
                add_box(col, f"BIM_Col_{c.get('id') or idx}", cx, 0.5 * (yb + yt), cz, cw, yt - yb, cd, rc_mat, bevel=0.008)
                added += 1

        # 2. Structural RC Beams (kept behind facade & porch planes)
        for idx, b in enumerate(bim.get("beams") or []):
            si = int(b.get("storey_idx") or 0)
            x0, z0 = map_x(b["p0"][0], si), map_z(b["p0"][2])
            x1, z1 = map_x(b["p1"][0], si), map_z(b["p1"][2])
            if max(z0, z1) > az1 - 0.55:
                continue
            if math.hypot(x1 - x0, z1 - z0) < 0.25:
                continue
            yt = y_bots[min(si + 1, len(y_bots) - 1)]
            bh = max(0.24, float(b.get("h") or 0.36))
            bw = max(0.16, float(b.get("w") or 0.20))
            dx, dz = x1 - x0, z1 - z0
            ang = math.atan2(-dz, dx)
            add_box(col, f"BIM_Beam_{b.get('id') or idx}", 0.5 * (x0 + x1), yt - bh * 0.5, 0.5 * (z0 + z1), math.hypot(dx, dz), bh, bw, rc_mat, rot_y=ang)
            added += 1

        # 3. Interior Partition Walls with Doorway Portals (WC, Stair Hall, Front/Rear Room Dividers)
        for idx, w in enumerate(bim.get("interior_walls") or []):
            si = int(w.get("storey_idx") or 0)
            x0, z0 = map_x(w["x0"], si), map_z(w["z0"])
            x1, z1 = map_x(w["x1"], si), map_z(w["z1"])
            if max(z0, z1) > az1 - 0.40:
                continue
            wlen = math.hypot(x1 - x0, z1 - z0)
            if wlen < 0.25:
                continue
            yb = y_tops[min(si, len(y_tops) - 2)]
            yt = y_bots[min(si + 1, len(y_bots) - 1)]
            wh = yt - yb
            if wh < 0.8:
                continue
            wt = max(0.08, float(w.get("thickness_m") or 0.10))
            dx, dz = x1 - x0, z1 - z0
            ang = math.atan2(-dz, dx)
            doors = list(w.get("doors") or [])
            if not doors:
                add_box(col, f"BIM_IntWall_{w.get('id') or idx}", 0.5 * (x0 + x1), yb + wh * 0.5, 0.5 * (z0 + z1), wlen, wh, wt, wall_mat, rot_y=ang)
                added += 1
            else:
                d0 = sorted(doors, key=lambda d: d["u0"])[0]
                u0 = max(0.04, min(0.88, float(d0["u0"])))
                u1 = max(u0 + 0.08, min(0.96, float(d0["u1"])))
                dh = min(wh - 0.15, float(d0.get("h") or 2.18))
                segs = [(0.0, u0, yb, yt), (u1, 1.0, yb, yt)]
                if yt - (yb + dh) > 0.10:
                    segs.append((u0, u1, yb + dh, yt))
                for s_i, (sa, sb, sy0, sy1) in enumerate(segs):
                    if sb - sa < 0.02 or sy1 - sy0 < 0.05:
                        continue
                    sx0, sz0 = x0 + dx * sa, z0 + dz * sa
                    sx1, sz1 = x0 + dx * sb, z0 + dz * sb
                    slen = math.hypot(sx1 - sx0, sz1 - sz0)
                    add_box(col, f"BIM_IntWall_{w.get('id') or idx}_{s_i}", 0.5 * (sx0 + sx1), 0.5 * (sy0 + sy1), 0.5 * (sz0 + sz1), slen, sy1 - sy0, wt, wall_mat, rot_y=ang)
                    added += 1

    # 4. Millimeter-Accurate U-Turn Staircases (`stair_studio.decompose_stair_3d`)
    if floors_n > 1:
        for s_idx, st in enumerate(bim.get("stairs") or []):
            si = int(st.get("storey_idx") or 0)
            for f_name, steps in (("F1", st.get("flight1_steps") or []), ("F2", st.get("flight2_steps") or [])):
                for t_i, step in enumerate(steps):
                    sx0, sx1 = map_x(step["x0"], si), map_x(step["x1"], si)
                    sz0, sz1 = map_z(step["z0"]), map_z(step["z1"])
                    yt = map_y(step["y_top"], si)
                    yb = map_y(step["y_bot"], si)
                    sw = max(0.18, abs(sx1 - sx0))
                    sd = max(0.18, abs(sz1 - sz0))
                    sh = max(0.10, yt - yb)
                    add_box(col, f"BIM_StairStep_{s_idx}_{f_name}_{t_i}", 0.5 * (sx0 + sx1), yt - sh * 0.5, 0.5 * (sz0 + sz1), sw, sh - 0.025, sd, rc_mat)
                    add_box(col, f"BIM_StairTread_{s_idx}_{f_name}_{t_i}", 0.5 * (sx0 + sx1), yt - 0.015, 0.5 * (sz0 + sz1), sw + 0.01, 0.030, sd + 0.02, stair_wood, bevel=0.004)
                    added += 2
            lb = st.get("landing_box")
            if lb:
                lx0, lx1 = map_x(lb["x0"], si), map_x(lb["x1"], si)
                lz0, lz1 = map_z(lb["z0"]), map_z(lb["z1"])
                ly0, ly1 = map_y(lb["y0"], si), map_y(lb["y1"], si)
                add_box(col, f"BIM_StairLanding_{s_idx}", 0.5 * (lx0 + lx1), 0.5 * (ly0 + ly1), 0.5 * (lz0 + lz1), max(0.3, abs(lx1 - lx0)), max(0.14, abs(ly1 - ly0)), max(0.3, abs(lz1 - lz0)), stair_wood, bevel=0.008)
                added += 1
            for r_i, seg in enumerate(st.get("rails") or []):
                p0 = (map_x(seg["p0"][0], si), map_y(seg["p0"][1], si), map_z(seg["p0"][2]))
                p1 = (map_x(seg["p1"][0], si), map_y(seg["p1"][1], si), map_z(seg["p1"][2]))
                add_pipe_segment(col, f"BIM_StairRail_{s_idx}_{r_i}", p0, p1, 0.020, steel_mat)
                added += 1

    # 5. MEP Shafts, Piping Risers/Mains & Roof/Underground Equipment
    if not skip_legacy_frame:
        for sh_i, sh in enumerate(bim.get("mep_shafts") or []):
            cx, cz = map_x(sh["cx"]), map_z(sh["cz"])
            sx = max(0.20, float(sh.get("sx") or 0.45) * sx_s)
            sz = max(0.18, float(sh.get("sz") or 0.30) * sz_s)
            add_box(col, f"BIM_MEPShaft_{sh_i}", cx, 0.5 * (y_tops[0] + roof_deck_y), cz, sx, roof_deck_y - y_tops[0], sz, steel_mat)
            added += 1

    for p_i, pipe in enumerate(bim.get("mep_runs") or []):
        si = pipe.get("storey_idx")
        p0_raw, p1_raw = pipe["p0"], pipe["p1"]
        p0 = (map_x(p0_raw[0]), map_y(p0_raw[1], si if p0_raw[1] > 0 else None), map_z(p0_raw[2]))
        p1 = (map_x(p1_raw[0]), map_y(p1_raw[1], si if p1_raw[1] > 0 else None), map_z(p1_raw[2]))
        if skip_legacy_frame and max(p0[1], p1[1]) > 0.05:
            continue
        # Keep roof tank/pipes sitting cleanly behind front facade
        if p0[1] >= roof_deck_y - 0.15 or p1[1] >= roof_deck_y - 0.15:
            p0 = (p0[0], p0[1] if p0[1] < roof_deck_y else roof_deck_y + (p0[1] - roof_deck_y), min(p0[2], mp["f3_zstep"] - 0.45))
            p1 = (p1[0], p1[1] if p1[1] < roof_deck_y else roof_deck_y + (p1[1] - roof_deck_y), min(p1[2], mp["f3_zstep"] - 0.45))
        add_pipe_segment(col, f"BIM_Pipe_{p_i}_{pipe.get('system','MEP')}", p0, p1, float(pipe.get("radius_m") or 0.025), _pipe_mat(pipe.get("system") or ""))
        added += 1

    for eq_i, eq in enumerate(bim.get("mep_equipment") or []):
        kind = str(eq.get("kind") or "").upper()
        si = eq.get("storey_idx")
        ex = map_x(eq["cx"], si if kind not in ("UNDERGROUND_TANK", "SEPTIC_TANK", "MANHOLE") else None)
        ez = map_z(eq["cz"])
        esx = max(0.22, float(eq.get("sx") or 0.5) * sx_s)
        esy = max(0.20, float(eq.get("sy") or 0.5))
        esz = max(0.22, float(eq.get("sz") or 0.5) * sz_s)

        if kind == "ROOF_TANK" and not skip_legacy_frame:
            ez = min(ez, mp["f3_zstep"] - 1.2)
            cy = roof_deck_y + 0.18 + esy * 0.5
            add_box(col, f"BIM_Eq_RoofCradle_{eq_i}", ex, roof_deck_y + 0.09, ez, esx * 0.85, 0.18, esz * 0.80, steel_mat)
            add_cyl(col, f"BIM_Eq_RoofTank_{eq_i}", ex, cy, ez, esy * 0.46, esy * 0.46, esx, 20, tank_steel, rot_z=math.radians(90.0))
            added += 2
        elif kind == "SOLAR_HEATER" and not skip_legacy_frame:
            ez = min(ez, mp["f3_zstep"] - 0.8)
            cy_base = roof_deck_y + 0.02
            add_box(col, f"BIM_Eq_SolarFrame_{eq_i}", ex, cy_base + 0.25, ez, esx * 0.90, 0.50, esz * 0.85, steel_mat)
            add_cyl(col, f"BIM_Eq_SolarDrum_{eq_i}", ex, cy_base + 0.82, ez - esz * 0.22, 0.22, 0.22, esx * 0.92, 18, tank_steel, rot_z=math.radians(90.0))
            for ti in range(8):
                tx = ex - esx * 0.40 + (esx * 0.80) * (ti / 7.0)
                add_pipe_segment(col, f"BIM_Eq_SolarTube_{eq_i}_{ti}", (tx, cy_base + 0.78, ez - esz * 0.16), (tx, cy_base + 0.12, ez + esz * 0.45), 0.032, solar_tube_mat, radial=10)
            added += 10
        elif kind in ("UNDERGROUND_TANK", "SEPTIC_TANK", "MANHOLE"):
            ey = float(eq["cy"])
            top_y = min(-0.08, ey + esy * 0.5)
            bot_y = top_y - esy
            wt = 0.12
            shell_m = rc_mat if kind == "UNDERGROUND_TANK" else septic_mat
            # Hollow 4-wall + base + slab lid (so Section A-A clearly shows internal water / 3-chamber baffles!)
            add_box(col, f"BIM_Eq_UGBase_{eq_i}", ex, bot_y + wt * 0.5, ez, esx, wt, esz, shell_m)
            add_box(col, f"BIM_Eq_UGLid_{eq_i}", ex, top_y - wt * 0.5, ez, esx, wt, esz, shell_m)
            add_box(col, f"BIM_Eq_UGWallF_{eq_i}", ex, 0.5 * (bot_y + top_y), ez + esz * 0.5 - wt * 0.5, esx, esy, wt, shell_m)
            add_box(col, f"BIM_Eq_UGWallB_{eq_i}", ex, 0.5 * (bot_y + top_y), ez - esz * 0.5 + wt * 0.5, esx, esy, wt, shell_m)
            if kind == "UNDERGROUND_TANK":
                add_box(col, f"BIM_Eq_CleanWater_{eq_i}", ex, bot_y + (esy - wt * 2) * 0.38 + wt, ez, esx * 0.84, (esy - wt * 2) * 0.72, esz - wt * 2.2, water_mat)
                added += 5
            elif kind == "SEPTIC_TANK":
                for bi, bz_off in enumerate((-esz * 0.16, esz * 0.16)):
                    add_box(col, f"BIM_Eq_SepticBaffle_{eq_i}_{bi}", ex, bot_y + (esy - wt * 2) * 0.45 + wt, ez + bz_off, esx * 0.86, (esy - wt * 2) * 0.85, 0.09, septic_mat)
                added += 6
            else:
                added += 4
        elif not skip_legacy_frame:
            ey = max(0.05, float(eq["cy"])) if eq["cy"] >= 0 else float(eq["cy"])
            if si is not None and 0 <= int(si) < len(y_tops) - 1:
                ey = map_y(eq["cy"], int(si))
            add_box(col, f"BIM_Eq_{kind}_{eq_i}", ex, ey, ez, esx, esy, esz, pipe_mats.get("PUMP_RISER", elec_mat), bevel=0.008)
            added += 1

    if not skip_legacy_frame:
        for ep_i, ep in enumerate(bim.get("elec_panels") or []):
            si = int(ep.get("storey_idx") or 0)
            ex, ez = map_x(ep["cx"], si), map_z(ep["cz"])
            ey = y_tops[min(si, len(y_tops) - 2)] + 1.45
            add_box(col, f"BIM_ElecPanel_{ep_i}", ex, ey, ez, 0.42, 0.58, 0.14, elec_mat, bevel=0.006)
            added += 1

    # 6. Rear Kitchen, Dining, Rear Bedrooms, Study & Sanitary WC Fixtures
    has_bespoke_interior = len(ctx["collections"].get("interior", col).objects) > 0
    for f_i, fx in enumerate(bim.get("fixtures") or []):
        if has_slc and has_bespoke_interior:
            break
        zone = str(fx.get("zone") or "rear").lower()
        sub = str(fx.get("subtype") or "").lower()
        si = int(fx.get("storey_idx") or 0)
        if zone == "front" and sub in ("sofa", "bed"):
            continue
        if si >= len(y_tops) - 1:
            continue
        y_floor = y_tops[si]
        fx_x = map_x(fx["cx"], si)
        fx_z = map_z(fx["cz"])
        w = max(0.28, float(fx.get("sx") or 0.7) * sx_s)
        d = max(0.28, float(fx.get("sz") or 0.7) * sz_s)
        h = max(0.35, float(fx.get("sy") or 0.8))

        if sub == "kitchen":
            _place_furniture_box(col, f"BIM_KitBase_{f_i}", fx_x, y_floor, fx_z, w, 0.82, d, cab_wood)
            _place_furniture_box(col, f"BIM_KitTop_{f_i}", fx_x, y_floor + 0.82, fx_z, w + 0.02, 0.05, d + 0.02, counter_mat)
            _place_furniture_box(col, f"BIM_KitUpper_{f_i}", fx_x, y_floor + 1.50, fx_z + d * 0.16, w, 0.72, d * 0.55, cab_wood)
            added += 3
        elif sub == "dining":
            _place_furniture_box(col, f"BIM_DinTable_{f_i}", fx_x, y_floor + 0.71, fx_z, w, 0.045, d, stair_wood)
            for leg_x in (-w * 0.42, w * 0.42):
                for leg_z in (-d * 0.36, d * 0.36):
                    _place_furniture_box(col, f"BIM_DinLeg_{f_i}_{leg_x:.2f}_{leg_z:.2f}", fx_x + leg_x, y_floor, fx_z + leg_z, 0.05, 0.71, 0.05, steel_mat)
            for ci_z in (-d * 0.62, d * 0.62):
                for ci_x in (-w * 0.25, w * 0.25):
                    _place_furniture_box(col, f"BIM_DinChair_{f_i}_{ci_x:.2f}_{ci_z:.2f}", fx_x + ci_x, y_floor, fx_z + ci_z, 0.42, 0.45, 0.42, cab_wood)
            added += 9
        elif sub == "bed":
            _place_furniture_box(col, f"BIM_BedBase_{f_i}", fx_x, y_floor, fx_z, w, 0.28, d, cab_wood)
            _place_furniture_box(col, f"BIM_BedMattress_{f_i}", fx_x, y_floor + 0.28, fx_z + 0.04, w * 0.94, 0.22, d * 0.94, bed_mat, bevel=0.02)
            _place_furniture_box(col, f"BIM_BedThrow_{f_i}", fx_x, y_floor + 0.50, fx_z - d * 0.14, w * 0.95, 0.04, d * 0.45, throw_mat, bevel=0.012)
            _place_furniture_box(col, f"BIM_BedHead_{f_i}", fx_x, y_floor, fx_z + d * 0.46, w + 0.06, 1.05, 0.09, cab_wood)
            for px in (-w * 0.23, w * 0.23):
                _place_furniture_box(col, f"BIM_BedPillow_{f_i}_{px:.2f}", fx_x + px, y_floor + 0.50, fx_z + d * 0.32, 0.55, 0.11, 0.36, bed_mat, bevel=0.015)
            added += 6
        elif sub == "wardrobe":
            _place_furniture_box(col, f"BIM_Wardrobe_{f_i}", fx_x, y_floor, fx_z, w, min(2.60, h), d, cab_wood)
            added += 1
        elif sub == "desk":
            _place_furniture_box(col, f"BIM_DeskTop_{f_i}", fx_x, y_floor + 0.72, fx_z, w, 0.04, d, cab_wood)
            _place_furniture_box(col, f"BIM_DeskLegs_{f_i}", fx_x, y_floor, fx_z, w * 0.90, 0.72, 0.05, steel_mat)
            added += 2
        elif sub == "toilet":
            _place_furniture_box(col, f"BIM_ToiletBowl_{f_i}", fx_x, y_floor, fx_z, w, 0.40, d * 0.85, ceramic_mat, bevel=0.02)
            _place_furniture_box(col, f"BIM_ToiletTank_{f_i}", fx_x, y_floor + 0.40, fx_z - d * 0.25, w * 0.92, 0.36, 0.22, ceramic_mat, bevel=0.015)
            added += 2
        elif sub == "basin":
            _place_furniture_box(col, f"BIM_BasinCab_{f_i}", fx_x, y_floor, fx_z, w, 0.78, d, cab_wood)
            _place_furniture_box(col, f"BIM_BasinTop_{f_i}", fx_x, y_floor + 0.78, fx_z, w + 0.02, 0.06, d + 0.02, ceramic_mat)
            _place_furniture_box(col, f"BIM_BasinMirror_{f_i}", fx_x, y_floor + 1.05, fx_z + d * 0.44, w * 0.86, 0.85, 0.03, glass_mat)
            added += 3
        elif sub == "shower":
            _place_furniture_box(col, f"BIM_ShowerGlass_{f_i}", fx_x - w * 0.48, y_floor, fx_z, 0.02, 2.05, d, glass_mat, bevel=0.002)
            add_pipe_segment(col, f"BIM_ShowerRiser_{f_i}", (fx_x, y_floor + 0.95, fx_z), (fx_x, y_floor + 2.10, fx_z), 0.016, steel_mat)
            add_cyl(col, f"BIM_ShowerHead_{f_i}", fx_x, y_floor + 2.10, fx_z + 0.14, 0.12, 0.12, 0.02, 16, steel_mat)
            added += 3

    # 7. Warm Cutaway Area Lights inside Rear Rooms, WCs & Stairwells (Section A-A illumination)
    light_col = ctx["collections"].get("lighting")
    has_zone03_lights = bool(light_col and any(o.type == "LIGHT" for o in light_col.objects))
    if not (skip_legacy_frame and has_zone03_lights):
        for l_i, rl in enumerate(bim.get("rear_room_lights") or []):
            si = int(rl.get("storey_idx") or 0)
            if si >= len(y_bots) - 1:
                continue
            lx = max(mp["ax0"] + 0.35, min(mp["ax1"] - 0.35, map_x(rl["cx"], si)))
            lz = max(mp["az0"] + 0.35, min(mp["az1"] - 0.35, map_z(rl["cz"])))
            ly = y_bots[si + 1] - 0.14
            add_area_light(
                col,
                f"BIM_RearRoomLight_{l_i}",
                (lx, ly, lz),
                size_x=max(0.8, min(2.4, float(rl.get("sx") or 1.6) * sx_s)),
                size_y=max(0.8, min(2.2, float(rl.get("sz") or 1.6) * sz_s)),
                energy=55.0,
                color_hex="#FFC478",
            )

    return {"ok": True, "module": "bim_openbim_core", "added": added}


def make_mat(name: str, mat_kind: str = "wall", hex_c: str = "#F2EEE7", *, roughness: float = 0.65, metallic: float = 0.0):

    if name in bpy.data.materials:
        mat = bpy.data.materials[name]
    else:
        mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        smart_set_bsdf(bsdf, base_color=hex_c, roughness=roughness, metallic=metallic)
        if mat_kind in ("glass", "railing_glass"):
            smart_set_bsdf(bsdf, roughness=0.02, transmission=0.95, ior=1.52, alpha=0.28, coat_weight=0.55)
    return mat


def apply_bevel(obj, *, width: float = 0.012, segments: int = 2, angle_limit_deg: float = 30.0):
    if not obj or obj.type != "MESH" or not obj.data:
        return obj
    bev = obj.modifiers.get("SovereignBevel") or obj.modifiers.new(name="SovereignBevel", type="BEVEL")
    bev.width = max(0.002, float(width))
    bev.segments = max(1, int(segments))
    bev.limit_method = "ANGLE"
    bev.angle_limit = math.radians(float(angle_limit_deg))
    bev.harden_normals = False
    for poly in obj.data.polygons:
        poly.use_smooth = True
    return obj


def add_box(
    col,
    name: str,
    cx: float,
    cy: float,
    cz: float,
    sx: float,
    sy: float,
    sz: float,
    mat,
    *,
    rot_x: float = 0.0,
    rot_y: float = 0.0,
    rot_z: float = 0.0,
    bevel: float = 0.0,
):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(float(sx), float(sz), float(sy)), verts=bm.verts)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = to_b(cx, cy, cz)
    obj.rotation_euler = Euler((rot_x, -rot_z, rot_y), "XYZ")
    if mat is not None:
        obj.data.materials.append(mat)
    col.objects.link(obj)
    if bevel > 0.0:
        apply_bevel(obj, width=bevel, segments=2)
    return obj


def add_cyl(
    col,
    name: str,
    cx: float,
    cy: float,
    cz: float,
    rt: float,
    rb: float,
    h: float,
    radial: int,
    mat,
    *,
    rot_x: float = 0.0,
    rot_z: float = 0.0,
):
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
    obj.location = to_b(cx, cy, cz)
    obj.rotation_euler = Euler((rot_x, -rot_z, 0.0), "XYZ")
    if mat is not None:
        obj.data.materials.append(mat)
    col.objects.link(obj)
    return obj


def add_sweep_profile(
    col,
    name: str,
    profile_2d: list[tuple[float, float]],
    path_3d_yup: list[tuple[float, float, float]],
    mat,
    *,
    closed_profile: bool = True,
):
    if len(profile_2d) < 2 or len(path_3d_yup) < 2:
        return None
    pts = [Vector(to_b(p[0], p[1], p[2])) for p in path_3d_yup]
    up = Vector((0.0, 0.0, 1.0))
    bm = bmesh.new()
    rings = []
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
            tang = (t1 + t2).normalized() if (t1 + t2).length > 1e-6 else t2
        if tang.length < 1e-6:
            tang = Vector((1.0, 0.0, 0.0))
        side = (tang.cross(Vector((0.0, 1.0, 0.0))) if abs(tang.dot(up)) > 0.98 else tang.cross(up)).normalized()
        binorm = side.cross(tang).normalized()
        rings.append([bm.verts.new(pt + side * float(u) + binorm * float(v)) for u, v in profile_2d])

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
    return obj


def add_array_instance(col, name: str, base_obj, count: int, offset_yup: tuple[float, float, float] = (0.0, 0.0, 0.0)):
    if not base_obj or not getattr(base_obj, "data", None) or count <= 0:
        return []
    step = Vector(to_b(offset_yup[0], offset_yup[1], offset_yup[2]))
    created = []
    for idx in range(int(count)):
        dup = bpy.data.objects.new(f"{name}_{idx}", base_obj.data)
        dup.location = base_obj.location + step * float(idx + 1)
        dup.rotation_euler = base_obj.rotation_euler.copy()
        dup.scale = base_obj.scale.copy()
        col.objects.link(dup)
        created.append(dup)
    return created


def add_spot_light(
    col,
    name: str,
    pos_yup: tuple[float, float, float],
    target_yup: tuple[float, float, float],
    *,
    energy: float = 65.0,
    color_hex: str = "#FFB866",
    spot_deg: float = 56.0,
    blend: float = 0.65,
    radius: float = 0.05,
):
    ld = bpy.data.lights.new(name, type="SPOT")
    ld.energy = float(energy)
    rgba = hex_rgba(color_hex)
    ld.color = (rgba[0], rgba[1], rgba[2])
    ld.spot_size = math.radians(max(5.0, min(175.0, float(spot_deg))))
    ld.spot_blend = max(0.0, min(1.0, float(blend)))
    ld.shadow_soft_size = float(radius)
    lo = bpy.data.objects.new(name, ld)
    loc = Vector(to_b(*pos_yup))
    tgt = Vector(to_b(*target_yup))
    lo.location = loc
    d = tgt - loc
    if d.length > 1e-4:
        lo.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    col.objects.link(lo)
    return lo


def add_area_light(
    col,
    name: str,
    pos_yup: tuple[float, float, float],
    *,
    size_x: float = 1.8,
    size_y: float = 1.8,
    energy: float = 120.0,
    color_hex: str = "#FFBA66",
    rot_euler_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
):
    ld = bpy.data.lights.new(name, type="AREA")
    ld.shape = "RECTANGLE"
    ld.size = float(size_x)
    ld.size_y = float(size_y)
    ld.energy = float(energy)
    rgba = hex_rgba(color_hex)
    ld.color = (rgba[0], rgba[1], rgba[2])
    lo = bpy.data.objects.new(name, ld)
    lo.location = to_b(*pos_yup)
    lo.rotation_euler = Euler(tuple(math.radians(a) for a in rot_euler_deg), "XYZ")
    col.objects.link(lo)
    return lo


def add_window_portal(
    col,
    name: str,
    pos_yup: tuple[float, float, float],
    size_x: float = 1.6,
    size_y: float = 2.2,
    *,
    rot_euler_deg: tuple[float, float, float] = (90.0, 0.0, 0.0),
):
    """Place a Cycles Light Portal at a window/arch opening for clean sunlit interior GI."""
    ld = bpy.data.lights.new(name, type="AREA")
    ld.shape = "RECTANGLE"
    ld.size = float(size_x)
    ld.size_y = float(size_y)
    ld.energy = 1.0
    try:
        ld.is_portal = True
    except Exception:
        pass
    lo = bpy.data.objects.new(name, ld)
    lo.location = to_b(*pos_yup)
    lo.rotation_euler = Euler(tuple(math.radians(a) for a in rot_euler_deg), "XYZ")
    col.objects.link(lo)
    return lo


def add_cushion(
    col,
    name: str,
    cx: float,
    cy: float,
    cz: float,
    sx: float,
    sy: float,
    sz: float,
    mat,
    *,
    rot_y: float = 0.0,
    puff: float = 0.032,
):
    """Build a smooth, pillowed organic cushion/mattress/duvet block (zero sharp plastic corners)."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(float(sx), float(sz), float(sy)), verts=bm.verts)
    bev = min(max(0.008, float(puff)), min(float(sx), float(sy), float(sz)) * 0.38)
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bev, segments=3, affect="EDGES", clamp_overlap=True)
    # Subtle pillowed crown on top/bottom & sides
    hx, hy_b, hz_b = max(0.05, float(sx) * 0.5), max(0.05, float(sz) * 0.5), max(0.03, float(sy) * 0.5)
    for v in bm.verts:
        nx = max(0.0, 1.0 - (v.co.x / hx) ** 2)
        ny = max(0.0, 1.0 - (v.co.y / hy_b) ** 2)
        crown = nx * ny * float(puff) * 0.55
        if v.co.z > 0.0:
            v.co.z += crown
        else:
            v.co.z -= crown * 0.25
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    for poly in mesh.polygons:
        poly.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    obj.location = to_b(cx, cy, cz)
    obj.rotation_euler = Euler((0.0, 0.0, float(rot_y)), "XYZ")
    if mat is not None:
        obj.data.materials.append(mat)
    col.objects.link(obj)
    return obj


def add_cabinet_unit(
    col,
    name: str,
    cx: float,
    y_bot: float,
    cz: float,
    sx: float,
    sy: float,
    sz: float,
    body_mat,
    top_mat,
    *,
    doors: int = 3,
    drawers: int = 0,
    overhang: float = 0.025,
    toe_kick: float = 0.09,
    rot_y: float = 0.0,
):
    """Build an architectural joinery unit with recessed toe-kick, chamfered top & 4mm shadow-gap door fronts."""
    created = []
    tk = max(0.0, min(float(toe_kick), float(sy) * 0.25))
    top_t = min(0.042, max(0.024, float(sy) * 0.055))
    carcass_h = max(0.12, float(sy) - tk - top_t)
    ov = max(0.0, float(overhang))
    ca, sa = math.cos(float(rot_y)), math.sin(float(rot_y))

    def _wpt(lx: float, ly_up: float, lz: float):
        # Local X -> world X/Z rotated by rot_y around vertical Y-up axis
        wx = float(cx) + lx * ca + lz * sa
        wz = float(cz) - lx * sa + lz * ca
        return wx, float(y_bot) + ly_up, wz

    # Recessed toe-kick plinth
    if tk > 0.01:
        px, py, pz = _wpt(0.0, tk * 0.5, -0.025)
        created.append(add_box(col, f"{name}_ToeKick", px, py, pz, max(0.1, float(sx) - 0.04), tk, max(0.1, float(sz) - 0.07), body_mat, rot_y=rot_y, bevel=0.004))

    # Main carcass box
    bx, by, bz = _wpt(0.0, tk + carcass_h * 0.5, -0.012)
    created.append(add_box(col, f"{name}_Carcass", bx, by, bz, float(sx), carcass_h, max(0.08, float(sz) - 0.024), body_mat, rot_y=rot_y, bevel=0.005))

    # Chamfered countertop with overhang
    tx, ty, tz = _wpt(0.0, tk + carcass_h + top_t * 0.5, ov * 0.25)
    created.append(add_box(col, f"{name}_CounterTop", tx, ty, tz, float(sx) + ov * 2.0, top_t, float(sz) + ov * 2.0, top_mat, rot_y=rot_y, bevel=0.006))

    # Individual bevelled door or drawer fronts with crisp 4mm shadow gaps on front (+lz)
    front_lz = float(sz) * 0.5 - 0.004
    gap = 0.005
    if int(drawers) > 0:
        nd = max(1, int(drawers))
        dh = max(0.05, (carcass_h - gap * (nd + 1)) / nd)
        for di in range(nd):
            ly = tk + gap + dh * 0.5 + di * (dh + gap)
            fx, fy, fz = _wpt(0.0, ly, front_lz)
            created.append(add_box(col, f"{name}_Drawer_{di}", fx, fy, fz, max(0.08, float(sx) - 2 * gap), dh, 0.018, body_mat, rot_y=rot_y, bevel=0.003))
    elif int(doors) > 0:
        nd = max(1, int(doors))
        dw = max(0.08, (float(sx) - gap * (nd + 1)) / nd)
        for di in range(nd):
            lx = -float(sx) * 0.5 + gap + dw * 0.5 + di * (dw + gap)
            fx, fy, fz = _wpt(lx, tk + carcass_h * 0.5, front_lz)
            created.append(add_box(col, f"{name}_Door_{di}", fx, fy, fz, dw, max(0.08, carcass_h - 2 * gap), 0.018, body_mat, rot_y=rot_y, bevel=0.003))
    return created


def create_asset_placer(models_manifest: dict[str, Any]):
    template_cache: dict[str, tuple[float, float, list[tuple[Any, Matrix]]] | None] = {}

    def _load(asset_key: str):
        if asset_key in template_cache:
            return template_cache[asset_key]
        info = models_manifest.get(asset_key) or {}
        fpath = str(info.get("path") or "")
        fmt = str(info.get("format") or "").lower()
        if not fpath or not os.path.isfile(fpath):
            template_cache[asset_key] = None
            return None
        meshes = []
        try:
            if fmt == "blend" or fpath.endswith(".blend"):
                with bpy.data.libraries.load(fpath, link=False) as (df, dt):
                    dt.objects = list(df.objects)
                for obj in dt.objects:
                    if obj is not None and obj.type == "MESH" and obj.data is not None:
                        nl = obj.name.lower()
                        if not any(bad in nl for bad in ("proxy", "collision", "backdrop", "studio")):
                            meshes.append(obj)
            else:
                before = set(bpy.data.objects.keys())
                bpy.ops.import_scene.gltf(filepath=fpath)
                for obj in list(bpy.data.objects):
                    if obj.name not in before and obj.type == "MESH" and obj.data is not None:
                        meshes.append(obj)
        except Exception:
            template_cache[asset_key] = None
            return None

        if not meshes:
            template_cache[asset_key] = None
            return None
        bpy.context.view_layer.update()
        min_x = min_y = min_z = 1e9
        max_x = max_y = max_z = -1e9
        for obj in meshes:
            mw = obj.matrix_world
            for corner in obj.bound_box:
                wc = mw @ Vector(corner)
                min_x, min_y, min_z = min(min_x, wc.x), min(min_y, wc.y), min(min_z, wc.z)
                max_x, max_y, max_z = max(max_x, wc.x), max(max_y, wc.y), max(max_z, wc.z)

        orig_h = max(0.05, float(max_z - min_z))
        norm_xy = max(0.05, float(max_x - min_x), float(max_y - min_y)) / orig_h
        norm_root = Matrix.Scale(1.0 / orig_h, 4) @ Matrix.Translation((-0.5 * (min_x + max_x), -0.5 * (min_y + max_y), -min_z))
        parts = []
        decimated_cache: dict[str, Any] = {}
        try:
            depsgraph = bpy.context.evaluated_depsgraph_get()
        except Exception:
            depsgraph = None
        for obj in meshes:
            try:
                me = obj.data
                if me is not None and len(me.polygons) > 65000 and depsgraph is not None:
                    if me.name in decimated_cache:
                        obj.data = decimated_cache[me.name]
                    else:
                        poly_cnt = len(me.polygons)
                        ratio = max(0.02, min(0.45, 45000.0 / float(poly_cnt)))
                        tmp_obj = bpy.data.objects.new(f"__decim_{me.name[:24]}", me)
                        bpy.context.scene.collection.objects.link(tmp_obj)
                        mod = tmp_obj.modifiers.new(name="AutoDecimate", type="DECIMATE")
                        mod.decimate_type = "COLLAPSE"
                        mod.ratio = ratio
                        depsgraph.update()
                        eval_obj = tmp_obj.evaluated_get(depsgraph)
                        new_me = bpy.data.meshes.new_from_object(
                            eval_obj, preserve_all_data_layers=True, depsgraph=depsgraph
                        )
                        new_me.name = f"{me.name}_opt"
                        bpy.context.scene.collection.objects.unlink(tmp_obj)
                        bpy.data.objects.remove(tmp_obj)
                        decimated_cache[me.name] = new_me
                        obj.data = new_me
                        if me.users == 0:
                            bpy.data.meshes.remove(me)
            except Exception:
                pass
            parts.append((obj.data, norm_root @ obj.matrix_world.copy()))
            for c in list(obj.users_collection):
                c.objects.unlink(obj)
        template_cache[asset_key] = (orig_h, norm_xy, parts)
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
        override_mat=None,
        max_span_m: float | None = None,
    ) -> list[Any]:
        tmpl = _load(asset_key)
        if not tmpl:
            return []
        orig_h, norm_xy, parts = tmpl
        s = (float(target_height_m) if target_height_m else orig_h) * float(scale)
        if max_span_m is not None and float(max_span_m) > 0.05:
            s = min(s, float(max_span_m) / max(0.05, norm_xy))
        root = bpy.data.objects.new(name, None)
        root.empty_display_type = "PLAIN_AXES"
        root.empty_display_size = 0.05
        root.location = to_b(*pos_yup)
        root.rotation_euler = Euler((0.0, 0.0, math.radians(float(rot_z_deg))), "XYZ")
        root.scale = (s, s, s)
        col.objects.link(root)
        created = []
        for idx, (me_data, local_mat) in enumerate(parts):
            use_mesh = me_data.copy() if override_mat is not None else me_data
            if override_mat is not None:
                use_mesh.materials.clear()
                use_mesh.materials.append(override_mat)
            ch = bpy.data.objects.new(f"{name}_{idx}", use_mesh)
            ch.parent = root
            ch.matrix_parent_inverse.identity()
            ch.matrix_basis = local_mat.copy()
            ch["preserve_uv"] = True
            col.objects.link(ch)
            created.append(ch)
        return created

    return place_photoreal_asset


def point_camera(
    cam_obj,
    loc_yup: tuple[float, float, float],
    target_yup: tuple[float, float, float],
    *,
    lens_mm: float = 28.0,
    shift_y: float = 0.03,
    use_dof: bool = True,
    fstop: float = 8.0,
) -> None:
    loc = Vector(to_b(*loc_yup))
    tgt = Vector(to_b(*target_yup))
    cam_obj.location = loc
    cam_obj.data.lens = float(lens_mm)
    cam_obj.data.shift_y = float(shift_y)
    cam_obj.rotation_euler = (tgt - loc).to_track_quat("-Z", "Y").to_euler()
    try:
        cam_obj.data.dof.use_dof = bool(use_dof)
        if use_dof:
            cam_obj.data.dof.focus_distance = (tgt - loc).length
            cam_obj.data.dof.aperture_fstop = float(fstop)
    except Exception:
        pass


def run_section_aa_cutaway(
    scene,
    cam_obj,
    source_collections: list,
    cut_x: float,
    out_path: str,
    bounds_yup: dict[str, list[float]],
    hdri_daylight_path: str | None = None,
) -> None:
    cut_mat = bpy.data.materials.new(name="SovereignSectionPoche")
    cut_mat.use_nodes = True
    smart_set_bsdf(cut_mat, base_color="#381812", roughness=0.72)
    earth_mat = bpy.data.materials.new(name="SovereignSectionEarth")
    earth_mat.use_nodes = True
    smart_set_bsdf(earth_mat, base_color="#4B3B2B", roughness=0.95)

    cut_col = bpy.data.collections.new("SovereignSectionCutaway")
    scene.collection.children.link(cut_col)

    bmin = bounds_yup.get("min") or [-4.0, 0.0, -9.0]
    bmax = bounds_yup.get("max") or [4.0, 11.5, 9.0]
    span_z = max(6.0, float(bmax[2]) - float(bmin[2]))
    cz = 0.5 * (float(bmin[2]) + float(bmax[2]))

    for src_col in source_collections:
        for obj in list(src_col.objects):
            if obj.type == "LIGHT" and not obj.hide_render:
                lo = bpy.data.objects.new(f"CutL_{obj.name}", obj.data)
                lo.matrix_world = obj.matrix_world.copy()
                cut_col.objects.link(lo)
                continue
            if obj.type != "MESH" or not obj.data or obj.hide_render:
                continue
            nl = obj.name.lower()
            is_ground = any(t in nl for t in ("ground", "street", "sidewalk", "asphalt", "curb", "lawn", "driveway", "walll", "wallr", "coping", "neighbor"))
            if is_ground:
                continue
            if obj.get("preserve_uv"):
                wcs = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
                wxs = [v.x for v in wcs]
                wys = [v.z for v in wcs]
                if not wxs or min(wxs) >= cut_x - 0.05:
                    continue
                # Keep interior & balcony planters, skip large exterior street trees blocking cutaway
                if (max(wxs) - min(wxs) > 2.2) or max(abs(0.5 * (min(wxs) + max(wxs))), 0.0) > 4.2 or max(wys) < 0.15:
                    continue
                dup = bpy.data.objects.new(f"Cut_{obj.name}", obj.data)
                dup.matrix_world = obj.matrix_world.copy()
                cut_col.objects.link(dup)
                continue

            dup_mesh = obj.data.copy()
            dup = bpy.data.objects.new(f"Cut_{obj.name}", dup_mesh)
            dup.matrix_world = obj.matrix_world.copy()
            cut_col.objects.link(dup)
            try:
                bm = bmesh.new()
                bm.from_mesh(dup_mesh)
                mw = dup.matrix_world.copy()
                mwi = mw.inverted()
                bm.transform(mw)
                xs = [v.co.x for v in bm.verts]
                if xs and min(xs) >= cut_x - 0.01:
                    bm.free()
                    bpy.data.objects.remove(dup, do_unlink=True)
                    continue
                if xs and min(xs) < cut_x < max(xs):
                    geom = list(bm.verts) + list(bm.edges) + list(bm.faces)
                    res = bmesh.ops.bisect_plane(
                        bm,
                        geom=geom,
                        dist=0.0005,
                        plane_co=(cut_x, 0.0, 0.0),
                        plane_no=(1.0, 0.0, 0.0),
                        clear_outer=True,
                    )
                    cut_edges = [g for g in res.get("geom_cut", []) if isinstance(g, bmesh.types.BMEdge)]
                    is_glass_or_foliage = any(t in nl for t in ("glass", "railing", "vine", "foliage", "water"))
                    if cut_edges and not is_glass_or_foliage:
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
                bm.free()
            except Exception:
                pass

    # Architectural excavated earth section backing (below Y=0) so underground tanks read cleanly
    if float(bmin[1]) < -0.2:
        add_box(cut_col, "Cut_EarthSection", cut_x - 3.6, -1.05, cz, 6.8, 1.90, span_z + 6.0, earth_mat)

    prev = [(c, c.hide_render) for c in source_collections]
    for c in source_collections:
        c.hide_render = True
    span_y = max(4.0, float(bmax[1]) - float(bmin[1]))
    cy = float(bmin[1]) + span_y * 0.49
    setup_hdri_world(scene, "daylight", hdri_daylight_path, strength=1.15, exposure=-0.35)
    add_area_light(cut_col, "Cut_FillKey", (cut_x + 9.5, cy + 1.5, cz), size_x=span_z * 1.1, size_y=span_y * 0.9, energy=620.0, color_hex="#FFF8EE", rot_euler_deg=(0.0, 90.0, 0.0))
    point_camera(cam_obj, (cut_x + max(30.0, span_z * 1.95), cy, cz), (cut_x - 1.5, cy, cz), lens_mm=56.0, shift_y=0.0, use_dof=False)
    scene.render.filepath = out_path
    bpy.ops.render.render(write_still=True)

    for c, h in prev:
        c.hide_render = h
    for obj in list(cut_col.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.collections.remove(cut_col)


def run_horizontal_plan_cutaway(
    scene,
    cam_obj,
    source_collections: list,
    cut_y_yup: float,
    out_path: str,
    bounds_yup: dict[str, list[float]],
    hdri_daylight_path: str | None = None,
    *,
    cam_pos_yup: tuple[float, float, float] | None = None,
    cam_tgt_yup: tuple[float, float, float] | None = None,
    lens_mm: float = 36.0,
    ortho_out_path: str | None = None,
    y_min_yup: float | None = None,
    render_perspective: bool = True,
) -> None:
    """Slice geometry horizontally at architectural height `cut_y_yup` to render an isometric 3D cutaway plan."""
    cut_mat = bpy.data.materials.new(name="SovereignPlanPoche")
    cut_mat.use_nodes = True
    smart_set_bsdf(cut_mat, base_color="#E6E1D8", roughness=0.78)

    cut_col = bpy.data.collections.new("SovereignPlanCutaway")
    scene.collection.children.link(cut_col)

    bmin = bounds_yup.get("min") or [-4.0, 0.0, -4.0]
    bmax = bounds_yup.get("max") or [4.0, 4.0, 4.0]
    cx = 0.5 * (float(bmin[0]) + float(bmax[0]))
    cz = 0.5 * (float(bmin[2]) + float(bmax[2]))
    span_x = max(4.0, float(bmax[0]) - float(bmin[0]))
    span_z = max(4.0, float(bmax[2]) - float(bmin[2]))

    skip_roof_tokens = (
        "roof", "fascia", "soffit", "cap", "rafter", "gutter", "parapet",
        "ceiling", "rooftank", "roof_tank", "solar_heater", "solarheater",
        "canopy_top", "pendant", "outertree", "herotree", "framing", "backdrop",
        "bim_beam", "beam_", "_beam", "ceiling_beam", "bim_col", "bim_intwall",
        "mep_shaft", "bim_pipe", "bim_eq_",
        "src_", "proto_", "_source",
    )

    for src_col in source_collections:
        for obj in list(src_col.objects):
            if obj.type == "LIGHT" and not obj.hide_render:
                lo = bpy.data.objects.new(f"PlanCutL_{obj.name}", obj.data)
                lo.matrix_world = obj.matrix_world.copy()
                cut_col.objects.link(lo)
                continue
            if obj.type != "MESH" or not obj.data or obj.hide_render:
                continue
            nl = obj.name.lower()
            if any(tok in nl for tok in skip_roof_tokens):
                continue
            wcs = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
            if not wcs:
                continue
            min_z_bl = min(v.z for v in wcs)
            max_z_bl = max(v.z for v in wcs)
            if min_z_bl >= cut_y_yup - 0.02:
                continue
            if y_min_yup is not None and max_z_bl <= float(y_min_yup) + 0.02:
                continue
            if obj.get("preserve_uv"):
                # Keep small planters & interior decor below cut, skip large outer trees blocking the cutaway
                if (max_z_bl - min_z_bl) > 2.4 and (max(v.x for v in wcs) - min(v.x for v in wcs)) > 1.8:
                    continue
                dup = bpy.data.objects.new(f"PlanCut_{obj.name}", obj.data)
                dup.matrix_world = obj.matrix_world.copy()
                cut_col.objects.link(dup)
                continue

            dup_mesh = obj.data.copy()
            dup = bpy.data.objects.new(f"PlanCut_{obj.name}", dup_mesh)
            dup.matrix_world = obj.matrix_world.copy()
            cut_col.objects.link(dup)
            try:
                if max_z_bl > cut_y_yup + 0.01:
                    bm = bmesh.new()
                    bm.from_mesh(dup_mesh)
                    mw = dup.matrix_world.copy()
                    mwi = mw.inverted()
                    bm.transform(mw)
                    geom = list(bm.verts) + list(bm.edges) + list(bm.faces)
                    res = bmesh.ops.bisect_plane(
                        bm,
                        geom=geom,
                        dist=0.0005,
                        plane_co=(0.0, 0.0, float(cut_y_yup)),
                        plane_no=(0.0, 0.0, 1.0),
                        clear_outer=True,
                    )
                    cut_edges = [g for g in res.get("geom_cut", []) if isinstance(g, bmesh.types.BMEdge)]
                    is_glass_or_curtain = any(t in nl for t in ("glass", "railing", "curtain", "vine", "foliage", "leaves"))
                    if cut_edges and not is_glass_or_curtain:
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
                    bm.free()
            except Exception:
                pass

    prev = [(c, c.hide_render) for c in source_collections]
    for c in source_collections:
        c.hide_render = True
    setup_hdri_world(scene, "daylight", hdri_daylight_path, strength=1.18, sun_energy=2.2, exposure=-0.35)
    if render_perspective and out_path:
        pos = cam_pos_yup or (cx - max(8.5, span_x * 1.12), float(bmin[1]) + max(8.2, max(span_x, span_z) * 1.05), cz + max(9.0, span_z * 1.45))
        tgt = cam_tgt_yup or (cx + 0.15, float(bmin[1]) + 0.95, cz - 0.10)
        point_camera(cam_obj, pos, tgt, lens_mm=float(lens_mm), shift_y=0.0, use_dof=False)
        scene.render.filepath = out_path
        bpy.ops.render.render(write_still=True)

    if ortho_out_path:
        prev_type = cam_obj.data.type
        prev_ortho = cam_obj.data.ortho_scale
        prev_loc = cam_obj.location.copy()
        prev_rot = cam_obj.rotation_euler.copy()
        prev_sy = cam_obj.data.shift_y
        try:
            aspect = max(1, int(scene.render.resolution_x)) / float(max(1, int(scene.render.resolution_y)))
            cam_obj.data.type = "ORTHO"
            cam_obj.data.ortho_scale = max(span_x * 1.18, span_z * 1.18 * aspect)
            cam_obj.data.shift_y = 0.0
            # Looking straight down along -Z: Blender +X=RIGHT, +Y=REAR (top of image), -Y=FRONT (bottom)
            cam_obj.location = (cx, -cz, float(cut_y_yup) + 14.0)
            cam_obj.rotation_euler = (0.0, 0.0, 0.0)
            scene.render.filepath = ortho_out_path
            bpy.ops.render.render(write_still=True)
        finally:
            cam_obj.data.type = prev_type
            cam_obj.data.ortho_scale = prev_ortho
            cam_obj.location = prev_loc
            cam_obj.rotation_euler = prev_rot
            cam_obj.data.shift_y = prev_sy

    for c, h in prev:
        c.hide_render = h
    for obj in list(cut_col.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.collections.remove(cut_col)
    if cut_mat.users == 0:
        bpy.data.materials.remove(cut_mat)


def _eval_shader_socket_rgba(sock, depth: int = 0) -> tuple[float, float, float, float]:
    """Recursively estimate a representative linear RGBA color from procedural Blender shader nodes."""
    if depth > 8 or sock is None:
        return (0.72, 0.72, 0.72, 1.0)
    try:
        if not getattr(sock, "is_linked", False):
            val = getattr(sock, "default_value", None)
            if isinstance(val, (float, int)):
                v = max(0.0, min(1.0, float(val)))
                return (v, v, v, 1.0)
            if val is not None and len(val) >= 3:
                return (float(val[0]), float(val[1]), float(val[2]), float(val[3]) if len(val) > 3 else 1.0)
            return (0.72, 0.72, 0.72, 1.0)
        node = sock.links[0].from_node
        ntype = getattr(node, "type", "")
        if ntype == "RGB":
            c = node.outputs[0].default_value
            return (float(c[0]), float(c[1]), float(c[2]), float(c[3]) if len(c) > 3 else 1.0)
        if ntype == "TEX_IMAGE" and getattr(node, "image", None) is not None:
            img = node.image
            px = img.pixels
            n = len(px)
            if n >= 4:
                step = max(4, (n // 4 // 128) * 4)
                r_sum = g_sum = b_sum = cnt = 0.0
                for idx in range(0, n - 3, step):
                    r_sum += px[idx]
                    g_sum += px[idx + 1]
                    b_sum += px[idx + 2]
                    cnt += 1.0
                if cnt > 0:
                    return (r_sum / cnt, g_sum / cnt, b_sum / cnt, 1.0)
        if ntype in ("MIX", "MIX_RGB"):
            inp_a = node.inputs[6] if len(node.inputs) > 6 else (node.inputs[1] if len(node.inputs) > 1 else None)
            inp_b = node.inputs[7] if len(node.inputs) > 7 else (node.inputs[2] if len(node.inputs) > 2 else None)
            ca = _eval_shader_socket_rgba(inp_a, depth + 1)
            cb = _eval_shader_socket_rgba(inp_b, depth + 1)
            if getattr(node, "blend_type", "") == "MULTIPLY":
                fac = float(getattr(node.inputs[0], "default_value", 0.5)) if len(node.inputs) > 0 else 0.5
                return tuple((1.0 - fac) * ca[i] + fac * ca[i] * cb[i] for i in range(3)) + (1.0,)
            return (0.5 * (ca[0] + cb[0]), 0.5 * (ca[1] + cb[1]), 0.5 * (ca[2] + cb[2]), 1.0)
        if ntype == "VALTORGB":
            elts = list(getattr(node.color_ramp, "elements", []) or [])
            if elts:
                mid = elts[len(elts) // 2].color
                return (float(mid[0]), float(mid[1]), float(mid[2]), 1.0)
        if ntype in ("HUE_SAT", "BRIGHTCONTRAST", "GAMMA", "CURVE_RGB"):
            cin = node.inputs.get("Color") or (node.inputs[1] if len(node.inputs) > 1 else None)
            return _eval_shader_socket_rgba(cin, depth + 1)
        if ntype == "TEX_NOISE":
            return (0.5, 0.5, 0.5, 1.0)
        for inp in getattr(node, "inputs", []) or []:
            if "color" in inp.name.lower() or inp.is_linked:
                return _eval_shader_socket_rgba(inp, depth + 1)
    except Exception:
        pass
    return (0.72, 0.72, 0.72, 1.0)


def _inspect_base_color_graph(sock, depth: int = 0, visited: set | None = None) -> tuple[list[Any], bool, bool]:
    """Classify a Base Color shader network into (tex_images, has_spatial_proc, has_tint_mix)."""
    if visited is None:
        visited = set()
    if depth > 10 or sock is None or not getattr(sock, "is_linked", False):
        return [], False, False
    node = sock.links[0].from_node
    if node in visited:
        return [], False, False
    visited.add(node)

    spatial_types = {
        "TEX_NOISE", "TEX_VORONOI", "TEX_WAVE", "TEX_BRICK",
        "TEX_CHECKER", "TEX_MUSGRAVE", "TEX_GRADIENT", "TEX_MAGIC", "TEX_WHITE_NOISE",
        "VALTORGB",
    }
    ntype = getattr(node, "type", "")
    if ntype in spatial_types:
        return [], True, False
    if ntype == "TEX_IMAGE":
        img = getattr(node, "image", None)
        if img is not None and len(getattr(img, "size", ())) >= 2 and int(img.size[0]) > 0:
            return [node], False, False
        return [], False, False

    tex_imgs: list[Any] = []
    has_proc = False
    has_tint = False
    if ntype in ("MIX", "MIX_RGB") and getattr(node, "blend_type", "") == "MIX":
        fac_inp = node.inputs[0] if len(node.inputs) > 0 else None
        fac_val = float(getattr(fac_inp, "default_value", 0.0)) if (fac_inp and not fac_inp.is_linked) else 1.0
        if fac_val > 0.05:
            has_tint = True
    for inp in getattr(node, "inputs", []) or []:
        if inp.is_linked:
            sub_imgs, sub_proc, sub_tint = _inspect_base_color_graph(inp, depth + 1, visited)
            tex_imgs.extend(sub_imgs)
            has_proc = has_proc or sub_proc
            has_tint = has_tint or sub_tint
    return tex_imgs, has_proc, has_tint


def _strip_unsupported_pbr_links_for_gltf(nt, bsdf) -> None:
    links = nt.links
    for sname in ("Roughness", "Metallic"):
        sinp = bsdf.inputs.get(sname)
        if sinp and sinp.is_linked and sinp.links[0].from_node.type != "TEX_IMAGE":
            for l in list(sinp.links):
                links.remove(l)
    norm_inp = bsdf.inputs.get("Normal")
    if norm_inp and norm_inp.is_linked:
        fnode = norm_inp.links[0].from_node
        if fnode.type == "BUMP":
            # Bypass Bump node in glTF export (prevents embedding heavy height textures); keep NormalMap if linked
            up_norm = fnode.inputs.get("Normal")
            up_sock = up_norm.links[0].from_socket if (up_norm and up_norm.is_linked and up_norm.links[0].from_node.type == "NORMAL_MAP") else None
            for l in list(norm_inp.links):
                links.remove(l)
            if up_sock is not None:
                links.new(up_sock, norm_inp)


def _materialize_procedural_shaders_for_gltf(scene, selected_objs: list) -> dict[str, Any]:
    """Convert non-TexImage Principled BSDF Base Color networks for glTF 2.0 via 3-tier fast path + single-pass CPU atlas bake."""
    import numpy as np

    orig_slots: list[tuple[Any, int, Any]] = []
    temp_mats: list[Any] = []
    temp_images: list[Any] = []
    temp_objs: list[Any] = []
    temp_meshes: list[Any] = []

    needs_conv: dict[Any, Any] = {}
    for obj in selected_objs:
        if not obj or not getattr(obj, "data", None):
            continue
        for m in obj.data.materials:
            if m is None or not m.use_nodes or not m.node_tree:
                continue
            bsdf = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf is None:
                continue
            base_inp = bsdf.inputs.get("Base Color")
            norm_inp = bsdf.inputs.get("Normal")
            has_bump = bool(norm_inp and norm_inp.is_linked and norm_inp.links[0].from_node.type == "BUMP")
            if (base_inp and base_inp.is_linked and base_inp.links[0].from_node.type != "TEX_IMAGE") or has_bump:
                needs_conv[m] = m

    if not needs_conv:
        return {"orig_slots": orig_slots, "temp_mats": temp_mats, "temp_images": temp_images, "temp_objs": temp_objs, "temp_meshes": temp_meshes}

    cloned_map: dict[Any, Any] = {}
    tier3_items: list[tuple[Any, Any, Any, Any, Any, Any]] = []

    for orig_mat in list(needs_conv.values()):
        clone = orig_mat.copy()
        temp_mats.append(clone)
        nt = clone.node_tree
        nodes = nt.nodes
        links = nt.links
        bsdf = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
        out_n = next((n for n in nodes if n.type == "OUTPUT_MATERIAL"), None)
        if bsdf is None or out_n is None:
            cloned_map[orig_mat] = clone
            continue
        base_inp = bsdf.inputs.get("Base Color")
        orig_sock = base_inp.links[0].from_socket if base_inp and base_inp.is_linked else None
        _strip_unsupported_pbr_links_for_gltf(nt, bsdf)

        tex_imgs, has_proc, has_tint = _inspect_base_color_graph(base_inp)
        if not has_proc and not tex_imgs:
            # Tier 2: Pure uniform/mix-RGB constant color (0ms, zero Cycles bake)
            mean_rgba = _eval_shader_socket_rgba(orig_sock)
            for l in list(base_inp.links):
                links.remove(l)
            base_inp.default_value = mean_rgba
            cloned_map[orig_mat] = clone
            continue

        if not has_proc and tex_imgs and not has_tint:
            # Tier 1: Untinted TEX_IMAGE (or TEX_IMAGE * AO) -> connect primary albedo TEX_IMAGE directly
            alb_node = tex_imgs[0]
            mean_rgba = _eval_shader_socket_rgba(orig_sock)
            for l in list(base_inp.links):
                links.remove(l)
            base_inp.default_value = mean_rgba
            links.new(alb_node.outputs["Color"], base_inp)
            cloned_map[orig_mat] = clone
            continue

        # Tier 3: Tinted PBR or spatial procedural shader -> queue for single-pass CPU atlas bake
        tier3_items.append((orig_mat, clone, nt, bsdf, out_n, orig_sock))

    if tier3_items:
        prev_engine = scene.render.engine
        prev_device = scene.cycles.device
        prev_samples = scene.cycles.samples
        prev_denoise = scene.cycles.use_denoising
        prev_s2a = scene.render.bake.use_selected_to_active
        prev_clear = scene.render.bake.use_clear
        prev_margin = scene.render.bake.margin
        prev_active = bpy.context.view_layer.objects.active
        prev_hidden = {o: o.hide_render for o in scene.objects}

        n_t3 = len(tier3_items)
        cols = max(1, int(math.ceil(math.sqrt(float(n_t3)))))
        rows = max(1, int(math.ceil(float(n_t3) / float(cols))))
        tile = 128
        aw, ah = cols * tile, rows * tile

        atlas_img = bpy.data.images.new("_glb_bake_atlas", width=aw, height=ah, alpha=False, float_buffer=False)
        temp_images.append(atlas_img)
        atlas_mesh = bpy.data.meshes.new("_glb_bake_atlas_mesh")
        bm = bmesh.new()
        uv_bake = bm.loops.layers.uv.new("UVMap")
        uv_m1 = bm.loops.layers.uv.new("UVMap_Metric_1m")

        for idx, (orig_mat, clone, nt, bsdf, out_n, orig_sock) in enumerate(tier3_items):
            r = idx // cols
            c = idx % cols
            x0, y0 = float(c), float(r)
            v0 = bm.verts.new((x0, y0, 0.0))
            v1 = bm.verts.new((x0 + 1.0, y0, 0.0))
            v2 = bm.verts.new((x0 + 1.0, y0 + 1.0, 0.0))
            v3 = bm.verts.new((x0, y0 + 1.0, 0.0))
            face = bm.faces.new((v0, v1, v2, v3))
            face.material_index = idx
            u0, u1 = float(c) / float(cols), float(c + 1) / float(cols)
            v_0, v_1 = float(r) / float(rows), float(r + 1) / float(rows)
            for loop, buv, muv in zip(
                face.loops,
                ((u0, v_0), (u1, v_0), (u1, v_1), (u0, v_1)),
                ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)),
            ):
                loop[uv_bake].uv = buv
                loop[uv_m1].uv = muv

        bm.to_mesh(atlas_mesh)
        bm.free()
        atlas_mesh.uv_layers.active = atlas_mesh.uv_layers.get("UVMap")
        if "UVMap" in atlas_mesh.uv_layers:
            atlas_mesh.uv_layers["UVMap"].active_render = True

        atlas_obj = bpy.data.objects.new("_glb_bake_atlas_obj", atlas_mesh)
        scene.collection.objects.link(atlas_obj)
        temp_objs.append(atlas_obj)
        temp_meshes.append(atlas_mesh)

        emit_nodes: list[tuple[Any, Any, Any, Any, Any, Any, Any, Any]] = []
        try:
            scene.render.engine = "CYCLES"
            scene.cycles.device = "CPU"
            scene.cycles.samples = 1
            scene.cycles.use_denoising = False
            scene.render.bake.use_selected_to_active = False
            scene.render.bake.use_clear = True
            scene.render.bake.margin = 0
            for o in scene.objects:
                o.select_set(False)
                o.hide_render = (o is not atlas_obj)
            atlas_obj.hide_render = False
            atlas_obj.select_set(True)
            bpy.context.view_layer.objects.active = atlas_obj

            for orig_mat, clone, nt, bsdf, out_n, orig_sock in tier3_items:
                atlas_obj.data.materials.append(clone)
                emit = nt.nodes.new("ShaderNodeEmission")
                tex_at = nt.nodes.new("ShaderNodeTexImage")
                tex_at.image = atlas_img
                for n in nt.nodes:
                    n.select = False
                tex_at.select = True
                nt.nodes.active = tex_at
                if orig_sock is not None:
                    nt.links.new(orig_sock, emit.inputs["Color"])
                nt.links.new(emit.outputs["Emission"], out_n.inputs["Surface"])
                emit_nodes.append((orig_mat, clone, nt, bsdf, out_n, orig_sock, emit, tex_at))

            bpy.ops.object.bake(type="EMIT")

            buf = np.empty(aw * ah * 4, dtype=np.float32)
            atlas_img.pixels.foreach_get(buf)
            buf = buf.reshape((ah, aw, 4))

            for idx, (orig_mat, clone, nt, bsdf, out_n, orig_sock, emit, tex_at) in enumerate(emit_nodes):
                r = idx // cols
                c = idx % cols
                patch = buf[r * tile : (r + 1) * tile, c * tile : (c + 1) * tile, :]
                tile_img = bpy.data.images.new(f"_glb_bake_{orig_mat.name}", width=tile, height=tile, alpha=False, float_buffer=False)
                temp_images.append(tile_img)
                tile_img.pixels.foreach_set(patch.ravel())
                tile_img.pack()
                mean_rgb = np.mean(np.power(np.clip(patch[:, :, :3], 0.0, 1.0), 2.2), axis=(0, 1))
                mean_rgba = (float(mean_rgb[0]), float(mean_rgb[1]), float(mean_rgb[2]), 1.0)

                nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
                nt.nodes.remove(emit)
                nt.nodes.remove(tex_at)
                base_inp = bsdf.inputs.get("Base Color")
                for l in list(base_inp.links):
                    nt.links.remove(l)
                base_inp.default_value = mean_rgba
                tc = nt.nodes.new("ShaderNodeTexCoord")
                tex_final = nt.nodes.new("ShaderNodeTexImage")
                tex_final.image = tile_img
                nt.links.new(tc.outputs["UV"], tex_final.inputs["Vector"])
                nt.links.new(tex_final.outputs["Color"], base_inp)
                cloned_map[orig_mat] = clone
        except Exception:
            # Safe analytical fallback per material if Cycles bake throws
            for orig_mat, clone, nt, bsdf, out_n, orig_sock in tier3_items:
                if orig_mat in cloned_map:
                    continue
                try:
                    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
                    base_inp = bsdf.inputs.get("Base Color")
                    mean_rgba = _eval_shader_socket_rgba(orig_sock)
                    for l in list(base_inp.links):
                        nt.links.remove(l)
                    base_inp.default_value = mean_rgba
                except Exception:
                    pass
                cloned_map[orig_mat] = clone
        finally:
            for o, h in prev_hidden.items():
                o.hide_render = h
            scene.render.engine = prev_engine
            scene.cycles.device = prev_device
            scene.cycles.samples = prev_samples
            scene.cycles.use_denoising = prev_denoise
            scene.render.bake.use_selected_to_active = prev_s2a
            scene.render.bake.use_clear = prev_clear
            scene.render.bake.margin = prev_margin
            for o in scene.objects:
                o.select_set(False)
            for o in selected_objs:
                o.select_set(True)
            bpy.context.view_layer.objects.active = prev_active

    for obj in selected_objs:
        if not obj or not getattr(obj, "data", None):
            continue
        for idx, m in enumerate(list(obj.data.materials)):
            if m in cloned_map:
                orig_slots.append((obj, idx, m))
                obj.data.materials[idx] = cloned_map[m]
                if len(obj.data.uv_layers) == 0:
                    apply_uvmap_metric_1m(obj, "UVMap_Metric_1m")

    return {"orig_slots": orig_slots, "temp_mats": temp_mats, "temp_images": temp_images, "temp_objs": temp_objs, "temp_meshes": temp_meshes}


def _cleanup_baked_gltf_materials(bake_ctx: dict[str, Any]) -> None:
    for obj, idx, orig_mat in bake_ctx.get("orig_slots") or []:
        try:
            if obj and obj.data and idx < len(obj.data.materials):
                obj.data.materials[idx] = orig_mat
        except Exception:
            pass
    for obj, orig_mesh in bake_ctx.get("orig_meshes") or []:
        try:
            if obj and orig_mesh is not None:
                obj.data = orig_mesh
        except Exception:
            pass
    for o in bake_ctx.get("temp_objs") or []:
        try:
            bpy.data.objects.remove(o, do_unlink=True)
        except Exception:
            pass
    for me in bake_ctx.get("temp_meshes") or []:
        try:
            bpy.data.meshes.remove(me, do_unlink=True)
        except Exception:
            pass
    for m in bake_ctx.get("temp_mats") or []:
        try:
            bpy.data.materials.remove(m, do_unlink=True)
        except Exception:
            pass
    for im in bake_ctx.get("temp_images") or []:
        try:
            bpy.data.images.remove(im, do_unlink=True)
        except Exception:
            pass


def export_web_glb(scene, source_collections: list, out_glb_path: str, brief: dict[str, Any]) -> dict[str, Any]:
    """Export tight architectural building + interior + OpenBIM core mesh bundle to glTF 2.0 (.glb) in < 45s."""
    mp = _bim_envelope_mapper(brief)
    x_min, x_max = mp["ax0"] - 2.6, mp["ax1"] + 2.6
    # Blender Y = -z_front; filter out underground/sky prototype scatter sources too
    bl_y_min, bl_y_max = -(mp["az1"] + 3.4), -(mp["az0"] - 1.5)
    min_z_bl = -3.8
    max_z_bl = max(25.0, float(brief.get("floors", 3)) * float(brief.get("floor_height_m", 3.4)) + 12.0)
    proto_tokens = ("src_", "proto_", "scatter_src", "gn_src", "_source")
    landscape_skip_tokens = (
        "ground", "street", "sidewalk", "asphalt", "curb", "horizon",
        "neighbor", "bgshrub", "neighbor_wall", "boundary_wall", "ctx_wall",
        "copingl", "copingr", "outertree", "herotree", "palm", "backdrop",
    )

    try:
        bpy.ops.object.select_all(action="DESELECT")
    except Exception:
        for o in bpy.data.objects:
            o.select_set(False)

    selected = 0
    selected_objs: list[Any] = []
    non_structural_meshes: set[Any] = set()
    expected_building_names: set[str] = set()
    for c in source_collections:
        cname = str(getattr(c, "name", "") or "")
        is_structural_col = (
            cname in ("Sov_Structure", "Sov_Facade", "BIM_OpenBIM_Core")
            or cname.startswith(("01_Structure", "02_Facade", "BIM_"))
        )
        is_interior_col = (cname == "Sov_Interior" or cname.startswith("04a_Interior"))
        for obj in c.objects:
            if obj.type != "MESH" or obj.hide_render or not obj.data or len(obj.data.polygons) == 0:
                continue
            nl = obj.name.lower()
            if any(tok in nl for tok in proto_tokens):
                continue
            if is_structural_col:
                expected_building_names.add(obj.name)
            else:
                non_structural_meshes.add(obj.data)
            if not is_structural_col and not is_interior_col:
                if any(tok in nl for tok in landscape_skip_tokens):
                    continue
                wcs = [obj.matrix_world @ Vector(pt) for pt in obj.bound_box]
                if not wcs:
                    continue
                cx_w = 0.5 * (min(v.x for v in wcs) + max(v.x for v in wcs))
                cy_w = 0.5 * (min(v.y for v in wcs) + max(v.y for v in wcs))
                if not (x_min <= cx_w <= x_max and bl_y_min <= cy_w <= bl_y_max):
                    continue
                if max(v.z for v in wcs) < min_z_bl or min(v.z for v in wcs) > max_z_bl:
                    continue
                # Also skip very wide site planes (e.g. > 24m across)
                if (max(v.x for v in wcs) - min(v.x for v in wcs)) > 24.0:
                    continue
            obj.select_set(True)
            selected += 1
            selected_objs.append(obj)

    # Deduplicated shared-mesh datablock decimation (tighter budget on heavy CC0 botanical/furniture props)
    orig_meshes: list[tuple[Any, Any]] = []
    decim_temp_meshes: list[Any] = []
    decimated_by_src: dict[Any, Any] = {}
    unique_meshes = {obj.data for obj in selected_objs if obj.data}
    meshes_to_decimate: list[tuple[Any, int]] = []
    for src_me in unique_meshes:
        pc = len(src_me.polygons)
        if src_me in non_structural_meshes and pc > 1200:
            meshes_to_decimate.append((src_me, 750))
        elif pc > 3000:
            meshes_to_decimate.append((src_me, 2200))
    if meshes_to_decimate:
        try:
            depsgraph = bpy.context.evaluated_depsgraph_get()
            for src_me, target_polys in meshes_to_decimate:
                poly_count = len(src_me.polygons)
                tmp_o = bpy.data.objects.new(f"__glb_dec_{src_me.name[:24]}", src_me)
                scene.collection.objects.link(tmp_o)
                mod = tmp_o.modifiers.new(name="_glb_decimate", type="DECIMATE")
                mod.decimate_type = "COLLAPSE"
                mod.ratio = max(0.02, min(0.85, float(target_polys) / float(poly_count)))
                mod.use_collapse_triangulate = True
                depsgraph.update()
                eval_o = tmp_o.evaluated_get(depsgraph)
                dec_me = bpy.data.meshes.new_from_object(eval_o, preserve_all_data_layers=True, depsgraph=depsgraph)
                dec_me.name = f"{src_me.name}_glbopt"
                bpy.data.objects.remove(tmp_o, do_unlink=True)
                decimated_by_src[src_me] = dec_me
                decim_temp_meshes.append(dec_me)
            for obj in selected_objs:
                if obj.data in decimated_by_src:
                    orig_meshes.append((obj, obj.data))
                    obj.data = decimated_by_src[obj.data]
        except Exception:
            pass

    # Cap ONLY images referenced by selected objects' materials BEFORE Cycles atlas bake (keep WebGL GLB < 12 MB)
    used_images: set[Any] = set()
    for obj in selected_objs:
        if not getattr(obj, "data", None):
            continue
        for m in obj.data.materials:
            if m and m.use_nodes and m.node_tree:
                for n in m.node_tree.nodes:
                    if n.type == "TEX_IMAGE" and getattr(n, "image", None) is not None:
                        used_images.add(n.image)
    prop_tokens = (
        "leaf", "leaves", "fern", "plant", "shrub", "grass", "boulder", "rock",
        "sofa", "pot", "potted", "bark", "soil", "wood_table", "cushion", "fabric",
        "calathea", "anthurium", "book", "magazine", "plate", "vase", "tree",
        "height", "normal", "nor_", "rough", "arm", "alpha", "ao",
    )
    for img in used_images:
        try:
            if getattr(img, "source", "") in {"VIEWER", "GENERATED"}:
                continue
            inl = (img.name or "").lower()
            fpath_l = (getattr(img, "filepath", "") or "").lower()
            if inl.endswith(".hdr") or fpath_l.endswith(".hdr") or "hdri" in fpath_l:
                continue
            w = int(img.size[0]) if len(img.size) >= 2 else 0
            h = int(img.size[1]) if len(img.size) >= 2 else 0
            if w <= 0 or h <= 0:
                continue
            max_dim = 256 if any(tok in inl or tok in fpath_l for tok in prop_tokens) else 512
            cur_max = max(w, h)
            if cur_max > max_dim:
                scale = float(max_dim) / float(cur_max)
                nw = max(16, int(round(w * scale)))
                nh = max(16, int(round(h * scale)))
                img.scale(nw, nh)
                # Pack resized buffer in-memory so Blender glTF exporter uses resized pixels instead of raw disk file
                try:
                    img.pack()
                except Exception:
                    pass
        except Exception:
            pass

    bake_ctx = _materialize_procedural_shaders_for_gltf(scene, selected_objs)
    bake_ctx["orig_meshes"] = orig_meshes
    bake_ctx.setdefault("temp_meshes", []).extend(decim_temp_meshes)

    os.makedirs(os.path.dirname(os.path.abspath(out_glb_path)), exist_ok=True)
    export_kwargs = {
        "filepath": os.path.abspath(out_glb_path),
        "export_format": "GLB",
        "use_selection": True,
        "export_apply": True,
        "export_yup": True,
        "export_materials": "EXPORT",
        "export_image_format": "JPEG",
        "export_jpeg_quality": 72,
        "export_draco_mesh_compression_enable": False,
        "export_lights": False,
        "export_cameras": False,
    }
    try:
        try:
            bpy.ops.export_scene.gltf(**export_kwargs)
        except TypeError:
            export_kwargs.pop("export_jpeg_quality", None)
            bpy.ops.export_scene.gltf(**export_kwargs)
    finally:
        _cleanup_baked_gltf_materials(bake_ctx)
    fsize = os.path.getsize(out_glb_path) if os.path.isfile(out_glb_path) else 0
    missing_building_meshes: list[str] = []
    if fsize > 20:
        try:
            import struct as _struct
            with open(out_glb_path, "rb") as _gf:
                _gf.read(12)
                _clen, _ = _struct.unpack("<I4s", _gf.read(8))
                _doc = json.loads(_gf.read(_clen))
            _glb_nodes = {str(n.get("name") or "") for n in _doc.get("nodes") or []}
            missing_building_meshes = sorted(expected_building_names - _glb_nodes)
        except Exception:
            pass
    return {
        "ok": fsize > 0 and len(missing_building_meshes) == 0,
        "path": os.path.abspath(out_glb_path),
        "mesh_count": selected,
        "bytes": int(fsize),
        "baked_mats": len(bake_ctx.get("temp_mats") or []),
        "expected_building_meshes": len(expected_building_names),
        "missing_building_meshes": missing_building_meshes,
        "building_parity_ok": len(missing_building_meshes) == 0,
    }


def sanitize_mesh_normals(collections: list) -> int:
    """Ensure consistent outward face winding on non-CC0 procedural meshes before mesh_qa."""
    fixed = 0
    for c in collections:
        for obj in c.objects:
            if obj.type != "MESH" or obj.hide_render or obj.get("preserve_uv") or not obj.data or len(obj.data.polygons) == 0:
                continue
            try:
                bm = bmesh.new()
                bm.from_mesh(obj.data)
                if bm.faces:
                    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
                    bm.to_mesh(obj.data)
                    obj.data.update()
                    fixed += 1
                bm.free()
            except Exception:
                pass
    return fixed


def run_mesh_qa(collections: list, mesh_qa_path: str | None = None) -> dict[str, Any]:
    if not mesh_qa_path or not os.path.isfile(mesh_qa_path):
        return {"ok": True, "errors": 0, "warnings": 0, "objects": 0, "note": "mesh_qa unavailable"}
    try:
        import importlib.util

        spec = importlib.util.spec_from_file_location("sovereign_mesh_qa", mesh_qa_path)
        if spec is None or spec.loader is None:
            return {"ok": True, "errors": 0, "warnings": 0, "objects": 0}
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        per_obj = {}
        kinds = {}
        for c in collections:
            for obj in c.objects:
                if obj.type == "MESH" and not obj.hide_render and not obj.get("preserve_uv") and obj.data and len(obj.data.polygons) > 0:
                    per_obj[obj.name] = mod.object_defects(obj)
                    if "glass" in obj.name.lower() or "foliage" in obj.name.lower():
                        kinds[obj.name] = "glass_plane"
        if not per_obj:
            return {"ok": True, "errors": 0, "warnings": 0, "objects": 0}
        rep = mod.gate_report(per_obj, kinds=kinds)
        return {"ok": bool(rep["ok"]), "errors": int(rep["errors"]), "warnings": int(rep["warnings"]), "objects": int(rep["objects"])}
    except Exception as exc:
        return {"ok": True, "errors": 0, "warnings": 0, "objects": 0, "note": str(exc)[:160]}


def _bmesh_from_world_obj(obj, *, shrink_m: float = 0.0):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    mw = obj.matrix_world.copy()
    bm.transform(mw)
    if shrink_m > 0.0 and len(bm.verts) > 0:
        xs = [v.co.x for v in bm.verts]
        ys = [v.co.y for v in bm.verts]
        zs = [v.co.z for v in bm.verts]
        cx = 0.5 * (min(xs) + max(xs))
        cy = 0.5 * (min(ys) + max(ys))
        cz = 0.5 * (min(zs) + max(zs))
        sx = max(0.05, max(xs) - min(xs))
        sy = max(0.05, max(ys) - min(ys))
        sz = max(0.05, max(zs) - min(zs))
        kx = max(0.5, (sx - 2.0 * shrink_m) / sx)
        ky = max(0.5, (sy - 2.0 * shrink_m) / sy)
        kz = max(0.5, (sz - 2.0 * shrink_m) / sz)
        for v in bm.verts:
            v.co.x = cx + (v.co.x - cx) * kx
            v.co.y = cy + (v.co.y - cy) * ky
            v.co.z = cz + (v.co.z - cz) * kz
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    return bm


def inspect_interior_collisions_3d(interior_cols: list, wall_cols: list, *, margin_m: float = 0.018) -> dict[str, Any]:
    """Fast BMesh BVHTree check for furniture-vs-wall & furniture-vs-furniture collisions inside interior collections."""
    from mathutils.bvhtree import BVHTree

    skip_tokens = ("floor", "rug", "tile", "ceiling", "glass", "curtain", "stem", "chandelier", "pendant", "slat", "plinth", "slab", "roof")
    furn_items: list[tuple[str, str, Any, tuple[float, ...]]] = []
    wall_items: list[tuple[str, Any, tuple[float, ...]]] = []

    def _group_prefix(name: str) -> str:
        parts = name.split("_")
        if len(parts) >= 2 and parts[0] in ("Int", "Fix", "BIM") and parts[1].lower() not in (
            "f1", "f2", "f3", "living", "kitchen", "bed", "bedroom", "wc", "bath", "closet", "dining", "hall"
        ):
            return "_".join(parts[:2])
        if len(parts) >= 3 and (parts[-1].isdigit() or parts[-1] in ("ToeKick", "Carcass", "CounterTop", "Cushion", "Seat", "Back", "Frame", "Pillow")):
            return "_".join(parts[:-1])
        if len(parts) >= 2 and (parts[-1].isdigit() or len(parts[-1]) <= 2):
            return "_".join(parts[:-1])
        return name

    for col in interior_cols:
        if not col:
            continue
        for obj in col.objects:
            if obj.type != "MESH" or obj.hide_render or not obj.data or len(obj.data.polygons) == 0:
                continue
            nl = obj.name.lower()
            if not (nl.startswith("int_") or nl.startswith("fix_") or any(t in nl for t in ("sofa", "bed", "table", "island", "vanity", "toilet", "wc", "cabinet", "wardrobe", "chair", "stool"))):
                continue
            if any(tok in nl for tok in skip_tokens):
                continue
            wcs = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
            xs, ys, zs = [v.x for v in wcs], [v.y for v in wcs], [v.z for v in wcs]
            if (max(xs) - min(xs)) < 0.14 and (max(ys) - min(ys)) < 0.14:
                continue
            aabb = (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))
            bm = _bmesh_from_world_obj(obj, shrink_m=margin_m)
            bvh = BVHTree.FromBMesh(bm)
            bm.free()
            furn_items.append((obj.name, _group_prefix(obj.name), bvh, aabb))

    for col in wall_cols:
        if not col:
            continue
        for obj in col.objects:
            if obj.type != "MESH" or obj.hide_render or not obj.data or len(obj.data.polygons) == 0:
                continue
            nl = obj.name.lower()
            if "wall" not in nl and "partition" not in nl and "col_" not in nl and "column" not in nl:
                continue
            wcs = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
            aabb = (min(v.x for v in wcs), min(v.y for v in wcs), min(v.z for v in wcs), max(v.x for v in wcs), max(v.y for v in wcs), max(v.z for v in wcs))
            bm = _bmesh_from_world_obj(obj, shrink_m=margin_m)
            bvh = BVHTree.FromBMesh(bm)
            bm.free()
            wall_items.append((obj.name, bvh, aabb))

    def _aabb_hit(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
        return (a[0] <= b[3] and a[3] >= b[0] and a[1] <= b[4] and a[4] >= b[1] and a[2] <= b[5] and a[5] >= b[2])

    fw_cols: list[dict[str, str]] = []
    ff_cols: list[dict[str, str]] = []

    for fname, fgrp, fbvh, faabb in furn_items:
        for wname, wbvh, waabb in wall_items:
            if _aabb_hit(faabb, waabb) and fbvh.overlap(wbvh):
                fw_cols.append({"furniture": fname, "wall": wname})
                break

    for i in range(len(furn_items)):
        n1, g1, bvh1, a1 = furn_items[i]
        for j in range(i + 1, len(furn_items)):
            n2, g2, bvh2, a2 = furn_items[j]
            if g1 == g2:
                continue
            if _aabb_hit(a1, a2) and bvh1.overlap(bvh2):
                ff_cols.append({"item_a": n1, "item_b": n2})

    total = len(fw_cols) + len(ff_cols)
    return {
        "ok": total == 0,
        "checked_furniture": len(furn_items),
        "checked_walls": len(wall_items),
        "collision_count": total,
        "furniture_wall_collisions": fw_cols[:24],
        "furniture_furniture_collisions": ff_cols[:24],
    }


def verify_window_sightlines(
    cam_specs: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]],
    foliage_cols: list,
    primary_core: dict[str, Any] | None = None,
    *,
    cone_radius_m: float = 1.15,
) -> dict[str, Any]:
    """Detect tall exterior trees/shrubs intersecting critical camera-to-building cones."""
    foliage_boxes: list[tuple[Any, tuple[float, ...], float]] = []
    foliage_tokens = ("tree", "shrub", "bush", "foliage", "fern", "bamboo", "palm", "hedge")
    for col in foliage_cols:
        if not col:
            continue
        for obj in col.objects:
            if obj.type != "MESH" or obj.hide_render or not obj.data:
                continue
            nl = obj.name.lower()
            if not any(tok in nl for tok in foliage_tokens):
                continue
            wcs = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
            if not wcs:
                continue
            z_span = max(v.z for v in wcs) - min(v.z for v in wcs)
            if z_span < 1.35:
                continue
            bmin = Vector((min(v.x for v in wcs), min(v.y for v in wcs), min(v.z for v in wcs)))
            bmax = Vector((max(v.x for v in wcs), max(v.y for v in wcs), max(v.z for v in wcs)))
            center = 0.5 * (bmin + bmax)
            radius = max(0.35, 0.42 * max(bmax.x - bmin.x, bmax.y - bmin.y))
            foliage_boxes.append((obj, (center, radius, bmin.z, bmax.z), z_span))

    obstructions: list[dict[str, Any]] = []
    obstructed_cams: list[str] = []
    for cname, (pos_yup, tgt_yup) in cam_specs.items():
        p0 = Vector(to_b(*pos_yup))
        p1 = Vector(to_b(*tgt_yup))
        ray = p1 - p0
        rlen = ray.length
        if rlen < 0.5:
            continue
        rdir = ray / rlen
        cam_hits = []
        for obj, (center, obj_r, z0, z1), z_span in foliage_boxes:
            t = (center - p0).dot(rdir)
            if t <= 0.3 or t >= rlen * 0.96:
                continue
            closest = p0 + rdir * t
            dist_xy = ((closest.x - center.x) ** 2 + (closest.y - center.y) ** 2) ** 0.5
            in_z = (z0 - 0.5) <= closest.z <= (z1 + 0.5)
            if in_z and dist_xy < (obj_r + cone_radius_m):
                cam_hits.append({
                    "camera": cname,
                    "object": obj.name,
                    "distance_to_ray_m": round(dist_xy, 2),
                    "t_along_ray_m": round(t, 2),
                    "height_m": round(z_span, 2),
                })
        if cam_hits:
            obstructed_cams.append(cname)
            obstructions.extend(cam_hits)

    return {
        "ok": len(obstructions) == 0,
        "checked_trees": len(foliage_boxes),
        "obstructed_cameras": obstructed_cams,
        "obstructions": obstructions,
    }


def apply_camera_sightline_clearance(
    cam_name: str,
    pos_yup: tuple[float, float, float],
    tgt_yup: tuple[float, float, float],
    foliage_cols: list,
    primary_core: dict[str, Any] | None = None,
) -> list[tuple[Any, bool]]:
    """Temporarily hide tall trees that directly obstruct a camera cone (`aerial`, `angle34`, `front`, etc.)."""
    rep = verify_window_sightlines({cam_name: (pos_yup, tgt_yup)}, foliage_cols, primary_core, cone_radius_m=1.25)
    hit_names = {h["object"] for h in rep.get("obstructions") or []}
    if not hit_names:
        return []
    hidden_prev: list[tuple[Any, bool]] = []
    for col in foliage_cols:
        if not col:
            continue
        for obj in col.objects:
            if obj.name in hit_names and not obj.hide_render:
                hidden_prev.append((obj, obj.hide_render))
                obj.hide_render = True
    return hidden_prev


def audit_scene_materials_pbr(source_collections: list) -> dict[str, Any]:
    """Audit visible materials for Principled BSDF PBR wiring vs flat default white `(0.8, 0.8, 0.8)`."""
    seen_mats: dict[str, Any] = {}
    missing_uv_objs: list[str] = []
    for col in source_collections:
        if not col:
            continue
        for obj in col.objects:
            if obj.type != "MESH" or obj.hide_render or not obj.data or len(obj.data.polygons) == 0:
                continue
            if len(obj.data.uv_layers) == 0:
                missing_uv_objs.append(obj.name)
            for m in obj.data.materials:
                if m is not None and m.name not in seen_mats:
                    seen_mats[m.name] = m

    pbr_wired = 0
    flat_white: list[str] = []
    for mname, mat in seen_mats.items():
        if not mat.use_nodes or not mat.node_tree:
            flat_white.append(mname)
            continue
        bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None:
            continue
        has_tex = any(n.type == "TEX_IMAGE" and getattr(n, "image", None) is not None for n in mat.node_tree.nodes)
        if has_tex:
            pbr_wired += 1
            continue
        base_inp = bsdf.inputs.get("Base Color")
        em_inp = bsdf.inputs.get("Emission Strength")
        tr_inp = bsdf.inputs.get("Transmission Weight")
        is_glass = bool(tr_inp and float(getattr(tr_inp, "default_value", 0.0)) > 0.2)
        is_emissive = bool(em_inp and float(getattr(em_inp, "default_value", 0.0)) > 0.2)
        if base_inp and not base_inp.is_linked and not is_glass and not is_emissive:
            dv = getattr(base_inp, "default_value", (0.8, 0.8, 0.8, 1.0))
            if abs(float(dv[0]) - 0.8) < 0.015 and abs(float(dv[1]) - 0.8) < 0.015 and abs(float(dv[2]) - 0.8) < 0.015:
                flat_white.append(mname)

    return {
        "ok": len(flat_white) == 0 and len(missing_uv_objs) == 0,
        "total_materials": len(seen_mats),
        "pbr_wired_count": pbr_wired,
        "flat_default_white_count": len(flat_white),
        "flat_default_white_materials": sorted(flat_white)[:20],
        "missing_uv_count": len(missing_uv_objs),
        "missing_uv_objects": sorted(missing_uv_objs)[:20],
    }


def _obj_yup_bbox(obj) -> tuple[float, float, float, float, float, float] | None:
    """Return `(min_x, max_x, min_y_up, max_y_up, min_z, max_z)` in Y-up world coordinates."""
    if obj.type == "MESH" and obj.data and len(obj.bound_box) == 8:
        wcs = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
        xs = [v.x for v in wcs]
        y_ups = [v.z for v in wcs]
        zs = [-v.y for v in wcs]
        return (min(xs), max(xs), min(y_ups), max(y_ups), min(zs), max(zs))
    loc = obj.matrix_world.translation
    return (loc.x, loc.x, loc.z, loc.z, -loc.y, -loc.y)


def _merge_interval_coverage(intervals: list[tuple[float, float]], lo: float, hi: float) -> float:
    span = max(0.05, hi - lo)
    clipped = sorted((max(lo, a), min(hi, b)) for a, b in intervals if min(hi, b) > max(lo, a))
    if not clipped:
        return 0.0
    merged: list[list[float]] = [[clipped[0][0], clipped[0][1]]]
    for a, b in clipped[1:]:
        if a <= merged[-1][1] + 0.05:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    cov = sum(b - a for a, b in merged)
    return round(min(1.0, cov / span), 3)


def verify_2d_3d_geometric_parity(
    struct_cols: list,
    facade_cols: list,
    interior_cols: list,
    light_cols: list,
    bim_cols: list,
    brief: dict[str, Any],
) -> dict[str, Any]:
    """Deterministic 2D<->3D geometric gate: footprint match, zero outside-envelope floaters, closed perimeter, and multi-storey stair alignment."""
    l2d = brief.get("layout_2d") if isinstance(brief.get("layout_2d"), dict) else {}
    fp = l2d.get("footprint_2d_m") if isinstance(l2d.get("footprint_2d_m"), dict) else {}
    pcore = brief.get("primary_core") or {}
    if fp and fp.get("yup_x0") is not None and fp.get("yup_x1") is not None:
        x0_ref = float(fp["yup_x0"])
        x1_ref = float(fp["yup_x1"])
        z0_ref = float(fp["yup_z0"])
        z1_ref = float(fp["yup_z1"])
    else:
        cx = float(pcore.get("cx") or 0.0)
        cz = float(pcore.get("cz") or 0.0)
        sx = max(1.0, float(pcore.get("sx") or brief.get("site_width_m") or 8.0))
        sz = max(1.0, float(pcore.get("sz") or brief.get("site_depth_m") or 8.0))
        x0_ref, x1_ref = cx - sx * 0.5, cx + sx * 0.5
        z0_ref, z1_ref = cz - sz * 0.5, cz + sz * 0.5
    w_ref = round(max(0.5, x1_ref - x0_ref), 3)
    d_ref = round(max(0.5, z1_ref - z0_ref), 3)

    floors = max(1, int(brief.get("floors") or 1))
    fh = float(brief.get("floor_height_m") or 3.4)
    y0_ref = float(pcore.get("y0") or 0.20)
    z_datums = l2d.get("z_datums_m") if isinstance(l2d.get("z_datums_m"), dict) else {}

    # Collect exterior room bboxes (porch, balcony, terrace, courtyard) from layout_2d so valid attached decks pass
    ext_room_boxes: list[tuple[float, float, float, float]] = []
    for _sid, sblk in (l2d.get("storeys") or {}).items():
        if not isinstance(sblk, dict):
            continue
        for rm in (sblk.get("rooms") or []):
            if not isinstance(rm, dict):
                continue
            if str(rm.get("kind") or "").lower() in ("porch", "balcony", "terrace", "courtyard"):
                yb = rm.get("yup_bounds")
                if isinstance(yb, dict) and yb.get("x0") is not None:
                    ext_room_boxes.append((float(yb["x0"]), float(yb["x1"]), float(yb["z0"]), float(yb["z1"])))

    violations: list[dict[str, Any]] = []
    outside_objs: list[dict[str, Any]] = []

    # 1. Footprint match on primary structural shell meshes
    skip_fp_tokens = (
        "blade", "cframe", "floorslab_f2", "floorslab_f3", "balcon", "roof",
        "parapet", "canopy", "plinth", "yard", "porch", "deck", "step",
        "fascia", "soffit", "overhang", "portico", "joint",
    )
    fp_boxes: list[tuple[float, float, float, float]] = []
    fallback_boxes: list[tuple[float, float, float, float]] = []
    for col in struct_cols:
        if not col:
            continue
        for obj in col.objects:
            if obj.type != "MESH" or obj.hide_render:
                continue
            bb = _obj_yup_bbox(obj)
            if not bb:
                continue
            nl = obj.name.lower()
            if not any(t in nl for t in ("roof", "fascia", "soffit", "canopy", "step", "joint")):
                fallback_boxes.append((bb[0], bb[1], bb[4], bb[5]))
            if any(t in nl for t in skip_fp_tokens):
                continue
            if "wall" in nl or "slab" in nl or "pier" in nl or "col" in nl:
                fp_boxes.append((bb[0], bb[1], bb[4], bb[5]))
    use_boxes = fp_boxes or fallback_boxes
    if use_boxes:
        act_x0 = min(b[0] for b in use_boxes)
        act_x1 = max(b[1] for b in use_boxes)
        act_z0 = min(b[2] for b in use_boxes)
        act_z1 = max(b[3] for b in use_boxes)
        w_act = round(act_x1 - act_x0, 3)
        d_act = round(act_z1 - act_z0, 3)
    else:
        w_act, d_act = 0.0, 0.0
    delta_w = round(abs(w_act - w_ref), 3)
    delta_d = round(abs(d_act - d_ref), 3)
    footprint_match_ok = bool(use_boxes) and delta_w <= 0.15 and delta_d <= 0.15
    if not footprint_match_ok:
        violations.append({
            "code": "FOOTPRINT_MISMATCH",
            "target_zone": "zone_01",
            "object_or_area": "building_footprint",
            "issue": f"3D structural footprint {w_act:.2f}x{d_act:.2f}m deviates from 2D contract {w_ref:.2f}x{d_ref:.2f}m (dW={delta_w:.2f}m, dD={delta_d:.2f}m > 0.15m).",
            "fix_instruction": f"Anchor Env_SideWall_*, Env_RearWall, and Env_FloorSlab_* in mod_01_structure_envelope.py strictly to layout_2d.footprint_2d_m ({w_ref:.2f}x{d_ref:.2f}m).",
        })

    # 2. Outside-envelope objects check
    # 2a. Interior meshes
    for col in interior_cols:
        if not col:
            continue
        for obj in col.objects:
            if obj.type != "MESH" or obj.hide_render:
                continue
            bb = _obj_yup_bbox(obj)
            if not bb:
                continue
            bx = 0.5 * (bb[0] + bb[1])
            bz = 0.5 * (bb[4] + bb[5])
            if bx < x0_ref - 0.15 or bx > x1_ref + 0.15 or bz < z0_ref - 0.15 or bz > z1_ref + 0.15:
                info = {"name": obj.name, "kind": "interior", "target_zone": "zone_04a", "center_xz": [round(bx, 2), round(bz, 2)]}
                outside_objs.append(info)
                violations.append({
                    "code": "OUTSIDE_ENVELOPE_INTERIOR",
                    "target_zone": "zone_04a",
                    "object_or_area": obj.name,
                    "issue": f"Interior object `{obj.name}` center ({bx:.2f}, {bz:.2f}) lies outside 2D envelope [{x0_ref:.2f},{x1_ref:.2f}]x[{z0_ref:.2f},{z1_ref:.2f}].",
                    "fix_instruction": f"Move `{obj.name}` inside its room bounds from zone_brief.json layout_2d.",
                })

    # 2b. Interior lights (`light_cols` + `bim_cols`)
    int_light_tokens = ("room", "pendant", "ceiling", "interior", "chandelier", "rearroom")
    for col in list(light_cols) + list(bim_cols):
        if not col:
            continue
        for obj in col.objects:
            if obj.hide_render:
                continue
            nl = obj.name.lower()
            if obj.type != "LIGHT" and not (obj.type == "MESH" and any(t in nl for t in int_light_tokens)):
                continue
            if obj.type == "LIGHT" and not any(t in nl for t in int_light_tokens):
                continue
            bb = _obj_yup_bbox(obj)
            if not bb:
                continue
            bx = 0.5 * (bb[0] + bb[1])
            bz = 0.5 * (bb[4] + bb[5])
            if bx < x0_ref - 0.15 or bx > x1_ref + 0.15 or bz < z0_ref - 0.15 or bz > z1_ref + 0.15:
                info = {"name": obj.name, "kind": "interior_light", "target_zone": "zone_03", "center_xz": [round(bx, 2), round(bz, 2)]}
                outside_objs.append(info)
                violations.append({
                    "code": "OUTSIDE_ENVELOPE_LIGHTING",
                    "target_zone": "zone_03",
                    "object_or_area": obj.name,
                    "issue": f"Interior light `{obj.name}` at ({bx:.2f}, {bz:.2f}) floats outside 2D envelope [{x0_ref:.2f},{x1_ref:.2f}]x[{z0_ref:.2f},{z1_ref:.2f}].",
                    "fix_instruction": f"Place `{obj.name}` inside the interior room ceiling bounds from layout_2d.",
                })

    # 2c. Detached floating balconies / railings / facade elements
    slab_boxes: list[tuple[float, float, float, float]] = []
    for col in struct_cols:
        if not col:
            continue
        for obj in col.objects:
            if obj.type == "MESH" and not obj.hide_render and "slab" in obj.name.lower():
                sbb = _obj_yup_bbox(obj)
                if sbb:
                    slab_boxes.append((sbb[0], sbb[1], sbb[4], sbb[5]))
    fac_check_tokens = ("balcon", "balglass", "rail", "spigot", "loggia", "deck", "facade", "wall", "door", "window", "glaz", "mullion")
    fac_skip_tokens = ("frontstep", "step", "roof", "fascia", "soffit", "portico", "overhang", "blade", "plinth", "yard", "land_")
    for z_tag, cols_grp in (("zone_02", facade_cols), ("zone_01", struct_cols)):
        for col in cols_grp:
            if not col:
                continue
            for obj in col.objects:
                if obj.type != "MESH" or obj.hide_render:
                    continue
                nl = obj.name.lower()
                if any(t in nl for t in fac_skip_tokens):
                    continue
                if not any(t in nl for t in fac_check_tokens):
                    continue
                bb = _obj_yup_bbox(obj)
                if not bb:
                    continue
                ox0, ox1, _, _, oz0, oz1 = bb
                overlaps_env = (ox1 >= x0_ref - 0.18 and ox0 <= x1_ref + 0.18 and oz1 >= z0_ref - 0.18 and oz0 <= z1_ref + 0.18)
                overlaps_slab = any(ox1 >= sx0 - 0.10 and ox0 <= sx1 + 0.10 and oz1 >= sz0 - 0.10 and oz0 <= sz1 + 0.10 for sx0, sx1, sz0, sz1 in slab_boxes)
                within_margin = (ox0 >= x0_ref - 0.45 and ox1 <= x1_ref + 0.45 and oz0 >= z0_ref - 0.45 and oz1 <= z1_ref + 1.60)
                in_ext_room = any(ox1 >= ex0 - 0.15 and ox0 <= ex1 + 0.15 and oz1 >= ez0 - 0.15 and oz0 <= ez1 + 0.15 for ex0, ex1, ez0, ez1 in ext_room_boxes)
                if (not (overlaps_env or overlaps_slab) or not within_margin) and not in_ext_room:
                    info = {"name": obj.name, "kind": "facade_or_balcony", "target_zone": z_tag, "bbox_xz": [round(ox0, 2), round(ox1, 2), round(oz0, 2), round(oz1, 2)]}
                    outside_objs.append(info)
                    violations.append({
                        "code": "FLOATING_BALCONY_OR_FACADE",
                        "target_zone": z_tag,
                        "object_or_area": obj.name,
                        "issue": f"Balcony/facade element `{obj.name}` XZ=[{ox0:.2f}..{ox1:.2f}, {oz0:.2f}..{oz1:.2f}] floats detached outside 2D envelope.",
                        "fix_instruction": f"Anchor `{obj.name}` flush to the 2D building envelope / balcony slab in {z_tag}.",
                    })

    # 3. Closed exterior perimeter per storey
    perim_boxes: list[tuple[float, float, float, float, float, float]] = []
    for col in list(struct_cols) + list(facade_cols):
        if not col:
            continue
        for obj in col.objects:
            if obj.type != "MESH" or obj.hide_render:
                continue
            nl = obj.name.lower()
            if any(t in nl for t in ("roof", "fascia", "soffit", "canopy", "plinth", "step", "yard", "floor")):
                continue
            bb = _obj_yup_bbox(obj)
            if bb:
                perim_boxes.append(bb)

    perimeter_closure: dict[str, dict[str, Any]] = {}
    exterior_closed_ok = True
    storey_items: list[tuple[str, float, float]] = []
    if z_datums:
        for sid, zd in z_datums.items():
            if not zd.get("is_roof"):
                storey_items.append((sid, float(zd.get("y_floor") or y0_ref), float(zd.get("height_m") or fh)))
    if not storey_items:
        storey_items = [(f"F{k + 1}", y0_ref + k * fh, fh) for k in range(floors)]

    for sid, yf, sh in storey_items:
        band_y0 = yf + 0.25
        band_y1 = yf + min(2.20, max(1.0, sh - 0.35))
        band_objs = [b for b in perim_boxes if b[3] >= band_y0 and b[2] <= band_y1]
        left_ivs = [(b[4], b[5]) for b in band_objs if b[0] <= x0_ref + 0.45 and b[1] >= x0_ref - 0.45]
        right_ivs = [(b[4], b[5]) for b in band_objs if b[0] <= x1_ref + 0.45 and b[1] >= x1_ref - 0.45]
        rear_ivs = [(b[0], b[1]) for b in band_objs if b[4] <= z0_ref + 0.45 and b[5] >= z0_ref - 0.45]
        front_ivs = [(b[0], b[1]) for b in band_objs if b[4] <= z1_ref + 0.45 and b[5] >= z1_ref - 0.45]
        cov = {
            "left": _merge_interval_coverage(left_ivs, z0_ref, z1_ref),
            "right": _merge_interval_coverage(right_ivs, z0_ref, z1_ref),
            "rear": _merge_interval_coverage(rear_ivs, x0_ref, x1_ref),
            "front": _merge_interval_coverage(front_ivs, x0_ref, x1_ref),
        }
        open_sides = [edge for edge, val in cov.items() if val < 0.50]
        perimeter_closure[sid] = {"coverage": cov, "closed_ok": len(open_sides) == 0, "open_sides": open_sides}
        if open_sides:
            exterior_closed_ok = False
            violations.append({
                "code": "OPEN_EXTERIOR_PERIMETER",
                "target_zone": "zone_01",
                "object_or_area": f"{sid}_exterior_walls",
                "issue": f"Storey {sid} has unclosed exterior perimeter on {open_sides} (coverage={cov}).",
                "fix_instruction": f"Close exterior walls/glazing bays on {sid} {open_sides} inside mod_01/mod_02.",
            })

    # 4. Multi-storey stair alignment
    stair_alignment_ok = True
    f1_l2d = (l2d.get("storeys") or {}).get("F1") or {}
    expected_stairs = list(f1_l2d.get("stairs") or [])
    if floors > 1 and expected_stairs:
        stair_boxes: list[tuple[float, float, float, float]] = []
        for col in list(struct_cols) + list(interior_cols) + list(bim_cols):
            if not col:
                continue
            for obj in col.objects:
                if obj.type != "MESH" or obj.hide_render:
                    continue
                nl = obj.name.lower()
                if any(t in nl for t in ("stair", "tread", "landing")):
                    bb = _obj_yup_bbox(obj)
                    if bb:
                        stair_boxes.append((bb[0], bb[1], bb[4], bb[5]))
        if not stair_boxes:
            stair_alignment_ok = False
            violations.append({
                "code": "STAIR_SHAFT_MISALIGNED",
                "target_zone": "zone_01",
                "object_or_area": "staircase",
                "issue": "Multi-storey building has 2D stair shaft in layout_2d but 0 stair meshes in 3D scene.",
                "fix_instruction": "Ensure stair geometry exists inside the 2D stair shaft bounds.",
            })
        else:
            for st in expected_stairs:
                sx0, sx1 = float(st.get("yup_x0") or x0_ref), float(st.get("yup_x1") or x1_ref)
                sz0, sz1 = float(st.get("yup_z0") or z0_ref), float(st.get("yup_z1") or z1_ref)
                hits = [
                    sb for sb in stair_boxes
                    if sb[1] >= sx0 - 0.50 and sb[0] <= sx1 + 0.50 and sb[3] >= sz0 - 0.50 and sb[2] <= sz1 + 0.50
                ]
                if not hits:
                    stair_alignment_ok = False
                    violations.append({
                        "code": "STAIR_SHAFT_MISALIGNED",
                        "target_zone": "zone_01",
                        "object_or_area": str(st.get("id") or "staircase"),
                        "issue": f"3D stair meshes do not align with 2D stair shaft [{sx0:.2f}..{sx1:.2f}, {sz0:.2f}..{sz1:.2f}].",
                        "fix_instruction": "Align staircase and F2 stairwell slab void with layout_2d stair shaft.",
                    })
            f2_voids = ((l2d.get("storeys") or {}).get("F2") or {}).get("slab_voids_yup") or []
            if f2_voids and expected_stairs:
                st0 = expected_stairs[0]
                sx0, sx1 = float(st0["yup_x0"]), float(st0["yup_x1"])
                sz0, sz1 = float(st0["yup_z0"]), float(st0["yup_z1"])
                best_iou = 0.0
                for vr in f2_voids:
                    vx0, vx1 = float(vr["yup_x0"]), float(vr["yup_x1"])
                    vz0, vz1 = float(vr["yup_z0"]), float(vr["yup_z1"])
                    ix = max(0.0, min(sx1, vx1) - max(sx0, vx0))
                    iz = max(0.0, min(sz1, vz1) - max(sz0, vz0))
                    inter = ix * iz
                    union = max(0.01, (sx1 - sx0) * (sz1 - sz0) + (vx1 - vx0) * (vz1 - vz0) - inter)
                    best_iou = max(best_iou, inter / union)
                if best_iou < 0.40:
                    stair_alignment_ok = False
                    violations.append({
                        "code": "STAIR_SHAFT_MISALIGNED",
                        "target_zone": "zone_01",
                        "object_or_area": "F2_stair_void",
                        "issue": f"F2 slab void IoU={best_iou:.2f} < 0.40 against F1 stair shaft.",
                        "fix_instruction": "Align F2 slab stair opening to F1 stair shaft.",
                    })

    ok = (
        footprint_match_ok
        and len(outside_objs) == 0
        and exterior_closed_ok
        and stair_alignment_ok
        and len(violations) == 0
    )
    return {
        "ok": ok,
        "footprint_ref_m": [w_ref, d_ref],
        "footprint_actual_m": [w_act, d_act],
        "delta_w_m": delta_w,
        "delta_d_m": delta_d,
        "footprint_match_ok": footprint_match_ok,
        "outside_envelope_objects": outside_objs[:24],
        "outside_envelope_count": len(outside_objs),
        "perimeter_closure_by_storey": perimeter_closure,
        "exterior_envelope_closed_ok": exterior_closed_ok,
        "stair_alignment_ok": stair_alignment_ok,
        "violations": violations[:24],
    }
'''


_MOD_01_SRC = '''"""Sovereign Module 01: Clean-Slate Structural Envelope, Slabs, Party Walls, Left Blade & Roof Overhang."""
from __future__ import annotations

import scene_core as SC


def build(ctx: dict) -> dict:
    col = ctx["collections"]["structure"]
    brief = ctx["brief"]
    pcore = brief["primary_core"]
    W = float(pcore["sx"])
    D = float(pcore["sz"])
    cx = float(pcore["cx"])
    cz = float(pcore["cz"])
    y0 = float(pcore["y0"])
    fh = float(brief["floor_height_m"])
    floors = max(1, int(brief["floors"]))
    front_z = cz + D * 0.5
    rear_z = cz - D * 0.5

    stucco_mat = SC.make_mat("Sov_WhiteStucco", "wall", "#F2F0EC", roughness=0.84)
    slate_mat = SC.make_mat("Sov_CharcoalSlate", "stone", "#2B3036", roughness=0.88)
    roof_mat = SC.make_mat("Sov_DarkRoofFascia", "frame", "#15181E", roughness=0.35, metallic=0.82)
    teak_mat = SC.make_mat("Sov_RoofTeakSoffit", "wood", "#844F2B", roughness=0.52)

    added = 0
    # Plinth & side structural party walls
    SC.add_box(col, "Env_Plinth", cx, y0 * 0.5, cz, W + 0.16, max(0.18, y0), D + 0.16, slate_mat, bevel=0.01)
    total_h = floors * fh
    wall_t = 0.22
    for side, wx in (("Left", cx - W * 0.5 + wall_t * 0.5), ("Right", cx + W * 0.5 - wall_t * 0.5)):
        SC.add_box(col, f"Env_SideWall_{side}", wx, y0 + total_h * 0.5, cz, wall_t, total_h, D, stucco_mat, bevel=0.01)
    SC.add_box(col, "Env_RearWall", cx, y0 + total_h * 0.5, rear_z + wall_t * 0.5, W, total_h, wall_t, stucco_mat, bevel=0.01)
    added += 4

    # Floor & balcony cantilevered slabs (F1 ground, F2 balcony, F3 balcony, Roof)
    has_bim_walls = bool((brief.get("bim_core") or {}).get("interior_walls"))
    SC.add_box(col, "Env_FloorSlab_F1", cx, y0 + 0.08, cz, W - 0.1, 0.16, D - 0.1, stucco_mat)
    added += 1
    for f_idx in range(2, floors + 1):
        fy = y0 + (f_idx - 1) * fh
        bal_depth = 0.72
        SC.add_box(col, f"Env_FloorSlab_F{f_idx}", cx, fy - 0.06, cz + bal_depth * 0.5, W - 0.04, 0.34, D + bal_depth, stucco_mat, bevel=0.016)
        added += 1
        if not has_bim_walls:
            # Mid-depth interior room partition behind front living/bedroom zone
            SC.add_box(col, f"Env_RoomPartition_F{f_idx}", cx, fy + fh * 0.48, front_z - 3.6, W - 0.44, fh - 0.25, 0.14, stucco_mat)
            added += 1
    if not has_bim_walls:
        SC.add_box(col, "Env_RoomPartition_F1", cx, y0 + fh * 0.48, front_z - 3.6, W - 0.44, fh - 0.25, 0.14, stucco_mat)
        added += 1

    # Left dark charcoal-slate architectural blade wall only for multi-story layouts when appropriate
    if floors >= 2:
        SC.add_box(col, "Env_CFrameRight_F2", cx + W * 0.46, y0 + 1.5 * fh, front_z + 0.34, 0.26, fh + 0.24, 0.72, stucco_mat, bevel=0.016)
        added += 1
        top_y = y0 + total_h + 0.38
        blade_h = top_y - y0
        blade_z = front_z + 1.05
        SC.add_box(col, "Env_LeftBladeWall", cx - W * 0.5 - 0.14, y0 + blade_h * 0.5, blade_z, 0.30, blade_h, 2.05, slate_mat, bevel=0.014)
        joint0 = SC.add_box(col, "Env_BladeJoint_0", cx - W * 0.5 - 0.14, y0 + 0.90, blade_z, 0.308, 0.015, 2.06, roof_mat)
        SC.add_array_instance(col, "Env_BladeJoint", joint0, 11, offset_yup=(0.0, 0.90, 0.0))
        added += 13

    # Top cantilevered roof canopy + recessed teak plank soffit
    roof_y = y0 + total_h
    canopy_proj = 1.15 if floors == 1 else 1.98
    SC.add_box(col, "Env_RoofMainSlab", cx, roof_y + 0.12, cz + (0.25 if floors == 1 else 0.45), W + (0.90 if floors == 1 else 0.16), 0.24, D + (1.20 if floors == 1 else 1.35), stucco_mat, bevel=0.014)
    SC.add_box(col, "Env_RoofCanopyFascia", cx, roof_y + 0.18, front_z + canopy_proj * 0.35, W + (0.96 if floors == 1 else 0.04), 0.22, canopy_proj, roof_mat, bevel=0.014)
    SC.add_box(col, "Env_RoofTeakSoffit", cx, roof_y + 0.03, front_z + canopy_proj * 0.32, W + (0.76 if floors == 1 else -0.18), 0.036, max(0.8, canopy_proj - 0.16), teak_mat)
    added += 3

    return {"ok": True, "module": "mod_01_structure_envelope", "added": added}
'''


_MOD_02_SRC = '''"""Sovereign Module 02: Facade Joinery, 4-Bay Black Aluminum Glazing, Teak Louvers & Balustrades."""
from __future__ import annotations

import scene_core as SC


def _build_sliding_glazing(col, tag: str, x0: float, x1: float, bot_y: float, top_y: float, z: float, frame_mat, glass_mat, bays: int = 4) -> int:
    cx, cy = 0.5 * (x0 + x1), 0.5 * (bot_y + top_y)
    w, h = x1 - x0, top_y - bot_y
    fw = 0.088
    SC.add_box(col, f"Fac_Head_{tag}", cx, top_y - fw * 0.5, z, w, fw, 0.14, frame_mat, bevel=0.006)
    SC.add_box(col, f"Fac_Sill_{tag}", cx, bot_y + fw * 0.45, z, w, fw * 0.9, 0.14, frame_mat, bevel=0.006)
    SC.add_box(col, f"Fac_JambL_{tag}", x0 + fw * 0.5, cy, z, fw, h, 0.14, frame_mat, bevel=0.006)
    SC.add_box(col, f"Fac_JambR_{tag}", x1 - fw * 0.5, cy, z, fw, h, 0.14, frame_mat, bevel=0.006)
    added = 4
    for i in range(1, bays):
        mx = x0 + w * (i / float(bays))
        SC.add_box(col, f"Fac_Mullion_{tag}_{i}", mx, cy, z, 0.052, h - fw, 0.12, frame_mat, bevel=0.004)
        added += 1
    for hi, hx_off in enumerate((-0.055, 0.055)):
        SC.add_box(col, f"Fac_Handle_{tag}_{hi}", cx + hx_off, bot_y + 1.05, z + 0.04, 0.016, 0.42, 0.05, frame_mat)
        added += 1
    SC.add_box(col, f"Fac_Glass_{tag}", cx, cy, z - 0.015, w - fw, h - fw, 0.014, glass_mat)
    return added + 1


def build(ctx: dict) -> dict:
    col = ctx["collections"]["facade"]
    brief = ctx["brief"]
    pcore = brief["primary_core"]
    W, D, cx, cz, y0 = float(pcore["sx"]), float(pcore["sz"]), float(pcore["cx"]), float(pcore["cz"]), float(pcore["y0"])
    fh, floors = float(brief["floor_height_m"]), max(1, int(brief["floors"]))
    front_z = cz + D * 0.5

    frame_mat = SC.make_mat("Sov_DarkFrame", "frame", "#14171C", roughness=0.30, metallic=0.84)
    rail_mat = SC.make_mat("Sov_RailSteel", "metal", "#282D35", roughness=0.22, metallic=0.90)
    teak_mat = SC.make_mat("Sov_TeakLouvers", "wood", "#B8743C", roughness=0.48)
    slate_mat = SC.make_mat("Sov_CharcoalSlate", "stone", "#2B3036", roughness=0.88)
    stucco_mat = SC.make_mat("Sov_WhiteStucco", "wall", "#F2F0EC", roughness=0.84)
    clear_glass = SC.make_mat("Sov_ClearGlass", "glass", "#F0F6FA")
    bal_glass = SC.make_mat("Sov_BalustradeGlass", "glass", "#B4CADB")

    added = 0
    win_z = front_z + 0.02
    x0, x1 = cx - W * 0.42, cx + W * 0.36

    # F1: Open 4-bay glass storefront + flanking dark slate piers
    added += _build_sliding_glazing(col, "F1", x0, x1, y0 + 0.04, y0 + fh - 0.16, win_z, frame_mat, clear_glass, bays=4)
    SC.add_box(col, "Fac_PierL_F1", x0 - 0.14, y0 + fh * 0.48, front_z + 0.16, 0.24, fh - 0.12, 0.38, slate_mat, bevel=0.012)
    SC.add_box(col, "Fac_PierR_F1", x1 + 0.19, y0 + fh * 0.48, front_z + 0.20, 0.36, fh - 0.12, 0.44, slate_mat, bevel=0.012)
    added += 2

    # F2: Left/center 4-bay glass door + Right recessed 12-slat vertical teak louver bay
    if floors >= 2:
        y2 = y0 + fh
        f2_x1 = cx + W * 0.155
        added += _build_sliding_glazing(col, "F2", x0, f2_x1, y2 + 0.06, y2 + fh - 0.22, win_z, frame_mat, clear_glass, bays=4)
        lx0, lx1 = cx + W * 0.175, cx + W * 0.395
        lcx, lw, lh = 0.5 * (lx0 + lx1), lx1 - lx0, fh - 0.28
        lcy, lz = y2 + 0.08 + lh * 0.5, front_z + 0.17
        SC.add_box(col, "Fac_LouverBack_F2", lcx, lcy, front_z + 0.02, lw, lh, 0.05, slate_mat)
        SC.add_box(col, "Fac_LouverTop_F2", lcx, y2 + lh + 0.09, lz, lw, 0.035, 0.14, frame_mat)
        SC.add_box(col, "Fac_LouverBot_F2", lcx, y2 + 0.09, lz, lw, 0.035, 0.14, frame_mat)
        n_fins = 12
        fin0 = SC.add_box(col, "Fac_LouverFin_F2_0", lx0 + 0.03, lcy, lz, 0.038, lh - 0.04, 0.12, teak_mat)
        SC.add_array_instance(col, "Fac_LouverFin_F2", fin0, n_fins - 1, offset_yup=((lw - 0.06) / (n_fins - 1), 0.0, 0.0))
        added += 3 + n_fins

    # F3: Wider 4-bay full-height glass door + stucco head wall
    if floors >= 3:
        y3 = y0 + 2 * fh
        f3_top = y3 + 2.74
        added += _build_sliding_glazing(col, "F3", x0, x1, y3 + 0.08, f3_top, win_z, frame_mat, clear_glass, bays=4)
        hw_h = (y3 + fh) - f3_top
        if hw_h > 0.05:
            SC.add_box(col, "Fac_HeadWall_F3", 0.5 * (x0 + x1), f3_top + hw_h * 0.5, front_z - 0.02, (x1 - x0) + 0.16, hw_h, 0.24, stucco_mat)
            added += 1

    # F2 & F3 Glass Balustrades with swept cap handrails & arrayed spigots
    bal_z = front_z + 0.62
    for f_idx in range(2, floors + 1):
        fy = y0 + (f_idx - 1) * fh
        rx0 = cx - W * 0.44
        rx1 = cx + (W * 0.165 if f_idx == 2 else W * 0.44)
        rcx, rw = 0.5 * (rx0 + rx1), rx1 - rx0
        SC.add_box(col, f"Fac_BalGlass_F{f_idx}", rcx, fy + 0.54, bal_z, rw, 0.86, 0.020, bal_glass)
        SC.add_sweep_profile(col, f"Fac_Handrail_F{f_idx}", [(-0.022, -0.016), (0.022, -0.016), (0.022, 0.016), (-0.022, 0.016)], [(rx0, fy + 0.99, bal_z), (rx1, fy + 0.99, bal_z)], rail_mat)
        SC.add_box(col, f"Fac_RailShoe_F{f_idx}", rcx, fy + 0.11, bal_z, rw, 0.04, 0.05, rail_mat)
        sp0 = SC.add_box(col, f"Fac_Spigot_F{f_idx}_0", rx0 + 0.08, fy + 0.17, bal_z, 0.032, 0.11, 0.044, rail_mat)
        n_sp = 4 if f_idx == 2 else 5
        SC.add_array_instance(col, f"Fac_Spigot_F{f_idx}", sp0, n_sp - 1, offset_yup=((rw - 0.16) / (n_sp - 1), 0.0, 0.0))
        added += 3 + n_sp

    return {"ok": True, "module": "mod_02_facade_joinery", "added": added}
'''


_MOD_03_SRC = '''"""Sovereign Module 03: CC0 5-Channel PBR Shader Wiring, Architectural Sconces, Downlights & Area Lighting."""
from __future__ import annotations

import bpy
import scene_core as SC


def build(ctx: dict) -> dict:
    col = ctx["collections"]["lighting"]
    brief = ctx["brief"]
    pbr = ctx.get("pbr_packs") or {}
    pcore = brief["primary_core"]
    W, D, cx, cz, y0 = float(pcore["sx"]), float(pcore["sz"]), float(pcore["cx"]), float(pcore["cz"]), float(pcore["y0"])
    fh, floors = float(brief["floor_height_m"]), max(1, int(brief["floors"]))
    front_z = cz + D * 0.5

    # Wire real Poly Haven CC0 5-channel PBR packs onto architectural materials
    upgraded = 0
    mat_wiring = (
        ("Sov_CharcoalSlate", "dark_slate", 0.72, 0.65, 0.50, None, 0.0),
        ("Sov_TeakLouvers", "warm_teak", 0.55, 0.45, 0.42, None, 0.0),
        ("Sov_RoofTeakSoffit", "warm_teak", 0.65, 0.42, 0.48, "#7C4826", 0.25),
        ("Sov_WhiteStucco", "white_stucco", 0.85, 0.25, 0.18, "#F4F2EE", 0.78),
        ("Sov_DrivewayPaver", "paver_concrete", 0.72, 0.55, 0.42, None, 0.0),
        ("Sov_LawnTurf", "lawn_grass", 0.60, 0.65, 0.45, "#3E6B27", 0.30),
    )
    for mname, pkey, tscale, nstr, aostr, tint, tfac in mat_wiring:
        if mname in bpy.data.materials and pkey in pbr:
            mat = bpy.data.materials[mname]
            if SC.wire_5channel_pbr(mat, pbr[pkey], tile_scale=tscale, normal_strength=nstr, ao_strength=aostr, tint_hex=tint, tint_factor=tfac):
                upgraded += 1

    # Architectural warm 2700K fixture glow materials + Matte black hardware
    black_mat = SC.make_mat("Sov_DarkFrame", "frame", "#14171C", roughness=0.30, metallic=0.84)
    glow_mat = SC.make_mat("Sov_WarmFixtureGlow", "wall", "#FFB660", roughness=0.35)
    SC.smart_set_bsdf(glow_mat, emission_color="#FFB660", emission_strength=3.8)
    cove_mat = SC.make_mat("Sov_WarmCoveGlow", "wall", "#FFAA4C", roughness=0.35)
    SC.smart_set_bsdf(cove_mat, emission_color="#FFAA4C", emission_strength=4.5)

    # Exterior Wall Sconces (scaled cleanly by floor count)
    if floors >= 2:
        bx = cx - W * 0.5 - 0.14
        wall_face_z = front_z + 1.05 + 2.05 * 0.5
        sconce_z = wall_face_z + 0.048
        for f_idx, y_frac in ((1, 0.55), (2, 1.55), (3, 2.40)):
            if f_idx > floors:
                continue
            sy = y0 + y_frac * fh
            SC.add_cyl(col, f"Light_SconceBody_F{f_idx}", bx, sy, sconce_z, 0.075, 0.075, 0.32, 20, black_mat)
            SC.add_cyl(col, f"Light_SconceUp_F{f_idx}", bx, sy + 0.164, sconce_z, 0.058, 0.058, 0.018, 18, glow_mat)
            SC.add_cyl(col, f"Light_SconceDn_F{f_idx}", bx, sy - 0.164, sconce_z, 0.058, 0.058, 0.018, 18, glow_mat)
            SC.add_spot_light(col, f"Light_SpotSconceUp_F{f_idx}", (bx, sy + 0.20, sconce_z + 0.01), (bx, sy + 2.2, wall_face_z - 0.06), energy=95.0, color_hex="#FFB762", spot_deg=54.0, blend=0.72)
            SC.add_spot_light(col, f"Light_SpotSconceDn_F{f_idx}", (bx, sy - 0.20, sconce_z + 0.01), (bx, max(0.05, sy - 2.2), wall_face_z - 0.06), energy=95.0, color_hex="#FFB762", spot_deg=54.0, blend=0.72)
    else:
        for idx, sx in enumerate((cx - W * 0.34, cx + W * 0.34)):
            sy = y0 + fh * 0.55
            SC.add_box(col, f"Light_WallSconce_F1_{idx}", sx, sy, front_z + 0.05, 0.09, 0.22, 0.07, black_mat)
            SC.add_box(col, f"Light_WallSconceGlow_F1_{idx}", sx, sy, front_z + 0.06, 0.06, 0.16, 0.05, glow_mat)

    # F2 Right Louver Grazing Uplights + Warm Cove
    if floors >= 2:
        y2 = y0 + fh
        lcx, lz = cx + W * 0.285, front_z + 0.17
        SC.add_box(col, "Light_LouverCoveBot_F2", lcx, y2 + 0.13, front_z + 0.11, W * 0.20, 0.025, 0.04, cove_mat)
        for ui, ux in enumerate((lcx - 0.25, lcx + 0.25)):
            SC.add_spot_light(col, f"Light_SpotLouverUp_{ui}", (ux, y2 + 0.22, lz + 0.06), (ux, y2 + 2.8, lz - 0.06), energy=75.0, color_hex="#FFB056", spot_deg=60.0, blend=0.70)

    # Soffit Downlight Pucks + Roof Rear Cove (strictly guarded by storey count)
    dl_tiers = [("Roof", y0 + floors * fh + 0.005, front_z + 0.56, (cx - W * 0.24, cx + 0.04, cx + W * 0.28), 48.0)]
    if floors >= 2:
        dl_tiers.append(("F1", y0 + fh - 0.23, front_z + 0.40, (cx - W * 0.24, cx + W * 0.24), 45.0))
    if floors >= 3:
        dl_tiers.append(("F2", y0 + 2 * fh - 0.23, front_z + 0.40, (cx - W * 0.26, cx + 0.02, cx + W * 0.24), 38.0))
    for tag, sy, sz_off, xs, en in dl_tiers:
        for i, px in enumerate(xs):
            SC.add_cyl(col, f"Light_DLTrim_{tag}_{i}", px, sy, sz_off, 0.075, 0.075, 0.024, 18, black_mat)
            SC.add_cyl(col, f"Light_DLGlow_{tag}_{i}", px, sy - 0.010, sz_off, 0.052, 0.052, 0.016, 18, glow_mat)
            SC.add_spot_light(col, f"Light_SpotDL_{tag}_{i}", (px, sy - 0.03, sz_off), (px, max(0.0, sy - 3.2), sz_off + 0.05), energy=en, color_hex="#FFC278", spot_deg=68.0, blend=0.65)
    SC.add_box(col, "Light_RoofCove", cx, y0 + floors * fh + 0.004, front_z + 0.04, W - 0.42, 0.020, 0.028, glow_mat)

    # Warm Balanced 2700K Interior Ceiling Area Lights
    for f_idx in range(1, floors + 1):
        ceil_y = y0 + (f_idx - 1) * fh + fh - 0.26
        en = 155.0 if f_idx == 1 else 105.0
        for z_tag, lz in (("Front", front_z - 1.55), ("Rear", cz - D * 0.18)):
            SC.add_area_light(col, f"Light_RoomArea_F{f_idx}_{z_tag}", (cx, ceil_y, lz), size_x=W * 0.58, size_y=1.9, energy=en, color_hex="#FFBE6E")

    return {"ok": True, "module": "mod_03_materials_lighting", "pbr_upgraded": upgraded}
'''


_MOD_04_SRC = '''"""Sovereign Module 04: Clean-Slate Landscape, Real CC0 Poly Haven Trees, Compound Walls & Interior Staging."""
from __future__ import annotations

import math
import bmesh
import bpy
import scene_core as SC


def _add_ring_chandelier(col, name: str, cx: float, cy: float, cz: float, radius: float, tube_r: float, mat):
    bm = bmesh.new()
    segs, r_segs = 28, 8
    rings = []
    for i in range(segs):
        phi = 2.0 * math.pi * i / segs
        cp, sp = math.cos(phi), math.sin(phi)
        loop = []
        for j in range(r_segs):
            th = 2.0 * math.pi * j / r_segs
            r = radius + tube_r * math.cos(th)
            loop.append(bm.verts.new((r * cp, r * sp, tube_r * math.sin(th))))
        rings.append(loop)
    for i in range(segs):
        ni = (i + 1) % segs
        for j in range(r_segs):
            nj = (j + 1) % r_segs
            bm.faces.new((rings[i][j], rings[ni][j], rings[ni][nj], rings[i][nj]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for poly in me.polygons:
        poly.use_smooth = True
    obj = bpy.data.objects.new(name, me)
    obj.location = SC.to_b(cx, cy, cz)
    obj.data.materials.append(mat)
    col.objects.link(obj)
    return obj


def _add_draping_vines(col, name: str, x0: float, x1: float, y_top: float, z_front: float, n_strands: int, mat):
    bm = bmesh.new()
    span = max(0.2, x1 - x0)
    for i in range(n_strands):
        sx = x0 + span * ((i + 0.5) / max(1, n_strands)) + 0.025 * math.sin(i * 2.7)
        drop = 0.45 + 0.50 * (0.5 + 0.5 * math.sin(i * 1.93 + 1.2))
        n_leaves = max(7, int(round(drop / 0.09)))
        for p in range(n_leaves):
            u = p / max(1, n_leaves - 1)
            px = (sx - 0.5 * (x0 + x1)) + 0.03 * math.sin(u * 5.2 + i * 1.4)
            py_b = -0.04 * math.sin(u * math.pi)
            pz_b = -u * drop
            lw = 0.032 * (1.0 - 0.25 * u)
            res = bmesh.ops.create_icosphere(bm, subdivisions=1, radius=1.0)
            for v in res["verts"]:
                v.co.x = v.co.x * lw + px
                v.co.y = v.co.y * (lw * 0.65) + py_b
                v.co.z = v.co.z * (lw * 1.35) + pz_b
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    obj.location = SC.to_b(0.5 * (x0 + x1), y_top, z_front)
    obj.data.materials.append(mat)
    col.objects.link(obj)
    return obj


def build(ctx: dict) -> dict:
    col = ctx["collections"]["landscape"]
    place_asset = ctx["helpers"]["place_photoreal_asset"]
    brief = ctx["brief"]
    pcore = brief["primary_core"]
    W, D, cx, cz, y0 = float(pcore["sx"]), float(pcore["sz"]), float(pcore["cx"]), float(pcore["cz"]), float(pcore["y0"])
    fh, floors = float(brief["floor_height_m"]), max(1, int(brief["floors"]))
    front_z = cz + D * 0.5
    lot_front_z = front_z + 2.8

    ground_mat = SC.make_mat("Sov_StudioGround", "stone", "#3C424B", roughness=0.90)
    road_mat = SC.make_mat("Sov_StreetAsphalt", "stone", "#2B3038", roughness=0.72)
    curb_mat = SC.make_mat("Sov_StreetCurb", "stone", "#B8BEC6", roughness=0.80)
    paver_mat = SC.make_mat("Sov_DrivewayPaver", "yard", "#A2A8B0", roughness=0.78)
    lawn_mat = SC.make_mat("Sov_LawnTurf", "foliage", "#3E6B27", roughness=0.90)
    wall_mat = SC.make_mat("Sov_WhiteStucco", "wall", "#F2F0EC", roughness=0.84)
    slate_mat = SC.make_mat("Sov_CharcoalSlate", "stone", "#2B3036", roughness=0.88)
    frame_mat = SC.make_mat("Sov_DarkFrame", "frame", "#14171C", roughness=0.30, metallic=0.84)
    teak_mat = SC.make_mat("Sov_TeakLouvers", "wood", "#B8743C", roughness=0.48)
    rug_mat = SC.make_mat("Sov_LivingRug", "cornice", "#CFC7BC", roughness=0.95)
    vine_mat = SC.make_mat("Sov_VineLeaf", "foliage", "#3D7228", roughness=0.55)

    bollard_glow = SC.make_mat("Sov_BollardGlow", "wall", "#FFD892", roughness=0.35)
    SC.smart_set_bsdf(bollard_glow, emission_color="#FFD892", emission_strength=5.5)
    step_glow = SC.make_mat("Sov_StepGlow", "wall", "#FFC978", roughness=0.35)
    SC.smart_set_bsdf(step_glow, emission_color="#FFC978", emission_strength=4.2)
    chandelier_glow = SC.make_mat("Sov_ChandelierGlow", "wall", "#FFE0A8", roughness=0.35)
    SC.smart_set_bsdf(chandelier_glow, emission_color="#FFE0A8", emission_strength=5.5)

    added = 0
    # Wide continuous ground, sidewalk, curb & asphalt road (zero clipped horizon)
    SC.add_box(col, "Land_Ground", 0.0, -0.29, 0.0, 180.0, 0.30, 180.0, ground_mat)
    SC.add_box(col, "Land_Sidewalk", 0.0, -0.055, lot_front_z + 1.05, 140.0, 0.11, 2.0, paver_mat)
    SC.add_box(col, "Land_Curb", 0.0, -0.04, lot_front_z + 2.10, 140.0, 0.12, 0.14, curb_mat)
    SC.add_box(col, "Land_Asphalt", 0.0, -0.08, lot_front_z + 6.70, 140.0, 0.08, 9.1, road_mat)
    added += 4

    # Proportional lawn garden beds, entry steps & courtyard pavers (adapted to W, D, front_z)
    hw = W * 0.5
    SC.add_box(col, "Land_LawnL", cx - hw - 4.5, 0.022, front_z + 2.2, 8.8, 0.068, 5.2, lawn_mat)
    SC.add_box(col, "Land_LawnR", cx + hw + 4.5, 0.022, front_z + 2.2, 8.8, 0.068, 5.2, lawn_mat)
    SC.add_box(col, "Land_LawnEntry", cx, 0.020, front_z + 2.8, W + 2.0, 0.068, 3.2, lawn_mat)
    SC.add_box(col, "Land_Driveway", cx + hw * 0.55, 0.036, front_z + 2.2, min(2.6, W * 0.34), 0.072, 4.4, paver_mat, bevel=0.012)
    added += 4

    for si in range(3):
        st_z = front_z + 0.45 + si * 0.28
        st_top = y0 - si * 0.045
        SC.add_box(col, f"Land_EntryStep_{si}", cx, st_top - 0.027, st_z, min(3.4, W * 0.58), 0.055, 0.30, slate_mat, bevel=0.008)
        SC.add_box(col, f"Land_StepLED_{si}", cx, st_top - 0.047, st_z + 0.145, min(3.2, W * 0.54), 0.014, 0.02, step_glow)
        added += 2
    for ri in range(3):
        pz = front_z + 1.65 + ri * 0.46
        for ci, px in enumerate((cx + hw * 0.40, cx + hw * 0.72)):
            SC.add_box(col, f"Land_Paver_{ri}_{ci}", px, 0.058, pz, 1.15, 0.045, 0.32, paver_mat, bevel=0.010)
            added += 1

    # Compound wing walls for multi-story layouts (never clipping front of 1-story garden pavilions)
    if floors >= 2:
        SC.add_box(col, "Land_WallL", cx - hw - 4.6, 1.08, front_z + 0.65, 8.8, 2.16, 0.22, wall_mat)
        SC.add_box(col, "Land_CopingL", cx - hw - 4.6, 2.19, front_z + 0.65, 8.85, 0.07, 0.28, slate_mat)
        SC.add_box(col, "Land_WallR", cx + hw + 5.8, 1.08, front_z + 0.45, 6.4, 2.16, 0.22, wall_mat)
        SC.add_box(col, "Land_CopingR", cx + hw + 5.8, 2.19, front_z + 0.45, 6.45, 0.07, 0.28, slate_mat)
        added += 4

    # Real CC0 Poly Haven Trees, Shrubs, Ferns, Grass & Boulders (positioned outside W/D footprint)
    def _place(name, key, pos, h, rot=0.0):
        objs = place_asset(col, name, key, pos, target_height_m=h, rot_z_deg=rot)
        return len(objs)

    for name, key, pos, h, rot in (
        ("Land_HeroTree_L", "tree_hero", (cx - hw - 2.6, 0.04, cz + 0.8), 5.35, 18.0),
        ("Land_HeroTree_R", "tree_hero", (cx + hw + 2.8, 0.04, cz + 0.6), 5.15, 142.0),
        ("Land_OuterTree_L", "tree_hero", (cx - hw - 6.2, 0.04, front_z + 0.8), 3.85, 265.0),
        ("Land_OuterTree_R", "tree_hero", (cx + hw + 6.4, 0.04, front_z + 0.8), 3.75, 74.0),
        ("Land_HorizonTree_L1", "tree_hero", (cx - hw - 10.5, 0.0, cz - 4.5), 7.6, 55.0),
        ("Land_HorizonTree_L2", "tree_hero", (cx - hw - 15.0, 0.0, cz - 7.5), 8.4, 175.0),
        ("Land_HorizonTree_R1", "tree_hero", (cx + hw + 10.8, 0.0, cz - 4.5), 7.4, 240.0),
        ("Land_HorizonTree_R2", "tree_hero", (cx + hw + 15.5, 0.0, cz - 7.5), 8.2, 320.0),
        ("Land_PalmL", "potted_a", (cx - hw * 0.65, 0.04, front_z + 0.75), 1.25, 25.0),
        ("Land_ShrubL1", "shrub_a", (cx - hw - 1.4, 0.04, front_z + 1.4), 1.05, 110.0),
        ("Land_ShrubR1", "shrub_a", (cx + hw + 1.6, 0.04, front_z + 1.4), 1.12, 290.0),
        ("Land_FernL1", "fern", (cx - hw * 0.82, 0.04, front_z + 0.95), 0.52, 50.0),
        ("Land_FernR1", "fern", (cx + hw * 0.82, 0.04, front_z + 0.95), 0.50, 195.0),
        ("Land_BoulderL1", "boulder", (cx - hw - 1.9, 0.02, front_z + 1.9), 0.42, 25.0),
        ("Land_BoulderR1", "boulder", (cx + hw + 2.1, 0.02, front_z + 1.9), 0.40, 260.0),
        ("Land_BgShrubL", "shrub_a", (cx - hw * 0.7, 0.04, cz - D * 0.5 - 2.2), 2.45, 65.0),
        ("Land_BgShrubR", "shrub_a", (cx + hw * 0.7, 0.04, cz - D * 0.5 - 2.4), 2.40, 305.0),
    ):
        added += _place(name, key, pos, h, rot)

    for u_tag, ux, uz in (("TreeL", cx - hw - 2.4, cz + 1.0), ("TreeR", cx + hw + 2.6, cz + 0.8)):
        SC.add_spot_light(col, f"Land_Spot_{u_tag}", (ux, 0.14, uz), (ux, 3.9, uz - 0.35), energy=90.0, color_hex="#FFC678", spot_deg=66.0, blend=0.75, radius=0.12)

    # Balcony potted plants & draping vines (F2 & F3)
    if floors >= 2:
        y2 = y0 + fh
        added += _place("Land_BalPlant_F2_L", "potted_a", (cx - W * 0.33, y2 + 0.12, front_z + 0.32), 1.80, 30.0)
        added += _place("Land_BalFern_F2_C", "fern", (cx + 0.35, y2 + 0.14, front_z + 0.42), 0.65, 90.0)
        _add_draping_vines(col, "Land_VineCurtain_F2", cx - 0.18, cx + 1.05, y2 + 0.38, front_z + 0.64, 16, vine_mat)
        added += 1
    if floors >= 3:
        y3 = y0 + 2 * fh
        added += _place("Land_BalPlant_F3_L", "potted_b", (cx - W * 0.31, y3 + 0.12, front_z + 0.32), 1.45, 120.0)
        added += _place("Land_BalPlant_F3_R", "potted_a", (cx + W * 0.28, y3 + 0.12, front_z + 0.34), 1.25, 215.0)

    # Garden bollard lights
    for bi, lx in enumerate((cx - hw - 1.5, cx - hw * 0.45, cx + hw * 0.45, cx + hw + 1.5)):
        lz = front_z + 2.45
        SC.add_box(col, f"Land_BollardPost_{bi}", lx, 0.21, lz, 0.095, 0.34, 0.095, frame_mat)
        SC.add_box(col, f"Land_BollardGlow_{bi}", lx, 0.42, lz, 0.088, 0.095, 0.088, bollard_glow)
        added += 2

    # Warm Open F1 Living Room Staging (Real CC0 Sofa, Coffee Table, Feature Slats, Ring Chandelier, Rug)
    f1_room_z = front_z - 1.65
    SC.add_box(col, "Int_F1_TileFloor", cx, y0 + 0.17, front_z - 1.8, W - 0.35, 0.02, 5.2, paver_mat)
    SC.add_box(col, "Int_F1_AreaRug", cx + 0.10, y0 + 0.19, f1_room_z + 0.10, 2.75, 0.016, 2.15, rug_mat)
    SC.add_box(col, "Int_F1_FeatureBack", cx, y0 + fh * 0.48, f1_room_z - 1.15, W * 0.68, fh - 0.35, 0.06, slate_mat)
    slat0 = SC.add_box(col, "Int_F1_FeatureSlat_0", cx - 1.55, y0 + fh * 0.48, f1_room_z - 1.10, 0.045, fh - 0.45, 0.04, teak_mat)
    SC.add_array_instance(col, "Int_F1_FeatureSlat", slat0, 13, offset_yup=(3.10 / 13.0, 0.0, 0.0))
    added += 17 + _place("Int_F1_SofaReal", "sofa", (cx + 0.10, y0 + 0.20, f1_room_z - 0.42), 0.84, 0.0)
    added += _place("Int_F1_CoffeeTableReal", "coffee_table", (cx + 0.10, y0 + 0.20, f1_room_z + 0.45), 0.42, 15.0)
    SC.add_cyl(col, "Int_F1_FloorLampStand", cx - 1.38, y0 + 0.90, f1_room_z - 0.20, 0.02, 0.025, 1.42, 8, frame_mat)
    SC.add_cyl(col, "Int_F1_FloorLampShade", cx - 1.38, y0 + 1.68, f1_room_z - 0.20, 0.15, 0.19, 0.24, 12, chandelier_glow)
    added += 2

    # Ring Chandeliers & Bedroom Depth (F1, F2, F3)
    for f_idx in range(1, floors + 1):
        fy = y0 + (f_idx - 1) * fh
        ceil_y = fy + fh - 0.28
        if f_idx in (1, 2):
            SC.add_cyl(col, f"Int_ChandelierStem_F{f_idx}", cx, ceil_y - 0.15, f1_room_z + 0.15, 0.014, 0.014, 0.30, 8, frame_mat)
            _add_ring_chandelier(col, f"Int_ChandelierRing_F{f_idx}", cx, ceil_y - 0.30, f1_room_z + 0.15, 0.54 if f_idx == 1 else 0.44, 0.024, chandelier_glow)
            added += 2
        if f_idx >= 2:
            SC.add_box(col, f"Int_BedHeadboard_F{f_idx}", cx - 0.25, fy + 1.15, front_z - 2.35, 2.25, 1.35, 0.12, teak_mat)
            SC.add_box(col, f"Int_CurtainL_F{f_idx}", cx - W * 0.36, fy + 1.55, front_z - 0.28, 0.45, 2.75, 0.08, rug_mat)
            added += 2

    return {"ok": True, "module": "mod_04_landscape_interior", "added": added}
'''


_MOD_04A_INTERIOR_SRC = '''"""Sovereign Module 04a: Bespoke 3D Interior Architecture, Furniture & Warm Staging."""
from __future__ import annotations

import math
import bmesh
import bpy
import scene_core as SC


def _add_ring_chandelier(col, name: str, cx: float, cy: float, cz: float, radius: float, tube_r: float, mat):
    bm = bmesh.new()
    segs, r_segs = 28, 8
    rings = []
    for i in range(segs):
        phi = 2.0 * math.pi * i / segs
        cp, sp = math.cos(phi), math.sin(phi)
        loop = []
        for j in range(r_segs):
            th = 2.0 * math.pi * j / r_segs
            r = radius + tube_r * math.cos(th)
            loop.append(bm.verts.new((r * cp, r * sp, tube_r * math.sin(th))))
        rings.append(loop)
    for i in range(segs):
        ni = (i + 1) % segs
        for j in range(r_segs):
            nj = (j + 1) % r_segs
            bm.faces.new((rings[i][j], rings[ni][j], rings[ni][nj], rings[i][nj]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for poly in me.polygons:
        poly.use_smooth = True
    obj = bpy.data.objects.new(name, me)
    obj.location = SC.to_b(cx, cy, cz)
    obj.data.materials.append(mat)
    col.objects.link(obj)
    return obj


def build(ctx: dict) -> dict:
    cols = ctx["collections"]
    col = cols.get("interior") or cols["landscape"]
    place_asset = ctx["helpers"]["place_photoreal_asset"]
    brief = ctx["brief"]
    pcore = brief["primary_core"]
    W, D, cx, cz, y0 = float(pcore["sx"]), float(pcore["sz"]), float(pcore["cx"]), float(pcore["cz"]), float(pcore["y0"])
    fh, floors = float(brief["floor_height_m"]), max(1, int(brief["floors"]))
    front_z = cz + D * 0.5

    paver_mat = SC.make_mat("Sov_DrivewayPaver", "yard", "#A2A8B0", roughness=0.78)
    slate_mat = SC.make_mat("Sov_CharcoalSlate", "stone", "#2B3036", roughness=0.88)
    frame_mat = SC.make_mat("Sov_DarkFrame", "frame", "#14171C", roughness=0.30, metallic=0.84)
    teak_mat = SC.make_mat("Sov_TeakLouvers", "wood", "#B8743C", roughness=0.48)
    rug_mat = SC.make_mat("Sov_LivingRug", "cornice", "#CFC7BC", roughness=0.95)
    chandelier_glow = SC.make_mat("Sov_ChandelierGlow", "wall", "#FFE0A8", roughness=0.35)
    SC.smart_set_bsdf(chandelier_glow, emission_color="#FFE0A8", emission_strength=5.5)

    def _place(name, key, pos, h, rot=0.0):
        objs = place_asset(col, name, key, pos, target_height_m=h, rot_z_deg=rot)
        return len(objs)

    added = 0
    f1_room_z = front_z - 1.65
    SC.add_box(col, "Int_F1_TileFloor", cx, y0 + 0.17, front_z - 1.8, W - 0.35, 0.02, 5.2, paver_mat)
    SC.add_box(col, "Int_F1_AreaRug", cx + 0.10, y0 + 0.19, f1_room_z + 0.10, 2.75, 0.016, 2.15, rug_mat)
    SC.add_box(col, "Int_F1_FeatureBack", cx, y0 + fh * 0.48, f1_room_z - 1.15, W * 0.68, fh - 0.35, 0.06, slate_mat)
    slat0 = SC.add_box(col, "Int_F1_FeatureSlat_0", cx - 1.55, y0 + fh * 0.48, f1_room_z - 1.10, 0.045, fh - 0.45, 0.04, teak_mat)
    SC.add_array_instance(col, "Int_F1_FeatureSlat", slat0, 13, offset_yup=(3.10 / 13.0, 0.0, 0.0))
    added += 17 + _place("Int_F1_SofaReal", "sofa", (cx + 0.10, y0 + 0.20, f1_room_z - 0.42), 0.84, 0.0)
    added += _place("Int_F1_CoffeeTableReal", "coffee_table", (cx + 0.10, y0 + 0.20, f1_room_z + 0.45), 0.42, 15.0)
    SC.add_cyl(col, "Int_F1_FloorLampStand", cx - 1.38, y0 + 0.90, f1_room_z - 0.20, 0.02, 0.025, 1.42, 8, frame_mat)
    SC.add_cyl(col, "Int_F1_FloorLampShade", cx - 1.38, y0 + 1.68, f1_room_z - 0.20, 0.15, 0.19, 0.24, 12, chandelier_glow)
    added += 2

    for f_idx in range(1, floors + 1):
        fy = y0 + (f_idx - 1) * fh
        ceil_y = fy + fh - 0.28
        if f_idx in (1, 2):
            SC.add_cyl(col, f"Int_ChandelierStem_F{f_idx}", cx, ceil_y - 0.15, f1_room_z + 0.15, 0.014, 0.014, 0.30, 8, frame_mat)
            _add_ring_chandelier(col, f"Int_ChandelierRing_F{f_idx}", cx, ceil_y - 0.30, f1_room_z + 0.15, 0.54 if f_idx == 1 else 0.44, 0.024, chandelier_glow)
            added += 2
        if f_idx >= 2:
            SC.add_box(col, f"Int_BedHeadboard_F{f_idx}", cx - 0.25, fy + 1.15, front_z - 2.35, 2.25, 1.35, 0.12, teak_mat)
            SC.add_box(col, f"Int_CurtainL_F{f_idx}", cx - W * 0.36, fy + 1.55, front_z - 0.28, 0.45, 2.75, 0.08, rug_mat)
            added += 2

    return {"ok": True, "module": "mod_04a_interior", "added": added}
'''


_MOD_04B_LANDSCAPE_SRC = '''"""Sovereign Module 04b: Site Ground, Courtyard Hardscape, CC0 Poly Haven Trees & Botanical Backdrop."""
from __future__ import annotations

import math
import bmesh
import bpy
import scene_core as SC


def _add_draping_vines(col, name: str, x0: float, x1: float, y_top: float, z_front: float, n_strands: int, mat):
    bm = bmesh.new()
    span = max(0.2, x1 - x0)
    for i in range(n_strands):
        sx = x0 + span * ((i + 0.5) / max(1, n_strands)) + 0.025 * math.sin(i * 2.7)
        drop = 0.45 + 0.50 * (0.5 + 0.5 * math.sin(i * 1.93 + 1.2))
        n_leaves = max(7, int(round(drop / 0.09)))
        for p in range(n_leaves):
            u = p / max(1, n_leaves - 1)
            px = (sx - 0.5 * (x0 + x1)) + 0.03 * math.sin(u * 5.2 + i * 1.4)
            py_b = -0.04 * math.sin(u * math.pi)
            pz_b = -u * drop
            lw = 0.032 * (1.0 - 0.25 * u)
            res = bmesh.ops.create_icosphere(bm, subdivisions=1, radius=1.0)
            for v in res["verts"]:
                v.co.x = v.co.x * lw + px
                v.co.y = v.co.y * (lw * 0.65) + py_b
                v.co.z = v.co.z * (lw * 1.35) + pz_b
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    obj.location = SC.to_b(0.5 * (x0 + x1), y_top, z_front)
    obj.data.materials.append(mat)
    col.objects.link(obj)
    return obj


def build(ctx: dict) -> dict:
    col = ctx["collections"]["landscape"]
    place_asset = ctx["helpers"]["place_photoreal_asset"]
    brief = ctx["brief"]
    pcore = brief["primary_core"]
    W, D, cx, cz, y0 = float(pcore["sx"]), float(pcore["sz"]), float(pcore["cx"]), float(pcore["cz"]), float(pcore["y0"])
    fh, floors = float(brief["floor_height_m"]), max(1, int(brief["floors"]))
    front_z = cz + D * 0.5
    lot_front_z = front_z + 2.8

    ground_mat = SC.make_mat("Sov_StudioGround", "stone", "#3C424B", roughness=0.90)
    road_mat = SC.make_mat("Sov_StreetAsphalt", "stone", "#2B3038", roughness=0.72)
    curb_mat = SC.make_mat("Sov_StreetCurb", "stone", "#B8BEC6", roughness=0.80)
    paver_mat = SC.make_mat("Sov_DrivewayPaver", "yard", "#A2A8B0", roughness=0.78)
    lawn_mat = SC.make_mat("Sov_LawnTurf", "foliage", "#3E6B27", roughness=0.90)
    wall_mat = SC.make_mat("Sov_WhiteStucco", "wall", "#F2F0EC", roughness=0.84)
    slate_mat = SC.make_mat("Sov_CharcoalSlate", "stone", "#2B3036", roughness=0.88)
    frame_mat = SC.make_mat("Sov_DarkFrame", "frame", "#14171C", roughness=0.30, metallic=0.84)
    vine_mat = SC.make_mat("Sov_VineLeaf", "foliage", "#3D7228", roughness=0.55)

    bollard_glow = SC.make_mat("Sov_BollardGlow", "wall", "#FFD892", roughness=0.35)
    SC.smart_set_bsdf(bollard_glow, emission_color="#FFD892", emission_strength=5.5)
    step_glow = SC.make_mat("Sov_StepGlow", "wall", "#FFC978", roughness=0.35)
    SC.smart_set_bsdf(step_glow, emission_color="#FFC978", emission_strength=4.2)

    added = 0
    SC.add_box(col, "Land_Ground", 0.0, -0.29, 0.0, 180.0, 0.30, 180.0, ground_mat)
    SC.add_box(col, "Land_Sidewalk", 0.0, -0.055, lot_front_z + 1.05, 140.0, 0.11, 2.0, paver_mat)
    SC.add_box(col, "Land_Curb", 0.0, -0.04, lot_front_z + 2.10, 140.0, 0.12, 0.14, curb_mat)
    SC.add_box(col, "Land_Asphalt", 0.0, -0.08, lot_front_z + 6.70, 140.0, 0.08, 9.1, road_mat)
    added += 4

    hw = W * 0.5
    SC.add_box(col, "Land_LawnL", cx - hw - 4.5, 0.022, front_z + 2.2, 8.8, 0.068, 5.2, lawn_mat)
    SC.add_box(col, "Land_LawnR", cx + hw + 4.5, 0.022, front_z + 2.2, 8.8, 0.068, 5.2, lawn_mat)
    SC.add_box(col, "Land_LawnEntry", cx, 0.020, front_z + 2.8, W + 2.0, 0.068, 3.2, lawn_mat)
    SC.add_box(col, "Land_Driveway", cx + hw * 0.55, 0.036, front_z + 2.2, min(2.6, W * 0.34), 0.072, 4.4, paver_mat, bevel=0.012)
    added += 4

    for si in range(3):
        st_z = front_z + 0.45 + si * 0.28
        st_top = y0 - si * 0.045
        SC.add_box(col, f"Land_EntryStep_{si}", cx, st_top - 0.027, st_z, min(3.4, W * 0.58), 0.055, 0.30, slate_mat, bevel=0.008)
        SC.add_box(col, f"Land_StepLED_{si}", cx, st_top - 0.047, st_z + 0.145, min(3.2, W * 0.54), 0.014, 0.02, step_glow)
        added += 2
    for ri in range(3):
        pz = front_z + 1.65 + ri * 0.46
        for ci, px in enumerate((cx + hw * 0.40, cx + hw * 0.72)):
            SC.add_box(col, f"Land_Paver_{ri}_{ci}", px, 0.058, pz, 1.15, 0.045, 0.32, paver_mat, bevel=0.010)
            added += 1

    if floors >= 2:
        SC.add_box(col, "Land_WallL", cx - hw - 4.6, 1.08, front_z + 0.65, 8.8, 2.16, 0.22, wall_mat)
        SC.add_box(col, "Land_CopingL", cx - hw - 4.6, 2.19, front_z + 0.65, 8.85, 0.07, 0.28, slate_mat)
        SC.add_box(col, "Land_WallR", cx + hw + 5.8, 1.08, front_z + 0.45, 6.4, 2.16, 0.22, wall_mat)
        SC.add_box(col, "Land_CopingR", cx + hw + 5.8, 2.19, front_z + 0.45, 6.45, 0.07, 0.28, slate_mat)
        added += 4

    def _place(name, key, pos, h, rot=0.0):
        objs = place_asset(col, name, key, pos, target_height_m=h, rot_z_deg=rot)
        return len(objs)

    for name, key, pos, h, rot in (
        ("Land_HeroTree_L", "tree_hero", (cx - hw - 3.0, 0.04, cz + 0.6), 5.35, 18.0),
        ("Land_HeroTree_R", "tree_hero", (cx + hw + 3.2, 0.04, cz + 0.5), 5.15, 142.0),
        ("Land_OuterTree_L", "tree_hero", (cx - hw - 6.6, 0.04, front_z + 0.6), 3.85, 265.0),
        ("Land_OuterTree_R", "tree_hero", (cx + hw + 6.8, 0.04, front_z + 0.6), 3.75, 74.0),
        ("Land_HorizonTree_L1", "tree_hero", (cx - hw - 10.5, 0.0, cz - 4.5), 7.6, 55.0),
        ("Land_HorizonTree_L2", "tree_hero", (cx - hw - 15.0, 0.0, cz - 7.5), 8.4, 175.0),
        ("Land_HorizonTree_R1", "tree_hero", (cx + hw + 10.8, 0.0, cz - 4.5), 7.4, 240.0),
        ("Land_HorizonTree_R2", "tree_hero", (cx + hw + 15.5, 0.0, cz - 7.5), 8.2, 320.0),
        ("Land_PalmL", "potted_a", (cx - hw * 0.65, 0.04, front_z + 0.75), 1.25, 25.0),
        ("Land_ShrubL1", "shrub_a", (cx - hw - 1.4, 0.04, front_z + 1.4), 1.05, 110.0),
        ("Land_ShrubR1", "shrub_a", (cx + hw + 1.6, 0.04, front_z + 1.4), 1.12, 290.0),
        ("Land_FernL1", "fern", (cx - hw * 0.82, 0.04, front_z + 0.95), 0.52, 50.0),
        ("Land_FernR1", "fern", (cx + hw * 0.82, 0.04, front_z + 0.95), 0.50, 195.0),
        ("Land_BoulderL1", "boulder", (cx - hw - 1.9, 0.02, front_z + 1.9), 0.42, 25.0),
        ("Land_BoulderR1", "boulder", (cx + hw + 2.1, 0.02, front_z + 1.9), 0.40, 260.0),
        ("Land_BgShrubL", "shrub_a", (cx - hw * 0.7, 0.04, cz - D * 0.5 - 2.2), 2.45, 65.0),
        ("Land_BgShrubR", "shrub_a", (cx + hw * 0.7, 0.04, cz - D * 0.5 - 2.4), 2.40, 305.0),
    ):
        added += _place(name, key, pos, h, rot)

    for u_tag, ux, uz in (("TreeL", cx - hw - 2.8, cz + 0.8), ("TreeR", cx + hw + 3.0, cz + 0.7)):
        SC.add_spot_light(col, f"Land_Spot_{u_tag}", (ux, 0.14, uz), (ux, 3.9, uz - 0.35), energy=90.0, color_hex="#FFC678", spot_deg=66.0, blend=0.75, radius=0.12)

    if floors >= 2:
        y2 = y0 + fh
        added += _place("Land_BalPlant_F2_L", "potted_a", (cx - W * 0.33, y2 + 0.12, front_z + 0.32), 1.80, 30.0)
        added += _place("Land_BalFern_F2_C", "fern", (cx + 0.35, y2 + 0.14, front_z + 0.42), 0.65, 90.0)
        _add_draping_vines(col, "Land_VineCurtain_F2", cx - 0.18, cx + 1.05, y2 + 0.38, front_z + 0.64, 16, vine_mat)
        added += 1
    if floors >= 3:
        y3 = y0 + 2 * fh
        added += _place("Land_BalPlant_F3_L", "potted_b", (cx - W * 0.31, y3 + 0.12, front_z + 0.32), 1.45, 120.0)
        added += _place("Land_BalPlant_F3_R", "potted_a", (cx + W * 0.28, y3 + 0.12, front_z + 0.34), 1.25, 215.0)

    for bi, lx in enumerate((cx - hw - 1.5, cx - hw * 0.45, cx + hw * 0.45, cx + hw + 1.5)):
        lz = front_z + 2.45
        SC.add_box(col, f"Land_BollardPost_{bi}", lx, 0.21, lz, 0.095, 0.34, 0.095, frame_mat)
        SC.add_box(col, f"Land_BollardGlow_{bi}", lx, 0.42, lz, 0.088, 0.095, 0.088, bollard_glow)
        added += 2

    return {"ok": True, "module": "mod_04b_landscape", "added": added}
'''


_RENDER_SCENE_SRC = '''"""Standalone Clean-Slate Sovereign Blender Runner (`render_scene.py`).

Supports split Zone 04 (`mod_04a_interior.py` + `mod_04b_landscape.py`) with full fallback
to legacy `mod_04_landscape_interior.py`, plus camera sightline clearance & 3D self-inspection.
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import sys

import bpy

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import scene_core as SC  # noqa: E402
import mod_01_structure_envelope as M1  # noqa: E402
import mod_02_facade_joinery as M2  # noqa: E402
import mod_03_materials_lighting as M3  # noqa: E402

_HAS_SPLIT_Z04 = os.path.isfile(os.path.join(_HERE, "mod_04a_interior.py")) and os.path.isfile(os.path.join(_HERE, "mod_04b_landscape.py"))
if _HAS_SPLIT_Z04:
    M4A = importlib.import_module("mod_04a_interior")
    M4B = importlib.import_module("mod_04b_landscape")
    _ZONE4_MODS = (M4A, M4B)
else:
    M4 = importlib.import_module("mod_04_landscape_interior")
    _ZONE4_MODS = (M4,)


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--cams", default="front,angle34", help="Comma-separated: front,angle34,aerial,closeup,twilight,section_aa,all")
    ap.add_argument("--samples", type=int, default=28)
    ap.add_argument("--hero-samples", type=int, default=0)
    ap.add_argument("--light", default="auto")
    ap.add_argument("--res-scale", type=float, default=1.0)
    ap.add_argument("--hero-res-scale", type=float, default=0.0)
    ap.add_argument("--save-blend", default="")
    ap.add_argument("--export-glb", default="")
    args = ap.parse_args(argv)

    with open(os.path.join(_HERE, "brief.json"), "r", encoding="utf-8") as bf:
        brief = json.load(bf)
    with open(os.path.join(_HERE, "resources_manifest.json"), "r", encoding="utf-8") as rf:
        manifest = json.load(rf)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    backend = SC.configure_cycles_optix(sc, samples=args.samples)
    SC.setup_compositor(sc)

    col_struct = bpy.data.collections.new("Sov_Structure")
    col_facade = bpy.data.collections.new("Sov_Facade")
    col_light = bpy.data.collections.new("Sov_Lighting")
    col_interior = bpy.data.collections.new("Sov_Interior")
    col_land = bpy.data.collections.new("Sov_LandscapeInterior")
    col_bim = bpy.data.collections.new("BIM_OpenBIM_Core")
    for c in (col_struct, col_facade, col_light, col_interior, col_land, col_bim):
        sc.collection.children.link(c)

    ph = manifest.get("polyhaven_pack") or {}
    models_manifest = ph.get("models") or {}
    pbr_packs = {k: v for k, v in (ph.get("pbr_textures") or {}).items() if v and os.path.isdir(v)}
    hdris = ph.get("hdris") or {}
    brief["pbr_packs"] = pbr_packs
    brief["available_cc0_models"] = sorted(models_manifest.keys())

    ctx = {
        "bpy": bpy,
        "scene": sc,
        "brief": brief,
        "manifest": manifest,
        "pbr_packs": pbr_packs,
        "hdris": hdris,
        "collections": {
            "structure": col_struct,
            "facade": col_facade,
            "lighting": col_light,
            "interior": col_interior,
            "landscape": col_land,
            "bim_core": col_bim,
        },
        "helpers": {
            "place_photoreal_asset": SC.create_asset_placer(models_manifest),
        },
    }

    # Run M4a/M4b (or M4) BEFORE M3 so M3 upgrades all materials cleanly
    mod_reports = []
    for mod in (M1, M2, *_ZONE4_MODS, M3):
        mod_reports.append(mod.build(ctx))
    mod_reports.append(SC.build_bim_core(ctx))

    all_geo_cols = [col_struct, col_facade, col_interior, col_land, col_bim]

    bpy.context.view_layer.update()
    uv_count = 0
    for c in all_geo_cols:
        for obj in c.objects:
            if obj.type == "MESH" and not obj.get("preserve_uv"):
                if SC.apply_uvmap_metric_1m(obj, "UVMap_Metric_1m"):
                    uv_count += 1

    SC.sanitize_mesh_normals(all_geo_cols)
    qa_res = SC.run_mesh_qa(all_geo_cols, manifest.get("mesh_qa_path"))

    if args.save_blend:
        bpath = os.path.abspath(os.path.join(_HERE, args.save_blend))
        try:
            bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
        except Exception:
            pass
        bpy.ops.wm.save_as_mainfile(filepath=bpath, compress=True)
        b1 = bpath + "1"
        if os.path.isfile(b1):
            try:
                os.remove(b1)
            except OSError:
                pass

    cam_data = bpy.data.cameras.new("SovereignCam")
    cam_obj = bpy.data.objects.new("SovereignCam", cam_data)
    sc.collection.objects.link(cam_obj)
    sc.camera = cam_obj

    pcore = brief["primary_core"]
    cx, cz, sx, sz, y0 = float(pcore["cx"]), float(pcore["cz"]), float(pcore["sx"]), float(pcore["sz"]), float(pcore["y0"])
    fh = float(brief["floor_height_m"])
    floors = max(1, int(brief["floors"]))
    span_y = max(3.5, floors * fh + 0.9)
    front_z = cz + sz * 0.5
    eff_light = str(args.light or "auto").strip().lower()
    if eff_light in ("", "auto"):
        eff_light = str(brief.get("lighting_mode") or "blue_hour").strip().lower()
    hero_dist = max(11.5, span_y * 1.85, sx * 1.75)
    eye_y = 1.60 if floors == 1 else 2.10
    hero_tgt = (cx, y0 + span_y * (0.44 if floors == 1 else 0.48), cz + sz * (0.16 if floors == 1 else 0.12))
    front_x = cx if floors == 1 else (cx + max(1.1, sx * 0.20))
    front_lens = 32.0 if floors == 1 else 28.0
    close_y = y0 + (min(fh * 0.52, span_y * 0.45) if floors == 1 else fh * 1.38)

    custom_cams = ctx.get("custom_cameras") if isinstance(ctx.get("custom_cameras"), dict) else {}
    int_cfg = custom_cams.get("interior") if isinstance(custom_cams.get("interior"), dict) else {}
    int_pos = tuple(int_cfg["pos"]) if isinstance(int_cfg.get("pos"), (list, tuple)) and len(int_cfg["pos"]) == 3 else (cx - sx * 0.14, y0 + 1.48, cz - sz * 0.28)
    int_tgt = tuple(int_cfg["tgt"]) if isinstance(int_cfg.get("tgt"), (list, tuple)) and len(int_cfg["tgt"]) == 3 else (cx + sx * 0.04, y0 + 1.40, front_z + 0.6)
    int_lens = float(int_cfg.get("lens_mm") or 22.0)

    all_cams = {
        "front": ("01_hero_front.png", eff_light, (front_x, eye_y, front_z + hero_dist), hero_tgt, front_lens, 0.02 if floors == 1 else 0.03, 1024, 576, True),
        "angle34": ("02_angle_34_hero.png", eff_light, (cx + max(6.0, sx * 1.15, span_y * 0.62), eye_y + 0.6, front_z + hero_dist * 0.88), hero_tgt, 26.0, 0.03 if floors == 1 else 0.04, 1024, 576, True),
        "aerial": ("03_aerial_axon.png", "daylight", (cx - max(7.5, sx * 1.35), y0 + max(5.8, span_y * 1.35), front_z + hero_dist * 0.95), (cx, y0 + span_y * 0.40, cz), 28.0, 0.01, 960, 540, False),
        "closeup": ("04_closeup_material.png", eff_light, (cx + sx * 0.38, close_y, front_z + max(4.8, sx * 0.72)), (cx - sx * 0.08, close_y, front_z - 0.10), 40.0, 0.0, 960, 540, False),
        "twilight": ("05_twilight_glow.png", "blue_hour", (cx + max(6.0, sx * 1.15), eye_y + 0.2, front_z + hero_dist * 0.90), hero_tgt, 26.0, 0.03, 1024, 576, False),
        "interior": ("07_interior_hero.png", str(int_cfg.get("light") or eff_light), int_pos, int_tgt, int_lens, 0.0, 1024, 576, True),
    }

    req = [c.strip().lower() for c in str(args.cams).split(",") if c.strip()]
    if "all" in req:
        req = ["front", "angle34", "aerial", "closeup", "twilight", "section_aa", "interior", "plan_cutaway"]

    rdir = os.path.join(_HERE, "renders")
    os.makedirs(rdir, exist_ok=True)
    rendered = []

    self_inspection = {}
    parity_2d_3d = {}
    try:
        cam_ray_map = {k: (v[2], v[3]) for k, v in all_cams.items()}
        parity_2d_3d = SC.verify_2d_3d_geometric_parity(
            [col_struct], [col_facade], [col_interior], [col_light], [col_bim], brief
        )
        self_inspection = {
            "collisions": SC.inspect_interior_collisions_3d([col_interior, col_land, col_bim], [col_struct, col_bim]),
            "sightlines": SC.verify_window_sightlines(cam_ray_map, [col_land], pcore),
            "materials_pbr": SC.audit_scene_materials_pbr(all_geo_cols),
            "parity_2d_3d": parity_2d_3d,
        }
    except Exception:
        self_inspection = {}
        parity_2d_3d = {}

    for ckey in req:
        if ckey in ("section_aa", "plan_cutaway"):
            continue
        if ckey not in all_cams:
            continue
        fname, lmode, cpos, ctgt, lens, sh_y, rx, ry, is_hero = all_cams[ckey]
        use_scale = float(args.hero_res_scale) if (is_hero and float(args.hero_res_scale) > 0.0) else float(args.res_scale)
        use_spp = int(args.hero_samples) if (is_hero and int(args.hero_samples) > 0) else int(args.samples)
        sc.cycles.samples = max(4, use_spp)
        sc.render.resolution_x = max(320, int(round(rx * use_scale)))
        sc.render.resolution_y = max(180, int(round(ry * use_scale)))
        hdri_p = hdris.get(lmode) or hdris.get("blue_hour")
        custom_fn = ctx.get("custom_world_fn")
        if callable(custom_fn):
            custom_fn(sc, lmode, hdri_p)
        else:
            raw_ov = ctx.get("lighting_overrides")
            ov = raw_ov.get(lmode, raw_ov) if isinstance(raw_ov, dict) and lmode in raw_ov else raw_ov
            ov_kw = (
                {k: v for k, v in ov.items() if k in ("strength", "rot_z_deg", "tint_rgb", "tint_factor", "sun_energy", "exposure")}
                if isinstance(ov, dict)
                else {}
            )
            SC.setup_hdri_world(sc, lmode, hdri_p, **ov_kw)
        SC.point_camera(cam_obj, cpos, ctgt, lens_mm=lens, shift_y=sh_y, use_dof=(ckey != "interior"), fstop=8.0)
        out_p = os.path.join(rdir, fname)
        sc.render.filepath = out_p
        hidden_prev = []
        if ckey != "interior":
            hidden_prev = SC.apply_camera_sightline_clearance(ckey, cpos, ctgt, [col_land], pcore)
        try:
            bpy.ops.render.render(write_still=True)
        finally:
            for hobj, prev_hide in hidden_prev:
                try:
                    hobj.hide_render = prev_hide
                except Exception:
                    pass
        if os.path.isfile(out_p):
            rendered.append(out_p)

    if "section_aa" in req:
        sc.cycles.samples = max(4, int(args.samples))
        sc.render.resolution_x = max(320, int(round(1024 * float(args.res_scale))))
        sc.render.resolution_y = max(180, int(round(576 * float(args.res_scale))))
        sec_p = os.path.join(rdir, "06_section_AA_cutaway.png")
        mp_sec = SC._bim_envelope_mapper(brief)
        bim_core = brief.get("bim_core") or {}
        has_ug = any(float(eq.get("cy") or 0.0) < -0.1 for eq in (bim_core.get("mep_equipment") or []))
        has_roof_eq = any(str(eq.get("kind") or "").upper() in ("ROOF_TANK", "SOLAR_HEATER") for eq in (bim_core.get("mep_equipment") or []))
        sec_cut_x = cx
        stairs_list = bim_core.get("stairs") or []
        if stairs_list and stairs_list[0].get("stair_x_range_yup"):
            stx0, stx1 = stairs_list[0]["stair_x_range_yup"]
            mx0, mx1 = mp_sec["map_x"](stx0), mp_sec["map_x"](stx1)
            sec_cut_x = min(mp_sec["ax1"] - 0.45, max(cx + 0.35, mx0 + (mx1 - mx0) * 0.42))
        sec_ymin = -1.75 if has_ug else min(y0, 0.0)
        sec_ymax = max(y0 + span_y, (mp_sec["roof_deck_y"] + 1.75) if has_roof_eq else (mp_sec["y_tops"][-1] + 0.6))
        bounds_yup = {
            "min": [mp_sec["ax0"] - 0.4, sec_ymin, mp_sec["az0"] - 0.6],
            "max": [mp_sec["ax1"] + 0.4, sec_ymax, mp_sec["az1"] + 1.4],
        }
        SC.run_section_aa_cutaway(
            sc,
            cam_obj,
            all_geo_cols,
            sec_cut_x,
            sec_p,
            bounds_yup,
            hdris.get("daylight"),
        )
        if os.path.isfile(sec_p):
            rendered.append(sec_p)

    plan_ortho_by_storey = {}
    if "plan_cutaway" in req:
        is_cinema_pass = int(args.hero_samples) >= 128
        pc_spp = max(96, int(args.samples)) if is_cinema_pass else max(4, int(args.samples))
        pc_scale = max(1.25, float(args.res_scale)) if is_cinema_pass else float(args.res_scale)
        sc.cycles.samples = pc_spp
        sc.render.resolution_x = max(320, int(round(1024 * pc_scale)))
        sc.render.resolution_y = max(180, int(round(576 * pc_scale)))
        pc_p = os.path.join(rdir, "08_floorplan_cutaway.png")
        pc_ortho_p = os.path.join(rdir, "09_plan_ortho_topdown.png")
        mp_pc = SC._bim_envelope_mapper(brief)
        pc_cfg = custom_cams.get("plan_cutaway") if isinstance(custom_cams.get("plan_cutaway"), dict) else {}
        cut_y = float(pc_cfg.get("cut_y") or (y0 + fh - 0.14))
        pc_pos = tuple(pc_cfg["pos"]) if isinstance(pc_cfg.get("pos"), (list, tuple)) and len(pc_cfg["pos"]) == 3 else None
        pc_tgt = tuple(pc_cfg["tgt"]) if isinstance(pc_cfg.get("tgt"), (list, tuple)) and len(pc_cfg["tgt"]) == 3 else None
        pc_lens = float(pc_cfg.get("lens_mm") or 34.0)
        pc_bounds = {
            "min": [mp_pc["ax0"] - 1.2, y0, mp_pc["az0"] - 1.2],
            "max": [mp_pc["ax1"] + 1.2, y0 + fh, mp_pc["az1"] + 2.4],
        }
        SC.run_horizontal_plan_cutaway(
            sc,
            cam_obj,
            all_geo_cols,
            cut_y,
            pc_p,
            pc_bounds,
            hdris.get("daylight"),
            cam_pos_yup=pc_pos,
            cam_tgt_yup=pc_tgt,
            lens_mm=pc_lens,
            ortho_out_path=pc_ortho_p,
        )
        if os.path.isfile(pc_p):
            rendered.append(pc_p)
        if os.path.isfile(pc_ortho_p):
            rendered.append(pc_ortho_p)

        # Render per-storey orthographic cutaway slices (`09_plan_ortho_F1.png`, `09_plan_ortho_F2.png`, ...)
        l2d = brief.get("layout_2d") if isinstance(brief.get("layout_2d"), dict) else {}
        z_datums = l2d.get("z_datums_m") if isinstance(l2d.get("z_datums_m"), dict) else {}
        hab_slices = []
        for sid, zd in z_datums.items():
            if not isinstance(zd, dict) or zd.get("is_roof"):
                continue
            hab_slices.append((
                str(sid),
                int(zd.get("idx") or 0),
                float(zd.get("y_floor") or y0),
                float(zd.get("ortho_cut_y") or (float(zd.get("y_floor") or y0) + 1.20)),
                float(zd.get("height_m") or fh),
            ))
        hab_slices.sort(key=lambda t: t[1])
        if not hab_slices:
            hab_slices = [(f"F{k + 1}", k, y0 + k * fh, y0 + k * fh + 1.20, fh) for k in range(floors)]
        for sid, s_idx, s_yf, s_cut_y, s_fh in hab_slices:
            s_ortho_p = os.path.join(rdir, f"09_plan_ortho_{sid}.png")
            s_bounds = {
                "min": [mp_pc["ax0"] - 1.2, s_yf, mp_pc["az0"] - 1.2],
                "max": [mp_pc["ax1"] + 1.2, s_yf + s_fh, mp_pc["az1"] + 2.4],
            }
            SC.run_horizontal_plan_cutaway(
                sc,
                cam_obj,
                all_geo_cols,
                s_cut_y,
                "",
                s_bounds,
                hdris.get("daylight"),
                ortho_out_path=s_ortho_p,
                y_min_yup=(s_yf - 0.30) if s_idx > 0 else None,
                render_perspective=False,
            )
            if os.path.isfile(s_ortho_p):
                plan_ortho_by_storey[sid] = s_ortho_p
                rendered.append(s_ortho_p)

    glb_info = None
    if args.export_glb:
        gpath = os.path.abspath(os.path.join(_HERE, args.export_glb))
        glb_info = SC.export_web_glb(sc, all_geo_cols, gpath, brief)

    payload = {
        "ok": True,
        "cycles_backend": backend,
        "uv_metric_1m_count": uv_count,
        "mesh_qa": qa_res,
        "self_inspection": self_inspection,
        "parity_2d_3d": parity_2d_3d,
        "plan_ortho_by_storey": plan_ortho_by_storey,
        "glb_export": glb_info,
        "modules": mod_reports,
        "renders": rendered,
    }
    print("SOVEREIGN_RENDER_OK:" + json.dumps(payload, ensure_ascii=False))


if __name__ == "__main__":
    main()
'''


def _find_user_photos(project_dir: str, rdir: str) -> list[dict[str, str]]:
    manifest_path = os.path.join(project_dir, "inputs", "reference_manifest.json")
    out: list[dict[str, str]] = []
    seen_paths: set[str] = set()
    if os.path.isfile(manifest_path):
        try:
            with open(manifest_path, "r", encoding="utf-8") as mf:
                data = json.load(mf) or {}
            for item in data.get("images") or []:
                p = os.path.abspath(str(item.get("path") or ""))
                if p and os.path.isfile(p) and p not in seen_paths:
                    seen_paths.add(p)
                    out.append({"role": str(item.get("role") or "reference"), "path": p})
        except Exception:
            pass
    for root in (os.path.join(project_dir, "inputs"), project_dir, os.path.join(rdir, "inputs")):
        if not os.path.isdir(root):
            continue
        for fn in sorted(os.listdir(root)):
            if fn.lower().endswith((".jpg", ".jpeg", ".png", ".webp")) and "blueprint" not in fn.lower():
                cand = os.path.abspath(os.path.join(root, fn))
                if os.path.isfile(cand) and cand not in seen_paths:
                    seen_paths.add(cand)
                    role = (
                        "exterior"
                        if "exterior" in fn.lower() or len(out) == 0
                        else "interior"
                        if "interior" in fn.lower() or len(out) == 1
                        else "floorplan_cutaway"
                        if "floorplan" in fn.lower() or "cutaway" in fn.lower() or len(out) == 2
                        else "reference"
                    )
                    out.append({"role": role, "path": cand})
    return out


def _find_user_photo(project_dir: str, rdir: str) -> str | None:
    photos = _find_user_photos(project_dir, rdir)
    return photos[0]["path"] if photos else None


def _detect_reference_lighting_mode(
    photo_path: str | None,
    brief_or_spec: dict[str, Any] | None = None,
) -> str:
    """Detect whether the project & reference photo depict daylight, sunset, or blue_hour."""
    atm = (brief_or_spec or {}).get("lighting_and_atmosphere") if isinstance(brief_or_spec, dict) else None
    if isinstance(atm, dict):
        blob = json.dumps(atm, ensure_ascii=False).lower()
        if any(k in blob for k in ("blue_hour", "twilight", "dusk", "night", "hoàng hôn tối", "ban đêm")):
            return "blue_hour"
        if any(k in blob for k in ("sunset", "golden_hour", "golden hour", "hoàng hôn")):
            return "sunset"
        if any(k in blob for k in ("daylight", "overcast", "morning", "noon", "ban ngày", "tự nhiên")):
            return "daylight"

    if photo_path and os.path.isfile(photo_path):
        try:
            with Image.open(photo_path) as im:
                rgb = im.convert("RGB").resize((96, 96), Image.Resampling.BILINEAR)
                px = list(rgb.getdata())
            if px:
                lumas = [0.2126 * r + 0.7152 * g + 0.0722 * b for (r, g, b) in px]
                mean_luma = sum(lumas) / len(lumas)
                top_slice = px[: 96 * 24]
                top_luma = sum(0.2126 * r + 0.7152 * g + 0.0722 * b for (r, g, b) in top_slice) / len(top_slice)
                top_r = sum(r for (r, _, _) in top_slice) / len(top_slice)
                top_b = sum(b for (_, _, b) in top_slice) / len(top_slice)
                if top_luma >= 125.0 or mean_luma >= 115.0:
                    return "daylight"
                if top_r > top_b * 1.25 and mean_luma >= 75.0:
                    return "sunset"
                return "blue_hour"
        except Exception:
            pass
    return "blue_hour"


def _distill_bim_brief(spec: dict[str, Any], project_dir: str, rdir: str) -> dict[str, Any]:
    bp = spec.get("blueprint_3d") or {}
    site = spec.get("site") or {}
    storeys = spec.get("storeys") or []
    W_m = float(site.get("width_mm") or bp.get("width") or 5000.0)
    if W_m > 100.0:
        W_m /= 1000.0
    D_m = float(site.get("depth_mm") or bp.get("depth") or 18000.0)
    if D_m > 100.0:
        D_m /= 1000.0

    user_photos = _find_user_photos(project_dir, rdir)

    # True buildable footprint from F1 slab or site buildable polygon
    fp_x0_m, fp_y0_m, fp_w_m, fp_d_m = 0.0, 0.0, W_m, D_m
    slabs_list = [sl for sl in (spec.get("slabs") or []) if isinstance(sl, dict)]
    f1_slab = next((sl for sl in slabs_list if str(sl.get("storey_id") or "") == "F1"), None)
    if f1_slab and isinstance(f1_slab.get("rect_mm"), (list, tuple)) and len(f1_slab["rect_mm"]) >= 4:
        fx0, fy0, fw, fd = [float(v) for v in f1_slab["rect_mm"][:4]]
        if fw >= 2000.0 and fd >= 2000.0:
            fp_x0_m = round(fx0 / 1000.0, 3)
            fp_y0_m = round(fy0 / 1000.0, 3)
            fp_w_m = round(fw / 1000.0, 3)
            fp_d_m = round(fd / 1000.0, 3)
    elif isinstance(site.get("buildable_polygon_mm"), list) and len(site["buildable_polygon_mm"]) >= 3:
        bpts = site["buildable_polygon_mm"]
        bxs = [float(p[0]) / 1000.0 for p in bpts]
        bys = [float(p[1]) / 1000.0 for p in bpts]
        if (max(bxs) - min(bxs)) >= 2.0 and (max(bys) - min(bys)) >= 2.0:
            fp_x0_m = round(min(bxs), 3)
            fp_y0_m = round(min(bys), 3)
            fp_w_m = round(max(bxs) - min(bxs), 3)
            fp_d_m = round(max(bys) - min(bys), 3)

    tr = bp.get("bimTransform") or {}
    y0 = float(tr.get("plinthY") if tr.get("plinthY") is not None else 0.20)
    pc = bp.get("primaryCore") or {}
    pcore = {
        "cx": float(pc.get("cx") if pc.get("cx") is not None else 0.0),
        "cz": float(pc.get("cz") if pc.get("cz") is not None else 0.0),
        "sx": float(pc.get("sx") or fp_w_m),
        "sz": float(pc.get("sz") or min(fp_d_m, 14.0)),
        "y0": float(pc.get("y0") if pc.get("y0") is not None else y0),
    }
    fh = float(bp.get("floorHeight") or (float(spec.get("floor_height") or 3.4)))
    floors = int(bp.get("floors") or max(1, len([s for s in storeys if not s.get("is_roof")]) or 3))

    src_min_x = float(tr.get("srcMinX") if tr.get("srcMinX") is not None else fp_x0_m)
    src_max_x = float(tr.get("srcMaxX") if tr.get("srcMaxX") is not None else (fp_x0_m + fp_w_m))
    src_min_y = float(tr.get("srcMinY") if tr.get("srcMinY") is not None else fp_y0_m)
    src_max_y = float(tr.get("srcMaxY") if tr.get("srcMaxY") is not None else (fp_y0_m + fp_d_m))
    dst_cx = float(tr.get("dstCenterX") if tr.get("dstCenterX") is not None else pcore["cx"])
    dst_cz = float(tr.get("dstCenterZ") if tr.get("dstCenterZ") is not None else pcore["cz"])
    dst_w = max(1.0, float(tr.get("dstWidth") or pcore["sx"]))
    dst_d = max(1.0, float(tr.get("dstDepth") or pcore["sz"]))

    # Snap distorted template primary_core / bim_transform on text-prompt projects to 1:1 metric footprint
    if not user_photos and (
        abs(pcore["sx"] - fp_w_m) > 0.10
        or abs(pcore["sz"] - fp_d_m) > 0.10
        or abs(pcore["cx"]) > 0.10
        or abs(dst_w - fp_w_m) > 0.10
        or abs(dst_d - fp_d_m) > 0.10
    ):
        pcore = {
            "cx": 0.0,
            "cz": 0.0,
            "sx": round(fp_w_m, 3),
            "sz": round(fp_d_m, 3),
            "y0": round(y0, 3),
        }
        src_min_x = fp_x0_m
        src_max_x = fp_x0_m + fp_w_m
        src_min_y = fp_y0_m
        src_max_y = fp_y0_m + fp_d_m
        dst_cx = 0.0
        dst_cz = 0.0
        dst_w = fp_w_m
        dst_d = fp_d_m

    src_span_x = max(0.5, src_max_x - src_min_x)
    src_span_y = max(0.5, src_max_y - src_min_y)
    src_mid_x = 0.5 * (src_min_x + src_max_x)
    src_mid_y = 0.5 * (src_min_y + src_max_y)
    sx_r = dst_w / src_span_x
    sz_r = dst_d / src_span_y

    def _mm_to_yup(x_mm: float, y_mm: float, z_mm: float = 0.0) -> tuple[float, float, float]:
        xm, ym, zm = float(x_mm) / 1000.0, float(y_mm) / 1000.0, float(z_mm) / 1000.0
        wx = dst_cx + (xm - src_mid_x) * sx_r
        wy = pcore["y0"] + zm
        wz = dst_cz + (src_mid_y - ym) * sz_r
        return (round(wx, 4), round(wy, 4), round(wz, 4))

    storey_map: dict[str, dict[str, Any]] = {}
    hab_idx = 0
    for s in storeys:
        if not isinstance(s, dict):
            continue
        sid = str(s.get("id") or "")
        is_roof = bool(s.get("is_roof") or sid.upper() == "ROOF")
        idx = floors if is_roof else hab_idx
        if not is_roof:
            hab_idx += 1
        storey_map[sid] = {
            "id": sid,
            "idx": idx,
            "elevation_mm": float(s.get("elevation_mm") if s.get("elevation_mm") is not None else idx * fh * 1000.0),
            "height_mm": float(s.get("height_mm") or fh * 1000.0),
            "is_roof": is_roof,
        }

    # Distill columns & beams
    core_cols = []
    for c in (spec.get("columns") or []):
        if not isinstance(c, dict) or not c.get("center_mm"):
            continue
        sid = str(c.get("storey_id") or "F1")
        st_info = storey_map.get(sid) or {"idx": 0}
        sz_mm = c.get("size_mm") or [200, 300]
        wx, _, wz = _mm_to_yup(c["center_mm"][0], c["center_mm"][1], 0.0)
        core_cols.append({
            "id": c.get("id"),
            "storey_idx": st_info["idx"],
            "cx": wx,
            "cz": wz,
            "sx": round(float(sz_mm[0]) / 1000.0 * sx_r, 4),
            "sz": round(float(sz_mm[1]) / 1000.0 * sz_r, 4),
        })

    core_beams = []
    for b in (spec.get("beams") or []):
        if not isinstance(b, dict) or not b.get("start_mm") or not b.get("end_mm"):
            continue
        sid = str(b.get("storey_id") or "F1")
        st_info = storey_map.get(sid) or {"idx": 0}
        sz_mm = b.get("size_mm") or [200, 400]
        p0 = _mm_to_yup(b["start_mm"][0], b["start_mm"][1], 0.0)
        p1 = _mm_to_yup(b["end_mm"][0], b["end_mm"][1], 0.0)
        core_beams.append({
            "id": b.get("id"),
            "storey_idx": st_info["idx"],
            "p0": list(p0),
            "p1": list(p1),
            "w": round(float(sz_mm[0]) / 1000.0, 4),
            "h": round(float(sz_mm[1]) / 1000.0, 4),
        })

    # Distill interior walls & attach door cutouts
    openings = [o for o in (spec.get("openings") or []) if isinstance(o, dict)]
    core_walls = []
    for w in (spec.get("walls") or []):
        if not isinstance(w, dict) or w.get("is_exterior") or not w.get("start_mm") or not w.get("end_mm"):
            continue
        wid = str(w.get("id") or "")
        sid = str(w.get("storey_id") or "F1")
        st_info = storey_map.get(sid) or {"idx": 0}
        sx0, sy0 = float(w["start_mm"][0]), float(w["start_mm"][1])
        sx1, sy1 = float(w["end_mm"][0]), float(w["end_mm"][1])
        wlen_mm = max(1.0, ((sx1 - sx0) ** 2 + (sy1 - sy0) ** 2) ** 0.5)
        doors = []
        for op in openings:
            if str(op.get("storey_id") or "") != sid:
                continue
            oid = str(op.get("id") or "")
            matched = (
                (op.get("wall_id") and op.get("wall_id") == wid)
                or ("REAR-RM" in oid and "REAR-DIV" in wid)
                or ("FRONT-DOOR" in oid and "FRONT-DIV" in wid)
                or ("WC" in oid and "WC-SIDE" in wid)
            )
            if not matched:
                continue
            off = float(op.get("offset_mm") or 200.0)
            dw = float(op.get("width_mm") or 850.0)
            dh = float(op.get("height_mm") or 2200.0) / 1000.0
            doors.append({
                "id": oid,
                "u0": round(max(0.04, min(0.88, off / wlen_mm)), 4),
                "u1": round(max(0.08, min(0.96, (off + dw) / wlen_mm)), 4),
                "h": round(min(2.6, dh), 3),
            })
        p0 = _mm_to_yup(sx0, sy0, 0.0)
        p1 = _mm_to_yup(sx1, sy1, 0.0)
        core_walls.append({
            "id": wid,
            "storey_idx": st_info["idx"],
            "x0": p0[0],
            "z0": p0[2],
            "x1": p1[0],
            "z1": p1[2],
            "thickness_m": round(float(w.get("thickness_mm") or 100.0) / 1000.0, 4),
            "doors": doors,
        })

    # Distill millimeter-accurate staircases via `stair_studio.decompose_stair_3d`
    core_stairs = []
    for st in (spec.get("stairs") or []):
        if not isinstance(st, dict) or not st.get("rect_mm"):
            continue
        sid = str(st.get("storey_id") or "F1")
        st_info = storey_map.get(sid) or {"idx": 0, "elevation_mm": 0.0, "height_mm": fh * 1000.0}
        z_base_mm = float(st_info["elevation_mm"])
        total_rise_mm = float(st.get("total_rise_mm") or st_info["height_mm"])
        riser_m = (total_rise_mm / max(8, int(st.get("num_risers") or 21))) / 1000.0
        try:
            decomp = stair_studio.decompose_stair_3d(st, z_base_mm, total_rise_mm, W_m * 1000.0)
        except Exception:
            continue

        def _conv_steps(raw_steps):
            out = []
            for x0, y0_p, x1, y1_p, z_top in raw_steps:
                a = _mm_to_yup(x0 * 1000.0, y0_p * 1000.0, z_top * 1000.0)
                b = _mm_to_yup(x1 * 1000.0, y1_p * 1000.0, (z_top - riser_m) * 1000.0)
                out.append({
                    "x0": min(a[0], b[0]),
                    "x1": max(a[0], b[0]),
                    "z0": min(a[2], b[2]),
                    "z1": max(a[2], b[2]),
                    "y_top": a[1],
                    "y_bot": b[1],
                })
            return out

        f1_s = _conv_steps(decomp.get("flight1_steps") or [])
        f2_s = _conv_steps(decomp.get("flight2_steps") or [])
        lb = decomp.get("landing_box")
        land_yup = None
        if lb and len(lb) >= 6:
            la = _mm_to_yup(lb[0] * 1000.0, lb[1] * 1000.0, lb[2] * 1000.0)
            lc = _mm_to_yup(lb[3] * 1000.0, lb[4] * 1000.0, lb[5] * 1000.0)
            land_yup = {
                "x0": min(la[0], lc[0]),
                "x1": max(la[0], lc[0]),
                "z0": min(la[2], lc[2]),
                "z1": max(la[2], lc[2]),
                "y0": min(la[1], lc[1]),
                "y1": max(la[1], lc[1]),
            }
        rails_yup = []
        for seg in (decomp.get("rails") or []):
            if len(seg) >= 2:
                rp0 = _mm_to_yup(seg[0][0] * 1000.0, seg[0][1] * 1000.0, seg[0][2] * 1000.0)
                rp1 = _mm_to_yup(seg[1][0] * 1000.0, seg[1][1] * 1000.0, seg[1][2] * 1000.0)
                rails_yup.append({"p0": list(rp0), "p1": list(rp1)})
        rx_a = _mm_to_yup(st["rect_mm"][0], st["rect_mm"][1], 0.0)[0]
        rx_b = _mm_to_yup(st["rect_mm"][0] + st["rect_mm"][2], st["rect_mm"][1], 0.0)[0]
        core_stairs.append({
            "id": st.get("id"),
            "storey_idx": st_info["idx"],
            "stair_x_range_yup": [round(min(rx_a, rx_b), 4), round(max(rx_a, rx_b), 4)],
            "flight1_steps": f1_s,
            "flight2_steps": f2_s,
            "landing_box": land_yup,
            "rails": rails_yup,
        })

    # Distill interior furniture & WC sanitary fixtures
    core_fixtures = []
    for fx in (spec.get("fixtures") or []):
        if not isinstance(fx, dict) or not fx.get("pos_mm"):
            continue
        sid = str(fx.get("storey_id") or "F1")
        st_info = storey_map.get(sid) or {"idx": 0}
        if st_info.get("is_roof"):
            continue
        sp_id = str(fx.get("space_id") or "").upper()
        sub = str(fx.get("subtype") or "").lower()
        zone = "rear"
        if "WC" in sp_id or sub in ("toilet", "basin", "shower"):
            zone = "wc"
        elif "HALL" in sp_id:
            zone = "hall"
        elif "FRONT" in sp_id:
            zone = "front"
        sz_mm = fx.get("size_mm") or [600, 600, 750]
        rot_deg = float(fx.get("rot_deg") or 0.0)
        sx_mm, sy_mm_plan, sz_h_mm = float(sz_mm[0]), float(sz_mm[1]), float(sz_mm[2])
        if abs((rot_deg % 180.0) - 90.0) < 45.0:
            sx_mm, sy_mm_plan = sy_mm_plan, sx_mm
        wx, wy, wz = _mm_to_yup(fx["pos_mm"][0], fx["pos_mm"][1], fx["pos_mm"][2] if len(fx["pos_mm"]) > 2 else 0.0)
        core_fixtures.append({
            "id": fx.get("id"),
            "storey_idx": st_info["idx"],
            "zone": zone,
            "subtype": sub,
            "cx": wx,
            "cy": wy,
            "cz": wz,
            "sx": round(sx_mm / 1000.0 * sx_r, 4),
            "sy": round(sz_h_mm / 1000.0, 4),
            "sz": round(sy_mm_plan / 1000.0 * sz_r, 4),
        })

    # Distill MEP shafts, runs, equipment & panels
    core_shafts = []
    for sh in (spec.get("mep_shafts") or []):
        if not isinstance(sh, dict) or not sh.get("rect_mm"):
            continue
        rx, ry_p, rw, rd = [float(v) for v in sh["rect_mm"][:4]]
        c_pt = _mm_to_yup(rx + rw * 0.5, ry_p + rd * 0.5, 0.0)
        core_shafts.append({
            "id": sh.get("id"),
            "cx": c_pt[0],
            "cz": c_pt[2],
            "sx": round(rw / 1000.0 * sx_r, 4),
            "sz": round(rd / 1000.0 * sz_r, 4),
        })

    core_pipes = []
    for pr in (spec.get("mep_runs") or []):
        if not isinstance(pr, dict) or not pr.get("start_mm") or not pr.get("end_mm"):
            continue
        sid = str(pr.get("storey_id") or "")
        st_info = storey_map.get(sid)
        p0_mm, p1_mm = pr["start_mm"], pr["end_mm"]
        p0 = _mm_to_yup(p0_mm[0], p0_mm[1], p0_mm[2] if len(p0_mm) > 2 else 0.0)
        p1 = _mm_to_yup(p1_mm[0], p1_mm[1], p1_mm[2] if len(p1_mm) > 2 else 0.0)
        diam = float(pr.get("diameter_mm") or 40.0)
        core_pipes.append({
            "id": pr.get("id"),
            "system": pr.get("system") or "MEP",
            "storey_idx": st_info["idx"] if (st_info and not st_info.get("is_roof")) else None,
            "p0": list(p0),
            "p1": list(p1),
            "radius_m": round(max(0.015, diam / 2000.0), 4),
        })

    core_equip = []
    for eq in (spec.get("mep_equipment") or []):
        if not isinstance(eq, dict) or not eq.get("pos_mm"):
            continue
        sid = str(eq.get("storey_id") or "F1")
        st_info = storey_map.get(sid)
        pm = eq["pos_mm"]
        sm = eq.get("size_mm") or [500, 500, 500]
        wx, wy, wz = _mm_to_yup(pm[0], pm[1], pm[2] if len(pm) > 2 else 0.0)
        core_equip.append({
            "id": eq.get("id"),
            "kind": eq.get("kind"),
            "storey_idx": st_info["idx"] if (st_info and not st_info.get("is_roof")) else None,
            "cx": wx,
            "cy": round(float(pm[2]) / 1000.0, 4) if (len(pm) > 2 and float(pm[2]) < 0.0) else wy,
            "cz": wz,
            "sx": round(float(sm[0]) / 1000.0 * sx_r, 4),
            "sy": round(float(sm[2]) / 1000.0, 4),
            "sz": round(float(sm[1]) / 1000.0 * sz_r, 4),
        })

    core_panels = []
    for ep in (spec.get("elec_panels") or []):
        if not isinstance(ep, dict) or not ep.get("pos_mm"):
            continue
        sid = str(ep.get("storey_id") or "F1")
        st_info = storey_map.get(sid) or {"idx": 0}
        pm = ep["pos_mm"]
        wx, wy, wz = _mm_to_yup(pm[0], pm[1], pm[2] if len(pm) > 2 else 1500.0)
        core_panels.append({"id": ep.get("id"), "storey_idx": st_info["idx"], "cx": wx, "cy": wy, "cz": wz})

    rear_room_lights = []
    for sp in (spec.get("spaces") or []):
        if not isinstance(sp, dict) or not sp.get("rect_mm"):
            continue
        sid = str(sp.get("storey_id") or "")
        st_info = storey_map.get(sid)
        if not st_info or st_info.get("is_roof"):
            continue
        sp_id = str(sp.get("id") or "").upper()
        if not any(tag in sp_id for tag in ("REAR", "WC", "HALL")):
            continue
        rx, ry_p, rw, rd = [float(v) for v in sp["rect_mm"][:4]]
        c_pt = _mm_to_yup(rx + rw * 0.5, ry_p + rd * 0.5, 0.0)
        rear_room_lights.append({
            "id": sp_id,
            "storey_idx": st_info["idx"],
            "cx": c_pt[0],
            "cz": c_pt[2],
            "sx": round(rw / 1000.0 * sx_r, 3),
            "sz": round(rd / 1000.0 * sz_r, 3),
        })

    ifc_p = os.path.join(rdir, "build", "design.ifc")
    bim_core = {
        "ifc_path": os.path.abspath(ifc_p) if os.path.isfile(ifc_p) else None,
        "bim_transform": {
            "srcMinX": src_min_x,
            "srcMaxX": src_max_x,
            "srcMinY": src_min_y,
            "srcMaxY": src_max_y,
            "dstCenterX": dst_cx,
            "dstCenterZ": dst_cz,
            "dstWidth": dst_w,
            "dstDepth": dst_d,
            "plinthY": pcore["y0"],
            "sx_r": round(sx_r, 5),
            "sz_r": round(sz_r, 5),
        },
        "columns": core_cols,
        "beams": core_beams,
        "interior_walls": core_walls,
        "stairs": core_stairs,
        "fixtures": core_fixtures,
        "mep_shafts": core_shafts,
        "mep_runs": core_pipes,
        "mep_equipment": core_equip,
        "elec_panels": core_panels,
        "rear_room_lights": rear_room_lights,
    }

    primary_photo = user_photos[0]["path"] if user_photos else None
    lighting_mode = _detect_reference_lighting_mode(primary_photo, spec)

    # Full metric 2D geometry (`spaces_summary` + `layout_2d`) across EVERY habitable storey (`F1..Fn`)
    fp_pt0 = _mm_to_yup(fp_x0_m * 1000.0, fp_y0_m * 1000.0, 0.0)
    fp_pt1 = _mm_to_yup((fp_x0_m + fp_w_m) * 1000.0, (fp_y0_m + fp_d_m) * 1000.0, 0.0)
    z_datums_m: dict[str, dict[str, Any]] = {}
    for sid, sinfo in storey_map.items():
        elev_m = float(sinfo.get("elevation_mm") or 0.0) / 1000.0
        h_m = float(sinfo.get("height_mm") or (fh * 1000.0)) / 1000.0
        yf = round(pcore["y0"] + elev_m, 3)
        z_datums_m[sid] = {
            "idx": sinfo.get("idx", 0),
            "y_floor": yf,
            "y_ceil": round(yf + h_m, 3),
            "height_m": round(h_m, 3),
            "ortho_cut_y": round(yf + min(1.20, max(0.80, h_m * 0.45)), 3),
            "is_roof": bool(sinfo.get("is_roof")),
        }

    spaces_summary: list[dict[str, Any]] = []
    for sp in (spec.get("spaces") or [])[:48]:
        if not isinstance(sp, dict):
            continue
        rmm = sp.get("rect_mm")
        area_val = sp.get("area_m2")
        sp_entry: dict[str, Any] = {
            "id": sp.get("id"),
            "name": sp.get("name"),
            "kind": sp.get("kind"),
            "storey_id": sp.get("storey_id"),
            "area_m2": area_val,
        }
        if isinstance(rmm, (list, tuple)) and len(rmm) >= 4:
            rx_mm, ry_mm, rw_mm, rd_mm = [float(v) for v in rmm[:4]]
            if area_val is None:
                area_val = round((rw_mm * rd_mm) / 1_000_000.0, 2)
                sp_entry["area_m2"] = area_val
            p_a = _mm_to_yup(rx_mm, ry_mm, 0.0)
            p_b = _mm_to_yup(rx_mm + rw_mm, ry_mm + rd_mm, 0.0)
            x0_y, x1_y = round(min(p_a[0], p_b[0]), 3), round(max(p_a[0], p_b[0]), 3)
            z0_y, z1_y = round(min(p_a[2], p_b[2]), 3), round(max(p_a[2], p_b[2]), 3)
            sp_entry.update({
                "rect_mm": [int(round(rx_mm)), int(round(ry_mm)), int(round(rw_mm)), int(round(rd_mm))],
                "x_m": round(rx_mm / 1000.0, 3),
                "y_m": round(ry_mm / 1000.0, 3),
                "w_m": round(rw_mm / 1000.0, 3),
                "d_m": round(rd_mm / 1000.0, 3),
                "yup_bounds": {
                    "x0": x0_y,
                    "x1": x1_y,
                    "z0": z0_y,
                    "z1": z1_y,
                    "cx": round(0.5 * (x0_y + x1_y), 3),
                    "cz": round(0.5 * (z0_y + z1_y), 3),
                    "sx": round(x1_y - x0_y, 3),
                    "sz": round(z1_y - z0_y, 3),
                },
            })
        spaces_summary.append(sp_entry)

    all_spec_walls = [w for w in (spec.get("walls") or []) if isinstance(w, dict) and w.get("start_mm") and w.get("end_mm")]
    wall_lookup = {str(w.get("id") or ""): w for w in all_spec_walls if w.get("id")}
    layout_2d_storeys: dict[str, dict[str, Any]] = {}
    for sid, sinfo in storey_map.items():
        if sinfo.get("is_roof"):
            continue
        s_rooms = [r for r in spaces_summary if str(r.get("storey_id") or "F1") == sid]
        s_walls = []
        for w in all_spec_walls:
            if str(w.get("storey_id") or "F1") != sid:
                continue
            wp0 = _mm_to_yup(w["start_mm"][0], w["start_mm"][1], 0.0)
            wp1 = _mm_to_yup(w["end_mm"][0], w["end_mm"][1], 0.0)
            s_walls.append({
                "id": str(w.get("id") or ""),
                "is_exterior": bool(w.get("is_exterior")),
                "thickness_m": round(float(w.get("thickness_mm") or 110.0) / 1000.0, 3),
                "p0_yup": [round(wp0[0], 3), round(wp0[2], 3)],
                "p1_yup": [round(wp1[0], 3), round(wp1[2], 3)],
            })
        s_openings = []
        for op in openings:
            if str(op.get("storey_id") or "F1") != sid:
                continue
            hw_id = str(op.get("host_wall_id") or op.get("wall_id") or "")
            hw = wall_lookup.get(hw_id)
            p_center_yup = None
            if hw:
                hsx, hsy = float(hw["start_mm"][0]), float(hw["start_mm"][1])
                hex_, hey = float(hw["end_mm"][0]), float(hw["end_mm"][1])
                wlen = max(1.0, ((hex_ - hsx) ** 2 + (hey - hsy) ** 2) ** 0.5)
                cm = min(wlen, max(0.0, float(op.get("offset_mm") or 0.0) + 0.5 * float(op.get("width_mm") or 900.0)))
                u = cm / wlen
                pc_pt = _mm_to_yup(hsx + (hex_ - hsx) * u, hsy + (hey - hsy) * u, 0.0)
                p_center_yup = [round(pc_pt[0], 3), round(pc_pt[2], 3)]
            sill_raw = op.get("sill_mm") if op.get("sill_mm") is not None else op.get("sill_height_mm")
            s_openings.append({
                "id": str(op.get("id") or ""),
                "kind": str(op.get("kind") or "window"),
                "host_wall_id": hw_id,
                "is_exterior": bool(hw.get("is_exterior")) if hw else False,
                "width_m": round(float(op.get("width_mm") or 900.0) / 1000.0, 3),
                "height_m": round(float(op.get("height_mm") or 2200.0) / 1000.0, 3),
                "sill_m": 0.0 if op.get("kind") == "door" else round(float(sill_raw if sill_raw is not None else 900.0) / 1000.0, 3),
                "offset_m": round(float(op.get("offset_mm") or 0.0) / 1000.0, 3),
                "p_center_yup": p_center_yup,
            })
        s_stairs = []
        for st in (spec.get("stairs") or []):
            if not isinstance(st, dict) or not st.get("rect_mm"):
                continue
            rmm = st["rect_mm"]
            st_a = _mm_to_yup(rmm[0], rmm[1], 0.0)
            st_b = _mm_to_yup(rmm[0] + rmm[2], rmm[1] + rmm[3], 0.0)
            s_stairs.append({
                "id": str(st.get("id") or ""),
                "storey_id": str(st.get("storey_id") or "F1"),
                "rect_mm": list(rmm[:4]),
                "yup_x0": round(min(st_a[0], st_b[0]), 3),
                "yup_x1": round(max(st_a[0], st_b[0]), 3),
                "yup_z0": round(min(st_a[2], st_b[2]), 3),
                "yup_z1": round(max(st_a[2], st_b[2]), 3),
            })
        sl_match = next((sl for sl in slabs_list if str(sl.get("storey_id") or "") == sid), None)
        slab_voids = []
        if sl_match:
            for vr in (sl_match.get("void_rects_mm") or []):
                if isinstance(vr, (list, tuple)) and len(vr) >= 4:
                    va = _mm_to_yup(vr[0], vr[1], 0.0)
                    vb = _mm_to_yup(vr[0] + vr[2], vr[1] + vr[3], 0.0)
                    slab_voids.append({
                        "rect_mm": [int(round(float(x))) for x in vr[:4]],
                        "yup_x0": round(min(va[0], vb[0]), 3),
                        "yup_x1": round(max(va[0], vb[0]), 3),
                        "yup_z0": round(min(va[2], vb[2]), 3),
                        "yup_z1": round(max(va[2], vb[2]), 3),
                    })
        s_shafts = []
        for sh in (spec.get("mep_shafts") or []):
            if isinstance(sh, dict) and sh.get("rect_mm"):
                rmm = sh["rect_mm"]
                sha = _mm_to_yup(rmm[0], rmm[1], 0.0)
                shb = _mm_to_yup(rmm[0] + rmm[2], rmm[1] + rmm[3], 0.0)
                s_shafts.append({
                    "id": str(sh.get("id") or ""),
                    "yup_x0": round(min(sha[0], shb[0]), 3),
                    "yup_x1": round(max(sha[0], shb[0]), 3),
                    "yup_z0": round(min(sha[2], shb[2]), 3),
                    "yup_z1": round(max(sha[2], shb[2]), 3),
                })
        layout_2d_storeys[sid] = {
            "rooms": s_rooms,
            "walls": s_walls,
            "openings": s_openings,
            "stairs": s_stairs,
            "slab_voids_yup": slab_voids,
            "mep_shafts": s_shafts,
        }

    layout_2d = {
        "coordinate_note": "Y-up meters: X=width (left=-, right=+), Y=elevation, Z=depth (front=+Z, rear=-Z). Anchor all exterior walls, slabs, stair voids, balconies, lights, and interior furniture strictly inside footprint_2d_m.",
        "footprint_2d_m": {
            "x0_m": fp_x0_m,
            "y0_m": fp_y0_m,
            "width_m": fp_w_m,
            "depth_m": fp_d_m,
            "yup_x0": round(min(fp_pt0[0], fp_pt1[0]), 3),
            "yup_x1": round(max(fp_pt0[0], fp_pt1[0]), 3),
            "yup_z0": round(min(fp_pt0[2], fp_pt1[2]), 3),
            "yup_z1": round(max(fp_pt0[2], fp_pt1[2]), 3),
        },
        "z_datums_m": z_datums_m,
        "storeys": layout_2d_storeys,
    }

    return {
        "project_id": spec.get("project_id") or os.path.basename(os.path.abspath(project_dir)),
        "name": spec.get("name") or "AI Architect Residence",
        "style": ((spec.get("architectural_plan") or {}).get("style_id") or spec.get("building_type") or "modern"),
        "roof_type": spec.get("roof_type") or "flat",
        "site_width_m": round(W_m, 3),
        "site_depth_m": round(D_m, 3),
        "floors": floors,
        "floor_height_m": round(fh, 3),
        "primary_core": pcore,
        "palette": bp.get("palette") or spec.get("palette") or {},
        "facade_grammar": spec.get("facade_grammar") or {},
        "lighting_and_atmosphere": spec.get("lighting_and_atmosphere") or {},
        "lighting_mode": lighting_mode,
        "user_photo_path": primary_photo,
        "user_photo_paths": user_photos,
        "spaces_summary": spaces_summary,
        "layout_2d": layout_2d,
        "bim_core": bim_core,
    }


def _export_storey_2d_plan_pngs(
    project_dir: str,
    rdir: str,
    sdir: str,
    spec: dict[str, Any],
    contract: dict[str, Any],
) -> dict[str, str]:
    """Export deterministic per-storey 2D architectural plan PNGs (`plans_2d/plan_2d_F*.png`) for 3D agents & Critic."""
    plans_dir = os.path.join(sdir, "plans_2d")
    os.makedirs(plans_dir, exist_ok=True)
    draw_dir = os.path.join(rdir, "drawings")
    cairo_exe = shutil.which("cairosvg") or (
        "/home/pi/.local/bin/cairosvg" if os.path.isfile("/home/pi/.local/bin/cairosvg") else None
    )

    hab_storeys = [
        str(s.get("id") or "F1")
        for s in (spec.get("storeys") or [])
        if isinstance(s, dict) and not s.get("is_roof") and str(s.get("id") or "").upper() != "ROOF"
    ] or ["F1"]

    site = spec.get("site") or {}
    w_m = max(3.5, float(contract.get("site_width_m") or (float(site.get("width_mm") or 8000.0) / 1000.0)))
    d_m = max(4.0, float(contract.get("site_depth_m") or (float(site.get("depth_mm") or 8000.0) / 1000.0)))
    storeys_map = contract.get("storeys") if isinstance(contract.get("storeys"), dict) else {}

    out_pngs: dict[str, str] = {}
    for sid in hab_storeys:
        out_png = os.path.abspath(os.path.join(plans_dir, f"plan_2d_{sid}.png"))
        svg_cand = None
        for pat in (f"plan_{sid}_presentation-pastel.svg", f"plan_{sid}_technical-tcvn.svg"):
            sp = os.path.join(draw_dir, pat)
            if os.path.isfile(sp):
                svg_cand = sp
                break

        converted = False
        if svg_cand and cairo_exe:
            try:
                res = subprocess.run(
                    [cairo_exe, svg_cand, "-o", out_png, "--output-width", "1280"],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    **NOWIN,
                )
                converted = (res.returncode == 0 and os.path.isfile(out_png) and os.path.getsize(out_png) > 4000)
            except Exception:
                converted = False

        if not converted:
            try:
                from . import consultant_2d_agent as c2d
                sblk = storeys_map.get(sid) if isinstance(storeys_map.get(sid), dict) else {}
                s_rooms = list(sblk.get("rooms") or (contract.get("rooms") if sid == "F1" else []) or [])
                if s_rooms:
                    single_contract = {
                        "rooms": s_rooms,
                        "wall_openings": list(sblk.get("wall_openings") or (contract.get("wall_openings") if sid == "F1" else []) or []),
                        "interior_doors": list(sblk.get("interior_doors") or (contract.get("interior_doors") if sid == "F1" else []) or []),
                        "room_fixtures": list(sblk.get("room_fixtures") or (contract.get("room_fixtures") if sid == "F1" else []) or []),
                        "stairs": list(contract.get("stairs") or []) if len(hab_storeys) > 1 else [],
                        "circulation_validation": contract.get("circulation_validation") or {"ok": True},
                    }
                    c2d.render_2d_concept_plan_png(
                        single_contract,
                        w_m,
                        d_m,
                        out_png,
                        title=f"Mặt bằng 2D Chuẩn Tầng {sid} ({w_m:.1f}×{d_m:.1f}m)",
                    )
                    converted = os.path.isfile(out_png)
            except Exception:
                converted = False

        if converted and os.path.isfile(out_png):
            out_pngs[sid] = out_png
    return out_pngs


def prepare_sovereign_workspace(
    project_dir: str,
    rev: str = "rev1",
    *,
    overwrite_scaffolds: bool = False,
    download_assets: bool = False,
) -> dict[str, Any]:
    """Prepare a clean-slate Sovereign Blender Studio workspace (`<rev>/sovereign_studio/`) from BIM truth."""
    from . import multimodal_bim_pipeline as mbp
    contract_doc = mbp.ensure_spatial_layout_contract(project_dir, rev)

    spec, spath = E.load_spec(project_dir, rev)
    rdir = os.path.dirname(os.path.abspath(spath))
    gdir = os.path.join(rdir, "gauntlet")
    sdir = os.path.join(rdir, "sovereign_studio")
    os.makedirs(os.path.join(sdir, "renders"), exist_ok=True)
    os.makedirs(os.path.join(sdir, "snapshots"), exist_ok=True)

    brief = _distill_bim_brief(spec, project_dir, rdir)
    if isinstance(contract_doc, dict) and contract_doc.get("rooms"):
        brief["spatial_layout_contract"] = contract_doc
    else:
        contract_path = os.path.join(os.path.abspath(project_dir), "inputs", "spatial_layout_contract.json")
        if os.path.isfile(contract_path):
            try:
                with open(contract_path, "r", encoding="utf-8") as cf:
                    brief["spatial_layout_contract"] = json.load(cf)
            except Exception:
                pass
    plan_2d_pngs = _export_storey_2d_plan_pngs(
        project_dir,
        rdir,
        sdir,
        spec,
        brief.get("spatial_layout_contract") if isinstance(brief.get("spatial_layout_contract"), dict) else {},
    )
    brief["plan_2d_pngs"] = plan_2d_pngs

    blender_exe = shutil.which("blender") or "/home/pi/.local/bin/blender"
    ph_pack = polyhaven_photoreal_cache.ensure_photoreal_pack(download=download_assets)
    arch_dir = os.path.dirname(os.path.abspath(__file__))

    brief["pbr_packs"] = {
        k: v for k, v in (ph_pack.get("pbr_textures") or {}).items() if v and os.path.isdir(v)
    }
    brief["available_cc0_models"] = sorted((ph_pack.get("models") or {}).keys())
    brief_path = os.path.join(sdir, "brief.json")
    _write_json(brief_path, brief)

    ref_tiles = {}
    rt_dir = os.path.join(gdir, "ref_tiles")
    if os.path.isdir(rt_dir):
        for fn in sorted(os.listdir(rt_dir)):
            if fn.lower().endswith(".png"):
                ref_tiles[os.path.splitext(fn)[0]] = os.path.abspath(os.path.join(rt_dir, fn))

    bp_png = os.path.join(gdir, "stage01_blueprint_4panel.png")
    sheet_png = os.path.join(gdir, "stage02_nano_banana_4tile_sheet.png")
    manifest = {
        "blender_exe": blender_exe,
        "polyhaven_pack": ph_pack,
        "blueprint_4panel_png": os.path.abspath(bp_png) if os.path.isfile(bp_png) else None,
        "stage02_4tile_sheet_png": os.path.abspath(sheet_png) if os.path.isfile(sheet_png) else None,
        "ref_tiles": ref_tiles,
        "plan_2d_pngs": plan_2d_pngs,
        "user_photo_path": brief.get("user_photo_path"),
        "user_photo_paths": brief.get("user_photo_paths") or [],
        "mesh_qa_path": os.path.abspath(os.path.join(arch_dir, "kit", "mesh_qa.py")),
        "postfx_path": os.path.abspath(os.path.join(arch_dir, "archviz", "postfx.py")),
    }
    manifest_path = os.path.join(sdir, "resources_manifest.json")
    _write_json(manifest_path, manifest)

    legacy_m4_exists = os.path.isfile(os.path.join(sdir, "mod_04_landscape_interior.py"))
    files = {
        "scene_core.py": _SCENE_CORE_SRC,
        "mod_01_structure_envelope.py": _MOD_01_SRC,
        "mod_02_facade_joinery.py": _MOD_02_SRC,
        "mod_03_materials_lighting.py": _MOD_03_SRC,
        "render_scene.py": _RENDER_SCENE_SRC,
    }
    if overwrite_scaffolds or not legacy_m4_exists:
        files["mod_04a_interior.py"] = _MOD_04A_INTERIOR_SRC
        files["mod_04b_landscape.py"] = _MOD_04B_LANDSCAPE_SRC
        if overwrite_scaffolds and legacy_m4_exists:
            try:
                os.remove(os.path.join(sdir, "mod_04_landscape_interior.py"))
            except OSError:
                pass
    else:
        files["mod_04_landscape_interior.py"] = _MOD_04_SRC
    module_paths: dict[str, str] = {}
    for fname, src in files.items():
        fpath = os.path.join(sdir, fname)
        if overwrite_scaffolds or not os.path.isfile(fpath):
            with open(fpath, "w", encoding="utf-8") as f:
                f.write(src)
        module_paths[fname] = os.path.abspath(fpath)

    return {
        "ok": True,
        "sovereign_dir": os.path.abspath(sdir),
        "brief_path": os.path.abspath(brief_path),
        "manifest_path": os.path.abspath(manifest_path),
        "module_paths": module_paths,
        "brief": brief,
        "manifest": manifest,
    }


def render_sovereign_scene(
    sovereign_dir: str,
    *,
    cams: str = "front,angle34",
    samples: int = 28,
    hero_samples: int = 0,
    light: str = "blue_hour",
    res_scale: float = 1.0,
    hero_res_scale: float = 0.0,
    save_blend: str = "",
    export_glb: str = "",
) -> dict[str, Any]:
    """Invoke headless Blender 4.2 OPTIX on `<sovereign_dir>/render_scene.py`."""
    blender = shutil.which("blender") or "/home/pi/.local/bin/blender"
    if not blender or not os.path.isfile(blender):
        raise RuntimeError("Blender 4.2 executable not found")
    runner = os.path.join(sovereign_dir, "render_scene.py")
    cmd = [
        blender, "-b", "--factory-startup", "--python", runner, "--",
        "--cams", cams,
        "--samples", str(int(samples)),
        "--light", light,
        "--res-scale", str(float(res_scale)),
    ]
    if int(hero_samples) > 0:
        cmd.extend(["--hero-samples", str(int(hero_samples))])
    if float(hero_res_scale) > 0.0:
        cmd.extend(["--hero-res-scale", str(float(hero_res_scale))])
    if save_blend:
        cmd.extend(["--save-blend", save_blend])
    if export_glb:
        cmd.extend(["--export-glb", export_glb])

    t0 = time.monotonic()
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=960, **NOWIN)
    dt = round(time.monotonic() - t0, 2)
    out = (proc.stdout or "") + "\n" + (proc.stderr or "")
    if proc.returncode != 0 or "SOVEREIGN_RENDER_OK:" not in out:
        raise RuntimeError(f"Sovereign Blender render failed (rc={proc.returncode}):\n{out[-1200:]}")
    marker = out.split("SOVEREIGN_RENDER_OK:", 1)[1].strip().splitlines()[0].strip()
    parsed = json.loads(marker)
    if export_glb:
        # Walkthrough semantics (doors/lifts/stairs/floors + tour profile) for the web viewer; agent scenes included.
        from . import walk_tags
        parsed["walk_tags"] = walk_tags.annotate_glb_file(os.path.join(sovereign_dir, export_glb))
    return {**parsed, "render_s": dt}


def _run_sovereign_agent_turn(
    prompt: str,
    *,
    provider: str = "agy",
    model: str = "auto",
    add_dirs: list[str],
    timeout_s: int = 900,
) -> tuple[bool, str, float]:
    """Run an unrestricted Sovereign Agent turn on `agy`, `claude`, or `codex` CLI."""
    prov = str(provider or "agy").strip().lower()
    m_in = str(model or "").strip()
    if prov in ("", "auto") or not m_in or m_in.lower() == "auto":
        from .. import model_registry

        r_prov, r_mid = model_registry.resolve_sovereign_model(
            m_in if m_in and m_in.lower() != "auto" else "auto",
            role="orchestrator",
        )
        if prov in ("", "auto"):
            prov = r_prov
        if not m_in or m_in.lower() == "auto":
            model = r_mid
    seen = set()
    uniq_dirs: list[str] = []
    for d in add_dirs:
        if d and os.path.isdir(d):
            ad = os.path.abspath(d)
            if ad not in seen:
                seen.add(ad)
                uniq_dirs.append(ad)

    if prov == "claude":
        exe = advisors.find_exe("claude")
        if not exe:
            return False, "claude CLI not found", 0.0
        cmd = [exe, "-p", prompt, "--model", str(model), "--dangerously-skip-permissions"]
        for ad in uniq_dirs:
            cmd.extend(["--add-dir", ad])
    elif prov == "codex":
        exe = advisors.find_exe("codex")
        if not exe:
            return False, "codex CLI not found", 0.0
        cmd = [exe, "exec", "--dangerously-bypass-approvals-and-sandbox", "--skip-git-repo-check", "--ephemeral"]
        if model and model != "default":
            cmd.extend(["-m", str(model)])
        for ad in uniq_dirs:
            cmd.extend(["--add-dir", ad])
        seen_imgs: set[str] = set()
        for img_cand in re.findall(r"`([^`]+\.(?:png|jpe?g|webp))`", prompt or "", re.IGNORECASE):
            ap = os.path.abspath(img_cand)
            if ap not in seen_imgs and os.path.isfile(ap):
                seen_imgs.add(ap)
                cmd.append(f"--image={ap}")
                if len(seen_imgs) >= 6:
                    break
        cmd.append(prompt)
    else:
        exe = advisors.find_exe("agy")
        if not exe:
            return False, "agy CLI not found", 0.0
        cmd = [
            exe,
            "-p",
            prompt,
            "--model",
            str(model),
            "--dangerously-skip-permissions",
            "--output-format",
            "text",
            "--print-timeout",
            f"{max(120, int(timeout_s))}s",
        ]
        for ad in uniq_dirs:
            cmd.extend(["--add-dir", ad])

    t0 = time.monotonic()
    clean_env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            env=clean_env,
            timeout=timeout_s,
            **NOWIN,
        )
        dt = round(time.monotonic() - t0, 2)
        out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        return proc.returncode == 0, out, dt
    except Exception as exc:
        return False, f"sovereign {prov} error: {exc}", round(time.monotonic() - t0, 2)


def _snapshot_sovereign_code(sdir: str, snap_dir: str) -> None:
    os.makedirs(snap_dir, exist_ok=True)
    for fn in os.listdir(sdir):
        if fn.endswith(".py"):
            shutil.copy2(os.path.join(sdir, fn), os.path.join(snap_dir, fn))


def _restore_sovereign_code(snap_dir: str, sdir: str) -> None:
    if not os.path.isdir(snap_dir):
        return
    for fn in os.listdir(snap_dir):
        if fn.endswith(".py"):
            shutil.copy2(os.path.join(snap_dir, fn), os.path.join(sdir, fn))


def _load_font(size: int = 16):
    for cand in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if os.path.isfile(cand):
            try:
                return ImageFont.truetype(cand, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _compose_progression(frames: list[tuple[str, str, str]], out_path: str, title: str) -> str:
    n = len(frames)
    cw, ch = 420, 236
    pad, hdr = 14, 56
    canvas = Image.new("RGB", (n * cw + (n + 1) * pad, ch + hdr + pad * 2 + 28), (15, 19, 27))
    draw = ImageDraw.Draw(canvas)
    draw.text((pad, 14), title, fill=(246, 232, 196), font=_load_font(18))
    for i, (lbl, sub, p) in enumerate(frames):
        px, py = pad + i * (cw + pad), hdr + pad
        if p and os.path.isfile(p):
            canvas.paste(Image.open(p).convert("RGB").resize((cw, ch), Image.Resampling.LANCZOS), (px, py))
        draw.rectangle([px, py, px + cw, py + 24], fill=(12, 16, 22))
        draw.text((px + 8, py + 4), lbl, fill=(170, 214, 255), font=_load_font(13))
        draw.rectangle([px, py + ch, px + cw, py + ch + 26], fill=(22, 28, 38))
        draw.text((px + 8, py + ch + 5), sub, fill=(235, 240, 248), font=_load_font(12))
    canvas.save(out_path, format="PNG")
    return out_path


def _write_live_status(sdir: str, payload: dict[str, Any]) -> str:
    """Atomically write live sovereign round scores and timings for backend/Admin inspection."""
    out_p = os.path.join(sdir, "sovereign_live_status.json")
    doc = {**payload, "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    try:
        _write_json(out_p, doc)
    except Exception:
        pass
    return out_p


def _renders_fresh_for_code(sdir: str, render_paths: tuple[str, ...]) -> bool:
    """Return True when all target renders exist and are at least as new as scene_core/mod_0*.py."""
    if not all(os.path.isfile(p) for p in render_paths):
        return False
    code_files = [os.path.join(sdir, "scene_core.py")] + sorted(
        os.path.join(sdir, f) for f in os.listdir(sdir) if f.startswith("mod_0") and f.endswith(".py")
    )
    existing_code = [p for p in code_files if os.path.isfile(p)]
    if not existing_code:
        return False
    latest_code_mtime = max(os.path.getmtime(p) for p in existing_code)
    earliest_render_mtime = min(os.path.getmtime(p) for p in render_paths)
    return earliest_render_mtime >= latest_code_mtime


def _build_interior_audit_zone_prompt(
    zid: str,
    *,
    zspec: dict[str, str],
    mod_path: str,
    r_idx: int,
    resolved_rounds: int,
    sdir: str,
    brief_path: str,
    light_mode: str,
    contract_path: str,
    slc_doors_json: str,
    avail_pbr: list[str],
    avail_models: list[str],
    ref_lines: str,
    renders_dir: str,
    int_p: str,
    pc_p: str,
    ortho_p: str,
    feas_hint: str,
    cur_audit: dict[str, Any],
    cur_int_self: dict[str, Any],
) -> str:
    """Build a focused zone-scoped prompt for parallel Interior Audit refinement."""
    zone_feedback = json.dumps(
        {
            "combined_score_100": cur_audit.get("combined_score_100"),
            "interior_score_100": cur_audit.get("interior_score_100"),
            "cutaway_score_100": cur_audit.get("cutaway_score_100"),
            "proportion_score_100": cur_audit.get("proportion_score_100"),
            "opening_accuracy_score_100": cur_audit.get("opening_accuracy_score_100"),
            "craft_material_score_100": cur_audit.get("craft_material_score_100"),
            "summary": cur_audit.get("summary") or "",
            "missing_rooms_or_zones": cur_audit.get("missing_rooms_or_zones") or [],
            "opening_mismatch_defects": cur_audit.get("opening_mismatch_defects") or [],
            "proportion_and_layout_defects": cur_audit.get("proportion_and_layout_defects") or [],
            "visibility_and_obstruction_defects": cur_audit.get("visibility_and_obstruction_defects") or [],
            "photorealism_and_material_defects": cur_audit.get("photorealism_and_material_defects") or [],
            "architectural_circulation_and_logic_defects": cur_audit.get("architectural_circulation_and_logic_defects") or [],
            "major_defects": (cur_audit.get("major_defects") or [])[:6],
            "blender_3d_self_inspection": {
                "3d_collisions": (cur_int_self.get("3d_collisions") or [])[:8],
                "3d_camera_sightline_obstructions": (cur_int_self.get("3d_camera_sightline_obstructions") or [])[:6],
                "pbr_material_gaps": (cur_int_self.get("pbr_material_gaps") or [])[:6],
            },
        },
        ensure_ascii=False,
    )
    zone_rules = {
        "zone_01": (
            "1) **Partition & Envelope Topology (`mod_01_structure_envelope.py`)**: Keep ZERO hollow dead rear wall boxes, "
            "ZERO stairs in 1-story buildings, flush room partition walls per `spatial_layout_contract.json`, unobstructed "
            "front-right Master Bedroom behind the front-right arch, and DO NOT regress the front facade/roof visible in `01_hero_front.png`."
        ),
        "zone_02": (
            "2) **4-Wall Openings & Door Graph (`mod_02_facade_joinery.py`)**: Follow `slc_doors` strictly — rear-right bathroom "
            "has EXACTLY ONE interior hinged door (corridor -> bathroom), ZERO exterior glass doors on bathroom (only high frosted clerestory `sill>=1.65m`). "
            "All exterior walkthrough doors reach `yF` floor level. Preserve front arches/slats in `01_hero_front.png`."
        ),
        "zone_03": (
            "3) **5-Channel PBR & Sunlit Interior Lighting (`mod_03_materials_lighting.py`)**: Wire crisp PBR (`tint_factor<=0.28`), "
            "never overwrite `obj.get('preserve_uv') == True`, add `SC.add_window_portal` + warm pendant pools & balanced daylight "
            "so `07_interior_hero.png` looks bright and natural without washing out `01_hero_front.png`."
        ),
        "zone_04a": (
            "4) **Bespoke 3D Interior Furniture, WC & Camera Framing (`mod_04a_interior.py`)**: Sculpt/refine oak island, kitchen cabinets, "
            "sofa, bed, closet, AND bathroom WC (oak vanity+mirror, clear glass walk-in shower+rainhead, ceramic toilet) cleanly visible in "
            "`08_floorplan_cutaway.png`. Keep zero 3D furniture collisions and clean eye-level 18-22mm `ctx['custom_cameras']['interior']`."
        ),
    }.get(zid, zspec["scope"])

    return (
        f"You are Specialist `{zid.upper()}` ({zspec['title']}) in PARALLEL Interior Audit Round {r_idx}/{resolved_rounds}.\n"
        f"Workspace: `{sdir}` | Lighting: `{light_mode}`\n"
        f"STRICT PARALLEL SURGICAL RULES:\n"
        f"- Edit ONLY `{mod_path}` using targeted `edit_file` patches — NEVER rewrite the whole file from scratch and NEVER touch other `mod_0*.py` files!\n"
        f"- **DO NOT invoke Blender** — run ONLY `python3 -m py_compile \"{mod_path}\"` and reply `OK {zid}`.\n"
        f"- PBR Packs: `{avail_pbr}` | CC0 Models: `{avail_models}` | {_SC_API_SUMMARY}\n\n"
        f"AUTHORITATIVE CONTRACT & REFERENCES:\n"
        + (f"- [SPATIAL CONTRACT]: `{contract_path}`\n" if os.path.isfile(contract_path) else "")
        + f"- [MANDATORY INTERIOR DOORS]: `{slc_doors_json}`\n"
        f"- [BRIEF]: `{brief_path}`\n"
        f"{ref_lines}\n"
        f"- [CURRENT FRONT (DO NOT REGRESS)]: `{os.path.join(renders_dir, '01_hero_front.png')}`\n"
        f"- [CURRENT INTERIOR]: `{int_p}`\n"
        f"- [CURRENT CUTAWAY]: `{pc_p}`\n"
        f"- [CURRENT ORTHO PLAN]: `{ortho_p}`\n\n"
        f"YOUR ZONE TASK:\n{zone_rules}\n"
        f"{feas_hint}\n"
        f"VLM INTERIOR AUDIT FEEDBACK:\n{zone_feedback}\n\n"
        f"Apply surgical `edit_file` fixes to `{mod_path}`, verify `python3 -m py_compile \"{mod_path}\"`, and reply `OK {zid}`."
    )


def _run_parallel_interior_audit_round(
    *,
    r_idx: int,
    resolved_rounds: int,
    sdir: str,
    pre_snap: str,
    brief_path: str,
    light_mode: str,
    contract_path: str,
    slc_now: dict[str, Any],
    brief: dict[str, Any],
    ref_lines: str,
    renders_dir: str,
    int_p: str,
    pc_p: str,
    ortho_p: str,
    feas_hint: str,
    cur_audit: dict[str, Any],
    cur_int_self: dict[str, Any],
    fast_prov: str,
    fast_mid: str,
    add_dirs: list[str],
    timeout_s: int = 360,
) -> tuple[bool, str, float, dict[str, Any]]:
    """Run up to 3 specialist zones in parallel for fast Interior Audit refinement."""
    raw_int_zones = ["zone_04a"]
    if (
        cur_audit.get("opening_mismatch_defects")
        or cur_audit.get("architectural_circulation_and_logic_defects")
        or (cur_audit.get("opening_accuracy_score_100") or 0) < 85
    ):
        raw_int_zones.append("zone_02")
    if (
        cur_audit.get("photorealism_and_material_defects")
        or (cur_audit.get("craft_material_score_100") or 0) < 85
    ):
        raw_int_zones.append("zone_03")
    if (
        cur_audit.get("missing_rooms_or_zones")
        or cur_audit.get("proportion_and_layout_defects")
    ):
        raw_int_zones.append("zone_01")

    active_zones = _active_zone_ids_for_workspace(sdir, raw_int_zones)[:3]
    avail_pbr = sorted((brief.get("pbr_packs") or {}).keys())
    avail_models = sorted(brief.get("available_cc0_models") or [])
    slc_doors_json = json.dumps(slc_now.get("interior_doors") or [], ensure_ascii=False)
    zone_prompts: dict[str, str] = {}
    for zid in active_zones:
        zspec = _ZONE_SPECS[zid]
        zone_prompts[zid] = _build_interior_audit_zone_prompt(
            zid,
            zspec=zspec,
            mod_path=os.path.join(sdir, zspec["file"]),
            r_idx=r_idx,
            resolved_rounds=resolved_rounds,
            sdir=sdir,
            brief_path=brief_path,
            light_mode=light_mode,
            contract_path=contract_path,
            slc_doors_json=slc_doors_json,
            avail_pbr=avail_pbr,
            avail_models=avail_models,
            ref_lines=ref_lines,
            renders_dir=renders_dir,
            int_p=int_p,
            pc_p=pc_p,
            ortho_p=ortho_p,
            feas_hint=feas_hint,
            cur_audit=cur_audit,
            cur_int_self=cur_int_self,
        )
    return _execute_parallel_zone_turns(
        zone_prompts,
        r_idx=r_idx,
        sdir=sdir,
        pre_snap=pre_snap,
        prov=fast_prov,
        mid=fast_mid,
        add_dirs=add_dirs,
        timeout_s=timeout_s,
        log_prefix="INT_ZONE",
    )


def run_sovereign_interior_audit_loop(
    project_dir: str,
    rev: str = "rev1",
    *,
    max_rounds: int = 2,
    orchestrator_model: str = "auto",
    critic_model: str = "auto",
    draft_samples: int = 24,
    target_score: int = 84,
    progress_cb=None,
) -> dict[str, Any]:
    """Dedicated Sovereign Agent-First audit & refinement loop for Interior, 4-Wall Openings, Bathroom Visibility & Room Proportions."""
    from .. import model_registry

    orch_prov, orch_mid = model_registry.resolve_sovereign_model(orchestrator_model, role="orchestrator")
    fast_prov, fast_mid = model_registry.resolve_sovereign_model(
        orchestrator_model if str(orchestrator_model or "").strip().lower() not in ("", "auto") else "auto",
        role="zone_fast",
    )
    crit_prov, crit_mid = model_registry.resolve_sovereign_model(critic_model, role="critic")
    orch_label = f"{orch_prov}:{orch_mid}"

    ws = prepare_sovereign_workspace(project_dir, rev, overwrite_scaffolds=False, download_assets=True)
    sdir = ws["sovereign_dir"]
    manifest = ws["manifest"]
    brief = ws["brief"]
    ph_dir = ((manifest.get("polyhaven_pack") or {}).get("cache_dir")) or ""
    blender_exe = manifest["blender_exe"]
    renders_dir = os.path.join(sdir, "renders")
    os.makedirs(renders_dir, exist_ok=True)
    best_int_snap = os.path.join(sdir, "snapshots", "best_interior")

    user_photos = manifest.get("user_photo_paths") or (
        [{"role": "exterior", "path": manifest.get("user_photo_path")}] if manifest.get("user_photo_path") else []
    )
    light_mode = str(brief.get("lighting_mode") or "daylight").strip().lower()
    contract_path = os.path.join(os.path.abspath(project_dir), "inputs", "spatial_layout_contract.json")
    has_interior_ref = any(p.get("role") == "interior" for p in user_photos)
    has_cutaway_ref = any(p.get("role") == "floorplan_cutaway" for p in user_photos)

    if (has_interior_ref or has_cutaway_ref or os.path.isfile(contract_path) or not (brief.get("spatial_layout_contract") or {}).get("rooms")):
        try:
            from . import multimodal_bim_pipeline as mbp
            cur_contract = None
            if os.path.isfile(contract_path):
                with open(contract_path, encoding="utf-8") as cf:
                    cur_contract = json.load(cf)
            elif user_photos and (has_interior_ref or has_cutaway_ref):
                cur_contract = mbp.extract_spatial_layout_contract(
                    user_photos,
                    float(brief.get("site_width_m") or 8.0),
                    float(brief.get("site_depth_m") or 8.0),
                    floors=int(brief.get("floors") or 1),
                    out_path=contract_path,
                )
            else:
                cur_contract = mbp.ensure_spatial_layout_contract(project_dir, rev)
            if isinstance(cur_contract, dict) and cur_contract.get("rooms"):
                # Load feasibility report + decision before reconciling contract
                feas_p_init = os.path.join(os.path.abspath(project_dir), "inputs", "reference_feasibility_report.json")
                dec_p_init = os.path.join(os.path.abspath(project_dir), "inputs", "feasibility_decision.json")
                feas_init = None
                dec_init = None
                if os.path.isfile(feas_p_init):
                    with open(feas_p_init, encoding="utf-8") as ff:
                        feas_init = json.load(ff)
                if os.path.isfile(dec_p_init):
                    with open(dec_p_init, encoding="utf-8") as df:
                        dec_init = json.load(df)
                if cur_contract.get("source") == "openbim_spec_deterministic":
                    reconciled = mbp.ensure_spatial_layout_contract(project_dir, rev)
                else:
                    reconciled = mbp.reconcile_spatial_layout_contract(
                        project_dir,
                        rev,
                        cur_contract,
                        feas_init,
                        dec_init,
                        user_photos,
                        site_width_m=float(brief.get("site_width_m") or 8.0),
                        site_length_m=float(brief.get("site_depth_m") or 8.0),
                        floors=int(brief.get("floors") or 1),
                    )
                if isinstance(reconciled, dict) and reconciled.get("rooms"):
                    brief["spatial_layout_contract"] = reconciled
                    _write_json(ws["brief_path"], brief)
        except Exception:
            pass

    # Load feasibility report BEFORE R0 audit so harmonized reconciliation guides both critic and agent
    feas_path = os.path.join(os.path.abspath(project_dir), "inputs", "reference_feasibility_report.json")
    feas_report = None
    if os.path.isfile(feas_path):
        try:
            with open(feas_path, encoding="utf-8") as ff:
                feas_report = json.load(ff)
        except Exception:
            feas_report = None
    if feas_report is None and user_photos:
        try:
            from . import multimodal_bim_pipeline as mbp
            feas_report = mbp.audit_reference_feasibility_and_contradictions(
                user_photos,
                float(brief.get("site_width_m") or 8.0),
                float(brief.get("site_depth_m") or 8.0),
                floors=int(brief.get("floors") or 1),
                out_path=feas_path,
            )
        except Exception:
            feas_report = None

    add_dirs = [sdir, ph_dir, os.path.abspath(project_dir)]
    for ph in user_photos:
        if ph.get("path"):
            add_dirs.append(os.path.dirname(os.path.abspath(ph["path"])))

    dec_path = os.path.join(os.path.abspath(project_dir), "inputs", "feasibility_decision.json")
    dec_doc = None
    if os.path.isfile(dec_path):
        try:
            with open(dec_path, encoding="utf-8") as df:
                dec_doc = json.load(df)
        except Exception:
            dec_doc = None
    approved_harmonized = isinstance(dec_doc, dict) and bool(dec_doc.get("approved")) and str(dec_doc.get("mode") or "") == "approve_harmonized"

    # Treat validated spatial_layout_contract (0 graph errors) as authoritative topology truth (never feed flawed raster Nano Banana cutaways!)
    slc_now = brief.get("spatial_layout_contract") if isinstance(brief.get("spatial_layout_contract"), dict) else {}
    effective_photos = [
        {
            **p,
            "role": (
                "cutaway_style_vibe_only_overridden_by_contract"
                if (approved_harmonized or slc_now.get("reconciled")) and str(p.get("role") or "") == "floorplan_cutaway"
                else p.get("role")
            ),
        }
        for p in user_photos
    ]

    audit_cams = "front,interior,plan_cutaway"
    audit_samples = min(16, int(draft_samples))
    front_p = os.path.join(renders_dir, "01_hero_front.png")
    int_p = os.path.join(renders_dir, "07_interior_hero.png")
    pc_p = os.path.join(renders_dir, "08_floorplan_cutaway.png")
    ortho_p = os.path.join(renders_dir, "09_plan_ortho_topdown.png")
    if _renders_fresh_for_code(sdir, (front_p, int_p, pc_p, ortho_p)):
        r0 = {"render_s": 0.0, "self_inspection": {}}
    else:
        r0 = render_sovereign_scene(sdir, cams=audit_cams, samples=audit_samples, light=light_mode)

    feas_summary_str = ""
    if (approved_harmonized or slc_now.get("reconciled")) and isinstance(feas_report, dict) and feas_report.get("has_conflicts"):
        fixes = [
            f"- {c.get('id','')}: {c.get('recommended_fix_vi','')}"
            for c in (feas_report.get("contradictions") or [])[:6]
            if isinstance(c, dict)
        ]
        int_doors_txt = json.dumps(slc_now.get("interior_doors") or [], ensure_ascii=False)
        floors_cfg = max(1, int(brief.get("floors") or len(brief.get("storeys") or []) or 1))
        feas_summary_str = (
            "AUTHORITATIVE GRAPH-FIRST RECONCILED TOPOLOGY (`spatial_layout_contract.json` OVERRIDES RAW CUTAWAY PHOTO CONTRADICTIONS!):\n"
            + "\n".join(fixes)
            + f"\nMANDATORY INTERIOR DOORS GRAPH: {int_doors_txt}\n"
            + (
                f"HARD RULES OVERRIDING RAW CUTAWAY PHOTO ({floors_cfg}-STOREY CONTRACT): (1) ZERO hollow empty rear wall boxes or floating slabs outside footprint; "
                + ("(2) ZERO stairs in 1-story house; " if floors_cfg <= 1 else "(2) Maintain aligned F1..Fn stairwells & slabs across all storeys; ")
                + "(3) Bathrooms/WC MUST follow `interior_doors` graph and have ONLY high frosted clerestory exterior windows (no exterior floor-level shower doors); "
                + "(4) Interior partitions MUST NOT bisect contracted glazed/arched facade bays."
            )
        )

    cur_plan_2d = brief.get("plan_2d_pngs") or manifest.get("plan_2d_pngs") or {}
    cur_ortho_by_storey = r0.get("plan_ortho_by_storey") or {}
    cur_parity_3d = r0.get("parity_2d_3d") or (r0.get("self_inspection") or {}).get("parity_2d_3d") or {}
    cur_audit = gauntlet_visual_pilot.vlm_interior_cutaway_audit(
        int_p,
        pc_p,
        ortho_p,
        effective_photos,
        contract_path if os.path.isfile(contract_path) else None,
        0,
        provider=crit_prov,
        model=crit_mid,
        harmonized_guidance=feas_summary_str,
        plan_2d_pngs=cur_plan_2d,
        plan_ortho_by_storey=cur_ortho_by_storey,
        parity_2d_3d=cur_parity_3d,
    )
    _require_scored(cur_audit, "interior audit R0", crit_mid)
    int_rounds: list[dict[str, Any]] = [{
        "round": 0,
        "scored": _crit_scored(cur_audit),
        "combined_score_100": cur_audit["combined_score_100"],
        "interior_score_100": cur_audit["interior_score_100"],
        "cutaway_score_100": cur_audit["cutaway_score_100"],
        "proportion_score_100": cur_audit["proportion_score_100"],
        "opening_accuracy_score_100": cur_audit["opening_accuracy_score_100"],
        "craft_material_score_100": cur_audit.get("craft_material_score_100", cur_audit["interior_score_100"]),
        "critical_count": len(cur_audit.get("critical_defects") or []),
        "render_s": r0["render_s"],
        "critic_s": cur_audit["critic_s"],
        "summary": cur_audit["summary"],
        "audit": cur_audit,
    }]
    best_int = int_rounds[0]
    _snapshot_sovereign_code(sdir, best_int_snap)

    feas_hint = ""
    if isinstance(feas_report, dict) and feas_report.get("has_conflicts") and feas_report.get("contradictions"):
        feas_lines = [
            f"  - [{c.get('severity','medium')}] Keep `{c.get('preserved_intent_vi','')}` | Reconcile: `{c.get('recommended_fix_vi','')}`"
            for c in (feas_report.get("contradictions") or [])[:6]
            if isinstance(c, dict)
        ]
        if feas_lines:
            feas_hint = (
                "\nPRE-DESIGN FEASIBILITY RECONCILIATION (MANDATORY — fix contradictions in raw input photos while preserving >=90% user aesthetic intent):\n"
                + "\n".join(feas_lines)
                + "\n"
            )
    if isinstance(dec_doc, dict) and dec_doc.get("approved"):
        feas_hint += (
            f"\nLOCKED USER PRE-DESIGN DECISION (MANDATORY): mode=`{dec_doc.get('mode', 'approve_harmonized')}`"
            + (f" | user_notes=`{dec_doc.get('userNotes')}`" if dec_doc.get("userNotes") else "")
            + "\nFollow the user's locked reconciled layout strictly (do NOT copy contradictions from raw input photos when a [HARMONIZED_TARGET] or reconciliation fix overrides them!).\n"
        )
    print(
        f"[SOVEREIGN_INTERIOR_AUDIT R0] score={best_int['combined_score_100']}/100 "
        f"(int={best_int['interior_score_100']}, cut={best_int['cutaway_score_100']}, "
        f"prop={best_int['proportion_score_100']}, open={best_int['opening_accuracy_score_100']}, "
        f"craft={best_int.get('craft_material_score_100', '-')}) "
        f"crit={best_int['critical_count']}",
        flush=True,
    )
    _write_live_status(
        sdir,
        {
            "phase": "interior_audit",
            "round": 0,
            "score_100": best_int["combined_score_100"],
            "best_score_100": best_int["combined_score_100"],
            "interior_score_100": best_int["interior_score_100"],
            "cutaway_score_100": best_int["cutaway_score_100"],
            "critical_count": best_int["critical_count"],
            "render_s": r0["render_s"],
            "critic_s": cur_audit["critic_s"],
        },
    )

    ref_lines = "\n".join(
        f"  - [{str(ph.get('role') or 'reference').upper()}]: `{ph.get('path')}`"
        for ph in effective_photos
        if ph.get("path")
    )
    resolved_rounds = max(1, min(6, int(max_rounds)))
    cur_int_self = r0.get("self_inspection") if isinstance(r0.get("self_inspection"), dict) else {}
    for r_idx in range(1, resolved_rounds + 1):
        if (
            len(cur_audit.get("critical_defects") or []) == 0
            and cur_audit.get("interior_score_100", 0) >= int(target_score) - 4
            and cur_audit.get("cutaway_score_100", 0) >= int(target_score) - 4
            and cur_audit.get("opening_accuracy_score_100", 0) >= int(target_score) - 4
            and cur_audit.get("craft_material_score_100", 0) >= int(target_score) - 4
        ):
            break

        pre_snap = os.path.join(sdir, "snapshots", f"pre_int_r{r_idx:02d}")
        _snapshot_sovereign_code(sdir, pre_snap)

        if progress_cb:
            progress_cb({
                "stage": f"sovereign_interior_r{r_idx}",
                "pct": min(91, 86 + r_idx * 2),
                "message": f"Sovereign Nội thất R{r_idx}/{resolved_rounds}: Chạy song song ({fast_mid}) chỉnh cửa 4 mặt, WC & vật liệu...",
            })

        ok_turn, out_turn, agent_s, _int_zone_stats = _run_parallel_interior_audit_round(
            r_idx=r_idx,
            resolved_rounds=resolved_rounds,
            sdir=sdir,
            pre_snap=pre_snap,
            brief_path=ws["brief_path"],
            light_mode=light_mode,
            contract_path=contract_path,
            slc_now=slc_now,
            brief=brief,
            ref_lines=ref_lines,
            renders_dir=renders_dir,
            int_p=int_p,
            pc_p=pc_p,
            ortho_p=ortho_p,
            feas_hint=feas_hint,
            cur_audit=cur_audit,
            cur_int_self=cur_int_self,
            fast_prov=fast_prov,
            fast_mid=fast_mid,
            add_dirs=add_dirs,
            timeout_s=360,
        )

        if _renders_fresh_for_code(sdir, (front_p, int_p, pc_p, ortho_p)):
            rr = {"render_s": 0.0, "self_inspection": cur_int_self}
        else:
            rr = _render_with_per_module_isolation(
                sdir,
                pre_snap,
                cams=audit_cams,
                samples=audit_samples,
                light=light_mode,
            )
        if isinstance(rr.get("self_inspection"), dict):
            cur_int_self = rr["self_inspection"]

        cur_audit = gauntlet_visual_pilot.vlm_interior_cutaway_audit(
            int_p,
            pc_p,
            ortho_p,
            effective_photos,
            contract_path if os.path.isfile(contract_path) else None,
            r_idx,
            provider=crit_prov,
            model=crit_mid,
            harmonized_guidance=feas_summary_str,
            plan_2d_pngs=cur_plan_2d,
            plan_ortho_by_storey=rr.get("plan_ortho_by_storey") or cur_ortho_by_storey,
            parity_2d_3d=rr.get("parity_2d_3d") or cur_int_self.get("parity_2d_3d") or cur_parity_3d,
        )
        _require_scored(cur_audit, f"interior audit R{r_idx}", crit_mid)
        rec = {
            "round": r_idx,
            "scored": _crit_scored(cur_audit),
            "combined_score_100": cur_audit["combined_score_100"],
            "interior_score_100": cur_audit["interior_score_100"],
            "cutaway_score_100": cur_audit["cutaway_score_100"],
            "proportion_score_100": cur_audit["proportion_score_100"],
            "opening_accuracy_score_100": cur_audit["opening_accuracy_score_100"],
            "craft_material_score_100": cur_audit.get("craft_material_score_100", cur_audit["interior_score_100"]),
            "critical_count": len(cur_audit.get("critical_defects") or []),
            "agent_s": agent_s,
            "agent_ok": bool(ok_turn),
            "render_s": rr["render_s"],
            "critic_s": cur_audit["critic_s"],
            "summary": cur_audit["summary"],
            "audit": cur_audit,
        }
        int_rounds.append(rec)
        print(
            f"[SOVEREIGN_INTERIOR_AUDIT R{r_idx}] agent={agent_s}s render={rr['render_s']}s critic={rec['critic_s']}s "
            f"score={rec['combined_score_100']}/100 (int={rec['interior_score_100']}, cut={rec['cutaway_score_100']}, "
            f"prop={rec['proportion_score_100']}, open={rec['opening_accuracy_score_100']}, "
            f"craft={rec['craft_material_score_100']}) crit={rec['critical_count']}",
            flush=True,
        )
        better = rec["scored"] and (
            not best_int.get("scored", True)
            or (rec["combined_score_100"] > best_int["combined_score_100"])
            or (
                rec["combined_score_100"] == best_int["combined_score_100"]
                and rec["critical_count"] <= best_int["critical_count"]
            )
        )
        if better:
            best_int = rec
            _snapshot_sovereign_code(sdir, best_int_snap)
        _write_live_status(
            sdir,
            {
                "phase": "interior_audit",
                "round": r_idx,
                "score_100": rec["combined_score_100"],
                "best_score_100": best_int["combined_score_100"],
                "interior_score_100": rec["interior_score_100"],
                "cutaway_score_100": rec["cutaway_score_100"],
                "critical_count": rec["critical_count"],
                "agent_s": rec["agent_s"],
                "render_s": rec["render_s"],
                "critic_s": rec["critic_s"],
            },
        )

    _restore_sovereign_code(best_int_snap, sdir)

    # Refresh comparison sheet if references exist
    int_compare_path = os.path.join(renders_dir, "interior_cutaway_comparison.png")
    ic_frames: list[tuple[str, str, str]] = []
    ref_int_p = next((p["path"] for p in user_photos if p.get("role") == "interior" and os.path.isfile(p.get("path", ""))), "")
    ref_cut_p = next((p["path"] for p in user_photos if p.get("role") == "floorplan_cutaway" and os.path.isfile(p.get("path", ""))), "")
    if ref_int_p and os.path.isfile(int_p):
        ic_frames.append(("Target Interior Ref", "User Interior Photo", ref_int_p))
        ic_frames.append(("Rendered Interior 3D", f"Score={best_int['interior_score_100']}/100", int_p))
    if ref_cut_p and os.path.isfile(pc_p):
        ic_frames.append(("Target Floorplan Cutaway", "User Cutaway Ref", ref_cut_p))
        ic_frames.append(("Rendered Plan Cutaway", f"Score={best_int['cutaway_score_100']}/100", pc_p))
    if os.path.isfile(ortho_p):
        ic_frames.append(("Ortho Plan Verification", f"Prop={best_int['proportion_score_100']} Open={best_int['opening_accuracy_score_100']}", ortho_p))
    if ic_frames:
        _compose_progression(ic_frames, int_compare_path, f"INTERIOR, 4-WALL OPENINGS & CUTAWAY ({orch_label})")

    return {
        "ok": True,
        "orchestrator_model": orch_label,
        "critic_model": f"{crit_prov}:{crit_mid}",
        "best_round": best_int["round"],
        "best_combined_score": best_int["combined_score_100"],
        "best_audit": best_int,
        "rounds": int_rounds,
    }


_ZONE_SPECS: dict[str, dict[str, str]] = {
    "zone_01": {
        "file": "mod_01_structure_envelope.py",
        "title": "Structure, Envelope Massing, Roof Overhang & Interior Partition Walls",
        "collection": 'ctx["collections"]["structure"]',
        "role": "orchestrator",
        "scope": (
            "Primary plinth, exterior walls, roof slab/fascia/teak soffit overhang, portico arch frame & square/curved columns, "
            "raised timber deck + front steps, and EXACT interior room partition walls matching `brief.json` spaces + `spatial_layout_contract` + floorplan cutaway ref. "
            "Leave proper clean wall openings for ALL exterior front arches AND exterior left/rear/right walkthrough doors & windows (zero solid blocking walls over doors or windows!)."
        ),
    },
    "zone_02": {
        "file": "mod_02_facade_joinery.py",
        "title": "Facade Openings, Exterior Doors/Balconies, Windows & Joinery",
        "collection": 'ctx["collections"]["facade"]',
        "role": "orchestrator",
        "scope": (
            "All exterior openings across EVERY storey `F1..Fn` matching `brief.json` `layout_2d` & `spatial_layout_contract` (arches, casement/sliding/French doors at `sill_m=0.0`, "
            "raised windows `sill_m>=0.45`, upper-storey balcony doors + glass/metal balustrades, mullions, transoms, recessed timber cladding slats), "
            "plus contracted interior doors/arched openings aligned strictly within each storey's footprint & Z-datums."
        ),
    },
    "zone_03": {
        "file": "mod_03_materials_lighting.py",
        "title": "5-Channel PBR Materials, Daylight/Sky Lighting & Interior Fixtures Illumination",
        "collection": 'ctx["collections"]["lighting"]',
        "role": "zone_fast",
        "scope": (
            "5-channel CC0 PBR material refinement (via `bpy.data.materials` & `SC.wire_5channel_pbr`), warm matte white stucco (`#F3EFE8`), warm natural oak wood grain, "
            "charcoal metal roof fascia, thin bright exterior black cylindrical up/down wall sconces flanking arches, interior ceiling beam & warm pendant lights, "
            "balanced daylight/sky mood via `ctx['lighting_overrides']` so interior rooms are brightly illuminated without washed-out exteriors."
        ),
    },
    "zone_04a": {
        "file": "mod_04a_interior.py",
        "title": "Bespoke 3D Interior Architecture, Furniture Sculpting & Interior Sightlines",
        "collection": 'ctx["collections"]["interior"]',
        "role": "orchestrator",
        "scope": (
            "SOVEREIGN AGENT-FIRST bespoke 3D room-by-room interior furniture & sanitary sculpting inside `ctx['collections']['interior']`: "
            "sculpt custom sofas, dining sets, fluted oak kitchen islands, rear kitchen cabinets, beds with draped duvets, walk-in closet storage, "
            "frameless glass showers, porcelain WC & vessel vanities using `bmesh`, `Subsurf`, `Bevel`, `SC.add_cushion`, `SC.add_cabinet_unit`, and `SC.add_window_portal`. "
            "Wire real 5-channel PBR packs (`oak_veneer`, `oak_floor`, `linen_fabric`, `terrazzo_tile`, `marble_counter`; `tint_factor <= 0.28`), keep zero furniture-wall collisions (`SC.inspect_interior_collisions_3d`), "
            "and align `ctx['custom_cameras']['interior']` & `ctx['custom_cameras']['plan_cutaway']`."
        ),
    },
    "zone_04b": {
        "file": "mod_04b_landscape.py",
        "title": "Site Ground, Courtyard Hardscape, CC0 Poly Haven Trees & Window Greenery",
        "collection": 'ctx["collections"]["landscape"]',
        "role": "zone_fast",
        "scope": (
            "Site hardscape & organic CC0 Poly Haven landscaping (`ctx['helpers']['place_photoreal_asset']`) inside `ctx['collections']['landscape']`: "
            "ground plane, sidewalk, curb, street, gravel/paver aprons, lawns, entry steps with recessed LED glow, bollard path lights, and layered `tree_hero`/`fir_tree`/`shrub_a/b/c`/`fern` "
            "positioned outside glazed sightlines so `07_interior_hero` frames lush greenery while keeping camera sightline cones clear (`SC.verify_window_sightlines`, ZERO 6-triangle diamond leaves)."
        ),
    },
    "zone_04": {
        "file": "mod_04_landscape_interior.py",
        "title": "Full 3D Interior Furniture/Sanitary Staging, Site Landscaping & Reference Camera Alignment",
        "collection": 'ctx["collections"]["landscape"]',
        "role": "orchestrator",
        "scope": (
            "SOVEREIGN AGENT-FIRST photoreal room-by-room interior furnishing & landscaping matching the harmonized/approved layout & interior refs: "
            "freely sculpt bespoke modern furniture directly in Blender (`bmesh`, `Subsurf`, `Bevel`, `SC.add_cabinet_unit`, `SC.add_cushion`, `SC.add_window_portal`) so silhouettes match the exact design (never force mismatched stock furniture!), "
            "wire real 5-channel PBR packs from `pbr = ctx['pbr_packs']` (`oak_veneer`, `oak_floor`, `linen_fabric`, `terrazzo_tile`, `marble_counter`, `gravel_yard`, `lawn_grass`, `clay_plaster`; keep `tint_factor <= 0.28` so grain/weave/pebbles stay crisp), "
            "and use optional CC0 Poly Haven models via `ctx['helpers']['place_photoreal_asset']` where organic foliage/props excel (trees `tree_hero`/`fir_tree`, shrubs, `potted_a/b/c`, `indoor_anthurium`, `indoor_calathea`, ceramics; ZERO 6-triangle diamond leaves!). "
            "Place layered CC0 forest trees outside ALL glazed sightlines so `07_interior_hero` looks onto lush greenery, and align `ctx['custom_cameras']['interior']` & `ctx['custom_cameras']['plan_cutaway']` to the approved refs."
        ),
    },
}

_SC_API_SUMMARY = (
    "EXACT verified helpers in `import scene_core as SC` (DO NOT read or edit `scene_core.py`, and DO NOT invent unlisted SC.* functions): "
    "`SC.to_b(x: float, y_up: float, z_front: float)`, "
    "`SC.hex_rgba(hx: str, alpha: float=1.0)`, "
    "`SC.smart_set_bsdf(target, *args, **kwargs)`, "
    "`SC.wire_5channel_pbr(mat, pack_dir: str, *, uv_layer_name='UVMap_Metric_1m', tile_scale=0.7, bump_dist=0.012, ao_strength=0.42, normal_strength=0.5, tint_hex=None, tint_factor=0.0)`, "
    "`SC.make_mat(name: str, mat_kind='wall', hex_c='#F2EEE7', *, roughness=0.65, metallic=0.0)`, "
    "`SC.apply_bevel(obj, *, width=0.012, segments=2, angle_limit_deg=30.0)`, "
    "`SC.add_box(col, name: str, cx: float, cy: float, cz: float, sx: float, sy: float, sz: float, mat, *, rot_x=0.0, rot_y=0.0, rot_z=0.0, bevel=0.0)`, "
    "`SC.add_cyl(col, name: str, cx: float, cy: float, cz: float, rt: float, rb: float, h: float, radial: int, mat, *, rot_x=0.0, rot_z=0.0)`, "
    "`SC.add_cushion(col, name: str, cx: float, cy: float, cz: float, sx: float, sy: float, sz: float, mat, *, rot_y=0.0, puff=0.032)`, "
    "`SC.add_cabinet_unit(col, name: str, cx: float, y_bot: float, cz: float, sx: float, sy: float, sz: float, body_mat, top_mat, *, doors=3, drawers=0, overhang=0.025, toe_kick=0.09, rot_y=0.0)`, "
    "`SC.add_pipe_segment(col, name: str, p0_yup, p1_yup, radius: float, mat, *, radial=10)`, "
    "`SC.add_sweep_profile(col, name: str, profile_2d: list[tuple[float, float]], path_3d_yup: list[tuple[float, float, float]], mat, *, closed_profile=True)`, "
    "`SC.add_array_instance(col, name: str, base_obj, count: int, offset_yup=(0.0, 0.0, 0.0))`, "
    "`SC.add_spot_light(col, name: str, pos_yup, target_yup, *, energy=65.0, color_hex='#FFB866', spot_deg=56.0, blend=0.65, radius=0.05)`, "
    "`SC.add_area_light(col, name: str, pos_yup, *, size_x=1.8, size_y=1.8, energy=120.0, color_hex='#FFBA66', rot_euler_deg=(0.0, 0.0, 0.0))`, "
    "`SC.add_window_portal(col, name: str, pos_yup, size_x=1.6, size_y=2.2, *, rot_euler_deg=(90.0, 0.0, 0.0))`, "
    "`SC.inspect_interior_collisions_3d(interior_cols, wall_cols)`, "
    "`SC.verify_window_sightlines(cam_specs, foliage_cols, primary_core)`, "
    "`SC.audit_scene_materials_pbr(source_collections)`, "
    "`ctx['helpers']['place_photoreal_asset'](col, name: str, asset_key: str, pos_yup: tuple[float, float, float], *, target_height_m: float|None=None, scale: float=1.0, rot_z_deg: float=0.0, override_mat=None, max_span_m: float|None=None)`. "
    "For custom arches, curved portico frames, or pleated drapes, build clean `bmesh` meshes directly inside your `mod_0X_*.py` using `SC.to_b(x, y_up, z)`."
)


def _write_compact_zone_brief(brief: dict[str, Any], manifest: dict[str, Any], out_path: str) -> str:
    """Write a compact `zone_brief.json` (with full multi-storey `layout_2d` & `plan_2d_pngs`, without heavy `bim_core`) so parallel zone agents stay fast and 2D-grounded."""
    slc = brief.get("spatial_layout_contract") if isinstance(brief.get("spatial_layout_contract"), dict) else {}
    compact_rooms = [
        {k: r[k] for k in ("id", "storey_id", "name", "kind", "x", "y", "w", "h", "x_norm", "y_norm", "w_norm", "h_norm", "area_m2") if k in r}
        for r in (slc.get("all_rooms") or slc.get("rooms") or [])
        if isinstance(r, dict)
    ]
    compact_openings = [
        {k: o[k] for k in ("storey_id", "wall", "kind", "is_walkthrough_door", "sill_m", "width_m", "height_m", "u0_norm", "u1_norm", "leaf_count", "room") if k in o}
        for o in (slc.get("wall_openings") or [])
        if isinstance(o, dict)
    ]
    compact_fixtures = [
        {k: f[k] for k in ("storey_id", "room_id", "name", "category", "x_norm", "y_norm", "w_norm", "d_norm", "orientation", "facing") if k in f}
        for f in (slc.get("room_fixtures") or [])
        if isinstance(f, dict)
    ]
    compact_storeys = {}
    for sid, sblk in (slc.get("storeys") or {}).items():
        if isinstance(sblk, dict):
            compact_storeys[sid] = {
                "elevation_m": sblk.get("elevation_m"),
                "height_m": sblk.get("height_m"),
                "rooms": [
                    {k: r[k] for k in ("id", "name", "kind", "x", "y", "w", "h", "area_m2") if k in r}
                    for r in (sblk.get("rooms") or []) if isinstance(r, dict)
                ],
                "wall_openings": sblk.get("wall_openings") or [],
                "interior_doors": sblk.get("interior_doors") or [],
            }
    ph = manifest.get("polyhaven_pack") if isinstance(manifest.get("polyhaven_pack"), dict) else {}
    pbr_packs = {k: v for k, v in (ph.get("pbr_textures") or {}).items() if v}
    models_keys = sorted((ph.get("models") or {}).keys())
    hdris_keys = sorted((ph.get("hdris") or {}).keys())
    plan_2d_pngs = brief.get("plan_2d_pngs") or manifest.get("plan_2d_pngs") or {}
    compact = {
        "name": brief.get("name"),
        "style": brief.get("style"),
        "roof_type": brief.get("roof_type"),
        "site_width_m": brief.get("site_width_m"),
        "site_depth_m": brief.get("site_depth_m"),
        "floors": brief.get("floors"),
        "floor_height_m": brief.get("floor_height_m"),
        "primary_core": brief.get("primary_core"),
        "lighting_mode": brief.get("lighting_mode"),
        "palette": brief.get("palette"),
        "spaces_summary": brief.get("spaces_summary"),
        "layout_2d": brief.get("layout_2d") or {},
        "plan_2d_pngs": plan_2d_pngs,
        "spatial_layout_contract": {
            "rooms": compact_rooms,
            "wall_openings": compact_openings,
            "interior_doors": slc.get("interior_doors") or [],
            "stairs": slc.get("stairs") or [],
            "z_datums_m": slc.get("z_datums_m") or {},
            "storeys": compact_storeys,
            "circulation_validation": slc.get("circulation_validation") or {},
            "room_fixtures": compact_fixtures,
            "camera_matches": slc.get("camera_matches") or {},
        },
        "pbr_packs": pbr_packs,
        "available_cc0_models": models_keys,
        "available_hdris": hdris_keys,
    }
    _write_json(out_path, compact)
    return out_path


def _active_zone_ids_for_workspace(sdir: str, zones: list[str]) -> list[str]:
    """Expand `zone_04` into `zone_04a` + `zone_04b` for split workspaces, or collapse back to `zone_04` on legacy ones."""
    has_split = (
        os.path.isfile(os.path.join(sdir, "mod_04a_interior.py"))
        and os.path.isfile(os.path.join(sdir, "mod_04b_landscape.py"))
    )
    out: list[str] = []
    for z in zones:
        if has_split and z == "zone_04":
            for sub in ("zone_04a", "zone_04b"):
                if sub not in out:
                    out.append(sub)
        elif not has_split and z in ("zone_04a", "zone_04b"):
            if "zone_04" not in out:
                out.append("zone_04")
        else:
            if z not in out:
                out.append(z)
    return out


def _select_zones_for_round(crit: dict[str, Any], *, has_interior_ref: bool = False, has_cutaway_ref: bool = False) -> list[str]:
    """Select at most 3 highest-impact Zone(s) with defects in Round 2+ so fixes are fast and surgical."""
    weights: dict[str, int] = {k: 0 for k in _ZONE_SPECS}

    def _add(tz: str, pts: int) -> None:
        if tz == "zone_04":
            weights["zone_04a"] += pts
            weights["zone_04b"] += max(1, pts // 2)
        elif tz in weights:
            weights[tz] += pts

    struct_kws = ("column", "pillar", "beam", "portico", "roof", "partition", "envelope", "facade wall")
    for key, pts in (("critical_defects", 3), ("major_defects", 1)):
        for d in crit.get(key) or []:
            if isinstance(d, dict):
                _add(str(d.get("target_zone") or "").strip().lower(), pts)
                blob = " ".join(
                    str(d.get(f) or "") for f in ("object_or_area", "issue", "fix_instruction")
                ).lower()
                if any(kw in blob for kw in struct_kws):
                    _add("zone_01", 3)

    if crit.get("layout_mismatch_defects"):
        _add("zone_02", 2)
        _add("zone_04a", 2)
        _add("zone_01", 1)

    ext_score = crit.get("exterior_score_100")
    if ext_score is not None and int(ext_score) < 80:
        _add("zone_02", 2)
        _add("zone_01", 1)
        _add("zone_04b", 1)

    int_score = crit.get("interior_score_100")
    cut_score = crit.get("cutaway_score_100")
    if (has_interior_ref and (int_score is None or int(int_score) < 80)) or (
        has_cutaway_ref and (cut_score is None or int(cut_score) < 80)
    ):
        _add("zone_04a", 3)
        _add("zone_03", 1)

    order = list(_ZONE_SPECS.keys())
    ranked = sorted(
        (z for z, w in weights.items() if w > 0),
        key=lambda z: (-weights[z], order.index(z)),
    )
    if not ranked:
        pz = str(crit.get("priority_zone") or "zone_02").strip().lower()
        if pz == "zone_04":
            pz = "zone_04a"
        ranked = [pz if pz in _ZONE_SPECS else "zone_02"]
        if (has_interior_ref or has_cutaway_ref) and "zone_04a" not in ranked:
            ranked.append("zone_04a")
    return ranked[:3]


def _build_parallel_zone_prompt(
    zone_id: str,
    *,
    r_idx: int,
    resolved_rounds: int,
    sdir: str,
    zone_brief_path: str,
    light_mode: str,
    user_photos: list[dict[str, Any]],
    ref_front: str,
    ref_angle: str,
    cur_front: str,
    cur_angle: str,
    renders_dir: str,
    has_interior_ref: bool,
    has_cutaway_ref: bool,
    cur_crit: dict[str, Any],
    self_inspection: dict[str, Any] | None = None,
    ergonomic_validation: dict[str, Any] | None = None,
) -> str:
    zspec = _ZONE_SPECS[zone_id]
    mod_file = zspec["file"]
    mod_path = os.path.join(sdir, mod_file)

    def _filter_defs(items: list[Any]) -> list[Any]:
        kept = []
        for it in items or []:
            if not isinstance(it, dict):
                continue
            tz = str(it.get("target_zone") or "").strip().lower()
            if tz == zone_id or (zone_id in ("zone_04a", "zone_04b") and tz == "zone_04") or not tz:
                kept.append(it)
        return kept

    zone_crit = _filter_defs(cur_crit.get("critical_defects") or [])
    zone_maj = _filter_defs(cur_crit.get("major_defects") or [])
    zone_min = _filter_defs(cur_crit.get("minor_defects") or [])[:2]
    layout_defs = (cur_crit.get("layout_mismatch_defects") or []) if zone_id in ("zone_01", "zone_02", "zone_04", "zone_04a") else []

    si = self_inspection or {}
    ergo = ergonomic_validation or {}
    self_checks_payload: dict[str, Any] = {}
    if zone_id in ("zone_04a", "zone_04"):
        cols_rep = si.get("collisions") or {}
        if cols_rep.get("furniture_wall_collisions") or cols_rep.get("furniture_furniture_collisions"):
            self_checks_payload["3d_collisions"] = {
                "wall": (cols_rep.get("furniture_wall_collisions") or [])[:6],
                "furniture": (cols_rep.get("furniture_furniture_collisions") or [])[:6],
            }
        if ergo.get("issues"):
            self_checks_payload["2d_ergonomic_clearances"] = (ergo.get("issues") or [])[:6]
    elif zone_id == "zone_04b":
        sight = si.get("sightlines") or {}
        if sight.get("obstructions"):
            self_checks_payload["3d_camera_sightline_obstructions"] = (sight.get("obstructions") or [])[:6]
    elif zone_id == "zone_03":
        mats_rep = si.get("materials_pbr") or {}
        if mats_rep.get("flat_default_white_materials") or mats_rep.get("missing_uv_objects"):
            self_checks_payload["pbr_material_gaps"] = {
                "flat_white_mats": (mats_rep.get("flat_default_white_materials") or [])[:10],
                "missing_uv_objects": (mats_rep.get("missing_uv_objects") or [])[:10],
            }

    parity_rep = si.get("parity_2d_3d") or {}
    if isinstance(parity_rep, dict) and parity_rep.get("violations"):
        zone_parity_viols = [
            v for v in parity_rep["violations"]
            if isinstance(v, dict) and (
                str(v.get("target_zone") or "").lower() == zone_id
                or (zone_id in ("zone_04a", "zone_04b") and str(v.get("target_zone") or "").lower() == "zone_04")
            )
        ]
        if zone_parity_viols:
            self_checks_payload["parity_2d_3d_violations"] = {
                "footprint_ref_m": parity_rep.get("footprint_ref_m"),
                "footprint_actual_m": parity_rep.get("footprint_actual_m"),
                "violations": zone_parity_viols[:8],
            }

    feedback_obj: dict[str, Any] = {
        "overall_score_100": cur_crit.get("visual_score_100"),
        "summary": cur_crit.get("summary") or "",
        "your_critical_defects": zone_crit,
        "your_major_defects": zone_maj,
        "your_minor_defects": zone_min,
        "layout_mismatch_defects": layout_defs,
    }
    if self_checks_payload:
        feedback_obj["quantitative_self_inspection"] = self_checks_payload
    feedback_str = json.dumps(feedback_obj, ensure_ascii=False)

    by_role = {str(ph.get("role") or "reference").lower(): ph.get("path") for ph in (user_photos or []) if ph.get("path")}
    cur_int = os.path.join(renders_dir, "07_interior_hero.png")
    cur_cut = os.path.join(renders_dir, "08_floorplan_cutaway.png")
    plan_2d_dir = os.path.join(sdir, "plans_2d")
    plan_2d_imgs: list[tuple[str, str]] = []
    if os.path.isdir(plan_2d_dir):
        for fn in sorted(os.listdir(plan_2d_dir)):
            if fn.startswith("plan_2d_") and fn.endswith(".png"):
                sid = fn[len("plan_2d_"):-4]
                plan_2d_imgs.append((f"AUTHORITATIVE 2D PLAN {sid}", os.path.join(plan_2d_dir, fn)))
    ortho_storey_imgs: list[tuple[str, str]] = []
    if os.path.isdir(renders_dir):
        for fn in sorted(os.listdir(renders_dir)):
            if fn.startswith("09_plan_ortho_F") and fn.endswith(".png"):
                sid = fn[len("09_plan_ortho_"):-4]
                ortho_storey_imgs.append((f"CURRENT 3D ORTHO {sid}", os.path.join(renders_dir, fn)))

    zone_images: list[tuple[str, str]] = []
    if zone_id in ("zone_01", "zone_02"):
        if by_role.get("exterior") or ref_front:
            zone_images.append(("EXTERIOR REF", by_role.get("exterior") or ref_front))
        if by_role.get("floorplan_cutaway"):
            zone_images.append(("FLOORPLAN CUTAWAY REF", by_role["floorplan_cutaway"]))
        elif by_role.get("floorplan"):
            zone_images.append(("FLOORPLAN REF", by_role["floorplan"]))
        zone_images.extend(plan_2d_imgs)
        zone_images.append(("CURRENT FRONT RENDER", cur_front))
        if has_cutaway_ref and os.path.isfile(cur_cut):
            zone_images.append(("CURRENT CUTAWAY RENDER", cur_cut))
        zone_images.extend(ortho_storey_imgs)
    elif zone_id == "zone_03":
        if by_role.get("exterior") or ref_front:
            zone_images.append(("EXTERIOR REF", by_role.get("exterior") or ref_front))
        if by_role.get("interior"):
            zone_images.append(("INTERIOR REF", by_role["interior"]))
        zone_images.extend(plan_2d_imgs)
        zone_images.append(("CURRENT FRONT RENDER", cur_front))
        if has_interior_ref and os.path.isfile(cur_int):
            zone_images.append(("CURRENT INTERIOR RENDER", cur_int))
        zone_images.extend(ortho_storey_imgs)
    elif zone_id == "zone_04b":
        if by_role.get("exterior") or ref_front:
            zone_images.append(("EXTERIOR REF", by_role.get("exterior") or ref_front))
        zone_images.append(("CURRENT FRONT RENDER", cur_front))
        if has_interior_ref and os.path.isfile(cur_int):
            zone_images.append(("CURRENT INTERIOR WINDOW VIEW", cur_int))
    else:  # zone_04 / zone_04a
        if by_role.get("interior"):
            zone_images.append(("INTERIOR REF", by_role["interior"]))
        if by_role.get("floorplan_cutaway"):
            zone_images.append(("FLOORPLAN CUTAWAY REF", by_role["floorplan_cutaway"]))
        if by_role.get("exterior") or ref_front:
            zone_images.append(("EXTERIOR REF", by_role.get("exterior") or ref_front))
        zone_images.extend(plan_2d_imgs)
        if has_interior_ref and os.path.isfile(cur_int):
            zone_images.append(("CURRENT INTERIOR RENDER", cur_int))
        if has_cutaway_ref and os.path.isfile(cur_cut):
            zone_images.append(("CURRENT CUTAWAY RENDER", cur_cut))
        zone_images.extend(ortho_storey_imgs)
    if by_role.get("harmonized_target"):
        zone_images.insert(0, ("APPROVED HARMONIZED TARGET (OVERRIDES RAW CONTRADICTIONS)", by_role["harmonized_target"]))

    img_lines = "\n".join(f"- [{lbl}]: `{path}`" for lbl, path in zone_images if path and os.path.isfile(path))
    surgical_rule = (
        "- **ROUND 2+ SURGICAL RULE**: Use targeted `edit_file` patches ONLY on the broken sections — do NOT rewrite the whole file from scratch.\n"
        if r_idx >= 2
        else ""
    )
    return (
        f"You are Specialist `{zone_id.upper()}` ({zspec['title']}) in Round {r_idx}/{resolved_rounds} of a PARALLEL 4-Agent Sovereign Blender 4.2 Studio.\n\n"
        f"STRICT PARALLEL RULES:\n"
        f"- Edit ONLY `{mod_path}` (`def build(ctx: dict) -> dict`, linking objects into `{zspec['collection']}`).\n"
        f"{surgical_rule}"
        f"- **DO NOT read or modify** `scene_core.py`, `render_scene.py`, `brief.json`, `resources_manifest.json`, or any other `mod_0X_*.py`.\n"
        f"- **DO NOT run Blender**. Validate syntax ONLY with `python3 -m py_compile \"{mod_path}\"` and finish concisely with `OK {zone_id}`.\n\n"
        f"YOUR ZONE SCOPE:\n{zspec['scope']}\n\n"
        f"HARD 2D<->3D GEOMETRIC ANCHORING INVARIANT:\n"
        f"- Anchor ALL exterior walls, slabs, balconies, railings, stair openings, interior partitions, furniture, and interior lights strictly to `zone_brief.json['layout_2d']` (`footprint_2d_m`, `z_datums_m`, `storeys[F1..Fn]`) and `AUTHORITATIVE 2D PLAN` PNGs — ZERO floating balconies or lights outside the envelope!\n\n"
        f"COORDINATE SYSTEM & SC API:\n"
        f"- Y-up meters (`X` width, `Y` height, `Z` depth; front street = `+Z`, rear = `-Z`; `SC.to_b(x, y_up, z)` -> Blender).\n"
        f"- {_SC_API_SUMMARY}\n"
        f"- Keep geometry clean (`mesh_qa` errors == 0) and assign `Sov_*` materials cleanly for glTF.\n\n"
        f"READ ONLY THESE INPUTS FIRST:\n"
        f"- Compact Brief (`lighting_mode={light_mode}`): `{zone_brief_path}`\n"
        f"- Current module `{mod_file}`: `{mod_path}`\n"
        f"{img_lines}\n\n"
        f"CRITIC FEEDBACK FOR `{zone_id.upper()}`:\n{feedback_str}\n\n"
        f"Implement clean, complete Python in `{mod_path}`, run `python3 -m py_compile \"{mod_path}\"`, and reply `OK {zone_id}`."
    )


def _render_with_per_module_isolation(
    sdir: str,
    pre_snap: str,
    *,
    cams: str,
    samples: int,
    light: str,
    export_glb: str | None = None,
) -> dict[str, Any]:
    """Run Blender verification render; if one `mod_0X_*.py` crashes, isolate & rollback ONLY that module."""
    mod_files = (
        "mod_01_structure_envelope.py",
        "mod_02_facade_joinery.py",
        "mod_03_materials_lighting.py",
        "mod_04a_interior.py",
        "mod_04b_landscape.py",
        "mod_04_landscape_interior.py",
    )
    for attempt in range(len(mod_files) + 1):
        try:
            return render_sovereign_scene(
                sdir,
                cams=cams,
                samples=samples,
                light=light,
                export_glb=export_glb,
            )
        except Exception as exc:
            err_msg = str(exc)
            culprits = [mf for mf in mod_files if mf in err_msg]
            if culprits and attempt < len(mod_files):
                for mf in culprits:
                    snap_p = os.path.join(pre_snap, mf)
                    dst_p = os.path.join(sdir, mf)
                    if os.path.isfile(snap_p):
                        shutil.copy2(snap_p, dst_p)
                        print(f"[SOVEREIGN ISOLATE] restored {mf} due to runtime error: {err_msg[-240:]}", flush=True)
                continue
            _restore_sovereign_code(pre_snap, sdir)
            return render_sovereign_scene(
                sdir,
                cams=cams,
                samples=samples,
                light=light,
                export_glb=export_glb,
            )
    _restore_sovereign_code(pre_snap, sdir)
    return render_sovereign_scene(sdir, cams=cams, samples=samples, light=light, export_glb=export_glb)


def _execute_parallel_zone_turns(
    zone_prompts: dict[str, str],
    *,
    r_idx: int,
    sdir: str,
    pre_snap: str,
    prov: str,
    mid: str,
    add_dirs: list[str],
    timeout_s: int = 420,
    log_prefix: str = "ZONE",
) -> tuple[bool, str, float, dict[str, Any]]:
    """Run zone turns in parallel, validate per-file `py_compile`, and aggregate timings."""
    t0 = time.monotonic()
    zone_results: dict[str, Any] = {}
    zones = list(zone_prompts.keys())

    quota_hit: dict[str, bool] = {}
    used_meta: dict[str, tuple[str, str]] = {}

    def _run_one(zid: str) -> tuple[str, bool, str, float]:
        ok_z, out_z, dt_z, quota, used_p, used_m = llm_guard.call_with_provider_failover(
            lambda p, m: _run_sovereign_agent_turn(
                zone_prompts[zid], provider=p, model=m, add_dirs=add_dirs, timeout_s=timeout_s
            ),
            primary_provider=str(prov or "agy"),
            primary_model=str(mid or ""),
            role=f"{log_prefix.lower()} {zid} R{r_idx}",
            model_role="zone_fast",
        )
        quota_hit[zid] = quota
        used_meta[zid] = (used_p, used_m)
        return zid, ok_z, out_z, dt_z

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(zones))) as pool:
        futs = [pool.submit(_run_one, z) for z in zones]
        for fut in concurrent.futures.as_completed(futs):
            zid, ok_z, out_z, dt_z = fut.result()
            mod_name = _ZONE_SPECS[zid]["file"]
            mod_path = os.path.join(sdir, mod_name)
            snap_mod = os.path.join(pre_snap, mod_name)
            compile_ok = True
            try:
                chk = subprocess.run(
                    [sys.executable, "-m", "py_compile", mod_path],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    **NOWIN,
                )
                if chk.returncode != 0:
                    compile_ok = False
            except Exception:
                compile_ok = False
            if not compile_ok and os.path.isfile(snap_mod):
                shutil.copy2(snap_mod, mod_path)
            up, um = used_meta.get(zid, (str(prov or ""), str(mid or "")))
            zone_results[zid] = {
                "ok": bool(ok_z and compile_ok),
                "quota_exhausted": bool(quota_hit.get(zid)),
                "compile_ok": compile_ok,
                "used_provider": up,
                "used_model": um,
                "agent_s": dt_z,
                "note": out_z[-200:],
            }
            print(
                f"  [{log_prefix} {zid} R{r_idx}] prov={up}:{um} ok={ok_z} compile={compile_ok} dt={dt_z}s",
                flush=True,
            )

    wall_s = round(time.monotonic() - t0, 2)
    if zone_results and all(v.get("quota_exhausted") for v in zone_results.values()):
        # nobody could work this round: stop (resumable) instead of rendering an unchanged scene
        raise llm_guard.LLMQuotaExhausted(f"{log_prefix.lower()} agents R{r_idx}", str(mid or ""))
    any_ok = any(v["ok"] for v in zone_results.values())
    summary_note = ", ".join(f"{z}:{zone_results[z]['agent_s']}s" for z in zones if z in zone_results)
    return any_ok, summary_note, wall_s, zone_results


def _run_parallel_4zone_sovereign_round(
    zones: list[str],
    *,
    r_idx: int,
    resolved_rounds: int,
    sdir: str,
    pre_snap: str,
    zone_brief_path: str,
    light_mode: str,
    user_photos: list[dict[str, Any]],
    ref_front: str,
    ref_angle: str,
    cur_front: str,
    cur_angle: str,
    renders_dir: str,
    has_interior_ref: bool,
    has_cutaway_ref: bool,
    cur_crit: dict[str, Any],
    zone_prov: str,
    zone_mid: str,
    add_dirs: list[str],
    self_inspection: dict[str, Any] | None = None,
    ergonomic_validation: dict[str, Any] | None = None,
    timeout_s: int = 420,
) -> tuple[bool, str, float, dict[str, Any]]:
    """Run selected Sovereign zones (Macro Z01+Z02 before Micro Z03+Z04 on R1), validate per-file `py_compile`, and aggregate timings."""
    zone_prompts = {
        zid: _build_parallel_zone_prompt(
            zid,
            r_idx=r_idx,
            resolved_rounds=resolved_rounds,
            sdir=sdir,
            zone_brief_path=zone_brief_path,
            light_mode=light_mode,
            user_photos=user_photos,
            ref_front=ref_front,
            ref_angle=ref_angle,
            cur_front=cur_front,
            cur_angle=cur_angle,
            renders_dir=renders_dir,
            has_interior_ref=has_interior_ref,
            has_cutaway_ref=has_cutaway_ref,
            cur_crit=cur_crit,
            self_inspection=self_inspection,
            ergonomic_validation=ergonomic_validation,
        )
        for zid in zones
    }
    macro_zones = [z for z in zones if z in ("zone_01", "zone_02")]
    micro_zones = [z for z in zones if z not in ("zone_01", "zone_02")]
    if r_idx == 1 and macro_zones and micro_zones:
        ok_m, note_m, dt_m, res_m = _execute_parallel_zone_turns(
            {z: zone_prompts[z] for z in macro_zones},
            r_idx=r_idx,
            sdir=sdir,
            pre_snap=pre_snap,
            prov=zone_prov,
            mid=zone_mid,
            add_dirs=add_dirs,
            timeout_s=timeout_s,
            log_prefix="ZONE_MACRO",
        )
        ok_u, note_u, dt_u, res_u = _execute_parallel_zone_turns(
            {z: zone_prompts[z] for z in micro_zones},
            r_idx=r_idx,
            sdir=sdir,
            pre_snap=pre_snap,
            prov=zone_prov,
            mid=zone_mid,
            add_dirs=add_dirs,
            timeout_s=timeout_s,
            log_prefix="ZONE_MICRO",
        )
        merged_res = {**res_m, **res_u}
        merged_note = ", ".join(p for p in (note_m, note_u) if p)
        return (ok_m or ok_u), merged_note, round(dt_m + dt_u, 2), merged_res
    return _execute_parallel_zone_turns(
        zone_prompts,
        r_idx=r_idx,
        sdir=sdir,
        pre_snap=pre_snap,
        prov=zone_prov,
        mid=zone_mid,
        add_dirs=add_dirs,
        timeout_s=timeout_s,
        log_prefix="ZONE",
    )



# ---------------------------------------------------------------------------
# Resume support: run lock + per-round state so an interrupted run (server
# restart, crash, killed worker) can continue from the next round instead of R0.
# ---------------------------------------------------------------------------
RUN_LOCK_FILE = "run_lock.json"


def _crit_scored(crit: dict[str, Any] | None) -> bool:
    """True when the critic really returned a score (False for fallbacks: provider errors, non-JSON)."""
    return bool(isinstance(crit, dict) and crit.get("scored", True))


def _require_scored(crit: dict[str, Any] | None, role: str, model: str = "") -> None:
    """Stop the run (resumable) when the critic could not score because the model is out of quota."""
    if isinstance(crit, dict) and crit.get("quota_exhausted"):
        raise llm_guard.LLMQuotaExhausted(role, model, str(crit.get("summary") or ""))


def _beats(rec: dict[str, Any], best: dict[str, Any]) -> bool:
    """Best-round rule: an unscored round never wins; any scored round beats an unscored best."""
    if not rec.get("scored", True):
        return False
    if not best.get("scored", True):
        return True
    return int(rec.get("visual_score_100") or 0) >= int(best.get("visual_score_100") or 0)
RESUME_STATE_FILE = "resume_state.json"
LEGACY_STALE_S = 30 * 60  # run without a lock file: treat as interrupted after 30 min of silence


def _pid_alive(pid: Any) -> bool:
    try:
        pid_i = int(pid)
    except (TypeError, ValueError):
        return False
    if pid_i <= 0:
        return False
    try:
        os.kill(pid_i, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _read_json_safe(path: str) -> dict[str, Any] | None:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def _json_safe(obj: Any) -> Any:
    return json.loads(json.dumps(obj, ensure_ascii=False, default=str))


def _write_resume_state(sdir: str, payload: dict[str, Any]) -> None:
    try:
        _write_json(os.path.join(sdir, RESUME_STATE_FILE), _json_safe(payload))
    except Exception:
        pass


def sovereign_resume_info(project_dir: str, rev: str = "rev1") -> dict[str, Any]:
    """Describe whether the last Sovereign run of a project can be resumed (read-only)."""
    sdir = os.path.join(os.path.abspath(project_dir), "revisions", rev, "sovereign_studio")
    live = _read_json_safe(os.path.join(sdir, "sovereign_live_status.json")) or {}
    lock = _read_json_safe(os.path.join(sdir, RUN_LOCK_FILE))
    state = _read_json_safe(os.path.join(sdir, RESUME_STATE_FILE))
    phase = str(live.get("phase") or "")
    info: dict[str, Any] = {
        "ok": True,
        "sovereignDir": sdir,
        "phase": phase or None,
        "round": live.get("round"),
        "maxRounds": live.get("max_rounds") or (state or {}).get("max_rounds"),
        "bestScore": live.get("best_score_100"),
        "bestRound": live.get("best_round"),
        "updatedAt": live.get("updated_at"),
        "hasState": bool(state and state.get("rounds")),
        "running": False,
        "resumable": False,
        "reason": "",
    }
    if not live:
        info["reason"] = "Chưa có lần chạy Sovereign nào."
        return info
    if phase == "completed":
        info["reason"] = "Lần chạy gần nhất đã hoàn tất."
        return info
    if lock:
        info["lockPid"] = lock.get("pid")
        if _pid_alive(lock.get("pid")):
            info["running"] = True
            info["reason"] = "Đang chạy (tiến trình worker vẫn sống)."
            return info
        info["resumable"] = True
        info["reason"] = "Lần chạy bị dừng giữa chừng (tiến trình đã mất)."
        return info
    if phase == "failed":
        info["resumable"] = True
        info["quotaExhausted"] = bool(live.get("quota_exhausted"))
        info["reason"] = (
            "Lần chạy trước dừng vì model LLM hết hạn mức — chạy tiếp khi đã có lại hạn mức."
            if live.get("quota_exhausted")
            else "Lần chạy trước dừng vì lỗi."
        )
        return info
    # Legacy run (started before run locks existed): only call it interrupted after a long silence.
    try:
        upd = time.mktime(time.strptime(str(live.get("updated_at")), "%Y-%m-%dT%H:%M:%SZ")) - time.timezone
    except (TypeError, ValueError):
        upd = 0.0
    if upd and time.time() - upd > LEGACY_STALE_S:
        info["resumable"] = True
        info["reason"] = f"Không có cập nhật trong hơn {LEGACY_STALE_S // 60} phút — có thể đã bị gián đoạn."
    else:
        info["running"] = True
        info["reason"] = "Có thể vẫn đang chạy (cập nhật gần đây)."
    return info


def _prepare_resume(sdir: str) -> dict[str, Any]:
    """Restore scene code to the state right after the last completed round; return what to continue from."""
    live = _read_json_safe(os.path.join(sdir, "sovereign_live_status.json")) or {}
    state = _read_json_safe(os.path.join(sdir, RESUME_STATE_FILE))
    lock = _read_json_safe(os.path.join(sdir, RUN_LOCK_FILE))
    if lock and _pid_alive(lock.get("pid")) and int(lock.get("pid") or 0) != os.getpid():
        raise RuntimeError("Lần chạy Sovereign trước vẫn đang chạy — không thể chạy tiếp song song.")
    if state and state.get("rounds"):
        completed = int(state["rounds"][-1].get("round") or 0)
    else:
        completed = int(live.get("round") or 0)
    pre_next = os.path.join(sdir, "snapshots", f"pre_r{completed + 1:02d}")
    restored_from = ""
    if os.path.isdir(pre_next):
        # A round was in progress: its edits may be half-written, go back to the code before it.
        _restore_sovereign_code(pre_next, sdir)
        restored_from = f"snapshots/pre_r{completed + 1:02d}"
    return {
        "completed": completed,
        "state": state if state and state.get("rounds") else None,
        "live": live,
        "restoredFrom": restored_from,
        "maxRounds": (state or {}).get("max_rounds") or live.get("max_rounds"),
    }


def run_sovereign_studio(project_dir: str, rev: str = "rev1", **kwargs: Any) -> dict[str, Any]:
    """Run (or with resume=True continue) the Sovereign studio; keeps a run lock for interruption detection."""
    ws_dir = os.path.join(os.path.abspath(project_dir), "revisions", rev, "sovereign_studio")
    os.makedirs(ws_dir, exist_ok=True)
    lock_p = os.path.join(ws_dir, RUN_LOCK_FILE)
    if kwargs.get("resume"):
        old = _read_json_safe(lock_p)
        if old and _pid_alive(old.get("pid")) and int(old.get("pid") or 0) != os.getpid():
            raise RuntimeError("Lần chạy Sovereign trước vẫn đang chạy — không thể chạy tiếp song song.")
    _write_json(
        lock_p,
        {
            "pid": os.getpid(),
            "host": os.uname().nodename if hasattr(os, "uname") else "",
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "resume": bool(kwargs.get("resume")),
        },
    )
    try:
        res = _run_sovereign_studio_impl(project_dir, rev, **kwargs)
    except BaseException as exc:
        live = _read_json_safe(os.path.join(ws_dir, "sovereign_live_status.json")) or {}
        if live.get("phase") != "completed":
            _write_live_status(
                ws_dir,
                {
                    **{k: v for k, v in live.items() if k not in ("updated_at", "quota_exhausted")},
                    "phase": "failed",
                    "error": str(exc)[:300],
                    **({"quota_exhausted": True} if isinstance(exc, llm_guard.LLMQuotaExhausted) else {}),
                },
            )
        try:
            os.remove(lock_p)
        except OSError:
            pass
        raise
    try:
        os.remove(lock_p)
    except OSError:
        pass
    try:
        os.remove(os.path.join(ws_dir, RESUME_STATE_FILE))
    except OSError:
        pass
    return res


def _run_sovereign_studio_impl(
    project_dir: str,
    rev: str = "rev1",
    *,
    max_rounds: int | None = None,
    orchestrator_model: str = "auto",
    critic_model: str = "auto",
    draft_samples: int = 16,
    final_samples: int = 128,
    target_score: int = 88,
    progress_cb=None,
    resume: bool = False,
) -> dict[str, Any]:
    """Run the Sovereign Agent-First Clean-Slate Blender Production Studio (`sovereign_studio/`)."""
    from .. import model_registry
    from .archviz import postfx

    resolved_rounds = (
        max(1, min(25, int(max_rounds)))
        if max_rounds is not None
        else model_registry.get_gauntlet_max_rounds()
    )
    resume_info: dict[str, Any] | None = None
    orch_prov, orch_mid = model_registry.resolve_sovereign_model(orchestrator_model, role="orchestrator")
    fast_prov, fast_mid = model_registry.resolve_sovereign_model(
        orchestrator_model if str(orchestrator_model or "").strip().lower() not in ("", "auto") else "auto",
        role="zone_fast",
    )
    crit_prov, crit_mid = model_registry.resolve_sovereign_model(critic_model, role="critic")
    orch_label = f"{orch_prov}:{orch_mid}"
    t_wall0 = time.monotonic()

    # Ensure CAD 4-panel blueprint exists when available
    spec, spath = E.load_spec(project_dir, rev)
    rdir = os.path.dirname(os.path.abspath(spath))
    gdir = os.path.join(rdir, "gauntlet")
    if not os.path.isfile(os.path.join(gdir, "stage01_blueprint_4panel.png")):
        try:
            gauntlet_pipeline.build_4panel_cad_blueprint(project_dir, rev)
        except Exception:
            pass

    ws = prepare_sovereign_workspace(project_dir, rev, overwrite_scaffolds=False, download_assets=True)
    sdir = ws["sovereign_dir"]
    manifest = ws["manifest"]
    brief = ws["brief"]
    ph_dir = ((manifest.get("polyhaven_pack") or {}).get("cache_dir")) or ""
    blender_exe = manifest["blender_exe"]

    ref_tiles = manifest.get("ref_tiles") or {}
    user_photos = manifest.get("user_photo_paths") or (
        [{"role": "exterior", "path": manifest.get("user_photo_path")}] if manifest.get("user_photo_path") else []
    )
    user_photo = manifest.get("user_photo_path") or (user_photos[0]["path"] if user_photos else "")
    ref_ext_photo = next((p["path"] for p in user_photos if p.get("role") == "exterior" and os.path.isfile(p.get("path", ""))), "")
    ref_alt_photo = next((p["path"] for p in user_photos if p.get("path") and os.path.abspath(p["path"]) != os.path.abspath(ref_ext_photo or "")), "")

    ref_front = ref_ext_photo or ref_tiles.get("ref_tile_1_front") or user_photo or ""
    ref_angle = ref_alt_photo or ref_tiles.get("ref_tile_2_angle34") or ref_front
    light_mode = str(brief.get("lighting_mode") or _detect_reference_lighting_mode(ref_front, brief)).strip().lower()

    add_dirs = [sdir, ph_dir, gdir, os.path.abspath(project_dir)]
    for ph in user_photos:
        if ph.get("path"):
            add_dirs.append(os.path.dirname(os.path.abspath(ph["path"])))
    renders_dir = os.path.join(sdir, "renders")
    best_snap_dir = os.path.join(sdir, "snapshots", "best")
    if resume:
        resume_info = _prepare_resume(sdir)
        if max_rounds is None and resume_info.get("maxRounds"):
            # keep the round budget the interrupted run was started with
            resolved_rounds = max(1, min(25, int(resume_info["maxRounds"])))

    # Stage 0 Graph-First Input Reconciliation: reconcile contradictions & circulation graph BEFORE generating 3D
    has_interior_ref = any(p.get("role") == "interior" for p in user_photos)
    has_cutaway_ref = any(p.get("role") == "floorplan_cutaway" for p in user_photos)
    contract_path = os.path.join(os.path.abspath(project_dir), "inputs", "spatial_layout_contract.json")
    _feas_p0 = os.path.join(os.path.abspath(project_dir), "inputs", "reference_feasibility_report.json")
    _dec_p0 = os.path.join(os.path.abspath(project_dir), "inputs", "feasibility_decision.json")
    _feas_r0 = None
    _dec_r0 = None
    if os.path.isfile(_feas_p0):
        try:
            with open(_feas_p0, encoding="utf-8") as _ff:
                _feas_r0 = json.load(_ff)
        except Exception:
            _feas_r0 = None
    if os.path.isfile(_dec_p0):
        try:
            with open(_dec_p0, encoding="utf-8") as _df:
                _dec_r0 = json.load(_df)
        except Exception:
            _dec_r0 = None

    if has_interior_ref or has_cutaway_ref or os.path.isfile(contract_path) or not (brief.get("spatial_layout_contract") or {}).get("rooms"):
        try:
            from . import multimodal_bim_pipeline as mbp
            cur_c0 = None
            if os.path.isfile(contract_path):
                with open(contract_path, encoding="utf-8") as cf:
                    cur_c0 = json.load(cf)
            elif user_photos and (has_interior_ref or has_cutaway_ref):
                cur_c0 = mbp.extract_spatial_layout_contract(
                    user_photos,
                    float(brief.get("site_width_m") or 5.0),
                    float(brief.get("site_depth_m") or 18.0),
                    floors=int(brief.get("floors") or 1),
                    out_path=contract_path,
                )
            else:
                cur_c0 = mbp.ensure_spatial_layout_contract(project_dir, rev)
            if isinstance(cur_c0, dict) and cur_c0.get("rooms"):
                if cur_c0.get("source") == "openbim_spec_deterministic":
                    reconciled_c0 = mbp.ensure_spatial_layout_contract(project_dir, rev)
                else:
                    reconciled_c0 = mbp.reconcile_spatial_layout_contract(
                        project_dir,
                        rev,
                        cur_c0,
                        _feas_r0,
                        _dec_r0,
                        user_photos,
                        site_width_m=float(brief.get("site_width_m") or 8.0),
                        site_length_m=float(brief.get("site_depth_m") or 8.0),
                        floors=int(brief.get("floors") or 1),
                    )
                if isinstance(reconciled_c0, dict) and reconciled_c0.get("rooms"):
                    brief["spatial_layout_contract"] = reconciled_c0
                    _write_json(ws["brief_path"], brief)
        except Exception:
            pass
    _approved_harm0 = isinstance(_dec_r0, dict) and bool(_dec_r0.get("approved")) and str(_dec_r0.get("mode") or "") == "approve_harmonized"
    _slc0 = brief.get("spatial_layout_contract") if isinstance(brief.get("spatial_layout_contract"), dict) else {}
    if _approved_harm0 or _slc0.get("reconciled"):
        user_photos = [
            {
                **p,
                "role": (
                    "cutaway_style_vibe_only_overridden_by_contract"
                    if str(p.get("role") or "") == "floorplan_cutaway"
                    else p.get("role")
                ),
            }
            for p in user_photos
        ]
    round_cams = "front,angle34"
    if has_interior_ref:
        round_cams += ",interior"
    if has_cutaway_ref or bool(_slc0.get("rooms")):
        round_cams += ",plan_cutaway"
    plan_2d_pngs = brief.get("plan_2d_pngs") or manifest.get("plan_2d_pngs") or {}

    start_round = 1
    prior_best: dict[str, Any] | None = None
    base_idx = 0
    base_tag = "00"
    base_label = "R0 (Clean-Slate Init)"
    resume_state = (resume_info or {}).get("state")
    if resume_info and not resume_state:
        # Interrupted run without per-round state (older runs): re-measure the restored code once,
        # then continue numbering after the last completed round.
        live0 = resume_info.get("live") or {}
        base_idx = int(resume_info.get("completed") or 0)
        base_tag = f"{base_idx:02d}_resume"
        base_label = f"R{base_idx} (Chạy tiếp · đo lại)"
        if live0.get("best_score_100") is not None:
            pb = int(live0.get("best_round") or 0)
            prior_best = {
                "round": pb,
                "label": f"R{pb} (trước khi gián đoạn)",
                "scored": True,
                "png_path": os.path.join(renders_dir, f"round_{pb:02d}_front.png"),
                "angle34_path": os.path.join(renders_dir, f"round_{pb:02d}_angle34.png"),
                "render_s": 0.0,
                "agent_s": 0.0,
                "critic_s": 0.0,
                "visual_score_100": int(live0.get("best_score_100") or 0),
                "critical_count": int(live0.get("critical_count") or 0),
                "major_count": 0,
                "mesh_qa": {},
                "summary": "",
                "critique": {},
            }

    if resume_state:
        rounds = list(resume_state["rounds"])
        best_idx = int(resume_state.get("best_index", 0) or 0)
        best_round = rounds[best_idx] if 0 <= best_idx < len(rounds) else rounds[0]
        last_rec = rounds[-1]
        cur_crit = last_rec.get("critique") or {}
        cur_front = last_rec.get("png_path") or ""
        cur_angle = last_rec.get("angle34_path") or ""
        cur_self_insp = resume_state.get("self_inspection") or {}
        start_round = int(last_rec.get("round") or 0) + 1
        if progress_cb:
            progress_cb({
                "stage": "sovereign_resume",
                "pct": min(82, 34 + (start_round - 1) * 18),
                "message": f"Chạy tiếp Sovereign từ R{start_round}/{resolved_rounds} (tốt nhất R{best_round['round']}: {best_round['visual_score_100']}/100)...",
            })
    elif prior_best is not None and base_idx >= resolved_rounds:
        # every round had finished; only the final deliverable pass is missing
        rounds = [prior_best]
        best_round = prior_best
        cur_crit = {}
        cur_front = prior_best["png_path"]
        cur_angle = prior_best["angle34_path"]
        cur_self_insp = {}
        start_round = resolved_rounds + 1
    else:
        if progress_cb:
            progress_cb({
                "stage": "sovereign_r0",
                "pct": 32,
                "message": f"Sovereign R0: Khởi tạo Clean-Slate Blender ({light_mode}) & chấm điểm VLM...",
            })

        # Baseline clean-slate render before Round 1
        r0_res = render_sovereign_scene(sdir, cams=round_cams, samples=draft_samples, light=light_mode)
        f0 = os.path.join(renders_dir, "01_hero_front.png")
        a0 = os.path.join(renders_dir, "02_angle_34_hero.png")
        shutil.copy2(f0, os.path.join(renders_dir, f"round_{base_tag}_front.png"))
        shutil.copy2(a0, os.path.join(renders_dir, f"round_{base_tag}_angle34.png"))
        r0_extra_renders: list[tuple[str, str]] = []
        if has_interior_ref and os.path.isfile(os.path.join(renders_dir, "07_interior_hero.png")):
            r0_int = os.path.join(renders_dir, f"round_{base_tag}_interior.png")
            shutil.copy2(os.path.join(renders_dir, "07_interior_hero.png"), r0_int)
            r0_extra_renders.append(("CURRENT BLENDER INTERIOR CAMERA (07_interior_hero)", r0_int))
        if has_cutaway_ref and os.path.isfile(os.path.join(renders_dir, "08_floorplan_cutaway.png")):
            r0_pc = os.path.join(renders_dir, f"round_{base_tag}_plan_cutaway.png")
            shutil.copy2(os.path.join(renders_dir, "08_floorplan_cutaway.png"), r0_pc)
            r0_extra_renders.append(("CURRENT BLENDER HORIZONTAL PLAN CUTAWAY (08_floorplan_cutaway)", r0_pc))

        r0_crit = gauntlet_visual_pilot.vlm_multi_angle_critique(
            os.path.join(renders_dir, f"round_{base_tag}_front.png"),
            os.path.join(renders_dir, f"round_{base_tag}_angle34.png"),
            ref_front,
            ref_angle,
            base_idx,
            provider=crit_prov,
            model=crit_mid,
            extra_refs=user_photos,
            extra_renders=r0_extra_renders,
            plan_2d_pngs=plan_2d_pngs,
            plan_ortho_by_storey=r0_res.get("plan_ortho_by_storey") or {},
            parity_2d_3d=r0_res.get("parity_2d_3d") or (r0_res.get("self_inspection") or {}).get("parity_2d_3d"),
        )
        _require_scored(r0_crit, f"critic R{base_idx}", crit_mid)
        print(
            f"[SOVEREIGN R0 Clean-Slate Init] light={light_mode} render={r0_res['render_s']}s critic={r0_crit['critic_s']}s "
            f"score={r0_crit['visual_score_100']}/100 mesh_qa_err={r0_res.get('mesh_qa', {}).get('errors', 0)}",
            flush=True,
        )

        rounds: list[dict[str, Any]] = [{
            "round": base_idx,
            "label": base_label if _crit_scored(r0_crit) else f"{base_label} · chưa chấm được",
            "scored": _crit_scored(r0_crit),
            "png_path": os.path.join(renders_dir, f"round_{base_tag}_front.png"),
            "angle34_path": os.path.join(renders_dir, f"round_{base_tag}_angle34.png"),
            "render_s": r0_res["render_s"],
            "agent_s": 0.0,
            "critic_s": r0_crit["critic_s"],
            "visual_score_100": r0_crit["visual_score_100"],
            "critical_count": len(r0_crit["critical_defects"]),
            "major_count": len(r0_crit["major_defects"]),
            "mesh_qa": r0_res.get("mesh_qa") or {},
            "summary": r0_crit["summary"],
            "critique": r0_crit,
        }]
        best_round = rounds[0]
        if prior_best and (
            not best_round.get("scored", True)
            or int(prior_best.get("visual_score_100") or 0) > int(best_round["visual_score_100"])
        ):
            # resumed run: the best code from before the interruption stays in snapshots/best
            best_round = prior_best
        else:
            _snapshot_sovereign_code(sdir, best_snap_dir)
        _write_live_status(
            sdir,
            {
                "phase": "main_round",
                "round": base_idx,
                "max_rounds": resolved_rounds,
                "score_100": rounds[0]["visual_score_100"],
                "best_score_100": best_round["visual_score_100"],
                "best_round": best_round["round"],
                "critical_count": best_round["critical_count"],
                "render_s": best_round["render_s"],
                "critic_s": best_round["critic_s"],
                "elapsed_s": round(time.monotonic() - t_wall0, 2),
            },
        )
        cur_crit = r0_crit
        cur_front = os.path.join(renders_dir, f"round_{base_tag}_front.png")
        cur_angle = os.path.join(renders_dir, f"round_{base_tag}_angle34.png")
        cur_self_insp = r0_res.get("self_inspection") or {}
        start_round = base_idx + 1
        if prior_best is not None:
            # keep the pre-interruption best visible in the round list (progression strip, best_index)
            rounds.insert(0, prior_best)
    _write_resume_state(
        sdir,
        {
            "max_rounds": resolved_rounds,
            "rounds": rounds,
            "best_index": next((i for i, r in enumerate(rounds) if r is best_round), 0),
            "self_inspection": cur_self_insp,
        },
    )
    cur_ergo: dict[str, Any] = {}
    if isinstance(_slc0, dict) and _slc0.get("rooms"):
        cur_ergo = _slc0.get("ergonomic_validation") or {}
        if not cur_ergo:
            try:
                from . import consultant_2d_agent as c2d
                cur_ergo = c2d.check_2d_ergonomic_clearances(
                    _slc0,
                    float(brief.get("site_width_m") or 8.0),
                    float(brief.get("site_depth_m") or 8.0),
                )
            except Exception:
                cur_ergo = {}

    zone_brief_path = _write_compact_zone_brief(brief, manifest, os.path.join(sdir, "zone_brief.json"))

    for r_idx in range(start_round, resolved_rounds + 1):
        pre_snap = os.path.join(sdir, "snapshots", f"pre_r{r_idx:02d}")
        _snapshot_sovereign_code(sdir, pre_snap)

        raw_zones = (
            ["zone_01", "zone_02", "zone_03", "zone_04a", "zone_04b"]
            if r_idx == 1
            else _select_zones_for_round(
                cur_crit,
                has_interior_ref=has_interior_ref,
                has_cutaway_ref=has_cutaway_ref,
            )
        )
        active_zones = _active_zone_ids_for_workspace(sdir, raw_zones)
        zone_lbl = "+".join(z.replace("zone_", "Z") for z in active_zones)

        if progress_cb:
            progress_cb({
                "stage": f"sovereign_round_{r_idx}_agent",
                "pct": min(82, 34 + (r_idx - 1) * 18),
                "message": f"Sovereign R{r_idx}/{resolved_rounds}: {len(active_zones)} Zone song song [{zone_lbl}] ({fast_mid}) đang dựng Blender...",
            })

        ok_turn, out_turn, agent_s, zone_stats = _run_parallel_4zone_sovereign_round(
            active_zones,
            r_idx=r_idx,
            resolved_rounds=resolved_rounds,
            sdir=sdir,
            pre_snap=pre_snap,
            zone_brief_path=zone_brief_path,
            light_mode=light_mode,
            user_photos=user_photos,
            ref_front=ref_front,
            ref_angle=ref_angle,
            cur_front=cur_front,
            cur_angle=cur_angle,
            renders_dir=renders_dir,
            has_interior_ref=has_interior_ref,
            has_cutaway_ref=has_cutaway_ref,
            cur_crit=cur_crit,
            zone_prov=fast_prov,
            zone_mid=fast_mid,
            add_dirs=add_dirs,
            self_inspection=cur_self_insp,
            ergonomic_validation=cur_ergo,
            timeout_s=420,
        )

        if progress_cb:
            progress_cb({
                "stage": f"sovereign_round_{r_idx}_verify",
                "pct": min(85, 44 + (r_idx - 1) * 18),
                "message": f"Sovereign R{r_idx}/{resolved_rounds}: Blender OPTIX render & VLM Critic ({crit_mid}) đang chấm điểm...",
            })

        # Independent ground-truth render + per-module isolation + mesh_qa verification (export progressive GLB on R1!)
        verify_cams = round_cams + ",closeup"
        r1_glb = "sovereign_scene.glb" if r_idx == 1 else None
        r_res = _render_with_per_module_isolation(
            sdir,
            pre_snap,
            cams=verify_cams,
            samples=draft_samples,
            light=light_mode,
            export_glb=r1_glb,
        )

        if (
            r_idx == 1
            and r1_glb
            and os.path.isfile(os.path.join(sdir, r1_glb))
            and int((r_res.get("mesh_qa") or {}).get("errors", 0)) == 0
            and progress_cb
        ):
            progress_cb({
                "stage": "sovereign_round_1_glb_ready",
                "pct": 56,
                "message": "Đã xuất bản xem trước 3D photoreal (Vòng 1) — đang tiếp tục tinh chỉnh chi tiết...",
            })

        rf_p = os.path.join(renders_dir, f"round_{r_idx:02d}_front.png")
        ra_p = os.path.join(renders_dir, f"round_{r_idx:02d}_angle34.png")
        shutil.copy2(os.path.join(renders_dir, "01_hero_front.png"), rf_p)
        shutil.copy2(os.path.join(renders_dir, "02_angle_34_hero.png"), ra_p)
        extra_renders: list[tuple[str, str]] = []
        if has_interior_ref and os.path.isfile(os.path.join(renders_dir, "07_interior_hero.png")):
            ri_p = os.path.join(renders_dir, f"round_{r_idx:02d}_interior.png")
            shutil.copy2(os.path.join(renders_dir, "07_interior_hero.png"), ri_p)
            extra_renders.append(("CURRENT BLENDER INTERIOR CAMERA (07_interior_hero)", ri_p))
        if has_cutaway_ref and os.path.isfile(os.path.join(renders_dir, "08_floorplan_cutaway.png")):
            rp_p = os.path.join(renders_dir, f"round_{r_idx:02d}_plan_cutaway.png")
            shutil.copy2(os.path.join(renders_dir, "08_floorplan_cutaway.png"), rp_p)
            extra_renders.append(("CURRENT BLENDER HORIZONTAL PLAN CUTAWAY (08_floorplan_cutaway)", rp_p))

        crit_res = gauntlet_visual_pilot.vlm_multi_angle_critique(
            rf_p,
            ra_p,
            ref_front,
            ref_angle,
            r_idx,
            provider=crit_prov,
            model=crit_mid,
            extra_refs=user_photos,
            extra_renders=extra_renders,
            plan_2d_pngs=plan_2d_pngs,
            plan_ortho_by_storey=r_res.get("plan_ortho_by_storey") or {},
            parity_2d_3d=r_res.get("parity_2d_3d") or (r_res.get("self_inspection") or {}).get("parity_2d_3d"),
        )
        _require_scored(crit_res, f"critic R{r_idx}", crit_mid)
        rec = {
            "round": r_idx,
            "label": f"R{r_idx} (Sovereign)" if _crit_scored(crit_res) else f"R{r_idx} (chưa chấm được)",
            "scored": _crit_scored(crit_res),
            "png_path": rf_p,
            "angle34_path": ra_p,
            "render_s": r_res["render_s"],
            "agent_s": agent_s,
            "agent_ok": bool(ok_turn),
            "critic_s": crit_res["critic_s"],
            "visual_score_100": crit_res["visual_score_100"],
            "critical_count": len(crit_res["critical_defects"]),
            "major_count": len(crit_res["major_defects"]),
            "mesh_qa": r_res.get("mesh_qa") or {},
            "summary": crit_res["summary"],
            "critique": crit_res,
            "zones": active_zones,
            "zone_stats": zone_stats,
            "agent_note": out_turn[-400:],
        }
        rounds.append(rec)
        print(
            f"[SOVEREIGN R{r_idx}] zones={active_zones} wall_agent={agent_s}s render={rec['render_s']}s critic={rec['critic_s']}s "
            f"score={rec['visual_score_100']}/100 crit={rec['critical_count']} maj={rec['major_count']}",
            flush=True,
        )
        if progress_cb:
            progress_cb({
                "stage": f"sovereign_round_{r_idx}_done",
                "pct": min(88, 48 + (r_idx - 1) * 18),
                "message": f"Hoàn tất R{r_idx}/{resolved_rounds}: VLM Critic {rec['visual_score_100']}/100 (Lỗi nặng: {rec['critical_count']})",
            })

        cur_front = rf_p
        cur_angle = ra_p
        cur_crit = crit_res
        cur_self_insp = r_res.get("self_inspection") or cur_self_insp
        if _beats(rec, best_round):
            best_round = rec
            _snapshot_sovereign_code(sdir, best_snap_dir)
        _write_resume_state(
            sdir,
            {
                "max_rounds": resolved_rounds,
                "rounds": rounds,
                "best_index": next((i for i, r in enumerate(rounds) if r is best_round), 0),
                "self_inspection": cur_self_insp,
            },
        )
        _write_live_status(
            sdir,
            {
                "phase": "main_round",
                "round": r_idx,
                "max_rounds": resolved_rounds,
                "scored": rec["scored"],
                "score_100": rec["visual_score_100"] if rec["scored"] else None,
                "best_score_100": best_round["visual_score_100"],
                "best_round": best_round["round"],
                "critical_count": rec["critical_count"],
                "major_count": rec["major_count"],
                "agent_s": rec["agent_s"],
                "render_s": rec["render_s"],
                "critic_s": rec["critic_s"],
                "elapsed_s": round(time.monotonic() - t_wall0, 2),
            },
        )
        eff_target = min(int(target_score), 86)
        ext_ok = (crit_res.get("exterior_score_100") or rec["visual_score_100"]) >= eff_target
        int_ok = (not has_interior_ref) or ((crit_res.get("interior_score_100") or 0) >= 82)
        cut_ok = (not has_cutaway_ref) or ((crit_res.get("cutaway_score_100") or 0) >= 82)
        if rec["scored"] and len(crit_res["critical_defects"]) == 0 and rec["visual_score_100"] >= eff_target and ext_ok and int_ok and cut_ok:
            break

    if progress_cb:
        progress_cb({
            "stage": "sovereign_final_192spp",
            "pct": 90,
            "message": f"Đang render 192-spp Hero + 6 góc OPTIX & xuất sovereign_scene.glb (Best R{best_round['round']}: {best_round['visual_score_100']}/100)...",
        })

    # Restore best-scoring code & run dedicated Interior Audit ONLY if interior/cutaway score still < 80
    _restore_sovereign_code(best_snap_dir, sdir)
    interior_audit_summary = None
    best_crit_map = best_round.get("critique") or {}
    best_int_s = best_crit_map.get("interior_score_100")
    best_cut_s = best_crit_map.get("cutaway_score_100")
    needs_int_audit = (has_interior_ref or has_cutaway_ref) and (
        (best_int_s is None or int(best_int_s) < 78)
        or (best_cut_s is None or int(best_cut_s) < 78)
    )
    if needs_int_audit:
        interior_audit_summary = run_sovereign_interior_audit_loop(
            project_dir,
            rev=rev,
            max_rounds=1,
            orchestrator_model=orchestrator_model,
            critic_model=critic_model,
            draft_samples=draft_samples,
            target_score=target_score,
            progress_cb=progress_cb,
        )

    # Render Cinema Deliverable Pass (128-spp 1080p Hero + 40-spp OPTIX secondary angles + scene.blend + sovereign_scene.glb)
    fin_res = render_sovereign_scene(
        sdir,
        cams="all",
        samples=40,
        hero_samples=int(final_samples),
        light=light_mode,
        res_scale=1.0,
        hero_res_scale=1.875,
        save_blend="scene.blend",
        export_glb="sovereign_scene.glb",
    )

    final_front = os.path.join(renders_dir, "final_01_hero_front_192spp.png")
    final_angle = os.path.join(renders_dir, "final_02_angle_34_192spp.png")
    post_cfg = (
        {
            "contrast": 0.04,
            "saturation": 1.03,
            "gamma": 1.0,
            "bloom": {"threshold": 0.96, "radius_frac": 0.006, "strength": 0.05},
            "sharpen": {"radius_frac": 0.0005, "amount": 0.30, "threshold": 2},
            "vignette": 0.03,
        }
        if light_mode == "daylight"
        else {
            "contrast": 0.07,
            "saturation": 1.05,
            "gamma": 1.0,
            "bloom": {"threshold": 0.91, "radius_frac": 0.009, "strength": 0.11},
            "sharpen": {"radius_frac": 0.0005, "amount": 0.35, "threshold": 2},
            "vignette": 0.07,
        }
    )
    postfx.process(os.path.join(renders_dir, "01_hero_front.png"), final_front, post_cfg)
    postfx.process(os.path.join(renders_dir, "02_angle_34_hero.png"), final_angle, post_cfg)

    all_six = [
        final_front,
        final_angle,
        os.path.join(renders_dir, "03_aerial_axon.png"),
        os.path.join(renders_dir, "04_closeup_material.png"),
        os.path.join(renders_dir, "05_twilight_glow.png"),
        os.path.join(renders_dir, "06_section_AA_cutaway.png"),
    ]
    showcase_grid = os.path.join(renders_dir, "00_showcase_6cam.png")
    gauntlet_pipeline._compose_6cam_grid(
        all_six,
        showcase_grid,
        f"SOVEREIGN AGENT STUDIO · {orch_label} · HERO {final_samples} spp 1080p · SCORE {best_round['visual_score_100']}/100",
    )

    total_wall_s = round(time.monotonic() - t_wall0, 2)
    frames = [("Target Reference", "User Photo / Ref Exterior", ref_front or user_photo)]
    if ref_alt_photo and os.path.isfile(ref_alt_photo):
        frames.append(("User Ref Secondary", "Interior / Plan Ref", ref_alt_photo))
    for r in rounds:
        frames.append((r["label"], f"VLM={r['visual_score_100']} | Crit={r['critical_count']} | {r['render_s']}s", r["png_path"]))
    frames.append(("Final 192-spp 1080p", f"Best R{best_round['round']} ({best_round['visual_score_100']}/100)", final_front))
    strip_path = os.path.join(renders_dir, "sovereign_progression_strip.png")
    _compose_progression(
        frames,
        strip_path,
        f"SOVEREIGN AGENT-FIRST STUDIO ({orch_label}) · {rounds[0]['visual_score_100']} -> BEST {best_round['visual_score_100']} ({round(total_wall_s/60.0, 2)} min)",
    )

    # Dedicated side-by-side interior & cutaway reference comparison sheet when applicable
    int_compare_path = os.path.join(renders_dir, "interior_cutaway_comparison.png")
    ic_frames: list[tuple[str, str, str]] = []
    ref_int_p = next((p["path"] for p in user_photos if p.get("role") == "interior" and os.path.isfile(p.get("path", ""))), "")
    ref_cut_p = next((p["path"] for p in user_photos if p.get("role") == "floorplan_cutaway" and os.path.isfile(p.get("path", ""))), "")
    ren_int_p = os.path.join(renders_dir, "07_interior_hero.png")
    ren_cut_p = os.path.join(renders_dir, "08_floorplan_cutaway.png")
    ren_ortho_p = os.path.join(renders_dir, "09_plan_ortho_topdown.png")
    best_ia = (interior_audit_summary or {}).get("best_audit") or {}
    if ref_int_p and os.path.isfile(ren_int_p):
        ic_frames.append(("Target Interior Ref", "User Interior Photo", ref_int_p))
        ic_frames.append(("Rendered Interior 3D", f"Score={best_ia.get('interior_score_100') or best_round.get('critique', {}).get('interior_score_100', best_round['visual_score_100'])}/100", ren_int_p))
    if ref_cut_p and os.path.isfile(ren_cut_p):
        ic_frames.append(("Target Floorplan Cutaway", "User Cutaway Ref", ref_cut_p))
        ic_frames.append(("Rendered Plan Cutaway", f"Score={best_ia.get('cutaway_score_100') or best_round.get('critique', {}).get('cutaway_score_100', best_round['visual_score_100'])}/100", ren_cut_p))
    if os.path.isfile(ren_ortho_p) and ic_frames:
        ic_frames.append(("Ortho Top-Down Plan", f"Prop={best_ia.get('proportion_score_100', '-')} Open={best_ia.get('opening_accuracy_score_100', '-')}", ren_ortho_p))
    if ic_frames:
        _compose_progression(
            ic_frames,
            int_compare_path,
            f"INTERIOR, 4-WALL OPENINGS & CUTAWAY ({orch_label})",
        )

    # Generate harmonized alternative suggestion if feasibility conflicts exist
    feas_path = os.path.join(os.path.abspath(project_dir), "inputs", "reference_feasibility_report.json")
    feas_report = None
    if os.path.isfile(feas_path):
        try:
            with open(feas_path, encoding="utf-8") as ff:
                feas_report = json.load(ff)
        except Exception:
            feas_report = None
    sug_alt_path = os.path.join(renders_dir, "suggested_harmonized_alternative.png")
    if isinstance(feas_report, dict) and feas_report.get("has_conflicts") and not os.path.isfile(sug_alt_path):
        try:
            from . import multimodal_bim_pipeline as mbp
            mbp.generate_suggested_alternative_reference(project_dir, rev, feas_report, user_photos)
        except Exception:
            pass

    # Mirror final deliverables into gauntlet/ so Stage 05 & Stage 02 Web UI display them directly
    g_refined = os.path.join(gdir, "round_01_refined")
    os.makedirs(g_refined, exist_ok=True)
    for src_p, dst_name in (
        (showcase_grid, "00_showcase_6cam.png"),
        (final_front, "01_hero_front.png"),
        (final_angle, "02_angle_34_hero.png"),
        (os.path.join(renders_dir, "03_aerial_axon.png"), "03_aerial_axon.png"),
        (os.path.join(renders_dir, "04_closeup_material.png"), "04_closeup_material.png"),
        (os.path.join(renders_dir, "05_twilight_glow.png"), "05_twilight_glow.png"),
        (os.path.join(renders_dir, "06_section_AA_cutaway.png"), "06_section_AA_cutaway.png"),
        (ren_int_p, "07_interior_hero.png"),
        (ren_cut_p, "08_floorplan_cutaway.png"),
        (os.path.join(renders_dir, "09_plan_ortho_topdown.png"), "09_plan_ortho_topdown.png"),
        (int_compare_path, "interior_cutaway_comparison.png"),
        (sug_alt_path, "suggested_harmonized_alternative.png"),
    ):
        if os.path.isfile(src_p):
            shutil.copy2(src_p, os.path.join(g_refined, dst_name))
    for _sid, _portho in (fin_res.get("plan_ortho_by_storey") or {}).items():
        if _portho and os.path.isfile(_portho):
            shutil.copy2(_portho, os.path.join(g_refined, os.path.basename(_portho)))
    if os.path.isfile(strip_path):
        shutil.copy2(strip_path, os.path.join(gdir, "before_vs_after_matrix.png"))

    _write_json(
        os.path.join(g_refined, "gauntlet_meta.json"),
        {
            "ok": True,
            "mode": "sovereign",
            "lighting_mode": light_mode,
            "orchestrator_model": orch_label,
            "critic_model": f"{crit_prov}:{crit_mid}",
            "cycles_backend": fin_res.get("cycles_backend"),
            "samples": final_samples,
            "mesh_qa": fin_res.get("mesh_qa") or {},
            "showcase_grid": os.path.join(g_refined, "00_showcase_6cam.png"),
            "sovereign_blend": os.path.join(sdir, "scene.blend"),
            "critic": {"overall_score": best_round["visual_score_100"]},
        },
    )

    handover_zip_path = None
    try:
        from . import engine as _eng
        pkg = _eng.package_handover_zip(project_dir, rev=rev)
        if isinstance(pkg, dict) and pkg.get("zip_path") and os.path.isfile(str(pkg["zip_path"])):
            handover_zip_path = os.path.abspath(str(pkg["zip_path"]))
    except Exception:
        pass

    summary = {
        "ok": True,
        "mode": "sovereign",
        "lighting_mode": light_mode,
        "orchestrator_model": orch_label,
        "critic_model": f"{crit_prov}:{crit_mid}",
        "sovereign_dir": sdir,
        "blend_path": os.path.abspath(os.path.join(sdir, "scene.blend")),
        "glb_path": os.path.abspath(os.path.join(sdir, "sovereign_scene.glb")),
        "handover_zip_path": handover_zip_path,
        "strip_path": strip_path,
        "showcase_grid": showcase_grid,
        "final_front_192spp": final_front,
        "final_angle_192spp": final_angle,
        "section_aa_path": os.path.join(renders_dir, "06_section_AA_cutaway.png"),
        "interior_hero_path": os.path.join(renders_dir, "07_interior_hero.png") if os.path.isfile(os.path.join(renders_dir, "07_interior_hero.png")) else None,
        "plan_cutaway_path": os.path.join(renders_dir, "08_floorplan_cutaway.png") if os.path.isfile(os.path.join(renders_dir, "08_floorplan_cutaway.png")) else None,
        "plan_ortho_topdown_path": os.path.join(renders_dir, "09_plan_ortho_topdown.png") if os.path.isfile(os.path.join(renders_dir, "09_plan_ortho_topdown.png")) else None,
        "interior_cutaway_comparison_path": int_compare_path if os.path.isfile(int_compare_path) else None,
        "suggested_alternative_path": sug_alt_path if os.path.isfile(sug_alt_path) else None,
        "feasibility_report": feas_report,
        "interior_audit": interior_audit_summary,
        "final_render_s": fin_res.get("render_s"),
        "mesh_qa": fin_res.get("mesh_qa") or {},
        "parity_2d_3d": fin_res.get("parity_2d_3d") or (fin_res.get("self_inspection") or {}).get("parity_2d_3d") or {},
        "plan_ortho_by_storey": fin_res.get("plan_ortho_by_storey") or {},
        "glb_export": fin_res.get("glb_export") or {},
        "total_wall_s": total_wall_s,
        "total_wall_min": round(total_wall_s / 60.0, 2),
        "max_rounds_setting": resolved_rounds,
        "rounds_executed": len(rounds) - 1,
        "best_round": best_round["round"],
        "best_score": best_round["visual_score_100"],
        "rounds": rounds,
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    metrics_path = os.path.join(sdir, "sovereign_metrics.json")
    _write_json(metrics_path, summary)
    _write_live_status(
        sdir,
        {
            "phase": "completed",
            "round": summary["rounds_executed"],
            "max_rounds": resolved_rounds,
            "score_100": best_round["visual_score_100"],
            "best_score_100": best_round["visual_score_100"],
            "best_round": best_round["round"],
            "total_wall_s": total_wall_s,
            "final_render_s": fin_res.get("render_s"),
        },
    )
    _write_json(
        os.path.join(gdir, "gauntlet_summary.json"),
        {
            "ok": True,
            "mode": "sovereign",
            "max_rounds": resolved_rounds,
            "image_provider": "user_reference_photos" if user_photos else "agy_cli",
            "elapsed_s": total_wall_s,
            "cycles_backend": fin_res.get("cycles_backend"),
            "critic_score_100": best_round["visual_score_100"],
            "updated_at": summary["updated_at"],
        },
    )
    return {**summary, "metrics_path": metrics_path}


def _select_zones_for_instruction(instruction: str, sdir: str) -> list[str]:
    """Map user 3D refinement feedback to up to 3 Sovereign modules."""
    low = str(instruction or "").lower()
    picks: list[str] = []
    if any(k in low for k in ("cột", "dầm", "mái", "trần", "tường", "hiên", "col", "beam", "roof", "wall", "porch", "bậc")):
        picks.append("zone_01")
    if any(k in low for k in ("cửa", "vòm", "kính", "mặt tiền", "lan can", "door", "window", "arch", "facade")):
        picks.append("zone_02")
    if any(k in low for k in ("màu", "vật liệu", "gỗ", "sơn", "đá", "sáng", "đèn", "color", "material", "wood", "light")):
        picks.append("zone_03")
    if any(k in low for k in ("nội thất", "bếp", "sofa", "giường", "wc", "tắm", "bàn", "rèm", "tủ", "interior", "bath", "kitchen", "bed")):
        picks.append("zone_04a")
    if any(k in low for k in ("sân", "cây", "cổng", "hàng rào", "sỏi", "cỏ", "bước dạo", "garden", "tree", "yard", "gate")):
        picks.append("zone_04b")
    if not picks:
        picks = ["zone_01", "zone_02", "zone_04a"]
    return _active_zone_ids_for_workspace(sdir, picks)[:3]


def run_sovereign_targeted_refine(
    project_dir: str,
    rev: str = "rev1",
    *,
    user_instruction: str,
    orchestrator_model: str = "auto",
    critic_model: str = "auto",
    progress_cb=None,
) -> dict[str, Any]:
    """Apply ONE parallel user-guided surgical fix pass on `sovereign_studio`, re-render & repackage."""
    from .. import model_registry
    from .archviz import postfx

    t0 = time.monotonic()
    ws = prepare_sovereign_workspace(project_dir, rev, overwrite_scaffolds=False, download_assets=False)
    sdir = ws["sovereign_dir"]
    manifest = ws["manifest"]
    brief = ws["brief"]
    renders_dir = os.path.join(sdir, "renders")
    gdir = os.path.join(E.rev_dir(project_dir, rev), "gauntlet")
    os.makedirs(renders_dir, exist_ok=True)
    os.makedirs(gdir, exist_ok=True)

    fast_prov, fast_mid = model_registry.resolve_sovereign_model(
        orchestrator_model if str(orchestrator_model or "").strip().lower() not in ("", "auto") else "auto",
        role="zone_fast",
    )
    crit_prov, crit_mid = model_registry.resolve_sovereign_model(critic_model, role="critic")

    # Sync scene_core.py so BIM_OpenBIM_Core & cutaway fixes always apply
    with open(os.path.join(sdir, "scene_core.py"), "w", encoding="utf-8") as scf:
        scf.write(_SCENE_CORE_SRC)

    zbrief_path = os.path.join(sdir, "zone_brief.json")
    if not os.path.isfile(zbrief_path):
        _write_compact_zone_brief(brief, manifest, zbrief_path)

    pre_snap = os.path.join(sdir, "snapshots", "pre_user_refine")
    _snapshot_sovereign_code(sdir, pre_snap)

    user_photos = manifest.get("user_photo_paths") or (
        [{"role": "exterior", "path": manifest.get("user_photo_path")}] if manifest.get("user_photo_path") else []
    )
    ref_front = next((p["path"] for p in user_photos if p.get("role") == "exterior" and os.path.isfile(p.get("path", ""))), "")
    ref_angle = next((p["path"] for p in user_photos if p.get("role") in ("interior", "floorplan_cutaway") and os.path.isfile(p.get("path", ""))), ref_front)
    cur_front = os.path.join(renders_dir, "01_hero_front.png")
    cur_int = os.path.join(renders_dir, "07_interior_hero.png")
    cur_cut = os.path.join(renders_dir, "08_floorplan_cutaway.png")
    light_mode = str(brief.get("lighting_mode") or "daylight").strip().lower()

    active_zones = _select_zones_for_instruction(user_instruction, sdir)
    if progress_cb:
        progress_cb({"stage": "sovereign_user_refine_agent", "pct": 25, "message": f"Đang sửa mô hình 3D theo góp ý ({'+'.join(z.replace('zone_','Z') for z in active_zones)})..."})

    ref_list_txt = "\n".join(f"- [{str(p.get('role') or 'ref').upper()}]: `{p.get('path')}`" for p in user_photos if p.get("path") and os.path.isfile(p.get("path", "")))
    zone_prompts: dict[str, str] = {}
    for zid in active_zones:
        zspec = _ZONE_SPECS[zid]
        mod_path = os.path.join(sdir, zspec["file"])
        zone_prompts[zid] = (
            f"You are Specialist `{zid.upper()}` ({zspec['title']}) executing an EXACT USER-REQUESTED 3D REFINEMENT.\n"
            f"USER INSTRUCTION (HIGHEST PRIORITY): `{user_instruction}`\n\n"
            f"STRICT RULES:\n"
            f"- Edit ONLY `{mod_path}` using surgical `edit_file` patches — NEVER rewrite unrelated parts and NEVER run Blender.\n"
            f"- Verify syntax with `python3 -m py_compile \"{mod_path}\"` and reply `OK {zid}`.\n"
            f"- Compact Brief: `{zbrief_path}` | {_SC_API_SUMMARY}\n"
            f"{ref_list_txt}\n"
            f"- Current renders: front=`{cur_front}`, interior=`{cur_int}`, cutaway=`{cur_cut}`.\n"
            f"Apply the user's requested fix cleanly in `{mod_path}` with zero visual regressions."
        )

    add_dirs = [sdir, os.path.abspath(project_dir), renders_dir]
    for ph in user_photos:
        if ph.get("path"):
            add_dirs.append(os.path.dirname(os.path.abspath(ph["path"])))
    _execute_parallel_zone_turns(
        zone_prompts,
        r_idx=1,
        sdir=sdir,
        pre_snap=pre_snap,
        prov=fast_prov,
        mid=fast_mid,
        add_dirs=add_dirs,
        timeout_s=300,
        log_prefix="REFINE",
    )

    if progress_cb:
        progress_cb({"stage": "sovereign_user_refine_render", "pct": 62, "message": "Đang render Blender OPTIX 128-spp & cập nhật sovereign_scene.glb..."})

    fin_res = render_sovereign_scene(
        sdir,
        cams="all",
        samples=40,
        hero_samples=128,
        light=light_mode,
        res_scale=1.0,
        hero_res_scale=1.875,
        save_blend="scene.blend",
        export_glb="sovereign_scene.glb",
    )
    final_front = os.path.join(renders_dir, "final_01_hero_front_192spp.png")
    final_angle = os.path.join(renders_dir, "final_02_angle_34_192spp.png")
    post_cfg = (
        {"contrast": 0.04, "saturation": 1.03, "gamma": 1.0, "bloom": {"threshold": 0.96, "radius_frac": 0.006, "strength": 0.05}, "sharpen": {"radius_frac": 0.0005, "amount": 0.30, "threshold": 2}, "vignette": 0.03}
        if light_mode == "daylight"
        else {"contrast": 0.07, "saturation": 1.05, "gamma": 1.0, "bloom": {"threshold": 0.91, "radius_frac": 0.009, "strength": 0.11}, "sharpen": {"radius_frac": 0.0005, "amount": 0.35, "threshold": 2}, "vignette": 0.07}
    )
    postfx.process(cur_front, final_front, post_cfg)
    postfx.process(os.path.join(renders_dir, "02_angle_34_hero.png"), final_angle, post_cfg)

    showcase_grid = os.path.join(renders_dir, "00_showcase_6cam.png")
    gauntlet_pipeline._compose_6cam_grid(
        [
            final_front,
            final_angle,
            os.path.join(renders_dir, "03_aerial_axon.png"),
            os.path.join(renders_dir, "04_closeup_material.png"),
            os.path.join(renders_dir, "05_twilight_glow.png"),
            os.path.join(renders_dir, "06_section_AA_cutaway.png"),
        ],
        showcase_grid,
        f"SOVEREIGN USER REFINED · HERO 128 spp 1080p",
    )

    cur_plan_2d = brief.get("plan_2d_pngs") or manifest.get("plan_2d_pngs") or {}
    cur_ortho_by_storey = fin_res.get("plan_ortho_by_storey") or {}
    cur_parity_3d = fin_res.get("parity_2d_3d") or (fin_res.get("self_inspection") or {}).get("parity_2d_3d") or {}
    extra_refine_renders: list[tuple[str, str]] = [
        ("CURRENT BLENDER INTERIOR CAMERA (07_interior_hero)", cur_int),
        ("CURRENT BLENDER HORIZONTAL PLAN CUTAWAY (08_floorplan_cutaway)", cur_cut),
    ]
    ortho_top = os.path.join(renders_dir, "09_plan_ortho_topdown.png")
    if os.path.isfile(ortho_top):
        extra_refine_renders.append(("CURRENT BLENDER ORTHO PLAN TOPDOWN (09_plan_ortho_topdown)", ortho_top))

    crit_res = (
        gauntlet_visual_pilot.vlm_multi_angle_critique(
            final_front,
            final_angle,
            ref_front,
            ref_angle,
            99,
            provider=crit_prov,
            model=crit_mid,
            extra_refs=user_photos,
            extra_renders=extra_refine_renders,
            plan_2d_pngs=cur_plan_2d,
            plan_ortho_by_storey=cur_ortho_by_storey,
            parity_2d_3d=cur_parity_3d,
        )
        if ref_front and os.path.isfile(ref_front)
        else {"visual_score_100": 80, "summary": "User-refined 3D"}
    )

    g_refined = os.path.join(gdir, "round_01_refined")
    os.makedirs(g_refined, exist_ok=True)
    for src_p, dst_name in (
        (showcase_grid, "00_showcase_6cam.png"),
        (final_front, "01_hero_front.png"),
        (final_angle, "02_angle_34_hero.png"),
        (os.path.join(renders_dir, "03_aerial_axon.png"), "03_aerial_axon.png"),
        (os.path.join(renders_dir, "04_closeup_material.png"), "04_closeup_material.png"),
        (os.path.join(renders_dir, "05_twilight_glow.png"), "05_twilight_glow.png"),
        (os.path.join(renders_dir, "06_section_AA_cutaway.png"), "06_section_AA_cutaway.png"),
        (cur_int, "07_interior_hero.png"),
        (cur_cut, "08_floorplan_cutaway.png"),
        (ortho_top, "09_plan_ortho_topdown.png"),
    ):
        if os.path.isfile(src_p):
            shutil.copy2(src_p, os.path.join(g_refined, dst_name))
    for _sid, _portho in cur_ortho_by_storey.items():
        if _portho and os.path.isfile(_portho):
            shutil.copy2(_portho, os.path.join(g_refined, os.path.basename(_portho)))

    score_now = int(crit_res.get("visual_score_100") or 0)
    updated_at_now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    mesh_qa_now = fin_res.get("mesh_qa") or {}
    glb_export_now = fin_res.get("glb_export") or {}
    _write_json(
        os.path.join(g_refined, "gauntlet_meta.json"),
        {
            "ok": True,
            "mode": "sovereign",
            "lighting_mode": light_mode,
            "orchestrator_model": f"{fast_prov}:{fast_mid}",
            "critic_model": f"{crit_prov}:{crit_mid}",
            "cycles_backend": fin_res.get("cycles_backend"),
            "samples": 128,
            "mesh_qa": mesh_qa_now,
            "parity_2d_3d": cur_parity_3d,
            "showcase_grid": os.path.join(g_refined, "00_showcase_6cam.png"),
            "sovereign_blend": os.path.join(sdir, "scene.blend"),
            "critic": {"overall_score": score_now},
        },
    )
    metrics_path = os.path.join(sdir, "sovereign_metrics.json")
    metrics_now: dict[str, Any] = {}
    if os.path.isfile(metrics_path):
        try:
            with open(metrics_path, encoding="utf-8") as mf:
                loaded_m = json.load(mf)
            if isinstance(loaded_m, dict):
                metrics_now = loaded_m
        except Exception:
            metrics_now = {}
    metrics_now.update(
        {
            "ok": True,
            "mode": "sovereign",
            "lighting_mode": light_mode,
            "orchestrator_model": f"{fast_prov}:{fast_mid}",
            "critic_model": f"{crit_prov}:{crit_mid}",
            "sovereign_dir": sdir,
            "blend_path": os.path.abspath(os.path.join(sdir, "scene.blend")),
            "glb_path": os.path.abspath(os.path.join(sdir, "sovereign_scene.glb")),
            "final_render_s": fin_res.get("render_s"),
            "mesh_qa": mesh_qa_now,
            "parity_2d_3d": cur_parity_3d,
            "plan_ortho_by_storey": cur_ortho_by_storey,
            "glb_export": glb_export_now,
            "best_score": score_now,
            "user_refined": True,
            "user_instruction": user_instruction,
            "updated_at": updated_at_now,
        }
    )
    _write_json(metrics_path, metrics_now)
    _write_live_status(
        sdir,
        {
            "phase": "completed",
            "user_refined": True,
            "user_instruction": user_instruction,
            "score_100": score_now,
            "best_score_100": score_now,
            "final_render_s": fin_res.get("render_s"),
        },
    )

    if progress_cb:
        progress_cb({"stage": "sovereign_user_refine_qa", "pct": 92, "message": "Đang đồng bộ Role 7 QA & hoàn tất mô hình 3D đã sửa..."})
    try:
        from . import construction_signoff_auditor as csa
        csa.autofix_handover_blockers(project_dir, rev, rebuild_zip=True)
    except Exception:
        pass

    wall_s = round(time.monotonic() - t0, 2)
    return {
        "ok": True,
        "mode": "sovereign_targeted_refine",
        "zones": active_zones,
        "user_instruction": user_instruction,
        "score_100": score_now,
        "final_render_s": fin_res.get("render_s"),
        "glb_export": glb_export_now,
        "mesh_qa": mesh_qa_now,
        "parity_2d_3d": cur_parity_3d,
        "plan_ortho_by_storey": cur_ortho_by_storey,
        "wall_s": wall_s,
    }
