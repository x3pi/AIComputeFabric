"""Headless Blender 4.2 Cycles GPU + AgX Photorealistic Architectural Renderer (`cadfabric arch render`).

Reads `DesignSpec` (`design_spec.json`) and generates 5 studio-grade architectural renders:
  1. `01_facade_shift_lens.png` — 2-point shift-lens front elevation matching reference photography 1:1
  2. `02_axonometric_3d.png` — 3/4 exterior aerial view of the full 5.0 x 18.0 m BIM building + skylight + service yard
  3. `03_section_dollhouse_3d.png` — Longitudinal 3D cutaway revealing all 4 restaurant storeys, VIP suites & show kitchen
  4. `04_shopfront_eyelevel.png` — Pedestrian eye-level view of the ground-floor restaurant & honey-oak signage box
  5. `05_interior_restaurant_hall.png` — Ground-floor traditional-modern luxury restaurant hall looking toward heritage counter
"""
import json
import math
import os
import sys
import bpy
from mathutils import Euler, Vector


def _hex_rgba(h: str, alpha: float = 1.0):
    h = str(h or "#F5ECDF").lstrip("#")
    return (
        pow(int(h[0:2], 16) / 255.0, 2.2),
        pow(int(h[2:4], 16) / 255.0, 2.2),
        pow(int(h[4:6], 16) / 255.0, 2.2),
        alpha,
    )


def make_mat(name: str, hex_c: str, roughness: float = 0.65, metallic: float = 0.0, emission_strength: float = 0.0, coat: float = 0.0):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    rgba = _hex_rgba(hex_c)
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if coat > 0.0 and "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
    if emission_strength > 0.0 and "Emission Color" in bsdf.inputs:
        bsdf.inputs["Emission Color"].default_value = rgba
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def make_arch_glass_mat(name: str, tint_hex: str = "#DFEEF4", ior: float = 1.52, roughness: float = 0.015, refl_boost: float = 0.16):
    """Physically-based Fresnel architectural glass that passes shadow rays cleanly into the interior."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    lp = nt.nodes.new("ShaderNodeLightPath")
    fresnel = nt.nodes.new("ShaderNodeFresnel")
    fresnel.inputs["IOR"].default_value = ior

    math_max = nt.nodes.new("ShaderNodeMath")
    math_max.operation = "MAXIMUM"
    math_max.inputs[1].default_value = refl_boost

    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    transp.inputs["Color"].default_value = _hex_rgba(tint_hex)

    glossy = nt.nodes.new("ShaderNodeBsdfGlossy")
    glossy.inputs["Color"].default_value = (0.96, 0.98, 1.0, 1.0)
    glossy.inputs["Roughness"].default_value = roughness

    mix_glass = nt.nodes.new("ShaderNodeMixShader")
    mix_shadow = nt.nodes.new("ShaderNodeMixShader")
    out = nt.nodes.new("ShaderNodeOutputMaterial")

    nt.links.new(fresnel.outputs["Fac"], math_max.inputs[0])
    nt.links.new(math_max.outputs["Value"], mix_glass.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix_glass.inputs[1])
    nt.links.new(glossy.outputs["BSDF"], mix_glass.inputs[2])

    # Shadow rays pass through cleanly so sunlight illuminates floor & tables inside
    nt.links.new(lp.outputs["Is Shadow Ray"], mix_shadow.inputs["Fac"])
    nt.links.new(mix_glass.outputs["Shader"], mix_shadow.inputs[1])
    nt.links.new(transp.outputs["BSDF"], mix_shadow.inputs[2])
    nt.links.new(mix_shadow.outputs["Shader"], out.inputs["Surface"])
    return mat


def _link_col(obj, collection):
    if collection is not None:
        for col in list(obj.users_collection):
            col.objects.unlink(obj)
        collection.objects.link(obj)


def add_box(name: str, min_xyz_m: tuple, max_xyz_m: tuple, mat, collection=None):
    x0, y0, z0 = min_xyz_m
    x1, y1, z1 = max_xyz_m
    sx, sy, sz = max(0.004, x1 - x0), max(0.004, y1 - y0), max(0.004, z1 - z0)
    cx, cy, cz = (x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(cx, cy, cz))
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = (sx, sy, sz)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if mat:
        obj.data.materials.append(mat)
    _link_col(obj, collection)
    return obj


def add_cyl(name: str, r: float, depth: float, loc: tuple, mat, collection=None, rot_euler=(0.0, 0.0, 0.0), vertices: int = 24):
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=r, depth=depth, location=loc, rotation=rot_euler)
    obj = bpy.context.active_object
    obj.name = name
    if mat:
        obj.data.materials.append(mat)
    _link_col(obj, collection)
    return obj


def point_at(obj, target_xyz: tuple):
    direction = Vector(target_xyz) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def setup_cycles_sun_sky(W: float, samples: int = 160):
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
    cy.adaptive_threshold = 0.018
    cy.use_denoising = True
    cy.max_bounces = 10
    cy.diffuse_bounces = 5
    cy.glossy_bounces = 5
    cy.transmission_bounces = 8
    cy.transparent_max_bounces = 12

    try:
        sc.view_settings.view_transform = "AgX"
        sc.view_settings.look = "AgX - Medium High Contrast"
        sc.view_settings.exposure = 0.15
    except Exception:
        pass

    # Clear Daylight Sky Gradient matching reference photograph (#7BB2E8 -> #A9CEEF)
    world = bpy.data.worlds.new("ArchSkyWorld")
    sc.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    sep_xyz = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = _hex_rgba("#B6D4F0")  # Bright airy horizon
    ramp.color_ramp.elements[1].position = 0.48
    ramp.color_ramp.elements[1].color = _hex_rgba("#76ACE3")  # Crisp daytime blue sky
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 0.85
    out = nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(tex_coord.outputs["Generated"], sep_xyz.inputs["Vector"])
    nt.links.new(sep_xyz.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Warm Tropical Morning Sun from Upper-Left-Front shining squarely onto the -Y front facade!
    bpy.ops.object.light_add(type="SUN", location=(-6.5, -19.5, 21.5))
    sun = bpy.context.active_object
    sun.name = "TropicalMorningSun"
    point_at(sun, (W * 0.55, 1.5, 7.2))
    sun.data.energy = 5.4
    sun.data.angle = math.radians(1.6)
    sun.data.color = (1.0, 0.94, 0.85)


def _add_rattan_pendant(tag: str, lx: float, ly: float, z_ceil: float, mats: dict, col, cord_len: float = 0.34, energy: float = 65.0):
    """Sculpted woven rattan bell-dome pendant lamp with horizontal weave ribs + glowing warm Edison bulb."""
    add_cyl(f"Cord_{tag}", 0.006, cord_len, (lx, ly, z_ceil - cord_len * 0.5), mats["alu_charcoal"], col, vertices=10)
    add_cyl(f"Canopy_{tag}", 0.045, 0.025, (lx, ly, z_ceil - 0.012), mats["alu_charcoal"], col, vertices=16)

    z_top = z_ceil - cord_len
    # Multi-tier woven dome profile (4 stacked conical bands + woven rings for realistic basket silhouette)
    tiers = [
        (0.08, 0.14, 0.06, 0.03),
        (0.14, 0.185, 0.08, 0.10),
        (0.185, 0.21, 0.08, 0.18),
        (0.21, 0.215, 0.06, 0.25),
    ]
    for idx_t, (r_up, r_dn, dh, z_off) in enumerate(tiers):
        bpy.ops.mesh.primitive_cone_add(vertices=28, radius1=r_dn, radius2=r_up, depth=dh, location=(lx, ly, z_top - z_off))
        band = bpy.context.active_object
        band.name = f"RattanBand_{tag}_{idx_t}"
        bpy.ops.object.shade_smooth()
        band.data.materials.append(mats["rattan_weave" if idx_t % 2 == 0 else "rattan_glow"])
        _link_col(band, col)
        # Fine dark rattan trim hoop
        bpy.ops.mesh.primitive_torus_add(major_radius=r_dn, minor_radius=0.006, location=(lx, ly, z_top - z_off - dh * 0.48))
        hoop = bpy.context.active_object
        hoop.data.materials.append(mats["dark_timber"])
        _link_col(hoop, col)

    # Warm glowing Edison bulb inside basket
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=10, radius=0.042, location=(lx, ly, z_top - 0.17))
    bulb = bpy.context.active_object
    bulb.data.materials.append(mats["bulb_warm"])
    _link_col(bulb, col)

    bpy.ops.object.light_add(type="POINT", location=(lx, ly, z_top - 0.21))
    lt = bpy.context.active_object
    lt.data.energy = energy
    lt.data.shadow_soft_size = 0.16
    lt.data.color = (1.0, 0.73, 0.38)
    _link_col(lt, col)


def _add_dining_set_4pax(tag: str, cx: float, cy: float, z0: float, mats: dict, col):
    """Traditional-modern honey-oak rectangular dining table + 4 sculpted cane-back wooden chairs + tabletop condiments."""
    # Table top (1.18 x 0.74 m) with beveled warm oak + dark legs
    add_box(f"{tag}_Top", (cx - 0.58, cy - 0.36, z0 + 0.72), (cx + 0.58, cy + 0.36, z0 + 0.76), mats["honey_oak"], col)
    add_box(f"{tag}_Apron", (cx - 0.52, cy - 0.30, z0 + 0.66), (cx + 0.52, cy + 0.30, z0 + 0.72), mats["oak_timber"], col)
    for lx_off in (-0.50, 0.50):
        for ly_off in (-0.29, 0.29):
            add_cyl(f"{tag}_Leg_{lx_off}_{ly_off}", 0.022, 0.72, (cx + lx_off, cy + ly_off, z0 + 0.36), mats["oak_timber"], col, vertices=12)

    # Ceramic dipping sauce set & chopstick holder on table
    add_cyl(f"{tag}_TeaPot", 0.05, 0.09, (cx - 0.08, cy, z0 + 0.805), mats["ceramic_white"], col, vertices=14)
    add_cyl(f"{tag}_Bowl1", 0.045, 0.04, (cx + 0.10, cy - 0.08, z0 + 0.78), mats["ceramic_white"], col, vertices=14)

    # 4 Chairs (2 on front -Y side, 2 on back +Y side; or left/right) facing the table!
    chair_specs = [
        (cx - 0.29, cy - 0.44, 1.0),
        (cx + 0.29, cy - 0.44, 1.0),
        (cx - 0.29, cy + 0.44, -1.0),
        (cx + 0.29, cy + 0.44, -1.0),
    ]
    for idx_c, (chx, chy, dir_y) in enumerate(chair_specs):
        # Seat cushion + oak frame
        add_box(f"{tag}_ChSeat_{idx_c}", (chx - 0.21, chy - 0.20, z0 + 0.43), (chx + 0.21, chy + 0.20, z0 + 0.47), mats["honey_oak"], col)
        for sx in (-0.18, 0.18):
            for sy in (-0.17, 0.17):
                leg_h = 0.79 if (sy * dir_y < 0) else 0.44
                add_cyl(f"{tag}_ChLeg_{idx_c}_{sx}_{sy}", 0.015, leg_h, (chx + sx, chy + sy, z0 + leg_h * 0.5), mats["oak_timber"], col, vertices=10)
        # Curved/woven cane backrest on outer side (-dir_y)
        back_y = chy - dir_y * 0.17
        add_box(f"{tag}_ChBack_{idx_c}", (chx - 0.20, back_y - 0.015, z0 + 0.61), (chx + 0.20, back_y + 0.015, z0 + 0.79), mats["honey_oak"], col)
        add_box(f"{tag}_ChCane_{idx_c}", (chx - 0.16, back_y - 0.018, z0 + 0.64), (chx + 0.16, back_y + 0.018, z0 + 0.76), mats["cane_natural"], col)


def _add_monstera_hedge(W: float, mats: dict, col):
    """Layered lush tropical Monstera & philodendron leaves arching naturally along top of planter box."""
    leaf_mats = [mats["foliage_deep"], mats["foliage_mid"], mats["foliage_bright"]]
    # Base soil/foliage cushion inside planter trough
    add_box("Planter_Soil", (0.12, -0.46, 4.05), (W - 0.12, -0.02, 4.18), mats["dark_timber"], col)

    n_clusters = 34
    for i in range(n_clusters):
        cx = 0.18 + i * ((W - 0.36) / (n_clusters - 1))
        for layer in range(4):
            ang_z = math.radians(-35.0 + 24.0 * ((i * 3 + layer * 5) % 4) - 10.0)
            tilt_x = math.radians(32.0 + 14.0 * (layer % 3))
            roll_y = math.radians(-18.0 + 12.0 * ((i + layer) % 4))
            ly = -0.34 + 0.08 * layer + 0.04 * math.sin(i * 1.9 + layer)
            lz = 4.24 + 0.09 * layer + 0.05 * math.cos(i * 1.4)
            bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=0.19 + 0.025 * (layer % 2), location=(cx, ly, lz))
            lf = bpy.context.active_object
            bpy.ops.object.shade_smooth()
            lf.scale = (0.92, 1.35, 0.24)  # Broad sculpted tropical leaf blade!
            lf.rotation_euler = Euler((tilt_x, roll_y, ang_z), "XYZ")
            lf.data.materials.append(leaf_mats[(i + layer) % 3])
            _link_col(lf, col)


def _add_terrace_tropical_palms(x_base: float, y_base: float, z_base: float, mats: dict, col, tag: str):
    """Tall architectural Strelitzia / tropical palm fronds behind F4 glass balustrade."""
    leaf_mats = [mats["foliage_deep"], mats["foliage_mid"], mats["foliage_bright"]]
    for fi in range(9):
        az = math.radians(-65.0 + fi * 17.0)
        tilt = math.radians(22.0 + 6.0 * (fi % 3))
        h = 0.75 + 0.12 * (fi % 3)
        lx = x_base + 0.22 * math.sin(az)
        ly = y_base + 0.18 * math.cos(az)
        lz = z_base + h
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=0.28, location=(lx, ly, lz))
        fr = bpy.context.active_object
        fr.name = f"PalmFrond_{tag}_{fi}"
        fr.scale = (0.48, 0.18, 2.35)
        fr.rotation_euler = Euler((tilt * math.cos(az), tilt * math.sin(az), az), "XYZ")
        fr.data.materials.append(leaf_mats[fi % 3])
        _link_col(fr, col)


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
        "stucco_cream": make_mat("StuccoWarmIvory", "#FBF4E6", roughness=0.70),
        "plinth_white": make_mat("PlinthStone", "#FCFBF8", roughness=0.52),
        "concrete_slab": make_mat("ConcreteSlab", "#DED7CC", roughness=0.80),
        "floor_tile": make_mat("FloorTileTerrazzo", "#EDE4D3", roughness=0.26, coat=0.25),
        "wc_tile": make_mat("WcStoneTile", "#D7E0DF", roughness=0.25),
        "honey_oak": make_mat("HoneyOakSign", "#DBA36A", roughness=0.45),
        "oak_timber": make_mat("WarmOakSoffit", "#C2854C", roughness=0.48),
        "dark_timber": make_mat("RoastedWalnut", "#7A4B24", roughness=0.52),
        "cane_natural": make_mat("NaturalCaneWeave", "#DFB37C", roughness=0.62),
        "alu_charcoal": make_mat("CharcoalAnodizedAlu", "#23262B", roughness=0.28, metallic=0.72),
        "clear_glass": make_arch_glass_mat("ClearArchGlass", "#E4F0F5", ior=1.50, roughness=0.012, refl_boost=0.12),
        "dark_window_glass": make_arch_glass_mat("UpperReflectiveGlass", "#BDD4E0", ior=1.54, roughness=0.010, refl_boost=0.24),
        "balustrade_glass": make_arch_glass_mat("TemperedBalustradeGlass", "#9CC4D4", ior=1.52, roughness=0.015, refl_boost=0.22),
        "sheer_curtain": make_arch_glass_mat("SheerWhiteVoile", "#FAF8F4", ior=1.08, roughness=0.42, refl_boost=0.58),
        "rattan_weave": make_mat("RattanWeave", "#CE8E46", roughness=0.62, emission_strength=1.1),
        "rattan_glow": make_mat("RattanInnerGlow", "#ECA34B", roughness=0.55, emission_strength=3.2),
        "bulb_warm": make_mat("WarmEdisonBulb", "#FFE09E", roughness=0.15, emission_strength=22.0),
        "cove_led": make_mat("HeritageCoveLED", "#FFCA7A", roughness=0.25, emission_strength=6.5),
        "sign_white_3d": make_mat("SignCrispWhite", "#FDFCFA", roughness=0.24, emission_strength=0.18, coat=0.35),
        "foliage_deep": make_mat("MonsteraDeep", "#184A17", roughness=0.44, coat=0.2),
        "foliage_mid": make_mat("MonsteraEmerald", "#2B6E22", roughness=0.46, coat=0.2),
        "foliage_bright": make_mat("MonsteraLime", "#458F30", roughness=0.48, coat=0.15),
        "ceramic_white": make_mat("CeramicPorcelain", "#F8FAFC", roughness=0.12, coat=0.5),
        "stainless": make_mat("BrushedSS304", "#E2E8F0", roughness=0.20, metallic=0.92),
        "sidewalk": make_mat("SidewalkStone", "#DDD5C9", roughness=0.78),
        "sidewalk_joint": make_mat("PaverJoint", "#BEB5A8", roughness=0.85),
        "asphalt": make_mat("StreetAsphalt", "#585D66", roughness=0.86),
    }

    W = spec["site"]["width_mm"] / 1000.0
    D = spec["site"]["depth_mm"] / 1000.0
    rear_sb = spec["site"].get("rear_setback_mm", 1500) / 1000.0
    storeys = {s["id"]: s for s in spec.get("storeys") or []}

    # 0. Street, Stone Paver Sidewalk, White Plinth Step & Out-of-Camera Reflection Trees!
    add_box("CTX_Sidewalk", (-9.0, -2.65, -0.14), (W + 9.0, 0.25, 0.0), mats["sidewalk"], col_decor)
    for sx_i in range(-12, 24):
        gx = sx_i * 0.60
        add_box(f"CTX_PaverGrooveX_{sx_i}", (gx - 0.008, -2.65, -0.002), (gx + 0.008, 0.0, 0.002), mats["sidewalk_joint"], col_decor)
    add_box("CTX_Curb", (-9.0, -2.80, -0.22), (W + 9.0, -2.65, 0.01), mats["plinth_white"], col_decor)
    add_box("CTX_Asphalt", (-14.0, -16.0, -0.24), (W + 14.0, -2.80, -0.12), mats["asphalt"], col_decor)
    add_box("CTX_ShopPlinth", (0.0, -0.12, 0.0), (W, 0.30, 0.12), mats["plinth_white"], col_main)
    add_box("CTX_GroundRear", (-8.0, 0.0, -0.20), (W + 8.0, D + 6.0, -0.02), mats["sidewalk"], col_decor)

    # Invisible-to-camera street trees across the road for subtle green glass reflections (never eclipsing direct sunlight!)
    for tx_tree, ty_tree, tz_tree, tr_rad in [(-3.2, -9.5, 4.2, 2.2), (3.8, -10.5, 5.4, 2.5), (7.8, -8.8, 4.8, 2.1)]:
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, radius=tr_rad, location=(tx_tree, ty_tree, tz_tree))
        tr_obj = bpy.context.active_object
        bpy.ops.object.shade_smooth()
        tr_obj.name = f"ReflStreetTree_{tx_tree}"
        tr_obj.data.materials.append(mats["foliage_bright"])
        tr_obj.visible_camera = False
        tr_obj.visible_shadow = False  # Keep 100% golden sunlight on the front facade!
        _link_col(tr_obj, col_decor)

    # 1. Slabs & Warm Terrazzo Restaurant Floors
    for sl in spec.get("slabs") or []:
        st = storeys[sl["storey_id"]]
        z_top = st["elevation_mm"] / 1000.0
        t_m = sl.get("thickness_mm", 120) / 1000.0
        x, y, sw, sd = [v / 1000.0 for v in sl["rect_mm"]]
        fmat = mats["floor_tile"] if sl["storey_id"] != "ROOF" else mats["stucco_cream"]
        voids = sl.get("void_rects_mm") or []
        if not voids:
            add_box(sl["id"], (x, y, z_top - t_m), (x + sw, y + sd, z_top), fmat, col_main)
        else:
            vx, vy, vw, vd = [v / 1000.0 for v in voids[0]]
            if vy > y + 0.05:
                add_box(f"{sl['id']}_front", (x, y, z_top - t_m), (x + sw, vy, z_top), fmat, col_main)
            if y + sd > vy + vd + 0.05:
                add_box(f"{sl['id']}_rear", (x, vy + vd, z_top - t_m), (x + sw, y + sd, z_top), fmat, col_main)
            if vx > x + 0.05:
                add_box(f"{sl['id']}_left", (x, vy, z_top - t_m), (vx, vy + vd, z_top), fmat, col_main)
            if x + sw > vx + vw + 0.05:
                add_box(f"{sl['id']}_right", (vx + vw, vy, z_top - t_m), (x + sw, vy + vd, z_top), fmat, col_main)

    # 2. Walls & Openings (with East boundary wall isolated for Dollhouse Cutaway!)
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
            add_box(w["id"], (min(x1, x2) - abs(nx), min(y1, y2) - abs(ny), z0),
                    (max(x1, x2) + abs(nx), max(y1, y2) + abs(ny), z0 + wh), mats["stucco_cream"], target_col)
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

                gx0, gx1 = min(px1, px2), max(px1, px2)
                gy0, gy1 = min(py1, py2), max(py1, py2)
                oz0, oz1 = max(0.12 if w["storey_id"] == "F1" else z0, z0 + sill), z0 + sill + oh
                add_box(f"{op['id']}_frame_top", (gx0 - 0.03, gy0 - 0.045, oz1 - 0.055), (gx1 + 0.03, gy1 + 0.045, oz1), mats["alu_charcoal"], target_col)
                add_box(f"{op['id']}_frame_bot", (gx0 - 0.03, gy0 - 0.045, oz0), (gx1 + 0.03, gy1 + 0.045, oz0 + 0.045), mats["alu_charcoal"], target_col)
                n_bays = 4 if (ow >= 3.8 and w["storey_id"] == "F1") else (3 if ow >= 3.4 else (2 if ow >= 1.5 else 1))
                for bi in range(n_bays + 1):
                    mx = gx0 + (gx1 - gx0) * (bi / n_bays)
                    my = gy0 + (gy1 - gy0) * (bi / n_bays)
                    mw = 0.034 if bi in (0, n_bays) else 0.026
                    add_box(f"{op['id']}_mull_{bi}", (mx - mw, my - 0.045, oz0), (mx + mw, my + 0.045, oz1), mats["alu_charcoal"], target_col)
                g_mat = mats["clear_glass"] if w["storey_id"] == "F1" else mats["dark_window_glass"]
                add_box(f"{op['id']}_glass", (gx0, gy0 - 0.006, oz0 + 0.04), (gx1, gy1 + 0.006, oz1 - 0.05), g_mat, target_col)
                if w["storey_id"] == "F1" and ow >= 3.8:
                    # Left door L-lever handle matching reference photo!
                    add_box("D_F1_Escutcheon", (gx0 + 0.055, gy0 - 0.055, oz0 + 0.94), (gx0 + 0.085, gy0 - 0.042, oz0 + 1.12), mats["stainless"], target_col)
                    add_box("D_F1_Lever", (gx0 + 0.065, gy0 - 0.075, oz0 + 1.04), (gx0 + 0.195, gy0 - 0.052, oz0 + 1.065), mats["stainless"], target_col)
                cursor = off + ow
            if L > cursor + 0.02:
                pxa, pya = x1 + ux * cursor, y1 + uy * cursor
                add_box(f"{w['id']}_tail", (min(pxa, x2) - abs(nx), min(pya, y2) - abs(ny), z0),
                        (max(pxa, x2) + abs(nx), max(pya, y2) + abs(ny), z0 + wh), mats["stucco_cream"], target_col)

    # 3. 1:1 Signature Facade Architecture matching the reference photo!
    # 3a. Crisp Warm-Ivory Left/Right Pilasters, Floor Spandrel Bands & Asymmetric L-Shaped Crown
    add_box("FAC_Pilaster_Left", (0.0, -0.06, 0.0), (0.38, 0.25, 14.32), mats["stucco_cream"], col_main)
    add_box("FAC_Pilaster_Right", (W - 0.38, -0.06, 0.0), (W, 0.25, 15.00), mats["stucco_cream"], col_east_wall)
    add_box("FAC_Band_F2_Top", (0.0, -0.06, 6.96), (W, 0.25, 7.38), mats["stucco_cream"], col_main)
    add_box("FAC_Band_F3_Base", (0.0, -0.06, 7.22), (W, 0.08, 7.42), mats["stucco_cream"], col_main)
    add_box("FAC_Band_F4_Base", (0.0, -0.06, 10.42), (W, 0.25, 10.84), mats["stucco_cream"], col_main)
    add_box("FAC_Crown_Right_L", (W * 0.49, -0.06, 14.28), (W, 0.28, 15.00), mats["stucco_cream"], col_main)
    add_box("FAC_Parapet_LeftLow", (0.0, -0.06, 10.84), (0.24, 0.25, 11.96), mats["stucco_cream"], col_main)

    # 3b. Honey-Oak Vertical-Plank Signage & Planter Box + 46 Dentil Slats + 5 Corbel Brackets + Crisp White 3D Text!
    sb_x0, sb_x1 = -0.04, W + 0.04
    sb_y0, sb_y1 = -0.48, 0.04
    sb_z0, sb_z1 = 3.10, 4.20
    # Backing core
    add_box("FAC_SignBox_Core", (sb_x0 + 0.04, sb_y0 + 0.025, sb_z0 + 0.04), (sb_x1 - 0.04, sb_y1, sb_z1 - 0.04), mats["dark_timber"], col_main)
    # 30 vertical tongue-and-groove honey-oak planks across inset face!
    in_x0, in_x1 = sb_x0 + 0.11, sb_x1 - 0.11
    n_planks = 30
    plank_pitch = (in_x1 - in_x0) / n_planks
    for pi in range(n_planks):
        pxa = in_x0 + pi * plank_pitch + 0.004
        pxb = in_x0 + (pi + 1) * plank_pitch - 0.004
        add_box(f"FAC_SignPlank_{pi}", (pxa, sb_y0 + 0.012, sb_z0 + 0.08), (pxb, sb_y0 + 0.032, sb_z1 - 0.08), mats["honey_oak"], col_main)
    # Proud picture-frame border (top, bottom, left, right)
    add_box("FAC_SignFrame_Top", (sb_x0, sb_y0 - 0.015, sb_z1 - 0.085), (sb_x1, sb_y1, sb_z1), mats["honey_oak"], col_main)
    add_box("FAC_SignFrame_Bot", (sb_x0, sb_y0 - 0.015, sb_z0), (sb_x1, sb_y1, sb_z0 + 0.085), mats["honey_oak"], col_main)
    add_box("FAC_SignFrame_Left", (sb_x0, sb_y0 - 0.015, sb_z0), (sb_x0 + 0.11, sb_y1, sb_z1), mats["honey_oak"], col_main)
    add_box("FAC_SignFrame_Right", (sb_x1 - 0.11, sb_y0 - 0.015, sb_z0), (sb_x1, sb_y1, sb_z1), mats["honey_oak"], col_main)
    # Side return planks
    add_box("FAC_SignSide_L", (sb_x0, sb_y0, sb_z0), (sb_x0 + 0.03, sb_y1, sb_z1), mats["honey_oak"], col_main)
    add_box("FAC_SignSide_R", (sb_x1 - 0.03, sb_y0, sb_z0), (sb_x1, sb_y1, sb_z1), mats["honey_oak"], col_main)

    # Dense row of 46 fine timber dentil slats + 5 main projecting timber corbel beams underneath signboard!
    for di in range(46):
        dx = 0.08 + di * ((W - 0.16) / 45.0)
        add_box(f"FAC_Dentil_{di}", (dx - 0.012, sb_y0 + 0.05, 3.00), (dx + 0.012, 0.05, 3.10), mats["oak_timber"], col_main)
    for bi in range(5):
        bx = 0.18 + bi * ((W - 0.36) / 4.0)
        add_box(f"FAC_CorbelBeam_{bi}", (bx - 0.045, sb_y0 + 0.02, 2.94), (bx + 0.045, 0.12, 3.10), mats["honey_oak"], col_main)

    # Bold Crisp 3D Extruded Letters from spec `signboard_text`
    sign_txt = str(spec.get("signboard_text") or "").strip() or "BÁNH CUỐN CAO BẰNG"
    bpy.ops.object.text_add(location=(W * 0.5, sb_y0 - 0.022, 3.59), rotation=(math.radians(90.0), 0.0, 0.0))
    txt_obj = bpy.context.active_object
    txt_obj.name = "SIGN_TEXT_3D"
    txt_obj.data.body = sign_txt
    txt_obj.data.align_x = "CENTER"
    txt_obj.data.align_y = "CENTER"
    txt_obj.data.size = 0.335
    txt_obj.data.space_character = 1.03
    txt_obj.data.extrude = 0.032
    txt_obj.data.bevel_depth = 0.003
    ttf_bold = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
    if os.path.isfile(ttf_bold):
        txt_obj.data.font = bpy.data.fonts.load(ttf_bold)
    txt_obj.data.materials.append(mats["sign_white_3d"])
    _link_col(txt_obj, col_main)

    # Lush Sculpted Monstera Deliciosa Hedge on Planter Top
    _add_monstera_hedge(W, mats, col_decor)

    # 3c. Floor 2 Continuous Soft White Sheer Pleated Curtain + Right 6 Vertical Cream Louvers!
    for ci in range(44):
        cx_c = 0.44 + ci * (3.42 / 43.0)
        cy_c = 0.25 + 0.025 * math.sin(ci * 1.4)
        add_box(f"F2_SheerPleat_{ci}", (cx_c - 0.044, cy_c - 0.014, 4.35), (cx_c + 0.044, cy_c + 0.014, 6.88), mats["sheer_curtain"], col_decor)
    for si in range(6):
        sx_s = W - 0.96 + si * 0.105
        add_box(f"F2_RightLouver_{si}", (sx_s - 0.016, 0.04, 4.35), (sx_s + 0.016, 0.12, 6.90), mats["plinth_white"], col_main)

    # 3d. Grooved Warm Oak Ceiling Soffits & 8 Sculpted Woven Rattan Pendant Lamps (4 on F1 + 4 on F3)
    for stag, sx0, sx1, sy0, sy1, sz in [
        ("F1_Entry", 0.38, W - 0.38, -0.04, 1.50, 2.98),
        ("F3_Loggia", 0.38, W - 0.38, 0.0, 1.55, 10.36),
        ("F4_Terrace", 0.24, W * 0.49, 0.0, 2.75, 13.72),
    ]:
        n_sp = max(8, int((sx1 - sx0) / 0.16))
        pw = (sx1 - sx0) / n_sp
        for spi in range(n_sp):
            add_box(f"SoffitPlank_{stag}_{spi}", (sx0 + spi * pw + 0.003, sy0, sz), (sx0 + (spi + 1) * pw - 0.003, sy1, sz + 0.05), mats["oak_timber"], col_main)

    for floor_tag, z_ceil, y_lamp, p_energy in [("F1", 2.98, 0.28, 75.0), ("F3", 10.36, 0.56, 85.0)]:
        for li in range(4):
            lx = 0.88 + li * ((W - 1.76) / 3.0)
            _add_rattan_pendant(f"{floor_tag}_{li}", lx, y_lamp, z_ceil, mats, col_main, cord_len=0.32, energy=p_energy)

    # 3e. Tempered Glass Balustrades on F3 (3 panels with 2 vertical silver divider strips) & F4 Left Terrace
    add_box("RAIL_F3_Glass", (0.38, 0.03, 7.42), (W - 0.38, 0.048, 8.52), mats["balustrade_glass"], col_main)
    add_box("RAIL_F3_Cap", (0.38, 0.022, 8.51), (W - 0.38, 0.056, 8.535), mats["stainless"], col_main)
    for d_idx in (1, 2):
        dx = 0.38 + (W - 0.76) * (d_idx / 3.0)
        add_box(f"RAIL_F3_Div_{d_idx}", (dx - 0.015, 0.024, 7.42), (dx + 0.015, 0.054, 8.52), mats["stainless"], col_main)

    add_box("RAIL_F4_Glass", (0.24, 0.03, 10.84), (W * 0.49, 0.048, 11.96), mats["balustrade_glass"], col_main)
    add_box("RAIL_F4_Cap", (0.24, 0.022, 11.95), (W * 0.49, 0.056, 11.975), mats["stainless"], col_main)

    # 3f. Floor 4 Left Projecting Timber Pergola (26 fine closely-spaced rafters!) & Lush Terrace Palms
    pg_x0, pg_x1 = 0.04, W * 0.49
    add_box("PERGOLA_FrontBeam", (pg_x0, -0.42, 14.22), (pg_x1, -0.32, 14.38), mats["oak_timber"], col_main)
    add_box("PERGOLA_LeftBeam", (pg_x0, -0.42, 14.20), (pg_x0 + 0.10, 2.20, 14.38), mats["oak_timber"], col_main)
    add_box("PERGOLA_MidBeam", (pg_x0, 0.55, 14.16), (pg_x1, 0.64, 14.28), mats["dark_timber"], col_main)
    n_rafters = 26
    for ri in range(n_rafters):
        rx = pg_x0 + 0.12 + ri * ((pg_x1 - pg_x0 - 0.18) / (n_rafters - 1))
        add_box(f"PERGOLA_Rafter_{ri}", (rx - 0.016, -0.40, 14.24), (rx + 0.016, 2.15, 14.37), mats["honey_oak"], col_main)

    _add_terrace_tropical_palms(0.62, 0.55, 10.90, mats, col_decor, "Left")
    _add_terrace_tropical_palms(2.05, 0.60, 10.90, mats, col_decor, "Right")

    # 3g. Floor 4 Right Vertical Timber Louver Screen (19 crisp closely-spaced honey-oak slats + recessed glass!)
    lv_x0, lv_x1 = W * 0.49 + 0.04, W - 0.38
    add_box("F4_Right_RecessedGlass", (lv_x0, 0.38, 10.84), (lv_x1, 0.42, 13.85), mats["dark_window_glass"], col_main)
    n_louvers = 19
    for bi in range(n_louvers):
        bx = lv_x0 + 0.03 + bi * ((lv_x1 - lv_x0 - 0.06) / (n_louvers - 1))
        add_box(f"F4_LouverBlade_{bi}", (bx - 0.022, 0.02, 10.84), (bx + 0.022, 0.16, 14.28), mats["honey_oak"], col_main)

    # 4. Upscale Traditional-Modern Restaurant Interior Staging (Visible right through the F1 4-panel glass!)
    # 4a. Low indoor timber planter divider with bright green ferns behind F1 front tables (matching photo!)
    for px_box in (1.55, 3.45):
        add_box(f"F1_IndoorPlanter_{px_box}", (px_box - 0.62, 1.58, 0.12), (px_box + 0.62, 1.82, 0.78), mats["oak_timber"], col_decor)
        for fi in range(7):
            fx_l = px_box - 0.48 + fi * 0.16
            bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=0.14, location=(fx_l, 1.70, 0.88))
            plf = bpy.context.active_object
            bpy.ops.object.shade_smooth()
            plf.scale = (0.95, 0.85, 0.65)
            plf.data.materials.append(mats["foliage_bright" if fi % 2 == 0 else "foliage_mid"])
            _link_col(plf, col_decor)

    # 4b. Front & Mid Restaurant Dining Tables + Cane-Back Chairs (matching exact foreground row in photo!)
    for idx_tb, (tx, ty) in enumerate([(1.52, 1.05), (3.48, 1.05), (1.52, 2.75), (3.48, 2.75), (1.52, 4.45), (3.48, 4.45)]):
        _add_dining_set_4pax(f"F1_RestTable_{idx_tb}", tx, ty, 0.0, mats, col_decor)

    # 4c. Deeper Interior Hanging Rattan Lamps + Glowing Artisanal Heritage Shelving Backdrop (creates warm depth bokeh!)
    for dy_lamp in (3.35, 5.35):
        for dx_lamp in (1.45, 3.55):
            _add_rattan_pendant(f"F1_Inner_{dy_lamp}_{dx_lamp}", dx_lamp, dy_lamp, 3.65, mats, col_decor, cord_len=0.75, energy=55.0)

    # Back dining hall heritage display wall & welcoming counter at y = 6.55m (visible straight through F1 glass!)
    add_box("F1_HeritageBackdrop", (0.85, 6.48, 0.0), (4.15, 6.72, 3.45), mats["dark_timber"], col_decor)
    for sh_z in (1.15, 1.75, 2.35):
        add_box(f"F1_Shelf_{sh_z}", (1.05, 6.22, sh_z), (3.95, 6.50, sh_z + 0.04), mats["honey_oak"], col_decor)
        add_box(f"F1_CoveLED_{sh_z}", (1.10, 6.42, sh_z + 0.46), (3.90, 6.47, sh_z + 0.49), mats["cove_led"], col_decor)
        for vi in range(6):
            vx = 1.30 + vi * 0.48
            add_cyl(f"F1_CeramicVessel_{sh_z}_{vi}", 0.07, 0.22, (vx, 6.34, sh_z + 0.15), mats["ceramic_white" if vi % 2 == 0 else "cane_natural"], col_decor, vertices=16)
    add_box("F1_ReceptionBar", (1.35, 5.55, 0.0), (3.65, 6.05, 1.02), mats["honey_oak"], col_decor)
    add_box("F1_ReceptionStoneTop", (1.32, 5.52, 1.02), (3.68, 6.08, 1.07), mats["plinth_white"], col_decor)

    # 5. Stepped Stairs & Spec Fixtures across F2, F3, F4 (VIP Round Tables, Tea Bars, Steamer Kitchen)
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
            add_box(f"{st_it['id']}_f1_{si}", (sx0, t0, z_base + si * hr), (sx0 + sw * 0.46, t1, z_base + (si + 1) * hr), mats["honey_oak"], col_main)
        for si in range(n_r - half):
            t1 = sy0 + sd - si * (sd / max(1, n_r - half))
            t0 = sy0 + sd - (si + 1) * (sd / max(1, n_r - half))
            z_step = z_base + (half + si) * hr
            add_box(f"{st_it['id']}_f2_{si}", (sx0 + sw * 0.54, t0, z_step), (sx0 + sw, t1, z_step + hr), mats["honey_oak"], col_main)

    for fx in spec.get("fixtures") or []:
        if fx["storey_id"] == "F1" and "DINING-TABLE" in fx["sku"]:
            continue  # F1 front dining tables already sculpted in high detail above
        px, py, pz = [v / 1000.0 for v in fx["pos_mm"]]
        sku = fx["sku"]
        if "LIGHT-RATTAN" in sku:
            continue
        elif "VIP-ROUND" in sku:
            add_cyl(f"{fx['id']}_Top", 0.90, 0.05, (px, py, pz + 0.74), mats["dark_timber"], col_main, vertices=32)
            add_cyl(f"{fx['id']}_LazySusan", 0.48, 0.025, (px, py, pz + 0.775), mats["plinth_white"], col_main, vertices=28)
            add_cyl(f"{fx['id']}_Pedestal", 0.28, 0.72, (px, py, pz + 0.36), mats["honey_oak"], col_main, vertices=24)
            for ci in range(8):
                ang = 2.0 * math.pi * ci / 8.0
                add_cyl(f"{fx['id']}_VipCh_{ci}", 0.21, 0.45, (px + 1.12 * math.cos(ang), py + 1.12 * math.sin(ang), pz + 0.225), mats["cane_natural"], col_main, vertices=16)
        elif "DINING-TABLE" in sku:
            _add_dining_set_4pax(fx["id"], px, py, pz, mats, col_main)
        elif "TOILET" in sku or "BASIN" in sku:
            add_box(fx["id"], (px - 0.22, py - 0.28, pz), (px + 0.22, py + 0.28, pz + 0.72), mats["ceramic_white"], col_main)
        elif "STEAMER" in sku or "PANTRY" in sku or "CABINET" in sku:
            add_box(fx["id"], (px - 0.95, py - 0.32, pz), (px + 0.95, py + 0.32, pz + 0.88), mats["stainless" if "STEAMER" in sku else "honey_oak"], col_main)
        elif "WATER-SOLAR" in sku:
            add_box(fx["id"], (px - 0.90, py - 0.65, pz), (px + 0.90, py + 0.65, pz + 1.15), mats["stainless"], col_main)
        else:
            add_box(fx["id"], (px - 0.65, py - 0.42, pz), (px + 0.65, py + 0.42, pz + 0.68), mats["honey_oak"], col_main)

    # Warm golden restaurant ambient lighting across all 4 storeys
    for sid, z_fl, e_val in [("F1", 2.75, 190.0), ("F2", 6.25, 110.0), ("F3", 9.65, 115.0), ("F4", 13.05, 95.0)]:
        for ly in (2.6, 5.2, 12.8):
            bpy.ops.object.light_add(type="POINT", location=(W * 0.5, ly, z_fl))
            pl = bpy.context.active_object
            pl.data.energy = e_val if ly < 6.0 else 75.0
            pl.data.shadow_soft_size = 0.45
            pl.data.color = (1.0, 0.76, 0.44)
            _link_col(pl, col_main)

    # Roof skylight glass cap
    add_box("ROOF_SkylightGlass", (1.2, 7.1, 14.12), (3.8, 9.5, 14.24), mats["clear_glass"], col_main)

    # 6. Full 3D Engineering M&E Systems (`MEP_3D_Systems` — Water Supply, Sanitary 2% Drain, Lighting & Power Conduits, MSB/DB Panels)
    import bmesh

    col_mep = bpy.data.collections.new("MEP_3D_Systems")
    bpy.context.scene.collection.children.link(col_mep)
    mep_mats = {
        "cw": make_mat("MEP_ColdWater_PPR", "#0284C7", roughness=0.35),
        "san": make_mat("MEP_Sanitary_uPVC", "#EA580C", roughness=0.40),
        "light": make_mat("MEP_Conduit_Lighting", "#16A34A", roughness=0.42),
        "power": make_mat("MEP_Conduit_Power", "#DC2626", roughness=0.38),
        "panel": make_mat("MEP_Switchboard_Steel", "#334155", roughness=0.30, metallic=0.75),
    }

    def _build_batched_tubes(obj_name: str, segs: list, boxes: list, mat_obj):
        if not segs and not boxes:
            return
        bm = bmesh.new()
        for p1_mm, p2_mm, r_m in segs:
            v1 = Vector((p1_mm[0] / 1000.0, p1_mm[1] / 1000.0, p1_mm[2] / 1000.0))
            v2 = Vector((p2_mm[0] / 1000.0, p2_mm[1] / 1000.0, p2_mm[2] / 1000.0))
            dv = v2 - v1
            L = dv.length
            if L < 0.015:
                continue
            mid = (v1 + v2) * 0.5
            quat = dv.to_track_quat("Z", "Y")
            mat_xform = quat.to_matrix().to_4x4()
            mat_xform.translation = mid
            bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=8, radius1=r_m, radius2=r_m, depth=L, matrix=mat_xform)
        for center_mm, size_m in boxes:
            cx, cy, cz = center_mm[0] / 1000.0, center_mm[1] / 1000.0, center_mm[2] / 1000.0
            res_c = bmesh.ops.create_cube(bm, size=1.0)
            bmesh.ops.scale(bm, vec=Vector(size_m), verts=res_c["verts"])
            bmesh.ops.translate(bm, vec=Vector((cx, cy, cz)), verts=res_c["verts"])
        me = bpy.data.meshes.new(obj_name)
        bm.to_mesh(me)
        bm.free()
        ob = bpy.data.objects.new(obj_name, me)
        ob.data.materials.append(mat_obj)
        col_mep.objects.link(ob)

    cw_segs, san_segs = [], []
    for run in spec.get("mep_runs") or []:
        rm = max(0.014, float(run.get("diameter_mm", 32)) / 2000.0)
        if "CW" in str(run.get("system", "")) or "WATER" in str(run.get("system", "")):
            cw_segs.append((run["start_mm"], run["end_mm"], rm))
        else:
            san_segs.append((run["start_mm"], run["end_mm"], rm))
    _build_batched_tubes("MEP_Nuoc_Cap_PPR_Blue", cw_segs, [], mep_mats["cw"])
    _build_batched_tubes("MEP_Nuoc_Thoat_uPVC_Orange", san_segs, [], mep_mats["san"])

    el_light_segs, el_power_segs = [], []
    for er in spec.get("elec_runs") or []:
        rm = max(0.011, float(er.get("diameter_mm", 20)) / 2000.0)
        if er.get("circuit_type") == "LIGHT":
            el_light_segs.append((er["start_mm"], er["end_mm"], rm))
        else:
            el_power_segs.append((er["start_mm"], er["end_mm"], rm))
    _build_batched_tubes("MEP_Dien_ChieuSang_Green", el_light_segs, [], mep_mats["light"])
    _build_batched_tubes("MEP_Dien_DongLuc_Red", el_power_segs, [], mep_mats["power"])

    pnl_boxes = []
    for pnl in spec.get("elec_panels") or []:
        sz = (0.50, 0.22, 0.70) if "MSB" in pnl["id"] else (0.36, 0.14, 0.45)
        pnl_boxes.append((pnl["pos_mm"], sz))
    for dv in spec.get("elec_devices") or []:
        if dv["kind"] == "AC_INVERTER":
            pnl_boxes.append((dv["pos_mm"], (0.24, 0.92, 0.30)))
        elif dv["kind"] == "POWER_32A_STEAMER":
            pnl_boxes.append((dv["pos_mm"], (0.22, 0.15, 0.28)))
    _build_batched_tubes("MEP_TuDien_MSB_DB_Va_DieuHoa", [], pnl_boxes, mep_mats["panel"])
    # Conceal diagnostic M&E pipes during beauty marketing renders, then unhide before saving .blend & .glb!
    col_mep.hide_render = True

    return col_east_wall, col_mep, W, D


def render_all_views(spec: dict, renders_dir: str, blend_out: str, samples: int = 160) -> list:
    os.makedirs(renders_dir, exist_ok=True)
    W = spec["site"]["width_mm"] / 1000.0
    col_east_wall, col_mep, W, D = build_scene_from_spec(spec)
    # IMPORTANT: Set up Cycles Sun & Sky AFTER build_scene_from_spec() so `delete()` does not remove TropicalMorningSun!
    setup_cycles_sun_sky(W=W, samples=max(16, samples))
    sc = bpy.context.scene

    bpy.ops.object.camera_add(location=(W * 0.5, -26.5, 1.85))
    cam = bpy.context.active_object
    sc.camera = cam
    out_files = []

    if samples > 0:
        # ---- View 1: 1:1 Reference Front Elevation (2-Point Shift-Lens matching street photography!) ----
        sc.render.resolution_x = 1200
        sc.render.resolution_y = 1720
        cam.location = Vector((W * 0.5, -26.5, 1.85))
        cam.rotation_euler = Euler((math.radians(90.0), 0.0, 0.0), "XYZ")
        cam.data.lens = 46.0
        cam.data.shift_y = 0.178
        p1 = os.path.join(renders_dir, "01_facade_shift_lens.png")
        sc.render.filepath = p1
        bpy.ops.render.render(write_still=True)
        out_files.append(p1)

        # ---- View 2: 3/4 Exterior Aerial Perspective showing full 18m 3D Restaurant BIM Mass & Skylight ----
        sc.render.resolution_x = 1600
        sc.render.resolution_y = 1200
        cam.data.shift_y = 0.0
        cam.data.lens = 36.0
        cam.location = Vector((W + 17.5, -16.5, 15.8))
        point_at(cam, (W * 0.45, D * 0.40, 6.8))
        p2 = os.path.join(renders_dir, "02_axonometric_3d.png")
        sc.render.filepath = p2
        bpy.ops.render.render(write_still=True)
        out_files.append(p2)

        # ---- View 3: 3D Longitudinal Restaurant Section Cutaway (Dollhouse — All 4 Dining & VIP Storeys!) ----
        col_east_wall.hide_render = True
        cam.data.lens = 34.0
        cam.location = Vector((W + 21.0, D * 0.44, 8.6))
        point_at(cam, (W * 0.35, D * 0.44, 6.9))
        p3 = os.path.join(renders_dir, "03_section_dollhouse_3d.png")
        sc.render.filepath = p3
        bpy.ops.render.render(write_still=True)
        out_files.append(p3)
        col_east_wall.hide_render = False

        # ---- View 4: Pedestrian Eye-Level Restaurant Shopfront ("BÁNH CUỐN CAO BẰNG") ----
        sc.render.resolution_x = 1500
        sc.render.resolution_y = 1120
        cam.data.lens = 34.0
        cam.data.shift_y = 0.09
        cam.location = Vector((W * 0.5 - 1.15, -7.4, 1.65))
        cam.rotation_euler = Euler((math.radians(90.0), 0.0, math.radians(-8.2)), "XYZ")
        p4 = os.path.join(renders_dir, "04_shopfront_eyelevel.png")
        sc.render.filepath = p4
        bpy.ops.render.render(write_still=True)
        out_files.append(p4)

        # ---- View 5: Interior Ground-Floor Traditional-Modern Luxury Dining Hall ----
        sc.render.resolution_x = 1500
        sc.render.resolution_y = 1050
        cam.data.lens = 24.0
        cam.data.shift_y = 0.0
        cam.location = Vector((W * 0.5, 0.55, 1.52))
        point_at(cam, (W * 0.5, 6.2, 1.55))
        p5 = os.path.join(renders_dir, "05_interior_restaurant_hall.png")
        sc.render.filepath = p5
        bpy.ops.render.render(write_still=True)
        out_files.append(p5)

    if blend_out:
        col_mep.hide_render = False
        col_mep.hide_viewport = False
        os.makedirs(os.path.dirname(os.path.abspath(blend_out)), exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(blend_out))
        # Always export the complete visual 3D GLB (including 3D signage mesh, louvers, furniture, foliage & 3D M&E systems!)
        full_glb_out = os.path.join(os.path.dirname(os.path.abspath(blend_out)), "building_visual_full.glb")
        for obj in list(bpy.data.objects):
            if obj.name.startswith("ReflStreetTree_") or obj.type in ("LIGHT", "CAMERA"):
                bpy.data.objects.remove(obj, do_unlink=True)
            elif obj.type == "FONT":
                bpy.context.view_layer.objects.active = obj
                obj.select_set(True)
                bpy.ops.object.convert(target="MESH")
                obj.select_set(False)
        bpy.ops.export_scene.gltf(filepath=full_glb_out, export_format="GLB", export_apply=True)
    return out_files


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    if len(argv) < 2:
        raise SystemExit("Usage: blender -b --python blender_arch.py -- <design_spec.json> <renders_dir> [blend_out] [samples]")
    spec_path = argv[0]
    renders_dir = argv[1]
    blend_out = argv[2] if len(argv) >= 3 else ""
    samples = int(argv[3]) if len(argv) >= 4 else 160
    with open(spec_path, encoding="utf-8") as f:
        spec = json.load(f)
    files = render_all_views(spec, renders_dir, blend_out, samples=samples)
    print("ARCH_RENDERS_OK:", json.dumps(files))


if __name__ == "__main__":
    main()
