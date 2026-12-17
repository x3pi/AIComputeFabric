"""Sovereign Module 02: Facade Joinery, 4-Bay Black Aluminum Glazing, Teak Louvers & Balustrades."""
from __future__ import annotations

import scene_core as SC


def _build_sliding_glazing(col, tag: str, x0: float, x1: float, bot_y: float, top_y: float, z: float, frame_mat, glass_mat, bays: int = 4) -> int:
    cx, cy = 0.5 * (x0 + x1), 0.5 * (bot_y + top_y)
    w, h = x1 - x0, top_y - bot_y
    fw = 0.088
    SC.add_box(col, f"Fac_Head_{tag}", cx, top_y - fw * 0.5, z, w, fw, 0.14, frame_mat, bevel=0.006)
    SC.add_box(col, f"Fac_Sill_{tag}", cx, bot_y + fw * 0.45, z, w, fw * 0.9, 0.14, frame_mat, bevel=0.006)
    SC.add_box(col, f"Fac_JambL_{tag}", x0 + fw * 0.5, cy, z, fw, h, 0.14, frame_mat, bevel=0.006)
    SC.add_box(col, f"Fac_JambR_{tag}", x1 - fw * 0.5, cy, z, fw, h, 0.14, frame_mat, bevel=0.006)
    added = 4
    for i in range(1, bays):
        mx = x0 + w * (i / float(bays))
        SC.add_box(col, f"Fac_Mullion_{tag}_{i}", mx, cy, z, 0.052, h - fw, 0.12, frame_mat, bevel=0.004)
        added += 1
    for hi, hx_off in enumerate((-0.055, 0.055)):
        SC.add_box(col, f"Fac_Handle_{tag}_{hi}", cx + hx_off, bot_y + 1.05, z + 0.04, 0.016, 0.42, 0.05, frame_mat)
        added += 1
    SC.add_box(col, f"Fac_Glass_{tag}", cx, cy, z - 0.015, w - fw, h - fw, 0.014, glass_mat)
    return added + 1


def build(ctx: dict) -> dict:
    col = ctx["collections"]["facade"]
    brief = ctx["brief"]
    pcore = brief["primary_core"]
    W, D, cx, cz, y0 = float(pcore["sx"]), float(pcore["sz"]), float(pcore["cx"]), float(pcore["cz"]), float(pcore["y0"])
    fh, floors = float(brief["floor_height_m"]), max(1, int(brief["floors"]))
    front_z = cz + D * 0.5

    frame_mat = SC.make_mat("Sov_DarkFrame", "frame", "#14171C", roughness=0.30, metallic=0.84)
    rail_mat = SC.make_mat("Sov_RailSteel", "metal", "#282D35", roughness=0.22, metallic=0.90)
    teak_mat = SC.make_mat("Sov_TeakLouvers", "wood", "#B8743C", roughness=0.48)
    slate_mat = SC.make_mat("Sov_CharcoalSlate", "stone", "#2B3036", roughness=0.88)
    stucco_mat = SC.make_mat("Sov_WhiteStucco", "wall", "#F2F0EC", roughness=0.84)
    clear_glass = SC.make_mat("Sov_ClearGlass", "glass", "#F0F6FA")
    bal_glass = SC.make_mat("Sov_BalustradeGlass", "glass", "#B4CADB")

    added = 0
    win_z = front_z + 0.02
    x0, x1 = cx - W * 0.42, cx + W * 0.36

    # F1: Open 4-bay glass storefront + flanking dark slate piers
    added += _build_sliding_glazing(col, "F1", x0, x1, y0 + 0.04, y0 + fh - 0.16, win_z, frame_mat, clear_glass, bays=4)
    SC.add_box(col, "Fac_PierL_F1", x0 - 0.14, y0 + fh * 0.48, front_z + 0.16, 0.24, fh - 0.12, 0.38, slate_mat, bevel=0.012)
    SC.add_box(col, "Fac_PierR_F1", x1 + 0.19, y0 + fh * 0.48, front_z + 0.20, 0.36, fh - 0.12, 0.44, slate_mat, bevel=0.012)
    added += 2

    # F2: Left/center 4-bay glass door + Right recessed 12-slat vertical teak louver bay
    if floors >= 2:
        y2 = y0 + fh
        f2_x1 = cx + W * 0.155
        added += _build_sliding_glazing(col, "F2", x0, f2_x1, y2 + 0.06, y2 + fh - 0.22, win_z, frame_mat, clear_glass, bays=4)
        lx0, lx1 = cx + W * 0.175, cx + W * 0.395
        lcx, lw, lh = 0.5 * (lx0 + lx1), lx1 - lx0, fh - 0.28
        lcy, lz = y2 + 0.08 + lh * 0.5, front_z + 0.17
        SC.add_box(col, "Fac_LouverBack_F2", lcx, lcy, front_z + 0.02, lw, lh, 0.05, slate_mat)
        SC.add_box(col, "Fac_LouverTop_F2", lcx, y2 + lh + 0.09, lz, lw, 0.035, 0.14, frame_mat)
        SC.add_box(col, "Fac_LouverBot_F2", lcx, y2 + 0.09, lz, lw, 0.035, 0.14, frame_mat)
        n_fins = 12
        fin0 = SC.add_box(col, "Fac_LouverFin_F2_0", lx0 + 0.03, lcy, lz, 0.038, lh - 0.04, 0.12, teak_mat)
        SC.add_array_instance(col, "Fac_LouverFin_F2", fin0, n_fins - 1, offset_yup=((lw - 0.06) / (n_fins - 1), 0.0, 0.0))
        added += 3 + n_fins

    # F3: Wider 4-bay full-height glass door + stucco head wall
    if floors >= 3:
        y3 = y0 + 2 * fh
        f3_top = y3 + 2.74
        added += _build_sliding_glazing(col, "F3", x0, x1, y3 + 0.08, f3_top, win_z, frame_mat, clear_glass, bays=4)
        hw_h = (y3 + fh) - f3_top
        if hw_h > 0.05:
            SC.add_box(col, "Fac_HeadWall_F3", 0.5 * (x0 + x1), f3_top + hw_h * 0.5, front_z - 0.02, (x1 - x0) + 0.16, hw_h, 0.24, stucco_mat)
            added += 1

    # F2 & F3 Glass Balustrades with swept cap handrails & arrayed spigots
    bal_z = front_z + 0.62
    for f_idx in range(2, floors + 1):
        fy = y0 + (f_idx - 1) * fh
        rx0 = cx - W * 0.44
        rx1 = cx + (W * 0.165 if f_idx == 2 else W * 0.44)
        rcx, rw = 0.5 * (rx0 + rx1), rx1 - rx0
        SC.add_box(col, f"Fac_BalGlass_F{f_idx}", rcx, fy + 0.54, bal_z, rw, 0.86, 0.020, bal_glass)
        SC.add_sweep_profile(col, f"Fac_Handrail_F{f_idx}", [(-0.022, -0.016), (0.022, -0.016), (0.022, 0.016), (-0.022, 0.016)], [(rx0, fy + 0.99, bal_z), (rx1, fy + 0.99, bal_z)], rail_mat)
        SC.add_box(col, f"Fac_RailShoe_F{f_idx}", rcx, fy + 0.11, bal_z, rw, 0.04, 0.05, rail_mat)
        sp0 = SC.add_box(col, f"Fac_Spigot_F{f_idx}_0", rx0 + 0.08, fy + 0.17, bal_z, 0.032, 0.11, 0.044, rail_mat)
        n_sp = 4 if f_idx == 2 else 5
        SC.add_array_instance(col, f"Fac_Spigot_F{f_idx}", sp0, n_sp - 1, offset_yup=((rw - 0.16) / (n_sp - 1), 0.0, 0.0))
        added += 3 + n_sp

    return {"ok": True, "module": "mod_02_facade_joinery", "added": added}
