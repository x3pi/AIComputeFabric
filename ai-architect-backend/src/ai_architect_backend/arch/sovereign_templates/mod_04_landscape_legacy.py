"""Sovereign Module 04: Clean-Slate Landscape, Real CC0 Poly Haven Trees, Compound Walls & Interior Staging."""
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
