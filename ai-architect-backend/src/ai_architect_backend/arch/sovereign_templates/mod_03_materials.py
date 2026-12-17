"""Sovereign Module 03: CC0 5-Channel PBR Shader Wiring, Architectural Sconces, Downlights & Area Lighting."""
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
