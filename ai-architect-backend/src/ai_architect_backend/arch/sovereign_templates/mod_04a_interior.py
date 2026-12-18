"""Sovereign Module 04a: Bespoke 3D Interior Architecture, Furniture & Warm Staging."""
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
    # 2D->3D synchronized fixture placement driven by ctx["spec_fixtures"] (Track 4b / Phase 5)
    # No ai_architect_backend import inside Blender Python: consumes pre-distilled bbox_mm, pivot, rot_deg, pos_yup.
    _FIXTURE_ASSET_MAP = {
        "sofa": "sofa",
        "sofa_3seat": "sofa",
        "sofa_l_shape": "sofa",
        "coffee_table": "coffee_table",
        "dining_table": "dining_table",
        "dining_chair": "chair",
        "chair": "chair",
        "armchair": "armchair",
        "bed": "bed",
        "bed_double": "bed",
        "bed_single": "bed",
        "wardrobe": "cabinet",
        "desk": "desk",
    }
    _SANITARY_SHAPES = {"toilet", "basin", "shower", "bath", "sink", "kitchen_sink", "stove"}
    porcelain_mat = SC.make_mat("Sov_SanitaryPorcelain", "wall", "#F7F8FA", roughness=0.14)
    spec_fixtures = ctx.get("spec_fixtures") or brief.get("spec_fixtures") or []
    placed_spec_keys: set[str] = set()
    for idx_fx, fx in enumerate(spec_fixtures):
        if not isinstance(fx, dict):
            continue
        pos_yup = fx.get("pos_yup")
        if not isinstance(pos_yup, (list, tuple)) or len(pos_yup) < 3:
            continue
        bbox = fx.get("bbox_mm") or [600.0, 600.0, 750.0]
        bw_m = max(0.15, float(bbox[0]) / 1000.0)
        bd_m = max(0.15, float(bbox[1]) / 1000.0)
        bh_m = max(0.15, float(bbox[2]) / 1000.0)
        rot_deg = float(fx.get("rot_deg") or 0.0)
        pivot = str(fx.get("pivot") or "center_bottom")
        wx, wy, wz = float(pos_yup[0]), float(pos_yup[1]), float(pos_yup[2])
        if pivot == "back_wall_bottom":
            rad = math.radians(rot_deg)
            wx += math.sin(rad) * (bd_m * 0.5)
            wz -= math.cos(rad) * (bd_m * 0.5)
        fam_id = str(fx.get("family_id") or fx.get("subtype") or "").lower()
        sub = str(fx.get("subtype") or fam_id).lower()
        fx_id = str(fx.get("id") or f"Fx_{idx_fx:02d}")
        asset_key = _FIXTURE_ASSET_MAP.get(fam_id) or _FIXTURE_ASSET_MAP.get(sub)
        placed = 0
        if asset_key:
            placed = _place(f"SpecFx_{fx_id}", asset_key, (wx, wy, wz), bh_m, rot_deg)
        if placed == 0 and any(k in sub or k in fam_id for k in _SANITARY_SHAPES):
            SC.add_box(col, f"SpecSanitary_{fx_id}", wx, wy + bh_m * 0.5, wz, bw_m, bh_m, bd_m, porcelain_mat)
            placed = 1
        elif placed == 0:
            SC.add_box(col, f"SpecFurn_{fx_id}", wx, wy + bh_m * 0.5, wz, bw_m, bh_m, bd_m, teak_mat)
            placed = 1
        added += placed
        placed_spec_keys.add(sub)
        placed_spec_keys.add(fam_id)

    f1_room_z = front_z - 1.65
    SC.add_box(col, "Int_F1_TileFloor", cx, y0 + 0.17, front_z - 1.8, W - 0.35, 0.02, 5.2, paver_mat)
    SC.add_box(col, "Int_F1_AreaRug", cx + 0.10, y0 + 0.19, f1_room_z + 0.10, 2.75, 0.016, 2.15, rug_mat)
    SC.add_box(col, "Int_F1_FeatureBack", cx, y0 + fh * 0.48, f1_room_z - 1.15, W * 0.68, fh - 0.35, 0.06, slate_mat)
    slat0 = SC.add_box(col, "Int_F1_FeatureSlat_0", cx - 1.55, y0 + fh * 0.48, f1_room_z - 1.10, 0.045, fh - 0.45, 0.04, teak_mat)
    SC.add_array_instance(col, "Int_F1_FeatureSlat", slat0, 13, offset_yup=(3.10 / 13.0, 0.0, 0.0))
    added += 17
    if "sofa" not in placed_spec_keys and "sofa_3seat" not in placed_spec_keys and "sofa_l_shape" not in placed_spec_keys:
        added += _place("Int_F1_SofaReal", "sofa", (cx + 0.10, y0 + 0.20, f1_room_z - 0.42), 0.84, 0.0)
    if "coffee_table" not in placed_spec_keys:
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
