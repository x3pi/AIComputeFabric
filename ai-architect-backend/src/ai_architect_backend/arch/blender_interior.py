"""Bespoke High-Craft 3D PBR Interior Architecture & Furniture Mesh Generator for Blender 4.x Cycles (`blender_interior.py`).

Generates beveled, style-driven architectural millwork (recessed LED cove ceilings, fluted wood & bookmatched stone
feature walls, 2-layer pleated floor-to-ceiling curtains, woven rugs, framed backlit artwork, ceramic-potted olive trees)
and bespoke designer furniture (L-sofas with cushions, channel-tufted beds with bedside pendant lamps, full-height
tinted-glass wardrobes with internal LEDs, waterfall stone kitchen islands with barstools, 8-seat dining tables with
linear chandeliers, contemporary Vietnamese ancestral altars, and backlit-mirror spa bathrooms).
Every object uses its exact BIM `element_id` prefix for 1:1 clickable BIM inspection in `CadFabric App`.
"""
import math

import blender_fastops as _fops  # O(1) bpy.data primitives (bpy.ops was quadratic on big scenes)


def build_style_materials(spec: dict, make_mat, make_arch_glass_mat) -> dict:
    ist = spec.get("interior_studio") if isinstance(spec.get("interior_studio"), dict) else {}
    pal = ist.get("palette") or {}
    return {
        "wood_pri": make_mat("IST_WoodPrimary", pal.get("wood_primary_hex") or "#C89664", roughness=0.40, coat=0.18),
        "wood_sec": make_mat("IST_WoodSecondary", pal.get("wood_secondary_hex") or "#8F6139", roughness=0.44, coat=0.15),
        "wall_panel": make_mat("IST_WallPanel", pal.get("wall_panel_hex") or "#EFE7DA", roughness=0.62),
        "stone_acc": make_mat("IST_StoneBookmatch", pal.get("stone_accent_hex") or "#EAE3D6", roughness=0.22, coat=0.45),
        "upholstery": make_mat("IST_UpholsteryLinen", pal.get("upholstery_hex") or "#DDD4C6", roughness=0.82),
        "accent_fab": make_mat("IST_AccentFabric", pal.get("accent_fabric_hex") or "#647A5C", roughness=0.78),
        "metal_trim": make_mat("IST_MetalTrim", pal.get("metal_trim_hex") or "#BFA37A", roughness=0.24, metallic=0.88),
        "rug_woven": make_mat("IST_WovenRug", "#C4B49C" if (pal.get("rug_hex") or "").upper() in ("", "#E2D9C8") else pal.get("rug_hex"), roughness=0.94),
        "rug_border": make_mat("IST_WovenRugBorder", "#A8967D", roughness=0.92),
        "curt_linen": make_mat("IST_CurtainLinen", pal.get("curtain_hex") or "#FAF6EE", roughness=0.76),
        "curt_sheer": make_arch_glass_mat("IST_CurtainSheer", "#FDFBF7", ior=1.05, roughness=0.38, refl_boost=0.35),
        "tinted_glass": make_arch_glass_mat("IST_WardrobeBronzeGlass", "#9E8B76", ior=1.51, roughness=0.02, refl_boost=0.28),
        "oled_screen": make_mat("IST_OledGallery", "#060709", roughness=0.06, coat=0.85),
        "induction_glass": make_mat("IST_InductionBlack", "#111315", roughness=0.08, coat=0.80),
        "mirror_chrome": make_mat("IST_MirrorSilver", "#F8FAFC", roughness=0.02, metallic=0.98),
        "cove_warm": make_mat("IST_CoveLED2700K", "#FFD494", roughness=0.20, emission_strength=5.5),
        "lotus_gold": make_mat("IST_LotusBacklit", "#FFCA70", roughness=0.25, emission_strength=4.2),
        "ceramic_pot": make_mat("IST_CeramicArt", "#E6DFD3", roughness=0.35, coat=0.25),
        "art_canvas": make_mat("IST_ArtCanvas", "#C7B299", roughness=0.65),
        "gypsum_white": make_mat("IST_GypsumCeiling", "#FAF8F5", roughness=0.72),
        "carpet_tile": make_mat("IST_CarpetModular", pal.get("rug_hex") or "#6E7785", roughness=0.90),
        "chair_mesh": make_mat("IST_ErgonomicMesh", pal.get("upholstery_hex") or "#374151", roughness=0.80),
        "led_4000k": make_mat("IST_LinearLED4000K", "#F4F8FF", roughness=0.15, emission_strength=8.5),
        "monitor_glow": make_mat("IST_WorkstationDisplay", "#DCEBFF", roughness=0.12, emission_strength=1.15, coat=0.65),
    }


def _add_batched_boxes_world(bpy, link_col, name: str, boxes: list, mat, col):
    """Merge `(cx, cy, cz, sx, sy, sz)` boxes in world space into a single O(1) mesh object."""
    if not boxes:
        return None
    import bmesh
    from mathutils import Matrix
    bm = bmesh.new()
    bm.loops.layers.uv.new("UVMap")
    for cx, cy, cz, sx, sy, sz in boxes:
        xf = Matrix.Translation((cx, cy, cz)) @ Matrix.Diagonal((max(0.004, sx), max(0.004, sy), max(0.004, sz), 1.0))
        bmesh.ops.create_cube(bm, size=1.0, matrix=xf, calc_uvs=True)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    ob.data.materials.append(mat)
    link_col(ob, col)
    return ob


def _add_batched_boxes_local(bpy, link_col, name: str, px: float, py: float, pz: float, rot_rad: float, boxes: list, mat, col):
    """Merge local `(lx, ly, lz, sx, sy, sz)` boxes into 1 O(1) rotated mesh object."""
    if not boxes:
        return None
    import bmesh
    from mathutils import Euler, Matrix
    bm = bmesh.new()
    bm.loops.layers.uv.new("UVMap")
    for lx, ly, lz, sx, sy, sz in boxes:
        xf = Matrix.Translation((lx, ly, lz)) @ Matrix.Diagonal((max(0.004, sx), max(0.004, sy), max(0.004, sz), 1.0))
        bmesh.ops.create_cube(bm, size=1.0, matrix=xf, calc_uvs=True)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    ob.location = (px, py, pz)
    ob.rotation_euler = Euler((0.0, 0.0, rot_rad), "XYZ")
    ob.data.materials.append(mat)
    link_col(ob, col)
    return ob


def _add_beveled_box(bpy, link_col, name: str, cx: float, cy: float, cz: float, sx: float, sy: float, sz: float, rot_z_rad: float, mat, col, bevel_m: float = 0.018):
    import bmesh
    from mathutils import Euler, Vector
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    sx_c, sy_c, sz_c = max(0.01, float(sx)), max(0.01, float(sy)), max(0.01, float(sz))
    bmesh.ops.scale(bm, vec=Vector((sx_c, sy_c, sz_c)), verts=bm.verts)
    if bevel_m > 0.002:
        bw = min(float(bevel_m), min(sx_c, sy_c, sz_c) * 0.28)
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bw, segments=2, affect="EDGES")
    for f in bm.faces:
        f.smooth = (bevel_m > 0.002)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    ob.location = (cx, cy, cz)
    ob.rotation_euler = Euler((0.0, 0.0, rot_z_rad), "XYZ")
    ob.data.materials.append(mat)
    link_col(ob, col)
    return ob


def _local_to_world(px: float, py: float, lx: float, ly: float, rot_rad: float) -> tuple[float, float]:
    c, s = math.cos(rot_rad), math.sin(rot_rad)
    return px + lx * c - ly * s, py + lx * s + ly * c


def build_interior_elements_3d(bpy, Euler, spec: dict, imats: dict, base_mats: dict, add_box, add_cyl, link_col, col_main):
    """Build 3D architectural interior millwork & surfaces (`spec['interior_elements']`) with 1:1 BIM IDs."""
    for ie in spec.get("interior_elements") or []:
        eid = ie["id"]
        kind = ie.get("kind", "")
        x0, y0, z0 = [v / 1000.0 for v in ie["bbox_min_mm"]]
        x1, y1, z1 = [v / 1000.0 for v in ie["bbox_max_mm"]]
        cx, cy, cz = 0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1)
        sx, sy, sz = max(0.04, x1 - x0), max(0.04, y1 - y0), max(0.02, z1 - z0)

        if kind == "ceiling_cove":
            # Perimeter dropped gypsum soffit tray (0.55m wide border) + warm indirect LED cove ring + soft area bounce light!
            rim = min(0.55, sx * 0.18, sy * 0.18)
            add_box(f"{eid}_TrayN", (x0, y1 - rim, z0), (x1, y1, z1), imats["gypsum_white"], col_main)
            add_box(f"{eid}_TrayS", (x0, y0, z0), (x1, y0 + rim, z1), imats["gypsum_white"], col_main)
            add_box(f"{eid}_TrayW", (x0, y0 + rim, z0), (x0 + rim, y1 - rim, z1), imats["gypsum_white"], col_main)
            add_box(f"{eid}_TrayE", (x1 - rim, y0 + rim, z0), (x1, y1 - rim, z1), imats["gypsum_white"], col_main)
            # Glowing recessed LED strips along inner cove lip
            add_box(f"{eid}_LedN", (x0 + rim, y1 - rim - 0.03, z0 + 0.02), (x1 - rim, y1 - rim, z0 + 0.045), imats["cove_warm"], col_main)
            add_box(f"{eid}_LedS", (x0 + rim, y0 + rim, z0 + 0.02), (x1 - rim, y0 + rim + 0.03, z0 + 0.045), imats["cove_warm"], col_main)
            add_box(f"{eid}_LedW", (x0 + rim, y0 + rim, z0 + 0.02), (x0 + rim + 0.03, y1 - rim, z0 + 0.045), imats["cove_warm"], col_main)
            add_box(f"{eid}_LedE", (x1 - rim - 0.03, y0 + rim, z0 + 0.02), (x1 - rim, y1 - rim, z0 + 0.045), imats["cove_warm"], col_main)
            # Soft studio AREA light filling the room evenly without washing out wood/rug contrast
            _fops.light_add(type="AREA", location=(cx, cy, z0 - 0.05))
            al = bpy.context.active_object
            al.name = f"Light_{eid}"
            al.data.shape = "RECTANGLE"
            al.data.size = max(1.2, (sx - 2 * rim) * 0.75)
            al.data.size_y = max(1.2, (sy - 2 * rim) * 0.75)
            al.data.energy = min(82.0, max(28.0, sx * sy * 2.1))
            al.data.color = (1.0, 0.88, 0.72)
            link_col(al, col_main)

        elif kind == "feature_wall_panel":
            motif = ie.get("motif", "tv_stone_fluted")
            along_y = sy >= sx
            # Base stone / upholstered center panel
            add_box(f"{eid}_CenterSlab", (x0, y0, z0), (x1, y1, z1), imats["stone_acc" if motif != "headboard_upholstered" else "wall_panel"], col_main)
            # Fluted timber vertical slats on left & right wings (28% each side) + warm vertical LED grazing strips!
            span = sy if along_y else sx
            wing = span * 0.26
            n_slats = max(5, int(round(wing / 0.075)))
            for side_idx, s_start in enumerate((0.0, span - wing)):
                for si in range(n_slats):
                    off = s_start + (si + 0.5) * (wing / n_slats)
                    if along_y:
                        add_box(f"{eid}_Slat_{side_idx}_{si}", (x0 - 0.015, y0 + off - 0.018, z0), (x1 + 0.015, y0 + off + 0.018, z1), imats["wood_pri"], col_main)
                    else:
                        add_box(f"{eid}_Slat_{side_idx}_{si}", (x0 + off - 0.018, y0 - 0.015, z0), (x0 + off + 0.018, y1 + 0.015, z1), imats["wood_pri"], col_main)
            # Inner vertical LED grazing strips framing the center stone/upholstery
            for led_off in (wing + 0.02, span - wing - 0.02):
                if along_y:
                    add_box(f"{eid}_GrazingLED_{led_off:.2f}", (x0 - 0.018, y0 + led_off - 0.01, z0 + 0.15), (x1 + 0.018, y0 + led_off + 0.01, z1 - 0.12), imats["cove_warm"], col_main)
                else:
                    add_box(f"{eid}_GrazingLED_{led_off:.2f}", (x0 + led_off - 0.01, y0 - 0.018, z0 + 0.15), (x0 + led_off + 0.01, y1 + 0.018, z1 - 0.12), imats["cove_warm"], col_main)
            if motif == "altar_lotus":
                # Glowing golden lotus medallion behind ancestral altar
                rad_l = min(0.52, span * 0.20)
                _fops.primitive_cylinder_add(vertices=32, radius=rad_l, depth=0.04, location=(cx, cy, z0 + min(1.95, sz * 0.62)))
                md = bpy.context.active_object
                md.name = f"{eid}_LotusMedallion"
                md.rotation_euler = Euler((0.0, math.radians(90.0), 0.0) if along_y else (math.radians(90.0), 0.0, 0.0), "XYZ")
                md.data.materials.append(imats["lotus_gold"])
                link_col(md, col_main)

        elif kind == "window_drapery":
            along_x = sx >= sy
            span = sx if along_x else sy
            stack_w = min(0.65, span * 0.18)
            # Pelmet track + pleated linen outer stacks on both ends (leaving center clear to frame garden view!)
            add_box(f"{eid}_Track", (x0, y0, z1 - 0.05), (x1, y1, z1), imats["gypsum_white"], col_main)
            for side_i, base_off in enumerate((0.04, span - stack_w - 0.04)):
                for pl_i in range(7):
                    poff = base_off + pl_i * (stack_w / 7.0)
                    px_c = (x0 + poff) if along_x else cx
                    py_c = cy if along_x else (y0 + poff)
                    add_cyl(f"{eid}_Pleat_{side_i}_{pl_i}", 0.042, sz - 0.05, (px_c, py_c, z0 + (sz - 0.05) * 0.5), imats["curt_linen" if pl_i < 5 else "curt_sheer"], col_main, vertices=14)

        elif kind == "area_rug":
            _add_beveled_box(bpy, link_col, f"{eid}_Border", cx, cy, z0 + 0.004, sx, sy, 0.009, 0.0, imats["rug_border"], col_main, bevel_m=0.004)
            _add_beveled_box(bpy, link_col, eid, cx, cy, z0 + 0.008, max(0.2, sx - 0.14), max(0.2, sy - 0.14), 0.010, 0.0, imats["rug_woven"], col_main, bevel_m=0.005)

        elif kind == "indoor_plant":
            add_cyl(f"{eid}_Pot", 0.22, 0.46, (cx, cy, z0 + 0.23), imats["ceramic_pot"], col_main, vertices=20)
            add_cyl(f"{eid}_Stem", 0.025, 1.05, (cx, cy, z0 + 0.90), imats["wood_sec"], col_main, vertices=10)
            for lf_i, (ox, oy, oz, rr) in enumerate(((0.0, 0.0, 1.52, 0.34), (0.18, 0.12, 1.32, 0.25), (-0.16, -0.14, 1.38, 0.26), (0.12, -0.18, 1.65, 0.22))):
                _fops.primitive_ico_sphere_add(subdivisions=2, radius=rr, location=(cx + ox, cy + oy, z0 + oz))
                lf = bpy.context.active_object
                _fops.shade_smooth()
                lf.name = f"{eid}_Crown_{lf_i}"
                lf.scale = (1.0, 1.0, 0.78)
                lf.data.materials.append(base_mats["foliage_mid" if lf_i % 2 == 0 else "foliage_bright"])
                link_col(lf, col_main)

        elif kind == "framed_art":
            along_y = sy >= sx
            if along_y:
                span_a = min(sy, 1.25)
                sgn_a = 1.0 if cx < 2.0 else -1.0
                _add_beveled_box(bpy, link_col, f"{eid}_Frame", cx, cy, cz, 0.04, span_a, sz, 0.0, imats["wood_sec"], col_main, bevel_m=0.008)
                _add_beveled_box(bpy, link_col, f"{eid}_Canvas", cx + sgn_a * 0.012, cy, cz, 0.03, span_a - 0.08, sz - 0.08, 0.0, imats["art_canvas"], col_main, bevel_m=0.004)
            else:
                span_a = min(sx, 1.25)
                sgn_a = 1.0 if cy < 2.0 else -1.0
                _add_beveled_box(bpy, link_col, f"{eid}_Frame", cx, cy, cz, span_a, 0.04, sz, 0.0, imats["wood_sec"], col_main, bevel_m=0.008)
                _add_beveled_box(bpy, link_col, f"{eid}_Canvas", cx, cy + sgn_a * 0.012, cz, span_a - 0.08, 0.03, sz - 0.08, 0.0, imats["art_canvas"], col_main, bevel_m=0.004)

        elif kind == "carpet_zone":
            add_box(f"{eid}_CarpetSlab", (x0, y0, z0), (x1, y1, max(z0 + 0.008, z1)), imats["carpet_tile"], col_main)

        elif kind == "linear_office_ceiling":
            # Acoustic oak ceiling baffles + parallel suspended 4000K linear LED office light fixtures + balanced area bounce light
            baffles, housings, leds = [], [], []
            baffle_pitch = 0.45
            n_baf = max(6, min(32, int(round(sx / baffle_pitch))))
            for bi in range(n_baf):
                bx_b = x0 + (bi + 0.5) * (sx / n_baf)
                baffles.append((bx_b, cy, z1 - 0.09, 0.045, sy - 0.15, 0.14))
            led_pitch = 3.2
            n_led = max(2, min(6, int(round(sy / led_pitch))))
            for li in range(n_led):
                ly_l = y0 + (li + 0.5) * (sy / n_led)
                housings.append((cx, ly_l, z0 + 0.02, max(1.0, sx - 1.2), 0.10, 0.06))
                leds.append((cx, ly_l, z0 - 0.005, max(0.9, sx - 1.28), 0.075, 0.025))
            _add_batched_boxes_world(bpy, link_col, f"{eid}_AcousticBaffles", baffles, imats["wood_pri"], col_main)
            _add_batched_boxes_world(bpy, link_col, f"{eid}_LinearHousings", housings, imats["metal_trim"], col_main)
            _add_batched_boxes_world(bpy, link_col, f"{eid}_LinearLEDs", leds, imats["led_4000k"], col_main)
            n_area = 3 if sx >= 12.0 else (2 if sx >= 6.5 else 1)
            per_e = min(240.0, max(95.0, (sx * sy * 2.6) / n_area))
            for ai in range(n_area):
                ax_l = x0 + (ai + 0.5) * (sx / n_area)
                _fops.light_add(type="AREA", location=(ax_l, cy, z0 - 0.10))
                al = bpy.context.active_object
                al.name = f"Light_{eid}_{ai}"
                al.data.shape = "RECTANGLE"
                al.data.size = max(1.8, (sx / n_area) * 0.78)
                al.data.size_y = max(1.8, sy * 0.72)
                al.data.energy = per_e
                al.data.color = (0.98, 0.99, 1.0)
                link_col(al, col_main)

        elif kind == "glass_partition":
            along_y = sy >= sx
            span_g = sy if along_y else sx
            n_p = max(2, int(round(span_g / 1.4)))
            frames = []
            if along_y:
                frames.append((cx, cy, z0 + 0.025, 0.06, span_g, 0.05))
                frames.append((cx, cy, z1 - 0.025, 0.06, span_g, 0.05))
                for pi in range(n_p + 1):
                    py_p = y0 + pi * (span_g / n_p)
                    frames.append((cx, py_p, cz, 0.06, 0.045, sz))
                add_box(f"{eid}_GlassPane", (cx - 0.008, y0 + 0.04, z0 + 0.04), (cx + 0.008, y1 - 0.04, z1 - 0.04), base_mats["clear_glass"], col_main)
            else:
                frames.append((cx, cy, z0 + 0.025, span_g, 0.06, 0.05))
                frames.append((cx, cy, z1 - 0.025, span_g, 0.06, 0.05))
                for pi in range(n_p + 1):
                    px_p = x0 + pi * (span_g / n_p)
                    frames.append((px_p, cy, cz, 0.045, 0.06, sz))
                add_box(f"{eid}_GlassPane", (x0 + 0.04, cy - 0.008, z0 + 0.04), (x1 - 0.04, cy + 0.008, z1 - 0.04), base_mats["clear_glass"], col_main)
            _add_batched_boxes_world(bpy, link_col, f"{eid}_Mullions", frames, imats["metal_trim"], col_main)


def build_bespoke_fixture_3d(bpy, Euler, fx: dict, imats: dict, base_mats: dict, add_box, add_cyl, link_col, col_main, bevel_m: float = 0.022) -> bool:
    """Render high-craft beveled 3D PBR furniture/sanitary meshes with proper `rot_deg` orientation.
    Returns True if handled by the Bespoke Interior Studio library, False to fall back to baseline.
    """
    fid = fx["id"]
    sku = str(fx.get("sku") or "")
    px, py, pz = [v / 1000.0 for v in fx["pos_mm"]]
    rot_rad = math.radians(float(fx.get("rot_deg") or 0.0))

    def box_loc(sub: str, lx: float, ly: float, lz: float, sx: float, sy: float, sz: float, mat, bev: float = bevel_m):
        wx, wy = _local_to_world(px, py, lx, ly, rot_rad)
        return _add_beveled_box(bpy, link_col, f"{fid}_{sub}", wx, wy, pz + lz, sx, sy, sz, rot_rad, mat, col_main, bevel_m=bev)

    def cyl_loc(sub: str, lx: float, ly: float, lz: float, rad: float, h: float, mat, verts: int = 20):
        wx, wy = _local_to_world(px, py, lx, ly, rot_rad)
        return add_cyl(f"{fid}_{sub}", rad, h, (wx, wy, pz + lz), mat, col_main, vertices=verts)

    if "TV-WALL-CONSOLE" in sku:
        # Floating beveled oak media console (2.6m wide x 0.42m deep, wall at -Y in local coords) + 75" bezel-less OLED TV + decor!
        box_loc("CredenzaBody", 0.0, 0.0, 0.34, 2.60, 0.42, 0.32, imats["wood_pri"], bev=0.024)
        box_loc("CredenzaTop", 0.0, 0.0, 0.51, 2.64, 0.44, 0.03, imats["stone_acc"], bev=0.010)
        for di, dx in enumerate((-0.96, -0.32, 0.32, 0.96)):
            box_loc(f"Drawer_{di}", dx, 0.215, 0.34, 0.61, 0.02, 0.28, imats["wood_sec"], bev=0.006)
        box_loc("OLED75_Frame", 0.0, -0.14, 1.38, 1.68, 0.035, 0.96, imats["metal_trim"], bev=0.006)
        box_loc("OLED75_Panel", 0.0, -0.118, 1.38, 1.64, 0.015, 0.92, imats["oled_screen"], bev=0.003)
        cyl_loc("Vase", 0.92, 0.02, 0.65, 0.075, 0.26, imats["ceramic_pot"])
        return True

    if "SOFA-LIVING" in sku:
        # Designer L-sectional sofa facing +Y in local frame (so rot=-90 faces West TV wall, rot=+90 faces East TV wall!)
        box_loc("Plinth", 0.0, -0.15, 0.11, 2.68, 0.96, 0.08, imats["wood_pri"], bev=0.018)
        for ci, cx_s in enumerate((-0.86, 0.0, 0.86)):
            box_loc(f"Seat_{ci}", cx_s, -0.12, 0.29, 0.84, 0.86, 0.26, imats["upholstery"], bev=0.045)
            box_loc(f"Back_{ci}", cx_s, -0.48, 0.58, 0.83, 0.22, 0.44, imats["upholstery"], bev=0.040)
        # Chaise lounge extension on +X side + armrests + accent throw pillows
        box_loc("ChaisePlinth", 0.92, 0.55, 0.11, 0.88, 1.35, 0.08, imats["wood_pri"], bev=0.018)
        box_loc("ChaiseSeat", 0.92, 0.52, 0.29, 0.84, 1.28, 0.26, imats["upholstery"], bev=0.045)
        box_loc("ArmL", -1.32, -0.12, 0.40, 0.14, 0.92, 0.46, imats["upholstery"], bev=0.035)
        box_loc("ArmR", 1.36, 0.32, 0.40, 0.14, 1.65, 0.46, imats["upholstery"], bev=0.035)
        for pi, px_p in enumerate((-1.02, -0.35, 0.42, 1.05)):
            box_loc(f"Pillow_{pi}", px_p, -0.32, 0.50, 0.38, 0.14, 0.36, imats["accent_fab" if pi % 2 == 0 else "upholstery"], bev=0.045)
        # Dual organic nesting coffee tables (stone + warm oak) shifted strictly clear of chaise (`x_max <= 0.40 < 0.48`)
        cyl_loc("CoffeeStone", -0.34, 0.88, 0.34, 0.43, 0.05, imats["stone_acc"], verts=28)
        cyl_loc("CoffeeBase1", -0.34, 0.88, 0.16, 0.20, 0.32, imats["wood_sec"], verts=24)
        cyl_loc("CoffeeWood", 0.10, 1.04, 0.27, 0.30, 0.04, imats["wood_pri"], verts=28)
        cyl_loc("CoffeeBase2", 0.10, 1.04, 0.13, 0.13, 0.25, imats["metal_trim"], verts=20)
        return True

    if "ARMCHAIR-LOUNGE" in sku:
        box_loc("Seat", 0.0, 0.0, 0.34, 0.78, 0.76, 0.22, imats["upholstery"], bev=0.045)
        box_loc("Back", 0.0, -0.30, 0.62, 0.76, 0.18, 0.48, imats["upholstery"], bev=0.045)
        box_loc("ArmL", -0.36, -0.02, 0.48, 0.12, 0.72, 0.28, imats["wood_pri"], bev=0.025)
        box_loc("ArmR", 0.36, -0.02, 0.48, 0.12, 0.72, 0.28, imats["wood_pri"], bev=0.025)
        box_loc("Cushion", 0.0, -0.14, 0.50, 0.42, 0.14, 0.34, imats["accent_fab"], bev=0.040)
        for lx_l in (-0.30, 0.30):
            for ly_l in (-0.28, 0.28):
                cyl_loc(f"Leg_{lx_l}_{ly_l}", lx_l, ly_l, 0.12, 0.022, 0.24, imats["wood_sec"], verts=12)
        return True

    if "BED-DOUBLE" in sku or "BED-QUEEN" in sku or "BED-SINGLE" in sku or "BED-KING" in sku:
        # Parametric bed matching `bim_families._SKU_LOCAL_MESH_BOUNDS_MM` (headboard at -Y, foot at +Y)
        if "BED-KING" in sku:
            mw, fw, md, fd, hb_w, ns_x, ns_w, pillow_xs = 2.00, 2.14, 2.04, 2.16, 2.95, 1.36, 0.50, (-0.50, 0.50)
        elif "BED-QUEEN" in sku:
            mw, fw, md, fd, hb_w, ns_x, ns_w, pillow_xs = 1.60, 1.74, 1.98, 2.08, 2.30, 1.04, 0.38, (-0.40, 0.40)
        elif "BED-SINGLE" in sku:
            mw, fw, md, fd, hb_w, ns_x, ns_w, pillow_xs = 1.20, 1.32, 1.96, 2.06, 1.64, 0.69, 0.32, (0.0,)
        else:
            mw, fw, md, fd, hb_w, ns_x, ns_w, pillow_xs = 1.80, 1.94, 2.00, 2.12, 2.75, 1.26, 0.52, (-0.46, 0.46)
        box_loc("BaseFrame", 0.0, 0.04, 0.16, fw, fd, 0.28, imats["wood_pri"], bev=0.032)
        box_loc("Mattress", 0.0, 0.05, 0.40, mw, md, 0.26, imats["wall_panel"], bev=0.048)
        box_loc("ThrowBlanket", 0.0, md * 0.34, 0.43, mw + 0.04, 0.64, 0.24, imats["accent_fab"], bev=0.040)
        box_loc("HeadboardWood", 0.0, -0.98, 0.64, hb_w, 0.08, 1.24, imats["wood_sec"], bev=0.020)
        box_loc("HeadboardPad", 0.0, -0.92, 0.72, mw + 0.12, 0.09, 0.82, imats["upholstery"], bev=0.035)
        for pi, px_p in enumerate(pillow_xs):
            box_loc(f"SleepPillow_{pi}", px_p, -0.68, 0.59, min(0.68, mw * 0.46), 0.36, 0.16, imats["curt_linen"], bev=0.045)
            box_loc(f"AccentPillow_{pi}", px_p, -0.48, 0.60, min(0.50, mw * 0.36), 0.22, 0.18, imats["accent_fab"], bev=0.045)
        # Twin floating nightstands + glowing warm pendant reading lamps!
        ns_xs = (ns_x,) if "BED-SINGLE" in sku else (-ns_x, ns_x)
        for ni, nx_n in enumerate(ns_xs):
            box_loc(f"Nightstand_{ni}", nx_n, -0.74, 0.38, ns_w, 0.42, 0.20, imats["wood_pri"], bev=0.018)
            cyl_loc(f"PendCord_{ni}", nx_n, -0.74, 1.75, 0.005, 1.50, imats["metal_trim"], verts=8)
            cyl_loc(f"PendShade_{ni}", nx_n, -0.74, 0.96, 0.095, 0.16, imats["cove_warm"], verts=20)
            wx_l, wy_l = _local_to_world(px, py, nx_n, -0.74, rot_rad)
            _fops.light_add(type="POINT", location=(wx_l, wy_l, pz + 0.88))
            pl = bpy.context.active_object
            pl.data.energy = 32.0
            pl.data.shadow_soft_size = 0.14
            pl.data.color = (1.0, 0.80, 0.52)
            link_col(pl, col_main)
        return True

    if "WARDROBE" in sku:
        # Full-height glass & oak wardrobe matching `bim_families._SKU_LOCAL_MESH_BOUNDS_MM` (back against -Y)
        is_1600 = "1600" in sku
        w_cab = 1.60 if is_1600 else 2.40
        n_bays = 3 if is_1600 else 4
        bay_w = w_cab / n_bays
        box_loc("Carcass", 0.0, 0.0, 1.375, w_cab, 0.58, 2.75, imats["wood_pri"], bev=0.012)
        for bi in range(n_bays):
            bx_w = -w_cab * 0.5 + (bi + 0.5) * bay_w
            box_loc(f"GlassDoor_{bi}", bx_w, 0.295, 1.375, bay_w - 0.03, 0.024, 2.66, imats["tinted_glass"], bev=0.004)
            box_loc(f"Handle_{bi}", bx_w + (bay_w * 0.36 if bi % 2 == 0 else -bay_w * 0.36), 0.315, 1.25, 0.018, 0.022, 0.95, imats["metal_trim"], bev=0.003)
            box_loc(f"ShelfLED_{bi}", bx_w, 0.18, 2.55, bay_w - 0.10, 0.02, 0.02, imats["cove_warm"], bev=0.002)
        return True

    if "KIT-HOME-CABINET" in sku:
        # Full culinary wall kitchen (back at -Y in local coords): lower cabinets + stone counter + sink + cooktop + upper cabinets + under-cabinet LED!
        box_loc("BaseCabs", 0.0, 0.0, 0.43, 2.80, 0.62, 0.86, imats["wood_pri"], bev=0.014)
        box_loc("QuartzTop", 0.0, 0.01, 0.88, 2.84, 0.65, 0.04, imats["stone_acc"], bev=0.010)
        box_loc("Cooktop", -0.58, 0.02, 0.905, 0.72, 0.46, 0.015, imats["induction_glass"], bev=0.004)
        box_loc("SinkBasin", 0.62, 0.02, 0.885, 0.68, 0.44, 0.03, base_mats["stainless"], bev=0.006)
        cyl_loc("FaucetStem", 0.62, -0.20, 1.05, 0.016, 0.32, imats["metal_trim"], verts=14)
        box_loc("UpperCabs", 0.0, -0.12, 1.92, 2.80, 0.38, 0.84, imats["wood_sec"], bev=0.014)
        box_loc("UnderCabLED", 0.0, -0.05, 1.49, 2.65, 0.03, 0.02, imats["cove_warm"], bev=0.002)
        return True

    if "KIT-ISLAND-WATERFALL" in sku:
        # Waterfall stone island + 3 sculpted barstools on +Y side
        box_loc("IslandCore", 0.0, -0.04, 0.43, 2.12, 0.82, 0.86, imats["wood_pri"], bev=0.015)
        box_loc("StoneTop", 0.0, 0.0, 0.88, 2.24, 0.92, 0.05, imats["stone_acc"], bev=0.016)
        box_loc("WaterfallL", -1.095, 0.0, 0.44, 0.05, 0.92, 0.88, imats["stone_acc"], bev=0.012)
        box_loc("WaterfallR", 1.095, 0.0, 0.44, 0.05, 0.92, 0.88, imats["stone_acc"], bev=0.012)
        for si, sx_b in enumerate((-0.68, 0.0, 0.68)):
            box_loc(f"StoolSeat_{si}", sx_b, 0.64, 0.64, 0.40, 0.38, 0.08, imats["upholstery"], bev=0.025)
            box_loc(f"StoolBack_{si}", sx_b, 0.80, 0.78, 0.38, 0.07, 0.22, imats["wood_sec"], bev=0.018)
            for lx_s in (-0.15, 0.15):
                for ly_s in (0.49, 0.78):
                    cyl_loc(f"StoolLeg_{si}_{lx_s}_{ly_s}", sx_b + lx_s, ly_s, 0.31, 0.016, 0.62, imats["wood_sec"], verts=10)
        return True

    if "DINING-TABLE-4SEAT" in sku or "DINING-TABLE-6SEAT" in sku:
        is_6 = "6SEAT" in sku
        tw = 1.65 if is_6 else 1.24
        td = 0.86 if is_6 else 0.78
        box_loc("TableTop", 0.0, 0.0, 0.74, tw, td, 0.045, imats["wood_pri"], bev=0.018)
        for lx_t in (-tw * 0.39, tw * 0.39):
            for ly_t in (-td * 0.34, td * 0.34):
                box_loc(f"Leg_{lx_t:.2f}_{ly_t:.2f}", lx_t, ly_t, 0.36, 0.055, 0.055, 0.72, imats["wood_sec"], bev=0.008)
        xs_c = (-0.54, 0.0, 0.54) if is_6 else (-0.34, 0.34)
        for ci, cx_c in enumerate(() if fx.get("_design_chairs") else xs_c):
            for side_s, sy_c in (("F", -(td * 0.5 + 0.16)), ("B", td * 0.5 + 0.16)):
                box_loc(f"ChSeat_{side_s}_{ci}", cx_c, sy_c, 0.45, 0.42, 0.40, 0.065, imats["upholstery"], bev=0.020)
                back_y = sy_c - 0.17 if side_s == "F" else sy_c + 0.17
                box_loc(f"ChBack_{side_s}_{ci}", cx_c, back_y, 0.68, 0.42, 0.055, 0.36, imats["wood_pri"], bev=0.016)
                for lx_c in (-0.16, 0.16):
                    cyl_loc(f"ChLeg_{side_s}_{ci}_{lx_c}", cx_c + lx_c, sy_c, 0.22, 0.015, 0.44, imats["wood_sec"], verts=10)
        return True

    if "DINING-TABLE-8SEAT" in sku:
        box_loc("TableTop", 0.0, 0.0, 0.74, 2.20, 0.96, 0.05, imats["wood_pri"], bev=0.022)
        for lx_t in (-0.86, 0.86):
            box_loc(f"Trestle_{lx_t}", lx_t, 0.0, 0.36, 0.10, 0.64, 0.72, imats["wood_sec"], bev=0.018)
        for ci, cx_c in enumerate(() if fx.get("_design_chairs") else (-0.78, -0.26, 0.26, 0.78)):  # design chairs drawn by caller
            for side_s, sy_c in (("F", -0.60), ("B", 0.60)):
                box_loc(f"ChSeat_{side_s}_{ci}", cx_c, sy_c, 0.45, 0.44, 0.44, 0.07, imats["upholstery"], bev=0.022)
                back_y = sy_c - 0.19 if side_s == "F" else sy_c + 0.19
                box_loc(f"ChBack_{side_s}_{ci}", cx_c, back_y, 0.68, 0.44, 0.06, 0.38, imats["wood_pri"], bev=0.018)
                for lx_c in (-0.17, 0.17):
                    cyl_loc(f"ChLeg_{side_s}_{ci}_{lx_c}", cx_c + lx_c, sy_c, 0.22, 0.016, 0.44, imats["wood_sec"], verts=10)
        # Linear suspended designer chandelier above the 8-seat dining table!
        box_loc("LinearLampBar", 0.0, 0.0, 2.05, 1.55, 0.06, 0.05, imats["metal_trim"], bev=0.008)
        box_loc("LinearLampGlow", 0.0, 0.0, 2.01, 1.50, 0.045, 0.03, imats["cove_warm"], bev=0.006)
        cyl_loc("WireL", -0.62, 0.0, 2.65, 0.004, 1.20, imats["metal_trim"], verts=8)
        cyl_loc("WireR", 0.62, 0.0, 2.65, 0.004, 1.20, imats["metal_trim"], verts=8)
        return True

    if "ALTAR-HERITAGE" in sku:
        # Vietnamese Contemporary Ancestral Altar (`Án gian thờ`) + lower offering cabinet + incense burner & twin lotus vases
        box_loc("AltarTop", 0.0, 0.0, 1.25, 1.76, 0.81, 0.06, imats["wood_sec"], bev=0.015)
        box_loc("WingL", -0.91, 0.0, 1.29, 0.08, 0.83, 0.08, imats["wood_sec"], bev=0.012)
        box_loc("WingR", 0.91, 0.0, 1.29, 0.08, 0.83, 0.08, imats["wood_sec"], bev=0.012)
        box_loc("ApronCarved", 0.0, 0.35, 1.10, 1.62, 0.05, 0.22, imats["wood_pri"], bev=0.010)
        for lx_a in (-0.80, 0.80):
            for ly_a in (-0.34, 0.34):
                box_loc(f"Leg_{lx_a}_{ly_a}", lx_a, ly_a, 0.62, 0.09, 0.09, 1.24, imats["wood_sec"], bev=0.012)
        box_loc("OfferingCab", 0.0, 0.02, 0.42, 1.08, 0.62, 0.80, imats["wood_pri"], bev=0.015)
        cyl_loc("IncenseBurner", 0.0, 0.05, 1.36, 0.11, 0.16, imats["ceramic_pot"], verts=20)
        cyl_loc("VaseL", -0.58, -0.10, 1.44, 0.09, 0.32, imats["ceramic_pot"], verts=20)
        cyl_loc("VaseR", 0.58, -0.10, 1.44, 0.09, 0.32, imats["ceramic_pot"], verts=20)
        return True

    if "TEA-LOWTABLE" in sku:
        box_loc("TeaSlab", 0.0, 0.0, 0.36, 1.56, 0.82, 0.06, imats["wood_pri"], bev=0.022)
        box_loc("LegL", -0.54, 0.0, 0.17, 0.10, 0.62, 0.34, imats["wood_sec"], bev=0.014)
        box_loc("LegR", 0.54, 0.0, 0.17, 0.10, 0.62, 0.34, imats["wood_sec"], bev=0.014)
        cyl_loc("Teapot", 0.0, 0.0, 0.44, 0.07, 0.11, imats["ceramic_pot"], verts=18)
        for ci, (cx_t, cy_t) in enumerate(((-0.48, -0.62), (0.48, -0.62), (-0.48, 0.62), (0.48, 0.62))):
            cyl_loc(f"TatamiCushion_{ci}", cx_t, cy_t, 0.055, 0.24, 0.09, imats["accent_fab" if ci % 2 == 0 else "upholstery"], verts=24)
        return True

    if "SAN-TOILET" in sku:
        # Match cad_symbols_2d.py: rot=0 -> cistern tank at +Y (back wall), bowl facing -Y
        cyl_loc("Bowl", 0.0, -0.10, 0.21, 0.19, 0.42, base_mats["ceramic_white"], verts=22)
        box_loc("Tank", 0.0, 0.22, 0.42, 0.38, 0.18, 0.72, base_mats["ceramic_white"], bev=0.025)
        return True

    if "SAN-BASIN-CABINET" in sku:
        box_loc("VanityCab", 0.0, 0.0, 0.52, 0.72, 0.48, 0.48, imats["wood_pri"], bev=0.015)
        box_loc("StoneTop", 0.0, 0.0, 0.78, 0.75, 0.50, 0.035, imats["stone_acc"], bev=0.008)
        cyl_loc("VesselBasin", 0.0, -0.02, 0.86, 0.19, 0.13, base_mats["ceramic_white"], verts=24)
        # Round Ø700mm backlit LED anti-fog mirror on back (+Y) wall side when rot=0!
        wx_m, wy_m = _local_to_world(px, py, 0.0, 0.23, rot_rad)
        _fops.primitive_cylinder_add(vertices=32, radius=0.36, depth=0.02, location=(wx_m, wy_m, pz + 1.42))
        halo = bpy.context.active_object
        halo.name = f"{fid}_MirrorHaloLED"
        halo.rotation_euler = Euler((math.radians(90.0), 0.0, rot_rad), "XYZ")
        halo.data.materials.append(imats["cove_warm"])
        link_col(halo, col_main)
        wx_m2, wy_m2 = _local_to_world(px, py, 0.0, 0.215, rot_rad)
        _fops.primitive_cylinder_add(vertices=32, radius=0.33, depth=0.02, location=(wx_m2, wy_m2, pz + 1.42))
        mir = bpy.context.active_object
        mir.name = f"{fid}_MirrorGlass"
        mir.rotation_euler = Euler((math.radians(90.0), 0.0, rot_rad), "XYZ")
        mir.data.materials.append(imats["mirror_chrome"])
        link_col(mir, col_main)
        return True

    if "SHOWER" in sku:
        try:
            from .enclosure_solver import solve_shower_enclosure
        except ImportError:
            from enclosure_solver import solve_shower_enclosure

        sol = solve_shower_enclosure(fx, fx.get("_spec_ctx") or {})
        mat_by_role = {
            "curb": imats["stone_acc"],
            "glass_fixed": base_mats["clear_glass"],
            "glass_door": base_mats["clear_glass"],
            "frame_bar": imats["metal_trim"],
        }
        for grp_name, bev_d in (
            ("curbs", 0.006),
            ("glass_panels", 0.002),
            ("frame_bars", 0.003),
            ("hardware", 0.003),
            ("plumbing", 0.004),
        ):
            for part in sol.get(grp_name) or []:
                m_use = mat_by_role.get(part["role"], imats["metal_trim"])
                if part["kind"] == "box":
                    x0_b, x1_b = part["x0"] / 1000.0, part["x1"] / 1000.0
                    y0_b, y1_b = part["y0"] / 1000.0, part["y1"] / 1000.0
                    z0_b, z1_b = part["z0"] / 1000.0, part["z1"] / 1000.0
                    dx_b, dy_b, dz_b = max(0.004, x1_b - x0_b), max(0.004, y1_b - y0_b), max(0.004, z1_b - z0_b)
                    _add_beveled_box(
                        bpy,
                        link_col,
                        f"{fid}_{part['name']}",
                        0.5 * (x0_b + x1_b),
                        0.5 * (y0_b + y1_b),
                        pz + 0.5 * (z0_b + z1_b),
                        dx_b,
                        dy_b,
                        dz_b,
                        0.0,
                        m_use,
                        col_main,
                        bevel_m=min(bev_d, min(dx_b, dy_b, dz_b) * 0.28),
                    )
                else:
                    cx_c, cy_c = part["cx"] / 1000.0, part["cy"] / 1000.0
                    z0_c, z1_c = part["z0"] / 1000.0, part["z1"] / 1000.0
                    h_c = max(0.006, z1_c - z0_c)
                    r_c = max(0.005, part["r"] / 1000.0)
                    add_cyl(
                        f"{fid}_{part['name']}",
                        r_c,
                        h_c,
                        (cx_c, cy_c, pz + 0.5 * (z0_c + z1_c)),
                        m_use,
                        col_main,
                        vertices=24 if part["role"] == "head" else 12,
                    )
        return True

    if "LIFT-HOME-GLASS" in sku:
        # 360° Shaftless Panoramic Glass Home Elevator (`1.60m x 1.60m`):
        # On F1 (`include_boq == True`), build full-height 2-storey champagne-bronze corner posts + 4-sided panoramic glass shaft + cabin!
        is_base = bool(fx.get("include_boq", True))
        tower_h = 6.75 if is_base else 2.45
        if is_base:
            for cx_p in (-0.77, 0.77):
                for cy_p in (-0.77, 0.77):
                    box_loc(f"Post_{cx_p}_{cy_p}", cx_p, cy_p, tower_h * 0.5, 0.075, 0.075, tower_h, imats["metal_trim"], bev=0.008)
            # Panoramic glass shaft walls (Back -Y, Left -X, Right +X, plus automatic sliding glass portal on +Y!)
            box_loc("ShaftGlassBack", 0.0, -0.77, tower_h * 0.5, 1.48, 0.016, tower_h, base_mats["clear_glass"], bev=0.002)
            box_loc("ShaftGlassL", -0.77, 0.0, tower_h * 0.5, 0.016, 1.48, tower_h, base_mats["clear_glass"], bev=0.002)
            box_loc("ShaftGlassR", 0.77, 0.0, tower_h * 0.5, 0.016, 1.48, tower_h, base_mats["clear_glass"], bev=0.002)
            # Cabin parked smoothly at F1 level with warm backlit ceiling, stone floor & senior handrail!
            box_loc("CabinFloor", 0.0, 0.0, 0.035, 1.44, 1.44, 0.06, imats["stone_acc"], bev=0.008)
            box_loc("CabinRoof", 0.0, 0.0, 2.28, 1.46, 1.46, 0.07, imats["metal_trim"], bev=0.010)
            box_loc("CabinCeilingLED", 0.0, 0.0, 2.235, 1.16, 1.16, 0.02, imats["cove_warm"], bev=0.004)
            box_loc("SeniorHandrailBack", 0.0, -0.68, 0.90, 1.20, 0.04, 0.04, imats["wood_pri"], bev=0.012)
            box_loc("ControlColumn", 0.54, -0.66, 1.05, 0.14, 0.05, 0.72, imats["metal_trim"], bev=0.006)
        # Landing portal frame & twin automatic glass doors at every stop (`F1` & `F2`)!
        box_loc("PortalHeader", 0.0, 0.77, 2.24, 1.56, 0.08, 0.10, imats["metal_trim"], bev=0.008)
        for dl_i, dx_d in enumerate((-0.26, 0.26)):
            box_loc(f"AutoDoorGlass_{dl_i}", dx_d, 0.77, 1.09, 0.48, 0.018, 2.16, base_mats["clear_glass"], bev=0.002)
        return True

    if "ATRIUM-CHANDELIER" in sku:
        # 5-tier cascading double-height stairwell chandelier suspended from upper ceiling (`pz`)
        cyl_loc("CanopyPlate", 0.0, 0.0, -0.03, 0.34, 0.05, imats["metal_trim"], verts=28)
        drops = (
            (0.0, 0.0, -0.75, 0.13),
            (0.20, 0.14, -1.25, 0.105),
            (-0.18, 0.16, -1.70, 0.115),
            (0.15, -0.19, -2.18, 0.10),
            (-0.14, -0.15, -2.65, 0.125),
        )
        for gi, (gx, gy, gz, grad) in enumerate(drops):
            wire_len = abs(gz)
            cyl_loc(f"Wire_{gi}", gx, gy, gz * 0.5, 0.004, wire_len, imats["metal_trim"], verts=8)
            wx_g, wy_g = _local_to_world(px, py, gx, gy, rot_rad)
            _fops.primitive_ico_sphere_add(subdivisions=3, radius=grad, location=(wx_g, wy_g, pz + gz))
            gl = bpy.context.active_object
            _fops.shade_smooth()
            gl.name = f"{fid}_GlassGlobe_{gi}"
            gl.data.materials.append(imats["cove_warm"])
            link_col(gl, col_main)
        _fops.light_add(type="POINT", location=(px, py, pz - 1.75))
        pl_c = bpy.context.active_object
        pl_c.name = f"Light_{fid}"
        pl_c.data.energy = 68.0
        pl_c.data.shadow_soft_size = 0.35
        pl_c.data.color = (1.0, 0.86, 0.68)
        link_col(pl_c, col_main)
        return True

    if "OFFICE-DESK" in sku:
        # 4-person Grade-A workstation bench: batched wood tops, acoustic felt screen, dual monitors & 4 ergonomic swivel chairs
        _add_batched_boxes_local(
            bpy, link_col, f"{fid}_DeskTop", px, py, pz, rot_rad,
            [(0.0, -0.34, 0.73, 2.38, 0.62, 0.035), (0.0, 0.34, 0.73, 2.38, 0.62, 0.035)],
            imats["wood_pri"], col_main,
        )
        _add_batched_boxes_local(
            bpy, link_col, f"{fid}_Divider", px, py, pz, rot_rad,
            [(0.0, 0.0, 0.90, 2.32, 0.035, 0.34)],
            imats["accent_fab"], col_main,
        )
        steel = [(-1.14, 0.0, 0.36, 0.05, 1.20, 0.71), (1.14, 0.0, 0.36, 0.05, 1.20, 0.71), (0.0, 0.0, 0.36, 0.05, 1.15, 0.71)]
        mon_frames, mon_screens, chair_seats, chair_frames = [], [], [], []
        for wx_s in (-0.58, 0.58):
            for sgn_y in (-1.0, 1.0):
                # Dual monitor stand + 2 screens facing seat
                steel.append((wx_s, sgn_y * 0.14, 0.85, 0.04, 0.04, 0.22))
                for dx_m in (-0.25, 0.25):
                    mon_frames.append((wx_s + dx_m, sgn_y * 0.17, 0.99, 0.46, 0.025, 0.28))
                    mon_screens.append((wx_s + dx_m, sgn_y * 0.185, 0.99, 0.43, 0.010, 0.25))
                # Keyboard pad + ergonomic chair tucked cleanly on outer side (`y = +/- 0.86`)
                steel.append((wx_s, sgn_y * 0.44, 0.755, 0.38, 0.14, 0.015))
                cy_c = sgn_y * 0.86
                chair_seats.append((wx_s, cy_c, 0.46, 0.46, 0.44, 0.07))
                chair_seats.append((wx_s, cy_c + sgn_y * 0.20, 0.76, 0.44, 0.06, 0.50))
                chair_frames.append((wx_s, cy_c, 0.24, 0.05, 0.05, 0.40))
                chair_frames.append((wx_s, cy_c, 0.03, 0.48, 0.05, 0.04))
                chair_frames.append((wx_s, cy_c, 0.03, 0.05, 0.48, 0.04))
                chair_frames.append((wx_s - 0.24, cy_c, 0.56, 0.04, 0.34, 0.18))
                chair_frames.append((wx_s + 0.24, cy_c, 0.56, 0.04, 0.34, 0.18))
        _add_batched_boxes_local(bpy, link_col, f"{fid}_Frames", px, py, pz, rot_rad, steel + chair_frames, imats["metal_trim"], col_main)
        _add_batched_boxes_local(bpy, link_col, f"{fid}_Chairs", px, py, pz, rot_rad, chair_seats, imats["chair_mesh"], col_main)
        _add_batched_boxes_local(bpy, link_col, f"{fid}_MonBezels", px, py, pz, rot_rad, mon_frames, imats["metal_trim"], col_main)
        _add_batched_boxes_local(bpy, link_col, f"{fid}_Displays", px, py, pz, rot_rad, mon_screens, imats["monitor_glow"], col_main)
        return True

    if "OFFICE-MEETING" in sku:
        box_loc("BoardTableTop", 0.0, 0.0, 0.74, 2.80, 1.22, 0.05, imats["wood_sec"], bev=0.020)
        box_loc("PowerBox", 0.0, 0.0, 0.768, 0.56, 0.18, 0.015, imats["metal_trim"], bev=0.003)
        legs = [(-0.92, 0.0, 0.36, 0.12, 0.72, 0.72), (0.92, 0.0, 0.36, 0.12, 0.72, 0.72)]
        seats, cframes = [], []
        for mx_c in (-0.98, -0.33, 0.33, 0.98):
            for sgn_y in (-1.0, 1.0):
                cy_m = sgn_y * 0.84
                seats.append((mx_c, cy_m, 0.46, 0.46, 0.44, 0.07))
                seats.append((mx_c, cy_m + sgn_y * 0.20, 0.78, 0.44, 0.06, 0.54))
                cframes.append((mx_c, cy_m, 0.24, 0.05, 0.05, 0.40))
                cframes.append((mx_c, cy_m, 0.03, 0.46, 0.46, 0.04))
        _add_batched_boxes_local(bpy, link_col, f"{fid}_MetalParts", px, py, pz, rot_rad, legs + cframes, imats["metal_trim"], col_main)
        _add_batched_boxes_local(bpy, link_col, f"{fid}_ConfChairs", px, py, pz, rot_rad, seats, imats["chair_mesh"], col_main)
        box_loc("BoardLampHousing", 0.0, 0.0, 2.35, 2.20, 0.08, 0.05, imats["metal_trim"], bev=0.006)
        box_loc("BoardLampLED", 0.0, 0.0, 2.32, 2.12, 0.06, 0.025, imats["led_4000k"], bev=0.004)
        return True

    if "LOBBY-RECEPTION" in sku:
        box_loc("MainMarbleDesk", 0.0, 0.0, 0.52, 3.20, 0.82, 1.04, imats["stone_acc"], bev=0.018)
        box_loc("LowerKickLED", 0.0, -0.40, 0.06, 3.08, 0.03, 0.04, imats["cove_warm"], bev=0.004)
        box_loc("WoodAccentBand", 0.0, -0.41, 0.58, 2.40, 0.035, 0.62, imats["wood_pri"], bev=0.008)
        box_loc("TransactionCounter", 0.0, -0.18, 1.08, 2.60, 0.34, 0.05, imats["stone_acc"], bev=0.010)
        _add_batched_boxes_local(
            bpy, link_col, f"{fid}_ConciergeDisplays", px, py, pz, rot_rad,
            [(-0.75, 0.05, 1.04, 0.52, 0.03, 0.32), (0.75, 0.05, 1.04, 0.52, 0.03, 0.32)],
            imats["monitor_glow"], col_main,
        )
        return True

    if "LOBBY-LOUNGE" in sku:
        for side_t, sy_t in (("S", -0.78), ("N", 0.78)):
            box_loc(f"SofaPlinth_{side_t}", 0.0, sy_t, 0.09, 2.25, 0.82, 0.08, imats["wood_sec"], bev=0.014)
            box_loc(f"SofaSeat_{side_t}", 0.0, sy_t, 0.26, 2.18, 0.78, 0.24, imats["upholstery"], bev=0.035)
            back_off = sy_t - 0.31 if sy_t < 0 else sy_t + 0.31
            box_loc(f"SofaBack_{side_t}", 0.0, back_off, 0.54, 2.18, 0.18, 0.42, imats["upholstery"], bev=0.030)
        box_loc("LobbyCoffeeTop", 0.0, 0.0, 0.34, 1.45, 0.72, 0.045, imats["stone_acc"], bev=0.012)
        box_loc("LobbyCoffeeBase", 0.0, 0.0, 0.16, 0.90, 0.48, 0.32, imats["metal_trim"], bev=0.010)
        return True

    return False


def build_architectural_stair_3d(bpy, spec: dict, st_it: dict, z_base_mm: float, total_rise_mm: float, imats: dict, base_mats: dict, link_col, col_main):
    """Build a true monolithic sloped-waist-slab & solid-oak U-turn staircase with:
    - Sloped RC structural waist slabs (`_Waist_1`, `_Waist_2`) + cantilevered mid-landing slab (`_LandingSlab`, `_LandingDeck`)
    - Beveled solid oak treads overhanging 22mm + cream risers + warm 2700K under-nosing LED safety strips
    - Parallelogram sloped tempered-glass balustrades + continuous sloped rounded oak handrails & brass stanchions!
    """
    import bmesh
    from mathutils import Vector
    try:
        from .stair_studio import decompose_stair_3d
    except ImportError:
        from stair_studio import decompose_stair_3d

    sid_id = st_it["id"]
    W_b_mm = float((spec.get("site") or {}).get("width_mm") or 16000.0)
    dec = decompose_stair_3d(st_it, z_base_mm, total_rise_mm, W_building_mm=W_b_mm)
    hr_m = dec["hr_m"]
    tread_th = 0.038

    def _add_quad_prism(name: str, pts8: list[tuple[float, float, float]], mat_obj):
        bm = bmesh.new()
        vs = [bm.verts.new(p) for p in pts8]
        for f_idx in ((0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)):
            bm.faces.new([vs[k] for k in f_idx])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        ob = bpy.data.objects.new(name, me)
        ob.data.materials.append(mat_obj)
        link_col(ob, col_main)
        return ob

    # 1. Cantilevered Mid-Landing Slab + Beveled Solid-Oak Landing Deck
    lx0, ly0, lz0, lx1, ly1, lz1 = dec["landing_box"]
    _add_beveled_box(
        bpy, link_col, f"{sid_id}_LandingSlab",
        0.5 * (lx0 + lx1), 0.5 * (ly0 + ly1), 0.5 * (lz0 + lz1 - tread_th),
        lx1 - lx0, ly1 - ly0, max(0.12, (lz1 - lz0) - tread_th),
        0.0, base_mats["stucco_cream"], col_main, bevel_m=0.010,
    )
    _add_beveled_box(
        bpy, link_col, f"{sid_id}_LandingOakDeck",
        0.5 * (lx0 + lx1), 0.5 * (ly0 + ly1), lz1 - tread_th * 0.5,
        lx1 - lx0 + 0.016, ly1 - ly0, tread_th,
        0.0, imats["wood_pri"], col_main, bevel_m=0.012,
    )

    # 1b. Landing extension on the flight-2 band (unequal flights / flight 2 shorter than flight 1)
    if dec.get("landing_ext_box"):
        ex0, ey0, ez0, ex1, ey1, ez1 = dec["landing_ext_box"]
        _add_beveled_box(
            bpy, link_col, f"{sid_id}_LandingExtSlab",
            0.5 * (ex0 + ex1), 0.5 * (ey0 + ey1), 0.5 * (ez0 + ez1 - tread_th),
            ex1 - ex0, ey1 - ey0, max(0.12, (ez1 - ez0) - tread_th),
            0.0, base_mats["stucco_cream"], col_main, bevel_m=0.010,
        )
        _add_beveled_box(
            bpy, link_col, f"{sid_id}_LandingExtOakDeck",
            0.5 * (ex0 + ex1), 0.5 * (ey0 + ey1), ez1 - tread_th * 0.5,
            ex1 - ex0, ey1 - ey0, tread_th,
            0.0, imats["wood_pri"], col_main, bevel_m=0.012,
        )

    # 2. Monolithic Sloped Structural Waist Slabs (`Waist_1` & `Waist_2`)
    waist_drop = 0.165
    waist_bm = bmesh.new()
    for wi, (p_a, p_b, fw_m) in enumerate((dec["waist1"], dec["waist2"]), start=1):
        ax, ay, az = p_a
        bx, by, bz = p_b
        az_top = max(z_base_mm / 1000.0 + 0.01, az - hr_m * 0.85)
        bz_top = bz - hr_m * 0.55
        if dec["layout"] == "u_turn_x":
            hw = fw_m * 0.5
            pts = [
                (ax, ay - hw, max(z_base_mm / 1000.0, az_top - waist_drop)),
                (bx, by - hw, bz_top - waist_drop),
                (bx, by + hw, bz_top - waist_drop),
                (ax, ay + hw, max(z_base_mm / 1000.0, az_top - waist_drop)),
                (ax, ay - hw, az_top),
                (bx, by - hw, bz_top),
                (bx, by + hw, bz_top),
                (ax, ay + hw, az_top),
            ]
        else:
            hw = fw_m * 0.5
            pts = [
                (ax - hw, ay, max(z_base_mm / 1000.0, az_top - waist_drop)),
                (bx - hw, by, bz_top - waist_drop),
                (bx + hw, by, bz_top - waist_drop),
                (ax + hw, ay, max(z_base_mm / 1000.0, az_top - waist_drop)),
                (ax - hw, ay, az_top),
                (bx - hw, by, bz_top),
                (bx + hw, by, bz_top),
                (ax + hw, ay, az_top),
            ]
        vs = [waist_bm.verts.new(p) for p in pts]
        for f_idx in ((0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)):
            waist_bm.faces.new([vs[k] for k in f_idx])
    bmesh.ops.recalc_face_normals(waist_bm, faces=waist_bm.faces)
    me_w = bpy.data.meshes.new(f"{sid_id}_WaistSlabs")
    waist_bm.to_mesh(me_w)
    waist_bm.free()
    ob_w = bpy.data.objects.new(f"{sid_id}_WaistSlabs", me_w)
    ob_w.data.materials.append(base_mats["stucco_cream"])
    link_col(ob_w, col_main)

    # 3. Solid Beveled Honey-Oak Treads, Smooth Wedge Risers & Under-Nosing 2700K LED Strips (batched per stair!)
    riser_bm = bmesh.new()
    tread_boxes, led_boxes = [], []
    for fl_idx, steps in ((1, dec["f1_steps"]), (2, dec["f2_steps"])):
        for si, (x0, y0, x1, y1, zt) in enumerate(steps):
            cx_s, cy_s = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
            sx_s, sy_s = abs(x1 - x0), abs(y1 - y0)
            # riser wedges stop 3 mm short of the flight sides: their side faces used to be coplanar with the waist
            # slab sides and z-fought (striped "hatch" on every step end in the 3D viewer)
            if dec["layout"] == "u_turn_x":
                y0, y1 = y0 + 0.003, y1 - 0.003
            else:
                x0, x1 = x0 + 0.003, x1 - 0.003
            z_bot_step = zt - hr_m
            z_top_riser = zt - tread_th
            if dec["layout"] == "u_turn_x":
                asc_pos_x = (fl_idx == 1 and dec["east_anchored"]) or (fl_idx == 2 and not dec["east_anchored"])
                z_back = min(z_top_riser - 0.01, z_bot_step + hr_m * 0.82)
                z_front = z_bot_step
                za_x0 = z_front if asc_pos_x else z_back
                za_x1 = z_back if asc_pos_x else z_front
                pts_r = [
                    (x0, y0, za_x0), (x1, y0, za_x1), (x1, y1, za_x1), (x0, y1, za_x0),
                    (x0, y0, z_top_riser), (x1, y0, z_top_riser), (x1, y1, z_top_riser), (x0, y1, z_top_riser),
                ]
            else:
                asc_pos_y = (fl_idx == 1)
                z_back = min(z_top_riser - 0.01, z_bot_step + hr_m * 0.82)
                za_y0 = z_bot_step if asc_pos_y else z_back
                za_y1 = z_back if asc_pos_y else z_bot_step
                pts_r = [
                    (x0, y0, za_y0), (x1, y0, za_y0), (x1, y1, za_y1), (x0, y1, za_y1),
                    (x0, y0, z_top_riser), (x1, y0, z_top_riser), (x1, y1, z_top_riser), (x0, y1, z_top_riser),
                ]
            vs_r = [riser_bm.verts.new(p) for p in pts_r]
            for f_idx in ((0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)):
                riser_bm.faces.new([vs_r[k] for k in f_idx])

            tread_boxes.append((
                cx_s, cy_s, zt - tread_th * 0.5,
                sx_s + (0.024 if dec["layout"] == "u_turn_x" else 0.0),
                sy_s + (0.024 if dec["layout"] == "u_turn_y" else 0.0),
                tread_th,
            ))
            if si % 2 == 0:
                if dec["layout"] == "u_turn_x":
                    nosing_x = (x0 + 0.012) if ((fl_idx == 1 and dec["east_anchored"]) or (fl_idx == 2 and not dec["east_anchored"])) else (x1 - 0.012)
                    led_boxes.append((nosing_x, cy_s, zt - tread_th - 0.008, 0.014, sy_s * 0.84, 0.012))
                else:
                    nosing_y = (y0 + 0.012) if fl_idx == 1 else (y1 - 0.012)
                    led_boxes.append((cx_s, nosing_y, zt - tread_th - 0.008, sx_s * 0.84, 0.014, 0.012))

    bmesh.ops.recalc_face_normals(riser_bm, faces=riser_bm.faces)
    me_r = bpy.data.meshes.new(f"{sid_id}_Risers")
    riser_bm.to_mesh(me_r)
    riser_bm.free()
    ob_r = bpy.data.objects.new(f"{sid_id}_Risers", me_r)
    ob_r.data.materials.append(base_mats["stucco_cream"])
    link_col(ob_r, col_main)
    _add_batched_boxes_world(bpy, link_col, f"{sid_id}_Treads", tread_boxes, imats["wood_pri"], col_main)
    _add_batched_boxes_world(bpy, link_col, f"{sid_id}_LEDs", led_boxes, imats["cove_warm"], col_main)

    # 4. Parallelogram Sloped Tempered-Glass Balustrades & Continuous Rounded Oak Handrails (batched per stair!)
    rail_h = 0.92
    glass_t = 0.009
    glass_bm = bmesh.new()
    rail_bm = bmesh.new()
    for ri, (p1, p2) in enumerate(dec["rails"]):
        x1, y1, z1 = p1
        x2, y2, z2 = p2
        dx, dy = x2 - x1, y2 - y1
        horiz_len = math.hypot(dx, dy)
        if horiz_len < 0.15:
            continue
        nx, ny = (-dy / horiz_len) * glass_t, (dx / horiz_len) * glass_t
        pts_g = [
            (x1 - nx, y1 - ny, z1 + 0.04),
            (x2 - nx, y2 - ny, z2 + 0.04),
            (x2 + nx, y2 + ny, z2 + 0.04),
            (x1 + nx, y1 + ny, z1 + 0.04),
            (x1 - nx, y1 - ny, z1 + rail_h - 0.03),
            (x2 - nx, y2 - ny, z2 + rail_h - 0.03),
            (x2 + nx, y2 + ny, z2 + rail_h - 0.03),
            (x1 + nx, y1 + ny, z1 + rail_h - 0.03),
        ]
        vs_g = [glass_bm.verts.new(p) for p in pts_g]
        for f_idx in ((0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)):
            glass_bm.faces.new([vs_g[k] for k in f_idx])

        v_a = Vector((x1, y1, z1 + rail_h))
        v_b = Vector((x2, y2, z2 + rail_h))
        dv = v_b - v_a
        if dv.length > 0.1:
            quat = dv.to_track_quat("Z", "Y")
            mat_xf = quat.to_matrix().to_4x4()
            mat_xf.translation = (v_a + v_b) * 0.5
            bmesh.ops.create_cone(rail_bm, cap_ends=True, cap_tris=False, segments=14, radius1=0.024, radius2=0.024, depth=dv.length + 0.04, matrix=mat_xf)

    # 5. Outer edges (stair_studio.stair_edge_treatment — the same data the gates read): a guard + handrail on every
    # open edge that drops more than stair_guard_min_drop_mm, a closed stringer dressing that edge, and the landing beam
    # on the wall behind the landing (spans column to column; its underside is the lintel of a door in that wall).
    try:
        from .stair_studio import stair_edge_treatment
    except ImportError:
        from stair_studio import stair_edge_treatment
    srules = spec.get("_stair_rules") or {}
    edge = stair_edge_treatment(st_it, spec, z_base_mm, total_rise_mm, srules)
    g_h = float(srules.get("stair_guard_height_mm") or 920) / 1000.0
    stringer_on = srules.get("stair_open_side_stringer", True)
    str_bm = bmesh.new()

    def _band(bm, a, b, out_xy, o0, o1, za0, za1, zb0, zb1):
        ox, oy = out_xy
        pts = [(a[0] + ox * o0, a[1] + oy * o0, za0), (b[0] + ox * o0, b[1] + oy * o0, zb0),
               (b[0] + ox * o1, b[1] + oy * o1, zb0), (a[0] + ox * o1, a[1] + oy * o1, za0),
               (a[0] + ox * o0, a[1] + oy * o0, za1), (b[0] + ox * o0, b[1] + oy * o0, zb1),
               (b[0] + ox * o1, b[1] + oy * o1, zb1), (a[0] + ox * o1, a[1] + oy * o1, za1)]
        vs = [bm.verts.new(p) for p in pts]
        for f_idx in ((0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)):
            bm.faces.new([vs[k] for k in f_idx])

    zb = z_base_mm / 1000.0
    for gd in edge["guards"]:
        pts = [(x / 1000.0, y / 1000.0, z / 1000.0) for x, y, z in gd["points"]]
        out_xy = tuple(gd["outward"])
        for a, b in zip(pts, pts[1:]):
            if math.hypot(b[0] - a[0], b[1] - a[1]) < 0.05:
                continue
            # glass infill (9 mm) on the walking line, top rail at the guard height
            _band(glass_bm, a, b, out_xy, -glass_t, glass_t, a[2] + 0.04, a[2] + g_h - 0.03, b[2] + 0.04, b[2] + g_h - 0.03)
            v_a, v_b = Vector((a[0], a[1], a[2] + g_h)), Vector((b[0], b[1], b[2] + g_h))
            dv = v_b - v_a
            if dv.length > 0.1:
                mat_xf = dv.to_track_quat("Z", "Y").to_matrix().to_4x4()
                mat_xf.translation = (v_a + v_b) * 0.5
                bmesh.ops.create_cone(rail_bm, cap_ends=True, cap_tris=False, segments=14, radius1=0.024, radius2=0.024, depth=dv.length + 0.04, matrix=mat_xf)
            if stringer_on:
                # closed stringer: 30 mm board just outside the stair edge, 60 mm above the walking line down past the waist
                # (the walking line runs through tread centres: on a flight the nosings stand hr/2 above it, so the
                # top edge clears them by 50 mm; the board overlaps the tread ends by 5 mm — no tread end shows)
                flat = abs(b[2] - a[2]) < 0.005
                dep = 0.22 if flat else 0.36
                up = 0.05 if flat else hr_m * 0.5 + 0.05
                _band(str_bm, a, b, out_xy, 0.030, 0.060, max(zb, a[2] - dep), a[2] + up, max(zb, b[2] - dep), b[2] + up)
        if stringer_on and pts:
            # from the first tread down to the floor at the flight start (the stair edge)
            a = pts[0] if pts[0][2] <= pts[-1][2] else pts[-1]
            nb = pts[1] if a is pts[0] else pts[-2]
            dxy = (a[0] - nb[0], a[1] - nb[1])
            L = math.hypot(*dxy) or 1.0
            run_m = (a[2] - zb) / max(1e-6, (nb[2] - a[2]) / L) if nb[2] > a[2] else 0.0
            if 0.0 < run_m < 1.0:
                f = (a[0] + dxy[0] / L * run_m, a[1] + dxy[1] / L * run_m, zb)
                _band(str_bm, f, a, out_xy, 0.030, 0.060, zb, zb + 0.05, max(zb, a[2] - 0.36), a[2] + hr_m * 0.5 + 0.05)
    if len(str_bm.verts):
        bmesh.ops.recalc_face_normals(str_bm, faces=str_bm.faces)
        me_s = bpy.data.meshes.new(f"{sid_id}_Stringer")
        str_bm.to_mesh(me_s)
        ob_s = bpy.data.objects.new(f"{sid_id}_Stringer", me_s)
        ob_s.data.materials.append(base_mats["stucco_cream"])
        link_col(ob_s, col_main)
    str_bm.free()
    for bi, bmd in enumerate(edge["landing_beams"]):
        x0, y0, z0, x1, y1, z1 = (v / 1000.0 for v in bmd["box_mm"])
        _add_beveled_box(bpy, link_col, f"{sid_id}_LandingBeam" + (f"_{bi + 1}" if bi else ""),
                         0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1 - tread_th), x1 - x0, y1 - y0, (z1 - z0) - tread_th,
                         0.0, base_mats["stucco_cream"], col_main, bevel_m=0.006)
        for pi, pb in enumerate(bmd.get("posts_mm") or []):
            px0, py0, pz0, px1, py1, pz1 = (v / 1000.0 for v in pb)
            _add_beveled_box(bpy, link_col, f"{sid_id}_LandingPost_{bi + 1}_{pi + 1}",
                             0.5 * (px0 + px1), 0.5 * (py0 + py1), 0.5 * (pz0 + pz1), px1 - px0, py1 - py0, pz1 - pz0,
                             0.0, base_mats["stucco_cream"], col_main, bevel_m=0.006)

    if len(glass_bm.verts):
        bmesh.ops.recalc_face_normals(glass_bm, faces=glass_bm.faces)
        me_g = bpy.data.meshes.new(f"{sid_id}_GlassBalustrades")
        glass_bm.to_mesh(me_g)
        ob_g = bpy.data.objects.new(f"{sid_id}_GlassBalustrades", me_g)
        ob_g.data.materials.append(base_mats["balustrade_glass"])
        link_col(ob_g, col_main)
    glass_bm.free()

    if len(rail_bm.verts):
        for f in rail_bm.faces:
            f.smooth = True
        me_h = bpy.data.meshes.new(f"{sid_id}_OakHandrails")
        rail_bm.to_mesh(me_h)
        ob_h = bpy.data.objects.new(f"{sid_id}_OakHandrails", me_h)
        ob_h.data.materials.append(imats["wood_sec"])
        link_col(ob_h, col_main)
    rail_bm.free()


