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
from mathutils import Euler, Vector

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


def _upgrade_materials_to_pbr(material_mapping: dict) -> dict:
    """Wire real CC0 PBR Image Textures (`BaseColor`, `Roughness`, `Normal`) into existing Blender materials."""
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

    mat_name_aliases = {
        "honey_oak": ["WarmOakSoffit", "IST_WoodPrimary"],
        "oak_timber": ["WarmOakSoffit", "IST_WoodPrimary"],
        "dark_timber": ["RoastedWalnut", "IST_WoodSecondary"],
        "stucco_cream": ["WallPrimary", "WhitePlinth", "IST_WallPanel", "IST_GypsumCeiling"],
        "floor_tile": ["FloorTileTerrazzo"],
        "fabric_sofa": ["SofaLinen", "IST_UpholsteryLinen"],
        "cane_natural": ["NaturalCaneWeave", "RattanWeave"],
        "sidewalk": ["SidewalkStone"],
        "basalt_stone": ["BasaltPaver"],
        "grass_lawn": ["CountrysideLawn"],
        "roof_tile": ["VillaRoofTile"],
        "asphalt": ["StreetAsphalt"],
    }

    scale_by_bmat: dict[str, tuple[float, float]] = {}
    upgraded_count = 0

    for key_m, minfo in (material_mapping or {}).items():
        maps = minfo.get("maps") or {}
        if not maps.get("base_color"):
            continue
        sc_xy = tuple(minfo.get("physical_scale_m") or [1.8, 1.8])
        cand_names = [key_m] + mat_name_aliases.get(key_m, [])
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

            # Mix subtle architectural color tint (20%) with real CC0 BaseColor map (80%) to preserve Style DNA palette!
            orig_col = tuple(bsdf.inputs["Base Color"].default_value)
            tex_c = nt.nodes.new("ShaderNodeTexImage")
            tex_c.image = _load_img(maps["base_color"], non_color=False)
            mix_n = nt.nodes.new("ShaderNodeMix")
            mix_n.data_type = "RGBA"
            mix_n.blend_type = "MIX"
            mix_n.inputs["Factor"].default_value = 0.24
            mix_n.inputs[6].default_value = orig_col
            nt.links.new(tex_c.outputs["Color"], mix_n.inputs[7])
            nt.links.new(mix_n.outputs[2], bsdf.inputs["Base Color"])
            # Also keep direct link recognized by glTF exporter if needed: glTF prefers direct TexImage -> Base Color!
            # For wood/grass/paver/roof/asphalt, connect `tex_c` directly; for interior `floor_tile`, keep 45% warm cream blend so marble veins stay soft & restful!
            if key_m in ("honey_oak", "oak_timber", "dark_timber", "IST_StoneBookmatch", "sidewalk", "basalt_stone", "grass_lawn", "roof_tile", "asphalt"):
                nt.links.new(tex_c.outputs["Color"], bsdf.inputs["Base Color"])
            elif key_m == "floor_tile":
                mix_n.inputs["Factor"].default_value = 0.55

            if maps.get("roughness") and os.path.isfile(maps["roughness"]):
                tex_r = nt.nodes.new("ShaderNodeTexImage")
                tex_r.image = _load_img(maps["roughness"], non_color=True)
                nt.links.new(tex_r.outputs["Color"], bsdf.inputs["Roughness"])

            if maps.get("normal_gl") and os.path.isfile(maps["normal_gl"]):
                tex_n = nt.nodes.new("ShaderNodeTexImage")
                tex_n.image = _load_img(maps["normal_gl"], non_color=True)
                nmap = nt.nodes.new("ShaderNodeNormalMap")
                nmap.inputs["Strength"].default_value = 0.55 if "Wall" in mat.name else 0.85
                nt.links.new(tex_n.outputs["Color"], nmap.inputs["Color"])
                nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

            upgraded_count += 1

    # Ensure ground-floor shopfront & veranda glass (`ClearArchGlass`) is crystal-clear transparent (not milky!) so warm interior glows through in Blue Hour!
    cg_mat = bpy.data.materials.get("ClearArchGlass")
    if cg_mat and cg_mat.use_nodes:
        nt_g = cg_mat.node_tree
        nt_g.nodes.clear()
        out_g = nt_g.nodes.new("ShaderNodeOutputMaterial")
        bsdf_g = nt_g.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf_g.inputs["Base Color"].default_value = (0.94, 0.98, 0.99, 1.0)
        bsdf_g.inputs["Roughness"].default_value = 0.015
        bsdf_g.inputs["IOR"].default_value = 1.46
        if "Transmission Weight" in bsdf_g.inputs:
            bsdf_g.inputs["Transmission Weight"].default_value = 0.94
        bsdf_g.inputs["Alpha"].default_value = 0.26
        nt_g.links.new(bsdf_g.outputs["BSDF"], out_g.inputs["Surface"])

    # Add warm backlit 3D signage wash (`FAC-*-SIGNAGE_TEXT_3D`) so restaurant/brand lettering glows warmly in Blue Hour!
    sign_m = bpy.data.materials.get("SignWhite3D")
    if sign_m and sign_m.use_nodes:
        bsdf_s = next((n for n in sign_m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf_s and "Emission Color" in bsdf_s.inputs:
            bsdf_s.inputs["Emission Color"].default_value = (1.0, 0.94, 0.82, 1.0)
            bsdf_s.inputs["Emission Strength"].default_value = 1.35

    return {"upgraded_materials": upgraded_count, "loaded_texture_images": len(loaded_imgs), "scale_by_bmat": scale_by_bmat}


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
            chosen = None
            for c in gr.get("candidate_assets") or []:
                dw, dd, dh = [float(v) / 1000.0 for v in c["dimensions_mm"]]
                sc = (slot_h / dh) if gr.get("fit") == "slot_height" else 1.0
                ratio = max(dw, dd) * sc / slot_fp
                if ratio <= gr["max_footprint_ratio"]:
                    chosen = (c, sc, ratio, dh)
                    break
            if not chosen:
                rec.update({"status": "KEPT_PLACEHOLDER", "reason": "no approved asset fits the slot footprint"})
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
            if gr.get("face") == "parent_center":
                bx, by = _template_back_dir(t_objs, pivot_w, raw_h)
                tx, ty = pcx - cx, pcy - cy
                if (bx or by) and (tx or ty):
                    rot_z = math.atan2(ty, tx) - math.atan2(-by, -bx)
            for ob in objs:
                bpy.data.objects.remove(ob, do_unlink=True)
                hidden += 1
            _spawn_instances(t_objs, pivot_w, eff_sc, rot_z, (cx, cy, z0), rec["object_id"], col_props)
            rec.update({"status": "REPLACED", "asset_id": c["asset_id"], "asset_revision": c["asset_revision"], "provenance": c["provenance"],
                        "rot_z_deg": round(math.degrees(rot_z) % 360.0, 1), "scale": round(eff_sc, 4),
                        "real_height_m": round(dh * sc_fit, 3), "footprint_ratio": round(ratio, 3)})
            resolved.append(rec)
    return {"resolved": resolved, "hidden_primitives": hidden}


def _instantiate_cc0_3d_assets_and_people(scene_manifest: dict) -> dict:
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

    # Build clean architectural-scale human figures (`ArchViz_People_Context`) with exact foot-on-ground contact
    skin_mat = bpy.data.materials.new("AVZ_HumanSkin")
    skin_mat.use_nodes = True
    skin_mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.72, 0.54, 0.42, 1.0)
    skin_mat.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.65

    cloth_top = bpy.data.materials.new("AVZ_HumanLinenTop")
    cloth_top.use_nodes = True
    cloth_top.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.86, 0.83, 0.77, 1.0)
    cloth_top.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.85

    cloth_bot = bpy.data.materials.new("AVZ_HumanTrousers")
    cloth_bot.use_nodes = True
    cloth_bot.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.20, 0.24, 0.28, 1.0)
    cloth_bot.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.82

    for pf in (scene_manifest.get("people_figures") or []):
        pid_h = pf["id"]
        hx, hy, hz = pf["location_m"]
        hh = float(pf.get("height_m") or 1.66)
        sc_h = hh / 1.68
        rz = math.radians(float(pf.get("rot_z_deg") or 0.0))

        def _hpart(sub: str, lx: float, ly: float, lz: float, r1: float, r2: float, d_h: float, mat_p, is_sphere: bool = False):
            wx = hx + (lx * math.cos(rz) - ly * math.sin(rz)) * sc_h
            wy = hy + (lx * math.sin(rz) + ly * math.cos(rz)) * sc_h
            wz = hz + lz * sc_h
            if is_sphere:
                _fops.primitive_uv_sphere_add(segments=18, ring_count=12, radius=r1 * sc_h, location=(wx, wy, wz))
            else:
                _fops.primitive_cone_add(vertices=16, radius1=r1 * sc_h, radius2=r2 * sc_h, depth=d_h * sc_h, location=(wx, wy, wz))
            po = bpy.context.active_object
            _fops.shade_smooth()
            po.name = f"{pid_h}_{sub}"
            po.rotation_euler = Euler((0.0, 0.0, rz), "XYZ")
            po.data.materials.append(mat_p)
            for c in list(po.users_collection):
                c.objects.unlink(po)
            col_ctx.objects.link(po)

        _hpart("LegL", -0.09, 0.02, 0.42, 0.065, 0.085, 0.84, cloth_bot)
        _hpart("LegR", 0.09, -0.02, 0.42, 0.065, 0.085, 0.84, cloth_bot)
        _hpart("Torso", 0.0, 0.0, 1.12, 0.14, 0.17, 0.58, cloth_top)
        _hpart("ArmL", -0.20, 0.0, 1.10, 0.042, 0.052, 0.54, cloth_top)
        _hpart("ArmR", 0.20, 0.0, 1.10, 0.042, 0.052, 0.54, cloth_top)
        _hpart("Head", 0.0, 0.0, 1.54, 0.105, 0.105, 0.21, skin_mat, is_sphere=True)

    grp_stats = _apply_group_replacements(scene_manifest, templates, col_templates, col_props)

    # Remove hidden template collection before export so `.glb` doesn't contain duplicate template meshes at origin!
    for o in list(col_templates.objects):
        col_templates.objects.unlink(o)
    bpy.data.collections.remove(col_templates)

    return {"instanced_assets": instanced_count, "replaced_primitives": hidden_prims + grp_stats["hidden_primitives"],
            "people_count": len(scene_manifest.get("people_figures") or []),
            "group_replacements": grp_stats["resolved"]}


def _configure_hdri_and_lighting_preset(preset_id: str, hdri_path: str, base_light_energies: dict, base_emissions: dict):
    """Switch scene lighting cleanly between `daylight`, `golden_hour`, `blue_hour`, and `interior_soft`."""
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
    p = cfg_map.get(preset_id, cfg_map["daylight"])

    if hdri_path and os.path.isfile(hdri_path):
        env_tex = nt.nodes.new("ShaderNodeTexEnvironment")
        env_tex.image = bpy.data.images.load(hdri_path, check_existing=True)
        nt.links.new(env_tex.outputs["Color"], bg.inputs["Color"])
    else:
        sky = nt.nodes.new("ShaderNodeTexSky")
        sky.sky_type = "NISHITA"
        sky.sun_elevation = math.radians(2.0 if preset_id == "blue_hour" else 40.0)
        nt.links.new(sky.outputs["Color"], bg.inputs["Color"])

    bg.inputs["Strength"].default_value = p["hdri_str"]
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    sc.view_settings.exposure = p["exp"]

    sun = bpy.data.objects.get("TropicalMorningSun")
    if not sun:
        _fops.light_add(type="SUN", location=(12.0, -18.0, 24.0))
        sun = bpy.context.active_object
        sun.name = "TropicalMorningSun"
        sun.data.angle = math.radians(1.6)
    sun.data.energy = p["sun_e"]
    sun.data.color = p["sun_col"]
    sun.rotation_euler = tuple(math.radians(a) for a in p["sun_rot"])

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
                bsdf.inputs["Emission Strength"].default_value = base_em * (1.85 if preset_id == "blue_hour" else 1.0)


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
    blender_arch.setup_cycles_sun_sky(W=W, samples=max(16, samples))

    # 2. Upgrade Koi Pond water + Carport Pergola + PBR Textures + Real-World Cubic UVs + CC0 3D Assets!
    _upgrade_koi_pond_and_carport_pergola(spec)
    pbr_stats = _upgrade_materials_to_pbr(material_mapping)
    _apply_world_cubic_uvs(pbr_stats["scale_by_bmat"])
    inst_stats = _instantiate_cc0_3d_assets_and_people(scene_manifest)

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

    rendered_files = []
    shot_filter = [str(x) for x in (job.get("shots") or [])]

    def _render_to(path: str) -> None:
        """Render one shot unless a shot filter (file-name prefixes) excludes it (hero-shot iteration mode)."""
        if shot_filter and not any(os.path.basename(path).startswith(p) for p in shot_filter):
            return
        sc.render.filepath = path
        bpy.ops.render.render(write_still=True)
        rendered_files.append(path)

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
        ab_cams = blender_arch.baseline_ab_cameras(W, D, total_h_m, front_sb_m, elev_dist)
        blender_arch.apply_camera_params(sc, cam, ab_cams["01"])
        p01 = os.path.join(renders_final, "01_facade_shift_lens.png")
        _render_to(p01)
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

    # 4. Save ArchViz `.blend` and export PBR-embedded `building_visual_web.glb` (with MEP unhidden for full BIM toggle!)
    col_mep.hide_render = False
    blend_path = os.path.join(scene_dir, "architecture_studio_archviz.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    web_glb = os.path.join(viewer_dir, "building_visual_web.glb")
    bpy.ops.export_scene.gltf(
        filepath=web_glb,
        export_format="GLB",
        export_apply=True,
        export_materials="EXPORT",
        export_image_format="JPEG",
        export_jpeg_quality=84,
    )

    return {
        "renders": rendered_files,
        "panorama_360": pano_path,
        "frames_dir": frames_dir,
        "blend": blend_path,
        "web_glb": web_glb,
        "pbr_stats": pbr_stats,
        "instancing_stats": inst_stats,
    }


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

