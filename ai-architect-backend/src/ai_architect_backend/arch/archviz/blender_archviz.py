"""Headless Blender 4.2 ArchViz PBR, CC0 3D Asset Instancer, Multi-Lighting, 360° Panorama & Video Engine (`blender_archviz.py`).

Runs inside Blender's embedded Python (`blender --background --python .../blender_archviz.py -- <job.json>`):
  1. Builds the exact BIM-synchronized architectural scene via `blender_arch.build_scene_from_spec(spec)`.
  2. Applies real-world physical-scale Cubic UVs in `bmesh` (`1.2m..3.0m` repeat, zero UV stretch) and upgrades
     solid-color materials to real CC0 PBR texture maps (`BaseColor` sRGB + `Roughness` Non-Color + `Normal` OpenGL)
     so BOTH Cycles renders AND exported `.glb` files (`building_visual_web.glb` / `building_visual_full.glb`) embed
     genuine PBR textures & images!
  3. Upgrades `LS-KOI-POND_Water` to crystal-clear refractive rippling water (`IOR=1.333`) with warm underwater LEDs
     & Koi silhouettes, plus Carport Timber Pergola rafters when `LS-DRIVEWAY-PARKING` is present.
  4. Imports verified CC0 3D glTF assets once into a template cache and spawns uniform-scale instances (`trees`,
     `shrubs`, `potted_plants`, `tea_set`, `vases`, `books`, `bowls`, `lanterns`), hiding replaced icosphere primitives.
  5. Renders:
     - Full Daylight Architectural & Interior Shot Suite (`01..09`) with Equirectangular CC0 HDRI + Sun + AgX
     - Dramatic Resort Twilight `Blue Hour` Hero Shots (`10_blue_hour_facade_hero.png`, `11_blue_hour_koi_garden.png`)
     - Interactive `360°` Equirectangular Panorama (`panorama/living_lounge_360.png`, 2:1)
     - Smooth Cosine-Eased Approach Walkthrough Video Frames (`video_frames/` -> encoded via `ffmpeg` to `walkthrough.mp4`)
"""
import json
import math
import os
import sys
import bpy
import bmesh
from mathutils import Euler, Quaternion, Vector

_ARCHVIZ_DIR = os.path.dirname(os.path.abspath(__file__))
_ARCH_DIR = os.path.dirname(_ARCHVIZ_DIR)
for _p in (_ARCH_DIR, _ARCHVIZ_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import blender_arch  # noqa: E402
import blender_fastops as _fops  # noqa: E402


def _apply_world_cubic_uvs(scale_by_mat_name: dict[str, tuple[float, float]]):
    """Assign exact real-world meter-scale cubic UVs to all architectural meshes without existing UVs,
    AND separate ceiling soffit material (`IST_GypsumCeiling`) on downward-facing faces of elevated `SLAB-*`
    so floor tile textures never appear on the ceiling below!
    """
    ceil_mat = bpy.data.materials.get("IST_GypsumCeiling") or bpy.data.materials.get("WallPrimary")
    processed_meshes = set()
    for ob in bpy.data.objects:
        if ob.type != "MESH" or not ob.data or ob.data.name in processed_meshes:
            continue
        if ob.name.startswith("AVZ_"):
            continue
        me = ob.data
        processed_meshes.add(me.name)
        is_elev_slab = ob.name.startswith("SLAB-F") and not ob.name.startswith("SLAB-F1")
        if is_elev_slab and ceil_mat and ceil_mat.name not in [m.name for m in me.materials if m]:
            me.materials.append(ceil_mat)
        ceil_idx = next((i for i, m in enumerate(me.materials) if m and ceil_mat and m.name == ceil_mat.name), 0)

        mat_name = me.materials[0].name if me.materials and me.materials[0] else ""
        sx_u, sy_v = scale_by_mat_name.get(mat_name, (1.8, 1.8))
        sx_u, sy_v = max(0.25, float(sx_u)), max(0.25, float(sy_v))
        sc_vec = ob.scale

        bm = bmesh.new()
        bm.from_mesh(me)
        uv_lay = bm.loops.layers.uv.active or bm.loops.layers.uv.new("UVMap")
        for face in bm.faces:
            n = face.normal
            if is_elev_slab and n.z < 0.5:
                face.material_index = ceil_idx
            nx, ny, nz = abs(n.x), abs(n.y), abs(n.z)
            for loop in face.loops:
                co = loop.vert.co
                wx, wy, wz = co.x * sc_vec.x, co.y * sc_vec.y, co.z * sc_vec.z
                if nz >= nx and nz >= ny:
                    u, v = wx / sx_u, wy / sy_v
                elif nx >= ny:
                    u, v = wy / sx_u, wz / sy_v
                else:
                    u, v = wx / sx_u, wz / sy_v
                loop[uv_lay].uv = (u, v)
        bm.to_mesh(me)
        bm.free()


def _hex_lin(h: str) -> tuple:
    h = (h or "#FFFFFF").lstrip("#")
    c = [int(h[k:k + 2], 16) / 255.0 for k in (0, 2, 4)]
    return tuple(((v / 12.92) if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) for v in c) + (1.0,)


def _upgrade_materials_to_pbr(material_mapping: dict, rules: dict = None) -> dict:
    """Wire real CC0 PBR Image Textures (`BaseColor`, `Roughness`, `Normal`) into existing Blender materials.
    Aliases, colour-preserve ratios (Color-Fidelity Lock), normal strength and glass overrides come from
    archviz_rules.json (material_aliases / albedo_preserve / glass_overrides)."""
    rules = rules or {}
    loaded_imgs: dict[str, bpy.types.Image] = {}

    def _load_img(path: str, non_color: bool = False):
        if path in loaded_imgs:
            return loaded_imgs[path]
        img = bpy.data.images.load(path, check_existing=True)
        if non_color:
            try:
                img.colorspace_settings.name = "Non-Color"
            except Exception:  # noqa: BLE001
                pass
        loaded_imgs[path] = img
        return img

    mat_name_aliases = {k: v for k, v in (rules.get("material_aliases") or {}).items() if not k.startswith("_")}
    ap = rules.get("albedo_preserve") or {}
    ap_by = ap.get("by_key") or {}
    ns = ap.get("normal_strength") or {}

    def _preserve(key_m: str, bname: str) -> float:
        v = ap_by.get(bname, ap_by.get(key_m, ap.get("default", 0.76)))
        return max(0.0, min(1.0, float(v)))

    def _normal_strength(bname: str) -> float:
        for sub, v in (ns.get("name_contains") or {}).items():
            if sub in bname:
                return float(v)
        return float(ns.get("default", 0.85))

    scale_by_bmat: dict[str, tuple[float, float]] = {}
    emis_follow = set((rules.get("emission_follows_texture") or {}).get("materials") or [])
    emis_linked: list = []
    upgraded_count = 0
    preserve_log = {}

    for key_m, minfo in (material_mapping or {}).items():
        maps = minfo.get("maps") or {}
        if not maps.get("base_color"):
            continue
        sc_xy = tuple(minfo.get("physical_scale_m") or [1.8, 1.8])
        cand_names = [key_m] + list(mat_name_aliases.get(key_m, []))
        for bname in cand_names:
            mat = bpy.data.materials.get(bname)
            if not mat or not mat.use_nodes:
                continue
            scale_by_bmat[mat.name] = sc_xy
            nt = mat.node_tree
            bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if not bsdf:
                continue
            if any(n.type == "TEX_IMAGE" for n in nt.nodes):
                continue

            keep = _preserve(key_m, mat.name)
            preserve_log[mat.name] = keep
            orig_col = tuple(bsdf.inputs["Base Color"].default_value)
            if keep < 1.0:
                tex_c = nt.nodes.new("ShaderNodeTexImage")
                tex_c.image = _load_img(maps["base_color"], non_color=False)
                if keep <= 0.0:
                    nt.links.new(tex_c.outputs["Color"], bsdf.inputs["Base Color"])
                else:
                    # result = design colour * keep + library map * (1 - keep)
                    mix_n = nt.nodes.new("ShaderNodeMix")
                    mix_n.data_type = "RGBA"
                    mix_n.blend_type = "MIX"
                    mix_n.inputs["Factor"].default_value = 1.0 - keep
                    mix_n.inputs[6].default_value = orig_col
                    nt.links.new(tex_c.outputs["Color"], mix_n.inputs[7])
                    nt.links.new(mix_n.outputs[2], bsdf.inputs["Base Color"])
                if mat.name in emis_follow and "Emission Color" in bsdf.inputs:
                    src_col = tex_c.outputs["Color"] if keep <= 0.0 else mix_n.outputs[2]
                    nt.links.new(src_col, bsdf.inputs["Emission Color"])
                    emis_linked.append(mat.name)

            if maps.get("roughness") and os.path.isfile(maps["roughness"]):
                tex_r = nt.nodes.new("ShaderNodeTexImage")
                tex_r.image = _load_img(maps["roughness"], non_color=True)
                nt.links.new(tex_r.outputs["Color"], bsdf.inputs["Roughness"])

            if maps.get("normal_gl") and os.path.isfile(maps["normal_gl"]):
                tex_n = nt.nodes.new("ShaderNodeTexImage")
                tex_n.image = _load_img(maps["normal_gl"], non_color=True)
                nmap = nt.nodes.new("ShaderNodeNormalMap")
                nmap.inputs["Strength"].default_value = _normal_strength(mat.name)
                nt.links.new(tex_n.outputs["Color"], nmap.inputs["Color"])
                nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

            upgraded_count += 1

    # Glass: clear Principled glass so the lit interior reads through (params per material from rules).
    g_rules = {k: v for k, v in (rules.get("glass_overrides") or {}).items() if not k.startswith("_") and isinstance(v, dict)}
    for g_mat in list(bpy.data.materials):
        gname = g_mat.name if g_mat.name in g_rules else _base_mat_name(g_mat.name)
        gp = g_rules.get(gname)
        if not (gp and g_mat.use_nodes):
            continue
        nt_g = g_mat.node_tree
        nt_g.nodes.clear()
        out_g = nt_g.nodes.new("ShaderNodeOutputMaterial")
        bsdf_g = nt_g.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf_g.inputs["Base Color"].default_value = _hex_lin(gp.get("base_hex") or "#F0FAFC")
        bsdf_g.inputs["Roughness"].default_value = float(gp.get("roughness", 0.015))
        bsdf_g.inputs["IOR"].default_value = float(gp.get("ior", 1.46))
        if "Transmission Weight" in bsdf_g.inputs:
            bsdf_g.inputs["Transmission Weight"].default_value = float(gp.get("transmission", 0.94))
        bsdf_g.inputs["Alpha"].default_value = float(gp.get("alpha", 0.26))
        if gp.get("specular_ior_level") is not None and "Specular IOR Level" in bsdf_g.inputs:
            # < 0.5 = less mirror-like glass, so the lit interior reads through (look-target knob)
            bsdf_g.inputs["Specular IOR Level"].default_value = float(gp["specular_ior_level"])
        surf = bsdf_g.outputs["BSDF"]
        if float(gp.get("translucency", 0.0)) > 0.0:
            # sheer fabric: part of the light passes diffusely THROUGH it (lamps behind a voile make it glow)
            tl_g = nt_g.nodes.new("ShaderNodeBsdfTranslucent")
            tl_g.inputs["Color"].default_value = _hex_lin(gp.get("translucent_hex") or gp.get("base_hex") or "#FFF6E8")
            mix_g = nt_g.nodes.new("ShaderNodeMixShader")
            mix_g.inputs["Fac"].default_value = max(0.0, min(1.0, float(gp["translucency"])))
            nt_g.links.new(bsdf_g.outputs["BSDF"], mix_g.inputs[1])
            nt_g.links.new(tl_g.outputs["BSDF"], mix_g.inputs[2])
            surf = mix_g.outputs["Shader"]
        nt_g.links.new(surf, out_g.inputs["Surface"])

    # Add warm backlit 3D signage wash (`FAC-*-SIGNAGE_TEXT_3D`) so restaurant/brand lettering glows warmly in Blue Hour!
    sign_m = bpy.data.materials.get("SignWhite3D")
    if sign_m and sign_m.use_nodes:
        bsdf_s = next((n for n in sign_m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf_s and "Emission Color" in bsdf_s.inputs:
            bsdf_s.inputs["Emission Color"].default_value = (1.0, 0.94, 0.82, 1.0)
            bsdf_s.inputs["Emission Strength"].default_value = 1.35

    return {"upgraded_materials": upgraded_count, "loaded_texture_images": len(loaded_imgs), "scale_by_bmat": scale_by_bmat,
            "albedo_preserve": preserve_log, "emission_follows_texture": emis_linked}


def _base_mat_name(name: str) -> str:
    """Blender names copies of a material 'Name.001', 'Name.002'...: rules written for 'Name' cover them too."""
    import re
    return re.sub(r"\.\d{3}$", "", name)


def _apply_context_glass(rules: dict) -> dict:
    """Neighbour glazing from data (archviz_rules.context_glass: material -> refl_boost / shade_hex): a higher mirror
    floor (Fresnel max) so the glass reflects sky and trees like real glazing instead of a flat black pane, and a
    lighter room behind it (the interior-shade panel colour). Works on the 'transparent + glossy' glass graph."""
    cg = rules.get("context_glass") or {}
    out = {"enabled": bool(cg.get("enabled")), "glass": [], "shade": []}
    if not out["enabled"]:
        return out
    for name, cfg in (cg.get("materials") or {}).items():
        m = bpy.data.materials.get(name)
        if not m or not m.use_nodes:
            continue
        mx = next((n for n in m.node_tree.nodes if n.type == "MATH" and n.operation == "MAXIMUM"), None)
        if mx is not None and cfg.get("refl_boost") is not None:
            mx.inputs[1].default_value = float(cfg["refl_boost"])
            out["glass"].append(name)
    for name, hexc in (cg.get("shade_hex") or {}).items():
        m = bpy.data.materials.get(name)
        b = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if m and m.use_nodes else None
        if b is not None:
            b.inputs["Base Color"].default_value = _hex_lin(hexc)
            out["shade"].append(name)
    return out


_WEATHERED: set = set()   # materials already aged in this Blender session


def _apply_weathering(rules: dict) -> dict:
    """Realistic ageing from data (archviz_rules.weathering.materials, fnmatch name -> knobs): large-scale tone patches
    (noise multiplies the base colour), roughness variation, and dirt that is strongest at the ground and fades with
    height (world Z). Works on whatever feeds the Principled BSDF (image or flat colour); never replaces a texture."""
    import fnmatch
    wr = rules.get("weathering") or {}
    out = {"enabled": bool(wr.get("enabled")), "materials": []}
    if not out["enabled"]:
        return out
    for pat, cfg in (wr.get("materials") or {}).items():
        if pat.startswith("_") or not isinstance(cfg, dict):
            continue
        for m in list(bpy.data.materials):
            if not fnmatch.fnmatch(m.name, pat) or not m.use_nodes or m.name in _WEATHERED:
                continue
            try:
                nt = m.node_tree
                bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
                if bsdf is None:
                    continue
                geo = nt.nodes.new("ShaderNodeNewGeometry")
                noise = nt.nodes.new("ShaderNodeTexNoise")
                noise.inputs["Scale"].default_value = float(cfg.get("scale", 0.9))
                noise.inputs["Detail"].default_value = 9.0
                noise.inputs["Roughness"].default_value = 0.6
                nt.links.new(geo.outputs["Position"], noise.inputs["Vector"])
                tone = nt.nodes.new("ShaderNodeMapRange")       # noise -> brightness 1-var .. 1
                tone.inputs["From Min"].default_value, tone.inputs["From Max"].default_value = 0.35, 0.65
                tone.inputs["To Min"].default_value, tone.inputs["To Max"].default_value = 1.0 - float(cfg.get("tone_var", 0.08)), 1.0
                tone.clamp = True
                nt.links.new(noise.outputs["Fac"], tone.inputs["Value"])
                sep = nt.nodes.new("ShaderNodeSeparateXYZ")
                nt.links.new(geo.outputs["Position"], sep.inputs["Vector"])
                dirt = nt.nodes.new("ShaderNodeMapRange")       # world Z: 0 = darkest .. dirt_height = clean
                dirt.inputs["From Min"].default_value, dirt.inputs["From Max"].default_value = 0.0, float(cfg.get("dirt_height_m", 1.1))
                dirt.inputs["To Min"].default_value, dirt.inputs["To Max"].default_value = 1.0 - float(cfg.get("dirt", 0.18)), 1.0
                dirt.clamp = True
                nt.links.new(sep.outputs["Z"], dirt.inputs["Value"])
                # dirt also breaks up with the noise so the line at the base is not a clean gradient
                mulv = nt.nodes.new("ShaderNodeMath"); mulv.operation = "MULTIPLY"
                nt.links.new(tone.outputs["Result"], mulv.inputs[0]); nt.links.new(dirt.outputs["Result"], mulv.inputs[1])
                inp = bsdf.inputs["Base Color"]
                mix = nt.nodes.new("ShaderNodeMixRGB"); mix.blend_type = "MULTIPLY"; mix.inputs["Fac"].default_value = 1.0
                if inp.is_linked:
                    src = inp.links[0].from_socket
                    nt.links.new(src, mix.inputs["Color1"])
                else:
                    mix.inputs["Color1"].default_value = inp.default_value
                nt.links.new(mulv.outputs["Value"], mix.inputs["Color2"])
                nt.links.new(mix.outputs["Color"], inp)
                rv = float(cfg.get("rough_var", 0.12))
                if rv > 0:
                    rin = bsdf.inputs["Roughness"]
                    sub = nt.nodes.new("ShaderNodeMath"); sub.operation = "SUBTRACT"; sub.inputs[1].default_value = 0.5
                    nt.links.new(noise.outputs["Fac"], sub.inputs[0])
                    mr = nt.nodes.new("ShaderNodeMath"); mr.operation = "MULTIPLY"; mr.inputs[1].default_value = rv
                    nt.links.new(sub.outputs["Value"], mr.inputs[0])
                    ad = nt.nodes.new("ShaderNodeMath"); ad.operation = "ADD"; ad.use_clamp = True
                    nt.links.new(mr.outputs["Value"], ad.inputs[1])
                    if rin.is_linked:
                        nt.links.new(rin.links[0].from_socket, ad.inputs[0])
                    else:
                        ad.inputs[0].default_value = rin.default_value
                    nt.links.new(ad.outputs["Value"], rin)
                _WEATHERED.add(m.name)
                out["materials"].append(m.name)
            except Exception as e:  # noqa: BLE001 - one odd material never stops the render
                out.setdefault("errors", []).append(f"{m.name}: {str(e)[:120]}")
    return out


def material_override_targets(names: list, rules: dict) -> dict:
    """{material name: override} for archviz_rules.material_color_overrides (pure; key = exact name, or
    '*substring*' to match any material whose lower-case name contains the substring). Exact keys win."""
    ovr = {k: v for k, v in (rules.get("material_color_overrides") or {}).items() if not k.startswith("_") and isinstance(v, dict)}
    out = {}
    for n in names:
        if n in ovr or _base_mat_name(n) in ovr:
            out[n] = ovr.get(n) or ovr[_base_mat_name(n)]
            continue
        for k, v in ovr.items():
            if k.startswith("*") and k.endswith("*") and len(k) > 2 and k[1:-1].lower() in n.lower():
                out[n] = v
                break
    return out


def _apply_asset_finishes(material_mapping: dict, rules: dict) -> list:
    """Product finish of downloaded models (archviz_rules.asset_finishes): {material name | '*substr*': {"pbr": key of
    material_mapping, "tile": n}}. Replaces the model's own colour/roughness/normal maps with a real PBR set (e.g. a
    painted chair delivered in natural oak), on the model's UVs. Unknown PBR key -> left unchanged and reported."""
    fin = {k: v for k, v in (rules.get("asset_finishes") or {}).items() if not k.startswith("_") and isinstance(v, dict)}
    if not fin:
        return []
    targets = material_override_targets([m.name for m in bpy.data.materials], {"material_color_overrides": fin})
    done = []
    for mname, ov in targets.items():
        mat = bpy.data.materials.get(mname)
        maps = ((material_mapping or {}).get(str(ov.get("pbr"))) or {}).get("maps") or {}
        if not (mat and mat.use_nodes and maps.get("base_color") and os.path.isfile(maps["base_color"])):
            done.append(f"{mname}: SKIP (thiếu bộ PBR {ov.get('pbr')})")
            continue
        nt = mat.node_tree
        tc = nt.nodes.new("ShaderNodeTexCoord")
        mp = nt.nodes.new("ShaderNodeMapping")
        t = float(ov.get("tile", 1.0))
        mp.inputs["Scale"].default_value = (t, t, t)
        nt.links.new(tc.outputs["UV"], mp.inputs["Vector"])
        for bsdf in [n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"]:
            for sock_name, key, non_color in (("Base Color", "base_color", False), ("Roughness", "roughness", True)):
                path = maps.get(key)
                if not (path and os.path.isfile(path)):
                    continue
                tx = nt.nodes.new("ShaderNodeTexImage")
                tx.image = bpy.data.images.load(path, check_existing=True)
                if non_color:
                    try:
                        tx.image.colorspace_settings.name = "Non-Color"
                    except Exception:  # noqa: BLE001
                        pass
                nt.links.new(mp.outputs["Vector"], tx.inputs["Vector"])
                nt.links.new(tx.outputs["Color"], bsdf.inputs[sock_name])
            if maps.get("normal_gl") and os.path.isfile(maps["normal_gl"]):
                tx = nt.nodes.new("ShaderNodeTexImage")
                tx.image = bpy.data.images.load(maps["normal_gl"], check_existing=True)
                try:
                    tx.image.colorspace_settings.name = "Non-Color"
                except Exception:  # noqa: BLE001
                    pass
                nm = nt.nodes.new("ShaderNodeNormalMap")
                nm.inputs["Strength"].default_value = float(ov.get("normal_strength", 0.8))
                nt.links.new(mp.outputs["Vector"], tx.inputs["Vector"])
                nt.links.new(tx.outputs["Color"], nm.inputs["Color"])
                nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
        done.append(f"{mname}: {ov.get('pbr')}")
    return sorted(done)


def _apply_fixture_finishes(spec: dict) -> list:
    """Apply per-fixture custom `finish_hex` (#RRGGBB) colours from `design_spec.json` onto scene objects cleanly."""
    import re as _re
    want = {}
    for fx in (spec or {}).get("fixtures") or []:
        fid = str(fx.get("id") or "").strip()
        hx = str(fx.get("finish_hex") or "").strip()
        if fid and _re.fullmatch(r"#[0-9A-Fa-f]{6}", hx):
            want[fid] = hx.upper()
    if not want:
        return []
    done = []
    for fid, hx in want.items():
        r_s, g_s, b_s = int(hx[1:3], 16) / 255.0, int(hx[3:5], 16) / 255.0, int(hx[5:7], 16) / 255.0
        lin = (pow(r_s, 2.2), pow(g_s, 2.2), pow(b_s, 2.2), 1.0)
        matched = [ob for ob in bpy.data.objects if ob.type == "MESH" and (ob.name == fid or ob.name.startswith(fid + "_"))]
        if not matched:
            continue
        cloned_mats = {}
        for ob in matched:
            for idx, mat in enumerate(ob.data.materials):
                if not mat or not mat.use_nodes:
                    continue
                nm = cloned_mats.get(mat.name)
                if nm is None:
                    nm = mat.copy()
                    nm.name = f"{mat.name}__{fid}"
                    for n in nm.node_tree.nodes:
                        if n.type == "BSDF_PRINCIPLED":
                            for lk in list(n.inputs["Base Color"].links):
                                nm.node_tree.links.remove(lk)
                            n.inputs["Base Color"].default_value = lin
                    cloned_mats[mat.name] = nm
                ob.data.materials[idx] = nm
        done.append(f"{fid}: {hx}")
    return sorted(done)


def _apply_material_color_overrides(rules: dict) -> list:
    """Recolour materials (incl. downloaded 3D models) from data: HSV (hue shift, saturation, value multipliers)
    then an optional mix toward `mix_hex` by `mix`. Works on a texture-driven Base Color (node chain) or a flat one."""
    done = []
    targets = material_override_targets([m.name for m in bpy.data.materials], rules)
    for mname, ov in targets.items():
        mat = bpy.data.materials.get(mname)
        if not (mat and mat.use_nodes):
            continue
        nt = mat.node_tree
        for bsdf in [n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"]:
            sock = bsdf.inputs["Base Color"]
            src = sock.links[0].from_socket if sock.is_linked else None
            hsv = nt.nodes.new("ShaderNodeHueSaturation")
            hsv.inputs["Hue"].default_value = 0.5 + float(ov.get("hue_shift", 0.0))
            hsv.inputs["Saturation"].default_value = float(ov.get("saturation", 1.0))
            hsv.inputs["Value"].default_value = float(ov.get("value", 1.0))
            if src is not None:
                nt.links.new(src, hsv.inputs["Color"])
            else:
                hsv.inputs["Color"].default_value = tuple(sock.default_value)
            out_s = hsv.outputs["Color"]
            if ov.get("mix_hex") and float(ov.get("mix", 0.0)) > 0:
                mx = nt.nodes.new("ShaderNodeMix")
                mx.data_type = "RGBA"
                mx.inputs["Factor"].default_value = float(ov["mix"])
                nt.links.new(out_s, mx.inputs[6])
                mx.inputs[7].default_value = _hex_lin(ov["mix_hex"])
                out_s = mx.outputs[2]
            nt.links.new(out_s, sock)
        done.append(mname)
    return sorted(done)


def cladding_zones(spec: dict, rules: dict) -> list:
    """Resolved cladding zones: rules.cladding.default_zones <- spec['cladding_spec'] (by zone_id), each filled with
    its family defaults. Pure data (also used by QA / critic)."""
    cl = rules.get("cladding") or {}
    fams = cl.get("families") or {}
    zones = {z["zone_id"]: dict(z) for z in (cl.get("default_zones") or []) if isinstance(z, dict) and z.get("zone_id")}
    for z in spec.get("cladding_spec") or []:
        if isinstance(z, dict) and z.get("zone_id"):
            zones[z["zone_id"]] = dict(zones.get(z["zone_id"]) or {}, **z)
    out = []
    pal = spec.get("palette") or {}
    for z in zones.values():
        f = fams.get(z.get("material_family")) or {}
        r = dict(f, **z)
        if not r.get("albedo_hex") and r.get("albedo_from_palette"):
            r["albedo_hex"] = pal.get(r["albedo_from_palette"])
        out.append(r)
    return out


def _cladding_targets(zone: dict) -> list:
    import re
    t = zone.get("targets") or {}
    mats = set(t.get("material") or [])
    rx = re.compile(t["object_regex"]) if t.get("object_regex") else None
    obs = []
    for ob in bpy.data.objects:
        if ob.type != "MESH" or not ob.data or ob.name.startswith("AVZ_"):
            continue
        if (rx and rx.match(ob.name)) or (mats and any(m and m.name in mats for m in ob.data.materials)):
            obs.append(ob)
    return obs


def _apply_cladding(spec: dict, rules: dict, material_mapping: dict = None) -> dict:
    """Orientation-aware UVs (metres, long axis along `orientation`) + procedural joints (Brick texture sized to
    module_mm / joint_gap_mm) for each cladding zone. Zones without module_mm only get finish (roughness/metallic)."""
    stats = []
    done_mats = set()
    for z in cladding_zones(spec, rules):
        obs = _cladding_targets(z)
        orient = z.get("orientation") or "isotropic"
        mod = z.get("module_mm")
        rec = {"zone_id": z.get("zone_id"), "family": z.get("material_family"), "orientation": orient, "objects": len(obs), "joints": False}
        pbr = (material_mapping or {}).get(f"cat:{z['pbr_category']}") if z.get("pbr_category") else None
        uv_sc = 1.0
        if pbr and obs:
            uv_sc = max(0.25, float((pbr.get("physical_scale_m") or [1.0])[0]))
            keep = z.get("albedo_preserve_ratio")
            zmats = sorted({m.name for ob in obs for m in ob.data.materials if m})
            ap = {"default": 0.76 if keep is None else float(keep)}
            _upgrade_materials_to_pbr({mn: pbr for mn in zmats}, {"albedo_preserve": ap})
            rec["pbr_asset"] = pbr.get("asset_id")
        for ob in obs:
            me = ob.data
            bm = bmesh.new()
            bm.from_mesh(me)
            uv_lay = bm.loops.layers.uv.active or bm.loops.layers.uv.new("UVMap")
            sc_vec = ob.scale
            for face in bm.faces:
                n = face.normal
                nx, ny, nz = abs(n.x), abs(n.y), abs(n.z)
                for loop in face.loops:
                    co = loop.vert.co
                    wx, wy, wz = co.x * sc_vec.x, co.y * sc_vec.y, co.z * sc_vec.z
                    if nz >= nx and nz >= ny:
                        u, v = wx, wy
                    elif nx >= ny:
                        u, v = wy, wz
                    else:
                        u, v = wx, wz
                    if orient == "vertical":
                        u, v = v, u  # long module axis runs up the facade
                    loop[uv_lay].uv = (u / uv_sc, v / uv_sc)
            bm.to_mesh(me)
            bm.free()
        for m in {m for ob in obs for m in ob.data.materials if m and m.use_nodes}:
            if m.name in done_mats:
                continue
            done_mats.add(m.name)
            nt = m.node_tree
            bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if not bsdf:
                continue
            if z.get("roughness") is not None and not bsdf.inputs["Roughness"].is_linked:
                bsdf.inputs["Roughness"].default_value = float(z["roughness"])
            if z.get("metallic") is not None:
                bsdf.inputs["Metallic"].default_value = float(z["metallic"])
            if z.get("albedo_hex") and not bsdf.inputs["Base Color"].is_linked:
                bsdf.inputs["Base Color"].default_value = _hex_lin(z["albedo_hex"])
            if not (isinstance(mod, (list, tuple)) and len(mod) == 2 and orient not in ("isotropic",)):
                continue
            mw, mh = float(mod[0]) / 1000.0 / uv_sc, float(mod[1]) / 1000.0 / uv_sc
            if orient == "vertical":
                mw, mh = mh, mw
            gap = float(z.get("joint_gap_mm") or 0.0) / 1000.0
            uvn = nt.nodes.new("ShaderNodeUVMap")
            brick = nt.nodes.new("ShaderNodeTexBrick")
            brick.offset = 0.5 if orient == "running_bond" else 0.0
            brick.offset_frequency = 2
            brick.inputs["Scale"].default_value = 1.0
            brick.inputs["Brick Width"].default_value = mw
            brick.inputs["Row Height"].default_value = mh
            brick.inputs["Mortar Size"].default_value = max(0.0005, gap / uv_sc)
            brick.inputs["Mortar Smooth"].default_value = 0.1
            brick.inputs["Color1"].default_value = (1, 1, 1, 1)
            brick.inputs["Color2"].default_value = (1, 1, 1, 1)
            brick.inputs["Mortar"].default_value = _hex_lin(z.get("joint_color_hex") or "#2A2C30")
            nt.links.new(uvn.outputs["UV"], brick.inputs["Vector"])
            src = bsdf.inputs["Base Color"].links[0].from_socket if bsdf.inputs["Base Color"].is_linked else None
            mul = nt.nodes.new("ShaderNodeMix")
            mul.data_type = "RGBA"
            mul.blend_type = "MULTIPLY"
            mul.inputs["Factor"].default_value = 1.0
            if src is not None:
                nt.links.new(src, mul.inputs[6])
            else:
                mul.inputs[6].default_value = tuple(bsdf.inputs["Base Color"].default_value)
            nt.links.new(brick.outputs["Color"], mul.inputs[7])
            nt.links.new(mul.outputs[2], bsdf.inputs["Base Color"])
            rec["joints"] = True
        stats.append(rec)
    return {"zones": stats}


def _fill_planter_band(objs, cands, rule, bbox, stem, templates, col_templates, col_props):
    """Replace a planter hedge cluster with a dense band of real-size plant variants (each mesh of a multi-plant
    pack = one unit, catalog variants=objects) packed by blender_arch.pack_planter_band. None if no unit fits."""
    cats = rule.get("band_asset_categories") or []
    packs = [c for c in cands if c.get("variants") == "objects" and (not cats or any(str(c.get("category") or "").startswith(p) for p in cats))]
    units, by_key = [], {}
    for c in packs:
        _ensure_template(c["asset_id"], c["entry_file"], templates, col_templates)
        t_objs, raw_h, _pv = templates[c["asset_id"]]
        if not t_objs:
            continue
        unit_sc = (float(c["dimensions_mm"][2]) / 1000.0) / raw_h  # catalog real height / imported height
        for o in t_objs:
            omn, omx = _world_bbox([o])
            w, d, h = [(omx[k] - omn[k]) * unit_sc for k in range(3)]
            key = f"{c['asset_id']}#{o.name}"
            by_key[key] = (o, Vector(((omn.x + omx.x) * 0.5, (omn.y + omx.y) * 0.5, omn.z)), unit_sc, c["asset_id"])
            units.append({"key": key, "w": w, "d": d, "h": h})
    mn, mx = bbox
    slot_w, slot_d = mx.x - mn.x, mx.y - mn.y
    long_x = slot_w >= slot_d
    slot_long, slot_short = (slot_w, slot_d) if long_x else (slot_d, slot_w)
    plan = blender_arch.pack_planter_band(slot_long, slot_short, units, rule, seed=sum(map(ord, stem)), slot_h=mx.z - mn.z)
    if not plan:
        return None
    cx, cy, z0 = (mn.x + mx.x) * 0.5, (mn.y + mx.y) * 0.5, mn.z
    for ob in objs:
        bpy.data.objects.remove(ob, do_unlink=True)
    used = set()
    for k, p in enumerate(plan):
        o, piv, unit_sc, aid = by_key[p["key"]]
        used.add(aid)
        loc = (cx + p["along"], cy + p["across"], z0) if long_x else (cx + p["across"], cy + p["along"], z0)
        yaw = math.radians(p["yaw_deg"] + (0.0 if long_x else 90.0))
        _spawn_instances([o], piv, unit_sc * p["scale"], yaw, loc, f"AVZ_PH_{stem}_band_{k}", col_props)
    return {"status": "REPLACED", "fill": "band", "asset_id": sorted(used)[0], "asset_ids": sorted(used), "instances": len(plan)}


def _resolve_placeholders(job: dict, rules: dict, templates: dict, col_templates, col_props) -> dict:
    """Replace every cf_placeholder cluster (procedural foliage etc.) with an approved library asset of the same
    category that fits the cluster footprint at real size; otherwise remove it (or keep -> G11 FAIL), per rules."""
    import re
    pr = (rules.get("placeholders") or {}).get("by_category") or {}
    cands = job.get("placeholder_candidates") or {}
    # Spatial clusters (connected components of bboxes closer than cluster_gap_m) per category: a hedge of leaf
    # balls is one cluster, separate trees are separate clusters, whatever the object names are.
    by_cat: dict = {}
    for ob in bpy.data.objects:
        cat = ob.get("cf_placeholder") if ob.type == "MESH" else None
        if cat:
            by_cat.setdefault(cat, []).append((ob, _world_bbox([ob])))
    clusters: dict = {}
    for cat, items in by_cat.items():
        gap = float((pr.get(cat) or {}).get("cluster_gap_m", 0.15))
        parent = list(range(len(items)))

        def _find(a):
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a
        for a in range(len(items)):
            amn, amx = items[a][1]
            for b in range(a + 1, len(items)):
                bmn, bmx = items[b][1]
                if all(amn[k] - gap <= bmx[k] and bmn[k] - gap <= amx[k] for k in range(3)):
                    parent[_find(a)] = _find(b)
        groups: dict = {}
        for a, (ob, _) in enumerate(items):
            groups.setdefault(_find(a), []).append(ob)
        for objs in groups.values():
            stem = re.sub(r"[_.]\d+$", "", sorted(o.name for o in objs)[0])
            key = (cat, stem)
            n = 2
            while key in clusters:
                key = (cat, f"{stem}#{n}")
                n += 1
            clusters[key] = objs
    out = {"replaced": 0, "removed": 0, "kept": 0, "clusters": []}
    for (cat, stem), objs in sorted(clusters.items(), key=lambda kv: kv[0]):
        rule = dict(pr.get(cat) or {})
        slots = [o.get("cf_slot") for o in objs if o.get("cf_slot")]
        slot_kind = max(set(slots), key=slots.count) if slots else None
        if slot_kind:
            rule.update((rule.get("slot_overrides") or {}).get(slot_kind) or {})
        mn, mx = _world_bbox(objs)
        slot_w, slot_d, slot_h = mx.x - mn.x, mx.y - mn.y, mx.z - mn.z
        cx, cy, z0 = (mn.x + mx.x) * 0.5, (mn.y + mx.y) * 0.5, mn.z
        slot_fp = max(float(rule.get("min_slot_m", 0.25)), slot_w, slot_d)
        rec = {"category": cat, "cluster": stem, "parts": len(objs), "slot_m": [round(slot_w, 2), round(slot_d, 2), round(slot_h, 2)]}
        if slot_kind:
            rec["slot_kind"] = slot_kind
        if rule.get("fill") == "band":
            band = _fill_planter_band(objs, cands.get(cat) or [], rule, (mn, mx), stem, templates, col_templates, col_props)
            if band:
                rec.update(band)
                out["replaced"] += 1
                out["clusters"].append(rec)
                continue
        chosen = None
        row = rule.get("fill") == "row"
        long_x = slot_w >= slot_d
        slot_long, slot_short = (slot_w, slot_d) if long_x else (slot_d, slot_w)
        h_max = max(slot_h * float(rule.get("max_height_ratio", 3.0)), float(rule.get("min_height_limit_m", 0.6)))
        for c in cands.get(cat) or []:
            if c.get("variants") == "objects":
                continue  # multi-plant packs only fill bands (one pack is not one unit)
            dw, dd, dh = [float(v) / 1000.0 for v in c["dimensions_mm"]]
            if dh > h_max:
                continue
            if row:
                # a row of real-size units along the cluster's long axis; unit must fit the short side
                ratio = max(dw, dd) / max(float(rule.get("min_slot_m", 0.25)), slot_short)
                n = max(1, int(slot_long // max(0.05, dw)))
            else:
                ratio = max(dw, dd) / slot_fp
                n = 1
            if ratio <= float(rule.get("max_footprint_ratio", 2.0)):
                chosen = (c, ratio, dh, n, dw)
                break
        if chosen:
            c, ratio, dh, n, dw = chosen
            _ensure_template(c["asset_id"], c["entry_file"], templates, col_templates)
            t_objs, raw_h, pivot_w = templates[c["asset_id"]]
            if t_objs:
                for ob in objs:
                    bpy.data.objects.remove(ob, do_unlink=True)
                for k in range(n):
                    off = (k - (n - 1) * 0.5) * (slot_long / n)
                    loc = (cx + off, cy, z0) if long_x else (cx, cy + off, z0)
                    _spawn_instances(t_objs, pivot_w, dh / raw_h, (k * 1.3) % (2 * math.pi), loc, f"AVZ_PH_{stem}_{k}", col_props)
                rec.update({"status": "REPLACED", "asset_id": c["asset_id"], "footprint_ratio": round(ratio, 2), "instances": n})
                out["replaced"] += 1
                out["clusters"].append(rec)
                continue
        if (rule.get("on_unreplaced") or "keep") == "remove":
            for ob in objs:
                bpy.data.objects.remove(ob, do_unlink=True)
            rec["status"] = "REMOVED"
            out["removed"] += 1
        else:
            rec["status"] = "KEPT_PLACEHOLDER"
            out["kept"] += 1
        out["clusters"].append(rec)
    leak: dict = {}
    for ob in bpy.data.objects:
        cat = ob.get("cf_placeholder") if ob.type == "MESH" else None
        if cat and not ob.hide_render:
            leak[cat] = leak.get(cat, 0) + 1
    out["leak_by_category"] = leak
    return out


def _first_hits(sc, cam, grid: tuple, through: set = frozenset(), max_hops: int = 6):
    """Ray-cast a grid through the active camera (shift/lens included via view_frame). Yields (fx, fy, obj, material)
    for the first hit whose material is not in `through` (e.g. glass a zone is seen through); obj None = sky."""
    dg = bpy.context.evaluated_depsgraph_get()
    hidden_cols = set()

    def _walk(lc, hidden):
        h = hidden or lc.exclude or lc.collection.hide_render
        if h:
            hidden_cols.add(lc.collection.name)
        for ch in lc.children:
            _walk(ch, h)
    _walk(bpy.context.view_layer.layer_collection, False)
    frame = [cam.matrix_world @ v for v in cam.data.view_frame(scene=sc)]
    # view_frame order: top-right, bottom-right, bottom-left, top-left
    tr, br, bl, tl = frame
    origin = cam.matrix_world.translation
    gx, gy = int(grid[0]), int(grid[1])
    for iy in range(gy):
        fy = (iy + 0.5) / gy  # 0 = top
        left = tl.lerp(bl, fy)
        right = tr.lerp(br, fy)
        for ix in range(gx):
            fx = (ix + 0.5) / gx
            d = (left.lerp(right, fx) - origin).normalized()
            o, ob, m = origin, None, None
            for _hop in range(max_hops):
                hit, loc, nrm, fidx, ob, _ = sc.ray_cast(dg, o, d)
                if not hit or ob is None:
                    ob, m = None, None
                    break
                m = None
                if ob.hide_render or not getattr(ob, "visible_camera", True) or any(c.name in hidden_cols for c in ob.users_collection):
                    o = loc + d * 0.002  # not in the render (shadow catcher, light portal...): look past it
                    continue
                if ob.type == "MESH":
                    try:
                        mi = ob.data.polygons[fidx].material_index
                        m = ob.data.materials[mi] if mi < len(ob.data.materials) else None
                    except (IndexError, AttributeError):
                        m = None
                if m is None or m.name not in through:
                    break
                o = loc + d * 0.002
            yield fx, fy, ob, m


def _sample_material_pixels(sc, cam, mat_names: set, grid: tuple, through: set = frozenset(), contains: tuple = ()) -> list:
    """Normalized pixel coordinates whose first visible hit (after `through` materials) uses one of `mat_names`
    (or a material whose name contains one of `contains`)."""
    pts = []
    for fx, fy, ob, m in _first_hits(sc, cam, grid, set(through)):
        if m is not None and (m.name in mat_names or any(c in m.name.lower() for c in contains)):
            pts.append([round(fx, 5), round(fy, 5)])
    return pts


def _resolve_through(z: dict) -> set:
    """Materials a zone is seen through: exact names + any material whose name contains `through_contains`
    (glass materials get '.001' suffixes when assets are appended)."""
    out = set(z.get("through") or [])
    tc = tuple(str(c).lower() for c in (z.get("through_contains") or []))
    if tc:
        out |= {m.name for m in bpy.data.materials if any(c in m.name.lower() for c in tc)}
    return out


def _building_uv_box(spec: dict, sc, cam) -> list:
    """[u0, v0, u1, v1] (0..1, v down) of the main building's FRONT face in this camera: x 0..site width, z 0..the
    top of the tallest mesh on the plot (context/street objects excluded). Look targets map a reference image onto
    this box, so the same facade parts are compared whatever the framing."""
    from bpy_extras.object_utils import world_to_camera_view
    W = float((spec.get("site") or {}).get("width_mm") or 0) / 1000.0
    D = float((spec.get("site") or {}).get("depth_mm") or 0) / 1000.0
    if W <= 0:
        return None
    hidden_cols = set()

    def _walk(lc, hidden):
        h = hidden or lc.exclude or lc.collection.hide_render
        if h:
            hidden_cols.add(lc.collection.name)
        for ch in lc.children:
            _walk(ch, h)
    _walk(bpy.context.view_layer.layer_collection, False)
    zmax, ymin = 0.0, None
    for ob in bpy.data.objects:
        if ob.type != "MESH" or ob.hide_render or ob.name.startswith(("CTX_", "CF_", "STREET", "Street")):
            continue
        if any(c.name in hidden_cols for c in ob.users_collection):
            continue  # not in the render (MEP systems, cutaway helpers...)
        cs = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
        cx = sum(c.x for c in cs) / 8.0
        cy = sum(c.y for c in cs) / 8.0
        if not (-0.2 <= cx <= W + 0.2 and -1.0 <= cy <= (D or 60.0) + 0.2):
            continue
        if max(c.x for c in cs) - min(c.x for c in cs) > W * 1.6:
            continue  # ground / street planes
        zmax = max(zmax, max(c.z for c in cs))
        ymin = min(ymin, min(c.y for c in cs)) if ymin is not None else min(c.y for c in cs)
    if zmax <= 0:
        return None
    y0 = max(-0.5, ymin or 0.0)
    pts = [world_to_camera_view(sc, cam, Vector((x, y0, z))) for x in (0.0, W) for z in (0.0, zmax)]
    us, vs = [p.x for p in pts], [1.0 - p.y for p in pts]
    return [round(min(us), 5), round(min(vs), 5), round(max(us), 5), round(max(vs), 5)]


def _classify_frame(sc, cam, classes: list, grid: tuple) -> dict:
    """Share of the frame per scene class (data: archviz_rules.scene_checks.classes, first match wins) plus the class
    grid (one char per sample, rows top->bottom) for the evidence overlay."""
    keys = [c.get("class") for c in classes] or ["building"]
    counts = {k: 0 for k in keys}
    rows, cur, last_fy, n = [], [], None, 0
    for fx, fy, ob, m in _first_hits(sc, cam, grid):
        if last_fy is not None and fy != last_fy:
            rows.append("".join(cur))
            cur = []
        last_fy = fy
        k = keys[-1]
        for c in classes:
            if c.get("miss") and ob is None:
                k = c["class"]
                break
            if ob is None:
                continue
            if m is not None and m.name in (c.get("materials") or []):
                k = c["class"]
                break
            if any(ob.name.startswith(p) for p in (c.get("object_prefix") or [])):
                k = c["class"]
                break
            if c.get("default"):
                k = c["class"]
                break
        counts[k] = counts.get(k, 0) + 1
        cur.append(str(keys.index(k)) if k in keys else "?")
        n += 1
    if cur:
        rows.append("".join(cur))
    return {"fractions": {k: round(v / max(1, n), 4) for k, v in counts.items()}, "samples": n, "classes": keys, "grid_rows": rows}


def _upgrade_koi_pond_and_carport_pergola(spec: dict):
    """Make `LS-KOI-POND_Water` crystal-clear rippling refractive water with Koi fish & underwater LEDs,
    and add timber pergola rafters over `LS-DRIVEWAY-PARKING` so exterior renders match BOQ descriptions 1:1!
    """
    w_ob = bpy.data.objects.get("LS-KOI-POND_Water")
    if w_ob:
        # Deep emerald-teal mirror-reflective water shader with subtle wave ripples!
        w_mat = bpy.data.materials.new("ArchViz_CrystalKoiWater")
        w_mat.use_nodes = True
        nt = w_mat.node_tree
        bsdf = nt.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = (0.02, 0.13, 0.16, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.025
        bsdf.inputs["IOR"].default_value = 1.333
        if "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = 1.0
            bsdf.inputs["Coat Roughness"].default_value = 0.015
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 22.0
        noise.inputs["Detail"].default_value = 5.0
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.055
        nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
        w_ob.data.materials.clear()
        w_ob.data.materials.append(w_mat)

    koi_ls = next((x for x in (spec.get("landscape_elements") or []) if x.get("id") == "LS-KOI-POND"), None)
    col_main = bpy.data.collections.get("Building_Main") or bpy.context.scene.collection
    if koi_ls:
        kx, ky = koi_ls["pos_mm"][0] / 1000.0, koi_ls["pos_mm"][1] / 1000.0
        kw, kd = koi_ls["size_mm"][0] / 1000.0, koi_ls["size_mm"][1] / 1000.0
        koi_mat = bpy.data.materials.new("ArchViz_KoiFish")
        koi_mat.use_nodes = True
        koi_mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.92, 0.26, 0.05, 1.0)
        koi_mat.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.25
        for fi in range(7):
            ang = fi * 0.9 + 0.3
            fx_k = kx + math.cos(ang) * (kw * 0.24)
            fy_k = ky + math.sin(ang) * (kd * 0.24)
            _fops.primitive_ico_sphere_add(subdivisions=2, radius=0.14, location=(fx_k, fy_k, 0.07))
            fob = bpy.context.active_object
            fob.name = f"AVZ_KoiFish_{fi}"
            fob.scale = (1.9, 0.55, 0.38)
            fob.rotation_euler = Euler((0.0, 0.0, ang + 1.2), "XYZ")
            fob.data.materials.append(koi_mat)
            for c in list(fob.users_collection):
                c.objects.unlink(fob)
            col_main.objects.link(fob)
        # Warm underwater pond lights for Blue Hour reflections!
        for lx_off in (-kw * 0.25, kw * 0.25):
            _fops.light_add(type="POINT", location=(kx + lx_off, ky, 0.22))
            pl_k = bpy.context.active_object
            pl_k.name = f"AVZ_KoiUnderwaterLight_{lx_off:.1f}"
            pl_k.data.energy = 65.0
            pl_k.data.color = (1.0, 0.82, 0.52)
            for c in list(pl_k.users_collection):
                c.objects.unlink(pl_k)
            col_main.objects.link(pl_k)

    # Carport Timber Pergola over `LS-DRIVEWAY-PARKING` (matching BOQ description!)
    drv_ls = next((x for x in (spec.get("landscape_elements") or []) if x.get("id") == "LS-DRIVEWAY-PARKING"), None)
    if drv_ls:
        px, py = drv_ls["pos_mm"][0] / 1000.0, drv_ls["pos_mm"][1] / 1000.0
        oak_m = bpy.data.materials.get("WarmOakSoffit") or bpy.data.materials.get("IST_WoodPrimary")
        dark_m = bpy.data.materials.get("RoastedWalnut") or oak_m
        if oak_m:
            for cx_c in (px - 2.6, px + 2.6):
                for cy_c in (py - 2.5, py + 2.5):
                    _fops.primitive_cube_add(size=1.0, location=(cx_c, cy_c, 1.30))
                    post = bpy.context.active_object
                    post.name = f"LS-DRIVEWAY-PARKING_PergolaPost_{cx_c:.1f}_{cy_c:.1f}"
                    post.scale = (0.14, 0.14, 2.60)
                    post.data.materials.append(dark_m)
                    for c in list(post.users_collection):
                        c.objects.unlink(post)
                    col_main.objects.link(post)
            for ri in range(11):
                ry_r = (py - 2.5) + ri * 0.50
                _fops.primitive_cube_add(size=1.0, location=(px, ry_r, 2.66))
                raf = bpy.context.active_object
                raf.name = f"LS-DRIVEWAY-PARKING_PergolaRafter_{ri}"
                raf.scale = (5.6, 0.08, 0.14)
                raf.data.materials.append(oak_m)
                for c in list(raf.users_collection):
                    c.objects.unlink(raf)
                col_main.objects.link(raf)


def _ensure_template(aid: str, entry: str, templates: dict, col_templates) -> None:
    """Import a glTF asset once into the hidden template collection; record (meshes, raw height, floor-centre pivot)."""
    if aid in templates:
        return
    before_objs = set(bpy.data.objects)
    try:
        bpy.ops.import_scene.gltf(filepath=entry)
    except Exception:  # noqa: BLE001
        templates[aid] = ([], 1.0, Vector((0, 0, 0)))
        return
    new_objs = [o for o in bpy.data.objects if o not in before_objs and o.type == "MESH"]
    for o in bpy.data.objects:
        if o not in before_objs and o.type != "MESH":
            for c in list(o.users_collection):
                c.objects.unlink(o)
    if not new_objs:
        templates[aid] = ([], 1.0, Vector((0, 0, 0)))
        return
    min_v, max_v = _world_bbox(new_objs)
    for o in new_objs:
        o.data["cf_asset_id"] = aid  # instances share mesh data -> provenance survives instancing
        for c in list(o.users_collection):
            c.objects.unlink(o)
        col_templates.objects.link(o)
    raw_h = max(0.02, max_v.z - min_v.z)
    pivot_w = Vector(((min_v.x + max_v.x) * 0.5, (min_v.y + max_v.y) * 0.5, min_v.z))
    templates[aid] = (new_objs, raw_h, pivot_w)


def _world_bbox(objs) -> tuple:
    min_v = Vector((1e9, 1e9, 1e9))
    max_v = Vector((-1e9, -1e9, -1e9))
    for o in objs:
        mw = o.matrix_world
        for corner in o.bound_box:
            wc = mw @ Vector(corner)
            min_v.x, min_v.y, min_v.z = min(min_v.x, wc.x), min(min_v.y, wc.y), min(min_v.z, wc.z)
            max_v.x, max_v.y, max_v.z = max(max_v.x, wc.x), max(max_v.y, wc.y), max(max_v.z, wc.z)
    return min_v, max_v


def _template_back_dir(t_objs, pivot_w, raw_h) -> tuple:
    """Direction (unit xy) of the tall part (backrest) of a seat template: mean xy of vertices above 75 % height.
    Front = opposite. Returns (0, 0) when the asset has no clear tall side (stools, round props)."""
    sx = sy = 0.0
    n = 0
    for o in t_objs:
        mw = o.matrix_world
        for v in o.data.vertices:
            w = mw @ v.co
            if (w.z - pivot_w.z) > 0.75 * raw_h:
                sx += w.x - pivot_w.x
                sy += w.y - pivot_w.y
                n += 1
    if n == 0:
        return (0.0, 0.0)
    mx, my = sx / n, sy / n
    L = math.hypot(mx, my)
    return (mx / L, my / L) if L > 0.04 else (0.0, 0.0)


def _spawn_instances(t_objs, pivot_w, eff_sc: float, rot_z: float, loc: tuple, name: str, col) -> None:
    cr, sr = math.cos(rot_z), math.sin(rot_z)
    for idx_sub, src_o in enumerate(t_objs):
        inst = bpy.data.objects.new(f"{name}_{idx_sub}", src_o.data)
        rel = src_o.matrix_world.translation - pivot_w
        inst.location = (loc[0] + (rel.x * cr - rel.y * sr) * eff_sc, loc[1] + (rel.x * sr + rel.y * cr) * eff_sc, loc[2] + rel.z * eff_sc)
        e = src_o.matrix_world.to_euler("XYZ")
        inst.rotation_euler = Euler((e.x, e.y, e.z + rot_z), "XYZ")
        s3 = src_o.matrix_world.to_scale()
        inst.scale = (s3.x * eff_sc, s3.y * eff_sc, s3.z * eff_sc)
        col.objects.link(inst)


def _apply_group_replacements(scene_manifest: dict, templates: dict, col_templates, col_props) -> dict:
    """Replace primitive groups of planned furniture with real assets at REAL size, keeping count & position.
    Asset larger than slot*max_footprint_ratio -> keep primitive (KEPT_PLACEHOLDER), never distort scale."""
    import re
    resolved = []
    hidden = 0
    for hp in scene_manifest.get("hide_primitive_parts") or []:
        rx = re.compile(hp["regex"])
        for ob in list(bpy.data.objects):
            if rx.match(ob.name):
                bpy.data.objects.remove(ob, do_unlink=True)
                hidden += 1
    for gr in scene_manifest.get("group_replacements") or []:
        rx = re.compile(gr["part_regex"])
        groups: dict = {}
        for ob in bpy.data.objects:
            if ob.type != "MESH":
                continue
            m = rx.match(ob.name)
            if m:
                groups.setdefault(m.group(1) if m.groups() else ob.name, []).append(ob)
        pcx, pcy, _ = gr["parent_center_m"]
        for key in sorted(groups):
            objs = groups[key]
            mn, mx = _world_bbox(objs)
            slot_w, slot_d, slot_h = mx.x - mn.x, mx.y - mn.y, mx.z - mn.z
            cx, cy, z0 = (mn.x + mx.x) * 0.5, (mn.y + mx.y) * 0.5, mn.z
            slot_fp = max(0.05, slot_w, slot_d)
            rec = {"object_id": f"AVZ_{gr['parent_element_id']}_{gr['rule_id']}_{key}", "rule_id": gr["rule_id"],
                   "parent_element_id": gr["parent_element_id"], "storey_id": gr.get("storey_id"), "space_id": gr.get("space_id"),
                   "relation": "REPLACES_PRIMITIVE_GROUP", "role": gr["role"], "boq_impact_vnd": 0,
                   "slot_m": [round(slot_w, 3), round(slot_d, 3), round(slot_h, 3)], "location_m": [round(cx, 4), round(cy, 4), round(z0, 4)]}
            if gr.get("choice_key"):
                rec.update({"choice_key": gr["choice_key"], "chosen_by": gr.get("chosen_by"), "stands_in_for_sku": gr.get("stands_in_for_sku")})
            chosen, why = None, []
            min_r = float(gr.get("min_footprint_ratio") or 0.0)
            max_hr = float(gr.get("max_height_ratio") or 0.0)
            min_hr = float(gr.get("min_height_ratio") or 0.0)
            for c in gr.get("candidate_assets") or []:
                dw, dd, dh = [float(v) / 1000.0 for v in c["dimensions_mm"]]
                sc = (slot_h / dh) if gr.get("fit") == "slot_height" else 1.0
                if gr.get("fit") == "scale_within":
                    # decor whose size the SKU fixes (pendant lamps): largest uniform scale with footprint <= slot and
                    # height <= max_height_ratio x slot (same formula as asset_search.scale_within)
                    s_fp = slot_fp / max(dw, dd, 1e-6)
                    s_h = (max_hr * slot_h / dh) if (max_hr and slot_h > 0.05 and dh > 0) else 99.0
                    sc = min(s_fp, s_h)
                    lo, hi = (gr.get("scale_range") or [0.4, 1.6])[:2]
                    if not (lo <= sc <= hi):
                        why.append(f"{c['asset_id']}: scale {sc:.2f} outside {lo}-{hi}")
                        continue
                ratio = max(dw, dd) * sc / slot_fp
                if ratio > gr["max_footprint_ratio"]:
                    why.append(f"{c['asset_id']}: footprint {ratio:.2f} x slot > {gr['max_footprint_ratio']}")
                    continue
                if ratio < min_r:
                    why.append(f"{c['asset_id']}: footprint {ratio:.2f} x slot < {min_r} (smaller than the design)")
                    continue
                if max_hr and slot_h > 0.05 and dh * sc / slot_h > max_hr:
                    why.append(f"{c['asset_id']}: height {dh * sc / slot_h:.2f} x slot > {max_hr}")
                    continue
                if min_hr and slot_h > 0.05 and dh * sc / slot_h < min_hr:
                    why.append(f"{c['asset_id']}: height {dh * sc / slot_h:.2f} x slot < {min_hr} (lower than the design)")
                    continue
                chosen = (c, sc, ratio, dh)
                break
            if not chosen:
                rec.update({"status": "KEPT_PLACEHOLDER", "reason": ("; ".join(why) if why else "no approved asset fits the slot footprint")})
                resolved.append(rec)
                continue
            c, sc_fit, ratio, dh = chosen
            _ensure_template(c["asset_id"], c["entry_file"], templates, col_templates)
            t_objs, raw_h, pivot_w = templates[c["asset_id"]]
            if not t_objs:
                rec.update({"status": "KEPT_PLACEHOLDER", "reason": "asset import failed"})
                resolved.append(rec)
                continue
            eff_sc = (dh * sc_fit) / raw_h
            rot_z = 0.0
            if gr.get("face") == "fixture":
                rot_z = math.radians(float(gr.get("fixture_rot_deg") or 0.0))
            elif gr.get("face") == "parent_center":
                bx, by = _template_back_dir(t_objs, pivot_w, raw_h)
                tx, ty = pcx - cx, pcy - cy
                if (bx or by) and (tx or ty):
                    rot_z = math.atan2(ty, tx) - math.atan2(-by, -bx)
            for ob in objs:
                bpy.data.objects.remove(ob, do_unlink=True)
                hidden += 1
            _spawn_instances(t_objs, pivot_w, eff_sc, rot_z, (cx, cy, z0), rec["object_id"], col_props)
            if gr.get("rule_id") == "user_choice":
                # A real model standing in for the whole element has its own top height: dressing placed ON it (tea sets,
                # plates) was laid on the design's top, so lift/lower it by the difference instead of sinking/floating.
                dz = (z0 + dh * sc_fit) - mx.z
                moved = 0
                if abs(dz) > 0.003:
                    pref = tuple(f"{pl['object_id']}_" for pl in (scene_manifest.get("placements") or [])
                                 if pl.get("parent_element_id") == gr["parent_element_id"] and pl.get("relation") == "ON_SURFACE")
                    for ob in bpy.data.objects:
                        if pref and ob.name.startswith(pref):
                            ob.location.z += dz
                            moved += 1
                rec.update({"dressing_dz_m": round(dz, 4), "dressing_moved": moved})
            rec.update({"status": "REPLACED", "asset_id": c["asset_id"], "asset_revision": c["asset_revision"], "provenance": c["provenance"],
                        "rot_z_deg": round(math.degrees(rot_z) % 360.0, 1), "scale": round(eff_sc, 4),
                        "real_height_m": round(dh * sc_fit, 3), "footprint_ratio": round(ratio, 3)})
            resolved.append(rec)
    return {"resolved": resolved, "hidden_primitives": hidden}


def _instantiate_cc0_3d_assets_and_people(scene_manifest: dict, job: dict = None, rules: dict = None) -> dict:
    """Import each unique CC0 `.gltf` asset ONCE, normalize pivot to `floor_center` (`Z=0`) with uniform scale,
    and spawn lightweight linked instances across `ArchViz_Assets` + toggleable `ArchViz_People_Context`!
    """
    col_templates = bpy.data.collections.new("ArchViz_Templates_Hidden")
    bpy.context.scene.collection.children.link(col_templates)
    col_templates.hide_render = True
    col_templates.hide_viewport = True

    col_props = bpy.data.collections.new("ArchViz_Verified_Assets")
    bpy.context.scene.collection.children.link(col_props)

    col_ctx = bpy.data.collections.new("ArchViz_People_Context")
    bpy.context.scene.collection.children.link(col_ctx)

    templates: dict[str, tuple[list, float, Vector]] = {}
    replaced_parents: set[str] = set()
    instanced_count = 0

    for pl in (scene_manifest.get("placements") or []):
        aid = pl["asset_id"]
        entry = pl.get("entry_file") or ""
        if not os.path.isfile(entry):
            continue

        _ensure_template(aid, entry, templates, col_templates)
        t_objs, raw_h, pivot_w = templates[aid]
        if not t_objs:
            continue

        uni_scale = float(pl["target_height_m"]) / raw_h
        tx, ty, tz = pl["location_m"]
        rot_z = math.radians(float(pl.get("rot_z_deg") or 0.0))
        cz_r, sz_r = math.cos(rot_z), math.sin(rot_z)

        # For full-height garden trees (`AVZ_LS_Tree_*`), place a tapered PBR walnut-bark trunk + lush multi-clustered CC0 green leafy canopy!
        is_tall_tree = (pl["object_id"].startswith("AVZ_LS_Tree_") and float(pl["target_height_m"]) >= 2.6)
        crown_clusters = [(0.0, 0.0, 0.0, 1.0)]
        if is_tall_tree:
            th_full = float(pl["target_height_m"])
            trunk_h = th_full * 0.46
            uni_scale = (th_full * 0.56) / raw_h
            crown_clusters = [
                (0.0, 0.0, trunk_h * 0.82, 1.05),
                (0.45, -0.30, trunk_h * 0.68, 0.85),
                (-0.42, 0.35, trunk_h * 0.72, 0.88),
            ]
            _fops.primitive_cone_add(vertices=12, radius1=0.15, radius2=0.08, depth=trunk_h, location=(tx, ty, tz + trunk_h * 0.5))
            trk = bpy.context.active_object
            _fops.shade_smooth()
            trk.name = f"{pl['object_id']}_Trunk"
            bark_m = bpy.data.materials.get("RoastedWalnut") or bpy.data.materials.get("IST_WoodSecondary")
            if bark_m:
                trk.data.materials.append(bark_m)
            for c in list(trk.users_collection):
                c.objects.unlink(trk)
            col_props.objects.link(trk)

        for cl_idx, (cx_off, cy_off, cz_off, cl_sc) in enumerate(crown_clusters):
            eff_sc = uni_scale * cl_sc
            c_rot = rot_z + cl_idx * 2.1
            cc_r, ss_r = math.cos(c_rot), math.sin(c_rot)
            for idx_sub, src_o in enumerate(t_objs):
                inst = bpy.data.objects.new(f"{pl['object_id']}_{cl_idx}_{idx_sub}", src_o.data)
                rel_loc = src_o.matrix_world.translation - pivot_w
                rx_l = (rel_loc.x * cc_r - rel_loc.y * ss_r) * eff_sc + cx_off
                ry_l = (rel_loc.x * ss_r + rel_loc.y * cc_r) * eff_sc + cy_off
                rz_l = rel_loc.z * eff_sc + cz_off
                inst.location = (tx + rx_l, ty + ry_l, tz + rz_l)
                src_eul = src_o.matrix_world.to_euler("XYZ")
                inst.rotation_euler = Euler((src_eul.x, src_eul.y, src_eul.z + c_rot), "XYZ")
                src_sc = src_o.matrix_world.to_scale()
                inst.scale = (src_sc.x * eff_sc, src_sc.y * eff_sc, src_sc.z * eff_sc)
                col_props.objects.link(inst)

        instanced_count += 1
        if pl.get("relation") == "REPLACES_PRIMITIVE" and pl.get("parent_element_id"):
            replaced_parents.add(pl["parent_element_id"])

    # Hide replaced primitive icosphere trees/indoor plants so real CC0 botanicals shine cleanly!
    hidden_prims = 0
    for ob in list(bpy.data.objects):
        if "LS-TREES-ORCHARD" in replaced_parents and (ob.name.startswith("LS-TREES-ORCHARD_Canopy_") or ob.name.startswith("LS-TREES-ORCHARD_Trunk_")):
            bpy.data.objects.remove(ob, do_unlink=True)
            hidden_prims += 1
        elif any(ob.name.startswith(f"{pid}_Crown_") or ob.name.startswith(f"{pid}_Stem") or ob.name.startswith(f"{pid}_Pot") for pid in replaced_parents if pid != "LS-TREES-ORCHARD"):
            bpy.data.objects.remove(ob, do_unlink=True)
            hidden_prims += 1

    # People come ONLY from approved library models (never cones/spheres); real model height, uniform scale.
    people_placed = 0
    for pf in (scene_manifest.get("people_figures") or []):
        if not pf.get("entry_file"):
            continue
        _ensure_template(pf["asset_id"], pf["entry_file"], templates, col_templates)
        t_objs, raw_h, pivot_w = templates[pf["asset_id"]]
        if not t_objs:
            continue
        hh = float(pf.get("height_m") or 1.66)
        _spawn_instances(t_objs, pivot_w, hh / raw_h, math.radians(float(pf.get("rot_z_deg") or 0.0)), tuple(pf["location_m"]), pf["id"], col_ctx)
        people_placed += 1

    grp_stats = _apply_group_replacements(scene_manifest, templates, col_templates, col_props)
    ph_stats = _resolve_placeholders(job or {}, rules or {}, templates, col_templates, col_props)

    # Remove hidden template collection before export so `.glb` doesn't contain duplicate template meshes at origin!
    for o in list(col_templates.objects):
        col_templates.objects.unlink(o)
    bpy.data.collections.remove(col_templates)

    return {"instanced_assets": instanced_count, "replaced_primitives": hidden_prims + grp_stats["hidden_primitives"],
            "people_count": people_placed,
            "group_replacements": grp_stats["resolved"], "placeholders": ph_stats}


_LIGHTING_RULES: dict = {}


# Cinematic mode (job["cinematic"]): the still-shot code runs as usual but records each shot's camera and lighting
# instead of rendering it; the film is then shot from those same framings (one source of truth for framing).
_CINE = {"preset": None, "hdri": "", "last_tgt": None, "poses": {}}


def _configure_hdri_and_lighting_preset(preset_id: str, hdri_path: str, base_light_energies: dict, base_emissions: dict):
    """Switch scene lighting cleanly between `daylight`, `golden_hour`, `blue_hour`, and `interior_soft`."""
    _CINE["preset"], _CINE["hdri"] = preset_id, hdri_path
    sc = bpy.context.scene
    world = sc.world or bpy.data.worlds.new("ArchVizWorld")
    sc.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")

    cfg_map = {
        "daylight": {"hdri_str": 1.05, "sun_e": 3.8, "sun_rot": (50.0, 6.0, -34.0), "sun_col": (1.0, 0.96, 0.89), "int_mult": 1.0, "exp": 0.05},
        "golden_hour": {"hdri_str": 0.95, "sun_e": 2.4, "sun_rot": (77.0, 4.0, -52.0), "sun_col": (1.0, 0.74, 0.46), "int_mult": 1.45, "exp": 0.10},
        "blue_hour": {"hdri_str": 0.34, "sun_e": 0.0, "sun_rot": (85.0, 0.0, -40.0), "sun_col": (0.4, 0.5, 0.8), "int_mult": 2.65, "exp": 0.28},
        "interior_soft": {"hdri_str": 1.15, "sun_e": 2.6, "sun_rot": (54.0, 6.0, -34.0), "sun_col": (1.0, 0.95, 0.88), "int_mult": 1.15, "exp": 0.08},
    }
    presets_d = {k: v for k, v in (_LIGHTING_RULES.get("presets") or {}).items() if isinstance(v, dict)}
    for k, v in presets_d.items():  # data (archviz_rules.lighting) wins over defaults; "base" = inherit another preset
        if k not in cfg_map and not v.get("base"):
            cfg_map[k] = dict(cfg_map["daylight"], **v)
        elif not v.get("base"):
            cfg_map[k] = dict(cfg_map.get(k) or {}, **v)
    for k, v in presets_d.items():
        if v.get("base"):
            cfg_map[k] = dict(cfg_map.get(v["base"]) or cfg_map["daylight"], **{kk: vv for kk, vv in v.items() if kk != "base"})
    if preset_id == "daylight":  # exterior day shots: a typology/project may choose a variant (e.g. daylight_glow)
        preset_id = str(_LIGHTING_RULES.get("exterior_day_preset") or "daylight")
    p = dict(cfg_map.get(preset_id, cfg_map["daylight"]))
    p.setdefault("view_transform", "AgX")
    p.setdefault("look", "AgX - Medium High Contrast")
    if p.get("world") in ("sky", "gradient"):
        hdri_path = ""  # procedural sky (Nishita, or a data colour gradient) instead of the HDRI

    def _gradient(stops_spec):
        # Vertical colour gradient by view direction: no physical-sky horizon band, colours are data.
        tc = nt.nodes.new("ShaderNodeTexCoord")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = -1.0, 1.0
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        stops = blender_arch.sky_gradient_stops(stops_spec)
        els = ramp.color_ramp.elements
        while len(els) > 1:
            els.remove(els[-1])
        els[0].position, els[0].color = stops[0][0], _hex_lin(stops[0][1])
        for t, hx in stops[1:]:
            e = els.new(t)
            e.color = _hex_lin(hx)
        nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
        nt.links.new(sep.outputs["Z"], mr.inputs["Value"])
        nt.links.new(mr.outputs["Result"], ramp.inputs["Fac"])
        return ramp.outputs["Color"]

    if p.get("world") == "gradient" and p.get("sky_gradient"):
        nt.links.new(_gradient(p["sky_gradient"]), bg.inputs["Color"])
    elif hdri_path and os.path.isfile(hdri_path):
        env_tex = nt.nodes.new("ShaderNodeTexEnvironment")
        env_tex.image = bpy.data.images.load(hdri_path, check_existing=True)
        nt.links.new(env_tex.outputs["Color"], bg.inputs["Color"])
    else:
        sky = nt.nodes.new("ShaderNodeTexSky")
        sky.sky_type = "NISHITA"
        sky.sun_elevation = math.radians(float(p.get("sky_sun_elevation_deg", 2.0 if preset_id == "blue_hour" else 40.0)))
        if "sky_sun_rotation_deg" in p:
            sky.sun_rotation = math.radians(float(p["sky_sun_rotation_deg"]))
        if p.get("sky_tint_hex"):
            # tint the physical sky (e.g. deep twilight blue) without touching the sun/interior lights
            tint = nt.nodes.new("ShaderNodeMix")
            tint.data_type = "RGBA"
            tint.blend_type = "MULTIPLY"
            tint.inputs["Factor"].default_value = 1.0
            tint.inputs[7].default_value = _hex_lin(p["sky_tint_hex"])
            nt.links.new(sky.outputs["Color"], tint.inputs[6])
            nt.links.new(tint.outputs[2], bg.inputs["Color"])
        else:
            nt.links.new(sky.outputs["Color"], bg.inputs["Color"])

    bg.inputs["Strength"].default_value = p["hdri_str"]
    cam_bg = p.get("camera_background") or {}
    if cam_bg.get("sky_gradient"):
        # What the CAMERA sees of the sky is a data gradient (e.g. clear blue); lighting, reflections and glass
        # still come from the HDRI/sky above, so the building keeps its real light.
        bg_cam = nt.nodes.new("ShaderNodeBackground")
        nt.links.new(_gradient(cam_bg["sky_gradient"]), bg_cam.inputs["Color"])
        bg_cam.inputs["Strength"].default_value = float(cam_bg.get("strength", 1.0))
        lp = nt.nodes.new("ShaderNodeLightPath")
        mix = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs["Fac"])
        nt.links.new(bg.outputs["Background"], mix.inputs[1])
        nt.links.new(bg_cam.outputs["Background"], mix.inputs[2])
        nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    else:
        nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    sc.view_settings.exposure = p["exp"]
    if p.get("view_transform"):
        try:
            sc.view_settings.view_transform = p["view_transform"]
        except TypeError:  # older Blender without this transform: keep the current one
            pass
    if p.get("look"):
        try:
            sc.view_settings.look = p["look"]
        except TypeError:
            pass
    if p.get("hdri_rotation_deg") is not None and hdri_path and os.path.isfile(hdri_path):
        env = next((n for n in nt.nodes if n.type == "TEX_ENVIRONMENT"), None)
        if env is not None:
            mp = nt.nodes.new("ShaderNodeMapping")
            tc = nt.nodes.new("ShaderNodeTexCoord")
            mp.inputs["Rotation"].default_value[2] = math.radians(float(p["hdri_rotation_deg"]))
            nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"])
            nt.links.new(mp.outputs["Vector"], env.inputs["Vector"])

    sun = bpy.data.objects.get("TropicalMorningSun")
    if not sun:
        _fops.light_add(type="SUN", location=(12.0, -18.0, 24.0))
        sun = bpy.context.active_object
        sun.name = "TropicalMorningSun"
        sun.data.angle = math.radians(1.6)
    sun.data.energy = p["sun_e"]
    sun.data.color = p["sun_col"]
    sun.rotation_euler = tuple(math.radians(a) for a in p["sun_rot"])

    # Preset-only lights from data (street lamp heads, sign uplights): rebuilt per preset, gone in other presets.
    for ob in [o for o in bpy.data.objects if o.name.startswith("CF_PresetLight_")]:
        bpy.data.objects.remove(ob, do_unlink=True)
    names = [o.name for o in bpy.data.objects if o.type == "MESH" and not o.hide_render]
    for li, ls in enumerate(p.get("preset_lights") or []):
        for gk, members in sorted(blender_arch.group_names_by_regex(names, ls["object_regex"]).items()):
            bmin, bmax = _world_bbox([bpy.data.objects[n] for n in members])
            ld = bpy.data.lights.new(f"CF_PresetLight_{li}_{gk}", type=str(ls.get("type", "POINT")))
            ld.energy = float(ls.get("energy_w", 50.0))
            ld.color = _hex_lin(ls.get("color_hex") or "#FFC98A")[:3]
            if ld.type == "AREA":
                ld.size = float(ls.get("size_m", 1.0))
            else:
                ld.shadow_soft_size = float(ls.get("size_m", 0.1))
            lo = bpy.data.objects.new(f"CF_PresetLight_{li}_{gk}", ld)
            lo.location = blender_arch.preset_light_location(tuple(bmin), tuple(bmax), ls)
            if ls.get("aim") == "up":
                lo.rotation_euler = (math.pi, 0.0, 0.0)
            sc.collection.objects.link(lo)

    # Scale warm interior & garden lights + emissive LEDs for dramatic twilight glow in `blue_hour`!
    mult = p["int_mult"]
    for l_name, base_e in base_light_energies.items():
        lob = bpy.data.objects.get(l_name)
        if lob and lob.type == "LIGHT" and lob.name != "TropicalMorningSun":
            lob.data.energy = base_e * mult
    for m_name, base_em in base_emissions.items():
        mat = bpy.data.materials.get(m_name)
        if mat and mat.use_nodes:
            bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf and "Emission Strength" in bsdf.inputs:
                bsdf.inputs["Emission Strength"].default_value = base_em * float(p.get("emission_mult", 1.85 if preset_id == "blue_hour" else 1.0))


def run_archviz_job(job: dict) -> dict:
    spec = job["spec"]
    out_dir = job["archviz_dir"]
    samples = int(job.get("samples") or 64)
    material_mapping = job.get("material_mapping") or {}
    scene_manifest = job.get("scene_manifest") or {}
    hdri_paths = job.get("hdri_paths") or {}

    renders_final = os.path.join(out_dir, "renders", "final")
    pano_dir = os.path.join(out_dir, "panorama")
    viewer_dir = os.path.join(out_dir, "viewer")
    scene_dir = os.path.join(out_dir, "scene")
    frames_dir = os.path.join(out_dir, "video", "_frames")
    for d in (renders_final, pano_dir, viewer_dir, scene_dir, frames_dir):
        os.makedirs(d, exist_ok=True)

    # 1. Build base BIM-synchronized scene + setup Cycles GPU & AgX
    col_east_wall, col_mep, W, D = blender_arch.build_scene_from_spec(spec)
    # measured inventory of the 3D model BEFORE asset replacement (gate G14 compares it with the geometry source)
    try:
        model_inventory = blender_arch.measure_model_inventory(spec)
    except Exception as e_inv:
        model_inventory = {"error": str(e_inv)}
    blender_arch.setup_cycles_sun_sky(W=W, samples=max(16, samples))

    # 2. Upgrade Koi Pond water + Carport Pergola + PBR Textures + Real-World Cubic UVs + CC0 3D Assets!
    _upgrade_koi_pond_and_carport_pergola(spec)
    av_rules = job.get("archviz_rules") or {}
    _LIGHTING_RULES.clear()
    _LIGHTING_RULES.update(av_rules.get("lighting") or {})
    pbr_stats = _upgrade_materials_to_pbr(material_mapping, av_rules)
    _apply_world_cubic_uvs(pbr_stats["scale_by_bmat"])
    pbr_stats["cladding"] = _apply_cladding(spec, av_rules, material_mapping)
    pbr_stats["weathering"] = _apply_weathering(av_rules)
    pbr_stats["context_glass"] = _apply_context_glass(av_rules)   # after cladding: it multiplies the final colour/roughness
    inst_stats = _instantiate_cc0_3d_assets_and_people(scene_manifest, job, av_rules)
    inst_stats["model_inventory"] = model_inventory

    # Snapshot baseline light energies & LED emission strengths for clean preset switching
    base_lights = {o.name: float(o.data.energy) for o in bpy.data.objects if o.type == "LIGHT" and o.name != "TropicalMorningSun"}
    base_emiss = {}
    for m in bpy.data.materials:
        if m.use_nodes:
            bsdf = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf and "Emission Strength" in bsdf.inputs and bsdf.inputs["Emission Strength"].default_value > 0.01:
                base_emiss[m.name] = float(bsdf.inputs["Emission Strength"].default_value)

    sc = bpy.context.scene
    total_h_m = max(
        [s["elevation_mm"] + s["height_mm"] for s in (spec.get("storeys") or [])]
        + [fe["bbox_max_mm"][2] for fe in (spec.get("facade_elements") or [])]
    ) / 1000.0
    front_sb_m = spec["site"].get("front_setback_mm", 0) / 1000.0
    estate = spec.get("estate_site") if isinstance(spec.get("estate_site"), dict) and spec["estate_site"].get("enabled") else None
    has_estate = bool(estate and estate.get("bbox_mm"))
    elev_dist = max(18.0, total_h_m * 1.76, W * 2.55)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "ArchVizStudioCam"
    sc.camera = cam
    cam.data.clip_end = 400.0

    def _look_at(loc, tgt):
        cam.location = loc
        direction = Vector(tgt) - Vector(loc)
        cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        _CINE["last_tgt"] = tuple(float(v) for v in tgt)

    cine = job.get("cinematic") if isinstance(job.get("cinematic"), dict) else None

    rendered_files = []
    paint_masks: dict = {}
    scene_frames: dict = {}
    look_probe: dict = {}
    passes_dir = os.path.join(out_dir, "renders", "passes")
    os.makedirs(passes_dir, exist_ok=True)
    rendered_passes: dict = {}
    pr_prefixes = [str(x) for x in ((av_rules.get("photoreal") or {}).get("shots") or [])]
    shot_filter = [str(x) for x in (job.get("shots") or [])]

    # Mark 3D signboard lettering with pass_index=77 so Compositor IDMask extracts exact typography masks.
    for ob in bpy.data.objects:
        if ob.type == "MESH" or ob.type == "FONT":
            if "_TEXT_3D" in ob.name or "SIGNAGE_TEXT" in ob.name:
                ob.pass_index = 77

    # Setup Compositor file output node (inactive unless enabled for a target photoreal shot)
    vl = sc.view_layers[0]
    vl.use_pass_z = True
    vl.use_pass_object_index = True
    sc.use_nodes = True
    comp_nt = sc.node_tree
    comp_rl = next((n for n in comp_nt.nodes if n.type == "R_LAYERS"), None)
    pass_fo = None
    depth_mr = None
    if comp_rl is not None and "Depth" in comp_rl.outputs and "IndexOB" in comp_rl.outputs:
        pass_fo = comp_nt.nodes.new("CompositorNodeOutputFile")
        pass_fo.base_path = passes_dir
        pass_fo.file_slots[0].path = "__depth_"
        pass_fo.file_slots.new("__mask_")
        pass_fo.format.file_format = "PNG"
        pass_fo.format.color_mode = "BW"
        depth_mr = comp_nt.nodes.new("CompositorNodeMapRange")
        depth_mr.use_clamp = True
        depth_mr.inputs[1].default_value = elev_dist + max(D, 25.0)
        depth_mr.inputs[2].default_value = max(1.0, elev_dist - 12.0)
        depth_mr.inputs[3].default_value = 0.0
        depth_mr.inputs[4].default_value = 1.0
        comp_nt.links.new(comp_rl.outputs["Depth"], depth_mr.inputs[0])
        comp_nt.links.new(depth_mr.outputs[0], pass_fo.inputs[0])
        idm = comp_nt.nodes.new("CompositorNodeIDMask")
        idm.index = 77
        comp_nt.links.new(comp_rl.outputs["IndexOB"], idm.inputs[0])
        comp_nt.links.new(idm.outputs[0], pass_fo.inputs[1])
        pass_fo.mute = True

    def _render_to(path: str) -> None:
        """Render one shot unless a shot filter (file-name prefixes) excludes it (hero-shot iteration mode)."""
        bname = os.path.basename(path)
        if cine is not None:
            _CINE["poses"][os.path.splitext(bname)[0]] = {
                "loc": [float(v) for v in cam.location], "rot": [float(v) for v in cam.rotation_euler],
                "lens": float(cam.data.lens), "shift_x": float(cam.data.shift_x), "shift_y": float(cam.data.shift_y),
                "res": [int(sc.render.resolution_x), int(sc.render.resolution_y)], "tgt": _CINE["last_tgt"],
                "preset": _CINE["preset"], "hdri": _CINE["hdri"],
                "hidden": [c.name for c in bpy.data.collections if c.hide_render]}
            _CINE["last_tgt"] = None
            return
        if shot_filter and not any(bname.startswith(p) for p in shot_filter):
            return
        want_pass = bool(pass_fo is not None and pr_prefixes and any(bname.startswith(p) for p in pr_prefixes))
        stem = os.path.splitext(bname)[0]
        if pass_fo is not None:
            pass_fo.mute = not want_pass
            if want_pass and depth_mr is not None:
                # Adapt near/far clip dynamically based on camera-to-building center distance
                dist_cam = (Vector(cam.location) - Vector((W * 0.5, D * 0.35, total_h_m * 0.45))).length
                depth_mr.inputs[1].default_value = max(12.0, dist_cam + max(D, 22.0))
                depth_mr.inputs[2].default_value = max(0.8, dist_cam - 14.0)
                pass_fo.file_slots[0].path = f"{stem}_depth_"
                pass_fo.file_slots[1].path = f"{stem}_mask_"
        sc.frame_set(1)
        sc.render.filepath = path
        # Still quality (data: archviz_rules.render_quality.res_percent): >100 = larger, sharper frame.
        sc.render.resolution_percentage = int((av_rules.get("render_quality") or {}).get("res_percent", 100))
        bpy.ops.render.render(write_still=True)
        rendered_files.append(path)
        if want_pass:
            pass_fo.mute = True
            d_src = os.path.join(passes_dir, f"{stem}_depth_0001.png")
            m_src = os.path.join(passes_dir, f"{stem}_mask_0001.png")
            d_dst = os.path.join(passes_dir, f"{stem}_depth.png")
            m_dst = os.path.join(passes_dir, f"{stem}_signage_mask.png")
            entry_p = {}
            if os.path.isfile(d_src):
                os.replace(d_src, d_dst)
                entry_p["depth"] = d_dst
            if os.path.isfile(m_src):
                os.replace(m_src, m_dst)
                entry_p["signage_mask"] = m_dst
            if entry_p:
                rendered_passes[bname] = entry_p
        pc = (av_rules.get("fidelity") or {}).get("paint_check") or {}
        if any(os.path.basename(path).startswith(p) for p in (pc.get("shots") or [])):
            for z in cladding_zones(spec, av_rules):
                # measured zones: data flag measure_color (default: painted stucco only)
                if not z.get("measure_color", z.get("material_family") == "stucco_paint") or not z.get("albedo_hex"):
                    continue
                mnames = set((z.get("targets") or {}).get("material") or [])
                pts = _sample_material_pixels(sc, cam, mnames, tuple(pc.get("grid") or (96, 54))) if mnames else []
                paint_masks.setdefault(os.path.basename(path), []).append(
                    {"zone_id": z.get("zone_id"), "albedo_hex": z["albedo_hex"], "materials": sorted(mnames), "points_uv": pts,
                     "delta_c_warn": z.get("delta_c_warn"), "delta_c_fail": z.get("delta_c_fail"), "source": "cladding"})
        # G12 scene checks (data: archviz_rules.scene_checks): frame composition + scene colour zones
        sck = av_rules.get("scene_checks") or {}
        bname = os.path.basename(path)
        sgrid = tuple(sck.get("grid") or (48, 64))
        if any(bname.startswith(p) for p in (sck.get("frame") or {})):
            scene_frames[bname] = _classify_frame(sc, cam, sck.get("classes") or [], sgrid)
        pal = spec.get("palette") or {}
        for z in sck.get("color_zones") or []:
            if not isinstance(z, dict) or not any(bname.startswith(p) for p in (z.get("shots") or ["01_"])):
                continue
            hexv = z.get("albedo_hex") or pal.get(z.get("albedo_from_palette") or "")
            if not hexv:
                continue
            pts = _sample_material_pixels(sc, cam, set(z.get("materials") or []), sgrid, _resolve_through(z),
                                          tuple(str(c).lower() for c in (z.get("material_contains") or [])))
            paint_masks.setdefault(bname, []).append(
                {"zone_id": z.get("zone_id"), "albedo_hex": hexv, "materials": sorted(z.get("materials") or []), "points_uv": pts,
                 "delta_c_warn": z.get("delta_c_warn"), "delta_c_fail": z.get("delta_c_fail"),
                 "lightness_min_warn": z.get("lightness_min_warn"), "lightness_max_warn": z.get("lightness_max_warn"), "source": "scene",
                 "look": bool(z.get("look"))})
        # Look-target probe (archviz_rules.look_target): where each look zone is in this shot + the building's front
        # box, so a client reference image can be sampled at the SAME facade parts (arch look-target).
        lt = av_rules.get("look_target") or {}
        if any(bname.startswith(p) for p in (lt.get("shots") or [])):
            lgrid = tuple(lt.get("grid") or (64, 96))
            probe = {"box_uv": _building_uv_box(spec, sc, cam), "zones": {},
                     "res": [int(sc.render.resolution_x), int(sc.render.resolution_y)]}
            for z in lt.get("zones") or []:
                if isinstance(z, dict) and z.get("zone_id"):
                    probe["zones"][z["zone_id"]] = _sample_material_pixels(
                        sc, cam, set(z.get("materials") or []), lgrid, _resolve_through(z),
                        tuple(str(c).lower() for c in (z.get("material_contains") or [])))
            look_probe[bname] = probe

    # Data-driven recolouring (archviz_rules.material_color_overrides), after every material/model is in the scene.
    inst_stats["asset_finishes"] = _apply_asset_finishes(material_mapping, av_rules)
    inst_stats["fixture_finishes"] = _apply_fixture_finishes(spec)
    inst_stats["material_color_overrides"] = _apply_material_color_overrides(av_rules)

    # 3A. DAYLIGHT SUITE (`01..09`) — Exact pixel-identical cameras to baseline for true A/B comparison!
    _configure_hdri_and_lighting_preset("daylight", hdri_paths.get("daylight", ""), base_lights, base_emiss)
    cam.data.type = "PERSP"

    if has_estate:
        min_xm, min_ym, max_xm, max_ym = [v / 1000.0 for v in estate["bbox_mm"]]
        est_cx, est_cy = 0.5 * (min_xm + max_xm), 0.5 * (min_ym + max_ym)
        est_span = max(max_xm - min_xm, max_ym - min_ym)
        cam_dist = abs(max(min_ym + 2.2, -min(19.5, W * 1.35)))

        # 01 Facade Shift Lens (Exact baseline match)
        sc.render.resolution_x, sc.render.resolution_y = 1600, 1120
        cam.data.lens = 35.0
        cam.data.shift_y = 0.04
        _look_at((W * 0.56, max(min_ym + 2.2, -min(19.5, W * 1.35)), 2.35), (W * 0.50, D * 0.25, total_h_m * 0.44))
        p01 = os.path.join(renders_final, "01_facade_shift_lens.png")
        _render_to(p01)
        cam.data.shift_y = 0.0

        # 02 Axonometric 3D (Exact baseline match)
        sc.render.resolution_x, sc.render.resolution_y = 1600, 1200
        cam.data.lens = 32.0
        _look_at((est_cx + est_span * 0.52, min_ym - est_span * 0.58, est_span * 0.74), (est_cx, est_cy, 1.2))
        p02 = os.path.join(renders_final, "02_axonometric_3d.png")
        _render_to(p02)

        # 03 Section Dollhouse 3D (Exact baseline match; hide People_Context & East wall during technical cutaway)
        col_ctx = bpy.data.collections.get("ArchViz_People_Context")
        if col_ctx:
            col_ctx.hide_render = True
        col_east_wall.hide_render = True
        cam.data.lens = 34.0
        _look_at((W + max(16.0, D * 1.12), D * 0.46, total_h_m * 0.62), (W * 0.42, D * 0.46, total_h_m * 0.42))
        p03 = os.path.join(renders_final, "03_section_dollhouse_3d.png")
        _render_to(p03)
        col_east_wall.hide_render = False
        if col_ctx:
            col_ctx.hide_render = False

        # 04 Eye-Level Koi Garden & Tea Pavilion (Exact baseline match)
        sc.render.resolution_x, sc.render.resolution_y = 1500, 1120
        cam.data.lens = 28.0
        _look_at((min(max_xm - 2.2, W + 9.5), max(min_ym + 2.5, -10.5), 1.75), (W * 0.55, D * 0.28, total_h_m * 0.36))
        p04 = os.path.join(renders_final, "04_shopfront_eyelevel.png")
        _render_to(p04)
    else:
        cam_dist = elev_dist
        # A/B shots 01/04 use the baseline cameras exactly (single source in blender_arch.baseline_ab_cameras).
        ab_cams = blender_arch.baseline_ab_cameras(W, D, total_h_m, front_sb_m, elev_dist, blender_arch.scene_rules(spec).get("cameras"))
        blender_arch.apply_camera_params(sc, cam, ab_cams["01"])
        p01 = os.path.join(renders_final, "01_facade_shift_lens.png")
        _render_to(p01)

        # Extra facade hero shots (data: archviz_rules.render_quality.extra_hero_shots): same camera as 01, own lighting
        # preset, frame trimmed top and bottom by crop_y so empty sky / road do not dominate.
        ry0 = sc.render.resolution_y
        for hs in (av_rules.get("render_quality") or {}).get("extra_hero_shots") or []:
            if shot_filter and not any(str(hs.get("file", "")).startswith(p_) for p_ in shot_filter):
                continue
            _configure_hdri_and_lighting_preset(str(hs.get("preset") or "daylight"), hdri_paths.get(str(hs.get("hdri") or "golden_hour"), ""), base_lights, base_emiss)
            sc.render.resolution_y = int(round(ry0 * float(hs.get("crop_y", 0.88)) / 2.0) * 2)
            _render_to(os.path.join(renders_final, str(hs["file"])))
        sc.render.resolution_y = ry0
        _configure_hdri_and_lighting_preset("daylight", hdri_paths.get("daylight", ""), base_lights, base_emiss)
        cam.data.shift_y = 0.0

        sc.render.resolution_x, sc.render.resolution_y = 1600, 1200
        cam.data.lens = 32.0
        _look_at((W + max(13.5, W * 1.2), -max(15.5, W * 1.4), total_h_m * 1.32), (W * 0.45, D * 0.40, total_h_m * 0.42))
        p02 = os.path.join(renders_final, "02_axonometric_3d.png")
        _render_to(p02)

        col_east_wall.hide_render = True
        cam.data.lens = 30.0
        _look_at((W + max(20.5, D * 1.28), D * 0.46, total_h_m * 0.54), (W * 0.35, D * 0.46, total_h_m * 0.44))
        p03 = os.path.join(renders_final, "03_section_dollhouse_3d.png")
        _render_to(p03)
        col_east_wall.hide_render = False

        blender_arch.apply_camera_params(sc, cam, ab_cams["04"])
        p04 = os.path.join(renders_final, "04_shopfront_eyelevel.png")
        _render_to(p04)
        cam.data.shift_y = 0.0
        # Editorial 3/4 street view (extra shot, not an A/B pair).
        sc.render.resolution_x, sc.render.resolution_y = 1500, 1120
        cam.data.lens = 26.0
        _look_at((-1.9, front_sb_m - max(8.8, W * 1.15), 1.62), (W * 0.54, front_sb_m + 1.6, 2.35))
        p04b = os.path.join(renders_final, "04b_shopfront_editorial_3q.png")
        _render_to(p04b)

    # 05..09 Multi-Room Interior Studio Cameras
    _configure_hdri_and_lighting_preset("interior_soft", hdri_paths.get("daylight", ""), base_lights, base_emiss)
    sc.render.resolution_x, sc.render.resolution_y = 1500, 1050
    icams = spec.get("interior_cameras") or []
    for ic in icams:
        cam.data.lens = float(ic.get("lens_mm") or 23.0)
        cam.data.shift_y = 0.015
        _look_at(tuple(v / 1000.0 for v in ic["location_mm"]), tuple(v / 1000.0 for v in ic["target_mm"]))
        pic = os.path.join(renders_final, str(ic["id"]))
        _render_to(pic)
    cam.data.shift_y = 0.0

    # 3B. DRAMATIC RESORT TWILIGHT `BLUE HOUR` HERO SHOTS (`10` & `11`)!
    _configure_hdri_and_lighting_preset("blue_hour", hdri_paths.get("blue_hour", ""), base_lights, base_emiss)
    sc.render.resolution_x, sc.render.resolution_y = 1600, 1080
    cam.data.lens = 33.0
    cam.data.shift_y = 0.04
    _look_at((W * 0.56, -cam_dist, 2.25), (W * 0.50, D * 0.25, total_h_m * 0.44))
    p10 = os.path.join(renders_final, "10_blue_hour_twilight_hero.png")
    _render_to(p10)
    cam.data.shift_y = 0.0

    if has_estate:
        cam.data.lens = 28.0
        _look_at((min(max_xm - 2.2, W + 9.5), max(min_ym + 2.5, -10.5), 1.75), (W * 0.55, D * 0.28, total_h_m * 0.36))
        p11 = os.path.join(renders_final, "11_blue_hour_koi_garden.png")
        _render_to(p11)
    else:
        # Urban Street / Restaurant Shopfront Twilight Eye-Level Hero (`11_blue_hour_shopfront_street.png`)!
        sc.render.resolution_x, sc.render.resolution_y = 1500, 1120
        cam.data.lens = 26.0
        _look_at((-1.9, front_sb_m - max(8.8, W * 1.15), 1.62), (W * 0.54, front_sb_m + 1.6, 2.35))
        p11 = os.path.join(renders_final, "11_blue_hour_shopfront_street.png")
        _render_to(p11)

    if cine is not None:
        return {"cinematic": _render_cinematic(cine, sc, cam, hdri_paths, base_lights, base_emiss),
                "instancing_stats": inst_stats, "pbr_stats": pbr_stats}

    # 3C. INTERACTIVE `360°` EQUIRECTANGULAR PANORAMA (`panorama/living_koi_360.png`, 2:1)
    pano_path = ""
    if shot_filter:
        frames_dir = ""
    _configure_hdri_and_lighting_preset("golden_hour", hdri_paths.get("golden_hour", ""), base_lights, base_emiss)
    sc.render.resolution_x, sc.render.resolution_y = 2560, 1280
    cam.data.type = "PANO"
    try:
        cam.data.panorama_type = "EQUIRECTANGULAR"
    except Exception:  # noqa: BLE001
        pass
    if icams:
        c0 = icams[0]["location_mm"]
        cam.location = (c0[0] / 1000.0 - 0.8, c0[1] / 1000.0 + 1.0, 1.55)
    else:
        cam.location = (W * 0.45, front_sb_m + 3.2, 1.55)
    cam.rotation_euler = Euler((math.radians(90.0), 0.0, math.radians(45.0)), "XYZ")
    if not shot_filter:
        pano_path = os.path.join(pano_dir, "living_lounge_360.png")
        sc.render.filepath = pano_path
        bpy.ops.render.render(write_still=True)
    cam.data.type = "PERSP"

    # 3D. SMOOTH COSINE-EASED APPROACH WALKTHROUGH FRAMES (`24 frames` @ 1024x576 via Cycles GPU + Denoiser — zero headless OpenGL hang!)
    _configure_hdri_and_lighting_preset("daylight", hdri_paths.get("daylight", ""), base_lights, base_emiss)
    orig_samples = sc.cycles.samples
    sc.cycles.samples = 16
    sc.render.resolution_x, sc.render.resolution_y = 1024, 576
    cam.data.lens = 28.0
    n_frames = 24
    start_loc = Vector((W * 0.80, front_sb_m - cam_dist * 1.05, 2.35))
    end_loc = Vector((W * 0.42, front_sb_m - cam_dist * 0.62, 1.72))
    start_tgt = Vector((W * 0.50, D * 0.25, total_h_m * 0.44))
    end_tgt = Vector((W * 0.48, front_sb_m + 1.5, 2.15))
    for fi in range(0 if shot_filter else n_frames):
        u_lin = fi / max(1, n_frames - 1)
        u_ease = 0.5 - 0.5 * math.cos(math.pi * u_lin)
        loc_f = start_loc.lerp(end_loc, u_ease)
        tgt_f = start_tgt.lerp(end_tgt, u_ease)
        _look_at(loc_f, tgt_f)
        sc.render.filepath = os.path.join(frames_dir, f"frame_{fi:04d}.png")
        bpy.ops.render.render(write_still=True)
    sc.cycles.samples = orig_samples

    # 4. Render-only licensed models (redistribute_model = false) are used for the stills above but never shipped
    #    inside the delivered .blend / .glb.
    render_only = set(job.get("render_only_asset_ids") or [])
    stripped = 0
    if render_only:
        for ob in list(bpy.data.objects):
            if ob.type == "MESH" and ob.data and ob.data.get("cf_asset_id") in render_only:
                bpy.data.objects.remove(ob, do_unlink=True)
                stripped += 1
    inst_stats["render_only_stripped_objects"] = stripped

    # Save ArchViz `.blend` and export PBR-embedded `building_visual_web.glb` (with MEP unhidden for full BIM toggle!)
    col_mep.hide_render = False
    blend_path = os.path.join(scene_dir, "architecture_studio_archviz.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    web_glb = os.path.join(viewer_dir, "building_visual_web.glb")
    # Heavy context-only models (data: gates.glb_strip_categories) stay in the .blend/stills but not the web GLB.
    glb_strip = set(job.get("glb_strip_asset_ids") or [])
    gstripped = 0
    if glb_strip:
        for ob in list(bpy.data.objects):
            if ob.type == "MESH" and ob.data and ob.data.get("cf_asset_id") in glb_strip:
                bpy.data.objects.remove(ob, do_unlink=True)
                gstripped += 1
    inst_stats["glb_stripped_context_objects"] = gstripped
    bpy.ops.export_scene.gltf(
        filepath=web_glb,
        export_format="GLB",
        export_apply=True,
        export_materials="EXPORT",
        export_image_format="JPEG",
        export_jpeg_quality=84,
    )
    import walk_tags
    inst_stats["walk_tags"] = walk_tags.annotate_glb_file(web_glb, spec=job.get("spec"))

    return {
        "renders": rendered_files,
        "passes_dir": passes_dir,
        "passes": rendered_passes,
        "panorama_360": pano_path,
        "frames_dir": frames_dir,
        "blend": blend_path,
        "web_glb": web_glb,
        "pbr_stats": pbr_stats,
        "instancing_stats": inst_stats,
        "paint_masks": paint_masks,
        "scene_frames": scene_frames,
        "look_probe": look_probe,
        "cladding_zones": cladding_zones(spec, av_rules),
    }


def _ease(t: float, kind: str) -> float:
    if kind == "linear":
        return t
    return t * t * (3.0 - 2.0 * t)          # smoothstep: starts and stops gently, like a slider/gimbal move


def _cine_post(sc, post: dict) -> None:
    """Compositor finishing that a visualiser adds in post: glow around lamps (fog glow), soft vignette."""
    sc.use_nodes = True
    nt = sc.node_tree
    for n in list(nt.nodes):
        if n.type == "OUTPUT_FILE":
            n.mute = True
    rl = next((n for n in nt.nodes if n.type == "R_LAYERS"), None) or nt.nodes.new("CompositorNodeRLayers")
    comp = next((n for n in nt.nodes if n.type == "COMPOSITE"), None) or nt.nodes.new("CompositorNodeComposite")
    cur = rl.outputs["Image"]
    g = post.get("glare") or {}
    if g.get("enabled", True):
        gl = nt.nodes.new("CompositorNodeGlare")
        gl.glare_type = str(g.get("type") or "FOG_GLOW")
        gl.quality = "HIGH"
        gl.threshold = float(g.get("threshold", 1.0))
        gl.mix = float(g.get("mix", -0.75))
        gl.size = int(g.get("size", 8))
        nt.links.new(cur, gl.inputs["Image"])
        cur = gl.outputs["Image"]
    v = post.get("vignette") or {}
    if v.get("enabled", True):
        em = nt.nodes.new("CompositorNodeEllipseMask")
        em.width, em.height = float(v.get("width", 0.95)), float(v.get("height", 0.9))
        bl = nt.nodes.new("CompositorNodeBlur")
        bl.filter_type = "FAST_GAUSS"
        bl.use_relative = True
        bl.factor_x = bl.factor_y = float(v.get("softness", 0.35)) * 100.0
        nt.links.new(em.outputs["Mask"], bl.inputs["Image"])
        mr = nt.nodes.new("CompositorNodeMapRange")
        mr.inputs[3].default_value = 1.0 - float(v.get("strength", 0.28))
        mr.inputs[4].default_value = 1.0
        nt.links.new(bl.outputs["Image"], mr.inputs[0])
        mx = nt.nodes.new("CompositorNodeMixRGB")
        mx.blend_type = "MULTIPLY"
        nt.links.new(cur, mx.inputs[1])
        nt.links.new(mr.outputs[0], mx.inputs[2])
        cur = mx.outputs["Image"]
    nt.links.new(cur, comp.inputs["Image"])


def _render_cinematic(cine: dict, sc, cam, hdri_paths: dict, base_lights: dict, base_emiss: dict) -> dict:
    """Shoot each planned shot as a slow camera move that ENDS (or starts) on a still's framing.
    Moves are data: start/end offsets in metres along the camera's right / world up / horizontal forward axes, an optional
    yaw (pan) in degrees, and whether the camera keeps its angle (slider) or keeps looking at the still's target (orbit/crane).
    Frames already on disk are skipped, so a stopped render resumes. `preview_frames`: render only those fractions of
    each shot (e.g. [0.5]) to check framing and measure seconds per frame before the full film."""
    import time as _t
    frames_dir = cine["frames_dir"]
    os.makedirs(frames_dir, exist_ok=True)
    res = cine.get("res") or [1920, 1080]
    fps = int(cine.get("fps") or 24)
    sc.render.resolution_x, sc.render.resolution_y = int(res[0]), int(res[1])
    sc.render.resolution_percentage = 100
    sc.render.fps = fps
    sc.cycles.samples = int(cine.get("samples") or 128)
    sc.cycles.use_denoising = True
    sc.render.use_motion_blur = bool(cine.get("motion_blur", True))
    sc.render.motion_blur_shutter = float(cine.get("shutter", 0.5))
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    sc.render.film_transparent = False
    _cine_post(sc, cine.get("post") or {})
    poses = _CINE["poses"]
    out, log = [], []
    preview = cine.get("preview_frames")
    for shot in cine.get("shots") or []:
        pre = str(shot.get("from") or "")
        key = next((k for k in sorted(poses) if k.startswith(pre)), None) if pre else None
        if not key:
            out.append({"id": shot.get("id"), "skipped": f"không có góc ảnh tĩnh nào bắt đầu bằng {pre!r}"})
            continue
        P = poses[key]
        for c in bpy.data.collections:
            c.hide_render = c.name in set(P.get("hidden") or [])
        preset = shot.get("preset") or P.get("preset") or "daylight"
        hdri = {"blue_hour": hdri_paths.get("blue_hour"), "golden_hour": hdri_paths.get("golden_hour")}.get(preset) or P.get("hdri") or hdri_paths.get("daylight", "")
        _configure_hdri_and_lighting_preset(preset, hdri, base_lights, base_emiss)
        # keep the still's vertical framing in a wider frame: fit the sensor vertically, rescale the vertical shift
        w0, h0 = P["res"]
        cam.data.type = "PERSP"
        cam.data.lens = float(shot.get("lens") or P["lens"])
        cam.data.sensor_fit = "VERTICAL"
        cam.data.sensor_height = 36.0 * h0 / max(w0, h0)
        a0, a1 = w0 / h0, sc.render.resolution_x / sc.render.resolution_y
        cam.data.shift_y = P["shift_y"] * (max(a0, 1.0) / max(a1, 1.0))
        cam.data.shift_x = 0.0
        L = Vector(P["loc"])
        R0 = Euler(P["rot"], "XYZ")
        fwd = (R0.to_quaternion() @ Vector((0.0, 0.0, -1.0))).normalized()
        fh = Vector((fwd.x, fwd.y, 0.0)).normalized() if Vector((fwd.x, fwd.y)).length > 1e-6 else Vector((0.0, 1.0, 0.0))
        right = fh.cross(Vector((0.0, 0.0, 1.0))).normalized()
        T = Vector(P["tgt"]) if P.get("tgt") else L + fwd * float(cine.get("default_target_m", 8.0))
        so, eo = Vector(shot.get("start") or (0, 0, 0)), Vector(shot.get("end") or (0, 0, 0))
        yaw0, yaw1 = (shot.get("yaw_deg") or [0.0, 0.0])[:2]
        n = max(2, int(round(float(shot.get("seconds") or 5.0) * fps)))
        look = shot.get("look") or "keep"
        dof = shot.get("fstop")
        cam.data.dof.use_dof = bool(dof)
        if dof:
            cam.data.dof.aperture_fstop = float(dof)
        cam.animation_data_clear()
        cam.data.animation_data_clear()
        for i in range(n):
            e = _ease(i / (n - 1), str(shot.get("ease") or "smooth"))
            off = so.lerp(eo, e)
            loc = L + right * off.x + Vector((0.0, 0.0, 1.0)) * off.y + fh * off.z
            cam.location = loc
            if look == "target":
                cam.rotation_euler = (T - loc).to_track_quat("-Z", "Y").to_euler()
            else:
                cam.rotation_euler = R0.copy()
            yaw = math.radians(yaw0 + (yaw1 - yaw0) * e)
            if yaw:
                q = Quaternion((0.0, 0.0, 1.0), yaw) @ cam.rotation_euler.to_quaternion()
                cam.rotation_euler = q.to_euler()
            if dof:
                cam.data.dof.focus_distance = max(0.5, (T - loc).length)
                cam.data.dof.keyframe_insert("focus_distance", frame=i + 1)
            cam.keyframe_insert("location", frame=i + 1)
            cam.keyframe_insert("rotation_euler", frame=i + 1)
        sc.frame_start, sc.frame_end = 1, n
        want = sorted({max(1, min(n, int(round(f * (n - 1))) + 1)) for f in preview}) if preview else range(1, n + 1)
        done = 0
        for fr in want:
            fp = os.path.join(frames_dir, f"{shot['id']}_{fr:04d}.png")
            if os.path.isfile(fp) and os.path.getsize(fp) > 0:
                continue
            t0 = _t.time()
            sc.frame_set(fr)
            sc.render.filepath = fp
            bpy.ops.render.render(write_still=True)
            log.append(round(_t.time() - t0, 2))
            done += 1
            with open(os.path.join(frames_dir, "progress.json"), "w", encoding="utf-8") as f:
                json.dump({"shot": shot["id"], "frame": fr, "of": n, "sec_per_frame": log[-20:]}, f)
        out.append({"id": shot["id"], "from": key, "frames": n, "rendered": done, "preset": preset})
    return {"frames_dir": frames_dir, "fps": fps, "res": [sc.render.resolution_x, sc.render.resolution_y],
            "samples": sc.cycles.samples, "shots": out, "sec_per_frame": log, "poses": poses}


def main():
    argv = sys.argv
    idx = argv.index("--") + 1 if "--" in argv else 1
    job_path = argv[idx]
    out_json_path = argv[idx + 1]
    with open(job_path, encoding="utf-8") as f:
        job = json.load(f)
    res = run_archviz_job(job)
    with open(out_json_path, "w", encoding="utf-8") as fo:
        json.dump(res, fo, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()

