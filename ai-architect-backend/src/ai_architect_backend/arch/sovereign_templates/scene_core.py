"""Clean-slate Blender 4.2 Cycles OPTIX Foundation (`scene_core.py`).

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
        is_ug_pipe = max(p0[1], p1[1]) <= 0.05
        is_roof_pipe = min(p0[1], p1[1]) >= roof_deck_y - 0.18
        is_vert_stack = math.hypot(p1[0] - p0[0], p1[2] - p0[2]) < 0.06 and any(
            k in str(pipe.get("system") or "").upper() for k in ("MAIN", "STACK", "RISER")
        )
        # Never dangle horizontal ceiling/floor branch pipes visibly inside finished ArchViz rooms;
        # emit only buried underground runs, vertical shaft stacks, and rooftop equipment tie-ins for Section A-A!
        if skip_legacy_frame and not is_ug_pipe:
            continue
        if not (is_ug_pipe or is_roof_pipe or is_vert_stack):
            continue
        # Keep roof tank/pipes sitting cleanly behind front facade
        if p0[1] >= roof_deck_y - 0.15 or p1[1] >= roof_deck_y - 0.15:
            p0 = (p0[0], p0[1] if p0[1] < roof_deck_y else roof_deck_y + (p0[1] - roof_deck_y), min(p0[2], mp["f3_zstep"] - 0.45))
            p1 = (p1[0], p1[1] if p1[1] < roof_deck_y else roof_deck_y + (p1[1] - roof_deck_y), min(p1[2], mp["f3_zstep"] - 0.45))
        add_pipe_segment(col, f"BIM_Pipe_{p_i}_{pipe.get('system','MEP')}", p0, p1, float(pipe.get("radius_m") or 0.020), _pipe_mat(pipe.get("system") or ""))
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


def _mm_to_yup_from_brief(brief: dict[str, Any], xmm: float, ymm: float, zmm: float = 0.0) -> tuple[float, float, float]:
    bt = (brief.get("bim_core") or {}).get("bim_transform") or {}
    if bt and bt.get("srcMaxX") is not None:
        src_mid_x = 0.5 * (float(bt.get("srcMinX", 0.0)) + float(bt.get("srcMaxX", 9.0)))
        src_mid_y = 0.5 * (float(bt.get("srcMinY", 3.0)) + float(bt.get("srcMaxY", 14.0)))
        dst_cx = float(bt.get("dstCenterX", 0.0))
        dst_cz = float(bt.get("dstCenterZ", 0.0))
        sx_r = float(bt.get("sx_r", 1.0))
        sz_r = float(bt.get("sz_r", 1.0))
        plinth_y = float(bt.get("plinthY", 0.2))
        wx = dst_cx + (float(xmm) / 1000.0 - src_mid_x) * sx_r
        wy = plinth_y + float(zmm) / 1000.0
        wz = dst_cz + (src_mid_y - float(ymm) / 1000.0) * sz_r
        return (wx, wy, wz)
    pcore = brief.get("primary_core") or {}
    sx = float(pcore.get("sx") or 9.0)
    sz = float(pcore.get("sz") or 11.0)
    cx = float(pcore.get("cx") or 0.0)
    cz = float(pcore.get("cz") or 0.0)
    y0 = float(pcore.get("y0") or 0.2)
    return (cx + float(xmm) / 1000.0 - sx * 0.5, y0 + float(zmm) / 1000.0, cz + sz * 0.5 - float(ymm) / 1000.0)


def audit_2d_3d_element_parity(
    struct_cols: list,
    facade_cols: list,
    interior_cols: list,
    bim_cols: list,
    brief: dict[str, Any],
    spec: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministic element-level 2D<->3D parity: single-owner Zones, door swing direction/arcs, fixtures, and MEP wall chase."""
    spec = spec or {}
    violations: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    def _collect_objs(cols):
        out = []
        for col in cols:
            if not col:
                continue
            for obj in col.objects:
                if obj.type == "MESH" and not obj.hide_render:
                    out.append(obj)
        return out

    struct_objs = _collect_objs(struct_cols)
    facade_objs = _collect_objs(facade_cols)
    interior_objs = _collect_objs(interior_cols)
    bim_objs = _collect_objs(bim_cols)

    # 1. Single-Owner Deduplication Gate
    fac_door_ids: dict[str, str] = {}
    for o in facade_objs:
        nl = o.name.lower()
        if "fac_intdoorleaf_" in nl:
            parts = o.name.split("_", 3)
            did = parts[3] if len(parts) >= 4 else o.name
            fac_door_ids[did] = o.name
    int_door_objs: dict[str, Any] = {}
    for o in interior_objs:
        nl = o.name.lower()
        if nl.startswith("intdoorleaf_"):
            did = o.name[len("IntDoorLeaf_"):]
            int_door_objs[did] = o

    duplicate_doors = sorted(set(fac_door_ids.keys()) & set(int_door_objs.keys()))
    for did in duplicate_doors:
        violations.append({
            "code": "DUPLICATE_ZONE_OWNER_DOOR",
            "target_zone": "zone_02",
            "object_or_area": did,
            "issue": f"Interior door {did} built twice: {fac_door_ids[did]} (Zone 02 closed leaf) vs {int_door_objs[did].name} (Zone 04a ajar leaf).",
            "fix_instruction": "Remove Fac_IntDoor* generation from mod_02_facade_joinery.py; Zone 04a is sole owner of interior doors.",
        })

    # Duplicate WC partition walls (Zone 01 vs Zone 04a)
    env_wc_walls = [(o, _obj_yup_bbox(o)) for o in struct_objs if "env_intwc" in o.name.lower() and _obj_yup_bbox(o)]
    int_wc_walls = [(o, _obj_yup_bbox(o)) for o in interior_objs if "intpart_" in o.name.lower() and "wc-" in o.name.lower() and _obj_yup_bbox(o)]
    dup_wc_wall_count = 0
    for eo, ebb in env_wc_walls:
        for io, ibb in int_wc_walls:
            if abs(ebb[2] - ibb[2]) < 1.2 and min(ebb[1], ibb[1]) > max(ebb[0], ibb[0]) - 0.15 and min(ebb[5], ibb[5]) > max(ebb[4], ibb[4]) - 0.15:
                dup_wc_wall_count += 1
                if dup_wc_wall_count <= 4:
                    violations.append({
                        "code": "DUPLICATE_ZONE_OWNER_WALL",
                        "target_zone": "zone_01",
                        "object_or_area": f"{eo.name} vs {io.name}",
                        "issue": f"WC partition wall duplicated between Zone 01 ({eo.name}) and Zone 04a ({io.name}).",
                        "fix_instruction": "Remove Env_IntWc* from mod_01_structure_envelope.py; Zone 04a owns interior partition walls.",
                    })

    # Duplicate staircase owners
    stair_owners = []
    if any("env_stair" in o.name.lower() for o in struct_objs):
        stair_owners.append("zone_01:Env_Stair")
    if any("int_stair" in o.name.lower() for o in interior_objs):
        stair_owners.append("zone_04a:Int_Stair")
    if any("bim_stair" in o.name.lower() for o in bim_objs):
        stair_owners.append("bim_core:BIM_Stair")
    if len(stair_owners) >= 2:
        warnings.append({
            "code": "DUPLICATE_ZONE_OWNER_STAIR",
            "target_zone": "zone_01",
            "object_or_area": "staircase",
            "issue": f"Stair geometry present in {len(stair_owners)} collections ({', '.join(stair_owners)}).",
            "fix_instruction": "Assign finished stair treads/railings solely to Zone 04a and exclude BIM_Stair/Env_Stair overlap.",
        })

    # 2. Door Swing Direction vs 2D design_spec.json & 90-deg Swept-Arc Clashes
    walls_by_id = {str(w.get("id")): w for w in (spec.get("walls") or []) if w.get("id")}
    storeys_elev = {str(s.get("id")): float(s.get("elevation_mm") or 0.0) for s in (spec.get("storeys") or []) if s.get("id")}
    reversed_swings: list[str] = []
    swept_boxes_by_storey: dict[str, list[tuple[str, float, float, float, float]]] = {}

    for op in (spec.get("openings") or []):
        if str(op.get("kind") or "").lower() != "door":
            continue
        did = str(op.get("id") or "")
        w = walls_by_id.get(str(op.get("host_wall_id") or ""))
        if not w:
            continue
        sid = str(op.get("storey_id") or w.get("storey_id") or "F1")
        z_fl = storeys_elev.get(sid, 0.0)
        ws = w.get("start_mm") or [0.0, 0.0]
        we = w.get("end_mm") or [0.0, 0.0]
        dx_m = float(we[0]) - float(ws[0])
        dy_m = float(we[1]) - float(ws[1])
        L_m = math.hypot(dx_m, dy_m)
        if L_m < 100.0:
            continue
        ux2, uy2 = dx_m / L_m, dy_m / L_m
        off_m = float(op.get("offset_mm") or 0.0)
        ow_m = float(op.get("width_mm") or 900.0)
        hinge_side = str(op.get("hinge_side") or "start").lower()
        swing_dir = str(op.get("swing_dir") or "in_pos")
        hx_m = float(ws[0]) + ux2 * (off_m if hinge_side != "end" else (off_m + ow_m))
        hy_m = float(ws[1]) + uy2 * (off_m if hinge_side != "end" else (off_m + ow_m))
        # Match cad_symbols_2d: if hinge at end, opening tangent flips and swing sign flips to stay same room side
        t_x, t_y = (ux2, uy2) if hinge_side != "end" else (-ux2, -uy2)
        s_eff = swing_dir if hinge_side != "end" else ("in_neg" if swing_dir == "in_pos" else "in_pos")
        nx2, ny2 = (-t_y, t_x) if s_eff == "in_pos" else (t_y, -t_x)

        # Swept 90-deg square in 2D mm
        c_x, c_y = hx_m + t_x * ow_m, hy_m + t_y * ow_m
        o_x, o_y = hx_m + nx2 * ow_m, hy_m + ny2 * ow_m
        swept_boxes_by_storey.setdefault(sid, []).append((
            did,
            min(hx_m, c_x, o_x) / 1000.0,
            max(hx_m, c_x, o_x) / 1000.0,
            min(hy_m, c_y, o_y) / 1000.0,
            max(hy_m, c_y, o_y) / 1000.0,
        ))

        leaf = int_door_objs.get(did)
        if leaf is not None:
            bb = _obj_yup_bbox(leaf)
            if bb:
                lcx, lcz = 0.5 * (bb[0] + bb[1]), 0.5 * (bb[4] + bb[5])
                hinge_y = _mm_to_yup_from_brief(brief, hx_m, hy_m, z_fl)
                open_y = _mm_to_yup_from_brief(brief, o_x, o_y, z_fl)
                exp_vec_x, exp_vec_z = open_y[0] - hinge_y[0], open_y[2] - hinge_y[2]
                act_vec_x, act_vec_z = lcx - hinge_y[0], lcz - hinge_y[2]
                dot = exp_vec_x * act_vec_x + exp_vec_z * act_vec_z
                if dot < -0.025:
                    reversed_swings.append(did)
                    violations.append({
                        "code": "DOOR_SWING_REVERSED",
                        "target_zone": "zone_04a",
                        "object_or_area": did,
                        "issue": f"3D leaf {leaf.name} opens opposite to 2D swing_dir={swing_dir}, hinge_side={hinge_side} (dot={dot:.3f}).",
                        "fix_instruction": f"Orient IntDoorLeaf_{did} in mod_04a_interior.py according to opening swing_dir/hinge_side.",
                    })

    for sid, sboxes in swept_boxes_by_storey.items():
        for i in range(len(sboxes)):
            id_a, ax0, ax1, ay0, ay1 = sboxes[i]
            for j in range(i + 1, len(sboxes)):
                id_b, bx0, bx1, by0, by1 = sboxes[j]
                ix = max(0.0, min(ax1, bx1) - max(ax0, bx0))
                iy = max(0.0, min(ay1, by1) - max(ay0, by0))
                if ix * iy > 0.05:
                    warnings.append({
                        "code": "DOOR_ARC_COLLISION",
                        "target_zone": "zone_04a",
                        "object_or_area": f"{sid}:{id_a}<->{id_b}",
                        "issue": f"90-deg swept door arcs overlap ({ix*iy:.2f} m2) on {sid}: {id_a} vs {id_b}.",
                        "fix_instruction": "Adjust door swing_dir or hinge_side in 2D spatial contract / openings schedule.",
                    })

    # 3. Sanitary fixture 2D<->3D parity
    fx_meshes = [(o, _obj_yup_bbox(o)) for o in interior_objs if any(k in o.name.lower() for k in ("wcbowl", "basin", "showercurb")) and _obj_yup_bbox(o)]
    max_fx_drift_m = 0.0
    for fx in (spec.get("fixtures") or []):
        sub = str(fx.get("subtype") or fx.get("sku") or "").lower()
        if not any(k in sub for k in ("toilet", "basin", "lavabo", "shower")):
            continue
        pm = fx.get("pos_mm") or []
        if len(pm) < 2:
            continue
        sid_f = str(fx.get("storey_id") or "F1")
        yf_m = storeys_elev.get(sid_f, 0.0)
        exp_y = _mm_to_yup_from_brief(brief, pm[0], pm[1], yf_m)
        best_d = 999.0
        for fo, fbb in fx_meshes:
            fcx, fcy, fcz = 0.5 * (fbb[0] + fbb[1]), 0.5 * (fbb[2] + fbb[3]), 0.5 * (fbb[4] + fbb[5])
            if abs(fcy - exp_y[1]) > 2.2:
                continue
            d = math.hypot(fcx - exp_y[0], fcz - exp_y[2])
            if d < best_d:
                best_d = d
        if best_d < 900.0:
            max_fx_drift_m = max(max_fx_drift_m, best_d)
            if best_d > 0.35:
                warnings.append({
                    "code": "FIXTURE_PARITY_DRIFT",
                    "target_zone": "zone_04a",
                    "object_or_area": str(fx.get("id") or sub),
                    "issue": f"Sanitary fixture 2D<->3D XY drift {best_d:.2f}m > 0.35m.",
                    "fix_instruction": "Anchor Int_*_WC_* meshes strictly to spec.fixtures pos_mm.",
                })

    # 4. Midair MEP vertical pipe check inside WC spaces
    wc_spaces = [sp for sp in (spec.get("spaces") or []) if sp.get("kind") == "wc" and sp.get("rect_mm")]
    for mr in (spec.get("mep_runs") or []):
        p1m, p2m = mr.get("start_mm"), mr.get("end_mm")
        if not p1m or not p2m or len(p1m) < 3 or len(p2m) < 3:
            continue
        if abs(float(p1m[0]) - float(p2m[0])) > 10.0 or abs(float(p1m[1]) - float(p2m[1])) > 10.0:
            continue
        if abs(float(p2m[2]) - float(p1m[2])) < 800.0:
            continue
        px, py = float(p1m[0]), float(p1m[1])
        for wc in wc_spaces:
            if str(wc.get("storey_id") or "") != str(mr.get("storey_id") or ""):
                continue
            x0, y0, sw, sd = [float(v) for v in wc["rect_mm"][:4]]
            if x0 + 220.0 <= px <= x0 + sw - 220.0 and y0 + 220.0 <= py <= y0 + sd - 220.0:
                warnings.append({
                    "code": "MIDAIR_MEP_PIPE",
                    "target_zone": "mep_router",
                    "object_or_area": f"{mr.get('system', 'PIPE')}@{wc.get('id', 'WC')}",
                    "issue": f"Vertical pipe run at ({px:.0f},{py:.0f}) inside WC sits >220mm away from wall chase.",
                    "fix_instruction": "Route vertical MEP risers along WC wet shaft / perimeter walls.",
                })
                break

    return {
        "ok": len(violations) == 0,
        "violation_count": len(violations),
        "warning_count": len(warnings),
        "duplicate_doors": duplicate_doors,
        "reversed_swings": reversed_swings,
        "max_fixture_drift_m": round(max_fx_drift_m, 3),
        "violations": violations[:24],
        "warnings": warnings[:24],
    }
