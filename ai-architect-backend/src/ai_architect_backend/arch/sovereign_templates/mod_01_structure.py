"""Sovereign Module 01: Clean-Slate Structural Envelope, Slabs, Party Walls, Left Blade & Roof Overhang."""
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
