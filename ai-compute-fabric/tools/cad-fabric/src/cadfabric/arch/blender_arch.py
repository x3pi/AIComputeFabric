"""Headless Blender 4.2 Cycles GPU + AgX Architectural Renderer (`cadfabric arch render`).

Reads the exact `DesignSpec` (`design_spec.json`) and generates photorealistic architectural renders:
  1. `01_facade_shift_lens.png` — 2-point perspective shift-lens front elevation matching daytime tropical sun
  2. `02_axonometric_3d.png` — 3/4 exterior aerial view of the full 5.0 x 18.0 m BIM building + skylight + rear yard
  3. `03_section_dollhouse_3d.png` — Longitudinal 3D cutaway revealing all 4 storeys, stairs, restaurant & rooms!
  4. `04_shopfront_eyelevel.png` — Pedestrian eye-level view of the ground-floor restaurant & signage planter box.

Usage:
  blender -b --factory-startup --python blender_arch.py -- <design_spec.json> <renders_dir> <blend_out> [samples]
"""
import json
import math
import os
import sys
import bpy
from mathutils import Euler, Vector


def _hex_rgba(h: str, alpha: float = 1.0):
    h = str(h or "#EDE3D2").lstrip("#")
    return (
        pow(int(h[0:2], 16) / 255.0, 2.2),
        pow(int(h[2:4], 16) / 255.0, 2.2),
        pow(int(h[4:6], 16) / 255.0, 2.2),
        alpha,
    )


def make_mat(name: str, hex_c: str, roughness: float = 0.65, metallic: float = 0.0, alpha: float = 1.0, emission_strength: float = 0.0):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    rgba = _hex_rgba(hex_c, alpha=alpha)
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if alpha < 0.99 and "Alpha" in bsdf.inputs:
        bsdf.inputs["Alpha"].default_value = alpha
    if emission_strength > 0.0 and "Emission Color" in bsdf.inputs:
        bsdf.inputs["Emission Color"].default_value = rgba
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def add_box(name: str, min_xyz_m: tuple, max_xyz_m: tuple, mat, collection=None):
    x0, y0, z0 = min_xyz_m
    x1, y1, z1 = max_xyz_m
    sx, sy, sz = max(0.005, x1 - x0), max(0.005, y1 - y0), max(0.005, z1 - z0)
    cx, cy, cz = (x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(cx, cy, cz))
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = (sx, sy, sz)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if mat:
        obj.data.materials.append(mat)
    if collection is not None:
        for col in list(obj.users_collection):
            col.objects.unlink(obj)
        collection.objects.link(obj)
    return obj


def setup_cycles_sun_sky(samples: int = 96):
    sc = bpy.context.scene
    sc.unit_settings.system = "METRIC"
    sc.unit_settings.scale_length = 1.0
    sc.render.engine = "CYCLES"

    cy = sc.cycles
    cy.device = "GPU"
    gpu_ok = False
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        for dtype in ("OPTIX", "CUDA"):
            try:
                prefs.compute_device_type = dtype
                prefs.get_devices()
                gpus = [d for d in prefs.devices if d.type == dtype]
                if gpus:
                    for d in prefs.devices:
                        d.use = (d.type == dtype)
                    gpu_ok = True
                    break
            except Exception:
                continue
    except Exception:
        pass
    if not gpu_ok:
        cy.device = "CPU"

    cy.samples = int(samples)
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = 0.025
    cy.use_denoising = True
    cy.max_bounces = 8
    cy.diffuse_bounces = 4
    cy.glossy_bounces = 4
    cy.transmission_bounces = 6

    try:
        sc.view_settings.view_transform = "AgX"
        sc.view_settings.look = "AgX - Medium High Contrast"
        sc.view_settings.exposure = 0.25
    except Exception:
        pass

    # Crisp Azure Tropical Sky + Controlled Physical Directional Sun Lamp (matches reference photography!)
    world = bpy.data.worlds.new("ArchSkyWorld")
    sc.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    sep_xyz = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = _hex_rgba("#9BC5EC")  # Soft blue horizon
    ramp.color_ramp.elements[1].position = 0.55
    ramp.color_ramp.elements[1].color = _hex_rgba("#5596D6")  # Rich tropical blue sky
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 1.05
    out = nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(tex_coord.outputs["Generated"], sep_xyz.inputs["Vector"])
    nt.links.new(sep_xyz.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    bpy.ops.object.light_add(type="SUN", location=(8.0, -15.0, 22.0))
    sun = bpy.context.active_object
    sun.name = "TropicalSun"
    sun.rotation_euler = Euler((math.radians(52.0), math.radians(8.0), math.radians(-18.0)), "XYZ")
    sun.data.energy = 6.8
    sun.data.angle = math.radians(2.2)
    sun.data.color = (1.0, 0.96, 0.89)


def point_camera_at(cam_obj, target_xyz: tuple, roll_zero: bool = True):
    direction = Vector(target_xyz) - cam_obj.location
    rot_quat = direction.to_track_quat("-Z", "Y")
    cam_obj.rotation_euler = rot_quat.to_euler()


def build_scene_from_spec(spec: dict):
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    col_main = bpy.data.collections.new("BIM_Main")
    col_east_wall = bpy.data.collections.new("BIM_CutawayWall_East")
    col_decor = bpy.data.collections.new("Decor_NotInBOQ")
    bpy.context.scene.collection.children.link(col_main)
    bpy.context.scene.collection.children.link(col_east_wall)
    bpy.context.scene.collection.children.link(col_decor)

    mats = {
        "stucco_cream": make_mat("StuccoCream", "#E9DEC9", roughness=0.78),
        "concrete_slab": make_mat("ConcreteSlab", "#CFC7BA", roughness=0.80),
        "floor_tile": make_mat("FloorTileWarm", "#DFD0B8", roughness=0.35),
        "wc_tile": make_mat("WcTile", "#CFDCE0", roughness=0.28),
        "oak_timber": make_mat("WarmOakTimber", "#A86C38", roughness=0.48),
        "dark_timber": make_mat("DarkOakTimber", "#6E411E", roughness=0.52),
        "alu_charcoal": make_mat("CharcoalAlu", "#1C1F24", roughness=0.30, metallic=0.70),
        "clear_glass": make_mat("ClearArchGlass", "#263845", roughness=0.04, metallic=0.10, alpha=0.24),
        "balustrade_glass": make_mat("BalustradeGlass", "#70A4B8", roughness=0.06, metallic=0.12, alpha=0.42),
        "rattan_glow": make_mat("RattanLamp", "#D98A2B", roughness=0.58, emission_strength=2.4),
        "bulb_warm": make_mat("WarmBulb", "#FFD384", roughness=0.20, emission_strength=14.0),
        "sign_white_led": make_mat("SignWhiteLED", "#FFFFFF", roughness=0.22, emission_strength=0.45),
        "foliage_green": make_mat("MonsteraGreen", "#194D19", roughness=0.55),
        "foliage_bright": make_mat("LeafHighlight", "#2B6E26", roughness=0.50),
        "ceramic_white": make_mat("CeramicWhite", "#F8FAFC", roughness=0.14),
        "stainless": make_mat("StainlessSteel", "#CBD5E1", roughness=0.22, metallic=0.90),
        "sidewalk": make_mat("SidewalkPaver", "#C7BEB2", roughness=0.82),
        "asphalt": make_mat("StreetAsphalt", "#353940", roughness=0.88),
    }

    W = spec["site"]["width_mm"] / 1000.0
    D = spec["site"]["depth_mm"] / 1000.0
    rear_sb = spec["site"].get("rear_setback_mm", 1500) / 1000.0
    build_d = D - rear_sb
    storeys = {s["id"]: s for s in spec.get("storeys") or []}

    # Street & Sidewalk Context (marked NOT_IN_BOQ_SCOPE)
    add_box("CTX_Sidewalk", (-8.0, -3.4, -0.16), (W + 8.0, 0.2, 0.0), mats["sidewalk"], col_decor)
    add_box("CTX_Curb", (-8.0, -3.55, -0.26), (W + 8.0, -3.4, 0.02), mats["concrete_slab"], col_decor)
    add_box("CTX_Asphalt", (-12.0, -14.0, -0.28), (W + 12.0, -3.55, -0.14), mats["asphalt"], col_decor)
    add_box("CTX_GroundRear", (-8.0, 0.0, -0.20), (W + 8.0, D + 6.0, -0.02), mats["sidewalk"], col_decor)

    # 1. Slabs & Floor Finishes from `spec["slabs"]`
    for sl in spec.get("slabs") or []:
        st = storeys[sl["storey_id"]]
        z_top = st["elevation_mm"] / 1000.0
        t_m = sl.get("thickness_mm", 120) / 1000.0
        x, y, sw, sd = [v / 1000.0 for v in sl["rect_mm"]]
        voids = sl.get("void_rects_mm") or []
        if not voids:
            add_box(sl["id"], (x, y, z_top - t_m), (x + sw, y + sd, z_top), mats["stucco_cream"], col_main)
        else:
            # Split around central skylight/stair void so daylight pours down through the house!
            vx, vy, vw, vd = [v / 1000.0 for v in voids[0]]
            if vy > y + 0.05:
                add_box(f"{sl['id']}_front", (x, y, z_top - t_m), (x + sw, vy, z_top), mats["stucco_cream"], col_main)
            if y + sd > vy + vd + 0.05:
                add_box(f"{sl['id']}_rear", (x, vy + vd, z_top - t_m), (x + sw, y + sd, z_top), mats["stucco_cream"], col_main)
            if vx > x + 0.05:
                add_box(f"{sl['id']}_left", (x, vy, z_top - t_m), (vx, vy + vd, z_top), mats["stucco_cream"], col_main)
            if x + sw > vx + vw + 0.05:
                add_box(f"{sl['id']}_right", (vx + vw, vy, z_top - t_m), (x + sw, vy + vd, z_top), mats["stucco_cream"], col_main)

    # 2. Walls (with exact opening cutouts & East wall separated into `col_east_wall` for 3D Dollhouse Cutaway!)
    openings_by_wall = {}
    for op in spec.get("openings") or []:
        openings_by_wall.setdefault(op["host_wall_id"], []).append(op)

    for w in spec.get("walls") or []:
        st = storeys[w["storey_id"]]
        z0 = (st["elevation_mm"] + int(w.get("base_offset_mm", 0))) / 1000.0
        wh = (w.get("height_mm") or (st["height_mm"] - 120)) / 1000.0
        x1, y1 = w["start_mm"][0] / 1000.0, w["start_mm"][1] / 1000.0
        x2, y2 = w["end_mm"][0] / 1000.0, w["end_mm"][1] / 1000.0
        t = w.get("thickness_mm", 100) / 1000.0
        is_east_boundary = (abs(x1 - (W - 0.10)) < 0.16 and abs(x2 - (W - 0.10)) < 0.16 and abs(y2 - y1) > 2.0)
        target_col = col_east_wall if is_east_boundary else col_main

        L = math.hypot(x2 - x1, y2 - y1)
        yaw = math.atan2(y2 - y1, x2 - x1)
        ux, uy = math.cos(yaw), math.sin(yaw)
        nx, ny = -uy * (t * 0.5), ux * (t * 0.5)

        ops = sorted(openings_by_wall.get(w["id"], []), key=lambda o: o["offset_mm"])
        if not ops:
            mn_x = min(x1, x2) - abs(nx)
            mx_x = max(x1, x2) + abs(nx)
            mn_y = min(y1, y2) - abs(ny)
            mx_y = max(y1, y2) + abs(ny)
            add_box(w["id"], (mn_x, mn_y, z0), (mx_x, mx_y, z0 + wh), mats["stucco_cream"], target_col)
        else:
            cursor = 0.0
            for idx_o, op in enumerate(ops):
                off = op["offset_mm"] / 1000.0
                ow = op["width_mm"] / 1000.0
                oh = op["height_mm"] / 1000.0
                sill = int(op.get("sill_height_mm", 0)) / 1000.0
                if off > cursor + 0.02:
                    pxa, pya = x1 + ux * cursor, y1 + uy * cursor
                    pxb, pyb = x1 + ux * off, y1 + uy * off
                    add_box(f"{w['id']}_seg{idx_o}", (min(pxa, pxb) - abs(nx), min(pya, pyb) - abs(ny), z0),
                            (max(pxa, pxb) + abs(nx), max(pya, pyb) + abs(ny), z0 + wh), mats["stucco_cream"], target_col)
                px1, py1 = x1 + ux * off, y1 + uy * off
                px2, py2 = x1 + ux * (off + ow), y1 + uy * (off + ow)
                if sill > 0.02:
                    add_box(f"{w['id']}_sill{idx_o}", (min(px1, px2) - abs(nx), min(py1, py2) - abs(ny), z0),
                            (max(px1, px2) + abs(nx), max(py1, py2) + abs(ny), z0 + sill), mats["stucco_cream"], target_col)
                if z0 + wh > z0 + sill + oh + 0.02:
                    add_box(f"{w['id']}_lintel{idx_o}", (min(px1, px2) - abs(nx), min(py1, py2) - abs(ny), z0 + sill + oh),
                            (max(px1, px2) + abs(nx), max(py1, py2) + abs(ny), z0 + wh), mats["stucco_cream"], target_col)

                # Glazing + Charcoal Aluminum Mullions for the opening!
                gx0, gx1 = min(px1, px2), max(px1, px2)
                gy0, gy1 = min(py1, py2), max(py1, py2)
                oz0, oz1 = z0 + sill, z0 + sill + oh
                add_box(f"{op['id']}_frame_top", (gx0 - 0.03, gy0 - 0.04, oz1 - 0.055), (gx1 + 0.03, gy1 + 0.04, oz1), mats["alu_charcoal"], target_col)
                add_box(f"{op['id']}_frame_bot", (gx0 - 0.03, gy0 - 0.04, oz0), (gx1 + 0.03, gy1 + 0.04, oz0 + 0.045), mats["alu_charcoal"], target_col)
                n_bays = 4 if ow >= 3.8 and op["kind"] == "door" else (3 if ow >= 3.5 else (2 if ow >= 1.5 else 1))
                for bi in range(n_bays + 1):
                    mx = gx0 + (gx1 - gx0) * (bi / n_bays)
                    my = gy0 + (gy1 - gy0) * (bi / n_bays)
                    add_box(f"{op['id']}_mull_{bi}", (mx - 0.028, my - 0.045, oz0), (mx + 0.028, my + 0.045, oz1), mats["alu_charcoal"], target_col)
                add_box(f"{op['id']}_glass", (gx0 - 0.008, gy0 - 0.008, oz0 + 0.04), (gx1 + 0.008, gy1 + 0.008, oz1 - 0.05), mats["clear_glass"], target_col)
                if op["id"] == "D-F1-SHOP":
                    # Stainless H-handle on left swing door leaf!
                    add_box("D_F1_Handle", (gx0 + 0.88, gy0 - 0.07, oz0 + 0.92), (gx0 + 0.91, gy0 + 0.07, oz0 + 1.28), mats["stainless"], target_col)
                cursor = off + ow
            if L > cursor + 0.02:
                pxa, pya = x1 + ux * cursor, y1 + uy * cursor
                add_box(f"{w['id']}_tail", (min(pxa, x2) - abs(nx), min(pya, y2) - abs(ny), z0),
                        (max(pxa, x2) + abs(nx), max(pya, y2) + abs(ny), z0 + wh), mats["stucco_cream"], target_col)

    # 3. Facade Signature Details matching the reference image 1:1!
    # 3a. Front Left & Right Cream Pilasters (350mm wide full height 0..14.55m / 15.0m + Asymmetric L-Roof Parapet!)
    add_box("FAC_Pilaster_Left", (0.0, -0.05, 0.0), (0.35, 0.25, 14.55), mats["stucco_cream"], col_main)
    add_box("FAC_Pilaster_Right", (W - 0.35, -0.05, 0.0), (W, 0.25, 14.25), mats["stucco_cream"], col_east_wall)
    # Horizontal Cream Floor Fascia Bands
    add_box("FAC_Band_F3", (0.0, -0.05, 7.05), (W, 0.25, 7.38), mats["stucco_cream"], col_main)
    add_box("FAC_Band_F4", (0.0, -0.05, 10.45), (W, 0.25, 10.82), mats["stucco_cream"], col_main)
    add_box("FAC_Crown_Right_L", (W * 0.48, -0.05, 14.25), (W, 0.26, 15.00), mats["stucco_cream"], col_main)

    # 3b. Ground/F2 Timber Signage + Planter Box + 3D Extruded Vietnamese Letters "BÁNH CUỐN CAO BẰNG" + Monstera Foliage!
    add_box("FAC_SignBox_Body", (-0.06, -0.52, 3.08), (W + 0.06, 0.05, 4.18), mats["oak_timber"], col_main)
    add_box("FAC_SignBox_FrameTop", (-0.08, -0.55, 4.10), (W + 0.08, 0.05, 4.19), mats["dark_timber"], col_main)
    add_box("FAC_SignBox_FrameBot", (-0.08, -0.55, 3.05), (W + 0.08, 0.05, 3.14), mats["dark_timber"], col_main)
    for ci in range(22):
        xc = 0.08 + ci * ((W - 0.16) / 21.0)
        add_box(f"FAC_SignCorbel_{ci}", (xc - 0.02, -0.50, 2.96), (xc + 0.02, 0.02, 3.06), mats["dark_timber"], col_main)

    # 3D Text "BÁNH CUỐN CAO BẰNG" using NotoSans-Bold TrueType font!
    bpy.ops.object.text_add(location=(W * 0.5, -0.545, 3.55), rotation=(math.radians(90.0), 0.0, 0.0))
    txt_obj = bpy.context.active_object
    txt_obj.name = "SIGN_TEXT_3D"
    txt_obj.data.body = "BÁNH CUỐN CAO BẰNG"
    txt_obj.data.align_x = "CENTER"
    txt_obj.data.align_y = "CENTER"
    txt_obj.data.size = 0.29
    txt_obj.data.extrude = 0.035
    txt_obj.data.bevel_depth = 0.004
    ttf_bold = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
    if os.path.isfile(ttf_bold):
        txt_obj.data.font = bpy.data.fonts.load(ttf_bold)
    txt_obj.data.materials.append(mats["sign_white_led"])
    for c0 in list(txt_obj.users_collection):
        c0.objects.unlink(txt_obj)
    col_main.objects.link(txt_obj)

    # Lush Monstera / Tropical Foliage clusters along top of planter box (y=-0.45..0.0, z=4.18..4.62)
    for pi in range(26):
        px = 0.38 + pi * ((W - 0.76) / 25.0)
        py = -0.28 + 0.10 * math.sin(pi * 1.7)
        pz = 4.24 + 0.07 * math.cos(pi * 1.3)
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=0.22 + 0.04 * (pi % 3), location=(px, py, pz))
        lf = bpy.context.active_object
        lf.scale = (1.15, 0.95, 0.78)
        lf.data.materials.append(mats["foliage_green" if pi % 2 == 0 else "foliage_bright"])
        for c0 in list(lf.users_collection):
            c0.objects.unlink(lf)
        col_decor.objects.link(lf)

    # 3c. Warm Timber Ceiling Soffits & 8 Woven Rattan Pendant Lamps (4 on F1, 4 on F3) + Warm Interior Point Lights!
    add_box("SOFFIT_F1_Entry", (0.35, -0.02, 2.94), (W - 0.35, 1.40, 3.02), mats["oak_timber"], col_main)
    add_box("SOFFIT_F3_Loggia", (0.35, 0.0, 10.32), (W - 0.35, 1.55, 10.44), mats["oak_timber"], col_main)
    add_box("SOFFIT_F4_Terrace", (0.35, 0.0, 13.78), (W * 0.48, 2.60, 13.88), mats["oak_timber"], col_main)

    for floor_tag, z_ceil, y_lamp in [("F1", 2.94, 0.22), ("F3", 10.32, 0.55)]:
        for li in range(4):
            lx = 0.92 + li * ((W - 1.84) / 3.0)
            # Cord
            add_box(f"LampCord_{floor_tag}_{li}", (lx - 0.008, y_lamp - 0.008, z_ceil - 0.32), (lx + 0.008, y_lamp + 0.008, z_ceil), mats["alu_charcoal"], col_main)
            # Woven basket shade (truncated cone)
            bpy.ops.mesh.primitive_cone_add(vertices=24, radius1=0.21, radius2=0.12, depth=0.28, location=(lx, y_lamp, z_ceil - 0.44))
            shd = bpy.context.active_object
            shd.data.materials.append(mats["rattan_glow"])
            for c0 in list(shd.users_collection):
                c0.objects.unlink(shd)
            col_main.objects.link(shd)
            # Warm glowing bulb + point light
            bpy.ops.object.light_add(type="POINT", location=(lx, y_lamp, z_ceil - 0.48))
            lt = bpy.context.active_object
            lt.data.energy = 85.0
            lt.data.color = (1.0, 0.72, 0.38)
            for c0 in list(lt.users_collection):
                c0.objects.unlink(lt)
            col_main.objects.link(lt)

    # 3d. Tempered Glass Balustrades on F3 (full width) & F4 (left terrace)
    add_box("RAIL_F3_Glass", (0.35, 0.04, 7.38), (W - 0.35, 0.06, 8.48), mats["balustrade_glass"], col_main)
    add_box("RAIL_F4_Glass", (0.35, 0.04, 10.82), (W * 0.48, 0.06, 11.92), mats["balustrade_glass"], col_main)

    # 3e. Floor 4 Left Timber Pergola Canopy & Terrace Tropical Plants
    pg_x1 = W * 0.48
    add_box("PERGOLA_FrontBeam", (0.12, -0.38, 14.22), (pg_x1, -0.28, 14.38), mats["dark_timber"], col_main)
    for ri in range(15):
        rx = 0.18 + ri * ((pg_x1 - 0.24) / 14.0)
        add_box(f"PERGOLA_Rafter_{ri}", (rx - 0.022, -0.36, 14.18), (rx + 0.022, 1.45, 14.32), mats["oak_timber"], col_main)
    for ti_p, px_p in enumerate([0.65, 1.95]):
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=0.45, location=(px_p, 0.55, 11.65))
        tp = bpy.context.active_object
        tp.scale = (0.85, 0.85, 1.45)
        tp.data.materials.append(mats["foliage_green"])
        for c0 in list(tp.users_collection):
            c0.objects.unlink(tp)
        col_decor.objects.link(tp)

    # 3f. Floor 4 Right Vertical Timber Louvers (16 crisp vertical slats!)
    lv_x0, lv_x1 = W * 0.48 + 0.06, W - 0.35
    for bi in range(16):
        bx = lv_x0 + 0.04 + bi * ((lv_x1 - lv_x0 - 0.08) / 15.0)
        add_box(f"F4_LouverBlade_{bi}", (bx - 0.025, 0.02, 10.82), (bx + 0.025, 0.14, 14.25), mats["oak_timber"], col_main)
    # F2 Right accent vertical louvers (visible on right side of F2 window in reference photo!)
    for bi in range(5):
        bx = W - 0.95 + bi * 0.13
        add_box(f"F2_RightSlat_{bi}", (bx - 0.018, 0.03, 4.30), (bx + 0.018, 0.11, 6.85), mats["stucco_cream"], col_main)

    # 4. Stepped Stairs, Furniture, Dining Tables & Warm Interior Lighting across all 4 Storeys!
    for st_it in spec.get("stairs") or []:
        st = storeys[st_it["storey_id"]]
        sx0, sy0, sw, sd = [v / 1000.0 for v in st_it["rect_mm"]]
        z_base = st["elevation_mm"] / 1000.0
        n_r = int(st_it["num_risers"])
        hr = st_it["riser_height_mm"] / 1000.0
        half = n_r // 2
        for si in range(half):
            t0 = sy0 + si * (sd / max(1, half))
            t1 = sy0 + (si + 1) * (sd / max(1, half))
            add_box(f"{st_it['id']}_f1_{si}", (sx0, t0, z_base + si * hr), (sx0 + sw * 0.46, t1, z_base + (si + 1) * hr), mats["oak_timber"], col_main)
        for si in range(n_r - half):
            t1 = sy0 + sd - si * (sd / max(1, n_r - half))
            t0 = sy0 + sd - (si + 1) * (sd / max(1, n_r - half))
            z_step = z_base + (half + si) * hr
            add_box(f"{st_it['id']}_f2_{si}", (sx0 + sw * 0.54, t0, z_step), (sx0 + sw, t1, z_step + hr), mats["oak_timber"], col_main)

    for fx in spec.get("fixtures") or []:
        px, py, pz = [v / 1000.0 for v in fx["pos_mm"]]
        sku = fx["sku"]
        if "LIGHT-RATTAN" in sku:
            continue
        elif "DINING-TABLE" in sku:
            add_box(f"{fx['id']}_top", (px - 0.58, py - 0.36, pz + 0.72), (px + 0.58, py + 0.36, pz + 0.76), mats["oak_timber"], col_main)
            for cx_off in (-0.50, 0.50):
                for cy_off in (-0.30, 0.30):
                    add_box(f"{fx['id']}_leg_{cx_off}_{cy_off}", (px + cx_off - 0.025, py + cy_off - 0.025, pz), (px + cx_off + 0.025, py + cy_off + 0.025, pz + 0.72), mats["dark_timber"], col_main)
        elif "TOILET" in sku or "BASIN" in sku:
            add_box(fx["id"], (px - 0.22, py - 0.28, pz), (px + 0.22, py + 0.28, pz + 0.72), mats["ceramic_white"], col_main)
        elif "STEAMER" in sku or "CABINET" in sku:
            add_box(fx["id"], (px - 1.10, py - 0.35, pz), (px + 1.10, py + 0.35, pz + 0.86), mats["stainless" if "STEAMER" in sku else "oak_timber"], col_main)
        elif "WATER-SOLAR" in sku:
            add_box(fx["id"], (px - 0.90, py - 0.65, pz), (px + 0.90, py + 0.65, pz + 1.15), mats["stainless"], col_main)
        else:
            add_box(fx["id"], (px - 0.75, py - 0.65, pz), (px + 0.75, py + 0.65, pz + 0.55), mats["oak_timber"], col_main)

    # Warm interior ambient lights on every floor so interior glows softly through glass!
    for sid, z_fl in [("F1", 2.6), ("F2", 6.3), ("F3", 9.6), ("F4", 13.0)]:
        for ly in (3.2, 13.2):
            bpy.ops.object.light_add(type="POINT", location=(W * 0.5, ly, z_fl))
            pl = bpy.context.active_object
            pl.data.energy = 160.0 if sid == "F1" else 95.0
            pl.data.color = (1.0, 0.78, 0.48)
            for c0 in list(pl.users_collection):
                c0.objects.unlink(pl)
            col_main.objects.link(pl)

    # Skylight glass cap on Roof
    add_box("ROOF_SkylightGlass", (1.2, 7.1, 14.12), (3.8, 9.5, 14.24), mats["clear_glass"], col_main)

    return col_east_wall, W, D


def render_all_views(spec: dict, renders_dir: str, blend_out: str, samples: int = 96) -> list:
    os.makedirs(renders_dir, exist_ok=True)
    setup_cycles_sun_sky(samples=samples)
    col_east_wall, W, D = build_scene_from_spec(spec)
    sc = bpy.context.scene

    bpy.ops.object.camera_add(location=(W * 0.5, -21.5, 2.2))
    cam = bpy.context.active_object
    sc.camera = cam
    out_files = []

    # ---- View 1: Architectural 2-Point Perspective Front Elevation (Shift-Lens matching reference photo!) ----
    sc.render.resolution_x = 1200
    sc.render.resolution_y = 1680
    cam.location = Vector((W * 0.5, -26.2, 2.25))
    cam.rotation_euler = Euler((math.radians(90.0), 0.0, 0.0), "XYZ")
    cam.data.lens = 50.0
    cam.data.shift_y = 0.192  # True architectural shift-lens with clean sky margin above +15.0m!
    p1 = os.path.join(renders_dir, "01_facade_shift_lens.png")
    sc.render.filepath = p1
    bpy.ops.render.render(write_still=True)
    out_files.append(p1)

    # ---- View 2: 3/4 Exterior Aerial Perspective showing full 18m 3D BIM Mass, Skylight & Rear Courtyard ----
    sc.render.resolution_x = 1600
    sc.render.resolution_y = 1200
    cam.data.shift_y = 0.0
    cam.data.lens = 36.0
    cam.location = Vector((W + 17.5, -16.5, 15.8))
    point_camera_at(cam, (W * 0.45, D * 0.40, 6.8))
    p2 = os.path.join(renders_dir, "02_axonometric_3d.png")
    sc.render.filepath = p2
    bpy.ops.render.render(write_still=True)
    out_files.append(p2)

    # ---- View 3: 3D Longitudinal Section Cutaway (Dollhouse) — Hides East Boundary Wall to reveal all 4 floors! ----
    col_east_wall.hide_render = True
    cam.data.lens = 34.0
    cam.location = Vector((W + 21.0, D * 0.44, 8.6))
    point_camera_at(cam, (W * 0.35, D * 0.44, 6.9))
    p3 = os.path.join(renders_dir, "03_section_dollhouse_3d.png")
    sc.render.filepath = p3
    bpy.ops.render.render(write_still=True)
    out_files.append(p3)
    col_east_wall.hide_render = False

    # ---- View 4: Eye-level Pedestrian Restaurant Shopfront ("Bánh Cuốn Cao Bằng") ----
    sc.render.resolution_x = 1500
    sc.render.resolution_y = 1100
    cam.data.lens = 32.0
    cam.data.shift_y = 0.08
    cam.location = Vector((W * 0.5 - 1.4, -7.8, 1.68))
    cam.rotation_euler = Euler((math.radians(90.0), 0.0, math.radians(-9.5)), "XYZ")
    p4 = os.path.join(renders_dir, "04_shopfront_eyelevel.png")
    sc.render.filepath = p4
    bpy.ops.render.render(write_still=True)
    out_files.append(p4)

    if blend_out:
        os.makedirs(os.path.dirname(os.path.abspath(blend_out)), exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(blend_out))
    return out_files


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if len(argv) < 2:
        raise SystemExit("Usage: blender -b --python blender_arch.py -- <design_spec.json> <renders_dir> [blend_out] [samples]")
    spec_path = argv[0]
    renders_dir = argv[1]
    blend_out = argv[2] if len(argv) >= 3 else ""
    samples = int(argv[3]) if len(argv) >= 4 else 96
    with open(spec_path, encoding="utf-8") as f:
        spec = json.load(f)
    files = render_all_views(spec, renders_dir, blend_out, samples=samples)
    print("ARCH_RENDERS_OK:", json.dumps(files))


if __name__ == "__main__":
    main()

